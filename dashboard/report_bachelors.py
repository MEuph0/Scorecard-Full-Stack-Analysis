"""The report on bachelor's colleges. Built by dashboard/build_reports.py.

WHY A GENERATED PAGE: every number in the text comes from the database at
build time, so a new release refreshes text and charts together. The page is
plain HTML, so it can be opened from disk, emailed, or served as is.
"""
from __future__ import annotations

import pandas as pd

from dashboard import charts, findings
from dashboard.data import CONTROLS
from dashboard.metrics import METRICS
from dashboard.page import document, fifths_table, figure, sector_panels, table


def build(schools: pd.DataFrame) -> str:
    f = findings.compute_bachelors(schools)
    findings.check_bachelors(f)
    ba = schools[schools["predominant_degree"] == "Bachelor's"]
    med = f["medians"]
    pub, non, fp = (med[c] for c in CONTROLS)
    usd, pct = "${:,.0f}".format, "{:.0%}".format
    price, earn = METRICS["avg_net_price"], METRICS["median_earnings_10yr"]
    gap = round((non[price.key] - pub[price.key]) / 100) * 100
    low_p, high_p = f["price_fifths"][0], f["price_fifths"][-1]
    low_c, high_c = f["completion_fifths"][0], f["completion_fifths"][-1]

    sector_table = table(
        ["Kind of college", "Net price", "Debt", "Completion", "Earnings"],
        [[c] + [METRICS[k].fmt(med[c][k]) for k in charts.SECTOR_METRICS] for c in CONTROLS])
    burden = charts.debt_burden_table(schools)
    burden_table = table(
        ["Degree level", "Kind of college", "Debt / year's pay", "Schools"],
        [[r.predominant_degree, r.control, pct(r.burden), f"{r.schools:,}"] for r in burden.itertuples()])

    parts = [f"""
<h1>College completion tracks earnings better than price does</h1>
<p class="lead">At bachelor's colleges, former students of public and private
nonprofit schools have nearly the same median earnings ten years after they started: {usd(pub[earn.key])} and {usd(non[earn.key])}. The typical nonprofit costs about {usd(gap)} more a year.</p>
<p class="meta">U.S. Department of Education, College Scorecard, {f["release"]:%B} {f["release"].day},
{f["release"].year} release. {f["n_schools"]:,} operating schools, {f["n_bachelors"]:,} of them mainly
awarding bachelor's degrees.</p>""",

    sector_panels(ba, "Median price, debt, completion and earnings by kind of college",
                  "Median school of each kind, bachelor's colleges only. Net price is what students "
                  "with federal aid pay after grants. At public colleges it counts in-state students "
                  "only, so out-of-state students usually pay more than this.", sector_table),
    f"""<p>For-profit colleges come out behind on all four: the highest price, the most debt, the lowest
completion and the lowest earnings.</p>

<h2>Price is a weak guide to earnings</h2>
<p>Former students of the most expensive fifth of colleges earn {usd(high_p)}, against {usd(low_p)} for the
cheapest fifth. But at any one price the dots spread widely, and the correlation is
only {f["rho_price"]:.2f} on a scale where 0 is no link and 1 is a perfect one.</p>""",
    figure(charts.metric_scatter(ba, "avg_net_price", "median_earnings_10yr"), "price",
            "Net price against median earnings, one dot per college",
            "Each dot is a college. Hover for its name. The dark line is the median of each tenth of colleges.",
            fifths_table("Cheapest fifth", "Most expensive fifth", f["price_fifths"])),
    f"""
<h2>Completion is a stronger one</h2>
<p>At the fifth of colleges where the most students finish, former students earn {usd(high_c)}. At the
fifth where the fewest do, they earn {usd(low_c)}.
The correlation is {f["rho_completion"]:.2f}, about twice as strong as price.</p>
<p>Part of this reflects who enrolls. Colleges with more lower-income students tend to have both lower
completion and lower earnings. Comparing colleges with similar shares of Pell Grant students shrinks the
link to {f["partial_completion"]:.2f}, and the link with price to {f["partial_price"]:.2f}. The order stays
the same, but neither number proves that a college causes the earnings.</p>""",
    figure(charts.metric_scatter(ba, "completion_rate", "median_earnings_10yr"), "completion",
            "Completion rate against median earnings, one dot per college",
            "Completion counts first-time, full-time students who finish within six years at a "
            "four-year college. Dots at exactly 0% or 100% are mostly very small colleges.",
            fifths_table("Lowest completion", "Highest completion", f["completion_fifths"])),
    f"""
<h2>Most colleges admit most of the people who apply</h2>
<p>Of the {f["n_admission"]:,} bachelor's colleges that report an admission rate, {pct(f["admit_half"])}
admit at least half of their applicants. Only {f["n_selective"]} admit fewer than one in five.</p>""",
    figure(charts.admission_histogram(ba), "admission", "Number of colleges by admission rate",
            "Colleges that take everyone usually report no rate, so they are missing here and the true "
            "picture is even less selective."),
    f"""
<h2>Debt weighs most on for-profit bachelor's students</h2>
<p>Dividing typical debt by a typical year's earnings makes schools with short and long programs
comparable. At for-profit bachelor's colleges, debt equals {pct(f["burden"]["Private for-profit"])} of a
year's earnings, against {pct(f["burden"]["Public"])} at public ones. Across colleges, borrowing more does
not go with earning more: that correlation is {f["rho_debt"]:.2f}.</p>""",
    figure(charts.debt_burden(schools), "burden", "Debt as a share of a year's earnings",
            "Debt covers borrowers who finished. Earnings cover everyone with federal aid, finished "
            "or not, so read this as a comparison between groups and not as one person's budget.",
            burden_table),
    f"""
<h2>The strongest link is who gets in</h2>
<p>Average SAT score tracks earnings even more closely than completion does ({f["rho_sat"]:.2f}), and
colleges with high scores also have high completion ({f["rho_sat_completion"]:.2f}). So part of what
looks like a college's result is probably the preparation its students arrive with. Fewer colleges report SAT
scores, so this comparison covers a smaller and more selective group.</p>""",
    figure(charts.correlation_heatmap(ba), "related", "Correlations between seven measures",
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

    return document(
        "College price and earnings",
        "A short data report on U.S. colleges from the College Scorecard: net price, admission, "
        "completion, debt and earnings ten years after entry. Reads as an article with interactive "
        "Plotly charts, where hovering a dot names the college.", parts)
