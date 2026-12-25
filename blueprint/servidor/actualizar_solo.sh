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
if [ "$(cat /opt/hogariva/.ensayo_rechazado 2>/dev/null)" = "$nuevo" ]; then
  # ya se probó y falló: esperar otro cambio. Si solo falló al construir (internet, disco), se intenta otra vez cada hora, hasta 3 veces
  grep -q "no se pudo construir" /tmp/hogariva-ensayo.txt 2>/dev/null || exit 0
  [ -n "$(find /opt/hogariva/.ensayo_rechazado -mmin +60)" ] || exit 0
  veces=$(cat "/tmp/hg-reintentos-$nuevo" 2>/dev/null || echo 0); [ "$veces" -ge 3 ] && exit 0
  echo $((veces + 1)) > "/tmp/hg-reintentos-$nuevo"
fi
echo "[$(date -u +%F' '%H:%M)] probando ${nuevo:0:7} en la copia de ensayo"
cambios=$(git -C .repo log --format='• %s' "$antes..$nuevo" | head -8)
TOKEN=$(grep -E '^TELEGRAM_BOT_TOKEN=' .env | cut -d= -f2-)
CHAT=$(grep -E '^TELEGRAM_HOME_CHANNEL=' .env | cut -d= -f2-)
avisar() { [ -n "$TOKEN" ] && [ -n "$CHAT" ] && curl -s -m 20 "https://api.telegram.org/bot${TOKEN}/sendMessage" \
  --data-urlencode "chat_id=${CHAT}" --data-urlencode "text=$1" >/dev/null || true; }

# 1) COPIA DE ENSAYO: el cambio se construye y se prueba aparte; si algo falla, el sistema real no se toca
rm -rf /opt/hogariva/.ensayo; git -C .repo worktree prune
git -C .repo worktree add -f --detach /opt/hogariva/.ensayo "$nuevo" >/dev/null 2>&1
if ! bash /opt/hogariva/.ensayo/blueprint/servidor/ensayo.sh /opt/hogariva/.ensayo >/dev/null 2>&1; then
  echo "$nuevo" > /opt/hogariva/.ensayo_rechazado
  # que quede en la base de errores: Hermes y el conector de lectura de Claude lo pueden ver completo
  docker compose exec -T postgres psql -q -U hogariva -d hogariva -c \
    "INSERT INTO bm.errores (servicio, proceso, clase, mensaje, evidencia) VALUES ('actualizacion', 'copia de ensayo', 'configuracion',
     'El cambio ${nuevo:0:7} no pasó la copia de ensayo; no se instaló', to_jsonb(\$t\$$(tail -40 /tmp/hogariva-ensayo.txt | tr -d '$')\$t\$::text))" >/dev/null 2>&1
  avisar "⛔ NO instalé el cambio nuevo: falló en la copia de ensayo, así que tu sistema sigue igual y funcionando.
$(grep -E 'FALLÓ|──' /tmp/hogariva-ensayo.txt | tail -3)
Cambios que se probaron:
${cambios}
(Claude puede ver el detalle con el conector de lectura.)"
  echo "  ensayo falló: $(grep FALLÓ /tmp/hogariva-ensayo.txt)"
  exit 0
fi
export HG_COMMIT="$nuevo"   # se instala exactamente lo que pasó el ensayo
echo "[$(date -u +%F' '%H:%M)] actualizando ${antes:0:7} -> ${nuevo:0:7}"
if bash /opt/hogariva/.ensayo/blueprint/servidor/hermes_conectar.sh >/tmp/hogariva-actualizar.txt 2>&1; then  # la versión nueva, ya probada
  estado="✅ Sistema actualizado solo (pasó la copia de ensayo):"
else
  estado="⚠️ Intenté actualizar el sistema y algo falló (el resto sigue funcionando). Últimas líneas:
$(tail -5 /tmp/hogariva-actualizar.txt)
Cambios:"
fi
cp .repo/blueprint/servidor/actualizar_solo.sh /opt/hogariva/actualizar_solo.sh
if [ -n "$TOKEN" ] && [ -n "$CHAT" ]; then
  curl -s -m 20 "https://api.telegram.org/bot${TOKEN}/sendMessage" --data-urlencode "chat_id=${CHAT}" \
       --data-urlencode "text=${estado}
${cambios}" >/dev/null || true
fi
