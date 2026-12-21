"""The numbers behind the report's sentences, and a check that they still hold.

WHY THIS EXISTS: the pipeline reruns on every new release, so the report does
too. Numbers refresh by themselves, but a sentence like "completion says more
about earnings than price does" could quietly become false. check() tests each
claim against the new data and stops the build, naming the sentence to rewrite.
"""
from __future__ import annotations

import pandas as pd

from dashboard.charts import correlation_table, debt_burden_table
from dashboard.data import CONTROLS, median_of, one_vote_each


class ClaimError(RuntimeError):
    """A sentence in the report is no longer supported by the data."""


def by_fifth(df: pd.DataFrame, by: str) -> pd.Series:
    """Median earnings in each fifth of schools, ordered by another measure."""
    pts = one_vote_each(df, by, "median_earnings_10yr")
    return (pts.groupby(pd.qcut(pts[by], 5, labels=False, duplicates="drop"))
            ["median_earnings_10yr"].median())


def partial_corr(df: pd.DataFrame, x: str, y: str, given: str) -> float:
    """Rank correlation of x and y after removing what `given` explains."""
    r = one_vote_each(df, x, y, given)[[x, y, given]].rank().corr()
    top = r.loc[x, y] - r.loc[x, given] * r.loc[y, given]
    return float(top / ((1 - r.loc[x, given] ** 2) * (1 - r.loc[y, given] ** 2)) ** 0.5)


def compute(schools: pd.DataFrame) -> dict:
    """All the numbers the report quotes, from the full set of schools."""
    ba = schools[schools["predominant_degree"] == "Bachelor's"]
    rho = correlation_table(ba)
    rates = ba["admission_rate"].dropna()
    burden = debt_burden_table(schools).set_index(["predominant_degree", "control"])["burden"]
    keys = ["avg_net_price", "median_debt_completers", "completion_rate", "median_earnings_10yr"]
    return dict(
        release=pd.to_datetime(schools["release_date"].max()),
        n_schools=len(schools), n_bachelors=len(ba),
        medians={c: {k: median_of(ba[ba["control"] == c], k)[0] for k in keys} for c in CONTROLS},
        rho_price=rho.loc["avg_net_price", "median_earnings_10yr"],
        rho_completion=rho.loc["completion_rate", "median_earnings_10yr"],
        rho_sat=rho.loc["sat_avg", "median_earnings_10yr"],
        rho_sat_completion=rho.loc["sat_avg", "completion_rate"],
        rho_debt=rho.loc["median_debt_completers", "median_earnings_10yr"],
        partial_price=partial_corr(ba, "avg_net_price", "median_earnings_10yr", "pell_share"),
        partial_completion=partial_corr(ba, "completion_rate", "median_earnings_10yr", "pell_share"),
        price_fifths=by_fifth(ba, "avg_net_price").tolist(),
        completion_fifths=by_fifth(ba, "completion_rate").tolist(),
        n_admission=len(rates), admit_half=float((rates >= 0.5).mean()),
        n_selective=int((rates < 0.2).sum()), selective=float((rates < 0.2).mean()),
        burden={c: float(burden[("Bachelor's", c)]) for c in CONTROLS},
        burden_all=burden,
        n_debt_hidden=int(schools["suppressed_fields"].map(
            lambda f: "median_debt_completers" in (f or [])).sum()),
        n_earnings_hidden=int(schools["suppressed_fields"].map(
            lambda f: "median_earnings_10yr" in (f or [])).sum()),
    )


def check(f: dict) -> None:
    """Stop the build if any written claim stopped being true."""
    pub, non, fp = (f["medians"][c] for c in CONTROLS)
    price, earn = "avg_net_price", "median_earnings_10yr"
    claims = {
        "Public and nonprofit graduates earn about the same (within 5%)":
            abs(pub[earn] / non[earn] - 1) < 0.05,
        "Nonprofits cost at least a third more than publics": non[price] / pub[price] > 1.33,
        "For-profits cost the most, complete the least and earn the least":
            fp[price] > non[price] and fp[earn] < min(pub[earn], non[earn])
            and fp["completion_rate"] < min(pub["completion_rate"], non["completion_rate"]),
        "Completion tracks earnings clearly better than price does":
            f["rho_completion"] - f["rho_price"] > 0.15,
        "The completion link is about twice as strong as the price link":
            1.7 < f["rho_completion"] / f["rho_price"] < 2.3,
        "SAT tracks earnings most strongly, and tracks completion too":
            f["rho_sat"] > f["rho_completion"] and f["rho_sat_completion"] > 0.7,
        "Completion still beats price among schools with similar Pell shares":
            f["partial_completion"] - f["partial_price"] > 0.15,
        "Most colleges admit most applicants": f["admit_half"] > 0.7 and f["selective"] < 0.1,
        "Debt is nearly unrelated to earnings": abs(f["rho_debt"]) < 0.2,
        "For-profit debt weighs most at bachelor's colleges and least at certificate schools":
            f["burden"]["Private for-profit"] > f["burden"]["Private nonprofit"] > f["burden"]["Public"]
            and f["burden_all"].idxmax() == ("Bachelor's", "Private for-profit")
            and f["burden_all"]["Certificate"].max() < f["burden_all"]["Bachelor's"].min(),
    }
    broken = [text for text, holds in claims.items() if not holds]
    if broken:
        raise ClaimError("Rewrite these claims in dashboard/report.py, the data no longer "
                         "supports them:\n- " + "\n- ".join(broken))
