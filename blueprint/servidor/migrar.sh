#!/bin/bash
# Copia los flujos y las claves de n8n de Render (base en Supabase) al n8n nuevo.
# NO toca Render: solo lee. Los flujos llegan APAGADOS al servidor nuevo
# (se encienden con encender.sh cuando Render esté suspendido, para que nada corra doble).
set -euo pipefail
DIR=/opt/hogariva
M=$DIR/migracion
cd "$DIR"
mkdir -p "$M"; chown 1000:1000 "$M"; chmod 700 "$M"
umask 077

echo "Abre Render → hogariva-n8n → Environment y copia cada valor (clic en el ojo para verlo)."
echo "Pega con clic derecho y Enter. Las claves no se ven mientras las pegas."
read -rp  "DB_POSTGRESDB_HOST: " H
read -rp  "DB_POSTGRESDB_PORT (si no existe, solo Enter): " P; P=${P:-5432}
read -rp  "DB_POSTGRESDB_DATABASE (si no existe, solo Enter): " D; D=${D:-postgres}
read -rp  "DB_POSTGRESDB_USER: " U
read -rsp "DB_POSTGRESDB_PASSWORD: " PW; echo
read -rp  "DB_POSTGRESDB_SCHEMA (si no existe, solo Enter): " S; S=${S:-public}
read -rsp "N8N_ENCRYPTION_KEY: " K; echo

echo "Averiguando qué versión de n8n usa Render (para no tocar su base)..."
VER=$(curl -fsS -m 150 https://panel.hogariva.shop/rest/settings | grep -o '"versionCli":"[^"]*"' | cut -d'"' -f4 || true)
if [ -z "$VER" ]; then
  echo "No pude leer la versión de Render. Paro aquí sin tocar nada. Mándale captura a Claude."
  exit 1
fi
echo "Render usa n8n $VER"

cat > "$M/viejo.env" <<EOF
DB_TYPE=postgresdb
DB_POSTGRESDB_HOST=$H
DB_POSTGRESDB_PORT=$P
DB_POSTGRESDB_DATABASE=$D
DB_POSTGRESDB_USER=$U
DB_POSTGRESDB_PASSWORD=$PW
DB_POSTGRESDB_SCHEMA=$S
N8N_ENCRYPTION_KEY=$K
N8N_DIAGNOSTICS_ENABLED=false
EOF

exportar() {
  docker run --rm --network host --env-file "$M/viejo.env" $1 -v "$M:/m" "n8nio/n8n:$VER" \
    export:workflow --all --output=/m/flujos.json &&
  docker run --rm --network host --env-file "$M/viejo.env" $1 -v "$M:/m" "n8nio/n8n:$VER" \
    export:credentials --all --decrypted --output=/m/claves.json
}
echo "Leyendo flujos y claves de Render..."
if ! exportar "-e DB_POSTGRESDB_SSL_ENABLED=false"; then
  echo "Reintentando con conexión cifrada..."
  exportar "-e DB_POSTGRESDB_SSL_ENABLED=true -e DB_POSTGRESDB_SSL_REJECT_UNAUTHORIZED=false"
fi
rm -f "$M/viejo.env"

python3 - "$M" <<'PY'
import json, sys
m = sys.argv[1]
f = json.load(open(f"{m}/flujos.json")); c = json.load(open(f"{m}/claves.json"))
f = f if isinstance(f, list) else [f]; c = c if isinstance(c, list) else [c]
act = [w for w in f if w.get("active")]
open(f"{m}/activos.txt", "w").write("".join(f"{w['id']}\n" for w in act))
print(f"Flujos: {len(f)} (encendidos en Render: {len(act)}) · Claves: {len(c)}")
for w in act: print("  •", w["name"])
PY

echo "Pasándolos al n8n nuevo (llegan apagados)..."
docker compose cp "$M/claves.json" n8n:/tmp/claves.json
docker compose cp "$M/flujos.json" n8n:/tmp/flujos.json
docker compose exec -T -u root n8n chown node /tmp/claves.json /tmp/flujos.json
docker compose exec -T n8n n8n import:credentials --input=/tmp/claves.json
docker compose exec -T n8n n8n import:workflow --input=/tmp/flujos.json
docker compose exec -T -u root n8n rm -f /tmp/claves.json /tmp/flujos.json
shred -u "$M/claves.json" 2>/dev/null || rm -f "$M/claves.json"
docker compose restart n8n

echo
echo "MIGRACIÓN LISTA. Flujos y claves copiados al n8n nuevo, todos apagados."
echo "Render sigue funcionando igual. Mándale captura a Claude."
