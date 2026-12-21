#!/usr/bin/env bash
# Rerun the whole pipeline: newest release -> clean -> report -> load -> verify.
# Any extra arguments go to pipeline.run (e.g. --dry-run, --force, --zip file.zip).
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m pipeline.run "$@"
if [[ " $* " != *" --dry-run "* ]]; then
  psql "${DATABASE_URL:-postgresql://scorecard:scorecard@localhost:5432/scorecard}" \
       -v ON_ERROR_STOP=1 -f sql/verify.sql
fi
