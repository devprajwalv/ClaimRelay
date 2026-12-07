#!/usr/bin/env bash
# Exercise the real gateway over loopback TLS on a disposable Compose test host.
set -euo pipefail
export DEMO_HOST=localhost
password=$(openssl rand -hex 16)
DEMO_PASSWORD_HASH=$(printf '%s\n' "$password" | docker run --rm -i caddy:2.10-alpine caddy hash-password)
export DEMO_PASSWORD_HASH
dc=(docker compose -f compose.yaml -f compose.hosted.yaml)
"${dc[@]}" up --no-build --no-deps -d gateway
trap '"${dc[@]}" stop gateway' EXIT
# localhost uses Caddy's private CA. Only the disposable runner skips CA verification.
for _ in {1..30}; do
  if curl -ksf -u "reviewer:$password" https://localhost/docs >/dev/null; then break; fi
  sleep 1
done
test "$(curl -ks -o /dev/null -w '%{http_code}' https://localhost/docs)" = 401
curl -ksf -u "reviewer:$password" https://localhost/openapi.json | jq -e '.paths["/claims"]' >/dev/null
test "$(curl -ks -u "reviewer:$password" -o /dev/null -w '%{http_code}' https://localhost/admin/failures)" = 404
curl -ksf -u "reviewer:$password" https://localhost/budget | jq -e '.currency == "INR"' >/dev/null
