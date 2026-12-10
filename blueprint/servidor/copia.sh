#!/bin/bash
# Copia diaria (3:15 a.m. Colombia): bases n8n y hogariva + configuración (.env, Hermes, Caddy, compose).
# Se guardan 14 días en el servidor y, si Google Drive está conectado (drive.sh), 30 días en Drive CIFRADAS.
set -euo pipefail
cd /opt/hogariva
DESTINO=/opt/hogariva/copias
mkdir -p "$DESTINO"; chmod 700 "$DESTINO"
HOY=$(date +%F)
for base in n8n hogariva; do
  docker compose exec -T postgres pg_dump -U hogariva -Fc "$base" > "$DESTINO/${base}_${HOY}.dump"
done
tar czf "$DESTINO/config_${HOY}.tar.gz" .env docker-compose.yml Caddyfile hermes 2>/dev/null || true
chmod 600 "$DESTINO"/*
find "$DESTINO" \( -name '*.dump' -o -name '*.tar.gz' \) -mtime +14 -delete
NOTA="local OK"
if command -v rclone >/dev/null && rclone listremotes 2>/dev/null | grep -q '^cifrado:$'; then
  if rclone copy "$DESTINO" cifrado: --include "*_${HOY}.*" --retries 3 && rclone delete cifrado: --min-age 30d; then
    NOTA="local OK · Drive OK"
  else
    NOTA="local OK · Drive FALLÓ"
  fi
fi
echo "$(date '+%F %T') copia $NOTA" >> "$DESTINO/registro.txt"
