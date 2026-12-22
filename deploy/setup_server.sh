#!/usr/bin/env bash
# Turn a fresh Ubuntu 24.04 server into a running Scorecard site (HTTP only).
# Safe to rerun: every step checks or overwrites instead of adding twice.
#
#   sudo git clone https://github.com/MEuph0/scorecard-full-stack-analysis /opt/scorecard
#   sudo bash /opt/scorecard/deploy/setup_server.sh
#
# Then point the domain at the server and run deploy/enable_https.sh.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run with sudo." >&2; exit 1; }
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
[[ "$APP_DIR" == /opt/scorecard ]] || { echo "Clone the repository to /opt/scorecard first." >&2; exit 1; }
cd /

echo "== 1/6 Packages"
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a
apt-get update -q
apt-get install -y -q postgresql nginx python3-venv git curl

echo "== 2/6 Swap (overflow memory on disk, so a big data load can't crash the server)"
if [[ -z "$(swapon --show --noheadings)" ]]; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile
  mkswap /swapfile >/dev/null && swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "== 3/6 Linux users (neither can log in)"
# scorecard      owns the tables, runs the pipeline and backups
# scorecard_web  runs the public app and can only read
for user in scorecard scorecard_web; do
  id "$user" &>/dev/null || useradd --system --user-group --no-create-home --shell /usr/sbin/nologin "$user"
done
install -d -o scorecard -g scorecard -m 750 /var/lib/scorecard /var/lib/scorecard/data /var/lib/scorecard/backups

echo "== 4/6 Database"
systemctl enable -q --now postgresql
pg() { runuser -u postgres -- psql -v ON_ERROR_STOP=1 -qtA "$@"; }
for role in scorecard scorecard_web; do
  [[ "$(pg -c "SELECT 1 FROM pg_roles WHERE rolname='$role'")" == 1 ]] || pg -c "CREATE ROLE $role LOGIN"
done
[[ "$(pg -c "SELECT 1 FROM pg_database WHERE datname='scorecard'")" == 1 ]] || pg -c "CREATE DATABASE scorecard OWNER scorecard"
# DEFAULT PRIVILEGES also covers tables and views the pipeline creates later.
pg -d scorecard -c "ALTER DEFAULT PRIVILEGES FOR ROLE scorecard IN SCHEMA public GRANT SELECT ON TABLES TO scorecard_web" \
                -c "GRANT SELECT ON ALL TABLES IN SCHEMA public TO scorecard_web"

echo "== 5/6 Python packages, services and nginx"
bash "$APP_DIR/deploy/apply_config.sh" --no-restart

echo "== 6/6 First data load (a few minutes), which also starts the app"
systemctl start scorecard-refresh.service || { journalctl -u scorecard-refresh -n 30 --no-pager; exit 1; }
bash "$APP_DIR/deploy/health_check.sh"
echo "Done. Open http://$(curl -fsS --max-time 5 https://checkip.amazonaws.com || echo YOUR-SERVER-IP) in a browser."
