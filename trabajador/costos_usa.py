"""Cuánto cuesta DE VERDAD vender cada producto (23-dic, Luis: "falta la presupuestación de costos en la ficha de producto,
costo total e impuestos a los que no están en bodegas de EE. UU.").

Para cada producto a la venta y cada oferta (Buy 1, 2 y 3): producto + envío de hoy según el proveedor + impuestos y
aduana (solo si NO sale de una bodega de EE. UU.) + comisiones del pago = costo total, y lo que queda de ganancia con el
precio de la tienda. Se revisa solo cada 12 horas, o antes si cambia el proveedor o el precio.
- El impuesto es una ESTIMACIÓN (40 % del producto + 2 USD de trámite, ver ensayo_usa) y así se muestra. Si el proveedor
  informa el impuesto, se usa el suyo.
- Nunca cambia precios: si una oferta deja menos de lo acordado, avisa por Telegram.
No usa IA. Costo: 0.
"""
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

HORAS = 12
POR_VEZ = 8
SQL = """CREATE TABLE IF NOT EXISTS bm.costos_usa (
  handle text PRIMARY KEY, firma text NOT NULL, datos jsonb NOT NULL, actualizado timestamptz NOT NULL DEFAULT now())"""


def _n(x):
    try:
        return max(0.0, float(x or 0))
    except (TypeError, ValueError):
        return 0.0


def variante_cj(variantes, mf):
    """La variante que se le compra al proveedor. Sin una elegida, la más cara: mejor calcular de más que de menos."""
    vs = [v for v in variantes or [] if _n(v.get("variantSellPrice"))]
    if not vs:
        return None, False
    k = lambda s: re.sub(r"[^a-z0-9]", "", str(s or "").lower())
    vid, nombre = str(mf.get("cj_vid") or ""), mf.get("variante") or ""
    sku = re.search(r"SKU\s+[A-Z]*(\d\w+)", nombre)  # el prefijo del SKU de CJ cambia (QSSB…, CJSB…): vale desde el primer número
    for v in vs:
        if (vid and str(v.get("vid")) == vid) or (sku and str(v.get("variantSku") or "").endswith(sku.group(1))) or \
                (nombre and k(nombre) == k(v.get("variantKey"))):
            return v, True
    return max(vs, key=lambda v: _n(v["variantSellPrice"])), len(vs) == 1


def mejor_envio(opciones, us):
    """El más barato que cumple lo que promete la tienda (desde China, 7 días o menos); si ninguno cumple, el más rápido."""
    from trabajador.ensayo_usa import MAX_DIAS_CN, _dias_max
    ops = [{"usd": _n(m.get("logisticPrice")), "imp": _n(m.get("taxesFee")) + _n(m.get("clearanceOperationFee")),
            "dias": str(m.get("logisticAging") or ""), "max": _dias_max(m.get("logisticAging")), "nombre": m.get("logisticName") or ""}
           for m in opciones or [] if m.get("logisticPrice") is not None]
    if not ops:
        return None
    bien = [o for o in ops if us or o["max"] <= MAX_DIAS_CN]
    return min(bien, key=lambda o: (o["usd"], o["max"])) if bien else min(ops, key=lambda o: (o["max"], o["usd"]))


def cuentas(precio, unidades, costo, envio, us, imp_proveedor=0.0):
    """La cuenta de una oferta, en dólares."""
    from trabajador.ensayo_usa import ADUANA_CN, ARANCEL_CN, COMISIONES
    prod = round(costo * unidades, 2)
    imp = 0.0 if us else round(imp_proveedor or prod * ARANCEL_CN + ADUANA_CN, 2)
    com = round(precio * COMISIONES, 2)
    total = round(prod + envio + imp + com, 2)
    return {"unidades": unidades, "precio": round(precio, 2), "producto": prod, "envio": round(envio, 2), "impuestos": imp,
            "comisiones": com, "total": total, "ganancia": round(precio - total, 2)}


def calcular_cj(p, cj_get, cj_post, tok):
    mf, us = p["mf"], p["mf"].get("origen_envio", "US") == "US"
    v, segura = variante_cj((cj_get(tok, "/product/query", pid=mf["cj_pid"]).get("data") or {}).get("variants"), mf)
    if not v:
        return None
    ofertas, dias, estimado = [], "", False
    for i, precio in enumerate(p["precios"][:3], 1):
        e = mejor_envio((cj_post(tok, "/logistic/freightCalculate", {"startCountryCode": "US" if us else "CN", "endCountryCode": "US",
                                                                    "products": [{"quantity": i, "vid": v["vid"]}]}) or {}).get("data"), us)
        if not e:
            return None  # sin envío no hay cuenta: mejor "pendiente" que un número a medias
        dias = dias or e["dias"]
        real = e["imp"] if e["imp"] >= 1 else 0.0
        estimado = estimado or (not us and not real)
        ofertas.append(cuentas(precio, i, _n(v["variantSellPrice"]), e["usd"], us, real))
    return {"us": us, "ofertas": ofertas, "dias": dias, "estimado": estimado, "fuente": "CJ",
            "variante": str(v.get("variantKey") or "")[:80], "variante_segura": segura}


def calcular_ae(p, detalle=None, envio=None):
    from trabajador import verificar_precios as vp
    import ae_principal
    import aliexpress
    mf, us, pid = p["mf"], p["mf"].get("origen_envio", "US") == "US", p["mf"]["ae_pid"]
    det = (detalle or (lambda x: aliexpress.detalle(x, pais="US")))(pid)
    sku = mf.get("ae_sku") or next((s for s in (vp._sku_id(x, pid) for x in p.get("skus") or []) if s), None)
    skus = ae_principal._skus(det)  # precio normal de cada variante con stock (nunca el de promoción)
    if not skus:
        return None
    sku2, costo = (next((x for x in skus if str(x[0]) == str(sku)), None) or max(skus, key=lambda x: x[1]))[:2]
    ofertas, dias = [], ""
    for i, precio in enumerate(p["precios"][:3], 1):
        m = (envio or (lambda s, n: aliexpress.envio(pid, s, "US", n, desde="US" if us else "CN", rapido=not us)[0]))(sku2, i)
        if not m:
            return None
        dias = dias or str(m[1])
        ofertas.append(cuentas(precio, i, costo, _n(m[0]), us))
    return {"us": us, "ofertas": ofertas, "dias": dias, "estimado": not us, "fuente": "AliExpress", "variante": (mf.get("variante") or "")[:80],
            "variante_segura": bool(sku)}


def leer(db):
    """{handle: datos} para el panel."""
    try:
        return {h: {**(d if isinstance(d, dict) else json.loads(d)), "fecha": f} for h, d, f in db.execute(
            "SELECT handle, datos, actualizado FROM bm.costos_usa").fetchall()}
    except Exception:
        return {}


def firma(p):
    m = p["mf"]
    return "|".join(str(x or "") for x in (m.get("cj_pid"), m.get("cj_vid"), m.get("ae_pid"), m.get("ae_sku"), m.get("variante"), m.get("origen_envio"),
                                          ",".join(f"{x:.2f}" for x in p["precios"])))[:400]


def aviso(titulo, d, minimo):
    malas = [f"Buy {o['unidades']}: se vende en ${o['precio']:.2f}, cuesta ${o['total']:.2f} → quedan ${o['ganancia']:.2f}"
             for o in d["ofertas"] if o["ganancia"] < minimo]
    if not malas:
        return ""
    return f"• {titulo}" + (" (con impuestos estimados: sale de China)" if d["estimado"] else "") + "\n" + "\n".join(malas)


def correr(db, gql=None, tok=None, cj=None, enviar=None, ae=None):
    from trabajador import ensayo_usa, stock_usa
    db.execute(SQL)
    if gql is None:
        from trabajador import finanzas
        gql, tok = finanzas.gql, tok or finanzas.token()
    if enviar is None:
        from trabajador import avisar
        enviar = avisar.enviar
    ps = []
    for p in stock_usa.productos(gql, tok):
        p["precios"] = [_n(v.get("price")) for v in p["variantes"] if _n(v.get("price"))]
        if p["precios"]:
            ps.append(p)
    if ps:
        db.execute("DELETE FROM bm.costos_usa WHERE NOT handle = ANY(%s)", ([p["handle"] for p in ps],))
    hay = {h: (f, viejo, d) for h, f, viejo, d in db.execute(
        "SELECT handle, firma, actualizado < now() - make_interval(hours => %s), datos FROM bm.costos_usa", (HORAS,)).fetchall()}
    faltan = [p for p in ps if p["handle"] not in hay or hay[p["handle"]][1] or hay[p["handle"]][0] != firma(p)]
    faltan.sort(key=lambda p: p["handle"] in hay)  # primero los que no tienen cuenta
    if faltan and cj is None:
        import radar
        try:
            cj = (radar.cj_get, radar.cj_post, radar.cj_token())
        except BaseException:
            cj = None
    res = {"revisados": 0, "sin_dato": 0, "avisos": 0}
    malos = []
    for p in faltan[:POR_VEZ]:
        try:
            d = (ae or calcular_ae)(p) if p["mf"].get("ae_pid") else calcular_cj(p, *cj) if cj else None
        except Exception as e:
            print("costos", p["handle"], str(e)[:160], flush=True)
            d = None
        if not d:
            res["sin_dato"] += 1
            if p["handle"] in hay and hay[p["handle"]][0] != firma(p):  # la cuenta vieja ya no es de este proveedor o precio
                db.execute("DELETE FROM bm.costos_usa WHERE handle = %s", (p["handle"],))
            continue
        antes = aviso(p["titulo"], hay[p["handle"]][2], ensayo_usa.MIN_GANANCIA) if p["handle"] in hay else ""
        db.execute("INSERT INTO bm.costos_usa (handle, firma, datos) VALUES (%s,%s,%s) ON CONFLICT (handle) DO UPDATE SET "
                   "firma=EXCLUDED.firma, datos=EXCLUDED.datos, actualizado=now()", (p["handle"], firma(p), json.dumps(d)))
        res["revisados"] += 1
        t = aviso(p["titulo"], d, ensayo_usa.MIN_GANANCIA)
        if t and not antes:  # solo cuando empieza el problema, no cada 12 horas
            malos.append(t)
    if malos:
        res["avisos"] = len(malos)
        enviar(f"💵 Ofertas que con los costos de hoy dejan menos de ${ensayo_usa.MIN_GANANCIA:.0f}:\n\n" + "\n\n".join(malos)
               + "\n\nNo cambié ningún precio. El detalle está en el panel, en Productos.")
    return res


def main():
    from trabajador import cola
    with cola.conectar() as db:
        r = correr(db)
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
