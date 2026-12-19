"""Rebuild check: can the models be rebuilt from a new warehouse pull, and how much did the warehouse change?

Compares the October 2026 fit record (results/model_v2_2_report.json, model_v2_3_report.json) with a refit of the same
recipes on a new pull (results/refit_<date>/), and the October fresh-2 day-14 look with a re-score of the same posts.
Also measures label lag: the share of posts with paid evidence by publish month in the new pull.
Writes results/rebuild_check.json (aggregates only).

  python3 -m detector.rebuild_check --refit results/refit_2026-12-19 --data data --data-date 2026-12-19
"""
import argparse
import json
import os

import pandas as pd

from detector.features_v2 import load


def train_drift(old_path, new_path):
    old, new = json.load(open(old_path))["models"], json.load(open(new_path))["models"]
    out = {}
    for k in sorted(old):
        o, n = old[k], new[k]
        out[k] = {"train_posts": [o["train"]["n"], n["train"]["n"]], "train_paid": [o["train"]["n_pos"], n["train"]["n_pos"]],
                  "threshold": [o["threshold"], n["threshold"]], "model": [o["model"], n["model"]],
                  "cv_pr_auc": [round(o["train"]["cv_pr_auc"], 4), round(n["train"]["cv_pr_auc"], 4)]}
    return out


def same_posts(oct_path, dec_path, name="v2.2"):
    o, d = json.load(open(oct_path))["sets"][name], json.load(open(dec_path))["sets"][name]
    out = {}
    for k, m in o["metrics"].items():
        if k in d["metrics"]:
            pf = k.split("_")[0]
            out[k] = {"posts": [m["n"], d["metrics"][k]["n"]], "paid": [m["n_pos"], d["metrics"][k]["n_pos"]],
                      "tagged": [o["targets"][pf]["tagged_posts"], d["targets"][pf]["tagged_posts"]],
                      "precision": [round(m["precision"], 3), round(d["metrics"][k]["precision"], 3)],
                      "recall": [round(m["recall"], 3), round(d["metrics"][k]["recall"], 3)]}
    return out


def label_lag(data_dir, since="2026-06-01"):
    f = lambda n: os.path.join(data_dir, n)
    d = load(f("v2_raw.psv"), extra=f("v2_extra.psv"), optin_fix=True, stale=f("optin_staleness.psv"),
             horizon_followers=f("v2_followers.psv"))
    d = d[d.pub >= since].assign(month=lambda x: x.pub.dt.strftime("%Y-%m"))
    out = {}
    for pf, g in d.groupby("platform"):
        out[pf] = {m: {"posts": int(len(x)), "ad_evidence_share": round(float(x.spend_day.notna().mean()), 3),
                       "tag_share": round(float((x.tag == 1).mean()), 3),
                       "labeled_day14_share": round(float(x.lab14.isin(["P", "N"]).mean()), 3)}
                   for m, x in g.groupby("month")}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refit", default="results/refit_2026-12-19")
    ap.add_argument("--data", default="data")
    ap.add_argument("--data-date", required=True)
    a = ap.parse_args()
    out = {"data_date": a.data_date, "note": "pairs are [October 2026 record, new pull]",
           "findings": [
               "Train posts (published before 2026-07-01) changed in the warehouse after October: late paid links add "
               "paid labels and make more posts labelable, so an exact rebuild from a new pull is not possible.",
               "TikTok day-30 v2.2: October picked hgb leaves=31 from an exact cross-validation tie, before the fixed "
               "tie-break (commit f7ebe05); the rebuild picks leaves=15 by that rule.",
               "Thresholds are re-chosen on train cross-validation, so they move with the train data."],
           "train_drift": {v: train_drift(f"results/model_v{v}_report.json", f"{a.refit}/model_v{v}_report.json")
                           for v in ("2_2", "2_3")},
           "fresh2_same_posts_day14": same_posts("results/fresh2_eval.json", "results/fresh2_eval_day14_rescore.json"),
           "evidence_by_publish_month": label_lag(a.data)}
    json.dump(out, open("results/rebuild_check.json", "w"), indent=1)
    for k, v in out["train_drift"]["2_2"].items():
        print("v2.2", k, v)
    for k, v in out["fresh2_same_posts_day14"].items():
        print("fresh-2 day 14", k, v)


if __name__ == "__main__":
    main()
