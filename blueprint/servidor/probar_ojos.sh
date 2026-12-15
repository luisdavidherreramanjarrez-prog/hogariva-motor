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
        # variantes con sus 2 precios (el real de hoy y el "normal"/tachado) para ver de dónde sale el costo
        import aliexpress
        pid = r["link"].rsplit("/", 1)[-1].split(".")[0]
        det = aliexpress.detalle(pid, "CO")
        skus = aliexpress._primero(det, "ae_item_sku_info_d_t_o", "ae_item_sku_info_dtos") or []
        if isinstance(skus, dict):
            skus = aliexpress._primero(skus, "ae_item_sku_info_d_t_o") or [skus]
        print("     variantes (nombre · precio de hoy · precio normal/tachado · existencias):")
        for sk in (skus if isinstance(skus, list) else [])[:12]:
            props = (sk.get("ae_sku_property_dtos") or {}).get("ae_sku_property_d_t_o") or []
            nom = " · ".join(str(a.get("property_value_definition_name") or a.get("sku_property_value") or "") for a in props)
            print(f"      - {nom[:45]:45} · {sk.get('offer_sale_price')} · {sk.get('sku_price')} · {sk.get('sku_available_stock')}")
    else:
        print(f"  ❌ {r.get('motivo')}")
    print(f"  ({time.time() - t:.0f} s)")
print("\ngastado este mes:", ia.gasto_mes(), "USD")
PY
