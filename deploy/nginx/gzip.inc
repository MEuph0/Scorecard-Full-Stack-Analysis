# Compress text. Plotly's JavaScript is several MB, so this matters on a phone.
gzip on;
gzip_proxied any;
gzip_vary on;
gzip_min_length 1024;
gzip_types application/javascript text/javascript text/css application/json image/svg+xml;
