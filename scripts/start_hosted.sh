#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export HOSTED=true
: "${DATABASE_URL:?Set the private Neon connection string on the host}"
: "${APP_PASSWORD:?Generate an owner password on the host}"
: "${APP_USERNAME:?Set an owner username on the host}"
# Alembic uses a direct connection. The web process keeps the pooled URL.
DATABASE_URL="${DATABASE_URL_UNPOOLED:-$DATABASE_URL}" python -m alembic upgrade head
exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-10000}" --workers 1 --no-access-log --proxy-headers --forwarded-allow-ips="*"
