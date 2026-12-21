"""Build a catalog of every Scorecard column: meaning, category, type, and
how much data the newest loaded release actually has for it.

    python -m analysis.column_catalog     -> docs/column_catalog.csv

Why from the database and not the raw file: it reuses what the pipeline
already cleaned (PS/NA handled), and it reruns in seconds after each release.
"""
from __future__ import annotations

import pandas as pd
import psycopg

from pipeline.columns import load_columns
from pipeline.settings import PROJECT_ROOT, get_settings

QUERY = """
WITH latest AS (SELECT max(release_id) AS rid FROM data_release),
schools AS (SELECT count(*)::numeric AS n FROM institution_metrics_full, latest WHERE release_id = rid),
filled AS (
    SELECT k AS variable, count(*) AS n_filled
    FROM institution_metrics_full f, latest, jsonb_object_keys(f.data) k
    WHERE f.release_id = latest.rid GROUP BY k),
supp AS (
    SELECT s AS variable, count(*) AS n_suppressed
    FROM institution_metrics_full f, latest, unnest(f.suppressed_fields) s
    WHERE f.release_id = latest.rid GROUP BY s)
SELECT d.variable, d.category, d.description, d.api_name, d.api_type, d.source,
       d.shown_on_site,
       round(100 * coalesce(filled.n_filled, 0) / schools.n, 1)    AS pct_filled,
       round(100 * coalesce(supp.n_suppressed, 0) / schools.n, 1)  AS pct_suppressed,
       (SELECT count(*) FROM data_dictionary_value v WHERE v.variable = d.variable) AS n_code_labels
FROM data_dictionary d CROSS JOIN schools
LEFT JOIN filled USING (variable) LEFT JOIN supp USING (variable)
ORDER BY d.category, d.variable
"""


def main() -> None:
    with psycopg.connect(get_settings().database_url) as conn:
        cur = conn.execute(QUERY)
        df = pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])
    curated = {src: s.target for s in load_columns() for src in s.sources}
    df["curated_column"] = df["variable"].map(curated)
    out = PROJECT_ROOT / "docs" / "column_catalog.csv"
    df.to_csv(out, index=False)
    print(f"Wrote {out} ({len(df)} columns)")
    summary = df.groupby("category").agg(
        columns=("variable", "count"),
        shown_on_site=("shown_on_site", "sum"),
        with_data=("pct_filled", lambda s: int((s > 0).sum())),
        at_least_half_filled=("pct_filled", lambda s: int((s >= 50).sum())),
    ).sort_values("columns", ascending=False)
    print(summary.to_string())


if __name__ == "__main__":
    main()
