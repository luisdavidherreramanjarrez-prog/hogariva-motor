"""El video muestra EXACTAMENTE lo que vendemos, o no sale (23-dic, Luis: "que no vuelva a pasar… es tener claro el
producto y buscarle videos de ese producto exactamente").

Qué pasó: el video se comparaba solo con la foto de TikTok Shop, mirando únicamente la PORTADA y dejando pasar otro
color. Después el proveedor mandaba uno parecido, se corregía la página con las fotos del proveedor, y nadie volvía a
comparar los videos: carrito de 5 niveles en el video y de 4 en la tienda, jabonero de otra marca, banca de cuero y de tela.

Ahora:
  - se mira el video ENTERO (12 cuadros) contra las fotos que están HOY en la tienda (lo que manda el proveedor);
  - tienen que coincidir forma, color, material, número de partes y tamaño; y no puede verse la marca de otra empresa;
  - la cadena completa: lo que manda el PROVEEDOR = las fotos de la TIENDA = el VIDEO. Si el proveedor manda otro color
    o modelo que el de la página, ningún video de ese producto sale y llega un aviso;
  - los videos nuestros pasan por el mismo control;
  - sin un "sí" claro no se publica: si la IA no responde, el video espera (nunca "por las dudas sí");
  - si cambian las fotos o el título del producto (otro proveedor), sus videos se vuelven a revisar.
Los que no coinciden quedan apartados, no se borran. Solo IA gratis.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

POR_VEZ = 6
SQL = """ALTER TABLE bm.usa_videos ADD COLUMN IF NOT EXISTS igual text;
ALTER TABLE bm.usa_videos ADD COLUMN IF NOT EXISTS igual_firma text;
ALTER TABLE bm.usa_videos ADD COLUMN IF NOT EXISTS igual_motivo text;
ALTER TABLE bm.usa_videos ADD COLUMN IF NOT EXISTS igual_visto timestamptz"""

PROMPT = """A customer watches a video, taps the link and lands on our store page. Would she receive EXACTLY the item she saw?
STORE images: what we ship. Page title: "{titulo}".{extra}
VIDEO images: numbered frames from the whole video, in order.
First describe the product in each one, then compare. Be strict: "similar" or "same kind" is NOT the same item.
Ignore only the lighting, the camera angle and the things placed in, on or around the product.
- parts: number of tiers, shelves, drawers, cubes, baskets, compartments or pieces. Count them carefully in each.
- color: the product's own color. Brown is not gray, white is not wood-look, yellow is not gray.
- material: leather look, fabric, plastic, metal, wood...
- shape: same design (outline, handles, lid, holes or pattern, base, head).
- size: same size class judging by hands, people and furniture around it.
- brand: a brand name of the PRODUCT that is readable or written on screen in the video ("" if none). Ignore detergent, shoes, etc.
Answer ONLY JSON: {{"store": {{"parts": "", "color": "", "material": "", "shape": ""}},
"video": {{"parts": "", "color": "", "material": "", "shape": ""}},
"same": {{"parts": true, "color": true, "material": true, "shape": true, "size": true}}, "brand": "", "visible": true,
"motivo": "in Spanish, max 14 words: the main difference (say what the video shows and what we sell), or 'es el mismo'"}}
Use null inside "same" only when it truly cannot be seen. visible=false if the product is never clearly shown."""

CLAVES = ("parts", "color", "material", "shape", "size")
NOMBRES = {"parts": "número de partes", "color": "color", "material": "material", "shape": "forma", "size": "tamaño"}


def veredicto(o, marca_nuestra=""):
    """('si'|'no'|None, motivo) a partir de la respuesta. None = no se sabe: el video espera."""
    if not isinstance(o, dict) or not isinstance(o.get("same"), dict):
        return None, "la IA no respondió"
    s = o["same"]
    motivo = str(o.get("motivo") or "").strip()[:160]
    malas = [NOMBRES[k] for k in CLAVES if s.get(k) is False]
    marca = str(o.get("brand") or "").strip()
    if marca.lower() in ("none", "null", "n/a", "ninguna", "no"):
        marca = ""
    if marca and marca.lower() not in str(marca_nuestra).lower():
        return "no", f"es de la marca {marca[:40]}"
    if malas:
        return "no", (motivo if motivo and motivo != "es el mismo" else "") or "cambia: " + ", ".join(malas)
    if o.get("visible") is not True:
        return "no", "el producto no se ve claro en el video"
    if s.get("shape") is not True or s.get("color") is not True or sum(s.get(k) is None for k in CLAVES) > 1:
        return "no", "no se puede comprobar que sea el mismo"
    return "si", "es el mismo"


def hojas(mp4):
    """2 cuadrículas con 12 cuadros repartidos por todo el video."""
    import ojos
    fs = ojos.frames(mp4)
    if len(fs) > 12:
        fs = [fs[round(i * (len(fs) - 1) / 11)] for i in range(12)]
    return [ojos.cuadricula(fs[i:i + 6], cols=3, lado=300) for i in range(0, len(fs), 6)] if fs else []


def juzgar(mp4, fotos, titulo, variante="", ver=None):
    """fotos = bytes de las fotos de lo que mandamos. Tienen que decir que sí DOS miradas; con un solo 'no' basta para no salir."""
    hs, fotos = hojas(mp4) if mp4 else [], [f for f in fotos if f][:3]
    if not hs or not fotos:
        return None, "no pude ver el video" if not hs else "no pude ver las fotos de la tienda"
    if ver is None:
        import ia
        ver = lambda p, b, m: ia.ver_json(p, b, max_tokens=900, gemini=m)
        modelos = list(dict.fromkeys(ia.GEMINI_CONFIRMA + ia.GEMINI_VISION))
    else:
        modelos = ["a", "b"]
    p = PROMPT.format(titulo=str(titulo)[:120], extra=f' Exact model: "{str(variante)[:120]}".' if variante else "")
    motivo = ""
    for orden in (modelos, modelos[1:] + modelos[:1]):
        b = [x for i, f in enumerate(fotos, 1) for x in (f"STORE image {i}:", f)]
        b += [x for i, h in enumerate(hs, 1) for x in (f"VIDEO frames, sheet {i}:", h)]
        try:
            v, motivo = veredicto(ver(p, b, orden))
        except Exception as e:
            v, motivo = None, str(e)[:120]
        if v != "si":
            return v, motivo
    return "si", "es el mismo"


def juzgar_proveedor(foto_prov, fotos, titulo, ver=None):
    """¿Lo que manda el proveedor es lo que muestra la página?"""
    fotos = [f for f in fotos if f][:3]
    if not foto_prov or not fotos:
        return None, "no pude ver la foto del proveedor" if not foto_prov else "no pude ver las fotos de la tienda"
    if ver is None:
        import ia
        ver = lambda p, b: ia.ver_json(p, b, max_tokens=900, gemini=list(dict.fromkeys(ia.GEMINI_CONFIRMA + ia.GEMINI_VISION)))
    p = (PROMPT.format(titulo=str(titulo)[:120], extra="").replace("A customer watches a video, taps the link and lands on our store page. "
         "Would she receive EXACTLY the item she saw?", "A customer buys what our store page shows. The supplier ships the item in the VIDEO image "
         "(it is a photo, not a video). Would she receive EXACTLY the item she saw on the page?")
         + "\nA store photo that shows other color options does not matter if the main item matches.")
    try:
        o = ver(p, [x for i, f in enumerate(fotos, 1) for x in (f"STORE image {i}:", f)] + ["VIDEO image (what the supplier ships):", foto_prov])
    except Exception as e:
        return None, str(e)[:120]
    if isinstance(o, dict) and isinstance(o.get("same"), dict):
        o = {**o, "brand": "", "same": {k: (True if v is None else v) for k, v in o["same"].items()}}  # en una foto suelta no siempre se ve el tamaño
    return veredicto(o)


def foto_del_proveedor(mf, cj_get, tok):
    """Foto de la variante exacta que se le compra (la misma con la que se calculan los costos)."""
    if mf.get("ae_pid"):
        import aliexpress
        det = aliexpress.detalle(mf["ae_pid"], pais="US")
        u = aliexpress._primero(det or {}, "image_urls") or ""
        return str(u).split(";")[0] or None
    from trabajador.costos_usa import variante_cj
    d = cj_get(tok, "/product/query", pid=mf["cj_pid"]).get("data") or {}
    v, _ = variante_cj(d.get("variants"), mf)
    return (v or {}).get("variantImage") or d.get("bigImage")


def firma(titulo, fotos, variante=""):
    return hashlib.sha1("|".join([str(titulo), str(variante)] + [str(f).split("?")[0] for f in fotos[:3]]).encode()).hexdigest()[:16]


def tienda(gql, tok):
    """{handle: {titulo, fotos, variante, firma}} de lo que está hoy a la venta."""
    out, cur = {}, None
    for _ in range(10):
        d = gql(tok, "query($c: String) { products(first: 50, after: $c, query: \"status:active\") { nodes { handle title "
                     "media(first: 3) { nodes { ... on MediaImage { image { url } } } } "
                     "metafields(first: 50, namespace: \"hogariva\") { nodes { key value } } } "
                     "pageInfo { hasNextPage endCursor } } }", {"c": cur}) or {}
        d = d.get("data", d)
        for n in d["products"]["nodes"]:
            fs = [((m or {}).get("image") or {}).get("url") for m in (n.get("media") or {}).get("nodes") or []]
            mf = {m["key"]: m["value"] for m in (n.get("metafields") or {}).get("nodes") or []}
            fs, va = [f for f in fs if f], mf.get("variante") or ""
            if fs and (mf.get("cj_pid") or mf.get("ae_pid")):
                quien = "|".join([va, mf.get("cj_pid") or "", mf.get("cj_vid") or "", mf.get("ae_pid") or ""])  # otro proveedor = todo de nuevo
                out[n["handle"]] = {"titulo": n["title"], "fotos": fs, "variante": va, "mf": mf, "firma": firma(n["title"], fs, quien)}
        if not d["products"]["pageInfo"]["hasNextPage"]:
            return out
        cur = d["products"]["pageInfo"]["endCursor"]
    return out


SQL_PROV = """CREATE TABLE IF NOT EXISTS bm.proveedor_igual (
  handle text PRIMARY KEY, firma text NOT NULL, igual text, motivo text, visto timestamptz NOT NULL DEFAULT now())"""


def revisar_proveedores(db, ps, cj, bajar_foto, ver, avisos):
    """{handle: 'si'|'no'|None} de cada producto a la venta. Se mira una vez por firma; lo que no se pudo, cada 3 horas."""
    db.execute(SQL_PROV)
    ya = {h: (f, i, r) for h, f, i, r in db.execute("SELECT handle, firma, igual, visto > now() - interval '3 hours' FROM bm.proveedor_igual").fetchall()}
    out = {}
    for h, p in ps.items():
        f, i, reciente = ya.get(h) or (None, None, False)
        if f == p["firma"] and (i or reciente):
            out[h] = i
            continue
        try:
            u = foto_del_proveedor(p["mf"], *cj) if cj or p["mf"].get("ae_pid") else None
            i, motivo = juzgar_proveedor(bajar_foto(u) if u else None, [bajar_foto(x) for x in p["fotos"]], p["titulo"], ver)
        except Exception as e:
            i, motivo = None, str(e)[:120]
        db.execute("INSERT INTO bm.proveedor_igual (handle, firma, igual, motivo) VALUES (%s,%s,%s,%s) ON CONFLICT (handle) DO UPDATE SET "
                   "firma=EXCLUDED.firma, igual=EXCLUDED.igual, motivo=EXCLUDED.motivo, visto=now()", (h, p["firma"], i, motivo))
        out[h] = i
        if i == "no":
            avisos.append(f"• {p['titulo'][:45]}: el proveedor manda otra cosa. {motivo}")
    return out


def pendientes(db):
    """Videos en la fila (los de otros y los nuestros), en orden: (tabla, id, video, igual, firma, handle, título)."""
    from trabajador import propios
    db.execute(propios.SQL)
    db.execute(SQL.replace("bm.usa_videos", "bm.propios"))
    activos = "p.handle IS NOT NULL AND NOT coalesce((p.datos->>'archivado')::boolean, false)"
    tarde = "(v.igual_visto IS NOT NULL AND v.igual IS NULL AND v.igual_visto > now() - interval '3 hours')"  # la IA no pudo: primero los demás
    return [("propios", *f) for f in db.execute(
        "SELECT v.id, NULL, v.igual, v.igual_firma, p.handle, p.titulo FROM bm.propios v JOIN bm.usa_productos p ON p.producto = v.producto "
        f"WHERE v.estado = 'en fila' AND {activos} ORDER BY {tarde}, v.id").fetchall()] + [("usa_videos", *f) for f in db.execute(
        "SELECT v.id, v.video, v.igual, v.igual_firma, p.handle, p.titulo FROM bm.usa_videos v JOIN bm.usa_productos p ON p.producto = v.producto "
        f"WHERE v.estado = 'pendiente' AND v.video LIKE 'http%%' AND {activos} ORDER BY {tarde}, v.orden, v.id").fetchall()]


def bytes_propio(db, pid):
    return b"".join(bytes(x) for (x,) in db.execute("SELECT datos FROM bm.propios_archivo WHERE propio=%s ORDER BY n", (pid,)).fetchall())


def correr(db, gql=None, tok=None, bajar_video=None, bajar_foto=None, ver=None, enviar=None, por_vez=POR_VEZ, cj=None):
    """Revisa proveedores y los videos que siguen en la fila, en su orden."""
    db.execute(SQL)
    if gql is None:
        from trabajador import finanzas
        gql, tok = finanzas.gql, tok or finanzas.token()
    if bajar_video is None:
        import tiktok
        bajar_video = tiktok.bajar_mp4
    if bajar_foto is None:
        import ia
        bajar_foto = ia.bajar_imagen
    if enviar is None:
        from trabajador import avisar
        enviar = avisar.enviar
    ps = tienda(gql, tok)
    if not ps:
        return {"nota": "Shopify no respondió"}
    if cj is None:
        import radar
        try:
            cj = (radar.cj_get, radar.cj_token())
        except BaseException:
            cj = None
    av_prov, av_video = [], []
    prov = revisar_proveedores(db, ps, cj, bajar_foto, ver, av_prov)
    filas = pendientes(db)
    for t, vid, _, igual, fir, h, _ in filas:  # cambió lo que vendemos, o el proveedor manda otra cosa: el visto bueno ya no vale
        if igual == "si" and (h not in ps or fir != ps[h]["firma"] or prov.get(h) != "si"):
            db.execute(f"UPDATE bm.{t} SET igual=NULL, igual_firma=NULL, igual_motivo='por revisar: cambió el producto o su proveedor' WHERE id=%s", (vid,))
    faltan = [f for f in filas if f[5] in ps and prov.get(f[5]) == "si" and (f[3] is None or f[4] != ps[f[5]]["firma"])]
    res, fotos = {"si": 0, "no": 0, "espera": 0, "faltan": len(faltan)}, {}
    for t, vid, video, _, _, h, titulo in faltan[:por_vez]:
        p = ps[h]
        if h not in fotos:
            fotos[h] = [bajar_foto(u) for u in p["fotos"]]
        try:
            v, motivo = juzgar(bytes_propio(db, vid) if t == "propios" else bajar_video(video), fotos[h], p["titulo"], p["variante"], ver)
        except Exception as e:
            v, motivo = None, str(e)[:120]
        db.execute(f"UPDATE bm.{t} SET igual=%s, igual_firma=%s, igual_motivo=%s, igual_visto=now() WHERE id=%s",
                   (v, p["firma"] if v else None, motivo, vid))
        res[v or "espera"] += 1
        res["faltan"] -= bool(v)
        if v == "no":
            av_video.append(f"• {'(nuestro) ' if t == 'propios' else ''}{titulo[:45]}: {motivo}")
    quedan = sum(1 for f in pendientes(db) if f[3] == "si")
    if av_prov or av_video:
        enviar(("🚨 El proveedor no manda lo que muestra la tienda. Sus videos quedan frenados:\n" + "\n".join(av_prov) + "\n\n" if av_prov else "")
               + ("🔎 Videos apartados: no muestran exactamente lo que vendemos\n" + "\n".join(av_video) + "\n\n" if av_video else "")
               + f"No se borra nada, pero no salen. Videos comprobados en la fila: {quedan}."
               + (f" Faltan {res['faltan']} por revisar." if res["faltan"] else ""))
    return {**res, "comprobados": quedan, "proveedores": {k: sum(1 for x in prov.values() if x == v) for k, v in (("si", "si"), ("no", "no"), ("sin_ver", None))}}


def vigente(db, tabla, vid, gql=None, tok=None):
    """Justo antes de publicar: ¿la página sigue siendo la misma que cuando se comprobó el video? Sin respuesta = no sale."""
    if gql is None:
        from trabajador import finanzas
        gql, tok = finanzas.gql, tok or finanzas.token()
    f = db.execute(f"SELECT v.igual, v.igual_firma, p.handle FROM bm.{tabla} v JOIN bm.usa_productos p ON p.producto = v.producto WHERE v.id=%s",
                   (vid,)).fetchone()
    try:
        ps = tienda(gql, tok)
    except Exception:
        return False
    if f and f[0] == "si" and f[2] in ps and ps[f[2]]["firma"] == f[1]:
        return True
    if ps and f and f[0] == "si":
        db.execute(f"UPDATE bm.{tabla} SET igual=NULL, igual_firma=NULL, igual_motivo='por revisar: cambió el producto' WHERE id=%s", (vid,))
    return False


def main():
    import ia
    if "video_igual_solo_gratis" not in ia._SIN_SALDO:  # nunca gasta el saldo de Anthropic
        ia._SIN_SALDO.append("video_igual_solo_gratis")
    from trabajador import cola
    with cola.conectar() as db:
        r = correr(db)
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
