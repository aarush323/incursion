#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .local
chmod 700 .local
if [[ ! -f .local/db.env ]]; then
  (umask 077; echo "POSTGRES_PASSWORD=$(openssl rand -hex 32)" >.local/db.env)
fi
if [[ ! -f .local/app.env ]]; then
  (umask 077; echo "FIELD_DB_PASSWORD=$(openssl rand -hex 32)" >.local/app.env
    echo "FIELD_SECRET=$(openssl rand -hex 32)" >>.local/app.env)
fi
source .local/app.env
docker compose up -d --wait db
docker compose exec -T db psql -q -v ON_ERROR_STOP=1 -U postgres -d fieldmark <<SQL
CREATE EXTENSION IF NOT EXISTS vector;
SELECT 'CREATE ROLE fieldapp LOGIN' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname='fieldapp')\gexec
ALTER ROLE fieldapp PASSWORD '$FIELD_DB_PASSWORD';
CREATE SCHEMA IF NOT EXISTS fieldmark AUTHORIZATION fieldapp;
ALTER ROLE fieldapp SET search_path = fieldmark, public;
SQL
(cd apps/api && uv sync --frozen)
(cd apps/web && pnpm install --frozen-lockfile)
