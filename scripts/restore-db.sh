#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
./scripts/check-invariants.sh >/dev/null
unset APP_ENV APP_SLUG POSTGRES_USER POSTGRES_DB COMPOSE_PROJECT_NAME COMPOSE_FILE
set -a
source .env
source .env.local
set +a
exec python3 ./tools/postgres_backup.py restore "$@"
