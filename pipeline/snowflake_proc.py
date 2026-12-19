"""The daily run inside Snowflake: a Python stored procedure, called once a day by a Snowflake task.
NOT RUN IN SNOWFLAKE YET. Set-up for a person: sql/17_snowflake_daily_task.sql. Package: python3 -m pipeline.package_proc.

Same code as pipeline/run_daily.py; only the reads (session.sql) and the load (session.write_pandas) differ. No service
user and no outside scheduler: the task runs as the role that owns it.

Safety
  * target_schema = None: read and check only. Nothing is written.
  * test_rows > 0: only that many posts, into PAID_CLASSIFICATION__POST_TEST (and its own stage table).
  * The MERGE runs only when the after-run checks pass (docs/DEPLOY.md section 3; pipeline/summarize_run.run_checks).
    Check 4 compares with the last real run that was written, from the run log. Check 5 expects the model version of
    the imported files (v2.3, or v2.2 after a rollback).
  * Every call with a target schema adds one row to PAID_CLASSIFICATION__RUN_LOG (written or not, and why).
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import zipfile

CODE_ZIP = "boost_detector_code.zip"
LOG = "PAID_CLASSIFICATION__RUN_LOG"
KEY = ["POST_SCRAPER_REFERENCE_KEY", "POST_PLATFORM"]


def prepare(import_dir=None, home=None):
    """Unpack the code zip and put the model files (both from the procedure's IMPORTS) under one folder, and work from
    there, so run_daily's relative paths (sql/, models/, reconcile/) resolve."""
    src = import_dir or sys._xoptions["snowflake_import_directory"]
    home = home or os.path.join(tempfile.gettempdir(), "boost_detector")
    shutil.rmtree(home, ignore_errors=True)
    with zipfile.ZipFile(os.path.join(src, CODE_ZIP)) as z:
        z.extractall(home)
    os.makedirs(os.path.join(home, "models"), exist_ok=True)
    models = sorted(f for f in os.listdir(src) if f.endswith(".joblib"))
    for f in models:
        shutil.copy(os.path.join(src, f), os.path.join(home, "models", f))
    os.chdir(home)
    if home not in sys.path:
        sys.path.insert(0, home)
    mf = os.path.join(home, "MANIFEST.json")
    commit = json.load(open(mf)).get("commit") if os.path.exists(mf) else None
    return home, models, commit


def _log_ddl(schema):
    return (f"CREATE TABLE IF NOT EXISTS {schema}.{LOG} (RUN_DATE DATE, LOGGED_AT TIMESTAMP_NTZ, IS_TEST BOOLEAN, "
            "CHECKS_PASSED BOOLEAN, WRITTEN BOOLEAN, SUMMARY VARIANT)")


def last_summary(session, schema):
    """The summary of the last real run that was written (for check 4), or None."""
    session.sql(_log_ddl(schema)).collect()
    rows = session.sql(f"SELECT SUMMARY FROM {schema}.{LOG} WHERE WRITTEN AND NOT IS_TEST "
                       "ORDER BY LOGGED_AT DESC LIMIT 1").collect()
    return json.loads(rows[0][0]) if rows else None


def run(session, run_date=None, target_schema=None, test_rows=0, import_dir=None):
    """Snowflake handler. run_date 'YYYY-MM-DD' (None or '' = today); target_schema 'DB.SCHEMA' or None (read only);
    test_rows > 0 = test write of that many posts. Returns the run summary with its checks (a VARIANT)."""
    home, models, commit = prepare(import_dir)
    import pandas as pd
    from pipeline.run_daily import TABLE, build_table, merge_into, snowflake_inputs
    from pipeline.summarize_run import run_checks, summarize

    def q(path):
        df = session.sql(open(path).read()).to_pandas()
        df.columns = [c.lower() for c in df.columns]
        return df

    day = pd.Timestamp(run_date or dt.date.today()).date()
    flags, files = snowflake_inputs(q)
    table = build_table(flags, day, **files)
    out = summarize(table, "daily run in Snowflake")
    out["code_commit"], out["model_files"] = commit, models
    target_schema = target_schema or None
    # check 5 expects the newest version among the imported files (v2.3; v2.2 after a rollback). A missing day file
    # makes the run fall back to an older version for that day, so check 5 fails and nothing is written.
    expected = next((v for v in ("v2.3", "v2.2") if any(f"_{v.replace('.', '_')}_" in m for m in models)), "v2.3")
    out["checks"] = run_checks(table, out, last_summary(session, target_schema) if target_schema else None, expected)
    passed = out["checks"]["all_run_checks_passed"]
    out["written"] = None
    if target_schema and passed:
        name = TABLE + "_TEST" if test_rows else TABLE
        t = table.sort_values(KEY).head(int(test_rows)) if test_rows else table
        merge_into(lambda s: session.sql(s).collect(),
                   lambda frame, stage, db, schema: session.write_pandas(frame, stage, database=db, schema=schema, overwrite=True,
                                                                         auto_create_table=False, use_logical_type=True),
                   t, target_schema, name)
        out["written"] = {"table": f"{target_schema}.{name}", "rows": int(len(t))}
    elif target_schema:
        out["written"] = {"table": None, "rows": 0, "why": "an after-run check failed: nothing written"}
    if target_schema:
        session.sql(f"INSERT INTO {target_schema}.{LOG} SELECT ?, CURRENT_TIMESTAMP()::TIMESTAMP_NTZ, ?, ?, ?, PARSE_JSON(?)",
                    params=[str(day), bool(test_rows), bool(passed), out["written"].get("table") is not None,
                            json.dumps(out, default=str)]).collect()
    return json.loads(json.dumps(out, default=str))
