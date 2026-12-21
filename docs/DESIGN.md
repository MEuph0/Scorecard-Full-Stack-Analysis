# Design notes: College Scorecard pipeline v1

This document walks through the pipeline stage by stage and explains *why*
each piece works the way it does. It is written to be read top to bottom by
someone learning data engineering. Decision IDs (D-001 …) point to the
decision log, which also lists the alternatives that were considered.

---

## 0. The problem in one paragraph

The College Scorecard is published by the U.S. Department of Education as a
zip file of CSVs. The institution file has **6,272 rows and 3,379 columns**,
everything is text, missing values are written as words (`NA`, `PS`), and a
new release comes out a few times a year with a new file name. We want a
clean, typed PostgreSQL database we can query for charts and, later, a
website, and we want to refresh it with one command when a new release
appears.

That gives four requirements, and every design choice below traces back to
one of them:

1. **Rerunnable**: one command, no manual steps, safe to run twice.
2. **Correct types**: numbers are numbers, IDs keep their leading zeros.
3. **Honest about missing data**: never silently drop or invent values.
4. **Easy to extend**: adding a column should be a one-line change.

---

## 1. Getting the data (`pipeline/download.py`)

### Discover the newest file instead of hard-coding it (D-002)

Each release has a dated name, e.g. `Most-Recent-Cohorts-Institution_11022026.zip`
(MMDDYYYY → Nov 2, 2026). If the URL were hard-coded, every new release would
need a code edit, which breaks requirement 1. Instead the downloader fetches
`https://collegescorecard.ed.gov/data/`, finds every link matching
`Most-Recent-Cohorts-Institution*.zip`, and picks the one with the newest
date in its name.

**Trade-off:** if the government redesigns the page, discovery could break.
That failure is loud (a clear error message), and `--url` lets you pass the
link by hand until the pattern is updated.

### Why the "Most Recent" file and not the full raw data (D-001)

The page also offers `College_Scorecard_Raw_Data_*.zip`, which has every year
back to 1996 (gigabytes). The "Most Recent Cohorts" file is ~24 MB zipped and
already combines the newest available value for each measure. It is the
right starting point for current-state charts. Historical trends can come
later from loading the yearly files, and the schema is already shaped for
that (section 4).

### Cache, fingerprint, extract safely

* **Cache by file name.** If the zip is already on disk, reuse it. New
  releases have new names, so the cache never serves stale data by accident.
* **Download to `.part`, then rename.** A crash mid-download leaves a `.part`
  file, never a broken zip that looks finished.
* **SHA-256 fingerprint.** A hash is a short "ID" computed from a file's
  exact bytes. Two files with the same hash are the same data. The loader
  uses this, not the file name, to decide whether it has seen a file before
  (D-005).
* **Zip slip protection.** We extract only the one CSV we need and write it
  to a name *we* choose. A malicious archive entry like `../../etc/passwd`
  can't escape the data folder.

---

## 2. Cleaning (`pipeline/clean.py`)

### Keep only the columns we need, driven by config (D-003)

3,379 columns is too many to understand or chart. `config/columns.toml` lists
the 50 we keep, each with a readable name, a type, a target table and a plain
English label. The same file drives the cleaner, the schema and the loader,
so they cannot drift apart. Reading only these columns (`usecols`) also keeps
memory low.

If the Department renames or retires a column we rely on, the cleaner stops
with a message naming it. That is better than loading a file with a column
silently missing.

### Read everything as text first (D-004)

pandas normally guesses types. Its guesses would hurt us:

| Raw value | pandas guess | Problem |
|---|---|---|
| ZIP `02138` | `2138` | Harvard's ZIP is now wrong |
| OPEID `00215500` | `215500` | ID no longer matches federal records |
| Earnings column with one `PS` | text column | No math possible on any row |

So we read every column as text (`dtype=str`, `keep_default_na=False`) and
convert each one ourselves according to its configured type. Every rule is
written down and covered by a test.

### Three kinds of "missing" (D-006, D-007)

| Raw value | Meaning | Stored as |
|---|---|---|
| `NA` / `NULL` / blank | Not reported, or does not apply (SAT score at an open-admission college) | `NULL` |
| `PS` / `PrivacySuppressed` | The number exists but was hidden because the student group is small enough to identify people | `NULL` **and** the column name added to `suppressed_fields` |
| unparseable, or a rate outside 0–1 | Data error | `NULL`, counted in the quality report |

Why not just make everything NULL? Because "this school has no graduates with
earnings data" and "this school's graduate group is too small to publish" lead
to different conclusions. Small for-profit schools are suppressed far more
often than large universities, so dropping the difference would bias any
analysis of small schools.

**A real lesson from the first run.** Older documentation (and the code's
first draft) used the word `PrivacySuppressed`. The Nov 2026 file writes `PS`
instead. The first dry run's quality report showed 2,252 "invalid" values,
all `PS`, in the earnings and debt columns. That is exactly why the report
exists: it caught a format change that would otherwise have been silently
counted as bad data. The cleaner now accepts both spellings.

### Type rules

| Config type | Rule | PostgreSQL |
|---|---|---|
| `id_text` | keep as text | `text` |
| `text` | trim spaces; states upper-cased; trailing `/` removed from URLs | `text` |
| `code` | whole number, joins to a lookup table | `smallint` |
| `int` | number; fractions rounded and counted | `integer` |
| `numeric` | exact decimal | `numeric` |
| `rate` | decimal, must be 0–1 or it becomes NULL | `numeric` + `CHECK` |
| `bool` | `1`→true, `0`→false, anything else NULL and counted | `boolean` |

`numeric` instead of `float`: floating point stores approximations
(`0.1 + 0.2 = 0.30000000000000004`). For money and rates that people will
compare and sum, exact decimals avoid surprises. The table is small enough
that the speed difference doesn't matter.

### Merged columns

Average net price is published in two columns: `NPT4_PUB` for public schools
and `NPT4_PRIV` for private ones. A school only ever has one. They mean the
same thing, so the config lists both as sources and the cleaner takes the
first non-null value into one `avg_net_price` column.

Completion and retention are **not** merged, even though they look similar.
`C150_4` (four-year schools) and `C150_L4` (less-than-four-year schools)
measure different programs over different time spans. Merging them would
put apples and oranges in one chart.

### Hard stops

Two problems stop the run before anything touches the database: a row with
no UNITID, or a UNITID that appears twice. Either would break the primary key
and means the file isn't what we think it is.

### Quality report

Each run writes `data/reports/<release>/quality_report.md` (and `.csv`) with,
per column: non-null count, % null, suppressed, invalid, out of range,
rounded. Read it after every new release. A sudden jump in any column is the
first sign the source format changed.

---

## 3. The database schema (`pipeline/schema.py`, `sql/schema.sql`)

### Identity vs. measurements (D-009)

```
data_release (release_id PK)
     │ 1
     │ ─────────────────────────────┐
     │ *                            │ *
institution_metrics (release_id, unitid) PK ──*──1── institution (unitid PK) ──*──1── lookup_* tables
```

* `institution`: who a campus is. Name, city, state, coordinates, type and
  flags. These change rarely.
* `institution_metrics`: how it performs **in a given release**. The primary
  key is `(release_id, unitid)`, so loading a new release *adds* rows instead
  of overwriting them. After a few releases you can chart how tuition or
  earnings moved over time.
* `data_release`: provenance. Every number in the database can be traced to
  the exact file (name, hash, URL, date) it came from.

This is a simple form of **normalization**: storing each fact once, in the
table where it belongs. A school's name isn't repeated in every release's
metrics row.

### Lookup tables instead of storing labels (D-010)

Category columns store the small official code (`control_code = 1`), and a
lookup table maps it to the label (`Public`). Codes are smaller and are what
the government publishes, and labels can be fixed in one place. A foreign key
makes the database reject a code with no label.

If a new release brings a code we've never seen (the first run found locale
`-3`), the loader adds it with the label `Unknown code -3` and logs a
warning, rather than failing the whole load. Then we look it up and add the
real label to the seed list (`-3` is the IPEDS convention for "not
available").

### Generated, idempotent DDL (D-011)

The fixed parts of the schema (keys, release table, lookups) are written by
hand in `schema.py`. The 50 data columns are generated from the config with
`ALTER TABLE … ADD COLUMN IF NOT EXISTS`. "Idempotent" means running it
twice has the same effect as running it once. So the same code creates a
fresh database *and* migrates an existing one when you add a column.
`COMMENT ON COLUMN` stores each column's label and source column in the
database itself, so `\d+ institution_metrics` in psql documents itself.

### The `suppressed_fields` column

A PostgreSQL array (`text[]`) per metrics row, e.g.
`{median_earnings_10yr, median_debt_completers}`. Alternatives were a
boolean flag column per measure (50 extra columns) or a separate
`suppression` table (one row per suppressed cell, plus joins). The array is
compact and easy to query: `WHERE 'median_earnings_10yr' = ANY(suppressed_fields)`.
A GIN index (a kind of index built for "does this list contain X?") keeps
that fast.

### The view the website will use

`v_institution_latest` joins each institution to its newest metrics and to
the lookup labels. Charts and the future website can query one flat table
without knowing about releases or codes. It's dropped and recreated on every
run so it always matches the config.

---

## 4. Loading (`pipeline/load.py`)

### One transaction (D-012)

Everything for a release (release row, institutions, metrics) is written
inside one database transaction. If anything fails halfway, PostgreSQL rolls
the whole thing back. The database never holds half a release.

### Rerun rules (D-005)

| Situation | What happens |
|---|---|
| Same file again (same SHA-256) | Skipped. Nothing changes. |
| Same file with `--force` | That release's metrics are deleted and reloaded. Use after changing cleaning rules. |
| New release | New `data_release` row, new metrics rows, institutions upserted. |

"Upsert" = insert, or update if the row already exists (`INSERT … ON
CONFLICT DO UPDATE`). Institution attributes are only overwritten by a
release that is at least as new, so loading an *old* file later can't roll a
school's name back. Schools that disappear from a newer file keep their row
and their older metrics.

### COPY + staging table

Inserting 6,272 rows one `INSERT` at a time means 6,272 round trips.
PostgreSQL's `COPY` streams them all in one go. COPY can't do "update if
exists", so institutions are COPY'd into a temporary staging table first and
moved with one `INSERT … SELECT … ON CONFLICT`. The whole load takes under a
second.

---

## 5. Verification (`sql/verify.sql`)

`scripts/run_pipeline.sh` runs these checks after every load: releases
loaded, row counts match, every row has a control label, the five largest
schools (an eyeball test: Southern New Hampshire University and Western
Governors University should be near the top), and the most-suppressed
columns.

The cleaning rules are covered by 12 pytest tests against a 3-row fixture
of deliberately awkward cases (leading-zero ZIP, lowercase state, `PS`, `NA`,
an admission rate of 1.25, a boolean written as "yes", a fractional dollar
amount, an unknown locale code).

---

## 6. Things found in the real data

* **Suppression token is `PS`, nulls are `NA`** (see section 2).
* **Five minority-serving flags are empty.** `PBI`, `ANNHI`, `AANAPII`,
  `HSI` and `NANTI` are still headers but 100% `NA` in this release, so they
  are left out of the config (D-008). `HBCU` and `TRIBAL` are populated and
  kept.
* **470 branch-campus records (7.5%).** Rows with 8-digit UNITIDs (e.g.
  Troy University's Dothan campus, `10236803`) have no location, enrollment
  or locale. Their outcomes (earnings, debt) are copied from the parent
  campus. They're kept in the database, but analyses that sum or rank
  schools should usually filter them out to avoid counting the parent twice
  (open question Q-2 in the decision log).
* **Admission rate is 70% null.** Most institutions in the file are open
  admission (community colleges, certificate schools), so they have no
  admission rate. That's "does not apply", not bad data.

---

## 7. Known limits of v1

* Only the "Most Recent" institution file. Field-of-study data and
  historical yearly files are not loaded yet.
* The local database password is a dev default. Use a real secret and
  `DATABASE_URL` anywhere else.

---

## 8. Version 1.1 (Dec 21, 2026): answers to the first open questions

**Branch campuses (D-014).** `institution.parent_unitid` links the 470
8-digit "child" records to their parent (UNITID 10236803 → parent 102368,
confirmed by matching OPEID6 for all 470). The parent's row in
`v_institution_latest` lists them in `child_campuses`, and
`v_institution_rankable` leaves them out. The link is written in a second
UPDATE after all institutions are upserted, so the self-referencing foreign
key never sees a parent that doesn't exist yet. An index on
`parent_unitid` keeps the view at about 9 ms. Without it, the view took
2 seconds, because it scanned the table once per school.

**Every column, without a 3,379-column table (D-015).** PostgreSQL caps a
table at 1,600 columns, so the full release goes into
`institution_metrics_full` as one `jsonb` document per school. `jsonb` is
PostgreSQL's binary JSON type. It's stored parsed, so pulling one key out is
fast, and it can be indexed. The cleaner types each column using the
dictionary's API type (integer, float, string). That's vectorised per column
and handled by pandas' C-speed `to_json`. Missing values are removed inside
PostgreSQL with `jsonb_strip_nulls`. Result: 135 MB per release, and a
3-school comparison takes about 4 ms.

Why keep the 50 curated columns too? Real typed columns are faster for
filtering and sorting all 6,272 schools, they carry CHECK constraints, and
they document themselves with column comments. The JSON is for breadth,
and the columns are for the everyday queries.

**The data dictionary as data (D-016).** `pipeline/dictionary.py`
discovers and downloads the official .xlsx, and forward-fills the variable
name down the sheet's code-label rows. Each run reloads it into
`data_dictionary` / `data_dictionary_value`. Lookup tables now keep a short
`label` for charts and the dictionary's `official_label`. This turned up a
real bug in v1: degree code 0 means "Not classified" for PREDDEG but
"Non-degree-granting" for HIGHDEG, so one shared lookup table was wrong for
one of them. It's now two tables.

**Fast no-op reruns (D-018).** The SHA-256 check now happens before
cleaning, so a scheduled run on an unchanged release takes about 1 second
instead of about 80.

---

## 9. Charts, report and app (Dec 21, 2026)

**One set of charts, two readers (D-020).** `dashboard/charts.py` holds plain
functions: a DataFrame goes in, a Plotly figure comes out. The report and the
Dash app both call them, so a chart is written once and can't drift. A figure is
also just JSON, so a later website can draw the same one in JavaScript.

**One shared number, one vote (D-021).** Earnings and debt are published per
6-digit federal aid ID (OPEID6), not per campus, as the
[official documentation](https://collegescorecard.ed.gov/files/InstitutionDataDocumentation.pdf)
explains. Among bachelor's colleges, 56 groups of campuses share one earnings
number; Penn State's appears 21 times. `one_vote_each()` keeps the group's
largest campus whenever a chart uses such a measure. This goes further than
`v_institution_rankable`, which only removes the 470 child records.

The first version applied the rule before splitting schools by degree level, and
the report said 57% where the app said 56%. A group's largest campus could be
an associate's college, which removed its bachelor's siblings. The rule now runs
inside each level, with a test for it. Lesson: when two views of one number
disagree, find out why before choosing one.

**A report that checks its own sentences (D-022).** Numbers in the text come from
the database at build time. But "completion tracks earnings better than price"
could stop being true in a new release, so `findings.check()` tests every such
claim and stops the build, naming the sentence to rewrite.

**Default rate left out (D-023).** 99% of schools show exactly 0%, because federal
loan payments were paused during the pandemic. The column is accurate, but a
chart of it would mislead.

**Percentiles for comparing schools (D-024).** Dollars, percentages and head
counts can't share an axis. Each school's percentile among schools of the same
degree level can, and the exact values sit in the table below the chart.

**Colour means the kind of college, everywhere (D-025).** Public is blue,
nonprofit orange and for-profit aqua, whatever is filtered. The three were
checked for colour-vision deficiency on every pair.

**What the tests cover.** `tests/test_dashboard.py` pins down the data rules
above. `tests/test_app.py` fires every callback like a browser would, because
correct charts with wrong wiring still give a broken page. That happened here:
a callback returned a nested list, and only opening the app showed it.

---

## 10. Second report: community colleges and certificates (Dec 21, 2026)

**Different schools, different questions (D-026).** Reusing the bachelor's
report with a new filter would have asked about admission rates and SAT scores
that few of these schools have. This one looks at field of study, transfers, and
pay against high school graduates.

**Main field means at least half of the awards (D-027).** The file has one column
per field with its share of a school's awards. At most one field can pass half,
so no tie-break rule is needed. Schools that pass none are "No single main field",
which is mostly public colleges.

**Comparing a name with a number (D-028).** Correlation can't take a field name.
`explained()` computes eta squared: how much of the difference in earnings rank
goes away once you know a school's group. Price is cut into fifths, so both are
groups and the two results compare: 50% for field, 4% for price. Public and
for-profit schools differ in both, so the same test runs inside for-profits
alone, where field still leads (37% against 19%).

**Averages where parts must add up (D-029).** Everything else uses medians. The
finish-or-transfer chart uses averages, because the medians of two parts don't
add up to the median of the whole.

**One read of the JSON, not forty (performance).** Pulling 41 values with
`data->>'KEY'` took 25 seconds, because PostgreSQL unpacked the whole
3,379-key document again for each one. `jsonb_to_record` unpacks it once per
school and brought loading down to about 1.5 seconds.

**Report files.** `page.py` holds the shared page parts, each report is one module,
and `build_reports.py` builds them all before writing any, so a failed claim
never leaves half an update.

---

## 11. Running on a server (Dec 21, 2026)

The deployment and its reasons are in [DEPLOY.md](DEPLOY.md) (D-031 to D-038).
Building it on a clean machine exposed two pipeline problems that a developer's
computer had hidden:

* **A missing requirement.** pandas needs `openpyxl` to read the data dictionary,
  and it wasn't in `requirements.txt`. The pipeline is designed to carry on without
  the dictionary, so it only logged a warning and skipped the full-width table.
  Lesson: test on a machine that has nothing installed.
* **Too much memory.** `clean_full()` held the raw table, the typed table and all
  the JSON text at once, 3.7 GB at its peak. It now writes the JSON in slices and
  peaks at 1.1 GB. Column types are still decided over the whole file, so the
  output is identical (checked by hash on the real release, and by a test).
