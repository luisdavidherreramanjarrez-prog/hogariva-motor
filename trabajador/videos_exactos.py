"""Videos ganadores del producto EXACTO que ya vendemos (23-dic, Luis: "solo es tener claro el producto y buscarle videos
ganadores de ese producto exactamente").

Al revés de la búsqueda de productos nuevos: aquí el producto ya está fijo (página y proveedor comprobados iguales).
  1. Con su foto se arman las búsquedas y se miran los productos de TikTok Shop de EE. UU.
  2. Solo pasan los que son EXACTAMENTE el mismo (forma, color, partes): el mismo juez estricto de video_igual.
  3. De esos se traen los videos de afiliadas y cada uno pasa por la nota de siempre (0 a 100, ganador desde 70), por lo
     que promete, y por la comparación de todo el video contra lo que mandamos.
Le toca primero al producto con menos videos comprobados; el mismo producto no se vuelve a buscar en DIAS días. IA gratis;
usa créditos de ScrapeCreators y se detiene si quedan menos de CREDITOS_MIN.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

CON_ESTOS_BASTA = 6
DIAS = 4
CREDITOS_MIN = int(os.environ.get("VIDEOS_EXACTOS_CREDITOS_MIN", "600"))
CANDADO = 771223
SQL = """CREATE TABLE IF NOT EXISTS bm.videos_exactos (
  handle text PRIMARY KEY, firma text, buscado timestamptz NOT NULL DEFAULT now(), iguales int, nuevos int, nota text)"""


def a_quien_le_toca(db, ps):
    """(producto, handle) del que tiene menos videos comprobados, o None. ps = video_igual.tienda()."""
    db.execute(SQL)
    filas = db.execute(
        "SELECT p.producto, p.handle, (SELECT count(*) FROM bm.usa_videos v WHERE v.producto=p.producto AND v.estado='pendiente' AND v.igual='si') n, "
        "(SELECT count(*) FROM bm.usa_videos v WHERE v.producto=p.producto AND v.estado='pendiente' AND v.igual IS NULL) sin_ver, "
        "e.firma, e.buscado > now() - make_interval(days => %s) FROM bm.usa_productos p JOIN bm.proveedor_igual g ON g.handle=p.handle AND g.igual='si' "
        "LEFT JOIN bm.videos_exactos e ON e.handle=p.handle WHERE NOT coalesce((p.datos->>'archivado')::boolean, false) "
        "AND NOT coalesce((p.datos->>'agotado')::boolean, false) ORDER BY n, e.buscado NULLS FIRST, p.creado", (DIAS,)).fetchall()
    for producto, h, n, sin_ver, fir, reciente in filas:
        if h in ps and n < CON_ESTOS_BASTA and not sin_ver and not (reciente and fir == ps[h]["firma"]):
            return producto, h
    return None


def iguales_en_shop(p, bajar, consultas=None, buscar=None, juzgar=None):
    """Productos de TikTok Shop EE. UU. que son exactamente el mismo, el más vendido primero (máximo 3)."""
    from trabajador import video_del_producto as vdp
    from trabajador import video_igual
    foto = [b for b in (bajar(u) for u in p["fotos"]) if b]
    if not foto:
        return []
    qs = [p["titulo"][:70]] + ((consultas or vdp.consultas)(foto[0], p["titulo"]).get("en") or [])
    vistos = {}
    for q in list(dict.fromkeys(qs))[:3]:
        for x in (buscar or vdp.shop_buscar)(q, "US")[:10]:
            vistos.setdefault(x["id"], x)
    out = []
    for x in sorted(vistos.values(), key=lambda x: -(x.get("vendidos") or 0))[:15]:
        b = bajar(x["img"])
        if b and (juzgar or video_igual.juzgar_proveedor)([b], foto, p["titulo"])[0] == "si":
            out.append(x)
            if len(out) == 3:
                break
    return out


def proveedor_de(p, foto):
    mf = p["mf"]
    try:
        resp = json.loads(mf.get("proveedores_respaldo") or "[]")
    except ValueError:
        resp = []
    return {"ok": True, "coherente_ok": True, "fuente": mf.get("proveedor") or "CJ", "pid": mf.get("cj_pid") or mf.get("ae_pid"), "vid": mf.get("cj_vid") or mf.get("ae_sku"),
            "variante": mf.get("variante") or "", "variante_img": foto, "img": foto, "origen": mf.get("origen_envio") or "US", "nombre": p["titulo"],
            # los videos se comparan contra ESTE proveedor: no se cambia por otro a mitad de camino
            "respaldos": [], "_tiene_respaldo": bool(resp)}


def buscar_para(db, producto, p, bajar, foto_prov, iguales=None, probar=None):
    """Busca, califica y mete a la fila los ganadores. (cuántos iguales, cuántos videos nuevos)."""
    from trabajador import ensayo_usa as eu
    encontrados = (iguales or iguales_en_shop)(p, bajar)
    nuevos = 0
    orden = db.execute("SELECT coalesce(max(orden), 0) FROM bm.usa_videos").fetchone()[0]
    for x in encontrados:
        r = (probar or eu.probar)({"nombre": producto, "titulo": p["titulo"], "en": p["titulo"], "url": x["url"], "img": x["img"],
                                   "vendidos": x.get("vendidos") or 0, "precio": 0}, proveedor=proveedor_de(p, foto_prov))
        for v in r.get("videos") or []:
            if v.get("ganador"):  # el producto ya está validado y a la venta: cada ganador del producto exacto cuenta
                orden += 1
                nuevos += bool(db.execute("INSERT INTO bm.usa_videos (orden, cuenta, producto, video, vende) VALUES (%s,'A',%s,%s,%s) "
                                          "ON CONFLICT (video) DO NOTHING RETURNING id", (orden, producto, v["url"], bool(v.get("vende")))).fetchone())
        if nuevos >= CON_ESTOS_BASTA:
            break
    return len(encontrados), nuevos


def correr(db, enviar=None):
    from trabajador import finanzas, video_del_producto as vdp, video_igual
    import ia
    import radar
    if not vdp.llave():
        return {"nota": "sin llave de ScrapeCreators"}
    tok = finanzas.token()
    ps = video_igual.tienda(finanzas.gql, tok)
    db.execute(video_igual.SQL), db.execute(video_igual.SQL_PROV)
    q = a_quien_le_toca(db, ps)
    if not q:
        return {"nota": "a ningún producto le toca ahora"}
    producto, h = q
    p = ps[h]
    db.execute("INSERT INTO bm.videos_exactos (handle, firma) VALUES (%s,%s) ON CONFLICT (handle) DO UPDATE SET firma=EXCLUDED.firma, buscado=now()", (h, p["firma"]))
    fotos, _ = video_igual.fotos_del_proveedor(p, (radar.cj_get, radar.cj_token()), ia.bajar_imagen)
    if not fotos:
        return {"nota": f"{p['titulo']}: sin foto del proveedor"}
    n, nuevos = buscar_para(db, producto, p, ia.bajar_imagen, fotos[0])
    quedan = vdp.DETALLE.get("créditos que quedan")
    nota = f"{n} iguales en TikTok Shop, {nuevos} videos ganadores nuevos"
    db.execute("UPDATE bm.videos_exactos SET iguales=%s, nuevos=%s, nota=%s WHERE handle=%s", (n, nuevos, nota, h))
    if enviar is None:
        from trabajador import avisar
        enviar = avisar.enviar
    enviar(f"🎯 Busqué videos del producto exacto «{p['titulo'][:50]}»: {nota}." + ("" if n else " Nadie lo vende igual en TikTok Shop: para este, lo mejor es un video nuestro.")
           + (f" Créditos que quedan: {quedan}." if quedan else ""))
    return {"nota": nota, "creditos": quedan}


def fondo():
    import ia
    from trabajador import cola, video_del_producto as vdp
    if "videos_exactos_solo_gratis" not in ia._SIN_SALDO:
        ia._SIN_SALDO.append("videos_exactos_solo_gratis")
    with cola.conectar() as db:
        if not db.execute("SELECT pg_try_advisory_lock(%s)", (CANDADO,)).fetchone()[0]:
            return
        for _ in range(4):  # varios productos por vuelta, uno detrás de otro
            r = correr(db)
            print(r, flush=True)
            q = vdp.DETALLE.get("créditos que quedan")
            if "iguales" not in r["nota"] or (q is not None and q < CREDITOS_MIN):
                break


def lanzar():
    """Tarda: corre aparte para no frenar las publicaciones."""
    from trabajador import cola
    with cola.conectar() as db:
        if not db.execute("SELECT pg_try_advisory_lock(%s)", (CANDADO,)).fetchone()[0]:
            return {"nota": "ya está buscando aparte"}
        db.execute("SELECT pg_advisory_unlock(%s)", (CANDADO,))
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--fondo"], cwd=str(RAIZ), stdout=open("/tmp/videos_exactos.log", "a"),
                     stderr=subprocess.STDOUT, start_new_session=True)
    return {"nota": "búsqueda de videos exactos lanzada aparte"}


if __name__ == "__main__":
    if "--fondo" in sys.argv:
        fondo()
    else:
        json.dump(lanzar(), open("resultado.json", "w"), ensure_ascii=False)
