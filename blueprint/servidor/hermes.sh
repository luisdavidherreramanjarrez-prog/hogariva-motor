#!/bin/bash
# Instala Hermes Agent (coordinador del Blueprint) en el servidor.
# La primera vez abre el asistente de Hermes para elegir la IA; la clave del panel la crea sola.
set -euo pipefail
DIR=/opt/hogariva
cd "$DIR"
git -C .repo fetch -q origin main:refs/remotes/origin/main && git -C .repo checkout -q -B main origin/main
cp .repo/blueprint/servidor/docker-compose.yml .repo/blueprint/servidor/Caddyfile .
mkdir -p hermes
cp .repo/blueprint/servidor/hermes/HOGARIVA.md hermes/
chown -R 10000:10000 hermes 2>/dev/null || true  # Hermes corre como el usuario 10000 dentro del contenedor
umask 077
grep -q '^HERMES_CLAVE=' .env || echo "HERMES_CLAVE=$(openssl rand -hex 12)" >> .env
grep -q '^HERMES_SECRETO=' .env || echo "HERMES_SECRETO=$(openssl rand -hex 32)" >> .env
docker compose pull -q hermes
if [ ! -f hermes/config.yaml ]; then
  echo "== Configuración de Hermes: elige el proveedor de IA (recomendado: Nous Portal, gratis) =="
  docker compose run --rm hermes setup
fi
docker compose up -d hermes caddy
sleep 25
docker compose ps hermes
echo
echo "HERMES LISTO."
echo "  Panel: https://hermes.hogariva.shop  (usuario: luis)"
echo "  Tu clave del panel (anótala, no la mandes por chat): $(grep '^HERMES_CLAVE=' .env | cut -d= -f2)"
echo "  Falta en Shopify DNS: registro A  hermes -> 77.216.219.129"
