# User guide: the paid vs organic table

One row per Instagram and TikTok campaign post. Each row tells you if the post was boosted (paid) and what to do with it
in organic reporting. You do not need to read the model details to use it. Read `REPORTING_ACTION` and `REPORTING_REASON`.

## 1. Use `REPORTING_ACTION`

| Action | What it means | What you do |
|---|---|---|
| `KEEP` | No boost found. | Use public views as organic views. |
| `KEEP_ORGANIC_PART` | Boosted, but Instagram opt-in data measures the organic views. | Use `ORGANIC_VIEWS_EST`. Do not use public views. |
| `TRIM` | Boosted, and the organic views are not measured. | Leave the post out of organic averages and benchmarks. `ORGANIC_VIEWS_EST` and its range are context only. |
| `WAIT` | Too early to decide: under 14 days of data, or an Instagram "organic" call from the day-14 model. | Do not use the post yet. Look again after day 30. |
| `CHECK` | No paid record and no model score (for example, no public reads in the first 60 days). | Decide by hand, or leave the post out. |

`REPORTING_REASON` gives one plain sentence for each post, for example
"Boosted (post-ID ad tag); organic views are an estimate (high confidence). Leave out of organic averages."

`ORGANIC_VIEWS_LOW` and `ORGANIC_VIEWS_HIGH` give the likely range of organic views. `KEEP` posts: both equal public
views. Measured posts: both equal the measured value. Estimated posts: +/-25% (high and medium confidence) or +/-50%
(low confidence), never above public views. In back-tests against Instagram opt-in views, this range held the true
organic count for 76-91% of high-confidence posts, 78-90% of medium and 75% of low.

## 2. What this means for reporting (posts published 2026-09-25 to 2026-12-18)

Offline run on a 2026-12-19 pull, 9,570 posts (`results/pipeline_run_summary.json`):

| Action | Instagram: share of posts | Instagram: share of public views | TikTok: share of posts | TikTok: share of public views |
|---|---|---|---|---|
| `KEEP` | 56% | 26% | 65% | 3% |
| `KEEP_ORGANIC_PART` | 7% | 14% | 0% | 0% |
| `TRIM` | 10% | 47% | 16% | 94% |
| `WAIT` | 20% | 8% | 17% | 1% |
| `CHECK` | 7% | 5% | 1% | 1% |

**So what:** posts to trim are a small share of posts (Instagram 10%, TikTok 16%) but carry about half of all Instagram
views (47%) and almost all TikTok views (94%). An "organic" average that includes them is mostly paid reach. Trim them, and say so on the slide:
"Organic benchmark: boosted posts removed (n posts)."

## 3. How right is it

Posts with a paid record (ad link, post-ID tag, opt-in gap, logged paid date) do not depend on the model. The model
decides only for posts with no paid record.

Clean test: posts never used to train the model, published 2026-09-25 to 2026-11-21, day-30 model v2.3,
labels pulled 2026-12-19 (`results/fresh2_eval_day30_all.json`):

| | Instagram | TikTok |
|---|---|---|
| Posts (paid) | 1,026 (312) | 769 (175) |
| "Paid" calls that were right (precision) | 96% | 71% |
| Paid posts it found (recall) | 85% | 88% |

The TikTok precision needs a caveat. 71% of the wrong "paid" calls (45 of 63) come from one client. Its wrongly flagged
posts reach a median 50x their follower count by day 30; its confirmed paid posts reach 21x and its unflagged posts 0.04x
(`results/false_alarms_v2_3_day30.json`). We checked the ads our link misses: they do not explain these posts. 92% of
the client's creator-video ad spend already links to a tracked post, and the unlinked ads match at most 3 of the 45
posts by creator name (`results/unlinked_ads_check_2026-12-19.json`). So the posts were paid through a route the
warehouse does not hold (another ad account, creator-side promotion), or they are real organic hits. **UNVERIFIED:** only
the paid team can confirm. Without that client, TikTok precision is 87%. One more signal points to boosts: a typical
viewer of these posts watches 1 second, against 4 seconds for the client's confirmed paid posts and 8 seconds for its
organic posts (`results/watch_time_check_2026-12-19.json`). Paid views are often this short. It is evidence, not proof.

Organic views of a boosted post (the estimate behind `TRIM` context and `ORGANIC_VIEWS_EST`): typical error 11.5%,
77% of posts within +/-25% (117 Instagram posts checked against opt-in views). TikTok has no organic truth: opt-in
includes Spark Ad views, so the TikTok estimate is UNVERIFIED.

## 4. Limits you must know

1. **Paid labels arrive late.** TikTok posts in the same publish window had 10 paid labels at day 14 in October (191
   posts) and 27 in December (226 posts). A post can
   change from `KEEP` to `TRIM` when its ad data arrives. Re-pull before a final report.
2. **Trimming can bias a benchmark.** If clients boost their best posts, the posts that stay are the weaker ones. We
   have not measured this. Say "boosted posts removed" next to every organic benchmark.
3. **Day-14 Instagram calls miss more boosts.** That is why those posts show `WAIT` until the day-30 score.
4. **Do not promise per-post organic numbers to a client.** One post's estimate can be off by 25% or more. Campaign
   totals are steadier: 95% of 10-post groups were within +/-25%.
5. **TikTok "organic" means "no paid record, and the model finds no boost".** No platform measure confirms it.

## 5. Where the numbers come from

- Method and validation: `docs/VALIDATION.md`, `docs/MODEL_CARD.md`.
- Monthly accuracy check: `results/accuracy_check_<date>.json` (`python3 -m detector.accuracy_check`).
- Full report with charts: `reports/boost_report.html`.
