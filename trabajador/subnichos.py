"""Subnichos dinámicos (Luis, 11/12-dic): cada producto validado se clasifica solo en su subnicho y la tienda se ordena.

- Los subnichos son las colecciones de la tienda que se llenan por UNA etiqueta (Baño = etiqueta "baño", Cocina,
  Limpieza...). La IA (gratis) pone cada producto activo nuevo en uno de ellos; si ninguno sirve crea uno nuevo
  (colección automática por etiqueta, publicada en la tienda y en Instagram/Facebook).
- Menú principal: un "Categorías" con los subnichos que tienen productos. El resto del menú no se toca.
- Destacadas de Instagram: cada mañana un aviso por Telegram con las historias del día anterior y la destacada
  (subnicho) donde va cada una. La API de Instagram no permite armar destacadas: se agregan a mano (2 toques).
Nunca cambia precios, estados ni otra cosa del producto: solo agrega una etiqueta y el metafield hogariva.subnicho.
"""
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

# Colecciones de la tienda que NO son subnichos (son de ventas, envío o portada)
NO_SUBNICHO = {"frontpage", "lo-mas-vendido", "novedades", "combos-con-regalo", "llega-rapido", "regalos-para-la-casa",
               "ahorra-tiempo", "para-espacios-pequenos", "muebles-hogariva"}
PUBLICACIONES = ["224648462499", "225599914147"]  # Tienda online y Facebook/Instagram
POR_VUELTA = 10

PROMPT = """Clasifica productos de Hogariva, tienda de productos para el hogar (clientas: mujeres de 30+ años).
Subnichos que ya existen: {existentes}.
Para cada producto elige UNO de los subnichos existentes (escríbelo igual). Solo si de verdad ninguno sirve
(es de otro espacio o uso de la casa), propone uno nuevo: 1 o 2 palabras en español, con mayúscula inicial,
como un espacio o uso de la casa ("Mascotas", "Iluminación", "Jardín"). Nunca subnichos de marketing.
Productos:
{productos}
Responde SOLO JSON: {{"clasificacion": [{{"n": número, "subnicho": "nombre"}}]}}"""


def sin_tildes(t):
    return "".join(c for c in unicodedata.normalize("NFKD", str(t or "")) if not unicodedata.combining(c)).lower().strip()


def etiqueta(nombre):
    return str(nombre or "").strip().lower()


def handle(nombre):
    return re.sub(r"[^a-z0-9]+", "-", sin_tildes(nombre)).strip("-")


def subnichos_de(colecciones):
    """{etiqueta: {id, titulo, handle}} de las colecciones que se llenan por una sola etiqueta."""
    out = {}
    for c in colecciones:
        if c.get("handle") in NO_SUBNICHO or str(c.get("handle", "")).startswith("envio-"):
            continue
        tags = []
        for s in c.get("sources") or []:
            for cond in ((s.get("inclusion") or {}).get("conditions") or []):
                tags += cond.get("values") or []
        if len(tags) == 1:
            out[etiqueta(tags[0])] = {"id": c["id"], "titulo": c["title"], "handle": c["handle"]}
    return out


def elegir(respuesta, productos, subn):
    """[(producto, título del subnicho, es_nuevo)] desde la respuesta de la IA. Lo dudoso se salta (otra vuelta)."""
    por_nombre = {sin_tildes(v["titulo"]): v["titulo"] for v in subn.values()}
    out = []
    for x in (respuesta or {}).get("clasificacion") or []:
        try:
            p = productos[int(x["n"]) - 1]
        except (KeyError, ValueError, IndexError, TypeError):
            continue
        nombre = str(x.get("subnicho") or "").strip()
        if not nombre or len(nombre) > 24 or len(nombre.split()) > 3:
            continue
        exist = por_nombre.get(sin_tildes(nombre))
        out.append((p, exist or nombre[:1].upper() + nombre[1:], exist is None))
    return out


def menu_con_categorias(items, subn_con_productos):
    """Ítems del menú principal con "Categorías" al día; los demás ítems quedan exactamente igual."""
    def limpio(i):
        d = {"title": i["title"], "type": i["type"]}
        for k in ("id", "url", "resourceId", "tags"):
            if i.get(k):
                d[k] = i[k]
        if i.get("items"):
            d["items"] = [limpio(x) for x in i["items"]]
        return d
    hijos = [{"title": s["titulo"], "type": "COLLECTION", "resourceId": s["id"]}
             for s in sorted(subn_con_productos, key=lambda s: s["titulo"])]
    out, puesto = [], False
    for i in items:
        if i["title"] == "Categorías":
            if hijos:
                out.append({**{k: v for k, v in limpio(i).items() if k != "items"}, "items": hijos})
            puesto = True
            continue
        out.append(limpio(i))
    if hijos and not puesto:  # justo después de "Catálogo" (o al final)
        pos = next((n + 1 for n, i in enumerate(out) if i["type"] == "CATALOG"), len(out))
        out.insert(pos, {"title": "Categorías", "type": "COLLECTIONS", "url": "/collections", "items": hijos})
    return out


def _firma(items):
    return json.dumps([(i["title"], [(h["title"], h.get("resourceId")) for h in i.get("items") or []]) for i in items])


Q_COLECCIONES = """{ collections(first: 100) { nodes { id title handle productsCount { count }
  sources { ... on CollectionConditionsSource { inclusion { conditions {
    ... on CollectionSourceInclusionConditionProductTag { values } } } } } } } }"""
Q_PRODUCTOS = """query($c: String) { products(first: 100, after: $c, query: "status:active") {
  pageInfo { hasNextPage endCursor } nodes { id title tags sub: metafield(namespace: "hogariva", key: "subnicho") { value } } } }"""


def productos_activos(gql, tok):
    out, cur = [], None
    while True:
        d = (gql(tok, Q_PRODUCTOS, {"c": cur}) or {}).get("products") or {}
        out += d.get("nodes") or []
        if not (d.get("pageInfo") or {}).get("hasNextPage"):
            return out
        cur = d["pageInfo"]["endCursor"]


def crear_subnicho(gql, tok, titulo):
    tag = etiqueta(titulo)
    r = gql(tok, "mutation($c: CollectionCreateInput!) { collectionCreate(collection: $c) { collection { id title handle } "
                 "userErrors { message } } }",
            {"c": {"title": titulo, "handle": handle(titulo), "sortOrder": "BEST_SELLING",
                   "sources": [{"source": {"title": titulo, "inclusion": {"matchType": "ALL", "conditions": [
                       {"productTag": {"matchType": "ALL", "relation": "TAGGED_WITH", "values": [tag]}}]}}}]}}) or {}
    c = (r.get("collectionCreate") or {}).get("collection")
    if not c:
        raise RuntimeError("no pude crear la colección: " + str((r.get("collectionCreate") or {}).get("userErrors"))[:120])
    gql(tok, "mutation($id: ID!, $p: [PublicationInput!]!) { publishablePublish(id: $id, input: $p) { userErrors { message } } }",
        {"id": c["id"], "p": [{"publicationId": f"gid://shopify/Publication/{x}"} for x in PUBLICACIONES]})
    return tag, {"id": c["id"], "titulo": c["title"], "handle": c["handle"]}


def clasificar():
    from trabajador import avisar, finanzas
    import ia
    tok = finanzas.token()
    gql = finanzas.gql
    subn = subnichos_de(((gql(tok, Q_COLECCIONES, {}) or {}).get("collections") or {}).get("nodes") or [])
    prods = productos_activos(gql, tok)
    por_tag = {t: s for t, s in subn.items()}
    sin = [p for p in prods if not ((p.get("sub") or {}).get("value")) and not any(etiqueta(t) in por_tag for t in p["tags"])][:POR_VUELTA]
    nuevos, puestos = [], []
    if sin:
        lista = "\n".join(f"{n}. {p['title']}" for n, p in enumerate(sin, 1))
        resp = ia.texto(PROMPT.format(existentes=", ".join(s["titulo"] for s in subn.values()) or "ninguno", productos=lista))
        tag_de = {v["titulo"]: t for t, v in subn.items()}  # la etiqueta REAL de cada colección (Sala y comedor = "sala")
        for p, titulo, es_nuevo in elegir(resp, sin, subn):
            tag = tag_de.get(titulo) or etiqueta(titulo)
            if es_nuevo and tag not in por_tag:
                tag, s = crear_subnicho(gql, tok, titulo)
                por_tag[tag] = s
                nuevos.append(titulo)
            gql(tok, "mutation($id: ID!, $t: [String!]!) { tagsAdd(id: $id, tags: $t) { userErrors { message } } }",
                {"id": p["id"], "t": [tag]})
            gql(tok, "mutation($m: [MetafieldsSetInput!]!) { metafieldsSet(metafields: $m) { userErrors { message } } }",
                {"m": [{"ownerId": p["id"], "namespace": "hogariva", "key": "subnicho", "type": "single_line_text_field",
                        "value": por_tag[tag]["titulo"]}]})
            p["tags"] = p["tags"] + [tag]
            puestos.append(f"• {p['title'][:60]} → {por_tag[tag]['titulo']}")
    # Menú: Categorías con los subnichos que tienen productos activos
    con = {t for p in prods for t in map(etiqueta, p["tags"]) if t in por_tag}
    # 15-dic: la app de Shopify no tiene el permiso de menús (read/write_online_store_navigation) y la tarea entera
    # fallaba ~200 veces: sin permiso se clasifica igual y solo se salta el menú
    try:
        menus = ((gql(tok, "{ menus(first: 10) { nodes { id handle title items { id title type url resourceId tags "
                           "items { id title type url resourceId tags } } } } }", {}) or {}).get("menus") or {}).get("nodes") or []
    except RuntimeError as e:
        if "ACCESS_DENIED" not in str(e):
            raise
        print("sin permiso de menús en Shopify: se clasifica sin tocar el menú", flush=True)
        menus = []
    principal = next((m for m in menus if m["handle"] == "main-menu"), None)
    menu_cambio = False
    if principal:
        nuevo = menu_con_categorias(principal["items"], [por_tag[t] for t in con])
        if _firma(nuevo) != _firma(principal["items"]):
            r = gql(tok, "mutation($id: ID!, $t: String!, $i: [MenuItemUpdateInput!]!) { menuUpdate(id: $id, title: $t, items: $i) "
                         "{ userErrors { message } } }", {"id": principal["id"], "t": principal["title"], "i": nuevo}) or {}
            err = (r.get("menuUpdate") or {}).get("userErrors") or []
            menu_cambio = not err
            if err:
                puestos.append("⚠ No pude actualizar el menú: " + err[0]["message"])
    if puestos or nuevos:
        avisar.enviar("🗂 Subnichos de la tienda\n" + ("\n".join(puestos) if puestos else "")
                      + (f"\n\nNuevos subnichos (colección creada y publicada): {', '.join(nuevos)}" if nuevos else "")
                      + ("\nEl menú \"Categorías\" de la tienda quedó al día." if menu_cambio else ""))
    return {"clasificados": len(puestos), "nuevos": nuevos, "menu": menu_cambio}


def destacadas(medios=None, ahora=None):
    """Aviso diario: historias del día anterior y la destacada donde va cada una."""
    from trabajador import avisar, finanzas
    ahora = ahora or time.time()
    medios = Path(medios or os.environ.get("MEDIOS_DIR", "/medios"))
    piezas = []
    for m in medios.glob("*/manifiesto.json"):
        try:
            man = json.loads(m.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        h = ((man.get("publicaciones") or {}).get("historia") or {})
        listo = m.parent.joinpath("reel.mp4").exists() and ahora - m.parent.joinpath("reel.mp4").stat().st_mtime < 86400
        if (h.get("estado") == "publicado") or (listo and not h):
            piezas.append((man.get("producto") or m.parent.name, h.get("estado") == "publicado"))
    if not piezas:
        return {"nota": "sin historias nuevas"}
    tok = finanzas.token()
    prods = productos_activos(finanzas.gql, tok)
    sub = {sin_tildes(p["title"]): (p.get("sub") or {}).get("value") for p in prods}
    lineas = []
    for nombre, publicada in piezas:
        s = sub.get(sin_tildes(nombre)) or next((v for k, v in sub.items() if v and (k in sin_tildes(nombre) or sin_tildes(nombre) in k)), None)
        lineas.append(f"• {nombre[:60]} → destacada «{s or 'sin subnicho todavía'}»" + ("" if publicada else " (súbela primero como historia)"))
    avisar.enviar("⭐ Destacadas de hoy: agrega cada historia a su destacada (en la historia: Destacar → elige la destacada)\n"
                  + "\n".join(lineas))
    return {"historias": len(piezas)}


def main():
    r = destacadas() if os.environ.get("TIPO_TAREA") == "destacadas" else clasificar()
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
