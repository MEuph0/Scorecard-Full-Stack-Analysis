#!/usr/bin/env bash
# Restore a backup made by backup_db.sh.
#   sudo bash deploy/restore_db.sh --check          prove the newest backup works, change nothing
#   sudo bash deploy/restore_db.sh FILE             replace the live database with FILE
# The backup is loaded into a second database first. The live one is swapped
# out only after that succeeds, and stays available as scorecard_old.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run with sudo." >&2; exit 1; }
cd /
check=0
if [[ "${1:-}" == --check ]]; then check=1; shift; fi
file="${1:-}"
if [[ -z "$file" && $check == 1 ]]; then
  file="$(ls -1t /var/lib/scorecard/backups/scorecard_*.dump 2>/dev/null | head -1 || true)"
fi
[[ -f "$file" ]] || { echo "Usage: restore_db.sh --check [FILE] | restore_db.sh FILE" >&2
                      ls -lht /var/lib/scorecard/backups >&2; exit 1; }

pg() { runuser -u postgres -- psql -v ON_ERROR_STOP=1 -qtA "$@"; }
pg -c "DROP DATABASE IF EXISTS scorecard_restore" -c "CREATE DATABASE scorecard_restore OWNER scorecard"
runuser -u scorecard -- pg_restore --exit-on-error -h /var/run/postgresql -d scorecard_restore < "$file"
echo "Restored $(basename "$file"): $(pg -d scorecard_restore -c "SELECT count(*) FROM v_institution_latest") schools, newest release $(pg -d scorecard_restore -c "SELECT max(release_date) FROM data_release")"

if [[ $check == 1 ]]; then
  pg -c "DROP DATABASE scorecard_restore"
  echo "This backup works. The live database was not touched."
  exit 0
fi
systemctl stop scorecard-web.service
pg -c "DROP DATABASE IF EXISTS scorecard_old" \
   -c "ALTER DATABASE scorecard RENAME TO scorecard_old" \
   -c "ALTER DATABASE scorecard_restore RENAME TO scorecard"
systemctl start scorecard-web.service
bash /opt/scorecard/deploy/health_check.sh
