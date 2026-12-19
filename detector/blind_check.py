"""Score the paid team's blind check of TikTok "paid" calls (rule written in docs/IMPROVEMENT_PLAN.md before answers).

The paid team gets 40 TikTok posts from the client with most false alarms, shuffled, with no group shown:
20 false alarms (model said paid, no paid record), 10 confirmed paid (ad-linked) and 10 organic (model said organic).
They answer "Yes / No / Not sure" to "Was this post boosted or promoted?". The answer key stays private.

  python3 -m detector.blind_check --answers <filled sheet>.csv --key <private key>.csv --date 2026-12-xx

Writes results/blind_check_<date>.json with counts only (no post ids, URLs, handles or client names).
"""
import argparse
import json

import pandas as pd

ANSWER_COL = "Boosted or promoted? (Yes / No / Not sure)"
HOW_COL = "If yes: how? (Spark Ad / Smart+ / TikTok Promote / other)"
GROUPS = {"FA": "false_alarms", "TP": "confirmed_paid_controls", "TN": "organic_controls"}
# Wider check, v2.3 day 30 (results/false_alarms_v2_3_day30.json): 217 TikTok posts flagged, 63 of them false alarms.
FLAGGED, FALSE_ALARMS = 217, 63


def norm(a):
    a = str(a).strip().lower() if pd.notna(a) else ""
    return "yes" if a.startswith("y") else "no" if a.startswith("n") and not a.startswith("not") else \
        "not_sure" if a.startswith("not") or a in ("?", "unsure", "unknown") else "blank"


def score(ans, key):
    j = key.merge(ans, left_on="check_id", right_on="Check ID", how="left")
    j["a"] = j[ANSWER_COL].map(norm)
    out = {"posts": int(len(j)), "answered": int((j.a != "blank").sum()), "groups": {}}
    for g, name in GROUPS.items():
        s = j[j.grp == g]
        out["groups"][name] = {"posts": int(len(s)), **{k: int((s.a == k).sum()) for k in ("yes", "no", "not_sure", "blank")}}
        if g == "FA" and HOW_COL in s:
            out["groups"][name]["how_if_yes"] = {str(k): int(v) for k, v in s[s.a == "yes"][HOW_COL].fillna("not given").value_counts().items()}
    fa, tp, tn = (out["groups"][GROUPS[g]] for g in ("FA", "TP", "TN"))
    out["method_check"] = {"known_paid_marked_yes": tp["yes"], "needed": 8, "passed": tp["yes"] >= 8,
                           "known_organic_marked_yes": tn["yes"], "organic_flag": tn["yes"] > 2}
    if out["answered"] < out["posts"]:
        verdict = "incomplete: not every post has an answer"
    elif not out["method_check"]["passed"]:
        verdict = "inconclusive: the lookup found fewer than 8 of the 10 known boosts"
    elif fa["not_sure"] > 5:
        verdict = "inconclusive: more than 5 of the 20 false alarms are 'Not sure'"
    elif fa["yes"] >= 14:
        verdict = "mostly boosts our data misses: add the route named in 'how' as a label source, then re-label and re-test"
    elif fa["yes"] <= 6:
        verdict = "mostly organic hits: the model over-flags viral organic TikTok posts; keep the caveat and add a viral-hit rule"
    else:
        verdict = "mixed: report both shares; neither reading holds alone"
    out["verdict"] = verdict
    if out["method_check"]["passed"] and fa["posts"]:
        share = fa["yes"] / fa["posts"]
        out["estimate_tiktok_precision_if_share_holds"] = {
            "value": round((FLAGGED - FALSE_ALARMS + share * FALSE_ALARMS) / FLAGGED, 3),
            "basis": f"(flagged {FLAGGED} - false alarms {FALSE_ALARMS} + {fa['yes']}/{fa['posts']} x {FALSE_ALARMS}) / {FLAGGED}; "
                     "assumes the sampled share holds for all 63 false alarms (estimate, wider check, v2.3 day 30)"}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--answers", required=True, help="the filled sheet, exported as CSV")
    ap.add_argument("--key", required=True, help="private answer key: check_id, grp (FA / TP / TN)")
    ap.add_argument("--date", required=True, help="date the answers came back")
    a = ap.parse_args()
    out = {"check": "paid team blind check of TikTok 'paid' calls for the client with most false alarms",
           "answers_date": a.date, "rule": "docs/IMPROVEMENT_PLAN.md, 'Blind check by the paid team' (written before answers)",
           **score(pd.read_csv(a.answers, dtype=str), pd.read_csv(a.key, dtype=str))}
    path = f"results/blind_check_{a.date}.json"
    json.dump(out, open(path, "w"), indent=1)
    print(json.dumps(out, indent=1))
    print("wrote", path)


if __name__ == "__main__":
    main()
