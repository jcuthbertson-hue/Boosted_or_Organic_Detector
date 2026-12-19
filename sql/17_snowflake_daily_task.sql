-- Daily paid classification INSIDE Snowflake: a Python stored procedure and a task. No service user, no outside server.
-- Run in a Snowsight worksheet, one step at a time, as role USERS_BUSINESS_INTELLIGENCE. Stop at the first step that
-- does not give the expected result.
-- NOT EXECUTED YET: the analysis session's Snowflake connection may not create objects, so a person runs this.
-- Before you run it: replace SANDBOX_YOURNAME with your own sandbox schema name (one find-and-replace).
--
-- Why this route: the BI role already owns and runs scheduled tasks on BI_WAREHOUSE that call stored procedures, and
-- one Python function (checked 2026-12-19, read-only). So the BI team can run the table itself.
--
-- Safety
--   * Everything lives in DM_BUSINESS_INTELLIGENCE.SANDBOX_YOURNAME. No production table is written.
--   * Step 4 reads and checks only. Step 5 writes 500 posts to PAID_CLASSIFICATION__POST_TEST. Step 6 writes all posts.
--   * The procedure MERGEs only when the after-run checks pass (docs/DEPLOY.md section 3), and logs every call with a
--     target schema to PAID_CLASSIFICATION__RUN_LOG (written or not, and why).
--   * The task is created SUSPENDED. It starts only at step 7. Stop it any time: ALTER TASK ... SUSPEND.
--   * Undo everything: step 9.
--
-- Models: Snowflake has scikit-learn 1.9.1 at most (Python 3.13, checked 2026-12-19). The v2.3 files built with 1.10.0
-- do not load there. Upload the 1.9.1 build only if it passed the rule in docs/IMPROVEMENT_PLAN.md ("Build for
-- Snowflake"); results/snowflake_build_check.json has the result.

USE ROLE USERS_BUSINESS_INTELLIGENCE;
USE WAREHOUSE BI_WAREHOUSE;
CREATE SCHEMA IF NOT EXISTS DM_BUSINESS_INTELLIGENCE.SANDBOX_YOURNAME
  COMMENT = 'Personal sandbox: paid vs organic research. Test objects only; safe to drop.';
USE SCHEMA DM_BUSINESS_INTELLIGENCE.SANDBOX_YOURNAME;

-- 1. Can this account run the packages? Creates nothing. Expected: one row, 'ok scikit-learn 1.9.1 ...'.
--    If it fails on the Anaconda terms: an ORGADMIN accepts them once (Admin > Billing & Terms > Anaconda). Then retry.
WITH probe AS PROCEDURE()
  RETURNS VARCHAR
  LANGUAGE PYTHON
  RUNTIME_VERSION = '3.13'
  PACKAGES = ('snowflake-snowpark-python', 'scikit-learn==1.9.1', 'pandas==3.0.5', 'numpy==2.5.3', 'scipy==1.18.1',
              'joblib==1.6.0', 'pyarrow==26.0.0')
  HANDLER = 'run'
AS $$
def run(session):
    import joblib, numpy, pandas, pyarrow, scipy, sklearn
    return f"ok scikit-learn {sklearn.__version__} pandas {pandas.__version__} numpy {numpy.__version__}"
$$
CALL probe();

-- 2. Private stage for the code and the models. Then upload 7 files.
CREATE STAGE IF NOT EXISTS BOOST_DETECTOR_STAGE ENCRYPTION = (TYPE = 'SNOWFLAKE_SSE')
  COMMENT = 'Paid classification: code zip and v2.3 model files. Private: models are never in git.';
-- On your computer, in the repo (models/ from the private store, 1.9.1 build):
--   python3 -m pipeline.package_proc      -> dist/boost_detector_code.zip, and prints the 7 files with SHA-256
-- Upload: Snowsight (open BOOST_DETECTOR_STAGE, add the files), or Snowflake CLI / SnowSQL:
--   PUT file://dist/boost_detector_code.zip @BOOST_DETECTOR_STAGE AUTO_COMPRESS = FALSE OVERWRITE = TRUE;
--   PUT file://models/boost_detector_v2_3_*.joblib @BOOST_DETECTOR_STAGE AUTO_COMPRESS = FALSE OVERWRITE = TRUE;
LIST @BOOST_DETECTOR_STAGE;   -- expected: 7 files (1 zip, 6 .joblib)

-- 3. The procedure (pipeline/snowflake_proc.py). Runs with the rights of the role that calls it (the task's owner).
CREATE OR REPLACE PROCEDURE PAID_CLASSIFICATION_DAILY(RUN_DATE VARCHAR, TARGET_SCHEMA VARCHAR, TEST_ROWS NUMBER)
  RETURNS VARIANT
  LANGUAGE PYTHON
  RUNTIME_VERSION = '3.13'
  PACKAGES = ('snowflake-snowpark-python', 'scikit-learn==1.9.1', 'pandas==3.0.5', 'numpy==2.5.3', 'scipy==1.18.1',
              'joblib==1.6.0', 'pyarrow==26.0.0')
  IMPORTS = ('@DM_BUSINESS_INTELLIGENCE.SANDBOX_YOURNAME.BOOST_DETECTOR_STAGE/boost_detector_code.zip',
             '@DM_BUSINESS_INTELLIGENCE.SANDBOX_YOURNAME.BOOST_DETECTOR_STAGE/boost_detector_v2_3_instagram_h14.joblib',
             '@DM_BUSINESS_INTELLIGENCE.SANDBOX_YOURNAME.BOOST_DETECTOR_STAGE/boost_detector_v2_3_instagram_h30.joblib',
             '@DM_BUSINESS_INTELLIGENCE.SANDBOX_YOURNAME.BOOST_DETECTOR_STAGE/boost_detector_v2_3_instagram_h60.joblib',
             '@DM_BUSINESS_INTELLIGENCE.SANDBOX_YOURNAME.BOOST_DETECTOR_STAGE/boost_detector_v2_3_tiktok_h14.joblib',
             '@DM_BUSINESS_INTELLIGENCE.SANDBOX_YOURNAME.BOOST_DETECTOR_STAGE/boost_detector_v2_3_tiktok_h30.joblib',
             '@DM_BUSINESS_INTELLIGENCE.SANDBOX_YOURNAME.BOOST_DETECTOR_STAGE/boost_detector_v2_3_tiktok_h60.joblib')
  HANDLER = 'pipeline.snowflake_proc.run'
  EXECUTE AS CALLER
  COMMENT = 'Paid classification daily run (pipeline/snowflake_proc.py; sql/17)';

-- 4. Read and check only. Writes nothing. Takes about 1-3 minutes.
--    Expected: "posts" about 10,000 or more; checks.all_run_checks_passed = true; model_files = the 6 v2.3 files;
--    "written" = null. Compare platforms.*.by_action with results/pipeline_run_summary.json (same rules, newer data).
CALL PAID_CLASSIFICATION_DAILY(TO_VARCHAR(CURRENT_DATE()), NULL, 0);

-- 5. TEST write: 500 posts into PAID_CLASSIFICATION__POST_TEST. The real table is not touched.
CALL PAID_CLASSIFICATION_DAILY(TO_VARCHAR(CURRENT_DATE()), 'DM_BUSINESS_INTELLIGENCE.SANDBOX_YOURNAME', 500);
SELECT COUNT(*) rows_, COUNT(DISTINCT POST_SCRAPER_REFERENCE_KEY || '|' || POST_PLATFORM) posts       -- expected 500, 500
FROM PAID_CLASSIFICATION__POST_TEST;
SELECT POST_PLATFORM, REPORTING_ACTION, COUNT(*) posts FROM PAID_CLASSIFICATION__POST_TEST GROUP BY 1, 2 ORDER BY 1, 2;
SELECT RUN_DATE, IS_TEST, CHECKS_PASSED, WRITTEN, SUMMARY:written FROM PAID_CLASSIFICATION__RUN_LOG ORDER BY LOGGED_AT DESC;

-- 6. Full write, once by hand: every post into PAID_CLASSIFICATION__POST.
CALL PAID_CLASSIFICATION_DAILY(TO_VARCHAR(CURRENT_DATE()), 'DM_BUSINESS_INTELLIGENCE.SANDBOX_YOURNAME', 0);
SELECT COUNT(*) rows_, COUNT(DISTINCT POST_SCRAPER_REFERENCE_KEY || '|' || POST_PLATFORM) posts, MAX(RUN_DATE) run_date
FROM PAID_CLASSIFICATION__POST;                                                                         -- rows_ = posts

-- 7. The daily task. Created suspended; start it only when steps 4-6 gave the expected results.
CREATE OR REPLACE TASK PAID_CLASSIFICATION_DAILY_TASK
  WAREHOUSE = BI_WAREHOUSE
  SCHEDULE = 'USING CRON 0 10 * * * America/Toronto'
  COMMENT = 'Daily paid classification (sql/17). Stop: ALTER TASK PAID_CLASSIFICATION_DAILY_TASK SUSPEND;'
AS
  CALL PAID_CLASSIFICATION_DAILY(TO_VARCHAR(CURRENT_DATE()), 'DM_BUSINESS_INTELLIGENCE.SANDBOX_YOURNAME', 0);
ALTER TASK PAID_CLASSIFICATION_DAILY_TASK RESUME;

-- 8. Every morning (or after a failure): did it run, did the checks pass, was it written?
SELECT RUN_DATE, LOGGED_AT, CHECKS_PASSED, WRITTEN, SUMMARY:checks FROM PAID_CLASSIFICATION__RUN_LOG
WHERE NOT IS_TEST ORDER BY LOGGED_AT DESC LIMIT 7;
SELECT NAME, STATE, SCHEDULED_TIME, ERROR_MESSAGE
FROM TABLE(INFORMATION_SCHEMA.TASK_HISTORY(TASK_NAME => 'PAID_CLASSIFICATION_DAILY_TASK', RESULT_LIMIT => 7));

-- 9. Undo (all of it lives in the sandbox):
-- ALTER TASK PAID_CLASSIFICATION_DAILY_TASK SUSPEND;
-- DROP TASK IF EXISTS PAID_CLASSIFICATION_DAILY_TASK;
-- DROP PROCEDURE IF EXISTS PAID_CLASSIFICATION_DAILY(VARCHAR, VARCHAR, NUMBER);
-- DROP TABLE IF EXISTS PAID_CLASSIFICATION__POST_TEST; DROP TABLE IF EXISTS PAID_CLASSIFICATION__POST_TEST_STAGE;
-- DROP TABLE IF EXISTS PAID_CLASSIFICATION__POST_STAGE; DROP TABLE IF EXISTS PAID_CLASSIFICATION__RUN_LOG;
-- DROP TABLE IF EXISTS PAID_CLASSIFICATION__POST; DROP STAGE IF EXISTS BOOST_DETECTOR_STAGE;
