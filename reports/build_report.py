"""Build reports/boost_report.html: one short page. What is hidden in organic numbers, what to do, how sure we are.

Reads aggregate result files only (no row-level data, no client or person names). Every number on the page comes from a file
in results/; the list "Where the numbers come from" on the page names them.
Run from repo root:  python3 -m reports.build_report
"""
import html
import json
import os

OUT = "reports/boost_report.html"
PLUGIN_LIVE = False   # False while the plugin library of the organization does not have version 1.1.0 yet
REPO = "https://github.com/jcuthbertson-hue/boosted_or_organic_detector/tree/claude/funny-franklin-5w06tt"
PF = [("Instagram", "Instagram"), ("Tiktok", "TikTok")]
FILES = dict(H="hidden_boosts_2026-12-22", S="pipeline_run_summary", R="reconciliation",
             M="fresh2_eval_day30_all", F="false_alarms_v2_3_day30", W="watch_time_check_2026-12-19", Q="vn_boost_equation", P="predict_missing", U="sudden_jump_flag_2026-12-23", K="creator_count_stopped_2026-12-23", G="organic_estimate_as_given_2026-12-23", L="missing_ad_plays_2026-12-23")


def esc(s):
    return html.escape(str(s), quote=True)


def pct(x, d=0):
    return f"{100 * x:.{d}f}%"


def src(text):
    return f'<p class="src">{text}</p>'


def bar(label, value, cls, note="", top=1.0, val=None):
    return (f'<div class="bar"><span class="bl">{label}</span><span class="bt"><i class="{cls}" style="width:{min(100, 100 * value / top):.1f}%"></i></span>'
            f'<b>{val or pct(value)}</b>{f"<small>{note}</small>" if note else ""}</div>')


# ---------------------------------------------------------------- sections
def hero(D):
    H, K = D["H"]["platforms"], D["K"]["no_proof"]
    rows = "".join(f'<div class="pair"><h3>{lab}</h3>{bar("of the posts", H[p]["share_of_posts"], "n")}{bar("of the views", H[p]["share_of_latest_views"], "paid")}</div>'
                   for p, lab in PF)
    total = sum(H[p]["posts_no_paid_date"] for p, _ in PF)
    return f"""<header class="hero"><div class="lead"><p class="name">Paid vs organic</p>
<h1>Boosted posts hide in our organic numbers</h1>
<p>BIRA, our post database, counts a post as organic when nobody logged a paid date. We checked {total:,} of these posts. A few have paid evidence, and they hold a large part of the views.</p>
<p class="do"><b>What to do:</b> run the boosted-post check before an organic number goes out. {"It is part of the standard BIRA data pull." if PLUGIN_LIVE else "It is part of the new version of the standard BIRA data pull (1.1.0), which is ready to share."}</p>
<p><b>Not proven:</b> a post with no paid evidence can still be boosted. We cannot rule it out for {round(10 * K["share_of_posts"])} of 10 such Instagram posts, or for any on TikTok.</p></div>
<div class="fig"><p class="cap">Posts with no paid date that have paid evidence</p>{rows}
{src("Paid evidence = an ad record, or a view count that shows paid plays. All clients, posts published Sep 25 to Dec 18, 2026, read Dec 22, 2026.")}</div></header>"""


def state(D):
    live = ("ok", "Works today") if PLUGIN_LIVE else ("part", "Tested, not in the library yet")
    items = [(*live, "Boosted-post check", "For a boosted post, it uses the views from before the boost. It also lists posts that look boosted but have no record."),
             ("ok", "Works with an ad record", "Organic estimate for a total", "For 10 or more boosted Instagram posts. It is rough when we know only a logged paid date."),
             ("part", "Tested, not live", "Model for posts with no evidence", "The BI team must start the daily table in Snowflake."),
             ("no", "Cannot be proved yet", "Organic, for most posts", "Only the creator's own view count can rule out a boost. More connected Instagram accounts help.")]
    return ('<section><h2>Where we are</h2><div class="state">' + "".join(
        f'<div><span class="tag {c}">{t}</span><h3>{h}</h3><p>{x}</p></div>' for c, t, h, x in items) + "</div></section>")


ACTIONS = [("KEEP", "Keep", "keep", "No sign of a boost. Use the views as they are. This is not proof that the post is organic."),
           ("KEEP_ORGANIC_PART", "Keep the organic part", "part", "Boosted. Use the creator's own view count, which holds organic views only."),
           ("TRIM", "Trim", "trim", "Boosted. Leave it out of averages. In a total, use the views from before the boost."),
           ("WAIT", "Wait", "wait", "Too early to decide. Look again at day 30."),
           ("CHECK", "Check", "check", "No paid record, and the model could not score it. A person must look.")]


def model(D):
    P, m, F, W = D["S"]["platforms"], D["M"]["sets"]["v2.3"]["metrics"], D["F"]["platforms"]["Tiktok"], D["W"]["second_reading_all_clients"]
    share = lambda p, a, k: P[p]["by_action"].get(a, {}).get(k, 0)

    def stack(p, k, lab):
        segs = "".join(f'<i class="{c}" style="width:{100 * share(p, a, k):.1f}%">{pct(share(p, a, k)) if share(p, a, k) >= .06 else ""}</i>' for a, _, c, _ in ACTIONS)
        return f'<div class="stk"><span>{lab}</span><div>{segs}</div></div>'

    def small(a):  # parts too small for a number in the bar
        s = [f"{pct(share(p, a, k))} of {lab} {w}" for p, lab in PF for k, w in (("post_share", "posts"), ("public_view_share", "views")) if .005 <= share(p, a, k) < .06]
        return f' <span class="small">({", ".join(s)})</span>' if s else ""
    charts = "".join(f'<div><h3>{lab}</h3>{stack(p, "post_share", "Posts")}{stack(p, "public_view_share", "Views")}</div>' for p, lab in PF)
    key = "".join(f'<li><i class="{c}"></i><b>{n}</b> {t}{small(a)}</li>' for a, n, c, t in ACTIONS)
    st = [P[p]["by_paid_status"] for p, _ in PF]
    only = sum(s.get("PAID_PREDICTED", 0) for s in st)
    shown = sum(v for s in st for k, v in s.items() if k.startswith("PAID_") and k != "PAID_PREDICTED")
    assert all(1 / 6.7 < share(p, "TRIM", "post_share") + share(p, "KEEP_ORGANIC_PART", "post_share") < 1 / 5.5 for p, _ in PF) and .7 < shown / (shown + only) < .8
    ig, tt = m["Instagram_h30"], m["Tiktok_h30"]
    cell = lambda x, k: f'<td class="r"><b>{pct(x[k])}</b></td>'
    side = W["false_alarms_on_paid_side"]
    return f"""<section><h2>The model: tested, not live</h2>
<p class="say">For a post with no record, a model can say if it was probably boosted. In tests it works well on Instagram. On TikTok, the paid team must confirm its answers. A data pull does not use the model yet.</p>
<details><summary>See the test run and the test results</summary><div class="in">
<p class="say">In a test run, about 1 in 6 posts was marked as boosted, also counting posts with a logged paid date. For 3 of 4 of them, a record or a view count shows the boost. For the others, only the model says so.</p>
<div class="two">{charts}</div><ul class="key">{key}</ul>
{src(f"{D['S']['posts']:,} posts, all clients, published Sep 25 to Dec 18, 2026. Test run of Dec 19, 2026.")}
<div class="two"><div><table><thead><tr><th>On posts it never saw</th><th class="r">Instagram</th><th class="r">TikTok</th></tr></thead><tbody>
<tr><td>When it says "paid", it is right</td>{cell(ig, "precision")}{cell(tt, "precision")}</tr>
<tr><td>Of all paid posts, it finds</td>{cell(ig, "recall")}{cell(tt, "recall")}</tr>
<tr><td>Posts in the test (paid)</td><td class="r">{ig["n"]:,} ({ig["n_pos"]})</td><td class="r">{tt["n"]:,} ({tt["n_pos"]})</td></tr></tbody></table></div>
<div class="txt"><p><b>{F["false_alarms_top_3_clients"][0]} of the {F["false_alarms"]} wrong TikTok answers come from one client.</b> Without that client, {pct(F["without_top_client"]["precision"])} of the "paid" answers are right.</p>
<p>Some of the {F["false_alarms"]} may be boosts that nobody logged: {side["count"]} of the {side["of"]} with a watch time are watched as briefly as paid posts. That is a sign, not proof. A list for the paid team is ready. It has no answers yet.</p></div></div>
{src("Posts published Sep 25 to Nov 21, 2026, read 30 days after they were published, checked Dec 19, 2026.")}</div></details></section>"""


def organic(D):
    G = D["G"]
    N = G[next(k for k in G if k.startswith("new"))]
    ad, date, both, C = N["ad record"], N["BIRA date only"], N["both"], G["real_campaigns_with_10_or_more_test_posts"]
    good = lambda x, how="estimate": x["groups_of_10"][how]["within_25pct"]
    return f"""<section><h2>On Instagram, we can estimate the organic views of a total, but not of one post</h2>
<p class="say">For a boosted post, the pull uses the last view count before the boost. This is usually too low: in our test it held {pct(both["total_vs_truth"]["read_alone"])} of the true organic views. The estimate adds the normal growth after that day. To get it, ask: <q>How much of this total was organic?</q></p>
<div class="two"><div><h3>How often a total of 10 boosted posts is within 25% of the truth</h3>
{bar("Estimate, boost has an ad record", good(ad), "org")}
{bar("Estimate, only a logged paid date", good(date), "warn")}
{bar("No estimate, only the last count", good(both, "read_alone"), "n")}
{src(f"Instagram, {both['posts']} boosted posts published from Sep 25, 2026, checked Dec 23, 2026. Truth = the creator's own view count. We cannot test TikTok yet.")}</div>
<div class="txt"><h3>What makes it better</h3><p>Ask Paid Media for two things:</p><ul class="asks"><li><b>Put the post ID in every ad.</b> Then we know the real start date. A logged paid date can be later than the real start.</li>
<li><b>If the plan allows it, boost on day 7 or later.</b> Then the last count before the boost already holds most of the organic views.</li></ul>
<p>In real campaigns, {C["estimate_within_25pct"]} of {C["campaigns"]} estimates were within 25% of the truth. The other {C["campaigns"] - C["estimate_within_25pct"]} were {pct(-max(C["estimate_misses"]))} to {pct(-min(C["estimate_misses"]))} too low.</p></div></div></section>"""


def equation(D):
    Q, f = D["Q"], D["P"]["facebook_factor"]["equation_with_factor"]
    raw = Q["full_platform"]["with paid Facebook video plays"]
    k = f"{D['P']['facebook_factor']['k_median_all_posts']:.1f}"
    return f"""<section id="appcheck-section"><h2>One open check</h2>
<p class="say">Does the Instagram app count Facebook views too? We need one person to open {raw["posts"]} posts in the app and type the view count. <span class="ac-sum" aria-live="polite">The list loads when this page is open in claude.ai.</span></p>
<details id="appcheck"><summary>Open the list of {raw["posts"]} posts</summary><div class="scroll"><table class="ac"><thead><tr><th>Post</th><th class="r">Views in the app</th><th class="r">Instagram only</th><th class="r">Instagram + Facebook</th><th>On Facebook too?</th><th>Closer to</th></tr></thead><tbody></tbody></table></div>
<p class="note">Why it matters: on these {raw["posts"]} posts, {pct(Q["socapi"]["facebook_share_of_total_median"])} of the views of a typical post are on Facebook, and our view count does not include them. With Facebook in the count, organic + paid is {pct(f["median"])} of the total for a typical post.</p>
{src(f"Organic = the creator's own count. Paid = Instagram impressions + Facebook video plays x {k}. We took the {k} from the same {raw['posts']} posts; without it, the result is {pct(raw['median'])}. View counts from Jun 8 to Oct 5, 2026.")}</details></section>"""


def use(D):
    wait = "" if PLUGIN_LIVE else " If the library does not have it yet, ask the BI team for the plugin."
    return f"""<section><h2>How to use it</h2><ol class="steps">
<li><b>Get the plugin.</b> In Claude, open the plugin library of your organization and add <b>vn-bira-standard-data-pull</b>. You need version 1.1.0 or later, and the Snowflake connector (our data warehouse) turned on.{wait}</li>
<li><b>Ask for a pull as usual.</b> <q>Pull organic views and engagement rate for [brand], [campaign], October to December.</q> The check runs by itself. If the answer has no line about the boosted-post check, update the plugin.</li>
<li><b>Read the QA rows</b> at the end of the pull. They are the checks behind the number: how many posts were boosted, which posts only look boosted, and what is not proven. Send the posts that look boosted to the paid team before the number goes out.</li></ol></section>"""


def faq(D):
    R, K, Ut, L = D["R"], D["K"], D["U"]["platforms"]["TikTok"], D["L"]
    one = R["recipes"]["public - paid IG Impressions"]
    ig, fb = R["metric_match"]["instagram_side"], R["metric_match"]["facebook_side"]
    blind, fl = K["no_proof"], K["flags_on_instagram"]
    qa = [("Does \"no paid evidence\" mean organic?", f"No. It means that we found no ad record and no view count that shows a boost. {pct(blind['share_of_posts'])} of these Instagram posts have no up-to-date count from the creator, so a boost can hide there. On TikTok, creator data includes ad views, so we see only ad records."),
          ("Can we subtract paid views from the total?",
           f"No. Paid is {pct(R['paid_share_of_public']['median'])} of a typical boosted post's views, so a small error in paid is a large error in organic. For one post, the typical error is {pct(one['median_abs_error'])} ({one['posts']} Instagram posts, view counts to Oct 7, 2026)."),
          ("Which paid number matches the views on the platform?",
           f"On Instagram, impressions: 100 paid impressions add about {100 * ig['Impressions']['median']:.0f} views ({ig['Impressions']['n']} posts). On Facebook, video plays: 100 paid plays add about {100 * fb['Video plays (starts)']['median']:.0f} views ({R['socapi_postflight']['posts']} posts). 3-second views and ThruPlays (15-second views) are far too small."),
          ("Do we still need dark posts?", "Yes, for a boost in the first two days. Then the last count before the boost is too early, and the estimate is rough. A dark post is an ad that does not show on the creator's profile, so the creator's own post stays organic. One TikTok dark post would also let us test TikTok."),
          ("How does the check find a boost with no record?", f"It looks for four signs: almost no engagement, views that grow 10 times or more after week one, views that grow 10 times in a day or two (Instagram), and far more views than followers (TikTok). On new posts, this finds {pct(fl['boosted_found'] / fl['boosted_posts'])} of the {fl['boosted_posts']} Instagram boosts and {pct(Ut['flag']['boosted_found_with_it'] / Ut['new_boosted_posts_with_ad_record'])} of the {Ut['new_boosted_posts_with_ad_record']} TikTok boosts that have an ad record. By mistake it marks {fl['organic_marked']} of {fl['organic_posts']} organic Instagram posts and {Ut['flags_together_organic']['new']} of {Ut['new_organic_posts']} organic TikTok posts. A sign is a question for the paid team, not proof."),
          ("Why does it also give a \"look first\" list?", "A few large posts often decide a total. Some grow 5 to 10 times after week one, or hide their likes. That can be paid or organic, so a person must look."),
          ("Does BIRA have all the views of a boosted post?", f"No. On {L['posts_with_missing_plays']} of {L['posts']:,} new Instagram posts, Meta counts at least {L['missing_plays'] / 1e9:.1f} billion more plays than BIRA, mostly ads on Facebook. All BIRA views of these {L['posts']:,} posts are {L['bira_views'] / 1e9:.1f} billion. So a BIRA total can be too low, and an organic share can look too high. The check counts the missing plays."),
          ("What about YouTube, Facebook posts and Stories?", "The check does not cover them. The data pull says \"not checked\" on those numbers.")]
    return ('<section><h2>Questions people ask</h2><div class="faq">' + "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in qa) + "</div></section>")


def sources(D):
    H, G = D["H"], D["G"]
    N = G[next(k for k in G if k.startswith("new"))]
    ad, date, was = N["ad record"], N["BIRA date only"], H["stability"]["instagram_share_of_views_then"]
    notes = [f"First chart: {H['platforms']['Instagram']['posts_no_paid_date']:,} Instagram and {H['platforms']['Tiktok']['posts_no_paid_date']:,} TikTok posts. Views = latest public views. The share of views depends on a few very large posts: on Dec 19 it was {pct(was)} on Instagram.",
             f"Estimate: 2,000 random groups of 10 from {ad['posts']} posts with an ad record ({ad['largest_campaign_posts']} from one campaign) and {date['posts']} with only a logged paid date. The {G['real_campaigns_with_10_or_more_test_posts']['campaigns']} real campaigns had 10 test posts or more, published from Sep 2025; we looked at them after the test.",
             "Signs of a boost: boosted posts and organic Instagram posts with 10,000 views or more, organic TikTok posts with 1,000 or more, published from Sep 25, 2026.",
             "Paid records arrive late, so an answer of the model that looks wrong today can become right."]
    names = [("Posts and views with paid evidence", "H"), ("One action for each post", "S"), ("Total minus paid, paid metrics", "R"),
             ("Model on new posts", "M"), ("Wrong TikTok answers", "F"), ("Watch time", "W"), ("Organic + paid = total", "Q"), ("Correction for Facebook", "P"), ("Signs of a boost, Instagram, and posts with no proof", "K"), ("Signs of a boost, TikTok", "U"), ("Estimate for a total", "G"), ("Ad plays that BIRA misses", "L")]
    return ('<footer><details><summary>Where the numbers come from</summary><ul>'
            + "".join(f'<li>{n}: <code>results/{FILES[k]}.json</code></li>' for n, k in names)
            + "</ul>" + "".join(f"<p>{esc(x)}</p>" for x in notes) + f'<p>Totals only, with no client names. One exception: the list of 20 posts, which loads only in claude.ai.</p></details><a href="{REPO}">Code, tests and model card on GitHub</a></footer>')


CSS = """
:root{--bg:#f4f4f5;--card:#fff;--ink:#111214;--ink2:#3f4147;--mut:#63666d;--rule:rgba(17,18,20,.12);--track:#e6e7ea;--n:#8f929a;
--paid:#2b5cf2;--org:#0b7d5e;--part:#3c9d82;--wait:#8b8e96;--check:#e0a33a;--warn:#c27a12;--onfill:#fff;--link:#1f48d6;--okbg:#dcf3ec;--okink:#05513e;--pbg:#fbefd8;--pink:#6f4300;--nbg:#e6e7ea;--nink:#33353a;color-scheme:light}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#0f1013;--card:#17181c;--ink:#f2f3f5;--ink2:#c9cbd1;--mut:#a0a3ab;--rule:rgba(255,255,255,.14);--track:#2a2c32;--n:#7b7f89;
--paid:#6d93ff;--org:#34c998;--part:#1f7a5e;--wait:#474a52;--check:#7d5410;--warn:#e0a044;--onfill:#0d0e12;--link:#a9c0ff;--okbg:#123a2e;--okink:#9be8cd;--pbg:#3a2c12;--pink:#f5cd8a;--nbg:#2a2c32;--nink:#d5d7dc;color-scheme:dark}}
:root[data-theme="dark"]{--bg:#0f1013;--card:#17181c;--ink:#f2f3f5;--ink2:#c9cbd1;--mut:#a0a3ab;--rule:rgba(255,255,255,.14);--track:#2a2c32;--n:#7b7f89;
--paid:#6d93ff;--org:#34c998;--part:#1f7a5e;--wait:#474a52;--check:#7d5410;--warn:#e0a044;--onfill:#0d0e12;--link:#a9c0ff;--okbg:#123a2e;--okink:#9be8cd;--pbg:#3a2c12;--pink:#f5cd8a;--nbg:#2a2c32;--nink:#d5d7dc;color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{background:var(--bg);color:var(--ink);font:16px/1.55 Geist,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;-webkit-font-smoothing:antialiased;overflow-x:clip}
main{max-width:1120px;margin-inline:auto;padding-block:clamp(24px,4vw,56px);padding-left:max(5vw,16px,env(safe-area-inset-left,0px));padding-right:max(5vw,16px,env(safe-area-inset-right,0px));display:grid;gap:clamp(44px,6vw,76px)}
h1,h2,h3,p,ul,ol{margin:0}h1,h2,h3{font-weight:600;letter-spacing:-.02em;text-wrap:balance}
h1{font-size:clamp(34px,5vw,52px);line-height:1.05;letter-spacing:-.035em}h2{font-size:clamp(23px,2.8vw,30px);line-height:1.18;max-width:26em}h3{font-size:16px;line-height:1.35}
a{color:var(--link)}:focus-visible{outline:2px solid var(--link);outline-offset:3px;border-radius:4px}
section{display:grid;gap:20px}.say{max-width:44em;color:var(--ink2)}.src{font-size:13px;line-height:1.5;color:var(--mut);max-width:62em}.note{font-size:14.5px;color:var(--ink2);margin-top:6px}
.hero{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:clamp(24px,4vw,56px);align-items:center}
.lead{display:grid;gap:18px;color:var(--ink2)}.lead h1{color:var(--ink)}.name{font-weight:600;color:var(--ink)}
.do{border-top:1px solid var(--rule);padding-top:16px}.lead b,.note b,.say b,.txt b{color:var(--ink)}
.fig{background:var(--card);border-radius:20px;padding:clamp(18px,2.4vw,30px);display:grid;gap:20px}.cap{font-weight:600}
.pair{display:grid;gap:8px}.fig .bar{grid-template-columns:7.2em minmax(0,1fr) 4em}.fig .bar b{font-size:26px;letter-spacing:-.03em}
.bar{display:grid;grid-template-columns:7.2em minmax(0,1fr) 3.2em;gap:4px 12px;align-items:center;font-size:14.5px}
.bar b{text-align:right;font-variant-numeric:tabular-nums}.bar small{grid-column:2/4;color:var(--mut);font-size:13px;margin-top:-4px}
.bl{color:var(--ink2);line-height:1.3}.bt{height:16px;background:var(--track);border-radius:4px;overflow:hidden}.bt i{display:block;height:100%;border-radius:0 4px 4px 0}
i.n{background:var(--n)}i.paid,i.trim{background:var(--paid)}i.org,i.keep{background:var(--org)}i.part{background:var(--part)}i.wait{background:var(--wait)}i.check{background:var(--check)}i.warn{background:var(--warn)}
.two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:28px clamp(28px,4vw,56px)}.two>div{display:grid;gap:12px;align-content:start}
section .two .bar{grid-template-columns:9.6em minmax(0,1fr) 3.2em}
.state{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));border-block:1px solid var(--rule)}
.state>div{padding:18px 18px 20px;display:grid;gap:8px;align-content:start;border-left:1px solid var(--rule)}.state>div:first-child{border-left:0;padding-left:0}.state p{font-size:14.5px;color:var(--ink2)}
.tag{justify-self:start;font-size:13px;font-weight:600;padding:2px 10px;border-radius:99px}.tag.ok{background:var(--okbg);color:var(--okink)}.tag.part{background:var(--pbg);color:var(--pink)}.tag.no{background:var(--nbg);color:var(--nink)}
.stk{display:grid;grid-template-columns:3.2em minmax(0,1fr);gap:12px;align-items:center;font-size:14.5px;color:var(--ink2)}.stk div{display:flex;gap:2px;height:34px;border-radius:6px;overflow:hidden}
.stk i{font-style:normal;font-size:13px;font-weight:600;color:var(--onfill);display:grid;place-items:center;white-space:nowrap}.stk i.wait,.stk i.part,.stk i.check{color:var(--ink)}
.key{list-style:none;padding:0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px 40px;font-size:14.5px;color:var(--ink2)}.key b{color:var(--ink)}.key i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:8px;vertical-align:-1px}
table{width:100%;border-collapse:collapse;font-size:15px}th{text-align:left;font-weight:600;font-size:14px}th,td{padding:11px 10px 11px 0;border-bottom:1px solid var(--rule)}.r{text-align:right;font-variant-numeric:tabular-nums}td b{font-size:20px;letter-spacing:-.02em}
.txt{color:var(--ink2)}.txt h3{color:var(--ink)}.asks{padding-left:1.2em;display:grid;gap:8px}.in{display:grid;gap:22px;padding-top:8px}.small{color:var(--mut);font-size:13px}.scroll{overflow-x:auto}.ac{min-width:720px;margin-top:10px}.ac th:nth-child(5),.ac td:nth-child(5){padding-left:20px}.ac th:nth-child(2),.ac td:nth-child(2){padding-right:20px}.ac input,.ac select{font-family:inherit;font-size:16px;min-height:44px;padding:6px 10px;border:1px solid var(--rule);border-radius:8px;background:var(--card);color:var(--ink)}.ac input{width:8.5em;text-align:right}
.match-ig,.match-fb{font-weight:600}
.steps{padding-left:1.3em;display:grid;gap:12px;max-width:46em;color:var(--ink2)}.steps b{color:var(--ink)}q{font-style:italic}
details summary{cursor:pointer;min-height:44px;padding-block:10px;display:flex;align-items:center;gap:10px;font-weight:500;line-height:1.35}summary::-webkit-details-marker{display:none}summary{list-style:none}summary::before{content:"+";width:1em;font-size:20px;line-height:1;color:var(--mut)}details[open]>summary::before{content:"\\2212"}
.faq{border-top:1px solid var(--rule)}.faq details{border-bottom:1px solid var(--rule)}.faq p{padding:0 0 16px 26px;max-width:46em;color:var(--ink2)}
footer{border-top:1px solid var(--rule);padding-top:14px;display:grid;gap:8px;font-size:14px;color:var(--mut)}footer ul{padding-left:26px}footer p{padding:8px 0 0 26px}code{font:13px/1.5 ui-monospace,Menlo,monospace;overflow-wrap:anywhere}
@media(max-width:900px){.hero,.two{grid-template-columns:minmax(0,1fr)}.state{grid-template-columns:repeat(2,minmax(0,1fr))}.state>div:nth-child(odd){border-left:0;padding-left:0}.state>div:nth-child(n+3){border-top:1px solid var(--rule)}}
@media(max-width:560px){.state,.key{grid-template-columns:minmax(0,1fr)}.state>div{border-left:0;padding-inline:0}.state>div+div{border-top:1px solid var(--rule)}section .two .bar{grid-template-columns:minmax(0,1fr) 3.2em}section .two .bar .bl{grid-column:1/3}section .two .bar small{grid-column:1/3}}
"""

# The in-app check list: shared rows in this artifact's database, never in the page source.
JS = """
{
  const box = document.getElementById('appcheck'), sum = document.querySelector('.ac-sum'), body = box.querySelector('tbody');
  const fmt = n => typeof n === 'number' && isFinite(n) ? Math.round(n).toLocaleString('en-US') : '';
  const today = () => { const d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
  const closer = r => {
    const app = r.app_views, ig = r.nimble, both = r.nimble + r.fb_part;
    if (typeof app !== 'number' || !(app > 0) || !(ig > 0)) return '';
    return Math.abs(app / ig - 1) <= Math.abs(app / both - 1) ? 'Instagram only' : 'Instagram + Facebook';
  };
  const run = async () => {
    if (!window.claude || typeof window.claude.use !== 'function') return;
    const db = await window.claude.use('db');
    if (!db) { sum.textContent = 'The list is not available in this view.'; return; }
    const col = db.collection('app_checks');
    const save = (id, patch) => col.doc(id).update(patch).catch(() => { sum.textContent = 'Could not save. Try again.'; });
    col.orderBy('order').onSnapshot(snap => {
      body.textContent = '';
      let ig = 0, both = 0;
      snap.docs.forEach(doc => {
        const r = doc.data() || {}, tr = document.createElement('tr');
        const td = cls => { const c = document.createElement('td'); if (cls) c.className = cls; tr.appendChild(c); return c; };
        const a = document.createElement('a'), url = String(r.url || '');
        if (/^https:\\/\\/www\\.instagram\\.com\\/(p|reel|reels)\\/[A-Za-z0-9_-]+\\/?$/.test(url)) { a.href = url; a.target = '_blank'; a.rel = 'noopener'; }
        a.textContent = 'Post ' + (r.order || '') + (r.published ? ' (' + r.published + ')' : '');
        td().appendChild(a);
        const inp = document.createElement('input');
        inp.type = 'number'; inp.min = '0'; inp.inputMode = 'numeric'; inp.id = 'app-views-' + (r.order || doc.id);
        inp.setAttribute('aria-label', 'Views in the app for post ' + (r.order || ''));
        if (typeof r.app_views === 'number') inp.value = String(r.app_views);
        inp.addEventListener('change', () => {
          const v = inp.value === '' ? null : Number(inp.value);
          if (v !== null && !(v >= 0)) return;
          save(doc.id, { app_views: v, checked_on: v === null ? null : today() });
        });
        td('r').appendChild(inp);
        td('r').textContent = fmt(r.nimble);
        td('r').textContent = fmt(r.nimble + r.fb_part);
        const sel = document.createElement('select');
        sel.id = 'cross-posted-' + (r.order || doc.id);
        [['', 'Not known'], ['Y', 'Yes'], ['N', 'No']].forEach(o => { const op = document.createElement('option'); op.value = o[0]; op.textContent = o[1]; sel.appendChild(op); });
        sel.value = r.cross_posted || '';
        sel.setAttribute('aria-label', 'On Facebook too, post ' + (r.order || ''));
        sel.addEventListener('change', () => save(doc.id, { cross_posted: sel.value || null }));
        td().appendChild(sel);
        const c = closer(r);
        td(c === 'Instagram only' ? 'match-ig' : c ? 'match-fb' : '').textContent = c;
        if (c === 'Instagram only') ig++; else if (c) both++;
        body.appendChild(tr);
      });
      sum.textContent = !snap.size ? 'No posts in the list yet.' : (ig + both) + ' of ' + snap.size + ' posts are done.'
        + (ig + both ? ' ' + both + ' closer to Instagram + Facebook, ' + ig + ' closer to Instagram only.' : '');
    }, () => { sum.textContent = 'The list could not load in this view.'; });
  };
  run().catch(() => { sum.textContent = 'The list could not load in this view.'; });
}
"""


def build():
    D = {k: json.load(open(f"results/{f}.json")) for k, f in FILES.items()}
    page = f"""<title>Paid vs Organic</title>
<meta name="claude:search" content="Dashboard on paid and organic views of creator posts on Instagram and TikTok. Shows how many posts with no paid date are boosted, what to do with each post, how good the organic estimate is, and a shared list for a check in the Instagram app.">
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Geist:wght@400..700&display=swap">
<style>{CSS}</style>
<main>
{hero(D)}
{state(D)}
{use(D)}
{organic(D)}
{model(D)}
{faq(D)}
{equation(D)}
{sources(D)}
</main>
<script>{JS}</script>
"""
    assert not __import__("re").search(r"\{[a-z_]+[(\[]", page.split("<script>")[0].split("</style>")[1]), "a number did not fill in"
    os.makedirs("reports", exist_ok=True)
    open(OUT, "w").write(page)
    print("wrote", OUT, f"{len(page) / 1024:.0f} KB")


if __name__ == "__main__":
    build()
