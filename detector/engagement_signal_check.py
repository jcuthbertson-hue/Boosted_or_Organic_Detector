"""Engagement per view as a second signal for reach-flagged posts (descriptive; no rule, no cut-off).

Looked at on 2026-12-20, after the reach-flag check, because a test campaign's 2 reach-flagged TikTok posts had an
engagement rate about 50 times below their account's usual rate. Question: do recorded boosts get fewer engagements per
view than posts with no paid record, and how often does a post with no paid record sit far below its creator's usual rate?
Set: fresh-2 (published 2026-09-25 or later), labels at day 30 (P = paid record, N = no paid record), all clients.
ER = (likes + comments + shares at day 30) / views at day 30. Writes counts and medians only.

  python3 -m detector.engagement_signal_check --data data/fresh2 --date 2026-12-20
"""
import argparse
import json

import numpy as np
import pandas as pd

from detector.features_v2 import load
from detector.fresh2_eval import FRESH2_FROM

CUTS = [0.25, 0.1, 0.03]


def creator_ratios(n):
    """Each N post's ER / median ER of the same creator's other N posts (creators with 4 or more N posts)."""
    out = []
    for _, s in n.groupby("creator").er:
        if len(s) >= 4:
            for i, v in s.items():
                m = s.drop(i).median()
                if m > 0:
                    out.append(v / m)
    return pd.Series(out, dtype=float)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/fresh2")
    ap.add_argument("--date", required=True)
    a = ap.parse_args()
    f = lambda x: f"{a.data}/{x}"
    d = load(f("v2_raw.psv"), extra=f("v2_extra.psv"), optin_fix=True, stale=f("optin_staleness.psv"),
             horizon_followers=f("v2_followers.psv"))
    d = d[(d.pub >= FRESH2_FROM) & d.lab30.isin(["P", "N"])].copy()
    d["er"] = d[["l30", "c30", "s30"]].fillna(0).sum(axis=1).where(d.l30.notna()) / d.v30.where(d.v30 > 0)
    res = {}
    for pf in ("Tiktok", "Instagram"):
        g = d[(d.platform == pf) & d.er.notna()]
        p, n = g[g.lab30 == "P"].er, g[g.lab30 == "N"].er
        r = creator_ratios(g[g.lab30 == "N"])
        res[pf] = {"posts": {"paid_record": int(len(p)), "no_paid_record": int(len(n))},
                   "median_er_pct": {"paid_record": round(100 * float(p.median()), 2),
                                     "no_paid_record": round(100 * float(n.median()), 2)},
                   "er_quartiles_pct": {"paid_record": [round(100 * float(q), 3) for q in p.quantile([.25, .5, .75])],
                                        "no_paid_record": [round(100 * float(q), 2) for q in n.quantile([.25, .5, .75])]},
                   "no_paid_record_vs_own_creator": {
                       "posts_with_a_creator_base": int(len(r)),
                       **{f"below_{c}x_creator_median": {"posts": int((r < c).sum()), "share": round(float((r < c).mean()), 4)}
                          for c in CUTS}}}
    out = {"check": "engagement per view as a second signal (descriptive)", "date": a.date,
           "set": "fresh-2 (published 2026-09-25 or later), labels at day 30, all clients",
           "basis": "ER = (likes + comments + shares at day 30) / views at day 30",
           "looked_at": "after the reach-flag check; no rule was written before, so no cut-off is set from this",
           "platforms": res,
           "note": "posts with no paid record include boosts with no record, so their low-ER share is likely an upper bound "
                   "for organic posts. A low ER supports a boost; it does not prove one."}
    path = f"results/engagement_signal_check_{a.date}.json"
    json.dump(out, open(path, "w"), indent=1)
    print(json.dumps(out, indent=1))
    print("wrote", path)


if __name__ == "__main__":
    main()
