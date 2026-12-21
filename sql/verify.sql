-- Post-load sanity checks. Run by scripts/run_pipeline.sh after every load.
-- Each query should return the "expected" shown in its comment.
\echo '1. Releases loaded (expect one row per file, newest last)'
SELECT release_id, file_name, release_date, row_count, suppressed_cell_count, loaded_at
FROM data_release ORDER BY release_id;

\echo '2. Row counts match between data_release and metrics (expect mismatch = 0 rows)'
SELECT r.release_id, r.row_count, count(m.*) AS metric_rows
FROM data_release r LEFT JOIN institution_metrics m USING (release_id)
GROUP BY 1, 2 HAVING r.row_count <> count(m.*);

\echo '3. Every latest-view row has a label for its control type (expect 0)'
SELECT count(*) AS missing_control_label FROM v_institution_latest WHERE control IS NULL;

\echo '4. Spot check: 5 largest schools in the newest release'
SELECT name, state, control, undergrad_enrollment, admission_rate, median_earnings_10yr
FROM v_institution_latest ORDER BY undergrad_enrollment DESC NULLS LAST LIMIT 5;

\echo '5. Most often suppressed columns in the newest release'
SELECT f AS column_name, count(*) AS rows_suppressed
FROM institution_metrics m, unnest(m.suppressed_fields) f
WHERE m.release_id = (SELECT max(release_id) FROM data_release)
GROUP BY f ORDER BY 2 DESC LIMIT 5;
