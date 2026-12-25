"""LA BÚSQUEDA (23-dic, reforma pedida por Luis): producto, video y proveedor son EXACTAMENTE lo mismo, o no entra.

La vieja buscaba un proveedor "parecido" al de TikTok y tomaba su variante más cara; después nadie comparaba los videos.
Ahora, por cada producto de hogar que se vende en TikTok Shop de EE. UU., en el orden de Luis (23-dic):

  1. PROVEEDOR PRIMERO, GRATIS (trabajador/proveedores.py): bodega en EE. UU.; si no hay, China en 7 días o menos. AliExpress es
     el principal y CJ el auxiliar. Tiene que cumplir ya stock, envío y 20 USD de ganancia. Sin eso no se gasta ni un crédito.
  2. Videos: 1 crédito trae los de las afiliadas. Los números de todos se miran gratis; si no quedan 3 que puedan ganar, se
     buscan en otras publicaciones del mismo producto; si ni así, ahí para.
  3. Ganador = nota 70+ (trabajador/nota_video.py), el piso de números y calidad visual 7 o más.
  4. LOS VIDEOS GANADORES ELIGEN LA VARIANTE entre las del proveedor (color, tamaño, niveles) y cada uno pasa un juicio
     estricto parte por parte. Antes de publicarse, dos miradas más contra la página ya hecha (trabajador/video_igual.py).
  5. Las cuentas finales de ESA variante, y otros vendedores de lo mismo quedan de respaldo.
  6. Lo que promete el video, el proveedor lo manda (kits, cantidades).
  7. Con 3 o más videos que pasaron todo, queda VALIDADO: la página se arma con esa variante y sus fotos.

Mientras no se encienda el modo automático (botón del panel) es un ENSAYO: guarda todo en versiones "x…", que la tienda y la fila no leen, y deja en /medios
las pruebas (foto del proveedor contra cuadros de cada video) para revisarlas a ojo en el panel. Solo IA gratis.

NO PARA (23-dic, Luis: "mínimo una o dos semanas, y que siga validando con el tiempo"): corre hasta tener META_DIAS de videos
comprobados y vuelve sola cuando bajan. Cada corrida APRENDE de las anteriores qué búsquedas dieron productos validados y qué
publicaciones nuestras rindieron, y con eso elige las siguientes (consultas_nuevas). Y se VIGILA: si una pieza se daña (no se
leen seguidores, la IA no contesta, los proveedores no responden) para sola y avisa, en vez de descartar todo y gastar créditos.
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

AUTO = "busqueda_automatica"   # marca en la base: encendida desde el panel, lo validado entra solo a la tienda y a la fila
META_DIAS = 14            # videos comprobados que siempre debe haber por delante (3 al día)
OBREROS = int(os.environ.get("BUSQUEDA_OBREROS", "3"))   # productos que se revisan a la vez, cada uno en su propio proceso
MAX_PRODUCTOS = 400       # mirar un producto es gratis hasta que tiene proveedor; solo ahí empieza a gastar créditos
QUIERO_VIDEOS = 12        # con menos de estos ganadores se buscan más videos del mismo producto
CREDITOS_CORRIDA = 3000   # tope por corrida
CREDITOS_DIA = int(os.environ.get("BUSQUEDA_CREDITOS_DIA", "2000"))   # 24-dic: con 600 (y 24 de más por corrida) el examen paró a las 5 p. m. con 15 productos listos y 23.264 créditos
CREDITOS_MIN = int(os.environ.get("BUSQUEDA_CREDITOS_MIN", "1500"))   # reserva que nunca se toca
CANDADO = 771225
OLVIDO_DIAS = 21          # un producto ya revisado se puede volver a mirar después (aparecen proveedores y videos nuevos)
PRECIO_MIN = 0.0          # 24-dic, 6:31 (Luis: "elimina esos parámetros"): el precio de otras tiendas no descarta nada
COMPARAR_COSTO = False    # ídem: que nos cueste más de lo que otros lo venden tampoco descarta. True lo vuelve a poner
FASE1 = int(os.environ.get("BUSQUEDA_FASE1", "3"))   # Orden 5, en tandas: 3 con proveedor y enseguida sus videos (Luis, 23-dic: "ver los resultados ahora"; antes 20)


# ---------- 1. ¿el proveedor lo tiene? ----------
def en_cj(p, tok, por_imagen=None, por_nombre=None, bajar=None, comparar=None):
    """pids de CJ cuya foto muestra este tipo de producto (igual o probable; la variante exacta se decide después)."""
    import gestor
    import ia
    from trabajador import video_del_producto as vdp
    bajar = bajar or ia.bajar_imagen
    por_nombre, en = por_nombre or gestor.cj_por_nombre, p.get("en") or p["titulo"][:40]
    cands = list((por_imagen or gestor.cj_por_imagen)(tok, p["img"]) or [])
    if len(cands) < 3:  # la búsqueda por nombre cuesta 60 puntos del cupo de CJ: solo si la foto no trajo suficientes
        cands += list(por_nombre(tok, en) or [])
    vistos = {}
    for c in cands:
        if c.get("img"):
            vistos.setdefault(str(c["pid"]), c)
    cands = list(vistos.values())[:20]
    ref = bajar(p["img"])
    if not ref or not cands:
        return []
    m = (comparar or vdp.mismos)(ref, [bajar(c["img"]) for c in cands], "fotos de productos de un proveedor mayorista")
    for i, t in m.items():
        cands[i]["igual"] = t == "igual"
    return [cands[i] for i, _ in sorted(m.items(), key=lambda x: (x[1] != "igual", -int(cands[x[0]].get("tiendas") or 0)))][:MAX_PIDS]


# ---------- 2. la variante la eligen los videos ----------
PROMPT_CUAL = """The VIDEO frames show one product being used. A supplier sells the numbered variants below (image and name).
Which variant is EXACTLY the item in the video? Same shape and design, same color, same material, same number of tiers/shelves/drawers/parts,
same size class, same way of fixing or closing (corner straps are not a fitted skirt). "Similar" is not enough. Count the parts one by one.
Some variants may be the SAME item in several sizes (bed sizes, cm or inches): a video seldom shows which size it is. Never answer null only because
the size is unclear: if the design, color, material and parts are exactly the same, choose the size that looks closest (Queen for bedding if you cannot tell).
{lista}
Answer ONLY JSON: {{"n": number or null, "motivo": "in Spanish, max 14 words"}}. null if none is exactly it."""


def _mirar(p, b):
    """El modelo que sacó 10 de 10 en el examen del 23-dic va primero; después, los de siempre."""
    import ia
    return ia.ver_json(p, b, max_tokens=500, gemini=list(dict.fromkeys(["gemini-3.1-flash-lite", "gemini-flash-lite-latest", "gemma-4-31b-it"] + ia.GEMINI_VISION)))


SIN_VER = "no se pudo comprobar: la IA no contestó"
TALLAS = re.compile(r"\d+([.,]\d+)?\s*[x*×]\s*\d+([.,]\d+)?(\s*[x*×]\s*\d+([.,]\d+)?)?\s*(cm|mm|inches|inch|in|ft)?|\d+([.,]\d+)?\s*(cm|mm|inches|inch|in|ft|\")|"
                    r"\b(california|cal|twin|full|queen|king|double|single|xx?l|x-?large|x-?small|extra|large|medium|small|size|[smlqkft])\b", re.I)


def _modelo(v):
    """La variante sin su talla: "450g Queen 60x80in" y "450g Twin 39x75in" son el mismo producto; "Black-3PCS" y "Black" no."""
    t = str(v.get("variantKey") or v.get("variantNameEn") or "").lower()
    return _unidades(v), re.sub(r"[^a-z0-9]+", " ", TALLAS.sub(" ", t)).strip()


def variante_del_video(mp4, variantes, imgs, ver=None):
    """Número (0..) de la variante que sale en el video, o None."""
    from trabajador import video_igual
    import ojos
    hs = video_igual.hojas(mp4) if mp4 else []
    if not hs:
        return None, "no se pudo comprobar: el video no abrió"
    lista = "\n".join(f"{i}. {str(v.get('variantKey') or '')[:80]}" for i, v in enumerate(variantes, 1))
    b = [x for i, h in enumerate(hs, 1) for x in (f"VIDEO frames, sheet {i}:", h)]
    b += [x for i, im in enumerate(imgs, 1) if im for x in (f"Variant {i}:", ojos._jpg(ojos._img(im), 420, 82))]
    try:
        o = (ver or _mirar)(PROMPT_CUAL.format(lista=lista), b)
        if not isinstance(o, dict) or "n" not in o:   # 24-dic: el silencio de la IA se anotaba como "ninguna es la del video" y botaba el producto
            return None, SIN_VER
        n = int(o["n"]) - 1
        return (n, str(o.get("motivo") or "")) if 0 <= n < len(variantes) else (None, "respuesta sin sentido")
    except Exception:
        return None, str((o if isinstance(locals().get("o"), dict) else {}).get("motivo") or "ninguna es exactamente la del video")[:120]


def _unidades(v):
    """Paquetes de 2, 3… no: la tienda vende de a uno y arma Buy 2 y Buy 3."""
    m = re.search(r"(\d+)\s*(pcs|pc|pieces|pack|set of)\b", str(v.get("variantKey") or v.get("variantNameEn") or ""), re.I)
    return int(m.group(1)) if m else 1


def elegir_con_videos(ops, ganadores, p, tok, bajar, mp4_de, cerrar, ver=None, minimo=3):
    """El primer proveedor (en el orden de Luis) que tiene EXACTAMENTE lo que muestran al menos `minimo` videos ganadores y cuyas
    cuentas cierran con esa variante. Si le quedan menos de la mitad de los videos, se mira también el siguiente.
    ({"op", "variante", "pv", "videos"}, motivo)."""
    mejor, porque = None, "ningún proveedor tiene exactamente el de los videos"
    for op in ops:
        vs = op["vs"]
        imgs = [bajar(v["variantImage"]) for v in vs]
        votos = {}
        for i, v in enumerate(ganadores):
            juntos = {}
            for n, x in votos.items():
                juntos[_modelo(vs[n])] = juntos.get(_modelo(vs[n]), 0) + len(x)
            if len(ganadores) - i + max([*juntos.values(), 0]) < minimo:
                break  # ya no alcanza: no gastar más IA en este proveedor
            n, motivo = variante_del_video(mp4_de(v["url"]), vs, imgs, ver)
            if n is None:
                v["otra"] = motivo
            else:
                votos.setdefault(n, []).append(v)
        grupos = {}   # dos videos del mismo modelo en tallas distintas son votos para el mismo producto; manda la talla más votada
        for n, suyos in sorted(votos.items(), key=lambda x: -len(x[1])):
            grupos.setdefault(_modelo(vs[n]), [n, []])[1].extend(suyos)
        for n, suyos in sorted(((n, x) for n, x in grupos.values()), key=lambda x: (-len(x[1]), _unidades(vs[x[0]]))):
            if len(suyos) < minimo or (mejor and len(suyos) <= len(mejor["videos"])):
                break
            pv, motivo = cerrar(op, vs[n])
            if pv:
                mejor = {"op": op, "variante": vs[n], "pv": pv, "videos": suyos}
                break
            porque = f"el producto exacto está en el proveedor, pero {motivo}"
        if mejor and 2 * len(mejor["videos"]) >= len(ganadores):
            break
    if not mejor and porque.startswith("ningún") and any(str(v.get("otra") or "").startswith("no se pudo") for v in ganadores):
        porque = SIN_VER   # no saber no es lo mismo que "no es": vuelve a mirarse
    return mejor, "" if mejor else porque


def variante_de_foto(foto, vs, imgs, ver=None):
    """Índice de la variante de otro vendedor que es exactamente la de la foto, o None."""
    import ojos
    lista = "\n".join(f"{i}. {str(v.get('variantKey') or '')[:80]}" for i, v in enumerate(vs, 1))
    b = ["Photo of the exact item (treat it as the VIDEO frames):", ojos._jpg(ojos._img(foto), 600, 85)]
    b += [x for i, im in enumerate(imgs, 1) if im for x in (f"Variant {i}:", ojos._jpg(ojos._img(im), 420, 82))]
    try:
        n = int((ver or _mirar)(PROMPT_CUAL.format(lista=lista), b)["n"]) - 1
        return n if 0 <= n < len(vs) else None
    except Exception:
        return None


def buscar_respaldos(e, ops, bajar, cerrar, ver=None, maximo=2):
    """Otros vendedores de la MISMA variante, con sus cuentas ya hechas: si el elegido se agota, se pasa a otro solo."""
    foto, out = bajar(e["pv"]["img"]), []
    for op in ops:
        if len(out) >= maximo:
            break
        if op["pid"] == e["op"]["pid"] or not foto:
            continue
        n = variante_de_foto(foto, op["vs"], [bajar(v["variantImage"]) for v in op["vs"]], ver)
        pv = cerrar(op, op["vs"][n])[0] if n is not None else None
        if pv:
            out.append({k: x for k, x in pv.items() if k not in ("ok", "respaldos", "coherente_ok")})
    return out


# ---------- 3. más videos del mismo producto ----------
PROMPT_FRASES = """Look at this supplier photo. Supplier title (often badly written, trust the PHOTO more): "{titulo}".
We need TikTok videos and TikTok Shop listings that show EXACTLY this item. Write 3 search phrases the way an American shopper or creator
would name it on TikTok (3 to 6 words each): 1) the everyday name of the item; 2) the name plus what makes THIS one different (shape, number of
tiers or pieces, material, how it folds or attaches); 3) what people say when they show it in use.
No brands, no sizes in cm, no color unless it defines the item. Write in "marca" ONLY a famous trademark or licensed character on the product (Stanley,
Disney, Nike, Dyson...). A small unknown seller name, a watermark or text over the photo is NOT a brand: leave "".
Answer ONLY JSON: {{"frases": ["...", "...", "..."], "marca": ""}}"""


def frases_de_la_foto(p, ver=None, bajar=None):
    """Cómo se busca ESTE producto en TikTok, escrito mirando su foto (23-dic, Luis: "buscar de manera adecuada para que aparezcan videos
    de ese producto exacto"). Los títulos de CJ son listas de palabras sueltas. ([frases], marca); sin IA, ([], "")."""
    import ia
    try:
        foto = (bajar or ia.bajar_imagen)(p["img"])
        o = (ver or (lambda t, b: ia.ver_json(t, b, max_tokens=300)))(PROMPT_FRASES.format(titulo=p["titulo"][:120]), [foto]) if foto else None
        fs = [re.sub(r"[^\w\s'-]", " ", str(x)).strip()[:60] for x in (o or {}).get("frases") or []]
        return [x for x in dict.fromkeys(fs) if len(x.split()) >= 2][:3], str((o or {}).get("marca") or "").strip()[:40]
    except Exception as e:
        print("frases de la foto:", str(e)[:120], flush=True)
        return [], ""


def mas_publicaciones(p, buscar=None, mismos=None, bajar=None, maximo=5, frases=None):
    """Otras publicaciones de TikTok Shop del MISMO producto (otra tienda, mismas fotos): 1 crédito por búsqueda, con el nombre corto y con el título."""
    import ia
    from trabajador import video_del_producto as vdp
    bajar = bajar or ia.bajar_imagen
    xs = {}
    for q in frases or dict.fromkeys((p.get("frases") or [p.get("en") or p["titulo"][:50], p["titulo"][:50]])[:2]):
        for x in [x for x in (buscar or vdp.shop_buscar)(q, "US") if x["id"] != str(p.get("id"))][:16]:
            xs.setdefault(x["id"], x)
    xs = list(xs.values())
    m = (mismos or vdp.mismos)(bajar(p["img"]), [bajar(x["img"]) for x in xs], "fotos de productos de TikTok Shop") if xs else {}
    p["parecidos"] = [xs[i] for i, t in m.items() if t != "igual"][:5]
    return sorted([xs[i] for i, t in m.items() if t == "igual"], key=lambda x: -(x.get("vendidos") or 0))[:maximo]


YA_PEDIDO = {}


def videos_por_frase(p, pedir=None, mismos=None, bajar=None, rapido=False):
    """Videos de TikTok EE. UU. del mismo producto que no están en la publicación: 3 créditos (23-dic: el cesto Lifewit se cayó por 2
    videos habiendo mirado solo 21; un producto que YA tiene proveedor merece una búsqueda a fondo). La portada solo elige candidatos; el
    juez de siempre decide después."""
    import ia
    from trabajador import descubrir, nota_video as nv, producto_primero as pp, semana, video_del_producto as vdp
    bajar = bajar or ia.bajar_imagen
    en, hallados = p.get("en") or p["titulo"][:50], {}
    fs = (p.get("frases") or []) + [en, en, p["titulo"][:50]][len(p.get("frases") or []):]
    for q, orden, desde in ((fs[0], "most-liked", "last-6-months"), (fs[1], "relevance", "last-6-months"), (fs[2], "most-liked", "all-time"))[:1 if rapido else 3]:
        try:
            if pedir is None and (q, orden, desde) in YA_PEDIDO:  # la misma búsqueda no se paga dos veces
                d = YA_PEDIDO[(q, orden, desde)]
            else:
                d = (pedir or vdp._pedir)("/v1/tiktok/search/keyword", query=q, region="US", sort_by=orden, date_posted=desde, trim="true") or {}
                if pedir is None and d:
                    while len(YA_PEDIDO) > 4:
                        YA_PEDIDO.pop(next(iter(YA_PEDIDO)))
                    YA_PEDIDO[(q, orden, desde)] = d
        except Exception as e:
            print("videos por frase:", str(e)[:120], flush=True)
            continue
        for v in (descubrir._aweme(x) for x in d.get("search_item_list") or d.get("aweme_list") or [] if isinstance(x, dict)):
            if v:
                hallados.setdefault(str(v.get("id") or v.get("video_id") or v.get("url")), v)
    vs = list(hallados.values())
    vs = [{**v, "url": semana.url_de(v)} for v in vs if v["play_count"] >= nv.PISO_VISTAS and not pp.es_negocio(v)][:40]
    m = (mismos or vdp.mismos)(bajar(p["img"]), [bajar(v["cover"]) if v.get("cover") else None for v in vs], "portadas de videos de TikTok") if vs else {}
    return [vs[i] for i in m]


# ---------- 4. pruebas para revisar a ojo ----------
def guardar_prueba(version, producto, i, mp4, medios=None):
    """Cuadros del video en /medios/busqueda/… (se ven en el panel al lado de la foto del proveedor)."""
    from trabajador import video_igual
    hs = video_igual.hojas(mp4)
    if not hs:
        return ""
    slug = re.sub(r"[^a-z0-9]+", "-", producto.lower())[:40]
    nombre = f"busqueda/{version}/{slug}-{i}.jpg"
    f = Path(medios or os.environ.get("MEDIOS_DIR", "/medios")) / nombre
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(hs[0])
    return nombre


# ---------- un producto de punta a punta ----------
def recorte_del_video(mp4, nombre):
    """El producto recortado de un cuadro del medio del video, o None."""
    import ia
    import ojos
    fs = ojos.frames(mp4) if mp4 else []
    for i in (len(fs) // 3, 2 * len(fs) // 3):
        r = ia.recortar_producto(fs[i], nombre) if fs else None
        if r:
            return r
    return None


SIN_MIRAR = ("no se pudo", "calidad visual sin revisar", "no se pudo comprobar")   # no se supo, que no es lo mismo que "no sirve"


def fase1(p, tok, version="x", f=None, anotar=None):
    """FASE 1 (Orden 5): solo el proveedor. Pasa con stock, envío, precio desde PRECIO_MIN en otras tiendas. Los respaldos se buscan y se anotan, no se exigen."""
    import radar
    from trabajador import proveedores, video_del_producto as vdp
    from trabajador import nota_video as nv
    f = {"opciones": None, "mas": lambda p, qs=None: mas_publicaciones(p, frases=qs), "frase": lambda p: videos_por_frase(p, rapido=True), "frases": frases_de_la_foto, **(f or {})}
    anotar = anotar or (lambda *a: None)
    ops_de = f["opciones"] or (lambda p: proveedores.opciones(p, tok, en_cj, radar.cj_get, radar.cj_post, anotar=anotar))
    t0, gastados = time.time(), vdp.DETALLE.get("créditos usados", 0)
    r = {"producto": p["nombre"], "consulta": p.get("consulta"), "titulo": p["titulo"], "region": "US", "vendidos": p.get("vendidos") or 0, "url": p["url"], "img": p["img"],
         "precio": p.get("precio"), "videos_total": 0, "sirven": 0, "venden": 0, "ganadores": 0, "valido": False, "videos": [], "motivos": {}, "fase": 1,
         "proveedor": {"ok": False, "motivo": "sin revisar"}, "pasos": []}

    def fin(motivo, paso):
        r.update(motivo=motivo, paso=paso, minutos=round((time.time() - t0) / 60, 1), creditos=vdp.DETALLE.get("créditos usados", 0) - gastados)
        return r
    if not p.get("fijo") and (p.get("precio") or 0) < PRECIO_MIN:  # lo más barato de comprobar, primero
        return fin(f"en otras tiendas vale ${p.get('precio') or 0:.2f}: menos de ${PRECIO_MIN:.0f}", "ticket")
    hermanos = []
    if p.get("fijo"):  # estrategia de Luis (15:50): el catálogo ya trae stock y precio; lo primero es saber si tiene videos (1 a 3 créditos)
        ciegas = vdp.DETALLE.get("fotos sin IA", 0)
        fs, marca = f["frases"](p)
        if marca:
            return fin(f"trae la marca {marca} impresa", "marca")
        if fs:
            p = {**p, "frases": fs, "en": fs[0]}
            r["pasos"].append("buscado en TikTok como: " + " / ".join(fs))
        # por etapas (Luis: "optimiza los gastos sin perder potencia"): 1 crédito; si no basta, otro; y el tercero solo si algo se pareció
        qs = list(dict.fromkeys((fs or [p.get("en") or p["titulo"][:50]]) + [p["titulo"][:50]]))[:2]
        hermanos, videos = p.get("hermanos_tipo") or [], len(p.get("videos_tipo") or [])   # lo que ya encontró la búsqueda por tipo
        if not hermanos and videos < nv.MIN_GANADORES:
            hermanos = f["mas"](p, qs[:1])
        if not hermanos and videos < nv.MIN_GANADORES:
            ya = {v["url"] for v in p.get("videos_tipo") or []}
            videos += sum(1 for v in f["frase"](p) if not isinstance(v, dict) or v.get("url") not in ya)
            if videos < nv.MIN_GANADORES and (videos or p.get("parecidos")) and qs[1:]:
                hermanos = f["mas"](p, qs[1:])
        if not hermanos and videos < nv.MIN_GANADORES:
            if vdp.DETALLE.get("fotos sin IA", 0) > ciegas:  # no poder mirar no es lo mismo que no haber
                r["reintentar"] = "la IA que mira fotos no contestó"
            return fin("no hay videos de este producto en TikTok" if not r.get("reintentar") else r["reintentar"], "videos")
        ref = hermanos or p.get("parecidos") or []
        precios = sorted(float(x["precio"]) for x in ref if x.get("precio"))
        p = {**p, "precio": precios[len(precios) // 2] if precios else 0.0, "url": ref[0]["url"] if ref else p["url"], "vendidos": (ref[0].get("vendidos") if ref else 0) or 0,
             "hermanos": [{"url": x["url"]} for x in hermanos]}
        r.update(precio=p["precio"], url=p["url"], vendidos=p["vendidos"])
        if p["precio"] and p["precio"] < PRECIO_MIN:
            return fin(f"en otras tiendas vale ${p['precio']:.2f}: menos de ${PRECIO_MIN:.0f}", "ticket")
    ops, por_que = ops_de(p)
    if not ops:
        r["proveedor"]["motivo"] = por_que
        if proveedores.NO_CONTESTA in por_que or proveedores.FALTA_CJ in por_que:
            r["reintentar"] = por_que
        return fin("sin proveedor: " + por_que, "proveedor")
    n = proveedores.distintos(ops)
    r["pasos"].append(f"{n} vendedor(es) del mismo producto que cumplen")
    if n <= proveedores.RESPALDO_OBLIGATORIO:
        if proveedores.FALTA_CJ in por_que:
            r["reintentar"] = por_que
        return fin(f"tiene proveedor, pero ninguno es exactamente el mismo producto", "respaldos")
    # equilibrio (23-dic 15:27): sin ningún tope entraron cajas que nos cuestan 204 USD y otros venden a 34
    caben = [x for x in ops if not COMPARAR_COSTO or not p["precio"] or (x.get("puesto") or 0) <= p["precio"]]
    if not caben:
        return fin(f"nos cuesta ${min(x.get('puesto') or 0 for x in ops):.2f} y en otras tiendas lo venden a ${p['precio']:.2f}", "caro")
    ops, n = caben, proveedores.distintos(caben)
    o = ops[0]
    r["ops"] = [{**x, "vs": x["vs"][:15]} for x in ops[:6]]
    r["p"] = {k: x for k, x in p.items() if k not in ("parecidos", "ops")}
    r["resumen1"] = {"fuente": o["fuente"], "origen": o["origen"], "stock": o.get("stock"), "dias": o["dias"], "envio": o["envio"], "puesto": o.get("puesto"),
                     "nota": o.get("nota"), "respaldos": n - 1, "link": o.get("link"), "img": o.get("img")}
    return fin("", "con_proveedor")


def probar(p, tok, version="x", f=None, anotar=None):
    """f: funciones de repuesto para las pruebas. anotar(regla, detalle, sirvió): bitácora de reacciones."""
    import ia
    import radar
    from trabajador import ensayo_usa as eu, escucha_usa, nota_video as nv, proveedores, simulacro, video_del_producto as vdp, video_igual
    f = {"opciones": None, "medir": eu.medir_videos, "bajar": ia.bajar_imagen, "mp4": simulacro._mp4, "ver": None, "cerrar": None, "mas": mas_publicaciones, "frase": videos_por_frase, "recorte": recorte_del_video, "desde_foto": proveedores.desde_foto,
         "videos_de": vdp.shop_videos, "promesas": eu.revisar_promesas, "prueba": guardar_prueba, "juzgar": video_igual.juzgar, **(f or {})}
    anotar = anotar or (lambda *a: None)
    ops_de = f["opciones"] or (lambda p: proveedores.opciones(p, tok, en_cj, radar.cj_get, radar.cj_post, anotar=anotar))
    cerrar_v = f["cerrar"] or (lambda o, v: proveedores.cerrar(o, v, p, tok, radar.cj_get, radar.cj_post))
    t0, gastados = time.time(), vdp.DETALLE.get("créditos usados", 0)
    r = {"producto": p["nombre"], "consulta": p.get("consulta"), "titulo": p["titulo"], "region": "US", "vendidos": p.get("vendidos") or 0, "url": p["url"], "img": p["img"],
         "precio": p.get("precio"), "videos_total": 0, "sirven": 0, "venden": 0, "ganadores": 0, "valido": False, "videos": [], "motivos": {},
         "proveedor": {"ok": False, "motivo": "sin revisar"}, "pasos": []}

    def fin(motivo, paso):
        r["motivo"], r["paso"], r["minutos"] = motivo, paso, round((time.time() - t0) / 60, 1)
        r["creditos"] = vdp.DETALLE.get("créditos usados", 0) - gastados
        simulacro.MP4S.clear()
        return r
    ops, por_que = (p["ops"], "") if p.get("ops") else ops_de(p)   # fase 2: el proveedor ya quedó definido en la fase 1
    if not ops:
        r["proveedor"]["motivo"] = por_que
        if proveedores.NO_CONTESTA in por_que or proveedores.FALTA_CJ in por_que:
            r["reintentar"] = por_que
        return fin("sin proveedor: " + por_que, "proveedor")
    hermanos = p.get("hermanos") or []
    if p.get("fijo") and not p.get("ops"):  # segunda puerta: ya hay proveedor; ¿alguien lo vende en TikTok Shop, a cuánto y con qué videos?
        hermanos = f["mas"](p)
        cerca = [x for x in p.get("parecidos") or [] if x.get("precio")]
        if not hermanos and not cerca:
            return fin("nadie vende este mismo producto en TikTok Shop", "videos")
        # sin publicación idéntica todavía puede haber videos virales del producto: se buscan por la frase, con el precio de los parecidos
        precios = sorted(float(x["precio"]) for x in hermanos or cerca if x.get("precio"))
        p = {**p, "precio": precios[len(precios) // 2] if precios else 0.0, "url": (hermanos or cerca)[0]["url"], "vendidos": (hermanos or cerca)[0].get("vendidos") or 0}
        r.update(precio=p["precio"], url=p["url"], vendidos=p["vendidos"])
        ops = proveedores.a_precio(ops, p) if p["precio"] else []
        if not ops:
            return fin(f"en TikTok Shop vale ${p['precio']:.2f}: no dan las cuentas" if p["precio"] else "TikTok Shop no dice el precio", "cuentas")
    o = ops[0]
    r["pasos"].append(f"{len(ops)} proveedor(es) que cumplen; primero {o['fuente']} {'🇺🇸' if o['origen'] == 'US' else '🇨🇳'} ({o['dias']} días)")
    if p.get("fijo"):
        suyos = {v["url"]: v for x in hermanos for v in f["videos_de"](x["url"], "US")}
        vids, voces = f["medir"](p, r, vids=list(suyos.values()), minimo=nv.MIN_GANADORES, portada=False)
    else:
        vids, voces = f["medir"](p, r, minimo=nv.MIN_GANADORES, portada=False)
    # 24-dic: el que llega del álbum ya trae sus videos y el álbum le irá sumando otros: con uno ganador no se paga por buscar más
    if sum(1 for v in vids if v.get("ganador")) < (1 if "videos_tipo" in p and p.get("fijo") else QUIERO_VIDEOS):  # el mismo producto en otras tiendas y en la búsqueda de TikTok
        vistos, otros = {v["url"] for v in vids}, []
        lotes = [lambda x=x: f["videos_de"](x["url"], "US") for x in ([] if p.get("fijo") else f["mas"](p))] + [lambda: p.get("videos_tipo") or []]
        for lote in lotes + ([] if p.get("fijo") and p.get("videos_tipo") else [lambda: f["frase"](p)]):   # el que viene del álbum no paga otra búsqueda
            nuevos = [v for v in lote() if v["url"] not in vistos]
            vistos |= {v["url"] for v in nuevos}
            otros += nuevos
        if otros:  # los que se quedaron a medias por falta de compañía vuelven a contar, junto con los nuevos
            medias = [v for v in vids if v.get("motivo") and v["motivo"].startswith(eu.A_MEDIAS)]
            vids = [v for v in vids if v not in medias]
            a, b = f["medir"](p, r, vids=medias + otros, minimo=max(1, nv.MIN_GANADORES - sum(1 for v in vids if v.get("ganador"))), portada=False)
            vids, voces = vids + a, voces + b
            anotar("faltan_videos", p["titulo"][:80], any(v.get("ganador") for v in a))
    con_nota = [v for v in vids if v.get("ganador")]
    r["pasos"].append(f"{len(vids)} videos, {len(con_nota)} ganadores")

    def cerrar(motivo, paso):
        ganan = [v for v in vids if v.get("ganador")]
        r["ganadores"] = len(ganan)
        r["valido"] = not motivo and len(ganan) >= nv.MIN_GANADORES
        r["sirven"] = len(ganan) if r["valido"] else 0
        r["venden"] = sum(1 for v in ganan if v.get("vende")) if r["valido"] else 0
        for v in vids:
            if v.get("motivo"):
                k = re.sub(r"\(.*?\)|\d+", "", v["motivo"].split(":")[0]).strip()
                r["motivos"][k] = r["motivos"].get(k, 0) + 1
        r["videos"] = [{"url": v["url"], "vistas": v["play_count"], "autor": (v.get("author") or {}).get("unique_id"),
                        "texto": str(v.get("title") or "")[:100], "idioma": v.get("idioma"), "motivo": v.get("motivo"), "ganador": bool(v.get("ganador")),
                        "nota": (v.get("medidas") or {}).get("nota"), "medidas": v.get("medidas"), "vende": v.get("vende"), "promete": v.get("promete"),
                        "igual": v.get("igual"), "por_que": v.get("por_que"), "prueba": v.get("prueba"),
                        "pide": (v.get("comentarios") or {}).get("pide"), "leidos": (v.get("comentarios") or {}).get("leidos")} for v in vids]
        dudas = [v for v in vids if not v.get("ganador") and str(v.get("motivo") or "").startswith(SIN_MIRAR)]
        if not r["valido"] and dudas and len(ganan) + len(dudas) >= nv.MIN_GANADORES and paso != "riesgo":
            r["reintentar"] = f"{len(dudas)} videos no se pudieron revisar"
        r["casi"] = not r["valido"] and not r.get("reintentar") and paso in ("videos", "final") and 1 <= len(ganan) < nv.MIN_GANADORES
        return fin(motivo or ("" if r["valido"] else f"solo {len(ganan)} video(s) del producto exacto; hacen falta {nv.MIN_GANADORES}"), paso)
    if len(con_nota) < nv.MIN_GANADORES:
        return cerrar(f"solo {len(con_nota)} video(s) con nota de ganador; hacen falta {nv.MIN_GANADORES}", "videos")
    con_nota.sort(key=lambda v: -(v["medidas"].get("nota") or 0))
    e, motivo = elegir_con_videos(ops, con_nota[:10], p, tok, f["bajar"], f["mp4"], cerrar_v, f["ver"], nv.MIN_GANADORES)
    if not e and motivo.startswith("ningún proveedor"):  # los videos mandan: buscar al proveedor de lo que se ve en ellos
        ya, nuevas = {o["pid"] for o in ops}, []
        for v in con_nota[:2]:
            foto_v = f["recorte"](f["mp4"](v["url"]), p.get("en") or p["titulo"][:60])
            if foto_v:
                try:
                    nuevas += [o for o in f["desde_foto"](p, foto_v, ya) if o["pid"] not in ya]
                except Exception as err:
                    print("proveedor desde el video:", str(err)[:120], flush=True)
                ya |= {o["pid"] for o in nuevas}
        if nuevas:
            e, m2 = elegir_con_videos(sorted(nuevas, key=proveedores.orden)[:4], con_nota[:10], p, tok, f["bajar"], f["mp4"], cerrar_v, f["ver"], nv.MIN_GANADORES)
            motivo, ops = m2 or motivo, ops + nuevas
        anotar("video_manda", p["titulo"][:80], bool(e))
    if not e:
        r["proveedor"]["motivo"] = motivo
        if motivo.startswith("no se pudo"):
            r["reintentar"] = motivo
        return cerrar(motivo, "cuentas" if "está en el proveedor" in motivo else "variante")
    pv = r["proveedor"] = e["pv"]
    r["pasos"].append(f"variante de los videos: {pv['variante'][:60]}")
    foto = [f["bajar"](pv["img"])]
    votaron = {v["url"] for v in e["videos"]}
    for i, v in enumerate(con_nota, 1):
        if v["url"] in votaron:  # eligió esta variante entre todas; ahora el juicio estricto, parte por parte, dos veces (24-dic: con una pasó un topper de tiras por uno de funda)
            v["igual"], v["por_que"] = f["juzgar"](f["mp4"](v["url"]), foto, p.get("en") or p["titulo"][:80], pv["variante"], f["ver"], 2)
        else:
            v["igual"], v["por_que"] = None if str(v.get("otra") or "").startswith("no se pudo") else "no", v.get("otra") or "muestra otra variante u otro modelo"
        try:
            v["prueba"] = f["prueba"](version, p["nombre"], i, f["mp4"](v["url"]))
        except Exception:
            v["prueba"] = ""
        if v["igual"] != "si":
            v["ganador"] = False
            v["motivo"] = ("no es exactamente lo que manda el proveedor: " if v["igual"] else "no se pudo comprobar que sea el mismo: ") + v["por_que"]
    r["pasos"].append(f"{sum(1 for v in con_nota if v['igual'] == 'si')} videos del producto exacto")
    if sum(1 for v in con_nota if v["igual"] == "si") >= nv.MIN_GANADORES:
        pv["respaldos"] = buscar_respaldos(e, ops, f["bajar"], cerrar_v, f["ver"])
        r["pasos"].append(f"{len(pv['respaldos'])} proveedor(es) de respaldo")
    f["promesas"](p, r, vids)
    r["voces"] = escucha_usa.limpiar(voces)[:400]
    malo = escucha_usa.riesgo(voces)
    return cerrar(malo or "", "riesgo" if malo else "final")


# ---------- la corrida ----------
CONSULTAS_35 = ["folding laundry cart", "collapsible storage wagon", "blackout curtains", "weighted blanket", "over the toilet storage", "garment rack foldable", "bed sheets set queen",
                "washable area rug", "cookware organizer expandable", "sofa cover stretch", "foldable step stool", "folding shoe cabinet", "bamboo drying rack folding", "shower curtain set hotel",
                "wall mounted folding desk", "pegboard kitchen organizer", "mattress topper", "duvet cover set", "foldable storage bench", "retractable clothesline", "expandable dish rack",
                "closet system hanging shelves", "pet stairs foldable", "patio umbrella cover", "folding camping table", "outdoor rug", "couch cushion support", "throw blanket oversized",
                "kitchen mat cushioned set", "rolling utility cart foldable", "wall mounted shoe rack", "magnetic knife holder", "pot rack hanging", "folding bookshelf"]
CONSULTAS_MAS = ["storage rack", "shoe rack", "over the door organizer", "under sink organizer", "laundry basket", "spice rack", "drying rack", "shower caddy",
                 "storage bins", "vegetable chopper", "dish rack", "wall shelf", "trash can", "pet bed", "entryway bench", "garden tools",
                 "pantry organizer", "fridge organizer", "drawer organizer", "closet hangers", "blanket storage", "window cleaner tool", "lint remover", "ironing board",
                 "bath mat", "shower curtain", "bed sheets organizer", "coat rack", "bedside table", "folding table", "wine rack", "bread box",
                 "pan organizer rack", "sink strainer", "oil sprayer bottle", "food storage containers", "ice cube tray", "cutting board set", "utensil holder", "knife holder",
                 "car trunk organizer", "tool organizer", "garage hooks", "planter pots", "outdoor storage", "patio furniture cover", "bird feeder", "garden hose holder",
                 "cat litter mat", "dog bowl stand", "pet stairs", "curtain rods", "throw pillow covers", "wall hooks", "makeup organizer", "jewelry organizer",
                 "toilet paper holder stand", "soap dispenser", "toothbrush holder", "towel rack", "dusting tool", "broom holder", "vacuum storage bags", "door draft stopper"]
# 24-dic (Luis): "añade muchos que tengan algo de conexión con el hogar… que tengan el ICP de siempre". Misma clienta, más temas. Siguen fuera
# químicos, cosméticos, comida, bebés y niños, aparatos eléctricos y marcas (PROMPT_FILTRO).
CONSULTAS_CERCA = ["travel organizer bags", "packing cubes", "tote bag large", "crossbody bag women", "toiletry bag hanging", "jewelry box", "car seat gap organizer", "car back seat organizer",
                   "car cup holder expander", "desk organizer", "laptop stand", "monitor stand riser", "cable organizer", "notebook planner organizer", "bookshelf small", "picture frames set",
                   "wall art decor", "artificial plants", "vases for flowers", "candle holders", "string light hooks outdoor", "throw pillows", "table runner", "placemats set", "coffee mug holder", "coffee bar accessories",
                   "glass cups with lids and straws", "tumbler with handle", "water bottle", "lunch box adults", "salad container to go", "baking tools set", "silicone baking mat", "measuring cups set", "garlic press",
                   "can opener manual", "meal prep containers", "charcuterie board", "cake stand", "party serving tray", "gift wrapping organizer", "christmas tree storage bag", "craft storage organizer", "sewing kit box",
                   "yoga mat", "resistance bands set", "foam roller", "silk pillowcase", "hair towel wrap", "shower cap", "bath pillow", "foot scrubber shower", "slippers for women house", "robe women plush",
                   "dog leash hands free", "dog car seat cover", "cat scratching post", "cat tree", "pet carrier", "slow feeder dog bowl", "pet hair remover", "raised garden bed", "plant stand", "watering can", "garden kneeler",
                   "beach towel", "picnic blanket", "camping chair", "cooler bag", "umbrella windproof", "shoe cleaning kit brush", "reusable grocery bags", "medicine organizer box", "luggage tags"]
POR_TANDA = 24
SOBRAN_MIN = 15          # con 15 o más sin revisar se sigue con esos, sin gastar créditos en otra lista


def con_proveedor(db):
    """Fase 1 cumplida: productos con proveedor y respaldos cuyos videos todavía no se han buscado (lo último que se supo de cada uno)."""
    hace = max(REVISION, f"x{dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=5):%Y%m%d%H%M%S}")
    ficha, ult = {}, {}
    for v, c, x in resultados(db):
        if c == "__productos__":
            ficha.update({(v, p["nombre"]): str(p.get("id")) for p in x})
        elif not c.startswith("__") and (v, c) in ficha:
            ult[ficha[(v, c)]] = (v, x)
    return [{**x["p"], "ops": x["ops"], "intento": 1} for v, x in ult.values() if x.get("paso") == "con_proveedor" and v > hace and x.get("ops")]


def sobrantes(db):
    """Lo que quedó sin revisar en las listas de fase 1 de los últimos 2 días: al completar la fase 1 la lista se corta y no se vuelve a pagar."""
    hace = max(REVISION, f"x{dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=2):%Y%m%d%H%M%S}")
    listas, vistos, malas = {}, set(), set()
    for v, c, x in resultados(db):
        if c == "__productos__":
            listas[v] = x
        elif c == "__fin__":
            if str(x.get("por_que")).startswith(CAMBIO):
                malas.add(v)
        elif not c.startswith("__"):
            vistos.add((v, c))
    ids = {str(p.get("id")) for v, ps in listas.items() for p in ps if (v, p["nombre"]) in vistos}
    out = {}
    for v, ps in listas.items():
        if v > hace and v not in malas:
            out.update({str(p["id"]): p for p in ps if not p.get("ops") and str(p.get("id")) not in ids})
    return list(out.values())


def fase_de(db, version):
    from trabajador import ensayo_usa as eu
    return 2 if any(p.get("ops") for p in eu.leer_version(db, version).get("__productos__") or []) else 1


def versiones(db):
    return [v for (v,) in db.execute("SELECT version FROM bm.ensayo_shop WHERE version LIKE 'x20%%b' AND clave='__productos__' ORDER BY version").fetchall()]


def resultados(db):
    """[(version, clave, datos)] de todas las corridas con este método."""
    return [(v, c, d if isinstance(d, (dict, list)) else json.loads(d)) for v, c, d in db.execute(
        "SELECT version, clave, datos FROM bm.ensayo_shop WHERE version LIKE 'x20%%b' ORDER BY version, orden").fetchall()]


def lecciones(db):
    """{búsqueda: {vistos, proveedor, validados, videos, motivos}}: lo que ya enseñó cada búsqueda."""
    out = {}
    for _, c, x in resultados(db):
        if c.startswith("__") or not x.get("consulta"):
            continue
        t = out.setdefault(x["consulta"], {"vistos": 0, "proveedor": 0, "validados": 0, "videos": 0, "motivos": {}})
        t["vistos"] += 1
        t["proveedor"] += x.get("paso") not in ("proveedor", "respaldos", "caro", "marca", "error")
        t["validados"] += bool(x.get("valido"))
        t["videos"] += int(x.get("sirven") or 0)
        if not x.get("valido"):
            t["motivos"][x.get("paso") or "error"] = t["motivos"].get(x.get("paso") or "error", 0) + 1
    return out


PROMPT_CONSULTAS = """We search TikTok Shop US for generic HOME products to resell (kitchen, cleaning, organization, bathroom, laundry, bedroom, pets, patio).
A product is VALIDATED only if a supplier with a US warehouse has the exact item, it still leaves 20 USD of profit, and 2+ affiliate videos of it went viral.
US shipping is charged by size and weight: foldable, flat or light items work; bulky boxes do not.
Results so far per search phrase (seen / with supplier / validated):
{tabla}
Our own posts that got the most views: {propios}
Write {n} NEW search phrases (2 to 4 English words, the name of a product type) most likely to validate: close relatives of what validated, items that usually sell
for 25 to 120 USD, foldable, flat or light to ship, very visual on video. No brands, electronics, batteries, chemicals, cosmetics, food, baby or kids items. Do not repeat: {usadas}
Answer ONLY JSON: {{"frases": ["..."]}}"""


def _propios(db):
    try:
        return [t for (t,) in db.execute("SELECT coalesce(p.titulo, r.producto) FROM bm.rendimiento r LEFT JOIN bm.usa_productos p ON p.producto = r.producto OR p.titulo = r.producto "
                                         "GROUP BY 1 ORDER BY sum(r.vistas) DESC LIMIT 5").fetchall() if t]
    except Exception:
        return []


def consultas_nuevas(db, pensar=None):
    """Las búsquedas de esta corrida: hasta la mitad pensadas con lo aprendido, y el resto de la lista fija que falte por usar."""
    from trabajador import ensayo_usa as eu
    veces = {}
    for v, c, x in resultados(db):
        if c == "__consultas__" and v > REVISION:   # las de antes no contaron con el catálogo de CJ
            for q in x:
                veces[q] = veces.get(q, 0) + 1
    usadas = set(veces)
    les, ia_qs = lecciones(db), []
    if sum(t["vistos"] for t in les.values()) >= 20:
        tabla = "\n".join(f"- {q}: {t['vistos']} / {t['proveedor']} / {t['validados']}" for q, t in sorted(les.items(), key=lambda z: (-z[1]["validados"], -z[1]["proveedor"]))[:40])
        try:
            if pensar is None:
                import ia
                pensar = ia.texto
            o = pensar(PROMPT_CONSULTAS.format(tabla=tabla, propios="; ".join(_propios(db)) or "none yet", n=POR_TANDA // 2, usadas=", ".join(sorted(usadas))[:1500]))
            o = o if isinstance(o, dict) else json.loads(str(o)[str(o).index("{"):str(o).rindex("}") + 1])
            ia_qs = [q for q in dict.fromkeys(str(x).strip().lower()[:40] for x in o.get("frases") or []) if q and q not in usadas][:POR_TANDA // 2]
        except Exception as e:
            print("consultas con IA:", str(e)[:120], flush=True)
    fijas = [q for q in CONSULTAS_35 + eu.CONSULTAS + CONSULTAS_MAS if q not in usadas and q not in ia_qs]
    if len(ia_qs) + len(fijas) < POR_TANDA:  # se acabó la lista: vuelve a las que más validaron
        val = lambda q: les.get(q, {}).get("validados", 0)
        fijas += sorted((q for q in veces if q not in fijas and q not in ia_qs), key=lambda q: (-val(q), veces[q]))   # página siguiente de cada una
    return (ia_qs + fijas)[:POR_TANDA]


def productos(ya, consultas):
    """Los más vendidos de TikTok Shop EE. UU. para esas búsquedas (1 crédito cada una), sin repetir nombre."""
    from trabajador import ensayo_usa as eu
    out, vistos = eu.productos(ya, consultas, MAX_PRODUCTOS), set()
    for p in out:
        while p["nombre"].lower() in vistos:
            p["nombre"] += " bis"
        vistos.add(p["nombre"].lower())
    return sorted(out, key=lambda p: -p["vendidos"])


def activa(db):
    return bool(db.execute("SELECT 1 FROM bm.semana_marcas WHERE clave=%s", (AUTO,)).fetchone())


def encender(db, si=True):
    """Modo automático. Al encenderlo, lo que ya estaba validado entra de una vez."""
    if not si:
        db.execute("DELETE FROM bm.semana_marcas WHERE clave=%s", (AUTO,))
        return []
    db.execute("INSERT INTO bm.semana_marcas (clave) VALUES (%s) ON CONFLICT DO NOTHING", (AUTO,))
    return [c for v, c, x in resultados(db) if not c.startswith("__") and x.get("valido") and not x.get("activado") and activar(db, v, c)[0]]


def _version(db):
    vs = versiones(db)
    return vs[-1] if vs else None


def terminada(db, v):
    return bool(db.execute("SELECT 1 FROM bm.ensayo_shop WHERE version=%s AND clave='__fin__'", (v,)).fetchone())


def videos_por_delante(db):
    """Videos comprobados listos para salir + los validados que esperan aprobación."""
    listos = db.execute("SELECT count(*) FROM bm.usa_videos v LEFT JOIN bm.usa_productos p ON p.producto = v.producto WHERE v.estado = 'pendiente' "
                        "AND (v.igual = 'si' OR (v.igual IS NULL AND EXISTS (SELECT 1 FROM bm.ensayo_shop e WHERE e.version LIKE 'ux%%' AND e.clave = v.producto))) "
                        "AND NOT coalesce((p.datos->>'archivado')::boolean, false) AND NOT coalesce((p.datos->>'agotado')::boolean, false)").fetchone()[0]
    esperan = db.execute("SELECT coalesce(sum((datos->>'sirven')::int), 0) FROM bm.ensayo_shop WHERE version LIKE 'x20%%b' AND left(clave, 2) <> '__' "
                         "AND datos->>'valido' = 'true' AND NOT (datos ? 'activado')").fetchone()[0]
    return int(listos) + int(esperan)


def pendiente(db):
    """(versión a seguir o nueva, None) si hay que correr; (None, motivo) si no."""
    from trabajador import ensayo_usa as eu
    db.execute("CREATE TABLE IF NOT EXISTS bm.semana_marcas (clave text PRIMARY KEY, creada timestamptz DEFAULT now())")
    from trabajador import usa
    db.execute(usa.SQL)
    if dt.datetime.now(dt.timezone.utc) < NO_ANTES:
        return None, "programada para las 4:00 a. m. (Colombia) del 24 de diciembre"
    v = _version(db)
    if v and v < REVISION and not terminada(db, v):
        db.execute("INSERT INTO bm.ensayo_shop (version, clave, orden, datos) VALUES (%s,'__fin__',9999,%s) ON CONFLICT DO NOTHING",
                   (v, json.dumps({"validos": 0, "vistos": 0, "usados": 0, "por_que": f"{CAMBIO}: esa lista se armó con el método anterior", "alto": False})))
        v = None
    if v and not terminada(db, v):
        return v, None
    n = videos_por_delante(db)
    if n >= META_DIAS * eu.POR_DIA_REAL:
        return None, f"hay {n} videos comprobados por delante ({n // eu.POR_DIA_REAL} días): no hace falta buscar"
    from trabajador import reacciones
    fines = db.execute("SELECT datos, extract(epoch FROM now() - creado) / 3600, creado FROM bm.ensayo_shop WHERE version LIKE 'x20%%b' AND clave='__fin__' "
                       "AND creado > now() - interval '24 hours' ORDER BY creado DESC").fetchall()
    cuando = fines[0][2] if fines else None
    fines = [(d if isinstance(d, dict) else json.loads(d), float(h)) for d, h, _ in fines]
    if fines and fines[0][0].get("alto"):
        vuelve = reacciones.cuando_volver(fines[0][0].get("por_que"), cuando)
        if dt.datetime.now(dt.timezone.utc) < vuelve:
            return None, f"paró por una falla ({fines[0][0].get('por_que')}); vuelve a intentar a las {vuelve.astimezone(dt.timezone(dt.timedelta(hours=-5))):%H:%M}"
    if fines and not fines[0][0].get("validos") and fines[0][0].get("fase") != 1 and fines[0][1] < 0.15 and not (
            str(fines[0][0].get("por_que")).startswith(CAMBIO) and not (len(fines) > 1 and str(fines[1][0].get("por_que")).startswith(CAMBIO))):
        return None, "la última no validó nada: espero diez minutos antes de otra"
    if sum(int(d.get("usados") or 0) for d, _ in fines) >= CREDITOS_DIA:
        return None, f"se llegó al tope de {CREDITOS_DIA} créditos del día"
    return f"x{dt.datetime.now(dt.timezone.utc):%Y%m%d%H%M%S}b", None  # b: proveedor primero (las del 23-dic en la mañana, solo con CJ, no cuentan)


INTENTOS, ESPERA_REINTENTO_MIN = 3, 20
NO_ANTES = dt.datetime(2026, 12, 24, 9, 0, tzinfo=dt.timezone.utc)   # Luis, 23-dic: "que la haga a las 4 a. m.", con la IA (3 a. m.) y CJ (7 p. m.) renovados
REVISION = "x20261224160000b"    # lo que se cayó en el proveedor ANTES se vuelve a mirar: ahora se encuentran 3 veces más vendedores. Una lista a medias de antes, se cierra


def de_antes(db):
    """Productos que merecen otra mirada sin volver a gastar en buscarlos: los que no se pudieron revisar y, a los 7 días, los que casi."""
    hace7 = f"x{dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=7):%Y%m%d%H%M%S}"
    ficha, ult = {}, {}
    for v, c, x in resultados(db):
        if c == "__productos__":
            ficha.update({(v, p["nombre"]): p for p in x})
        elif not c.startswith("__") and (v, c) in ficha:
            p = ficha[(v, c)]
            ult[str(p.get("id"))] = (v, p, x)
    out = []
    for v, p, x in ult.values():
        if x.get("valido"):
            continue
        n = int(p.get("intento") or 1)
        if x.get("reintentar") and ("cupo" in str(x["reintentar"]) or n < INTENTOS):  # esperar el cupo no gasta intentos
            out.append({**p, "intento": n + ("cupo" not in str(x["reintentar"])), "falta_cj": "cupo" in str(x["reintentar"])})
        elif x.get("casi") and v < hace7:
            out.append({**p, "intento": 1})
    return out[:30]


def perdonado(x):
    """¿Se cayó por una regla que Luis ya quitó?"""
    return x.get("paso") == "ticket" and not PRECIO_MIN or x.get("paso") == "caro" and not COMPARAR_COSTO \
        or x.get("paso") == "riesgo" and "trae la marca" in str(x.get("motivo"))


def perdonados(db):
    """Los de CJ que se cayeron por una regla que ya no existe y no se han vuelto a mirar. Primero los que tumbó el precio: esos ya se sabe
    que están en TikTok."""
    ficha, ult = {}, {}
    for v, c, x in resultados(db):
        if c == "__productos__":
            ficha.update({(v, p["nombre"]): p for p in x})
        elif not c.startswith("__") and (v, c) in ficha:
            ult[str(ficha[(v, c)].get("id"))] = (ficha[(v, c)], x)
    xs = [(p, x) for p, x in ult.values() if perdonado(x) and (p.get("fijo") or {}).get("fuente") == "CJ"]
    return [p for p, x in sorted(xs, key=lambda z: z[1].get("paso") == "riesgo")]


def poner_perdonados(db, version):
    """Los pone de primeros en la lista de esta corrida."""
    from trabajador import ensayo_usa as eu
    d = eu.leer_version(db, version)
    ps = d.get("__productos__") or []
    estan = {str(p.get("id")) for p in ps if p["nombre"] in d}   # ya mirados en esta misma corrida: van en la siguiente
    nuevos = [p for p in perdonados(db) if str(p.get("id")) not in estan]
    ids, nombres, frente = {str(p.get("id")) for p in nuevos}, {p["nombre"].lower() for p in ps}, []
    for p in nuevos:
        while p["nombre"].lower() in nombres:
            p = {**p, "nombre": p["nombre"] + " bis"}
        nombres.add(p["nombre"].lower())
        frente.append(p)
    if frente:
        eu.guardar(db, "__productos__", -1, frente + [p for p in ps if str(p.get("id")) not in ids])
    return len(frente)


def ya_vistos(db):
    viejo = f"x{dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=OLVIDO_DIAS):%Y%m%d%H%M%S}"
    ps, malos, vistos = {}, set(), set()   # solo cuenta lo que SÍ se revisó: lo que quedó en lista al parar no se pierde
    for v, c, x in resultados(db):
        if v < viejo:
            continue
        if c == "__productos__":
            ps.update({(v, p["nombre"]): str(p.get("id")) for p in x})
        elif not c.startswith("__"):
            vistos.add((v, c))
            if x.get("paso") == "error" or v < REVISION and x.get("paso") == "proveedor" or perdonado(x):  # un error nuestro no descarta el producto
                malos.add((v, c))
    return {i for k, i in ps.items() if k in vistos and k not in malos}


PRECIO_COMODO = 35.0


def giro(db):
    """¿Hubo cambio de rumbo hoy y desde entonces nada ha validado?"""
    for pq, validos in db.execute("SELECT datos->>'por_que', coalesce(datos->>'validos', '0') FROM bm.ensayo_shop WHERE version LIKE 'x20%%b' AND clave='__fin__' "
                                  "AND creado > now() - interval '24 hours' ORDER BY creado DESC").fetchall():
        if validos != "0":
            return False
        if str(pq).startswith(CAMBIO):
            return True
    return False


def de_la_tienda(db):
    """Tercera puerta: los productos que la tienda ya tuvo. Sus videos ya ganaron una vez; falta comprobar, con las reglas de hoy, que
    haya un proveedor con exactamente ese producto. Pasan por las mismas pruebas que cualquiera y se miran una sola vez."""
    out = {}
    for (d,) in db.execute("SELECT datos FROM bm.ensayo_shop WHERE version LIKE 'u%%' AND version NOT LIKE 'ux%%' AND left(clave, 2) <> '__' "
                           "AND (datos->>'valido' = 'true' OR coalesce(datos->>'sirven', '0') <> '0') ORDER BY creado DESC").fetchall():
        x = d if isinstance(d, dict) else json.loads(d)
        i = (re.findall(r"\d{12,}", str(x.get("url") or "")) or [str(x.get("url") or "")])[-1]
        if i and x.get("img") and x.get("titulo") and i not in out:
            out[i] = {"id": i, "nombre": x.get("producto") or x["titulo"][:50], "titulo": x["titulo"], "en": x.get("en") or x.get("consulta") or x["titulo"][:40], "url": x["url"], "img": x["img"],
                      "precio": float(x.get("precio") or 0), "vendidos": x.get("vendidos") or 0, "consulta": x.get("consulta")}
            pv = x.get("proveedor") or {}
            if pv.get("fuente") == "CJ" and pv.get("pid"):  # ya se sabe cuál es en CJ: se parte de su ficha y su foto
                out[i].update(id=f"cj:{pv['pid']}", img=pv.get("img") or x["img"], precio=0.0,
                              fijo={"fuente": "CJ", "pid": str(pv["pid"]), "img": pv.get("img") or x["img"], "nombre": pv.get("nombre") or x["titulo"], "tiendas": int(pv.get("pedidos") or 0)})
    return list(out.values())


COSTO_COMODO = 25.0   # Luis, 24 dic: CJ es para ticket bajo y medio


def turno_de(p):
    """Orden de Luis (24 dic): primero EE. UU. hasta 25 USD de costo, luego EE. UU. más caros y China de último. Solo ordena, no descarta.
    Lo que ya se intentó una vez sigue al final."""
    f = p.get("fijo") or {}
    if (p.get("intento") or 1) >= 2:
        return 3
    if f.get("pais") == "CN":
        return 2
    if f.get("pais") == "US":
        return 0 if (f.get("costo_lista") or 999) <= COSTO_COMODO else 1
    return 0


def armar_lista(db, qs, buscar, buscar_catalogo, precio_min):
    """Las dos puertas juntas: de lo más vendido al proveedor, y del proveedor a lo más vendido. Lo que quedó pendiente va al final: ya se
    miró una vez, y lo nuevo tiene más probabilidad."""
    import radar
    from trabajador import proveedores
    ae = proveedores.usa_ae()
    ya, sin_cj = ya_vistos(db), radar.cj_sin_cupo()
    antes = [p for p in de_antes(db) if not (sin_cj and p.get("falta_cj"))]   # lo que solo espera a CJ vuelve cuando CJ tenga cupo
    casa = [p for p in de_la_tienda(db) if str(p["id"]) not in ya]
    if not ae:  # con 7 días de máximo solo entra CJ: no se pagan búsquedas que no pueden dar nada
        antes, casa = ([p for p in xs if (p.get("fijo") or {}).get("fuente") == "CJ" and not sin_cj] for xs in (antes, casa))
    ps = [p for p in (buscar(ya, qs) if ae else []) if not p.get("precio") or p["precio"] >= precio_min]
    cat = [p for p in buscar_catalogo(ya, qs)]
    out, nombres = [], set()
    ps.sort(key=lambda p: ((p.get("precio") or 0) < PRECIO_COMODO, -(p.get("vendidos") or 0)))   # con envío de EE. UU. y 20 USD de ganancia, lo barato casi nunca da
    if giro(db):  # cambio de rumbo: de verdad primero los que ya tienen proveedor
        mezcla = cat + ps
    else:
        mezcla = [x for par in __import__("itertools").zip_longest(ps, cat) for x in par if x]
    for p in casa + mezcla + antes:
        while p["nombre"].lower() in nombres:
            p = {**p, "nombre": p["nombre"] + " bis"}
        nombres.add(p["nombre"].lower())
        out.append(p)
    return out[:MAX_PRODUCTOS]


PAGINA = {}   # búsqueda → página de CJ que toca: cuando una búsqueda se repite, trae los 40 siguientes


def paginas(db, qs):
    n = {}
    for v, c, x in resultados(db):
        if c == "__consultas__" and v > REVISION:
            for q in x:
                n[q] = n.get(q, 0) + 1
    PAGINA.clear()
    PAGINA.update({q: n[q] + 1 for q in qs if q in n})


def del_catalogo(ya, qs):
    """Productos que ya están en bodegas de EE. UU., pasados por el mismo filtro de nicho y seguridad. Gratis."""
    import ojos
    import radar
    from trabajador import ensayo_usa as eu, proveedores
    try:
        tok = radar.cj_token()
    except BaseException as e:
        if isinstance(e, KeyboardInterrupt):
            raise
        tok = ""
    radar.RESERVA[0] = radar.CUPO_TIENDA
    xs, out = sorted(proveedores.catalogo(qs, tok, ya, cj_get=radar.cj_get, pagina=PAGINA), key=lambda p: (turno_de(p), -p["vendidos"]))[:2 * MAX_PRODUCTOS], []
    for k in range(0, len(xs), 80):
        out += eu._filtrar(ojos, xs[k:k + 80])
    return out


def salud(datos):
    """Motivo para PARAR si una pieza se dañó. El 23-dic una corrida descartó 300 videos porque ya no se podían leer los seguidores:
    parecía que nada servía y era una falla nuestra."""
    xs = [x for x in datos.values() if isinstance(x, dict) and x.get("paso")]
    if len(xs) >= 10 and sum(1 for x in xs if "no contestó" in str(x.get("motivo"))) >= 0.7 * len(xs):
        return "los proveedores no responden"
    if len(xs) >= 6 and sum(1 for x in xs if x["paso"] == "error") >= 0.7 * len(xs):
        return "errores del sistema: " + str(next(x["motivo"] for x in xs if x["paso"] == "error"))[:120]
    ms = [v.get("medidas") or {} for x in xs for v in x.get("videos") or [] if (v.get("medidas") or {}).get("vistas", 0) >= 100_000]
    ms = [m for m in ms if "compartidos" in m]
    if len(ms) >= 30:
        for campo, nombre in (("seguidores", "los seguidores de los creadores"), ("compartidos", "los números de los videos")):
            if sum(1 for m in ms if m.get(campo) is None) >= 0.6 * len(ms):
                return f"no puedo leer {nombre}"
    cs = [m for m in ms if "calidad_visual" in m]
    if len(cs) >= 12 and sum(1 for m in cs if m["calidad_visual"] is None) >= 0.7 * len(cs):
        return "la IA gratis no contesta (sin cupo por ahora)"
    return ""


def tomar(db, version, nombre):
    """True si este obrero se queda con el producto (nadie más lo está revisando)."""
    return bool(db.execute("INSERT INTO bm.busqueda_turnos (version, producto, hasta) VALUES (%s,%s, now() + interval '45 minutes') "
                           "ON CONFLICT (version, producto) DO UPDATE SET hasta = EXCLUDED.hasta WHERE bm.busqueda_turnos.hasta < now() RETURNING 1", (version, nombre)).fetchone())


def _limpios(db, version):
    from trabajador import ensayo_usa as eu
    return {k: v for k, v in eu.leer_version(db, version).items() if not k.startswith("__")}


CAMBIO = "cambio de rumbo"


def por_que_parar(db, datos):
    """Motivo para no tomar más productos, o ''."""
    from trabajador import ensayo_usa as eu, reacciones, video_del_producto as vdp
    n = videos_por_delante(db)
    if n >= META_DIAS * eu.POR_DIA_REAL:
        return f"meta cumplida: {n} videos comprobados"
    if sum(int(x.get("creditos") or 0) for x in datos.values()) >= CREDITOS_CORRIDA:
        return "tope de créditos de la corrida"
    quedan = vdp.DETALLE.get("créditos que quedan")
    if quedan is not None and quedan < CREDITOS_MIN:
        return "quedan pocos créditos"
    import radar
    from trabajador import proveedores
    if not proveedores.usa_ae() and radar.cj_sin_cupo():
        return "FALLA: se acabó el cupo de CJ de hoy"
    import ia
    if ia.sin_vista():
        return "FALLA: la IA gratis no contesta (sin cupo por ahora)"
    mal = salud(datos)
    if mal:
        return f"FALLA: {mal}"
    fase = fase_de(db, eu.VERSION)
    if fase == 1 and len(con_proveedor(db)) >= FASE1:
        return f"fase 1 lista: {FASE1} productos con proveedor y respaldos"
    r = reacciones.resumen_de(datos.values())
    total = sum(r.values())
    if total >= 18 and not r.get("valido") and r.get("proveedor", 0) >= 0.75 * total and not any(p.get("fijo") for p in eu.leer_version(db, eu.VERSION).get("__productos__") or []):
        return f"{CAMBIO}: {r['proveedor']} de {total} se cayeron en el proveedor"   # no terminar una lista que ya se ve que no da
    return ""


TIPO = "__tipo__"
SIN_TIPO = "no aparece en los videos virales de su tipo"


def tipos_de(db, version, d):
    """{tipo: productos de CJ de esa búsqueda que nadie ha mirado}. No entran los que ya se sabe que están en TikTok (cayeron por una regla quitada)."""
    ya, out = {str(p.get("id")) for p in perdonados(db)}, {}
    for p in d.get("__productos__") or []:
        if (p.get("fijo") or {}).get("pais") and p.get("consulta") and not p.get("ops") and (p.get("intento") or 1) < 2 and "videos_tipo" not in p and p["nombre"] not in d and str(p.get("id")) not in ya:
            out.setdefault(p["consulta"], []).append(p)
    return out


def mirar_tipos(db, version, redada=None):
    """Cada obrero toma tipos hasta que no quede ninguno. Lo que no aparece en los videos de su tipo se descarta sin gastar un crédito más."""
    from trabajador import ensayo_usa as eu, por_tipo
    orden = {p["nombre"]: i for i, p in enumerate(eu.leer_version(db, version).get("__productos__") or [])}
    for q in list(tipos_de(db, version, eu.leer_version(db, version))):
        d = eu.leer_version(db, version)
        if TIPO + q in d or not tomar(db, version, TIPO + q):
            continue
        if por_que_parar(db, _limpios(db, version)):
            db.execute("DELETE FROM bm.busqueda_turnos WHERE version=%s AND producto=%s", (version, TIPO + q))
            return
        ps = tipos_de(db, version, d).get(q) or []
        r = (redada or por_tipo.redada)(q, ps) if len(ps) >= 4 else {"q": q, "ciego": True, "hallados": {}, "creditos": 0, "vistos": len(ps)}   # para 3 o menos sale mejor uno por uno
        gasto = r.get("creditos") or 0
        for p in ps:
            if not r["ciego"] and str(p.get("id")) not in r["hallados"]:
                eu.guardar(db, p["nombre"], orden.get(p["nombre"], 0), {"producto": p["nombre"], "titulo": p["titulo"], "consulta": q, "url": p.get("url"), "img": p.get("img"), "paso": "videos", "motivo": SIN_TIPO,
                           "valido": False, "sirven": 0, "venden": 0, "ganadores": 0, "videos": [], "creditos": gasto, "proveedor": {"ok": False, "motivo": "sin revisar"}})
                gasto = 0   # los créditos del tipo se anotan una sola vez
        eu.guardar(db, TIPO + q, 9000, r)
        print(f"= {q}: {len(r['hallados'])} de {len(ps)} aparecen en TikTok · {r.get('creditos')} créditos", flush=True)


def con_tipo(p, d):
    """El producto con lo que ya le encontró la búsqueda de su tipo."""
    q = p.get("consulta")
    if not (p.get("fijo") or {}).get("pais") or not q or p.get("ops") or (p.get("intento") or 1) >= 2:
        return p
    h = ((d.get(TIPO + q) or {}).get("hallados") or {}).get(str(p.get("id")))
    return {**p, "hermanos_tipo": h["hermanos"], "videos_tipo": h["videos"]} if h else p


def obrero(db, version, tok=None, probar_fn=None, enviar=None):
    """Toma productos uno por uno hasta que no queden o se cumpla la meta. Varios a la vez no se pisan."""
    from trabajador import ensayo_usa as eu
    if enviar is None:
        from trabajador import avisar
        enviar = avisar.enviar
    if tok is None:
        import radar
        try:
            tok = radar.cj_token()
        except BaseException as e:  # sin CJ se sigue con AliExpress, que es el principal
            if isinstance(e, KeyboardInterrupt):
                raise
            print("CJ:", str(e)[:120], flush=True)
            tok = ""
    eu.VERSION, eu._EN_CORRIDA[0] = version, True
    from trabajador import reacciones
    anota = lambda regla, det="", ok=None: reacciones.anotar(db, regla, det, ok)
    ps = eu.leer_version(db, version)["__productos__"]
    if not probar_fn:
        mirar_tipos(db, version)
        for _ in range(60):   # los tipos que tiene otro obrero: se espera a que termine, hasta 15 minutos
            d = eu.leer_version(db, version)
            if all(TIPO + q in d for q in tipos_de(db, version, d)) or por_que_parar(db, _limpios(db, version)):
                break
            time.sleep(15)
    hechos_tipo = eu.leer_version(db, version)
    for i, p in enumerate(ps):
        p = con_tipo(p, hechos_tipo)
        datos = _limpios(db, version)
        if p["nombre"] in datos or not tomar(db, version, p["nombre"]):
            continue
        if por_que_parar(db, datos):
            db.execute("DELETE FROM bm.busqueda_turnos WHERE version=%s AND producto=%s", (version, p["nombre"]))
            return
        try:
            r = probar_fn(p, tok, version) if probar_fn else (probar if p.get("ops") else fase1)(p, tok, version, anotar=anota)
            if not probar_fn and r.get("paso") == "con_proveedor":  # sin esperar tandas: sus videos, de una vez
                r = {**(r2 := probar({**r["p"], "ops": r["ops"]}, tok, version, anotar=anota)), "creditos": int(r.get("creditos") or 0) + int(r2.get("creditos") or 0)}
        except Exception as e:
            r = {"producto": p["nombre"], "titulo": p["titulo"], "consulta": p.get("consulta"), "error": str(e)[:200], "sirven": 0, "venden": 0, "valido": False,
                 "motivo": "error: " + str(e)[:120], "paso": "error", "videos": [], "proveedor": {"ok": False, "motivo": "error"}}
        eu.guardar(db, p["nombre"], i, r)
        if int(p.get("intento") or 1) > 1:
            anota("no_se_pudo_mirar" if not r.get("casi") else "casi", p["titulo"][:80], bool(r.get("valido")))
        if r.get("valido"):
            pv = r.get("proveedor") or {}
            entro = activar(db, version, p["nombre"])[0] if activa(db) else False
            enviar(f"✅ Producto validado: {p['titulo'][:70]}\n{r.get('sirven')} videos del producto exacto · {pv.get('fuente')} "
                   f"{'🇺🇸 bodega EE. UU.' if pv.get('origen') == 'US' else '🇨🇳 China'} · se vende a ${pv.get('venta')} · ganas ${pv.get('ganancia')}\n"
                   + ("Ya entra a la tienda y a la fila." if entro else "Míralo en el panel (Búsqueda de productos) y toca Aprobar para que entre a la tienda y a la fila."))
        print(f"· {p['nombre']}: {'VALIDADO' if r.get('valido') else r.get('motivo')} · {r.get('minutos')} min · {r.get('creditos')} créditos", flush=True)


def ultimos_resumenes(db, n=3):
    from trabajador import reacciones
    xs = {}
    for v, c, x in resultados(db):
        if not c.startswith("__"):
            xs.setdefault(v, []).append(x)
    return [reacciones.resumen_de(xs[v]) for v in sorted(xs, reverse=True)[:n]]


def hay_cupo_cj():
    """Con 7 días de máximo todo sale de CJ: sin cupo no se empieza. Una consulta de stock (la más barata) refresca cuántos puntos quedan."""
    import radar
    from trabajador import proveedores
    if proveedores.usa_ae():
        return True
    try:
        radar.cj_get(radar.cj_token(), "/product/stock/queryByVid", vid="1")
    except BaseException as e:
        if isinstance(e, KeyboardInterrupt):
            raise
        print("CJ:", str(e)[:120], flush=True)
        return False
    return not radar.cj_sin_cupo()


def correr(db, version, buscar=None, tok=None, probar_fn=None, enviar=None, pensar=None, buscar_catalogo=None):
    """Una corrida: elige qué buscar, reparte entre los obreros y cierra con el resumen."""
    from trabajador import ensayo_usa as eu, reacciones, video_del_producto as vdp
    if enviar is None:
        from trabajador import avisar
        enviar = avisar.enviar
    db.execute("CREATE TABLE IF NOT EXISTS bm.busqueda_turnos (version text, producto text, hasta timestamptz NOT NULL, PRIMARY KEY (version, producto))")
    db.execute("DELETE FROM bm.busqueda_turnos")  # solo hay una corrida a la vez: lo que quedó tomado es de una que se reinició
    eu.VERSION, eu._EN_CORRIDA[0] = version, True
    if "__productos__" not in eu.leer_version(db, version):
        aj = reacciones.ajustes(ultimos_resumenes(db))
        if aj["regla"]:
            reacciones.anotar(db, aj["regla"], f"precio mínimo ${aj['precio_min']:.0f}" if aj["regla"] == "falta_proveedor" else "")
        if buscar is None and not hay_cupo_cj():
            return {"nota": "CJ sin cupo: sigue sola cuando se renueve"}   # no gasta créditos ni da por usadas estas búsquedas
        from trabajador import cruces
        album = buscar is None and cruces.manda(db)
        import presupuesto
        cupo = presupuesto.quedan("busqueda_exacta") if album and not presupuesto.puede_pagar("busqueda_exacta") else None
        if cupo is not None and cupo < 25:   # un examen gasta unas 20 miradas: no se empieza sin con qué terminar
            return {"nota": "sin cupo de IA para el examen final: sigue a las 3 a. m."}
        cruzados = cruces.listos(db, maximo=cruces.LOTE if cupo is None else max(1, cupo // 20)) if album and cruces.cuantos(db) >= cruces.MIN_LOTE else []
        if album and not cruzados:
            return {"nota": "esperando cruces: el especialista sigue buscando parejas"}   # no se gasta en revisar productos sin video
        listos = [] if album else con_proveedor(db)
        fase2 = len(listos) >= FASE1
        quedan = [] if fase2 or album else sobrantes(db)
        qs = [] if fase2 or album or len(quedan) >= SOBRAN_MIN else consultas_nuevas(db, pensar)
        if qs and buscar is None:  # con pocos puntos, pocas búsquedas: que alcance para confirmar los que sí tengan videos
            import radar
            libres = radar.cj_libres()
            if libres is not None:
                qs = qs[:max(1, libres // 400)]
        paginas(db, qs)
        ps = cruzados if album else listos if fase2 else quedan if not qs else armar_lista(db, qs, buscar or productos, buscar_catalogo or ((lambda ya, qs: []) if buscar else del_catalogo), max(PRECIO_MIN, aj["precio_min"]))
        if aj["primero"] == "videos":  # donde ya hubo ganadores, primero
            buenas = {q for q, t in lecciones(db).items() if t["validados"]}
            ps.sort(key=lambda p: (p.get("intento", 1) < 2, p.get("consulta") not in buenas, -(p.get("vendidos") or 0)))
        if not fase2:
            ps.sort(key=turno_de)
        if not ps:
            return {"nota": "ScrapeCreators no devolvió productos"}
        eu.guardar(db, "__consultas__", -2, qs)
        eu.guardar(db, "__productos__", -1, ps)
        if album:
            eu.guardar(db, "__album__", -3, {"cruzados": len(ps)})
        enviar(f"🔗 {len(ps)} productos ya cruzados con sus videos pasan al examen final: videos ganadores, proveedor y juez estricto." if album else
               f"🎬 Fase 2: ya hay {len(ps)} productos con proveedor y respaldo. Ahora les busco los videos ganadores, comparados contra las fotos de su proveedor." if fase2 else
               f"🔎 Empecé una búsqueda{'' if activa(db) else ' (nada entra a la tienda sin tu aprobación)'}: {len(ps)} productos de CJ, {OBREROS} a la vez.\n"
               "A cada uno le busco sus videos y los comparo con la foto del proveedor.")
    if fase_de(db, version) == 1 and not (eu.leer_version(db, version).get("__album__")) and poner_perdonados(db, version):
        print("vuelven a mirarse los que tumbó una regla que ya no existe", flush=True)
    if probar_fn or OBREROS <= 1:
        obrero(db, version, tok, probar_fn, enviar)
    else:
        hijos = [subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--obrero", version], cwd=str(RAIZ)) for _ in range(OBREROS)]
        for h in hijos:
            h.wait()
    datos = _limpios(db, version)
    alto = por_que_parar(db, datos)
    if not datos:
        return {"nota": "ningún obrero pudo trabajar"}
    fin = {"validos": sum(1 for x in datos.values() if x.get("valido")), "vistos": len(datos), "creditos": vdp.DETALLE.get("créditos que quedan"),
           "usados": sum(int(x.get("creditos") or 0) for x in datos.values()) + (0 if "__album__" in eu.leer_version(db, version) else POR_TANDA), "por_que": alto, "alto": alto.startswith("FALLA"),
           "por_delante": videos_por_delante(db), "fase": 1 if any(x.get("paso") == "con_proveedor" for x in datos.values()) else 2, "con_proveedor": len(con_proveedor(db))}
    eu.guardar(db, "__fin__", 9999, fin)
    if alto.startswith(CAMBIO):
        reacciones.anotar(db, "cambio_de_rumbo", alto.split(": ", 1)[1], True)
        enviar(f"🔀 Cambié de rumbo: {alto.split(': ', 1)[1]}. En vez de terminar esa lista, empiezo por proveedores que ya cumplen y les busco los videos.")
        return {"nota": alto, **fin}
    if fin["alto"]:
        reacciones.anotar(db, reacciones.clase_de_falla(alto), alto)
        reacciones.repetida(db, alto.replace("FALLA: ", ""), enviar)
    enviar(resumen(datos, fin, activa(db)))
    return {"nota": f"{fin['validos']} validados de {len(datos)}", **fin}


# ---------- activar un producto ----------
def activar(db, version, producto):
    """Pasa UN producto validado a la tienda y a la fila, sin esperar a que termine la búsqueda (23-dic, Luis: "hoy todo
    enseguida"). Lo copia, con el calendario de sus videos exactos, a una versión "ux…", que es lo que leen usa.subir y
    usa.cargar. (True, nombre) o (False, motivo). Tocar dos veces el botón no lo duplica."""
    from trabajador import ensayo_usa as eu, usa
    db.execute(usa.SQL)
    x = eu.leer_version(db, version).get(producto)
    if not isinstance(x, dict) or producto.startswith("__"):
        return False, "ese producto ya no está en la búsqueda"
    if x.get("activado"):
        return True, x["activado"]
    if not x.get("valido") or not (x.get("proveedor") or {}).get("ok"):
        return False, "ese producto no pasó las pruebas"
    exactos = [v for v in x.get("videos") or [] if v.get("ganador") and v.get("igual") == "si"]
    from trabajador import nota_video as nv
    if len(exactos) < nv.MIN_GANADORES:
        return False, f"no tiene {nv.MIN_GANADORES} videos del producto exacto"
    # un nombre que nadie haya usado: el de un producto viejo (u otra variante) no puede heredar su página ni sus videos
    usados = {str(n).lower() for (n,) in db.execute("SELECT producto FROM bm.usa_productos UNION SELECT producto FROM bm.usa_alias UNION "
                                                    "SELECT producto FROM bm.usa_videos UNION SELECT clave FROM bm.ensayo_shop WHERE version LIKE 'u%%'").fetchall()}
    nombre, n = producto, 2
    while nombre.lower() in usados:
        nombre, n = f"{producto} {n}", n + 1
    y = {**x, "producto": nombre, "videos": exactos, "videos_fuera": [{"url": v["url"]} for v in x.get("videos") or [] if v not in exactos], "sirven": len(exactos), "ganadores": len(exactos),
         "venden": sum(1 for v in exactos if v.get("vende"))}
    destino = f"ux{version[1:]}-{re.sub(r'[^a-z0-9]+', '-', nombre.lower())[:40]}"
    with db.transaction():
        for i, (clave, d) in enumerate(((nombre, y), ("__calendario__", eu.calendario([y])))):
            db.execute("INSERT INTO bm.ensayo_shop (version, clave, orden, datos) VALUES (%s,%s,%s,%s)",
                       (destino, clave, i, json.dumps(d, ensure_ascii=False, default=str)))
        # un video exacto que estaba en la fila con el producto equivocado pasa al correcto (los ya publicados no se repiten)
        db.execute("UPDATE bm.usa_videos SET producto = %s, estado = 'pendiente', franja = NULL, igual = NULL, igual_firma = NULL, igual_motivo = NULL "
                   "WHERE publicado IS NULL AND video = ANY(%s)", (nombre, [q["url"] for q in exactos]))
        db.execute("UPDATE bm.ensayo_shop SET datos = %s WHERE version = %s AND clave = %s",
                   (json.dumps({**x, "activado": nombre}, ensure_ascii=False, default=str), version, producto))
    try:  # que suba ya, sin esperar la vuelta de cada hora
        from trabajador import cola
        cola.encolar(db, "usa_subir", {"modo": "subir"}, clave=f"usa_subir:{destino}")
    except Exception as err:
        print("usa_subir:", str(err)[:160], flush=True)
    return True, nombre


PASOS = {"caro": "nos cuesta más de lo que otros lo venden", "respaldos": "ningún vendedor con el producto exacto", "ticket": "ticket bajo (menos de 15 USD en otras tiendas)", "con_proveedor": "con proveedor, esperando sus videos", "proveedor": "sin proveedor que cumpla (gratis, sin gastar créditos)", "videos": "ningún video ganador", "variante": "ningún proveedor tiene el mismo modelo o color", "cuentas": "no dan las cuentas (stock, envío o precio)",
         "marca": "trae la marca de otro", "riesgo": "las compradoras dicen que se daña", "final": "ningún video resultó ser el producto exacto", "error": "error"}


def por_que_caen(datos):
    """[(motivo, cuántos videos)] de los que no ganaron, y con qué nota mínima habría cuántos productos con video (como mucho: a los que
    no llegaban ni con todo perfecto no se les midió lo demás)."""
    from trabajador import nota_video as nv
    m, vara = {}, {}
    for x in datos.values():
        vs = x.get("videos") or []
        for v in vs:
            if v.get("motivo"):
                k = re.sub(r"\(.*?\)|:.*", "", re.sub(r"nota \d+", "nota baja", str(v["motivo"]))).strip()
                m[k] = m.get(k, 0) + 1
        tope = [float((v.get("medidas") or {}).get("nota") or (re.findall(r"máximo (\d+)", str(v.get("motivo"))) or [100 if v.get("ganador") else 0])[0]) for v in vs]
        for n in (70, 65, 60, 55, 50):
            vara[n] = vara.get(n, 0) + (sum(1 for t in tope if t >= n) >= nv.MIN_GANADORES)
    return sorted(m.items(), key=lambda z: -z[1]), vara


def resumen(datos, fin, automatica=False):
    vs = [x for x in datos.values() if x.get("valido")]
    if fin.get("fase") == 1:  # Orden 4: por qué se cae cada uno
        hoy = [x for x in datos.values() if x.get("paso") == "con_proveedor"]
        l = [f"📦 Fase 1: {fin.get('con_proveedor', 0)} de {FASE1} productos con proveedor y respaldo. En esta corrida entraron {len(hoy)} de {fin['vistos']}."]
        l += [f"✅ {x['titulo'][:50]} · {x['resumen1']['fuente']} {'🇺🇸' if x['resumen1']['origen'] == 'US' else '🇨🇳'} · {x['resumen1']['dias']} días · puesto ${x['resumen1']['puesto']} · {x['resumen1']['respaldos']} respaldos"
              for x in hoy[:12]]
        c = {}
        for x in datos.values():
            if x.get("paso") != "con_proveedor":
                k = re.sub(r"[$]?[\d.,]+", "N", str(x.get("motivo") or "error").split(" · ")[0])[:70]
                c[k] = c.get(k, 0) + 1
        if c:
            l.append("Por qué se cayeron:\n" + "\n".join(f"• {k}: {n}" for k, n in sorted(c.items(), key=lambda z: -z[1])[:6]))
        if fin.get("alto"):
            l.append(f"🛑 Paré sola. {fin['por_que']}. Lo que ya pasó queda guardado; sigo desde ahí.")
        return "\n".join(l + [f"Créditos usados: {fin.get('usados')}."])
    l = [f"🎯 Búsqueda terminada: {fin['validos']} validados de {fin['vistos']} productos."]
    for x in sorted(vs, key=lambda x: -x["sirven"])[:12]:
        pv = x["proveedor"]
        l.append(f"✅ {x['titulo'][:55]}: {x['sirven']} videos exactos · {pv['variante'][:40]} · se vende a ${pv['venta']:.2f} y ganas ${pv['ganancia']:.2f}")
    m, sin_ver = {}, sum(1 for x in datos.values() if not x.get("valido") and x.get("reintentar"))
    for x in datos.values():
        if not x.get("valido") and not x.get("reintentar"):
            m[x.get("paso") or "error"] = m.get(x.get("paso") or "error", 0) + 1
    if m:
        l.append("Descartados: " + " · ".join(f"{PASOS.get(k, k)}: {n}" for k, n in sorted(m.items(), key=lambda z: -z[1])))
    if sin_ver:
        l.append(f"⏳ {sin_ver} no se pudieron revisar completos (IA sin cupo): no se descartan, vuelven solos.")
    prov = {}
    for x in datos.values():
        if x.get("paso") == "proveedor" and not x.get("valido"):
            k = re.sub(r"[$]?[\d.,]+", "N", str(x.get("motivo") or "").replace("sin proveedor: ", ""))[:80]
            prov[k] = prov.get(k, 0) + 1
    if prov:
        l.append("Por qué cayó el proveedor: " + " · ".join(f"{k}: {n}" for k, n in sorted(prov.items(), key=lambda z: -z[1])[:3]))
    motivos, vara = por_que_caen(datos)
    if motivos:
        l.append("Por qué no ganaron los videos: " + " · ".join(f"{k}: {n}" for k, n in motivos[:5]))
        if vara[60] > vara[70]:
            l.append(f"Con nota 60 en vez de 70 tendrían video ganador hasta {vara[60]} productos (hoy {vara[70]}).")
    casi = [x for x in datos.values() if not x.get("valido") and (x.get("paso") in ("final", "modelo", "cuentas") or x.get("ganadores"))]
    if casi:  # Luis no siempre tiene el panel a mano: lo que estuvo cerca se lee aquí
        l.append("Los que estuvieron cerca:\n" + "\n".join(
            f"• {x['titulo'][:45]}: {x.get('sirven') or x.get('ganadores') or 0} video(s) · {str(x.get('motivo') or '')[:110]}" for x in sorted(casi, key=lambda x: -(x.get("sirven") or x.get("ganadores") or 0))[:6]))
    caros = [str(x.get("motivo")) for x in datos.values() if x.get("paso") == "caro"]
    if caros:
        l.append("Ejemplos de caros:\n" + "\n".join("• " + c[:90] for c in caros[:4]))
    if fin.get("alto"):
        l.append(f"🛑 Paré sola. {fin['por_que']}. No es que los productos no sirvan. Vuelvo a intentar sola; si se repite, te aviso.")
    if fin.get("por_delante") is not None:
        l.append(f"📅 Videos comprobados por delante: {fin['por_delante']} ({fin['por_delante'] // 3} días).")
    l.append(f"Créditos usados: {fin.get('usados')}.")
    if vs and not automatica:
        l.append("Míralos en el panel (Búsqueda de productos) y toca Aprobar.")
    return "\n".join(l)


def pagina(db, medios_url=None, activar_url=""):
    """Panel: cada producto con la foto del proveedor al lado de los cuadros de sus videos."""
    from trabajador import ensayo_usa as eu, reacciones
    e, v = eu._e, _version(db)
    if not v:
        return ""
    url = (medios_url if medios_url is not None else os.environ.get("MEDIOS_URL", "")).rstrip("/")
    d = eu.leer_version(db, v)
    fin, auto = d.get("__fin__"), activa(db)
    # los validados de corridas anteriores que siguen esperando también se ven
    antes = [{**x, "_v": w} for w, c, x in resultados(db) if w != v and not c.startswith("__") and x.get("valido") and not x.get("activado")]
    xs = antes + [x for k, x in d.items() if not k.startswith("__")]
    orden = list(PASOS)
    xs.sort(key=lambda x: (not x.get("valido"), -orden.index(x["paso"]) if x.get("paso") in orden else 9))
    n = videos_por_delante(db)
    boton = lambda ruta, campos, texto, color="#1d7a46": (f"<form method=post action='{e(ruta)}' onsubmit=\"this.querySelector('button').disabled=true\">" + "".join(
        f"<input type=hidden name='{k}' value='{e(x)}'>" for k, x in campos.items()) + f"<button style='background:{color};color:#fff;border:0;border-radius:10px;padding:12px 22px;font-size:16px'>{texto}</button></form>")
    out = [f"<h2>🎯 Búsqueda de productos</h2><p><b>{n} videos comprobados por delante ({n // 3} días).</b> Meta: {META_DIAS} días. "
           f"{'🟢 Automática: lo validado entra solo.' if auto else '🟡 Lo validado espera tu aprobación.'}</p>"
           + (boton(activar_url, {"auto": "no" if auto else "si"}, "Volver a pedirme aprobación" if auto else "Dejarla en automático", "#777" if auto else "#1f4e79") if activar_url else "")
           + f"<p>{'Última corrida terminada' if fin else 'Corrida en curso'}{': ' + e(fin['por_que']) if fin and fin.get('por_que') else ''} · "
           f"{sum(1 for x in xs if x.get('valido'))} validados de {len(xs)} revisados, de {len(d.get('__productos__') or [])}.</p>"]
    listos = con_proveedor(db)
    if listos:
        out.append(f"<div class=c><h3>📦 Fase 1: {len(listos)} de {FASE1} con proveedor y respaldos</h3><p>Cuando haya {FASE1}, les busca los videos.</p><table><tr><td><b>Producto</b></td><td><b>Proveedor</b></td>"
                   "<td><b>Llega en</b></td><td><b>Stock</b></td><td><b>Puesto allá</b></td><td><b>Otras tiendas</b></td><td><b>Respaldos</b></td><td><b>Nota</b></td></tr>" + "".join(
                       f"<tr><td>{e(p['titulo'][:60])}</td><td><a href='{e(o.get('link'))}' target=_blank>{e(o['fuente'])} {'🇺🇸' if o['origen'] == 'US' else '🇨🇳'}</a></td><td>{e(o['dias'])} días</td><td>{e(o.get('stock'))}</td>"
                       f"<td>${e(o.get('puesto'))}</td><td>${e(p.get('precio'))}</td><td>{len({(y['fuente'], y['pid']) for y in p['ops']}) - 1}</td><td>{e(o.get('nota'))}</td></tr>"
                       for p in listos for o in p["ops"][:1]) + "</table></div>")
    for x in [x for x in xs if x.get("paso") != "con_proveedor"]:
        pv = x.get("proveedor") or {}
        cab = (f"<div class=c><h3>{'✅' if x.get('valido') else '❌'} {e(x.get('titulo', x['producto'])[:90])}</h3>"
               f"<p><b>{'VALIDADO: ' + str(x['sirven']) + ' videos del producto exacto' if x.get('valido') else e(x.get('motivo'))}</b></p>")
        if pv.get("ok"):
            cab += (f"<p>Proveedor: {e(pv['variante'])} · {pv['stock']:,} unidades · {'🇺🇸 bodega EE. UU.' if pv['origen'] == 'US' else '🇨🇳 China'} · costo ${pv['costo']} + envío ${pv['envio']}"
                    f" + impuestos ${pv.get('arancel') or 0} · se vende a <b>${pv['venta']}</b> (TikTok Shop: ${e(x.get('precio'))}) · ganas <b>${pv['ganancia']}</b></p>")
        if x.get("activado"):
            cab += "<p>🟢 <b>Aprobado</b>: ya va para la tienda y la fila.</p>"
        elif x.get("valido") and activar_url:
            cab += boton(activar_url, {"version": x.get("_v") or v, "producto": x["producto"]}, "Aprobar: a la tienda y a la fila")
        fotos = ""
        if any(y.get("prueba") for y in x.get("videos") or []):
            fotos = f"<div class=g><figure><img src='{e(pv.get('img'))}'><figcaption>LO QUE MANDA EL PROVEEDOR</figcaption></figure>" + "".join(
                f"<figure><img src='{url}/{e(y['prueba'])}'><figcaption>{'✅' if y.get('igual') == 'si' else '⛔'} nota {y.get('nota')} · {e(y.get('por_que'))} "
                f"<a href='{e(y['url'])}' target=_blank>ver</a></figcaption></figure>" for y in x["videos"] if y.get("prueba")) + "</div>"
        mot = " · ".join(f"{e(k)}: {c}" for k, c in sorted((x.get("motivos") or {}).items(), key=lambda z: -z[1])[:6])
        out.append(cab + fotos + f"<p style=color:#777>{e(' → '.join(x.get('pasos') or []))}{'<br>Videos descartados: ' + mot if mot else ''}</p></div>")
    out.append(reacciones.pagina(db, e))
    les = sorted(lecciones(db).items(), key=lambda z: (-z[1]["validados"], -z[1]["proveedor"]))[:15]
    if les:
        out.append("<div class=c><h3>🧠 Lo que va aprendiendo</h3><p>Cada corrida busca más de lo que valida.</p><table><tr><td><b>Búsqueda</b></td><td><b>Vistos</b></td><td><b>Con proveedor</b></td>"
                   "<td><b>Validados</b></td></tr>" + "".join(f"<tr><td>{e(q)}</td><td>{t['vistos']}</td><td>{t['proveedor']}</td><td>{t['validados']}</td></tr>" for q, t in les) + "</table></div>")
    return ("<style>.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:10px}figure{margin:0}.g img{width:100%;height:250px;object-fit:contain;"
            "background:#f3f3f3;border-radius:8px}figcaption{font-size:12px;margin-top:4px}</style>" + "".join(out))


def _solo_gratis():
    import ia
    import radar
    radar.RESERVA[0] = radar.CUPO_TIENDA  # la búsqueda nunca se come el cupo de CJ que la tienda necesita para vigilar stock y ventas
    if "busqueda_exacta_solo_gratis" not in ia._SIN_SALDO:
        ia._SIN_SALDO.append("busqueda_exacta_solo_gratis")
    ia.AGUANTE[0] = 70  # trabajo largo: espera el cupo por minuto en vez de rendirse


def fondo():
    _solo_gratis()
    from trabajador import ensayo_usa as eu
    db = eu.conectar()
    if not db.execute("SELECT pg_try_advisory_lock(%s)", (CANDADO,)).fetchone()[0]:
        return
    for _ in range(20):  # una detrás de otra hasta cumplir la meta
        v, motivo = pendiente(db)
        if not v:
            print(motivo, flush=True)
            return
        r = correr(db, v)
        print(r, flush=True)
        if "validos" not in r:
            return


def lanzar():
    """Cada 30 min: arranca aparte si faltan videos por delante (o sigue la que un reinicio dejó a medias)."""
    from trabajador import ensayo_usa as eu
    db = eu.conectar()
    v, motivo = pendiente(db)
    if not v:
        return {"nota": motivo}
    if not db.execute("SELECT pg_try_advisory_lock(%s)", (CANDADO,)).fetchone()[0]:
        return {"nota": "ya está corriendo aparte"}
    db.execute("SELECT pg_advisory_unlock(%s)", (CANDADO,))
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--fondo"], cwd=str(RAIZ), stdout=open("/tmp/busqueda_exacta.log", "a"),
                     stderr=subprocess.STDOUT, start_new_session=True)
    return {"nota": f"búsqueda {v} lanzada aparte"}


if __name__ == "__main__":
    if "--fondo" in sys.argv:
        fondo()
    elif "--obrero" in sys.argv:
        _solo_gratis()
        from trabajador import ensayo_usa as _eu
        obrero(_eu.conectar(), sys.argv[-1])
    else:
        json.dump(lanzar(), open("resultado.json", "w"), ensure_ascii=False, default=str)
