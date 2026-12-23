"""Reemplazo de proveedor (21-dic, Luis: "en vez de avisarme solamente, que también solucione; que sea proactivo").

Cuando un producto activo de EE. UU. se queda sin proveedor (agotado) o su proveedor no manda lo que promete la página,
el sistema busca SOLO otro proveedor del MISMO producto (misma foto), en el orden de siempre: AliExpress desde EE. UU.
→ CJ con bodega en EE. UU. → desde China en 7 días o menos (AliExpress primero). Solo lo cambia si:
  - la IA confirma que es el mismo producto completo (no un repuesto ni otra cosa), y
  - con el precio actual se sigue ganando al menos 20 USD.
Entonces actualiza los datos del proveedor en Shopify, corrige la línea de entrega de la página (EE. UU. o internacional,
siempre la verdad) y reabre la venta. Si no encuentra, deja el producto Agotado (nunca en borrador) y lo vuelve a
intentar al día siguiente. IA: solo gratis.
"""
import datetime as dt
import json
import html as _html
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

MIN_GANANCIA = 20.0
MAX_POR_CORRIDA = 3


def toca(db, handle, hoy=None):
    """Una búsqueda por producto por día (cada búsqueda gasta llamadas al proveedor)."""
    from trabajador import semana
    return semana.marcar(db, f"reemplazo:{handle}:{(hoy or dt.date.today()).isoformat()}")


def buscar(p, actual_pid=None, proveedor=None, coherente=None, unidades=None):
    """p: {"titulo", "img", "precio"}. Devuelve el proveedor nuevo (dict) o (None, motivo). 21-dic (Luis): el nuevo
    tiene que ser el MISMO producto exacto y tener stock de sobra (mínimo el de entrada: 300 unidades)."""
    from trabajador import ensayo_usa as eu
    proveedor = proveedor or eu.proveedor_cj
    coherente = coherente or eu.coherencia_proveedor
    unidades = unidades or eu.unidades_proveedor
    q = {"titulo": p["titulo"], "nombre": p["titulo"], "en": p["titulo"][:40], "img": p["img"], "precio": p.get("precio")}
    pv = proveedor(q)
    if not pv or not pv.get("ok"):
        return None, (pv or {}).get("motivo") or "no encontré otro proveedor del mismo producto"
    if actual_pid and str(pv.get("pid")) == str(actual_pid):
        return None, "el único proveedor que encontré es el mismo de ahora"
    if float(pv.get("ganancia") or 0) < MIN_GANANCIA:
        return None, f"lo encontré pero con el precio actual se ganaría solo ${float(pv.get('ganancia') or 0):.2f}"
    c = coherente(q, pv)
    if c.get("coherente") is not True:
        return None, "encontré uno parecido pero no es el mismo producto completo" + (f" ({c.get('motivo')})" if c.get("motivo") else "")
    u = unidades(pv)
    if u is None or u < eu.STOCK_MIN_ENTRADA:
        return None, ("encontré el mismo producto pero no pude confirmar su stock" if u is None
                      else f"encontré el mismo producto pero solo tiene {u} unidades (mínimo {eu.STOCK_MIN_ENTRADA})")
    pv["stock"] = u
    return pv, ""


def linea_entrega(html, pv):
    """Cambia el párrafo de envío (🚚 …) por el que corresponde al proveedor nuevo."""
    from trabajador import usa
    nueva = f"<p>🚚 {_html.escape(usa.entrega(pv))}</p>"
    if re.search(r"<p>🚚.*?</p>", html or "", flags=re.S):
        return re.sub(r"<p>🚚.*?</p>", nueva, html, count=1, flags=re.S)
    return (html or "") + nueva


def aplicar(gql, tok, producto_id, pv, html, viejas=()):
    """Guarda el proveedor nuevo en Shopify. '' si salió bien; si no, el error."""
    ae = pv.get("fuente") == "AliExpress"
    mfs = [("proveedor", pv.get("fuente") or "CJ"), ("proveedor_link", pv.get("link") or ""),
           ("ae_pid" if ae else "cj_pid", str(pv.get("pid") or "")), ("origen_envio", pv.get("origen") or "US"),
           ("variante", pv.get("variante") or ""), ("ae_sku" if ae else "cj_vid", str(pv.get("vid") or ""))]
    sets = [{"ownerId": producto_id, "namespace": "hogariva", "key": k, "type": "single_line_text_field", "value": str(v)}
            for k, v in mfs if v]
    if pv.get("respaldos"):  # 21-dic: la búsqueda nueva también deja sus respaldos calificados
        sets.append({"ownerId": producto_id, "namespace": "hogariva", "key": "proveedores_respaldo", "type": "json",
                     "value": json.dumps(pv["respaldos"], ensure_ascii=False)})
    sobran = ["cj_pid", "cj_vid"] if ae else ["ae_pid", "ae_sku"]
    if not pv.get("variante"):
        sobran.append("variante")
    if not pv.get("vid"):
        sobran.append("ae_sku" if ae else "cj_vid")
    sobran += ["medidas", "talla", "tres_d", "tres_d_rev"]  # 22-dic: era la medida comprobada del proveedor anterior
    borrar = [{"ownerId": producto_id, "namespace": "hogariva", "key": k} for k in dict.fromkeys(sobran) if k in viejas]
    r = gql(tok, "mutation($p: ProductUpdateInput!, $m: [MetafieldsSetInput!]!) { productUpdate(product: $p) "
                 "{ userErrors { message } } metafieldsSet(metafields: $m) { userErrors { message } } }",
            {"p": {"id": producto_id, "descriptionHtml": linea_entrega(html, pv)}, "m": sets}) or {}
    r = r.get("data", r)
    errs = ((r.get("productUpdate") or {}).get("userErrors") or []) + ((r.get("metafieldsSet") or {}).get("userErrors") or [])
    if not errs and borrar:
        gql(tok, "mutation($m: [MetafieldIdentifierInput!]!) { metafieldsDelete(metafields: $m) { userErrors { message } } }",
            {"m": borrar})
    return errs[0]["message"] if errs else ""


DATOS = """query($id: ID!) { product(id: $id) { id handle title descriptionHtml featuredMedia { preview { image { url } } }
  respaldo: metafield(namespace: "hogariva", key: "proveedores_respaldo") { value }
  variants(first: 1) { nodes { price } } metafields(first: 30, namespace: "hogariva") { nodes { key value } } } }"""


def de_respaldo(d, actual, unidades_fn=None, minimo=0):
    """21-dic (Luis: "si se agota uno, pasa a otro que también tenga"): el primer proveedor de RESPALDO (ya validado al
    entrar: mismo producto, envío, margen) que hoy tenga stock de sobra. (pv, los demás) o (None, lista).
    22-dic: con varios que sirven gana el de MÁS unidades, y siempre más de `minimo` (nunca cambiar a uno peor)."""
    try:
        lista = json.loads(((d.get("respaldo") or {}).get("value")) or "[]")
    except ValueError:
        lista = []
    if unidades_fn is None:
        from trabajador import ensayo_usa as eu
        unidades_fn = eu.unidades_proveedor
    from trabajador import ensayo_usa as eu
    mejor = None
    for i, pv in enumerate(lista):
        if not pv.get("pid") or str(pv["pid"]) == str(actual or ""):
            continue
        try:
            u = unidades_fn(pv)
        except Exception:
            u = None
        if u is not None and u >= max(eu.STOCK_MIN_ENTRADA, minimo) and (mejor is None or u > mejor[1]):
            mejor = (i, u)
    if mejor is None:
        return None, lista
    i, u = mejor
    return {**lista[i], "stock": u, "ok": True, "_de_respaldo": True}, lista[:i] + lista[i + 1:]


def intentar(db, gql, tok, producto_id, por_que, buscar_fn=None, unidades_fn=None, quedan=None, solo_respaldo=False, apto=None):
    """Busca y aplica un proveedor nuevo para un producto. (texto para Luis, cambió: bool).
    quedan: unidades del actual si el cambio es por STOCK (el nuevo debe tener al menos el doble, y el actual, que es
    bueno, queda de respaldo). None = el actual no sirve (no manda lo prometido): nunca vuelve a la lista.
    solo_respaldo: no hace la búsqueda completa (rápido, justo antes de publicar)."""
    d = gql(tok, DATOS, {"id": producto_id}) or {}
    d = (d.get("data", d) or {}).get("product") or {}
    if not d:
        return "", False
    mf = {m["key"]: m["value"] for m in (d.get("metafields") or {}).get("nodes") or []}
    img = (((d.get("featuredMedia") or {}).get("preview") or {}).get("image") or {}).get("url")
    try:  # 21-dic: mejor la foto del producto de los videos (la de la tienda podría estar mal)
        fila = db.execute("SELECT datos->>'ref_img' FROM bm.usa_productos WHERE handle = %s", (d["handle"],)).fetchone()
        img = (fila and fila[0]) or img
    except Exception:
        pass
    precio = float(((d.get("variants") or {}).get("nodes") or [{}])[0].get("price") or 0)
    if not img:
        return f"• {d['title'][:50]}: {por_que} y no pude buscar reemplazo (no tiene foto)", False
    actual = mf.get("ae_pid") or mf.get("cj_pid")
    pv, resto = de_respaldo(d, actual, unidades_fn, minimo=2 * (quedan or 0))  # los respaldos se prueban siempre (no gastan IA)
    motivo = ""
    if not pv and solo_respaldo:
        return "", False
    if not pv and not toca(db, d["handle"]):  # la búsqueda completa, 1 vez al día por producto
        return "", False
    if not pv:
        pv, motivo = (buscar_fn or buscar)({"titulo": d["title"], "img": img, "precio": precio}, actual_pid=actual)
        if pv and quedan and (pv.get("stock") or 0) < 2 * quedan:
            pv, motivo = None, "el que encontré no tiene más stock que el de ahora"
    if not pv:
        return f"• {d['title'][:50]}: {por_que}. Busqué otro proveedor y {motivo} → queda Agotado (nadie paga sin proveedor); mañana lo intento otra vez", False
    # 23-dic (Luis: "que no vuelva a pasar"): el nuevo tiene que mandar EXACTAMENTE lo que muestra la página
    pagina = (((d.get("featuredMedia") or {}).get("preview") or {}).get("image") or {}).get("url") or img
    from trabajador import video_igual
    nuevo, motivo = (apto or video_igual.apto_reemplazo)(pv, d["title"], [pagina], descripcion=d.get("descriptionHtml") or "")
    if not nuevo:
        return (f"• {d['title'][:50]}: {por_que}. Encontré otro proveedor, pero no manda exactamente lo de la página ({motivo}) → no lo cambié"), False
    pv = nuevo
    from trabajador import coherencia
    err = aplicar(gql, tok, producto_id, pv, coherencia.sin_medida(d.get("descriptionHtml") or "", mf.get("medidas")),
                  viejas=tuple(mf))
    if not err and (pv.get("_de_respaldo") or quedan is not None):  # el que se agotó queda al final (puede reponer)
        resto = resto if pv.get("_de_respaldo") else pv.get("respaldos") or []
        viejo = {"fuente": mf.get("proveedor"), "pid": actual, "vid": mf.get("cj_vid"), "variante": mf.get("variante"),
                 "link": mf.get("proveedor_link"), "origen": mf.get("origen_envio")}
        gql(tok, "mutation($m: [MetafieldsSetInput!]!) { metafieldsSet(metafields: $m) { userErrors { message } } }",
            {"m": [{"ownerId": producto_id, "namespace": "hogariva", "key": "proveedores_respaldo", "type": "json",
                    "value": json.dumps(resto + ([viejo] if quedan is not None and actual else []), ensure_ascii=False)}]})
    if err:
        return f"• {d['title'][:50]}: encontré otro proveedor pero Shopify no dejó guardarlo ({err[:80]})", False
    donde = "bodega EE. UU." if pv.get("origen") == "US" else f"China, {pv.get('dias') or '≤ 7 días'}"
    return (f"• {d['title'][:50]}: {por_que} → lo SOLUCIONÉ: cambié al proveedor {'de respaldo ' if pv.get('_de_respaldo') else ''}"
            f"{pv.get('fuente')} ({donde}), mismo producto, "
            f"{pv.get('stock') or '?'} unidades, costo ${float(pv.get('costo') or 0):.2f} + envío ${float(pv.get('envio') or 0):.2f}, ganas ${float(pv.get('ganancia') or 0):.2f}. "
            f"Pedidos nuevos: {pv.get('link')}"), True
