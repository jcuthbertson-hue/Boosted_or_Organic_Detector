"""Monthly accuracy check of the models the daily run uses, on posts whose paid labels have settled.

Why a window: paid links arrive weeks late (results/rebuild_check.json: the same fresh-2 TikTok posts had 10 paid labels
in October and 27 in December). Scoring young posts grades the model against an incomplete answer key.
Window: posts published 60-120 days before the data date, and not before 2026-09-25 (earlier posts are train data or
the closed locked test). Model: the day-30 model the pipeline prefers (pipeline/run_daily.py V2_MODELS).
Alert: precision or recall more than 10 points below the clean fresh-2 day-30 result for the same model version, or too
few paid posts to judge. Writes results/accuracy_check_<data-date>.json (aggregates only).

  python3 -m detector.accuracy_check --data data --data-date 2026-12-19
"""
import argparse
import json
import os

import joblib
import pandas as pd

from detector.features_v2 import load
from detector.fresh2_eval import FRESH2_FROM, score_set
from detector.train_v2 import evaluate
from pipeline.run_daily import V2_MODELS

MIN_AGE, MAX_AGE, H = 60, 120, 30
DROP_ALERT = 0.10
MIN_PAID = 20
BASELINE = "results/fresh2_eval_day30_all.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--data-date", required=True)
    a = ap.parse_args()
    f = lambda n: os.path.join(a.data, n)
    d = load(f("v2_raw.psv"), extra=f("v2_extra.psv"), optin_fix=True, stale=f("optin_staleness.psv"),
             horizon_followers=f("v2_followers.psv"))
    day = pd.Timestamp(a.data_date)
    lo, hi = max(day - pd.Timedelta(days=MAX_AGE), FRESH2_FROM), day - pd.Timedelta(days=MIN_AGE)
    base = json.load(open(BASELINE))["sets"] if os.path.exists(BASELINE) else {}
    out = {"data_date": a.data_date, "published": [str(lo.date()), str(hi.date())], "horizon_days": H, "platforms": {}}
    for pf in ("Instagram", "Tiktok"):
        prefix = next((p for p in V2_MODELS[pf] if os.path.exists(f"{p}_{pf.lower()}_h{H}.joblib")), None)
        if prefix is None:
            out["platforms"][pf] = {"status": "no model file"}
            continue
        version = joblib.load(f"{prefix}_{pf.lower()}_h{H}.joblib").get("version")
        g = score_set(d, prefix, H, pf, pub_to=hi)
        g = g[g.pub >= lo] if g is not None else None
        if g is None or g.y.nunique() < 2:
            out["platforms"][pf] = {"model": version, "status": "not enough labeled posts in the window"}
            continue
        m = evaluate(g.y.values, g.p.values, float(g.thr.iloc[0]), g)
        r = {"model": version, "posts": m["n"], "paid": m["n_pos"], "precision": round(m["precision"], 3),
             "recall": round(m["recall"], 3), "f1": round(m["f1"], 3),
             "precision_ci95": [round(x, 3) for x in m["ci95"]["precision"]],
             "recall_ci95": [round(x, 3) for x in m["ci95"]["recall"]]}
        b = base.get(version, {}).get("metrics", {}).get(f"{pf}_h{H}")
        alerts = []
        if m["n_pos"] < MIN_PAID:
            alerts.append(f"only {m['n_pos']} paid posts: too few to judge")
        if b:
            r["baseline"] = {"precision": round(b["precision"], 3), "recall": round(b["recall"], 3), "source": BASELINE}
            for k in ("precision", "recall"):
                if m[k] < b[k] - DROP_ALERT:
                    alerts.append(f"{k} {m[k]:.0%} is more than {DROP_ALERT:.0%} below the clean test ({b[k]:.0%})")
        r["alerts"], r["status"] = alerts, ("ALERT" if alerts else "OK")
        out["platforms"][pf] = r
    path = f"results/accuracy_check_{a.data_date}.json"
    json.dump(out, open(path, "w"), indent=1)
    for pf, r in out["platforms"].items():
        print(pf, r.get("status"), {k: r.get(k) for k in ("model", "posts", "paid", "precision", "recall")}, r.get("alerts", ""))
    print("wrote", path)


if __name__ == "__main__":
    main()
