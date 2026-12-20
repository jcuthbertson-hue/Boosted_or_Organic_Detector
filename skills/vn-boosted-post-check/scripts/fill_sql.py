#!/usr/bin/env python3
"""Fill references/spine_with_check.sql for one pull and print one Snowflake statement.

The Snowflake MCP runs one statement with no SET variables, so the placeholders are replaced as text here.
Examples:
  python3 scripts/fill_sql.py --keys 111,222 --tz America/New_York --start 2026-10-01 --end 2026-12-31 \
      --as-of 2027-01-15 --output check_summary
  python3 scripts/fill_sql.py ... --mode T --table MY_DB.MY_SCHEMA.PAID_CLASSIFICATION__POST --output benchmark
Outputs:
  rollup         block C rollup by read_group (the default; same shape as vn-bira-standard-data-pull 12.1)
  posts          block B: one row per post, with paid_check, paid_check_start, paid_check_action, latest_views
  check_summary  what the check moved: platform x paid_check x read_basis, posts, latest and selected views,
                 and the reach flags (posts, latest views, day-one views)
  reach_flags    one row per flagged TikTok post: still "No identified paid evidence", latest views >= 5x followers;
                 with its ER and the median ER of the same account's other unflagged posts with no paid evidence
  benchmark      block C rollup of the organic benchmark pool only (boosted and reach-flagged posts removed;
                 Mode T: KEEP only)
--check off gives the 12.1 result (use it for the reproduction test); --check on is the default.
"""
import argparse, datetime, pathlib, re, sys

HERE = pathlib.Path(__file__).resolve().parent.parent / "references"
ROLLUP_HEAD = "SELECT read_group, COUNT(*) AS posts"
OUTPUTS = {
    "posts": "SELECT * FROM calc ORDER BY pub_date, POST_URL",
    "check_summary": ("SELECT POST_PLATFORM, paid_check, read_basis, read_group, COUNT(*) AS posts, "
                      "SUM(latest_views) AS latest_views, SUM(sel_views) AS selected_views, "
                      "COUNT_IF(reach_flag) AS reach_flag_posts, SUM(IFF(reach_flag, latest_views, 0)) AS reach_flag_latest_views, "
                      "SUM(IFF(reach_flag, dayone_views, 0)) AS reach_flag_dayone_views\n"
                      "FROM calc GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3, 4"),
    # Second signal for an analyst (no cut-off): paid views get few engagements, so compare the flagged post's ER with
    # the median ER of the same account's other posts in the pull that have no paid evidence and no flag.
    "reach_flags": (", acct AS (\n"
                    "  SELECT POST_PLATFORM AS acct_platform, CHANNEL_HANDLE AS acct_handle, COUNT(*) AS account_posts,\n"
                    "    MEDIAN(sel_eng / sel_views) AS account_er\n"
                    "  FROM calc WHERE read_group = 'No identified paid evidence' AND NOT reach_flag AND sel_views > 0 AND sel_eng IS NOT NULL\n"
                    "  GROUP BY 1, 2\n"
                    ")\n"
                    "SELECT POST_PLATFORM, POST_URL, CHANNEL_HANDLE, pub_date, latest_views, followers_check AS followers, "
                    "ROUND(latest_views / NULLIF(followers_check, 0), 1) AS views_per_follower, dayone_views, sel_eng,\n"
                    "  ROUND(100 * sel_eng / NULLIF(sel_views, 0), 2) AS er_pct, ROUND(100 * a.account_er, 2) AS account_median_er_pct, "
                    "a.account_posts\n"
                    "FROM calc LEFT JOIN acct a ON a.acct_platform = calc.POST_PLATFORM AND a.acct_handle = calc.CHANNEL_HANDLE\n"
                    "WHERE reach_flag ORDER BY latest_views DESC"),
}


def date(s):
    datetime.date.fromisoformat(s)
    return s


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
    a.add_argument("--output", choices=["rollup", "posts", "check_summary", "reach_flags", "benchmark"], default="rollup")
    o = a.parse_args(argv)

    keys = [k.strip() for k in o.keys.split(",") if k.strip()]
    if not keys or not all(k.isdigit() for k in keys):
        a.error("--keys must be numbers")
    if not re.fullmatch(r"[A-Za-z_]+(/[A-Za-z0-9_+-]+)*", o.tz):
        a.error("--tz must be an IANA name such as America/Los_Angeles")
    if o.start > o.end:
        a.error("--start is after --end")
    urls = []
    if o.urls_file:
        urls = [u.strip() for u in pathlib.Path(o.urls_file).read_text().splitlines() if u.strip()]
    url_sql = ", ".join("'" + u.replace("'", "''") + "'" for u in urls) or "''"

    sql = (HERE / "spine_with_check.sql").read_text()
    if o.mode == "T":
        if not o.table or not re.fullmatch(r"[A-Za-z0-9_$\"]+(\.[A-Za-z0-9_$\"]+){2}", o.table):
            a.error("--mode T needs --table DB.SCHEMA.PAID_CLASSIFICATION__POST")
        i, j = sql.index("-- [mode E start]"), sql.index("-- [mode E end]")
        j = sql.index("\n", j) + 1
        sql = sql[:i] + (HERE / "mode_t_chk.sql").read_text().replace("{{CHECK_TABLE}}", o.table) + sql[j:]
    if o.check == "off":
        sql = sql.replace("COALESCE(c.chk_paid, FALSE)", "FALSE")

    head = sql.index(ROLLUP_HEAD)
    if o.output in OUTPUTS:
        sql = sql[:head] + OUTPUTS[o.output]
    elif o.output == "benchmark":
        sql = sql.replace("FROM calc GROUP BY ROLLUP(read_group)",
                          "FROM calc WHERE read_group = 'No identified paid evidence' "
                          "AND COALESCE(paid_check_action, 'KEEP') = 'KEEP' AND NOT reach_flag\nGROUP BY ROLLUP(read_group)")

    sql = (sql.replace("{{CAMPAIGN_KEYS}}", ", ".join(keys)).replace("{{TZ}}", o.tz)
              .replace("{{WIN_START}}", o.start).replace("{{WIN_END}}", o.end)
              .replace("{{AS_OF}}", o.as_of).replace("{{PAID_MATCH_URLS}}", url_sql))
    left = re.findall(r"\{\{[A-Z_]+\}\}", sql)
    if left:
        sys.exit(f"placeholders left: {sorted(set(left))}")
    # drop full-line comments: the MCP runs the text as is, and shorter is easier to read in a query log
    sql = "\n".join(re.sub(r"\s+-- \[check\].*$", "", l) for l in sql.splitlines() if not l.lstrip().startswith("--"))
    print(sql.strip())


if __name__ == "__main__":
    main()
