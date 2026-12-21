"""Read the schools from PostgreSQL into one tidy pandas DataFrame.

WHY ONE DATAFRAME IN MEMORY: the view has about 5,800 rows. Filtering that in
pandas takes a millisecond or two, while a database round trip for every
dropdown click would be slower and would need connection pooling. The website
can move this behind an API later without the charts changing, because every
chart takes a DataFrame and does not care where it came from.
"""
from __future__ import annotations

import pandas as pd
import psycopg

from dashboard.metrics import AID_GROUP, METRICS
from pipeline.settings import get_settings

DEGREES = ["Bachelor's", "Associate's", "Certificate", "Graduate only"]
CONTROLS = ["Public", "Private nonprofit", "Private for-profit"]

_COLUMNS = """unitid, opeid6, name, city, state, control, predominant_degree,
    admission_rate, sat_avg, undergrad_enrollment, pell_share, avg_net_price,
    cost_of_attendance, completion_rate_4yr, completion_rate_lt4yr,
    median_debt_completers, median_earnings_10yr, suppressed_fields, release_date"""


def load_schools() -> pd.DataFrame:
    """Every operating school in the newest release, one row per campus.

    v_institution_rankable already leaves out the 470 branch records that copy
    their parent. Closed schools are dropped here: nobody can enroll in them.
    """
    query = f"SELECT {_COLUMNS} FROM v_institution_rankable WHERE is_operating ORDER BY unitid"
    with psycopg.connect(get_settings().database_url) as conn:
        cur = conn.execute(query)
        df = pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])
    return tidy(df)


def tidy(df: pd.DataFrame) -> pd.DataFrame:
    """Pure function (no database), so the tests can call it directly."""
    df = df.copy()
    # Four-year and shorter schools report completion in two separate columns
    # and never both, so one combined column loses nothing.
    df["completion_rate"] = df["completion_rate_4yr"].where(
        df["completion_rate_4yr"].notna(), df["completion_rate_lt4yr"])
    for key in METRICS:
        # PostgreSQL numeric arrives as Python Decimal; the charts need floats.
        df[key] = pd.to_numeric(df[key]).astype("float64")
    return df


def one_vote_each(df: pd.DataFrame, *keys: str) -> pd.DataFrame:
    """Rows to use when analysing the measures in `keys`.

    Rows missing any of the measures are dropped. If any measure is shared by
    an aid group, only the largest campus of each group stays.
    """
    out = df.dropna(subset=list(keys))
    if any(METRICS[k].level == AID_GROUP for k in keys):
        out = (out.sort_values(["undergrad_enrollment", "unitid"],
                               ascending=[False, True], na_position="last")
                  .drop_duplicates("opeid6").sort_values("unitid"))
    return out


def median_of(df: pd.DataFrame, key: str) -> tuple[float | None, int]:
    """(median, number of schools behind it), counting each number once."""
    values = one_vote_each(df, key)[key]
    return (float(values.median()) if len(values) else None), len(values)


def missing_reason(row: pd.Series, key: str) -> str:
    """Why a value is blank: hidden for privacy, or never reported."""
    return "Hidden for privacy" if key in (row["suppressed_fields"] or []) else "Not reported"
