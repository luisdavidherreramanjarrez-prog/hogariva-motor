#!/bin/bash
# Hogariva · instalación completa del servidor (Ubuntu 24.04, Contabo).
# Uso, conectado como root:
#   curl -fsSL https://raw.githubusercontent.com/luisdavidherreramanjarrez-prog/hogariva-motor/main/blueprint/servidor/instalar.sh -o instalar.sh && bash instalar.sh
# Se puede correr otra vez sin dañar nada: solo actualiza.
set -euo pipefail

REPO=https://github.com/luisdavidherreramanjarrez-prog/hogariva-motor.git
DIR=/opt/hogariva
verde(){ printf '\n\033[1;32m== %s\033[0m\n' "$1"; }

[ "$(id -u)" = 0 ] || { echo "Corre esto como root."; exit 1; }

verde "1/7 Actualizando Ubuntu"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get -o Dpkg::Options::=--force-confold upgrade -yq
apt-get install -yq ca-certificates curl git ufw fail2ban unattended-upgrades openssl
dpkg-reconfigure -f noninteractive unattended-upgrades
timedatectl set-timezone America/Bogota || true

verde "2/7 Firewall: solo SSH, HTTP y HTTPS"
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable
systemctl enable --now fail2ban

verde "3/7 Instalando Docker"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker

verde "4/7 Bajando los archivos del sistema"
if [ -d "$DIR/.repo" ]; then
  git -C "$DIR/.repo" pull -q
else
  mkdir -p "$DIR"
  git clone -q --depth 1 --branch "${RAMA:-main}" "$REPO" "$DIR/.repo"
fi
cp "$DIR/.repo/blueprint/servidor/docker-compose.yml" "$DIR/"
cp "$DIR/.repo/blueprint/servidor/Caddyfile" "$DIR/"
cp "$DIR/.repo/blueprint/servidor/copia.sh" "$DIR/"
mkdir -p "$DIR/db/sql"
cp "$DIR/.repo/blueprint/servidor/db/000_iniciar.sh" "$DIR/db/"
cp "$DIR/.repo/blueprint/db/0"*.sql "$DIR/db/sql/"
chmod +x "$DIR/copia.sh" "$DIR/db/000_iniciar.sh"

verde "5/7 Claves (se guardan solo en este servidor)"
if [ ! -f "$DIR/.env" ]; then
  # Sin preguntas si vienen DOMINIO y CORREO (instalación automática con cloud-init)
  DOMINIO=${DOMINIO:-}; CORREO=${CORREO:-}; N8N_KEY=${N8N_KEY:-}
  [ -n "$DOMINIO" ] || read -rp "Dominio del panel (ej: panel.hogariva.shop): " DOMINIO
  if [ -z "$CORREO" ]; then
    read -rp "Tu correo (para el certificado HTTPS): " CORREO
    echo "Clave de cifrado de n8n (la de Render para traer flujos; vacía = nueva)."
    read -rsp "N8N_ENCRYPTION_KEY: " N8N_KEY; echo
  fi
  [ -n "$N8N_KEY" ] || N8N_KEY=$(openssl rand -hex 24)
  umask 077
  cat > "$DIR/.env" <<EOF
DOMINIO=$DOMINIO
CORREO=$CORREO
PG_CLAVE=$(openssl rand -hex 24)
N8N_ENCRYPTION_KEY=$N8N_KEY
N8N_VERSION=latest
EOF
  echo "Claves guardadas en $DIR/.env (solo root puede leerlo)."
else
  echo "Ya existe $DIR/.env: se conservan las claves."
fi

verde "6/7 Encendiendo Postgres + Redis + n8n + HTTPS"
cd "$DIR"
docker compose pull -q
docker compose up -d

verde "7/7 Copia diaria y actualización semanal"
cat > /etc/cron.d/hogariva <<EOF
15 3 * * * root $DIR/copia.sh >> $DIR/copias.log 2>&1
30 4 * * 0 root cd $DIR && docker compose pull -q && docker compose up -d >> $DIR/actualiza.log 2>&1
EOF

sleep 20
docker compose ps
IP=$(curl -fsS -4 https://ifconfig.me || hostname -I | awk '{print $1}')
DOM=$(grep ^DOMINIO "$DIR/.env" | cut -d= -f2)
echo
echo "LISTO."
echo "  1) En tu DNS crea un registro A:  $DOM  ->  $IP"
echo "  2) En unos minutos abre https://$DOM y crea tu usuario de n8n."
