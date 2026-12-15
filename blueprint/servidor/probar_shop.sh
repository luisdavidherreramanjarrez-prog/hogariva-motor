#!/bin/bash
# Prueba rápida de "TikTok Shop primero" (15-dic): toma los productos de hogar más vendidos de TikTok Shop México,
# usa sus videos de afiliadas y les busca proveedor con los ojos. Muestra el embudo completo. No guarda ni publica.
# Uso: bash /opt/hogariva/.repo/blueprint/servidor/probar_shop.sh        (revisa 8 productos, ~20-30 min con Instagram)
#      bash /opt/hogariva/.repo/blueprint/servidor/probar_shop.sh 12
cd /opt/hogariva
docker compose exec -T -e PYTHONUNBUFFERED=1 -e N="${1:-8}" trabajador python -u - <<'PY'
import os, sys, time
sys.path.insert(0, "motor"); sys.path.insert(0, ".")
import ia
from trabajador import semana
try:
    import radar
    fx = radar.tasas()
except Exception:
    fx = {}
t0 = time.time()
with semana.conectar() as db:
    usados = semana.ya_usados(db)
prods = semana.productos_shop()
print(f"productos de hogar en TikTok Shop México: {len(prods)} (los más vendidos primero)")
n, completos, con_prov, pasan = int(os.environ["N"]), 0, 0, 0
for x in prods[:n]:
    t = time.time()
    try:
        res, motivo = semana.candidato_shop(x, usados, fx)
    except Exception as e:
        res, motivo = None, f"falló: {str(e)[:80]}"
    print(f"\n== {x['titulo'][:70]} · {x['vendidos']:,} vendidos")
    if not res:
        print(f"   ✗ {motivo}  ({time.time() - t:.0f} s)"); continue
    c, ref = res
    completos += 1
    pv = c["proveedor"]
    print(f"   {c['producto']} · {len(c['videos'])} videos de afiliadas · intención {c['intencion']}% · quejas {c['quejas']}% · puntaje {c['puntaje']}")
    for v in c["videos"][:3]:
        print(f"     video {v['vistas']:,} vistas · {v['url']}")
    if pv.get("encontrado"):
        con_prov += 1
        print(f"   ✅ proveedor: {pv['link']} · costo {pv['costo']} USD · venta {pv['venta']:,} · gana {pv['gana']:,} · "
              f"existencias {pv.get('stock')} · vale lo que cuesta {pv.get('valor_precio')}/10")
        # lo que de verdad hay que validar: 6 videos del producto que NO estén en Instagram
        semana.verificar_instagram(c, ref)
        c["pasa"], c["motivos"] = semana.pasa(c)
        print(f"   📸 Instagram: {c['libres']} de {sum(1 for v in c['videos'] if v.get('instagram'))} revisados NO están en Instagram")
        for v in [v for v in c["videos"] if v.get("instagram") == "libre"][:6]:
            print(f"     libre · {v['vistas']:,} vistas · {v['url']}")
    else:
        print(f"   ❌ proveedor: {pv.get('motivo')}")
    print(f"   {'PASA' if c['pasa'] else 'no pasa: ' + ', '.join(c['motivos'])}  ({time.time() - t:.0f} s)")
    pasan += bool(c["pasa"])
print(f"\nRESUMEN: {n} productos · {completos} con 6+ videos · {con_prov} con proveedor · {pasan} pasan "
      f"(con Instagram revisado) · {time.time() - t0:.0f} s · gasto Claude del mes {ia.gasto_mes()} USD")
PY
