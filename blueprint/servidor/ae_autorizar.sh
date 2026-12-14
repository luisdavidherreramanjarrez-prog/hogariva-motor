#!/bin/bash
# Vuelve a autorizar la cuenta de AliExpress (cuando el permiso se vence). Muestra un link: ábrelo, inicia sesión en
# AliExpress y toca "Autorizar". Este script espera hasta 10 minutos y guarda el permiso nuevo solo.
cd /opt/hogariva
docker compose exec -T -e PYTHONUNBUFFERED=1 -e ESPERAR_CODE=1 -e ESPERAR_MIN=10 trabajador python -u motor/aliexpress.py
