"""The report on community colleges and certificate programs.

It asks different questions from the bachelor's report on purpose. Few of these
schools have an admission rate or SAT scores, programs last from months to two
years, and many students leave for a bachelor's degree before finishing. So it
looks at field of study, transfers, and pay against high school graduates.
"""
from __future__ import annotations

import pandas as pd

from dashboard import charts, findings
from dashboard.data import CONTROLS
from dashboard.metrics import METRICS
from dashboard.page import document, fifths_table, figure, sector_panels, table
from dashboard.theme import FIELD_COLORS

BEAUTY, REPAIR = "Beauty, personal care and cooking", "Repair and mechanics"


def build(schools: pd.DataFrame) -> str:
    f = findings.compute_two_year(schools)
    findings.check_two_year(f)
    both = schools[schools["predominant_degree"].isin(["Associate's", "Certificate"])]
    assoc = both[both["predominant_degree"] == "Associate's"]
    cert = both[both["predominant_degree"] == "Certificate"]
    cert = cert.assign(field_group=cert["main_field"].map(charts.field_group))
    pub, non, fp = (f["medians"][c] for c in CONTROLS)
    usd, pct = "${:,.0f}".format, "{:.0%}".format
    price, debt, earn = "avg_net_price", "median_debt_completers", "median_earnings_10yr"
    moves, low, burden = f["moves"], f["low"], f["burden"]

    field_numbers = table(["Main field", "Median earnings", "Schools"],
                          [[n, usd(v), f"{f['field_counts'][n]:,}"] for n, v in f["fields"].items()])
    sector_numbers = table(
        ["Kind of college", "Net price", "Debt", "Completion", "Earnings"],
        [[c] + [METRICS[k].fmt(f["medians"][c][k]) for k in charts.SECTOR_METRICS] for c in CONTROLS])
    move_numbers = table(
        ["Kind of college", "Finished", "Transferred", "Report no transfers", "Colleges"],
        [[c, pct(r.finished), pct(r.transferred), pct(r.no_transfers), f"{r.schools:,}"]
         for c, r in zip(moves.index, moves.itertuples())])
    level_numbers = lambda t, col, head: table(
        ["Degree level", "Kind of college", head, "Schools"],
        [[r.predominant_degree, r.control, pct(getattr(r, col)), f"{r.schools:,}"] for r in t.itertuples()])

    parts = [f"""
<h1>For certificates, the field says more about earnings than the price</h1>
<p class="lead">Ten years after starting, former students of repair and mechanics schools have median
earnings of {usd(f["fields"][REPAIR])}. For beauty, personal care and cooking schools it is
{usd(f["fields"][BEAUTY])}. Between the cheapest and the most expensive schools there is almost no gap.</p>
<p class="meta">U.S. Department of Education, College Scorecard, {f["release"]:%B} {f["release"].day},
{f["release"].year} release. {f["n_schools"]:,} operating schools: {f["n_cert"]:,} that mainly award
certificates and {f["n_assoc"]:,} that mainly award associate's degrees.</p>""",
    figure(charts.field_bars(cert), "fields", "Median earnings by main field, certificate schools",
           "Certificate schools, median earnings 10 years after entry. A school's main field is the one "
           "with at least half of its awards. Fields with fewer than 10 schools are not shown.",
           field_numbers),
    f"""
<h2>Across certificate schools, price says little about earnings</h2>
<p>The most expensive fifth of certificate schools have median earnings of {usd(f["price_fifths"][-1])}. The
cheapest fifth have {usd(f["price_fifths"][0])}. Knowing a school's field accounts for about
{pct(f["by_field"])} of the differences in earnings rank. Knowing its price level accounts for
{pct(f["by_price"])}.</p>
<p>Part of that is the kind of school, because public schools are cheap and rarely teach only one field.
Among for-profit schools alone, price counts for more ({pct(f["by_price_fp"])}), but field still leads
({pct(f["by_field_fp"])}).</p>""",
    figure(charts.metric_scatter(cert, price, earn, group="field_group", colors=FIELD_COLORS), "price",
           "Net price against median earnings, one dot per certificate school",
           "Each dot is a certificate school. Hover for its name. The dark line is the median of each "
           "tenth of schools. Trades and transport are construction, repair and transportation schools.",
           fifths_table("Cheapest fifth", "Most expensive fifth", f["price_fifths"])),
    f"""<p>Field is not everything. Health schools range from {usd(f["health"]["Private for-profit"])} at
for-profits to {usd(f["health"]["Public"])} at public schools and {usd(f["health"]["Private nonprofit"])} at
nonprofits, several of which are hospital nursing schools.</p>

<h2>Community colleges cost a quarter of what for-profits do, for similar pay</h2>
<p>Among colleges that mainly award associate's degrees, the typical for-profit costs
{usd(fp[price])} a year after grants and the typical public college {usd(pub[price])}. Former students
of the public ones earn slightly more, {usd(pub[earn])} against {usd(fp[earn])}, and those
who borrowed and finished owe {usd(fp[debt] - pub[debt])} less.</p>""",
    sector_panels(assoc, "Median price, debt, completion and earnings by kind of associate's college",
                  "Median school of each kind, associate's colleges only. Public net price counts "
                  f"in-state students only. {f['n_np_health']} of the {f['n_np_assoc']} private nonprofits here "
                  "mainly teach health.",
                  sector_numbers),
    f"""
<h2>Completion rates undersell community colleges</h2>
<p>Public associate's colleges look weakest on completion. But many of their students move to another
college before finishing, and leaving that way counts as not completing. On
average {pct(moves.loc["Public", "finished"])} finish and another {pct(moves.loc["Public", "transferred"])}
transfer first, so about half reach one of the two.</p>
<p>Completion is also a poor guide to earnings here. The correlation is {f["rho_completion_assoc"]:.2f} for
associate's colleges and {f["rho_completion"]:.2f} for certificate schools, where 0 means no link. Short
programs are easier to finish, whatever they lead to.</p>""",
    figure(charts.finish_or_transfer(assoc), "moves", "Share of students who finished or transferred",
           "Average across colleges, first-time full-time students, within 150% of normal time. "
           f"{pct(moves.loc['Private for-profit', 'no_transfers'])} of for-profit colleges report no "
           "transfers at all. Some may simply not track them, so their bar can be too short.", move_numbers),
    f"""
<h2>At most for-profit certificate schools, most former students earn less than a high school graduate</h2>
<p>That is true of {pct(low[("Certificate", "Private for-profit")])} of them. It is true of
{pct(low[("Certificate", "Public")])} of public certificate schools and
{pct(low[("Associate's", "Public")])} of public associate's colleges.</p>""",
    figure(charts.low_payoff(both), "payoff",
           "Schools where most former students earn less than a typical high school graduate",
           "Share of schools where fewer than half of former students, 10 years after entry, earn more than "
           "the median worker aged 25 to 34 with only a high school diploma (about $30,000 in 2022 dollars).",
           level_numbers(charts.low_payoff_table(both), "low", "Schools below the bar")),
    f"""
<h2>Debt is smaller, but for-profit associate's debt stands out</h2>
<p>Typical debt equals {pct(burden[("Associate's", "Private for-profit")])} of a year's earnings at
for-profit associate's colleges, against {pct(burden[("Associate's", "Public")])} at public ones. For
certificates it is about a quarter, whoever runs the school.</p>""",
    figure(charts.debt_burden(both), "burden", "Debt as a share of a year's earnings",
           "Debt covers borrowers who finished. Earnings cover everyone with federal aid, finished or not.",
           level_numbers(charts.debt_burden_table(both), "burden", "Debt / year's pay")),
    f"""
<h2>What this data can't tell you</h2>
<ul>
<li><b>"Community college" is not a category in the data.</b> This report uses public colleges that mainly award
associate's degrees. Another {f["n_public_cert"]:,} public schools award more certificates than degrees, and
many of those call themselves community colleges too.</li>
<li><b>A school's main field is not each student's field.</b> The earnings figure covers everyone at the
school, whatever they studied.</li>
<li><b>Low pay on paper can have several causes.</b> Part-time work is common in some fields, and tips may be
underreported, which would make beauty and food jobs look worse than they are.</li>
<li><b>Earnings cover students with federal aid only,</b> and are hidden for privacy at
{f["n_earnings_hidden"]:,} of these schools. The smallest schools are the least visible.</li>
<li><b>Many campuses share one earnings and debt figure,</b> published per federal aid ID. Each shared figure
counts once here.</li>
<li><b>None of this shows cause.</b> Schools differ in who enrolls and where they are, not only in what they
teach.</li>
</ul>
<p class="note">Data: <a href="https://collegescorecard.ed.gov/data/">College Scorecard</a>. Definitions:
<a href="https://collegescorecard.ed.gov/files/InstitutionDataDocumentation.pdf">institution data
documentation</a>. Rebuild this page with <code>bash scripts/build_report.sh</code>.</p>"""]

    return document(
        "Community college and certificate earnings",
        "A short data report on U.S. community colleges and certificate schools from the College "
        "Scorecard: earnings by field of study, price, transfers, debt, and pay against high school "
        "graduates. Reads as an article with interactive Plotly charts.", parts)
