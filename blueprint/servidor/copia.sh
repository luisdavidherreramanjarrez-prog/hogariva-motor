#!/bin/bash
# Copia diaria de las dos bases (n8n y hogariva). Guarda 14 días.
# La instala instalar.sh en el cron de root (3:15 a.m. hora Colombia).
set -euo pipefail
cd /opt/hogariva
DESTINO=/opt/hogariva/copias
mkdir -p "$DESTINO"
HOY=$(date +%F)
for base in n8n hogariva; do
  docker compose exec -T postgres pg_dump -U hogariva -Fc "$base" > "$DESTINO/${base}_${HOY}.dump"
done
find "$DESTINO" -name '*.dump' -mtime +14 -delete
echo "$(date '+%F %T') copia OK" >> "$DESTINO/registro.txt"
