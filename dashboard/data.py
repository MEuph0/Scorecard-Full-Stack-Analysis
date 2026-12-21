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

# Official two-digit field codes (CIP) and readable names. The data has one column
# per field, PCIP01 to PCIP54, with the share of a school's awards in that field.
FIELDS = {
    "01": "Agriculture", "03": "Natural resources", "04": "Architecture",
    "05": "Area and cultural studies", "09": "Communication", "10": "Communications technology",
    "11": "Computing", "12": "Beauty, personal care and cooking", "13": "Education",
    "14": "Engineering", "15": "Engineering technology", "16": "Languages",
    "19": "Family and consumer sciences", "22": "Law", "23": "English", "24": "Liberal arts",
    "25": "Library science", "26": "Biology", "27": "Mathematics", "29": "Military technologies",
    "30": "Interdisciplinary studies", "31": "Parks and fitness", "38": "Philosophy",
    "39": "Religious vocations", "40": "Physical sciences", "41": "Science technologies",
    "42": "Psychology", "43": "Security and protection", "44": "Public administration",
    "45": "Social sciences", "46": "Construction trades", "47": "Repair and mechanics",
    "48": "Precision production", "49": "Transportation", "50": "Visual and performing arts",
    "51": "Health", "52": "Business", "54": "History",
}
MIXED = "No single main field"

_COLUMNS = """unitid, opeid6, name, city, state, control, predominant_degree,
    admission_rate, sat_avg, undergrad_enrollment, pell_share, avg_net_price,
    cost_of_attendance, completion_rate_4yr, completion_rate_lt4yr,
    median_debt_completers, median_earnings_10yr, suppressed_fields, release_date"""


def load_schools() -> pd.DataFrame:
    """Every operating school in the newest release, one row per campus.

    v_institution_rankable already leaves out the 470 branch records that copy
    their parent. Closed schools are dropped here: nobody can enroll in them.
    """
    pcip = [f"PCIP{code}" for code in FIELDS]
    extra = ", ".join(f'"{v}" float' for v in ["TRANS_4", "TRANS_L4", "GT_THRESHOLD_P10", *pcip])
    # The JSON columns are read with ONE jsonb_to_record per school. Writing
    # data->>'PCIP01', data->>'PCIP03' and so on looks the same, but PostgreSQL
    # then unpacks the whole 3,379-key document again for every column.
    query = f"""
        SELECT s.*, x.*,
               'GT_THRESHOLD_P10' = ANY(f.suppressed_fields) AS threshold_hidden
        FROM (SELECT {_COLUMNS}, release_id FROM v_institution_rankable WHERE is_operating) s
        LEFT JOIN institution_metrics_full f USING (unitid, release_id)
        LEFT JOIN LATERAL jsonb_to_record(f.data) AS x({extra}) ON true
        ORDER BY s.unitid"""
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
    df["transfer_rate"] = pd.to_numeric(df["TRANS_4"]).fillna(pd.to_numeric(df["TRANS_L4"]))
    df["beats_hs_share"] = df["GT_THRESHOLD_P10"]
    df["suppressed_fields"] = [
        [*(fields or []), "beats_hs_share"] if hidden is True else list(fields or [])
        for fields, hidden in zip(df["suppressed_fields"], df["threshold_hidden"])]
    df["main_field"] = main_field(df)
    for key in METRICS:
        # PostgreSQL numeric arrives as Python Decimal; the charts need floats.
        df[key] = pd.to_numeric(df[key]).astype("float64")
    return df


def main_field(df: pd.DataFrame) -> pd.Series:
    """The field with at least half of a school's awards, or MIXED if none has.

    Half is the natural cut: at most one field can pass it, barring an exact tie.
    """
    shares = df[[c for c in df if c.startswith("PCIP")]].astype("float64").fillna(0.0)
    names = shares.idxmax(axis=1).str.removeprefix("PCIP").map(FIELDS)
    return names.where(shares.max(axis=1) >= 0.5, MIXED)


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
