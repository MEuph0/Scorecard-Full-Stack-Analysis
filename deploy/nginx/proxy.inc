# Pass requests to the Dash app (gunicorn), which only listens on this machine.
include /opt/scorecard/deploy/nginx/gzip.inc;
location / {
    proxy_pass http://127.0.0.1:8050;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
