"""Daily paid classification run. The offline path has run end to end (2026-12-19: 9,570 posts, about 30 seconds;
tests/test_pipeline.py). The Snowflake read/write path has NOT been run yet: see docs/DEPLOY.md. Inside Snowflake, the
same steps run as a stored procedure (pipeline/snowflake_proc.py, sql/17_snowflake_daily_task.sql).

Steps
  1. sql/05_boost_flags.sql                 evidence tier + organic-estimate inputs, every IG / TikTok campaign post
  2. sql/11, sql/12, sql/14                 public features at day 14 / 30 / 60 (model v2; sql/02 for --model v1)
  3. model score for NO_PAID_EVIDENCE posts  (models/boost_detector_v2_3_* from detector/train_v2.py; V2_MODELS order)
  4. organic estimate                       (reconcile/estimate.py); posts with no start date get their pre-boost read
                                            from the jump in the daily public views (sql/15 + reconcile/boost_start.py)
  5. PAID_STATUS, REPORTING_ACTION and the organic range, then stage + MERGE into
     {{TARGET_SCHEMA}}.PAID_CLASSIFICATION__POST (sql/09)

Offline (default): read step 1, 2 and sql/15 outputs from files, write outputs/paid_classification_<date>.csv
(git-ignored).
  python3 -m pipeline.run_daily --flags data/flags.csv --series data/view_series.psv
Snowflake: pip install "snowflake-connector-python[pandas]"; set SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER, SNOWFLAKE_ROLE,
SNOWFLAKE_WAREHOUSE and SNOWFLAKE_PASSWORD (or SNOWFLAKE_PRIVATE_KEY_PATH).
  python3 -m pipeline.run_daily --snowflake [--target-schema DB.SCHEMA]   (no --target-schema = read only, CSV out)
"""
import argparse
import datetime as dt
import os
import tempfile

import joblib
import numpy as np
import pandas as pd

from detector.features import COLS, FEATURES, build, load
from reconcile.boost_start import detect_all, load_series
from reconcile.estimate import estimate, load_curves

STATUS = {"CONFIRMED_PAID_TAG": "PAID_CONFIRMED", "CONFIRMED_AD_LINK": "PAID_CONFIRMED",
          "MEASURED_OPTIN_GAP": "PAID_MEASURED", "MEASURED_SOCAPI_GAP": "PAID_MEASURED",
          "LOGGED_PAID_DATE_ONLY": "PAID_LOGGED"}
PAID = {"PAID_CONFIRMED", "PAID_MEASURED", "PAID_LOGGED", "PAID_PREDICTED"}
MODEL_VERSION = "boost_detector_v1 (train < 2026-07-01)"
# preference order per platform: v2.3 (passed more targets than v2.2 on the fresh-2 day-30 check, plan amendment 6),
# then v2.2 (followers known at the horizon, amendment 5), then v2.1 (Instagram labels corrected for stale opt-in,
# amendment 4), then v2
V2_MODELS = {"Tiktok": ["models/boost_detector_v2_3", "models/boost_detector_v2_2", "models/boost_detector_v2"],
             "Instagram": ["models/boost_detector_v2_3", "models/boost_detector_v2_2", "models/boost_detector_v2_1",
                           "models/boost_detector_v2"]}
HF_VERSIONS = {"v2.2", "v2.3"}     # trained on sql/14 followers known at the horizon
OPTIN_ORGANIC = 0.90     # Instagram: opt-in organic views >= 90% of public views = measured organic (same cut as the N label)


def score(features):
    """Model score per post. features = sql/02 output, already passed through detector.features.build."""
    out = []
    for platform in ["Tiktok", "Instagram"]:
        path = f"models/boost_detector_{platform.lower()}.joblib"
        g = features[(features.platform == platform) & (features.v30 > 0) & (features.followers > 0)].copy()
        if g.empty or not os.path.exists(path):
            continue
        bundle = joblib.load(path)
        g["model_score"] = bundle["model"].predict_proba(g[FEATURES])[:, 1]
        g["model_threshold"] = bundle["threshold"]
        out.append(g[["psrk", "platform", "model_score", "model_threshold"]])
    cols = ["psrk", "platform", "model_score", "model_threshold"]
    return pd.concat(out) if out else pd.DataFrame(columns=cols)


def score_v2(raw, raw_hf=None):
    """Model v2: the longest horizon a post qualifies for wins (day 60, then day 30, then day 14).
    raw = sql/11 (+ sql/12) output loaded with detector.features_v2.load; raw_hf = the same with sql/14 horizon followers,
    used for v2.2 and v2.3 models (they were trained on it). Each saved model names its feature set and version."""
    from detector.train_v2 import features
    out, cache = [], {}
    for H in (60, 30, 14):
        for platform in ["Tiktok", "Instagram"]:
            path = next((f"{pre}_{platform.lower()}_h{H}.joblib" for pre in V2_MODELS[platform]
                         if os.path.exists(f"{pre}_{platform.lower()}_h{H}.joblib")), None)
            if path is None:
                continue
            b = joblib.load(path)
            src = raw_hf if b.get("version") in HF_VERSIONS else raw
            if src is None:
                raise ValueError(f"{path} needs sql/14 horizon followers (--features-v2-followers)")
            key = (H, b.get("feature_set", "base"), id(src))
            if key not in cache:
                cache[key] = features(src, H, key[1])
            X, ok = cache[key]
            m = ok & (src.platform == platform)
            if not m.any():
                continue
            g = src.loc[m, ["psrk", "platform"]].copy()
            g["model_score"] = b["model"].predict_proba(X.loc[m, b["features"]])[:, 1]
            g["model_threshold"] = b["threshold"]
            g["model_horizon"] = H
            g["model_version"] = f'boost_detector_{b.get("version", "v2")} (day {H}, train < {b.get("train_end", "2026-07-01")})'
            out.append(g)
    cols = ["psrk", "platform", "model_score", "model_threshold", "model_horizon", "model_version"]
    if not out:
        return pd.DataFrame(columns=cols)
    s = pd.concat(out).sort_values("model_horizon", ascending=False)
    return s.drop_duplicates(["psrk", "platform"])[cols]


PROVISIONAL_NOTE = "provisional: day-14 Instagram score, checked again at day 30 (the day-14 model misses more boosts)"


def add_model_note_v2(d, raw):
    """Why there is no v2 score; for a day-14 Instagram 'organic' call, that it is provisional until the day-30 score."""
    seen = raw.set_index(["psrk", "platform"])
    key = list(zip(d.psrk, d.platform))
    a_min = pd.Series([seen.a_min.get(k, np.nan) for k in key], index=d.index)
    pub = pd.to_datetime(d.pub, errors="coerce")
    d["model_note"] = np.select(
        [d.model_score.notna(), pub < pd.Timestamp("2025-01-01"), a_min.isna(), d.age_latest < 14, a_min > 10],
        [None, "published before 2025", "no public read in days 0-60", "under 14 days of data", "first public read after day 10"],
        "no public views or followers")
    # Instagram day-14 model: F1 0.80 vs 0.89 at day 30 on the same posts (C4 missed); a 'paid' call is still 88% right,
    # but an 'organic' call can be a boost that has not shown yet. The daily run re-scores the post at day 30.
    hz = d["model_horizon"] if "model_horizon" in d else pd.Series(np.nan, index=d.index)
    prov = (d.platform == "Instagram") & (hz == 14) & (d.paid_status == "ORGANIC_PREDICTED")
    d.loc[prov, "model_note"] = PROVISIONAL_NOTE
    return d


def classify(flags, scores, run_date, series=None):
    known = set(STATUS) | {"NO_PAID_EVIDENCE"}
    bad = ~flags.boost_evidence.isin(known)
    if bad.any():
        raise ValueError(f"unknown boost_evidence values: {sorted(flags.boost_evidence[bad].astype(str).unique())[:5]}")
    d = flags.merge(scores, on=["psrk", "platform"], how="left")
    status = d.boost_evidence.map(STATUS)
    no_ev = d.boost_evidence == "NO_PAID_EVIDENCE"
    status[no_ev & (d.model_score >= d.model_threshold)] = "PAID_PREDICTED"
    status[no_ev & (d.model_score < d.model_threshold)] = "ORGANIC_PREDICTED"
    # measured organic: opt-in shows (almost) all public views are organic, so no boost added views. Beats the model.
    # sql/05 optin_ratio = ratio at the last read where opt-in still updated; older flag files only carry the latest totals
    # sql/05 always has optin_ratio (NULL = no qualifying opt-in read); only flag files older than it fall back to totals
    optin = (pd.to_numeric(d["optin_ratio"], errors="coerce") if "optin_ratio" in d else
             d.views_private_latest / d.views_public_latest.where(d.views_public_latest > 0))
    stale = d["optin_stale"].fillna(False).astype(bool) if "optin_stale" in d else pd.Series(False, index=d.index)
    # stale opt-in only proves organic up to the freeze, so it is not measured organic today (plan amendment 4)
    measured_org = no_ev & (d.platform == "Instagram") & (optin >= OPTIN_ORGANIC) & ~stale
    status[measured_org] = "ORGANIC_MEASURED"
    d["paid_status"] = status.fillna("NOT_SCORED")
    # evidence always wins; the model score is kept on every scored post for comparison, but decides only without evidence
    d["paid_basis"] = np.select([~no_ev | measured_org, d.paid_status.isin(["PAID_PREDICTED", "ORGANIC_PREDICTED"])],
                                ["evidence", "model"], None)
    d["is_paid"] = d.paid_status.map(lambda s: None if s == "NOT_SCORED" else s in PAID)
    d["boosted"] = d.paid_status.isin(PAID)
    no_start = d.boosted & (d["boost_start"].isna() if "boost_start" in d else True)
    if series is not None:      # pre-boost read from the view jump, only for boosted posts with no known start date
        s = series.merge(d.loc[no_start, ["psrk", "platform"]], on=["psrk", "platform"])
        found = detect_all(s, load_curves())
        d = d.merge(found, on=["psrk", "platform"], how="left", validate="one_to_one")
        d.loc[no_start & d.detect_note.isna(), "detect_note"] = "no public reads in the first 90 days"
    e = estimate(d)
    d = pd.concat([d.reset_index(drop=True), e], axis=1)
    d.loc[d.paid_status == "NOT_SCORED", "organic_views_method"] = "public views (no paid record; model could not score)"
    jump = d.organic_views_method == "pre-boost read found from the view jump x organic curve"
    d["preboost_source"] = np.select([d.organic_views_method == "pre-boost public read x organic curve", jump],
                                     ["known start date", "view jump"], None)
    if jump.any():              # the pre-boost read used, and the earliest day the boost can have started
        d.loc[jump, "views_before_first_spend"] = d.views_preboost_detected[jump]
        d.loc[jump, "preboost_age_days"] = d.preboost_age_detected[jump]
        d.loc[jump, "boost_start_detected"] = (pd.to_datetime(d.pub[jump])
                                               + pd.to_timedelta(d.preboost_age_detected[jump] + 1, unit="D"))
    d["paid_views_on_platform_est"] = (d.views_public_latest - d.organic_views_est).where(d.boosted).clip(lower=0)
    if "model_version" in d:            # v2 scoring names the model per post
        d["model_version"] = d.model_version.where(d.model_score.notna(), None)
    else:
        d["model_version"] = np.where(d.model_score.notna(), MODEL_VERSION, None)
    d["run_date"] = run_date
    d["updated_at"] = pd.Timestamp.now(tz="UTC").tz_localize(None)
    return d


# Plain decision per post for organic reporting (docs/USER_GUIDE.md). Boosted posts are trimmed from organic averages
# unless opt-in measures their organic views. Range half-widths come from back-tests against Instagram opt-in truth:
# +-25% held the true organic count for 91% of high-confidence posts (65 posts, known start; results/reconciliation.json)
# and 76% (110 posts, view jump; results/boost_start_eval.json); medium 90% (20) and 78% (73); +-50% held 75% of low (32).
RANGE_PCT = {"measured": 0.0, "high": 0.25, "medium": 0.25, "low": 0.50}
EVIDENCE_WORDS = {"CONFIRMED_PAID_TAG": "post-ID ad tag", "CONFIRMED_AD_LINK": "linked ad", "MEASURED_OPTIN_GAP": "opt-in gap",
                  "MEASURED_SOCAPI_GAP": "SocAPI gap", "LOGGED_PAID_DATE_ONLY": "logged paid date"}
ACTIONS = ["KEEP", "KEEP_ORGANIC_PART", "TRIM", "WAIT", "CHECK"]


def add_reporting_action(d):
    """REPORTING_ACTION: KEEP (no boost: use public views) | KEEP_ORGANIC_PART (boosted, organic measured by opt-in: use
    ORGANIC_VIEWS_EST) | TRIM (boosted, organic not measured: leave out of organic averages) | WAIT (too early to call) |
    CHECK (no paid record and no model score). Adds REPORTING_REASON and the ORGANIC_VIEWS_LOW / HIGH range."""
    d = d.copy()
    status = d.paid_status
    conf = d.organic_views_confidence.fillna("").astype(str)
    note = d["model_note"] if "model_note" in d else pd.Series(None, index=d.index, dtype=object)
    hz = pd.to_numeric(d["model_horizon"], errors="coerce") if "model_horizon" in d else pd.Series(np.nan, index=d.index)
    day = hz.map(lambda h: f"day-{int(h)} " if pd.notna(h) else "")
    boosted = status.isin(PAID)
    provisional = note.eq(PROVISIONAL_NOTE)
    new = status.eq("NOT_SCORED") & (pd.to_numeric(d.age_latest, errors="coerce") < 14)
    ev = d.boost_evidence.map(EVIDENCE_WORDS).where(status != "PAID_PREDICTED", day + "model")
    est, public = d.organic_views_est, d.views_public_latest
    conds = [provisional | new, status.eq("NOT_SCORED"), status.isin(["ORGANIC_MEASURED", "ORGANIC_PREDICTED"]),
             boosted & conf.eq("measured"), boosted]
    d["reporting_action"] = np.select(conds, ["WAIT", "CHECK", "KEEP", "KEEP_ORGANIC_PART", "TRIM"], None)
    reason = pd.Series(None, index=d.index, dtype=object)
    reason[new] = "Under 14 days of data."
    reason[provisional] = "Day-14 Instagram 'organic' call; the day-30 score can still change it."
    chk = d.reporting_action.eq("CHECK")
    reason[chk] = "No paid record and no model score (" + note[chk].fillna("no reason given").astype(str) + "). Decide by hand or leave out."
    reason[d.reporting_action.eq("KEEP") & status.eq("ORGANIC_MEASURED")] = "No boost: opt-in shows 90% or more of views are organic."
    m = d.reporting_action.eq("KEEP") & status.eq("ORGANIC_PREDICTED")
    reason[m] = "No paid record, and the " + day[m] + "model finds no boost."
    m = d.reporting_action.eq("KEEP_ORGANIC_PART")
    reason[m] = "Boosted (" + ev[m] + "); opt-in measures the organic views. Report the organic estimate, not public views."
    m = d.reporting_action.eq("TRIM") & conf.isin(["high", "medium", "low"])
    reason[m] = "Boosted (" + ev[m] + "); organic views are an estimate (" + conf[m] + " confidence). Leave out of organic averages."
    m = d.reporting_action.eq("TRIM") & ~conf.isin(["high", "medium", "low"])
    reason[m] = "Boosted (" + ev[m] + "); organic views cannot be separated. Leave out of organic averages."
    d["reporting_reason"] = reason
    pct = conf.map(RANGE_PCT)
    # pre-boost views are organic, so an estimate built on the pre-boost read never goes below it. Not applied to opt-in
    # based values: opt-in is the measure, and a few posts have opt-in below the pre-boost public read (source conflict).
    from_pre = d.organic_views_method.fillna("").str.contains("pre-boost")
    floor = d.views_before_first_spend.where(from_pre & (d.views_before_first_spend > 0), 0).fillna(0)
    lo = np.maximum(est * (1 - pct), floor).where(boosted & pct.notna() & est.notna())
    hi = np.minimum(est * (1 + pct), public.fillna(np.inf)).where(boosted & pct.notna() & est.notna())
    keep = d.reporting_action.eq("KEEP")
    d["organic_views_low"] = lo.where(~keep, public).round()
    d["organic_views_high"] = hi.where(~keep, public).round()
    return d


OUT_COLS = {  # table column -> frame column
    "POST_SCRAPER_REFERENCE_KEY": "psrk", "POST_PLATFORM": "platform", "POST_TYPE": "post_type", "POST_URL": "post_url",
    "POST_PUBLISHED_DATE": "pub", "PAID_STATUS": "paid_status",
    "REPORTING_ACTION": "reporting_action", "REPORTING_REASON": "reporting_reason", "BOOST_EVIDENCE": "boost_evidence",
    "IS_PAID": "is_paid", "PAID_BASIS": "paid_basis",
    "BOOST_START_DATE": "boost_start", "BOOST_START_DETECTED_DATE": "boost_start_detected", "FIRST_SPEND_DATE": "first_spend", "AD_SPEND": "spend",
    "PAID_IMPRESSIONS_IG": "paid_impressions_ig", "PAID_IMPRESSIONS_FB": "paid_impressions_fb",
    "PAID_PLAYS_IG": "paid_plays_ig", "PAID_PLAYS_FB": "paid_plays_fb",
    "MODEL_SCORE": "model_score", "MODEL_THRESHOLD": "model_threshold", "MODEL_HORIZON_DAYS": "model_horizon",
    "MODEL_VERSION": "model_version", "MODEL_NOTE": "model_note",
    "VIEWS_PUBLIC_LATEST": "views_public_latest", "VIEWS_OPTIN_LATEST": "views_private_latest",
    "VIEWS_PUBLIC_PREBOOST": "views_before_first_spend", "PREBOOST_AGE_DAYS": "preboost_age_days", "PREBOOST_SOURCE": "preboost_source",
    "POST_AGE_DAYS": "age_latest", "ORGANIC_VIEWS_EST": "organic_views_est",
    "ORGANIC_VIEWS_LOW": "organic_views_low", "ORGANIC_VIEWS_HIGH": "organic_views_high", "ORGANIC_VIEWS_METHOD": "organic_views_method",
    "ORGANIC_VIEWS_CONFIDENCE": "organic_views_confidence", "PAID_VIEWS_ON_PLATFORM_EST": "paid_views_on_platform_est",
    "RUN_DATE": "run_date", "UPDATED_AT": "updated_at"}


def add_model_note(d, features):
    """Why the model has no score for a post (the model needs >= 28 days and >= 5 public reads in days 0-30, posts from 2025)."""
    have = set(zip(features.psrk, features.platform))
    pub = pd.to_datetime(d.pub, errors="coerce")
    infeat = pd.Series([(a, b) in have for a, b in zip(d.psrk, d.platform)], index=d.index)
    d["model_note"] = np.select(
        [d.model_score.notna(), pub < pd.Timestamp("2025-01-01"), d.age_latest < 28, ~infeat],
        [None, "published before 2025", "under 28 days of data", "fewer than 5 public reads in days 0-30"],
        "no public views or followers")
    return d


def to_table(d):
    """Table columns in order. A column the input does not carry (e.g. POST_URL from a compact export) is left empty."""
    return pd.DataFrame({k: (d[v] if v in d else pd.Series([None] * len(d))) for k, v in OUT_COLS.items()})


def typed(table):
    """The table with the sql/09 column types (dates, booleans, whole numbers), for Parquet and for the Snowflake load."""
    import pyarrow as pa
    t = table.copy()
    for c in ["POST_PUBLISHED_DATE", "BOOST_START_DATE", "BOOST_START_DETECTED_DATE", "FIRST_SPEND_DATE", "RUN_DATE"]:
        # explicit date32: a column that is empty on the day would otherwise be written as a timestamp
        t[c] = pd.to_datetime(t[c], errors="coerce").astype("timestamp[ms][pyarrow]").astype(pd.ArrowDtype(pa.date32()))
    t["IS_PAID"] = t["IS_PAID"].astype("boolean")
    for c in ["PAID_IMPRESSIONS_IG", "PAID_IMPRESSIONS_FB", "PAID_PLAYS_IG", "PAID_PLAYS_FB", "VIEWS_PUBLIC_LATEST", "VIEWS_OPTIN_LATEST",
              "VIEWS_PUBLIC_PREBOOST", "PREBOOST_AGE_DAYS", "POST_AGE_DAYS", "MODEL_HORIZON_DAYS", "ORGANIC_VIEWS_EST", "ORGANIC_VIEWS_LOW", "ORGANIC_VIEWS_HIGH",
              "PAID_VIEWS_ON_PLATFORM_EST"]:
        t[c] = pd.to_numeric(t[c], errors="coerce").round().astype("Int64")
    return t


def write_parquet(table, path):
    t = typed(table)
    if "POST_URL" in t and t["POST_URL"].isna().all():
        t = t.drop(columns="POST_URL")
    t.to_parquet(path, index=False)   # UPPERCASE names = the Snowflake table columns (sql/09), so COPY INTO matches by name
    return t


def read_flags(path, optin_live=None, tier_changes=None):
    """Offline flags (sql/05 output). optin_live / tier_changes bring an older flags file up to plan amendment 4
    (stale opt-in): the opt-in fields of the new sql/05, and the evidence tier of the posts it changes."""
    f = pd.read_csv(path, dtype={"psrk": str})
    f.columns = [c.lower() for c in f.columns]
    for c in ["pub", "obs_latest", "first_spend", "paid_date", "boost_start"]:
        if c in f:
            f[c] = pd.to_datetime(f[c], errors="coerce")
    for path in (optin_live, tier_changes):
        if path and not os.path.exists(path):
            raise FileNotFoundError(path)
    if optin_live:
        o = pd.read_csv(optin_live, sep="|", header=None, dtype={"psrk": str},
                        names=["psrk", "optin_ratio", "optin_ratio_latest", "optin_stale", "optin_freeze_age", "optin_views_frozen"])
        o["optin_stale"] = o.optin_stale.astype(int).astype(bool)
        o["platform"] = "Instagram"
        f = f.merge(o, on=["psrk", "platform"], how="left", validate="one_to_one")
    if tier_changes:
        c = pd.read_csv(tier_changes, sep="|", header=None, names=["psrk", "tier_new"], dtype=str).assign(platform="Instagram")
        if c.psrk.duplicated().any():
            raise ValueError(f"duplicate posts in {tier_changes}")
        f = f.merge(c, on=["psrk", "platform"], how="left", validate="many_to_one")
        wrong = f.tier_new.notna() & (f.boost_evidence != "MEASURED_OPTIN_GAP")
        if wrong.any():     # the stale opt-in fix only moves posts out of MEASURED_OPTIN_GAP
            raise ValueError(f"{int(wrong.sum())} listed posts are not MEASURED_OPTIN_GAP in {tier_changes}")
        f["boost_evidence"] = f.tier_new.fillna(f.boost_evidence)
        f = f.drop(columns="tier_new")
    return f


# ---------- Snowflake ----------
# Two ways in, same code: a service user from outside (connect / query / write below) or a stored procedure inside
# Snowflake (pipeline/snowflake_proc.py). Neither has run against Snowflake yet (docs/DEPLOY.md).
def connect():
    import snowflake.connector
    kw = {k: os.environ[f"SNOWFLAKE_{k.upper()}"] for k in ["account", "user", "role", "warehouse"]}
    if os.environ.get("SNOWFLAKE_PRIVATE_KEY_PATH"):
        kw["private_key_file"] = os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"]
    else:
        kw["password"] = os.environ["SNOWFLAKE_PASSWORD"]
    return snowflake.connector.connect(**kw)


def query(conn, path):
    sql = open(path).read()
    cur = conn.cursor()
    cur.execute(sql)
    df = cur.fetch_pandas_all()
    df.columns = [c.lower() for c in df.columns]
    return df


def _lines_file(q):
    """sql/11, 12, 14 and 15 return one pipe-separated string per post (column s, order rn): the offline file format."""
    q = q.sort_values("rn")
    with tempfile.NamedTemporaryFile("w", suffix=".psv", delete=False) as tmp:
        tmp.write("\n".join(q.s.astype(str)) + "\n")
    return tmp.name


def snowflake_inputs(q, model="v2"):
    """Read the run's inputs. q(sql_path) returns a DataFrame with lower-case column names.
    Returns the flags (sql/05) and build_table's file arguments, as temporary files in the offline formats."""
    flags = q("sql/05_boost_flags.sql")
    for c in ["pub", "obs_latest", "first_spend", "paid_date", "boost_start"]:
        flags[c] = pd.to_datetime(flags[c], errors="coerce")
    files = {}
    if model == "v1":
        raw1 = q("sql/02_detector_features_and_labels.sql")
        with tempfile.NamedTemporaryFile("w", suffix=".psv", delete=False) as tmp:
            raw1[COLS].to_csv(tmp.name, sep="|", header=False, index=False)
        files["features"] = tmp.name
    else:
        for key, sql in (("features_v2", "sql/11_v2_features_and_labels.sql"), ("features_v2_extra", "sql/12_v2_jump_features.sql"),
                         ("features_v2_followers", "sql/14_v2_horizon_followers.sql")):
            files[key] = _lines_file(q(sql))
    files["series"] = _lines_file(q("sql/15_view_series.sql"))
    return flags, files


def build_table(flags, run_date, model="v2", features=None, features_v2=None, features_v2_extra=None,
                features_v2_followers=None, series=None):
    """Steps 3-5: model scores, organic estimate, status and reporting action. Returns the sql/09 table."""
    series_df = load_series(series) if series and os.path.exists(series) else None
    if series_df is None:
        print("no view series: posts with no start date stay not separable")
    if model == "v2":
        from detector.features_v2 import load as load_v2
        raw = load_v2(features_v2, extra=features_v2_extra)
        raw_hf = load_v2(features_v2, extra=features_v2_extra, horizon_followers=features_v2_followers) \
            if features_v2_followers and os.path.exists(features_v2_followers) else None
        d = add_model_note_v2(classify(flags, score_v2(raw, raw_hf), run_date, series_df), raw_hf if raw_hf is not None else raw)
    else:
        feats = build(load(features))
        d = add_model_note(classify(flags, score(feats), run_date, series_df), feats)
    return to_table(add_reporting_action(d))


TABLE = "PAID_CLASSIFICATION__POST"


def merge_into(execute, load_stage, table, target_schema, table_name=TABLE):
    """sql/09: create the table if missing, replace the stage table's rows, MERGE. execute(sql) runs one statement;
    load_stage(frame, stage_table, database, schema) overwrites the stage table. table_name = TABLE + "_TEST" sends a
    test write to its own tables (the stage too), so the real table is never touched."""
    db, schema = target_schema.split(".")
    ddl = open("sql/09_paid_classification_table.sql").read().replace("{{TARGET_SCHEMA}}", target_schema)
    if table_name != TABLE:
        ddl = ddl.replace(TABLE, table_name)
    create, merge = ddl.split("MERGE INTO", 1)
    create = create[create.index("CREATE TABLE"):]
    stage = f"{table_name}_STAGE"
    execute(create)
    execute(f"CREATE TABLE IF NOT EXISTS {target_schema}.{stage} LIKE {target_schema}.{table_name}")
    load_stage(typed(table), stage, db, schema)
    execute("MERGE INTO" + merge)


def write(conn, table, target_schema, table_name=TABLE):
    from snowflake.connector.pandas_tools import write_pandas
    cur = conn.cursor()
    merge_into(cur.execute, lambda t, name, db, schema: write_pandas(conn, t, name, database=db, schema=schema, overwrite=True,
                                                                     auto_create_table=False, use_logical_type=True),
               table, target_schema, table_name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--flags", default="data/flags.csv", help="sql/05 output (offline mode)")
    ap.add_argument("--optin-live", default=None, help="offline: opt-in fields of the amended sql/05 (psrk|ratio|latest|stale|freeze age|views)")
    ap.add_argument("--tier-changes", default=None, help="offline: posts whose evidence tier the amended sql/05 changes (psrk|tier)")
    ap.add_argument("--features", default="data/detector_dataset_v2.psv", help="offline, --model v1 only: sql/02 output")
    ap.add_argument("--model", choices=["v2", "v1"], default="v2", help="v2: day 60/30/14 models (first found in V2_MODELS: v2.3, then older)")
    ap.add_argument("--features-v2", default="data/v2_raw.psv", help="offline: sql/11 output (model v2)")
    ap.add_argument("--features-v2-extra", default="data/v2_extra.psv", help="offline: sql/12 output (model v2)")
    ap.add_argument("--features-v2-followers", default="data/v2_followers.psv", help="offline: sql/14 output (model v2.2)")
    ap.add_argument("--snowflake", action="store_true")
    ap.add_argument("--target-schema", default=None, help="DB.SCHEMA to MERGE into; omit to write CSV only")
    ap.add_argument("--run-date", default=str(dt.date.today()))
    ap.add_argument("--parquet", default=None, help="also write the table to this Parquet file (needs pyarrow)")
    ap.add_argument("--series", default="data/view_series.psv",
                    help="offline: sql/15 output (daily public views); missing file = no view-jump step")
    a = ap.parse_args()

    if a.snowflake:
        conn = connect()
        flags, files = snowflake_inputs(lambda path: query(conn, path), a.model)
    else:
        conn = None
        flags = read_flags(a.flags, a.optin_live, a.tier_changes)
        files = {"features": a.features, "features_v2": a.features_v2, "features_v2_extra": a.features_v2_extra,
                 "features_v2_followers": a.features_v2_followers, "series": a.series}
    table = build_table(flags, pd.Timestamp(a.run_date).date(), a.model, **files)
    os.makedirs("results", exist_ok=True)
    os.makedirs("outputs", exist_ok=True)   # row-level output: git-ignored
    out = f"outputs/paid_classification_{a.run_date}.csv"
    table.to_csv(out, index=False)
    print(table.groupby(["POST_PLATFORM", "PAID_STATUS"]).size().to_string())
    print(table.groupby(["POST_PLATFORM", "ORGANIC_VIEWS_CONFIDENCE"]).size().to_string())
    print(table.groupby(["POST_PLATFORM", "REPORTING_ACTION"]).size().to_string())
    print("wrote", out)
    if a.parquet:
        write_parquet(table, a.parquet)
        print("wrote", a.parquet)
    if conn is not None and a.target_schema:
        write(conn, table, a.target_schema)
        print("merged into", f"{a.target_schema}.{TABLE}")


if __name__ == "__main__":
    main()
