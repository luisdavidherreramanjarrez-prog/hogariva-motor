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
trap 'rm -f "$M/llave" "$M/pg.env" "$M/claves.json" "$M"/*.crudo.json "$M/descifrar.js"' EXIT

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
leer "SELECT COALESCE(jsonb_agg(jsonb_build_object(
  'id', w.id, 'name', w.name, 'active', w.active,
  'nodes', COALESCE(h.nodes, w.nodes), 'connections', COALESCE(h.connections, w.connections),
  'settings', w.settings, 'staticData', w.\"staticData\", 'pinData', w.\"pinData\", 'meta', w.meta)), '[]'::jsonb)
  FROM workflow_entity w
  LEFT JOIN workflow_history h ON h.\"versionId\" = w.\"activeVersionId\"" "$M/flujos.json"
echo "Leyendo claves de Render (solo lectura)..."
leer "SELECT COALESCE(jsonb_agg(jsonb_build_object('id', id, 'name', name, 'type', type, 'data', data)), '[]'::jsonb)
  FROM credentials_entity" "$M/claves.crudo.json"
leer "SELECT COALESCE(jsonb_agg(jsonb_build_object('id', id, 'algorithm', algorithm, 'value', value)), '[]'::jsonb)
  FROM deployment_key WHERE type = 'data_encryption'" "$M/llaves.crudo.json" 2>/dev/null || echo '[]' > "$M/llaves.crudo.json"
rm -f "$M/pg.env"

# Abrir las claves con el mismo método que usa n8n (formato viejo y formato nuevo con llave de datos)
cat > "$M/descifrar.js" <<'JS'
// Abre las claves de n8n igual que n8n: formato viejo (CBC con la llave de la instancia)
// y formato nuevo "idLlave:dato" (llave de datos guardada en deployment_key, envuelta con GCM).
const fs = require('fs'), c = require('crypto');
const dir = process.argv[2];
const LLAVE = fs.readFileSync(dir + '/llave', 'utf8').trim();
const claves = JSON.parse(fs.readFileSync(dir + '/claves.crudo.json', 'utf8'));
let llaves = [];
try { llaves = JSON.parse(fs.readFileSync(dir + '/llaves.crudo.json', 'utf8')) || []; } catch (e) {}
const md5 = b => c.createHash('md5').update(b).digest();
function cbc(dato, llave) {
  const b = Buffer.from(dato, 'base64'), sal = b.subarray(8, 16);
  const pw = Buffer.concat([Buffer.from(llave, 'binary'), sal]);
  const h1 = md5(pw), h2 = md5(Buffer.concat([h1, pw])), iv = md5(Buffer.concat([h2, pw]));
  const d = c.createDecipheriv('aes-256-cbc', Buffer.concat([h1, h2]), iv);
  return Buffer.concat([d.update(b.subarray(16)), d.final()]).toString('utf8');
}
function gcm(dato, llaveHex) {
  const k = Buffer.from(llaveHex, 'hex'), b = Buffer.from(dato, 'base64');
  if (k.length !== 32 || b[0] !== 1) throw new Error('formato GCM');
  const der = Buffer.from(c.hkdfSync('sha256', k, b.subarray(1, 33), 'n8n-encryption-v1', 44));
  const d = c.createDecipheriv('aes-256-gcm', der.subarray(0, 32), der.subarray(32), { authTagLength: 16 });
  d.setAuthTag(b.subarray(33, 49));
  return Buffer.concat([d.update(b.subarray(49)), d.final()]).toString('utf8');
}
const envoltura = c.createHash('sha256').update(LLAVE).digest('hex');
const porId = Object.fromEntries(llaves.map(k => [k.id, k]));
let malas = 0, llaveMala = false;
for (const cr of claves) {
  try {
    let dato = cr.data, texto;
    const i = dato.indexOf(':'), id = i > 0 ? dato.slice(0, i) : '';
    if (id && /^[A-Za-z0-9_-]{1,36}$/.test(id)) {
      const k = porId[id];
      if (!k) throw new Error('llave ' + id + ' no encontrada');
      let dek;
      try { dek = gcm(k.value, envoltura); } catch (e) { llaveMala = true; throw e; }
      texto = (k.algorithm || 'aes-256-cbc') === 'aes-256-gcm' ? gcm(dato.slice(i + 1), dek) : cbc(dato.slice(i + 1), dek);
    } else {
      texto = cbc(dato, LLAVE);
    }
    cr.data = JSON.parse(texto);
  } catch (e) { malas++; cr.data = null; }
}
const buenas = claves.filter(x => x.data !== null);
fs.writeFileSync(dir + '/claves.json', JSON.stringify(buenas));
console.log(JSON.stringify({ total: claves.length, buenas: buenas.length, malas, llaveMala }));
JS
if [ -n "${PRUEBA_LOCAL:-}" ]; then
  RES=$(node "$M/descifrar.js" "$M")
else
  RES=$(docker run --rm --user 0 --entrypoint node -v "$M:/m" n8nio/n8n:latest /m/descifrar.js /m)
fi

python3 - "$M" "$RES" <<'PY'
import json, sys
m, res = sys.argv[1], json.loads(sys.argv[2])
flujos = json.load(open(f"{m}/flujos.json", encoding="utf-8"))
if res["total"] and not res["buenas"]:
    if res["llaveMala"]:
        raise SystemExit("La N8N_ENCRYPTION_KEY no coincide. Paro aquí sin importar nada. Vuelve a correr el comando y cópiala otra vez.")
    raise SystemExit("No pude abrir ninguna clave. Paro aquí sin importar nada. Mándale captura a Claude.")
if res["malas"]:
    print(f"OJO: {res['malas']} de {res['total']} claves no se pudieron abrir; esas habrá que volver a ponerlas a mano.")
act = [w for w in flujos if w.get("active")]
open(f"{m}/activos.txt", "w").write("".join(f"{w['id']}\n" for w in act))
print(f"Flujos: {len(flujos)} (encendidos en Render: {len(act)}) · Claves: {res['buenas']} de {res['total']}")
for w in act:
    print("  •", w["name"])
PY
rm -f "$M/llave" "$M/claves.crudo.json" "$M/llaves.crudo.json" "$M/descifrar.js"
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
