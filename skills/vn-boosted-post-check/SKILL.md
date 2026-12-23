---
name: vn-boosted-post-check
description: Find boosted Instagram and TikTok posts that have no BIRA paid date, before any organic figure goes out. Use this skill inside vn-bira-standard-data-pull (checklist steps 1 and 5b) every time a pull gives organic views, organic ER, an organic benchmark, a "typical post" or a creator or post ranking from in-feed Instagram or TikTok posts, even when nobody mentions paid or boosted posts. Also use it when someone asks if a post was boosted, whitelisted, run as a Spark Ad or dark post, why views are far above followers, or how much of a campaign's organic views can be paid. It adds a paid check to the 12.1 spine SQL, moves boosted posts off the latest read, flags posts that look boosted but have no record, gives total views beside organic views for each client, campaign and platform, adds QA rows, stops a pull when the BIRA mart is empty, and gives a best estimate of the organic total for 10 or more boosted posts.
---

# VN boosted-post check

## Bottom line

BIRA gives a post with no paid date the latest read (vn-bira-standard-data-pull, section 3, step 4). The latest read includes paid views. Many of these posts are boosted, but nobody logged a paid date.

All clients, in-feed posts published 2026-09-25 to 2026-12-18 that have no BIRA paid date (BIRA and ad tables read on 2026-12-22):

| | Instagram | TikTok |
|---|---|---|
| Posts with no BIRA paid date | 5,537 | 3,591 |
| Posts with paid evidence (ad tag, ad link or measured gap) | 436 (7.9%) | 128 (3.6%) |
| Their share of the latest public views of the group | 32.7% | 44.8% |

Source: detector repo, `results/hidden_boosts_2026-12-22.json` and `results/hidden_boosts_2026-12-19.json`. The view shares depend on a few very large posts. The Instagram share was 27.1% three days earlier. The post shares (7.4% then, 7.9% now) are the steadier figures.

So: without this check, the step-4 "organic" total can include large paid totals. The check finds these posts and gives each one a read from before the boost, or the day-one read. It also replaces a BIRA "pre-boost" read that is dated after the first ad spend day, because that read already includes paid views. And it flags posts that look boosted but have no record, so that an analyst can ask the paid team (step 4).

## When to use it

Use it in every vn-bira-standard-data-pull run that reports an organic figure for in-feed Instagram or TikTok posts.

Do not use it for these:
- A figure labelled "includes paid" (total delivered reach, a match to the Sigma dashboard). That figure uses `VIEWS_LATEST` for all posts. For total views on a past as-of date, use `total_views_includes_paid` from `--output summary`: `VIEWS_LATEST` is always today's number.
- YouTube, Facebook and Stories. The check has no data for them. Give them their own line with their views, write "not checked for paid", and do not add them to an organic total. If BIRA logs a paid date on some of these posts, the `summary` note gives the count and their views: say that too, because most of the views can come from them. `preflight` gives the Stories (`stories_in_window`, `stories_with_views`, `stories_views`: many Stories have no view count, so write "X views on K of N Stories"; `stories_estimated_views` of them are modelled, not measured: say so) and, with `--platforms`, the posts of the other platforms (`other_platform_posts_in_window`, `other_platform_views`).

## Step 1. Check that BIRA is loaded, then choose the mode

This skill needs read access to `BI_REPORTING_APP`, `DM_PAID_MEDIA` and `SNOWFLAKE_EDW`. If a query says that an object does not exist or is not authorized, stop and ask BI for access. Do not drop the part that failed.

Run the commands from this skill's folder, or give the full path of the script. Give `--urls-file` a full path too.

Run the preflight first. A bad refresh can leave the BIRA mart empty. Then each query gives "0 posts" with no error, and that looks like a real answer. This happened on 2026-12-22 at 14:06 Eastern. The tables were full again the next morning.

```bash
python3 scripts/fill_sql.py --keys 111,222 --tz America/New_York --start 2026-10-01 --end 2026-11-30 --as-of 2026-12-21 \
    [--platforms Instagram,Tiktok] --output preflight
```

If the request gives no start date ("so far"), run the preflight with `--start 2025-01-01` and today as the end. Then use its `first_post` as the start. If you cannot ask for the timezone, use America/New_York and write that you assumed it.

| `status` | Do this |
|---|---|
| OK | Continue. |
| STOP: empty or part-loaded | Do not report a number. Tell the requester and the BIRA table owner (named in vn-bira-standard-data-pull). To continue, read an older copy: add `--at "YYYY-MM-DD HH:MM:SS +0000"` (UTC) to the preflight. Try 1 hour ago, then 3, 6, 12 and 23 hours ago, until it does not say STOP. Then use the same `--at` in each command, and write the time in the QA tab. Snowflake keeps the older copy for 1 day only. The ad tables stay live. |
| STOP: no post for these keys and dates | Check the campaign keys, the window and the timezone. |
| STOP: no daily reads | The as-of date is before most posts, or the time series is not loaded. Check the as-of date first. |
| WARNING | Continue, but name each gap beside the figure: missing keys, posts with no daily reads, partner URLs with no match, or old reads (the text gives them for each platform, with the typical date: the median, from 5 posts on; views and boosts after them are not in the numbers; this is normal for Instagram posts older than about 60 days, see Limits). Keys of two or more clients: give each client its own numbers. Every output has a client or campaign column, except `preflight` and `rollup` (no client) and `posts` (the campaign key only): run those three once for each client. Posts that are not in the mart: the count covers the full campaign, all dates, with Stories, so find how many are in your window first. |

`posts_also_in_other_campaigns` counts the posts of the pull that also belong to a campaign outside your keys, and `other_campaigns` names those campaigns. A report of such a campaign counts these posts too. Say so if both numbers go to the same reader.

If `partner_list` says that no list was given, ask the paid partner for possible paid posts, or say in the message that there is none. The list comes from the paid partner's extract (block H of the data pack). If an earlier pack of this campaign used one, ask its owner for it: without the list you cannot reproduce that pack. Give it with `--urls-file`.

Then choose the mode. Use **Mode E** (evidence query) unless a live detector table exists. For an as-of date in the past, always use Mode E: the table holds only today's calls, and the script refuses Mode T when the as-of date is more than 2 days ago. For a live pull, run this read-only query:

```sql
SHOW TABLES LIKE 'PAID_CLASSIFICATION__POST' IN ACCOUNT
```

- **No row: use Mode E** (evidence query). On 2026-12-22 this query found no table, so Mode E applies until a BI person starts the daily run.
- **Two rows or more:** ask BI which table is live. Until then, use Mode E.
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
| Action column | Blank | `paid_check_action` in `--output posts`, from `REPORTING_ACTION` of the table (KEEP, KEEP_ORGANIC_PART, TRIM, WAIT, CHECK) |

## Step 2. Fill and run the SQL

`references/spine_with_check.sql` is the 12.1 spine with the check added. Each added or changed part has the tag `[check]` on its line or on the first line of its block. The script removes the tags and comments from the SQL that it prints. With `--check off` the result is the 12.1 result.

Fill the placeholders with `scripts/fill_sql.py`. The Snowflake MCP runs one statement with no SET variables, so the script replaces the placeholders as text:

```bash
python3 scripts/fill_sql.py --keys 111,222 --tz America/New_York --start 2026-10-01 --end 2026-11-30 \
    --as-of 2026-12-21 [--urls-file partner_urls.txt] [--mode T --table DB.SCHEMA.PAID_CLASSIFICATION__POST] \
    --output summary
```

`--check off` works only with `--output rollup` and `--output posts`.

The tool limit is one statement per call. Run the text that the script prints, with no change. The text is long (`pack`: about 42,000 characters). If your shell cuts it, save it to a file and read the file in parts. Under the SQL, the script prints a `[copy check]` line. After the query, run that small query with the `query_id` of the result. It says COPY OK, or STOP if one character changed. Do this for each output that gives a number for the answer.

**The short way, for a pull with up to about 10 campaigns and 700 posts:** run `--output pack`. It gives `summary`, `check_summary`, `coverage`, `flags` and `benchmark` in one statement, one JSON text per row (a field with no value is left out). Then read items 2, 3, 4, 5 and 7 below for how to use each part. The pack does not have `reads`, `organic_estimate`, `rollup` and `posts`. Run `reads` if a list in `flags` has a post, and `organic_estimate` if a reader asks how much was organic. For QA rows 11 and 18 the `check_summary` rows are enough: add up `posts` and `views_after_check`. Run one statement at a time. The Snowflake tool stops waiting after about 55 to 60 seconds. `pack`, `organic_estimate` and `summary` often need 40 to 90 seconds, so this is normal, and the query still finishes. Then you have no query id: run the `[after a timeout]` line that the script printed. It gives the id and the status. Run it again until the status is SUCCESS. (If you read the result too early, Snowflake says that it "has expired". It has not: the query still runs.) Then read the result with `SELECT * FROM TABLE(RESULT_SCAN('<query_id>'))`, and use the same id for the copy check. (Write exactly `SELECT *`, with no LIMIT, no WHERE and no query around it. For an output with date columns, any other form fails with `Failed to cast variant value`.)

If the request is for Instagram and TikTok only, add `--platforms Instagram,Tiktok` to each command. Then the ALL rows have no YouTube, which the check does not cover. If the request gives no year, state the year that you assumed. Dates are YYYY-MM-DD only. For a live pull, the as-of date is today. The script refuses an as-of date in the future, and a publish window that ends after the as-of date.

BIRA gets new reads during the day. If two outputs differ by a few views, new reads arrived between them. Quote the number from `summary`, and write both times in the QA tab. If the difference is large, run the outputs again.

Run the outputs in this sequence, after a preflight that says OK or WARNING:

1. If a prior pack exists, reproduce it first. A pack made without the check: use `--check off` (`rollup` or `posts`), which gives the 12.1 result. A pack made with the check: use the same as-of date and mode, with the check on.
2. `--output summary`. This is the table for the answer, with one row for each client, campaign and platform. A post that is in two of your campaigns counts one time, in the row of the higher campaign key (`preflight` gives the count: `posts_in_two_of_these`). The total is right. For the number of one campaign, run its key alone. This is common: of the posts published from 2026-09-25, 520 of 6,307 on Instagram and 435 of 4,127 on TikTok are in two campaigns or more (all clients, read on 2026-12-23). **The columns that start with `quote_` belong together.** They all describe the same posts: checked for paid, not flagged and with no jump in views. So `quote_views`, `quote_posts` and `quote_er_pct` go in one sentence, and the rows add up. The ER needs a view count and at least one engagement count, and it leaves out posts with hidden likes. So it can cover fewer posts: if `quote_er_posts` is lower than `quote_posts`, write it beside the ER. What the quote leaves out stands beside it: `flagged_posts`, `jump_posts` and `not_checked_posts`, each with its views. Read the `note` column and do what it says:
   - **Quote ...** is the organic number to give. It is a count of views, not the view count of these posts: a boosted post counts only its views before the boost. So write "we count X organic views from N of M posts", and never "these posts have X views". If the views left out are more than the quote, say first that most of the views are still open.
   - **SHARE** gives the organic share of all checked posts (see "Organic share" below).
   - **Of this number** splits the quote into three parts: proven by the creator's own count, which covers 80% or more of these views (`quote_proven_views`), no sign of paid but no proof (`quote_unproven_views`), and the views of boosted posts with no such proof (`quote_boosted_views`): the last read before the boost, or the day-one read, which can hold some paid views. They are right only if the date of the boost is right. A boosted Instagram post is in the first part only if it uses a read from before the boost and the creator count covers that read. A post on the day-one read is always in the third part. Give all three. With only the second part, a reader thinks that the rest is proven.
   - If the note names posts with a jump, `views_with_jump_posts` is the higher number, with these posts in it. Give it second. Why the lower one first: of the Instagram posts that grew 5 times or more after week one and have a known answer, almost all were boosted (342 of 346 new posts, detector repo, `results/creator_count_stopped_2026-12-23.json`).
   - **Low: N of M posts were boosted** means that the number stops at the last read before the boost, or at day one, for these posts. If all posts were boosted, call it "views before the boost". It is not the organic views of the campaign.
   - **EARLY BOOST** means that posts with a boost in the first days, or with no known start, hold a large part of the total views. The SQL has only their first views (day 0 is the day of publishing), so they count almost nothing here. Say it beside each organic share: without it, a reader takes a low share for weak content.
   - **Of these N flagged or jump posts, K have a paid record** means that the boost probably started before the date that we know. Ask for the first ad day.
   - **TOTAL TOO LOW** means that Meta counts more plays than BIRA on some boosted Instagram posts (`missing_ad_plays`). Then do not call the BIRA total "paid included": write "total in BIRA", and give the missing plays beside it.
   - **LOOK FIRST, likes hidden** gives posts that stay in the number, but the low-engagement flag could not test them. A person must look at them before the number goes out (list 2 of `flags`).
   - **LARGE, look at them** gives posts that stay in the number, but one post holds 10% or more of the client's `quote_views` on that platform, and nothing proves that the views are organic. Some can be boosted posts with only a BIRA paid date: their views stand in the third part of the split, not in the second. A person must look at them too (list 3 of `flags`).
   - **ONE SIGN** gives posts where only the Meta play count shows a boost, and that sign alone takes away views equal to 10% or more of the platform's number (list 4 of `flags`). Name these posts first in the question to the paid team, because one answer can change the total a lot.
   - **ER CHECK** gives posts with more than 1 like for each 4 views. That is rare: 27 of 5,258 Instagram posts and 1 of 2,849 TikTok posts (1,000 views or more, published from 2026-09-25, all clients, read on 2026-12-23). We do not know the cause. Give the ER with and without them (`quote_er_pct_without_them`), and look at the posts (list 5 of `flags`; a large post or a one-sign post stays on list 3 or 4).
   - **LATER PAID DATE** gives posts with a BIRA paid date after today. It is a planned boost or a wrong date. The check does not use it, so ask. The note says how many of them are flagged or have a jump: these are not new posts to worry about.
   - **Old reads** gives the posts that BIRA did not read in the last 7 days, with the first and the last date (in the platform rows). The "typical date" (from 5 posts on) is the median: half of these posts stopped on or before it. Write the dates beside the figure.
   - **NOT FINAL** (Mode T only) gives posts in the number that the model calls WAIT or CHECK, or did not score. Say so beside the figure.
   - **CAUTION** names the platform where there are signs of boosts but no ad record (`coverage` shows the campaign). There, more boosts can be hidden, also when the lists are empty.
   - **No view count to use** gives posts that count in `quote_posts` but add 0 views, and how many of them were boosted (`quote_boosted_posts_no_view_count`). For an average, divide by `quote_posts_with_views`.

   `organic_views_standard` is the rollup total. It equals the quote plus the flagged, the jump and the not-checked views (`not_checked_views`, the standard read; `not_checked_total_views` is the newest count, and the note uses that one). `total_views_includes_paid` is the newest BIRA view count of all posts. On Instagram it can miss ad plays, so read `missing_ad_plays` beside it. `posts_not_in_total_views` gives the posts that BIRA never read with a view count, so they add 0 there too. `first_post` and `last_post` are the real dates. If the first post is weeks after the requested start, write the real dates.

   **Organic share.** "How much of the total is organic?" has one answer with two numbers. `organic_share_pct` is `quote_views` ÷ `checked_total_views`: the views of all posts that the check covers, with the ad plays that BIRA misses. The posts that the quote leaves out are in this total, but they count as 0 organic. `organic_share_with_left_out_pct` adds them at their standard read. Give both if they differ. Do not divide `quote_views` by the views of only the counted posts: when the posts left out are large, that share looks much too good (in one test campaign 29%, against 11% to 13% of all views). A share of 100% means that the check found no sign of paid. It is not proof.

   **ER.** Only `quote_er_pct` is called "ER". It is the locked VN formula: (likes + comments + shares + saves) ÷ views (vn-analyst-intake, Rule 6). It adds the parts that BIRA has. TikTok has almost no saves. On Instagram, saves and shares come only from the creator's own data (`quote_er_posts_with_saves` gives the count), so the ER is a little too low for the other posts. To say that one platform or campaign is better than another, compare `quote_er_pct_likes_comments`: it has one basis for all posts. For creators or posts, calculate it from `--output posts`: SUM(sel_likes + sel_comments) ÷ SUM(sel_views), only the rows with `in_quote` true and `likes_hidden` false. Call it "likes + comments rate", never "ER", and do not put it in the same table as the ER.

   In Mode T the split into three parts is less exact: Mode T does not read the creator count of a post with no paid record, so all these posts are in `quote_unproven_views`. Mode T also does not read the Meta play count: `missing_ad_plays` is always 0, so the organic share can be too high, and `creator_count_pct_of_views` is always empty. For a share, use Mode E.
3. `--output check_summary`. It shows the posts and views that the check moved: the basis before and after, by evidence tier, and the flagged posts. Put it in the QA tab.
4. `--output coverage`. It shows, for each campaign and platform, if any post links to an ad record. A WARNING or NOTE there means that a boost can be invisible: say so beside the figure. A post that is in two campaigns counts under the higher campaign key only.
5. `--output flags`. It gives five lists: 1 flagged posts, 2 posts to look at first, 3 large posts, 4 posts that one sign alone moved, 5 posts with a very high like rate. Each row has the reason and the numbers for a decision (step 4). `in_quote` says if the post is in `quote_views`.
   Then run `--output reads`. It gives the daily views of each listed post in one line, with the BIRA paid date and `paid_check_start`: the first ad spend day or the BIRA paid date, whichever is first. With no ad record, that is only the BIRA paid date again. Look for the day of a jump. `later_paid_date` is a BIRA paid date after the as-of date. Flat days are left out: a read is there if it differs by more than 2% from the read before or after it (the first read, the last two and the read in use are always there). "(7 days with no read)" means that BIRA has no read there: do not call the next step a one-day jump. One missing day has no mark, so look at the dates. If `views_used` is not the same as the number on that date, BIRA used the creator's own count.
6. `--output rollup` (block C) and `--output posts` (block B), with the check on. The Snowflake tool cuts a large result at about 650 posts. The only sign is `Result truncated` in the `execution_status` line. So `posts` comes in pages of 400: run `--page 1`, `--page 2`, and so on, until `row_no` reaches `rows_total`. Then compare the row count and the views with the rollup before you rank creators or posts.
7. `--output benchmark` for a benchmark or a "typical post" (step 6).
8. `--output organic_estimate` when a reader asks how much of a total was organic (step 7). On Instagram it also uses the creators' own counts for boosted posts, so it is often higher and better than the quote.

If you cannot run Python, replace the placeholders by hand. Then only block B and block C work, and there is no preflight. So first run the row-count query of vn-bira-standard-data-pull section 1. If the mart has 0 rows, or far fewer than before, stop. For block B, add `QUALIFY ROW_NUMBER() OVER (ORDER BY pub_date, POST_URL) BETWEEN 1 AND 400`, and repeat for the next pages. For Mode T, replace the lines from `[mode E start]` to `[mode E end]` with `references/mode_t_chk.sql`.

For a live pull, 12.1 says to use the mart `*_LATEST` columns in place of `l.*`. You do not have to do that here: with today as the as-of date, the SQL already takes the newest daily read.

## Step 3. Read basis with the check

The check adds steps 3b and 3c to the section 3 table, and a test to steps 1 and 2. The partner list (step 3) stays.

Step 1 test: do not use the BIRA pre-boost read if its date is after the first ad spend day, or after the as-of date. In a report with a past as-of date, a BIRA paid date after the as-of date also does not count, in step 1 and in step 2: on that date, nobody knew about the boost. The post then goes to 3, 3b, 3c or 4. Why: on 2026-12-22, 93 BIRA pre-boost reads (all clients) were dated after the first ad spend day. Of the 22 TikTok reads that have an earlier read to compare, 21 were more than 3 times the last read before the ads. Reads from the first ad spend day itself were clean: 0 of 20 were more than 1.5 times the earlier read (detector repo, `results/preboost_read_check_2026-12-22.json`). So step 1 accepts a BIRA read from that day. Step 3b stops one day earlier, because it can use a public count, and that count can hold ad views from the first day.

| Step | Test | Read used | `read_basis` | `read_group` |
|---|---|---|---|---|
| 3b | Step-4 post, or a post that fails the test above. The check finds paid evidence with a start date. A read with views exists from the publish day to the day before the start. | Newest such read (max rule) | Observed pre-boost (check) | Observed pre-boost |
| 3c | Step-4 post, or a post that fails the test above. The check finds paid, but there is no start date or no read before it. | Day-one read | Day-one proxy (check) | Day-one proxy (may include paid) |
| 4 | None of the above | Latest read | No identified paid evidence | No identified paid evidence |

The start date is the first ad spend day (tag or ad link) or the BIRA paid date, whichever is first. Do not use the detector's detected start (`BOOST_START_DETECTED_DATE`). In its test it gave a usable date for only 19 of 64 Instagram posts (detector repo, `results/boost_start_eval.json`). A post that only the model flags always gets the day-one read.

The `paid_check` column tells why a post moved. Strongest first:

| `paid_check` | Meaning |
|---|---|
| CONFIRMED_PAID_TAG | The paid team's post-ID tag is on an ad with spend (few tags before October 2026). |
| CONFIRMED_AD_LINK | An ad with spend runs the post. Meta: post key, or the shortcode in the ad name. TikTok: video id, and the spend is on that video (one Smart+ ad can hold many videos). |
| MEASURED_OPTIN_GAP | Instagram: the creator's own count (opt-in, organic only) is less than 80% of public views. If that count stopped (no change for 7 days or more while public views grew 5% or more), the check compares on the day it stopped. So a post can have a low `creator_count_pct_of_views` and still be in NO_PAID_EVIDENCE: it has no measured gap, but also no proof. |
| MEASURED_SOCAPI_GAP | Instagram: SocAPI plays outside Instagram and organic Facebook are more than 25% of Instagram plays. Most of them are ad plays on Facebook. |
| LOGGED_PAID_DATE_ONLY | Only the BIRA paid date says paid. |
| MODEL_PREDICTED | Mode T only. The model says paid. There is no paid record. |
| NO_PAID_EVIDENCE, NOT_SCORED | No move. One exception, in a report with a past as-of date: a post whose BIRA paid date or pre-boost read is after the as-of date goes to the latest read by that date. |
| NOT_CHECKED, NOT_IN_TABLE | No move, and no check. NOT_CHECKED is a platform the check does not cover. NOT_IN_TABLE (Mode T) is a post that the detector table does not have. Label these figures "not checked". |

## Step 4. Look at the flagged posts and the "look first" posts

The check cannot see a boost that has no ad record and no measured gap. So the SQL looks at the read that the pull uses as organic (the latest read or a pre-boost read) for signs of a boost.

**List 1, flagged posts.** They look boosted.

| Flag | Rule | Boosts with an ad record that it finds | Organic posts that it marks by mistake |
|---|---|---|---|
| High reach (`reach_flag`) | TikTok: views at 5 times the followers or more | 81 of 175 (46%) | 0 of 531 (*) |
| Low engagement (`er_flag`) | TikTok: ER under 0.3%, on 10,000 views or more | 159 of 251 (63%) | 1 of 164 |
| | Instagram: ER under 0.1%, on 10,000 views or more, likes not hidden | 47 of 159 (30%) | 0 of 923 |
| Late jump (`jump_flag`) | TikTok: 10 times the views of week one or more, on 10,000 views or more | 16 more of 251 | 1 of 57 |
| | Instagram: the same rule | 23 more of 159 | 2 of 789 |
| Sudden jump (`sudden_flag`) | Instagram: from one daily read to the next (1 or 2 days later), 10 times the highest views so far, with 10,000 views or more added | 9 more of 159 | 2 of 923 |

On new posts, the three TikTok flags together find 194 of 251 boosts with an ad record (77%), and the three Instagram flags find 79 of 159 (50%). Outside the largest client they find 125 of 182 (69%) and 38 of 92 (41%). So "no flag" is not proof. An Instagram read does not get a jump flag, and is not on list 2, if the creator's own count is 80% or more of it: that count holds organic views only, so it already answers the question. (For a post with no paid evidence, this works in Mode E only.)

(*) These 531 posts have no paid record, and the detector's model also says not paid. Of 63 more posts with no paid record that the model calls paid, 39 have the flag too. We do not know if those are boosts or mistakes.

"Views of week one" is the newest read of day 3 to 7 after publishing. A post with no read on those days, or with a read in use from day 7 or earlier, cannot get the late-jump flag. The sudden-jump test uses reads from the day after publishing, up to the read in use. The highest views before the jump must be 100 or more. The test does not use the read just before the jump: on some days one read is far too low, and the return to normal then looks like a jump (`results/low_read_2026-12-23.json`). High reach uses the higher of the two follower counts in BIRA (the owner of the post, or all its creators together).

Source: all clients, posts published from 2026-09-25 (detector repo, `results/reach_flag_check_2026-12-20.json`, `results/low_engagement_flag_2026-12-23.json`, `results/late_jump_flag_2026-12-23.json`, `results/sudden_jump_flag_2026-12-23.json`; the Instagram numbers were corrected in `results/creator_count_stopped_2026-12-23.json`). Each rule was written before its test. The idea for the sudden jump came from one campaign of the new group, so that group is not fully independent. On 2,211 older organic Instagram posts, the three Instagram flags together mark 34 (1.5%). The Instagram low-engagement flag missed our own line of 30% by one post (47 of 159 is 29.6%). We keep it, because it marks 0 of 923 organic posts and it only sends a post to a person. The Instagram late jump first failed its test. The test was wrong: it called a post organic because of a creator count that had stopped weeks before the jump. With the count used only up to the day it stopped, the rule marks 20 of 2,090 older organic posts (0.96%; our line is 1%). That is a correction of the old test, not a new independent one. High reach is not used on Instagram, because there it marks 13 of 702 likely organic posts.

What to do with a flagged post:

- **Do not count it as organic until the paid team answers.** The flag does not move the post, so the rollup still includes it. `quote_views` in `--output summary` does not. Beside it, write: "Not included: N posts that look boosted and are not confirmed, X views."
- **Ask the paid team.** Send the list. If they say yes, put the post on the partner list (step 3) and run again: it then gets its day-one read. This does not move a post that already has a BIRA pre-boost read. Keep such a post out of the quote, and give the first ad day to BI, so that they correct the paid date. If they say no, include it and write who confirmed it.
- **Tag each figure that includes a flagged post NEEDS-ANALYST.** Give the post's day-one views (`dayone_views`) beside the views that the pull uses (`views_used`), so the reader sees the size of the doubt.
- **Keep it out of a "typical" figure and a benchmark.** `--output benchmark` does this.

**List 2, look first.** These posts have no flag, but there is a reason to look. The ones with a jump are not in `quote_views`. The ones with only hidden likes are in it. All have 10,000 views or more.

| Reason | Why look | Why it is not a flag |
|---|---|---|
| Late jump | The post has 5 to 10 times the views of week one. A boost that starts after a good organic start looks like this, and its ER stays normal. | On Instagram, 36 of 2,090 older organic posts (1.7%) also grow 5 times or more. Our line is 1%. |
| Sudden jump | TikTok: from one daily read to the next, 5 times the highest views so far, with 10,000 views or more added. | Organic TikTok posts also do this: 19 of 596 (3.2%). A jump from day 1 to day 2 can be a normal launch: say so when you ask. |
| Likes hidden | The low-engagement flag cannot test the post. | Hidden likes say nothing about a boost. |

List 2 can also hold a post with a pre-boost read. If the reason is a jump, the boost probably started before the logged paid date, and the "before the boost" read already holds paid views. In one real pull, one such read was more than half of a campaign's Instagram number: the views grew more than 100 times in twelve days, and the paid date was logged one day after that. Ask the paid team for the first ad day. If the only reason is "likes hidden", the read is probably fine.

**List 3, large.** One post holds 10% or more of `quote_views` of the client on that platform (10,000 views or more), with no flag and no creator count that covers its views (`creator_count_pct_of_views` in `flags`; empty means that there is no count). It has no paid record, or it was boosted and only the BIRA paid date gives the start. In the second case the date can be too late, and the read can already hold paid views: ask for the first ad day. If its views jumped 5 times or more, the `reason` says it, with the day: put that in the question. Size says nothing about a boost, but a mistake here changes the total.

**List 4, one sign.** The check calls the post boosted only because Meta counts more plays than the Instagram app shows (MEASURED_SOCAPI_GAP): no ad, no paid date and no creator count. The post then gets its day-one read, and this takes away views equal to 10% or more of `quote_views` of the client on that platform. On the posts where we could compare this sign with the creator's own count, it was right on 771 of 840 (92%; all clients, read on 2026-12-23, detector repo, `results/view_gap_sign_2026-12-23.json`). So most of these posts are boosted, but one wrong answer moves the total. Ask the paid team, and give both numbers.

**List 5, like rate.** The post has more than 1 like for each 4 views, on 1,000 views or more. This says nothing about a boost, but it makes the ER too high. In one test campaign, 2 posts moved the Instagram likes + comments rate from 4.05% to 6.19%. The cause is not known, so give both ERs.

For each post on lists 2, 3 and 4, open the post and look at its daily views (`--output reads`). If you cannot open the post, use the daily views and write "posts not opened" in the QA tab. A jump on one day is a question for the paid team: send it with list 1. Also compare the days: posts of one client that jump on the same day are usually one boost. **Not on 2026-10-21 and 10-22.** From 2026-10-14 to 10-20 the public view count of almost every Instagram post stood still in BIRA (98% of the reads with no creator count; all clients, posts published from 2026-09-01), while likes went up on many. It caught up on 10-21 and 10-22. So a jump on those two days can be a week of growth, and a read from 10-14 to 10-20 can be up to a week too low. The mark stays, because most such posts with a known answer were boosted (77 of 81; detector repo, `results/stopped_counts_2026-12-23.json`), but the date proves nothing. If you get no answer before the figure goes out, write for list 2: "N posts with X views have a late jump in views or hidden likes, and no confirmed answer. We asked the paid team." This matters: in one test pull, 1 flagged post and 2 posts with a jump held 71% of a client's standard Instagram number. A fourth post (list 3) held 18% and grew on the same days as two of them.

**Compare a post with its own account.** `er_pct` stands beside `account_median_er_pct`, the median of the same account's other posts in the pull with no paid evidence, no flag and no jump (`account_other_posts` gives the count; the post itself is not in it). With fewer than 3 other posts there is no median. A large difference supports a boost. It is not proof: 8 of 140 TikTok posts with no paid record (5.7%) had 3% or less of their creator's usual engagement rate (likes + comments + shares, no saves; detector repo, `results/engagement_signal_check_2026-12-20.json`).

**Hidden likes.** When an Instagram account hides its likes, the data shows no like count or exactly 3 likes. Of 14,157 Instagram posts with 10,000 views or more (BIRA mart, published 2025-09-01 to 2026-12-21, read on 2026-12-23), 735 have exactly 3 likes, 167 have no count, none has 1 or 2, and only 1 has 4 to 10. So on an Instagram post with 1,000 views or more, no count or exactly 3 means "likes hidden". Such a post has no usable ER: `summary` and `benchmark` leave it out of the ER (`quote_posts_likes_hidden` in `summary`, `likes_hidden_not_in_er` in `benchmark`) and keep its views. If the newest read has a normal count, the likes only came late, and the post is not on list 2. On TikTok, and on small posts, an empty count means zero likes.

A flagged pre-boost read means that the paid date can be too late: the read can already hold paid views. This is rare, but the posts are large. On 2026-12-22, 3 of 264 TikTok posts with a BIRA pre-boost read (published from 2026-09-01, all clients) were at 5 times their followers or more, and they held 11.3 of the 15.3 million pre-boost views.

Write one line in the QA tab: "Flagged: N posts, X views in the standard total (Y day-one views; Z posts have no day-one read). Jump in views: N posts, X views (`jump_posts`, `jump_views`). Likes hidden: N posts, X views (`quote_look_first_posts`, `quote_look_first_views`). Large: N posts, X views (`quote_large_posts`, `quote_large_views`). One sign: N posts, X of their Y views (`quote_one_sign_posts`, `quote_one_sign_views`, `quote_one_sign_total_views`)."

## Step 5. Label and write

- After the check, "No identified paid evidence" means: no paid date, no ad tag, no ad link and no measured gap (Mode T: and no model call). It is still not proof that the post is unpaid. Readers take "organic" as "not paid", so say this in the note every time.
- On Instagram, only the creator's own count (opt-in) can rule a boost out, and only up to the day that the count stopped. Many counts stop. So the check uses it as proof only if it covers 80% or more of the views in use. Most posts do not have such a count: 3,588 of the 5,173 posts with no paid evidence (69%; all clients, published 2026-09-25 to 2026-12-18, reads to 2026-12-22), with 92% of the views (detector repo, `results/creator_count_stopped_2026-12-23.json`). (If BIRA has only the creator's count and no public count, the views in use are that count, so they are proven.) A SocAPI play count with no gap is not proof: it showed a gap for only 50 of 149 new posts (34%) whose ads had 35% or more of the plays (detector repo, `results/hidden_boosts_2026-12-22.json`). On TikTok, no reading can rule a boost out. `quote_unproven_views` in `summary` gives the views for your pull. Give them beside the figure: "X of the Y views come from posts with no paid record and no creator count that covers them, so we cannot prove that they are organic."
- Write these lines in the methods note and in the QA tab: "Boosted-post check, mode E, ad data to AS_OF: N posts moved off the latest read (X views before, Y views after). 'No identified paid evidence' is not proof that a post is unpaid: a boost with no ad record stays in that group."
  N, X and Y are the `check_summary` rows with `moved` true and "No identified paid evidence" as the basis before. If posts moved off a BIRA pre-boost or day-one read, give them in a second line. A post with no view count adds nothing to Y: give that count too.
- The check only changes which read a post uses. Do not subtract paid views. Do not add paid impressions (section 7 still applies).
- The check does not change the sign-off rules. Tag each figure in the QA tab: CONFIRMED = it comes from the SQL as printed, the copy check says OK, and no open question can change it. NEEDS-ANALYST = a flagged, "look first", large or unchecked post is in it, `coverage` shows a WARNING for it, or a person must choose. UNVERIFIED = no source or no test behind it (for example, the TikTok estimate).

**A short answer to the requester.** The reader must see the number, what is open, and what to do next. So use these lines, at most about 180 words (300 with a table and links), and leave out a line that has no post. The rest (the full split, Sigma, Stories details) goes in the methods note and the QA tab, unless it changes the decision.

> **[Campaign], [platforms], posts of [first post] to [last post]: we count [quote_views] organic views from [quote_posts_with_views] of [posts, less not_checked_posts] posts, at [quote_er_pct]% ER.** [Most of the views are still open: [X] views are not in this number.] That is [organic_share_pct]% of all [checked_total_views] views of these posts, paid included [, or [organic_share_with_left_out_pct]% with the open posts added]. [[N] posts were boosted in the first days, so only their first views count: a low share does not show weak content.] [[N] boosted posts have no view count from before the boost, so they add 0.] [[N] of these views are plays that only Meta counts, most likely ads: they are not in BIRA or Sigma.] [[N] [platform] posts were last read between [date] and [date]: later views are not counted.] [[N] posts have a very high like rate. Without them, the ER is [E]%.]
> **Open:** [N] posts are not in this number: they look boosted, or their views jumped ([X] views): [links]. [With the posts that jumped, the number is [views_with_jump_posts].] [K of them have a logged boost date, but the views rose before it.] [K of them have a boost date in the future.] [One more post counts only [A] of its [B] views, because one sign says boosted: [link]. If it was not boosted, the number is [C] higher.] [[N] large posts with no proof hold [P]% of the [platform] number: [links].]
> **How sure:** [P]% of the number is proven by the creators' own counts. [U]% has no sign of paid, but no proof. [B]% is from boosted posts, with no proof. [No ad in our ad tables links to any of these posts, so more boosts can be hidden.]
> **Not checked for paid, not counted:** [platform or Stories], [N] posts, [X] views.
> **Source:** BIRA (our post database), the ad tables and Meta's play counts, read [date], [timezone]. ER = (likes + comments + shares + saves) ÷ views, on [quote_er_posts] posts; TikTok has almost no saves. [No partner list of paid posts.]
> **Next:** [who] confirms [what] by [when]. [For a client: a named analyst must sign off first.]

- **Which number to use.** If you give `quote_views` and a best estimate, say why they differ and which one to use: "Use 2.2 million. The higher number, about 2.6 million, also adds the organic views that the boosted posts got after the boost started."
- **Posts, not all posts.** `quote_posts` can hold posts with no view count. In the first line, use `quote_posts_with_views`, and say how many posts add 0.
- **Do not write "this is a low count" for the full number.** It is low for the boosted posts, and it can be too high for posts with a hidden boost.
- **Say "no ad in our ad tables links to these posts", not "no ads ran".** Use that sentence when `coverage` shows a WARNING or a NOTE. The check tests only the link from an ad to a post. The client can still have ads.
- **One number to say aloud:** the platform-total (ALL) row of `summary`, rounded to two digits, with the ER: "So far, we count about 3.1 million organic views, from 63 of 84 posts. We are still checking the other 21 for paid support."
- **`views_with_jump_posts` is the second number.** If the message has no room for that sentence, keep the quote and put the second number in the QA tab.
- **Sigma can show another total.** This total comes from the daily reads. On TikTok one post can make a large difference (4.3% in one campaign). If the reader uses Sigma, give both.
- **Sign-off:** the person who did the pull cannot be the only one who signs it. If you do not know who signs for this client, ask the requester. If the call is today and nobody signed, say: "We are still separating paid from organic views", and give no number.
- **Next:** if you have no deadline, write "before the report goes out". If you do not know who runs the paid media, ask the requester for the name of the campaign's paid media lead. Ask for the full list of boosted posts with the first ad day, not only for the posts on the lists.

For two platforms or more, or two clients, put the numbers in a small table: one row for each platform, with the columns "Organic views" (`quote_views`), "Organic share" (`organic_share_pct`, and `organic_share_with_left_out_pct` if posts were left out), "ER", "Posts counted", "Left out" and "All views, paid included" (`checked_total_views`, so the rows add up to the total in the first line). Use only the Instagram and TikTok rows. YouTube goes in the "Not checked for paid" line, with `not_checked_total_views`. Two platforms can have very different shares: 45.5% and 2.9% in one test campaign. More columns if the reader needs them:
- "Best estimate": `quote_estimate`. Write the kind in the cell: "estimated", or "with the creators' own counts" if the note says that the difference comes only from the creator count.
- "Typical post (median, N posts; average A)" from `benchmark`.

In the table, use `quote_er_pct` for the ER. "Posts counted" is `quote_posts_with_views`. Add one line "**Assumed:** ..." for each choice that you made for the requester.

## Step 6. Benchmarks and the "typical post"

Use `--output benchmark`. It takes only the Instagram and TikTok posts that stay in "No identified paid evidence" after the check, and it leaves out the flagged posts and the posts with a jump. In Mode T it takes only `REPORTING_ACTION = 'KEEP'`. Its last columns give the counts that it left out. The ER of the pool (`er_pct`) leaves out posts with hidden likes; their views stay in the median. Give each client and platform its own median, and call it the typical post. If the pull has two campaigns or more, the output also has one row for each campaign. When the note says DIFFERENT CAMPAIGNS (one median is 2 times another or more), give each campaign its own median: a brand account and creator accounts do not have one typical post. Some posts of the pool can be only days old, so their views still grow.

Quote the median first. The ER and the average can change by half when one large post turns out to be boosted.

Footnote: "Boosted posts left out: N (`boosted_left_out`), and the check found K of them (`of_these_found_by_the_check`; mode, date). Flagged posts left out: M (`flagged_left_out`). Posts with a jump left out: J (`jump_posts_left_out`)." M can be lower than the number of rows in list 1 of `flags`: a flagged post with a pre-boost read already counts as boosted.

**Read the `note` column.** With fewer than 10 posts with views, it says TOO THIN: do not call that median a typical post. (Ten is our working line, not a tested one. In one test pull a pool of 1 post gave a "median" of several million views.)

If the pool of a client has 0 posts, there is no typical organic post. All posts were boosted only if `flagged_left_out` and `jump_posts_left_out` are 0. If not, say how many are flagged or have a jump. Say that first, and ask for a campaign with posts that were not boosted. You can add `median_views_before_boost` of each platform row, with its post count (`posts_before_boost`) and the age of those reads (`median_day_of_that_read`). Call it "typical views before the boost, at day N". It is not a benchmark for a finished post, because the reads are early. Do not use the median of the rollup: it mixes platforms and clients.

## Step 7. Best estimate of an organic total

For a boosted post, the standard read (step 3) stops at the last read before the boost. The post also gets organic views after that date, so the standard read is too low for that post. In the tests on new Instagram posts it held about half of the true organic views (52% to 55%). `--output organic_estimate` gives a second number beside it: the creator's own organic count (Instagram opt-in) where there is one, or the last clean read × the normal organic growth of a post with that age.

Use it when a reader asks "how much of this total was organic". `quote_views` from `summary` stays the main number, and `quote_estimate` goes beside it. Both cover the same posts: the flagged posts, the posts with a jump and the posts that were not checked are in neither. One exception: if all posts were boosted, lead with the estimate, call it estimated, and put `quote_views` beside it as "views before the boost". That number is then only the start of the organic views. If you give a percentage, use `estimate_share_pct`. It divides by the views of all checked posts, with the ad plays that BIRA misses, so it compares with `organic_share_pct`. The output gives each client its own rows. Rules:

- **Only for a total, never for one post, a ranking or a benchmark.** For one post the typical error was 18%, and only 61% of the posts were within 25% (182 new posts), so it failed our test. With fewer than 10 posts to estimate for a client and platform, those posts keep the standard read, and the `note` column says so. Posts with a creator count still use it.
- **Print both numbers and call the second one estimated:** "Organic views, standard read: X (low for the boosted posts; posts with no paid record count in full and can include paid views). [If all posts were boosted, write only "low: views before the boost".] Best estimate of the organic total: Y (estimated)." X is `quote_views` and Y is `quote_estimate` of the TOTAL row. `standard_views` and `organic_estimate` cover all posts, so they are for the QA tab only.
- **Two platforms.** If the TikTok estimate stays in the QA tab (see below), do not use the ALL row. Add the Instagram `quote_estimate` and the TikTok `quote_views`, and say so.
- **Read the `note` column of each platform's TOTAL row and put what it says beside the figure.** It says when a total is rough, unverified or not ready to quote. If it says "No estimate here", there is no second number: use only `summary`. If it says STOP, the SQL text changed when it was copied, and the numbers are wrong: run the script again and copy it again.
- **"The difference comes only from the creator count"** means that no post was grown from an early read. Then do not write "estimated". Write "with the creators' own counts". If a creator count stopped before the last read, the SQL grows it with the normal curve: `creator_counts_grown` gives the number of such posts. Then write "creators' own counts, K of them grown with the normal curve".
- **Most of a total is usually posts with no paid record.** "Not proven organic" in the note gives the posts and views with no paid record and no creator count that covers the views. Put the `coverage` WARNING beside the total.
- **A pre-boost read with hidden likes and 10,000 views or more (list 2) is not grown.** The flags could not test it.
- **"No view count to use" can differ from `summary`.** Some posts have no read before the boost but do have a creator count. The estimate uses that count.
- **The error is on the estimated part only** (methods 4 and 5; `estimated_posts` and `estimated_views`), and it depends on how we know the boost (Instagram, groups of 10 posts):
  - *Boost with an ad record:* 84% of the groups were within 25% of the truth (typical error 11%). Groups of 25: 96% (7%).
  - *Boost known only from the paid date in BIRA:* 61% (typical error 18%). Groups of 25: 57% (20%), so more posts do not help. Some paid dates are later than the real start, so the last read "before the boost" already holds paid views. The note says ROUGH when more than 1 in 10 of the estimated posts have no ad record (`estimated_no_ad_record`).
  - *Boost known only from a measured gap* (no ad record and no paid date): not tested. These posts start from the day-one read, and they also count in `estimated_no_ad_record`.
- **Look at `estimated_from_day_0_or_1`.** If most posts start from a read on day 0 or 1, call the total rough. In the test of boosts with an ad record, 7 of 10 such groups of 10 posts were within 25%. With a start read on day 2 or later it was 99 of 100. That holds only for boosts with an ad record: if only the paid date is known, a start read on day 2 or later does not help (58%).
- **TikTok is UNVERIFIED.** The method is the same, but TikTok opt-in counts include ad views, so there is no organic truth to test it against. If most of the TikTok posts start from a day 0 or 1 read, the estimate can be several times the standard read: keep it in the QA tab, and quote the standard read. If half or fewer do, you can give it, called "estimated, not verified".
- Do not calculate an engagement rate on the estimate. Engagements are not estimated.

What the tests can and cannot say. Truth = the creator's own count, rules written before the numbers. First test: 85 Instagram posts with an ad record, published from 2026-09-25; 55 of them are from one campaign (detector repo, `results/organic_estimate_check_2026-12-22.json`). Second test, with this SQL: 182 new posts, 103 of them known only from the BIRA date (`results/organic_estimate_as_given_2026-12-23.json`). We also looked at 18 real campaigns (5 new, 13 older) with 10 or more test posts. This was after the numbers, so it is not a test: the estimate was within 25% of the truth in 15, and the standard read in 7. The three misses were 33%, 39% and 54% too low.

## QA rows (these rows replace row 9 of vn-bira-standard-data-pull section 13)

9. Check mode, as-of date, and the ad data cut-off (Mode E) or the table run date (Mode T). The copy check of each output that gave a number.
10. The `check_summary` output: posts and views before and after, by `paid_check`, and the `coverage` output with each WARNING or NOTE.
11. The read-group counts still add up to the population. The check moves posts. It never adds or removes a post.
12. If a prior pack exists: its numbers, reproduced with the settings of step 2, item 1. With `--check off`, the rollup equals 12.1 on every column.
13. The preflight status, with the newest read date and the `--at` time if you used one. Posts with an old last read: `posts_with_old_read`, with the dates. Posts left out of the pull: `stories_in_window` (and how many of their views are modelled: `stories_estimated_views`), `other_platform_posts_in_window` (only with `--platforms`) and `posts_outside_window`.
14. In a report with a past as-of date: the two `later_socapi_gap` counts.
15. If you give an organic estimate: the number of boosted posts in it, how many have no ad record, how many start from a day 0 or 1 read, and the platform split.
16. If you give the post list: its row count and views equal the rollup.
17. The `flags` output, all five lists: each post, the reason, its read basis and its day-one views. Each flagged post is NEEDS-ANALYST until the paid team answers.
18. The platform rows of `summary` add up to the client row. `organic_views_standard` of each client row equals the rollup of that client (one rollup for each client).

## Reference result

Reproduction case of vn-bira-standard-data-pull section 13, without the partner list (`--urls-file` not used), as of 2026-09-22. Run on 2026-12-23, Mode E. The numbers were the same on 2026-12-22, and before and after the BIRA load of 15:06 Eastern on 2026-12-23. Separate rebuilds gave the same numbers.

| | Check off (equals 12.1 on every column) | Check on |
|---|---|---|
| Posts (with views) | 131 (122) | 131 (122) |
| No identified paid evidence | 88 posts, 1,424,471 views | 86 posts, 1,156,935 views |
| Day-one proxy (may include paid) | 4 posts, 3,956 views | 6 posts, 15,730 views |
| Observed pre-boost | 34 posts, 286,933 views | 34 posts, 286,933 views |
| Early measurement gap | 5 posts, no views | 5 posts, no views |
| Total views | 1,715,360 | 1,459,598 (-14.9%) |
| ER (er_eng ÷ er_views) | 1.53% | 1.69% |

- **Moved: 2 Instagram posts**, both MEASURED_SOCAPI_GAP. Their 267,536 latest views became 11,774 day-one views. Both gaps come from a SocAPI read after the as-of date that passed the half-of-plays rule. Two more posts have a SocAPI gap today, but on the as-of date they had only 11% and 2% of those plays. The boost came later, so they did not move.
- **Flagged: 2 TikTok posts**, each for all three signs: high reach (more than 40 times the followers), low engagement (ER 0.04% or less, against a median of 1.76% on the other posts of the same account) and a late jump (more than 800 times week one). They hold 676,600 views in the standard total and 27 day-one views.
- **Summary:** total views 12,488,471 (includes paid), organic views 1,459,598 (standard). Number to quote: 782,998, without the 2 flagged posts (Instagram 483,143, TikTok 299,855), ER 3.12% on 117 posts. 369,092 of the 782,998 views (47%) come from posts with no paid record and no creator count that covers them. Posts with a jump or hidden likes: 0. Large: 5 posts with 312,443 views (3 TikTok posts with no paid record; 2 boosted Instagram posts with only a BIRA paid date). 135,492 of the 782,998 views are proven by the creator count, and 278,414 are from boosted posts with no such proof. Organic share: 5.5% of the 14,138,019 total views of all checked posts (10.3% with the 2 flagged posts); this total has 1,649,548 Meta plays that BIRA does not hold. One sign: 1 Instagram post (list 4). Like rate above 25%: 0 posts. No Instagram post gets a jump flag: seven boosted posts jump only after the read in use (six late jumps and two sudden jumps; one post has both).
- **Coverage: WARNING on both platforms.** BIRA logs a paid date on 43 posts and no post links to an ad record. So the note says CAUTION, and other boosts can be hidden.
- **Benchmark:** 84 posts (80 with views). Typical post (median): Instagram 3,023 views (27 posts with views, of 31), TikTok 751 views (53 posts). ER of the pool 3.03%, Instagram 1.13%, TikTok 4.26%.
- **Organic estimate:** Instagram 666,848 beside the standard 483,143 (19 posts estimated; none has an ad record and 10 start from a day 0 or 1 read, so the note says ROUGH). TikTok has fewer than 10 posts to estimate, so its note says "No estimate here", and the number from `summary` stays: 299,855.

This case has no BIRA pre-boost read after the first ad spend day and no paid date after the as-of date. The first rule was tested on a pull of 801 posts, and the second on a pull of 258 posts with a report date in the past (both on 2026-12-22, each rebuilt from the base tables; detector repo, `results/skill_acceptance_2026-12-23.json`). Mode T ran only with a stand-in table, because the real table is not live.

## Limits: the caveat that can change a decision

- **Mode E has no model.** A boost with no tag, no linked ad and no measured signal stays in step 4. On TikTok, Mode E finds only tags, ad links and the BIRA paid date. "No paid record found" is not "organic". The flags of step 4 miss many boosts, and a small boost stays hidden. That is why lists 2 and 3 exist.
- **"No gap" is weak on Instagram.** Only a creator count that covers the views can rule a boost out, and 69% of the Instagram posts with no paid evidence do not have one (step 5). A gap can also open later: a boost after the last read stays hidden until the next read.
- **Hidden likes make an ER too low.** 12.1 has no rule for them, so an ER from the rollup includes the false "3 likes". For the ER of a campaign use `summary`. For the ER of a typical post use `benchmark`. The two differ, because `summary` includes the early reads of boosted posts.
- **Old Instagram posts are not read any more.** BIRA stopped on 2026-11-16 and 11-17 for most of them: of 7,944 Instagram posts published March to July 2026, 7,150 (90%) have their last read on those two days (read on 2026-12-23). Since then many Instagram reads end about 60 days after publishing: of the posts published September 16 to 30, half (430 of 858) stop at day 61 to 63. TikTok reads go on. The views of such a post are too low today, and a later boost cannot be seen. The preflight counts them (`posts_with_old_read`).
- **The BIRA total can miss ad plays on Instagram.** On some boosted posts the BIRA count holds only the plays in the Instagram app, and Meta counts many more. The difference is ad plays, mostly on Facebook. All clients, 6,050 Instagram posts published 2026-09-25 to 2026-12-18: 374 posts miss at least 1.40 billion plays, beside 6.42 billion BIRA views (read on 2026-12-23; detector repo, `results/missing_ad_plays_2026-12-23.json`). In one pull, 6 posts had 39,959 views in BIRA and 307,398 plays at Meta. The organic share went from 99.7% to 86.6% with the missing plays. `missing_ad_plays` counts them, but only where BIRA has a Meta play count and the gap is more than 25%, so it is a minimum. In a report with a past as-of date it is even lower, and it goes down with time: the Meta table keeps only its newest read, and a read after the as-of date does not count here.
- **Paid records arrive late.** Tags and ad data can come days or weeks after the boost. Run the check again before a final report.
- **TikTok model flags (Mode T) are less certain.** On new posts (clean test, day 30, labels of 2026-12-19), 71% of TikTok paid calls were right (Instagram 96%). Watch time suggests that most of the wrong-looking calls are boosts with no record: 36 of the 40 that have a watch time watch like paid posts. That is evidence, not proof (UNVERIFIED until the paid team's blind check). A wrong flag gives a post the day-one read: a low number, not a promise nobody can keep.
- **An ad account that we do not receive leaves no trace.** `coverage` shows it by campaign and platform. The same client can be covered in one region and not in another.
- **A frozen report (as-of date in the past).** Ad spend, opt-in reads, paid dates, day-one reads and pre-boost reads stop at the as-of date. Two things do not: the follower count, and the SocAPI table, which keeps only its newest read. A newer read counts only if the post already had half of those Instagram plays on the as-of date. We tested this on 764 boosted posts with a report date in each week. It kept 87% of the cases where the boost came before the report date, and dropped 78% of the cases where it came after (detector repo, `results/socapi_checks_2026-12-22.json`). `check_summary` shows how much depends on this: `later_socapi_gap_used_posts` and `later_socapi_gap_ignored_posts`, each with a views column. For the used ones, read the rows with `moved` = true: only those changed the total. Name both in the QA tab. Also, an ad record for an old date can arrive after the as-of date, and no query can see that.
- **A gap on a new Instagram post can close.** Of 287 opt-in gaps seen on 2026-11-30 (Instagram posts published from 2026-09-25, all clients), 12 were gone on 2026-12-22, and 59 new ones came (same file). Run the check again before the final report.
- **Some "Early measurement gap" posts have a read on the next day.** 12.1 takes the first row of day 0 or 1, also when its views are empty. The check keeps this rule, so both skills agree.
- **The lists test the read in use, not the paid date.** If BIRA's pre-boost read is an old creator count, the number is low and safe, but the logged paid date can be weeks late, and no list shows it. In one pull, the public count of a TikTok post was already more than 100 times the views in use, a month before the logged paid date.
- **BIRA pre-boost reads use the creator's own count** where BIRA has one, also when the public count is higher. The reads that the check adds use the higher of the two (max rule). In a pull of all clients (353 BIRA pre-boost reads, published 2026-09-01 to 2026-11-10, read on 2026-12-22), the public count was higher on 47 posts, by 54.4 million views. One TikTok post holds 99% of that.
- **Some BIRA paid dates are wrong.** On 2026-12-22, 3 posts had a paid date in the year 0026. BIRA gives them the latest read. The check sees the paid date, finds no read before it, and gives them the day-one read. With the check the result is low, not high.

## Files

| File | Use |
|---|---|
| `references/spine_with_check.sql` | 12.1 spine and rollup with the check. Mode E between the `[mode E start]` and `[mode E end]` lines. |
| `references/mode_t_chk.sql` | Mode T replacement for the Mode E lines. Placeholder `{{CHECK_TABLE}}`. |
| `references/organic_curve.csv` | Normal organic growth of a post by age (Instagram, TikTok). `organic_estimate` uses it. |
| `scripts/fill_sql.py` | Fills the placeholders, picks the mode and the output, reads an older copy with `--at`, cleans the partner URL list, and turns the check off for the reproduction test. |

The files in `results/` that this page names are in the detector repo. You do not need them to run the skill. The logic comes from the detector repo (jcuthbertson-hue/boosted_or_organic_detector): `sql/05_boost_flags.sql` (evidence tiers), `sql/09_paid_classification_table.sql` (table), `docs/USER_GUIDE.md` (actions), `docs/MODEL_CARD.md` (accuracy).
