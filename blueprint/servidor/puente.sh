#!/bin/bash
# Puente de mudanza: este servidor atiende panel.hogariva.shop y se lo pasa a Render.
# Así, mientras el cambio de DNS llega a todo internet (Shopify: hasta 6 h), nada falla:
# llegue la visita a Render o aquí, la atiende el n8n de Render.
# Al terminar la mudanza, encender.sh quita el puente (vuelve el Caddyfile normal).
set -euo pipefail
cd /opt/hogariva
cp Caddyfile Caddyfile.normal
cat > Caddyfile <<'EOF'
{
	email {$CORREO}
}

{$DOMINIO} {
	encode gzip
	reverse_proxy n8n:5678
	header {
		Strict-Transport-Security "max-age=31536000"
		X-Content-Type-Options nosniff
		-Server
	}
}

panel.hogariva.shop {
	reverse_proxy https://hogariva-n8n.onrender.com {
		header_up Host hogariva-n8n.onrender.com
	}
}
EOF
docker compose restart caddy
echo "Esperando el certificado de panel.hogariva.shop (máximo 15 minutos)..."
for i in $(seq 1 30); do
  sleep 30
  c=$(curl -s -o /dev/null -w '%{http_code}' -m 60 --resolve panel.hogariva.shop:443:127.0.0.1 https://panel.hogariva.shop/healthz || true)
  if [ "$c" = "200" ]; then
    echo "PUENTE LISTO: panel.hogariva.shop funciona desde este servidor (pasando a Render)."
    exit 0
  fi
  [ $((i % 4)) -eq 0 ] && docker compose restart caddy >/dev/null 2>&1
  echo "  todavía no ($i/30)..."
done
echo "No quedó en 15 minutos. ¿Ya cambiaste 'panel' en el DNS de Shopify? Mándale captura a Claude."
exit 1
