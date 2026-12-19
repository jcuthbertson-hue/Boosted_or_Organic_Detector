# Deploy the daily paid classification table

Status 2026-12-19: the full run works offline from exported files (9,570 posts). Checks 1, 2, 3 and 5 below passed;
check 4 needs an earlier run to compare with (`checks` in `results/pipeline_run_summary.json`). It has **not** run
against Snowflake. One thing blocks it: access (section 1).

## 1. What a person must set up (owner: data platform)

| Need | Why | Notes |
|---|---|---|
| Snowflake service user with a key pair | The run must not use a person's login or a password | `SNOWFLAKE_ACCOUNT`, `_USER`, `_ROLE`, `_WAREHOUSE`, `_PRIVATE_KEY_PATH` (see `connect()` in `pipeline/run_daily.py`) |
| Read grants | The run reads the tables named in `sql/05`, `sql/11`, `sql/12`, `sql/14`, `sql/15` | Read only |
| One write schema | Target of the `MERGE` (`sql/09`) | Start in a sandbox. Load the 500-row test file first (`sql/10`), then all posts |
| A scheduler | One run a day | This repo is public: run the schedule from a private copy or the data team's scheduler, not from this repo's Actions with Snowflake secrets |
| A private file store | Trained models and frozen training files | Models are never committed (`.gitignore`). A Snowflake internal stage is enough |

## 2. Run

```bash
pip install -r requirements-lock.txt "snowflake-connector-python[pandas]"
# models/boost_detector_v2_3_{tiktok,instagram}_h{14,30,60}.joblib copied from the private store
python3 -m pipeline.run_daily --snowflake --target-schema DB.SANDBOX_SCHEMA --run-date $(date +%F)
python3 -m pipeline.summarize_run outputs/paid_classification_$(date +%F).csv --scope "daily run" \
    --prev results/pipeline_run_summary_<last run date>.json --out results/pipeline_run_summary_$(date +%F).json
```

Without `--target-schema` the run reads Snowflake and writes only the CSV (`outputs/`, git-ignored). Use that for the
first runs.

## 3. Checks after each run

Stop and look if any of these fail. `tests/test_pipeline.py` checks the logic; these check the data on the day.
`pipeline.summarize_run` records all five under `checks`, with `all_run_checks_passed`.

1. One row per post and platform (the table key).
2. Every row has a `REPORTING_ACTION` and a `REPORTING_REASON`.
3. `ORGANIC_VIEWS_LOW <= ORGANIC_VIEWS_EST <= ORGANIC_VIEWS_HIGH <= VIEWS_PUBLIC_LATEST` on every row with a range.
4. Share of posts per action within 10 points of the last run (`results/pipeline_run_summary_<date>.json`). On 2026-12-19
   (`results/pipeline_run_summary.json`, posts published from 2026-09-25):
   Instagram KEEP 56%, TRIM 10%, WAIT 20%; TikTok KEEP 65%, TRIM 16%, WAIT 17%. A large move means an input changed.
5. `MODEL_VERSION` is v2.3 on scored posts. Another version means a model file is missing.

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
- **Freeze the training files.** A new pull changes old labels (paid links arrive late), so a model can be rebuilt
  exactly only from the same files. Store the four input files with the model, and their SHA-256 values in
  `results/refit_<date>/inputs.json` (example: `results/refit_2026-12-19/inputs.json`).
- **Rollback:** remove the new model files. The run uses the next model in `V2_MODELS` (`pipeline/run_daily.py`).

## 6. Who reads the table

Reporting uses `REPORTING_ACTION` and `REPORTING_REASON` (see `docs/USER_GUIDE.md`). The model is described in
`docs/MODEL_CARD.md`.
