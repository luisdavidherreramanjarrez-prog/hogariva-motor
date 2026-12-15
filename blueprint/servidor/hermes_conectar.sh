#!/bin/bash
# Conecta Hermes al sistema: identidad (SOUL.md), herramientas del servidor (MCP) y, si hay bot de Telegram,
# el resumen diario y las alertas. Se puede correr varias veces.
set -euo pipefail
cd /opt/hogariva
git -C .repo fetch -q origin main:refs/remotes/origin/main && git -C .repo checkout -q -B main "${HG_COMMIT:-origin/main}"
cp .repo/blueprint/servidor/docker-compose.yml .repo/blueprint/servidor/Caddyfile .
mkdir -p medios && chown -R 1000:1000 medios   # el trabajador (usuario 1000) guarda ahí los reels
cp .repo/blueprint/servidor/hermes/SOUL.md .repo/blueprint/servidor/hermes/HOGARIVA.md hermes/
umask 077
grep -q '^HERRAMIENTAS_CLAVE=' .env || echo "HERRAMIENTAS_CLAVE=$(openssl rand -hex 24)" >> .env
# Copia diaria: mantener al día el script (el cron corre /opt/hogariva/copia.sh) y su clave de cifrado
grep -q '^COPIAS_CLAVE=' .env || echo "COPIAS_CLAVE=$(openssl rand -base64 30 | tr -d '/+=' | cut -c1-32)" >> .env
cp .repo/blueprint/servidor/copia.sh ./copia.sh && chmod +x copia.sh
CLAVE=$(grep '^HERRAMIENTAS_CLAVE=' .env | cut -d= -f2)

# Telegram (opcional): token del bot de @BotFather y tu número de usuario de @userinfobot
if ! grep -q '^TELEGRAM_BOT_TOKEN=.' .env; then
  read -rsp "Token del bot de Telegram (Enter para dejarlo para después): " T; echo
  if [ -n "$T" ]; then
    read -rp "Tu ID de Telegram (números, de @userinfobot): " U
    sed -i '/^TELEGRAM_/d' .env
    printf 'TELEGRAM_BOT_TOKEN=%s\nTELEGRAM_ALLOWED_USERS=%s\nTELEGRAM_HOME_CHANNEL=%s\n' "$T" "$U" "$U" >> .env
  fi
fi

# Herramientas en la configuración de Hermes (solo esas 5, sin borrar lo que ya tenga)
python3 - "$CLAVE" <<'PY'
import re, sys
p = "hermes/config.yaml"; s = open(p).read(); clave = sys.argv[1]
bloque = ("  hogariva:\n    url: \"http://herramientas:8300/mcp\"\n    headers:\n      Authorization: \"Bearer " + clave + "\"\n"
          "    tools:\n      include: [estado_general, errores_recientes, tarea, encolar_tarea, revisar_webs, lo_que_aprendi, cadena_videos, reintentar_videos, reintentar_publicacion, productos_semana, elegir_productos_semana, proponer_productos_semana, chequeo_semana, revalidar_sin_proveedor, registrar_pedido_ae, candidatos_pendientes, busqueda_nueva, paquete_venta, decidir_producto, gasto_ia, finanzas_productos, ensenar_busqueda, especialistas]\n")
s = re.sub(r"(?m)^  hogariva:\n(    .*\n|      .*\n)*", "", s)  # quitar versión anterior
if re.search(r"(?m)^mcp_servers:[ \t]*\{\}[ \t]*$", s):
    s = re.sub(r"(?m)^mcp_servers:[ \t]*\{\}[ \t]*$", "mcp_servers:\n" + bloque.rstrip("\n"), s)
elif re.search(r"(?m)^mcp_servers:[ \t]*$", s):
    s = re.sub(r"(?m)^mcp_servers:[ \t]*$", "mcp_servers:\n" + bloque.rstrip("\n"), s, count=1)
else:
    s = s.rstrip("\n") + "\nmcp_servers:\n" + bloque
open(p, "w").write(s)
PY
chown -R 10000:10000 hermes 2>/dev/null || true  # Hermes corre como el usuario 10000 dentro del contenedor
# Cambios de la base de datos (idempotentes: se pueden correr muchas veces)
for f in .repo/blueprint/db/00[3-9]_*.sql; do
  [ -f "$f" ] && docker compose exec -T postgres psql -q -U hogariva -d hogariva -v ON_ERROR_STOP=1 < "$f" >/dev/null 2>&1 \
    || echo "AVISO: no se pudo aplicar $(basename "$f")"
done
mkdir -p modelos && chown -R 1000:1000 modelos   # el modelo CLIP se descarga aquí una sola vez
# Conector de solo lectura para Claude: la clave se crea una vez y la dirección se le manda a Luis por Telegram
NUEVA_LECTURA=""; NUEVA_REVISAR=""
if [ ! -f .revisar_rotada_1 ]; then  # 11-dic: la dirección vieja salió en una captura; se cambia una vez
  sed -i '/^REVISAR_CLAVE=/d' .env; touch .revisar_rotada_1
fi
if ! grep -q '^REVISAR_CLAVE=.' .env; then  # página Revisar (manual/automático) y botones de decidir
  sed -i '/^REVISAR_CLAVE=/d' .env; echo "REVISAR_CLAVE=$(openssl rand -hex 24)" >> .env; NUEVA_REVISAR=1
fi
if ! grep -q '^LECTURA_CLAVE=.' .env; then
  sed -i '/^LECTURA_CLAVE=/d' .env; echo "LECTURA_CLAVE=$(openssl rand -hex 24)" >> .env; NUEVA_LECTURA=1
fi
grep -q '^VERIFY_TOKEN=.' .env || echo "VERIFY_TOKEN=$(openssl rand -hex 16)" >> .env   # para el webhook de Meta
# Vocero CRM (14-dic): secretos propios, generados una sola vez
grep -q '^VOCERO_PG_CLAVE=.' .env || echo "VOCERO_PG_CLAVE=$(openssl rand -hex 24)" >> .env
grep -q '^VOCERO_AUTH=.' .env || echo "VOCERO_AUTH=$(openssl rand -base64 32)" >> .env
grep -q '^VOCERO_CIFRADO=.' .env || echo "VOCERO_CIFRADO=$(openssl rand -base64 32)" >> .env
grep -q '^VOCERO_VERIFY=.' .env || echo "VOCERO_VERIFY=$(openssl rand -hex 32)" >> .env
grep -q '^VOCERO_BOT_KEY=.' .env || echo "VOCERO_BOT_KEY=$(openssl rand -hex 32)" >> .env
grep -q '^ZERNIO_WEBHOOK_SECRET=.' .env || echo "ZERNIO_WEBHOOK_SECRET=$(openssl rand -hex 32)" >> .env
docker compose up -d --build trabajador herramientas memoria lectura ventas >/dev/null 2>&1
docker compose up -d vocero_pg vocero >/dev/null 2>&1   # Vocero CRM (imagen publicada, no se construye)
docker compose exec -T caddy caddy reload --config /etc/caddy/Caddyfile >/dev/null 2>&1 || docker compose restart caddy >/dev/null 2>&1
docker compose stop hermes >/dev/null 2>&1; rm -f hermes/gateway.sock hermes/state/*.sock hermes/gateway.pid
docker compose up -d --force-recreate hermes >/dev/null 2>&1
sleep 30

if grep -q '^TELEGRAM_BOT_TOKEN=.' .env; then
  H="docker compose exec -T --user 10000 hermes hermes"
  # Se crea UNA sola vez (marca en disco): "cron list" no siempre deja buscar el nombre y cada actualización
  # duplicaba las tareas (llegó a haber 6 resúmenes y 8 alertas, cada una gastando IA paga).
  # "alerta-errores" ya no se crea: la vigilancia del servidor revisa todo cada 5 minutos gratis y avisa sola.
  $H cron list </dev/null 2>&1 | grep -qi "resumen" && touch .hermes_resumen_creado  # ya existe: no crear otro
  if [ ! -f .hermes_resumen_creado ]; then
    $H cron create "0 12 * * *" "Usa estado_general (24 horas), errores_recientes, revisar_webs, cadena_videos, lo_que_aprendi y candidatos_pendientes (di cuántos productos esperan su decisión y los 3 mejores). Escribe el resumen diario para Luis con el formato de tu SOUL." --deliver telegram --name "resumen-diario" </dev/null && touch .hermes_resumen_creado || true
  fi
fi
# Cerebro de Hermes: Claude Haiku si hay llave de Anthropic (aprobado por Luis 10-dic). El modelo anterior queda de
# respaldo (fallback_providers) por si se acaban los créditos: Hermes nunca se queda mudo.
if grep -q '^ANTHROPIC_KEY=.' .env; then
  H="docker compose exec -T --user 10000 hermes hermes"
  ANTES_P=$($H config get model.provider </dev/null 2>/dev/null | tail -1 | tr -d '"\r ')
  ANTES_M=$($H config get model.default </dev/null 2>/dev/null | tail -1 | tr -d '"\r ')
  if [ "$ANTES_P" != "anthropic" ]; then
    $H config set model.provider anthropic </dev/null >/dev/null 2>&1 && \
    $H config set model.default claude-haiku-5-5 </dev/null >/dev/null 2>&1
    if [ -n "$ANTES_P" ] && [ -n "$ANTES_M" ] && ! grep -q '^fallback_providers:' hermes/config.yaml; then
      printf '\nfallback_providers:\n  - provider: %s\n    model: %s\n' "$ANTES_P" "$ANTES_M" >> hermes/config.yaml
      chown 10000:10000 hermes/config.yaml
    fi
    docker compose restart hermes >/dev/null 2>&1; sleep 20
    echo "Hermes ahora piensa con Claude Haiku (respaldo: ${ANTES_P:-ninguno} ${ANTES_M})."
  fi
fi
echo
docker compose ps trabajador herramientas memoria lectura hermes --format '{{.Service}}: {{.Status}}'
echo "HERMES CONECTADO. Prueba en el panel de Hermes o en Telegram: '¿cómo está el sistema?'"
# Desde ahora el sistema se actualiza solo cada 10 minutos después de cada merge (y avisa por Telegram)
install -m 755 .repo/blueprint/servidor/actualizar_solo.sh /opt/hogariva/actualizar_solo.sh
printf '*/10 * * * * root /opt/hogariva/actualizar_solo.sh >> /opt/hogariva/actualizar.log 2>&1\n' > /etc/cron.d/hogariva-actualizar
chmod 644 /etc/cron.d/hogariva-actualizar
command -v cron >/dev/null || command -v crond >/dev/null || echo "AVISO: este servidor no tiene cron; la actualización automática no va a correr"
install -m 755 .repo/blueprint/servidor/vigilar_contenedores.sh /opt/hogariva/vigilar_contenedores.sh
printf '*/5 * * * * root /opt/hogariva/vigilar_contenedores.sh >> /opt/hogariva/vigilancia.log 2>&1\n' > /etc/cron.d/hogariva-vigilar
chmod 644 /etc/cron.d/hogariva-vigilar
if [ -n "${NUEVA_LECTURA:-}" ]; then
  LK=$(grep -E '^LECTURA_CLAVE=' .env | cut -d= -f2-); DOM=$(grep -E '^DOMINIO=' .env | cut -d= -f2-)
  TOKEN=$(grep -E '^TELEGRAM_BOT_TOKEN=' .env | cut -d= -f2-); CHAT=$(grep -E '^TELEGRAM_HOME_CHANNEL=' .env | cut -d= -f2-)
  [ -n "$TOKEN" ] && [ -n "$CHAT" ] && curl -s -m 20 "https://api.telegram.org/bot${TOKEN}/sendMessage" --data-urlencode "chat_id=${CHAT}" \
    --data-urlencode "text=🔌 Conector de solo lectura para Claude listo. Agrégalo en claude.ai → Configuración → Conectores → Agregar conector personalizado, nombre: Hogariva, URL:
https://${DOM}/lectura/${LK}/mcp
No compartas esta dirección con nadie más." >/dev/null
fi
if [ -n "${NUEVA_REVISAR:-}" ] || [ ! -f .revisar_link_enviado_v2 ]; then  # se manda una vez (y otra si cambia la clave)
  RK=$(grep -E '^REVISAR_CLAVE=' .env | cut -d= -f2-); DOM=$(grep -E '^DOMINIO=' .env | cut -d= -f2-)
  TOKEN=$(grep -E '^TELEGRAM_BOT_TOKEN=' .env | cut -d= -f2-); CHAT=$(grep -E '^TELEGRAM_HOME_CHANNEL=' .env | cut -d= -f2-)
  [ -n "$TOKEN" ] && [ -n "$CHAT" ] && curl -s -m 20 "https://api.telegram.org/bot${TOKEN}/sendMessage" --data-urlencode "chat_id=${CHAT}" \
    --data-urlencode "text=🗂 Tu página Revisar con MANUAL y AUTOMÁTICO separados (guárdala en favoritos del celular):
https://${DOM}/revisar/${RK}/
Ahí y en los botones de las tarjetas puedes aprobar o rechazar. No compartas esta dirección." >/dev/null && touch .revisar_link_enviado_v2 || true
fi
echo "ACTUALIZACIÓN AUTOMÁTICA ACTIVADA: después de cada merge el servidor se actualiza solo en 10 minutos."
# Primera copia cifrada por Telegram apenas se instala (una sola vez), para comprobar que llega
if [ ! -f .copia_telegram_probada ] && grep -q '^TELEGRAM_BOT_TOKEN=.' .env; then
  if ./copia.sh >> copias.log 2>&1 && tail -1 copias/registro.txt | grep -q 'Telegram OK'; then
    touch .copia_telegram_probada
    TOKEN=$(grep -E '^TELEGRAM_BOT_TOKEN=' .env | cut -d= -f2-); CHAT=$(grep -E '^TELEGRAM_HOME_CHANNEL=' .env | cut -d= -f2-)
    curl -s -m 20 "https://api.telegram.org/bot${TOKEN}/sendMessage" --form-string "chat_id=${CHAT}" \
      --form-string "text=✅ Copia de seguridad fuera del servidor activada. Desde hoy, cada noche (3:15 a.m.) te llega aquí cifrada.
Para ver tu clave de copias, en PowerShell dentro del servidor escribe:
grep COPIAS_CLAVE /opt/hogariva/.env
Anótala en papel. Sin ella las copias no se pueden abrir y nadie puede recuperarlas." >/dev/null || true
  fi
fi
