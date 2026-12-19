"""Where the model's wrong "paid" calls come from, on the fresh-2 wider check (aggregates only, no client ids).

Read after the plan amendment 6 decision; nothing here changes a model. Writes results/false_alarms_<version>_day<H>.json.
"Views / followers" = public views at the model day / followers known at the model day (median per group).

  python3 -m detector.false_alarm_check --data data/fresh2 --version v2.3 --horizon 30
"""
import argparse
import json

import numpy as np
import pandas as pd

from detector.features_v2 import followers_at, load
from detector.fresh2_eval import SETS, score_set


def summary(g, H):
    flag = g.p >= g.thr
    fa = flag & (g.y == 0)
    out = {"posts": int(len(g)), "paid": int(g.y.sum()), "flagged": int(flag.sum()), "false_alarms": int(fa.sum()),
           "precision": round(float((flag & (g.y == 1)).sum() / max(flag.sum(), 1)), 3),
           "recall": round(float((flag & (g.y == 1)).sum() / max(g.y.sum(), 1)), 3)}
    by_client = g[fa].client.value_counts()
    out["clients_with_false_alarms"] = int(len(by_client))
    out["false_alarms_top_3_clients"] = [int(v) for v in by_client.head(3)]
    out["top_client_share_of_false_alarms"] = round(float(by_client.iloc[0] / fa.sum()), 3) if fa.any() else None
    if fa.any():
        rest = g[g.client != by_client.index[0]]
        f2 = rest.p >= rest.thr
        out["without_top_client"] = {"posts": int(len(rest)), "paid": int(rest.y.sum()),
                                     "precision": round(float((f2 & (rest.y == 1)).sum() / max(f2.sum(), 1)), 3),
                                     "recall": round(float((f2 & (rest.y == 1)).sum() / max(rest.y.sum(), 1)), 3)}
        top = g.client == by_client.index[0]
        out["top_client_posts"] = int(top.sum())
        out["top_client_paid_labels"] = int(g[top].y.sum())
    vtf = g.views / g.followers.where(g.followers > 0)
    groups = {"false_alarms": fa, "true_paid_flagged": flag & (g.y == 1), "paid_all": g.y == 1, "organic_all": g.y == 0,
              "organic_not_flagged": ~flag & (g.y == 0)}
    med = lambda m: round(float(vtf[m].median()), 2) if m.any() else None
    out[f"median_views_per_follower_day{H}"] = {k: med(m) for k, m in groups.items()}
    if fa.any():
        top = g.client == by_client.index[0]
        out[f"top_client_median_views_per_follower_day{H}"] = {
            "false_alarms": med(fa & top), "true_paid_flagged": med(flag & (g.y == 1) & top),
            "organic_not_flagged": med(~flag & (g.y == 0) & top)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/fresh2")
    ap.add_argument("--version", default="v2.3", choices=sorted(SETS))
    ap.add_argument("--horizon", type=int, default=30)
    a = ap.parse_args()
    f = lambda n: f"{a.data}/{n}"
    d = load(f("v2_raw.psv"), extra=f("v2_extra.psv"), optin_fix=True, stale=f("optin_staleness.psv"),
             horizon_followers=f("v2_followers.psv"))
    H = a.horizon
    out = {"version": a.version, "horizon_days": H, "set": "fresh-2 wider check (every eligible post published 2026-09-25 or later)",
           "note": "read after the decision; no model change is made on it. Client ids are never written.", "platforms": {}}
    for pf in ("Tiktok", "Instagram"):
        g = score_set(d, SETS[a.version], H, pf)
        if g is None:
            continue
        g = g.join(d[["client"]], how="left")
        g["views"] = d.loc[g.index, f"v{H}"].astype(float)
        g["followers"] = followers_at(d, H).loc[g.index].astype(float)
        out["platforms"][pf] = summary(g, H)
    path = f"results/false_alarms_{a.version.replace('.', '_')}_day{H}.json"
    json.dump(out, open(path, "w"), indent=1)
    print(json.dumps(out, indent=1))
    print("wrote", path)


if __name__ == "__main__":
    main()
