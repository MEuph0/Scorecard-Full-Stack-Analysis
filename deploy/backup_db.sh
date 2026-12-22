#!/usr/bin/env bash
# Save the database to one compressed file and keep the newest four.
# scorecard-refresh.service runs this before every data refresh. By hand:
#   sudo -u scorecard bash /opt/scorecard/deploy/backup_db.sh
set -euo pipefail
set -a; source "$(dirname "$0")/server.env"; set +a
dir=/var/lib/scorecard/backups
keep=4

if [[ "$(psql "$DATABASE_URL" -tAc "SELECT to_regclass('data_release') IS NOT NULL")" != t ]]; then
  echo "Nothing to back up yet."; exit 0
fi
file="$dir/scorecard_$(date -u +%Y%m%dT%H%M%SZ).dump"
# Write to .part and rename, so a half-written file never looks like a backup.
pg_dump "$DATABASE_URL" --format=custom --file="$file.part"
mv "$file.part" "$file"
ls -1t "$dir"/scorecard_*.dump | tail -n +$((keep + 1)) | xargs -r rm --
echo "Saved $file ($(du -h "$file" | cut -f1))"
