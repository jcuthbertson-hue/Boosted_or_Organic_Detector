"""Reach-flag check (rule in docs/IMPROVEMENT_PLAN.md, 'Reach-flag check', written before the numbers).

The vn-boosted-post-check skill flags a post with no paid evidence when its views are 5x its followers or more.
This tests that line, unchanged, on both platforms: fresh-2 wider check, v2.3, day 30, all clients.
Groups: paid (paid label), organic clear (organic label, model not paid), false alarms (organic label, model paid).
Writes results/reach_flag_check_<date>.json with counts and shares only (no post ids or client ids).

  python3 -m detector.reach_flag_check --data data/fresh2 --date 2026-12-20
"""
import argparse
import json

from detector.features_v2 import followers_at, load
from detector.fresh2_eval import SETS, score_set

H, VERSION, LINE, MAX_ORGANIC_SHARE, MIN_ORGANIC = 30, "v2.3", 5.0, 0.01, 100


def platform_result(g):
    groups = {"paid": g.y == 1, "organic_clear": (g.y == 0) & ~g.flag, "false_alarms": (g.y == 0) & g.flag}
    has = g.vpf.notna()
    out = {"posts_with_followers": {k: int((m & has).sum()) for k, m in groups.items()},
           "posts_without_followers": {k: int((m & ~has).sum()) for k, m in groups.items()}}
    at = {k: g.vpf[m & has] for k, m in groups.items()}
    out["at_5x_or_more"] = {k: int((v >= LINE).sum()) for k, v in at.items()}
    out["share_at_5x_or_more"] = {k: (round(float((v >= LINE).mean()), 4) if len(v) else None) for k, v in at.items()}
    out["views_per_follower"] = {k: ({"median": round(float(v.median()), 2), "p99": round(float(v.quantile(0.99)), 2),
                                      "max": round(float(v.max()), 2)} if len(v) else None) for k, v in at.items()}
    n_org, share_org = len(at["organic_clear"]), out["share_at_5x_or_more"]["organic_clear"]
    if n_org < MIN_ORGANIC:
        out["result"] = "unclear: too few"
    elif share_org <= MAX_ORGANIC_SHARE:
        out["result"] = "the 5x line holds"
    else:
        out["result"] = "the 5x line flags organic posts too often"
    # What the flag would add in Mode E (no model): posts with no paid evidence at 5x or more, by model call.
    no_ev = (g.y == 0) & has & (g.vpf >= LINE)
    out["no_evidence_posts_flagged"] = {"total": int(no_ev.sum()), "model_paid": int((no_ev & g.flag).sum()),
                                        "model_not_paid": int((no_ev & ~g.flag).sum())}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/fresh2")
    ap.add_argument("--date", required=True)
    a = ap.parse_args()
    f = lambda n: f"{a.data}/{n}"
    d = load(f("v2_raw.psv"), extra=f("v2_extra.psv"), optin_fix=True, stale=f("optin_staleness.psv"),
             horizon_followers=f("v2_followers.psv"))
    res = {}
    for pf in ("Instagram", "Tiktok"):
        g = score_set(d, SETS[VERSION], H, pf)
        g["vpf"] = d.loc[g.index, f"v{H}"].astype(float) / followers_at(d, H).loc[g.index].astype(float).where(lambda x: x > 0)
        g["flag"] = g.p >= g.thr
        res[pf] = platform_result(g)
    out = {"check": "reach-flag check (views at 5x followers or more)", "date": a.date, "version": VERSION,
           "horizon_days": H, "set": "fresh-2 wider check (published 2026-09-25 or later), all clients",
           "rule": "docs/IMPROVEMENT_PLAN.md, 'Reach-flag check' (written before the numbers)",
           "basis": "views at day 30 / followers at day 30; posts with no follower count left out",
           "line": LINE, "platforms": res,
           "note": "the share of paid posts at 5x or more is the share of recorded boosts the flag would catch; it says "
                   "nothing certain about boosts with no record. The 5x line does not change on this result."}
    path = f"results/reach_flag_check_{a.date}.json"
    json.dump(out, open(path, "w"), indent=1)
    print(json.dumps(out, indent=1))
    print("wrote", path)


if __name__ == "__main__":
    main()
