---
name: vn-boosted-post-check
description: Find boosted Instagram and TikTok posts that have no BIRA paid date, before any organic figure goes out. Use this skill inside vn-bira-standard-data-pull (checklist step 5, read basis) every time a pull gives organic views, organic ER, an organic benchmark, a "typical post" or a creator or post ranking from in-feed Instagram or TikTok posts, even when nobody mentions paid or boosted posts. Also use it when someone asks if a post was boosted, whitelisted, run as a Spark Ad or dark post, why views are far above followers, or how much of a campaign's organic views can be paid. It adds a paid check to the 12.1 spine SQL, moves boosted posts off the latest read, flags TikTok posts with views at 5 times followers or more, and adds QA rows that show what moved.
---

# VN boosted-post check

## Bottom line

BIRA gives a post with no paid date the latest read (vn-bira-standard-data-pull, section 3, step 4). The latest read includes paid views. Many of these posts are boosted, but nobody logged a paid date.

Detector run of 2026-12-19, all clients, in-feed posts published 2026-09-25 to 2026-12-18 that have no BIRA paid date:

| | Instagram | TikTok |
|---|---|---|
| Posts with no BIRA paid date | 5,390 | 3,479 |
| Posts with paid evidence (ad tag, ad link or measured gap) | 398 (7.4%) | 114 (3.3%) |
| Their share of the latest public views of the group | 27.1% | 45.3% |
| Model flags in addition (table mode only) | 186 (3.5%), 23.2% of views | 205 (5.9%), 46.9% of views |

So: without this check, the step-4 "organic" total can include large paid totals. The check finds these posts and gives each one a read from before the boost, or the day-one read. It also flags step-4 TikTok posts with views at 5 times their followers or more (the reach flag) for an analyst, because some boosts have no record.

## When to use it

Use it in every vn-bira-standard-data-pull run that reports an organic figure for in-feed Instagram or TikTok posts.

Do not use it for these:
- A figure labelled "includes paid" (total delivered reach, a match to the Sigma dashboard). That figure uses `VIEWS_LATEST` for all posts.
- YouTube, Facebook and Stories. The check has no data for them. Write "not checked" on those figures.

## Step 1. Choose the mode

Run this read-only query:

```sql
SHOW TABLES LIKE 'PAID_CLASSIFICATION__POST' IN ACCOUNT
```

- **No row: use Mode E** (evidence query). On 2026-12-20 this query found no table, so Mode E applies until a BI person starts the daily run.
- **One row: check freshness.** Put the table's database and schema in this query:

  ```sql
  SELECT (SELECT MAX(RUN_DATE) FROM <db>.<schema>.PAID_CLASSIFICATION__POST) AS table_run,
         (SELECT MAX(RUN_DATE) FROM <db>.<schema>.PAID_CLASSIFICATION__RUN_LOG
          WHERE WRITTEN AND CHECKS_PASSED AND NOT IS_TEST) AS last_good_run
  ```

  If `last_good_run` is 2 days old or less and equals `table_run`, use **Mode T** (detector table). If not, use Mode E and write "detector table stale, last good run DATE" in the QA tab.

| | Mode E: evidence query | Mode T: detector table |
|---|---|---|
| Finds | Ad tag, ad link, Instagram opt-in gap, Instagram SocAPI gap, BIRA paid date | All of Mode E, plus the model |
| As-of | Ad spend and opt-in reads stop at `{{AS_OF}}` | Today's call only. The table keeps no history. |
| Action column | Blank | `REPORTING_ACTION` (KEEP, KEEP_ORGANIC_PART, TRIM, WAIT, CHECK) |

## Step 2. Fill and run the SQL

`references/spine_with_check.sql` is the 12.1 spine with the check added. Each added line has the tag `[check]`. All other lines are the same as 12.1.

Fill the placeholders with `scripts/fill_sql.py`. The Snowflake MCP runs one statement with no SET variables, so the script replaces the placeholders as text:

```bash
python3 scripts/fill_sql.py --keys 111,222 --tz America/New_York --start 2026-10-01 --end 2026-12-31 \
    --as-of 2027-01-15 [--urls-file partner_urls.txt] [--mode T --table DB.SCHEMA.PAID_CLASSIFICATION__POST] \
    [--check off] --output check_summary
```

Run the outputs in this sequence:

1. If a prior pack exists, reproduce it first with `--check off`. That output is the 12.1 result.
2. `--output check_summary`. It shows the posts and views that the check moved, by evidence tier, and the reach-flag totals. Put it in the QA tab.
3. `--output reach_flags`. It lists each post with the reach flag (step 4).
4. `--output posts` (block B) and `--output rollup` (block C), with the check on.
5. `--output benchmark` when a benchmark uses the latest read (step 6).

If you cannot run Python, replace the placeholders by hand. For Mode T, replace the lines from `[mode E start]` to `[mode E end]` with `references/mode_t_chk.sql`.

For a live pull, 12.1 says to use the mart `*_LATEST` columns in place of `l.*`. Do the same here. The check part does not change.

## Step 3. Read basis with the check

The check adds steps 3b and 3c to the section 3 table. Steps 1, 2 and 3 do not change, and they come first. The partner list (step 3) stays.

| Step | Test | Read used | `read_basis` | `read_group` |
|---|---|---|---|---|
| 3b | Step-4 post. The check finds paid evidence with a start date. A read with views exists from the publish day to the day before the start. | Newest such read (max rule) | Observed pre-boost (check) | Observed pre-boost |
| 3c | Step-4 post. The check finds paid, but there is no start date or no read before it. | Day-one read | Day-one proxy (check) | Day-one proxy (may include paid) |
| 4 | None of the above | Latest read | No identified paid evidence | No identified paid evidence |

The start date is the first ad spend day (tag or ad link) or the BIRA paid date, whichever is first. Do not use the detector's detected start (`BOOST_START_DETECTED_DATE`). In its test it gave a usable date for only 25 of 76 Instagram posts (detector repo, `results/boost_start_eval.json`). A post that only the model flags always gets the day-one read.

The `paid_check` column tells why a post moved. Strongest first:

| `paid_check` | Meaning |
|---|---|
| CONFIRMED_PAID_TAG | The paid team's post-ID tag is on an ad with spend (tags start in September 2026). |
| CONFIRMED_AD_LINK | An ad with spend runs the post. Meta: post key, or the shortcode in the ad name. TikTok: video id. |
| MEASURED_OPTIN_GAP | Instagram: opt-in organic views are less than 80% of public views. |
| MEASURED_SOCAPI_GAP | Instagram: SocAPI plays outside Instagram and Facebook are more than 25% of Instagram plays. |
| LOGGED_PAID_DATE_ONLY | Only the BIRA paid date says paid. |
| MODEL_PREDICTED | Mode T only. The model says paid. There is no paid record. |
| NO_PAID_EVIDENCE, NOT_SCORED, NOT_CHECKED | No move. NOT_CHECKED is a platform the check does not cover. |

## Step 4. Look at the reach flags

The check cannot see a boost that has no ad record and no measured gap. On TikTok, Mode E finds only tags and ad links. So the SQL also sets `reach_flag` on a step-4 TikTok post when its latest views are 5 times its followers or more. Followers is the larger of the owner's and the combined latest follower count.

- The flag does not move the post. The post keeps the latest read, and the rollup does not change.
- Do not use a flagged post in a "typical" figure or a benchmark. `--output benchmark` leaves them out.
- Tag each figure that includes a flagged post NEEDS-ANALYST. Give the post's day-one views (`dayone_views`) beside its latest views, so the reader sees the size of the doubt.
- Look at the second signal in the `reach_flags` output: `er_pct` (the post's engagements ÷ views) beside `account_median_er_pct` (the median for the same account's other posts in the pull with no paid evidence and no flag; `account_posts` gives the count). Paid views get few engagements. Across all clients, recorded TikTok boosts had a median ER of 0.15%, and posts with no paid record had 4.55% (detector repo, `results/engagement_signal_check_2026-12-20.json`). An ER far below the account's usual ER supports a boost. It is not proof: 8 of 140 TikTok posts with no paid record (5.7%) were 30 times or more below their creator's usual ER. There is no cut-off. Write both numbers in the QA tab.
- Ask the paid team if the post was boosted. If they say yes, put it on the partner list (step 3) and run again.
- Write one line in the QA tab: "Reach flag: N posts at 5× followers or more, X latest views (Y day-one views)."

Why 5×, and why TikTok only. Detector repo, `results/reach_flag_check_2026-12-20.json`: all clients, posts published from 2026-09-25, views and followers at day 30. The rule was written before the numbers.

| | TikTok | Instagram |
|---|---|---|
| Posts with no paid record and no model flag, at 5× followers or more | 0 of 531 | 13 of 702 (1.9%) |
| Recorded boosts at 5× or more (what the flag can catch) | 81 of 175 (46%) | 124 of 312 (40%) |
| Posts with no paid record that the flag marks: the model also calls them paid | 39 of 39 | 1 of 14 |

On TikTok the line holds: no likely-organic post passed it. On Instagram it fails the rule (more than 1% of likely-organic posts pass it), and 13 of the 14 posts it marks look organic to the model. So the SQL does not flag Instagram posts. For Instagram, keep the section 3 rule of vn-bira-standard-data-pull: views above followers is a flag, not proof.

Cautions. The 5× line came from TikTok data, after the watch-time check. It did not change after this test. The model also uses views and followers, so the TikTok agreement is not independent proof. A viral organic TikTok post can still pass 5×, so the flag goes to an analyst. It does not move the post.

## Step 5. Label and write

- After the check, "No identified paid evidence" means: no paid date, no ad tag, no ad link and no measured gap (Mode T: and no model flag). It is still not proof that the post is unpaid. Readers take "organic" as "not paid", so say this in the note every time.
- Write these lines in the methods note and in the QA tab: "Boosted-post check, mode E, ad data to AS_OF: N posts moved off the latest read (X latest views, Y selected views). 'No identified paid evidence' is not proof that a post is unpaid: a boost with no ad record stays in that group."
- The check only changes which read a post uses. Do not subtract paid views. Do not add paid impressions (section 7 still applies).
- The check does not change the sign-off rules. Tag each figure CONFIRMED, NEEDS-ANALYST or UNVERIFIED as before.

## Step 6. Benchmarks

When a benchmark pool uses the latest read, use only the posts that stay in "No identified paid evidence" after the check, and leave out the posts with the reach flag. In Mode T, use only `REPORTING_ACTION = 'KEEP'`, and give the WAIT and CHECK counts that you left out. `--output benchmark` does all of this.

Footnote: "Boosted posts removed: N (boosted-post check, mode, date). Reach-flagged posts left out: M (views at 5× followers or more)." The descriptive benchmark is the pool median, with the post count as the footnote.

## QA rows (add to vn-bira-standard-data-pull section 13)

9. Check mode, as-of date, and the ad data cut-off (Mode E) or the table run date (Mode T).
10. The `check_summary` output: posts and views moved, by `paid_check`.
11. The read-group counts still add up to the population. The check moves posts. It never adds or removes a post.
12. With `--check off`, the rollup equals 12.1 on every column.
13. The `reach_flags` output: each flagged post, its views per follower, and its day-one views. Each one is NEEDS-ANALYST until the paid team answers.

## Reference result

Reproduction case of vn-bira-standard-data-pull section 13, without the partner list (`--urls-file` not used), as of 2026-09-22. Run on 2026-12-20, Mode E.

| | Check off (equals 12.1 on every column) | Check on |
|---|---|---|
| Posts (with views) | 131 (122) | 131 (122) |
| No identified paid evidence | 88 posts, 1,424,471 views | 84 posts, 1,147,786 views |
| Day-one proxy (may include paid) | 4 posts, 3,956 views | 8 posts, 17,534 views |
| Observed pre-boost | 34 posts, 286,933 views | 34 posts, 286,933 views |
| Total views | 1,715,360 | 1,452,253 (-15.3%) |
| ER (er_eng ÷ er_views) | 1.53% | 1.69% |

The check moved 4 Instagram posts, all MEASURED_SOCAPI_GAP: 276,685 latest views became 13,578 day-one views. UNVERIFIED: whether these 4 posts are on the partner's list of 7. The list was not available for this test.

The reach flag found 2 TikTok posts from the brand's own account: 496,200 and 180,400 latest views on 4,212 followers (118× and 43×). Their day-one reads are 24 and 3 views. Their ER is 0.04% and 0.02%; the account's 31 other posts with no paid evidence have a median of 1.76% (BIRA, latest read as of 2026-09-22). SocialAI (TikTok's own data, read 2026-12-20) agrees: 0.03% and 0.02%, against 0.05% for the one post on this account with a BIRA paid date. Together they are 59% of the 1,147,786 views left in "No identified paid evidence". Mode E did not find them: there is no tag or ad link. The latest-read benchmark changes from 80 posts with views, median 1,558.5, to 78 posts, median 1,529.5. UNVERIFIED: whether the paid team boosted these 2 posts.

Table mode was tested with a stand-in table (TikTok posts flagged by the model only). All 55 step-4 TikTok posts moved to the day-one read (4 have no day-one read, so they show as an early measurement gap). None used a start date. It was not tested on the real table, because the table is not live.

## Limits: the caveat that can change a decision

- **Mode E has no model.** A boost with no tag, no linked ad and no measured signal stays in step 4. On TikTok, Mode E finds only tags and ad links. "No paid record found" is not "organic". The reach flag covers TikTok only and catches only the large boosts (5× followers or more: 46% of recorded TikTok boosts). A small boost stays hidden.
- **Paid records arrive late.** Tags and ad data can come days or weeks after the boost. Run the check again before a final report.
- **TikTok model flags (Mode T) are less certain.** On new posts (clean test, day 30, labels of 2026-12-19), 71% of TikTok paid calls were right (Instagram 96%). Watch time suggests that most of the wrong-looking calls are boosts with no record: 36 of the 40 that have a watch time watch like paid posts. That is evidence, not proof (UNVERIFIED until the paid team's blind check). A wrong flag gives a post the day-one read: a low number, not a promise nobody can keep.
- **The SocAPI gap is today's value.** That table keeps no history. On a frozen report it can flag a boost that started after the as-of date. The post then gets the day-one read.

## Files

| File | Use |
|---|---|
| `references/spine_with_check.sql` | 12.1 spine and rollup with the check. Mode E between the `[mode E start]` and `[mode E end]` lines. |
| `references/mode_t_chk.sql` | Mode T replacement for the Mode E lines. Placeholder `{{CHECK_TABLE}}`. |
| `scripts/fill_sql.py` | Fills the placeholders, picks the mode and the output, and turns the check off for the reproduction test. |

The logic comes from the detector repo (jcuthbertson-hue/boosted_or_organic_detector): `sql/05_boost_flags.sql` (evidence tiers), `sql/09_paid_classification_table.sql` (table), `docs/USER_GUIDE.md` (actions), `docs/MODEL_CARD.md` (accuracy).
