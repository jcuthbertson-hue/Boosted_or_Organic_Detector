"""Aggregate summary of one daily run (no row-level data), for the report and docs.

  python3 -m pipeline.summarize_run outputs/paid_classification_2026-12-19.csv --scope "posts published 2026-09-25 or later"
Writes results/pipeline_run_summary.json.
"""
import argparse
import json

import pandas as pd


def summarize(t, scope):
    out = {"run_date": str(t.RUN_DATE.iloc[0]), "scope": scope, "posts": int(len(t)),
           "published": [str(t.POST_PUBLISHED_DATE.min())[:10], str(t.POST_PUBLISHED_DATE.max())[:10]], "platforms": {}}
    for pf, g in t.groupby("POST_PLATFORM"):
        views = g.VIEWS_PUBLIC_LATEST.fillna(0)
        a = g.groupby("REPORTING_ACTION").agg(posts=("REPORTING_ACTION", "size"))
        a["public_views"] = views.groupby(g.REPORTING_ACTION).sum()
        a["post_share"] = (a.posts / len(g)).round(3)
        a["public_view_share"] = (a.public_views / views.sum()).round(3)
        ranged = g.dropna(subset=["ORGANIC_VIEWS_LOW"])
        boosted = g[g.REPORTING_ACTION.isin(["TRIM", "KEEP_ORGANIC_PART"])]
        out["platforms"][pf] = {
            "posts": int(len(g)),
            "by_action": {k: {"posts": int(r.posts), "post_share": float(r.post_share), "public_view_share": float(r.public_view_share)}
                          for k, r in a.iterrows()},
            "by_paid_status": {k: int(v) for k, v in g.PAID_STATUS.value_counts().items()},
            "by_organic_confidence": {k: int(v) for k, v in g.ORGANIC_VIEWS_CONFIDENCE.value_counts().items()},
            "boosted_with_organic_range": round(float(boosted.ORGANIC_VIEWS_LOW.notna().mean()), 3) if len(boosted) else None,
            "model_versions": {k: int(v) for k, v in g.MODEL_VERSION.value_counts().items()},
            "range_checks": {"low_above_high": int((ranged.ORGANIC_VIEWS_LOW > ranged.ORGANIC_VIEWS_HIGH).sum()),
                             "high_above_public": int((ranged.ORGANIC_VIEWS_HIGH > ranged.VIEWS_PUBLIC_LATEST + 0.5).sum())}}
    return out


def run_checks(t, out, prev=None, expected_version="v2.3"):
    """The five checks in docs/DEPLOY.md section 3, recorded so 'every check passed' has a source."""
    key = ["POST_SCRAPER_REFERENCE_KEY", "POST_PLATFORM"]
    r = t.dropna(subset=["ORGANIC_VIEWS_LOW"])
    order_bad = int(((r.ORGANIC_VIEWS_LOW > r.ORGANIC_VIEWS_EST) | (r.ORGANIC_VIEWS_EST > r.ORGANIC_VIEWS_HIGH)
                     | (r.ORGANIC_VIEWS_HIGH > r.VIEWS_PUBLIC_LATEST + 0.5)).sum())
    scored = t.dropna(subset=["MODEL_VERSION"])
    c = {"1_one_row_per_post": {"duplicate_keys": int(t.duplicated(key).sum())},
         "2_action_and_reason": {"missing_action": int(t.REPORTING_ACTION.isna().sum()),
                                 "missing_reason": int(t.REPORTING_REASON.isna().sum())},
         "3_range_order": {"rows_with_range": int(len(r)), "rows_out_of_order": order_bad},
         "5_model_version": {"scored_rows": int(len(scored)),
                             "other_version": int((~scored.MODEL_VERSION.str.contains(f"_{expected_version} ", regex=False)).sum())}}
    ok = [c["1_one_row_per_post"]["duplicate_keys"] == 0, c["2_action_and_reason"]["missing_action"] == 0,
          c["2_action_and_reason"]["missing_reason"] == 0, order_bad == 0, c["5_model_version"]["other_version"] == 0]
    if prev is None:
        c["4_action_shares_vs_last_run"] = {"status": "not run: no earlier run to compare with"}
    else:
        moves = {f"{pf}/{k}": round(abs(v["post_share"] - prev["platforms"].get(pf, {}).get("by_action", {}).get(k, {}).get("post_share", 0)) * 100, 1)
                 for pf, p in out["platforms"].items() for k, v in p["by_action"].items()}
        worst = max(moves.values()) if moves else 0.0
        c["4_action_shares_vs_last_run"] = {"previous_run": prev.get("run_date"), "largest_move_points": worst}
        ok.append(worst <= 10)
    c["all_run_checks_passed"] = bool(all(ok))
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--scope", required=True)
    ap.add_argument("--out", default="results/pipeline_run_summary.json")
    ap.add_argument("--prev", default=None, help="summary JSON of the last run, for check 4 (share moves)")
    a = ap.parse_args()
    t = pd.read_csv(a.path)
    out = summarize(t, a.scope)
    out["checks"] = run_checks(t, out, json.load(open(a.prev)) if a.prev else None)
    json.dump(out, open(a.out, "w"), indent=1)
    print("checks:", json.dumps(out["checks"]))
    for pf, p in out["platforms"].items():
        print(pf, {k: (v["post_share"], v["public_view_share"]) for k, v in p["by_action"].items()})


if __name__ == "__main__":
    main()
