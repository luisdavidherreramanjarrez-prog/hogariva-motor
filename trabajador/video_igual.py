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
- parts: number of tiers, shelves, drawers, cubes, baskets, compartments or pieces. Count them carefully in each. Also HOW it is fixed, closed or held:
  corner straps are not a fitted elastic skirt, hooks are not suction cups, a zipper is not buttons, wheels are not feet. A different way = parts false.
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


def juzgar(mp4, fotos, titulo, variante="", ver=None, miradas=2):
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
    for orden in (modelos, modelos[1:] + modelos[:1])[:miradas]:
        b = [x for i, f in enumerate(fotos, 1) for x in (f"STORE image {i}:", f)]
        b += [x for i, h in enumerate(hs, 1) for x in (f"VIDEO frames, sheet {i}:", h)]
        try:
            v, motivo = veredicto(ver(p, b, orden))
        except Exception as e:
            v, motivo = None, str(e)[:120]
        if v != "si":
            return v, motivo
    return "si", "es el mismo"


def juzgar_proveedor(fotos_prov, fotos, titulo, ver=None, confirmado=()):
    """¿Lo que manda el proveedor es lo que muestra la página? confirmado: partes que el proveedor ya confirmó por escrito."""
    fotos_prov, fotos = [f for f in fotos_prov or [] if f][:3], [f for f in fotos if f][:3]
    if not fotos_prov or not fotos:
        return None, "no pude ver la foto del proveedor" if not fotos_prov else "no pude ver las fotos de la tienda"
    if ver is None:
        ver = _ver
    p = (PROMPT.format(titulo=str(titulo)[:120], extra="").replace("A customer watches a video, taps the link and lands on our store page. "
         "Would she receive EXACTLY the item she saw?", "A customer buys what our store page shows. The supplier ships the item in the VIDEO images "
         "(they are photos, not a video). Would she receive EXACTLY the item she saw on the page?")
         + "\nAn inner detail (liner, divider, screws) that simply isn't visible in the supplier photo is not a difference. A bottle, base or part "
           "that the page shows as part of the product and the supplier photo clearly lacks IS a difference."
         + (f"\nThe supplier's written data already confirms the package includes: {'; '.join(confirmado)[:400]}. Never count those as missing."
            if confirmado else ""))
    try:
        o = ver(p, [x for i, f in enumerate(fotos, 1) for x in (f"STORE image {i}:", f)]
                + [x for i, f in enumerate(fotos_prov, 1) for x in (f"VIDEO image {i} (what the supplier ships):", f)])
    except Exception as e:
        return None, str(e)[:120]
    if isinstance(o, dict) and isinstance(o.get("same"), dict):
        o = {**o, "brand": "", "same": {k: (True if v is None else v) for k, v in o["same"].items()}}  # en una foto suelta no siempre se ve el tamaño
    return veredicto(o)


def _ver(p, b):
    import ia
    return ia.ver_json(p, b, max_tokens=900, gemini=list(dict.fromkeys(ia.GEMINI_CONFIRMA + ia.GEMINI_VISION)))


PROMPT_VARIANTE = """Our store page sells ONE unit of: "{titulo}". The STORE images show exactly what the customer will receive.
What the page promises (it must be true: quantities, sizes, colors):
{promesa}
The supplier offers these variants of the product (each image has its number and name above):
{lista}
Which ONE variant must we order so the customer gets exactly what the page shows? Same color, same number of tiers/parts, same size, same style,
and ONE unit (never a 2PCS/3PCS pack unless the page sells a set). If the page states a size or a quantity (inches ≈ cm / 2.54, "40 pads"), the variant must match it: a variant with fewer pieces is wrong.
Answer ONLY JSON: {{"n": number or null, "motivo": "short reason in Spanish, max 12 words"}}. Use null if none clearly matches."""


def caja_si(p):
    try:
        return [str(x) for x in json.loads(p["mf"].get("caja") or "{}").get("si") or []]
    except (ValueError, AttributeError):
        return []


def promesa(p):
    """Lo que la página dice que recibe: beneficios, medidas y qué trae la caja."""
    try:
        caja = json.loads(p["mf"].get("caja") or "{}")
    except ValueError:
        caja = {}
    xs = list(p.get("bullets") or []) + ([p["mf"]["medidas"]] if p["mf"].get("medidas") else []) + [f"In the box: {x}" for x in caja.get("si") or []]
    return "\n".join(f"- {x}" for x in xs)[:1500] or "- (nothing else)"


def elegir_variante(p, variantes, bajar_foto, ver=None):
    """La variante del proveedor que es la de la página (vid), o (None, motivo). Dos miradas tienen que coincidir."""
    vs = [v for v in variantes or [] if v.get("vid") and v.get("variantImage")][:30]
    if not vs:
        return None, "el proveedor no muestra sus variantes"
    fotos = [f for f in (bajar_foto(u) for u in p["fotos"]) if f][:3]
    imgs = [(i, v, bajar_foto(v["variantImage"])) for i, v in enumerate(vs, 1)]
    if not fotos or not any(b for _, _, b in imgs):
        return None, "no pude ver las fotos"
    import ojos
    lista = "\n".join(f"{i}. {str(v.get('variantKey') or '')[:90]}" for i, v, _ in imgs)
    b = [x for i, f in enumerate(fotos, 1) for x in (f"STORE image {i}:", f)]
    b += [x for i, v, im in imgs if im for x in (f"Variant {i}: {str(v.get('variantKey') or '')[:90]}", ojos._jpg(ojos._img(im), 380, 80))]
    q = PROMPT_VARIANTE.format(titulo=str(p["titulo"])[:120], lista=lista, promesa=promesa(p))
    votos = []
    for _ in range(2):
        try:
            o = (ver or _ver)(q, b)
            votos.append((int(o["n"]), str(o.get("motivo") or "")))
        except Exception:
            return None, "ninguna variante coincide con seguridad con la página"
    if votos[0][0] != votos[1][0] or not 1 <= votos[0][0] <= len(vs):
        return None, "no quedó claro cuál variante es la de la página"
    return vs[votos[0][0] - 1], votos[0][1]


def fotos_del_proveedor(p, cj, bajar_foto, ver=None, guardar=None):
    """Fotos de la variante exacta que se le compra. Si no estaba anotada, la elige, y guardar(vid) la deja fija en el producto."""
    mf = p["mf"]
    if mf.get("ae_pid"):
        import aliexpress
        det = aliexpress.detalle(mf["ae_pid"], pais="US") or {}
        if mf.get("ae_sku"):  # la foto de la variante exacta, no el álbum (muestra todos los colores)
            from trabajador import proveedores
            v = next((v for vs in proveedores.variantes_ae(det).values() for v in vs if v["vid"] == str(mf["ae_sku"])), None)
            if v and v["variantImage"]:
                return [v["variantImage"]], ""
        u = str(aliexpress._primero(det, "image_urls") or "")
        return [x for x in u.split(";") if x][:3], ""
    cj_get, tok = cj
    d = cj_get(tok, "/product/query", pid=mf["cj_pid"]).get("data") or {}
    vs = d.get("variants") or []
    if not vs:
        return [], "el proveedor no respondió"
    if len(vs) == 1:  # solo la foto de la variante: el resto del álbum a veces muestra otros modelos
        return [u for u in [vs[0].get("variantImage") or d.get("bigImage")] if u], ""
    from trabajador.costos_usa import variante_cj
    v, segura = variante_cj(vs, mf)
    if not segura:
        v, motivo = elegir_variante(p, vs, bajar_foto, ver)
        if not v:
            return [], motivo
        if guardar:
            guardar(v)
    return [v["variantImage"]] if v.get("variantImage") else [], ""


def firma(titulo, fotos, variante=""):
    return hashlib.sha1("|".join([str(titulo), str(variante)] + [str(f).split("?")[0] for f in fotos[:3]]).encode()).hexdigest()[:16]


def _firma(p):
    mf = p["mf"]
    return firma(p["titulo"], p["fotos"], "|".join([p["variante"], mf.get("cj_pid") or "", mf.get("cj_vid") or "", mf.get("ae_pid") or ""] + ([mf["ae_sku"]] if mf.get("ae_sku") else [])))


def tienda(gql, tok):
    """{handle: {titulo, fotos, variante, firma}} de lo que está hoy a la venta."""
    import html
    from trabajador import coherencia
    out, cur = {}, None
    for _ in range(10):
        d = gql(tok, "query($c: String) { products(first: 50, after: $c, query: \"status:active\") { nodes { id handle title descriptionHtml "
                     "media(first: 3) { nodes { ... on MediaImage { image { url } } } } "
                     "metafields(first: 50, namespace: \"hogariva\") { nodes { key value } } } "
                     "pageInfo { hasNextPage endCursor } } }", {"c": cur}) or {}
        d = d.get("data", d)
        for n in d["products"]["nodes"]:
            fs = [((m or {}).get("image") or {}).get("url") for m in (n.get("media") or {}).get("nodes") or []]
            mf = {m["key"]: m["value"] for m in (n.get("metafields") or {}).get("nodes") or []}
            fs, va = [f for f in fs if f], mf.get("variante") or ""
            if fs and (mf.get("cj_pid") or mf.get("ae_pid")):
                p = {"id": n.get("id"), "titulo": n["title"], "fotos": fs, "variante": va, "mf": mf,
                     "bullets": [html.unescape(b) for b in coherencia.bullets_de(n.get("descriptionHtml") or "")]}
                out[n["handle"]] = {**p, "firma": _firma(p)}  # otro proveedor u otra variante = todo de nuevo
        if not d["products"]["pageInfo"]["hasNextPage"]:
            return out
        cur = d["products"]["pageInfo"]["endCursor"]
    return out


SQL_PROV = """CREATE TABLE IF NOT EXISTS bm.proveedor_igual (
  handle text PRIMARY KEY, firma text NOT NULL, igual text, motivo text, visto timestamptz NOT NULL DEFAULT now())"""


def es_la_misma_foto(p, d, v=None):
    """Sin IA: ¿la foto principal de la página ES una foto de esa variante en el proveedor? Si el producto tiene una sola
    variante, vale todo su álbum. Así un juicio dudoso no frena lo que ya es idéntico."""
    from trabajador import usa
    vs = d.get("variants") or []
    suyas = [(v or {}).get("variantImage")]
    if len(vs) == 1:
        otras = d.get("productImageSet") or []
        suyas = [vs[0].get("variantImage"), d.get("bigImage")] + (otras if isinstance(otras, list) else [])
    mias = [usa.huella(u) for u in p["fotos"][:3 if len(vs) == 1 else 1]]
    suyas = [usa.huella(u) for u in dict.fromkeys(u for u in suyas if u)]
    return any(usa.parecidas(a, b, 3) for a in mias for b in suyas)


def fijar_variante(gql, tok, producto_id, v):
    r = gql(tok, "mutation($m: [MetafieldsSetInput!]!) { metafieldsSet(metafields: $m) { userErrors { message } } }",
            {"m": [{"ownerId": producto_id, "namespace": "hogariva", "key": "cj_vid", "type": "single_line_text_field", "value": str(v["vid"])}]}) or {}
    errs = ((r.get("data", r) or {}).get("metafieldsSet") or {}).get("userErrors") or []
    if errs:
        raise RuntimeError(errs[0]["message"])


def revisar_proveedores(db, ps, cj, bajar_foto, ver, avisos, gql=None, tok=None):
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
            def guardar(v, p=p):
                fijar_variante(gql, tok, p["id"], v)
                p["mf"]["cj_vid"] = str(v["vid"])
                p["firma"] = _firma(p)
                avisos.append(f"• {p['titulo'][:45]}: dejé fija la variante exacta que hay que pedir: {str(v.get('variantKey') or '')[:60]} (SKU {v.get('variantSku')})")
            us, motivo = fotos_del_proveedor(p, cj, bajar_foto, ver, guardar) if cj or p["mf"].get("ae_pid") else ([], "CJ no respondió")
            if us:
                i, motivo = juzgar_proveedor([bajar_foto(u) for u in us], [bajar_foto(x) for x in p["fotos"]], p["titulo"], ver, caja_si(p))
                if i != "si" and p["mf"].get("cj_pid"):
                    d = cj[0](cj[1], "/product/query", pid=p["mf"]["cj_pid"]).get("data") or {}
                    if es_la_misma_foto(p, d, next((v for v in d.get("variants") or [] if str(v.get("vid")) == str(p["mf"].get("cj_vid"))), None)):
                        i, motivo = "si", "la foto de la página es la del proveedor"
            else:
                i = None
        except Exception as e:
            i, motivo = None, str(e)[:120]
        db.execute("INSERT INTO bm.proveedor_igual (handle, firma, igual, motivo) VALUES (%s,%s,%s,%s) ON CONFLICT (handle) DO UPDATE SET "
                   "firma=EXCLUDED.firma, igual=EXCLUDED.igual, motivo=EXCLUDED.motivo, visto=now()", (h, p["firma"], i, motivo))
        out[h] = i
        if i == "no":
            avisos.append(f"• {p['titulo'][:45]}: el proveedor manda otra cosa, sus videos quedan frenados. {motivo}")
    return out


def apto_reemplazo(pv, titulo, fotos_tienda, cj=None, bajar=None, ver=None, descripcion=""):
    """Antes de cambiar de proveedor: ¿el nuevo manda EXACTAMENTE lo de la página? Fija su variante. (pv listo, '') o (None, motivo).
    23-dic: el cambio automático comparaba "por encima" y podía dejar en la tienda otro color o modelo."""
    import html
    from trabajador import coherencia
    if bajar is None:
        import ia
        bajar = ia.bajar_imagen
    p = {"titulo": titulo, "fotos": fotos_tienda, "variante": "", "bullets": [html.unescape(b) for b in coherencia.bullets_de(descripcion)],
         "mf": {"ae_pid": str(pv.get("pid") or ""), "ae_sku": str(pv.get("vid") or "")} if pv.get("fuente") == "AliExpress" else {"cj_pid": str(pv.get("pid") or "")}}  # sin su vid: se elige contra la página
    if cj is None and p["mf"].get("cj_pid"):
        import radar
        try:
            cj = (radar.cj_get, radar.cj_token())
        except BaseException:
            return None, "CJ no respondió"
    elegida = []
    try:
        us, motivo = fotos_del_proveedor(p, cj, bajar, ver, elegida.append)
        if not us:
            return None, motivo or "sin foto del proveedor"
        v, motivo = juzgar_proveedor([bajar(u) for u in us], [bajar(u) for u in fotos_tienda], titulo, ver)
    except Exception as e:
        return None, str(e)[:120]
    if v != "si":
        return None, motivo
    if elegida:
        x = elegida[0]
        if float(x.get("variantSellPrice") or 0) > float(pv.get("costo") or 0) * 1.05:
            return None, "la variante de la página le cuesta más de lo calculado"
        pv = {**pv, "vid": str(x["vid"]), "variante": str(x.get("variantKey") or "")[:120], "variante_img": x.get("variantImage")}
    return pv, ""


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
    prov = revisar_proveedores(db, ps, cj, bajar_foto, ver, av_prov, gql, tok)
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
        enviar(("🚨 Proveedor contra tienda\n" + "\n".join(av_prov) + "\n\n" if av_prov else "")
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


CANDADO = 771224


def fondo():
    import ia
    if "video_igual_solo_gratis" not in ia._SIN_SALDO:  # nunca gasta el saldo de Anthropic
        ia._SIN_SALDO.append("video_igual_solo_gratis")
    import signal
    signal.alarm(40 * 60)   # 24-dic: si algo se queda pegado, se cierra solo y suelta el turno; la siguiente revisión sigue desde ahí
    from trabajador import cola
    with cola.conectar() as db:
        if db.execute("SELECT pg_try_advisory_lock(%s)", (CANDADO,)).fetchone()[0]:
            print(correr(db), flush=True)


def lanzar():
    """Mirar videos tarda: corre aparte para no atrasar las publicaciones."""
    import subprocess
    from trabajador import cola
    with cola.conectar() as db:
        if not db.execute("SELECT pg_try_advisory_lock(%s)", (CANDADO,)).fetchone()[0]:
            return {"nota": "ya está revisando aparte"}
        db.execute("SELECT pg_advisory_unlock(%s)", (CANDADO,))
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--fondo"], cwd=str(RAIZ), stdout=open("/tmp/video_igual.log", "a"),
                     stderr=subprocess.STDOUT, start_new_session=True)
    return {"nota": "revisión lanzada aparte"}


if __name__ == "__main__":
    if "--fondo" in sys.argv:
        fondo()
    else:
        json.dump(lanzar(), open("resultado.json", "w"), ensure_ascii=False)
