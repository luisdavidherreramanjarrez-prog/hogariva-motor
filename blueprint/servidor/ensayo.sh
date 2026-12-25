#!/usr/bin/env bash
# COPIA DE ENSAYO: prueba un cambio nuevo ANTES de que llegue al sistema real.
# Uso: ensayo.sh <carpeta con el código nuevo>   → sale con 0 si todo pasó; con otro número y el motivo si no.
# No toca nada del sistema real: construye imágenes aparte (etiqueta :ensayo), corre las pruebas dentro de ellas
# y aplica los cambios de la base de datos en una base de PostgreSQL desechable.
set -uo pipefail
SRC=${1:?falta la carpeta del código nuevo}
LOG=/tmp/hogariva-ensayo.txt; : > "$LOG"
paso() { echo "── $1" | tee -a "$LOG"; }
falla() { echo "FALLÓ: $1" | tee -a "$LOG"; docker rm -f hg-ensayo-pg >/dev/null 2>&1; exit 1; }

# 24-dic: un tropiezo de internet o el disco lleno de imágenes viejas dejaba sin instalar un cambio bueno, y no se volvía a intentar
libre() { df -BG --output=avail /var/lib/docker 2>/dev/null | tail -1 | tr -dc 0-9; }
limpiar() { docker image prune -f >>"$LOG" 2>&1; docker builder prune -f --filter until=6h >>"$LOG" 2>&1; }   # solo restos de construcciones: no toca nada en uso ni datos
construir() {
  for n in 1 2 3; do
    docker build -q -t "hogariva-$1:ensayo" -f "$SRC/$1/Dockerfile" "$SRC" >>"$LOG" 2>&1 && return 0
    limpiar; sleep $((n * 30))
  done
  return 1
}
espacio=$(libre); [ "${espacio:-99}" -lt 10 ] && limpiar

paso "1/5 construir trabajador, herramientas y memoria"
for s in trabajador herramientas memoria ventas; do
  [ -f "$SRC/$s/Dockerfile" ] || continue
  construir "$s" || falla "no se pudo construir $s: $(grep -viE '^(sha256|$)' "$LOG" | tail -1 | cut -c1-160) · libre en disco: $(libre) GB"
done

paso "2/5 librerías instaladas de verdad (no simuladas)"
docker run --rm --entrypoint python hogariva-trabajador:ensayo -c \
  "import cv2, numpy, faster_whisper, yt_dlp, psycopg, PIL, requests, fastapi, uvicorn, ddgs; print('ok')" >>"$LOG" 2>&1 \
  || falla "falta una librería en el trabajador"
docker run --rm -e PG_CLAVE=x --entrypoint python hogariva-herramientas:ensayo \
  -c "import herramientas.servidor, herramientas.lectura, trabajador.tendencias; print('ok')" >>"$LOG" 2>&1 || falla "las herramientas de Hermes no cargan"
if docker image inspect hogariva-memoria:ensayo >/dev/null 2>&1; then
  docker run --rm --entrypoint python hogariva-memoria:ensayo -c "import memoria.servidor; print('ok')" >>"$LOG" 2>&1 \
    || falla "la memoria visual no carga"
fi

if docker image inspect hogariva-ventas:ensayo >/dev/null 2>&1; then
  docker run --rm -e VENTAS_ARRANCAR=0 --entrypoint python hogariva-ventas:ensayo -c "import ventas.app, ventas.asistente; print('ok')" \
    >>"$LOG" 2>&1 || falla "el servicio de mensajes (ventas) no carga"
fi

paso "3/5 todos los programas compilan"
docker run --rm --entrypoint python hogariva-trabajador:ensayo -m compileall -q motor trabajador contenido >>"$LOG" 2>&1 \
  || falla "hay un archivo con error de sintaxis"

paso "4/5 pruebas automáticas dentro de la imagen real"
docker run --rm -e HG_CLAVE=ensayo --entrypoint python hogariva-trabajador:ensayo -m pytest -q -p no:cacheprovider \
  trabajador/pruebas motor/pruebas herramientas/pruebas/test_revisar.py contenido/pruebas/test_edicion.py contenido/pruebas/test_copy_tienda.py contenido/pruebas/test_publicar.py >>"$LOG" 2>&1 || falla "fallaron pruebas automáticas"

paso "5/5 cambios de la base de datos en una base desechable"
docker rm -f hg-ensayo-pg >/dev/null 2>&1
docker run -d --name hg-ensayo-pg -e POSTGRES_PASSWORD=ensayo pgvector/pgvector:pg16 >/dev/null || falla "no arrancó la base de ensayo"
# 17-dic: la imagen de PostgreSQL arranca un servidor TEMPORAL para inicializarse y luego se reinicia. pg_isready decía
# "listo" durante ese servidor temporal y el primer archivo (001_esquema.sql) fallaba al reiniciarse: falso error.
# Ahora se espera el arranque DEFINITIVO (el aviso de "init process complete" y luego que responda a una consulta).
lista=0
for i in $(seq 1 60); do
  if docker logs hg-ensayo-pg 2>&1 | grep -q "PostgreSQL init process complete" \
     && docker exec hg-ensayo-pg psql -q -U postgres -c "select 1" >/dev/null 2>&1; then lista=1; break; fi
  sleep 2
done
[ "$lista" = 1 ] || falla "la base de ensayo no terminó de arrancar"
sleep 2
for f in "$SRC"/blueprint/db/0*.sql; do
  docker exec -i hg-ensayo-pg psql -q -U postgres -v ON_ERROR_STOP=1 < "$f" >>"$LOG" 2>&1 || falla "error en $(basename "$f")"
done
for f in "$SRC"/blueprint/db/003_*.sql; do  # deben poder correr dos veces (se aplican en cada actualización)
  [ -f "$f" ] && { docker exec -i hg-ensayo-pg psql -q -U postgres -v ON_ERROR_STOP=1 < "$f" >>"$LOG" 2>&1 || falla "$(basename "$f") no se puede repetir"; }
done
docker rm -f hg-ensayo-pg >/dev/null 2>&1
echo "TODO PASÓ" | tee -a "$LOG"
