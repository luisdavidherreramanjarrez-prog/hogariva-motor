#!/bin/bash
# Copia diaria (3:15 a.m. Colombia): bases n8n y hogariva + configuración (.env, Hermes, Caddy, compose).
# Se guardan 14 días en el servidor. Fuera del servidor:
#   - Telegram: el bot le manda a Luis la copia del día CIFRADA (AES-256, clave COPIAS_CLAVE del .env).
#   - Google Drive: si algún día se conecta (drive.sh), 30 días en Drive, también cifradas.
# Para abrir una copia de Telegram (en el servidor o en cualquier Linux), con las partes descargadas:
#   cat hogariva_copia_FECHA.enc.parte* | openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass pass:LA_CLAVE | tar xz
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

leer() { grep -E "^$1=" .env | head -1 | cut -d= -f2- || true; }

# --- Google Drive (opcional) ---
if command -v rclone >/dev/null && rclone listremotes 2>/dev/null | grep -q '^cifrado:$'; then
  if rclone copy "$DESTINO" cifrado: --include "*_${HOY}.*" --retries 3 && rclone delete cifrado: --min-age 30d; then
    NOTA="$NOTA · Drive OK"
  else
    NOTA="$NOTA · Drive FALLÓ"
  fi
fi

# --- Telegram: copia cifrada fuera del servidor ---
TOKEN=$(leer TELEGRAM_BOT_TOKEN); CHAT=$(leer TELEGRAM_HOME_CHANNEL); CLAVE=$(leer COPIAS_CLAVE)
if [ -n "$TOKEN" ] && [ -n "$CHAT" ] && [ -n "$CLAVE" ]; then
  TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
  ARCHIVOS=("hogariva_${HOY}.dump" "config_${HOY}.tar.gz")
  # la base de n8n puede ser grande (historial de ejecuciones): solo va si cabe en 3 partes
  if [ "$(stat -c %s "$DESTINO/n8n_${HOY}.dump")" -lt $((130*1024*1024)) ]; then
    ARCHIVOS+=("n8n_${HOY}.dump"); SIN_N8N=""
  else
    SIN_N8N=" (sin la base de n8n: muy grande, queda solo en el servidor)"
  fi
  PAQ="$TMP/hogariva_copia_${HOY}.enc"
  tar cz -C "$DESTINO" "${ARCHIVOS[@]}" | \
    COPIAS_CLAVE="$CLAVE" openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:COPIAS_CLAVE -out "$PAQ"
  split -b 45M -d -a 2 "$PAQ" "$PAQ.parte"
  rm -f "$PAQ"
  PARTES=("$TMP"/*.parte*); N=${#PARTES[@]}; I=0; BIEN=1
  for p in "${PARTES[@]}"; do
    I=$((I+1))
    TXT="🔐 Copia de seguridad cifrada del ${HOY} (parte ${I} de ${N})${SIN_N8N}. Guárdala; se abre con tu clave de copias."
    R=$(curl -s -m 300 "https://api.telegram.org/bot${TOKEN}/sendDocument" \
          --form-string "chat_id=${CHAT}" --form-string "caption=${TXT}" \
          --form-string "disable_notification=true" -F "document=@${p}" || true)
    echo "$R" | grep -q '"ok":true' || BIEN=0
  done
  if [ "$BIEN" = 1 ]; then NOTA="$NOTA · Telegram OK ($N partes)"; else NOTA="$NOTA · Telegram FALLÓ"; fi
  if [ "$BIEN" = 0 ]; then
    curl -s -m 20 "https://api.telegram.org/bot${TOKEN}/sendMessage" --form-string "chat_id=${CHAT}" \
      --form-string "text=⚠️ La copia de seguridad de hoy quedó en el servidor, pero no pude mandártela cifrada por Telegram. Mañana se reintenta." >/dev/null || true
  fi
fi
echo "$(date '+%F %T') copia $NOTA" >> "$DESTINO/registro.txt"
