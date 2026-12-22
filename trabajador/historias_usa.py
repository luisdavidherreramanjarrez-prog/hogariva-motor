"""Historias de producto con precio (21-dic, Luis: "publicación de historias… del video y de sus fotos de producto con
precio… para tener varias vías de tráfico y verse más profesional").

- El VIDEO de cada reel también sale como historia (lo hace contenido/publicar.py justo después del reel).
- Además, 2 veces al día (10 a. m. y 4 p. m. de Nueva York) sale una TARJETA de producto (foto real, nombre, precio
  Buy 1 y Buy 2 de la tienda en ese momento, envío honesto) en Instagram y Facebook. Rota por los productos que se
  pueden vender (activos y con stock), el que hace más que no sale va primero.
- Las destacadas ("Highlights") NO se pueden armar por la API de Instagram: hay que hacerlas en la app (una vez por
  categoría); las historias quedan en el archivo para agregarlas.
No usa IA. Costo: 0.
"""
import datetime as dt
import json
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))
sys.path.insert(0, str(RAIZ / "contenido"))

HORAS_ET = [10, 16]
NY = "America/New_York"
SQL = """CREATE TABLE IF NOT EXISTS bm.historias_usa (
  franja text PRIMARY KEY, handle text, titulo text, imagen text, resultado jsonb, creado timestamptz DEFAULT now())"""

DATOS = """query($c: String) { products(first: 50, after: $c, query: "status:active") {
  nodes { handle title featuredMedia { preview { image { url } } }
    variants(first: 3) { nodes { title price availableForSale } }
    metafields(first: 30, namespace: "hogariva") { nodes { key value } } }
  pageInfo { hasNextPage endCursor } } }"""


def turno(ahora=None):
    from zoneinfo import ZoneInfo
    t = ahora or dt.datetime.now(ZoneInfo(NY))
    return f"{t:%Y-%m-%d}:{t.hour:02d}" if t.hour in HORAS_ET and t.minute < 50 else None


def candidatos(gql, tok):
    out, cur = [], None
    for _ in range(10):
        d = gql(tok, DATOS, {"c": cur}) or {}
        d = d.get("data", d)
        for n in d["products"]["nodes"]:
            mf = {m["key"]: m["value"] for m in (n.get("metafields") or {}).get("nodes") or []}
            vs = (n.get("variants") or {}).get("nodes") or []
            img = (((n.get("featuredMedia") or {}).get("preview") or {}).get("image") or {}).get("url")
            if mf.get("mercado") != "US" or not img or not vs or not vs[0].get("availableForSale"):
                continue  # nunca anunciar lo que no se puede comprar
            out.append({"handle": n["handle"], "titulo": n["title"], "foto": img, "buy1": float(vs[0]["price"]),
                        "buy2": float(vs[1]["price"]) if len(vs) > 1 and vs[1].get("availableForSale") else None,
                        "us": mf.get("origen_envio", "US") == "US"})
        if not d["products"]["pageInfo"]["hasNextPage"]:
            break
        cur = d["products"]["pageInfo"]["endCursor"]
    return out


def elegir(db, cands):
    """El que hace más que no sale en historia (o nunca)."""
    ult = {h: c for h, c in db.execute("SELECT handle, max(creado) FROM bm.historias_usa GROUP BY handle").fetchall()}
    return min(cands, key=lambda c: (ult.get(c["handle"]) is not None, ult.get(c["handle"]) or dt.datetime.min.replace(tzinfo=dt.timezone.utc))) if cands else None


def correr(db, ahora=None, gql=None, tok=None, publicar=None, bajar=None, medios=None, cuentas=None):
    db.execute(SQL)
    marca = turno(ahora)
    if not marca:
        return {"nota": "fuera de horario"}
    if db.execute("SELECT 1 FROM bm.historias_usa WHERE franja = %s", (marca,)).fetchone():
        return {"nota": "ya salió"}
    if gql is None:
        from trabajador import finanzas
        gql, tok = finanzas.gql, tok or finanzas.token()
    import publicar as pub
    import tarjeta_historia
    if publicar is None:
        import zernio
        publicar = zernio.publicar
    if bajar is None:
        import ia
        bajar = ia.bajar_imagen
    cands, duda = candidatos(gql, tok), None
    p = elegir(db, cands)
    if marca.endswith(":16"):  # 21-dic (Luis): la de la tarde responde la duda más común (escucha del mercado)
        try:
            from trabajador import escucha_usa
            oido = escucha_usa.leer(db)
            por_handle = {h: escucha_usa.dudas(oido.get(x)) for x, h in
                          db.execute("SELECT producto, handle FROM bm.usa_productos").fetchall()}
            q = elegir(db, [c for c in cands if por_handle.get(c["handle"])])
            if q:
                n = db.execute("SELECT count(*) FROM bm.historias_usa WHERE handle = %s AND franja LIKE '%%:16'",
                               (q["handle"],)).fetchone()[0]
                p, duda = q, por_handle[q["handle"]][n % len(por_handle[q["handle"]])]
        except Exception:
            duda = None
    if not p:
        return {"nota": "no hay productos a la venta"}
    foto = bajar(p["foto"])
    if not foto:
        return {"nota": "no pude bajar la foto"}
    medios = Path(medios or os.environ.get("MEDIOS_DIR", "/medios"))
    nombre = f"historias/{p['handle'][:60]}-{marca.replace(':', '-')}.jpg"
    (medios / "historias").mkdir(parents=True, exist_ok=True)
    (medios / nombre).write_bytes(tarjeta_historia.crear(p["titulo"], foto, p["buy1"], p["buy2"], p["us"], duda=duda))
    url = (os.environ.get("MEDIOS_URL", "").rstrip("/") + "/" + nombre)
    res = {}
    for letra in (cuentas or ("A", "B")):
        destino = pub.cuenta_usa(letra)
        if not destino:
            continue
        red, cid = destino
        try:
            res[red] = publicar(red, cid, url, "", historia=True, clave=f"tarjeta:{marca}:{letra}", tipo="image")
        except Exception as e:
            res[red] = {"error": str(e)[:200]}
    db.execute("INSERT INTO bm.historias_usa (franja, handle, titulo, imagen, resultado) VALUES (%s,%s,%s,%s,%s)",
               (marca, p["handle"], p["titulo"], url, json.dumps(res, default=str)))
    return {"nota": f"historia de «{p['titulo']}»", "redes": list(res)}


def main():
    from trabajador import cola
    with cola.conectar() as db:
        r = correr(db)
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
