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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--scope", required=True)
    ap.add_argument("--out", default="results/pipeline_run_summary.json")
    a = ap.parse_args()
    t = pd.read_csv(a.path)
    out = summarize(t, a.scope)
    json.dump(out, open(a.out, "w"), indent=1)
    for pf, p in out["platforms"].items():
        print(pf, {k: (v["post_share"], v["public_view_share"]) for k, v in p["by_action"].items()})


if __name__ == "__main__":
    main()
