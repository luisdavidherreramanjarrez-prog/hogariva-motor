#!/bin/bash
# Pide (sin mostrarlas) las claves que el motor usaba en GitHub y las guarda en /opt/hogariva/.env.
# Si una ya está, la salta. Enter vacío = dejarla para después.
set -euo pipefail
cd /opt/hogariva
umask 077
for K in CJ_API_KEY GEMINI_KEY SERPER_KEY GROQ_KEY APIFY_TOKEN HG_CLAVE ALIEXPRESS_APP_KEY ALIEXPRESS_APP_SECRET ANTHROPIC_KEY SHOPIFY_CLIENT_ID SHOPIFY_CLIENT_SECRET SERPAPI_KEY SEARCHAPI_KEY IG_BUSCADOR_USER IG_BUSCADOR_CLAVE APP_SECRET IG_TOKEN IG_ID ZERNIO_KEY SCRAPECREATORS_KEY UPLOADPOST_KEY UPLOADPOST_USUARIO USA_CUENTA_A USA_CUENTA_B OPENROUTER_KEY; do
  if grep -q "^$K=." .env; then echo "✔ $K ya está"; continue; fi
  read -rsp "Pega $K (no se ve) y Enter, o solo Enter para saltar: " V; echo
  V=$(printf '%s' "$V" | tr -d '[:space:]')   # quita espacios y saltos de línea pegados por accidente
  [ -n "$V" ] && { sed -i "/^$K=/d" .env; echo "$K=$V" >> .env; echo "  guardada"; }
done
docker compose up -d trabajador ventas >/dev/null && echo "Trabajador y ventas reiniciados con las claves."
