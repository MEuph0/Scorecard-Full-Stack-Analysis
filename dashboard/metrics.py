"""The measures the charts and the app can show, described in one place.

WHY A REGISTRY: a chart needs more than a column name. It needs a readable
label, a number format, and (the subtle one) the LEVEL the number is reported
at. Keeping that here means a new measure is one entry, and every chart,
dropdown and table picks it up.

THE LEVEL MATTERS: earnings and debt are published per federal aid ID
(OPEID6), not per campus. All 21 Penn State campuses, for example, carry the
same earnings number. Counting each campus would let one number vote 21 times,
so data.one_vote_each() keeps one row per OPEID6 for those measures.
"""
from __future__ import annotations

from dataclasses import dataclass

CAMPUS = "campus"          # each campus reports its own number
AID_GROUP = "aid_group"    # one number shared by every campus with the same OPEID6


@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    kind: str              # "usd", "pct", "count" or "score"
    level: str = CAMPUS
    note: str = ""

    @property
    def tickformat(self) -> str:
        """d3 number format, which Plotly uses for axes and tooltips."""
        return {"usd": "$,.0f", "pct": ".0%", "count": ",.0f", "score": ",.0f"}[self.kind]

    def fmt(self, value: float) -> str:
        """The same format in Python, for tables and sentences."""
        if self.kind == "usd":
            return f"${value:,.0f}"
        if self.kind == "pct":
            return f"{value:.0%}"
        return f"{value:,.0f}"


_ALL = [
    Metric("avg_net_price", "Net price per year", "usd",
           note="Cost of attendance minus grants, for students with federal aid. "
                "Public colleges: in-state students only."),
    Metric("cost_of_attendance", "Sticker price per year", "usd",
           note="Tuition, fees, books and living costs before any grants."),
    Metric("admission_rate", "Admission rate", "pct",
           note="Share of applicants admitted. Open-admission schools have none."),
    Metric("sat_avg", "Average SAT", "score"),
    Metric("completion_rate", "Completion rate", "pct",
           note="First-time, full-time students who finish within 150% of normal time."),
    Metric("transfer_rate", "Transfer rate", "pct",
           note="First-time, full-time students who moved to another college without finishing. "
                "Many private schools report 0% because they don't track it."),
    Metric("median_debt_completers", "Median debt at completion", "usd", AID_GROUP,
           note="Federal loans of students who borrowed and finished."),
    Metric("median_earnings_10yr", "Median earnings, 10 years after entry", "usd", AID_GROUP,
           note="Students who received federal aid, working and not enrolled. "
                "Includes students who did not finish."),
    Metric("beats_hs_share", "Share out-earning a high school graduate", "pct", AID_GROUP,
           note="Former students earning more than the typical high school graduate aged 25 to 34, "
                "10 years after entry."),
    Metric("pell_share", "Share of students with a Pell Grant", "pct",
           note="A common stand-in for the share of lower-income students."),
    Metric("undergrad_enrollment", "Undergraduate enrollment", "count"),
]
METRICS: dict[str, Metric] = {m.key: m for m in _ALL}

# default_rate_3yr is left out on purpose: 99% of schools show exactly 0 in the
# Nov 2026 release, so a chart of it would suggest nobody struggles to repay.
