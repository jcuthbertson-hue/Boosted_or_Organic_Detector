"""Offline checks for the daily pipeline logic (no Snowflake). Run: python3 -m tests.test_pipeline"""
import datetime as dt

import numpy as np
import pandas as pd

from pipeline.run_daily import OUT_COLS, classify, to_table
from reconcile.estimate import estimate, load_curves


def flags():
    base = {"post_type": "REEL", "post_url": "", "pub": pd.Timestamp("2026-08-01"), "first_spend": pd.NaT,
            "paid_date": pd.NaT, "boost_start": pd.NaT, "spend": np.nan, "paid_impressions_ig": np.nan,
            "paid_impressions_fb": np.nan, "paid_plays_ig": np.nan, "paid_plays_fb": np.nan,
            "views_private_latest": np.nan, "views_before_first_spend": np.nan, "preboost_age_days": np.nan,
            "age_latest": 60, "views_public_latest": 100000.0}
    rows = [
        dict(psrk="a", platform="Instagram", boost_evidence="CONFIRMED_PAID_TAG", views_private_latest=8000.0),
        dict(psrk="b", platform="Instagram", boost_evidence="CONFIRMED_AD_LINK", views_before_first_spend=5000.0, preboost_age_days=14),
        dict(psrk="c", platform="Tiktok", boost_evidence="CONFIRMED_AD_LINK", views_before_first_spend=5000.0, preboost_age_days=2),
        dict(psrk="d", platform="Instagram", boost_evidence="MEASURED_SOCAPI_GAP"),
        dict(psrk="e", platform="Tiktok", boost_evidence="NO_PAID_EVIDENCE"),
        dict(psrk="f", platform="Tiktok", boost_evidence="NO_PAID_EVIDENCE"),
        dict(psrk="g", platform="Instagram", boost_evidence="NO_PAID_EVIDENCE"),
        dict(psrk="h", platform="Instagram", boost_evidence="NO_PAID_EVIDENCE", views_private_latest=95000.0, optin_ratio=0.95),
        # stale opt-in: frozen at 20,000 since day 10, public kept growing; a boost is confirmed by an ad link
        dict(psrk="i", platform="Instagram", boost_evidence="CONFIRMED_AD_LINK", views_private_latest=20000.0,
             optin_stale=True, optin_freeze_age=10, optin_views_frozen=20000.0),
        # stale opt-in, ratio was organic when it last updated: not measured organic, so the model decides
        dict(psrk="j", platform="Instagram", boost_evidence="NO_PAID_EVIDENCE", views_private_latest=95000.0,
             optin_ratio=0.95, optin_stale=True, optin_freeze_age=20, optin_views_frozen=95000.0),
    ]
    return pd.DataFrame([{**base, **r} for r in rows])


def test_classify():
    scores = pd.DataFrame({"psrk": ["e", "f", "b", "h", "j"], "platform": ["Tiktok", "Tiktok", "Instagram", "Instagram", "Instagram"],
                           "model_score": [0.9, 0.1, 0.99, 0.95, 0.2], "model_threshold": [0.53, 0.53, 0.44, 0.5, 0.5]})
    d = classify(flags(), scores, dt.date(2026, 10, 7)).set_index("psrk")
    assert d.loc["a", "paid_status"] == "PAID_CONFIRMED" and d.loc["a", "organic_views_est"] == 8000
    assert d.loc["a", "organic_views_confidence"] == "measured"
    assert d.loc["b", "paid_status"] == "PAID_CONFIRMED" and d.loc["b", "organic_views_confidence"] == "high"
    assert d.loc["b", "paid_status"] == "PAID_CONFIRMED" and d.loc["b", "paid_basis"] == "evidence", "evidence must win over the model"
    assert d.loc["e", "paid_basis"] == "model" and d.loc["e", "is_paid"] is True and d.loc["f", "is_paid"] is False
    assert d.loc["g", "is_paid"] is None
    assert 5000 <= d.loc["b", "organic_views_est"] <= 100000
    assert d.loc["c", "organic_views_confidence"] == "low"
    assert d.loc["d", "paid_status"] == "PAID_MEASURED" and np.isnan(d.loc["d", "organic_views_est"])
    assert d.loc["d", "organic_views_confidence"] == "none"
    assert d.loc["e", "paid_status"] == "PAID_PREDICTED" and np.isnan(d.loc["e", "organic_views_est"])
    assert d.loc["f", "paid_status"] == "ORGANIC_PREDICTED" and d.loc["f", "organic_views_est"] == 100000
    assert d.loc["g", "paid_status"] == "NOT_SCORED"
    # opt-in shows 95% of public views are organic: measured organic beats a high model score
    assert d.loc["h", "paid_status"] == "ORGANIC_MEASURED" and d.loc["h", "paid_basis"] == "evidence" and d.loc["h", "is_paid"] is False
    # stale opt-in: organic = frozen opt-in x organic growth since day 10, more than the frozen value, at most public
    assert d.loc["i", "organic_views_method"].startswith("opt-in until it stopped updating")
    assert 20000 < d.loc["i", "organic_views_est"] <= 100000 and d.loc["i", "organic_views_confidence"] == "medium"
    assert d.loc["j", "paid_status"] == "ORGANIC_PREDICTED" and d.loc["j", "paid_basis"] == "model"
    assert (d.paid_views_on_platform_est.dropna() >= 0).all()
    t = to_table(d.reset_index())
    assert list(t.columns) == list(OUT_COLS) and len(t) == 10
    assert t.POST_URL.notna().all()


def test_estimate_never_above_public_and_never_below_preboost():
    c = load_curves()
    d = pd.DataFrame({"platform": ["Instagram"] * 3 + ["Tiktok"] * 3, "boosted": True,
                      "views_public_latest": [1e4, 1e6, 3e3] * 2, "views_private_latest": np.nan,
                      "age_latest": [30, 90, 200] * 2, "views_before_first_spend": [2e3, 5e3, 2.9e3] * 2,
                      "preboost_age_days": [1, 7, 20] * 2})
    e = estimate(d, c)
    assert (e.organic_views_est <= d.views_public_latest).all()
    assert (e.organic_views_est >= d.views_before_first_spend.round()).all()
    assert list(e.organic_views_confidence) == ["low", "medium", "high"] * 2


def raises(exc, fn, *a, **k):
    try:
        fn(*a, **k)
    except exc:
        return True
    return False


def test_edge_inputs():
    """Edge cases found by an independent test pass (2026-10-08)."""
    base = flags().iloc[:1].copy()
    # opt-in total above public (latest totals from different reads): estimate capped at public
    a = base.assign(views_private_latest=120000.0, views_public_latest=100000.0)
    d = classify(a, pd.DataFrame(columns=["psrk", "platform", "model_score", "model_threshold"]), dt.date(2026, 10, 7))
    assert d.organic_views_est.iloc[0] == 100000
    # unknown ages give no estimate instead of a crash
    b = flags().iloc[[1]].assign(age_latest=np.nan)
    d = classify(b, pd.DataFrame(columns=["psrk", "platform", "model_score", "model_threshold"]), dt.date(2026, 10, 7))
    assert np.isnan(d.organic_views_est.iloc[0])
    c = flags().iloc[[1]].assign(optin_stale=True, optin_views_frozen=20000.0, views_private_latest=20000.0, optin_freeze_age=np.nan)
    classify(c, pd.DataFrame(columns=["psrk", "platform", "model_score", "model_threshold"]), dt.date(2026, 10, 7))
    e = flags().iloc[[1]].assign(optin_stale=True, optin_views_frozen=20000.0, views_private_latest=20000.0)   # no freeze-age column
    classify(e, pd.DataFrame(columns=["psrk", "platform", "model_score", "model_threshold"]), dt.date(2026, 10, 7))
    # a misspelled or empty evidence tier is an error, not "evidence"
    for bad in ("CONFIRMED_AD_LNK", None):
        assert raises(ValueError, classify, base.assign(boost_evidence=bad), pd.DataFrame(columns=["psrk", "platform"]), dt.date(2026, 10, 7))


def test_provisional_day14_instagram():
    from pipeline.run_daily import PROVISIONAL_NOTE, add_model_note_v2
    f = flags().iloc[[6, 6, 4]].reset_index(drop=True)          # two Instagram rows, one TikTok row, no evidence
    f["psrk"] = ["x1", "x2", "x3"]
    sc = pd.DataFrame({"psrk": ["x1", "x2", "x3"], "platform": ["Instagram", "Instagram", "Tiktok"], "model_score": [0.1, 0.1, 0.1],
                       "model_threshold": [0.5] * 3, "model_horizon": [14, 30, 14], "model_version": ["v2.2"] * 3})
    d = classify(f, sc, dt.date(2026, 10, 7))
    raw = pd.DataFrame({"psrk": ["x1", "x2", "x3"], "platform": ["Instagram", "Instagram", "Tiktok"], "a_min": [0, 0, 0]})
    d = add_model_note_v2(d, raw).set_index("psrk")
    assert d.loc["x1", "model_note"] == PROVISIONAL_NOTE            # Instagram, day 14, organic
    assert d.loc["x2", "model_note"] is None or pd.isna(d.loc["x2", "model_note"])   # day 30: final
    assert pd.isna(d.loc["x3", "model_note"])                       # TikTok day 14 met its target


def series_rows(views_by_age, psrk="z", platform="Instagram"):
    a = np.array(sorted(views_by_age)); v = np.array([views_by_age[x] for x in a], float)
    return pd.DataFrame([(psrk, platform, "2026-08-01", a, v)], columns=["psrk", "platform", "od0", "ages", "views"])


def test_boost_start_detect():
    from reconcile.boost_start import NOTE_EARLY, NOTE_NONE, detect
    c = load_curves()["Instagram"]
    ages = np.arange(0, 61)
    organic = 100000 * c[ages]
    assert detect(ages, organic, c) == (None, NOTE_NONE)
    # boost from day 11 to 20 (50,000 paid views a day): the pre-boost read is day 10
    paid = np.clip(ages - 10, 0, 10) * 50000
    i, note = detect(ages, organic + paid, c)
    assert note == "jump" and ages[i] == 10
    # boost from day 2: an early jump is not separable (early organic spikes look the same)
    assert detect(ages, organic + np.clip(ages - 1, 0, 10) * 50000, c) == (None, NOTE_EARLY)
    # one low read (a scraper dip) is not a boost
    dip = organic.copy(); dip[15] *= 0.5
    assert detect(ages, dip, c) == (None, NOTE_NONE)


def test_view_jump_only_without_a_start_date():
    ages = np.arange(0, 61)
    c = load_curves()["Instagram"]
    views = 100000 * c[ages] + np.clip(ages - 10, 0, 10) * 50000
    f = flags().iloc[[4, 1]].reset_index(drop=True).assign(platform="Instagram", age_latest=60, views_public_latest=float(views[-1]))
    f["psrk"] = ["p", "k"]                     # p: model flag, no start date; k: ad link with a known start, no pre-boost read
    f.loc[1, ["boost_start", "first_spend"]] = pd.Timestamp("2026-08-01")
    f.loc[1, ["views_before_first_spend", "preboost_age_days"]] = np.nan
    sc = pd.DataFrame({"psrk": ["p"], "platform": ["Instagram"], "model_score": [0.9], "model_threshold": [0.5]})
    series = pd.concat([series_rows(dict(zip(ages, views)), "p"), series_rows(dict(zip(ages, views)), "k")])
    d = classify(f, sc, dt.date(2026, 10, 7), series).set_index("psrk")
    assert d.loc["p", "paid_status"] == "PAID_PREDICTED"
    assert d.loc["p", "organic_views_method"] == "pre-boost read found from the view jump x organic curve"
    assert d.loc["p", "preboost_source"] == "view jump" and d.loc["p", "preboost_age_days"] == 10
    assert d.loc["p", "organic_views_confidence"] == "medium"
    assert pd.Timestamp(d.loc["p", "boost_start_detected"]) == pd.Timestamp("2026-08-12")
    assert abs(d.loc["p", "organic_views_est"] / (100000 * c[60]) - 1) < 0.01      # recovers the organic path
    # a known start date wins: no view-jump estimate, the post stays not separable
    assert d.loc["k", "organic_views_method"] == "not separable: boosted before the first public read"
    assert pd.isna(d.loc["k", "preboost_source"])
    # no series at all: same result as before this step
    d0 = classify(f, sc, dt.date(2026, 10, 7)).set_index("psrk")
    assert d0.loc["p", "organic_views_method"] == "not separable: boosted before the first public read"


def test_reporting_action():
    """Every scored post gets one plain action; ranges never pass public views or drop below the pre-boost read."""
    from pipeline.run_daily import ACTIONS, PROVISIONAL_NOTE, add_reporting_action
    scores = pd.DataFrame({"psrk": ["e", "f", "b", "h", "j"], "platform": ["Tiktok", "Tiktok", "Instagram", "Instagram", "Instagram"],
                           "model_score": [0.9, 0.1, 0.99, 0.95, 0.2], "model_threshold": [0.53, 0.53, 0.44, 0.5, 0.5],
                           "model_horizon": [30, 30, 30, 30, 14]})
    d = classify(flags(), scores, dt.date(2026, 10, 7))
    d["model_note"] = np.where(d.psrk == "j", PROVISIONAL_NOTE, None)       # Instagram day-14 organic call
    d.loc[d.psrk == "g", "model_note"] = "no public read in days 0-60"
    d = add_reporting_action(d).set_index("psrk")
    act = d.reporting_action
    assert act.isin(ACTIONS).all() and d.reporting_reason.notna().all()
    assert act["a"] == "KEEP_ORGANIC_PART" and d.loc["a", "organic_views_low"] == d.loc["a", "organic_views_high"] == 8000
    assert act["b"] == "TRIM" and "high confidence" in d.loc["b", "reporting_reason"]
    assert act["c"] == "TRIM" and act["d"] == "TRIM" and "cannot be separated" in d.loc["d", "reporting_reason"]
    assert act["e"] == "TRIM" and "day-30 model" in d.loc["e", "reporting_reason"]
    assert act["f"] == "KEEP" and d.loc["f", "organic_views_low"] == d.loc["f", "organic_views_high"] == 100000
    assert act["g"] == "CHECK" and "no public read" in d.loc["g", "reporting_reason"]
    assert act["h"] == "KEEP" and act["i"] == "TRIM" and act["j"] == "WAIT"
    r = d.dropna(subset=["organic_views_low"])
    assert (r.organic_views_low <= r.organic_views_high).all() and (r.organic_views_high <= r.views_public_latest).all()
    pre = r.views_before_first_spend.where(r.organic_views_method.str.contains("pre-boost"), 0).fillna(0)
    assert (r.organic_views_low >= pre.round()).all()
    assert (r.organic_views_low <= r.organic_views_est).all() and (r.organic_views_est <= r.organic_views_high).all()
    # source conflict seen in real data: opt-in organic far below the pre-boost public read. Range stays ordered.
    odd = flags().iloc[[0]].assign(psrk="o", views_private_latest=5000.0, views_before_first_spend=120000.0,
                                   preboost_age_days=4, views_public_latest=800000.0)
    o = add_reporting_action(classify(odd, scores.iloc[:0], dt.date(2026, 10, 7))).iloc[0]
    assert o.reporting_action == "KEEP_ORGANIC_PART" and o.organic_views_low == o.organic_views_high == 5000
    assert d.loc["b", "organic_views_low"] <= d.loc["b", "organic_views_est"] <= d.loc["b", "organic_views_high"]
    assert np.isnan(d.loc["d", "organic_views_low"]) and np.isnan(d.loc["j", "organic_views_low"])
    # a post under 14 days old with no score waits
    young = flags().iloc[[6]].assign(psrk="y", age_latest=9)
    y = add_reporting_action(classify(young, scores.iloc[:0], dt.date(2026, 10, 7)))
    assert y.reporting_action.iloc[0] == "WAIT"


def test_table_matches_ddl():
    """sql/09 INSERT VALUES is positional: the DDL column order must equal OUT_COLS, and MERGE must set every column."""
    import re
    ddl = open("sql/09_paid_classification_table.sql").read()
    create = ddl[ddl.index("CREATE TABLE"):ddl.index("PRIMARY KEY")]
    cols = re.findall(r"^\s+([A-Z_0-9]+)\s+(?:VARCHAR|NUMBER|DATE|BOOLEAN|FLOAT|TIMESTAMP_NTZ)", create, re.M)
    assert cols == list(OUT_COLS), (set(cols) ^ set(OUT_COLS))
    merge = ddl[ddl.index("MERGE INTO"):]
    upd = merge[merge.index("UPDATE SET"):merge.index("WHEN NOT MATCHED")]
    ins = re.findall(r"s\.([A-Z_0-9]+)", merge[merge.index("INSERT VALUES"):])
    assert ins == list(OUT_COLS)
    keys = {"POST_SCRAPER_REFERENCE_KEY", "POST_PLATFORM"}
    assert set(re.findall(r"([A-Z_0-9]+) = s\.", upd)) == set(OUT_COLS) - keys


def test_parquet_types_match_ddl():
    """The Parquet file is loaded by column name: each column's type must fit its sql/09 type."""
    import re
    import tempfile
    import pyarrow.parquet as pq
    from pipeline.run_daily import add_reporting_action, write_parquet
    scores = pd.DataFrame({"psrk": ["e", "f"], "platform": ["Tiktok", "Tiktok"], "model_score": [0.9, 0.1],
                           "model_threshold": [0.53, 0.53], "model_horizon": [30, 30]})
    table = to_table(add_reporting_action(classify(flags(), scores, dt.date(2026, 10, 7))))
    with tempfile.NamedTemporaryFile(suffix=".parquet") as tmp:
        write_parquet(table, tmp.name)
        schema = pq.read_schema(tmp.name)
    ddl = open("sql/09_paid_classification_table.sql").read()
    create = ddl[ddl.index("CREATE TABLE"):ddl.index("PRIMARY KEY")]
    types = dict(re.findall(r"^\s+([A-Z_0-9]+)\s+(VARCHAR|NUMBER\(\d+, *[1-9]\d*\)|NUMBER|DATE|BOOLEAN|FLOAT|TIMESTAMP_NTZ)",
                            create, re.M))
    types = {k: "DECIMAL" if v.startswith("NUMBER(") else v for k, v in types.items()}
    ok = {"VARCHAR": ("string", "large_string", "null"), "NUMBER": ("int64",), "DECIMAL": ("double",), "FLOAT": ("double",),
          "DATE": ("date32[day]",), "BOOLEAN": ("bool",), "TIMESTAMP_NTZ": ("timestamp",)}
    bad = [(f.name, types[f.name], str(f.type)) for f in schema
           if f.name != "POST_URL" and not str(f.type).startswith(ok[types[f.name]])]
    assert not bad, bad
    assert set(schema.names) == set(OUT_COLS)


def test_run_checks():
    """The after-run checks in docs/DEPLOY.md section 3 catch each failure they name."""
    from pipeline.summarize_run import run_checks, summarize
    t = pd.DataFrame({"POST_SCRAPER_REFERENCE_KEY": ["1", "2", "3"], "POST_PLATFORM": ["Instagram"] * 3,
                      "REPORTING_ACTION": ["KEEP", "TRIM", "WAIT"], "REPORTING_REASON": ["a", "b", "c"],
                      "ORGANIC_VIEWS_LOW": [80.0, 10.0, np.nan], "ORGANIC_VIEWS_EST": [100.0, 20.0, np.nan],
                      "ORGANIC_VIEWS_HIGH": [100.0, 30.0, np.nan], "VIEWS_PUBLIC_LATEST": [100.0, 500.0, 5.0],
                      "MODEL_VERSION": ["boost_detector_v2.3 (day 30, train < 2026-07-01)", None, None],
                      "PAID_STATUS": ["ORGANIC_PREDICTED", "PAID_CONFIRMED", "NOT_SCORED"],
                      "ORGANIC_VIEWS_CONFIDENCE": ["high", "low", None], "RUN_DATE": ["2026-12-19"] * 3,
                      "POST_PUBLISHED_DATE": ["2026-12-01"] * 3})
    out = summarize(t, "test")
    c = run_checks(t, out)
    assert c["all_run_checks_passed"] and "not run" in c["4_action_shares_vs_last_run"]["status"]
    prev = {"run_date": "2026-12-18", "platforms": {"Instagram": {"by_action": {"KEEP": {"post_share": 0.9}}}}}
    assert not run_checks(t, out, prev)["all_run_checks_passed"]                      # KEEP share moved 57 points
    bad = t.copy()
    bad.loc[1, "ORGANIC_VIEWS_EST"] = 40.0                                              # estimate above the high end
    bad.loc[2, "REPORTING_REASON"] = None
    bad = pd.concat([bad, bad.iloc[[0]]])                                               # duplicate key
    bad.iloc[0, bad.columns.get_loc("MODEL_VERSION")] = "boost_detector_v2.2 (day 30, train < 2026-07-01)"
    cb = run_checks(bad, summarize(bad, "test"))
    assert cb["1_one_row_per_post"]["duplicate_keys"] == 1 and cb["2_action_and_reason"]["missing_reason"] == 1
    assert cb["3_range_order"]["rows_out_of_order"] == 1 and cb["5_model_version"]["other_version"] >= 1
    assert not cb["all_run_checks_passed"]


def test_blind_check_rule():
    """The pre-registered rule for the paid team's blind check gives the verdict it names."""
    from detector.blind_check import ANSWER_COL, score
    key = pd.DataFrame({"check_id": [f"T{i:02d}" for i in range(40)], "grp": ["FA"] * 20 + ["TP"] * 10 + ["TN"] * 10})
    def answers(fa_yes, tp_yes, fa_unsure=0):
        a = (["Yes"] * fa_yes + ["Not sure"] * fa_unsure + ["No"] * (20 - fa_yes - fa_unsure)
             + ["yes"] * tp_yes + ["no"] * (10 - tp_yes) + ["No"] * 10)
        return pd.DataFrame({"Check ID": key.check_id, ANSWER_COL: a})
    assert score(answers(15, 9), key)["verdict"].startswith("mostly boosts")
    assert score(answers(5, 10), key)["verdict"].startswith("mostly organic")
    assert score(answers(10, 10), key)["verdict"].startswith("mixed")
    assert score(answers(18, 7), key)["verdict"].startswith("inconclusive")              # lookup misses known boosts
    assert score(answers(10, 10, fa_unsure=6), key)["verdict"].startswith("inconclusive")
    e = score(answers(20, 10), key)["estimate_tiktok_precision_if_share_holds"]["value"]
    assert abs(e - 1.0) < 1e-9                                                             # all false alarms paid
    blank = answers(15, 9)
    blank.loc[0, ANSWER_COL] = None
    assert score(blank, key)["verdict"].startswith("incomplete")


class FakeSnowflake:
    """Stands in for a Snowpark session: records statements and loads; serves canned query results by SQL text."""
    def __init__(self, results=None, log_rows=None):
        self.results, self.log_rows = results or {}, log_rows or []
        self.statements, self.loaded = [], {}

    def sql(self, text, params=None):
        fake = self

        class R:
            def to_pandas(self):
                return fake.results[text].copy()

            def collect(self):
                fake.statements.append((text, params))
                return fake.log_rows if text.startswith("SELECT SUMMARY") else []
        return R()

    def write_pandas(self, df, name, database=None, schema=None, **kw):
        self.loaded[f"{database}.{schema}.{name}"] = df
        assert kw == {"overwrite": True, "auto_create_table": False, "use_logical_type": True}, kw


def synthetic_table():
    from pipeline.run_daily import add_reporting_action
    scores = pd.DataFrame({"psrk": ["e", "f"], "platform": ["Tiktok", "Tiktok"], "model_score": [0.9, 0.1],
                           "model_threshold": [0.53, 0.53], "model_horizon": [30, 30],
                           "model_version": ["boost_detector_v2.3 (day 30, train < 2026-07-01)"] * 2})
    return to_table(add_reporting_action(classify(flags(), scores, dt.date(2026, 10, 7))))


def test_merge_into_test_tables():
    """A test write touches only the _TEST tables; a real write creates, stages and MERGEs in that order."""
    from pipeline.run_daily import merge_into
    t, ran, loads = synthetic_table(), [], []
    merge_into(ran.append, lambda f, name, db, schema: loads.append((name, db, schema, len(f))), t, "DB.SANDBOX_X",
               "PAID_CLASSIFICATION__POST_TEST")
    assert loads == [("PAID_CLASSIFICATION__POST_TEST_STAGE", "DB", "SANDBOX_X", len(t))]
    assert [s.split("(")[0].split()[:3] for s in ran] == [["CREATE", "TABLE", "IF"], ["CREATE", "TABLE", "IF"], ["MERGE", "INTO", "DB.SANDBOX_X.PAID_CLASSIFICATION__POST_TEST"]]
    import re
    names = {n for s in ran for n in re.findall(r"PAID_CLASSIFICATION__POST\w*", s)}
    assert names == {"PAID_CLASSIFICATION__POST_TEST", "PAID_CLASSIFICATION__POST_TEST_STAGE"}, names
    ran.clear()
    merge_into(ran.append, lambda *a: None, t, "DB.SANDBOX_X")
    assert "MERGE INTO DB.SANDBOX_X.PAID_CLASSIFICATION__POST t" in ran[-1] and "_TEST" not in " ".join(ran)


def test_snowflake_proc_gate():
    """The procedure writes only when the after-run checks pass, logs every call, and reads nothing it should not."""
    import os
    import tempfile
    import pipeline.run_daily as rd
    from pipeline import snowflake_proc
    from pipeline.package_proc import build
    cwd, orig = os.getcwd(), (rd.snowflake_inputs, rd.build_table)
    with tempfile.TemporaryDirectory() as imp:
        build(os.path.join(imp, snowflake_proc.CODE_ZIP))
        try:
            good = synthetic_table()
            rd.snowflake_inputs = lambda q: (None, {})
            rd.build_table = lambda flags, day, **files: good
            s = FakeSnowflake()
            out = snowflake_proc.run(s, "2026-10-07", None, import_dir=imp)              # read only: nothing written
            assert out["written"] is None and not s.statements and not s.loaded
            out = snowflake_proc.run(s, "2026-10-07", "DB.SANDBOX_X", test_rows=3, import_dir=imp)
            assert out["checks"]["all_run_checks_passed"] and out["written"]["rows"] == 3
            assert list(s.loaded) == ["DB.SANDBOX_X.PAID_CLASSIFICATION__POST_TEST_STAGE"]
            ins = [p for t, p in s.statements if t.startswith("INSERT INTO DB.SANDBOX_X.PAID_CLASSIFICATION__RUN_LOG")]
            assert len(ins) == 1 and ins[0][1:4] == [True, True, True]                      # test, checks passed, written
            bad = pd.concat([good, good.iloc[[0]]])                                          # duplicate key: check 1 fails
            rd.build_table = lambda flags, day, **files: bad
            s = FakeSnowflake()
            out = snowflake_proc.run(s, "2026-10-07", "DB.SANDBOX_X", import_dir=imp)
            assert not out["checks"]["all_run_checks_passed"] and not s.loaded
            assert not any(t.startswith("MERGE") for t, _ in s.statements)
            ins = [p for t, p in s.statements if t.startswith("INSERT INTO")]
            assert len(ins) == 1 and ins[0][1:4] == [False, False, False]
        finally:
            rd.snowflake_inputs, rd.build_table = orig
            os.chdir(cwd)


def test_watch_time_rule():
    """The watch-time rule: the cut splits paid from organic, then the share of false alarms on the paid side decides."""
    from detector.watch_time_check import best_cut, reading
    c = best_cut(np.array([0.02, 0.03, 0.05, 0.2]), np.array([0.1, 0.15, 0.2, 0.3, 0.04]))
    assert c["paid_side"] == "below" and c["cut"] == 0.1 and c["sensitivity"] == 0.75 and c["specificity"] == 0.8, c
    def frame(fa_share):
        n = 25
        return pd.DataFrame({"y": [1] * 20 + [0] * 40 + [0] * n,
                             "flag": [True] * 20 + [False] * 40 + [True] * n,
                             "share": [0.03] * 20 + [0.15] * 40 + [fa_share] * n,
                             "avd": [2.0] * 20 + [8.0] * 40 + [1.0] * n})
    assert reading(frame(0.02))["result"] == "supports boosts our data misses"
    assert reading(frame(0.2))["result"] == "supports real false alarms"
    few = frame(0.02).iloc[:70]                                   # only 10 false alarms
    assert reading(few)["result"] == "unclear: too few false alarms with a watch share"
    flat = frame(0.02).assign(share=0.1)                          # no split between paid and organic
    assert reading(flat)["result"] == "unclear: watch share does not split paid from organic"


def test_skill_sql():
    """The vn-boosted-post-check skill: same evidence tiers and cut-offs as sql/05, and the fill script works."""
    import re, subprocess, sys
    root = __import__("pathlib").Path(__file__).resolve().parent.parent
    skill = root / "skills" / "vn-boosted-post-check"
    tiers = lambda t: re.findall(r"(?:THEN|ELSE) '([A-Z_]+)'", t[t.index("WHEN tg.spend > 0"):])[:6]
    s05, chk = (root / "sql" / "05_boost_flags.sql").read_text(), (skill / "references" / "spine_with_check.sql").read_text()
    assert tiers(s05) == tiers(chk) == ["CONFIRMED_PAID_TAG", "CONFIRMED_AD_LINK", "MEASURED_OPTIN_GAP",
                                         "MEASURED_SOCAPI_GAP", "LOGGED_PAID_DATE_ONLY", "NO_PAID_EVIDENCE"], tiers(chk)
    for cut in ["optin_ratio < 0.80", "> 0.25 * NULLIF(", ">= 7 AND", "- 1 >= 0.05"]:
        assert cut in s05 and cut in chk, cut
    run = lambda *a: subprocess.run([sys.executable, "-I", str(skill / "scripts" / "fill_sql.py"), "--keys", "1,2",
                                     "--tz", "America/New_York", "--start", "2026-01-01", "--end", "2026-03-31",
                                     "--as-of", "2026-04-15", *a], capture_output=True, text=True)
    on, off = run(), run("--check", "off")
    assert on.returncode == 0 and "{{" not in on.stdout and "IN (1, 2)" in on.stdout, on.stderr
    # --check off gives 12.1: the five check conditions become FALSE and nothing else changes.
    diff = [x for x in zip(on.stdout.splitlines(), off.stdout.splitlines()) if x[0] != x[1]]
    assert len(diff) == 5 and all(a.replace("TRUE AND COALESCE(", "FALSE AND COALESCE(", 1) == b for a, b in diff), diff
    assert off.stdout.count("FALSE AND COALESCE(") == 5 and "TRUE AND" not in off.stdout
    assert all(run("--check", "off", "--output", x).returncode != 0 for x in ["benchmark", "organic_estimate", "flags", "summary"])
    # A BIRA pre-boost read after the first ad spend day or after the as-of date is not used: results/preboost_read_check_2026-12-22.json
    assert "chk_ad_start < b.POST_OBSERVATION_DATE_PREBOOST" in chk and "POST_OBSERVATION_DATE_PREBOOST > '{{AS_OF}}'" in chk
    # Nothing logged or read after the as-of date changes the read of a post.
    assert chk.count("COALESCE(b.POST_PAID_ACTIVITY_DATE > '{{AS_OF}}'") == 2 and "COALESCE(d.OBSERVATION_DATE > '{{AS_OF}}', FALSE)" in chk
    assert "OR la.views >= 0.5 * so.api_ig" in chk  # late SocAPI read: results/socapi_checks_2026-12-22.json
    assert "chk_ad_start" in (skill / "references" / "mode_t_chk.sql").read_text()
    # Mode T holds today's calls only: it runs for today, and it stops for a report date in the past.
    today, tab = __import__("datetime").date.today().isoformat(), ("--mode", "T", "--table", "DB.SCH.PAID_CLASSIFICATION__POST")
    assert "in the past" in run(*tab).stderr
    t = run(*tab, "--as-of", today, "--output", "benchmark", "--at", "2026-04-15 09:00:00 -0400")
    assert t.returncode == 0 and "PAID_MEDIA_UNIFIED" not in t.stdout and "DB.SCH.PAID_CLASSIFICATION__POST" in t.stdout
    assert "AND paid_check_action = 'KEEP' AND" in t.stdout and "BOOST_START_DETECTED" not in t.stdout
    assert "PAID_CLASSIFICATION__POST AT(" not in t.stdout and "MART_ORGANIC__CAMPAIGN_POST_PERFORMANCE AT(" in t.stdout
    assert run("--mode", "T", "--table", "DB.SCH.PAID_CLASSIFICATION__RUN_LOG", "--as-of", today).returncode != 0
    assert "in the future" in run("--as-of", "2999-01-01").stderr and "after --as-of" in run("--as-of", "2026-03-30").stderr
    assert run("--mode", "T").returncode != 0 and run("--keys", "1;DROP").returncode != 0
    assert run("--table", "A.B.C").returncode != 0 and run("--as-of", "20260415").returncode != 0
    # Flags on the read used as organic: TikTok at 5x followers or more (results/reach_flag_check_2026-12-20.json), and
    # almost no engagement (results/low_engagement_flag_2026-12-23.json). Never NULL, listed by flags, kept out of the benchmark.
    assert "read_basis IN ('No identified paid evidence', 'Observed pre-boost', 'Observed pre-boost (check)') AS uses_organic_read" in chk
    assert "POST_PLATFORM = 'Tiktok' AND sel_views >= 5 * NULLIF(followers_check, 0), FALSE) AS reach_flag" in chk
    low = __import__("json").loads((root / "results" / "low_engagement_flag_2026-12-23.json").read_text())["choose_on_posts_published_2025-09-01_to_2026-09-24"]
    assert low["Instagram"]["chosen"] == "0.1%" and low["TikTok"]["chosen"] == "0.3%"
    # Hidden likes (Instagram shows none, or exactly 3) are not low engagement: no flag, and not in the engagement rate.
    assert "POST_PLATFORM = 'Instagram' AND sel_views >= 1000 AND (sel_likes IS NULL OR sel_likes = 3)" in chk and chk.count("NOT likes_hidden") == 1
    assert all("NOT likes_hidden" in run("--output", x).stdout or "NOT c.likes_hidden" in run("--output", x).stdout or "NOT o.likes_hidden" in run("--output", x).stdout for x in ["flags", "summary", "benchmark"])
    # Only the creator's own count can rule a boost out, and only while it covers 80% of the views in use: many counts stop.
    stop = __import__("json").loads((root / "results" / "creator_count_stopped_2026-12-23.json").read_text())
    assert "IFF(s.platform = 'Instagram', COALESCE(chk_count_share >= 0.80, FALSE), NULL) AS chk_measured" in chk
    assert "COALESCE(la.creator_views, o.optin_count) / NULLIF(la.views, 0), NULL) AS chk_count_share" in chk and "r.vr_last AS optin_count" in chk
    assert "COALESCE((read_basis = 'No identified paid evidence' AND paid_check_measured)" in chk and "own.creator_views >= 0.80 * sel_views), FALSE) AS proven_organic" in chk
    assert "own.od = spine.sel_date" in chk  # a read before the boost is proven only by the creator's own count of that same day
    assert "sel_views >= 10000 AND sel_likes IS NOT NULL AND NOT likes_hidden" in chk and "WHEN 'Instagram' THEN 0.001 WHEN 'Tiktok' THEN 0.003 END, FALSE) AS er_flag" in chk
    flags, bench = run("--output", "flags"), run("--output", "benchmark")
    assert flags.returncode == 0 and flags.stdout.rstrip().endswith("WHERE list IS NOT NULL ORDER BY list, sel_views DESC, POST_URL"), flags.stdout[-200:]
    assert "o.DIM_POST_ID <> f.DIM_POST_ID" in flags.stdout and "NOT o.flagged AND NOT o.look_jump AND NOT o.likes_hidden" in flags.stdout and "account_other_posts >= 3" in flags.stdout  # a post is not compared with itself
    assert bench.returncode == 0 and "paid_check = 'NO_PAID_EVIDENCE' AND in_quote AS keep" in bench.stdout
    # A late jump (10x week one or more) is a flag on both platforms: TikTok from results/late_jump_flag_2026-12-23.json. Instagram failed
    # there because of creator counts that had stopped, and passed with that corrected (results/creator_count_stopped_2026-12-23.json).
    late = __import__("json").loads((root / "results" / "late_jump_flag_2026-12-23.json").read_text())["platforms"]
    assert late["TikTok"]["chosen"] == "10x" and late["TikTok"]["passed"] and stop["late_jump"]["chosen"] == "10x" and stop["late_jump"]["passed"]
    assert "POST_PLATFORM IN ('Instagram', 'Tiktok') AND sel_views >= 10000 AND late_growth >= 10 AND NOT proven_organic, FALSE) AS jump_flag" in chk
    assert "NOT flagged AND NOT proven_organic AS unproven" in chk
    assert "(unproven OR read_basis <> 'No identified paid evidence')" in chk  # a late jump in a pre-boost read: the paid date can be too late
    # A sudden jump (10x from one daily read to the next) is a flag on Instagram, and 5x a reason to look on TikTok (results/sudden_jump_flag_2026-12-23.json).
    sud = __import__("json").loads((root / "results" / "sudden_jump_flag_2026-12-23.json").read_text())["platforms"]
    assert sud["Instagram"]["flag"]["passed"] and sud["Instagram"]["flag"]["chosen"] == "10x"
    assert not sud["TikTok"]["flag"]["passed"] and sud["TikTok"]["look_first"]["passed"] and sud["TikTok"]["look_first"]["chosen"] == "5x"
    assert re.search(r"POST_PLATFORM = 'Instagram' AND sel_views >= 10000 AND largest_jump >= 10\s+AND NOT proven_organic, FALSE\) AS sudden_flag", chk) and "(POST_PLATFORM = 'Tiktok' AND largest_jump >= 5)" in chk
    # The read is compared with the highest earlier read: one bad low read is not a jump (results/low_read_2026-12-23.json).
    dip = __import__("json").loads((root / "results" / "low_read_2026-12-23.json").read_text())
    assert dip["passed"] and "MAX(ts.views) OVER (PARTITION BY ts.DIM_POST_ID ORDER BY ts.OBSERVATION_DATE ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS views_before" in chk
    assert "<= 2 AND j.views_before >= 100 AND j.views - j.views_before >= 10000" in chk and "j.od <= s.sel_date" in chk
    assert "AND likes_hidden AND (latest_likes IS NULL OR latest_likes = 3)" in chk  # a count that only came later is not hidden
    # Every table that gives a number for an answer keeps the clients apart.
    assert "GROUPING SETS ((client, cname, CAMPAIGN_KEY, POST_PLATFORM), (client, POST_PLATFORM), (client))" in bench.stdout and "ROLLUP(read_group)" not in bench.stdout
    assert run("--output", "check_summary").stdout.lstrip().count("AS client") == 1
    # Every output is one full statement: no placeholder, no comment, balanced brackets; --at reaches every BIRA table.
    for out in ["preflight", "rollup", "posts", "check_summary", "coverage", "flags", "reads", "summary", "benchmark", "organic_estimate", "pack"]:
        q = run("--output", out, "--at", "2026-04-15 09:00:00 -0400")
        text = re.sub(r"'[^']*'", "''", q.stdout)
        assert q.returncode == 0 and "{{" not in q.stdout and "--" not in text and ";" not in text, out
        assert text.count("(") == text.count(")"), out
        assert not re.search(r"\)\s*\n\w+ AS \(", text) and not re.search(r",\s*\n\s*(SELECT|FROM|\))", text), out  # commas between the parts
        assert not re.search(r"BI_REPORTING_APP\.[A-Z_]+(?! AT\()\b(?![A-Z_])", q.stdout), out
    assert "row_no BETWEEN 401 AND 800" in run("--output", "posts", "--page", "2").stdout and run("--page", "0").returncode != 0
    # Total views and organic views side by side, per client: keys of two clients are never one figure, and the preflight says so.
    summ = run("--output", "summary").stdout
    assert "total_views_includes_paid" in summ and "SUM(IFF(in_quote, sel_views, NULL)) AS quote_views" in summ and "GROUPING SETS ((org, cname, CAMPAIGN_KEY, POST_PLATFORM), (org, POST_PLATFORM), (org))" in summ
    # The quote_ columns all describe the same posts: checked for paid, no flag, no jump. The other three groups are counted beside them.
    assert "checked AND NOT flagged AND NOT look_jump AS in_quote" in chk and "c.in_quote AND NOT c.likes_hidden AND c.sel_views > 0" in summ
    assert all(x in summ for x in ["IFF(in_quote AND unproven, sel_views, 0)", "COUNT_IF(look_jump) AS jump_posts", "COUNT_IF(flagged) AS flagged_posts", "NOT c.checked AND NOT c.flagged AS not_checked", "COUNT_IF(large) AS quote_large_posts"])
    pre = run("--output", "preflight")
    # A post in two of the asked campaigns is counted one time (higher key): the preflight must say so.
    assert "posts_in_two_of_these" in pre.stdout and "run its key alone" in pre.stdout
    assert "do not blend them in one figure" in pre.stdout and "No partner list given" in pre.stdout
    assert "[copy check" in pre.stderr and "[after a timeout" in pre.stderr
    # the note stands outside the GROUP BY (in one SELECT the compile took over 60 seconds), and its helper columns are not in the output
    assert ", g AS (" in summ and "FROM g JOIN (SELECT COUNT(*) AS n FROM g) z1" in summ and "EXCLUDE (blind_any, blind_ig, blind_tt, campaign_count, ig_views, later_left_out)" in summ
    # one sign alone (the Meta play count) moved the post: its own list, and the paid date after the as-of date is shown
    fl = run("--output", "flags").stdout
    assert "'4 One sign'" in fl and "paid_check = 'MEASURED_SOCAPI_GAP' AND NOT bira_logged AND in_quote" in fl and "later_paid_date" in fl
    assert "'5 Like rate'" in fl and "5 Like rate" in run("--output", "reads").stdout
    assert "z1.n" not in run("--output", "pack").stdout and "z1.n" not in run("--output", "organic_estimate").stdout  # it makes these two slower
    # "ER" is only the locked formula: likes + comments + shares + saves, divided by views
    assert "NOT high_likes, sel_eng, NULL" in summ and "likes + comments ER" not in summ and "AS quote_er_pct_without_them" in summ
    assert "LIMIT 1000000" in run("--output", "organic_estimate").stdout and "LIMIT 1000000" not in summ
    assert "days with no read" in run("--output", "reads").stdout
    assert "EXECUTION_STATUS is SUCCESS" in pre.stderr and "stories_with_views" in pre.stdout and "other_platform_views" in pre.stdout
    # No figure mixes two clients, and a campaign with signs of boosts but no ad record gets a caution in the answer table.
    assert "GROUPING SETS ((org, POST_PLATFORM, method), (org, POST_PLATFORM), (org))" in run("--output", "organic_estimate").stdout
    assert "BOOLOR_AGG(blind)" in summ
    # The Instagram total can miss ad plays: the summary counts them, and the organic share uses them. The quote splits into three parts.
    assert "AS chk_missing_plays" in chk and "chk_missing_plays" in (skill / "references" / "mode_t_chk.sql").read_text()
    assert all(x in summ for x in ["SUM(ad_plays_not_in_views) AS missing_ad_plays", "/ NULLIF(checked_total_views, 0), 1) AS organic_share_pct", "AS organic_share_with_left_out_pct", "AS quote_one_sign_posts", "AS quote_er_high_like_posts", "AS quote_proven_views", "AS quote_boosted_views"])
    assert "AS estimate_share_pct" in run("--output", "organic_estimate").stdout
    # --platforms keeps only the named platforms, in the spine and in the preflight; the pack holds the same five tables.
    assert run("--output", "summary", "--platforms", "Instagram,Tiktok").stdout.count("m.POST_PLATFORM IN ('Instagram', 'Tiktok')") == 1
    assert "m.POST_PLATFORM IN ('Instagram')" in run("--output", "preflight", "--platforms", "instagram").stdout and run("--platforms", "X").returncode != 0
    pack = run("--output", "pack").stdout
    assert pack.count("UNION ALL\nSELECT '") == 4 and all(f"SELECT '{x}' AS section, ROW_NUMBER() OVER (ORDER BY " in pack for x in ["summary", "check_summary", "coverage", "flags", "benchmark"])
    # The estimate: a total only (10 posts or more), and the short curve text stays near the detector's daily curve.
    est, curve = run("--output", "organic_estimate").stdout, {}
    assert "NOT unchecked AND method NOT LIKE '2%' AND method NOT LIKE '8%' AS in_quote" in est  # the same posts as quote_views in summary
    given = __import__("json").loads((root / "results" / "organic_estimate_as_given_2026-12-23.json").read_text())["groups_of_10_by_posts_without_an_ad_record"]["new"]
    assert given["1"]["within_25pct"] >= 0.8 > given["2"]["within_25pct"] and "IFF(est_ig_no_ad > 0.1 * est_ig OR" in est  # ROUGH above 1 in 10
    assert "f.DIM_AD_ID = a.DIM_AD_ID" in est and "f.AD_KEY = a.AD_KEY" not in est  # one Smart+ ad has many videos: link the spend of the video itself
    assert "MODE(" not in est  # MODE picks any date in a tie, so two runs could differ
    assert ">= 10 AS is_est" in est and "UNVERIFIED on TikTok" in est and "Not checked for paid. Do not call" in est
    for col, src in [("ig", "reconcile/organic_curve_ig.csv"), ("tt", "reconcile/organic_curve_tiktok.csv")]:
        knots = re.search(r"'(\d{132})' AS " + col, est).group(1)
        daily = {int(x["age_days"]): float(x["median_share_of_day120_views"]) for x in __import__("csv").DictReader(open(root / src))}
        at = lambda a: int(knots[3 * i:3 * i + 3]) if (i := int(min(43, a if a <= 14 else 14 + int((a - 14) / 4 + 0.5)))) >= 0 else 0
        assert all(abs(at(a) / 1000 / daily[a] - 1) < 0.05 for a in range(0, 131)), col
    # A copy error in the curve text shows in the note.
    assert f"<> '{__import__('hashlib').md5(''.join(re.findall(chr(39) + r'([0-9]{132})' + chr(39), est)).encode()).hexdigest()}'" in est
    assert est.index("THEN 'STOP: the two growth texts") < est.index("'Best estimate: ")  # STOP stands alone
    # Partner URL file: byte-order mark, quotes and comments are cleaned; text that is not a URL stops the run.
    import os, tempfile
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "u.txt")
        open(f, "w", encoding="utf-8-sig").write('"https://a.com/p/x/"\n# note\nhttps://a.com/p/x/\n')
        got = run("--urls-file", f).stdout
        assert got.count("POST_URL IN ('https://a.com/p/x/')") == 2, got[-300:]
        open(f, "w").write("https://a.com/x\\\n")
        assert run("--urls-file", f).returncode != 0
        open(f, "w").write("# only a note\n")
        assert "has no URL" in run("--urls-file", f).stderr and "cannot read" in run("--urls-file", f + "x").stderr
        open(f, "w", encoding="utf-16").write("https://a.com/p/x/\n")
        assert "UTF-8" in run("--urls-file", f).stderr


if __name__ == "__main__":
    test_skill_sql()
    test_watch_time_rule()
    test_merge_into_test_tables()
    test_snowflake_proc_gate()
    test_blind_check_rule()
    test_run_checks()
    test_boost_start_detect()
    test_view_jump_only_without_a_start_date()
    test_provisional_day14_instagram()
    test_edge_inputs()
    test_classify()
    test_estimate_never_above_public_and_never_below_preboost()
    test_reporting_action()
    test_table_matches_ddl()
    test_parquet_types_match_ddl()
    print("pipeline tests passed")
