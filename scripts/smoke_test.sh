#!/usr/bin/env bash
# Smoke test used by the deploy stage: wait for /health, create an appeal, run one action.
set -euo pipefail

BASE="${BASE_URL:-http://localhost:8000}"

ready=0
for _ in $(seq 1 30); do
  code=$(curl -s -o /dev/null -w '%{http_code}' "$BASE/health" || true)
  if [ "$code" = "200" ]; then
    ready=1
    break
  fi
  sleep 2
done
if [ "$ready" -ne 1 ]; then
  echo "smoke: /health did not return 200" >&2
  exit 1
fi

json_field() { python3 -c "import sys, json; print(json.load(sys.stdin)['$1'])"; }

id=$(curl -sf -X POST "$BASE/api/v1/appeals" \
  -H 'X-Role: resident' -H 'X-Actor: smoke-test' -H 'Content-Type: application/json' \
  -d '{"category":"plumbing","description":"smoke test","address":"smoke"}' | json_field id)

curl -sf -X POST "$BASE/api/v1/appeals/$id/actions/return" \
  -H 'X-Role: dispatcher' -H 'X-Actor: smoke-test' -H 'Content-Type: application/json' \
  -d '{"comment":"smoke test"}' > /dev/null

status=$(curl -sf "$BASE/api/v1/appeals/$id" | json_field status)
if [ "$status" != "returned" ]; then
  echo "smoke: expected status returned, got $status" >&2
  exit 1
fi
echo "smoke: ok (appeal $id, status $status)"
