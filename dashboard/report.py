"""Build the written report as one web page with interactive charts.

    python -m dashboard.report      -> docs/report/index.html

WHY A GENERATED PAGE: every number in the text comes from the database at
build time, so a new release refreshes text and charts together. The page is
plain HTML, so it can be opened from disk, emailed, or served as is.
"""
from __future__ import annotations

from html import escape
from pathlib import Path

import pandas as pd
import plotly.io as pio

from dashboard import charts, findings
from dashboard.data import CONTROLS, load_schools
from dashboard.metrics import METRICS
from dashboard.theme import CONFIG
from pipeline.settings import PROJECT_ROOT

OUT = PROJECT_ROOT / "docs" / "report" / "index.html"

CSS = """
:root{color-scheme:light}*{box-sizing:border-box;min-width:0}
body{margin:0;background:#fff;color:#191919;font:17px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:920px;margin:auto;padding:clamp(28px,5vw,64px) max(16px,4vw)}
h1{font-size:clamp(32px,5.4vw,50px);line-height:1.08;letter-spacing:-.02em;margin:0 0 18px;text-wrap:balance}
h2{font-size:clamp(23px,3.2vw,30px);line-height:1.2;letter-spacing:-.01em;margin:64px 0 10px;text-wrap:balance}
p,li{max-width:68ch}p{margin:0 0 14px}.lead{font-size:20px;line-height:1.5}
.meta,figcaption,.note{color:#666;font-size:14px}a{color:#1b64be}
figure{margin:22px 0 0}figcaption{margin-top:4px;max-width:80ch}
.panels{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,340px),1fr));gap:22px 32px}
h3{font-size:15px;margin:0 0 2px}.wide{min-width:540px}
.scroll{overflow-x:auto}table{border-collapse:collapse;font-size:15px;width:100%}
th,td{text-align:right;padding:7px 10px;border-bottom:1px solid #e7e7e7;font-variant-numeric:tabular-nums;white-space:nowrap}
th:first-child,td:first-child{text-align:left}th{color:#666;font-weight:600}
details{margin-top:8px}summary{cursor:pointer;color:#1b64be;font-size:14px;padding:6px 0}
@media(max-width:600px){th,td{padding:7px 6px;font-size:13px}}
"""


def _table(head: list[str], rows: list[list[str]]) -> str:
    th = "".join(f"<th>{escape(h)}</th>" for h in head)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="scroll"><table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def _chart(fig, chart_id: str) -> str:
    return pio.to_html(fig, include_plotlyjs=False, full_html=False, config=CONFIG,
                       div_id=chart_id, default_height=f"{fig.layout.height}px")


def _caption(caption: str, table: str = "") -> str:
    twin = f"<details><summary>Show the numbers</summary>{table}</details>" if table else ""
    return f"<figcaption>{caption}</figcaption>{twin}"


def _figure(fig, chart_id: str, label: str, caption: str, table: str = "", scroll: bool = False) -> str:
    chart = _chart(fig, chart_id)
    if scroll:   # a grid of numbers can't shrink to a phone, so it scrolls instead
        chart = f'<div class="scroll"><div class="wide">{chart}</div></div>'
    return (f'<figure role="group" aria-label="{escape(label)}">{chart}{_caption(caption, table)}</figure>')


def _fifths_table(first: str, last: str, values: list[float]) -> str:
    names = [first, "Second fifth", "Middle fifth", "Fourth fifth", last]
    return _table(["Colleges, sorted", "Median earnings"],
                  [[n, f"${v:,.0f}"] for n, v in zip(names, values)])


def build(schools: pd.DataFrame) -> str:
    f = findings.compute(schools)
    findings.check(f)
    ba = schools[schools["predominant_degree"] == "Bachelor's"]
    med = f["medians"]
    pub, non, fp = (med[c] for c in CONTROLS)
    usd, pct = "${:,.0f}".format, "{:.0%}".format
    price, earn = METRICS["avg_net_price"], METRICS["median_earnings_10yr"]
    gap = round((non[price.key] - pub[price.key]) / 100) * 100
    low_p, high_p = f["price_fifths"][0], f["price_fifths"][-1]
    low_c, high_c = f["completion_fifths"][0], f["completion_fifths"][-1]

    sector_table = _table(
        ["Kind of college", "Net price", "Debt", "Completion", "Earnings"],
        [[c] + [METRICS[k].fmt(med[c][k]) for k in charts.SECTOR_METRICS] for c in CONTROLS])
    burden = charts.debt_burden_table(schools)
    burden_table = _table(
        ["Degree level", "Kind of college", "Debt / year's pay", "Schools"],
        [[r.predominant_degree, r.control, pct(r.burden), f"{r.schools:,}"] for r in burden.itertuples()])

    parts = [f"""
<h1>College completion tracks earnings better than price does</h1>
<p class="lead">At bachelor's colleges, former students of public and private
nonprofit schools have nearly the same median earnings ten years after they started: {usd(pub[earn.key])} and {usd(non[earn.key])}. The typical nonprofit costs about {usd(gap)} more a year.</p>
<p class="meta">U.S. Department of Education, College Scorecard, {f["release"]:%B} {f["release"].day},
{f["release"].year} release. {f["n_schools"]:,} operating schools, {f["n_bachelors"]:,} of them mainly
awarding bachelor's degrees.</p>""",

    '<figure role="group" aria-label="Median price, debt, completion and earnings by kind of college">'
    '<div class="panels">' + "".join(
        f"<div><h3>{escape(METRICS[k].label)}</h3>{_chart(charts.sector_bars(ba, k), 'sector-' + k)}</div>"
        for k in charts.SECTOR_METRICS) + "</div>" + _caption(
            "Median school of each kind, bachelor's colleges only. Net price is what students with "
            "federal aid pay after grants. At public colleges it counts in-state students only, so "
            "out-of-state students usually pay more than this.", sector_table) + "</figure>",
    f"""<p>For-profit colleges come out behind on all four: the highest price, the most debt, the lowest
completion and the lowest earnings.</p>

<h2>Price is a weak guide to earnings</h2>
<p>Former students of the most expensive fifth of colleges earn {usd(high_p)}, against {usd(low_p)} for the
cheapest fifth. But at any one price the dots spread widely, and the correlation is
only {f["rho_price"]:.2f} on a scale where 0 is no link and 1 is a perfect one.</p>""",
    _figure(charts.metric_scatter(ba, "avg_net_price", "median_earnings_10yr"), "price",
            "Net price against median earnings, one dot per college",
            "Each dot is a college. Hover for its name. The dark line is the median of each tenth of colleges.",
            _fifths_table("Cheapest fifth", "Most expensive fifth", f["price_fifths"])),
    f"""
<h2>Completion is a stronger one</h2>
<p>At the fifth of colleges where the most students finish, former students earn {usd(high_c)}. At the
fifth where the fewest do, they earn {usd(low_c)}.
The correlation is {f["rho_completion"]:.2f}, about twice as strong as price.</p>
<p>Part of this reflects who enrolls. Colleges with more lower-income students tend to have both lower
completion and lower earnings. Comparing colleges with similar shares of Pell Grant students shrinks the
link to {f["partial_completion"]:.2f}, and the link with price to {f["partial_price"]:.2f}. The order stays
the same, but neither number proves that a college causes the earnings.</p>""",
    _figure(charts.metric_scatter(ba, "completion_rate", "median_earnings_10yr"), "completion",
            "Completion rate against median earnings, one dot per college",
            "Completion counts first-time, full-time students who finish within six years at a "
            "four-year college. Dots at exactly 0% or 100% are mostly very small colleges.",
            _fifths_table("Lowest completion", "Highest completion", f["completion_fifths"])),
    f"""
<h2>Most colleges admit most of the people who apply</h2>
<p>Of the {f["n_admission"]:,} bachelor's colleges that report an admission rate, {pct(f["admit_half"])}
admit at least half of their applicants. Only {f["n_selective"]} admit fewer than one in five.</p>""",
    _figure(charts.admission_histogram(ba), "admission", "Number of colleges by admission rate",
            "Colleges that take everyone usually report no rate, so they are missing here and the true "
            "picture is even less selective."),
    f"""
<h2>Debt weighs most on for-profit bachelor's students</h2>
<p>Dividing typical debt by a typical year's earnings makes schools with short and long programs
comparable. At for-profit bachelor's colleges, debt equals {pct(f["burden"]["Private for-profit"])} of a
year's earnings, against {pct(f["burden"]["Public"])} at public ones. Across colleges, borrowing more does
not go with earning more: that correlation is {f["rho_debt"]:.2f}.</p>""",
    _figure(charts.debt_burden(schools), "burden", "Debt as a share of a year's earnings",
            "Debt covers borrowers who finished. Earnings cover everyone with federal aid, finished "
            "or not, so read this as a comparison between groups and not as one person's budget.",
            burden_table),
    f"""
<h2>The strongest link is who gets in</h2>
<p>Average SAT score tracks earnings even more closely than completion does ({f["rho_sat"]:.2f}), and
colleges with high scores also have high completion ({f["rho_sat_completion"]:.2f}). So part of what
looks like a college's result is probably the preparation its students arrive with. Fewer colleges report SAT
scores, so this comparison covers a smaller and more selective group.</p>""",
    _figure(charts.correlation_heatmap(ba), "related", "Correlations between seven measures",
            "Spearman rank correlation, bachelor's colleges. Blue means two measures rise together, "
            "red means one falls as the other rises.", scroll=True),
    f"""
<h2>What this data can't tell you</h2>
<ul>
<li><b>Earnings cover students with federal aid only,</b> and count people who are working and not in
school. Someone who paid without federal aid is not in the number.</li>
<li><b>Many campuses share one earnings and debt figure.</b> It is published per federal aid ID, so every
Penn State campus shows the same number. Here each shared figure counts once, using the group's largest campus.</li>
<li><b>Small schools are partly hidden.</b> Earnings are withheld for privacy at {f["n_earnings_hidden"]:,}
schools and debt at {f["n_debt_hidden"]:,}.</li>
<li><b>Loan default rates are left out.</b> Nearly all show 0% because
<a href="https://www.nasfaa.org/news-item/37341/Cohort_Default_Rates_Remain_Unchanged_Reflecting_Student_Loan_Payment_Pause">federal
payments were paused during the pandemic</a>, not because everyone could repay.</li>
<li><b>These are schools, not students.</b> A college of 300 counts as much as one of 60,000.</li>
</ul>
<p class="note">Data: <a href="https://collegescorecard.ed.gov/data/">College Scorecard</a>. Definitions:
<a href="https://collegescorecard.ed.gov/files/InstitutionDataDocumentation.pdf">institution data
documentation</a>. Rebuild this page with <code>bash scripts/build_report.sh</code>.</p>"""]

    # The one script the charts need, pinned to the version Plotly was built with.
    probe = pio.to_html({"data": [], "layout": {}}, include_plotlyjs="cdn", full_html=False)
    plotly_js = probe[probe.index("<script charset"):].split("</script>", 1)[0] + "</script>"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>College price and earnings</title>
<meta name="claude:search" content="A short data report on U.S. colleges from the College Scorecard: net price, admission, completion, debt and earnings ten years after entry. Reads as an article with six interactive Plotly charts, where hovering a dot names the college.">
<meta name="viewport" content="width=device-width,initial-scale=1"><style>{CSS}</style></head>
<body><main>{parts[0]}{plotly_js}{"".join(parts[1:])}</main></body></html>
"""


def main() -> Path:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build(load_schools()), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(PROJECT_ROOT)} ({OUT.stat().st_size / 1e6:.1f} MB)")
    return OUT


if __name__ == "__main__":
    main()
