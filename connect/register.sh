#!/usr/bin/env bash
# Register (or re-register) the Debezium Postgres connector and wait until it runs.
set -euo pipefail
URL="${CONNECT_URL:-http://localhost:58083}"
DIR="$(cd "$(dirname "$0")" && pwd)"
until curl -sf "$URL/connectors" >/dev/null; do sleep 2; done
curl -s -X DELETE "$URL/connectors/gtm-postgres-cdc" >/dev/null || true
curl -sf -X POST -H 'Content-Type: application/json' --data @"$DIR/postgres-connector.json" "$URL/connectors" >/dev/null
for _ in $(seq 1 60); do
  state=$(curl -s "$URL/connectors/gtm-postgres-cdc/status" | python3 -c 'import sys,json; d=json.load(sys.stdin); print(d["connector"]["state"], *[t["state"] for t in d["tasks"]])' 2>/dev/null || true)
  if [[ "$state" == "RUNNING RUNNING" ]]; then echo "connector RUNNING"; exit 0; fi
  sleep 1
done
echo "connector not running: $state"; exit 1
