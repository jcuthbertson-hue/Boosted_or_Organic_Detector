-- Watch time of TikTok posts, for the watch-time check of false alarms (docs/IMPROVEMENT_PLAN.md, rule written first).
-- Read only. One line per post: psrk|average view duration (s)|video length (s)|sources. Median over sources at the
-- latest observation; posts with either value missing or 0 are left out. Save as data/fresh2/watch_time.psv (private).
WITH w AS (
    SELECT POST_SCRAPER_REFERENCE_KEY AS psrk,
           MEDIAN(AVERAGE_VIEW_DURATION) AS avd,
           MEDIAN(POST_VIDEO_DURATION)   AS len,
           COUNT(DISTINCT DATA_SOURCE_CODE) AS sources
    FROM DM_BUSINESS_INTELLIGENCE.PUBLIC.RPT_ORGANIC__CUMULATIVE_DATA
    WHERE PLATFORM ILIKE 'tiktok' AND IS_LATEST_OBSERVATION
      AND PUBLISHED_DATETIME::DATE BETWEEN '2026-09-25' AND '2026-12-19'
      AND AVERAGE_VIEW_DURATION > 0 AND POST_VIDEO_DURATION > 0
    GROUP BY 1
)
SELECT ROW_NUMBER() OVER (ORDER BY psrk) AS rn, psrk || '|' || avd || '|' || len || '|' || sources AS s
FROM w
ORDER BY rn
