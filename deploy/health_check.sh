#!/usr/bin/env bash
# Exit 0 if the app answers and its page layout (built from the database) loads.
set -euo pipefail
for path in / /_dash-layout; do
  curl -fsS -o /dev/null --max-time 20 --retry 5 --retry-connrefused --retry-delay 2 "http://127.0.0.1:8050$path"
done
echo "App is healthy."
