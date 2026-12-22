"""Pinterest automático (22-dic, Luis: "perfecto, agreguémoslo").

Pinterest lee una lista RSS y crea los pines solo (hasta 24 h después), sin pedir permiso para su API: solo cuenta de
empresa y verificar la página. Aquí se arma esa lista:
  - POR_DIA pines nuevos al día, de productos que se pueden comprar AHORA, con fotos reales de su página;
  - una lista por tablero (cocina, clóset, limpieza y baño, sala y decoración);
  - título como lo buscaría ella ("Small Closet Organizer Ideas") y descripción solo con datos de la página;
  - nunca la misma foto con el mismo título; rota: primero el producto con menos pines.
Las ventas que llegan de Pinterest se cuentan por el origen del pedido en Shopify. Los clics se ven en Pinterest.
IA: solo gratis. Costo: 0.
"""
import datetime as dt
import html
import json
import os
import re
import sys
from email.utils import format_datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))
sys.path.insert(0, str(RAIZ / "contenido"))

POR_DIA = int(os.environ.get("PINES_DIA", "6"))
MAX_LISTA = 30  # lo que ve Pinterest de una vez: al conectarla no salen cientos de golpe
SQL = """CREATE TABLE IF NOT EXISTS bm.pines (
  id bigserial PRIMARY KEY, marca text NOT NULL, handle text NOT NULL, foto text NOT NULL, tablero text NOT NULL,
  titulo text NOT NULL, descripcion text NOT NULL, imagen text NOT NULL, link text NOT NULL,
  creado timestamptz NOT NULL DEFAULT now(), UNIQUE (marca, handle, foto, titulo));
CREATE TABLE IF NOT EXISTS bm.pinterest_ventas (
  uno int PRIMARY KEY DEFAULT 1, pedidos int, ingresos numeric, medido timestamptz NOT NULL DEFAULT now());"""

TABLEROS = {"kitchen": "Kitchen & Pantry Organization", "closet": "Closet & Small Space Storage",
            "cleaning": "Cleaning, Laundry & Bathroom", "living": "Living Room, Entryway & Patio"}
DE_QUE = [("cleaning", r"toilet|scrub|mop|laundry|washing|pet hair|bathroom|shower|clean|vacuum|lint"),
          ("kitchen", r"kitchen|pantry|paper towel|dish|soap|spice|sink|fridge|food|knife|storage cart|rolling"),
          ("closet", r"closet|dresser|drawer|\bshelf\b|hanger|over-the-door|wardrobe|clothes"),
          ("living", r".")]
# cómo se busca en Pinterest según el producto; {x} no se usa para prometer nada
TITULOS = [(r"rolling.*cart|cart", ["Small Kitchen Storage Ideas", "Pantry Organization for Small Spaces", "Narrow Rolling Cart Ideas"]),
           (r"paper towel", ["Under Cabinet Paper Towel Holder Ideas", "Kitchen Counter Decluttering Ideas"]),
           (r"soap|dish", ["Kitchen Sink Organization Ideas", "Tidy Kitchen Sink Setup"]),
           (r"closet|\bshelf\b", ["Small Closet Organization Ideas", "Closet Shelf Ideas for Renters"]),
           (r"dresser|drawer", ["Small Bedroom Storage Ideas", "Bedroom Organization for Small Spaces"]),
           (r"bookshelf", ["Narrow Bookshelf Ideas for Small Spaces", "Corner Bookshelf Styling Ideas"]),
           (r"ottoman|bench", ["Hidden Storage Ideas for Small Living Rooms", "Storage Ottoman Ideas"]),
           (r"deck box|patio", ["Patio Storage Ideas", "Backyard Organization Ideas"]),
           (r"olive|artificial|faux", ["Faux Olive Tree Decor Ideas", "Low Maintenance Living Room Greenery"]),
           (r"over-the-door|basket", ["Over the Door Storage Ideas", "Small Entryway Organization Ideas"]),
           (r"shoe", ["Washing Sneakers at Home", "Laundry Room Essentials"]),
           (r"toilet", ["Bathroom Cleaning Essentials", "Toilet Cleaning Tools"]),
           (r"scrub|mop|floor", ["Bathroom Tile Cleaning Tools", "Floor Cleaning Routine Ideas"]),
           (r"pet hair", ["Pet Hair Cleaning Ideas", "Pet Owner Cleaning Essentials"])]
PROHIBIDO = re.compile(r"\b(best|#1|guarantee\w*|free|sale|discount|% off|cheap\w*|lifetime|waterproof|never|always|miracle|"
                       r"viral|amazon|tiktok|perfect|safe|non.?toxic|instantly|forever|reviews?|customers? love)\b|[$%]", re.I)

DATOS = """query($c: String) { products(first: 50, after: $c, query: "status:active") {
  nodes { handle title descriptionHtml media(first: 12) { nodes { ... on MediaImage { image { url } } } }
    variants(first: 1) { nodes { availableForSale } }
    metafields(first: 30, namespace: "hogariva") { nodes { key value } } }
  pageInfo { hasNextPage endCursor } } }"""
PEDIDOS = """query($c: String) { orders(first: 100, after: $c, query: "created_at:>=-60d") {
  nodes { totalPriceSet { shopMoney { amount } } customerJourneySummary { firstVisit { source utmParameters { source } }
    lastVisit { source utmParameters { source } } } } pageInfo { hasNextPage endCursor } } }"""


def marca():
    return os.environ.get("MARCA_NOMBRE") or "Hogariva"


def tienda():
    return (os.environ.get("TIENDA_URL") or "https://hogariva.shop").rstrip("/")


def tablero(titulo):
    return next(k for k, p in DE_QUE if re.search(p, titulo, re.I))


def titulos_de(titulo):
    return next((ts for p, ts in TITULOS if re.search(p, titulo, re.I)), [" ".join(re.split(r"[,(|]", titulo)[0].split()[:7]) + " Ideas"])


def productos(gql, tok):
    """Solo los que se pueden comprar ahora mismo."""
    from trabajador import coherencia
    out, cur = [], None
    for _ in range(10):
        d = gql(tok, DATOS, {"c": cur}) or {}
        d = d.get("data", d)
        for n in d["products"]["nodes"]:
            mf = {m["key"]: m["value"] for m in (n.get("metafields") or {}).get("nodes") or []}
            vs = (n.get("variants") or {}).get("nodes") or []
            fotos = [((m or {}).get("image") or {}).get("url") for m in (n.get("media") or {}).get("nodes") or []]
            fotos = [f for f in fotos if f]
            if mf.get("mercado") != "US" or not vs or not vs[0].get("availableForSale") or not fotos:
                continue
            out.append({"handle": n["handle"], "titulo": n["title"], "fotos": fotos,
                        "bullets": [html.unescape(b) for b in coherencia.bullets_de(n.get("descriptionHtml") or "")]})
        if not d["products"]["pageInfo"]["hasNextPage"]:
            break
        cur = d["products"]["pageInfo"]["endCursor"]
    return out


def respaldo(p, titulo):
    return (f"{titulo}. {p['titulo']}: " + ". ".join(b.rstrip(".") for b in p["bullets"][:3]) + ".")[:480]


PROMPT = """Write one Pinterest pin description for American women 30-55 looking for ideas for their home.
Pin title: "{t}". Product: "{p}".
FACTS (use ONLY these, add nothing):
{b}
1-2 natural sentences, 120 to 300 characters, American English, include the words people would search. No hashtags, no
emojis, no prices, no superlatives, no promises, no numbers that are not in the facts.
Answer ONLY JSON: {{"descripcion": "..."}}"""


def describir(p, titulo, escribir=None):
    """La IA gratis la escribe natural; si promete algo, trae números que no están o falla, va la hecha con los datos."""
    base = respaldo(p, titulo)
    try:
        if escribir is None:
            import ia
            escribir = lambda x: ia.texto(x, json_mode=True)
        r = escribir(PROMPT.format(t=titulo, p=p["titulo"], b="\n".join("- " + b for b in p["bullets"][:5])))
        if isinstance(r, str):
            import ia
            r = ia.limpiar_json(r)
        t = re.sub(r"\s+", " ", str(r["descripcion"])).strip()
    except Exception:
        return base
    hechos = " ".join([p["titulo"], titulo, *p["bullets"]])
    nuevos = set(re.findall(r"\d+(?:\.\d+)?", t)) - set(re.findall(r"\d+(?:\.\d+)?", hechos))
    malas = {m.group(0).lower() for m in PROHIBIDO.finditer(t)} - {m.group(0).lower() for m in PROHIBIDO.finditer(" ".join(p["bullets"]))}
    return t[:480] if 60 <= len(t) <= 480 and not nuevos and not malas else base


def siguiente(ps, hechos):
    """(producto, foto, título) que falta. hechos = {(handle, foto, título)}. Primero el que tiene menos pines; dentro del
    producto, primero fotos que no han salido."""
    cuenta, veces = {}, {}
    for h, f, _t in hechos:
        cuenta[h] = cuenta.get(h, 0) + 1
        veces[(h, f)] = veces.get((h, f), 0) + 1
    for p in sorted(ps, key=lambda p: (cuenta.get(p["handle"], 0), p["handle"])):
        ts = titulos_de(p["titulo"])
        n = cuenta.get(p["handle"], 0)
        for f in sorted(p["fotos"], key=lambda f: (veces.get((p["handle"], base_foto(f)), 0), p["fotos"].index(f))):
            for k in range(len(ts)):
                t = ts[(n + k) % len(ts)]
                if (p["handle"], base_foto(f), t) not in hechos:
                    return p, f, t
    return None


def base_foto(url):
    return str(url).split("?")[0].rsplit("/", 1)[-1]


def lista(db, clave, medios_url=""):
    """RSS 2.0 del tablero: los últimos MAX_LISTA de la marca de ahora."""
    filas = db.execute("SELECT id, titulo, descripcion, imagen, link, creado FROM bm.pines WHERE tablero=%s AND marca=%s "
                       "ORDER BY id DESC LIMIT %s", (clave, marca(), MAX_LISTA)).fetchall()
    e = lambda x: html.escape(str(x), quote=True)
    items = "".join(
        f"<item><title>{e(t)}</title><link>{e(l)}</link><guid isPermaLink=\"false\">pin-{i}</guid>"
        f"<description>{e(ds)}</description><pubDate>{format_datetime(c)}</pubDate>"
        f"<enclosure url=\"{e(im)}\" type=\"image/jpeg\" length=\"0\"/><media:content url=\"{e(im)}\" medium=\"image\" type=\"image/jpeg\"/></item>"
        for i, t, ds, im, l, c in filas)
    return ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel>'
            f"<title>{e(marca())} - {e(TABLEROS[clave])}</title><link>{e(tienda())}</link>"
            f"<description>{e(TABLEROS[clave])}</description><language>en-us</language>{items}</channel></rss>")


def ventas(db, gql, tok):
    n, total, cur = 0, 0.0, None
    for _ in range(20):
        d = gql(tok, PEDIDOS, {"c": cur}) or {}
        o = (d.get("data", d) or {}).get("orders") or {}
        for x in o.get("nodes") or []:
            j = x.get("customerJourneySummary") or {}
            de = " ".join(str(v.get("source") or "") + " " + str((v.get("utmParameters") or {}).get("source") or "")
                          for v in (j.get("firstVisit") or {}, j.get("lastVisit") or {}))
            if "pinterest" in de.lower():
                n += 1
                total += float(((x.get("totalPriceSet") or {}).get("shopMoney") or {}).get("amount") or 0)
        if not (o.get("pageInfo") or {}).get("hasNextPage"):
            break
        cur = o["pageInfo"]["endCursor"]
    db.execute("INSERT INTO bm.pinterest_ventas (uno, pedidos, ingresos) VALUES (1,%s,%s) ON CONFLICT (uno) DO UPDATE SET "
               "pedidos=EXCLUDED.pedidos, ingresos=EXCLUDED.ingresos, medido=now()", (n, round(total, 2)))
    return n


def resumen(db):
    """Para el panel: pines por tablero, links de las listas y ventas."""
    try:
        por = dict(db.execute("SELECT tablero, count(*) FROM bm.pines WHERE marca=%s GROUP BY 1", (marca(),)).fetchall())
        ult = [{"titulo": t, "imagen": i, "link": l} for t, i, l in db.execute(
            "SELECT titulo, imagen, link FROM bm.pines WHERE marca=%s ORDER BY id DESC LIMIT 8", (marca(),)).fetchall()]
        v = db.execute("SELECT pedidos, ingresos FROM bm.pinterest_ventas").fetchone()
    except Exception:
        return None
    base = os.environ.get("MEDIOS_URL", "").rstrip("/")
    return {"total": sum(por.values()), "ultimos": ult, "pedidos": v[0] if v else None, "ingresos": float(v[1] or 0) if v else 0.0,
            "listas": [{"nombre": n, "pines": por.get(k, 0), "url": f"{base}/pinterest/{k}.xml"} for k, n in TABLEROS.items()]}


def correr(db, gql=None, tok=None, bajar=None, escribir=None, medios=None):
    db.execute(SQL)
    if gql is None:
        from trabajador import finanzas
        gql, tok = finanzas.gql, tok or finanzas.token()
    if bajar is None:
        import ia
        bajar = ia.bajar_imagen
    import pin
    carpeta = Path(medios or os.environ.get("MEDIOS_DIR", "/medios")) / "pinterest"
    carpeta.mkdir(parents=True, exist_ok=True)
    base = os.environ.get("MEDIOS_URL", "").rstrip("/") + "/pinterest"
    r = {"nuevos": 0}
    hoy = db.execute("SELECT count(*) FROM bm.pines WHERE creado::date = now()::date AND marca=%s", (marca(),)).fetchone()[0]
    if hoy < POR_DIA:
        ps = productos(gql, tok)
        hechos = {tuple(x) for x in db.execute("SELECT handle, foto, titulo FROM bm.pines WHERE marca=%s", (marca(),)).fetchall()}
        malas = set()
        while hoy + r["nuevos"] < POR_DIA:
            s = siguiente([{**p, "fotos": [f for f in p["fotos"] if f not in malas]} for p in ps], hechos)
            if not s:
                break
            p, foto, titulo = s
            b = bajar(foto)
            jpg = pin.crear(titulo, b, marca(), tienda().split("//")[-1], len(hechos)) if b else None
            if not jpg:
                malas.add(foto)
                continue
            nombre = f"{p['handle'][:60]}-{dt.datetime.now(dt.timezone.utc):%Y%m%d%H%M%S%f}.jpg"
            (carpeta / nombre).write_bytes(jpg)
            pid = db.execute("SELECT nextval(pg_get_serial_sequence('bm.pines','id'))").fetchone()[0]
            link = f"{tienda()}/products/{p['handle']}?utm_source=pinterest&utm_medium=organic&utm_campaign=pin{pid}"
            db.execute("INSERT INTO bm.pines (id, marca, handle, foto, tablero, titulo, descripcion, imagen, link) "
                       "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                       (pid, marca(), p["handle"], base_foto(foto), tablero(p["titulo"]), titulo, describir(p, titulo, escribir),
                        f"{base}/{nombre}", link))
            hechos.add((p["handle"], base_foto(foto), titulo))
            r["nuevos"] += 1
    for k in TABLEROS:
        tmp = carpeta / f"{k}.tmp"
        tmp.write_text(lista(db, k), encoding="utf-8")
        tmp.replace(carpeta / f"{k}.xml")
    try:
        r["pedidos"] = ventas(db, gql, tok)
    except Exception as e:
        r["ventas"] = f"no pude leer el origen de los pedidos ({type(e).__name__})"
    return r


def main():
    from trabajador import cola
    import ia
    if "pinterest_solo_gratis" not in ia._SIN_SALDO:  # nunca gasta el saldo de Anthropic
        ia._SIN_SALDO.append("pinterest_solo_gratis")
    with cola.conectar() as db:
        r = correr(db)
        try:  # 22-dic: el SEO de la tienda (Google) va con la misma ronda
            from trabajador import seo_usa
            r["seo"] = seo_usa.correr(db)
        except Exception as e:
            r["seo"] = f"error: {type(e).__name__}: {str(e)[:120]}"
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
