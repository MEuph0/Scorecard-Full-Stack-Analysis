"""Stage 2: turn raw Scorecard text into typed, validated columns.

The three kinds of "missing" in Scorecard data
----------------------------------------------
1. NULL / blank        The value was not reported or does not apply
                       (e.g. SAT average for an open-admission college).
2. Suppressed         The value EXISTS but the Department of Education hid it
                       because the group of students is small enough that
                       publishing it could identify individuals. Older files
                       spell this "PrivacySuppressed"; the Nov 2026 release
                       uses "PS". We accept both.
3. Invalid             Something we could not parse, or a rate outside 0-1.

All three become SQL NULL in the numeric column, because a number column
cannot hold the word "PrivacySuppressed". But (1) and (2) mean different
things for analysis: "not applicable" vs "too few students to report".
So we keep that difference: each metrics row gets a `suppressed_fields`
list naming the columns that were suppressed. Invalid values are counted
in the quality report so nothing disappears silently.

Why read everything as text first
---------------------------------
pandas guesses types by default. It would turn ZIP "02134" into 2134, OPEID
"00100200" into 100200, and a column with one "PrivacySuppressed" into a
mixed object column. Reading as text and converting ourselves, column by
column, means every conversion rule is written down and tested.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from .columns import ColumnSpec, source_columns

log = logging.getLogger(__name__)

# Both spellings seen in official releases (see decision log, D-007).
SUPPRESSED_TOKENS = {"PrivacySuppressed", "PS"}
NULL_TOKENS = {"", "NULL", "NA", "N/A", "NaN", "nan", "None"}
TRUE_TOKENS = {"1", "1.0", "true", "True", "TRUE"}
FALSE_TOKENS = {"0", "0.0", "false", "False", "FALSE"}


class CleaningError(Exception):
    """Raised for problems that make the whole file unsafe to load."""


@dataclass
class ColumnReport:
    target: str
    sources: list[str]
    type: str
    non_null: int = 0
    null: int = 0
    suppressed: int = 0
    invalid: int = 0
    out_of_range: int = 0
    rounded: int = 0
    invalid_examples: list[str] = field(default_factory=list)


@dataclass
class CleanResult:
    institution: pd.DataFrame
    metrics: pd.DataFrame
    reports: list[ColumnReport]
    row_count: int

    @property
    def suppressed_cells(self) -> int:
        return sum(r.suppressed for r in self.reports)


def read_raw_csv(csv_path: Path, specs: list[ColumnSpec]) -> pd.DataFrame:
    """Read only the columns we need, all as text."""
    wanted = source_columns(specs)
    header = pd.read_csv(csv_path, nrows=0, encoding="utf-8-sig").columns
    # Scorecard has used both upper and lower case headers over the years;
    # match case-insensitively but report with the configured name.
    by_upper = {c.upper(): c for c in header}
    missing = [c for c in wanted if c.upper() not in by_upper]
    if missing:
        raise CleaningError(
            "Columns in config/columns.toml are missing from the file "
            f"(renamed or retired by the Dept. of Education?): {missing}"
        )
    df = pd.read_csv(
        csv_path,
        usecols=[by_upper[c.upper()] for c in wanted],
        dtype=str,
        keep_default_na=False,  # we decide what counts as missing, not pandas
        encoding="utf-8-sig",
        low_memory=False,
    )
    df.columns = [c.upper() for c in df.columns]
    log.info("Read %d rows x %d columns from %s", len(df), len(df.columns), csv_path.name)
    return df


def _normalize(raw: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Strip text; return (values with missing -> NA, suppressed mask)."""
    s = raw.astype("string").str.strip()
    suppressed = s.isin(SUPPRESSED_TOKENS)
    s = s.mask(suppressed | s.isin(NULL_TOKENS))
    return s, suppressed.fillna(False)


def _combine_sources(df: pd.DataFrame, spec: ColumnSpec) -> tuple[pd.Series, pd.Series]:
    """First non-null value across the spec's source columns.

    A row is "suppressed" only if no source had a real value and at least one
    source was suppressed.
    """
    value = None
    any_suppressed = None
    for src in spec.sources:
        v, sup = _normalize(df[src])
        value = v if value is None else value.fillna(v)
        any_suppressed = sup if any_suppressed is None else (any_suppressed | sup)
    return value, any_suppressed & value.isna()


def _to_number(s: pd.Series, rep: ColumnReport) -> pd.Series:
    num = pd.to_numeric(s, errors="coerce")
    bad = s.notna() & num.isna()
    rep.invalid += int(bad.sum())
    rep.invalid_examples += s[bad].unique()[:5].tolist()
    return num


def _convert(s: pd.Series, spec: ColumnSpec, rep: ColumnReport) -> pd.Series:
    t = spec.type
    if t in ("text", "id_text"):
        return s
    if t == "bool":
        out = pd.Series(pd.NA, index=s.index, dtype="boolean")
        out[s.isin(TRUE_TOKENS)] = True
        out[s.isin(FALSE_TOKENS)] = False
        bad = s.notna() & out.isna()
        rep.invalid += int(bad.sum())
        rep.invalid_examples += s[bad].unique()[:5].tolist()
        return out
    num = _to_number(s, rep)
    if t in ("int", "code"):
        frac = num.notna() & (num != num.round())
        rep.rounded += int(frac.sum())
        return num.round().astype("Int64")
    if t == "rate":
        oob = num.notna() & ((num < 0) | (num > 1))
        rep.out_of_range += int(oob.sum())
        return num.mask(oob)
    return num  # numeric


def clean(df: pd.DataFrame, specs: list[ColumnSpec]) -> CleanResult:
    cleaned: dict[str, pd.Series] = {}
    suppressed_masks: dict[str, pd.Series] = {}
    reports: list[ColumnReport] = []

    for spec in specs:
        rep = ColumnReport(spec.target, list(spec.sources), spec.type)
        values, suppressed = _combine_sources(df, spec)
        typed = _convert(values, spec, rep)
        rep.suppressed = int(suppressed.sum())
        rep.non_null = int(typed.notna().sum())
        rep.null = int(typed.isna().sum())
        cleaned[spec.target] = typed
        suppressed_masks[spec.target] = suppressed
        reports.append(rep)

    out = pd.DataFrame(cleaned)

    # Hard rules: break these and the file is not safe to load at all.
    if out["unitid"].isna().any():
        raise CleaningError(f"{int(out['unitid'].isna().sum())} rows have no UNITID")
    dupes = out["unitid"][out["unitid"].duplicated()]
    if not dupes.empty:
        raise CleaningError(f"Duplicate UNITIDs: {dupes.head(10).tolist()}")

    # Text tidy-ups that make the data friendlier downstream.
    if "state" in out:
        out["state"] = out["state"].str.upper()
    if "website" in out:
        out["website"] = out["website"].str.rstrip("/")

    # Parent campus for IPEDS "child" records. An 8-digit UNITID is the
    # parent's 6-digit UNITID plus a 2-digit suffix (Troy University 102368
    # -> Troy University-Dothan Campus 10236803). Their outcomes are copied
    # from the parent, so rankings and totals should leave them out. We only
    # set the link when the parent is in the same file, so the foreign key
    # can always be satisfied.
    candidate = (out["unitid"] // 100).where(out["unitid"] >= 10_000_000)
    out["parent_unitid"] = candidate.where(candidate.isin(out["unitid"])).astype("Int64")

    # suppressed_fields: list of column names that were PrivacySuppressed.
    sup_frame = pd.DataFrame(suppressed_masks).astype(bool)
    names = sup_frame.columns.to_numpy()
    out["suppressed_fields"] = [names[row].tolist() for row in sup_frame.to_numpy(dtype=bool)]

    inst_cols = [s.target for s in specs if s.table == "institution"] + ["parent_unitid"]
    metric_cols = ["unitid"] + [s.target for s in specs if s.table == "metrics"]
    return CleanResult(
        institution=out[inst_cols],
        metrics=out[metric_cols + ["suppressed_fields"]],
        reports=reports,
        row_count=len(out),
    )


def write_report(result: CleanResult, out_dir: Path, title: str) -> Path:
    """Human-readable data quality report (Markdown) plus a CSV of the same."""
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = [vars(r) | {"sources": "+".join(r.sources),
                       "invalid_examples": "; ".join(map(str, r.invalid_examples))}
            for r in result.reports]
    table = pd.DataFrame(rows)
    table["pct_null"] = (100 * table["null"] / result.row_count).round(1)
    table.to_csv(out_dir / "quality_report.csv", index=False)

    lines = [
        f"# Data quality report: {title}",
        "",
        f"Rows: {result.row_count:,}. Suppressed cells: {result.suppressed_cells:,}.",
        "",
        "null = all missing values after cleaning (includes suppressed and invalid).",
        "",
        "| column | type | non-null | % null | suppressed | invalid | out of range | rounded |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in table.itertuples():
        lines.append(
            f"| {r.target} | {r.type} | {r.non_null:,} | {r.pct_null} | {r.suppressed:,} "
            f"| {r.invalid:,} | {r.out_of_range:,} | {r.rounded:,} |"
        )
    path = out_dir / "quality_report.md"
    path.write_text("\n".join(lines) + "\n")
    return path


# --------------------------------------------------------------------------
# Full-width data: every column in the file, for the comparison sandbox.
# --------------------------------------------------------------------------
NUMERIC_API_TYPES = {"integer", "long", "float"}


@dataclass
class FullResult:
    unitids: pd.Series
    json_rows: list[str]          # one JSON object per school, nulls stripped later
    suppressed: list[list[str]]   # suppressed column names per school
    columns: int
    invalid_cells: int


JSON_SLICE_ROWS = 500


def clean_full(csv_path: Path, type_of) -> FullResult:
    """Type every column using the data dictionary and pack each row as JSON.

    `type_of(variable)` returns the dictionary's API type ("integer",
    "float", "string", ...) or None for a column the dictionary doesn't list
    (those stay text). Vectorised per column, so the ~21 million cells take
    seconds rather than minutes.

    Memory: the finished JSON is several hundred MB of text, so it is written
    in slices of rows, and the raw table is released before that starts. Doing
    it all at once ran a 2 GB server out of memory.
    """
    raw = pd.read_csv(csv_path, dtype=str, keep_default_na=False,
                      encoding="utf-8-sig", low_memory=False)
    raw.columns = [c.upper() for c in raw.columns]
    typed: dict[str, pd.Series] = {}
    sup_masks: dict[str, pd.Series] = {}
    invalid = 0
    for col in raw.columns:
        values, sup = _normalize(raw[col])
        if (type_of(col) or "string") in NUMERIC_API_TYPES:
            num = pd.to_numeric(values, errors="coerce")
            bad = values.notna() & num.isna()
            invalid += int(bad.sum())
            typed[col] = num
        else:
            typed[col] = values
        sup_masks[col] = sup
    names = raw.columns.to_numpy()
    unitids = pd.to_numeric(raw["UNITID"]).astype("int64")
    del raw
    frame = pd.DataFrame(typed)
    del typed
    # Types are settled per column above, so slicing cannot change the output.
    json_rows: list[str] = []
    for start in range(0, len(frame), JSON_SLICE_ROWS):
        part = frame.iloc[start:start + JSON_SLICE_ROWS]
        json_rows += part.to_json(orient="records", lines=True, double_precision=10).splitlines()
    sup = pd.DataFrame(sup_masks).to_numpy(dtype=bool)
    return FullResult(
        unitids=unitids,
        json_rows=json_rows,
        suppressed=[names[row].tolist() for row in sup],
        columns=len(names),
        invalid_cells=invalid,
    )
