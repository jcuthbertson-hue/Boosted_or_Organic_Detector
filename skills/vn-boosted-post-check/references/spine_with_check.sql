-- vn-bira-standard-data-pull section 12.1 (post spine and rollup, blocks B and C) WITH the boosted-post check.
-- [check] marks what is new or changed; the CTEs from "scope" to "pre_chk" and the "Observed pre-boost (check)" reads are new. With {{CHECK_ON}} = FALSE the result equals 12.1.
-- Placeholders, as in 12.1: {{CAMPAIGN_KEYS}}, {{TZ}}, {{WIN_START}}, {{WIN_END}}, {{AS_OF}} (today's date for a live
-- pull), {{PAID_MATCH_URLS}} (quoted partner URLs, or '' if none). Added: {{CHECK_ON}} (TRUE, or FALSE for the 12.1 result).
-- One statement: the Snowflake MCP runs it as is.
-- Mode E (evidence query, works today): use as written. Mode T (detector table live): replace the lines from
-- "[mode E start]" to "[mode E end]" with references/mode_t_chk.sql. scripts/fill_sql.py does both.
WITH base AS (
  SELECT m.*, CONVERT_TIMEZONE('{{TZ}}', m.POST_PUBLISHED_AT)::DATE AS pub_date
  FROM DM_BUSINESS_INTELLIGENCE.BI_REPORTING_APP.BIRA_MART_ORGANIC__CAMPAIGN_POST_PERFORMANCE m
  WHERE m.CAMPAIGN_KEY IN ({{CAMPAIGN_KEYS}})
    AND m.POST_TYPE <> 'STORY'
    AND CONVERT_TIMEZONE('{{TZ}}', m.POST_PUBLISHED_AT)::DATE BETWEEN '{{WIN_START}}' AND '{{WIN_END}}'
  QUALIFY ROW_NUMBER() OVER (PARTITION BY m.POST_PLATFORM, m.POST_SCRAPER_REFERENCE_KEY ORDER BY m.CAMPAIGN_KEY DESC) = 1
),
ts AS (
  SELECT t.DIM_POST_ID, t.OBSERVATION_DATE,
    COALESCE(GREATEST(t.VIEWS_PUBLIC,t.VIEWS_PRIVATE),t.VIEWS_PUBLIC,t.VIEWS_PRIVATE,t.VIEWS_MANUAL,t.VIEWS_LEGACY,t.VIEWS_UNIVERSAL,t.VIEWS_ESTIMATED)::NUMBER AS views,
    COALESCE(GREATEST(t.LIKES_PUBLIC,t.LIKES_PRIVATE),t.LIKES_PUBLIC,t.LIKES_PRIVATE,t.LIKES_MANUAL,t.LIKES_LEGACY,t.LIKES_UNIVERSAL,t.LIKES_ESTIMATED)::NUMBER AS likes,
    COALESCE(GREATEST(t.COMMENTS_PUBLIC,t.COMMENTS_PRIVATE),t.COMMENTS_PUBLIC,t.COMMENTS_PRIVATE,t.COMMENTS_MANUAL,t.COMMENTS_LEGACY,t.COMMENTS_UNIVERSAL,t.COMMENTS_ESTIMATED)::NUMBER AS comments,
    COALESCE(GREATEST(t.SAVES_PUBLIC,t.SAVES_PRIVATE),t.SAVES_PUBLIC,t.SAVES_PRIVATE,t.SAVES_MANUAL,t.SAVES_LEGACY,t.SAVES_UNIVERSAL,t.SAVES_ESTIMATED)::NUMBER AS saves,
    COALESCE(GREATEST(t.SHARES_PUBLIC,t.SHARES_PRIVATE),t.SHARES_PUBLIC,t.SHARES_PRIVATE,t.SHARES_MANUAL,t.SHARES_LEGACY,t.SHARES_UNIVERSAL,t.SHARES_ESTIMATED)::NUMBER AS shares,
    t.VIEWS_PRIVATE::NUMBER AS creator_views  -- [check] the creator's own count of that day (Instagram: organic views only)
  FROM DM_BUSINESS_INTELLIGENCE.BI_REPORTING_APP.BIRA_FACT_ORGANIC__CAMPAIGN_POST_OBSERVATION_TIMESERIES t
  WHERE t.DIM_POST_ID IN (SELECT DIM_POST_ID FROM base)
),
latest AS (
  SELECT * FROM ts WHERE OBSERVATION_DATE <= '{{AS_OF}}'
  QUALIFY ROW_NUMBER() OVER (PARTITION BY DIM_POST_ID ORDER BY OBSERVATION_DATE DESC) = 1
),
dayone AS (
  SELECT ts.* FROM ts JOIN base b ON b.DIM_POST_ID = ts.DIM_POST_ID
  WHERE ts.OBSERVATION_DATE BETWEEN b.pub_date AND DATEADD(day, 1, b.pub_date)
  QUALIFY ROW_NUMBER() OVER (PARTITION BY ts.DIM_POST_ID ORDER BY ts.OBSERVATION_DATE) = 1
),
-- [mode E start]
scope AS (  -- [check] in-feed Instagram and TikTok posts in the pull (the check covers no other platform)
  SELECT DIM_POST_ID, POST_PLATFORM AS platform, POST_SCRAPER_REFERENCE_KEY AS psrk,
         IFF(POST_PAID_ACTIVITY_DATE <= '{{AS_OF}}', POST_PAID_ACTIVITY_DATE, NULL) AS paid_date,
         REGEXP_SUBSTR(POST_URL, 'instagram\\.com/(p|reel|reels|tv)/([A-Za-z0-9_-]+)', 1, 1, 'e', 2) AS sc
  FROM base WHERE POST_PLATFORM IN ('Instagram', 'Tiktok')
),
tag AS (  -- [check] the paid team's post-ID tag on an ad with spend
  SELECT platform, psrk, MIN(d) AS first_spend, SUM(spend) AS spend FROM (
    SELECT s.platform, s.psrk, u."date" AS d, u."spend" AS spend
    FROM DM_PAID_MEDIA.PUBLIC.PAID_MEDIA_UNIFIED u JOIN scope s ON s.platform = 'Instagram' AND s.sc = u."ext_p3_organic_post_id"
    WHERE u."platform" = 'meta' AND u."spend" > 0 AND u."date" <= '{{AS_OF}}'
    UNION ALL
    SELECT s.platform, s.psrk, u."date", u."spend"
    FROM DM_PAID_MEDIA.PUBLIC.PAID_MEDIA_UNIFIED u JOIN scope s ON s.platform = 'Tiktok' AND s.psrk = u."ext_p3_organic_post_id"
    WHERE u."platform" = 'tiktok' AND u."spend" > 0 AND u."date" <= '{{AS_OF}}')
  GROUP BY 1, 2
),
meta_tok AS (  -- [check] 11-character tokens in Meta ad names (an Instagram shortcode can sit there)
  SELECT a.AD_KEY, t.value::STRING AS tok
  FROM SNOWFLAKE_EDW.EDW.DIM_FACEBOOK_ADS__AD a, LATERAL FLATTEN(input => REGEXP_SUBSTR_ALL(a.AD_NAME, '[A-Za-z0-9_-]{11}')) t
),
meta_link AS (  -- [check] Meta ads that run the post: post key on the ad, or the shortcode in the ad name
  SELECT DISTINCT a.AD_KEY, s.psrk FROM SNOWFLAKE_EDW.EDW.DIM_FACEBOOK_ADS__AD a
  JOIN scope s ON s.platform = 'Instagram' AND s.psrk = a.POST_SCRAPER_REFERENCE_KEY
  UNION
  SELECT DISTINCT t.AD_KEY, s.psrk FROM meta_tok t JOIN scope s ON s.platform = 'Instagram' AND s.sc = t.tok
),
ad AS (  -- [check] linked ads with spend: first spend day
  SELECT 'Instagram' AS platform, l.psrk, MIN(f.DATE) AS first_spend, SUM(f.AD_SPEND) AS spend
  FROM meta_link l JOIN SNOWFLAKE_EDW.EDW.FACT_FACEBOOK_ADS__AD_PERFORMANCE f ON f.AD_KEY = l.AD_KEY
  WHERE f.AD_SPEND > 0 AND f.DATE <= '{{AS_OF}}'
  GROUP BY 1, 2
  UNION ALL
  SELECT 'Tiktok', s.psrk, MIN(f.DATE), SUM(f.SPEND)
  -- DIM_AD_ID, not AD_KEY: one Smart+ ad has many videos, and only the video with its own spend was boosted
  FROM SNOWFLAKE_EDW.EDW.DIM_TIKTOK_ADS__AD a JOIN SNOWFLAKE_EDW.EDW.FACT_TIKTOK_ADS__AD_PERFORMANCE f ON f.DIM_AD_ID = a.DIM_AD_ID
  JOIN scope s ON s.platform = 'Tiktok' AND s.psrk = a.TIKTOK_ITEM_ID
  WHERE f.SPEND > 0 AND f.DATE <= '{{AS_OF}}'
  GROUP BY 1, 2
),
optin_ts AS (  -- [check] Instagram reads with both public and opt-in views
  SELECT t.POST_SCRAPER_REFERENCE_KEY AS psrk, t.OBSERVATION_DATE AS od,
         DATEDIFF('day', t.PUBLISHED_DATETIME::DATE, t.OBSERVATION_DATE) AS age, t.VIEWS_PUBLIC AS v, t.VIEWS_PRIVATE AS vr
  FROM DM_BUSINESS_INTELLIGENCE.BI_REPORTING_APP.BIRA_FACT_ORGANIC__CAMPAIGN_POST_OBSERVATION_TIMESERIES t
  JOIN scope s ON s.platform = 'Instagram' AND s.psrk = t.POST_SCRAPER_REFERENCE_KEY
  WHERE t.POST_PLATFORM = 'Instagram' AND t.VIEWS_PRIVATE IS NOT NULL AND t.VIEWS_PUBLIC > 0 AND NOT t.IS_OBSERVATION_ESTIMATED_ONLY
    AND t.OBSERVATION_DATE >= t.PUBLISHED_DATETIME::DATE AND t.OBSERVATION_DATE <= '{{AS_OF}}'
),
optin_last AS (  -- [check]
  SELECT psrk, MAX_BY(vr, od) AS vr_last, MAX_BY(v, od) AS v_last, MAX(age) AS a_last FROM optin_ts GROUP BY 1
),
optin_run AS (  -- [check] start of the final run of reads with an unchanged opt-in count
  SELECT l.psrk, l.vr_last, l.v_last, l.a_last, COALESCE(MAX(IFF(t.vr <> l.vr_last, t.age, NULL)), -1) AS a_changed
  FROM optin_last l JOIN optin_ts t ON t.psrk = l.psrk GROUP BY 1, 2, 3, 4
),
optin AS (  -- [check] opt-in / public; if the opt-in count froze 7+ days while public grew 5%+, the ratio at the freeze
  SELECT r.psrk,
         IFF(r.a_last - MIN(t.age) >= 7 AND r.v_last / NULLIF(MIN_BY(t.v, t.age), 0) - 1 >= 0.05,
             r.vr_last / NULLIF(MIN_BY(t.v, t.age), 0), r.vr_last / NULLIF(r.v_last, 0)) AS optin_ratio, r.vr_last AS optin_count
  FROM optin_run r JOIN optin_ts t ON t.psrk = r.psrk AND t.age > r.a_changed
  GROUP BY r.psrk, r.vr_last, r.v_last, r.a_last
),
soc AS (  -- [check] SocAPI plays (latest read only: this table keeps no history, so the read can be after the as-of date)
  SELECT POST_SCRAPER_REFERENCE_KEY AS psrk, MAX(API_PLAY_COUNT_LATEST) AS api_total, MAX(API_IG_PLAY_COUNT_LATEST) AS api_ig,
         MAX(API_FB_PLAY_COUNT_LATEST) AS api_fb, MAX(POST_SOCAPI_IG_OBSERVATION_DATE_LATEST) AS soc_date
  FROM DM_BUSINESS_INTELLIGENCE.BI_REPORTING_APP.SOCAPI_IG_FACT_ORGANIC__CAMPAIGN_POST_OBSERVATION_PERFORMANCE
  WHERE POST_SCRAPER_REFERENCE_KEY IN (SELECT psrk FROM scope WHERE platform = 'Instagram')
  GROUP BY 1
),
chk AS (  -- [check] one row per checked post: evidence tier (same order as the detector), boost start, paid or not
  SELECT s.DIM_POST_ID,
    CASE WHEN tg.spend > 0 THEN 'CONFIRMED_PAID_TAG'
         WHEN ad.spend > 0 THEN 'CONFIRMED_AD_LINK'
         WHEN s.platform = 'Instagram' AND o.optin_ratio < 0.80 THEN 'MEASURED_OPTIN_GAP'
         WHEN s.platform = 'Instagram' AND (so.api_total - so.api_ig - COALESCE(so.api_fb, 0)) > 0.25 * NULLIF(so.api_ig, 0)
              -- a SocAPI read after the as-of date counts only if the post already had half of those Instagram plays by then
              AND (COALESCE(so.soc_date, '1900-01-01'::DATE) <= '{{AS_OF}}' OR la.views >= 0.5 * so.api_ig) THEN 'MEASURED_SOCAPI_GAP'
         WHEN s.paid_date IS NOT NULL THEN 'LOGGED_PAID_DATE_ONLY'
         ELSE 'NO_PAID_EVIDENCE' END AS chk_evidence,
    chk_evidence <> 'NO_PAID_EVIDENCE' AS chk_paid,
    NULLIF(LEAST(COALESCE(tg.first_spend, '9999-12-31'::DATE), COALESCE(ad.first_spend, '9999-12-31'::DATE),
                 COALESCE(s.paid_date, '9999-12-31'::DATE)), '9999-12-31'::DATE) AS chk_start,
    LEAST(COALESCE(tg.first_spend, ad.first_spend), COALESCE(ad.first_spend, tg.first_spend)) AS chk_ad_start,
    -- a SocAPI gap that was read after the as-of date: was it used (the rule above), or ignored?
    CASE WHEN s.platform = 'Instagram' AND so.soc_date > '{{AS_OF}}' AND (so.api_total - so.api_ig - COALESCE(so.api_fb, 0)) > 0.25 * NULLIF(so.api_ig, 0)
         THEN IFF(COALESCE(la.views >= 0.5 * so.api_ig, FALSE), 'USED', 'IGNORED') END AS chk_late_socapi,
    -- the creator's own count is the only reading that can rule a boost out: a play count with no gap misses about 2 of 3 large boosts.
    -- It often stops. Then it proves nothing about the views that came later, so it must still be 80% or more of the latest views
    IFF(s.platform = 'Instagram', COALESCE(la.creator_views, o.optin_count) / NULLIF(la.views, 0), NULL) AS chk_count_share,
    IFF(s.platform = 'Instagram', COALESCE(chk_count_share >= 0.80, FALSE), NULL) AS chk_measured,
    -- Meta plays that the BIRA view count does not hold. On these posts the "total views" is too low, and an organic share from it is too high
    IFF(s.platform = 'Instagram' AND COALESCE(so.soc_date, '1900-01-01'::DATE) <= '{{AS_OF}}' AND (so.api_total - so.api_ig - COALESCE(so.api_fb, 0)) > 0.25 * NULLIF(so.api_ig, 0),
        GREATEST(0, so.api_total - GREATEST(COALESCE(la.views, 0), so.api_ig + COALESCE(so.api_fb, 0))), 0) AS chk_missing_plays,
    NULL::VARCHAR AS chk_action,
    'evidence query, ads to {{AS_OF}}' AS chk_source
  FROM scope s
  LEFT JOIN tag tg ON tg.platform = s.platform AND tg.psrk = s.psrk
  LEFT JOIN ad ON ad.platform = s.platform AND ad.psrk = s.psrk
  LEFT JOIN optin o ON s.platform = 'Instagram' AND o.psrk = s.psrk
  LEFT JOIN soc so ON s.platform = 'Instagram' AND so.psrk = s.psrk
  LEFT JOIN latest la ON la.DIM_POST_ID = s.DIM_POST_ID
),
-- [mode E end]
pre_chk AS (  -- [check] newest read before the boost start that the check found
  SELECT ts.* FROM ts JOIN chk c ON c.DIM_POST_ID = ts.DIM_POST_ID JOIN base b ON b.DIM_POST_ID = ts.DIM_POST_ID
  WHERE c.chk_paid AND c.chk_start IS NOT NULL
    AND ts.views > 0 AND ts.OBSERVATION_DATE >= b.pub_date AND ts.OBSERVATION_DATE < c.chk_start AND ts.OBSERVATION_DATE <= '{{AS_OF}}'
  QUALIFY ROW_NUMBER() OVER (PARTITION BY ts.DIM_POST_ID ORDER BY ts.OBSERVATION_DATE DESC) = 1
),
week_one AS (  -- [check] newest read of day 3 to 7, to see a late jump in views
  SELECT ts.DIM_POST_ID, ts.views FROM ts JOIN base b ON b.DIM_POST_ID = ts.DIM_POST_ID
  WHERE ts.views > 0 AND ts.OBSERVATION_DATE <= '{{AS_OF}}' AND ts.OBSERVATION_DATE BETWEEN DATEADD(day, 3, b.pub_date) AND DATEADD(day, 7, b.pub_date)
  QUALIFY ROW_NUMBER() OVER (PARTITION BY ts.DIM_POST_ID ORDER BY ts.OBSERVATION_DATE DESC) = 1
),
steps AS (  -- [check] each daily read beside the highest read before it, from day 1, to see a sudden jump in views. Not the read just before it: one bad low read then looks like a jump
  SELECT ts.DIM_POST_ID, ts.OBSERVATION_DATE AS od, ts.views, MAX(ts.views) OVER (PARTITION BY ts.DIM_POST_ID ORDER BY ts.OBSERVATION_DATE ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS views_before,
    LAG(ts.OBSERVATION_DATE) OVER (PARTITION BY ts.DIM_POST_ID ORDER BY ts.OBSERVATION_DATE) AS od_before
  FROM ts JOIN base b ON b.DIM_POST_ID = ts.DIM_POST_ID
  WHERE ts.views > 0 AND ts.OBSERVATION_DATE BETWEEN DATEADD(day, 1, b.pub_date) AND '{{AS_OF}}'
),
basis AS (
  SELECT b.DIM_POST_ID, b.POST_PLATFORM, b.POST_TYPE, b.POST_URL, b.CHANNEL_HANDLE, b.CREATOR_NAME, b.CAMPAIGN_KEY,
    b.CAMPAIGN_POST_PAYOUT_STRUCTURE, b.CAMPAIGN_POST_PRODUCT_NAME, b.CAMPAIGN_POST_CONTENT_PILLAR, b.pub_date,
    b.POST_PREBOOST_SELECTION_TYPE, b.VIEWS_PREBOOST_SOURCE, b.CHANNEL_FOLLOWERS_PREBOOST_OWNER, b.CHANNEL_FOLLOWERS_LATEST_OWNER,
    b.VIEWS_PREBOOST, b.LIKES_PREBOOST, b.COMMENTS_PREBOOST, b.SAVES_PREBOOST, b.SHARES_PREBOOST,
    COALESCE(c.chk_evidence, IFF(b.POST_PLATFORM IN ('Instagram', 'Tiktok'), 'NOT_IN_TABLE', 'NOT_CHECKED')) AS paid_check, c.chk_start AS paid_check_start, c.chk_action AS paid_check_action,  -- [check]
    c.chk_source AS paid_check_source, c.chk_measured AS paid_check_measured, c.chk_count_share AS creator_count_share, c.chk_late_socapi AS paid_check_late_socapi, c.chk_ad_start AS paid_check_ad_start, COALESCE(c.chk_missing_plays, 0) AS ad_plays_not_in_views, COALESCE(b.POST_PAID_ACTIVITY_DATE <= '{{AS_OF}}', FALSE) AS bira_logged, IFF(b.POST_PAID_ACTIVITY_DATE > '{{AS_OF}}', b.POST_PAID_ACTIVITY_DATE, NULL) AS later_paid_date,  -- [check] a paid date after the as-of date does not count, but the reader must see it
    GREATEST(COALESCE(b.CHANNEL_FOLLOWERS_LATEST_OWNER, 0), COALESCE(b.CHANNEL_FOLLOWERS_LATEST_COMBINED, 0)) AS followers_check, b.POST_OBSERVATION_DATE_PREBOOST AS preboost_date,  -- [check]
    CASE WHEN b.POST_PREBOOST_SELECTION_TYPE = 'LATEST_BEFORE_BOOST' THEN 'Observed pre-boost'  -- [check] bira_basis: the 12.1 answer, to show what moved
         WHEN b.POST_PREBOOST_SELECTION_TYPE IN ('NO_PRE_BOOST_OBSERVATION','PUBLISH_DAY_NO_TRUE_ORGANIC_READ') THEN 'Day-one estimate'  -- [check]
         WHEN b.POST_URL IN ({{PAID_MATCH_URLS}}) THEN 'Day-one proxy' ELSE 'No identified paid evidence' END AS bira_basis,  -- [check]
    CASE WHEN b.POST_PREBOOST_SELECTION_TYPE = 'LATEST_BEFORE_BOOST'
          -- [check] do not use the BIRA pre-boost read if the read or the paid date is after the as-of date, or if the read is after the first ad spend day
          AND NOT ({{CHECK_ON}} AND COALESCE(b.POST_PAID_ACTIVITY_DATE > '{{AS_OF}}' OR b.POST_OBSERVATION_DATE_PREBOOST > '{{AS_OF}}' OR c.chk_ad_start < b.POST_OBSERVATION_DATE_PREBOOST, FALSE))  -- [check]
          THEN 'Observed pre-boost'
         WHEN b.POST_PREBOOST_SELECTION_TYPE IN ('NO_PRE_BOOST_OBSERVATION','PUBLISH_DAY_NO_TRUE_ORGANIC_READ')
          AND NOT ({{CHECK_ON}} AND COALESCE(b.POST_PAID_ACTIVITY_DATE > '{{AS_OF}}', FALSE))  -- [check]
          THEN 'Day-one estimate'
         WHEN b.POST_URL IN ({{PAID_MATCH_URLS}}) THEN 'Day-one proxy'
         WHEN {{CHECK_ON}} AND COALESCE(c.chk_paid, FALSE) AND pc.DIM_POST_ID IS NOT NULL THEN 'Observed pre-boost (check)'  -- [check]
         WHEN {{CHECK_ON}} AND COALESCE(c.chk_paid, FALSE) THEN 'Day-one proxy (check)'  -- [check]
         ELSE 'No identified paid evidence' END AS read_basis
  FROM base b
  LEFT JOIN chk c ON c.DIM_POST_ID = b.DIM_POST_ID  -- [check]
  LEFT JOIN pre_chk pc ON pc.DIM_POST_ID = b.DIM_POST_ID  -- [check]
),
spine AS (
  SELECT s.*, l.OBSERVATION_DATE AS latest_date, l.views AS latest_views, d.views AS dayone_views, w.views AS week_one_views, l.likes AS latest_likes,  -- [check] to show what the check moved
    CASE s.read_basis WHEN 'Observed pre-boost' THEN s.preboost_date WHEN 'No identified paid evidence' THEN l.OBSERVATION_DATE WHEN 'Observed pre-boost (check)' THEN pc.OBSERVATION_DATE ELSE d.OBSERVATION_DATE END AS sel_date,  -- [check]
    CASE s.bira_basis WHEN 'Observed pre-boost' THEN s.VIEWS_PREBOOST WHEN 'No identified paid evidence' THEN l.views ELSE d0.views END AS bira_views,  -- [check]
    CASE s.read_basis WHEN 'Observed pre-boost' THEN s.VIEWS_PREBOOST WHEN 'No identified paid evidence' THEN l.views WHEN 'Observed pre-boost (check)' THEN pc.views ELSE d.views END AS sel_views,
    CASE s.read_basis WHEN 'Observed pre-boost' THEN s.LIKES_PREBOOST WHEN 'No identified paid evidence' THEN l.likes WHEN 'Observed pre-boost (check)' THEN pc.likes ELSE d.likes END AS sel_likes,
    CASE s.read_basis WHEN 'Observed pre-boost' THEN s.COMMENTS_PREBOOST WHEN 'No identified paid evidence' THEN l.comments WHEN 'Observed pre-boost (check)' THEN pc.comments ELSE d.comments END AS sel_comments,
    CASE s.read_basis WHEN 'Observed pre-boost' THEN s.SAVES_PREBOOST WHEN 'No identified paid evidence' THEN l.saves WHEN 'Observed pre-boost (check)' THEN pc.saves ELSE d.saves END AS sel_saves,
    CASE s.read_basis WHEN 'Observed pre-boost' THEN s.SHARES_PREBOOST WHEN 'No identified paid evidence' THEN l.shares WHEN 'Observed pre-boost (check)' THEN pc.shares ELSE d.shares END AS sel_shares
  FROM basis s
  LEFT JOIN latest l ON l.DIM_POST_ID = s.DIM_POST_ID
  LEFT JOIN dayone d0 ON d0.DIM_POST_ID = s.DIM_POST_ID  -- [check] the 12.1 day-one read, to show what moved
  LEFT JOIN dayone d ON d.DIM_POST_ID = s.DIM_POST_ID
    AND NOT ({{CHECK_ON}} AND COALESCE(d.OBSERVATION_DATE > '{{AS_OF}}', FALSE))  -- [check] no day-one read from after the as-of date
  LEFT JOIN pre_chk pc ON pc.DIM_POST_ID = s.DIM_POST_ID  -- [check]
  LEFT JOIN week_one w ON w.DIM_POST_ID = s.DIM_POST_ID  -- [check]
),
jumps AS (  -- [check] largest jump up to the read in use: two reads 1 or 2 days apart, 100 views or more before it, 10,000 or more added
  SELECT s.DIM_POST_ID, j.views / j.views_before AS largest_jump, j.od AS largest_jump_date
  FROM spine s JOIN steps j ON j.DIM_POST_ID = s.DIM_POST_ID AND j.od <= s.sel_date
  WHERE DATEDIFF('day', j.od_before, j.od) <= 2 AND j.views_before >= 100 AND j.views - j.views_before >= 10000
  QUALIFY ROW_NUMBER() OVER (PARTITION BY s.DIM_POST_ID ORDER BY largest_jump DESC, j.od) = 1
),
own AS (  -- [check] the creator's own count of each day
  SELECT DIM_POST_ID, OBSERVATION_DATE AS od, MAX(creator_views) AS creator_views FROM ts WHERE creator_views > 0 GROUP BY 1, 2
),
calc AS (
  SELECT spine.*, jumps.largest_jump, jumps.largest_jump_date,  -- [check]
    IFF(COALESCE(sel_likes, sel_comments, sel_saves, sel_shares) IS NULL, NULL,
        COALESCE(sel_likes,0) + COALESCE(sel_comments,0) + COALESCE(sel_saves,0) + COALESCE(sel_shares,0)) AS sel_eng,
    CASE WHEN read_basis <> 'No identified paid evidence' AND sel_views IS NULL THEN 'Early measurement gap'
         WHEN read_basis IN ('Day-one estimate','Day-one proxy','Day-one proxy (check)') THEN 'Day-one proxy (may include paid)'  -- [check] adds 'Day-one proxy (check)'
         WHEN read_basis = 'Observed pre-boost (check)' THEN 'Observed pre-boost'  -- [check]
         ELSE read_basis END AS read_group,
    -- [check] Hidden likes: Instagram then gives no count, or exactly 3. Such a post has no usable engagement rate
    COALESCE(POST_PLATFORM = 'Instagram' AND sel_views >= 1000 AND (sel_likes IS NULL OR sel_likes = 3), FALSE) AS likes_hidden,
    -- [check] Four signs of a boost with no record, on the read that the pull uses as organic. Flags for an analyst, not a move
    read_basis IN ('No identified paid evidence', 'Observed pre-boost', 'Observed pre-boost (check)') AS uses_organic_read,
    COALESCE(uses_organic_read AND POST_PLATFORM = 'Tiktok' AND sel_views >= 5 * NULLIF(followers_check, 0), FALSE) AS reach_flag,
    COALESCE(uses_organic_read AND sel_views >= 10000 AND sel_likes IS NOT NULL AND NOT likes_hidden
      AND sel_eng / NULLIF(sel_views, 0) < CASE POST_PLATFORM WHEN 'Instagram' THEN 0.001 WHEN 'Tiktok' THEN 0.003 END, FALSE) AS er_flag,
    -- [check] Growth since week one: the read in use / the newest read of day 3 to 7. 10 times or more is a flag, 5 times is a reason to look.
    -- Not a flag if the creator's own count shows that the read holds organic views only (Instagram): the latest read, or the read before the boost
    COALESCE((read_basis = 'No identified paid evidence' AND paid_check_measured)
      OR (read_basis IN ('Observed pre-boost', 'Observed pre-boost (check)') AND POST_PLATFORM = 'Instagram' AND own.creator_views >= 0.80 * sel_views), FALSE) AS proven_organic,
    IFF(sel_date > DATEADD(day, 7, pub_date), sel_views / NULLIF(week_one_views, 0), NULL) AS late_growth,
    COALESCE(uses_organic_read AND POST_PLATFORM IN ('Instagram', 'Tiktok') AND sel_views >= 10000 AND late_growth >= 10 AND NOT proven_organic, FALSE) AS jump_flag,
    -- [check] A sudden jump: from one daily read to the next, 10 times the highest views so far. Instagram only (TikTok: 5 times is a reason to look), and not if the creator's own count rules a boost out
    COALESCE(uses_organic_read AND POST_PLATFORM = 'Instagram' AND sel_views >= 10000 AND largest_jump >= 10
      AND NOT proven_organic, FALSE) AS sudden_flag,
    reach_flag OR er_flag OR jump_flag OR sudden_flag AS flagged,
    -- [check] unproven = checked, no paid record, no flag, and no creator count that covers the views
    POST_PLATFORM IN ('Instagram', 'Tiktok') AND read_basis = 'No identified paid evidence' AND paid_check NOT IN ('NOT_CHECKED', 'NOT_IN_TABLE')
      AND NOT flagged AND NOT proven_organic AS unproven,
    -- [check] look_first = no flag, but a jump or hidden likes (in the newest read too). Also a pre-boost read: a jump there means that the paid date can be too late
    COALESCE(uses_organic_read AND NOT flagged AND NOT proven_organic AND (unproven OR read_basis <> 'No identified paid evidence')
      AND POST_PLATFORM IN ('Instagram', 'Tiktok') AND sel_views >= 10000, FALSE) AS can_look,
    COALESCE(can_look AND (late_growth >= 5 OR (POST_PLATFORM = 'Tiktok' AND largest_jump >= 5)), FALSE) AS look_jump,
    look_jump OR COALESCE(can_look AND likes_hidden AND (latest_likes IS NULL OR latest_likes = 3), FALSE) AS look_first,
    -- [check] in_quote = the posts of the number to quote: checked for paid, no flag and no jump
    POST_PLATFORM IN ('Instagram', 'Tiktok') AND NOT (read_basis = 'No identified paid evidence' AND paid_check IN ('NOT_CHECKED', 'NOT_IN_TABLE')) AS checked,
    checked AND NOT flagged AND NOT look_jump AS in_quote,
    -- [check] unsure_start = a read before the boost, but only the BIRA paid date says when the boost started, and that date can be too late
    read_basis IN ('Observed pre-boost', 'Observed pre-boost (check)') AND paid_check_ad_start IS NULL AND in_quote AND NOT proven_organic AS unsure_start,
    -- [check] one_sign = boosted, but only Meta's play count says so: no ad, no paid date, no creator count
    COALESCE(read_basis <> 'No identified paid evidence' AND paid_check = 'MEASURED_SOCAPI_GAP' AND NOT bira_logged AND in_quote, FALSE) AS one_sign,
    -- [check] early_boost = boosted, and there is no read from day 2 or later before the boost
    COALESCE(read_basis <> 'No identified paid evidence' AND (NOT uses_organic_read OR sel_date <= DATEADD(day, 1, pub_date)), FALSE) AS early_boost
  FROM spine LEFT JOIN jumps ON jumps.DIM_POST_ID = spine.DIM_POST_ID
  LEFT JOIN own ON own.DIM_POST_ID = spine.DIM_POST_ID AND own.od = spine.sel_date
)
-- Block B: SELECT * FROM calc ORDER BY pub_date, POST_URL
-- Check summary (QA), flagged posts and benchmark pool: scripts/fill_sql.py --output check_summary | flags | benchmark.
-- Block C: one rollup. Swap read_group for another column or expression in both places.
SELECT read_group, COUNT(*) AS posts, COUNT_IF(sel_views IS NOT NULL) AS with_views, SUM(sel_views) AS views,
  COUNT_IF(sel_eng IS NOT NULL) AS with_eng, SUM(sel_eng) AS eng,
  COUNT_IF(sel_views > 0 AND sel_eng IS NOT NULL) AS er_posts,
  SUM(IFF(sel_views > 0 AND sel_eng IS NOT NULL, sel_eng, 0)) AS er_eng,
  SUM(IFF(sel_views > 0 AND sel_eng IS NOT NULL, sel_views, 0)) AS er_views,
  ROUND(MEDIAN(sel_views), 1) AS median_views
FROM calc GROUP BY ROLLUP(read_group) ORDER BY 1
