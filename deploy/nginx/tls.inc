# One certificate covers the portfolio, www and the Scorecard app.
ssl_certificate     /etc/letsencrypt/live/scorecard/fullchain.pem;
ssl_certificate_key /etc/letsencrypt/live/scorecard/privkey.pem;
ssl_protocols TLSv1.2 TLSv1.3;
