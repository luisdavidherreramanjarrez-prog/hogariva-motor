#!/bin/bash
# Prueba rápida de "TikTok Shop primero" (15-dic): toma los productos de hogar más vendidos de TikTok Shop México,
# usa sus videos de afiliadas y les busca proveedor con los ojos. Muestra el embudo completo. No guarda ni publica.
# Uso: bash /opt/hogariva/.repo/blueprint/servidor/probar_shop.sh        (cuenta videos de 40 productos y valida hasta tener 2; ~20-40 min)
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
# 1) validar: cuántos videos ganadores tiene cada producto (entre más mejor)
for x in prods[:semana.MAX_CONTAR]:
    x["_vids"] = semana.videos_ganadores_shop(x)
cont = sorted([x for x in prods[:semana.MAX_CONTAR] if len(x["_vids"]) >= semana.MIN_GANADORES], key=lambda x: -len(x["_vids"]))
print(f"de {min(len(prods), semana.MAX_CONTAR)} productos, {len(cont)} tienen {semana.MIN_GANADORES}+ videos ganadores:")
for x in cont[:15]:
    print(f"   {len(x['_vids']):3} videos · {x['vendidos']:,} vendidos · {x['titulo'][:60]}")
# 2) proveedor y 3) Instagram, en orden, hasta 2 validados
for x in cont[:n]:
    if pasan >= 2:
        print("\nya hay 2 productos validados: se detiene"); break
    t = time.time()
    try:
        res, motivo = semana.candidato_shop(x, usados, fx, vids=x["_vids"])
    except Exception as e:
        res, motivo = None, f"falló: {str(e)[:80]}"
    print(f"\n== {x['titulo'][:70]} · {len(x['_vids'])} videos ganadores · {x['vendidos']:,} vendidos")
    if not res:
        print(f"   ✗ {motivo}  ({time.time() - t:.0f} s)"); continue
    c, ref = res
    completos += 1
    pv = c["proveedor"]
    print(f"   {c['producto']} · intención {c['intencion']}% · quejas {c['quejas']}% · puntaje {c['puntaje']}")
    if pv.get("encontrado"):
        con_prov += 1
        print(f"   ✅ proveedor: {pv['link']} · costo {pv['costo']} USD · venta {pv['venta']:,} · gana {pv['gana']:,} · existencias {pv.get('stock')}")
        if c["pasa"]:
            semana.verificar_instagram(c, ref)
            c["pasa"], c["motivos"] = semana.pasa(c)
            print(f"   📸 Instagram: {c['libres']} videos NO están en Instagram")
            for v in [v for v in c["videos"] if v.get("instagram") == "libre"][:6]:
                print(f"     libre · {v['vistas']:,} vistas · {v['url']}")
    else:
        print(f"   ❌ proveedor: {pv.get('motivo')}")
    print(f"   {'✅ VALIDADO' if c['pasa'] else 'no pasa: ' + ', '.join(c['motivos'])}  ({time.time() - t:.0f} s)")
    pasan += bool(c["pasa"])
print(f"\nRESUMEN: {len(cont)} con {semana.MIN_GANADORES}+ videos ganadores · {completos} revisados · {con_prov} con proveedor · "
      f"{pasan} validados con 6 videos libres de Instagram · {time.time() - t0:.0f} s · gasto Claude del mes {ia.gasto_mes()} USD")
PY
