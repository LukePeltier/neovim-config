#!/usr/bin/env bash
# Trust the proxy's CA (it intercepts TLS to enforce the policy), then run.
set -euo pipefail

ca=/mitm-ca/mitmproxy-ca-cert.pem
for _ in $(seq 1 60); do [ -s "$ca" ] && break; sleep 0.5; done
if [ ! -s "$ca" ]; then
  echo "sim: proxy CA not found at $ca (is the proxy running?)" >&2
  exit 1
fi
cp "$ca" /usr/local/share/ca-certificates/sim-proxy.crt
update-ca-certificates >/dev/null 2>&1

exec "$@"
