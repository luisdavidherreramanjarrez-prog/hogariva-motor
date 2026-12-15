#!/bin/bash
# Prueba de los "ojos" (15-dic): busca el video más fuerte de productos que YA sabemos que existen en AliExpress
# y muestra qué producto vio Claude, qué buscó, qué candidatos revisó y qué proveedor eligió. No publica ni cambia nada.
# Uso: bash /opt/hogariva/.repo/blueprint/servidor/probar_ojos.sh            (dispensador de aceite y desmenuzador)
#      bash /opt/hogariva/.repo/blueprint/servidor/probar_ojos.sh "otra búsqueda"
cd /opt/hogariva
BUSQUEDAS="${*:-dispensador de aceite 2 en 1|desmenuzador de pollo}"
docker compose exec -T -e PYTHONUNBUFFERED=1 -e BUSQUEDAS="$BUSQUEDAS" trabajador python -u - <<'PY'
import os, sys, time
sys.path.insert(0, "motor"); sys.path.insert(0, ".")
import ojos, tiktok, ia
from trabajador import semana
try:
    import radar
    fx = radar.tasas()
except Exception:
    fx = {}
print("Claude:", "sí" if ia.ANTHROPIC_KEY else "NO (se usará Gemini)", "· gastado este mes:", ia.gasto_mes(), "USD")
for q in os.environ["BUSQUEDAS"].split("|"):
    t = time.time()
    # el video más visto QUE HABLE del producto (el más visto a secas a veces es otra cosa)
    pal = [w for w in q.lower().split() if len(w) > 3]
    vids = [v for v in semana.buscar(q.strip(), orden="relevance") if semana.es_valido(v, semana.MIN_VIDEO)
            and any(w in str(v.get("title") or "").lower() for w in pal)]
    if not vids:
        print(f"\n== {q}: no encontré videos"); continue
    v = max(vids, key=lambda v: int(v.get("play_count") or 0))
    url = semana.url_de(v)
    print(f"\n== {q}\n  video: {url} ({int(v.get('play_count') or 0):,} vistas)")
    mp4 = tiktok.bajar_mp4(url)
    if not mp4:
        print("  no pude bajar el video"); continue
    r = ojos.encontrar(mp4, str(v.get("title") or ""), fx)
    U = ojos.ULTIMO
    print(f"  vio: {U.get('producto')} · rasgos: {str(U.get('rasgos'))[:140]}")
    print(f"  buscó: {U.get('busquedas')}")
    print(f"  candidatos de AliExpress: {U.get('candidatos')}")
    for nombre, es, pq in U.get("veredictos") or []:
        print(f"   - {es:9} {nombre} · {pq}")
    if r.get("encontrado"):
        print(f"  ✅ PROVEEDOR: {r['nombre'][:70]} · {r.get('pedidos')} pedidos\n     {r['link']}")
        if r.get("venta"):
            print(f"     costo {r['costo']} USD + envío {r['envio']} · {r['dias']} días · venta {r['venta']:,} COP · gana {r['gana']:,}")
    else:
        print(f"  ❌ {r.get('motivo')}")
    print(f"  ({time.time() - t:.0f} s)")
print("\ngastado este mes:", ia.gasto_mes(), "USD")
PY
