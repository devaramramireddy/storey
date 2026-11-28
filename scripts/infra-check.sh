#!/usr/bin/env bash
# Checks that the Docker dev stack is up and healthy. Exits non-zero on the first failure.
set -euo pipefail

COMPOSE=(docker compose -f infra/docker/compose.yml --env-file .env)
fail() { echo "FAIL: $*" >&2; exit 1; }
ok() { echo "ok:   $*"; }

"${COMPOSE[@]}" exec -T postgres pg_isready -U storey -d storey >/dev/null || fail "postgres not ready"
ok "postgres accepting connections"

for db in storey storey_test keycloak; do
  "${COMPOSE[@]}" exec -T postgres psql -U storey -d "$db" -tAc 'select 1' >/dev/null \
    || fail "postgres database '$db' missing"
done
ok "postgres databases storey, storey_test, keycloak exist"

[[ "$("${COMPOSE[@]}" exec -T valkey valkey-cli ping)" == "PONG" ]] || fail "valkey did not answer PONG"
ok "valkey PONG"

code=$(curl -s -o /dev/null -w '%{http_code}' http://localhost:8080/realms/storey/.well-known/openid-configuration)
[[ "$code" == "200" ]] || fail "keycloak realm 'storey' discovery returned $code"
ok "keycloak realm 'storey' discovery 200"

code=$(curl -s -o /dev/null -w '%{http_code}' http://localhost:4000/health/liveliness)
[[ "$code" == "200" ]] || fail "litellm liveliness returned $code"
ok "litellm liveliness 200"

echo "All infra checks passed."
