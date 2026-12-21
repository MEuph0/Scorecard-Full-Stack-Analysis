#!/usr/bin/env bash
# Make the server match the files in this checkout: Python packages, systemd
# units and nginx config. setup_server.sh, update.sh and enable_https.sh all
# call this, so there is one place that installs configuration.
#   --no-restart   install only (used before the first data load)
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run with sudo." >&2; exit 1; }
DEPLOY="$(cd "$(dirname "$0")" && pwd)"
VENV=/opt/scorecard-venv

[[ -x $VENV/bin/python ]] || python3 -m venv "$VENV"
"$VENV/bin/pip" install -q --disable-pip-version-check -r "$DEPLOY/../requirements.txt"

install -m 644 "$DEPLOY"/systemd/* /etc/systemd/system/
systemctl daemon-reload
systemctl enable -q scorecard-web.service
systemctl enable -q --now scorecard-refresh.timer

# enable_https.sh writes the domain file once a certificate exists.
site=/etc/nginx/sites-available/scorecard
if [[ -s /etc/scorecard-domain ]]; then
  domain="$(cat /etc/scorecard-domain)"
  sed "s/__DOMAIN__/$domain/g" "$DEPLOY/nginx/https.conf" > "$site"
  # The portfolio is edited on its own schedule, so only fill in a missing page.
  mkdir -p /var/www/portfolio
  [[ -e /var/www/portfolio/index.html ]] \
    || sed "s/__DOMAIN__/$domain/g" "$DEPLOY/portfolio/index.html" > /var/www/portfolio/index.html
else
  cp "$DEPLOY/nginx/http.conf" "$site"
fi
ln -sf "$site" /etc/nginx/sites-enabled/scorecard
rm -f /etc/nginx/sites-enabled/default
mkdir -p /var/www/letsencrypt
nginx -t -q                 # stop here if the config is broken; the old one keeps running
systemctl reload-or-restart nginx

[[ "${1:-}" == "--no-restart" ]] || systemctl restart scorecard-web.service
