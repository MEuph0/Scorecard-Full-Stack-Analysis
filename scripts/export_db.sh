#!/usr/bin/env bash
# Dump the loaded database to a plain SQL file you can restore anywhere:
#   psql "postgresql://you@yourhost/yourdb" -f exports/scorecard_dump.sql
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p exports
pg_dump "${DATABASE_URL:-postgresql://scorecard:scorecard@localhost:5432/scorecard}" \
  --no-owner --no-privileges -f exports/scorecard_dump.sql
gzip -f exports/scorecard_dump.sql
ls -lh exports/
