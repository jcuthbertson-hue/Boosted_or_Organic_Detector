# Deploy the daily paid classification table

Status 2026-12-19: the full run works offline from exported files (9,570 posts; checks 1, 2, 3 and 5 below passed,
check 4 needs an earlier run: `checks` in `results/pipeline_run_summary.json`). It has **not** run against Snowflake.
The recommended route (A) needs no service user and no outside scheduler: the BI team can start it in its own sandbox.

## 1. Route A (recommended): inside Snowflake, run by the BI team

A Python stored procedure (`pipeline/snowflake_proc.py`) does the whole run; a Snowflake task calls it once a day. It is
the same code as the offline run: on the 2026-12-19 files, through a fake Snowflake session, it gives the same table,
9,570 posts and 0 cells different (`results/snowflake_proc_check.json`; `python3 -m pipeline.proc_check`).
The upload folder itself was also checked the way Snowflake loads it: a clean Python session that imports the
handler from the code zip, with the 6 model files beside it, gives the same 9,570-post table, 0 cells different
(`upload_bundle_check` in the same file, with the SHA-256 of each file; `python3 -I pipeline/bundle_check.py`).

Why it can work (read-only checks, 2026-12-19): the BI role already owns tasks on `BI_WAREHOUSE` that call stored
procedures every day, and owns a Python function; it owns 30 schemas in the BI database, so it can most likely create the
sandbox (not verified directly). Snowflake offers every package the run needs at the locked versions
(`requirements-lock.txt`). The models are the scikit-learn 1.9.1 build, because Snowflake has no 1.10
(`results/snowflake_build_check.json`, rule in `docs/IMPROVEMENT_PLAN.md`).

Steps (a person, in a Snowsight worksheet): `sql/17_snowflake_daily_task.sql`, one step at a time.

| Step | What | Stop if |
|---|---|---|
| 1 | Package check (creates nothing) | it fails: an ORGADMIN accepts the Anaconda terms once, then retry |
| 2 | Private stage; upload `dist/boost_detector_code.zip` (`python3 -m pipeline.package_proc`) and the 6 v2.3 model files | `LIST` does not show 7 files |
| 3 | Create the procedure | it errors |
| 4 | Read and check only | `all_run_checks_passed` is false, or the action shares are far from `results/pipeline_run_summary.json` |
| 5 | Test write: 500 posts to `PAID_CLASSIFICATION__POST_TEST` | the counts are not 500 and 500 |
| 6 | Full write once | rows differ from posts |
| 7 | Create the task (suspended), then resume it | |
| 8 | Each morning: run log and task history | a run did not write (the log says which check failed) |

What the procedure does by itself: it writes only when the after-run checks pass, and it logs every call to
`PAID_CLASSIFICATION__RUN_LOG` with the checks, whether it wrote, and the code commit and model files it ran
(check 4 compares with the last real run in that log). Undo: step 9 of `sql/17`.

Not tested here (needs Snowflake): the package check, the stage upload inside a procedure (`session.write_pandas`),
and the real column types. Steps 1, 4 and 5 test them before anything real is written.

## 2. Route B: outside Snowflake (service user)

| Need | Why | Notes |
|---|---|---|
| Snowflake service user with a key pair | The run must not use a person's login or a password | `SNOWFLAKE_ACCOUNT`, `_USER`, `_ROLE`, `_WAREHOUSE`, `_PRIVATE_KEY_PATH` (see `connect()` in `pipeline/run_daily.py`) |
| Read grants | The run reads the tables named in `sql/05`, `sql/11`, `sql/12`, `sql/14`, `sql/15` | Read only |
| One write schema | Target of the `MERGE` (`sql/09`) | Start in a sandbox. Load the 500-row test file first (`sql/10`), then all posts |
| A scheduler | One run a day | This repo is public: run the schedule from a private copy or the data team's scheduler, not from this repo's Actions with Snowflake secrets |
| A private file store | Trained models and frozen training files | Models are never committed (`.gitignore`). A Snowflake internal stage is enough |

```bash
pip install -r requirements-lock.txt "snowflake-connector-python[pandas]"
# models/boost_detector_v2_3_{tiktok,instagram}_h{14,30,60}.joblib copied from the private store
python3 -m pipeline.run_daily --snowflake --target-schema DB.SANDBOX_SCHEMA --run-date $(date +%F)
python3 -m pipeline.summarize_run outputs/paid_classification_$(date +%F).csv --scope "daily run" \
    --prev results/pipeline_run_summary_<last run date>.json --out results/pipeline_run_summary_$(date +%F).json
```

Without `--target-schema` the run reads Snowflake and writes only the CSV (`outputs/`, git-ignored). Use that for the
first runs. Route B does not stop a write when a check fails; read the checks before you trust the table.

## Both routes: the model files

The models are private: they are never in git, and today they exist only in the analysis session's working copy. Keep
them, and the four frozen input files, in a private store (for route A, the stage of step 2 holds the models). Without
the frozen files a model cannot be rebuilt exactly (section 5).

## 3. Checks after each run

Stop and look if any of these fail. `tests/test_pipeline.py` checks the logic; these check the data on the day.
`pipeline.summarize_run` records all five under `checks`, with `all_run_checks_passed`. In route A the procedure
runs them itself and writes nothing when one fails.

1. One row per post and platform (the table key).
2. Every row has a `REPORTING_ACTION` and a `REPORTING_REASON`.
3. `ORGANIC_VIEWS_LOW <= ORGANIC_VIEWS_EST <= ORGANIC_VIEWS_HIGH <= VIEWS_PUBLIC_LATEST` on every row with a range.
4. Share of posts per action within 10 points of the last run (`results/pipeline_run_summary_<date>.json`). On 2026-12-19
   (`results/pipeline_run_summary.json`, posts published from 2026-09-25):
   Instagram KEEP 56%, TRIM 10%, WAIT 20%; TikTok KEEP 65%, TRIM 16%, WAIT 17%. A large move means an input changed.
5. `MODEL_VERSION` is v2.3 on scored posts (v2.2 after a rollback). Another version means a model file is missing.

## 4. Every month

```bash
# data/: a fresh pull of sql/11 (v2_raw.psv), sql/12 (v2_extra.psv), sql/13 (optin_staleness.psv), sql/14 (v2_followers.psv)
python3 -m detector.accuracy_check --data data --data-date <date of the pull>
```

Scores posts 60-120 days old, so paid labels have settled. Alert: precision or recall more than 10 points below the clean
test, or fewer than 20 paid posts. 2026-12-19: no alert on either platform. Those posts are also in the clean test, so
the first run confirms the set-up, not stability; posts outside the clean test enter from the February 2027 run.

## 5. Retrain and rollback

- **Retrain** only when the monthly check alerts twice in a row, or the inputs change (new feature, new data source).
- **A new model must win a new clean test** (posts it never saw, rule written in `docs/IMPROVEMENT_PLAN.md` before the
  test), the same way v2.3 replaced v2.2.
- **Build in the locked versions** (`requirements-lock.txt`: the versions Snowflake offers). A model file loads only in
  the scikit-learn version that built it.
- **Freeze the training files.** A new pull changes old labels (paid links arrive late), so a model can be rebuilt
  exactly only from the same files. Store the four input files with the model, and their SHA-256 values in
  `results/refit_<date>/inputs.json` (example: `results/refit_2026-12-19/inputs.json`).
- **Rollback:** remove the new model files. The run uses the next model in `V2_MODELS` (`pipeline/run_daily.py`). In
  route A: upload the six v2.2 files (1.9.1 build), re-create the procedure with them in `IMPORTS`, and check 5 then
  expects v2.2. The v2.2 build makes the same call as its evaluated build on 99.8% of Instagram and 99.9% of TikTok
  fresh-2 posts (`rollback_v2_2` in `results/snowflake_build_check.json`).

## 6. Who reads the table

Reporting uses `REPORTING_ACTION` and `REPORTING_REASON` (see `docs/USER_GUIDE.md`). The model is described in
`docs/MODEL_CARD.md`.
