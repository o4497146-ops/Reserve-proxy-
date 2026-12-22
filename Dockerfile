FROM ghcr.io/xtls/xray-core:latest AS xray
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends nginx supervisor ca-certificates curl && rm -rf /var/lib/apt/lists/*
COPY --from=xray /usr/local/bin/xray /usr/local/bin/xray

WORKDIR /app
RUN pip install --no-cache-dir fastapi uvicorn psutil
COPY app.py /app/app.py
COPY dashboard.html /app/dashboard.html
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY supervisord.conf /etc/supervisor/conf.d/supervisord.conf

RUN mkdir -p /data /run/nginx && chown -R www-data:www-data /var/lib/nginx
ENV PORT=3000
EXPOSE 3000

CMD ["/usr/bin/supervisord", "-n", "-c", "/etc/supervisor/supervisord.conf"]
