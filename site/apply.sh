#!/usr/bin/env bash
# Deploy foxpen.yomiplush.dev.
# Requirements: sudo, nginx, Authelia (docker), Tailscale, and a wildcard certificate already installed.
# Safe to run repeatedly. If Authelia validation fails, restore the previous configuration.
#
#   bash site/apply.sh
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
SITE=$ROOT/site
DOMAIN=foxpen.yomiplush.dev
WEBROOT=/var/www/foxpen
TAILNET_V6=fd7a:115c:a1e0::7839:ea77
CF_TOKEN=/root/.cf-acme-token
AUTHELIA_CONF=/home/yomiplush/authelia/config/configuration.yml

echo "== 1. Build the app download =="
rm -f "$SITE/foxpen.zip"
( cd "$ROOT" && zip -qr "$SITE/foxpen.zip" FoxPen.swiftpm FoxPen.txt )
echo "   $(du -h "$SITE/foxpen.zip" | cut -f1) $SITE/foxpen.zip"

echo "== 2. Static files =="
sudo install -d -m 755 "$WEBROOT"
sudo rsync -a --delete --exclude '*.zip' --exclude '*.conf' --exclude 'apply.sh' "$SITE/" "$WEBROOT/"
sudo install -m 644 "$SITE/foxpen.zip" "$WEBROOT/foxpen.zip"
sudo chown -R root:root "$WEBROOT"
sudo chmod -R a+rX "$WEBROOT"

echo "== 3. nginx vhost =="
sudo install -m 644 "$SITE/foxpen.yomiplush.conf" /etc/nginx/sites-available/foxpen.yomiplush.conf
sudo ln -sfn /etc/nginx/sites-available/foxpen.yomiplush.conf /etc/nginx/sites-enabled/foxpen.yomiplush.conf
sudo nginx -t
sudo systemctl reload nginx

echo "== 4. Authelia access control =="
BACKUP="$AUTHELIA_CONF.bak-foxpen-$(date +%Y%m%dT%H%M%S)"
sudo cp -a "$AUTHELIA_CONF" "$BACKUP"
if ! sudo grep -q "domain: '$DOMAIN'" "$AUTHELIA_CONF"; then
    sudo python3 - "$AUTHELIA_CONF" "$DOMAIN" <<'PY'
import sys
from pathlib import Path

path = Path(sys.argv[1])
domain = sys.argv[2]
text = path.read_text(encoding="utf-8")
rule = (
    f"  - domain: '{domain}'\n"
    "    policy: 'two_factor'\n"
    "    subject:\n"
    "      - 'user:plushiesdealer@gmail.com'\n\n"
)
marker = "\nsession:\n"
if marker not in text:
    raise SystemExit("session: section not found")
path.write_text(text.replace(marker, "\n" + rule + "session:\n", 1), encoding="utf-8")
PY
fi
if ! sudo docker exec authelia authelia validate-config --config /config/configuration.yml >/tmp/foxpen-authelia-check.log 2>&1; then
    echo "Authelia configuration validation failed. Restoring the previous configuration." >&2
    sudo cp -a "$BACKUP" "$AUTHELIA_CONF"
    cat /tmp/foxpen-authelia-check.log >&2
    exit 1
fi
sudo docker restart authelia >/dev/null

echo "== 5. DNS (AAAA, DNS only) =="
if getent ahostsv6 "$DOMAIN" >/dev/null 2>&1; then
    echo "   $DOMAIN already resolves"
else
    sudo python3 - "$DOMAIN" "$TAILNET_V6" "$CF_TOKEN" <<'PY'
import json
import sys
import urllib.request

domain, address, token_file = sys.argv[1:4]
token = open(token_file, encoding="utf-8").read().strip()
headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def call(url, data=None):
    request = urllib.request.Request(
        url, headers=headers, data=json.dumps(data).encode() if data else None)
    with urllib.request.urlopen(request, timeout=15) as response:
        payload = json.load(response)
    if not payload.get("success"):
        raise SystemExit(payload.get("errors"))
    return payload["result"]


zones = call("https://api.cloudflare.com/client/v4/zones?name=yomiplush.dev")
zone_id = zones[0]["id"]
record = {"type": "AAAA", "name": domain, "content": address, "ttl": 1, "proxied": False}
existing = call(
    f"https://api.cloudflare.com/client/v4/zones/{zone_id}/dns_records?type=AAAA&name={domain}")
if existing:
    call(f"https://api.cloudflare.com/client/v4/zones/{zone_id}/dns_records/{existing[0]['id']}", record)
    print(f"   updated {domain} -> {address}")
else:
    call(f"https://api.cloudflare.com/client/v4/zones/{zone_id}/dns_records", record)
    print(f"   created {domain} -> {address}")
PY
fi

echo "== 6. Verification =="
sleep 2
curl -sS -k -o /dev/null -w "   tailnet (loopback): %{http_code} (302 goes to Authelia)\n" \
    --resolve "$DOMAIN:443:127.0.0.1" "https://$DOMAIN/"
curl -sS -k -o /dev/null -w "   static files:        %{http_code}\n" \
    --resolve "$DOMAIN:443:127.0.0.1" "https://$DOMAIN/icon.svg"
sudo docker exec authelia authelia access-control check-policy \
    --config /config/configuration.yml --url "https://$DOMAIN/" \
    --username plushiesdealer@gmail.com 2>&1 | tail -1 | sed 's/^/   /'
echo
echo "Open https://$DOMAIN/ in a browser and complete Authelia's two-factor authentication."
