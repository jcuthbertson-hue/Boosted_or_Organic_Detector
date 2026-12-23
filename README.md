# Boosted or Organic Detector

Separates paid from organic views on creator posts, and finds which posts are paid.
Built for the BI team's paid-vs-organic research (Instagram first, then TikTok; YouTube checked).

> This repository is public. It holds code, SQL and aggregate results only.
> Row-level data, client names, spend per post and the trained models are kept out by `.gitignore`.
> Recommended: make the repository private.

**Short report (one page):** `reports/boost_report.html` (built by `python3 -m reports.build_report`). All metrics: `docs/VALIDATION.md` and the
JSON files in `results/`.

## Status 2026-12-23: what to use, and how far to trust it

1. **Use the daily table's `REPORTING_ACTION`, not the raw score.** One plain action per post: `KEEP` (organic),
   `KEEP_ORGANIC_PART` (organic part measured), `TRIM` (boosted), `WAIT` (too young), `CHECK` (no read). Each row has
   a reason. `KEEP` rows and most boosted rows (Instagram 83%, TikTok 82%) also have a likely organic range; `WAIT` and
   `CHECK` rows do not. How to read it: `docs/USER_GUIDE.md`.
2. **Trimming removes few posts but a large share of views.** Posts published 2026-09-25 to 2026-12-18: Instagram
   `TRIM` is 10% of posts but 47% of public views; TikTok 16% of posts, 94% of views
   (`results/pipeline_run_summary.json`). Report organic averages without those posts, and say so.
3. **The model is right most of the time on new posts, but less on TikTok.** Clean test (posts it never saw, published
   2026-09-25 to 2026-11-21, day 30, labels pulled 2026-12-19): Instagram 96% of "paid" calls right, 85% of paid posts
   found; TikTok 71% right, 88% found (`results/fresh2_eval_day30_all.json`).
4. **Caveat that can change the decision:** 45 of TikTok's 63 wrong "paid" calls come from one client. Its wrongly
   flagged posts reach a median 50x their followers by day 30 (its confirmed paid posts: 21x; its unflagged posts: 0.04x).
   Ads that our link misses do not explain them: 92% of the client's creator-video ad spend already links to a tracked
   post, and the unlinked ads match at most 3 of the 45 posts (`results/unlinked_ads_check_2026-12-19.json`). So they
   were paid through a route the warehouse does not hold, or they are real organic hits. UNVERIFIED: only the paid team
   can confirm; a 40-post blind check for them is ready, with its rule written first (`docs/IMPROVEMENT_PLAN.md`,
   `detector/blind_check.py`). Without that client TikTok is 87% right (`results/false_alarms_v2_3_day30.json`).
   New evidence, on a signal the model never uses, points to boosts: a typical viewer of these posts watches 1 second
   (the client's confirmed paid posts 4 s, its organic posts 8 s), and 33 of the 34 with a watch time watch like paid
   posts (all clients: 36 of 40; rule written first, `results/watch_time_check_2026-12-19.json`). Evidence,
   not proof: no confirmed organic post reaches their reach, so a viral organic hit cannot be ruled out.
5. **Not live yet, but the BI team can start it itself.** The full run works from exported files (9,570 posts;
   after-run checks 1, 2, 3 and 5 passed, check 4 needs an earlier run: `results/pipeline_run_summary.json`). It can run
   inside Snowflake as a stored procedure and a daily task, owned by the BI role: no service user, no outside scheduler.
   On the same files that path gives the same table (0 cells differ, `results/snowflake_proc_check.json`), and it writes
   only when the checks pass. A person runs `sql/17_snowflake_daily_task.sql` step by step: `docs/DEPLOY.md`.
6. **Usable in a standard data pull today, without the table.** `skills/vn-boosted-post-check/` is a skill for the
   standard BIRA data pull. It is inside the `vn-bira-standard-data-pull` plugin for Claude (version 1.1.0 or later). Before an organic figure goes out, it finds Instagram and TikTok posts with paid evidence
   but no BIRA paid date, and gives them a read from before the boost or the day-one read. Among posts with no BIRA
   paid date (published 2026-09-25 to 2026-12-18, read 2026-12-22), 8% of Instagram posts and 4% of TikTok posts have paid
   evidence, and they held 33% and 45% of the latest public views (`results/hidden_boosts_2026-12-22.json`; the view share
   depends on a few very large posts: Instagram was 27% on 2026-12-19). It reads the evidence directly today (no model) and switches to the daily table when that
   is live. Because some boosts have no record, it also flags posts that look boosted: TikTok views at 5 times followers or more
   (`results/reach_flag_check_2026-12-20.json`), almost no engagement on 10,000 views or more (`results/low_engagement_flag_2026-12-23.json`),
   views that grow 10 times or more after week one (`results/late_jump_flag_2026-12-23.json`), or a sudden jump in Instagram views
   (`results/sudden_jump_flag_2026-12-23.json`). On new posts the flags find 50% of the 159 Instagram boosts and
   77% of the 251 TikTok boosts that have an ad record and 10,000 views or more, and they mark 3 of 923 new organic Instagram posts and 2 of 164 new organic TikTok posts (Instagram numbers corrected in `results/creator_count_stopped_2026-12-23.json`). The Instagram engagement flag missed its pass line by one
   post and stays as a question for a person. Signs that are too weak for a flag (growth of 5 to 10 times after week one, a smaller sudden jump
   on TikTok) go on a "look first" list. A post that only Meta's play count calls boosted goes on its own list if it moves 10% or more of the number:
   that sign is right on 92% of the 840 posts we could check (`results/view_gap_sign_2026-12-23.json`). On Instagram, 69% of the posts with no paid evidence have no creator
   count that covers their views, so nothing can prove that they are organic. With the check off it gives the same result as the standard pull (tested 2026-12-23 on a
   pull of 131 posts: 50 of 50 values are the same; all tests: `results/skill_acceptance_2026-12-23.json`).
   It also drops a BIRA "pre-boost" read that is dated after the first ad day (93 posts, `results/preboost_read_check_2026-12-22.json`).
   For a report with a past date, nothing that was logged or read after that date changes the read of a post (one named
   exception: the Instagram play count, which has no history; the output counts the posts that depend on it).
7. **Organic estimate: good for a total, not for one post** (checked again 2026-12-22 on new Instagram posts,
   `results/organic_estimate_check_2026-12-22.json`). Groups of 10 boosted posts with an ad record: typical error 12%, 82% within +/-25%.
   **Boosts known only from the logged BIRA paid date are weaker:** 18% and 61% (103 new posts, `results/organic_estimate_as_given_2026-12-23.json`;
   the same test gives 84% for boosts with an ad record), because some logged dates are later than the real start. The skill then calls the total ROUGH.
   In 18 real campaigns (5 new, 13 older) with 10 or more test posts, 15 totals were within 25% of the truth; the other three were 33% to 54% too low.
   One post: 20% typical error (71 new posts; 22% in the first look at 68), because new posts are boosted sooner (64 of 71 have their last clean read by day 6). The
   11.5% below is from older posts. When all posts start from a day 0 or day 1 read, only 71% of groups of 10 are within +/-25%.
   TikTok has no organic truth, so TikTok estimates are UNVERIFIED.
8. **A BIRA total can miss ad plays on Instagram.** On 374 of 6,050 Instagram posts (published 2026-09-25 to 2026-12-18), Meta counts at least 1.40
   billion more plays than BIRA, mostly ads on Facebook; all BIRA views of these 6,050 posts are 6.42 billion (`results/missing_ad_plays_2026-12-23.json`).
   Organic views do not change, but an organic share of the BIRA total is too high. The skill counts the missing plays and uses them in the share.

Model in use: **v2.3** (`docs/MODEL_CARD.md`), chosen over v2.2 by the rule written before the test. The two are
practically the same model. It is built with scikit-learn 1.9.1, the newest Snowflake offers: same call as the evaluated
build on 99.9% of new posts, same targets (`results/snowflake_build_check.json`). A monthly check scores posts whose paid labels have settled
(`results/accuracy_check_2026-12-19.json`). Its first run uses posts that are also in the clean test, so it confirms the
set-up but cannot show a drop yet; posts outside the clean test enter it from the February 2027 run.

## Bottom line (data read 2026-10-07)

The question: if we take the views on the platform and subtract one paid metric from the unified paid table, do we get
organic views? We tested every paid metric against Instagram opt-in views, which are organic only.

1. **Impressions is the paid metric that matches.** Instagram: public - opt-in = 1.07 x paid Instagram-placement
   impressions (median; middle half 1.01-1.15; 146 boosted posts after the ads ended). Facebook: SocAPI's extra plays =
   1.08 x paid Facebook-placement video plays (20 posts). 2-second, 3-second, ThruPlay and %-watched counts are 5-110x too small.
2. **The subtraction still fails for one post.** Paid is a median 94% of public views on a boosted post, so a small paid
   error becomes a large organic error. Best case (public - paid IG impressions): median error 70%, 31% of posts within
   +/-25%, 11% negative. On the 10 posts in the paid team's post-ID tag, 47% of in-flight days give negative organic.
3. **Use the pre-boost read x organic growth instead, for a total.** The data pull reports the pre-boost read as it is (safe, but low) and
   gives the estimate beside it when somebody asks how much of the total was organic. Last public read before the first ad day, grown by the median
   curve of unboosted posts: median error 11.5%, 77% of posts within +/-25%, never negative (117 boosted Instagram
   posts vs opt-in; new posts are worse, see Status 7). 10-post campaign totals: 95% within +/-25% (subtraction: 59%). A read on day 14+ gives 8.6% error (October test, 65 posts; the check of 2026-12-22 on 60 posts gave 3%).
4. **The paid team's post-ID tag is the best proof of paid** (`PAID_MEDIA_UNIFIED.ext_p3_organic_post_id`, Sep 2026+).
   Our Meta ad-name rule finds 21 of 21 tagged Instagram posts. The TikTok Spark item-id link finds 6 of 9 tagged
   TikTok posts, and 0 of the 3 that are tracked campaign posts.
5. **Where no paid record exists, the model (v2.2; v2.3 since 2026-12-19, see Status) meets 4 of 6 goals set before the test** (locked test of later
   posts, day-30 model). TikTok: 91.6% of large boosts caught at 93.8% precision, F1 0.927 (target 0.93). Instagram:
   90.4% caught at 93.9% precision (target 90%; 95% interval 83-96%), F1 0.89. The weak spot is the day-14 Instagram
   model (F1 0.797 vs 0.892 at day 30, same 505 posts; goal: within 0.05). The first Instagram result (83%) was held
   down by bad labels: the opt-in count stopped updating on 2,177 of 6,030 Instagram posts (published 2025 or later)
   while public views kept growing, so organic posts looked paid.
   The same fix corrects the daily table: 706 posts lose a false "measured paid" tag.

**Caveat that can change the decision:** TikTok organic after a boost is UNVERIFIED. TikTok opt-in includes Spark Ad
views, so there is no organic truth. The curve method passes a back-test on unboosted TikTok posts only.

### Coverage today (all boosted campaign posts in the daily table, run of 2026-10-08)

| | Instagram (2,488 posts) | TikTok (1,093 posts) |
|---|---|---|
| Organic measured (opt-in that kept updating) | 35% | 0% |
| Opt-in until it stopped updating, then organic curve | 31% | 0% |
| Estimate, high or medium confidence (pre-boost read on day 7+) | 18% | 45% |
| Estimate, low confidence (read before day 7) | 6% | 31% |
| Not separable (boosted before the first read) | 10% | 24% |

Source: `results/organic_coverage.json` (`python3 -m reconcile.coverage_from_table`). The first version counted frozen
opt-in as measured (71% of 2,946 Instagram posts); the frozen opt-in fix (plan amendment 4) moved those posts out.

## Detector results: targets set before the test

Targets: `docs/IMPROVEMENT_PLAN.md` (written before any v2 experiment; every change logged there: amendments 4 and 5
came after the first held-out evaluation). Models in use: **v2.2** on both platforms = the configurations picked in
development (TikTok v2, Instagram v2.1), refit with labels corrected for frozen opt-in and follower counts known at
each horizon (an independent audit found the earlier follower count looked past the model day). Scorecard:
`results/model_v2_2_targets.json`; every output: `results/classification_metrics_v2_2.json`. Earlier runs stay in
`results/model_v2_targets.json` (v2) and `results/model_v2_1_targets.json` (v2.1).
**Since 2026-12-19 the daily run uses v2.3** (fresh-2 day-30 result, below). The locked-test numbers in this section
are v2.2, as scored in October.

| Target | TikTok (v2.2) | Instagram (v2.2) |
|---|---|---|
| C1 >= 90% of large boosts caught, at >= 90% precision (locked test, day 30) | 91.6% at 93.8%: **met** | 90.4% at 93.9%: **met** (95% interval 83-96%) |
| C2 F1 (TikTok >= 0.93, Instagram >= 0.80) | 0.927: **missed by 0.003** (95% interval 0.89-0.96) | 0.892: **met** |
| C3 Calibration error <= 0.05 | 0.024: **met** | 0.028: **met** |
| C4 Day-14 F1 within 0.05 of day 30 (same posts) | 0.86 vs 0.87: **met** | 0.80 vs 0.89: **missed** |
| C5 Fresh posts (published Sep 10-24, day-14 model), C1 inside its 95% interval | 90% caught, 64% precise, 10 paid posts: met, small sample | 88% caught, 78% precise, 16 paid posts: met, small sample |
| C6 Tagged paid posts with the boost inside the window are flagged | 1 of 1: **met** | 8 of 8: **met** (10 of 10 model scores, days 14 and 30) |

Coverage (C4): 99.8% of posts at least 14 days old with a public read by day 7 get a score (target 85%).

**Fresh-2, day 14 (scored 2026-10-22, plan amendment 6).** Posts published 2026-09-25 to 2026-10-09, never used before:
188 Instagram (27 paid) and 191 TikTok (10 paid), day-14 model, scored once. `results/fresh2_eval.json`.

| Day-14 model on fresh-2 | TikTok | Instagram |
|---|---|---|
| Large boosts caught (goal 90%) | v2.2 100% (10 of 10) | v2.2 65% (95% interval 47-84%) |
| Flags that are really paid (goal 90%) | v2.2 71% (10 of 14; interval 45-92%) | v2.2 90% (18 of 20) |
| F1 | v2.2 0.833, v2.3 0.800 | 0.766 for both |
| Tagged paid posts flagged (C6) | no tagged posts yet (passes by default) | 2 of 8 |

- Both versions pass 2 goals (TikTok C3 and C6), so the tie rule keeps **v2.2**. The Instagram v2.3 day-14 model is the
  same configuration as v2.2 and gives identical scores; on TikTok v2.3 adds one false flag. C4 needs day-30 scores.
- What the day-14 model misses on Instagram: boosts that start at publish. Of the 8 post-ID-tagged boosts, the 6 that
  started on day 0-8 were missed, including 4 that started on day 0-3 where opt-in shows 94-99% of views are paid. With
  no views before the boost, there is no jump to see. This matches the known limit of day-14 Instagram calls (C4, above).
- These are day-14 scores on small samples (10 TikTok and 27 Instagram paid posts), so the ranges are wide. The day-30
  check on the same posts runs from about 2026-11-06 and decides the version.

**Fresh-2, day 30 (scored 2026-12-19): the decision.** Same publish window as the day-14 look (published 2026-09-25 to
2026-10-09; more posts now have a day-30 read and labels), day-30 model,
labels pulled 2026-12-19. The October model files were lost with an old container, so both versions were refit from the
same recipes on train posts from the 2026-12-19 pull (`results/refit_2026-12-19/`). `results/fresh2_eval_day30.json`.

| Day-30 model on fresh-2 | TikTok (248 posts, 48 paid) | Instagram (251 posts, 57 paid) |
|---|---|---|
| Large boosts caught (goal 90%) | 89.6% both | v2.2 89.1%, **v2.3 90.9%** |
| Flags that are really paid (goal 90%) | 76.8% both | v2.2 96.1%, v2.3 94.3% |
| F1 | 0.827 both | 0.907 / 0.909 |
| Calibration error (goal 0.05) | 0.069 / 0.073 | 0.024 / 0.033 |
| C4: F1 on the same posts at day 14 vs day 30 (day 30 at most 0.05 higher) | 223 posts: 0.772 / 0.793 vs 0.750, pass | 194 posts: 0.833 vs 0.905 / 0.907, fail |
| Tagged paid posts flagged by any of the day-14/30/60 models (C6: all) | 22 of 25 | 13 of 16 |

C4 here tests the F1 half only; its coverage half (85% or more scored) is not computed (`c4_matched` in the result file).

- v2.3 passes 4 goals (Instagram C1, C2, C3; TikTok C4), v2.2 passes 3. **v2.3 is used.** The difference is one
  Instagram post (C1: 50 vs 49 of 55 large boosts caught). On all eligible fresh-2 posts the two tie (4 and 4).
- TikTok precision fell from 94% (locked test) to 77% on this set and 71% on the wider check. On the wider check, 45
  of the 63 wrong flags come from one client (Status, item 4).
- Labels arrive late. In the same publish window at day 14, TikTok had 10 paid labels in October (191 posts) and 27 in
  December (226 posts) (`results/rebuild_check.json`). Fresh-2 is now used; a new model needs a new clean set.

Locked test (October, before fresh-2): Instagram C1 and TikTok C2 sat within half a point of their lines; that is inside the noise of one test set. A
month-by-month check inside the training period (`results/month_folds.json`; train on earlier posts, score the next
month, Mar-Jun 2026) shows how large that noise is: TikTok day-30 F1 0.90-0.97, Instagram day-30 0.75-0.90, Instagram
day-14 0.56-0.93; more training data did not raise F1. So the TikTok F1 gap (0.003) is not a real shortfall, and the
Instagram day-14 gap is handled in the table: its "organic" calls carry `MODEL_NOTE` = "provisional: day-14 Instagram
score ..." until the post's day-30 score (518 posts in the 2026-10-07 export, `docs/VALIDATION.md`).

How the Instagram number moved (day 30, locked test, large boosts caught):

| Run | Change | Caught | Precision | Look at the locked test |
|---|---|---|---|---|
| v2 | labels as pulled | 82.6% | 92.3% | second (first for v2) |
| v2, same model | labels corrected for frozen opt-in | 91.3% (89.7% if the 11 SocAPI-paid dropped posts count as paid) | 90.8% | third |
| v2.1 | retrained on corrected labels | 89.6% | 93.9% | third |
| **v2.2 (in use until 2026-12-19)** | followers known at the horizon | **90.4%** | **93.9%** | fourth |

The model in use was fixed by rules set before each look (corrected labels, then the leak repair), not by which
result scored best on this test.

| Locked test (posts 2026-07-01 to 09-09), v2.2, labels corrected | Posts (paid) | Precision | Recall | F1 | ROC AUC |
|---|---|---|---|---|---|
| TikTok day 14 / 30 / 60 | 689 (68) / 755 (131) / 450 (104) | 0.95 / 0.94 / 0.99 | 0.79 / 0.92 / 0.88 | 0.86 / 0.93 / 0.93 | 0.97 / 0.98 / 0.97 |
| Instagram day 14 / 30 / 60 | 571 (82) / 631 (126) / 439 (111) | 0.88 / 0.94 / 0.95 | 0.72 / 0.85 / 0.87 | 0.79 / 0.89 / 0.91 | 0.92 / 0.97 / 0.98 |

TikTok v1 vs v2 in the same date window (738 vs 758 posts): F1 0.926 -> 0.931, AUC 0.964 -> 0.977. The day-60 model was
added after the targets were set and has no target.

**Frozen opt-in** (`results/optin_staleness.json`, `sql/13`): on 2,177 of 6,030 Instagram posts with opt-in, the opt-in
count had not changed for 7+ days at the latest read while public views grew 5%+. The ratio then falls with no paid
views, so organic posts got "paid" labels. Corrected: the ratio is taken at the start of the final unchanged opt-in run;
a gap that appears only after the freeze gives no label (day 30: 207 Instagram labels). Check: SocAPI shows paid plays
on 11 of 68 dropped test posts vs 60 of 126 kept paid posts and 11 of 501 organic posts. Before the fix, no public
feature tried on train moved day-30 Instagram past about 87% (`results/ig_miss_audit.json`, plan amendment 3).

## Validity (what keeps the numbers honest)

- **No paid information in model inputs.** Only public views, likes, comments, shares and followers up to the model
  day (14, 30 or 60; followers fixed in v2.2), and the same creator's earlier posts. `detector/features.py` and `detector/features_v2.py` assert
  that no paid date, boost flag, ad name, spend, opt-in or SocAPI field is a feature.
- **Targets before tests.** v2 targets were written before any v2 experiment. Every v2 change (features, day-60 model,
  calibration, the frozen opt-in label rule) was chosen on train cross-validation and logged in the plan before it was
  applied to held-out posts. The locked
  test was used once for v1, once for v2, once after the label fix and once after the leak repair (fourth look); the
  fresh posts three times. The clean test since then is fresh-2 (posts published after 2026-09-24): day 14 scored once on
  2026-10-22, day 30 once on 2026-12-19 (decided v2.3; above).
- **Locked test by time** (train before 2026-07-01). Model family (13 candidates) and threshold chosen on train only,
  with 5-fold CV grouped by creator. Re-running the code on the same input files reproduces the test scores exactly.
  A new pull does not: paid links arrive weeks late, so old labels change (TikTok day-14 train: 240 paid posts in
  October, 295 in December; `results/rebuild_check.json`). The input files' SHA-256 values are saved with each refit
  (`results/refit_2026-12-19/inputs.json`).
- **Monitoring.** `detector/accuracy_check.py` scores posts 60-120 days old each month and alerts on a drop of more than
  10 points. Tests and a leak check run on every push (`.github/workflows/tests.yml`).
- **Organic truth** = Instagram opt-in views (equal to public before a boost: ratio 1.001, 117 posts). The organic curve
  is built from unboosted posts only; fitted factors use leave-one-out; the curve back-test uses a creator split.
- **Uncertainty:** creator-cluster bootstrap for classifier intervals; 2,000 random 10-post groups for campaign errors.
- Details and caveats: `docs/VALIDATION.md`.

## Daily paid classification table

`pipeline/run_daily.py` runs `sql/05` (evidence + organic inputs; Instagram opt-in evidence uses the last read where
opt-in still changed), marks Instagram posts with live opt-in >= 90% of public views as `ORGANIC_MEASURED`, scores the other posts with no evidence (longest model the post's data allows: day 60,
then 30, then 14), adds the organic
estimate (`reconcile/estimate.py`) with a likely range, sets `REPORTING_ACTION`, and MERGEs into
`PAID_CLASSIFICATION__POST` (`sql/09`). The logic is tested offline (`python3 -m tests.test_pipeline`), and the full run
has worked end to end from exported files (2026-12-19). The Snowflake read/write path is NOT tested in Snowflake yet.
The recommended way in is a stored procedure and a task in a BI sandbox (`pipeline/snowflake_proc.py`,
`sql/17_snowflake_daily_task.sql`, `docs/DEPLOY.md`).

## All-post export (Parquet)

`python3 -m pipeline.run_daily --flags data/flags.csv --optin-live data/optin_live.psv --tier-changes data/optin_tier_changes.psv --parquet outputs/paid_classification_<date>.parquet`
(model inputs default to `data/v2_raw.psv` = `sql/11`, `data/v2_extra.psv` = `sql/12`, `data/v2_followers.psv` = `sql/14`; daily views `data/view_series.psv` = `sql/15`;
`--snowflake` runs the same SQL directly)
writes one row per Instagram / TikTok campaign post (git-ignored; row-level). Column names are the UPPERCASE
table columns. Join back to Snowflake on `POST_SCRAPER_REFERENCE_KEY` + `POST_PLATFORM` (BIRA mart).
To put it in Snowflake, run `sql/10_sandbox_test_load.sql` in a worksheet: it loads a 500-row test file into
`DM_BUSINESS_INTELLIGENCE.SANDBOX_YOURNAME` first, with expected check results, then the full file. Key columns:

| Column | Meaning |
|---|---|
| `REPORTING_ACTION`, `REPORTING_REASON` | what to do with the post in an organic report (`KEEP`, `KEEP_ORGANIC_PART`, `TRIM`, `WAIT`, `CHECK`) and why, in plain words (`docs/USER_GUIDE.md`) |
| `IS_PAID` | True / False; empty when the post has no paid record and the model could not score it |
| `PAID_BASIS` | `evidence` (tag, ad link, opt-in or SocAPI gap, opt-in >= 90% organic, manual date) or `model` |
| `PAID_STATUS`, `BOOST_EVIDENCE` | status and the strongest proof tier |
| `MODEL_SCORE`, `MODEL_THRESHOLD`, `MODEL_HORIZON_DAYS`, `MODEL_NOTE` | 0-1 score from the day-60, 30 or 14 model, cut-off from train, which model; note = reason when there is no score, or "provisional" for a day-14 Instagram "organic" |
| `ORGANIC_VIEWS_EST`, `ORGANIC_VIEWS_METHOD`, `ORGANIC_VIEWS_CONFIDENCE` | organic views: opt-in measured; opt-in at the freeze x organic curve when opt-in stopped updating; or pre-boost read x organic curve (known start date, or start found from the view jump) |
| `ORGANIC_VIEWS_LOW`, `ORGANIC_VIEWS_HIGH` | likely range: measured = the value; high and medium confidence +/-25%; low +/-50%; never above public views, never below the pre-boost read the estimate grew from |
| `PAID_VIEWS_ON_PLATFORM_EST` | public views - organic estimate (Instagram: paid views served on Instagram) |
| `VIEWS_PUBLIC_PREBOOST`, `PREBOOST_AGE_DAYS`, `PREBOOST_SOURCE` | the pre-boost read the estimate used, and where it came from: `known start date` or `view jump` |
| `BOOST_START_DATE`, `BOOST_START_DETECTED_DATE` | known start (first spend or manual paid date); for `view jump`, the earliest day the boost can have started |

## Boost start from the view jump

Boosted posts with no start date (model flags; evidence with no spend or paid date) had no pre-boost read, so no organic
estimate. `reconcile/boost_start.py` finds the start in the daily public views (`sql/15`): the first interval where views
grow far faster than the organic curve for that age (x 1.15 after day 3; organic posts stay within about x 1.03-1.27),
the jump is not rounding noise, and views stay above the organic path. A first jump before day 3 is not used (early organic
spikes look the same; an estimate from a day 0-2 read was 57% off). A known start date always wins.

Test (`python3 -m reconcile.boost_start_eval`, `results/boost_start_eval.json`): settings chosen on half of the posts,
scored once on the other half.

| Check (held-out half) | Result |
|---|---|
| Instagram organic vs opt-in | median error 13.5%, 75% within 25% (242 posts); known-date method: 11.5% |
| by confidence: high (day 14+) / medium (7-13) / low (3-6) | 8.1% / 15.7% / 16.6% |
| Instagram paid = public - organic estimate | median error 0.3%, 88% within 10% (241 posts) |
| TikTok vs the known-date estimate | median difference 1.6%, 87% within 25% (340 posts) |
| TikTok start vs ad logs | 193 of 240 picked reads hold <= 5% paid views; 47 are too late |
| False alarms on organic posts | Instagram 3% (221 posts), TikTok 7% (141 posts) |

Effect on the daily table (2026-10-08 export): 934 more boosted posts get organic and paid
estimates. Boosted posts with an organic / paid split: Instagram 87%
(was 71%), TikTok 68% (was 44%).
Caveat: TikTok organic after a boost still has no ground truth; the TikTok checks above test the start date, not organic.

## How to run

```bash
pip install -r requirements-lock.txt    # exact versions the 2026-12-19 results used (Python 3.13); requirements.txt = ranges
# exports (Snowflake -> data/, git-ignored): sql/02 -> data/detector_dataset_v2.psv, sql/06 -> data/recon_panel_ig_full.psv,
# sql/08 -> data/tagged_paid_posts.csv
python3 -m detector.train_eval        # train, select, test once; models/ + results/detector_report.json
python3 -m detector.evaluate          # every classification output -> results/classification_metrics.json
# model v2 (sql/11 -> data/v2_raw.psv, sql/12 -> data/v2_extra.psv, SocAPI latest plays -> data/socapi_ig.psv)
python3 -m detector.train_v2 --develop --develop2   # train-only CV for every candidate -> results/model_v2_selection.csv
python3 -m detector.train_v2 --final  # fit on train, score locked test + fresh posts once -> models/, results/model_v2_report.json
python3 -m detector.v2_targets        # C1-C6 scorecard -> results/model_v2_targets.json
python3 -m detector.evaluate_v2       # every output -> results/classification_metrics_v2.json
python3 -m detector.ig_miss_audit     # why Instagram misses -> results/ig_miss_audit.json
# frozen opt-in fix (plan amendment 4; sql/13 -> data/optin_staleness.psv)
python3 -m detector.v2_relabel_check  # same v2 models, corrected labels -> results/model_v2_relabel.json
python3 -m detector.train_v2 --v21 && python3 -m detector.train_v2 --v21 --final   # Instagram v2.1 on corrected labels
python3 -m detector.combine_v21 && python3 -m detector.v2_targets --v21 && python3 -m detector.evaluate_v2 --v21
python3 -m detector.optin_staleness_summary   # -> results/optin_staleness.json
# leak repair (plan amendment 5; sql/14 -> data/v2_followers.psv): same configurations, refit
python3 -m detector.train_v2 --v22 --final && python3 -m detector.v2_targets --v22 && python3 -m detector.evaluate_v2 --v22
python3 -m detector.month_folds       # month-by-month noise and learning curve, training period only -> results/month_folds.json
python3 -m detector.fresh2_eval --data data/fresh2 --data-date <date>   # clean test (posts after 2026-09-24)
# 2026-12-19 refit and fresh-2 day 30 (plan amendment 6; the October model files were lost)
python3 -m detector.train_v2 --v22 --final --fit-only && python3 -m detector.train_v2 --v23 --final --fit-only
python3 -m detector.fresh2_eval --data-date 2026-12-19 --pub-to 2026-10-09 --out results/fresh2_eval_day30.json
python3 -m detector.fresh2_eval --data-date 2026-12-19 --role "wider check" --out results/fresh2_eval_day30_all.json
python3 -m detector.rebuild_check --data-date 2026-12-19      # October vs December, label lag -> results/rebuild_check.json
python3 -m detector.accuracy_check --data-date 2026-12-19     # monthly check -> results/accuracy_check_<date>.json
python3 -m reconcile.analyze          # subtraction test on Instagram -> results/reconciliation.json
python3 -m reconcile.analyze_tiktok   # TikTok + curve back-test -> results/reconciliation_tiktok.json
python3 -m reconcile.boost_start_eval # view-jump start test (sql/15 -> data/view_series.psv) -> results/boost_start_eval.json
python3 -m reconcile.missing        # predict the parts we do not measure + daily-table coverage -> results/predict_missing.json
python3 -m reports.build_report       # reports/boost_report.html
python3 -m tests.test_pipeline        # offline checks of the daily pipeline logic
python3 -m pipeline.run_daily --flags data/flags.csv --series data/view_series.psv --run-date <date>   # offline daily run
python3 -m pipeline.summarize_run outputs/paid_classification_<date>.csv --scope "<which posts>"   # aggregates only
```

| File | Purpose |
|---|---|
| `sql/01_ad_to_post_link_coverage.sql` | How many posts the ad tables can link |
| `sql/02_detector_features_and_labels.sql` | Training / test table: 30-day public features + labels |
| `sql/03_view_reconciliation.sql` | Phase 1: public vs opt-in vs SocAPI vs paid plays |
| `sql/04_llm_cortex_eval.sql` | LLM baseline in Snowflake Cortex |
| `sql/05_boost_flags.sql` | Daily input: evidence tier (post-ID tag first) + organic-estimate inputs |
| `sql/06_reconciliation_panel.sql` | Post x day panel for the subtraction test (public, opt-in, SocAPI, paid by placement and metric) |
| `sql/07_organic_curve.sql` | Organic growth curve from unboosted posts |
| `sql/08_tagged_paid_posts.sql` | The paid team's tagged posts and whether our link rules find them |
| `sql/09_paid_classification_table.sql` | Table DDL + MERGE for the daily table (not executed) |
| `sql/10_sandbox_test_load.sql` | Load the Parquet export into a BI sandbox schema: test file first, with checks |
| `sql/11_v2_features_and_labels.sql` | Model v2 input: views / likes at many ages, day-14 and day-30 labels |
| `sql/12_v2_jump_features.sql` | Model v2 input: likes per new view in the biggest jump, day-60 values and label input |
| `sql/13_optin_staleness.sql` | Where the Instagram opt-in count stopped updating (label and evidence fix) |
| `sql/14_v2_horizon_followers.sql` | Follower count known at day 14 / 30 / 60 (v2.2 leak repair) |
| `sql/15_view_series.sql` | Daily public views, days 0-90, for the view-jump boost start |
| `sql/18_tiktok_watch_time.sql`, `detector/watch_time_check.py` | Read-only watch time per TikTok post, and the watch-time check of false alarms (rule in `docs/IMPROVEMENT_PLAN.md`) |
| `sql/16_unlinked_ads_check.sql` | Read-only check: ads our TikTok link misses (no item id, or item not tracked) vs the false alarms of one client; keys set at run time, not stored |
| `sql/17_snowflake_daily_task.sql` | For a person: run the daily table inside Snowflake (package check, stage, procedure, read-only call, 500-post test write, task), with undo |
| `docs/IMPROVEMENT_PLAN.md` | v2 targets and every change, logged before the held-out evaluation |
| `docs/USER_GUIDE.md` | How to read and use the daily table (for reporting teams) |
| `docs/MODEL_CARD.md` | The model in use: inputs, labels, results on new posts, known limits |
| `docs/DEPLOY.md` | How to run it daily in Snowflake (route A: procedure and task by the BI team; route B: service user), checks, monthly check, retrain and rollback |
| `reconcile/` | Subtraction test, TikTok check, organic curve, production organic estimate, coverage from the daily table |
| `detector/` | Features, train / test protocol, full evaluation, scoring |
| `pipeline/`, `tests/` | Daily run, run summary and offline tests (`.github/workflows/tests.yml` runs them on every push); `pipeline/snowflake_proc.py` = the same run as a Snowflake procedure, `package_proc.py` builds its code file, `proc_check.py` checks it against the offline run, `bundle_check.py` checks the exact upload files |
| `skills/vn-boosted-post-check/` | Skill for the standard BIRA data pull: spine SQL with the paid check (evidence query now, daily table later), placeholder fill script, test cases |
| `detector/build_compare.py` | Compares two builds of a model on the same posts (used for the Snowflake build) |
| `reports/` | HTML report builder and output |
| `llm/` | LLM prompt, scorer, local-model harness |
