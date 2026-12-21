"""Load and validate the column map in config/columns.toml.

The column map is the single source of truth for:
  * which raw Scorecard columns we read (clean.py)
  * what PostgreSQL columns exist and their types (schema.py)
  * which table each value lands in (load.py)

Keeping all three driven by one file is deliberate: adding a column to the
project is a one-line config change, not an edit in three places that can
drift out of sync.
"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "columns.toml"

# How each logical type is stored in PostgreSQL, and why:
PG_TYPES = {
    # IDs and ZIPs look numeric but are labels. As integers, "02134" -> 2134.
    "id_text": "text",
    "text": "text",
    # Category codes are tiny (0-99), smallint saves space and joins fast.
    "code": "smallint",
    # Counts and whole-dollar amounts. integer tops out at ~2.1 billion: plenty.
    "int": "integer",
    # numeric is exact (no floating point drift like 0.1 + 0.2 = 0.30000000004).
    "numeric": "numeric",
    # Rates are exact decimals; a CHECK constraint keeps them in [0, 1].
    "rate": "numeric",
    "bool": "boolean",
}

VALID_TABLES = {"institution", "metrics"}


@dataclass(frozen=True)
class ColumnSpec:
    sources: tuple[str, ...]  # one or more raw columns (first non-null wins)
    target: str
    type: str
    table: str
    label: str

    @property
    def pg_type(self) -> str:
        return PG_TYPES[self.type]


def load_columns(path: Path = CONFIG_PATH) -> list[ColumnSpec]:
    with open(path, "rb") as fh:
        raw = tomllib.load(fh)

    specs: list[ColumnSpec] = []
    seen_targets: set[str] = set()
    for entry in raw["column"]:
        sources = entry["source"]
        sources = tuple(sources) if isinstance(sources, list) else (sources,)
        spec = ColumnSpec(
            sources=sources,
            target=entry["target"],
            type=entry["type"],
            table=entry["table"],
            label=entry.get("label", ""),
        )
        # Fail fast on config typos: a bad config should never reach the DB.
        if spec.type not in PG_TYPES:
            raise ValueError(f"{spec.target}: unknown type {spec.type!r}")
        if spec.table not in VALID_TABLES:
            raise ValueError(f"{spec.target}: unknown table {spec.table!r}")
        if spec.target in seen_targets:
            raise ValueError(f"duplicate target column {spec.target!r}")
        seen_targets.add(spec.target)
        specs.append(spec)

    if not any(s.target == "unitid" for s in specs):
        raise ValueError("config must map UNITID -> unitid (it is the primary key)")
    return specs


def source_columns(specs: list[ColumnSpec]) -> list[str]:
    """Every raw column we need to read, in config order, no duplicates."""
    out: list[str] = []
    for s in specs:
        for src in s.sources:
            if src not in out:
                out.append(src)
    return out
