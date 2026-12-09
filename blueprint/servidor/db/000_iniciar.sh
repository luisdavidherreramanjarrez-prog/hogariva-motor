#!/bin/bash
# Corre UNA sola vez, cuando Postgres arranca por primera vez con el volumen vacío.
# n8n usa la base "n8n"; el cerebro del Blueprint vive en la base "hogariva" (esquema bm).
set -euo pipefail
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname n8n <<'SQL'
CREATE DATABASE hogariva;
SQL
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname hogariva <<'SQL'
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
SQL
for f in "${SQL_DIR:-/docker-entrypoint-initdb.d/sql}"/0*.sql; do
  echo "Cargando $f"
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname hogariva -f "$f"
done
