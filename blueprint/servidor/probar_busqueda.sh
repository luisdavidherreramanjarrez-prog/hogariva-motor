#!/bin/bash
# Diagnóstico de la búsqueda al revés (14-dic): prueba AliExpress, TikTok y los filtros con 2 tipos de producto
# y muestra en palabras dónde se cae. No muestra claves ni cambia nada.
cd /opt/hogariva
docker compose exec -T -e PYTHONUNBUFFERED=1 trabajador python -u - <<'PY'
import sys, time
sys.path.insert(0, "motor"); sys.path.insert(0, ".")
import aliexpress
from trabajador import producto_primero as pp, descubrir
print("== AliExpress ==")
print("llaves:", "sí" if aliexpress.APP_KEY and aliexpress.APP_SECRET else "NO")
for s in ("organizador de nevera", "dispensador de jabón"):
    for pais in ("CO", "MX"):
        lista, crudo = aliexpress.buscar_texto(s, pais, 20)
        fs = [f for f in (pp.ficha(x) for x in lista or []) if f]
        ok = [f for f in fs if pp.sirve(f)[0]]
        print(f"- '{s}' {pais}: {len(lista or [])} productos · {len(fs)} legibles · {len(ok)} pasan filtros · error: {pp.error_ae(crudo) or 'ninguno'}")
        if lista and not fs:
            print("  campos:", sorted(lista[0].keys())[:20])
        for f in fs[:2]:
            print(f"  ej: {f['nombre'][:45]} · precio {f['precio']} · pedidos {f['pedidos']} · nota {f['nota']} · {pp.sirve(f)[1] or 'sirve'}")
print("== Video del MISMO producto (TikTok Shop + TikTok con portada comparada) ==")
import os
print("llave ScrapeCreators:", "sí" if os.environ.get("SCRAPECREATORS_KEY") else "NO")
from trabajador import video_del_producto as vdp
lista, _ = aliexpress.buscar_texto("organizador de nevera", "CO", 20)
fs = [f for f in (pp.ficha(x) for x in lista or []) if f]
cands = pp.novedosos(fs, "organizador de nevera")
print(f"{len(cands)} novedosos: " + " | ".join(c["nombre"][:35] for c in cands))
t = time.time()
por = vdp.videos_por_grupo(cands, "organizador de nevera", set(), 2)
print(f"{len(por)} productos con video del mismo producto en {int(time.time() - t)} s · detalle: {vdp.DETALLE}")
for c in cands:
    for v in por.get(c["pid"], []):
        print(f"  {c['nombre'][:40]} · {v.get('fuente')} · {v.get('mismo')} · {int(v.get('play_count') or 0)} vistas · {v.get('url') or descubrir.url_de(v)}")
PY
