#!/usr/bin/env bash
# Se actualiza solo: cada 10 minutos mira si hay cambios nuevos en GitHub (main). Si los hay, los instala
# (hermes_conectar.sh reconstruye trabajador, herramientas y Hermes) y avisa a Luis por Telegram.
# El merge de Luis en GitHub sigue siendo la aprobación: aquí solo se instala lo que él ya aprobó.
set -u
cd /opt/hogariva || exit 1
exec 9>/opt/hogariva/.actualizando.lock
flock -n 9 || exit 0                                   # si ya hay una actualización corriendo, no empieza otra
git -C .repo fetch -q origin main:refs/remotes/origin/main || exit 0
antes=$(git -C .repo rev-parse HEAD)
nuevo=$(git -C .repo rev-parse origin/main)
[ "$antes" = "$nuevo" ] && exit 0
echo "[$(date -u +%F' '%H:%M)] actualizando ${antes:0:7} -> ${nuevo:0:7}"
cambios=$(git -C .repo log --format='• %s' "$antes..$nuevo" | head -8)
if bash .repo/blueprint/servidor/hermes_conectar.sh >/tmp/hogariva-actualizar.txt 2>&1; then
  estado="✅ Sistema actualizado solo:"
else
  estado="⚠️ Intenté actualizar el sistema y algo falló (el resto sigue funcionando). Últimas líneas:
$(tail -5 /tmp/hogariva-actualizar.txt)
Cambios:"
fi
cp .repo/blueprint/servidor/actualizar_solo.sh /opt/hogariva/actualizar_solo.sh
TOKEN=$(grep -E '^TELEGRAM_BOT_TOKEN=' .env | cut -d= -f2-)
CHAT=$(grep -E '^TELEGRAM_HOME_CHANNEL=' .env | cut -d= -f2-)
if [ -n "$TOKEN" ] && [ -n "$CHAT" ]; then
  curl -s -m 20 "https://api.telegram.org/bot${TOKEN}/sendMessage" --data-urlencode "chat_id=${CHAT}" \
       --data-urlencode "text=${estado}
${cambios}" >/dev/null || true
fi
