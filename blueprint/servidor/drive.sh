#!/bin/bash
# Conecta Google Drive para guardar las copias CIFRADAS fuera del servidor (Blueprint 16.9).
# Antes, en OTRA ventana de PowerShell de tu PC, deja abierto el túnel:
#   ssh -L 53682:127.0.0.1:53682 root@77.216.219.129
# Así el permiso de Google que das en tu navegador llega al servidor.
set -euo pipefail
cd /opt/hogariva
command -v rclone >/dev/null || (curl -fsSL https://rclone.org/install.sh | bash >/dev/null)
umask 077
if ! rclone listremotes | grep -q '^gdrive:$'; then
  echo
  echo "== Abre en tu navegador el link que aparece abajo (http://127.0.0.1:53682/auth...), entra con tu Gmail y da 'Permitir' =="
  rclone config create gdrive drive scope=drive.file
fi
# Clave de cifrado: sin ella las copias no se pueden abrir. Se guarda en .env y la anotas tú en un lugar seguro.
grep -q '^COPIAS_CLAVE=' .env || echo "COPIAS_CLAVE=$(openssl rand -base64 30 | tr -d '/+=' | cut -c1-32)" >> .env
CLAVE=$(grep '^COPIAS_CLAVE=' .env | cut -d= -f2)
rclone listremotes | grep -q '^cifrado:$' || \
  rclone config create cifrado crypt remote=gdrive:hogariva-copias password="$(rclone obscure "$CLAVE")" >/dev/null
cp .repo/blueprint/servidor/copia.sh ./copia.sh && chmod +x copia.sh
echo "Haciendo la primera copia y subiéndola..."
./copia.sh
tail -1 copias/registro.txt
echo
echo "Prueba de restaurar (baja la copia de Drive y la abre en una base temporal):"
TMP=$(mktemp -d); rclone copy cifrado: "$TMP" --include "hogariva_$(date +%F).dump"
docker compose cp "$TMP/hogariva_$(date +%F).dump" postgres:/tmp/prueba.dump
docker compose exec -T postgres dropdb -U hogariva --if-exists prueba_restaurar
docker compose exec -T postgres createdb -U hogariva prueba_restaurar
docker compose exec -T postgres pg_restore -U hogariva -d prueba_restaurar /tmp/prueba.dump
docker compose exec -T postgres psql -U hogariva -d prueba_restaurar -At \
  -c "SELECT count(*) || ' tablas restauradas desde Drive' FROM information_schema.tables WHERE table_schema = 'bm'"
docker compose exec -T postgres dropdb -U hogariva prueba_restaurar
docker compose exec -T postgres rm -f /tmp/prueba.dump
rm -rf "$TMP"
echo
echo "LISTO. Tu clave de las copias (anótala en papel, NO la mandes por chat): $CLAVE"
