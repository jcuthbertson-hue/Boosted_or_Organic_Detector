chk AS (  -- [check] Mode T: the detector table. It holds today's call only (no as-of history).
  SELECT b.DIM_POST_ID,
    CASE WHEN p.PAID_STATUS = 'PAID_PREDICTED' THEN 'MODEL_PREDICTED'
         WHEN p.PAID_STATUS = 'NOT_SCORED' THEN 'NOT_SCORED'
         ELSE p.BOOST_EVIDENCE END AS chk_evidence,
    COALESCE(p.IS_PAID, FALSE) AS chk_paid,
    IFF(p.BOOST_EVIDENCE <> 'NO_PAID_EVIDENCE', p.BOOST_START_DATE, NULL) AS chk_start,  -- never the detected start
    p.REPORTING_ACTION AS chk_action,
    'detector table, run ' || p.RUN_DATE::VARCHAR AS chk_source
  FROM base b
  JOIN {{CHECK_TABLE}} p ON p.POST_PLATFORM = b.POST_PLATFORM AND p.POST_SCRAPER_REFERENCE_KEY = b.POST_SCRAPER_REFERENCE_KEY
  WHERE b.POST_PLATFORM IN ('Instagram', 'Tiktok')
),
