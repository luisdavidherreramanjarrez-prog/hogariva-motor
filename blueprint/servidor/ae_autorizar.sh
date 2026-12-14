#!/bin/bash
# Vuelve a autorizar la cuenta de AliExpress (cuando el permiso se vence). El link largo llega por Telegram (en la
# ventana negra se corta en varias líneas y se copia mal): tócalo, inicia sesión en AliExpress y toca "Autorizar".
# Este script espera hasta 10 minutos y guarda el permiso nuevo solo.
cd /opt/hogariva
docker compose exec -T -e PYTHONUNBUFFERED=1 -e MEDIOS_DIR=/tmp trabajador python -u -c \
  "import sys; sys.path.insert(0, 'motor'); import aliexpress as a; a.avisar_autorizar(); print('Link enviado a Telegram. Esperando que autorices…'); t = a.esperar_code(10); print('Token creado ✓' if t else 'No se autorizó a tiempo: corre esto otra vez.')"
