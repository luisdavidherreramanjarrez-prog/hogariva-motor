"""22-dic (Luis): qué duda toca cada persona en la página del producto, y qué producto abre desde la página de los videos.

La tienda avisa (navigator.sendBeacon) cinco cosas: "vio" un producto, tocó una "duda", "midio" su espacio, abrió el "3d" y tocó "carrito".
Solo guarda un número al azar por visita, sin nombre, correo, dirección IP ni nada de la persona. Es una entrada pública:
todo se valida y tiene tope, y lo que llegue de más se ignora. Se borra a los 90 días. Costo: 0.
"""
import json
import re
import time

HECHOS = ("vio", "duda", "midio", "3d", "carrito")
DUDAS = ("size", "ship", "box", "trust", "returns", "price", "ready", "")
VIAS = ("emma_ig", "emma_fb", "instagram", "facebook", "pinterest", "buscador", "directo", "correo", "tiktok")
MAX_VISITA, MAX_DIA = 120, 20000
SQL = """CREATE TABLE IF NOT EXISTS toques(id INTEGER PRIMARY KEY, fecha REAL, visita TEXT, hecho TEXT, duda TEXT, producto TEXT, via TEXT,
    origen TEXT, UNIQUE(visita, hecho, duda, producto));
CREATE INDEX IF NOT EXISTS toques_fecha ON toques(fecha);"""


def guardar(db, crudo, ahora=None):
    """True si quedó guardado. Nunca lanza error."""
    ahora = ahora or time.time()
    if not crudo or len(crudo) > 600:
        return False
    try:
        x = json.loads(crudo)
        s, h, d, p, v, o = (x.get(k) for k in ("s", "h", "d", "p", "v", "o"))
    except (ValueError, AttributeError):
        return False
    d, o = d or "", "videos" if o == "videos" else ""
    if not all(isinstance(z, str) for z in (s, h, d, p, v)):
        return False
    if h not in HECHOS or d not in DUDAS or v not in VIAS or not re.fullmatch(r"[a-z0-9]{8,30}", s) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,120}", p):
        return False
    if db.execute("SELECT count(*) FROM toques WHERE visita=?", (s,)).fetchone()[0] >= MAX_VISITA \
            or db.execute("SELECT count(*) FROM toques WHERE fecha>?", (ahora - 86400,)).fetchone()[0] >= MAX_DIA:
        return False
    n = db.execute("INSERT OR IGNORE INTO toques(fecha, visita, hecho, duda, producto, via, origen) VALUES (?,?,?,?,?,?,?)", (ahora, s, h, d, p, v, o)).rowcount
    db.execute("DELETE FROM toques WHERE fecha<?", (ahora - 90 * 86400,))
    db.commit()
    return n > 0


def resumen(db, dias=30, ahora=None):
    """{"visitas", "dudas": {duda: {"personas", "carrito", "productos", "vias"}}, "videos": {producto: personas}}.
    Una persona cuenta una vez por duda. "carrito" = tocó agregar al carrito en el mismo producto después de mirar esa duda."""
    desde = (ahora or time.time()) - dias * 86400
    filas = db.execute("SELECT visita, hecho, duda, producto, via, origen, fecha FROM toques WHERE fecha>? ORDER BY fecha, id", (desde,)).fetchall()
    carro, dudas, vistos, videos = {}, {}, set(), {}
    for s, h, d, p, v, o, f in filas:
        if h == "carrito":
            carro[(s, p)] = f
    for s, h, d, p, v, o, f in filas:
        if h == "vio":
            vistos.add(s)
            if o == "videos":
                videos.setdefault(p, set()).add(s)
        if h == "duda" and d:
            x = dudas.setdefault(d, {"p": set(), "c": set(), "productos": {}, "vias": {}})
            x["p"].add(s)
            x["productos"].setdefault(p, set()).add(s)
            x["vias"].setdefault(v, set()).add(s)
            if carro.get((s, p), 0) >= f:
                x["c"].add(s)
    n = lambda y: {k: len(z) for k, z in sorted(y.items(), key=lambda kv: -len(kv[1]))}
    return {"dias": dias, "visitas": len(vistos), "carritos": len({s for s, _ in carro}), "videos": n(videos),
            "midieron": len({r[0] for r in filas if r[1] == "midio"}), "giraron": len({r[0] for r in filas if r[1] == "3d"}),
            "dudas": {d: {"personas": len(x["p"]), "carrito": len(x["c"]), "productos": n(x["productos"]), "vias": n(x["vias"])} for d, x in dudas.items()}}
