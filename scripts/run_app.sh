#!/usr/bin/env bash
# Start the Dash app on this computer: http://127.0.0.1:8050
# DASH_DEBUG=1 bash scripts/run_app.sh   reloads the page when code changes.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m dashboard.app
