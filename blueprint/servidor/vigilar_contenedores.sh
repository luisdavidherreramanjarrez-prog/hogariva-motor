#!/usr/bin/env bash
# Vigilancia desde fuera (cron del servidor, cada 5 min): si un servicio de Hogariva no está corriendo
# (incluido el trabajador, que es el que vigila por dentro), lo levanta y avisa por Telegram.
set -u
cd /opt/hogariva || exit 1
esperados="postgres n8n caddy trabajador herramientas memoria lectura hermes ventas"
corriendo=$(docker compose ps --status running --services 2>/dev/null)
caidos=""
for s in $esperados; do
  docker compose config --services 2>/dev/null | grep -qx "$s" || continue
  echo "$corriendo" | grep -qx "$s" || caidos="$caidos $s"
done
# 22-dic: Emma (ventas) puede estar encendida pero colgada. Dos revisiones malas seguidas (10 min) = se reinicia
colgada=/tmp/hogariva-ventas-colgada
if echo "$corriendo" | grep -qx ventas; then
  if timeout 25 docker compose exec -T ventas python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8100/salud', timeout=15)" >/dev/null 2>&1; then
    rm -f "$colgada"
  elif [ -f "$colgada" ]; then
    rm -f "$colgada"; docker compose restart ventas >/dev/null 2>&1; caidos="$caidos ventas"
  else
    touch "$colgada"
  fi
fi
[ -z "$caidos" ] && exit 0
docker compose up -d $caidos >/dev/null 2>&1
sleep 20
ahora=$(docker compose ps --status running --services 2>/dev/null)
msg="🔴 Vigilancia: estos servicios estaban caídos:${caidos}. Los volví a encender."
for s in $caidos; do echo "$ahora" | grep -qx "$s" || msg="$msg ⚠️ $s NO volvió a encender: revisa el servidor."; done
TOKEN=$(grep -E '^TELEGRAM_BOT_TOKEN=' .env | cut -d= -f2-); CHAT=$(grep -E '^TELEGRAM_HOME_CHANNEL=' .env | cut -d= -f2-)
[ -n "$TOKEN" ] && [ -n "$CHAT" ] && curl -s -m 20 "https://api.telegram.org/bot${TOKEN}/sendMessage" \
  --data-urlencode "chat_id=${CHAT}" --data-urlencode "text=${msg}" >/dev/null
echo "[$(date -u +%F' '%H:%M)]$caidos"
