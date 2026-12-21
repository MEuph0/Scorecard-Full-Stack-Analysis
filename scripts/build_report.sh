#!/usr/bin/env bash
# Rebuild docs/report/index.html from whatever release is in the database.
# Fails on purpose if new data contradicts a sentence in the report.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m dashboard.report
