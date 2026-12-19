"""Watch-time check of TikTok false alarms (rule in docs/IMPROVEMENT_PLAN.md, written before the numbers).

Watch share = average view duration / video length (sql/18_tiktok_watch_time.sql, saved as data/fresh2/watch_time.psv).
Groups on the fresh-2 wider check, v2.3, day 30: paid flagged, organic clear, false alarms. The cut that best splits
paid flagged from organic clear is found on each reading; then the share of false alarms on the paid side is read.
Writes results/watch_time_check_<date>.json with counts and medians only (no post ids or client ids).

  python3 -m detector.watch_time_check --data data/fresh2 --date 2026-12-19
"""
import argparse
import json

import numpy as np
import pandas as pd

from detector.features_v2 import followers_at, load
from detector.fresh2_eval import SETS, score_set

H, PF, VERSION = 30, "Tiktok", "v2.3"


def best_cut(paid, organic):
    """Cut with the largest sensitivity + specificity; paid on the side of the lower median."""
    low = np.median(paid) <= np.median(organic)
    best = None
    for c in np.unique(np.concatenate([paid, organic])):
        tpr = np.mean(paid < c) if low else np.mean(paid > c)
        tnr = np.mean(organic >= c) if low else np.mean(organic <= c)
        if best is None or tpr + tnr > best[1] + best[2]:
            best = (float(c), float(tpr), float(tnr))
    c, tpr, tnr = best
    return {"cut": round(c, 4), "paid_side": "below" if low else "above", "sensitivity": round(tpr, 3),
            "specificity": round(tnr, 3), "balanced_accuracy": round((tpr + tnr) / 2, 3)}


def reading(g):
    groups = {"paid_flagged": g.flag & (g.y == 1), "organic_clear": ~g.flag & (g.y == 0), "false_alarms": g.flag & (g.y == 0)}
    has = g.share.notna()
    out = {"posts": {k: int(m.sum()) for k, m in groups.items()},
           "posts_with_watch_share": {k: int((m & has).sum()) for k, m in groups.items()},
           "median_watch_share": {k: (round(float(g.share[m & has].median()), 3) if (m & has).any() else None)
                                  for k, m in groups.items()},
           "median_seconds_watched": {k: (float(g.avd[m & has].median()) if (m & has).any() else None)
                                      for k, m in groups.items()}}
    p, o, f = (g.share[groups[k] & has].to_numpy() for k in ("paid_flagged", "organic_clear", "false_alarms"))
    if len(p) == 0 or len(o) == 0:
        out["result"] = "unclear: a reference group has no watch share"
        return out
    cut = best_cut(p, o)
    out["cut"] = cut
    side = (f < cut["cut"]) if cut["paid_side"] == "below" else (f > cut["cut"])
    out["false_alarms_on_paid_side"] = {"count": int(side.sum()), "of": int(len(f)),
                                        "share": round(float(side.mean()), 3) if len(f) else None}
    if cut["balanced_accuracy"] < 0.70:
        out["result"] = "unclear: watch share does not split paid from organic"
    elif len(f) < 20:
        out["result"] = "unclear: too few false alarms with a watch share"
    elif side.mean() >= 0.70:
        out["result"] = "supports boosts our data misses"
    elif side.mean() <= 0.30:
        out["result"] = "supports real false alarms"
    else:
        out["result"] = "mixed"
    return out


def reach_check(g):
    """Confound: do organic posts with high reach also get short watches? (looked at after the result)"""
    oc = g[~g.flag & (g.y == 0) & g.share.notna()]
    fa = g[g.flag & (g.y == 0) & g.share.notna()]
    hi = oc[oc.vpf >= 0.5]
    return {"question": "do high-reach organic posts also get short watches? (all clients, posts with a watch share)",
            "organic_clear_views_per_follower_day30": {"median": round(float(oc.vpf.median()), 2),
                                                       "p99": round(float(oc.vpf.quantile(0.99)), 2),
                                                       "max": round(float(oc.vpf.max()), 2)},
            "false_alarms_views_per_follower_day30_median": round(float(fa.vpf.median()), 2),
            "organic_clear_at_least_half_followers": {"posts": int(len(hi)),
                                                      "median_watch_share": round(float(hi.share.median()), 3)},
            "organic_clear_at_least_5x_followers": int((oc.vpf >= 5).sum()),
            "spearman_watch_share_vs_reach_organic_clear": round(float(oc[["share", "vpf"]].corr("spearman").iloc[0, 1]), 3),
            "reading": "among organic posts, higher reach goes with longer watches, not shorter; but no confirmed organic "
                       "post reaches the false alarms' reach, so a viral organic post at that reach cannot be ruled out"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/fresh2")
    ap.add_argument("--date", required=True)
    a = ap.parse_args()
    f = lambda n: f"{a.data}/{n}"
    d = load(f("v2_raw.psv"), extra=f("v2_extra.psv"), optin_fix=True, stale=f("optin_staleness.psv"),
             horizon_followers=f("v2_followers.psv"))
    g = score_set(d, SETS[VERSION], H, PF).join(d[["client"]], how="left")
    g["vpf"] = d.loc[g.index, f"v{H}"].astype(float) / followers_at(d, H).loc[g.index].astype(float).where(lambda x: x > 0)
    g["flag"] = g.p >= g.thr
    w = pd.read_csv(f("watch_time.psv"), sep="|", dtype={"psrk": str})
    w["share"] = w.avd / w.len
    g = g.merge(w[["psrk", "avd", "share"]], on="psrk", how="left")
    fa_by_client = g[g.flag & (g.y == 0)].client.value_counts()
    top = g.client == fa_by_client.index[0]
    main_r, second = reading(g[top]), reading(g)
    both = {main_r["result"], second["result"]}
    if len(both) == 1:
        overall = main_r["result"]
    elif any(r.startswith("unclear") for r in both):
        overall = main_r["result"] + " (main reading); all clients: " + second["result"]
    else:
        overall = "mixed: the two readings disagree"
    out = {"check": "watch-time check of TikTok false alarms", "date": a.date, "version": VERSION, "horizon_days": H,
           "set": "fresh-2 wider check (published 2026-09-25 or later)",
           "rule": "docs/IMPROVEMENT_PLAN.md, 'Watch-time check of TikTok false alarms' (written before the numbers)",
           "signal": "watch share = average view duration / video length, latest observation (sql/18_tiktok_watch_time.sql)",
           "wider_check_false_alarms": int((g.flag & (g.y == 0)).sum()), "top_client_false_alarms": int(fa_by_client.iloc[0]),
           "main_reading_client_with_most_false_alarms": main_r, "second_reading_all_clients": second,
           "result": overall,
           "looked_at_after_the_result": reach_check(g),
           "note": "evidence, not proof: a viral organic post can also be watched briefly. The TikTok caveat stays "
                   "UNVERIFIED until the paid team's blind check; no model change is made on this."}
    path = f"results/watch_time_check_{a.date}.json"
    json.dump(out, open(path, "w"), indent=1)
    print(json.dumps(out, indent=1))
    print("wrote", path)


if __name__ == "__main__":
    main()
