"""24-dic: buscar por TIPO de producto. Revisando uno por uno, 79 de 150 productos de CJ no tenían videos y cada uno costaba de 1 a 3
créditos. Ahora se traen de una vez los videos virales y las publicaciones de un tipo ("shoe rack": 4 créditos) y se comparan con TODOS
los productos de CJ de ese tipo. Solo siguen a la revisión completa los que aparecen; el juez estricto de siempre decide después."""
from concurrent.futures import ThreadPoolExecutor

SE_PARECE_TIENDA, SE_PARECE_VIDEO = 0.70, 0.55   # solo para no gastar IA en lo que no se parece; quien decide es la IA que mira las fotos
BUSQUEDAS = (("most-liked", "last-6-months"), ("relevance", "last-6-months"), ("most-liked", "all-time"))


def traer(q, pedir=None, tienda=None):
    """(publicaciones de TikTok Shop, videos con vistas suficientes) de un tipo de producto."""
    from trabajador import descubrir, nota_video as nv, producto_primero as pp, semana, video_del_producto as vdp
    pubs = {x["id"]: x for x in (tienda or vdp.shop_buscar)(q, "US")}
    vids = {}
    for orden, desde in BUSQUEDAS:
        d = (pedir or vdp._pedir)("/v1/tiktok/search/keyword", query=q, region="US", sort_by=orden, date_posted=desde, trim="true") or {}
        for v in (descubrir._aweme(x) for x in d.get("search_item_list") or d.get("aweme_list") or [] if isinstance(x, dict)):
            if v and v["play_count"] >= nv.PISO_VISTAS and not pp.es_negocio(v):
                vids.setdefault(str(v.get("id") or v.get("video_id") or v.get("url")), {**v, "url": semana.url_de(v)})
    return list(pubs.values())[:40], sorted(vids.values(), key=lambda v: -v["play_count"])[:60]


def comparar(q, ps, traido, bajar=None, matriz=None, mismos=None):
    """{id del producto: {"hermanos": [...], "videos": [...]}} de los que aparecen; None si no se pudo mirar (no es lo mismo que no haber)."""
    import clip_memoria
    import ia
    from trabajador import video_del_producto as vdp
    pubs, vids = traido
    if not pubs and not vids:
        return None
    todo = [("p", x, x["img"]) for x in pubs] + [("v", x, x.get("cover")) for x in vids]
    with ThreadPoolExecutor(8) as ex:
        fotos = list(ex.map(lambda u: (bajar or ia.bajar_imagen)(u) if u else None, [p["img"] for p in ps] + [t[2] for t in todo]))
    mias, otras = fotos[:len(ps)], fotos[len(ps):]
    idx = [i for i, b in enumerate(otras) if b]
    con_foto = [i for i, b in enumerate(mias) if b]
    if not idx or not con_foto:
        return None
    m = (matriz or clip_memoria.matriz)([mias[i] for i in con_foto], [otras[i] for i in idx])
    if not m:
        return None
    out = {str(ps[i].get("id")): None for i in range(len(ps)) if not mias[i]}   # sin foto no se sabe: se revisa como antes
    for i, fila in zip(con_foto, m):
        s = sorted(((x or 0, j) for x, j in zip(fila, idx)), reverse=True)
        cand = [j for x, j in s if todo[j][0] == "p" and x >= SE_PARECE_TIENDA][:4] + [j for x, j in s if todo[j][0] == "v" and x >= SE_PARECE_VIDEO][:4]
        r = (mismos or vdp.mismos)(mias[i], [otras[j] for j in cand], "fotos de publicaciones y portadas de videos de TikTok") if cand else {}
        her = [todo[cand[k]][1] for k, t in r.items() if todo[cand[k]][0] == "p" and t == "igual"]
        vs = [todo[cand[k]][1] for k in r if todo[cand[k]][0] == "v"]
        if her or vs:
            out[str(ps[i].get("id"))] = {"hermanos": sorted(her, key=lambda x: -(x.get("vendidos") or 0)), "videos": vs}
    return out


def redada(q, ps, **f):
    """Lo que encontró un tipo. {"q", "creditos", "vistos", "hallados": {id: ...}, "ciego": True si no se pudo mirar}."""
    from trabajador import video_del_producto as vdp
    antes = vdp.DETALLE.get("créditos usados", 0)
    try:
        traido = traer(q, f.get("pedir"), f.get("tienda"))
        h = comparar(q, ps, traido, f.get("bajar"), f.get("matriz"), f.get("mismos"))
        nota = {"publicaciones": len(traido[0]), "virales": len(traido[1])}
    except Exception as e:
        print("por tipo:", q, str(e)[:150], flush=True)
        h, nota = None, {"falla": str(e)[:100]}
    return {"q": q, "creditos": vdp.DETALLE.get("créditos usados", 0) - antes, "vistos": len(ps), "hallados": h or {}, "ciego": h is None, **nota}
