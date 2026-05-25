#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

cd "$PROJECT_ROOT"

if [ -d /Applications/Docker.app/Contents/Resources/bin ]; then
  PATH="/Applications/Docker.app/Contents/Resources/bin:$PATH"
fi

DOCKER_BIN="${DOCKER_BIN:-}"
if [ -z "$DOCKER_BIN" ]; then
  if command -v docker >/dev/null 2>&1; then
    DOCKER_BIN="docker"
  elif [ -x /Applications/Docker.app/Contents/Resources/bin/docker ]; then
    DOCKER_BIN="/Applications/Docker.app/Contents/Resources/bin/docker"
  else
    echo "docker command not found; install Docker Desktop or set DOCKER_BIN" >&2
    exit 127
  fi
fi

export DOCKER_BUILDKIT="${DOCKER_BUILDKIT:-0}"

APP_SERVICES="management-api workflow-worker inventory-mock payment-mock logistics-mock"

"$DOCKER_BIN" compose build --pull=false $APP_SERVICES

"$DOCKER_BIN" compose up -d --no-build \
  postgres \
  temporal \
  temporal-ui \
  management-api \
  workflow-worker \
  inventory-mock \
  payment-mock \
  logistics-mock

cat <<'EOF'
Local Docker services are starting:
  API:         http://localhost:8000
  Inventory:   http://localhost:8001
  Payment:     http://localhost:8002
  Logistics:   http://localhost:8003
  Temporal UI: http://localhost:8080
  Temporal:    localhost:7233

Run real-service e2e tests after /health returns ok:
  ASYNC_SHOP_REAL_E2E=1 uv run --no-sync python -m unittest tests.e2e.test_order_workflows_real_services

Stop services:
  docker compose down
EOF
