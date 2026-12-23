"""Historias: el video y, enseguida, las mejores fotos del MISMO producto (23-dic, Luis: "las que publica son las de otros
productos y eso enreda todo; las historias son para ponerlas en destacadas y por secciones, que se vea como en la tienda").

- El VIDEO de cada reel sale como historia justo después del reel (contenido/publicar.py).
- Cuando ya salió, este trabajo publica detrás las tarjetas de ESE producto, en orden:
    1. foto principal con nombre y precio de hoy;  2. otra foto buena con una medida o un beneficio real;
    3. qué trae la caja.
  Si el producto ya tuvo su juego completo hace menos de DIAS_JUEGO, salen solo 2: precio y una nueva (una duda
  respondida, u otra foto). Nunca se mezcla otro producto.
- Las fotos las elige el mismo juez de Pinterest (IA gratis; cada foto se mira una sola vez).
- Cada tarjeta lleva arriba su SECCIÓN (Kitchen, Storage…): la misma de la destacada donde va.
- Instagram no deja crear destacadas desde afuera: cada mañana llega a Telegram la lista de qué historia va en cuál.
Costo: 0.
"""
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))
sys.path.insert(0, str(RAIZ / "contenido"))

NY = "America/New_York"
DIAS_JUEGO = 14
HORAS_VALIDO = 5   # si el reel salió hace más, ya no: sus fotos quedarían detrás de otro producto
ESPERA_MIN = 45    # si el video no pudo salir como historia, las fotos no lo esperan más de esto
INTENTOS = 3
SQL = """CREATE TABLE IF NOT EXISTS bm.historias_reel (
  carpeta text NOT NULL, n int NOT NULL, handle text NOT NULL, titulo text, seccion text NOT NULL, tipo text NOT NULL,
  foto text, imagen text NOT NULL, resultado jsonb NOT NULL DEFAULT '{}', intentos int NOT NULL DEFAULT 0,
  completa boolean NOT NULL DEFAULT false, creado timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (carpeta, n))"""

# Subnicho de la tienda → sección del perfil (destacada). Pocas y claras: una destacada con un solo producto se ve vacía.
SECCIONES = {"cocina": "Kitchen", "organizacion": "Storage", "bano": "Clean & Bath", "limpieza": "Clean & Bath",
             "lavanderia": "Clean & Bath", "sala y comedor": "Living", "dormitorio": "Living", "iluminacion": "Living",
             "exterior": "Outdoor", "mascotas": "Pets"}
ORDEN = ["Kitchen", "Storage", "Clean & Bath", "Living", "Outdoor", "Pets", "More finds"]

DATOS = """query($c: String) { products(first: 50, after: $c, query: "status:active") {
  nodes { handle title descriptionHtml media(first: 12) { nodes { ... on MediaImage { image { url } } } }
    variants(first: 3) { nodes { title price availableForSale } }
    metafields(first: 50, namespace: "hogariva") { nodes { key value } } }
  pageInfo { hasNextPage endCursor } } }"""


def seccion(subnicho):
    from trabajador.semana import sin_tildes
    return SECCIONES.get(sin_tildes(subnicho).strip(), "More finds")


def productos(gql, tok):
    """{handle: datos} de lo que se puede comprar ahora: nunca se anuncia otra cosa."""
    import html
    from trabajador import coherencia
    out, cur = {}, None
    for _ in range(10):
        d = gql(tok, DATOS, {"c": cur}) or {}
        d = d.get("data", d)
        for n in d["products"]["nodes"]:
            mf = {m["key"]: m["value"] for m in (n.get("metafields") or {}).get("nodes") or []}
            vs = (n.get("variants") or {}).get("nodes") or []
            fotos = [((m or {}).get("image") or {}).get("url") for m in (n.get("media") or {}).get("nodes") or []]
            fotos = [f for f in fotos if f]
            if mf.get("mercado") != "US" or not fotos or not vs or not vs[0].get("availableForSale"):
                continue
            try:
                caja = json.loads(mf.get("caja") or "{}")
            except ValueError:
                caja = {}
            out[n["handle"]] = {
                "handle": n["handle"], "titulo": n["title"], "fotos": fotos, "buy1": float(vs[0]["price"]),
                "buy2": float(vs[1]["price"]) if len(vs) > 1 and vs[1].get("availableForSale") else None,
                "us": mf.get("origen_envio", "US") == "US", "seccion": seccion(mf.get("subnicho")), "medidas": mf.get("medidas") or "",
                "caja": caja if isinstance(caja, dict) else {},
                "bullets": [html.unescape(b) for b in coherencia.bullets_de(n.get("descriptionHtml") or "")]}
        if not d["products"]["pageInfo"]["hasNextPage"]:
            break
        cur = d["products"]["pageInfo"]["endCursor"]
    return out


def _fecha(x):
    try:
        return dt.datetime.strptime(str(x), "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        return None


def reels(medios, ahora):
    """[(fecha, carpeta, handle, título)] de los reels recién publicados cuyo video ya salió como historia (o ya no saldrá)."""
    out = []
    for m in Path(medios).glob("*/manifiesto.json"):
        try:
            man = json.loads(m.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        pubs = man.get("publicaciones") or {}
        fs = [_fecha((pubs.get(f"usa_{x}") or {}).get("fecha")) for x in "AB" if (pubs.get(f"usa_{x}") or {}).get("estado") == "publicado"]
        fs = [f for f in fs if f]
        if not fs or ahora - min(fs) > dt.timedelta(hours=HORAS_VALIDO):
            continue
        # el video primero: sus fotos van detrás
        falta = [x for x in "AB" if (pubs.get(f"usa_{x}") or {}).get("estado") == "publicado"
                 and (pubs.get(f"usa_{x}_historia") or {}).get("estado") != "publicado"
                 and int((pubs.get(f"usa_{x}_historia") or {}).get("intentos") or 0) < 3]
        if falta and ahora - max(fs) < dt.timedelta(minutes=ESPERA_MIN):
            continue
        try:
            link = json.loads((m.parent / "textos.json").read_text(encoding="utf-8")).get("link") or ""
        except (OSError, ValueError):
            link = ""
        h = re.search(r"/products/([^/?#]+)", link)
        out.append((min(fs), m.parent.name, h.group(1) if h else "", man.get("producto") or ""))
    return sorted(out)


def mejores_fotos(db, p, bajar, ver=None):
    """Las aprobadas por el juez, la mejor primero; si no pudo mirarlas o ninguna pasó, las de la tienda en su orden."""
    from trabajador import pinterest
    try:
        db.execute(pinterest.SQL)
        buenas = pinterest.calificar(db, p, bajar, ver) or []
    except Exception as e:
        print("juez de fotos:", str(e)[:160], flush=True)
        buenas = []
    if len(buenas) >= 2:  # solo las bonitas: mejor repetir una buena que mostrar un collage del proveedor
        return buenas
    return buenas + [f for f in p["fotos"] if f not in buenas]


def plan(p, fotos, completo, dudas=(), vueltas=0):
    """[(tipo, foto, dato)] de las tarjetas de ese producto, en orden."""
    datos = ([p["medidas"]] if p["medidas"] else []) + list(p["bullets"])
    out = [("precio", fotos[0], None)]
    if completo:
        if len(fotos) > 1 and datos:
            out.append(("foto", fotos[1], datos[0]))
        if p["caja"].get("si"):
            out.append(("caja", fotos[2 % len(fotos)], p["caja"]))
        return out
    if dudas and vueltas % 2:
        out.append(("duda", fotos[vueltas % len(fotos)], dudas[(vueltas // 2) % len(dudas)]))
    elif len(fotos) > 1 and datos:
        i = 1 + vueltas % (len(fotos) - 1)
        out.append(("foto", fotos[i], datos[vueltas % len(datos)]))
    return out


def dibujar(p, tipo, foto, dato):
    import tarjeta_historia as t
    if tipo == "foto":
        return t.crear_foto(p["titulo"], foto, dato, p["seccion"])
    if tipo == "caja":
        return t.crear_caja(p["titulo"], foto, dato.get("si") or [], dato.get("no") or [], p["seccion"])
    return t.crear(p["titulo"], foto, p["buy1"], p["buy2"], p["us"], duda=dato if tipo == "duda" else None, seccion=p["seccion"])


def armar(db, carpeta, p, medios, bajar, ver=None, dudas=()):
    """Dibuja y guarda las tarjetas de un reel. Devuelve cuántas."""
    fotos = mejores_fotos(db, p, bajar, ver)
    completo = not db.execute("SELECT 1 FROM bm.historias_reel WHERE handle=%s AND tipo IN ('caja','foto') AND "
                              "creado > now() - make_interval(days => %s) LIMIT 1", (p["handle"], DIAS_JUEGO)).fetchone()
    vueltas = db.execute("SELECT count(DISTINCT carpeta) FROM bm.historias_reel WHERE handle=%s", (p["handle"],)).fetchone()[0]
    (Path(medios) / "historias").mkdir(parents=True, exist_ok=True)
    n = 0
    for tipo, foto, dato in plan(p, fotos, completo, dudas, vueltas):
        b = bajar(foto)
        if not b:
            continue
        try:
            jpg = dibujar(p, tipo, b, dato)
        except Exception as e:
            print("tarjeta", p["handle"], tipo, str(e)[:160], flush=True)
            continue
        n += 1
        nombre = f"historias/{carpeta}-{n}.jpg"
        (Path(medios) / nombre).write_bytes(jpg)
        db.execute("INSERT INTO bm.historias_reel (carpeta, n, handle, titulo, seccion, tipo, foto, imagen) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
                   "ON CONFLICT DO NOTHING", (carpeta, n, p["handle"], p["titulo"], p["seccion"], tipo, foto, nombre))
    return n


def enviar_pendientes(db, carpeta, publicar, destinos):
    """Publica en orden lo que falta de un reel. Si una falla, espera a la próxima vuelta: así no salen desordenadas."""
    base = os.environ.get("MEDIOS_URL", "").rstrip("/")
    hechas = 0
    for n, imagen, res, intentos in db.execute("SELECT n, imagen, resultado, intentos FROM bm.historias_reel WHERE carpeta=%s AND NOT completa "
                                               "AND intentos < %s ORDER BY n", (carpeta, INTENTOS)).fetchall():
        res = dict(res if isinstance(res, dict) else json.loads(res or "{}"))
        mal = False
        for letra, (red, cid) in destinos.items():
            if (res.get(red) or {}).get("ok"):
                continue
            try:
                r = publicar(red, cid, f"{base}/{imagen}", "", historia=True, clave=f"{carpeta}:foto{n}:{letra}", tipo="image")
                res[red] = {**(r if isinstance(r, dict) else {}), "ok": True}
            except Exception as e:
                res[red], mal = {"error": str(e)[:200]}, True
        db.execute("UPDATE bm.historias_reel SET resultado=%s, intentos=intentos+1, completa=%s WHERE carpeta=%s AND n=%s",
                   (json.dumps(res, default=str), not mal, carpeta, n))
        if mal and intentos + 1 < INTENTOS:
            break
        hechas += not mal
    return hechas


def correr(db, ahora=None, gql=None, tok=None, publicar=None, bajar=None, medios=None, ver=None):
    db.execute(SQL)
    ahora = ahora or dt.datetime.now(dt.timezone.utc)
    medios = Path(medios or os.environ.get("MEDIOS_DIR", "/medios"))
    if not os.environ.get("MEDIOS_URL"):
        return {"nota": "falta MEDIOS_URL"}
    lista = reels(medios, ahora)
    if not lista:
        return {"nota": "sin videos nuevos"}
    import publicar as pub
    destinos = {x: d for x in "AB" for d in [pub.cuenta_usa(x)] if d}
    if not destinos:
        return {"nota": "sin cuentas configuradas"}
    if publicar is None:
        import zernio
        publicar = zernio.publicar
    if bajar is None:
        import ia
        bajar = ia.bajar_imagen
    ya = {c for (c,) in db.execute("SELECT DISTINCT carpeta FROM bm.historias_reel").fetchall()}
    # solo el más nuevo: si se atrasó uno, sus fotos ya quedarían detrás del video de otro producto
    _, carpeta, handle, nombre = lista[-1]
    if carpeta not in ya:
        if gql is None:
            from trabajador import finanzas
            gql, tok = finanzas.gql, tok or finanzas.token()
        ps = productos(gql, tok)
        p = ps.get(handle) or next((x for x in ps.values() if nombre and x["titulo"].lower() == nombre.lower()), None)
        if not p:
            return {"nota": f"«{nombre}» no está a la venta: sin fotos"}
        try:
            from trabajador import escucha_usa
            clave = db.execute("SELECT producto FROM bm.usa_productos WHERE handle=%s", (p["handle"],)).fetchone()
            dudas = escucha_usa.dudas(escucha_usa.leer(db).get(clave[0])) if clave else []
        except Exception:
            dudas = []
        if not armar(db, carpeta, p, medios, bajar, ver, dudas):
            return {"nota": f"no pude armar las fotos de «{p['titulo']}»"}
    n = enviar_pendientes(db, carpeta, publicar, destinos)
    return {"nota": f"{n} fotos de «{nombre}» detrás de su video" if n else "al día", "publicadas": n}


def aviso_destacadas(db, ahora=None):
    """Texto de la mañana: qué producto de ayer va en qué destacada, o '' si no hubo."""
    from zoneinfo import ZoneInfo
    db.execute(SQL)
    filas = db.execute("SELECT seccion, titulo, count(*), min(creado) FROM bm.historias_reel WHERE completa AND creado > now() - "
                       "interval '24 hours' GROUP BY seccion, titulo, carpeta ORDER BY min(creado)").fetchall()
    if not filas:
        return ""
    por = {}
    for s, t, n, f in filas:
        h = f.astimezone(ZoneInfo(NY))
        por.setdefault(s, []).append(f"   • {t[:55]}: el video y sus {n} fotos ({h:%I:%M %p})".replace("(0", "("))
    txt = "\n".join(f"{s}\n" + "\n".join(por[s]) for s in sorted(por, key=lambda s: ORDEN.index(s) if s in ORDEN else 99))
    return ("⭐ Destacadas: dónde va cada historia de ayer\n\n" + txt + "\n\nEn Instagram: tu perfil → mantén presionada la destacada → "
            "Editar → Historias → marca esas y listo. La sección también está escrita arriba en cada foto.")


def main():
    from trabajador import cola
    with cola.conectar() as db:
        r = correr(db)
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
