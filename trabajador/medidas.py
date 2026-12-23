"""Medidas y contenido de la caja, solos (22-dic, Luis: "todo eso debe ser automático y rápido").

Cada 30 minutos, a cada producto de EE. UU. que todavía no se ha revisado con su proveedor actual le busca:
  - cuánto mide (metacampos `medidas` y `talla`): alimenta el botón "Will it fit?", el dibujo a escala y a Emma;
  - qué trae la caja (metacampo `caja`): botón "What's in the box?".
Regla: NADA se inventa. La IA solo señala; el código comprueba que cada número esté escrito en los datos del proveedor
(en pulgadas, o en cm/mm y convertido) o que dos lecturas separadas de sus fotos coincidan. Si no se puede comprobar, no se
pone y la página se queda como estaba. IA gratis. Se revisa una vez por proveedor (metacampo `medidas_rev`).
"""
import html as _h
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

MAX_POR_VUELTA = 3
PIDE = """w = width side to side, d = depth front to back, h = height, all in INCHES, of the ASSEMBLED PRODUCT (never the package).
Use null for anything that is not stated. Never estimate, never calculate from other numbers except cm or mm to inches.
espacio = true only for furniture, shelves, racks, carts, boxes or holders that must fit in a space at home."""
P_TEXTO = """Supplier data for one product sold as "{titulo}" (model: "{modelo}"):
\"\"\"{texto}\"\"\"
{pide}
If it is expandable in width give min and max instead of w. caja = what the package includes according to the data, short plain American
English, one item each, starting with the quantity; empty list if the data does not say it.
Answer ONLY JSON: {{"w": null, "d": null, "h": null, "min": null, "max": null, "espacio": false, "caja": []}}"""
P_FOTOS = """These are the supplier's photos of a product sold as "{titulo}" (model: "{modelo}"). Some may have measurement labels.
Read ONLY printed labels that belong to exactly this model. {pide}
Answer ONLY JSON: {{"w": null, "d": null, "h": null, "espacio": false}}"""


def _n(x):
    try:
        x = float(x)
        return x if 0.5 <= x <= 200 else None
    except (TypeError, ValueError):
        return None


def limpio(t):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", _h.unescape(_h.unescape(str(t or ""))))).strip()


def escrito(x, texto):
    """¿Ese número está en los datos del proveedor? (pulgadas tal cual, o cm / mm convertidos)."""
    ns = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", texto)}
    return any(abs(n - x) <= 0.06 for n in ns) or any(abs(n / k - x) <= 0.12 for n in ns if n >= 5 for k in (2.54, 25.4))


def redondo(x):
    x = round(float(x) * 4) / 4 if abs(float(x) * 4 - round(float(x) * 4)) < 0.05 else round(float(x), 1)
    return int(x) if x == int(x) else x


def del_texto(titulo, modelo, texto, paquetes=(), ia_texto=None):
    """(talla o {}, caja, dudoso). dudoso = los números están, pero no es seguro cuál es cuál: lo tienen que confirmar las fotos."""
    if len(texto) < 20:
        return {}, [], False
    if ia_texto is None:
        import ia
        ia_texto = ia.texto
    o = ia_texto(P_TEXTO.format(titulo=titulo[:120], modelo=str(modelo or "")[:100], texto=texto[:3000], pide=PIDE), json_mode=True)
    if not isinstance(o, dict):
        return None, [], False  # la IA no contestó: se intenta en la próxima vuelta
    bajo = texto.lower()
    caja = []
    for c in (o.get("caja") if isinstance(o.get("caja"), list) else [])[:6]:
        c = limpio(c)[:80]
        palabras = [w for w in re.findall(r"[a-z]{4,}", c.lower())]
        if palabras and any(w.rstrip("s") in bajo for w in palabras) and all(n == "1" or n in texto for n in re.findall(r"\d+", c)) \
                and re.search(r"includ|packing list|package|pcs|what you get", bajo):
            caja.append(c[:1].upper() + c[1:])
    t = {k: _n(o.get(k)) for k in ("w", "d", "h", "min", "max")}
    t = {k: v for k, v in t.items() if v and escrito(v, texto)}
    if not o.get("espacio"):
        return {}, caja, False
    if t.get("min") and t.get("max") and t["min"] < t["max"]:
        return {k: redondo(t[k]) for k in ("min", "max", "d") if t.get(k)}, caja, False
    if not (t.get("w") and t.get("h")):
        return {}, caja, False
    tres = sorted(t[k] for k in ("w", "d", "h") if t.get(k))
    es_caja = any(len(p) == len(tres) and all(abs(a - b) <= 0.03 * b + 0.1 for a, b in zip(tres, sorted(p))) for p in paquetes)
    rotulado = re.search(r"\d[\s\"”'′in.]*(?:[lwdh]\b|wide|deep|tall|high)|(?:width|height|depth|tall|high)\D{0,12}\d", bajo)
    return {k: redondo(t[k]) for k in ("w", "d", "h") if t.get(k)}, caja, bool(es_caja or not rotulado)


def de_fotos(titulo, modelo, fotos, ver=None):
    """La talla si DOS lecturas separadas de las fotos (en distinto orden) dicen lo mismo. {} si no; None si la IA no contestó."""
    fotos = [f for f in fotos if f][:8]
    if not fotos:
        return {}
    if ver is None:
        import ojos
        ver = ojos.ver
    leidas = []
    for orden in (fotos, fotos[::-1]):
        o = ver(P_FOTOS.format(titulo=titulo[:120], modelo=str(modelo or "")[:100], pide=PIDE), list(orden), max_tokens=200)
        if not isinstance(o, dict):
            return None
        t = {k: _n(o.get(k)) for k in ("w", "d", "h")}
        if not (o.get("espacio") and t["w"] and t["h"]):
            return {}
        leidas.append(t)
    a, b = leidas
    if any(bool(a[k]) != bool(b[k]) or (a[k] and abs(a[k] - b[k]) > 0.02 * a[k] + 0.05) for k in ("w", "d", "h")):
        return {}
    return {k: redondo(a[k]) for k in ("w", "d", "h") if a[k]}


def cuadra(talla, titulo):
    """El título no puede contradecir la medida ("71 in Tall" y una altura de 60)."""
    for n, lado in re.findall(r"(\d+(?:\.\d+)?)\s*(?:in|inch|inches|\")\s*(tall|high|wide|deep)", titulo.lower()):
        v = talla.get({"tall": "h", "high": "h", "wide": "w", "deep": "d"}[lado])
        if v and abs(v - float(n)) > 0.05 * float(n) + 0.5:
            return False
    return True


def frase(t):
    if t.get("max"):
        return f"Adjusts from {t['min']} to {t['max']} in wide" + (f", about {t['d']} in deep" if t.get("d") else "")
    return f"About {t['w']} in wide" + (f", {t['d']} in deep" if t.get("d") else "") + f" and {t['h']} in tall"


def proveedor(mf):
    """(texto, tamaños de paquete en pulgadas, fotos) del proveedor actual."""
    if mf.get("cj_pid"):
        import radar
        d = radar.cj_get(radar.cj_token(), "/product/query", pid=mf["cj_pid"]).get("data") or {}
        if not d:
            return None
        crudo = str(d.get("description") or "")
        pq = []
        for v in d.get("variants") or []:
            ns = [float(n) / 25.4 for n in re.findall(r"=(\d+(?:\.\d+)?)", str(v.get("variantStandard") or ""))]
            if len(ns) == 3:
                pq.append(ns)
        imgs = d.get("productImageSet") or []
        imgs = re.findall(r"https?://[^\s\",\]]+", imgs) if isinstance(imgs, str) else list(imgs)
        return limpio(crudo), pq, imgs + re.findall(r'src=["\'](https?://[^"\']+)', crudo)
    from trabajador import usa
    return "", [], usa.fotos({"fuente": "AliExpress", "pid": mf.get("ae_pid")}, None)


def revisar(p, datos, ia_texto=None, ver=None, bajar=None):
    """{"talla", "caja"} comprobadas de un producto. None = no se pudo mirar ahora (se reintenta)."""
    mf, (texto, paquetes, urls) = p["mf"], datos
    talla, caja, dudoso = del_texto(p["titulo"], mf.get("variante"), texto, paquetes, ia_texto)
    if talla is None:
        return None
    if not talla or dudoso:
        if bajar is None:
            from trabajador import coherencia
            bajar = coherencia._imagen
        f = de_fotos(p["titulo"], mf.get("variante"), [bajar(u) for u in list(dict.fromkeys(p["fotos"] + urls))[:8]], ver)
        if f is None:
            return None
        if dudoso and f and any(abs(f.get(k, 0) - talla.get(k, 0)) > 0.04 * talla.get(k, 1) + 0.3 for k in ("w", "h")):
            f = {}
        talla = f
    if talla and not cuadra(talla, p["titulo"]):
        talla = {}
    return {"talla": talla, "caja": caja}


def correr(db=None, gql=None, tok=None, enviar=None, leer=None, revisar_fn=None):
    from trabajador import coherencia, supervisor_catalogo as sc
    if gql is None:
        from trabajador import finanzas
        gql, tok = finanzas.gql, tok or finanzas.token()
    if enviar is None:
        from trabajador import avisar
        enviar = avisar.enviar
    hechos, n = [], 0
    for p in sc.productos(gql, tok):
        mf = p["mf"]
        actual = mf.get("cj_pid") or mf.get("ae_pid")
        if not actual or mf.get("medidas_rev") == actual:
            continue
        if n >= MAX_POR_VUELTA:
            break
        n += 1
        try:
            d = (leer or proveedor)(mf)
            r = (revisar_fn or revisar)(p, d) if d else None
        except Exception as e:
            print("medidas:", p["handle"], str(e)[:160], flush=True)
            r = None
        if r is None:
            continue
        poner = {"medidas_rev": ("single_line_text_field", actual)}
        html, bs = p["html"], [_h.unescape(b) for b in coherencia.bullets_de(p["html"])]
        dicho = any(re.search(r"\d\s*(in|inch|inches|ft)\b", b) for b in bs)
        if r["talla"] and not mf.get("talla"):
            poner["talla"] = ("json", json.dumps(r["talla"]))
            if not dicho and not mf.get("medidas"):
                m = frase(r["talla"])
                poner["medidas"] = ("single_line_text_field", m)
                html = coherencia.cambiar_bullets(html, [m] + bs)
        simple = '"1 × ' in str(mf.get("caja") or "") or "1 \\u00d7" in str(mf.get("caja") or "") or not mf.get("caja")
        if r["caja"] and simple:
            poner["caja"] = ("json", json.dumps({"si": r["caja"], "no": []}, ensure_ascii=False))
        q = ("mutation($m: [MetafieldsSetInput!]!" + (", $p: ProductUpdateInput!" if html != p["html"] else "") + ") { metafieldsSet(metafields: $m) { userErrors { message } }"
             + (" productUpdate(product: $p) { userErrors { message } }" if html != p["html"] else "") + " }")
        v = {"m": [{"ownerId": p["id"], "namespace": "hogariva", "key": k, "type": t, "value": x} for k, (t, x) in poner.items()]}
        if html != p["html"]:
            v["p"] = {"id": p["id"], "descriptionHtml": html}
        o = gql(tok, q, v) or {}
        o = o.get("data", o)
        if any((o.get(k) or {}).get("userErrors") for k in ("metafieldsSet", "productUpdate")):
            print("medidas:", p["handle"], str(o)[:200], flush=True)
            continue
        if "talla" in poner or "caja" in poner:
            hechos.append(f"• {p['titulo'][:50]}: " + " · ".join(
                ([frase(r["talla"])] if "talla" in poner else []) + (["caja: " + ", ".join(r["caja"])[:120]] if "caja" in poner else [])))
    if hechos:
        enviar("📏 Datos del proveedor que puse solo en la página:\n" + "\n".join(hechos))
    return {"revisados": n, "puestos": len(hechos)}


def main():
    json.dump(correr(), open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
