#!/bin/bash
# Copia los flujos y las claves de n8n de Render (base en Supabase) al n8n nuevo.
# Solo LEE la base de Supabase con SELECT: no toca Render ni su base.
# Los flujos llegan APAGADOS al servidor nuevo (se encienden con encender.sh cuando
# Render esté suspendido, para que nada corra doble).
set -euo pipefail
DIR=${DIR:-/opt/hogariva}
M=$DIR/migracion
cd "$DIR"
mkdir -p "$M"; chmod 700 "$M"
umask 077
# pase lo que pase, al salir se borran las claves que quedaron en archivos
trap 'rm -f "$M/llave" "$M/pg.env" "$M/claves.json" "$M"/*.crudo' EXIT

echo "En Render → hogariva-n8n → Environment, usa el botón de copiar (los dos cuadritos) de cada variable."
echo "Pega con clic derecho y Enter. Las claves no se ven mientras las pegas."
read -rp  "DB_POSTGRESDB_HOST: " H
read -rp  "DB_POSTGRESDB_PORT (si no existe, solo Enter): " P; P=${P:-5432}
read -rp  "DB_POSTGRESDB_DATABASE (si no existe, solo Enter): " D; D=${D:-postgres}
read -rp  "DB_POSTGRESDB_USER: " U
read -rsp "DB_POSTGRESDB_PASSWORD: " PW; echo
read -rsp "N8N_ENCRYPTION_KEY: " K; echo

cat > "$M/pg.env" <<EOF
PGHOST=$H
PGPORT=$P
PGDATABASE=$D
PGUSER=$U
PGPASSWORD=$PW
PGSSLMODE=require
EOF
printf '%s' "$K" > "$M/llave"

leer() {  # $1 = consulta SQL de solo lectura, $2 = archivo
  if [ -n "${PRUEBA_LOCAL:-}" ]; then
    psql -v ON_ERROR_STOP=1 -qAt -c "BEGIN READ ONLY" -c "$1" -c "COMMIT" > "$2"; return
  fi
  docker run --rm --env-file "$M/pg.env" pgvector/pgvector:pg16 \
    psql -v ON_ERROR_STOP=1 -qAt -c "BEGIN READ ONLY" -c "$1" -c "COMMIT" > "$2"
}

echo "Leyendo flujos de Render (solo lectura)..."
leer "SELECT COALESCE(json_agg(json_build_object(
  'id', w.id, 'name', w.name, 'active', w.active,
  'nodes', COALESCE(h.nodes, w.nodes), 'connections', COALESCE(h.connections, w.connections),
  'settings', w.settings, 'staticData', w.\"staticData\", 'pinData', w.\"pinData\", 'meta', w.meta))::jsonb, '[]'::jsonb)
  FROM workflow_entity w
  LEFT JOIN workflow_history h ON h.\"versionId\" = w.\"activeVersionId\"" "$M/flujos.crudo"
echo "Leyendo claves de Render (solo lectura)..."
leer "SELECT COALESCE(json_agg(json_build_object('id', id, 'name', name, 'type', type, 'data', data))::jsonb, '[]'::jsonb)
  FROM credentials_entity" "$M/claves.crudo"
rm -f "$M/pg.env"

python3 - "$M" <<'PY'
import json, subprocess, sys
m = sys.argv[1]
def ultima_linea_json(ruta):
    t = open(ruta, encoding="utf-8").read().strip()
    if not t.startswith("["):
        raise SystemExit(f"No pude leer {ruta}: {t[:200]}")
    return json.loads(t)
flujos = ultima_linea_json(f"{m}/flujos.crudo")
claves = ultima_linea_json(f"{m}/claves.crudo")
malas = 0
for c in claves:
    r = subprocess.run(["openssl", "enc", "-d", "-aes-256-cbc", "-md", "md5", "-a", "-A",
                        "-pass", f"file:{m}/llave"], input=(c["data"] or "").encode(), capture_output=True)
    try:
        c["data"] = json.loads(r.stdout.decode("utf-8"))
    except Exception:
        malas += 1
        c["data"] = None
if malas:
    print(f"OJO: {malas} de {len(claves)} claves no se pudieron abrir (¿N8N_ENCRYPTION_KEY bien pegada?).")
    if malas == len(claves):
        raise SystemExit("Paro aquí sin importar nada. Vuelve a correr el comando.")
claves = [c for c in claves if c["data"] is not None]
json.dump(flujos, open(f"{m}/flujos.json", "w"), ensure_ascii=False)
json.dump(claves, open(f"{m}/claves.json", "w"), ensure_ascii=False)
act = [w for w in flujos if w.get("active")]
open(f"{m}/activos.txt", "w").write("".join(f"{w['id']}\n" for w in act))
print(f"Flujos: {len(flujos)} (encendidos en Render: {len(act)}) · Claves: {len(claves)}")
for w in act:
    print("  •", w["name"])
PY
rm -f "$M/llave" "$M/flujos.crudo" "$M/claves.crudo"
[ -z "${PRUEBA_LOCAL:-}" ] || exit 0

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
