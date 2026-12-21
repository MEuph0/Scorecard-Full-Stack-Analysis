"""Stage 4: write one cleaned release into PostgreSQL.

Rerun rules (what makes the pipeline safe to run again and again)
-----------------------------------------------------------------
* Same file again (same SHA-256)  -> skip, nothing changes. Use --force to
  replace that release's rows, e.g. after changing cleaning rules.
* New file                        -> new data_release row, institutions are
  upserted (newest attributes win), a new set of metrics rows is added.
  Older releases stay, which builds history over time.
* Everything happens in ONE transaction. If anything fails halfway, PostgreSQL
  rolls it all back: the database is never left with half a release.

Speed: rows go in with COPY (PostgreSQL's bulk-load protocol, far faster
than one INSERT per row) into a temporary staging table, then a single
INSERT ... SELECT moves them into the real table. Staging lets us use
ON CONFLICT for the upsert, which COPY alone cannot do.
"""
from __future__ import annotations

import logging

import pandas as pd
import psycopg
from psycopg import sql

from .clean import CleanResult, FullResult
from .columns import ColumnSpec
from .dictionary import Dictionary
from .download import AcquiredFile
from .schema import LOOKUPS, apply_schema

log = logging.getLogger(__name__)


def _py(v):
    """pandas missing values -> None, numpy scalars -> plain Python."""
    if isinstance(v, list):
        return v
    if v is None or v is pd.NA or (isinstance(v, float) and pd.isna(v)):
        return None
    return v.item() if hasattr(v, "item") else v


def _copy_rows(cur, table: str, df: pd.DataFrame) -> None:
    cols = sql.SQL(", ").join(map(sql.Identifier, df.columns))
    stmt = sql.SQL("COPY {} ({}) FROM STDIN").format(sql.Identifier(table), cols)
    with cur.copy(stmt) as copy:
        for row in df.itertuples(index=False, name=None):
            copy.write_row([_py(v) for v in row])


def _load_dictionary(cur, d: Dictionary) -> None:
    """Replace the dictionary tables with the newest official version."""
    cur.execute("TRUNCATE data_dictionary CASCADE")
    _copy_rows(cur, "data_dictionary", d.variables)
    vals = d.values[d.values["variable"].isin(d.variables["variable"])]
    _copy_rows(cur, "data_dictionary_value", vals)
    log.info("Loaded data dictionary: %d variables, %d code labels", len(d.variables), len(vals))


def _sync_lookups(cur, inst: pd.DataFrame, d: Dictionary | None) -> None:
    """Fill official labels, and make sure every code in the file has a row.

    A code with no short label uses the official wording; a code missing from
    the dictionary too gets a placeholder and a warning instead of failing.
    """
    for col, (table, variable, _seeds) in LOOKUPS.items():
        t = sql.Identifier(table)
        official = d.labels_for(variable) if d else {}
        for code, label in official.items():
            cur.execute(sql.SQL(
                "INSERT INTO {} (code, label, official_label) VALUES (%s, %s, %s) "
                "ON CONFLICT (code) DO UPDATE SET official_label = EXCLUDED.official_label"
            ).format(t), (code, label, label))
        if col not in inst:
            continue
        cur.execute(sql.SQL("SELECT code FROM {}").format(t))
        known = {r[0] for r in cur.fetchall()}
        for code in sorted({int(c) for c in inst[col].dropna().unique()} - known):
            log.warning("%s: code %s not in dictionary, adding placeholder label", table, code)
            cur.execute(sql.SQL("INSERT INTO {} (code, label) VALUES (%s, %s)").format(t),
                        (code, f"Unknown code {code}"))


def _load_full(cur, release_id: int, full: FullResult) -> None:
    """COPY one JSON line per school, then strip nulls inside PostgreSQL."""
    cur.execute("CREATE TEMP TABLE stage_full (unitid integer, data jsonb, sup text[]) ON COMMIT DROP")
    with cur.copy("COPY stage_full (unitid, data, sup) FROM STDIN") as copy:
        for uid, js, sup in zip(full.unitids, full.json_rows, full.suppressed):
            copy.write_row((int(uid), js, sup))
    cur.execute(
        "INSERT INTO institution_metrics_full (release_id, unitid, data, suppressed_fields) "
        "SELECT %s, unitid, jsonb_strip_nulls(data), sup FROM stage_full", (release_id,))
    log.info("Loaded full-width data: %d schools x %d columns", len(full.json_rows), full.columns)


def already_loaded(database_url: str, sha256: str) -> bool:
    """True if a release with this hash is in the database (False if the schema is new)."""
    with psycopg.connect(database_url) as conn, conn.cursor() as cur:
        cur.execute("SELECT to_regclass('data_release') IS NOT NULL")
        if not cur.fetchone()[0]:
            return False
    with psycopg.connect(database_url) as conn:
        return find_release(conn, sha256) is not None


def find_release(conn, sha256: str) -> int | None:
    with conn.cursor() as cur:
        cur.execute("SELECT release_id FROM data_release WHERE file_sha256 = %s", (sha256,))
        row = cur.fetchone()
    return row[0] if row else None


def load_release(
    database_url: str,
    specs: list[ColumnSpec],
    acquired: AcquiredFile,
    result: CleanResult,
    full: FullResult | None = None,
    dictionary: Dictionary | None = None,
    force: bool = False,
) -> int | None:
    """Load a release. Returns its release_id, or None if skipped."""
    with psycopg.connect(database_url) as conn:  # commits on success, rolls back on error
        apply_schema(conn, specs)
        with conn.cursor() as cur:
            if dictionary is not None:
                _load_dictionary(cur, dictionary)
            _sync_lookups(cur, result.institution, dictionary)
        existing = find_release(conn, acquired.sha256)
        if existing and not force:
            log.info("Release %s already loaded (release_id=%s). Use --force to reload.",
                     acquired.zip_path.name, existing)
            return None

        with conn.cursor() as cur:
            if existing:
                log.info("--force: replacing metrics for release_id=%s", existing)
                cur.execute("DELETE FROM institution_metrics WHERE release_id = %s", (existing,))
                cur.execute("DELETE FROM institution_metrics_full WHERE release_id = %s", (existing,))
                cur.execute(
                    "UPDATE data_release SET row_count=%s, suppressed_cell_count=%s, "
                    "loaded_at=now() WHERE release_id=%s",
                    (result.row_count, result.suppressed_cells, existing),
                )
                release_id = existing
            else:
                cur.execute(
                    "INSERT INTO data_release (file_name, file_sha256, source_url, release_date,"
                    " row_count, suppressed_cell_count) VALUES (%s,%s,%s,%s,%s,%s)"
                    " RETURNING release_id",
                    (acquired.zip_path.name, acquired.sha256, acquired.source_url,
                     acquired.release_date, result.row_count, result.suppressed_cells),
                )
                release_id = cur.fetchone()[0]

            # ---- institutions: stage, then upsert
            inst = result.institution
            cur.execute("CREATE TEMP TABLE stage_inst (LIKE institution INCLUDING DEFAULTS) ON COMMIT DROP")
            cur.execute("ALTER TABLE stage_inst ALTER first_release_id DROP NOT NULL,"
                        " ALTER last_release_id DROP NOT NULL")
            _copy_rows(cur, "stage_inst", inst)
            cols = [c for c in inst.columns if c != "parent_unitid"]
            ident = sql.SQL(", ").join(map(sql.Identifier, cols))
            updates = sql.SQL(", ").join(
                sql.SQL("{c} = EXCLUDED.{c}").format(c=sql.Identifier(c)) for c in cols if c != "unitid"
            )
            # Only overwrite attributes if this release is at least as new (by
            # release date, then load order) as the one that last wrote them,
            # so loading an OLD file later can't roll a school's name back.
            cur.execute(sql.SQL(
                "INSERT INTO institution ({ident}, first_release_id, last_release_id) "
                "SELECT {ident}, %(rid)s, %(rid)s FROM stage_inst "
                "ON CONFLICT (unitid) DO UPDATE SET {updates}, "
                "last_release_id = EXCLUDED.last_release_id, updated_at = now() "
                "WHERE (SELECT (COALESCE(release_date, '-infinity'), release_id) "
                "       FROM data_release WHERE release_id = institution.last_release_id) "
                "   <= (SELECT (COALESCE(release_date, '-infinity'), release_id) "
                "       FROM data_release WHERE release_id = EXCLUDED.last_release_id)"
            ).format(ident=ident, updates=updates), {"rid": release_id})

            # ---- parent links, set in a second step so every parent row
            # already exists when the foreign key is checked
            cur.execute(
                "UPDATE institution i SET parent_unitid = s.parent_unitid "
                "FROM stage_inst s WHERE s.unitid = i.unitid "
                "AND i.last_release_id = %s "
                "AND i.parent_unitid IS DISTINCT FROM s.parent_unitid", (release_id,))

            # ---- metrics: plain insert, tagged with this release
            metrics = result.metrics.assign(release_id=release_id)
            _copy_rows(cur, "institution_metrics", metrics)
            if full is not None:
                _load_full(cur, release_id, full)

        log.info("Loaded release_id=%s: %d institutions, %d metric rows",
                 release_id, len(inst), len(metrics))
        return release_id
