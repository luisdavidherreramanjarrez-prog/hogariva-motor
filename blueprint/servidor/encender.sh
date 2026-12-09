#!/bin/bash
# Cambio final: panel.hogariva.shop pasa a este servidor y se encienden los flujos.
# Antes: (1) Render suspendido, (2) en Shopify DNS, "panel" cambiado a registro A -> IP de este servidor.
set -euo pipefail
DIR=/opt/hogariva
cd "$DIR"
read -rp "¿Ya suspendiste Render y cambiaste 'panel' en el DNS de Shopify? Escribe SI: " OK
[ "$OK" = "SI" ] || { echo "Cancelado, no cambié nada."; exit 1; }

git -C .repo fetch -q origin main:refs/remotes/origin/main && git -C .repo checkout -q -B main origin/main
cp .repo/blueprint/servidor/docker-compose.yml .repo/blueprint/servidor/Caddyfile .
mkdir -p medios

# Argentina en los flujos (catálogo de Shopify creado el 9 dic): crear producto y vigilante
SQL_AR="UPDATE TABLA SET nodes = replace(nodes::text, 'VE: ''237512917155''', 'VE: ''237512917155'', AR: ''240393552035''')::json WHERE nodes::text LIKE '%VE: ''237512917155''%' AND nodes::text NOT LIKE '%AR: ''240393552035''%';"
for t in workflow_entity workflow_history; do
  docker compose exec -T postgres psql -q -U hogariva -d n8n -c "${SQL_AR/TABLA/$t}"
done
sed -i 's/^DOMINIO=.*/DOMINIO=panel.hogariva.shop/' .env
grep -q '^DOMINIO_EXTRA=' .env || echo 'DOMINIO_EXTRA=servidor.hogariva.shop' >> .env
grep -q '^VERIFY_TOKEN=' .env || echo "VERIFY_TOKEN=$(openssl rand -hex 16)" >> .env
grep -q '^COLA_CLAVE=' .env || echo "COLA_CLAVE=$(openssl rand -hex 24)" >> .env
docker compose up -d --build
sleep 20

if docker compose exec -T n8n n8n --help 2>/dev/null | grep -q 'publish:workflow'; then CMD=publish:workflow; else CMD=update:workflow; fi
while read -r id; do
  [ -n "$id" ] || continue
  if [ "$CMD" = publish:workflow ]; then
    docker compose exec -T n8n n8n publish:workflow --id="$id" </dev/null
  else
    docker compose exec -T n8n n8n update:workflow --id="$id" --active=true </dev/null
  fi
done < migracion/activos.txt
docker compose restart n8n
sleep 30
echo "Panel: $(curl -s -o /dev/null -w '%{http_code}' -m 60 https://panel.hogariva.shop/healthz) (200 = funciona)"
echo "Flujos encendidos: $(docker compose exec -T postgres psql -At -U hogariva -d n8n -c 'SELECT count(*) FROM workflow_entity WHERE active')"
echo "LISTO. Mándale captura a Claude."
