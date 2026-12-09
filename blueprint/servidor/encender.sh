#!/bin/bash
# Cambio final: panel.hogariva.shop pasa a este servidor y se encienden los flujos.
# Antes: (1) Render suspendido, (2) en Shopify DNS, "panel" cambiado a registro A -> IP de este servidor.
set -euo pipefail
DIR=/opt/hogariva
cd "$DIR"
read -rp "¿Ya suspendiste Render y cambiaste 'panel' en el DNS de Shopify? Escribe SI: " OK
[ "$OK" = "SI" ] || { echo "Cancelado, no cambié nada."; exit 1; }

git -C .repo pull -q
cp .repo/blueprint/servidor/docker-compose.yml .repo/blueprint/servidor/Caddyfile .
sed -i 's/^DOMINIO=.*/DOMINIO=panel.hogariva.shop/' .env
grep -q '^DOMINIO_EXTRA=' .env || echo 'DOMINIO_EXTRA=servidor.hogariva.shop' >> .env
docker compose up -d
sleep 20

if docker compose exec -T n8n n8n --help 2>/dev/null | grep -q 'publish:workflow'; then CMD=publish:workflow; else CMD=update:workflow; fi
while read -r id; do
  [ -n "$id" ] || continue
  if [ "$CMD" = publish:workflow ]; then
    docker compose exec -T n8n n8n publish:workflow --id="$id"
  else
    docker compose exec -T n8n n8n update:workflow --id="$id" --active=true
  fi
done < migracion/activos.txt
docker compose restart n8n
sleep 30
echo "Panel: $(curl -s -o /dev/null -w '%{http_code}' -m 60 https://panel.hogariva.shop/healthz) (200 = funciona)"
echo "LISTO. Mándale captura a Claude."
