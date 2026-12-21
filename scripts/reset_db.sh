#!/usr/bin/env bash
# DANGER (dev only): drop every pipeline table so the next run starts fresh.
# Asks for confirmation unless you pass --yes.
set -euo pipefail
URL="${DATABASE_URL:-postgresql://scorecard:scorecard@localhost:5432/scorecard}"
if [[ "${1:-}" != "--yes" ]]; then
  read -r -p "Drop all pipeline tables in ${URL%%@*}@...? [y/N] " ok
  [[ "$ok" == "y" ]] || exit 1
fi
psql "$URL" -v ON_ERROR_STOP=1 -c "
DROP VIEW IF EXISTS v_institution_latest;
DROP TABLE IF EXISTS institution_metrics, institution, data_release,
  lookup_control, lookup_degree, lookup_region, lookup_locale CASCADE;"
echo "Dropped."
