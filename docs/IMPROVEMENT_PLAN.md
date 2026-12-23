# Model v2: what "predicts correctly" means (written before any v2 experiment)

Date: 2026-10-08. Baseline = model v1 (locked test, posts published 2026-07-01 to 2026-09-09).

## Baseline (v1, locked test)

| | TikTok | Instagram |
|---|---|---|
| F1 / precision / recall | 0.93 / 0.94 / 0.92 | 0.77 / 0.92 / 0.66 |
| Posts the model can score | about 65% of all posts (needs 28 days and 5 public reads in days 0-30) | |

Error analysis on TRAIN out-of-fold scores only (Instagram): boosts that add up to 40% of public views are caught
9-29% of the time; boosts with 40-95% paid are caught 79-93%; over 95% paid, 99%. Boosts that start on days 21-28 are
caught 41% of the time (the 30-day window closes before the lift shows).

## Targets (all must hold; measured once on held-out data)

| # | Target | Why |
|---|---|---|
| C1 | **Material boosts**: recall >= 0.90 at precision >= 0.90, each platform. Material = Instagram paid share >= 40% of public views (opt-in measured), any Instagram ad-linked or tagged boost, any TikTok ad-linked or tagged boost. | These are the boosts that change organic totals. |
| C2 | All boosts: F1 Instagram >= 0.80 (v1 0.77), TikTok >= 0.93 (keep). | No loss on the full label set. |
| C3 | Calibration error (ECE) <= 0.05 per platform. | A score of 0.8 should mean about 80% paid. |
| C4 | Coverage: >= 85% of posts at least 14 days old get a score, and the day-14 model's F1 is within 0.05 of the day-30 model on the same test posts. | v1 scores only about 65% of posts and only after day 28. |
| C5 | Fresh holdout (posts published 2026-09-10 to 2026-09-24, never used before): C1 holds within its 95% interval. | Proof on data no one has looked at. |
| C6 | Every tagged paid post whose boost starts inside the model window is flagged. | Gold check. |

## Rules that keep it honest

- No paid field is a model input (paid date, boost flags, ad names, spend, opt-in, SocAPI). Asserted in code.
- Time split unchanged: train = published before 2026-07-01. All feature, model and threshold choices use train
  cross-validation grouped by creator. The v1 locked test is used once more, for the final v2 model only
  (second look; stated in the report). The fresh holdout is used once.
- Thresholds are set on train out-of-fold scores.
- Every test result is reported, including targets that are missed.

## Amendment 1 (2026-10-08, after the data pull, before any v2 model was trained)

The v2 data pull (`sql/11`) shows that about 11,000 of the 41,484 campaign posts have no public read in their first
60 days (tracking starts late or never). No model on public data can score them. C4 is therefore measured on posts
that are tracked early: **>= 85% of posts at least 14 days old that have a public read by day 7 get a score.**
Untracked posts are reported separately as a data gap, not a model result.

Threshold rule (fixed now): on train out-of-fold scores, take the threshold with the highest F1 among thresholds whose
out-of-fold precision is at least 0.90; if none reaches 0.90, take the max-F1 threshold.

## Amendment 2 (2026-10-08, during train-only development, before any held-out evaluation)

- Feature sets compared on train CV: `base` (public curve, jump, like and engagement features up to day H) and
  `base+creator` (adds the post's day-H views vs the median of the same creator's earlier posts; public data only).
  Model family, settings and feature set are all picked by highest train CV PR AUC.
- Calibration rule: if the picked model's train out-of-fold ECE is above 0.05, wrap it in isotonic calibration fitted
  with creator-grouped 5-fold CV on train, and pick the threshold on the calibrated out-of-fold scores.

## Amendment 3 (2026-10-08, after round-1 train-only development, before any held-out evaluation)

Round 1 (train CV, 96 fits): TikTok meets C1 on train CV at day 30 and day 14 (material recall 0.95 / 0.96 at precision
>= 0.95). Instagram does not: material recall 0.86 (day 30) and 0.80 (day 14) at precision 0.90.

Train-only error analysis (Instagram, day 30, out-of-fold):
- The 107 missed material boosts look organic on every public signal: reach vs followers 0.28 (organic 0.13, caught
  boosts 3.26), likes per view 0.020 (organic 0.020, caught boosts 0.003). Against the same creator's earlier posts,
  likes per view do not drop (+0.06 log10), but a 58% paid share (their median) should halve them.
- Independent check with SocAPI play counts: 12 of 34 missed opt-in-only boosts show > 25% non-organic plays (caught:
  192 of 334; organic: 21 of 1,034). So some misses are real boosts that public data cannot see by day 30, and some
  labels are doubtful.
- 17 of 23 ad-linked boosts with < 20% paid share by day 30 start on days 15-28: the window closes before the lift.
- False alarms are real organic posts: 2 of 38 with SocAPI data show paid plays.
- No change tried on train CV moved Instagram material recall past 0.87: likes per new view during the biggest jump,
  creator norms (likes per view, early share, reach), more sample weight on material boosts, or the lowest threshold
  with precision >= 0.90.

Changes (all decided on train CV only):
1. Feature set `base+creator+jump+cnorm` (sql/12: likes per new view during the biggest view jump, jump age, views at
   days 25 / 28; creator norms) joins the comparison. Pick rule unchanged: highest train CV PR AUC.
2. A day-60 model (labels: paid evidence with first spend in [publish - 3, publish + 58] or Instagram opt-in / public
   < 0.80 by day 60; organic rules as lab30, with opt-in by day 60). It is to catch boosts that start after day 21.
   It is exploratory: C1-C6 stay on the day-30 and day-14 models. Its test result is reported apart. In the daily table
   the longest horizon a post has wins (60, then 30, then 14).
3. The pre-registered targets and material definition do not change. On the train-CV evidence above, Instagram C1 is
   expected to fail; it is reported as measured.

## Amendment 4 (2026-10-08, after the v2 held-out evaluation; label rule chosen on train only)

Finding (train posts only, `sql/13_optin_staleness.sql`): the Instagram opt-in count often stops updating while public
views keep growing, so opt-in / public falls with no paid views. 34% of missed opt-in-only "boosts" in train had a flat
opt-in series in days 0-30 (caught boosts 2.5%, organic 2.5%). Rule tested on train opt-in-only positives (day 30):
opt-in frozen >= 7 days at the end of the window while public grew >= 5%: 168 posts, SocAPI shows paid on 29 of 100
(not frozen: 187 of 340); the v2 model catches 46% of them (not frozen: 90%). Results were the same for 3-10 days and
5-10% growth, so the rule is not tuned to one cut.

Label correction (Instagram only; TikTok labels do not use opt-in):
- Stale opt-in at horizon H = the opt-in value has not changed for >= 7 days at the last read up to day H, while public
  views grew >= 5% over those days.
- For stale posts, the opt-in ratio is taken at the last read where opt-in was still updating:
  o_valid = opt-in at the freeze / public at the freeze = o_H x (1 + public growth since the freeze).
- P = paid evidence inside the window, or o_valid < 0.80. A gap that appears only after opt-in froze gives no label.
  Material uses o_valid <= 0.60. Organic (N) rules do not change.

How it is used, in this order, and reported as such:
1. Re-measure: the v2 models do not change; locked test and fresh labels are corrected. This is a third look at the
   locked test and a second look at the fresh posts, with no model choice made on them.
2. Retrain (v2.1): Instagram candidates re-run on corrected train labels with train-only CV; the same pick rules.
   Its locked-test result is a third look and is labelled so. New posts (published after 2026-09-24) are the next clean test.
3. Production: `MEASURED_OPTIN_GAP` and the opt-in organic estimate must use the last live opt-in read (sql/05 change).

## Amendment 5 (2026-10-08, leak repair after an independent leakage audit)

Found by the audit (train-only checks): (1) `followers` is the median over reads on days 0-60 (sql/11), so the day-14 and
day-30 models see follower counts from after their window (features log_followers, log_vtf, creator_rel_vtf; 4 of the 6
production models). Dropping the three features entirely lowers train-CV PR AUC by only 0.002-0.008, so the leak is
small, but it is a leak. (2) Day-30 eligibility uses the last read up to day 60, not day 30.

Repair, decided before any re-evaluation:
- Followers at horizon H = median of reads on days 0..H (`sql/14_v2_horizon_followers.sql`); day-30 eligibility uses the
  last read up to day 30.
- Same model configurations as picked before (algorithm, settings, feature set: TikTok from v2 development, Instagram
  from v2.1 development). Each model is refit on train; calibration rule and threshold rule unchanged (train out-of-fold).
- Run name v2.2 (new files; v2 and v2.1 results stay as they are). Evaluated on the locked test (fourth look) and fresh
  posts (third look); both before and after are reported.
- Not changed: posts whose paid evidence starts after the model window have no label and are not evaluated. In the daily
  table those posts get their status from the evidence, never from the model, so the evaluation matches where the model
  is used.

## Amendment 6 (2026-10-08, after v2.2): no more looks at the locked test

The locked test has been used four times; it can no longer separate small differences (C1 and C2 sit within half a point
of their lines). From now on:
- Model search is re-run on train cross-validation only, with the repaired inputs (corrected labels, followers at the
  horizon): both platforms, days 14 / 30 / 60, feature sets `base+creator` and `base+creator+jump+cnorm`, the same 12
  candidates and pick rules (run name v2.3, `results/model_v2_3_selection.csv`).
- The next clean test is "fresh-2": posts published after 2026-09-24, never used. Day-14 models are scored when those
  posts reach day 14 (from about 2026-10-21), day-30 models from about 2026-11-06. v2.2 and the v2.3 candidate are both
  scored once on fresh-2 with the C1-C6 rules; the one that passes more targets (ties: v2.2, already in use) is used.
- Production stays on v2.2 until then.
- Pre-2025 posts were checked as a possible holdout: none exist in the BIRA mart, so fresh-2 is the only clean option.

### Fresh-2 result, day 14 (2026-10-22)

Data pulled 2026-10-22 (sql/11-14, all posts, into data/fresh2/); posts published 2026-09-25 to 2026-10-09 with a day-14
read: 188 Instagram (27 paid) and 191 TikTok (10 paid). Scored once with `detector.fresh2_eval`; v2.3 models were fitted
on train before this (fit only, no test scoring).
- v2.2: TikTok precision 71.4%, recall 100%, F1 0.833, calibration error 0.019; Instagram precision 90.0%, recall 66.7%,
  large boosts caught 65.4%, F1 0.766, calibration error 0.076. Instagram tagged posts flagged: 2 of 8.
- v2.3: TikTok precision 66.7%, recall 100%, F1 0.800; Instagram identical to v2.2 (same configuration picked).
- Targets passed: v2.2 2, v2.3 2 (TikTok C3, and TikTok C6 by default: no tagged TikTok posts). Tie: **v2.2 stays.**
- C4 (day 14 vs day 30) cannot be checked until the day-30 scores. Day-30 check: from about 2026-11-06, same posts.
- Missed Instagram boosts are mostly boosts that start at publish (6 of 8 tagged boosts started on day 0-8 and were
  missed); no change is made on the strength of this look, so it stays a clean result.


### Fresh-2 result, day 30 (2026-12-19)

Data pulled 2026-12-19 (sql/11-15 and the sql/05 flags, all posts, into data/fresh2/). One change from the plan,
recorded in the result file (`models_note`) when it was scored: the October model files were lost with an old container, so v2.2 and v2.3 were refit from the same
recipes on train posts (published before 2026-07-01) from the new pull (`train_v2 --v22/--v23 --final --fit-only`,
`results/refit_2026-12-19/`), then scored once. The refit is not an exact copy of October (`results/rebuild_check.json`):
- Train labels changed after October because paid links arrive late (TikTok day 14: 976 posts with 240 paid, now 1,097
  with 295). Thresholds are re-chosen on train, so they move too.
- TikTok day-30 v2.2: October picked leaves=31 from an exact cross-validation tie, before the fixed tie-break (commit
  f7ebe05); the refit picks leaves=15 by that rule.

Decision set: the same publish window as the day-14 look (published 2026-09-25 to 2026-10-09), day-30 model
(`results/fresh2_eval_day30.json`, role "decision"). TikTok 248 posts (48 paid), Instagram 251 (57 paid).
- v2.2: TikTok precision 76.8%, recall 89.6%, F1 0.827; Instagram precision 96.1%, large boosts caught 89.1%, F1 0.907.
- v2.3: TikTok the same counts (43 right, 13 wrong, 5 missed) from different scores (ROC AUC 0.931 vs 0.951); Instagram precision 94.3%, large boosts caught 90.9% (50 of 55 vs 49 of 55), F1 0.909.
- Targets passed: v2.2 3 (Instagram C2, C3; TikTok C4), v2.3 4 (adds Instagram C1). C4 compares F1 on the posts scored
  at both day 14 and day 30 (TikTok 223 posts: 0.772 / 0.793 at day 14 vs 0.750 at day 30, pass; Instagram 194 posts:
  0.833 vs 0.905 / 0.907, fail; `c4_matched`). Only the F1 half of C4 is tested; the coverage half is not computed. **v2.3 is used** from 2026-12-19
  (`pipeline/run_daily.py` V2_MODELS). The margin is one post; the two are practically the same model.
- C6 missed on both platforms by both versions: tagged paid posts flagged by any of the day-14/30/60 models, TikTok 22
  of 25, Instagram 13 of 16.

Two other reads of the same pull, not used for the decision:
- Wider check (`results/fresh2_eval_day30_all.json`): every eligible fresh-2 post (day 30: published to 2026-11-21).
  Tie, 4 and 4. v2.3 day 30: Instagram 1,026 posts (312 paid), precision 95.7%, recall 84.6%; TikTok 769 (175 paid),
  71.0% and 88.0%.
- Label lag (`results/fresh2_eval_day14_rescore.json`): the day-14 look re-scored. TikTok paid labels went from 10 to 27
  (tagged posts 0 to 15), Instagram from 27 to 33. Accuracy on young posts is graded against an incomplete answer key.

Looked at after the decision, no change made on its strength: 45 of 63 TikTok false alarms (v2.3, day 30, wider check)
are from one client (466 of the 769 TikTok posts). Its 45 false alarms reach a median 49.9x followers by day 30 (its
paid flagged posts 20.6x, its organic not flagged 0.04x; all clients: false alarms 21.8x, paid 4.2x). Without that
client: precision 87.2%, recall 85.4% (`results/false_alarms_v2_3_day30.json`).

Unlinked-ad check (`sql/16_unlinked_ads_check.sql`, `results/unlinked_ads_check_2026-12-19.json`), to test the guess that
these are boosts our link misses. The client has one active TikTok ad account in the warehouse. 92% of its creator-video
spend (2026-09-25 to 2026-12-18) links to a tracked post; Smart+ creator ads with no item id are 1% and start
2026-12-03, after all 45 posts were published; most no-item-id spend (95%) is brand-made video. By creator name, the
unlinked ads match 3 of the 45 false alarms (2 in the label window), against 13 of 390 organic posts not flagged.
**Result: not supported.** The 45 posts were paid through a route the warehouse does not hold, or are real organic
hits. UNVERIFIED until the paid team confirms.

After this look fresh-2 is used. From here:
- Monitoring only: `detector/accuracy_check.py` each month on posts 60-120 days old (no model choice is made on it).
  2026-12-19: Instagram precision 93.8%, recall 82.6% (411 posts, 109 paid); TikTok 78.5% and 89.9% (353, 69): no alert.
  Re-run with the 1.9.1 build in use (see Build for Snowflake): Instagram recall 83.5%, the rest unchanged.
  Those posts are also in the clean test, so this first run cannot show a drop; posts outside it enter from February 2027.
- A new model needs a new clean set (posts published after 2026-12-19) and a rule written here before it is scored.
- Training files are frozen with each refit (SHA-256 in `results/refit_<date>/inputs.json`) so a model can be rebuilt.

### Blind check by the paid team (rule written 2026-12-19, before any answer)

Purpose: an outside check of the TikTok caveat that our own data cannot settle. The paid team gets 40 TikTok posts from
the client with most false alarms (v2.3, day 30, wider check), shuffled, with no group shown:
- 20 false alarms (model said paid, no paid record), drawn at random from the 45;
- 10 confirmed paid posts (ad-linked) and 10 organic posts (model said organic), as controls.

Question per post: "Was this post boosted or promoted? (Yes / No / Not sure)", and if yes, how and from which account.
The answer key stays private (it holds post ids). `detector/blind_check.py` scores the returned sheet and writes counts
only to `results/blind_check_<date>.json`. Rule, applied in this order:
1. Every post needs an answer, else "incomplete".
2. Method check: at least 8 of the 10 confirmed paid posts marked "Yes", else "inconclusive" (the lookup misses known
   boosts). More than 2 of the 10 organic controls marked "Yes" is reported as a flag (our organic labels may miss boosts).
3. More than 5 of the 20 false alarms "Not sure": "inconclusive".
4. 14 or more of the 20 false alarms "Yes": mostly boosts our data misses. Add the route they name as a label source,
   re-label, and re-test on a new clean set.
5. 6 or fewer "Yes": mostly organic hits. The model over-flags viral organic TikTok posts; keep the caveat in reports and
   add a viral-hit rule, tested on a new clean set.
6. 7 to 13 "Yes": mixed. Report both shares; neither reading holds alone.
No model or threshold changes on the result alone; any change goes through a new clean test.

### Build for Snowflake (rule written 2026-12-19, before the comparison)

To run the daily table inside Snowflake (a stored procedure and a task, no outside server), the models must load in
Snowflake's Python. Snowflake offers scikit-learn 1.9.1 at most (Python 3.12 and 3.13, checked 2026-12-19). The v2.3
files were built with 1.10.0 and do not load in 1.9.1 (`TypeError` in the tree loader, checked 2026-12-19). One result
was seen before this rule was written: the TikTok day-60 model rebuilt with 1.9.1 picks the threshold 0.62, not 0.63.

v2.3 rebuilt with scikit-learn 1.9.1 (same recipe, same frozen files: `results/refit_2026-12-19/inputs.json`) replaces
the 1.10.0 build only if both hold:
1. On every scored fresh-2 post (2026-12-19 pull), its paid / not-paid call agrees with the 1.10.0 build on at least 98%
   of posts, per platform.
2. On the decision set (`results/fresh2_eval_day30.json`: published 2026-09-25 to 2026-10-09) it passes at least as many
   targets as the 1.10.0 build (4).

If either fails, keep the 1.10.0 build and run outside Snowflake (service user, `docs/DEPLOY.md` section 1).

**Result (2026-12-19): the 1.9.1 build replaces the 1.10.0 build** (`results/snowflake_build_check.json`).
1. Same call on 99.89% of Instagram fresh-2 posts (5 of 4,424 differ) and 99.97% of TikTok (1 of 3,048): pass.
2. Decision set: 4 targets for both builds, passed and failed in the same places: pass.
Two of six thresholds moved by 0.01 (TikTok day 60: 0.63 to 0.62; Instagram day 30: 0.53 to 0.52). TikTok results are
identical; Instagram day 30 finds one more paid post on each fresh-2 set (`results/fresh2_eval_day30_sklearn_1.9.1.json`,
`results/fresh2_eval_day30_all_sklearn_1.9.1.json`). In the daily table, 4 of 9,570 posts change their reporting action.
Checks behind the result: rebuilt with 1.10.0, the recipe reproduces the files in use exactly (largest score
difference 3e-16), and the decision-set evaluation reproduces exactly. The 1.10.0 build is archived, not deleted.
`requirements-lock.txt` now pins Snowflake's versions, so the next build loads in both places.

### Watch-time check of TikTok false alarms (rule written 2026-12-19, before the numbers)

Purpose: a second look at the TikTok caveat, on a signal the model never uses. Paid TikTok views are often short
(a viewer scrolls past an ad), so paid posts should have a lower watch share than organic posts. If the false alarms
watch like paid posts, that supports "boosts our data misses"; if they watch like organic posts, it supports "real
false alarms". It is evidence, not proof: a viral organic post can also be watched briefly. The caveat stays
UNVERIFIED, and the blind check rule above does not change, whatever this shows.

- Signal: watch share = average view duration / video length, from the warehouse's cumulative post data at the latest
  observation (`sql/18_tiktok_watch_time.sql`); median over sources when a post has more than one; posts with either
  value missing or 0 are left out.
- Groups (TikTok, v2.3, day 30, wider check, as in `results/false_alarms_v2_3_day30.json`): paid flagged (paid label,
  model paid), organic clear (organic label, model not paid), false alarms (organic label, model paid).
- Main reading: the client with most false alarms (same client as the blind check). Second reading: all clients.
- Cut: the one watch share that best splits paid flagged from organic clear (largest sensitivity + specificity, paid on
  the side of the lower median). It must reach a balanced accuracy of at least 0.70, else the result is "unclear:
  watch share does not split paid from organic".
- Result, main reading: 70% or more of false alarms on the paid side = "supports boosts our data misses"; 30% or less =
  "supports real false alarms"; between = "mixed". Fewer than 20 false alarms with a watch share = "unclear: too few".
- If the main and second readings disagree, report both and call the result "mixed".

Seen before this rule: how many TikTok posts have a watch time (about 1,900 published 2026-09-25 to 2026-12-19), and
one post's values (1.2 s on an 88 s video) whose group was not looked at. No model or threshold changes on the result.

**Result (2026-12-19): supports boosts our data misses** (`results/watch_time_check_2026-12-19.json`).
- Main reading (the client with most false alarms): typical watch 1 s for the false alarms, 4 s for paid flagged, 8 s
  for organic clear (watch share 1.7%, 5.9%, 13%). The cut (watch share 0.088) splits paid from organic with balanced
  accuracy 0.84. 33 of the 34 false alarms with a watch time are on the paid side (97%).
- All clients: balanced accuracy 0.81; 36 of 40 false alarms on the paid side (90%). Both readings agree.
- Coverage: 34 of the client's 45 false alarms, 17 of its 31 paid flagged, 281 of its 390 organic clear have a watch time.
Looked at after the result: among organic posts, higher reach goes with longer watches, not shorter (22 posts at half
their followers or more: watch share 18%). But no confirmed organic post reaches 5x its followers, and the 40 false
alarms with a watch time reach a median 54x, so a viral organic hit at that reach cannot be ruled out. The caveat stays UNVERIFIED; the paid
team's blind check decides.

### Reach-flag check (rule written 2026-12-20, before the numbers)

Purpose: `skills/vn-boosted-post-check` flags a post with no paid evidence when its views are 5 times its followers or
more. The 5x line came from TikTok posts only, after the watch-time result. This check tests the same line, unchanged,
on both platforms, and says how many known boosts it would catch.

- Set: fresh-2 wider check, v2.3, day 30, all clients (as in the watch-time check). Basis: views at day 30 / followers
  at day 30; posts with no follower count are left out. All posts, not only posts with a watch time.
- Groups: paid (paid label), organic clear (organic label, model not paid), false alarms (organic label, model paid).
- Per platform: posts in each group, and the share of each group at 5x followers or more.
- Result per platform: 1% or fewer of organic clear posts at 5x or more = "the 5x line holds"; more than 1% = "the 5x
  line flags organic posts too often", and the skill must say so for that platform. Fewer than 100 organic clear posts
  with a follower count = "unclear: too few".
- The share of paid posts at 5x or more is the share of recorded boosts that the flag would catch. It is a guide to
  boosts with no record only if those look like recorded boosts (not tested).
- The 5x line does not change on this result. A new line would need a new test on other posts.

Seen before this rule: the watch-time check's TikTok figures (379 organic clear posts with a watch time: none at 5x or
more, largest 3.51x; false alarms median 54x) and the 2 TikTok posts on the skill's test campaign (118x, 43x).
Instagram views per follower in this set: not looked at.

**Result (2026-12-20)** (`results/reach_flag_check_2026-12-20.json`):
- TikTok: **the 5x line holds.** 0 of 531 organic clear posts at 5x or more (largest 3.51x). Paid: 81 of 175 (46%).
  False alarms: 39 of 63 (62%). With no model (the skill's evidence mode), the flag marks 39 TikTok posts with no paid
  evidence; the model calls all 39 paid.
- Instagram: **the 5x line flags organic posts too often.** 13 of 702 organic clear posts at 5x or more (1.9%; the
  limit was 1%). Paid: 124 of 312 (40%). False alarms: 1 of 12. With no model, the flag marks 14 posts with no paid
  evidence; the model calls 13 of them organic.
- Decision after the result (not part of the rule): the skill flags TikTok posts only. On Instagram it would mostly mark
  viral organic posts and drop them from benchmarks. The 5x line did not change.
- Limit: the model also uses views and followers, so the TikTok agreement is not independent proof. The TikTok caveat
  stays UNVERIFIED until the paid team's blind check.

### Engagement per view as a second signal (2026-12-20, descriptive, no rule)

Looked at after the reach-flag result, because the skill's test campaign showed 2 reach-flagged TikTok posts with an
ER about 50 times below their account's usual ER. No rule was written before, so no cut-off is set from this
(`results/engagement_signal_check_2026-12-20.json`; fresh-2, labels at day 30, all clients).
- Recorded boosts get far fewer engagements per view: median ER 0.15% (TikTok, 234 posts) and 0.26% (Instagram, 392),
  against 4.55% (964) and 2.2% (1,023) for posts with no paid record.
- Against the creator's own usual ER: 8 of 140 TikTok posts with no paid record (5.7%) are 30 times or more below it;
  Instagram 0 of 207. Some of those 8 can be boosts with no record.
- Use in the skill: the reach-flag list shows each flagged post's ER beside its account's median ER, for an analyst.
  Supporting evidence only; the TikTok caveat stays UNVERIFIED until the paid team's blind check.

### Best organic estimate in the skill (rule written 2026-12-22, before the numbers)

Problem. For a boosted post, the skill gives the last read before the boost, or the day-one read. That is a floor: organic
views keep growing after the read. The skill does not show how far below the true organic count the floor is.

Truth. Instagram posts with an ad tag or a linked ad with spend, and an opt-in (creator account) count that still updates.
The opt-in count is organic only. TikTok has no such count, so TikTok stays UNVERIFIED.

Test posts. Published 2026-09-25 or later (none was in the 117-post test of 2026-10-08), last read at age 14 days or more.

Compared on the same posts, error = |estimate - truth| / truth:
- A, the read the skill uses now: newest read before the first spend day.
- B, that read x normal organic growth to the age of the last read (`reconcile/organic_curve_ig.csv`), capped at public views.
- C, for posts with no read before the first spend day: the day-one read, alone and x the same growth.

Rule. Add B to the skill as an extra column only if its typical (median) error is 15% or less, 70% or more of posts are
within 25%, and it beats A. Add C with growth only if its typical error is 25% or less. If not, the post gets no estimate.
The standard read, the rollup and the totals of the skill do not change in any case.

**Result (2026-12-22; BIRA copy of 14:05 ET that day): the rule fails for single posts.** 68 new posts with a read before
the boost: B has a typical error of 21.7% and 55.9% of posts within 25% (goal: 15% and 70%). A is worse: 29.8% and 33.8%.
C with growth, on the 16 new posts with a day-one read only: 35.7%. So the skill gets no estimate for one post.

Why the 2026-10-08 test was better (11.5%): the error depends on the age of the last read before the boost, and new posts
are boosted sooner. Truth here = the opt-in count at its last change, 14 days or more after publish and after the first ad day.

| Last read before the boost | Earlier posts (Sep 2025 to Sep 24, 2026): posts, typical error | New posts (Sep 25, 2026 or later): posts, typical error |
|---|---|---|
| Day 0-1 | 10, 30.5% | 17, 50.4% |
| Day 2-6 | 45, 17.9% | 47, 15.6% |
| Day 7-13 | 23, 7.3% | 6, 9.8% |
| Day 14 or later | 60, 2.7% | 1, 14.9% |
| All | 138, 7.1% | 71, 19.6% |

### Organic estimate for a total (rule written 2026-12-22, after the table above, before any group number)

Seen already: summed over all 68 new posts, A gives 52% of the true organic views and B gives 102%. That is one total, so it
is not a test. Test: 2,000 random groups of 10 new posts (published 2026-09-25 or later, boosted, opt-in truth, last read at
day 14 or later). Each post gets B if it has a read before the boost, else C with growth, as the skill would do.

Rule. Give the skill an estimate for a **total** (never for one post) only if 80% or more of the groups are within 25% of the
truth and the typical group error is 15% or less. The label is "estimated", with this error beside it. TikTok totals get the
same method and the label UNVERIFIED, because no TikTok truth exists.

**Result (2026-12-22): the rule passes, by a small margin.** 85 new boosted posts (71 with a read before the boost; the others
start from the day-one read), 2,000 random groups:

| Method | Groups of 10: typical error, within 25% | Groups of 25 |
|---|---|---|
| Estimate (read x normal organic growth) | 12.0%, 82.0% | 6.8%, 96.8% |
| Read alone (what the skill reports now) | 40.6%, 6.6% | 44.1%, 0.1% |

Over all 85 posts, the estimate is 104% of the true organic views and the read alone is 52%. The middle 80% of the groups of
10 are between -17% and +30%. Saved in `results/organic_estimate_check_2026-12-22.json`. The skill gives this total as a
second number, with the label "estimated". The standard read stays the reported number.

**Second look (2026-12-22, after the rule).** Two more analysts rebuilt the test from the base tables and got the same result:
82% to 84% of groups of 10 within 25%. What they added:
- 55 of the 85 posts are from one campaign. Without it (30 posts), 84% of groups of 10 are still within 25%.
- Real campaigns with 10 or more test posts: +7%, -17%, -17%, -3%, and -54% for one very small campaign.
- If all posts start from a day 0 or day 1 read, 71% of groups of 10 are within 25%. If they start from day 2 or later, 99%.
- Removing any one post keeps the result between 81% and 89%.
- The direction of the error is not fixed: new posts run a little high, older campaigns run low.
Limits: the groups share one pool of 85 posts, so they are not independent, and some posts were probably in the 117-post test.

### Read rules in the skill (checked 2026-12-22)

1. **A BIRA pre-boost read dated after the first ad spend day is not a pre-boost read.** 93 posts have one (59 Instagram, 34
   TikTok). On TikTok 21 of the 22 that can be compared are more than 3 times the last read before the ads; on Instagram 8 of
   28 are more than 1.5 times. Reads on the same day are clean (0 of 20 above 1.5 times), so the test is "after", not "on or
   after" (`results/preboost_read_check_2026-12-22.json`). The skill then uses the newest read before the first ad day.
2. **A platform play count can be newer than the report date.** The skill uses it as evidence only if the post already had at
   least half of its Instagram plays by the report date. On 764 posts and 9,855 post-dates this keeps 87% of the true calls and
   makes a wrong call on 22% of the dates before the boost (`results/socapi_checks_2026-12-22.json`).
3. **A paid date after the report date does not count.** On that date nobody knew about the boost. In a test report for all
   clients (posts of 2026-09-01 to 2026-11-10, report date 2026-11-15) 16 posts with 11.1 million views stayed "pre-boost" only
   because of a later paid date. The skill now gives them the latest read by the report date.
4. **A pre-boost read at 5 times the followers or more gets the reach flag (TikTok).** The paid date can be too late, and the
   read can then hold paid views. 3 of 264 TikTok posts have one, with 11.3 of the 15.3 million pre-boost views
   (`results/preboost_read_check_2026-12-22.json`). It is a flag for an analyst. The 5x line was tested on posts with no paid
   record, not on these reads.

### Low-engagement flag (rule written 2026-12-22, before the numbers)

Why: in one real pull, posts with no paid record and almost no engagement held most of the "organic" views. The reach flag
covers TikTok only, and an Instagram boost with no record passes with no warning. Paid views get few engagements
(`results/engagement_signal_check_2026-12-20.json`), so a very low engagement rate (ER) on a post with many views is a sign.

- **ER** = (likes + comments + shares + saves) / views, on the read that the pull uses. Posts with 10,000 views or more.
- **Organic truth, Instagram:** the creator's own count is 95% or more of the public count, and there is no ad record, no
  measured gap and no BIRA paid date. **Organic truth, TikTok:** the last read before the first ad day of a post that was
  boosted later (1,000 views or more, because these reads are early).
- **Boosted truth:** an ad with spend is linked to the post (tag or ad link).
- **Choose the cut-off on older posts** (published 2025-09-01 to 2026-09-24): from 0.1%, 0.2%, 0.3%, 0.5% and 1.0%, take the
  highest one that marks 1% or less of the organic posts, for each platform.
- **Pass on new posts** (published 2026-09-25 or later): it marks 2% or less of the organic posts and finds 30% or more of the
  boosted posts. If there are fewer than 100 organic posts in the new set, the result is "not enough data".
- **Use:** a flag for an analyst, like the reach flag. It does not move a post. A platform that fails does not get the flag.

**First result (2026-12-22). The Instagram column is wrong: see the second test below.**

| | Instagram | TikTok |
|---|---|---|
| Cut-off chosen on older posts | ER under 0.1% | ER under 0.3% |
| New organic posts that it marks | 1 of 907 | 1 of 156 |
| New boosted posts that it finds | 54 of 154 (35%) | 159 of 251 (63%) |
| The same without the largest client | 20 of 89 (22%) | 92 of 182 (51%) |

On new posts with no paid record, it marks 86 Instagram posts that hold 20% of the views. On TikTok it adds 48 posts (69 million
views) to the reach flag. It misses many boosts, so "no flag" is still not proof that a post is organic.

### Low-engagement flag, second test, and a late-views sign (rule written 2026-12-23, before the numbers)

**Why a second test.** Instagram gives **3** as the like count when the likes are hidden. Of the 14,158 Instagram posts with
10,000 views or more (published 2025-09-01 to 2026-12-21, newest read 2026-12-23), 716 have exactly 3 likes. In
the BIRA mart, read the same day, 735 of 14,157 have exactly 3, 167 have no count, none has 1 or 2, and one has 4 to 10. (BIRA
stores zero likes as empty.) The first test counted these posts as "almost no engagement". That was an error, so its numbers do
not stand.

- **Hidden likes** = no like count, or exactly 3 on an Instagram post with 1,000 views or more. No engagement rate, no flag.
- **Same rule for the rest:** same truth groups, same cut-offs, same dates, same pass lines as the first test. The organic share
  is over organic posts with visible likes. The boosted share is over **all** boosted posts, hidden likes included.

**A new sign: views that come late with almost no likes or comments.** A boost that starts after a good organic start keeps a
normal lifetime engagement rate, so the first flag misses it.

- **Late rate** = (likes + comments added after day 7) / (views added after day 7). Start = the newest read on day 0 to 7.
- Only posts with 10,000 or more views added after day 7 and visible likes on both reads (TikTok organic truth: 1,000 or more).
- **Choose the cut-off on older posts:** from 0.05%, 0.1%, 0.2%, 0.3%, 0.5% and 1.0%, the highest one that marks 1% or less of
  the organic posts with visible likes and that size of late views.
- **Pass on new posts:** the two flags together mark 2% or less of the organic posts, and the late sign adds 5 points or more
  to the share of boosted posts found. Under 100 organic posts with late views in the older set, or under 50 in the new set:
  "not enough data", and the platform does not get the sign.

**Can the platform play count show a boost?** On new Instagram posts whose recorded ad impressions by the day of the read are
35% or more of the Instagram plays, the play count shows a gap over 25% for 50 of 149 (34%). So a play count with no gap is not
a measurement. From now on, "measured" means: the creator's own count (opt-in) is there, or a gap was found.

**Result of the second test (2026-12-23, `results/low_engagement_flag_2026-12-23.json`).**

| | Instagram | TikTok |
|---|---|---|
| Cut-off chosen on older posts | ER under 0.1% (marks 12 of 2,284) | ER under 0.3% (marks 3 of 596) |
| New organic posts that it marks | 1 of 907 | 1 of 164 |
| New boosted posts that it finds | 47 of 159 (30%) | 159 of 251 (63%) |
| The same without the largest client | 13 of 92 (14%) | 92 of 182 (51%) |
| Pass line (2% or less, 30% or more) | **Missed by one post** (29.6%) | Passed |

- **Instagram missed the line, and we keep the flag. This is a change from the rule, made after the numbers.** Reason: the flag
  never moves a post, it only sends it to a person, and it marks 1 of 907 organic posts. Do not say that it passed. Say that it
  finds about 3 of 10 recorded boosts, and about 1 of 7 outside the largest client.
- **The late-views sign failed. We do not use it.** Instagram: the lowest cut-off (0.05%) already marks 56 of 1,107 older organic
  posts (5.1%, the line is 1%). TikTok: only 31 new organic posts have late views (the line is 50), so "not enough data".
- **Still open:** a boost that starts after a good organic start, on a post with no ad record and no creator count. No sign that we
  have finds it. Only a record can: the creator's own count, or the ad account.
- **How many posts nothing can clear:** 3,618 of the 5,101 Instagram posts with no paid evidence (71%, 92% of the views) have no
  creator count (`results/hidden_boosts_2026-12-22.json`). More creator opt-ins shrink this number. A better model does not.
  *Changed on 2026-12-23: 3,588 of 5,173 (69%), see "Creator count that stopped" below.*

### Late-jump flag (rule written 2026-12-23, before the numbers)

Why: in two real pulls, large Instagram posts with no record and no flag had few views in the first week and then many. In one pull
four such posts held 90% of the "organic" views. Their engagement rate is normal, so the low-engagement flag misses them. What we
knew before this rule: in one client, all 44 posts with a creator count that grew 5 times or more after day 7 were boosted. That
is one client, so it is not a test.

- **Growth** = views on the read that the pull uses / views on the newest read of day 3 to 7. Posts with 10,000 views or more
  (TikTok organic truth: 1,000 or more), a day 3 to 7 read with views, and a used read after day 7.
- **Truth groups, dates and "largest client" split:** the same as in the second low-engagement test. Hidden likes do not matter here.
- **Choose the cut-off on older posts:** from 3, 4, 5, 7 and 10 times, the lowest one that marks 1% or less of the organic posts.
- **Pass on new posts:** it marks 2% or less of the organic posts, and it adds 5 points or more to the share of boosted posts that
  the flags in use find (all boosted posts in the bottom number). Under 100 organic posts with a growth value in the older set, or
  under 50 in the new set: "not enough data", and the platform does not get the flag.
- **Use:** a question for the paid team, like the other flags. It does not move a post.

**Result (2026-12-23, `results/late_jump_flag_2026-12-23.json`).**

| | Instagram | TikTok |
|---|---|---|
| Older organic posts marked, at 3 / 5 / 10 times | 138 / 75 / 49 of 2,237 (6.2% / 3.4% / 2.2%) | 8 / 4 / 1 of 255 (3.1% / 1.6% / 0.4%) |
| Cut-off chosen (1% or less) | None | 10 times |
| New organic posts marked | - | 1 of 57 |
| New boosted posts that it adds to the flags in use | - | 16 of 251 (6.4 points: 71% to 77%) |
| Result | **Failed** | **Passed** |

*Changed on 2026-12-23: after a correction of the organic truth, Instagram passes too. See "Creator count that stopped" below. The text here is
the first result.*

- **TikTok gets the flag. Instagram does not.** Good Instagram reels can grow late with no ads, and some of them are very large.
- **Instagram posts that grew 5 times or more go on a "look first" list, and stay in the total.** Where the answer is known, 334 of
  344 such new posts were boosted (97%), and 1,288 of 1,363 older ones (94%). This is not the share for posts with no record: that
  share is not known, and it can be much lower. But the views are large: 110 new posts with no record and no flag hold 606 million
  of the 3,028 million views (20%).
- **Limit:** a boost in the first days shows its views in the day 3 to 7 read, so it has no late jump. TikTok has only 57 new organic
  reads after day 7, so the false-mark rate is not exact.

### One-day step (rule written 2026-12-23, before the numbers)

Why: a boost inside the first week has no late jump, because the day 3 to 7 read already holds the paid views. A new user of the
skill saw this in a real pull: the views of two Instagram posts grew more than 10 times in one day, then stayed
flat. They held 30% of the number and were on no list. We looked at that one campaign only, so this is not a test.

- **Step** = the largest (views on a read / views on the read before it), up to the read that the pull uses. The two reads are 1 or 2
  days apart, the earlier one is from day 1 or later with 100 views or more, and the later one adds 10,000 views or more (TikTok
  organic truth: 1,000 or more). A post with no such pair of reads has no step.
- **Truth groups, dates, 10,000-view line and "largest client" split:** the same as in the late-jump test.
- **Cut-offs:** 3, 5, 10, 20 and 50 times.
- **Flag:** the lowest cut-off that marks 1% or less of the older organic posts. It passes if it marks 2% or less of the new organic
  posts and adds 5 points or more to the boosted posts that the flags in use find.
- **"Look first" list, if it fails as a flag:** the lowest cut-off that marks 5% or less of the older organic posts, if it adds 5
  points or more to the boosted posts that the flags in use and the late jump (5 times) find on new posts.
- If it fails both, we do not use it.

**Result (2026-12-23, `results/sudden_jump_flag_2026-12-23.json`).** In the skill and the dashboard the name is "sudden jump".

| | Instagram | TikTok |
|---|---|---|
| Older organic posts marked, at 5 / 10 / 20 times | 51 / 21 / 10 of 2,284 (2.2% / 0.9% / 0.4%) | 19 / 7 / 5 of 596 (3.2% / 1.2% / 0.8%) |
| Cut-off chosen for a flag (1% or less) | 10 times | 20 times |
| New organic posts marked | 2 of 907 (0.2%) | 0 of 164 |
| New boosted posts that it adds to the flags in use | 10 of 159 (6.3 points: 30% to 36%) | 9 of 251 (3.6 points) |
| Result as a flag | **Passed** | **Failed** |
| Result for the "look first" list | Not needed | **Passed** at 5 times: adds 18 of 251 (81% to 88%) |

*The Instagram numbers were corrected on 2026-12-23, with the same answer. See "Creator count that stopped" below.*

- **Instagram gets the flag. TikTok posts go on the "look first" list at 5 times, and stay in the total.**
- All Instagram flags together mark 32 of 2,284 older organic posts (1.4%) and 3 of 907 new ones. Outside the largest client they
  find 23 of 92 recorded boosts (25%).
- **Limit:** the idea came from one campaign of the new group, so the new group is not fully independent. Test it again on posts
  published after 2026-12-21.
- A post with no paid evidence whose own creator count was read does not get the Instagram flag, because that count already
  answers the question. The test above did not use this exception.

#### Stopped view counts (rule written 2026-12-23, before the numbers)

Why: a new user saw that Instagram view counts stood still in our data from 2026-10-14 to 2026-10-20 while likes went up, and
caught up on 2026-10-21 and 10-22. A week of normal growth then looks like a jump of one day.

- **Stopped read** = a read with the same view count as the read before it, and more likes. It is not a new view count, so the
  sudden jump leaves it out. The jump is then measured from the last real read, and the limit of 1 or 2 days does the rest.
- The same truth groups, dates and cut-offs (Instagram 10 times, TikTok 5 times). No new cut-off.
- **We use the change if** the Instagram flag then marks no more organic posts than before (older and new) and keeps at least 9 of
  the 10 boosted posts that it adds. If it fails, we keep the rule as it is and write the dates in the skill.

**Result (2026-12-23, `results/stopped_counts_2026-12-23.json`): it passes this rule, and we still do not use it.** The flag would
mark 18 in place of 21 of 2,284 older organic posts, 1 in place of 2 of 927 new ones, and it keeps all 10 boosted posts. But the
rule did not look at the posts that lose the mark. Of those with a known answer, 77 were boosted and 4 were organic. A jump
after a stopped count is still a sign of a boost; only its date is not exact. So the flag stays, and the skill says: do not use
the date of a jump on 2026-10-21 or 10-22. This choice was made after the numbers.

### Creator count that stopped (rule written 2026-12-23, before the numbers)

Why: a new user of the skill found an Instagram post that the skill calls proven organic, because the creator's own count is there.
That count stopped after more than a month. After it, the public views grew about 3 times. The count proves nothing about those later
views. The daily table already has this rule for most cases (stale opt-in is not `ORGANIC_MEASURED`); the skill did not. What we
knew before this rule: that one post, and that 217 of 3,613 Instagram posts with such a count grew 50% or more after it stopped.

**Part A, a correction (no test needed).** The creator's count proves "organic" only if it is 80% or more of the views that the pull
uses. This is the same 80% line as for a measured gap. If it is less, the post has no proof: it is not moved and not flagged for
this, but the flags and the lists can now see it, and its views count as "no proof". We report how many posts and views change.

**Part B, a new sign (test).** *Growth after the count* = the views that the pull uses / the public views on the day that the count
stopped (the first day of the last unchanged value, or the last day with a count).

- Posts: Instagram, 10,000 views or more, no paid evidence, count at 80% or more on the day that it stopped, stopped on day 7 or later.
- **Organic truth:** posts whose count was 95% or more of the public views on the day that it stopped. We look at them only up to that
  day, because the count proves nothing later. For each, take the public views at day 14, 21, 30 and 45 and measure the growth from
  there to the day of the stop (7 days later or more).
- **Boosted truth:** posts with an ad record whose count stopped before the first ad day.
- **Cut-offs:** 1.5, 2, 3 and 5 times. Choose the lowest that marks 1% or less of the older organic posts at every stop age.
- **Pass:** it marks 2% or less of the new organic posts, and it finds 30% or more of the boosted posts (older and new together, because
  new posts are few). Under 100 older organic posts, under 50 new ones or under 30 boosted ones: "not enough data".
- **Use if it passes:** the post goes on the "look first" list and out of the number to quote, like a late jump. If it fails: only part A.
- *Changed before the test numbers:* the first text of the organic truth used only posts whose count still covers the views. That
  leaves out posts because they grew, so it would make the sign look too good.

**Part C, the old tests again (same reason).** The flag tests above call a post organic if the count was 95% or more of the views on the
day that it stopped, but they use the *latest* read of the post. So a boost after the stop counts as a wrong mark. We repeat
the three Instagram flag tests with the same cut-offs and the same pass lines, and use for each organic post only its reads up to the
day of the stop. We had already seen that 38 of the 75 older "organic" posts that grew 5 times have a count that covers less than
half of their views. So part C is a correction, not a new independent test.

**Results of parts A to C (2026-12-23, `results/creator_count_stopped_2026-12-23.json`; rebuilt by a second analyst with separate queries, same
counts).** Instagram, published 2025-09-01 to 2026-12-21, reads to 2026-12-22.

- **Part A.** 53 new posts (26.6M views) have a count below 80% of their views, so they lose their proof. With them, 3,588 of the 5,173 new
  posts with no paid evidence (69%) have no proof. They hold 92% of the views. Older posts: 11,660 of 15,614 (75%), 87% of the views.
  *Corrected on the same day:* the first count was 3,734 (72%). It included 146 posts whose views in use are the creator's own count
  (BIRA has no public count for them), and those are organic by definition. Older posts: 681 such posts. The second analyst's rebuild had
  the same first count and found these posts.
- **Part B: not used.** Only 11 boosted test posts (line: 30), and at day 14 no cut-off marks 1% or less (5 times: 22 of 1,974, 1.1%).
- **Part C.** 2,211 older and 923 new organic posts with 10,000 views or more, and 159 new posts with an ad record.

| Flag | Older organic marked | New organic marked | Finds or adds | Answer |
|---|---|---|---|---|
| Engagement under 0.1% | 4 of 2,211 (0.2%) | 0 of 923 | finds 47 of 159 (29.6%) | one post under the 30% line, as before; kept |
| Sudden jump, 10 times | 17 of 2,211 (0.8%) | 2 of 923 | adds 10 of 159 | passes, as before |
| Late jump, 10 times | 20 of 2,090 (0.96%) | 2 of 789 | adds 22 of 159 (13.8 points) | **passes; it failed before** |
| All three | 34 of 2,211 (1.5%) | 3 of 923 (0.3%) | finds 79 of 159 (50%) | |

So the late jump is now a flag on Instagram too. This is thin: one more marked older post is over the 1% line, and 18 of the 20 marks are
from one client. Without the largest client the three flags find 38 of 92 boosts (41%). We test it again on posts published after 2026-12-21.

### The estimate as the skill gives it (rule written 2026-12-23, before the numbers)

Why: the estimate test above used only boosts with an ad record. The skill also estimates boosts that are known only from the BIRA paid
date. What we knew before this rule: on 163 posts of both kinds, 74% of groups of 10 were within 25% (boosts with an ad record: 92%; BIRA
date only: 66%), and 8 of 99 reads before the boost were wrong when compared with the creator's count. That test did not use the flags of the skill.

- **Posts:** all Instagram posts that the skill moves to an early read (its own SQL, all campaigns), with a creator count that last changed at
  day 14 or later and after the boost start. New: published 2026-09-25 or later. Older: 2025-09-01 to 2026-09-24.
- **Estimate:** as the skill does it for a post with no creator count: the public views of the read x normal growth to the day of the last
  change, not more than the public views of that day. Posts that the skill flags or that show a jump are left out, as in the number to quote.
- **Lines:** the same as before: 80% or more of 2,000 random groups of 10 within 25% of the truth, and a typical group error of 15% or
  less. We look at boosts with an ad record and boosts with a BIRA date only apart.
- **If BIRA date only fails on new posts,** we try three changes on the older posts and take the best one that passes there: (1) use the read
  before the first jump of 2, 3 or 5 times between two reads that are 1 or 2 days apart; (2) use the largest read before the boost, because
  views do not go down; (3) both. The change must then pass on the new posts. If nothing passes, the skill calls such a total ROUGH.

**Result (2026-12-23, `results/organic_estimate_as_given_2026-12-23.json`).** 182 new and 705 older posts. Groups of 10, estimate within 25% of the truth
(typical group error):

| | New posts | Older posts | Read alone, new posts |
|---|---|---|---|
| Boost with an ad record | **84%** (11%), 79 posts: passes | 92% (7%), 145 posts | 8% |
| Boost known only from the BIRA paid date | **61%** (18%), 103 posts: fails | 66% (14%), 560 posts | 30% |

- **None of the three changes passes on the older posts** (best: the largest read before the boost, 68%). A jump cut-off makes it worse, because good
  organic posts jump too. So nothing changes in the estimate.
- **Why it fails:** some logged dates are later than the real start, so the last read "before the boost" already holds paid views; and a few
  large posts decide a total (10 of the 560 older posts hold 53% of the error).
- **New note in the skill:** ROUGH when more than 1 in 10 of the estimated Instagram posts have no ad record. With 1 of 10 such posts, 82% of the
  groups are within 25%; with 2 of 10 it is 79%.
- **Looked at after the numbers, so not a test:** in 18 real campaigns with 10 or more test posts, 15 totals were within 25% of the truth (read
  alone: 7). The other three were 33%, 39% and 54% too low.
- **What would fix it:** the post id on each ad. Then the start date comes from the ad record.
- **At the next quarterly rebuild of the growth curve:** use only posts whose creator count proves them organic to day 110. The curve of today is 2%
  (day 7) to 4% (day 60) too steep, because some of its posts were boosted late. With a corrected curve the conclusion stays the same.
  We tried it at once, with 2% to 10% less growth. Boosts with an ad record, groups of 10 within 25%: older posts 92% -> 91% to 85%, new posts
  84% -> 86% to 89%. The older posts decide, so the curve stays. Do not count the better new number as a result.
- **At the next label rebuild:** give no organic label when the last creator count is more than 3 days older than the model day (0 posts today).

### A bad low read makes a false sudden jump (rule written before the numbers, 2026-12-23)

- **Found by a new user:** on some days a read is far too low, and the next day it is right again. The sudden-jump test compares a read with the read
  just before it, so it sees a large jump that never happened, on the wrong day.
- **Change to test:** compare with the highest earlier read (from day 1), not with the read just before it. All else stays the same.
- **Test posts:** the same as for the sudden jump: Instagram organic by the creator's own count (up to the day it stopped), TikTok reads before the first ad day,
  and posts with an ad record.
- **We use it if** it marks no more organic posts on each platform, and the sudden jump loses at most 2 of the boosted posts that it finds now
  (Instagram at 10 times, TikTok at 5 times). If not, the old test stays, and the skill only warns about a low read.

**Result (2026-12-23, `results/low_read_2026-12-23.json`): passes, so we use it.**

| Sudden jump | Posts marked before | Posts marked now |
|---|---|---|
| Instagram 10 times, new boosted posts (159) | 25 | 23 |
| Instagram 10 times, new organic posts (926) | 2 | 2 |
| Instagram 10 times, older organic posts (2,211) | 17 | 17 |
| TikTok 5 times, new boosted posts (252) | 174 | 174 |
| TikTok 5 times, organic posts (147 new, 587 older) | 4 and 7 | 4 and 7 |

All Instagram flags together still mark 79 of the 159 boosted posts (the sudden jump adds 9, the late jump then adds 23), and 38 of 92 without the largest client.
