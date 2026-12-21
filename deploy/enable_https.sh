#!/usr/bin/env bash
# Get a free Let's Encrypt certificate and switch the site to HTTPS.
# The main domain shows the portfolio and scorecard.<domain> shows the app.
# Run it after the DNS records for all three names point at this server.
#   sudo bash /opt/scorecard/deploy/enable_https.sh example.com
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run with sudo." >&2; exit 1; }
domain="${1:-}"; domain="${domain,,}"
[[ "$domain" =~ ^([a-z0-9-]+\.)+[a-z]{2,}$ && "$domain" != www.* ]] \
  || { echo "Usage: enable_https.sh example.com   (no www, no https://)" >&2; exit 1; }

# Let's Encrypt limits failed attempts, so check DNS before asking.
my_ip="$(curl -fsS --max-time 10 https://checkip.amazonaws.com)"
for name in "$domain" "www.$domain" "scorecard.$domain"; do
  found="$(getent ahostsv4 "$name" | awk '{print $1}' | sort -u | xargs || true)"
  if [[ "$found" != "$my_ip" ]]; then
    echo "$name points to '${found:-nothing}', but this server is $my_ip." >&2
    echo "Fix the A record in the Lightsail DNS zone, or wait a few minutes and try again." >&2
    exit 1
  fi
done

if [[ ! -x /snap/bin/certbot ]]; then
  snap install --classic certbot
fi
# Webroot mode: certbot drops a proof file in a folder that nginx serves, and
# never edits our nginx config. The hook reloads nginx after every renewal.
# No email: Let's Encrypt no longer sends expiry reminders, so none is needed.
/snap/bin/certbot certonly --webroot -w /var/www/letsencrypt --cert-name scorecard \
  -d "$domain" -d "www.$domain" -d "scorecard.$domain" --non-interactive --agree-tos --keep-until-expiring --expand \
  --register-unsafely-without-email --deploy-hook "systemctl reload nginx"

echo "$domain" > /etc/scorecard-domain
bash "$(dirname "$0")/apply_config.sh" --no-restart
echo "Done. Portfolio: https://$domain   App: https://scorecard.$domain"
