"""The numbers behind the report's sentences, and a check that they still hold.

WHY THIS EXISTS: the pipeline reruns on every new release, so the report does
too. Numbers refresh by themselves, but a sentence like "completion says more
about earnings than price does" could quietly become false. check() tests each
claim against the new data and stops the build, naming the sentence to rewrite.
"""
from __future__ import annotations

import pandas as pd

from dashboard.charts import (correlation_table, debt_burden_table, field_group, field_table,
                              finish_or_transfer_table, low_payoff_table)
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


def compute_bachelors(schools: pd.DataFrame) -> dict:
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


def check_bachelors(f: dict) -> None:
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
    _require(claims, "dashboard/report_bachelors.py")


def _require(claims: dict[str, bool], where: str) -> None:
    broken = [text for text, holds in claims.items() if not holds]
    if broken:
        raise ClaimError(f"Rewrite these claims in {where}, the data no longer "
                         "supports them:\n- " + "\n- ".join(broken))


def explained(df: pd.DataFrame, group: pd.Series, y: str) -> float:
    """Share of the differences in rank of y that a grouping accounts for (0-1).

    This is eta squared: 0 means the groups are alike, 1 means a school's group
    tells you its exact rank. It works for names (fields) as well as for
    numbers cut into bands (price), which is what makes the two comparable.
    """
    rank = df[y].rank()
    return float(((rank.groupby(group).transform("mean") - rank.mean()) ** 2).sum()
                 / ((rank - rank.mean()) ** 2).sum())


def compute_two_year(schools: pd.DataFrame) -> dict:
    """All the numbers the community college and certificate report quotes."""
    earn, price = "median_earnings_10yr", "avg_net_price"
    both = schools[schools["predominant_degree"].isin(["Associate's", "Certificate"])]
    assoc = both[both["predominant_degree"] == "Associate's"]
    cert = both[both["predominant_degree"] == "Certificate"]
    priced = one_vote_each(cert, price, earn)
    fifth = pd.qcut(priced[price], 5, labels=False)
    groups = priced["main_field"].map(field_group)
    fp = (priced["control"] == "Private for-profit").to_numpy()
    fp_fifth = pd.qcut(priced.loc[fp, price], 5, labels=False)
    health = cert[cert["main_field"] == "Health"]
    keys = [price, "median_debt_completers", "completion_rate", earn]
    return dict(
        release=pd.to_datetime(schools["release_date"].max()),
        n_schools=len(both), n_assoc=len(assoc), n_cert=len(cert),
        medians={c: {k: median_of(assoc[assoc["control"] == c], k)[0] for k in keys} for c in CONTROLS},
        fields=field_table(cert).set_index("main_field")["earnings"],
        field_counts=field_table(cert).set_index("main_field")["schools"],
        price_fifths=by_fifth(cert, price).tolist(),
        by_field=explained(priced, groups, earn), by_price=explained(priced, fifth, earn),
        by_field_fp=explained(priced[fp], groups[fp], earn),
        by_price_fp=explained(priced[fp], fp_fifth, earn),
        health={c: median_of(health[health["control"] == c], earn)[0] for c in CONTROLS},
        moves=finish_or_transfer_table(assoc),
        rho_completion=correlation_table(cert).loc["completion_rate", earn],
        rho_completion_assoc=correlation_table(assoc).loc["completion_rate", earn],
        low=low_payoff_table(both).set_index(["predominant_degree", "control"])["low"],
        burden=debt_burden_table(both).set_index(["predominant_degree", "control"])["burden"],
        n_earnings_hidden=int(both["suppressed_fields"].map(lambda f: earn in (f or [])).sum()),
        n_np_assoc=int((assoc["control"] == "Private nonprofit").sum()),
        n_np_health=int(((assoc["control"] == "Private nonprofit") & (assoc["main_field"] == "Health")).sum()),
        n_public_cert=int((cert["control"] == "Public").sum()),
    )


def burden_near_quarter(burden: pd.Series) -> bool:
    return bool(burden["Certificate"].between(0.2, 0.3).all()
                and burden.idxmax() == ("Associate's", "Private for-profit"))


def check_two_year(f: dict) -> None:
    pub, non, fp = (f["medians"][c] for c in CONTROLS)
    price, earn = "avg_net_price", "median_earnings_10yr"
    fifths, fields, low = f["price_fifths"], f["fields"], f["low"]
    beauty = "Beauty, personal care and cooking"
    _require({
        "Field accounts for about half of the earnings differences, price for almost none":
            0.45 < f["by_field"] < 0.55 and f["by_price"] < 0.08,
        "Field still beats price among for-profit schools alone":
            f["by_field_fp"] > 1.5 * f["by_price_fp"],
        "Repair and mechanics schools earn the most, beauty and cooking schools the least":
            fields.idxmax() == "Repair and mechanics" and fields.idxmin() == beauty,
        "The most expensive fifth of certificate schools earns no more than the cheapest":
            fifths[-1] <= fifths[0],
        "Nonprofit health schools earn most and for-profit ones least":
            f["health"]["Private nonprofit"] > f["health"]["Public"] > f["health"]["Private for-profit"],
        "For-profit associate's colleges cost over three times as much as public ones":
            fp[price] > 3 * pub[price],
        "Their former students earn slightly less (within 10%)": 0.9 < fp[earn] / pub[earn] < 1,
        "Their debt is higher": fp["median_debt_completers"] > 1.3 * pub["median_debt_completers"],
        "About half of public associate's students finish or transfer":
            0.45 < f["moves"].loc["Public", ["finished", "transferred"]].sum() < 0.55,
        "Most for-profit colleges report no transfers": f["moves"].loc["Private for-profit", "no_transfers"] > 0.5,
        "Completion says little about earnings here":
            abs(f["rho_completion"]) < 0.25 and abs(f["rho_completion_assoc"]) < 0.25,
        "Certificate debt is about a quarter of a year's pay everywhere, for-profit associate's debt higher":
            burden_near_quarter(f["burden"]),
        "At most for-profit certificate schools, most earn less than a high school graduate":
            low[("Certificate", "Private for-profit")] > 0.5
            and low.drop(("Certificate", "Private for-profit")).max() < 0.25,
    }, "dashboard/report_two_year.py")
