"""Búsqueda AL REVÉS (Luis, 14-dic): primero el PRODUCTO de AliExpress, después su video.

"El sistema está al revés: debe buscar un producto de AliExpress y luego, si pasa, buscar el video al producto.
La única regla que queda es que no esté en Instagram." Y: "hazlo lo más flexible para que valide 4 al día".

Cómo:
 1. Toma tipos de producto del nicho (las SEMILLAS de descubrir + la familia de lo que ya vendió), rotando.
 2. Busca cada uno en AliExpress. Ya no se le exige nada al producto (14-dic): la IA elige los 3 más NOVEDOSOS y del
    nicho (o cerca). Nunca uno que ya se probó en los últimos 30 días o que ya está en la tienda.
 3. A cada novedoso le busca el video del MISMO producto (trabajador/video_del_producto.py): TikTok Shop con UGC de
    afiliadas primero, después TikTok con la portada comparada contra la foto de AliExpress. El primero que tenga
    video sigue; los demás quedan anotados para no repetirlos.
 4. Los manda a la validación de siempre (gestor) diciéndole QUÉ producto es (ae_pid). Ahí solo se mira:
    - que el video muestre ese producto o uno que hace lo mismo (si no, el video no sirve para venderlo),
    - que NO esté en Instagram (la única regla),
    - que llegue a Colombia con envío ≤12 USD y ≤35 días y deje la ganancia.
    Los comentarios y el puntaje se miden igual, pero ya no descartan: se guardan para el aprendizaje.
 5. Para sola al llegar a 4 validados del día.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

PAIS = "CO"                  # Luis, 14-dic: solo Colombia hasta tener una pasarela global
POR_VUELTA = 6               # tipos de producto por vuelta (14-dic: con 8 pasaba de 60 min)
VIDEOS_POR_PRODUCTO = 2      # a validación (mínimo 1; más, mejor)
MAX_PRODUCTOS_VUELTA = 10   # para no ahogar la validación
CANDIDATOS_POR_TIPO = 8     # productos novedosos por tipo: se agrupan y se les buscan videos a todos juntos
MAX_POR_TIPO = 4            # productos por tipo que pasan a validación (los que más videos tienen)
MIN_USD, MAX_USD = 1.5, 35.0
MIN_PEDIDOS = 50             # solo si AliExpress trae el dato
MIN_NOTA = 4.4               # sobre 5 (o 88% si viene en porcentaje); solo si viene
MAX_DIAS_VIDEO = 90
MIN_VISTAS_VIDEO = 3000
DIAS_SIN_REPETIR = 30

SQL = """CREATE TABLE IF NOT EXISTS bm.producto_primero (
  pid text PRIMARY KEY, semilla text, nombre text, videos jsonb, fecha timestamptz NOT NULL DEFAULT now())"""

_STOP = {"para", "con", "de", "del", "la", "el", "los", "las", "y", "en", "un", "una", "por", "sin", "al", "a",
         "pcs", "piezas", "nuevo", "nueva", "2024", "2025", "2026", "multifuncional", "hogar", "casa"}


def numero(x):
    if x is None:
        return None
    m = re.search(r"\d+(?:[.,]\d+)?", str(x))
    if not m:
        return None
    n = float(m.group().replace(",", "."))
    if re.search(r"\d\s*[kK]", str(x)):
        n *= 1000
    return n


def ficha(p):
    """Producto de la búsqueda de AliExpress con lo que importa (None si no trae id o foto)."""
    import aliexpress
    pid = aliexpress._primero(p, "itemId", "product_id", "productId", "item_id")
    img = aliexpress._primero(p, "itemMainPic", "product_main_image_url", "image_url", "imageUrl", "main_image")
    if not pid or not img:
        return None
    img = ("https:" + img) if str(img).startswith("//") else str(img)
    nota = numero(aliexpress._primero(p, "evaluateRate", "evaluate_rate", "score", "productScore", "averageStar"))
    if nota is not None and nota > 5:
        nota = nota / 20  # 96% → 4,8
    return {"pid": str(pid), "img": img, "nombre": str(aliexpress._primero(p, "title", "product_title", "subject") or "")[:140],
            "precio": numero(aliexpress._primero(p, "targetSalePrice", "target_sale_price", "salePrice", "sale_price")),
            "pedidos": numero(aliexpress._primero(p, "orders", "lastest_volume", "salesCount", "volume", "sales")),
            "nota": nota, "link": f"https://es.aliexpress.com/item/{pid}.html"}


def error_ae(d):
    """El error que devolvió AliExpress, en una frase (para saber POR QUÉ no trajo productos)."""
    if not isinstance(d, dict):
        return ""
    e = d.get("error_response") or d.get("error")
    if isinstance(e, dict) and e:
        return str(e.get("msg") or e.get("sub_msg") or e.get("code") or "")[:100]
    if e:
        return str(e)[:100]
    r = next((v for k, v in d.items() if k.endswith("_response") and isinstance(v, dict)), {})
    rr = r.get("result") if isinstance(r.get("result"), dict) else r
    return str(rr.get("msg") or rr.get("rsp_msg") or rr.get("message") or "")[:100]


def sirve(f):
    """Luis (14-dic): "eliminemos lo de exigirle al producto cosas; lo que importa es que sea novedoso y esté dentro o
    cerca del nicho". Ya no se filtra por precio, pedidos ni nota: la novedad y el nicho los decide la IA (novedosos) y
    que llegue a Colombia con ganancia lo revisa la validación."""
    return True, ""


PROMPT_NOVEDOSOS = """Vendemos en Colombia a señoras de más de 30 que cuidan su casa (cocina, limpieza, organización,
baño, lavandería, dormitorio, decoración, mascotas, bienestar). Estos son productos de AliExpress buscados como "{semilla}":
{lista}
Elige hasta {n} que sean NOVEDOSOS: que traigan una MEJORA, que SOLUCIONEN un problema de la casa de forma ingeniosa o
que traigan algo NUEVO al mercado (los que dan un "¡wow, no sabía que eso existía!": a esos les hacen muchos videos).
Que estén dentro del nicho o cerca. NO elijas productos básicos que se consiguen en cualquier
tienda del barrio (un trapo, un balde, un gancho común) ni cosas fuera del hogar.
Responde SOLO JSON {{"elegidos": [números, del más novedoso al menos]}}."""


def novedosos(fs, semilla, n=CANDIDATOS_POR_TIPO):
    """Los n productos más novedosos y del nicho según la IA (si no responde: los más vendidos)."""
    try:
        import ia
        lista = "\n".join(f"{i + 1}. {f['nombre'][:110]}" for i, f in enumerate(fs[:20]))
        o = ia.texto(PROMPT_NOVEDOSOS.format(semilla=semilla, lista=lista, n=n))
        idx = [int(x) - 1 for x in (o or {}).get("elegidos") or [] if str(x).strip().isdigit()]
        out = [fs[i] for i in dict.fromkeys(idx) if 0 <= i < len(fs[:20])]
        if out:
            return out[:n]
    except Exception:
        pass
    return sorted(fs, key=orden)[:n]


def orden(f):
    """Primero lo que más se vende y mejor calificado."""
    return -((f["pedidos"] or 0) * (f["nota"] or 4.5))


# Luis (14-dic): llegaban videos de negocios físicos y de artesanías. Nada de tiendas con local, talleres ni cosas
# hechas a mano: solo productos de proveedor que llegan por paquetería.
NEGOCIO = re.compile(r"\b(visítanos|visitanos|nuestra tienda|nuestro local|local \d|ubicad[oa]s? en|dirección|direccion|"
                     r"sucursal|almac[eé]n|ferreter[ií]a|muebler[ií]a|boutique|variedades|distribuidora|importadora|"
                     r"hecho a mano|hechos a mano|hecha a mano|artesan[ií]a|artesanal|artesanales|manualidad(?:es)?|crochet|"
                     r"tejid[oa]s?|amigurumi|macram[eé]|resina epoxi|personalizad[oa]s?|emprendimiento|emprendedora|"
                     r"pedidos al|escr[ií]benos al|whatsapp \d|wa\.me|taller|carpinter[ií]a|handmade|diy)\b", re.I)
# UGC de TikTok Shop: creadoras que muestran el producto en su casa y lo venden con el carrito (lo que hoy rompe en IG)
UGC_SHOP = re.compile(r"(tiktok ?shop|tiktokshop|#?tiktokmademebuyit|tiktok me hizo comprarlo|carrito (amarillo|naranja)|"
                      r"canasta naranja|link en (el )?carrito|en mi carrito|showcase|#?ugc|#?ad\b|#?publi)", re.I)


def es_negocio(v):
    """True si el video es de un negocio físico o de artesanías (por su texto o por el nombre de la cuenta)."""
    autor = v.get("author") or {}
    texto = " ".join(str(x or "") for x in (v.get("title"), autor.get("unique_id"), autor.get("nickname")))
    return bool(NEGOCIO.search(texto.replace("_", " ")))


def es_ugc_shop(v):
    return bool(UGC_SHOP.search(str(v.get("title") or "")))


def palabras(t):
    return {w for w in re.findall(r"[a-záéíóúñ]{4,}", str(t).lower()) if w not in _STOP}


POR_QUE = {}  # por qué se descartaron los videos en esta vuelta (para el diagnóstico)


def elegir_videos(videos, semilla, vistos, ahora=None, n=VIDEOS_POR_PRODUCTO):
    """Los n videos en español, de los últimos 90 días, con más vistas por día y que hablan del producto."""
    from trabajador import descubrir
    ahora = ahora or time.time()
    clave = palabras(semilla)
    out, ids = [], set()
    for v in videos:
        vid = str(v.get("video_id") or v.get("id") or "")
        t = int(v.get("create_time") or 0)
        vistas = int(v.get("play_count") or 0)
        if not vid or vid in vistos or vid in ids:
            POR_QUE["ya visto"] = POR_QUE.get("ya visto", 0) + 1
            continue
        if not t or vistas < MIN_VISTAS_VIDEO:
            POR_QUE["menos de 3.000 vistas"] = POR_QUE.get("menos de 3.000 vistas", 0) + 1
            continue
        dias = max(1.0, (ahora - t) / 86400)
        if dias > MAX_DIAS_VIDEO:
            POR_QUE["más de 90 días"] = POR_QUE.get("más de 90 días", 0) + 1
            continue
        if not descubrir.en_espanol(v):
            POR_QUE["no está en español"] = POR_QUE.get("no está en español", 0) + 1
            continue
        # 14-dic: ya no se exige que el texto nombre el producto (muchos videos no lo dicen): la validación mira con IA que
        # el video muestre ese producto o uno que hace lo mismo. Los que sí lo nombran van primero.
        if es_negocio(v):
            POR_QUE["negocio o artesanía"] = POR_QUE.get("negocio o artesanía", 0) + 1
            continue  # negocio físico o artesanía: no es lo que vendemos
        ids.add(vid)
        nombra = bool(clave & palabras(v.get("title")))
        # primero los que nombran el producto; los demás solo rellenan. Dentro de cada grupo, el UGC de TikTok Shop vale doble
        out.append(((nombra, vistas / dias * (2 if es_ugc_shop(v) else 1)), v))
    out.sort(key=lambda x: x[0], reverse=True)
    return [v for _, v in out[:n]]


def ya_probados(db):
    try:
        return {r[0] for r in db.execute("SELECT pid FROM bm.producto_primero WHERE fecha > now() - %s::interval",
                                         (f"{DIAS_SIN_REPETIR} days",)).fetchall()}
    except Exception:
        return set()


def en_tienda():
    """pids de AliExpress que ya están en la tienda o en el tablero (para no repetir)."""
    pids = set()
    try:
        from trabajador import n8n_tablas
        with n8n_tablas.conectar() as db:
            for f in n8n_tablas.filas(db, "Candidatos supervisor", "proveedor_link IS NOT NULL", (), limite=3000):
                m = re.search(r"/item/(\d+)", str(f.get("proveedor_link") or ""))
                if m:
                    pids.add(m.group(1))
    except Exception as e:
        print("no pude leer el tablero:", str(e)[:80])
    return pids


def semillas_del_dia(n=POR_VUELTA, extra=None, ahora=None):
    """Tipos de producto de esta vuelta: rotan por día y por vuelta; lo que ya vendió va siempre primero."""
    import random
    from trabajador import descubrir
    ahora = ahora or time.time()
    rnd = random.Random(int(ahora // 86400) * 7 + int(ahora // 7200))
    base = rnd.sample(descubrir.SEMILLAS, min(n, len(descubrir.SEMILLAS)))
    return list(dict.fromkeys(list(extra or []) + base))[:n + len(extra or [])]


def main():
    import aliexpress
    from trabajador import cola, descubrir, tendencias
    datos = json.loads(os.environ.get("TAREA_DATOS") or "{}")
    meta = tendencias.P.get("productos_dia") or 4
    ya_hoy = descubrir.validados_hoy()
    if ya_hoy >= meta and not datos.get("pedido_por"):
        json.dump({"nota": f"meta del día cumplida: {ya_hoy} de {meta} productos validados hoy"}, open("resultado.json", "w"))
        return
    if not (aliexpress.APP_KEY and aliexpress.APP_SECRET):
        json.dump({"nota": "faltan las llaves de AliExpress"}, open("resultado.json", "w"))
        sys.exit(1)
    with cola.conectar() as db:
        db.execute(SQL)
        probados = ya_probados(db)
        try:
            from trabajador import aprendizaje
            ganadoras = aprendizaje.consultas_ganadoras(db)
        except Exception:
            ganadoras = []
    tienda = en_tienda()
    vistos = descubrir.ya_vistos()
    semillas = datos.get("consultas") or semillas_del_dia(extra=ganadoras)
    elegidos, descartes, info = [], [], {}
    enviados = 0
    for s in semillas:
        lista, crudo, pais_ok = [], {}, PAIS
        for pais in (PAIS, "MX"):  # 14-dic: si con Colombia no trae nada, se busca con México (el envío a CO se revisa igual)
            try:
                lista, crudo = aliexpress.buscar_texto(s, pais, 20)
            except Exception as e:
                lista, crudo = [], {"error": str(e)[:80]}
            if lista:
                pais_ok = pais
                break
        if not lista:
            err = error_ae(crudo)
            descartes.append({"semilla": s, "motivo": "AliExpress no devolvió productos" + (f": {err}" if err else "")})
            continue
        fs = [f for f in (ficha(x) for x in lista or []) if f]
        if not fs:
            descartes.append({"semilla": s, "motivo": "AliExpress devolvió productos sin id o sin foto",
                              "campos": sorted((lista[0] or {}).keys())[:25] if isinstance(lista[0], dict) else str(lista[0])[:80]})
            continue
        buenos, repetidos = [], 0
        for f in fs:
            if f["pid"] in probados or f["pid"] in tienda:
                repetidos += 1
                continue
            ok, por_que = sirve(f)
            if ok:
                buenos.append(f)
            else:
                descartes.append({"semilla": s, "producto": f["nombre"][:60], "motivo": "AliExpress: " + re.sub(r"[\d.]+", "N", por_que),
                                  "detalle": por_que})
        if not buenos:
            descartes.append({"semilla": s, "motivo": "todos ya probados o en la tienda" if repetidos == len(fs) else
                              "ningún producto de AliExpress pasa precio, pedidos o nota",
                              "detalle": f"{len(fs)} vistos · {repetidos} repetidos · país {pais_ok}"})
            continue
        # Luis (14-dic): se AGRUPAN muchos productos novedosos del tipo y se les buscan videos a todos juntos (TikTok Shop +
        # TikTok); la IA reparte cada video al producto que muestra. Mínimo 1 video; más, mejor.
        from trabajador import video_del_producto as vdp
        cands = novedosos(buenos, s)
        por_pid = vdp.videos_por_grupo(cands, s, vistos, VIDEOS_POR_PRODUCTO)
        print(f"· {s}: {len(cands)} novedosos → {len(por_pid)} con video del mismo producto · {vdp.DETALLE}", flush=True)
        for k, n in vdp.DETALLE.items():
            POR_QUE[k] = POR_QUE.get(k, 0) + n
        vdp.DETALLE.clear()
        sin_video = [c for c in cands if c["pid"] not in por_pid]
        with cola.conectar() as db:  # los que no tuvieron video no se repiten en 30 días
            for c in sin_video:
                db.execute("INSERT INTO bm.producto_primero (pid, semilla, nombre, videos) VALUES (%s,%s,%s,'[]') "
                           "ON CONFLICT (pid) DO UPDATE SET fecha = now()", (c["pid"], s, c["nombre"]))
        if not por_pid:
            descartes.append({"semilla": s, "motivo": "ningún producto novedoso tiene video del mismo producto",
                              "detalle": f"{len(cands)} novedosos probados"})
            continue
        con_video = sorted([c for c in cands if c["pid"] in por_pid], key=lambda c: -len(por_pid[c["pid"]]))[:MAX_POR_TIPO]
        for prod in con_video[:max(0, MAX_PRODUCTOS_VUELTA - len(elegidos))]:
            videos = por_pid[prod["pid"]]
            urls = [v.get("url") or descubrir.url_de(v) for v in videos if v.get("url") or descubrir.url_de(v)]
            for v in videos:
                vistos.add(str(v.get("video_id") or v.get("id")))
                info[str(v.get("video_id") or v.get("id"))] = {"ae_pid": prod["pid"], "ae_img": prod["img"], "ae_nombre": prod["nombre"],
                                                              "semilla": s, "carril": "producto_primero",
                                                              "fuente": v.get("fuente"), "mismo": v.get("mismo"),
                                                              "shop_producto": v.get("shop_producto")}
            elegidos.append({"semilla": s, "producto": prod, "videos": urls})
            with cola.conectar() as db:
                db.execute("INSERT INTO bm.producto_primero (pid, semilla, nombre, videos) VALUES (%s,%s,%s,%s) "
                           "ON CONFLICT (pid) DO UPDATE SET fecha = now(), videos = EXCLUDED.videos",
                           (prod["pid"], s, prod["nombre"], json.dumps(urls)))
        # 14-dic: cada tipo manda SUS videos a validar apenas termina (si la búsqueda se corta por tiempo, lo encontrado
        # no se pierde)
        nuevos = [u for e in elegidos[enviados:] for u in e["videos"]]
        if nuevos:
            hoy = int(time.time() // 86400)
            with cola.conectar() as db:
                cola.encolar(db, "validar_links", {"links": " ".join(nuevos), "publicar": "no", "origen": "descubrir",
                                                   "busqueda_info": json.dumps({k: v for k, v in info.items()
                                                                                if any(k in u for u in nuevos)})},
                             clave=f"producto_primero:{hoy}:{','.join(sorted(l[-6:] for l in nuevos))}")
            enviados = len(elegidos)
        if len(elegidos) >= MAX_PRODUCTOS_VUELTA:
            break
        time.sleep(1)
    links = [u for e in elegidos for u in e["videos"]]
    r = {"nota": f"{len(semillas)} tipos de producto → {len(elegidos)} productos de AliExpress con video → {len(links)} videos a validar",
         "elegidos": [{"semilla": e["semilla"], "producto": e["producto"]["nombre"], "link": e["producto"]["link"],
                       "pedidos": e["producto"]["pedidos"], "videos": e["videos"]} for e in elegidos],
         "por_que": dict(POR_QUE),
         "descartes": descartes[:40]}
    r["enviados_a_validar"] = len(links)  # ya se mandaron a validar tipo por tipo
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
