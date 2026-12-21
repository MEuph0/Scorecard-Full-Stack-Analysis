#!/usr/bin/env bash
# One-time setup: create the PostgreSQL role and database the pipeline uses.
# Safe to rerun: it skips anything that already exists.
# Usage: sudo -u postgres scripts/setup_local_db.sh   (or run as a superuser)
set -euo pipefail
DB_USER="${DB_USER:-scorecard}"
DB_PASS="${DB_PASS:-scorecard}"   # local-dev default; set your own outside dev
DB_NAME="${DB_NAME:-scorecard}"

psql -v ON_ERROR_STOP=1 -tc "SELECT 1 FROM pg_roles WHERE rolname='${DB_USER}'" | grep -q 1 \
  || psql -v ON_ERROR_STOP=1 -c "CREATE ROLE ${DB_USER} LOGIN PASSWORD '${DB_PASS}'"
psql -v ON_ERROR_STOP=1 -tc "SELECT 1 FROM pg_database WHERE datname='${DB_NAME}'" | grep -q 1 \
  || psql -v ON_ERROR_STOP=1 -c "CREATE DATABASE ${DB_NAME} OWNER ${DB_USER}"
echo "Ready: postgresql://${DB_USER}:***@localhost:5432/${DB_NAME}"
