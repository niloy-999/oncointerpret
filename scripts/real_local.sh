#!/usr/bin/env bash
# Local web app (SQLite) with the real-data case registered. Run from the project folder with the virtual environment active:
#   bash scripts/real_local.sh          # first run: creates the local database, seeds demo users, registers the real genome, starts the API on :8000
#   bash scripts/real_local.sh --fresh  # delete the local database and start over
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/apps/api"
[ "${1:-}" = "--fresh" ] && rm -rf real_local.db data/real_local_storage
export PYTHONPATH="$ROOT:$ROOT/apps/api"
export ONCO_DATABASE_URL="sqlite:///./real_local.db"
export ONCO_STORAGE_DIR="./data/real_local_storage"
export ONCO_ADMIN_PASSWORD="${ONCO_ADMIN_PASSWORD:-Admin-Passphrase-123}"
export ONCO_DEMO_PASSWORD="${ONCO_DEMO_PASSWORD:-Demo-Passphrase-123}"
export ONCO_CORS_ORIGINS='["http://localhost:4310"]'
alembic upgrade head
python -m app.seed --demo
python "$ROOT/scripts/real_case_app.py" register
echo "API starting on http://127.0.0.1:8000  (admin@example.org / analyst@example.org, passwords as set above)"
exec uvicorn app.main:app --port 8000
