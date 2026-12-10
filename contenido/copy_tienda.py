"""Copy de la página del producto con el SOCIAL LISTENING (lo que dicen las clientas en los comentarios):
titular con el ángulo, subtítulo, 3 beneficios verificables y "Lo que más nos preguntan" (dudas y objeciones con su
respuesta honesta). Solo datos de la ficha del proveedor o del video: el paquete ya viene con esa regla.
La descripción que tenía queda abajo en "Detalles del producto". Se hace una sola vez (etiqueta copy-clientas)."""
import html
import re

ETIQUETA = "copy-clientas"


def _t(x, n=300):
    return html.escape(str(x or "").strip())[:n]


def armar(pq, original=""):
    """HTML de la descripción, o None si el paquete no trae lo mínimo (titular y beneficios)."""
    tp = (pq or {}).get("texto_pagina") or {}
    ben = [b for b in (tp.get("beneficios") or []) if str(b).strip()][:3]
    if not (tp.get("titular") and ben):
        return None
    partes = [f"<p><strong>{_t(tp['titular'], 120)}</strong></p>"]
    if tp.get("subtitulo"):
        partes.append(f"<p>{_t(tp['subtitulo'])}</p>")
    partes.append("<ul>" + "".join(f"<li>✅ {_t(b, 160)}</li>" for b in ben) + "</ul>")
    faq = [(q.get("pregunta"), q.get("respuesta")) for q in (pq.get("preguntas_frecuentes") or []) if isinstance(q, dict)]
    faq += [(o.get("objecion"), o.get("respuesta")) for o in (pq.get("objeciones") or []) if isinstance(o, dict)]
    faq = [(q, r) for q, r in faq if q and r and not re.search(r"averiguar|no hay dato|no se sabe", str(r), re.I)][:5]
    if faq:
        partes.append("<h3>Lo que más nos preguntan</h3>" + "".join(
            f"<p><strong>{_t(q, 140)}</strong><br>{_t(r)}</p>" for q, r in faq))
    if original and original.strip():
        partes.append("<h3>Detalles del producto</h3>" + original)
    return "\n".join(partes)


def aplicar(handle, pq, gql=None, tok=None):
    """Pone el copy en Shopify. Devuelve una nota en palabras simples."""
    if gql is None:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from trabajador import finanzas
        gql, tok = finanzas.gql, finanzas.token()
    p = (gql(tok, "query($h: String!) { productByIdentifier(identifier: {handle: $h}) { id descriptionHtml tags } }",
             {"h": handle}) or {}).get("productByIdentifier")
    if not p:
        return "no encontré el producto en Shopify"
    if ETIQUETA in (p.get("tags") or []):
        return "el copy de las clientas ya estaba puesto"
    h = armar(pq, p.get("descriptionHtml") or "")
    if not h:
        return "los comentarios no dieron para armar el copy (faltan titular o beneficios)"
    r = gql(tok, "mutation($p: ProductUpdateInput!) { productUpdate(product: $p) { product { id } userErrors { field message } } }",
            {"p": {"id": p["id"], "descriptionHtml": h, "tags": list(p.get("tags") or []) + [ETIQUETA]}})
    err = ((r or {}).get("productUpdate") or {}).get("userErrors") or []
    return ("Shopify no aceptó el copy: " + "; ".join(e["message"] for e in err)) if err else \
        "copy de la página puesto con lo que dicen las clientas (titular, beneficios y preguntas)"
