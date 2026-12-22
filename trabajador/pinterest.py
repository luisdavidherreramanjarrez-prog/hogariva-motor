"""Pinterest automático (22-dic, Luis: "perfecto, agreguémoslo").

Pinterest lee una lista RSS y crea los pines solo (hasta 24 h después), sin pedir permiso para su API: solo cuenta de
empresa y verificar la página. Aquí se arma esa lista:
  - POR_DIA pines nuevos al día, de productos que se pueden comprar AHORA, con fotos reales de su página;
  - una lista por tablero (cocina, clóset, limpieza y baño, sala y decoración);
  - título como lo buscaría ella ("Small Closet Organizer Ideas") y descripción solo con datos de la página;
  - solo fotos bonitas: una IA gratis califica cada una y se descartan las que traen textos, flechas o collages;
  - un pin por producto al día; una foto descansa 7 días y vuelve con otro título y otro diseño; rota: primero el producto con menos pines.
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

POR_DIA = int(os.environ.get("PINES_DIA", "5"))
MAX_LISTA = 30  # lo que ve Pinterest de una vez: al conectarla no salen cientos de golpe
SQL = """CREATE TABLE IF NOT EXISTS bm.pines (
  id bigserial PRIMARY KEY, marca text NOT NULL, handle text NOT NULL, foto text NOT NULL, tablero text NOT NULL,
  titulo text NOT NULL, descripcion text NOT NULL, imagen text NOT NULL, link text NOT NULL,
  creado timestamptz NOT NULL DEFAULT now(), UNIQUE (marca, handle, foto, titulo));
ALTER TABLE bm.pines ADD COLUMN IF NOT EXISTS diseno int NOT NULL DEFAULT 0;
ALTER TABLE bm.pines DROP CONSTRAINT IF EXISTS pines_marca_handle_foto_titulo_key;
CREATE UNIQUE INDEX IF NOT EXISTS pines_sin_repetir ON bm.pines (marca, handle, foto, titulo, diseno);
CREATE TABLE IF NOT EXISTS bm.pin_fotos (
  foto text NOT NULL, handle text NOT NULL, nota int NOT NULL, texto boolean NOT NULL, producto_ok boolean NOT NULL,
  visto timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (handle, foto));
CREATE TABLE IF NOT EXISTS bm.pinterest_ventas (
  uno int PRIMARY KEY DEFAULT 1, pedidos int, ingresos numeric, medido timestamptz NOT NULL DEFAULT now());"""

TABLEROS = {"kitchen": "Kitchen & Pantry Organization", "closet": "Closet & Small Space Storage",
            "cleaning": "Cleaning, Laundry & Bathroom", "living": "Living Room, Entryway & Patio"}
DE_QUE = [("cleaning", r"toilet|scrub|mop|laundry|washing|pet hair|bathroom|shower|clean|vacuum|lint"),
          ("kitchen", r"kitchen|pantry|paper towel|dish|soap|spice|sink|fridge|food|knife|storage cart|rolling"),
          ("closet", r"closet|dresser|drawer|\bshelf\b|hanger|over-the-door|wardrobe|clothes"),
          ("living", r".")]
# 22-dic (Luis): "las palabras clave salen de Pinterest Trends". Son búsquedas REALES de Estados Unidos, vistas ese día en
# trends.pinterest.com (las de mascotas no tienen datos allá). Conviene volver a mirarlas cada 3 meses.
# (patrón del producto, [títulos del pin], [otras búsquedas para la descripción])
TITULOS = [
    (r"cart", ["Pantry Organization Ideas", "Rolling Cart Organization", "Rolling Cart Ideas", "Small Space Storage Ideas"],
     ["kitchen organization ideas", "small space organization"]),
    (r"paper towel", ["Kitchen Counter Organization Ideas", "Kitchen Organization Ideas"], ["kitchen counter styling", "kitchen organization"]),
    (r"soap|dish", ["Kitchen Sink Organization", "Kitchen Sink Ideas", "Kitchen Organization Ideas"], ["kitchen counter decor", "kitchen sink organization"]),
    (r"closet|\bshelf\b", ["Closet Organization Ideas", "Closet Organization Ideas for a Small Space", "Small Closet Ideas"],
     ["closet organization", "how to maximize small closet space"]),
    (r"dresser|drawer", ["Dresser Organization Ideas", "Small Bedroom Ideas", "Small Space Storage Ideas"], ["small bedroom decor ideas", "dresser ideas"]),
    (r"bookshelf", ["Bookshelf Ideas", "Bookshelf Styling Ideas", "Bookshelf Decor for Small Spaces"], ["bookshelf organization", "bookshelf aesthetic"]),
    (r"ottoman|bench", ["Storage Ottoman Ideas", "Small Space Living Ideas", "Small Living Room Storage"], ["small space storage ideas", "storage ottoman"]),
    (r"deck box|patio", ["Outdoor Storage Ideas", "Patio Ideas", "Outdoor Toy Storage Ideas"], ["patio decorating ideas", "outdoor storage"]),
    (r"olive|artificial|faux", ["Olive Tree Decor", "Indoor Olive Tree Decor", "Olive Tree Living Room Ideas"], ["entryway decor ideas", "olive tree indoor"]),
    (r"over-the-door|basket", ["Entryway Ideas", "Small Space Organization", "Bathroom Organization Ideas"], ["entryway decor", "small space storage"]),
    (r"shoe", ["How to Clean White Shoes at Home", "Laundry Room Essentials"], ["laundry room ideas", "how to clean white shoes"]),
    (r"toilet", ["Bathroom Cleaning Checklist", "Bathroom Cleaning Tips"], ["bathroom cleaning", "cleaning checklist"]),
    (r"scrub|mop|floor", ["Bathroom Cleaning Hacks", "Cleaning Motivation", "Cleaning Schedule Ideas"], ["bathroom cleaning", "cleaning checklist"]),
    (r"pet hair", ["Pet Hair Cleaning Ideas", "Cleaning Hacks for Pet Owners"], ["cleaning hacks", "cleaning schedule"])]
# "closet/kitchen/pantry/bathroom organization" tienen su pico del año en enero (Trends): de fin de diciembre a mediados
# de febrero salen el doble de pines de esos tableros.
DE_ENERO = {"kitchen", "closet"}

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
    return next((ts for p, ts, _ in TITULOS if re.search(p, titulo, re.I)), [" ".join(re.split(r"[,(|]", titulo)[0].split()[:7]) + " Ideas"])


def busquedas(titulo):
    return next((k for p, _, k in TITULOS if re.search(p, titulo, re.I)), [])


def peso(clave, hoy=None):
    hoy = hoy or dt.date.today()
    temporada = (hoy.month, hoy.day) >= (12, 20) or (hoy.month, hoy.day) <= (2, 15)
    return 2 if temporada and clave in DE_ENERO else 1


# ---------- el juez de fotos ----------
JUEZ = """You choose photos for Pinterest pins aimed at American women who love home decor. The images are numbered in order,
all of the product "{p}". Score how likely each one is to make her stop, save and click (0-10):
9-10 = beautiful, bright, realistic home scene with the product clearly visible; 7-8 = good real-life photo of it in use;
5-6 = clean, sharp product photo on a plain background; 0-4 = collage, split screen, size chart, parts or box, close-up where
you can't tell what it is, dark, blurry, ugly or crowded.
"texto": true if there is ANY added text, arrow, icon, badge, logo or watermark on the photo (print on the product doesn't count).
"producto": true only if the product is clearly visible and matches the name.
Answer ONLY JSON: {{"fotos": [{{"n": 1, "nota": 8, "texto": false, "producto": true}}]}}"""
NOTA_MIN = 6


def calificar(db, p, bajar, ver=None):
    """[fotos que sirven, la mejor primero]. Cada foto se mira UNA vez. None si no se pudo mirar: ese producto espera
    (mejor ningún pin que uno feo)."""
    ya = {f: (n, x, pr) for f, n, x, pr in db.execute(
        "SELECT foto, nota, texto, producto_ok FROM bm.pin_fotos WHERE handle=%s", (p["handle"],)).fetchall()}
    faltan = [f for f in p["fotos"] if base_foto(f) not in ya][:8]
    if faltan:
        if ver is None:
            import ia
            ver = lambda t, b: ia.ver_json(t, b, max_tokens=700)
        imgs = [(f, bajar(f)) for f in faltan]
        imgs = [(f, b) for f, b in imgs if b]
        try:
            r = ver(JUEZ.format(p=p["titulo"]), [b for _, b in imgs]) if imgs else None
            notas = {int(x["n"]): x for x in r["fotos"]}
        except Exception:
            notas = {}
        for i, (f, _b) in enumerate(imgs, 1):
            x = notas.get(i)
            if not x:
                continue
            try:
                v = (max(0, min(10, int(float(x.get("nota") or 0)))), x.get("texto") is not False, x.get("producto") is True)
            except (TypeError, ValueError):
                continue
            ya[base_foto(f)] = v
            db.execute("INSERT INTO bm.pin_fotos (foto, handle, nota, texto, producto_ok) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                       (base_foto(f), p["handle"], *v))
        if not ya:
            return None
    buenas = [f for f in p["fotos"] if base_foto(f) in ya and ya[base_foto(f)][0] >= NOTA_MIN
              and not ya[base_foto(f)][1] and ya[base_foto(f)][2]]
    return sorted(buenas, key=lambda f: -ya[base_foto(f)][0])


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
People search for: {k}. Work one or two of those searches in naturally.
1-2 natural sentences, 120 to 300 characters, American English. No hashtags, no
emojis, no prices, no superlatives, no promises, no numbers that are not in the facts.
Answer ONLY JSON: {{"descripcion": "..."}}"""


def describir(p, titulo, escribir=None):
    """La IA gratis la escribe natural; si promete algo, trae números que no están o falla, va la hecha con los datos."""
    base = respaldo(p, titulo)
    try:
        if escribir is None:
            import ia
            escribir = lambda x: ia.texto(x, json_mode=True)
        r = escribir(PROMPT.format(t=titulo, p=p["titulo"], k="; ".join([titulo.lower(), *busquedas(p["titulo"])]), b="\n".join("- " + b for b in p["bullets"][:5])))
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


DESCANSO = 7  # días antes de volver a usar una foto (con otro título y otro diseño)


def siguiente(ps, hechos):
    """(producto, foto, título, diseño) que toca, o None. hechos = [(handle, foto, título, diseño, hace cuántos días)].
    22-dic (Luis: "no tenemos esa cantidad de fotos"): un pin por producto al día y cada foto descansa 7 días; cuando
    vuelve, cambia el título Y el diseño. Si no hay nada que se vea nuevo, no sale nada (repetir baja el alcance)."""
    import pin
    cuenta, veces, ultima, usados = {}, {}, {}, set()
    for h, f, t, z, dias in hechos:
        cuenta[h] = cuenta.get(h, 0) + 1
        veces[(h, f)] = veces.get((h, f), 0) + 1
        ultima[(h, f)] = min(dias, ultima.get((h, f), 10 ** 6))
        ultima[h] = min(dias, ultima.get(h, 10 ** 6))
        usados.add((h, f, t, z))
    for p in sorted(ps, key=lambda p: (cuenta.get(p["handle"], 0) / peso(tablero(p["titulo"])), p["handle"])):
        h = p["handle"]
        if ultima.get(h, 99) < 1:
            continue
        ts, n = titulos_de(p["titulo"]), cuenta.get(h, 0)
        for f in sorted(p["fotos"], key=lambda f: (veces.get((h, base_foto(f)), 0), p["fotos"].index(f))):
            b = base_foto(f)
            if ultima.get((h, b), 99) < DESCANSO:
                continue
            v = veces.get((h, b), 0)
            for k in range(len(ts) * pin.DISENOS):
                t, z = ts[(n + k) % len(ts)], (v + k // len(ts)) % pin.DISENOS
                if (h, b, t, z) not in usados:
                    return p, f, t, z
    return None


def base_foto(url):
    return str(url).split("?")[0].rsplit("/", 1)[-1]


def lista(db, clave, medios_url=""):
    """RSS 2.0 del tablero: los últimos MAX_LISTA de la marca de ahora."""
    filas = db.execute("SELECT id, titulo, descripcion, imagen, link, creado FROM bm.pines p WHERE tablero=%s AND marca=%s "
                       # 22-dic: los primeros pines salieron con fotos con textos: esos se retiran de la lista
                       "AND NOT EXISTS (SELECT 1 FROM bm.pin_fotos f WHERE f.handle=p.handle AND f.foto=p.foto "
                       "AND (f.texto OR NOT f.producto_ok OR f.nota < 6)) ORDER BY id DESC LIMIT %s", (clave, marca(), MAX_LISTA)).fetchall()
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


def correr(db, gql=None, tok=None, bajar=None, escribir=None, medios=None, ver=None):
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
        ps, sin_foto = [], []
        for p in productos(gql, tok):
            fs = calificar(db, p, bajar, ver)
            if fs:
                ps.append({**p, "fotos": fs})
            else:
                sin_foto.append(p["titulo"] + (" (no pude mirar sus fotos)" if fs is None else ""))
        r["sin_foto_buena"] = sin_foto
        hechos = [tuple(x) for x in db.execute("SELECT handle, foto, titulo, diseno, now()::date - creado::date FROM bm.pines WHERE marca=%s",
                                               (marca(),)).fetchall()]
        malas = set()
        while hoy + r["nuevos"] < POR_DIA:
            s = siguiente([{**p, "fotos": [f for f in p["fotos"] if f not in malas]} for p in ps], hechos)
            if not s:
                break
            p, foto, titulo, diseno = s
            b = bajar(foto)
            jpg = pin.crear(titulo, b, marca(), tienda().split("//")[-1], len(hechos), diseno) if b else None
            if not jpg:
                malas.add(foto)
                continue
            nombre = f"{p['handle'][:60]}-{dt.datetime.now(dt.timezone.utc):%Y%m%d%H%M%S%f}.jpg"
            (carpeta / nombre).write_bytes(jpg)
            pid = db.execute("SELECT nextval(pg_get_serial_sequence('bm.pines','id'))").fetchone()[0]
            link = f"{tienda()}/products/{p['handle']}?utm_source=pinterest&utm_medium=organic&utm_campaign=pin{pid}"
            db.execute("INSERT INTO bm.pines (id, marca, handle, foto, tablero, titulo, descripcion, imagen, link, diseno) "
                       "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                       (pid, marca(), p["handle"], base_foto(foto), tablero(p["titulo"]), titulo, describir(p, titulo, escribir),
                        f"{base}/{nombre}", link, diseno))
            hechos.append((p["handle"], base_foto(foto), titulo, diseno, 0))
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
