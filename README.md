# College Scorecard → PostgreSQL pipeline

Downloads the newest **institution-level** data from the official
[College Scorecard data page](https://collegescorecard.ed.gov/data/), cleans it,
and loads it into PostgreSQL. Rerun it whenever the Department of Education
publishes a new release: it finds the new file on its own and adds it next to
the old ones, so history builds up over time.

Current load: **Nov 2, 2026 release, 6,272 institutions: 50 curated columns plus all 3,379 in JSON.**

## Quick start

```bash
pip install -r requirements.txt
sudo -u postgres bash scripts/setup_local_db.sh   # one time: role + database
bash scripts/run_pipeline.sh                      # download, clean, load, verify
```

Other ways to run it:

| Command | What it does |
|---|---|
| `bash scripts/run_pipeline.sh --dry-run` | Download + clean + quality report only. No database needed. |
| `bash scripts/run_pipeline.sh --zip file.zip` | Use a zip you already have. |
| `bash scripts/run_pipeline.sh --force` | Reload a release that is already in the database (after changing cleaning rules). |
| `bash scripts/export_db.sh` | Dump the database to `exports/scorecard_dump.sql.gz`. |
| `bash scripts/reset_db.sh` | Dev only: drop all pipeline tables. Asks first. |
| `python -m pipeline.schema` | Regenerate `sql/schema.sql` from the column config. |
| `python -m pytest tests` | Run the cleaning tests. |
| `python -m analysis.column_catalog` | Rebuild `docs/column_catalog.csv` (every column, fill and suppression rates). |
| `python -m analysis.correlations` | Rebuild `docs/correlations.csv` (rank correlations between 24 key measures). |

Settings come from environment variables: `DATABASE_URL`
(default `postgresql://scorecard:scorecard@localhost:5432/scorecard`) and
`SCORECARD_DATA_DIR` (default `./data`).

## How it fits together

```
collegescorecard.ed.gov/data  ──►  download.py  ──►  clean.py  ──►  load.py  ──►  PostgreSQL
   (find newest zip link)        (cache + SHA-256)  (types, PS/NA,   (one transaction,
                                                    quality report)   COPY + upsert)
                         config/columns.toml drives clean.py, schema.py and load.py
```

## Tables

| Table | One row per | Holds |
|---|---|---|
| `data_release` | loaded file | file name, SHA-256, release date, row counts |
| `institution` | campus (UNITID) | name, location, type, flags |
| `institution_metrics` | campus **per release** | admissions, cost, outcomes, `suppressed_fields` |
| `institution_metrics_full` | campus **per release** | all 3,379 columns as one JSON document (`data->>'MD_EARN_WNE_P10'`) |
| `data_dictionary`, `data_dictionary_value` | column / code | the official dictionary: description, section, type, code labels |
| `lookup_*` (control, degree types, region, locale, Carnegie) | code | short label + official label |
| `v_institution_latest` (view) | campus | newest metrics + labels + `child_campuses`: the table the website should read |
| `v_institution_rankable` (view) | campus | the same, minus 470 branch-campus records that copy their parent's data |

Example query:

```sql
SELECT name, state, avg_net_price, median_earnings_10yr
FROM v_institution_latest
WHERE control = 'Public' AND predominant_degree = 'Bachelor''s'
ORDER BY median_earnings_10yr DESC NULLS LAST
LIMIT 10;
```

Compare any schools on any column (the sandbox query):

```sql
SELECT i.name, f.data->>'MD_EARN_WNE_P10' AS earnings_10yr, f.data->>'NPT41_PUB' AS net_price_low_income
FROM institution_metrics_full f JOIN institution i USING (unitid)
WHERE f.release_id = (SELECT max(release_id) FROM data_release)
  AND i.unitid IN (166027, 110635, 100654);
```

To tell "suppressed for privacy" apart from "not reported":

```sql
SELECT count(*) FILTER (WHERE 'median_earnings_10yr' = ANY(suppressed_fields)) AS suppressed,
       count(*) FILTER (WHERE median_earnings_10yr IS NULL
                        AND NOT 'median_earnings_10yr' = ANY(suppressed_fields)) AS not_reported
FROM v_institution_latest;
```

## Adding a column

1. Find its name in the Scorecard data dictionary
   ([documentation page](https://collegescorecard.ed.gov/data/data-documentation/)).
2. Add a `[[column]]` block to `config/columns.toml`.
3. Run `bash scripts/run_pipeline.sh --force`. The schema step adds the new
   column (`ADD COLUMN IF NOT EXISTS`) and the reload fills it.

## Layout

```
config/columns.toml   which columns we keep, their names and types
pipeline/             download, clean, schema, load, run
sql/schema.sql        generated DDL (read-only reference)
sql/verify.sql        post-load checks
scripts/              setup, run, export, reset
analysis/             column catalog and correlation scripts
tests/                cleaning tests + a 5-row edge-case fixture
docs/DESIGN.md        why each part works the way it does
data/                 downloads and quality reports (git-ignored)
```
