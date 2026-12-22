#!/usr/bin/env bash
# One-shot VLESS node that accepts ANY Host header and ANY SNI.
# Run as root on a fresh Ubuntu/Debian VPS:  bash setup-node.sh
set -euo pipefail

PORT="${PORT:-443}"
WS_PATH="${WS_PATH:-/vmess}"
FAKE_NAME="${FAKE_NAME:-smarty.co.uk}"

UUID="$(cat /proc/sys/kernel/random/uuid)"
PUBIP="$(curl -4 -s --max-time 10 https://api.ipify.org || curl -4 -s --max-time 10 https://ifconfig.me)"

echo "== installing packages =="
export DEBIAN_FRONTEND=noninteractive
apt-get update -y -qq
apt-get install -y -qq curl unzip nginx openssl >/dev/null

echo "== installing xray =="
bash -c "$(curl -L -s https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install >/dev/null

echo "== self-signed certificate for ${FAKE_NAME} =="
mkdir -p /etc/xray-cert
openssl req -x509 -newkey rsa:2048 -nodes -days 3650 \
  -keyout /etc/xray-cert/key.pem -out /etc/xray-cert/cert.pem \
  -subj "/CN=${FAKE_NAME}" >/dev/null 2>&1
chmod 600 /etc/xray-cert/key.pem

echo "== xray config =="
cat > /usr/local/etc/xray/config.json <<JSON
{
  "log": {"loglevel": "warning"},
  "inbounds": [{
    "listen": "127.0.0.1",
    "port": 10000,
    "protocol": "vless",
    "settings": {"clients": [{"id": "${UUID}"}], "decryption": "none"},
    "streamSettings": {"network": "ws", "wsSettings": {"path": "${WS_PATH}"}}
  }],
  "outbounds": [{"protocol": "freedom"}]
}
JSON
systemctl restart xray

echo "== nginx: accept ANY host on ${WS_PATH} =="
cat > /etc/nginx/sites-available/xnode <<NGINX
server {
    listen ${PORT} ssl default_server;
    listen [::]:${PORT} ssl default_server;
    server_name _;
    ssl_certificate     /etc/xray-cert/cert.pem;
    ssl_certificate_key /etc/xray-cert/key.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    client_max_body_size 0;
    location ${WS_PATH} {
        if (\$http_upgrade != "websocket") { return 404; }
        proxy_pass http://127.0.0.1:10000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host \$host;
        proxy_read_timeout 3600s;
    }
    location / { return 404; }
}
NGINX
rm -f /etc/nginx/sites-enabled/default
ln -sf /etc/nginx/sites-available/xnode /etc/nginx/sites-enabled/xnode
nginx -t >/dev/null 2>&1
systemctl restart nginx

echo
echo "=================== READY ==================="
echo "Server IP : ${PUBIP}"
echo "Port      : ${PORT}"
echo "Path      : ${WS_PATH}"
echo "UUID      : ${UUID}"
echo
echo "Client link (host and sni are the fake names, cert is self-signed so skip-verify must be ON):"
echo "vless://${UUID}@${PUBIP}:${PORT}?encryption=none&security=tls&type=ws&host=${FAKE_NAME}&sni=nexus-websocket-b.intercom.io&path=$(printf %s "${WS_PATH}" | sed 's#/#%2F#')&allowInsecure=1#node"
echo "============================================="
