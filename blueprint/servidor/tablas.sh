#!/bin/bash
# Copia las "Data tables" de n8n (candidatos, publicados, ventas...) de la base de Render (Supabase)
# al n8n nuevo. Solo LEE Supabase. Las tablas quedan en el proyecto del dueño del n8n nuevo.
set -euo pipefail
DIR=${DIR:-/opt/hogariva}
M=$DIR/migracion
cd "$DIR"; mkdir -p "$M"; chmod 700 "$M"; umask 077
trap 'rm -f "$M/pg.env" "$M"/t_*.csv' EXIT

if [ -z "${PRUEBA_LOCAL:-}" ]; then
  echo "En Render → hogariva-n8n → Environment, copia cada variable con su botón y pégala aquí (clic derecho + Enter)."
  read -rp  "DB_POSTGRESDB_HOST: " H
  read -rp  "DB_POSTGRESDB_PORT (si no existe, solo Enter): " P; P=${P:-5432}
  read -rp  "DB_POSTGRESDB_DATABASE (si no existe, solo Enter): " D; D=${D:-postgres}
  read -rp  "DB_POSTGRESDB_USER: " U
  read -rsp "DB_POSTGRESDB_PASSWORD: " PW; echo
  printf 'PGHOST=%s\nPGPORT=%s\nPGDATABASE=%s\nPGUSER=%s\nPGPASSWORD=%s\nPGSSLMODE=require\n' "$H" "$P" "$D" "$U" "$PW" > "$M/pg.env"
  origen()  { docker run --rm -i --env-file "$M/pg.env" pgvector/pgvector:pg16 psql -v ON_ERROR_STOP=1 -qAtX "$@"; }
  destino() { docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -qAtX -U hogariva -d n8n "$@"; }
else
  origen()  { psql -v ON_ERROR_STOP=1 -qAtX -d "$ORIGEN_DB" "$@"; }
  destino() { psql -v ON_ERROR_STOP=1 -qAtX -d "$DESTINO_DB" "$@"; }
fi

leer_csv() {  # $1 tabla → CSV con encabezado (solo lectura)
  origen -c "BEGIN READ ONLY" -c "COPY (SELECT * FROM \"$1\") TO STDOUT WITH CSV HEADER" -c "COMMIT" > "$M/t_$1.csv"
}
columnas() { head -1 "$M/t_$1.csv" | sed 's/[^,][^,]*/"&"/g'; }

TABLAS=$(origen -c "SELECT table_name FROM information_schema.tables WHERE table_schema='public'
  AND table_name LIKE 'data_table_user_%' ORDER BY 1")
N=$(origen -c "SELECT count(*) FROM data_table")
echo "En Render hay $N tablas de datos."
[ "$N" -gt 0 ] || { echo "Nada que copiar."; exit 0; }

PROY=$(destino -c "SELECT id FROM project WHERE type='personal' ORDER BY \"createdAt\" LIMIT 1")
[ -n "$PROY" ] || { echo "No encontré el proyecto del n8n nuevo."; exit 1; }

# 1) definiciones (data_table con el proyecto nuevo, luego sus columnas)
for T in data_table data_table_column; do
  leer_csv "$T"; C=$(columnas "$T")
  EXTRA=""; [ "$T" = data_table ] && EXTRA="UPDATE t SET \"projectId\" = '$PROY';"
  destino -c "CREATE TEMP TABLE t AS SELECT $C FROM \"$T\" WITH NO DATA" \
          -c "COPY t ($C) FROM STDIN WITH CSV HEADER" \
          -c "$EXTRA INSERT INTO \"$T\" ($C) SELECT $C FROM t ON CONFLICT DO NOTHING" < "$M/t_$T.csv"
done

# 2) cada tabla con sus filas
for T in $TABLAS; do
  DDL=$(origen -c "SELECT string_agg(format('%I %s', column_name,
           CASE WHEN column_name='id' AND (column_default LIKE 'nextval%' OR is_identity='YES') THEN 'serial PRIMARY KEY'
                WHEN data_type='USER-DEFINED' THEN 'text' ELSE data_type END
           || CASE WHEN column_name<>'id' AND column_default IS NOT NULL THEN ' DEFAULT '||column_default ELSE '' END
           || CASE WHEN column_name<>'id' AND is_nullable='NO' THEN ' NOT NULL' ELSE '' END), ', ' ORDER BY ordinal_position)
         FROM information_schema.columns WHERE table_schema='public' AND table_name='$T'")
  leer_csv "$T"; C=$(columnas "$T")
  destino -c "CREATE TABLE IF NOT EXISTS \"$T\" ($DDL)" \
          -c "CREATE TEMP TABLE t AS SELECT $C FROM \"$T\" WITH NO DATA" \
          -c "COPY t ($C) FROM STDIN WITH CSV HEADER" \
          -c "INSERT INTO \"$T\" ($C) SELECT $C FROM t WHERE NOT EXISTS (SELECT 1 FROM \"$T\" LIMIT 1)" < "$M/t_$T.csv"
  destino -c "SELECT setval(pg_get_serial_sequence('\"$T\"','id'), GREATEST((SELECT max(id) FROM \"$T\"), 1))" >/dev/null 2>&1 || true
  echo "  ✔ $T: $(destino -c "SELECT count(*) FROM \"$T\"") filas"
done

[ -n "${PRUEBA_LOCAL:-}" ] && exit 0
echo "Reiniciando n8n y volviendo a encender los flujos..."
C=$(docker compose exec -T n8n n8n --help </dev/null 2>/dev/null | grep -q publish:workflow && echo "publish:workflow" || echo "update:workflow --active=true")
for id in $(cat migracion/activos.txt); do docker compose exec -T n8n n8n $C --id=$id </dev/null >/dev/null 2>&1 || true; done
docker compose restart n8n >/dev/null; sleep 40
echo "Panel: $(curl -s -o /dev/null -w '%{http_code}' -m 60 https://panel.hogariva.shop/webhook/hogariva-panel) (200 = funciona)"
echo "LISTO. Mándale captura a Claude."
