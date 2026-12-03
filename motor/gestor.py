"""Gestor por links: Luis manda links de videos que él ya validó; el motor revisa Instagram,
busca el proveedor (CJ por imagen -> CJ por nombre -> AliExpress/otros con sourcing automático en CJ),
arma el presupuesto por país y, si todo pasa, lo deja listo para publicar."""
import json
import os
import re
import sys
import time

import requests

sys.path.insert(0, os.path.dirname(__file__))
import cerebro  # noqa: E402
import ia  # noqa: E402
import radar  # noqa: E402
import tiktok  # noqa: E402
from radar import log, mil  # noqa: E402

LINKS = os.environ.get("LINKS", "")
PUBLICAR = os.environ.get("PUBLICAR", "si").lower().startswith("s")
SOURCING_MAX = int(os.environ.get("SOURCING_MAX", "3"))  # pedidos de sourcing a CJ por corrida
SOURCING_HECHOS = 0
REANALIZAR = os.environ.get("REANALIZAR", "no").lower().startswith("s")  # "si" = revisar otra vez videos ya revisados


def links_de(texto):
    out = []
    for l in re.findall(r"https?://[^\s,;\"']+", texto or ""):
        l = l.split("?")[0].rstrip("/.")
        if ("tiktok.com" in l or "instagram.com" in l) and l not in out:
            out.append(l)
    return out


def identificar(img_video, titulo):
    """La IA dice qué producto es (nombre en español e inglés) mirando la portada y el texto del video."""
    import base64
    partes = [{"text": "Mira la portada de este video de TikTok y su texto. ¿Qué producto se está vendiendo? "
                       'Responde SOLO JSON: {"es":"nombre corto en español (máx 6 palabras)","en":"palabras clave en inglés para buscarlo en un '
                       'catálogo de proveedor chino (máx 5 palabras)","funcion_es":"qué hace, 3 a 6 palabras"}. Texto del video: ' + titulo[:300]},
              {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(img_video).decode()}}]
    for m in ia.GEMINI_VISION:
        o = ia.limpiar_json(ia._gemini(m, partes))
        if isinstance(o, dict) and o.get("en"):
            return o
    o = ia.texto('Este es el texto de un video de TikTok que vende un producto. Responde SOLO JSON {"es":"nombre corto en español",'
                 '"en":"palabras clave en inglés para catálogo chino","funcion_es":"qué hace"}. Texto: ' + titulo[:300])
    return o if isinstance(o, dict) else {"es": titulo[:40], "en": titulo[:40], "funcion_es": titulo[:40]}


def mismo(img_a, img_b):
    r = ia.comparar_fotos(img_a, img_b)
    return r.get("mismo") == "igual", r


def cj_por_imagen(tok, url_img):
    r = requests.post(radar.CJ + "/product/queryProductsByImage", json={"imageUrl": url_img},
                      headers={"CJ-Access-Token": tok}, timeout=60)
    time.sleep(1.1)
    if r.status_code == 401:
        return None  # la cuenta no tiene nivel 3: no hay búsqueda por imagen
    try:
        return [{"pid": d["id"], "nombre": d.get("nameEn"), "img": d.get("bigImage"), "tiendas": int(d.get("listedNum") or 0),
                 "precio": float(str(d.get("sellPrice") or "0").split("-")[0] or 0)} for d in (r.json().get("data") or [])][:6]
    except Exception:
        return []


def cj_por_nombre(tok, en):
    r = radar.cj_get(tok, "/product/listV2", page=1, size=20, keyWord=en, orderBy=0)
    out = []
    for c in ((r.get("data") or {}).get("content") or []):
        for p in c.get("productList") or []:
            out.append({"pid": p["id"], "nombre": p.get("nameEn"), "img": p.get("bigImage"), "tiendas": int(p.get("listedNum") or 0),
                        "precio": float(str(p.get("sellPrice") or "0").split("-")[0] or 0)})
    return out[:8]


def fotos_variantes_cj(tok, pid, ya=""):
    """Fotos de las otras variantes (colores) y de la galería de un producto de CJ, sin repetir la que ya se comparó."""
    d = (radar.cj_get(tok, "/product/query", pid=pid).get("data") or {})
    urls = [v.get("variantImage") for v in d.get("variants") or []]
    imgs = d.get("productImageSet") or d.get("productImage") or []
    if isinstance(imgs, str):
        try:
            imgs = json.loads(imgs)
        except Exception:
            imgs = [x.strip() for x in imgs.split(",") if x.strip().startswith("http")]
    out = []
    for u in urls + list(imgs):
        if u and u != ya and u not in out:
            out.append(u)
    return out[:5]


def otros_por_imagen(url_img):
    """Google Lens (Serper): busca la portada en AliExpress, Temu, Amazon, Alibaba…"""
    if not tiktok.SERPER_KEY:
        return []
    try:
        r = requests.post("https://google.serper.dev/lens", headers={"X-API-KEY": tiktok.SERPER_KEY}, timeout=60,
                          json={"url": url_img, "gl": "co", "hl": "es"})
        out = []
        for o in (r.json() or {}).get("organic") or []:
            l = str(o.get("link") or "")
            if re.search(r"aliexpress\.|temu\.com|alibaba\.com|1688\.com", l):
                out.append({"link": l.split("?")[0] if "aliexpress" in l else l, "titulo": o.get("title", ""),
                            "img": o.get("imageUrl") or o.get("thumbnailUrl") or "", "precio": o.get("price", "")})
        return out[:8]
    except Exception:
        return []


def pedir_sourcing(tok, nombre, img, link, precio=None):
    body = {"productName": nombre[:200], "productImage": img[:200], "productUrl": link[:200], "acceptSimilar": 0,
            "remark": "Hogariva: mismo producto del video, envío a México, Chile, Colombia, Ecuador y Venezuela"}
    try:
        r = requests.post(radar.CJ + "/product/sourcing/create", json=body, headers={"CJ-Access-Token": tok}, timeout=60).json()
        return (r.get("data") or {}).get("cjSourcingId"), r.get("message")
    except Exception as e:
        return None, str(e)


def bajar_video(d):
    """Baja el mp4 del video (sin marca de agua) para que la IA lo vea completo. Máx 18 MB."""
    if d.get("_mp4"):  # ya vino bajado del plan B (página de TikTok)
        return d["_mp4"]
    for u in (d.get("play"), d.get("wmplay")):
        if not u:
            continue
        if u.startswith("/"):
            u = "https://www.tikwm.com" + u
        try:
            r = requests.get(u, timeout=60, headers={"User-Agent": "Mozilla/5.0"}, stream=True)
            data = b""
            for ch in r.iter_content(65536):
                data += ch
                if len(data) > 18 * 1024 * 1024:
                    data = b""
                    break
            if len(data) > 50000:
                return data
        except Exception:
            pass
    return None


ULTIMO = {}  # lo que se alcanzó a saber del video (para mostrar también los que no pasan)


def procesar(tok, fx, url, ya_videos):
    global ULTIMO
    ULTIMO = {"pasos": []}

    def paso(ok, texto):
        ULTIMO["pasos"].append({"ok": ok, "t": texto})
    res = {"link": url, "estado": "", "motivo": ""}
    if "instagram.com" in url:
        paso(False, "Ese link es de Instagram. Manda el link del video de TikTok.")
        res.update(estado="rechazado", motivo="Es un link de Instagram: manda el link de TikTok del video")
        return res, None
    d = tiktok.tikwm_video(url)
    if not d:
        log(f"· {url} — no pude leerlo con tikwm ({tiktok.TIKWM_ERROR[0] or 'sin respuesta'})")
        paso(False, "No pude abrir el video. Casi siempre es el servicio que lee TikTok que no respondió a tiempo "
                    "(no que el video sea privado). Mándalo otra vez en unos minutos: " + url)
        res.update(estado="error", motivo="El lector de TikTok no respondió (" + (tiktok.TIKWM_ERROR[0] or "sin respuesta")
                   + "). Si el video se ve en TikTok, mándalo otra vez en unos minutos.")
        return res, None
    v = {"url": url, "views": int(d.get("play_count") or 0), "shares": int(d.get("share_count") or 0),
         "likes": int(d.get("digg_count") or 0), "coments": int(d.get("comment_count") or 0), "t": int(d.get("create_time") or 0),
         "cover": d.get("origin_cover") or d.get("cover") or "", "covers": [c for c in (d.get("origin_cover"), d.get("cover")) if c],
         "autor": (d.get("author") or {}).get("unique_id") or "", "titulo": str(d.get("title") or "")[:200], "fuente": "luis"}
    log(f"· {url} — {mil(v['views'])} vistas")
    ULTIMO["v"] = v
    mp4 = bajar_video(d)
    ig = tiktok.video_en_instagram(v, mp4)
    rv = tiktok.ULTIMA_REVISION_IG
    log(f"  Huella digital: {rv.get('cuadros', 0)} cuadros del video · control con su propia portada: {rv.get('control')}")
    log(f"  Instagram: cuenta del creador {'SÍ' if rv.get('cuenta') else 'no'} · texto {len(rv.get('texto') or [])} · "
        f"Lens con portada + {rv.get('capturas', 0)} capturas → {len(rv.get('lens') or {})} posts de IG parecidos")
    for x in (rv.get("revisados") or [])[:8]:
        log("     IA: " + x)
    if ig:
        paso(False, "Este video YA ESTÁ en Instagram. Míralo aquí: " + ig[0].split(" (")[0])
        res.update(estado="rechazado", motivo="Ya está (o muy probablemente está) en Instagram: " + " · ".join(ig[:3]))
        for x in ig[:5]:
            log("  ✗ ya está en Instagram: " + x)
        return res, None
    vistos = len(rv.get("revisados") or []) - len(rv.get("sin_ver") or [])
    paso(True, f"No está en Instagram. Comparé {vistos} publicaciones parecidas y ninguna es tu video."
         + (f" ({len(rv['sin_ver'])} más no se pudieron abrir.)" if rv.get("sin_ver") else ""))
    if rv.get("dudosos"):
        paso(True, "Ojo: una publicación de Instagram se parece y la IA no pudo decidir si es tu mismo video. "
             "Míralo antes de aprobar: " + rv["dudosos"][0])
    img_v = next((b for b in (ia.bajar_imagen(u) for u in v["covers"]) if b), None)
    # CEREBRO 1: entender el producto (ficha según su tipo), viendo el video completo
    info = cerebro.ficha(mp4, v["titulo"]) if mp4 else None
    if not info and img_v:
        info = cerebro.ficha(None, v["titulo"], img_v)
    if not info:
        if not img_v:
            res.update(estado="error", motivo="No pude bajar ni el video ni la portada")
            return res, None
        paso(False, "No pude entender qué producto es: las IA no respondieron. Mándalo otra vez más tarde.")
        res.update(estado="error", motivo="Las IA no respondieron al identificar el producto (no es que no exista)")
        return res, None
    log(f"  ficha: {info.get('categoria')} · identifica: {info.get('rasgos', '')[:200]} · puede variar: "
        f"{', '.join(info.get('puede_variar') or [])} · venta: {info.get('venta')} · [{info.get('modelo')}]")
    ULTIMO["info"] = info
    paso(True, f"Producto del video: {info.get('es', '')}.")
    log(f"  producto: {info.get('es')} · búsquedas: {', '.join(info.get('en') or [])} {'(vio el video completo)' if mp4 else '(solo portada)'}")
    aigc = {k: d.get(k) for k in d if "aigc" in k.lower() or "ai_gc" in k.lower() or k.lower().startswith("is_ai")}
    etiqueta = tiktok.es_video_ia(url)
    log(f"  ¿video hecho con IA? etiqueta de TikTok: {etiqueta} · datos: {aigc or '-'} · la IA al verlo: {info.get('es_ia')}")
    if etiqueta is True or any(bool(x) and x not in (0, "0", False) for x in aigc.values()) or info.get("es_ia") is True:
        # Regla de Luis (2-dic): usar IA NO es el problema (la mayoría de videos la usan). Lo engañoso es mostrar un producto
        # distinto al que llega o prometer lo que no hace. Se sigue, con la verificación estricta de mismo producto (obligatoria)
        # y se avisa al editor: tapar promesas medibles del video y no repetirlas en la narración.
        res["video_ia"] = True
        paso(True, "El video usa IA: lo permitimos, pero el producto se verifica detalle por detalle y en la edición se tapan "
                   "las promesas exageradas (alcance, horas, medidas) que no estén en la ficha del proveedor.")
        log("  · video con IA: se permite; verificación estricta del producto y promesas a tapar en edición")
    # Juntar candidatos de todas las fuentes
    cands = []
    ci = cj_por_imagen(tok, v["cover"]) if v.get("cover") else []
    log(f"  CJ por imagen: {'sin permiso (cuenta nivel <3)' if ci is None else str(len(ci)) + ' resultados'}")
    cands += [{**c, "fuente": "CJ por imagen"} for c in (ci or [])[:4]]
    for q in (info.get("en") or [])[:3]:
        cn = cj_por_nombre(tok, q)
        cands += [{**c, "fuente": "CJ por nombre"} for c in cn[:4]]
    otros = otros_por_imagen(v["cover"]) if v.get("cover") else []
    cands += [{"link": o["link"], "img": o["img"], "nombre": o["titulo"], "fuente": "AliExpress/Temu por imagen"} for o in otros[:4] if o.get("img")]
    vistos, uniq = set(), []
    for c in cands:
        k = c.get("pid") or c.get("link")
        if k and k not in vistos:
            vistos.add(k)
            uniq.append(c)
    log(f"  candidatos de proveedor: {len(uniq)} ({', '.join(sorted({c['fuente'] for c in uniq}))})")
    # CEREBRO 2: filtro barato (1 llamada para muchos) y juez con todas las pruebas (capturas + ficha + variantes con precio)
    caps = tiktok.fotogramas(mp4, 4) if mp4 else ([img_v] if img_v else [])
    for c in uniq[:18]:
        c["_foto"] = ia.bajar_imagen(c["img"]) if c.get("img") else None
    finalistas, sin_ia, razones = [], 0, []
    for i in range(0, min(len(uniq), 18), 9):
        f_, r_ = cerebro.filtrar(caps, info, uniq[i:i + 9])
        log(f"  filtro {i + 1}-{min(i + 9, len(uniq))}: {len(f_ or [])} posibles · {r_[:150]}")
        if f_ is None:
            sin_ia += 1
        else:
            finalistas += f_
            razones.append(r_)
    elegido, dec, incierto = cerebro.decidir(caps, info, finalistas[:4], tok, radar.cj_get, log=log)
    por_que = (dec or {}).get("pruebas", "")
    sin_ia += (dec or {}).get("sin_ia", 0) if not elegido else 0
    if not elegido and incierto:
        # Ni sí ni no: se muestra con las pruebas para que Luis decida (no se inventa un "no hay proveedor").
        c, r = incierto
        ULTIMO["elegido"] = c
        link = c.get("link") or (f"https://cjdropshipping.com/product/producto-p-{c['pid']}.html" if c.get("pid") else "")
        paso(None, f"Encontré un proveedor que se parece ({r.get('confianza', 0)}%) pero no hay certeza: {r.get('razon', '')}. "
                   "Míralo y, si es el mismo, vuelve a mandar el video mañana o apruébalo tú: " + link)
        res.update(estado="error", proveedor=link, motivo=f"Sin certeza ({r.get('confianza', 0)}%): {r.get('razon', '')[:200]}. Posible: {link}")
        log(f"  ? proveedor posible sin certeza: {link}")
        return res, None
    if not elegido and sin_ia:
        paso(False, f"No pude comparar el video con los proveedores que encontré: las IA no respondieron "
                    "(sin cupo o caídas). No significa que no exista. Mándalo otra vez más tarde.")
        res.update(estado="error", motivo=f"No se pudo revisar: las IA no respondieron ({len(uniq)} proveedores sin comparar).")
        log("  ? no se pudo comparar con los proveedores: las IA no respondieron")
        return res, None
    if not elegido:
        paso(False, f"No encontré ningún proveedor que venda exactamente ese mismo producto (revisé {len(uniq)}).")
        res.update(estado="sin proveedor", motivo="Ningún proveedor es exactamente el mismo producto del video. " + " · ".join(razones)[:300])
        log("  ✗ sin proveedor igual al video")
        return res, None
    por_que = (dec.get("pruebas") or "") + (" · " + dec.get("razon", "") if dec.get("razon") else "")
    ULTIMO["elegido"] = elegido
    log(f"  proveedor igual al video: {elegido['fuente']} — {elegido.get('nombre', '')[:60]} ({por_que})")
    if elegido.get("pid"):
        paso(True, "Lo encontré igual en CJ (el proveedor que despacha solo).")
        probados = {elegido["pid"]}
        while True:
            radar.ULTIMO_MX[0] = ""
            p = radar.cotizar(tok, {**elegido, "es": info.get("es"), "funcion_es": info.get("funcion_es"), "kw": (info.get("en") or [""])[0],
                                    "porque": "Video validado por Luis", "gancho": ""}, fx)
            if p and p["paises"]:
                break
            # El mismo producto suele estar en VARIOS anuncios de CJ: si este no envía a México, se juzga el siguiente
            otros = [c for c in finalistas[:6] if c.get("pid") and c["pid"] not in probados]
            if not otros or len(probados) >= 3:
                break
            log(f"  … ese anuncio de CJ no sirve para México ({radar.ULTIMO_MX[0]}): reviso otro anuncio del mismo producto")
            e2, d2, _ = cerebro.decidir(caps, info, otros, tok, radar.cj_get, log=log)
            probados.update(c["pid"] for c in otros)
            if not e2 or not e2.get("pid"):
                break
            elegido, dec = e2, d2
            ULTIMO["elegido"] = elegido
        if p is not None:
            ap = cerebro.alerta_piezas(info, elegido)
            if ap:
                p["alerta_costo"] = (p.get("alerta_costo", "") + " " + ap).strip()
        if not p or not p["paises"]:
            paso(False, "No sirve para México: " + (radar.ULTIMO_MX[0] or "CJ no envía ese producto a México") + ".")
            res.update(estado="rechazado", motivo=f"Está en CJ ({elegido['fuente']}) pero sin envío certificado a México (máx 12 USD y 35 días)")
            log("  ✗ está en CJ pero sin envío certificado a México (máx 12 USD y 35 días)")
            return res, None
        cs = tiktok.tikwm_comentarios(url)
        gm = ia.texto(radar.PROMPT_COM + "\n\nComentarios:\n" + "\n".join("- " + c for c in cs)) if cs else {}
        v.update(presenta="", casa=None, motor="video")
        rv_ig = tiktok.ULTIMA_REVISION_IG or {}
        p["instagram"] = {"videos_en_instagram": 0, "videos_libres": 1, "ejemplos": [],
                          "capturas": rv_ig.get("capturas", 0), "revisados": (rv_ig.get("revisados") or [])[:10]}
        pz, fila, pasa, inten = radar.puntuar(p, v, [v], cs, gm if isinstance(gm, dict) else {})
        fila["motivo_ia"] = f"Video enviado por Luis · proveedor: {elegido['fuente']} · {por_que}"
        rv2 = tiktok.ULTIMA_REVISION_IG or {}
        fila["motivo_ia"] += (f" · Instagram verificado: {rv2.get('capturas', 0)} capturas + portada en Google Lens, "
                              f"{len(rv2.get('revisados') or [])} posts parecidos revisados por IA, ninguno es este video")
        fila["estado"] = "APROBADO" if PUBLICAR else "PENDIENTE"
        mx = p["paises"].get("MX") or {}
        paso(True, f"Envío a México: {mx.get('envio', '?')} USD, llega en {mx.get('dias', '?')} días."
             + (f" No llega a: {', '.join(radar.PAISES[c][0] for c in p.get('sin_envio') or [])}." if p.get("sin_envio") else ""))
        try:
            dd = json.loads(fila.get("detalle") or "{}")
            dd["pasos"] = ULTIMO["pasos"]
            fila["detalle"] = json.dumps(dd, ensure_ascii=False)
        except Exception:
            pass
        # Precio de la tienda (COP) que deja la ganancia mínima en TODOS los países: lo calcula el sistema, no Luis
        try:
            max_usd = p["costo"] + max(x["envio"] for x in p["paises"].values())
            precio_todos = int(-(-((max_usd * fx["COP"] + 50000) / 0.96) // 1000) * 1000 - 100)
            fila["precio_cop"] = str(precio_todos)
            paso(True, f"Precio en la tienda: ${precio_todos:,.0f} COP".replace(",", ".") + " (alcanza para ganar en todos los países).")
            dd = json.loads(fila.get("detalle") or "{}")
            dd["pasos"] = ULTIMO["pasos"]
            dd["precio_todos_cop"] = precio_todos
            fila["detalle"] = json.dumps(dd, ensure_ascii=False)
        except Exception:
            pass
        res.update(estado="validado", motivo=f"{elegido['fuente']} · {pz}/100", proveedor=p["link"])
        log(f"  ✓ validado · {pz}/100")
        return res, fila
    global SOURCING_HECHOS
    ali = "aliexpress." in elegido["link"]
    alta = True  # el juez del cerebro solo da "igual" si DOS IA distintas lo confirman
    if ali and alta and SOURCING_MAX == 0:  # modo examen: se encontró, pero no se le pide nada a CJ
        res.update(estado="encontrado en AliExpress", proveedor=elegido["link"], motivo="Igual al video en AliExpress (sin pedir a CJ)")
        log(f"  ✓ igual en AliExpress (no se pide sourcing en modo examen) · {elegido['link']}")
        return res, None
    if ali and alta and SOURCING_HECHOS < SOURCING_MAX:
        sid, msg = pedir_sourcing(tok, info.get("es") or elegido.get("nombre", ""), elegido["img"], elegido["link"])
        if sid:
            SOURCING_HECHOS += 1
            paso(None, "No estaba en CJ, pero lo encontré igual en AliExpress. Le pedí a CJ que lo consiga (tarda 1 a 3 días); cuando responda, aparece aquí para aprobar.")
            res.update(estado="sourcing pedido", proveedor=elegido["link"],
                       motivo=f"No estaba en CJ. Le pedí a CJ que lo consiga desde AliExpress (ID {sid}). "
                              f"Cuando CJ responda (1-3 días) lo cotizo y publico. IA: {por_que}")
            log(f"  ⏳ sourcing pedido a CJ ({sid}) · {elegido['link']}")
            return res, None
        log(f"  (CJ no aceptó el sourcing: {msg})")
    razon = ("solo está en Temu y CJ no lo consigue desde Temu" if not ali else "la IA no estaba 100% segura de que sea el mismo"
             if not alta else "ya se pidieron los 3 del día (se pedirá mañana si lo mandas otra vez)")
    paso(False, ("Solo lo encontré en Temu, y CJ no puede conseguirlo desde Temu." if not ali else
                 "Lo encontré en AliExpress, pero la IA no está 100% segura de que sea el mismo." if not alta else
                 "Lo encontré en AliExpress, pero hoy ya se pidieron los 3 encargos a CJ. Mándalo mañana."))
    res.update(estado="no pasó", proveedor=elegido["link"],
               motivo=f"No está en CJ y no se puede pedir: {razon}. Proveedor encontrado: {elegido['link']}")
    log(f"  … no está en CJ; proveedor: {elegido['link']} ({razon})")
    return res, None


def fila_no_paso(r):
    """Tarjeta para el tablero de un video que NO pasó: qué es, por qué no pasó y las pruebas (links)."""
    v, info, el = ULTIMO.get("v") or {}, ULTIMO.get("info") or {}, ULTIMO.get("elegido") or {}
    rv = tiktok.ULTIMA_REVISION_IG or {}
    det = {"instagram": {"capturas": rv.get("capturas", 0), "revisados": (rv.get("revisados") or [])[:10]}, "no_paso": True,
           "pasos": ULTIMO.get("pasos") or [], "estado_gestor": r.get("estado")}
    return {"producto": (info.get("es") or "Video sin identificar")[:120],
            "estado": "ENCARGADO" if r.get("estado") == "sourcing pedido" else "NO PASÓ",
            "video": "" if r.get("estado") == "error" else r["link"],  # error = no se revisó: se puede volver a mandar
            "imagen": v.get("cover", ""), "vistas": mil(v.get("views", 0)) if v else "", "puntaje": "0",
            "motivo_rechazo": (r.get("motivo") or r.get("estado") or "")[:900],
            "proveedor_link": r.get("proveedor") or el.get("link") or "", "foto_producto": el.get("img", ""),
            "fecha": time.strftime("%Y-%m-%d"), "detalle": json.dumps(det, ensure_ascii=False)}


def main():
    t0 = time.time()
    links = links_de(LINKS)
    log(f"Gestor por links — {len(links)} links")
    if not links:
        return
    ya_pids, ya_videos = radar.existentes()
    tok = radar.cj_token()
    fx = radar.tasas()
    resultados, filas = [], []
    for url in links[:40]:
        vid = (re.search(r"/video/(\d+)", url) or [None, ""])[1]
        if vid and vid in radar.PENDIENTES:
            log(f"· {url} — ya está en el tablero esperando tu decisión (no lo repito)")
            resultados.append({"link": url, "estado": "repetido", "motivo": "Ya está en el tablero esperando tu decisión"})
            continue
        if vid and vid in ya_videos and not REANALIZAR:
            # Ya se revisó antes: el resultado sigue en el tablero. Repetirlo gasta minutos y crea tarjetas duplicadas.
            log(f"· {url} — ya lo revisé antes; el resultado está en el tablero (no lo repito)")
            resultados.append({"link": url, "estado": "repetido", "motivo": "Ya lo revisé antes: mira su tarjeta en el tablero"})
            continue
        try:
            r, f = procesar(tok, fx, url, ya_videos)
        except Exception as e:
            r, f = {"link": url, "estado": "error", "motivo": str(e)[:200]}, None
        resultados.append(r)
        if f:
            filas.append(f)
        elif r.get("estado") not in ("repetido",):
            try:
                filas.append(fila_no_paso(r))
            except Exception as e:
                log(f"  (no pude armar la tarjeta del que no pasó: {e})")
    resumen = {"filas": filas, "publicar": PUBLICAR, "gestor": resultados, "log": radar.LOG[-150:], "minutos": round((time.time() - t0) / 60, 1),
               "nota": f"GESTOR: {sum(1 for r in resultados if r['estado'] == 'validado')} validados de {len(links)} links",
               "motores": {"texto": ia.REGISTRO["texto"], "fotos": ia.REGISTRO["fotos"], "tiktok": tiktok.REGISTRO}}
    log(resumen["nota"])
    requests.post(f"{radar.N8N}/webhook/{radar.PUERTA}", json=resumen, timeout=180)
    json.dump(resumen, open("resultado.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
