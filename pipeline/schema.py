"""Stage 3: create or migrate the PostgreSQL schema.

Table design (see docs/DESIGN.md for the full reasoning)
--------------------------------------------------------
data_release          one row per loaded Scorecard file (provenance)
institution           one row per campus: who it is (name, location, type)
institution_metrics   one row per campus PER RELEASE: how it performs
lookup_*              code -> label tables for category columns
v_institution_latest  convenience view: each campus with its newest metrics
                      and human-readable labels (what the website will query)

Why split identity from metrics: a college's name and location rarely
change, but its tuition, earnings and completion rates change every release.
Keying metrics by (release_id, unitid) lets history pile up across reruns,
which is what makes trend charts possible later.

Why the DDL is generated: the column list lives in config/columns.toml. The
fixed parts (keys, lookups) are written here by hand; the per-column parts
are generated, so the database always matches the config.

Migrations are idempotent: CREATE TABLE IF NOT EXISTS + ADD COLUMN IF NOT
EXISTS. Running this on an existing database only adds what is new.
Run `python -m pipeline.schema` to print the full DDL into sql/schema.sql.
"""
from __future__ import annotations

from .columns import CONFIG_PATH, ColumnSpec, load_columns
from .settings import PROJECT_ROOT

# Category columns -> (lookup table, dictionary variable, short labels).
# Short labels are hand-written for charts and dropdowns. The dictionary's
# full wording goes into `official_label` on every run, and any code the
# short list doesn't cover gets the official wording as its label too.
LOOKUPS = {
    "control_code": ("lookup_control", "CONTROL",
                     {1: "Public", 2: "Private nonprofit", 3: "Private for-profit"}),
    "predominant_degree_code": ("lookup_predominant_degree", "PREDDEG",
                                {0: "Not classified", 1: "Certificate", 2: "Associate's",
                                 3: "Bachelor's", 4: "Graduate only"}),
    "highest_degree_code": ("lookup_highest_degree", "HIGHDEG",
                            {0: "Non-degree", 1: "Certificate", 2: "Associate's",
                             3: "Bachelor's", 4: "Graduate"}),
    "region_code": ("lookup_region", "REGION",
                    {0: "U.S. Service Schools", 1: "New England", 2: "Mid East",
                     3: "Great Lakes", 4: "Plains", 5: "Southeast", 6: "Southwest",
                     7: "Rocky Mountains", 8: "Far West", 9: "Outlying Areas"}),
    "locale_code": ("lookup_locale", "LOCALE",
                    {-3: "Not available",  # IPEDS convention for "item not available"
                     11: "City: Large", 12: "City: Midsize", 13: "City: Small",
                     21: "Suburb: Large", 22: "Suburb: Midsize", 23: "Suburb: Small",
                     31: "Town: Fringe", 32: "Town: Distant", 33: "Town: Remote",
                     41: "Rural: Fringe", 42: "Rural: Distant", 43: "Rural: Remote"}),
    "carnegie_basic_code": ("lookup_carnegie_basic", "CCBASIC", {}),  # 35 codes: official only
}
LOOKUP_FOR_COLUMN = {col: t[0] for col, t in LOOKUPS.items()}
VIEW_LABEL_NAME = {
    "control_code": "control", "predominant_degree_code": "predominant_degree",
    "highest_degree_code": "highest_degree", "region_code": "region",
    "locale_code": "locale", "carnegie_basic_code": "carnegie_basic",
}

BASE_DDL = """
CREATE TABLE IF NOT EXISTS data_release (
    release_id            serial PRIMARY KEY,
    file_name             text        NOT NULL,
    file_sha256           char(64)    NOT NULL UNIQUE,  -- same bytes = same release
    source_url            text,
    release_date          date,                         -- parsed from file name
    row_count             integer     NOT NULL,
    suppressed_cell_count integer     NOT NULL,
    loaded_at             timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE data_release IS
    'One row per College Scorecard file loaded. Every metrics row points here.';

CREATE TABLE IF NOT EXISTS institution (
    unitid           integer PRIMARY KEY,
    parent_unitid    integer REFERENCES institution,
    first_release_id integer NOT NULL REFERENCES data_release,
    last_release_id  integer NOT NULL REFERENCES data_release,
    updated_at       timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE institution IS
    'One row per campus (IPEDS UNITID). Attributes come from the newest release that included it.';

CREATE TABLE IF NOT EXISTS institution_metrics (
    release_id        integer NOT NULL REFERENCES data_release ON DELETE CASCADE,
    unitid            integer NOT NULL REFERENCES institution,
    suppressed_fields text[]  NOT NULL DEFAULT '{}',
    PRIMARY KEY (release_id, unitid)
);
COMMENT ON TABLE institution_metrics IS
    'Performance measures for one campus in one release.';
COMMENT ON COLUMN institution_metrics.suppressed_fields IS
    'Columns that were PrivacySuppressed (value exists but hidden for privacy). '
    'NULL in a column NOT listed here means not reported or not applicable.';

COMMENT ON COLUMN institution.parent_unitid IS
    'Set for IPEDS child records (8-digit UNITID) whose data are reported by this parent campus. '
    'Their outcomes duplicate the parent, so leave them out of rankings and totals.';

-- Every column of the release, typed by the data dictionary, one JSON
-- object per school. Powers side-by-side comparison of any measure without
-- a 3,400-column table (PostgreSQL allows at most 1,600 columns).
CREATE TABLE IF NOT EXISTS institution_metrics_full (
    release_id        integer NOT NULL REFERENCES data_release ON DELETE CASCADE,
    unitid            integer NOT NULL REFERENCES institution,
    data              jsonb   NOT NULL,
    suppressed_fields text[]  NOT NULL DEFAULT '{}',
    PRIMARY KEY (release_id, unitid)
);
COMMENT ON TABLE institution_metrics_full IS
    'All columns of a release per school, keyed by the official variable name (e.g. data->>''MD_EARN_WNE_P10''). '
    'Missing values are left out of the JSON; suppressed ones are listed in suppressed_fields.';

-- The official data dictionary, refreshed each run.
CREATE TABLE IF NOT EXISTS data_dictionary (
    variable      text PRIMARY KEY,
    description   text,
    category      text,
    api_name      text,
    api_type      text,
    source        text,
    shown_on_site boolean NOT NULL DEFAULT false,
    notes         text
);
CREATE TABLE IF NOT EXISTS data_dictionary_value (
    variable text     NOT NULL REFERENCES data_dictionary ON DELETE CASCADE,
    code     smallint NOT NULL,
    label    text     NOT NULL,
    PRIMARY KEY (variable, code)
);
COMMENT ON TABLE data_dictionary IS
    'Official College Scorecard data dictionary: one row per column in the data file.';

-- GIN index makes "which rows had X suppressed?" fast: WHERE 'x' = ANY(...)
CREATE INDEX IF NOT EXISTS ix_metrics_suppressed
    ON institution_metrics USING gin (suppressed_fields);
CREATE INDEX IF NOT EXISTS ix_metrics_unitid ON institution_metrics (unitid);
"""


def _lookup_ddl() -> str:
    parts = []
    for table, _var, seeds in LOOKUPS.values():
        parts.append(
            f"CREATE TABLE IF NOT EXISTS {table} (\n"
            f"    code           smallint PRIMARY KEY,\n"
            f"    label          text NOT NULL,   -- short, for charts and menus\n"
            f"    official_label text             -- full wording from the data dictionary\n);"
        )
        if seeds:
            values = ",\n    ".join(
                f"({c}, '{l.replace(chr(39), chr(39) * 2)}')" for c, l in seeds.items())
            parts.append(
                f"INSERT INTO {table} (code, label) VALUES\n    {values}\n"
                f"ON CONFLICT (code) DO NOTHING;"
            )
    return "\n".join(parts)


def _column_ddl(specs: list[ColumnSpec]) -> str:
    table_name = {"institution": "institution", "metrics": "institution_metrics"}
    parts = []
    for s in specs:
        if s.target == "unitid":
            continue
        table = table_name[s.table]
        col = f"{s.target} {s.pg_type}"
        if s.type == "rate":
            col += f" CHECK ({s.target} BETWEEN 0 AND 1)"
        if s.target in LOOKUP_FOR_COLUMN:
            col += f" REFERENCES {LOOKUP_FOR_COLUMN[s.target]}"
        parts.append(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col};")
        label = s.label.replace("'", "''")
        src = "+".join(s.sources)
        parts.append(f"COMMENT ON COLUMN {table}.{s.target} IS '{label} [source: {src}]';")
    parts.append("CREATE INDEX IF NOT EXISTS ix_institution_state ON institution (state);")
    # Makes the child_campuses lookup in the view an index probe, not a scan.
    parts.append("CREATE INDEX IF NOT EXISTS ix_institution_parent ON institution (parent_unitid);")
    return "\n".join(parts)


def _view_ddl(specs: list[ColumnSpec]) -> str:
    inst = [s.target for s in specs if s.table == "institution" and s.target != "unitid"]
    metrics = [s.target for s in specs if s.table == "metrics"]
    select = ["i.unitid", "i.parent_unitid"] + [f"i.{c}" for c in inst]
    joins = []
    for n, (col, table) in enumerate(LOOKUP_FOR_COLUMN.items()):
        if col in inst:
            select.append(f"l{n}.label AS {VIEW_LABEL_NAME[col]}")
            joins.append(f"LEFT JOIN {table} l{n} ON l{n}.code = i.{col}")
    select += [f"m.{c}" for c in metrics]
    select += ["m.suppressed_fields", "r.release_date", "m.release_id",
               "kids.child_campuses"]
    sel = ",\n    ".join(select)
    jn = "\n".join(joins)
    return f"""
-- Dropped and recreated each run so they always match the column map.
DROP VIEW IF EXISTS v_institution_rankable;
DROP VIEW IF EXISTS v_institution_latest;
CREATE VIEW v_institution_latest AS
SELECT
    {sel}
FROM institution i
JOIN institution_metrics m
  ON m.unitid = i.unitid AND m.release_id = i.last_release_id
JOIN data_release r ON r.release_id = m.release_id
-- The "note under the parent": names of campuses whose data it reports.
LEFT JOIN LATERAL (
    SELECT array_agg(c.name ORDER BY c.name) AS child_campuses
    FROM institution c WHERE c.parent_unitid = i.unitid
) kids ON true
{jn};
COMMENT ON VIEW v_institution_latest IS
    'Each campus with metrics from the newest release that included it, readable labels, '
    'and child_campuses: the campuses whose data this one reports.';

CREATE VIEW v_institution_rankable AS
SELECT * FROM v_institution_latest WHERE parent_unitid IS NULL;
COMMENT ON VIEW v_institution_rankable IS
    'v_institution_latest without IPEDS child records, so no school is counted twice. '
    'Use for rankings, totals and correlations.';
"""


def build_ddl(specs: list[ColumnSpec]) -> str:
    header = (
        "-- GENERATED by `python -m pipeline.schema` from config/columns.toml.\n"
        "-- Do not edit by hand: change the config (or pipeline/schema.py) and regenerate.\n"
    )
    return "\n".join([header, BASE_DDL, _lookup_ddl(), _column_ddl(specs), _view_ddl(specs)])


def apply_schema(conn, specs: list[ColumnSpec]) -> None:
    with conn.cursor() as cur:
        cur.execute(build_ddl(specs))


if __name__ == "__main__":
    out = PROJECT_ROOT / "sql" / "schema.sql"
    out.write_text(build_ddl(load_columns(CONFIG_PATH)))
    print(f"Wrote {out}")
