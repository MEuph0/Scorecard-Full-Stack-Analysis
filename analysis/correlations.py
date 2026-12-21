"""Rank correlations between the measures a prospective student cares about.

    python -m analysis.correlations    -> docs/correlations.csv (every pair)

Method notes (the "why"):
* Spearman, not Pearson (computed as Pearson on ranks, so no SciPy needed). Money columns are heavily skewed (a few schools
  earn or cost far more than the rest). Spearman correlates RANKS, so it
  measures "when one goes up, does the other tend to go up?" without a
  handful of outliers dominating.
* Only v_institution_rankable rows, so branch campuses that copy their
  parent's numbers don't count the same school several times.
* A pair needs at least 300 schools with both values, or it is skipped.
* Correlation is not causation: high SAT schools have high earnings partly
  because of who they admit, not only what they teach.
"""
from __future__ import annotations

import itertools

import pandas as pd
import psycopg

from pipeline.settings import PROJECT_ROOT, get_settings

# Official variable -> short readable name. All numeric, from the full JSON.
MEASURES = {
    "ADM_RATE": "admission_rate", "SAT_AVG": "sat_avg", "UGDS": "undergrad_enrollment",
    "TUITIONFEE_IN": "tuition_in_state", "COSTT4_A": "cost_of_attendance",
    "NET_PRICE": "avg_net_price", "PCTPELL": "pell_share", "PCTFLOAN": "federal_loan_share",
    "PAR_ED_PCT_1STGEN": "first_gen_share", "MD_FAMINC": "median_family_income",
    "UG25ABV": "share_age_25_plus", "PPTUG_EF": "part_time_share", "STUFACR": "student_faculty_ratio",
    "AVGFACSAL": "avg_faculty_salary", "INEXPFTE": "instruction_spend_per_fte",
    "RET_FT4": "retention_rate_4yr", "C150_4": "completion_rate_4yr", "C150_L4": "completion_rate_lt4yr",
    "MD_EARN_WNE_P10": "median_earnings_10yr", "GT_THRESHOLD_P6": "share_out_earning_hs_grads_6yr",
    "GRAD_DEBT_MDN": "median_debt_completers", "CDR3": "default_rate_3yr",
    "RPY_3YR_RT_SUPP": "repayment_rate_3yr", "ENDOWBEGIN": "endowment",
}
MIN_PAIRS = 300


def load_frame() -> pd.DataFrame:
    fields = ", ".join(
        f"(f.data->>'{v}')::numeric AS {v}" for v in MEASURES if v != "NET_PRICE")
    q = f"""
        SELECT {fields},
               coalesce((f.data->>'NPT4_PUB')::numeric, (f.data->>'NPT4_PRIV')::numeric) AS NET_PRICE
        FROM v_institution_rankable r
        JOIN institution_metrics_full f ON f.unitid = r.unitid AND f.release_id = r.release_id"""
    with psycopg.connect(get_settings().database_url) as conn:
        cur = conn.execute(q)
        df = pd.DataFrame(cur.fetchall(), columns=[c.name.upper() for c in cur.description])
    return df.astype(float).rename(columns=MEASURES)


def main() -> None:
    df = load_frame()
    rows = []
    for a, b in itertools.combinations(df.columns, 2):
        both = df[[a, b]].dropna()
        if len(both) < MIN_PAIRS:
            continue
        rows.append({"measure_a": a, "measure_b": b, "spearman_rho": round(both[a].rank().corr(both[b].rank()), 3),
                     "n_schools": len(both)})
    out = pd.DataFrame(rows).assign(strength=lambda d: d.spearman_rho.abs()).sort_values("strength", ascending=False)
    path = PROJECT_ROOT / "docs" / "correlations.csv"
    out.drop(columns="strength").to_csv(path, index=False)
    print(f"Wrote {path} ({len(out)} pairs from {len(df)} schools)")
    print(out.head(30).to_string(index=False))
    print("\n-- vs median_earnings_10yr")
    e = out[(out.measure_a == "median_earnings_10yr") | (out.measure_b == "median_earnings_10yr")]
    print(e.to_string(index=False))


if __name__ == "__main__":
    main()
