#!/usr/bin/env python3
"""Fill references/spine_with_check.sql for one pull and print one Snowflake statement.

The Snowflake MCP runs one statement with no SET variables, so the placeholders are replaced as text here.
Examples:
  python3 scripts/fill_sql.py --keys 111,222 --tz America/New_York --start 2026-10-01 --end 2026-11-30 \
      --as-of 2026-12-21 --output check_summary
  python3 scripts/fill_sql.py ... --mode T --table MY_DB.MY_SCHEMA.PAID_CLASSIFICATION__POST --output benchmark
Outputs:
  summary        the table for the answer: per client, campaign and platform, total views (includes paid) beside organic
                 views. The columns that start with quote_ belong together: the number to give, its posts, its ER, and the part that
                 nothing can prove. Posts that are flagged, have a jump or were not checked are left out of them and counted beside them
  rollup         block C rollup by read_group (the default; same shape as vn-bira-standard-data-pull 12.1)
  posts          block B: one row per post, with paid_check, paid_check_start, paid_check_action, latest_views.
                 Pages of 400 posts: --page 1, 2, ... until row_no reaches rows_total
  check_summary  what the check moved: client x platform x paid_check x basis before and after, posts, views before and
                 after, and the flagged posts
  coverage       per campaign and platform: does any post link to an ad record? If not, a boost can be invisible here
  flags          list 1, flagged posts: the read used as organic (latest or pre-boost) is 5x followers or more (TikTok),
                 has almost no engagement (ER under 0.1% on Instagram, 0.3% on TikTok), is 10x the views of week one or more,
                 or jumped to 10x its highest earlier read from one daily read to the next (Instagram); the last three on 10,000 views or more.
                 list 2, look first: no flag, 10,000 views or more, and a late jump (5x week one or more), a sudden jump
                 (TikTok, 5x its highest earlier read) or hidden likes.
                 list 3, large: no flag, no creator count that covers the views, and 10% or more of quote_views of the client on the
                 platform; with no paid record, or boosted with only a BIRA paid date.
                 list 4, one sign: the check calls the post boosted only because of Meta's play count, and this moves 10% or more of
                 quote_views.
                 list 5, like rate: more than 1 like for each 4 views, which makes the ER too high.
                 Lists 2 to 5 are not proof: look at the post, and ask the paid team
  reads          the daily views of each post on the lists, with the paid dates: look for the day of a jump. Flat days (a change
                 of 2% or less) are left out
  benchmark      the organic benchmark pool, per client and platform (with two or more campaigns, also per campaign): Instagram and TikTok posts with no paid evidence, no flag and no jump
                 (Mode T: KEEP only), with the count of the posts that were left out
  preflight      run this first: one row that says OK, WARNING or STOP (BIRA mart empty or part-loaded, no post in the
                 window, missing or old reads). An empty mart gives "0 posts" on every other output, with no error.
  organic_estimate  one total per client, platform and method: the standard read beside the best organic estimate (Instagram
                 opt-in count, or the pre-boost or day-one read x normal organic growth). For totals only, never one post:
                 under 10 posts to estimate for a client and platform: it keeps the standard read.
  pack           summary, check_summary, coverage, flags and benchmark in one statement: one row per result row, as JSON.
                 For a small pull (up to about 10 campaigns): one text to copy in place of five
--platforms Instagram,Tiktok keeps only these platforms, so the ALL rows have no YouTube or Facebook.
Each run also prints a copy check (on stderr): a small query that says if the SQL text changed when it was copied.
--check off gives the 12.1 result, for --output rollup or posts (use it for the reproduction test).
--at "2026-12-22 14:05:00 -0500" reads the BIRA tables as they were at that time (Snowflake keeps 1 day).
Use it only when preflight says STOP because of a bad refresh, and write the time in the QA tab.
"""
import argparse, csv, datetime, hashlib, pathlib, re, sys

HERE = pathlib.Path(__file__).resolve().parent.parent / "references"
ROLLUP_HEAD = "SELECT read_group, COUNT(*) AS posts"
BIRA = "DM_BUSINESS_INTELLIGENCE.BI_REPORTING_APP."
PAGE = 400  # posts per page of --output posts
MIN_POSTS = 10  # fewest boosted posts per platform that get an estimate (tested on groups of 10)
MART = BIRA + "BIRA_MART_ORGANIC__CAMPAIGN_POST_PERFORMANCE"
SERIES = BIRA + "BIRA_FACT_ORGANIC__CAMPAIGN_POST_OBSERVATION_TIMESERIES"
PREFLIGHT = f"""WITH m AS (
  SELECT COUNT(*) AS mart_rows, COUNT(DISTINCT DIM_POST_ID) AS mart_posts, MAX(POST_OBSERVATION_DATE_LATEST) AS last_read,
    COUNT(DISTINCT IFF(CAMPAIGN_KEY IN ({{{{CAMPAIGN_KEYS}}}}), DIM_POST_ID, NULL)) AS campaign_posts_in_mart,
    COUNT(DISTINCT IFF(CAMPAIGN_KEY IN ({{{{CAMPAIGN_KEYS}}}}), CAMPAIGN_KEY, NULL)) AS keys_found,
    COUNT(DISTINCT IFF(CAMPAIGN_KEY IN ({{{{CAMPAIGN_KEYS}}}}), CAMPAIGN_ORGANIZATION, NULL)) AS client_count,
    LISTAGG(DISTINCT IFF(CAMPAIGN_KEY IN ({{{{CAMPAIGN_KEYS}}}}), CAMPAIGN_ORGANIZATION, NULL), ', ') WITHIN GROUP (ORDER BY IFF(CAMPAIGN_KEY IN ({{{{CAMPAIGN_KEYS}}}}), CAMPAIGN_ORGANIZATION, NULL)) AS clients,
    COUNT(DISTINCT IFF(CAMPAIGN_KEY IN ({{{{CAMPAIGN_KEYS}}}}) AND POST_URL IN ({{{{PAID_MATCH_URLS}}}}), POST_URL, NULL)) AS partner_urls_matched
  FROM {MART}
),
d AS (SELECT COUNT(DISTINCT DIM_POST_ID) AS known_posts FROM {BIRA}BIRA_DIM_ORGANIC__CAMPAIGN_POST),
b AS (SELECT COUNT(DISTINCT DIM_POST_ID) AS campaign_posts_known FROM {BIRA}BIRA_BRIDGE_ORGANIC__CAMPAIGN_POST WHERE CAMPAIGN_KEY IN ({{{{CAMPAIGN_KEYS}}}})),
pull AS (
  SELECT DIM_POST_ID, MAX(POST_PLATFORM) AS pl, MIN(CONVERT_TIMEZONE('{{{{TZ}}}}', POST_PUBLISHED_AT)::DATE) AS d, COUNT(DISTINCT CAMPAIGN_KEY) AS own_keys FROM {MART} m
  WHERE CAMPAIGN_KEY IN ({{{{CAMPAIGN_KEYS}}}}) AND m.POST_TYPE <> 'STORY'
    AND CONVERT_TIMEZONE('{{{{TZ}}}}', POST_PUBLISHED_AT)::DATE BETWEEN '{{{{WIN_START}}}}' AND '{{{{WIN_END}}}}'
  GROUP BY 1
),
x AS (  -- why the mart has more posts of these campaigns than the pull
  SELECT COUNT_IF(in_window AND is_story) AS stories_in_window, COUNT_IF(in_window AND is_story AND v > 0) AS stories_with_views, SUM(IFF(in_window AND is_story, v, 0)) AS stories_views, COUNT_IF(in_window AND is_story AND est AND v > 0) AS stories_estimated, SUM(IFF(in_window AND is_story AND est, v, 0)) AS stories_estimated_views, COUNT_IF(in_window AND NOT is_story) AS other_platform_posts_in_window, SUM(IFF(in_window AND NOT is_story, v, 0)) AS other_platform_views,
    COUNT_IF(NOT in_window) AS posts_outside_window
  FROM (SELECT DIM_POST_ID, MAX(POST_TYPE) = 'STORY' AS is_story, COALESCE(MAX(CONVERT_TIMEZONE('{{{{TZ}}}}', POST_PUBLISHED_AT)::DATE) BETWEEN '{{{{WIN_START}}}}' AND '{{{{WIN_END}}}}', FALSE) AS in_window, MAX(VIEWS_LATEST) AS v, COALESCE(MAX(VIEWS_LATEST_SOURCE) = 'estimated', FALSE) AS est
        FROM {MART} m WHERE CAMPAIGN_KEY IN ({{{{CAMPAIGN_KEYS}}}}) AND DIM_POST_ID NOT IN (SELECT DIM_POST_ID FROM pull) GROUP BY 1)
),
sh AS (  -- posts of the pull that also belong to another campaign: a report of that campaign counts them too
  SELECT COUNT(DISTINCT p.DIM_POST_ID) AS posts, LISTAGG(DISTINCT m.CAMPAIGN_NAME, '; ') WITHIN GROUP (ORDER BY m.CAMPAIGN_NAME) AS names
  FROM pull p JOIN {MART} m ON m.DIM_POST_ID = p.DIM_POST_ID WHERE m.CAMPAIGN_KEY NOT IN ({{{{CAMPAIGN_KEYS}}}})
),
lr AS (  -- the last read of each post. Old = more than 7 days before the as-of date
  SELECT p.pl, p.d, p.own_keys, s.od, COALESCE(s.od < DATEADD(day, -7, LEAST('{{{{AS_OF}}}}'::DATE, CURRENT_DATE)), FALSE) AS is_old
  FROM pull p LEFT JOIN (SELECT DIM_POST_ID, MAX(OBSERVATION_DATE) AS od FROM {SERIES} WHERE OBSERVATION_DATE <= '{{{{AS_OF}}}}' GROUP BY 1) s ON s.DIM_POST_ID = p.DIM_POST_ID
),
r AS (SELECT COUNT(*) AS posts_in_pull, COUNT(od) AS posts_with_reads, MIN(d) AS first_post, MAX(d) AS last_post, COUNT_IF(is_old) AS posts_with_old_read, MIN(od) AS oldest_last_read, COUNT_IF(own_keys > 1) AS posts_in_two_of_these FROM lr),
o AS (  -- one text for each platform, because Instagram and TikTok reads stop on other dates
  SELECT LISTAGG(txt, '; ') WITHIN GROUP (ORDER BY pl) AS old_reads FROM (
    SELECT pl, REPLACE(pl, 'Tiktok', 'TikTok') || ' ' || COUNT_IF(is_old) || ' of ' || COUNT(*) || ' posts (' || MIN(IFF(is_old, od, NULL)) || IFF(MIN(IFF(is_old, od, NULL)) = MAX(IFF(is_old, od, NULL)), '', ' to ' || MAX(IFF(is_old, od, NULL)) || IFF(COUNT_IF(is_old) >= 5, ', typical date ' || DATEADD('day', PERCENTILE_DISC(0.5) WITHIN GROUP (ORDER BY IFF(is_old, DATEDIFF('day', '2020-01-01', od), NULL)), '2020-01-01'::DATE), '')) || ')' AS txt
    FROM lr GROUP BY pl HAVING COUNT_IF(is_old) > 0)
),
w AS (
  SELECT ARRAY_TO_STRING(ARRAY_CONSTRUCT_COMPACT(
    IFF(m.keys_found < {{{{KEY_COUNT}}}}, ({{{{KEY_COUNT}}}} - m.keys_found) || ' campaign key(s) have no posts in BIRA.', NULL),
    IFF(m.client_count > 1, 'the keys belong to ' || m.client_count || ' clients: do not blend them in one figure.', NULL),
    IFF(r.posts_in_two_of_these > 0, r.posts_in_two_of_these || ' post(s) are in two or more of these campaigns. The campaign rows count each one once, under the higher campaign key. The total is right. For the number of one campaign, run its key alone.', NULL),
    IFF(m.campaign_posts_in_mart < b.campaign_posts_known, (b.campaign_posts_known - m.campaign_posts_in_mart) || ' known post(s) of these campaigns are not in the mart (all dates, with Stories).', NULL),
    IFF(r.first_post > DATEADD(day, 14, '{{{{WIN_START}}}}'::DATE), 'the first post is from ' || r.first_post || ', well after the start date: give the real dates.', NULL),
    IFF(r.posts_with_reads < r.posts_in_pull, (r.posts_in_pull - r.posts_with_reads) || ' post(s) have no daily reads up to the as-of date.', NULL),
    IFF(r.posts_with_old_read > 0, 'Old last reads: ' || o.old_reads || '. Views and boosts after them are not in the numbers. Give these dates beside the number.', NULL),
    IFF(m.partner_urls_matched < {{{{URL_COUNT}}}}, ({{{{URL_COUNT}}}} - m.partner_urls_matched) || ' partner URL(s) match no post: compare the URL text.', NULL),
    IFF(m.last_read < DATEADD(day, -2, LEAST('{{{{AS_OF}}}}'::DATE, CURRENT_DATE)), 'the newest read is more than 2 days old.', NULL)), ' ') AS warnings
  FROM m CROSS JOIN d CROSS JOIN b CROSS JOIN r CROSS JOIN o
)
SELECT CASE WHEN m.mart_rows = 0 THEN 'STOP: the BIRA mart is empty (bad refresh). Every pull gives 0 posts.'
            WHEN m.mart_posts < 0.95 * d.known_posts THEN 'STOP: the BIRA mart is part-loaded (under 95% of known posts; about 97% is normal).'
            WHEN r.posts_in_pull = 0 THEN 'STOP: no post for these campaign keys and dates. Check the keys, the window and the timezone.'
            WHEN r.posts_with_reads < 0.5 * r.posts_in_pull THEN 'STOP: more than half of the posts have no daily reads up to the as-of date.'
            WHEN w.warnings <> '' THEN 'WARNING: ' || w.warnings
            ELSE 'OK' END AS status,
  r.posts_in_pull, r.first_post, r.last_post, r.posts_with_reads, r.posts_with_old_read, r.oldest_last_read, x.stories_in_window, x.stories_with_views, x.stories_views, x.stories_estimated, x.stories_estimated_views, x.other_platform_posts_in_window, x.other_platform_views, x.posts_outside_window, m.campaign_posts_in_mart, b.campaign_posts_known, m.keys_found, {{{{KEY_COUNT}}}} AS keys_asked, m.clients, r.posts_in_two_of_these, sh.posts AS posts_also_in_other_campaigns, NULLIF(sh.names, '') AS other_campaigns,
  m.partner_urls_matched, {{{{URL_COUNT}}}} AS partner_urls_given, IFF({{{{URL_COUNT}}}} = 0, 'No partner list given. Ask the paid partner for possible paid posts, or say that there is none', NULL) AS partner_list, m.mart_posts, d.known_posts, m.last_read
FROM m CROSS JOIN d CROSS JOIN b CROSS JOIN r CROSS JOIN x CROSS JOIN sh CROSS JOIN w"""


def n(col):  # a column as text with commas, inside a quoted SQL string
    return f"' || TRIM(TO_CHAR(COALESCE({col}, 0), '999,999,999,999')) || '"


def p(col):  # "1 post", "2 posts"
    return f"' || {col} || IFF({col} = 1, ' post', ' posts') || '"


# The five lists: used by --output flags and --output reads
LISTS = (", fl AS (\n"
         "  SELECT b.CAMPAIGN_ORGANIZATION AS client, c.*, c.sel_views / NULLIF(SUM(IFF(c.in_quote, c.sel_views, 0)) OVER (PARTITION BY b.CAMPAIGN_ORGANIZATION, c.POST_PLATFORM), 0) AS share,\n"
         "    COALESCE((c.unproven OR c.unsure_start) AND NOT c.look_first AND c.sel_views >= 10000 AND share >= 0.1, FALSE) AS large,\n"
         "    COALESCE(c.one_sign AND c.latest_views - COALESCE(c.sel_views, 0) >= 10000 AND (c.latest_views - COALESCE(c.sel_views, 0)) / NULLIF(SUM(IFF(c.in_quote, c.sel_views, 0)) OVER (PARTITION BY b.CAMPAIGN_ORGANIZATION, c.POST_PLATFORM), 0) >= 0.1, FALSE) AS big_move,\n"
         "    COALESCE(c.in_quote AND NOT c.likes_hidden AND c.sel_views >= 1000 AND c.sel_likes > 0.25 * c.sel_views, FALSE) AS high_likes,\n"
         "    CASE WHEN c.flagged THEN '1 Flagged' WHEN c.look_first THEN '2 Look first' WHEN large THEN '3 Large' WHEN big_move THEN '4 One sign' WHEN high_likes THEN '5 Like rate' END AS list\n"
         "  FROM calc c JOIN base b ON b.DIM_POST_ID = c.DIM_POST_ID\n"
         ")")
# Only for --output summary alone: the last FROM reads g and s two times. Then Snowflake needs 41 to 48 seconds to compile it, not 57. The pack and the estimate get slower with this, so they do not have it.
READ_TWICE = " JOIN (SELECT COUNT(*) AS n FROM g) z1 ON z1.n > 0 JOIN (SELECT COUNT(*) AS n FROM s) z2 ON z2.n > 0"
OUTPUTS = {
    # Can the ad evidence see a boost here? An ad account that we do not receive leaves no trace, and "no paid evidence" then says little.
    "coverage": ("SELECT CAMPAIGN_KEY, POST_PLATFORM, COUNT(*) AS posts, "
                 "COUNT_IF(bira_logged) AS posts_bira_logs_as_boosted, "
                 "COUNT_IF(paid_check IN ('CONFIRMED_PAID_TAG', 'CONFIRMED_AD_LINK')) AS posts_with_ad_record, "
                 "COUNT_IF(paid_check IN ('MEASURED_OPTIN_GAP', 'MEASURED_SOCAPI_GAP')) AS posts_with_measured_gap, "
                 "COUNT_IF(flagged) AS flagged_posts, SUM(IFF(flagged, sel_views, 0)) AS flagged_views,\n"
                 "  CASE WHEN POST_PLATFORM NOT IN ('Instagram', 'Tiktok') THEN 'Not checked for paid'\n"
                 "       WHEN posts_with_ad_record > 0 THEN 'Ad records found'\n"
                 "       WHEN posts_bira_logs_as_boosted + posts_with_measured_gap + flagged_posts > 0 THEN 'WARNING: signs of boosts (BIRA paid date, measured gap or flagged post), but no ad record links to a post. We probably do not receive this ad account, or its ads use other videos'\n"
                 "       ELSE 'NOTE: no ad record. Nothing was boosted, or we do not receive this ad account' END AS note\n"
                 "FROM calc GROUP BY 1, 2 ORDER BY 1, 2"),
    # The MCP cuts a big result (near 650 posts; the only sign is its execution_status text). So: pages, and the full count on every row.
    "posts": ("SELECT ROW_NUMBER() OVER (ORDER BY pub_date, POST_URL) AS row_no, COUNT(*) OVER () AS rows_total, calc.*\n"
              "FROM calc QUALIFY row_no BETWEEN {{ROW_FROM}} AND {{ROW_TO}} ORDER BY row_no"),
    "check_summary": ("SELECT client, POST_PLATFORM, paid_check, bira_basis AS basis_before_check, read_basis AS basis_after_check, "
                      "bira_basis <> read_basis AS moved, COUNT(*) AS posts, SUM(latest_views) AS latest_views, "
                      "SUM(bira_views) AS views_before_check, SUM(sel_views) AS views_after_check, "
                      "COUNT_IF(flagged) AS flagged_posts, SUM(IFF(flagged, sel_views, 0)) AS flagged_views, "
                      "SUM(IFF(flagged, dayone_views, 0)) AS flagged_dayone_views, "
                      "COUNT_IF(flagged AND dayone_views IS NULL) AS flagged_posts_no_dayone, "
                      # SocAPI keeps only its newest read. In a report with a past as-of date, show how much depends on a later read.
                      "COUNT_IF(paid_check = 'MEASURED_SOCAPI_GAP' AND paid_check_late_socapi = 'USED') AS later_socapi_gap_used_posts, "
                      "SUM(IFF(paid_check = 'MEASURED_SOCAPI_GAP' AND paid_check_late_socapi = 'USED', latest_views, 0)) AS later_socapi_gap_used_views, "
                      "COUNT_IF(paid_check = 'NO_PAID_EVIDENCE' AND paid_check_late_socapi = 'IGNORED') AS later_socapi_gap_ignored_posts, "
                      "SUM(IFF(paid_check = 'NO_PAID_EVIDENCE' AND paid_check_late_socapi = 'IGNORED', latest_views, 0)) AS later_socapi_gap_ignored_views\n"
                      "FROM (SELECT b.CAMPAIGN_ORGANIZATION AS client, c.* FROM calc c JOIN base b ON b.DIM_POST_ID = c.DIM_POST_ID)\n"
                      "GROUP BY 1, 2, 3, 4, 5, 6 ORDER BY moved DESC, 1, 2, 3, 4, 5"),
    # Five lists for the analyst: flagged posts, posts to look at first, large posts that nothing can prove, posts that one sign alone moved, and posts with a very high like rate.
    # Paid views get few engagements, so each post's ER stands beside the median ER of the same account's other posts.
    "flags": (LISTS + ",\n"
              "acct AS (\n"
              "  SELECT f.DIM_POST_ID AS acct_post, COUNT(*) AS account_other_posts, MEDIAN(100 * o.sel_eng / NULLIF(o.sel_views, 0)) AS account_er\n"
              "  FROM fl f JOIN calc o ON o.POST_PLATFORM = f.POST_PLATFORM AND o.CHANNEL_HANDLE = f.CHANNEL_HANDLE AND o.DIM_POST_ID <> f.DIM_POST_ID\n"
              "  WHERE f.list IS NOT NULL AND o.read_group = 'No identified paid evidence' AND NOT o.flagged AND NOT o.look_jump AND NOT o.likes_hidden AND o.sel_views > 0 AND o.sel_eng IS NOT NULL\n"
              "  GROUP BY 1\n"
              ")\n"
              "SELECT list, client, CAMPAIGN_KEY, POST_PLATFORM, POST_URL, CHANNEL_HANDLE, pub_date,\n"
              "  ARRAY_TO_STRING(ARRAY_CONSTRUCT_COMPACT(IFF(reach_flag, 'high reach', NULL), IFF(er_flag, 'low engagement', NULL), IFF(jump_flag OR (look_first AND late_growth >= 5), 'late jump', NULL),\n"
              "    IFF(sudden_flag OR (look_first AND POST_PLATFORM = 'Tiktok' AND largest_jump >= 5), 'sudden jump', NULL),\n"
              "    IFF((look_first OR flagged) AND likes_hidden, 'likes hidden', NULL), IFF(list LIKE '3%', '10% or more of the quote_views of the platform' || IFF(unsure_start, ', boosted, and only the BIRA paid date gives the start', '') || IFF(largest_jump >= 5, ', with a jump of ' || ROUND(largest_jump, 1) || ' times on ' || largest_jump_date, ''), NULL),\n"
              "    IFF(list LIKE '4%', 'only the Meta play count shows a boost', NULL), IFF(high_likes, 'likes are ' || ROUND(100 * sel_likes / sel_views) || '% of the views', NULL), IFF(later_paid_date IS NOT NULL, 'BIRA paid date after the as-of date (' || later_paid_date || ')', NULL)), ' and ') AS reason,\n"
              "  read_basis, sel_views AS views_used, in_quote, IFF(in_quote, ROUND(100 * share, 1), NULL) AS pct_of_quote_views, followers_check AS followers, "
              "ROUND(sel_views / NULLIF(followers_check, 0), 1) AS views_per_follower, latest_views, dayone_views, week_one_views, ROUND(late_growth, 1) AS growth_since_week_one, ROUND(100 * creator_count_share) AS creator_count_pct_of_views, ROUND(largest_jump, 1) AS largest_jump, largest_jump_date, sel_eng,\n"
              "  IFF(likes_hidden, NULL, ROUND(100 * sel_eng / NULLIF(sel_views, 0), 2)) AS er_pct, IFF(a.account_other_posts >= 3, ROUND(a.account_er, 2), NULL) AS account_median_er_pct, "
              "a.account_other_posts\n"
              "FROM fl LEFT JOIN acct a ON a.acct_post = fl.DIM_POST_ID\n"
              "WHERE list IS NOT NULL ORDER BY list, sel_views DESC, POST_URL"),
    # Daily views of the listed posts. Flat days are left out: a read stays if it differs by more than 2% from the read before or after it.
    # The first read, the last two and the read in use always stay.
    "reads": (LISTS + ",\n"
              "rd AS (\n"
              "  SELECT f.DIM_POST_ID, t.OBSERVATION_DATE AS od, t.views, f.sel_date, LAG(t.views) OVER (PARTITION BY f.DIM_POST_ID ORDER BY t.OBSERVATION_DATE) AS before, DATEDIFF('day', LAG(t.OBSERVATION_DATE) OVER (PARTITION BY f.DIM_POST_ID ORDER BY t.OBSERVATION_DATE), t.OBSERVATION_DATE) - 1 AS days_missing, LEAD(t.views) OVER (PARTITION BY f.DIM_POST_ID ORDER BY t.OBSERVATION_DATE) AS after, LEAD(t.views, 2) OVER (PARTITION BY f.DIM_POST_ID ORDER BY t.OBSERVATION_DATE) AS after_2\n"
              "  FROM fl f JOIN ts t ON t.DIM_POST_ID = f.DIM_POST_ID WHERE f.list IS NOT NULL AND t.views > 0 AND t.OBSERVATION_DATE BETWEEN f.pub_date AND '{{AS_OF}}'\n"
              "),\n"
              "txt AS (SELECT DIM_POST_ID, LISTAGG(IFF(days_missing >= 2, '(' || days_missing || ' days with no read) ', '') || TO_CHAR(od, 'MM-DD') || ' ' || TRIM(TO_CHAR(views, '999,999,999,999')), ' | ') WITHIN GROUP (ORDER BY od) AS daily_views FROM rd WHERE before IS NULL OR after_2 IS NULL OR od = sel_date OR days_missing >= 2 OR ABS(views - before) > 0.02 * before OR ABS(after - views) > 0.02 * views GROUP BY 1)\n"
              "SELECT f.list, f.client, f.POST_PLATFORM, f.POST_URL, f.CHANNEL_HANDLE, f.pub_date, f.read_basis, f.sel_date AS read_in_use, f.sel_views AS views_used, f.largest_jump_date, "
              "IFF(m.POST_PAID_ACTIVITY_DATE <= '{{AS_OF}}', m.POST_PAID_ACTIVITY_DATE, NULL) AS bira_paid_date, f.later_paid_date, f.paid_check, f.paid_check_start, x.daily_views\n"
              "FROM fl f JOIN base m ON m.DIM_POST_ID = f.DIM_POST_ID LEFT JOIN txt x ON x.DIM_POST_ID = f.DIM_POST_ID WHERE f.list IS NOT NULL ORDER BY f.list, f.sel_views DESC, f.POST_URL"),
    # The table for the answer. Every number that a reader asks for first, with no second query.
    "summary": (", s AS (\n"
                "  SELECT b.CAMPAIGN_ORGANIZATION AS org, b.CAMPAIGN_NAME AS cname, c.*, c.read_basis <> 'No identified paid evidence' AS boosted, NOT c.checked AND NOT c.flagged AS not_checked,\n"
                "    c.in_quote AND NOT c.likes_hidden AND c.sel_views > 0 AND c.sel_eng IS NOT NULL AS er_ok, COALESCE(c.latest_date < DATEADD(day, -7, LEAST('{{AS_OF}}'::DATE, CURRENT_DATE)), FALSE) AS old_read, COALESCE(c.paid_check_action IN ('WAIT', 'CHECK') OR c.paid_check = 'NOT_SCORED', FALSE) AS not_final,\n"
                "    COALESCE((c.unproven OR c.unsure_start) AND NOT c.look_first AND c.sel_views >= 10000 AND c.sel_views / NULLIF(SUM(IFF(c.in_quote, c.sel_views, 0)) OVER (PARTITION BY b.CAMPAIGN_ORGANIZATION, c.POST_PLATFORM), 0) >= 0.1, FALSE) AS large,\n"
                "    COALESCE(c.one_sign AND c.latest_views - COALESCE(c.sel_views, 0) >= 10000 AND (c.latest_views - COALESCE(c.sel_views, 0)) / NULLIF(SUM(IFF(c.in_quote, c.sel_views, 0)) OVER (PARTITION BY b.CAMPAIGN_ORGANIZATION, c.POST_PLATFORM), 0) >= 0.1, FALSE) AS big_move,\n"
                "    er_ok AND c.sel_views >= 1000 AND COALESCE(c.sel_likes, 0) > 0.25 * c.sel_views AS high_likes,\n"
                "    c.paid_check IN ('CONFIRMED_PAID_TAG', 'CONFIRMED_AD_LINK') AS has_ad, c.checked AND (c.flagged OR c.bira_logged OR c.paid_check NOT IN ('NO_PAID_EVIDENCE', 'NOT_SCORED')) AS boost_sign,\n"
                "    COUNT_IF(has_ad) OVER (PARTITION BY c.CAMPAIGN_KEY, c.POST_PLATFORM) = 0 AND COUNT_IF(boost_sign) OVER (PARTITION BY c.CAMPAIGN_KEY, c.POST_PLATFORM) > 0 AS blind\n"
                "  FROM calc c JOIN base b ON b.DIM_POST_ID = c.DIM_POST_ID\n"
                ")\n"
                ", g AS (\n"  # the text stands outside the GROUP BY: in one SELECT, Snowflake needed 70 to 97 seconds only to compile it
                "SELECT org AS client, IFF(GROUPING(CAMPAIGN_KEY) = 1, 'ALL', cname) AS campaign, CAMPAIGN_KEY, IFF(GROUPING(POST_PLATFORM) = 1, 'ALL', POST_PLATFORM) AS platform, COUNT(*) AS posts, MIN(pub_date) AS first_post, MAX(pub_date) AS last_post,\n"
                "  SUM(IFF(in_quote, sel_views, NULL)) AS quote_views, COUNT_IF(in_quote) AS quote_posts, COUNT_IF(in_quote AND sel_views IS NOT NULL) AS quote_posts_with_views,\n"
                "  ROUND(100 * SUM(IFF(er_ok, sel_eng, NULL)) / NULLIF(SUM(IFF(er_ok, sel_views, NULL)), 0), 2) AS quote_er_pct,\n"
                "  ROUND(100 * SUM(IFF(er_ok, COALESCE(sel_likes, 0) + COALESCE(sel_comments, 0), NULL)) / NULLIF(SUM(IFF(er_ok, sel_views, NULL)), 0), 2) AS quote_er_pct_likes_comments,\n"
                "  COUNT_IF(er_ok) AS quote_er_posts, COUNT_IF(er_ok AND sel_saves IS NOT NULL) AS quote_er_posts_with_saves, COUNT_IF(in_quote AND likes_hidden) AS quote_posts_likes_hidden,\n"
                "  COUNT_IF(high_likes) AS quote_er_high_like_posts, ROUND(100 * SUM(IFF(er_ok AND NOT high_likes, sel_eng, NULL)) / NULLIF(SUM(IFF(er_ok AND NOT high_likes, sel_views, NULL)), 0), 2) AS quote_er_pct_without_them,\n"
                "  SUM(IFF(in_quote AND proven_organic, sel_views, 0)) AS quote_proven_views, SUM(IFF(in_quote AND boosted AND NOT proven_organic, sel_views, 0)) AS quote_boosted_views,\n"
                "  SUM(IFF(in_quote AND unproven, sel_views, 0)) AS quote_unproven_views, MAX(IFF(in_quote AND unproven, sel_views, NULL)) AS quote_largest_unproven_post,\n"
                "  COUNT_IF(in_quote AND boosted) AS quote_boosted_posts, COUNT_IF(in_quote AND boosted AND sel_views IS NULL) AS quote_boosted_posts_no_view_count, COUNT_IF(in_quote AND early_boost) AS quote_early_boost_posts, SUM(IFF(in_quote AND early_boost, sel_views, 0)) AS quote_early_boost_views, SUM(IFF(in_quote AND early_boost, latest_views, 0)) AS quote_early_boost_total_views,\n"
                "  COUNT_IF(large) AS quote_large_posts, SUM(IFF(large, sel_views, 0)) AS quote_large_views, COUNT_IF(large AND boosted) AS quote_large_boosted_posts, SUM(IFF(large AND boosted, sel_views, 0)) AS quote_large_boosted_views, COUNT_IF(big_move) AS quote_one_sign_posts, SUM(IFF(big_move, COALESCE(sel_views, 0), 0)) AS quote_one_sign_views, SUM(IFF(big_move, latest_views, 0)) AS quote_one_sign_total_views,\n"
                "  COUNT_IF(in_quote AND look_first) AS quote_look_first_posts, SUM(IFF(in_quote AND look_first, sel_views, 0)) AS quote_look_first_views,\n"
                "  COUNT_IF(in_quote AND not_final) AS quote_not_final_posts, SUM(IFF(in_quote AND not_final, sel_views, 0)) AS quote_not_final_views,\n"
                "  COUNT_IF(look_jump) AS jump_posts, SUM(IFF(look_jump, sel_views, 0)) AS jump_views, SUM(IFF(in_quote OR look_jump, sel_views, NULL)) AS views_with_jump_posts,\n"
                "  COUNT_IF(flagged) AS flagged_posts, SUM(IFF(flagged, sel_views, 0)) AS flagged_views, COUNT_IF((flagged OR look_jump) AND boosted) AS left_out_with_paid_record, COUNT_IF(not_checked) AS not_checked_posts, SUM(IFF(not_checked, sel_views, 0)) AS not_checked_views, SUM(IFF(not_checked, latest_views, 0)) AS not_checked_total_views, COUNT_IF(not_checked AND bira_logged) AS not_checked_with_paid_date, SUM(IFF(not_checked AND bira_logged, latest_views, 0)) AS not_checked_with_paid_date_total_views,\n"
                "  SUM(sel_views) AS organic_views_standard, SUM(latest_views) AS total_views_includes_paid, COUNT_IF(latest_views IS NULL) AS posts_not_in_total_views, COUNT_IF(ad_plays_not_in_views > 0) AS posts_with_missing_ad_plays, SUM(ad_plays_not_in_views) AS missing_ad_plays,\n"
                "  SUM(IFF(in_quote, latest_views, NULL)) AS quote_total_views, SUM(IFF(in_quote, ad_plays_not_in_views, 0)) AS quote_missing_ad_plays, SUM(IFF(not_checked, 0, COALESCE(latest_views, 0) + ad_plays_not_in_views)) AS checked_total_views, COUNT_IF(later_paid_date IS NOT NULL) AS later_paid_date_posts, COUNT_IF(later_paid_date IS NOT NULL AND (flagged OR look_jump)) AS later_left_out, SUM(IFF(later_paid_date IS NOT NULL, latest_views, 0)) AS later_paid_date_views, COUNT_IF(boosted) AS boosted_posts, COUNT_IF(sel_views IS NULL) AS posts_with_no_view_count,\n"
                "  COUNT_IF(old_read) AS old_read_posts, MIN(IFF(old_read, latest_date, NULL)) AS old_read_from, MAX(IFF(old_read, latest_date, NULL)) AS old_read_to, DATEADD('day', PERCENTILE_DISC(0.5) WITHIN GROUP (ORDER BY IFF(old_read, DATEDIFF('day', '2020-01-01', latest_date), NULL)), '2020-01-01'::DATE) AS old_read_typical,\n"
                "  BOOLOR_AGG(blind) AS blind_any, BOOLOR_AGG(blind AND POST_PLATFORM = 'Instagram') AS blind_ig, BOOLOR_AGG(blind AND POST_PLATFORM = 'Tiktok') AS blind_tt, COUNT(DISTINCT CAMPAIGN_KEY) AS campaign_count, SUM(IFF(POST_PLATFORM = 'Instagram', latest_views, 0)) AS ig_views\n"
                "FROM s GROUP BY GROUPING SETS ((org, cname, CAMPAIGN_KEY, POST_PLATFORM), (org, POST_PLATFORM), (org))\n"
                ")\n"
                "SELECT g.* EXCLUDE (blind_any, blind_ig, blind_tt, campaign_count, ig_views, later_left_out), ROUND(100 * quote_views / NULLIF(checked_total_views, 0), 1) AS organic_share_pct, ROUND(100 * (quote_views + flagged_views + jump_views) / NULLIF(checked_total_views, 0), 1) AS organic_share_with_left_out_pct,\n"
                "  IFF(not_checked_posts = posts, 'Not checked for paid: do not call these views organic.' || IFF(not_checked_with_paid_date > 0, ' BIRA logs a paid date on ' || not_checked_with_paid_date || ' of ' || posts || IFF(posts = 1, ' post', ' posts') || ', with ' || TRIM(TO_CHAR(COALESCE(not_checked_with_paid_date_total_views, 0), '999,999,999,999')) || ' of the ' || TRIM(TO_CHAR(COALESCE(total_views_includes_paid, 0), '999,999,999,999')) || ' total views.', ''), ARRAY_TO_STRING(ARRAY_CONSTRUCT_COMPACT(\n"
                f"    IFF(quote_posts = 0, 'No number to quote: no post is left that we can call organic.', 'Quote {n('quote_views')} (quote_views, {p('quote_posts')}).'),\n"
                f"    IFF(quote_views > 0, 'Of this number: ' || IFF(quote_proven_views > 0, TRIM(TO_CHAR(quote_proven_views, '999,999,999,999')) || ' proven by the creator count (it covers 80% or more)', 'nothing proven by a creator count') || ', ' || TRIM(TO_CHAR(COALESCE(quote_unproven_views, 0), '999,999,999,999')) || ' with no sign of paid but no proof' || IFF(quote_boosted_views > 0, ', ' || TRIM(TO_CHAR(quote_boosted_views, '999,999,999,999')) || ' from boosted posts with no such proof (their last read before the boost, or day one, which can hold some paid views)', '') || '.', NULL),\n"
                f"    IFF(quote_views > 0 AND checked_total_views > 0, 'SHARE: this number is ' || organic_share_pct || '% of the {n('checked_total_views')} total views of all checked posts' || IFF(flagged_posts + jump_posts > 0, ', or ' || organic_share_with_left_out_pct || '% with the flagged and jump posts', '') || '.' || IFF(organic_share_pct >= 99.5 AND quote_unproven_views > 0, ' That is not proof: {n('quote_unproven_views')} views have none.', ''), NULL),\n"
                f"    CASE WHEN quote_boosted_posts = 0 THEN NULL WHEN quote_boosted_posts = quote_posts THEN 'All of these posts were boosted: call it views before the boost, not the organic views of the campaign.'\n"
                f"         ELSE 'Low: ' || quote_boosted_posts || ' of ' || quote_posts || IFF(quote_boosted_posts = 1, ' posts was boosted and counts only its', ' posts were boosted and count only their') || ' last read before the boost, or day one.' END,\n"
                f"    IFF(quote_posts > quote_posts_with_views, 'No view count to use, so they add 0: {p('(quote_posts - quote_posts_with_views)')} (' || quote_boosted_posts_no_view_count || ' boosted).', NULL),\n"
                f"    IFF(quote_early_boost_total_views > IFF(platform = 'ALL', 0.1, 0.25) * quote_total_views, 'EARLY BOOST: {p('quote_early_boost_posts')} with a boost in the first days, or with no known start. Only their first views count: {n('quote_early_boost_views')} of {n('quote_early_boost_total_views')} total views. So a low organic share does not show weak content.', NULL),\n"
                f"    IFF(flagged_posts > 0, 'Left out, flagged: {p('flagged_posts')}, {n('flagged_views')} views.', NULL),\n"
                f"    IFF(jump_posts > 0, 'Left out, jump in views: {p('jump_posts')}, {n('jump_views')} views (with them: {n('views_with_jump_posts')}).', NULL),\n"
                f"    IFF(left_out_with_paid_record > 0, IFF(flagged_posts + jump_posts = 1, 'This post has', 'Of these ' || (flagged_posts + jump_posts) || ' flagged or jump posts, ' || left_out_with_paid_record || IFF(left_out_with_paid_record = 1, ' has', ' have')) || ' a paid record, but the signs are already in the read before it: ask for the first ad day.', NULL),\n"
                f"    IFF(not_checked_posts > 0, 'Left out, not checked for paid: {p('not_checked_posts')}, {n('not_checked_total_views')} total views' || IFF(not_checked_with_paid_date > 0, ' (' || not_checked_with_paid_date || ' with a BIRA paid date hold {n('not_checked_with_paid_date_total_views')})', '') || '.', NULL),\n"
                f"    IFF(quote_look_first_posts > 0, 'LOOK FIRST, likes hidden: {p('quote_look_first_posts')}, {n('quote_look_first_views')} views of this number.', NULL),\n"
                f"    IFF(quote_not_final_posts > 0, 'NOT FINAL (WAIT, CHECK or not scored by the model): {p('quote_not_final_posts')}, {n('quote_not_final_views')} views of this number.', NULL),\n"
                f"    IFF(quote_large_posts > 0, 'LARGE (one post is 10% or more of its platform), look at them: {p('quote_large_posts')}, {n('quote_large_views')} views of this number' || IFF(quote_large_boosted_posts > 0, ' (' || quote_large_boosted_posts || ' boosted, {n('quote_large_boosted_views')} views, and only the BIRA paid date gives the start)', '') || '.', NULL),\n"
                f"    IFF(quote_one_sign_posts > 0, 'ONE SIGN: {p('quote_one_sign_posts')} with {n('quote_one_sign_total_views')} total views' || IFF(quote_one_sign_posts = 1, ' counts', ' count') || ' only {n('quote_one_sign_views')} here, because the Meta play count shows a boost and nothing else does. That sign is right on about 92% of the posts that we could check. If the paid team says that there was no boost, the number goes up by {n('(quote_one_sign_total_views - quote_one_sign_views)')}.', NULL),\n"
                "    IFF(quote_er_high_like_posts > 0, 'ER CHECK: ' || quote_er_high_like_posts || IFF(quote_er_high_like_posts = 1, ' post has', ' posts have') || ' more than 1 like for each 4 views, which is rare. Without them the ER is ' || COALESCE(quote_er_pct_without_them || '%', 'empty') || ', not ' || quote_er_pct || '%.', NULL),\n"
                f"    IFF(later_paid_date_posts > 0 AND '{{{{AS_OF}}}}'::DATE >= DATEADD(day, -1, CURRENT_DATE), 'LATER PAID DATE: BIRA has a paid date after today on {p('later_paid_date_posts')}, {n('later_paid_date_views')} total views' || IFF(later_left_out > 0, ' (' || later_left_out || ' of them flagged or with a jump)', '') || '. It is a planned boost or a wrong date: ask.', NULL),\n"
                "    IFF(flagged_posts + jump_posts + quote_look_first_posts + quote_large_posts + quote_one_sign_posts + quote_er_high_like_posts > 0, 'See the lists (--output flags).', NULL),\n"
                "    IFF(missing_ad_plays > 0.01 * ig_views, 'TOTAL TOO LOW: Meta counts at least ' || TRIM(TO_CHAR(COALESCE(missing_ad_plays, 0), '999,999,999,999')) || ' more plays than BIRA on ' || posts_with_missing_ad_plays || ' Instagram' || IFF(posts_with_missing_ad_plays = 1, ' post', ' posts') || ', most likely from ads. The share counts them.', NULL),\n"
                "    IFF(old_read_posts > 0 AND platform <> 'ALL', 'Old reads: ' || old_read_posts || ' of ' || posts || IFF(posts = 1, ' post', ' posts') || IFF(old_read_posts = 1, ' was', ' were') || ' last read ' || IFF(old_read_from = old_read_to, 'on ' || old_read_from, 'between ' || old_read_from || ' and ' || old_read_to || IFF(old_read_posts >= 5, ' (typical date ' || old_read_typical || ')', '')) || '. Later views are not counted.', NULL),\n"
                "    IFF(old_read_posts > 0 AND platform = 'ALL', 'Old reads: ' || old_read_posts || IFF(old_read_posts = 1, ' post. See', ' posts. See') || ' the platform rows.', NULL),\n"
                "    IFF(blind_any, 'CAUTION (' || ARRAY_TO_STRING(ARRAY_CONSTRUCT_COMPACT(IFF(blind_ig, 'Instagram', NULL), IFF(blind_tt, 'TikTok', NULL)), ' and ')\n"
                "      || '): signs of boosts but no ad record' || IFF(campaign_count > 1, ' in one campaign or more', '') || ', so more boosts can be hidden. See --output coverage.', NULL)), ' ')) AS note\n"
                "FROM g" + READ_TWICE + " ORDER BY client, IFF(campaign = 'ALL', 0, 1), campaign, IFF(platform = 'ALL', 0, 1), platform"),
}


BENCHMARK = """, pool AS (
  SELECT b.CAMPAIGN_ORGANIZATION AS client, b.CAMPAIGN_NAME AS cname, c.*, read_basis = 'No identified paid evidence' AS is_organic, is_organic AND {{KEPT}} AND in_quote AS keep,
    sel_views > 0 AND sel_eng IS NOT NULL AND NOT likes_hidden AS er_ok, read_group = 'Observed pre-boost' AND in_quote AND sel_views IS NOT NULL AS early
  FROM calc c JOIN base b ON b.DIM_POST_ID = c.DIM_POST_ID WHERE c.POST_PLATFORM IN ('Instagram', 'Tiktok')
)
, rowset AS (
SELECT client, IFF(GROUPING(CAMPAIGN_KEY) = 1, 'ALL', cname) AS campaign, CAMPAIGN_KEY, COALESCE(POST_PLATFORM, 'ALL') AS platform, COUNT_IF(keep) AS posts, COUNT_IF(keep AND sel_views IS NOT NULL) AS with_views, SUM(IFF(keep, sel_views, NULL)) AS views,
  COUNT_IF(keep AND er_ok) AS er_posts, SUM(IFF(keep AND er_ok, sel_eng, NULL)) AS er_eng, SUM(IFF(keep AND er_ok, sel_views, NULL)) AS er_views,
  ROUND(100 * er_eng / NULLIF(er_views, 0), 2) AS er_pct,
  ROUND(100 * SUM(IFF(keep AND er_ok, COALESCE(sel_likes, 0) + COALESCE(sel_comments, 0), NULL)) / NULLIF(er_views, 0), 2) AS er_pct_likes_comments_only, ROUND(MEDIAN(IFF(keep, sel_views, NULL)), 1) AS median_views, ROUND(AVG(IFF(keep, sel_views, NULL)), 1) AS average_views,
  ROUND(MEDIAN(IFF(early, sel_views, NULL)), 1) AS median_views_before_boost, COUNT_IF(early) AS posts_before_boost, MEDIAN(IFF(early, DATEDIFF('day', pub_date, sel_date), NULL)) AS median_day_of_that_read,
  COUNT_IF(NOT is_organic) AS boosted_left_out, COUNT_IF(NOT is_organic AND bira_basis = 'No identified paid evidence') AS of_these_found_by_the_check,
  COUNT_IF(keep AND likes_hidden) AS likes_hidden_not_in_er, COUNT_IF(is_organic AND flagged) AS flagged_left_out, COUNT_IF(is_organic AND look_jump) AS jump_posts_left_out, COUNT_IF(is_organic AND NOT keep AND NOT flagged AND NOT look_jump) AS wait_check_or_not_scored_left_out
FROM pool GROUP BY GROUPING SETS ((client, cname, CAMPAIGN_KEY, POST_PLATFORM), (client, POST_PLATFORM), (client))
), spread AS (  -- the medians of the campaigns with enough posts
  SELECT client, platform, MIN(median_views) AS lowest, MAX(median_views) AS highest FROM rowset WHERE campaign <> 'ALL' AND with_views >= {{MIN_POOL}} GROUP BY 1, 2
)
SELECT r.*,
  CASE WHEN r.platform = 'ALL' THEN 'Mixes platforms: use the platform rows'
       WHEN with_views = 0 THEN 'No typical post: no organic post with views is left'
       WHEN with_views < {{MIN_POOL}} THEN 'TOO THIN: only ' || with_views || IFF(with_views = 1, ' post', ' posts') || '. Do not call it a typical post or a benchmark'
       WHEN campaign = 'ALL' AND s.highest >= 2 * s.lowest THEN 'DIFFERENT CAMPAIGNS: their medians go from ' || TRIM(TO_CHAR(s.lowest, '999,999,999,999')) || ' to ' || TRIM(TO_CHAR(s.highest, '999,999,999,999')) || '. Give each campaign its own median'
       ELSE 'Quote the median: ' || TRIM(TO_CHAR(median_views, '999,999,999,999')) || ' views (' || with_views || ' posts)' END AS note
FROM rowset r LEFT JOIN spread s ON s.client = r.client AND s.platform = r.platform
QUALIFY campaign = 'ALL' OR COUNT(DISTINCT IFF(campaign = 'ALL', NULL, CAMPAIGN_KEY)) OVER (PARTITION BY r.client) > 1
ORDER BY client, IFF(campaign = 'ALL', 0, 1), campaign, CAMPAIGN_KEY, platform"""


def estimate_sql():
    """Organic total: standard read beside the best estimate. Same method as reconcile/estimate.py in the detector repo."""
    rows = list(csv.DictReader((HERE / "organic_curve.csv").open()))
    # Short text, so that nobody copies 262 decimals into the MCP: 3 digits (per mille) for each day 0-14, then every 4th day
    # to day 130. key = age up to day 14, else 14 + (age - 14) / 4, rounded.
    ages = list(range(15)) + list(range(18, 131, 4))
    ig, tt = ("".join(f"{round(1000 * float(rows[a][c])):03d}" if float(rows[a][c]) < 0.9995 else "999" for a in ages)
              for c in ("instagram", "tiktok"))
    last = len(ages) - 1
    md5 = hashlib.md5((ig + tt).encode()).hexdigest()  # a person or a model copies the SQL into the tool: catch a copy error
    return f"""cv AS (SELECT '{ig}' AS ig,
  '{tt}' AS tt),
boosted AS (
  SELECT c.DIM_POST_ID, b.CAMPAIGN_ORGANIZATION AS org, c.POST_PLATFORM, CONVERT_TIMEZONE('UTC', b.POST_PUBLISHED_AT)::DATE AS pub_utc, c.latest_views, IFF(c.sel_views > 0, c.sel_views, NULL) AS read_views, l.OBSERVATION_DATE AS latest_date,
    CASE c.read_basis WHEN 'Observed pre-boost' THEN b.POST_OBSERVATION_DATE_PREBOOST WHEN 'Observed pre-boost (check)' THEN pc.OBSERVATION_DATE
         ELSE d.OBSERVATION_DATE END AS read_date,
    c.read_group = 'Observed pre-boost' AS is_pre, c.flagged, c.look_jump, c.look_first, c.ad_plays_not_in_views, ch.chk_ad_start IS NULL AS no_ad
  FROM calc c JOIN base b ON b.DIM_POST_ID = c.DIM_POST_ID LEFT JOIN chk ch ON ch.DIM_POST_ID = c.DIM_POST_ID
  LEFT JOIN latest l ON l.DIM_POST_ID = c.DIM_POST_ID
  LEFT JOIN dayone d ON d.DIM_POST_ID = c.DIM_POST_ID
  LEFT JOIN pre_chk pc ON pc.DIM_POST_ID = c.DIM_POST_ID
  WHERE c.read_basis <> 'No identified paid evidence'
),
oi AS (
  SELECT t.DIM_POST_ID, t.OBSERVATION_DATE AS od, t.VIEWS_PUBLIC AS v, t.VIEWS_PRIVATE AS vr,
    LAST_VALUE(t.VIEWS_PRIVATE) OVER (PARTITION BY t.DIM_POST_ID ORDER BY t.OBSERVATION_DATE ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS vr_last
  FROM {SERIES} t JOIN boosted b ON b.DIM_POST_ID = t.DIM_POST_ID AND b.POST_PLATFORM = 'Instagram'
  WHERE t.VIEWS_PRIVATE > 0 AND t.VIEWS_PUBLIC > 0 AND NOT t.IS_OBSERVATION_ESTIMATED_ONLY
    AND t.OBSERVATION_DATE >= b.pub_utc AND t.OBSERVATION_DATE <= '{{{{AS_OF}}}}'
),
oi_last AS (
  SELECT DIM_POST_ID, MAX(vr_last) AS vr_last, MAX(od) AS od_last, MAX_BY(v, od) AS v_last, MAX(IFF(vr <> vr_last, od, NULL)) AS od_changed
  FROM oi GROUP BY 1
),
optin_read AS (
  SELECT o.DIM_POST_ID, o.vr_last,
    IFF(DATEDIFF('day', MIN(t.od), o.od_last) >= 7 AND o.v_last / MIN_BY(t.v, t.od) - 1 >= 0.05, MIN(t.od), o.od_last) AS optin_date
  FROM oi_last o JOIN oi t ON t.DIM_POST_ID = o.DIM_POST_ID AND t.od > COALESCE(o.od_changed, '1900-01-01'::DATE)
  GROUP BY o.DIM_POST_ID, o.vr_last, o.od_last, o.v_last
),
src AS (
  SELECT b.*, COALESCE(o.vr_last, b.read_views) AS start_views, COALESCE(o.optin_date, b.read_date) AS start_date,
    CASE WHEN b.flagged THEN '2 Flagged: standard read, NEEDS-ANALYST'  -- a flagged read can hold paid views: do not grow it
         WHEN b.look_jump THEN '8 Jump in views: standard read, NEEDS-ANALYST'
         WHEN o.vr_last IS NOT NULL THEN '3 Boosted: Instagram opt-in count (organic only; grown if it stopped updating)'
         WHEN b.POST_PLATFORM NOT IN ('Instagram', 'Tiktok') OR b.read_views IS NULL OR b.latest_views IS NULL OR b.read_date IS NULL OR b.look_first THEN '6 Boosted: standard read, no estimate possible'
         WHEN b.is_pre THEN '4 Boosted: last read before the boost x organic growth'
         ELSE '5 Boosted: day-one read x organic growth' END AS method
  FROM boosted b LEFT JOIN optin_read o ON o.DIM_POST_ID = b.DIM_POST_ID
),
est AS (
  SELECT s.*, GREATEST(0, DATEDIFF('day', s.pub_utc, s.start_date)) AS start_age, GREATEST(0, DATEDIFF('day', s.pub_utc, s.latest_date)) AS latest_age,
    IFF(s.POST_PLATFORM = 'Tiktok', cv.tt, cv.ig) AS cu,
    LEAST({last}, IFF(start_age <= 14, start_age, 14 + ROUND((start_age - 14) / 4))) AS i0,
    LEAST({last}, IFF(latest_age <= 14, latest_age, 14 + ROUND((latest_age - 14) / 4))) AS i1
  FROM src s CROSS JOIN cv
),
parts AS (
  SELECT org, POST_PLATFORM, method, latest_views, read_views AS standard_views, method LIKE '4%' OR method LIKE '5%' AS wants_est, start_age,
    wants_est AND COUNT_IF(wants_est) OVER (PARTITION BY org, POST_PLATFORM) >= {MIN_POSTS} AS is_est,
    CASE WHEN method LIKE '2%' OR method LIKE '8%' OR method LIKE '6%' OR (wants_est AND NOT is_est) THEN read_views
         ELSE ROUND(LEAST(start_views * GREATEST(SUBSTR(cu, i1 * 3 + 1, 3)::NUMBER / SUBSTR(cu, i0 * 3 + 1, 3)::NUMBER, 1), COALESCE(latest_views, start_views))) END AS organic_estimate, FALSE AS cannot_show, look_first AND NOT look_jump AND method NOT LIKE '3%' AS look_first, no_ad, ad_plays_not_in_views, method LIKE '3%' AND organic_estimate > start_views AS grown
  FROM est
  UNION ALL
  SELECT b.CAMPAIGN_ORGANIZATION, c.POST_PLATFORM, CASE WHEN flagged THEN '2 Flagged: standard read, NEEDS-ANALYST'
      WHEN paid_check IN ('NOT_CHECKED', 'NOT_IN_TABLE') THEN '7 Not checked for paid: latest read' WHEN look_jump THEN '8 Jump in views: standard read, NEEDS-ANALYST' ELSE '1 No paid evidence: latest read' END,
    latest_views, sel_views, FALSE, NULL, FALSE, sel_views, unproven AND in_quote, look_first AND in_quote, FALSE, ad_plays_not_in_views, FALSE
  FROM calc c JOIN base b ON b.DIM_POST_ID = c.DIM_POST_ID WHERE read_basis = 'No identified paid evidence'
),
agg AS (
  SELECT org AS client, COALESCE(POST_PLATFORM, 'ALL') AS platform, COALESCE(method, 'TOTAL') AS how, COUNT(*) AS posts, SUM(latest_views) AS latest_views,
    SUM(standard_views) AS standard_views, SUM(organic_estimate) AS organic_estimate,
    COUNT_IF(is_est) AS estimated_posts, SUM(IFF(is_est, organic_estimate, 0)) AS estimated_views, COUNT_IF(is_est AND start_age <= 1) AS estimated_from_day_0_or_1, COUNT_IF(is_est AND no_ad) AS estimated_no_ad_record,
    COUNT_IF(wants_est AND NOT is_est) AS too_few_posts, COUNT_IF(organic_estimate IS NULL) AS posts_with_no_view_count, COUNT_IF(latest_views IS NULL) AS posts_not_in_latest_views,
    COUNT_IF(method LIKE '2%') AS flagged_posts, SUM(IFF(method LIKE '2%', organic_estimate, 0)) AS flagged_views,
    COUNT_IF(method LIKE '8%') AS jump_posts, SUM(IFF(method LIKE '8%', organic_estimate, 0)) AS jump_views,
    COUNT_IF(in_quote) AS quote_posts, SUM(IFF(in_quote, COALESCE(standard_views, 0), NULL)) AS quote_views, SUM(IFF(in_quote, COALESCE(organic_estimate, 0), NULL)) AS quote_estimate, SUM(IFF(in_quote, latest_views, NULL)) AS quote_total_views,
    SUM(IFF(in_quote, ad_plays_not_in_views, 0)) AS quote_missing_ad_plays, SUM(IFF(unchecked, 0, COALESCE(latest_views, 0) + ad_plays_not_in_views)) AS checked_total_views, SUM(IFF(unchecked, 0, ad_plays_not_in_views)) AS checked_missing_ad_plays, ROUND(100 * quote_estimate / NULLIF(checked_total_views, 0), 1) AS estimate_share_pct, COUNT_IF(grown) AS creator_counts_grown, SUM(IFF(is_est AND start_age <= 1, latest_views, 0)) AS early_total_views, SUM(IFF(is_est AND start_age <= 1, organic_estimate, 0)) AS early_estimate, SUM(IFF(unchecked, latest_views, 0)) AS unchecked_total_views,
    COUNT_IF(unchecked) AS unchecked_posts, SUM(IFF(unchecked, organic_estimate, 0)) AS unchecked_views,
    COUNT_IF(organic_estimate IS NULL AND in_quote) AS no_count_in_quote, COUNT_IF(method LIKE '3%') AS creator_posts, SUM(IFF(method LIKE '3%', organic_estimate, 0)) AS creator_views,
    COUNT_IF(cannot_show) AS cannot_show_posts, SUM(IFF(cannot_show, organic_estimate, 0)) AS cannot_show_views, COUNT_IF(look_first) AS look_first_posts, SUM(IFF(look_first, organic_estimate, 0)) AS look_first_views,
    COUNT_IF(is_est AND POST_PLATFORM = 'Instagram') AS est_ig, COUNT_IF(is_est AND POST_PLATFORM = 'Instagram' AND start_age <= 1) AS est_ig_early, COUNT_IF(is_est AND POST_PLATFORM = 'Instagram' AND no_ad) AS est_ig_no_ad, COUNT_IF(is_est AND POST_PLATFORM = 'Tiktok') AS est_tt, COUNT_IF(is_est AND POST_PLATFORM = 'Tiktok' AND start_age <= 1) AS est_tt_early, COUNT_IF(is_est AND POST_PLATFORM = 'Tiktok' AND no_ad) AS est_tt_no_ad
  FROM (SELECT *, method LIKE '7%' OR POST_PLATFORM NOT IN ('Instagram', 'Tiktok') AS unchecked, NOT unchecked AND method NOT LIKE '2%' AND method NOT LIKE '8%' AS in_quote FROM parts) GROUP BY GROUPING SETS ((org, POST_PLATFORM, method), (org, POST_PLATFORM), (org))
)
SELECT client, platform, how AS method, posts, latest_views, posts_not_in_latest_views, standard_views, organic_estimate, quote_posts, quote_views, quote_estimate, quote_total_views, quote_missing_ad_plays, checked_total_views, estimate_share_pct, creator_counts_grown,
  flagged_posts, flagged_views, jump_posts, jump_views, unchecked_posts, unchecked_views, unchecked_total_views, early_total_views, early_estimate,
  estimated_posts, estimated_views, estimated_from_day_0_or_1, estimated_no_ad_record, posts_with_no_view_count,
  CASE WHEN how LIKE '1%' THEN 'Latest read: no paid record found'
       WHEN how LIKE '2%' THEN 'NEEDS-ANALYST: these views can be paid'
       WHEN how LIKE '8%' THEN 'NEEDS-ANALYST: a jump in views, no answer yet'
       WHEN how LIKE '3%' THEN 'Creator count. Where the count stopped, it is grown with the normal curve'
       WHEN how LIKE '6%' THEN 'No estimate possible: standard read. A post with no view count adds 0'
       WHEN how LIKE '7%' THEN 'Not checked for paid'
       WHEN how <> 'TOTAL' THEN IFF(estimated_posts > 0, 'Estimated: use only in the TOTAL', 'Under {MIN_POSTS} posts to estimate: standard read (low)')
       WHEN platform NOT IN ('Instagram', 'Tiktok', 'ALL') THEN 'Not checked for paid. Do not call these views organic.'
       WHEN (SELECT MD5(ig || tt) FROM cv) <> '{md5}' THEN 'STOP: the two growth texts changed when the SQL was copied. These numbers are wrong. Copy the SQL again.'
       ELSE ARRAY_TO_STRING(ARRAY_CONSTRUCT_COMPACT(
         CASE WHEN quote_posts = 0 THEN 'No number to quote. Use the note from summary.'
              WHEN quote_estimate = quote_views AND estimated_posts = 0 THEN 'No estimate here: it equals the standard read. Use the number and the note from summary.'
              ELSE 'Best estimate: {n("quote_estimate")} (quote_estimate, {p("quote_posts")}), beside {n("quote_views")} from summary (quote_views, the same posts).' END,
         IFF(quote_estimate > 0 AND checked_total_views > 0 AND quote_estimate <> quote_views, 'SHARE: the estimate is ' || estimate_share_pct || '% of the {n("checked_total_views")} total views of all checked posts' || IFF(checked_missing_ad_plays > 0, ' ({n("checked_missing_ad_plays")} Meta plays that BIRA does not hold are in this total)', '') || '.', NULL),
         IFF(quote_estimate <> quote_views AND estimated_posts = 0, 'The difference comes only from the creator count' || IFF(creator_counts_grown > 0, ' (' || creator_counts_grown || ' of ' || creator_posts || ' stopped early, and we grew them with the normal curve)', '') || '.', NULL),
         IFF(flagged_posts > 0, 'Left out, flagged: {p("flagged_posts")}, {n("flagged_views")} views.', NULL),
         IFF(jump_posts > 0, 'Left out, jump in views: {p("jump_posts")}, {n("jump_views")} views.', NULL),
         IFF(unchecked_posts > 0, 'Left out, not checked for paid: {p("unchecked_posts")}, {n("unchecked_total_views")} total views.', NULL),
         IFF(look_first_posts > 0, 'LOOK FIRST, likes hidden: {p("look_first_posts")}, {n("look_first_views")} views of this number (--output flags, list 2).', NULL),
         IFF(cannot_show_posts > 0, 'Not proven organic: {p("cannot_show_posts")}, {n("cannot_show_views")} views (no paid record, and no creator count that covers the views).', NULL),
         IFF(estimated_posts > 0, 'Estimated part: {n("estimated_views")} views (' || ARRAY_TO_STRING(ARRAY_CONSTRUCT_COMPACT(IFF(est_ig > 0, est_ig || ' Instagram', NULL), IFF(est_tt > 0, est_tt || ' TikTok', NULL)), ', ') || IFF(estimated_posts = 1, ' post', ' posts') || ').', NULL),
         IFF(est_ig_no_ad > 0.1 * est_ig OR est_ig_early > 0.5 * est_ig, 'ROUGH on Instagram: ' || ARRAY_TO_STRING(ARRAY_CONSTRUCT_COMPACT(
           IFF(est_ig_no_ad > 0.1 * est_ig, est_ig_no_ad || ' of ' || est_ig || ' have no ad record, so the start of the boost is not certain', NULL),
           IFF(est_ig_early > 0.5 * est_ig, est_ig_early || ' of ' || est_ig || ' start from a day 0 or 1 read', NULL)), '; ') || '.', NULL),
         IFF(est_tt > 0, 'UNVERIFIED on TikTok: we cannot test this method there' || IFF(est_tt_no_ad > 0.1 * est_tt, '; ' || est_tt_no_ad || ' of ' || est_tt || ' have no ad record, so the start of the boost is not certain', '') || IFF(est_tt_early > 0.5 * est_tt, '; ' || est_tt_early || ' of ' || est_tt || ' start from a day 0 or 1 read', '') || '.', NULL),
         IFF(early_total_views > 0.25 * quote_total_views, 'EARLY BOOST: ' || estimated_from_day_0_or_1 || ' of the estimated posts start from a read on day 0 or 1 (the day of the post, or the day after). They have {n("early_total_views")} total views, and only {n("early_estimate")} count in the estimate. So a low organic share does not show weak content.', NULL),
         IFF(creator_posts > 0, 'Creator count used: {p("creator_posts")}, {n("creator_views")} views' || IFF(creator_counts_grown > 0 AND estimated_posts > 0, ' (' || creator_counts_grown || ' stopped early, and we grew them with the normal curve)', '') || '.', NULL),
         IFF(too_few_posts > 0, 'Low: {p("too_few_posts")} boosted, at the standard read (an estimate needs {MIN_POSTS} such posts for a client and platform).', NULL),
         IFF(no_count_in_quote > 0, 'No view count to use, so they add 0: {p("no_count_in_quote")}.', NULL)), ' ') END AS note
FROM agg ORDER BY 1, 2, 3"""


# the row order of each part of the pack (a sort inside a UNION ALL has no effect)
PACK_ORDER = {"summary": "client, IFF(campaign = 'ALL', 0, 1), campaign, IFF(platform = 'ALL', 0, 1), platform",
              "check_summary": "moved DESC, client, POST_PLATFORM, paid_check, basis_before_check, basis_after_check",
              "coverage": "CAMPAIGN_KEY, POST_PLATFORM", "flags": "list, views_used DESC, POST_URL", "benchmark": "client, IFF(campaign = 'ALL', 0, 1), campaign, CAMPAIGN_KEY, platform"}


def as_subquery(body):
    return re.sub(r"^\s*,\s*", "WITH ", body, count=1) if body.lstrip().startswith(",") else body


def date(s):
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", s):  # Snowflake reads '20261222' as a day in 1970, with no error
        raise argparse.ArgumentTypeError("use YYYY-MM-DD")
    return datetime.date.fromisoformat(s).isoformat()


def read_urls(path):
    urls = []
    try:
        text = pathlib.Path(path).read_text(encoding="utf-8-sig")
    except OSError as e:
        sys.exit(f"--urls-file: cannot read the file: {e}")
    except UnicodeDecodeError:
        sys.exit("--urls-file: save the file as UTF-8 text, one URL per line")
    for line in text.splitlines():
        u = line.strip().strip('"').strip()
        if u and not u.startswith("#"):
            if not re.fullmatch(r"https?://[^\s\\\"]+", u):
                sys.exit(f"--urls-file: this line is not a URL: {u!r}")
            urls.append(u)
    if not urls:
        sys.exit("--urls-file: the file has no URL")
    return list(dict.fromkeys(urls))


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--keys", required=True, help="comma list of CAMPAIGN_KEY numbers")
    a.add_argument("--tz", required=True, help="report timezone, e.g. America/New_York")
    a.add_argument("--start", required=True, type=date)
    a.add_argument("--end", required=True, type=date)
    a.add_argument("--as-of", required=True, type=date, help="as-of date (today for a live pull)")
    a.add_argument("--urls-file", help="partner 'possible paid match' URLs, one per line")
    a.add_argument("--mode", choices=["E", "T"], default="E", help="E: evidence query (default). T: detector table")
    a.add_argument("--table", help="Mode T: fully qualified PAID_CLASSIFICATION__POST table")
    a.add_argument("--check", choices=["on", "off"], default="on")
    a.add_argument("--output", default="rollup",
                   choices=["preflight", "rollup", "posts", "check_summary", "coverage", "flags", "reads", "summary", "benchmark", "organic_estimate", "pack"])
    a.add_argument("--platforms", help="comma list, e.g. Instagram,Tiktok: keep only these platforms")
    a.add_argument("--page", type=int, default=1, help="page of --output posts (400 posts each)")
    a.add_argument("--at", help="read BIRA as of this time, with offset, e.g. '2026-12-22 14:05:00 -0500' (1 day back at most)")
    o = a.parse_args(argv)

    keys = [k.strip() for k in o.keys.split(",") if k.strip()]
    if not keys or not all(re.fullmatch(r"[0-9]+", k) for k in keys):
        a.error("--keys must be numbers")
    if not re.fullmatch(r"[A-Za-z_]+(/[A-Za-z0-9_+-]+)*", o.tz):
        a.error("--tz must be an IANA name such as America/Los_Angeles")
    if o.start > o.end:
        a.error("--start is after --end")
    if o.page < 1:
        a.error("--page starts at 1")
    today = datetime.date.today()
    if o.as_of > (today + datetime.timedelta(days=1)).isoformat():  # +1: a team east of UTC can be a day ahead
        a.error("--as-of is in the future: use today for a live pull")
    if o.end > o.as_of and o.check == "on":
        a.error("--end is after --as-of: posts published after the as-of date have no read yet. End the window on the as-of date or before")
    if o.mode == "T" and o.as_of < (today - datetime.timedelta(days=2)).isoformat():
        a.error("--mode T holds today's calls only. For an as-of date in the past, use --mode E")
    urls = []
    if o.urls_file:
        urls = read_urls(o.urls_file)
    if o.check == "off" and o.output not in ("rollup", "posts"):
        a.error("--check off works with --output rollup or posts only (the other outputs describe the check)")
    if o.table and o.mode != "T":
        a.error("--table needs --mode T")
    if o.at and not re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d [+-]\d{4}", o.at):
        a.error("--at must look like '2026-12-22 14:05:00 -0500'")
    platforms = [p.strip().capitalize() for p in (o.platforms or "").split(",") if p.strip()]
    if any(p not in ("Instagram", "Tiktok", "Youtube") for p in platforms):
        a.error("--platforms: use Instagram, Tiktok or Youtube")
    url_sql = ", ".join("'" + u.replace("'", "''") + "'" for u in urls) or "''"

    sql = (HERE / "spine_with_check.sql").read_text()
    if o.mode == "T":
        if not o.table or not re.fullmatch(r'[A-Za-z0-9_$"]+\.[A-Za-z0-9_$"]+\.PAID_CLASSIFICATION__POST', o.table):
            a.error("--mode T needs --table DB.SCHEMA.PAID_CLASSIFICATION__POST")
        i, j = sql.index("-- [mode E start]"), sql.index("-- [mode E end]")
        j = sql.index("\n", j) + 1
        sql = sql[:i] + (HERE / "mode_t_chk.sql").read_text().replace("{{CHECK_TABLE}}", o.table) + sql[j:]

    head = sql.index(ROLLUP_HEAD)
    # benchmark: only posts that the check looked at (Instagram and TikTok); Mode T: the table must say KEEP
    benchmark = BENCHMARK.replace("{{MIN_POOL}}", str(MIN_POSTS)).replace("{{KEPT}}", "paid_check_action = 'KEEP'" if o.mode == "T" else "paid_check = 'NO_PAID_EVIDENCE'")
    if o.output == "preflight":
        sql = PREFLIGHT
    elif o.output == "organic_estimate":
        # the last CTE of the spine closes with ")" just before the output comments
        # LIMIT = a wall: Snowflake then does not mix the text of calc into the later steps, and it compiled 9 to 19 seconds faster in two tests. No pull has so many posts
        sql = sql[:sql.rindex(")", 0, sql.index("-- Block B:"))] + "LIMIT 1000000\n)" + ",\n" + estimate_sql()
    elif o.output in OUTPUTS:
        sql = sql[:head] + OUTPUTS[o.output]
    elif o.output == "benchmark":
        sql = sql[:head] + benchmark
    elif o.output == "pack":
        sql = sql[:head] + "\nUNION ALL\n".join(
            f"SELECT '{name}' AS section, ROW_NUMBER() OVER (ORDER BY {PACK_ORDER[name]}) AS row_no, TO_JSON(OBJECT_CONSTRUCT(*)) AS result_row FROM (\n{as_subquery(body)}\n)"
            for name, body in [(k, OUTPUTS[k].replace(READ_TWICE, "")) for k in ("summary", "check_summary", "coverage", "flags")] + [("benchmark", benchmark)]) + "\nORDER BY 1, 2"

    sql = (sql.replace("{{CAMPAIGN_KEYS}}", ", ".join(keys)).replace("{{TZ}}", o.tz)
              .replace("{{WIN_START}}", o.start).replace("{{WIN_END}}", o.end)
              .replace("{{AS_OF}}", o.as_of).replace("{{PAID_MATCH_URLS}}", url_sql)
              .replace("{{CHECK_ON}}", "FALSE" if o.check == "off" else "TRUE")
              .replace("{{ROW_FROM}}", str((o.page - 1) * PAGE + 1)).replace("{{ROW_TO}}", str(o.page * PAGE))
              .replace("{{KEY_COUNT}}", str(len(set(keys)))).replace("{{URL_COUNT}}", str(len(urls))))
    if o.at:
        sql = re.sub(re.escape(BIRA) + r"(?:BIRA|SOCAPI)_[A-Z0-9_]+", lambda m: f"{m.group(0)} AT(TIMESTAMP => '{o.at}'::TIMESTAMP_TZ)", sql)
    if platforms:
        sql = sql.replace("m.POST_TYPE <> 'STORY'\n", f"m.POST_TYPE <> 'STORY' AND m.POST_PLATFORM IN ({', '.join(repr(p) for p in platforms)})\n")
    left = re.findall(r"\{\{[A-Z_]+\}\}", sql)
    if left:
        sys.exit(f"placeholders left: {sorted(set(left))}")
    # drop full-line comments: the MCP runs the text as is, and shorter is easier to read in a query log
    sql = "\n".join(re.sub(r"\s+-- .*$", "", l) for l in sql.splitlines() if not l.lstrip().startswith("--"))
    sql = sql.strip()
    print(sql)
    # A person or a model copies this text into the tool. Snowflake keeps the text of each query, so a changed copy can be found.
    print(f"[copy check for --output {o.output}: run this after the query, with its query_id] SELECT IFF(MD5(TRIM(QUERY_TEXT, ' \\n')) = '{hashlib.md5(sql.encode()).hexdigest()}', "
          "'COPY OK', 'STOP: the SQL text changed. Copy it again') AS copy_check FROM TABLE(DM_BUSINESS_INTELLIGENCE.INFORMATION_SCHEMA."
          "QUERY_HISTORY_BY_USER(RESULT_LIMIT => 1000)) WHERE QUERY_ID = '<query_id>'", file=sys.stderr)
    print(f"[after a timeout of --output {o.output}: run this until EXECUTION_STATUS is SUCCESS, then run exactly SELECT * FROM TABLE(RESULT_SCAN('<query_id>')), with no LIMIT. The error 'has expired' only means that the query still runs. If the status is FAILED, or no row comes back, run the query again] SELECT QUERY_ID, EXECUTION_STATUS, START_TIME FROM TABLE(DM_BUSINESS_INTELLIGENCE.INFORMATION_SCHEMA."
          f"QUERY_HISTORY_BY_USER(RESULT_LIMIT => 1000)) WHERE MD5(TRIM(QUERY_TEXT, ' \\n')) = '{hashlib.md5(sql.encode()).hexdigest()}' ORDER BY START_TIME DESC LIMIT 1", file=sys.stderr)


if __name__ == "__main__":
    main()
