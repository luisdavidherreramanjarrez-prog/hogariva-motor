"""SEO automático de la tienda de EE. UU. (22-dic, Luis: "¿lo del SEO y las palabras clave ya está automático?").

Cada producto activo: título y descripción para Google (salen de su propia página: nada nuevo que prometer) y texto
alternativo en las fotos. Si la página se corrige, el SEO se corrige solo. Lo que Luis escriba a mano NO se toca.
No usa IA. Costo: 0."""
import html
import re

SQL = """CREATE TABLE IF NOT EXISTS bm.seo_usa (
  handle text PRIMARY KEY, titulo text, descripcion text, actualizado timestamptz NOT NULL DEFAULT now())"""
DATOS = """query($c: String) { products(first: 40, after: $c, query: "status:active") {
  nodes { id handle title descriptionHtml seo { title description }
    media(first: 15) { nodes { ... on MediaImage { id alt } } }
    metafields(first: 30, namespace: "hogariva") { nodes { key value } } }
  pageInfo { hasNextPage endCursor } } }"""
PONER = "mutation($p: ProductUpdateInput!) { productUpdate(product: $p) { userErrors { message } } }"
ALT = "mutation($f: [FileUpdateInput!]!) { fileUpdate(files: $f) { userErrors { message } } }"


def cortar(t, n):
    t = re.sub(r"\s+", " ", str(t or "")).strip()
    if len(t) <= n:
        return t
    return t[:n + 1].rsplit(" ", 1)[0].rstrip(" ,.;:-–&(")


def titulo(t):
    return cortar(re.sub(r"\s*\([^)]*\)\s*$", "", str(t)) if len(str(t)) > 60 else t, 60)


def descripcion(h):
    """Frase principal + los beneficios que quepan enteros, hasta 155 letras."""
    from trabajador import coherencia
    m = re.search(r"<p>\s*<strong>(.*?)</strong>\s*</p>", str(h or ""), re.S)
    partes = [re.sub(r"<[^>]+>", "", m.group(1))] if m else []
    partes += coherencia.bullets_de(h or "")
    out = ""
    for p in partes:
        p = re.sub(r"\s+", " ", html.unescape(p)).strip().rstrip(".")
        if p and len(out) + len(p) + 2 <= 155:
            out = (out + " " + p + ".").strip()
    return out


def correr(db, gql=None, tok=None):
    if gql is None:
        from trabajador import finanzas
        gql, tok = finanzas.gql, tok or finanzas.token()
    db.execute(SQL)
    mios = {h: (t, d) for h, t, d in db.execute("SELECT handle, titulo, descripcion FROM bm.seo_usa").fetchall()}
    r, cur = {"seo": 0, "fotos": 0, "errores": 0}, None
    for _ in range(20):
        o = gql(tok, DATOS, {"c": cur}) or {}
        ps = (o.get("data", o) or {}).get("products") or {}
        for n in ps.get("nodes") or []:
            if not any(m["key"] == "mercado" and m["value"] == "US" for m in (n.get("metafields") or {}).get("nodes") or []):
                continue
            ya, mio = n.get("seo") or {}, mios.get(n["handle"], (None, None))
            quiero = {"title": titulo(n["title"]), "description": descripcion(n.get("descriptionHtml"))}
            # solo lo vacío o lo que pusimos nosotros y ya cambió
            pone = {k: v for (k, v), m in zip(quiero.items(), mio) if v and v != ya.get(k) and (not ya.get(k) or ya.get(k) == m)}
            if pone:
                x = gql(tok, PONER, {"p": {"id": n["id"], "seo": pone}}) or {}
                if ((x.get("data", x) or {}).get("productUpdate") or {}).get("userErrors"):
                    r["errores"] += 1
                else:
                    r["seo"] += 1
                    db.execute("INSERT INTO bm.seo_usa (handle, titulo, descripcion) VALUES (%s,%s,%s) ON CONFLICT (handle) DO UPDATE SET "
                               "titulo=EXCLUDED.titulo, descripcion=EXCLUDED.descripcion, actualizado=now()",
                               (n["handle"], pone.get("title", mio[0]), pone.get("description", mio[1])))
            fotos = [{"id": m["id"], "alt": cortar(n["title"], 110) + (f", view {i}" if i > 1 else "")}
                     for i, m in enumerate((n.get("media") or {}).get("nodes") or [], 1) if m and m.get("id") and not (m.get("alt") or "").strip()]
            if fotos:
                x = gql(tok, ALT, {"f": fotos}) or {}
                if ((x.get("data", x) or {}).get("fileUpdate") or {}).get("userErrors"):
                    r["errores"] += 1
                else:
                    r["fotos"] += len(fotos)
        if not (ps.get("pageInfo") or {}).get("hasNextPage"):
            break
        cur = ps["pageInfo"]["endCursor"]
    return r
