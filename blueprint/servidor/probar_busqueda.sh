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
print("== TikTok ==")
vs = descubrir.buscar("organizador de nevera")
el = pp.elegir_videos(vs, "organizador de nevera", set(), n=50)
print(f"videos encontrados: {len(vs)} · elegibles (español, 90 días, 3.000+ vistas, sin negocios): {len(el)}")
print("por fuente:", descubrir.FUENTES)
print("por qué no sirvieron:", pp.POR_QUE)
import os
print("llaves de búsqueda:", {k: ("sí" if os.environ.get(k) else "no") for k in ("SERPER_KEY", "SEARCHAPI_KEY", "SERPAPI_KEY", "APIFY_TOKEN", "SCRAPECREATORS_KEY")})
for v in el[:2]:
    print("  ", descubrir.url_de(v), "·", int(v.get("play_count") or 0), "vistas")
PY
