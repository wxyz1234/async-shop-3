#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UV_BIN="${UV_BIN:-/Users/renziyu/.local/bin/uv}"

cat <<'COMMANDS'
Local end-to-end test commands:

1. Start local services when Docker is available:
   scripts/start-local-docker.sh

2. Run the executable unittest e2e suite:
   /Users/renziyu/.local/bin/uv run --no-sync python -m unittest discover -s tests

3. Focus only on tests/e2e while iterating:
   /Users/renziyu/.local/bin/uv run --no-sync python -m unittest discover -s tests/e2e

4. Run real Docker/Temporal e2e tests after services are healthy:
   ASYNC_SHOP_REAL_E2E=1 /Users/renziyu/.local/bin/uv run --no-sync python -m unittest tests.e2e.test_order_workflows_real_services

5. Stop local services:
   docker compose down
COMMANDS

cd "$PROJECT_ROOT"
"$UV_BIN" run --no-sync python -m unittest discover -s tests/e2e
