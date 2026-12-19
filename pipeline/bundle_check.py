"""Check the exact upload folder for sql/17 step 2 the way Snowflake loads it (no Snowflake, no repo code).

Run it in an isolated interpreter so nothing comes from this repo: the handler is imported from the code zip on
sys.path, as a Snowflake procedure imports it. A fake session serves the exported query files and records the write.
The written table must equal the offline run's table on the same files. Adds "upload_bundle_check" to the result file
(counts and SHA-256 only).

  python3 -m pipeline.package_proc                       # builds dist/boost_detector_code.zip
  python3 -I pipeline/bundle_check.py --bundle <upload folder> --data data/fresh2 \\
      --offline outputs/paid_classification_2026-12-19.csv --run-date 2026-12-19 --out results/snowflake_proc_check.json
"""
import argparse
import hashlib
import json
import os
import sys
import tempfile
import zipfile

import pandas as pd

CODE_ZIP = "boost_detector_code.zip"


def lines(path):
    s = [x.rstrip("\n") for x in open(path) if x.strip()]
    return pd.DataFrame({"RN": range(1, len(s) + 1), "S": s}).sample(frac=1, random_state=0)   # order comes from RN


class Session:
    """Serves canned results by SQL text; records the stage load."""
    def __init__(self, results):
        self.results, self.loaded = results, {}

    def sql(self, text, params=None):
        res = self.results

        class R:
            def to_pandas(self):
                return res[text].copy()

            def collect(self):
                return []
        return R()

    def write_pandas(self, df, name, database=None, schema=None, **kw):
        self.loaded[f"{database}.{schema}.{name}"] = df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", required=True, help="the folder with the code zip and the 6 model files")
    ap.add_argument("--data", default="data/fresh2")
    ap.add_argument("--offline", required=True, help="the offline run's CSV on the same files")
    ap.add_argument("--run-date", required=True)
    ap.add_argument("--out", default="results/snowflake_proc_check.json")
    a = ap.parse_args()
    bundle, data, offline, out_path = (os.path.abspath(p) for p in (a.bundle, a.data, a.offline, a.out))
    files = sorted(f for f in os.listdir(bundle) if f == CODE_ZIP or f.endswith(".joblib"))
    sha = {f: hashlib.sha256(open(os.path.join(bundle, f), "rb").read()).hexdigest() for f in files}

    z = zipfile.ZipFile(os.path.join(bundle, CODE_ZIP))
    manifest = json.loads(z.read("MANIFEST.json"))
    text = ["psrk", "pub", "obs_latest", "first_spend", "paid_date", "boost_start"]      # keys and dates as text
    flags = pd.read_csv(os.path.join(data, "flags.csv"), dtype={c: str for c in text})
    flags.columns = [c.upper() for c in flags.columns]
    sources = {"sql/05_boost_flags.sql": flags, "sql/11_v2_features_and_labels.sql": lines(os.path.join(data, "v2_raw.psv")),
               "sql/12_v2_jump_features.sql": lines(os.path.join(data, "v2_extra.psv")),
               "sql/14_v2_horizon_followers.sql": lines(os.path.join(data, "v2_followers.psv")),
               "sql/15_view_series.sql": lines(os.path.join(data, "view_series.psv"))}
    results = {z.read(p).decode(): df for p, df in sources.items()}      # the SQL text the procedure will read

    sys.path.insert(0, os.path.join(bundle, CODE_ZIP))                    # as a Snowflake procedure imports it
    import pipeline.snowflake_proc as sp
    handler_from_zip = sp.__file__.startswith(os.path.join(bundle, CODE_ZIP))
    cwd = os.getcwd()
    try:
        s = Session(results)
        full = sp.run(s, a.run_date, "DB.SANDBOX_TEST", import_dir=bundle)
    finally:
        os.chdir(cwd)
    stage = s.loaded.get("DB.SANDBOX_TEST.PAID_CLASSIFICATION__POST_STAGE")

    off = pd.read_csv(offline, dtype={"POST_SCRAPER_REFERENCE_KEY": str})
    with tempfile.NamedTemporaryFile(suffix=".csv") as tmp:
        stage.to_csv(tmp.name, index=False)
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

    block = {"how": "isolated interpreter (python3 -I); handler imported from the code zip; fake session",
             "handler_imported_from_code_zip": handler_from_zip, "code_commit": manifest.get("commit"),
             "uncommitted_changes": manifest.get("uncommitted_changes"), "files_sha256": sha,
             "posts_offline": int(len(off)), "posts_procedure": int(len(pr)),
             "only_in_one": int((m._merge != "both").sum()), "cells_that_differ_by_column": diff,
             "written": full["written"], "checks_passed": full["checks"]["all_run_checks_passed"],
             "model_files": full["model_files"]}
    res = json.load(open(out_path)) if os.path.exists(out_path) else {}
    res["upload_bundle_check"] = block
    json.dump(res, open(out_path, "w"), indent=1, default=str)
    print(json.dumps({k: block[k] for k in ["handler_imported_from_code_zip", "code_commit", "posts_offline",
                                            "posts_procedure", "only_in_one", "cells_that_differ_by_column",
                                            "checks_passed", "written"]}))


if __name__ == "__main__":
    main()
