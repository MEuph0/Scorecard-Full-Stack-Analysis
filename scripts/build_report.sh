#!/usr/bin/env bash
# Rebuild the reports in docs/report/ from whatever release is in the database.
# Fails on purpose if new data contradicts a sentence in a report.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m dashboard.build_reports
