"""Local check of the Snowflake procedure path on real exported files (no Snowflake).

A fake session answers each SQL file (sql/05, 11, 12, 14, 15) with the exported file of that query, the way
session.sql(...).to_pandas() would: upper-case column names, dates as text. The procedure's table must equal the offline
run's table on the same files, row for row. Then a test write (500 posts) and a full write go to the fake session.
Writes results/snowflake_proc_check.json (counts only).

  python3 -m pipeline.run_daily --flags data/fresh2/flags.csv --features-v2 data/fresh2/v2_raw.psv \\
      --features-v2-extra data/fresh2/v2_extra.psv --features-v2-followers data/fresh2/v2_followers.psv \\
      --series data/fresh2/view_series.psv --run-date 2026-12-19
  python3 -m pipeline.proc_check --data data/fresh2 --offline outputs/paid_classification_2026-12-19.csv --run-date 2026-12-19
"""
import argparse
import json
import os
import shutil
import tempfile

import pandas as pd

from pipeline import snowflake_proc
from pipeline.package_proc import build
from tests.test_pipeline import FakeSnowflake


def lines(path):
    s = [x.rstrip("\n") for x in open(path) if x.strip()]
    return pd.DataFrame({"RN": range(1, len(s) + 1), "S": s}).sample(frac=1, random_state=0)   # order comes from RN


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/fresh2")
    ap.add_argument("--offline", required=True, help="the offline run's CSV on the same files")
    ap.add_argument("--run-date", required=True)
    ap.add_argument("--models", default="models/boost_detector_v2_3_*.joblib")
    ap.add_argument("--out", default="results/snowflake_proc_check.json")
    a = ap.parse_args()
    import glob
    f = lambda n: os.path.join(a.data, n)
    text = ["psrk", "pub", "obs_latest", "first_spend", "paid_date", "boost_start"]      # keys and dates as text
    flags = pd.read_csv(f("flags.csv"), dtype={c: str for c in text})
    flags.columns = [c.upper() for c in flags.columns]
    sources = {"sql/05_boost_flags.sql": flags, "sql/11_v2_features_and_labels.sql": lines(f("v2_raw.psv")),
               "sql/12_v2_jump_features.sql": lines(f("v2_extra.psv")), "sql/14_v2_horizon_followers.sql": lines(f("v2_followers.psv")),
               "sql/15_view_series.sql": lines(f("view_series.psv"))}
    results = {open(p).read(): df for p, df in sources.items()}
    cwd = os.getcwd()
    models = sorted(glob.glob(a.models))
    with tempfile.TemporaryDirectory() as imp:
        build(os.path.join(imp, snowflake_proc.CODE_ZIP))
        for m in models:
            shutil.copy(m, imp)
        try:
            s = FakeSnowflake(results)
            ro = snowflake_proc.run(s, a.run_date, None, import_dir=imp)
            sw = FakeSnowflake(results)
            test = snowflake_proc.run(sw, a.run_date, "DB.SANDBOX_TEST", test_rows=500, import_dir=imp)
            sf = FakeSnowflake(results)
            full = snowflake_proc.run(sf, a.run_date, "DB.SANDBOX_TEST", import_dir=imp)
            proc_table = sf.loaded["DB.SANDBOX_TEST.PAID_CLASSIFICATION__POST_STAGE"]
        finally:
            os.chdir(cwd)
    off = pd.read_csv(a.offline, dtype={"POST_SCRAPER_REFERENCE_KEY": str})
    with tempfile.NamedTemporaryFile(suffix=".csv") as tmp:
        proc_table.to_csv(tmp.name, index=False)
        pr = pd.read_csv(tmp.name, dtype={"POST_SCRAPER_REFERENCE_KEY": str})
    key = ["POST_SCRAPER_REFERENCE_KEY", "POST_PLATFORM"]
    cols = [c for c in off.columns if c != "UPDATED_AT"]
    m = off[cols].merge(pr[cols], on=key, how="outer", suffixes=("_off", "_proc"), indicator=True)
    diff = {}
    for c in cols:
        if c in key:
            continue
        x, y = m[f"{c}_off"], m[f"{c}_proc"]
        same = (x == y) | (x.isna() & y.isna())
        if pd.api.types.is_numeric_dtype(x) and pd.api.types.is_numeric_dtype(y):
            same |= (x - y).abs() <= 1e-9 * (1 + x.abs())
        if (~same).sum():
            diff[c] = int((~same).sum())
    out = {"run_date": a.run_date, "posts_offline": int(len(off)), "posts_procedure": int(len(pr)),
           "only_in_one": int((m._merge != "both").sum()), "columns_compared": len(cols) - 2,
           "cells_that_differ_by_column": diff,
           "read_only_call": {"written": ro["written"], "checks_passed": ro["checks"]["all_run_checks_passed"]},
           "test_write": {"written": test["written"], "stage_tables_loaded": list(sw.loaded),
                          "statements": [t.split("(")[0].strip()[:80] for t, _ in sw.statements]},
           "full_write": {"written": full["written"], "checks": full["checks"]},
           "model_files": full["model_files"],
           "note": "fake session: plumbing and table equality only; Snowflake types, grants and runtime are not tested here"}
    json.dump(out, open(a.out, "w"), indent=1, default=str)
    print(json.dumps({k: out[k] for k in ["posts_offline", "posts_procedure", "only_in_one", "cells_that_differ_by_column"]}))
    print("test write:", out["test_write"]["written"], out["test_write"]["stage_tables_loaded"])
    print("full write:", out["full_write"]["written"], "checks passed:", full["checks"]["all_run_checks_passed"])


if __name__ == "__main__":
    main()
