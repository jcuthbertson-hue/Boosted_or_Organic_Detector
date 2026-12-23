# Model card: boost detector v2.3

Status 2026-12-19. In use by `pipeline/run_daily.py` (`V2_MODELS`), chosen by the pre-registered fresh-2 day-30 rule.

## What it does

Gives a 0-1 score that an Instagram or TikTok campaign post was boosted, for posts with **no paid record**. Posts with a
paid record (post-ID ad tag, linked ad, Instagram opt-in gap, SocAPI gap, logged paid date) never use the score.
Six models: one per platform for day 14, day 30 and day 60. The daily run uses the longest one the post's data allows.

**Use it for:** deciding which posts to trim from organic averages when no paid record exists.
**Do not use it for:** proving to a client that one post was or was not boosted; billing; creator rankings.
A score is a probability from public patterns, not proof.

## Inputs

Public data only, up to the model day: public views at many ages, likes, comments, shares, follower count known at the
model day, and the same creator's earlier posts. `detector/features_v2.py` asserts that no paid date, spend, ad name,
opt-in or SocAPI field is an input.

## Labels (the answer key)

- Paid: an ad with first spend from 3 days before publish to 2 days before the model day, or (Instagram) opt-in views
  below 80% of public views.
- Organic: no paid evidence and (Instagram) opt-in views at 90% or more of public views; (TikTok) the client has 5 or
  more posts linked to ads, and this post has none.
- Other posts have no label and are not used to train or test. In the day-30 test, 28 Instagram posts are left out because the creator
  count stopped before the gap opened. If all 28 were paid, recall is 80.0%; if all were organic, precision is 93.0%
  (`results/creator_count_stopped_2026-12-23.json`).
- Labels change after the fact: paid links arrive weeks late (see Limits).

## Training

Posts published before 2026-07-01. Model type and settings chosen on train only, with 5-fold cross-validation grouped
by creator. Threshold: the best F1 among cut-offs with 90% or more precision on held-out train folds. Refit 2026-12-19 from a 2026-12-19 pull (`results/refit_2026-12-19/`).
Built with scikit-learn 1.9.1, the newest version Snowflake offers, so the same files run offline and in Snowflake. The
evaluated build (1.10.0) is archived; the two make the same call on 99.9% of new posts and pass the same targets
(`results/snowflake_build_check.json`). Thresholds below are the 1.9.1 build's; two moved by 0.01 (1.10.0 in brackets).

| Model | Type | Feature set | Threshold | Train posts (paid) |
|---|---|---|---|---|
| Instagram day 14 | random forest | base + creator + jump + creator norms | 0.54 | 2,091 (441) |
| Instagram day 30 | gradient boosting | base + creator + jump + creator norms | 0.52 (0.53) | 2,460 (732) |
| Instagram day 60 | gradient boosting | base + creator | 0.49 | 2,624 (898) |
| TikTok day 14 | gradient boosting | base + creator | 0.30 | 1,097 (295) |
| TikTok day 30 | extra trees | base + creator | 0.48 | 1,259 (440) |
| TikTok day 60 | gradient boosting | base + creator + jump + creator norms | 0.62 (0.63) | 1,377 (509) |

## Results on posts it never saw

**Clean test (fresh-2), day 30, labels pulled 2026-12-19.** Posts published 2026-09-25 to 2026-11-21
(`results/fresh2_eval_day30_all.json`):

| | Instagram | TikTok |
|---|---|---|
| Posts (paid) | 1,026 (312) | 769 (175) |
| Precision (paid calls that were right) | 95.7% | 71.0% |
| Recall (paid posts found) | 84.6% | 88.0% |
| Large boosts found | 85.4% | 88.0% |
| Calibration error (target 0.05 or less) | 0.028 | 0.103 |

**Pre-registered decision** (same publish window as the day-14 look, published 2026-09-25 to 2026-10-09,
`results/fresh2_eval_day30.json`): v2.3 passed 4 targets, v2.2 passed 3. The difference is one Instagram target
(precision 90%+ and large boosts found 90%+): v2.3 found 90.9% of large boosts, v2.2 found 89.1%, i.e. one post. On all
eligible posts the two tie (4 and 4). They are practically the same model; v2.3 is used because the rule set before the
test says so.

**Build in use (1.9.1).** The results above are the evaluated 1.10.0 build. With the 1.9.1 build, TikTok is identical;
Instagram day 30 finds one more paid post on each set (wider check: recall 84.9%, large boosts 85.7%; decision set:
large boosts 92.7%). Same 4 targets (`results/fresh2_eval_day30_sklearn_1.9.1.json`,
`results/fresh2_eval_day30_all_sklearn_1.9.1.json`). The false-alarm and unlinked-ads checks below used the 1.10.0 build.

**Earlier locked test** (posts 2026-07-01 to 2026-09-09, scored four times in October, now closed): TikTok 93.8%
precision, 91.6% of large boosts; Instagram 93.9% and 90.4% (v2.2, corrected labels, October pull).

## Known limits

1. **TikTok precision is lower on new posts than on the locked test** (wider check 71%, decision set 77%, locked test
   94%). On the wider check, 45 of 63 wrong "paid" calls are from one client (61% of the TikTok test posts). Its wrongly
   flagged posts reach a median 50x followers by day 30 (its confirmed paid posts 21x;
   `results/false_alarms_v2_3_day30.json`). Ads our link misses explain at most 3 of the 45
   (`results/unlinked_ads_check_2026-12-19.json`). Paid through a route the warehouse does not hold, or real organic
   hits: UNVERIFIED until the paid team confirms. Without that client: 87%. Watch time, which the model does not use,
   points to boosts: typical watch 1 s (the client's paid posts 4 s, organic 8 s); 33 of 34 watch like paid posts
   (`results/watch_time_check_2026-12-19.json`, rule written first). Evidence, not proof.
2. **Labels arrive late.** Same publish window at day 14: TikTok 10 paid labels in October (191 posts), 27 in December
   (226 posts); tagged posts 0 and 15. Accuracy measured on young posts is not reliable. The monthly check uses posts 60-120 days old.
3. **No exact rebuild from a new pull.** Train posts changed after October (TikTok day 14: 976 posts with 240 paid,
   now 1,097 with 295). Thresholds move with them. Only a frozen copy of the input files reproduces a model
   (`results/refit_2026-12-19/inputs.json` holds their fingerprints).
4. **Boosts that start at publish are hard on Instagram.** The day-14 model misses most of them; the daily run marks
   day-14 Instagram "organic" calls as `WAIT` until day 30.
5. **TikTok calibration** (0.103) is above the 0.05 target: read TikTok scores as a ranking, not an exact probability.

## Monitoring

`python3 -m detector.accuracy_check --data-date <date>` each month: posts 60-120 days old, published 2026-09-25 or
later. Alert when precision or recall falls more than 10 points below the clean test, or fewer than 20 paid posts.
2026-12-19: Instagram 93.8% / 83.5%, TikTok 78.5% / 89.9% (posts 2026-09-25 to 2026-10-20, build in use): no alert. These posts are
also in the clean test, so this first run confirms the set-up, not stability; posts outside the clean test enter from the
February 2027 run.

## Change rule

A new model replaces v2.3 only if it passes more targets on a clean test of posts it never saw, with the rule written
in `docs/IMPROVEMENT_PLAN.md` before the test.
