#!/bin/bash
# Prueba (y repara) la cuenta de búsqueda de Instagram. Si Instagram pide un código, escríbelo aquí: la sesión queda
# guardada y el sistema vuelve a buscar dentro de Instagram solo.
cd /opt/hogariva
docker compose exec -e IG_INTERACTIVO=1 trabajador python -c "import sys; sys.path.insert(0,'motor'); import ig_busqueda as g; r=g.perfil('hogariva.shop'); print('RESULTADO:', 'FUNCIONA' if r[0] else 'NO FUNCIONA', '·', len(r[1]), 'publicaciones vistas ·', r[2] if len(r) > 2 else '')"
