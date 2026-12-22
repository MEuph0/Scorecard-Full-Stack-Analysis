# Deploying to AWS Lightsail

One small Linux server runs everything: the database, the Dash app, the data
pipeline, and a portfolio site at the main domain. Commands use `example.dev`.
Replace it with your domain.

```
                          Lightsail server (Ubuntu 24.04, 2 GB)
                        ┌───────────────────────────────────────────────┐
https://example.dev ────┤ nginx :443 ──► /var/www/portfolio (files)     │
                        │   │                                           │
https://scorecard.      │   └────────► gunicorn 127.0.0.1:8050 (Dash)   │
        example.dev ────┤                 │ read only                   │
                        │                 ▼                             │
                        │              PostgreSQL ◄── weekly refresh    │
                        └───────────────────────────────────────────────┘
```

**Monthly cost:** $12 for the server, plus snapshots at $0.05 per GB stored
([Lightsail pricing](https://aws.amazon.com/lightsail/pricing)). A .dev domain
is $17 a year. The DNS zone, static IP and certificate cost nothing extra.

---

## Part A. In the AWS console

### 1. Register the domain

**Domains & DNS → Register domain.** Turn on automatic renewal and privacy
protection, then click the link in the verification email.

*Why in Lightsail:* it registers through Route 53 at the same price, and also
[creates the free DNS zone and connects it](https://docs.aws.amazon.com/lightsail/latest/userguide/amazon-lightsail-domain-registration.html).

**If Lightsail rejects the ending** (it did for .dev, with "Domain name must use
a valid generic top-level domain"), use Route 53 and connect it yourself:

1. In the [Route 53 console](https://console.aws.amazon.com/route53/), choose
   **Registered domains → Register domains**. Search for the name, check out with
   automatic renewal and privacy protection on, then click the link in the
   verification email. **Requests** shows the progress.
2. In Lightsail, choose **Domains & DNS → Create DNS zone → Use a domain that is
   registered with Amazon Route 53**. Note the four name servers it lists.
3. In Route 53, open the domain under **Registered domains** and replace its name
   servers with those four. This can take several hours to spread.
4. In Route 53, choose **Hosted zones** and delete the zone with your domain's
   name. Route 53 made it automatically and charges $0.50 a month for it. Deleted
   within 12 hours of registering, it is free. Do this only after step 3.

*Why step 3 matters:* name servers tell the internet whose lookup table to read.
Until they are changed, records added in Lightsail are ignored.

### 2. Create the server

**Instances → Create instance**, then:

| Setting | Choose | Why |
|---|---|---|
| Region | The one closest to your visitors | Shorter distance, faster pages |
| Blueprint | **OS Only → Ubuntu 24.04 LTS** | The version these scripts were tested on |
| Networking | **Dual-stack** | A static IP needs it |
| Plan | **$12: 2 GB memory, 60 GB disk** | The data load peaks above 1 GB |
| Name | `portfolio` | It will host more than one project |

### 3. Give it a permanent address

**Networking → Create static IP**, same region, attach it to `portfolio`.

*Why:* a server's normal public IP changes when it is stopped and started. DNS
would then point at nothing.

### 4. Open port 443

Open the instance, **Networking** tab, IPv4 firewall, **Add rule → HTTPS**.

*Why:* a new Ubuntu server [only allows ports 22 and 80](https://docs.aws.amazon.com/lightsail/latest/userguide/understanding-firewall-and-port-mappings-in-amazon-lightsail.html)
(SSH and HTTP). HTTPS uses 443. Never open 5432 (PostgreSQL) or 8050 (the app):
only programs on the server itself need them.

### 5. Point the names at the server

**Domains & DNS →** your domain **→ DNS records**. Add three **A records**, each
resolving to the static IP:

| Record name | Address |
|---|---|
| `@` | `example.dev` (the portfolio) |
| `www` | `www.example.dev` (redirects to the portfolio) |
| `scorecard` | `scorecard.example.dev` (the app) |

### 6. Turn on automatic snapshots

Open the instance, **Snapshots** tab, switch on **Automatic snapshots**.

*Why:* the database backups in Part C live on the server's own disk. A snapshot
is a copy of the whole disk stored outside it, so it survives a broken server.
AWS keeps the newest seven. They are deleted if you delete the instance.

---

## Part B. On the server

Open the instance and choose **Connect using SSH**. A terminal opens in the
browser, so there is no key file to manage.

### 7. Install everything

```bash
sudo git clone https://github.com/MEuph0/scorecard-full-stack-analysis /opt/scorecard
sudo bash /opt/scorecard/deploy/setup_server.sh
```

Before the deployment branch is merged into `main`, add
`-b add-lightsail-deploy` after `git clone`.

The script installs the packages, creates the users and the database, loads the
newest data and starts the app. Then open `http://YOUR-STATIC-IP` (http, not
https). You should see the app. It is safe to run again if something stops it.

### 8. Turn on HTTPS

```bash
sudo bash /opt/scorecard/deploy/enable_https.sh example.dev
```

It first checks that all three names point at this server, then gets the
certificate. After this, the main domain shows the portfolio and the app moves
to `scorecard.example.dev`. Renewal is automatic. To test it:
`sudo certbot renew --dry-run`.

**About .dev names:** browsers only open .dev addresses over HTTPS, so your
domain shows an error until this step is done. That is why step 7 is tested with
the IP address.

---

## Part C. Running it

| Task | Command |
|---|---|
| Put new code live | `sudo bash /opt/scorecard/deploy/update.sh` (add `main` to switch branch) |
| Check for new data now | `sudo systemctl start scorecard-refresh` |
| See what the last refresh did | `journalctl -u scorecard-refresh -n 50` |
| See when the next one runs | `systemctl list-timers scorecard-refresh.timer` |
| See the app's log | `journalctl -u scorecard-web -n 50` |
| Back up now | `sudo -u scorecard bash /opt/scorecard/deploy/backup_db.sh` |
| Prove the newest backup works | `sudo bash /opt/scorecard/deploy/restore_db.sh --check` |
| Restore a backup | `sudo bash /opt/scorecard/deploy/restore_db.sh FILE` |

Every Sunday at 09:00 UTC the server backs up the database, checks for a new
release, loads it if there is one, and restarts the app. If any step fails, the
later ones don't run and the old data stays live. Nothing emails you about a
failure, so look at the log now and then.

Backups are in `/var/lib/scorecard/backups` (newest four, about 84 MB each now).
After a restore, the replaced database is kept as `scorecard_old`.

### Edit the portfolio page

It is a plain file, `/var/www/portfolio/index.html`. The scripts create a starter
page once and never overwrite it. When the real portfolio exists, keep it in its
own repository and copy it to that folder.

### Add another project

Say the new app listens on `127.0.0.1:8060` and should be at
`nextproject.example.dev`:

1. Add an **A record** named `nextproject` in the DNS zone, pointing to the static IP.
2. Get its certificate:
   ```bash
   sudo certbot certonly --webroot -w /var/www/letsencrypt --cert-name nextproject \
     -d nextproject.example.dev --register-unsafely-without-email --agree-tos \
     --deploy-hook "systemctl reload nginx"
   ```
3. Create `/etc/nginx/sites-available/nextproject`:
   ```nginx
   server {
       listen 443 ssl http2;
       server_name nextproject.example.dev;
       ssl_certificate     /etc/letsencrypt/live/nextproject/fullchain.pem;
       ssl_certificate_key /etc/letsencrypt/live/nextproject/privkey.pem;
       ssl_protocols TLSv1.2 TLSv1.3;
       location / {
           proxy_pass http://127.0.0.1:8060;
           proxy_set_header Host $host;
           proxy_set_header X-Forwarded-Proto $scheme;
       }
   }
   ```
4. Switch it on:
   ```bash
   sudo ln -s /etc/nginx/sites-available/nextproject /etc/nginx/sites-enabled/
   sudo nginx -t && sudo systemctl reload nginx
   ```

Watch memory with `free -h` as you add projects. The Scorecard setup uses about
400 MB between data loads.

---

## If something goes wrong

| What you see | Likely cause |
|---|---|
| The IP address doesn't load at all | The browser switched to `https://`, or the app isn't running: `systemctl status nginx scorecard-web` |
| `502 Bad Gateway` | nginx works but the app is down: `journalctl -u scorecard-web -n 50` |
| `enable_https.sh` says a name points to "nothing" | The A record is missing or new. Wait a few minutes. |
| HTTPS times out | Port 443 isn't open (step 4) |
| The domain stopped working after a couple of weeks | The verification email from step 1 was never clicked |

---

## Why it is built this way

**nginx in front of gunicorn (D-032).** `python -m dashboard.app` starts a
development server meant for one person. gunicorn is a production server that
runs several copies of the app and restarts one that crashes. nginx sits in
front: it handles HTTPS, compresses pages (the page layout shrinks from 431 KB to
124 KB), and picks the right site by name.

**Subdomains, not paths (D-033).** `scorecard.example.dev` needs no change to the
Dash app and doesn't affect other projects. `example.dev/scorecard` would mean
changing the app's URL settings and sharing one nginx block between projects.

**Two users and no database password (D-034).** The public app runs as
`scorecard_web`, which can only read. The pipeline runs as `scorecard`, which owns
the tables. This is *least privilege*: a break-in through the website can't
change the data. PostgreSQL checks which Linux user is connecting, so there is no
password to store, leak or rotate.

**One script applies configuration (D-035).** Setup, updates and the HTTPS step
all call `apply_config.sh`, so the server always matches the repository.
`update.sh` checks that the new version answers, and returns to the previous
commit if it doesn't.

**A weekly timer: back up, refresh, restart (D-036).** The app reads all schools
into memory when it starts, so new data needs a restart. A release that is already
loaded is skipped, so most weeks this takes seconds.

**Restores are tested, not assumed (D-037).** `restore_db.sh --check` loads the
newest backup into a temporary database and counts the schools. A real restore
uses the same code and only swaps the databases once that has worked.

**Loading the data in 2 GB (D-038).** The first test on a clean 2 GB server was
killed for running out of memory: the full-width step needed 3.7 GB. Writing the
JSON in slices of 500 schools, after releasing the raw table, cut that to 1.1 GB
with identical output. The setup script also adds 2 GB of swap as a margin.
