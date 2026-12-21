"""Tests for the chart data rules. No database needed: a small table goes in.

The rules worth pinning down are the ones that would be silently wrong, such
as one earnings number being counted once per campus.
"""
import pandas as pd
import pytest

from dashboard import charts, findings
from dashboard.data import median_of, missing_reason, one_vote_each, tidy
from dashboard.metrics import METRICS


def make(rows):
    base = {k: None for k in ["admission_rate", "sat_avg", "undergrad_enrollment", "pell_share",
                              "avg_net_price", "cost_of_attendance", "completion_rate_4yr",
                              "completion_rate_lt4yr", "median_debt_completers", "median_earnings_10yr",
                              "TRANS_4", "TRANS_L4", "GT_THRESHOLD_P10", "PCIP12", "PCIP51"]}
    base |= dict(city="X", state="PA", control="Public", predominant_degree="Bachelor's",
                 suppressed_fields=[], threshold_hidden=False, release_date="2026-11-02")
    return tidy(pd.DataFrame([base | dict(unitid=i, opeid6=str(i), name=f"School {i}") | r
                              for i, r in enumerate(rows)]))


@pytest.fixture
def system():
    """Two campuses sharing one aid ID and one earnings number, plus a loner."""
    return make([
        dict(opeid6="A", undergrad_enrollment=100, median_earnings_10yr=50000, avg_net_price=10000),
        dict(opeid6="A", undergrad_enrollment=900, median_earnings_10yr=50000, avg_net_price=20000),
        dict(opeid6="B", undergrad_enrollment=500, median_earnings_10yr=80000, avg_net_price=30000)])


def test_shared_earnings_count_once_using_the_largest_campus(system):
    kept = one_vote_each(system, "median_earnings_10yr")
    assert kept["unitid"].tolist() == [1, 2]
    assert median_of(system, "median_earnings_10yr") == (65000, 2)


def test_campus_level_measures_keep_every_campus(system):
    assert median_of(system, "avg_net_price") == (20000, 3)


def test_largest_campus_is_chosen_among_those_with_data():
    df = make([dict(opeid6="A", undergrad_enrollment=900, median_earnings_10yr=50000),
               dict(opeid6="A", undergrad_enrollment=100, median_earnings_10yr=50000, avg_net_price=9000)])
    assert one_vote_each(df, "avg_net_price", "median_earnings_10yr")["unitid"].tolist() == [1]


def test_completion_combines_both_source_columns():
    df = make([dict(completion_rate_4yr=0.6), dict(completion_rate_lt4yr=0.3), {}])
    assert df["completion_rate"].tolist()[:2] == [0.6, 0.3]
    assert pd.isna(df["completion_rate"][2])


def test_admission_bands_are_left_closed_and_hold_everyone():
    df = make([dict(admission_rate=r) for r in (0, 0.1, 0.5, 0.999, 1.0)])
    counts = list(charts.admission_histogram(df).data[0].y)
    assert counts == [1, 1, 0, 0, 0, 1, 0, 0, 0, 2]


def test_debt_burden_is_the_same_with_and_without_a_degree_filter():
    """The big associate's campus must not push its bachelor's siblings out."""
    rows = [dict(opeid6=str(i), undergrad_enrollment=100, median_debt_completers=1000 * (i + 1),
                 median_earnings_10yr=50000) for i in range(12)]
    rows += [r | dict(undergrad_enrollment=900, predominant_degree="Associate's") for r in rows[:6]]
    df = make(rows)
    ba = lambda t: t[t["predominant_degree"] == "Bachelor's"][["burden", "schools"]].values.tolist()
    alone = charts.debt_burden_table(df[df["predominant_degree"] == "Bachelor's"])
    assert ba(charts.debt_burden_table(df)) == ba(alone) and ba(alone)[0][1] == 12


def test_empty_filter_gives_a_message_not_a_crash(system):
    none = system.iloc[0:0]
    for fig in (charts.sector_bars(none, "avg_net_price"), charts.metric_scatter(none, "avg_net_price", "pell_share"),
                charts.admission_histogram(none), charts.debt_burden(none),
                charts.correlation_heatmap(none), charts.compare_schools(system, [], list(METRICS))):
        assert fig.layout.height


def test_percentile_of_the_middle_school_is_50():
    df = make([dict(avg_net_price=p) for p in (1, 2, 3, 4, 5)])
    assert charts.percentiles(df, [2], ["avg_net_price"])["percentile"].tolist() == [50]


def test_missing_reason_separates_hidden_from_not_reported():
    df = make([dict(suppressed_fields=["median_earnings_10yr"])])
    assert missing_reason(df.iloc[0], "median_earnings_10yr") == "Hidden for privacy"
    assert missing_reason(df.iloc[0], "avg_net_price") == "Not reported"


def test_partial_correlation_removes_a_shared_cause():
    # y and x both follow z exactly in rank, apart from independent wobble.
    n = 400
    z = pd.Series(range(n))
    df = make([dict(pell_share=i / n, avg_net_price=i + 40 * ((i * 7919) % 13),
                    completion_rate_4yr=(i + 40 * ((i * 104729) % 11)) / 2000) for i in z])
    assert df["avg_net_price"].rank().corr(df["completion_rate"].rank()) > 0.3
    assert abs(findings.partial_corr(df, "avg_net_price", "completion_rate", "pell_share")) < 0.15


def good_findings():
    med = lambda p, c, e: dict(avg_net_price=p, completion_rate=c, median_earnings_10yr=e)
    idx = pd.MultiIndex.from_tuples([("Bachelor's", "Public"), ("Bachelor's", "Private nonprofit"),
                                     ("Bachelor's", "Private for-profit"), ("Certificate", "Public")])
    return dict(medians={"Public": med(14, .5, 58), "Private nonprofit": med(23, .6, 59),
                         "Private for-profit": med(32, .4, 46)},
                rho_price=.3, rho_completion=.6, rho_debt=-.1, rho_sat=.7, rho_sat_completion=.8, partial_price=.1, partial_completion=.5,
                admit_half=.84, selective=.05, burden={"Public": .3, "Private nonprofit": .4,
                                                       "Private for-profit": .6},
                burden_all=pd.Series([.3, .4, .6, .2], index=idx))


def test_report_stops_when_a_claim_is_no_longer_true():
    findings.check_bachelors(good_findings())
    with pytest.raises(findings.ClaimError, match="Completion tracks earnings"):
        findings.check_bachelors(good_findings() | dict(rho_completion=0.3))


def test_main_field_needs_half_of_the_awards():
    df = make([dict(PCIP12=1.0), dict(PCIP12=0.4, PCIP51=0.6), dict(PCIP12=0.45, PCIP51=0.4), {}])
    assert df["main_field"].tolist() == ["Beauty, personal care and cooking", "Health",
                                         "No single main field", "No single main field"]


def test_explained_is_one_for_perfect_groups_and_zero_for_equal_ones():
    df = make([dict(median_earnings_10yr=v) for v in (1, 1, 5, 5)])
    explained = lambda g: findings.explained(df, pd.Series(g, index=df.index), "median_earnings_10yr")
    assert explained(["a", "a", "b", "b"]) == pytest.approx(1)
    assert explained(["a", "b", "a", "b"]) == pytest.approx(0)


def test_hidden_threshold_is_reported_as_hidden():
    df = make([dict(threshold_hidden=True), {}])
    assert missing_reason(df.iloc[0], "beats_hs_share") == "Hidden for privacy"
    assert missing_reason(df.iloc[1], "beats_hs_share") == "Not reported"


def test_finish_and_transfer_shares_are_averages_that_add_up():
    df = make([dict(completion_rate_lt4yr=0.2 + 0.05 * (i % 4), TRANS_L4=0.1) for i in range(12)])
    row = charts.finish_or_transfer_table(df).loc["Public"]
    assert row["finished"] == pytest.approx(0.275) and row["transferred"] == pytest.approx(0.1)
