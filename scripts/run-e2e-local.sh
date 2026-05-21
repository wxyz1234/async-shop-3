#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UV_BIN="${UV_BIN:-/Users/renziyu/.local/bin/uv}"

cat <<'COMMANDS'
Local end-to-end test commands:

1. Start local services when Docker is available:
   docker compose up -d postgres temporal mock-inventory mock-payment mock-logistics worker management-api

2. Run the executable unittest e2e suite:
   /Users/renziyu/.local/bin/uv run --no-sync python -m unittest discover -s tests

3. Focus only on tests/e2e while iterating:
   /Users/renziyu/.local/bin/uv run --no-sync python -m unittest discover -s tests/e2e

4. Stop local services:
   docker compose down
COMMANDS

cd "$PROJECT_ROOT"
"$UV_BIN" run --no-sync python -m unittest discover -s tests/e2e
