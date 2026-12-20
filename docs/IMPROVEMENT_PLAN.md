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
