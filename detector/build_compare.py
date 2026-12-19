"""Compare two builds of the same model recipe on the same posts: v2.3 built with scikit-learn 1.10.0 (in use) and with
1.9.1 (the newest Snowflake offers). Rule written before the comparison: docs/IMPROVEMENT_PLAN.md, "Build for Snowflake".

A model file loads only in the scikit-learn it was built with, so step 1 runs once per build, in that build's
environment, from a folder whose models/ holds that build.

  1. python3 -m detector.build_compare export --data data/fresh2 --out outputs/build_scores_<name>.csv   (row-level, git-ignored)
  2. python3 -m detector.build_compare compare --a outputs/build_scores_1.10.0.csv --b outputs/build_scores_1.9.1.csv \\
         --eval-a <fresh-2 day-30 eval, build a> --eval-b <same, build b> \\
         [--wider-a / --wider-b <eval on every fresh-2 post>] [--table-a / --table-b <daily run CSV per build>] \\
         --out results/snowflake_build_check.json
"""
import argparse
import json
import os

import pandas as pd

FRESH2_FROM = "2026-09-25"


def export(a):
    import sklearn
    from detector.features_v2 import load
    from pipeline.run_daily import score_v2
    f = lambda n: os.path.join(a.data, n)
    raw = load(f("v2_raw.psv"), extra=f("v2_extra.psv"))
    raw_hf = load(f("v2_raw.psv"), extra=f("v2_extra.psv"), horizon_followers=f("v2_followers.psv"))
    s = score_v2(raw, raw_hf).merge(raw_hf[["psrk", "platform", "pub"]].drop_duplicates(["psrk", "platform"]),
                                     on=["psrk", "platform"], how="left")
    s = s[s.pub >= FRESH2_FROM].assign(sklearn=sklearn.__version__)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    s.to_csv(a.out, index=False)
    print(f"scikit-learn {sklearn.__version__}: {len(s)} fresh-2 posts scored ->", a.out)


def compare(a):
    A, B = (pd.read_csv(p, dtype={"psrk": str}) for p in (a.a, a.b))
    m = A.merge(B, on=["psrk", "platform"], suffixes=("_a", "_b"), how="outer", indicator=True)
    out = {"rule": "docs/IMPROVEMENT_PLAN.md, Build for Snowflake (written before this comparison)",
           "build_a": {"scikit_learn": str(A.sklearn.iloc[0]), "file": os.path.basename(a.a)},
           "build_b": {"scikit_learn": str(B.sklearn.iloc[0]), "file": os.path.basename(a.b)},
           "posts": f"fresh-2: published {FRESH2_FROM} or later, scored by the daily run's model step (longest model day)",
           "scored_in_one_build_only": int((m._merge != "both").sum()), "platforms": {}}
    m = m[m._merge == "both"]
    for pf, g in m.groupby("platform"):
        ca, cb = g.model_score_a >= g.model_threshold_a, g.model_score_b >= g.model_threshold_b
        d = (g.model_score_a - g.model_score_b).abs()
        out["platforms"][pf] = {
            "posts": int(len(g)), "same_call_share": round(float((ca == cb).mean()), 4),
            "paid_in_a_only": int((ca & ~cb).sum()), "paid_in_b_only": int((~ca & cb).sum()),
            "paid_calls": [int(ca.sum()), int(cb.sum())],
            "score_difference": {"median": round(float(d.median()), 4), "p95": round(float(d.quantile(0.95)), 4),
                                 "max": round(float(d.max()), 4)},
            "thresholds_by_day": {int(h): [float(x.model_threshold_a.iloc[0]), float(x.model_threshold_b.iloc[0])]
                                  for h, x in g.groupby("model_horizon_a")}}
    ev = {k: json.load(open(p))["sets"]["v2.3"] for k, p in (("a", a.eval_a), ("b", a.eval_b))}
    out["decision_set_targets_passed"] = {k: v["targets_passed"] for k, v in ev.items()}
    out["decision_set_targets"] = {k: {pf: {c: x for c, x in t.items() if c.startswith("C")} for pf, t in v["targets"].items()}
                                   for k, v in ev.items()}
    out["decision_set_metrics"] = {k: {n: {x: round(float(r[x]), 3) for x in ("precision", "recall", "f1", "material_recall", "ece")}
                                       | {"posts": int(r["n"]), "paid": int(r["n_pos"])}
                                       for n, r in v["metrics"].items()} for k, v in ev.items()}
    if a.wider_a and a.wider_b:          # every eligible fresh-2 post (information; not part of the rule)
        wv = {k: json.load(open(p))["sets"]["v2.3"]["metrics"] for k, p in (("a", a.wider_a), ("b", a.wider_b))}
        out["wider_check_metrics"] = {k: {n: {x: round(float(r[x]), 3) for x in ("precision", "recall", "f1", "material_recall")}
                                          | {"posts": int(r["n"]), "paid": int(r["n_pos"])} for n, r in v.items()}
                                      for k, v in wv.items()}
    if a.table_a and a.table_b:
        ta, tb = (pd.read_csv(p, dtype={"POST_SCRAPER_REFERENCE_KEY": str}) for p in (a.table_a, a.table_b))
        t = ta.merge(tb, on=["POST_SCRAPER_REFERENCE_KEY", "POST_PLATFORM"], suffixes=("_a", "_b"))
        out["daily_table"] = {pf: {"posts": int(len(g)),
                                   "same_reporting_action_share": round(float((g.REPORTING_ACTION_a == g.REPORTING_ACTION_b).mean()), 4),
                                   "same_paid_status_share": round(float((g.PAID_STATUS_a == g.PAID_STATUS_b).mean()), 4)}
                              for pf, g in t.groupby("POST_PLATFORM")}
    ok1 = all(p["same_call_share"] >= 0.98 for p in out["platforms"].values())
    ok2 = out["decision_set_targets_passed"]["b"] >= out["decision_set_targets_passed"]["a"]
    out["rule_result"] = {"1_same_call_98pct_per_platform": ok1, "2_targets_at_least_build_a": ok2,
                          "use_build_b_in_snowflake": bool(ok1 and ok2)}
    json.dump(out, open(a.out, "w"), indent=1)
    print(json.dumps({k: out[k] for k in ("platforms", "decision_set_targets_passed", "rule_result")}, indent=1))
    if "daily_table" in out:
        print("daily table:", out["daily_table"])


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--data", default="data/fresh2")
    e.add_argument("--out", required=True)
    c = sub.add_parser("compare")
    for k in ("--a", "--b", "--eval-a", "--eval-b"):
        c.add_argument(k, required=True)
    c.add_argument("--wider-a")
    c.add_argument("--wider-b")
    c.add_argument("--table-a")
    c.add_argument("--table-b")
    c.add_argument("--out", default="results/snowflake_build_check.json")
    a = ap.parse_args()
    export(a) if a.cmd == "export" else compare(a)


if __name__ == "__main__":
    main()
