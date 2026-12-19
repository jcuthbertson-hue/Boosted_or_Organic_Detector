-- Can ads that our link misses explain the TikTok false alarms of one client? (read only; results/unlinked_ads_check_*.json)
--
-- Our TikTok label links an ad to a post by DIM_TIKTOK_ADS__AD.TIKTOK_ITEM_ID = post id (sql/11). Two kinds of ads
-- escape that link: Spark ads on an item that is not in the campaign mart, and ads with no item id at all
-- (Smart+ creatives). This file splits one ad account's spend into those groups and tests, by creator name, whether
-- the unlinked ads touch the posts the model wrongly called paid.
--
-- Set the two keys before you run it. They are NOT stored in this public repo.
--   $advertiser_key = the client's TikTok ADVERTISER_KEY
--   $client_key     = the client key used by the model data: ABS(HASH(CAMPAIGN_ORGANIZATION)) % 1000000 (sql/11)
-- Ad-name convention seen in this account: "<8-digit code>_<creator name>_VID_CRE_..." = creator video,
-- "..._VID_STC_..." = brand-made (studio) video. Creator match = first word of the ad's creator name equals the first
-- word of the post's CREATOR_NAME (on linked ads this agrees for 83% of ads with a creator name).
SET advertiser_key = 0;
SET client_key = 0;
SET win_from = '2026-09-25';
SET win_to = '2026-12-18';

-- Query 1: spend split by link group and video kind (the repo keeps shares only).
WITH allmart AS (SELECT DISTINCT POST_SCRAPER_REFERENCE_KEY psrk
                 FROM DM_BUSINESS_INTELLIGENCE.BI_REPORTING_APP.BIRA_MART_ORGANIC__CAMPAIGN_POST_PERFORMANCE
                 WHERE POST_PLATFORM = 'Tiktok'),
ads AS (
  SELECT f.AD_KEY, ANY_VALUE(d.TIKTOK_ITEM_ID) item, ANY_VALUE(f.AD_NAME) ad, ANY_VALUE(f.SMART_PLUS_CREATIVE_NAME) spc,
         SUM(f.SPEND) spend, MIN(IFF(f.SPEND > 0, f.DATE, NULL)) fs
  FROM SNOWFLAKE_EDW.EDW.FACT_TIKTOK_ADS__AD_PERFORMANCE f
  LEFT JOIN SNOWFLAKE_EDW.EDW.DIM_TIKTOK_ADS__AD d ON d.AD_KEY = f.AD_KEY
  WHERE f.ADVERTISER_KEY = $advertiser_key AND f.DATE BETWEEN $win_from AND $win_to
  GROUP BY 1 HAVING SUM(f.SPEND) > 0)
SELECT IFF(item IS NULL, 'no_item_id', IFF(item IN (SELECT psrk FROM allmart), 'item_in_mart', 'item_not_in_mart')) link_group,
       IFF(COALESCE(ad, '') || COALESCE(spc, '') ILIKE '%VID_CRE%', 'creator',
           IFF(COALESCE(ad, '') || COALESCE(spc, '') ILIKE '%VID_STC%', 'brand_made', 'other')) kind,
       COUNT(*) ads, COUNT(DISTINCT item) items, SUM(spend) spend, MIN(fs) first_spend, MAX(fs) last_first_spend
FROM ads GROUP BY 1, 2 ORDER BY 1, 2;

-- Query 2: per post of the client, does any unlinked ad carry the same creator? (row-level: keep the output private,
-- join it to the model's false-alarm / organic / paid groups locally, and store only counts.)
WITH allmart AS (SELECT DISTINCT POST_SCRAPER_REFERENCE_KEY psrk
                 FROM DM_BUSINESS_INTELLIGENCE.BI_REPORTING_APP.BIRA_MART_ORGANIC__CAMPAIGN_POST_PERFORMANCE
                 WHERE POST_PLATFORM = 'Tiktok'),
cp AS (
  SELECT POST_SCRAPER_REFERENCE_KEY psrk, MIN(POST_PUBLISHED_AT)::DATE pub,
         LOWER(REGEXP_SUBSTR(ANY_VALUE(CREATOR_NAME), '[A-Za-z]+')) c1
  FROM DM_BUSINESS_INTELLIGENCE.BI_REPORTING_APP.BIRA_MART_ORGANIC__CAMPAIGN_POST_PERFORMANCE
  WHERE POST_PLATFORM = 'Tiktok' AND POST_TYPE <> 'STORY' AND ABS(HASH(CAMPAIGN_ORGANIZATION)) % 1000000 = $client_key
  GROUP BY 1 HAVING MIN(POST_PUBLISHED_AT) >= $win_from),
ads AS (
  SELECT f.AD_KEY, ANY_VALUE(d.TIKTOK_ITEM_ID) item, ANY_VALUE(f.AD_NAME) ad, ANY_VALUE(f.SMART_PLUS_CREATIVE_NAME) spc,
         MIN(IFF(f.SPEND > 0, f.DATE, NULL)) fs
  FROM SNOWFLAKE_EDW.EDW.FACT_TIKTOK_ADS__AD_PERFORMANCE f
  LEFT JOIN SNOWFLAKE_EDW.EDW.DIM_TIKTOK_ADS__AD d ON d.AD_KEY = f.AD_KEY
  WHERE f.ADVERTISER_KEY = $advertiser_key AND f.DATE BETWEEN $win_from AND $win_to
  GROUP BY 1 HAVING SUM(f.SPEND) > 0),
un AS (
  SELECT IFF(item IS NULL, 'no_item_id', 'item_not_in_mart') k, fs,
         LOWER(REGEXP_SUBSTR(COALESCE(REGEXP_SUBSTR(ad, '(^|_)[0-9]{8}_([^_]+)_VID_CRE', 1, 1, 'e', 2),
                                      REGEXP_SUBSTR(spc, '(^|_)[0-9]{8}_([^_]+)_VID_CRE', 1, 1, 'e', 2)), '[A-Za-z]+')) a1
  FROM ads WHERE item IS NULL OR item NOT IN (SELECT psrk FROM allmart))
SELECT cp.psrk, cp.pub,
       MIN(IFF(un.k = 'item_not_in_mart', un.fs, NULL)) not_in_mart_first,
       MIN(IFF(un.k = 'no_item_id', un.fs, NULL)) no_item_first,
       MIN(IFF(DATEDIFF('day', cp.pub, un.fs) BETWEEN -3 AND 28, un.fs, NULL)) first_in_label_window
FROM cp JOIN un ON un.a1 = cp.c1 AND un.a1 IS NOT NULL
GROUP BY 1, 2 ORDER BY 2;
