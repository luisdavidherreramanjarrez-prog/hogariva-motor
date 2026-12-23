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
import ia  # noqa: E402
import radar  # noqa: E402
import tiktok
import ae_colombia  # noqa: E402
from radar import log, mil  # noqa: E402

LINKS = os.environ.get("LINKS", "")
try:  # lo que la búsqueda nueva ya midió de cada video (tendencia E1 y predicción E3), por id del video
    BUSQUEDA = json.loads(os.environ.get("BUSQUEDA_INFO") or "{}")
except ValueError:
    BUSQUEDA = {}
# Regla de Luis (10-dic): MANUAL (link que manda Luis) = solo buscar el producto y sacar presupuestos; él decide si el
# precio es razonable. AUTOMÁTICO (búsqueda nueva) = además escucha comentarios y puntaje final, para ver si valida solo.
MANUAL = os.environ.get("ORIGEN", "manual").strip().lower() != "descubrir"
PUBLICAR = os.environ.get("PUBLICAR", "si").lower().startswith("s")
SOURCING_MAX = int(os.environ.get("SOURCING_MAX", "3"))  # pedidos de sourcing a CJ por corrida
SOURCING_HECHOS = 0
REANALIZAR = os.environ.get("REANALIZAR", "no").lower().startswith("s")  # "si" = revisar otra vez videos ya revisados
INTENTO = int(os.environ.get("INTENTO", "0") or 0)  # reintentos automáticos cuando Google no responde
MAX_INTENTOS = 3


def es_falla_de_ia(r):
    """True si el video no se pudo revisar porque Google/las IA no respondieron (no porque no haya proveedor)."""
    m = (r.get("motivo") or "").lower()
    return r.get("estado") == "error" and bool(re.search(r"\bias?\b|cupo|no respondi|503|saturad", m))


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
    if radar.cj_sin_cupo():
        return []
    radar.turnos.esperar("cj")
    r = requests.post(radar.CJ + "/product/queryProductsByImage", json={"imageUrl": url_img},
                      headers={"CJ-Access-Token": tok}, timeout=60)
    if r.status_code == 401:
        return None  # la cuenta no tiene nivel 3: no hay búsqueda por imagen
    try:
        return [{"pid": d["id"], "nombre": d.get("nameEn"), "img": d.get("bigImage"), "tiendas": int(d.get("listedNum") or 0),
                 "precio": float(str(d.get("sellPrice") or "0").split("-")[0] or 0)} for d in (r.json().get("data") or [])][:6]
    except Exception:
        return []


def cj_por_nombre(tok, en, bodega=None):
    r = radar.cj_get(tok, "/product/listV2", page=1, size=20, keyWord=en, orderBy=0, **({"countryCode": bodega} if bodega else {}))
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
    paso(None, "🖐 VALIDACIÓN MANUAL (la mandaste tú): solo busco el proveedor y saco el presupuesto; tú decides el precio."
         if MANUAL else "🤖 BÚSQUEDA AUTOMÁTICA: pasa por todos los filtros (comentarios, ICP, puntaje mínimo).")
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
    diag_ig = (f"Cómo lo revisé: perfil del creador en Instagram: {rv.get('perfil') or 'sin dato'} · "
               f"búsqueda dentro de Instagram: {rv.get('dentro_ig') or 'no se hizo'} · "
               f"buscadores gratis {'respondieron' if rv.get('ok') else 'NO respondieron'}"
               + (f" ({rv.get('error')})" if rv.get("error") else "")
               + f" · por imagen (gratis): {', '.join(f'{k} {v}' for k, v in (rv.get('motores_imagen') or {}).items()) or 'sin respuesta'}"
               + f" · {len(rv.get('lens') or {})} posts de Instagram encontrados por imagen"
               + (f" (falló: {rv.get('error_serper')})" if rv.get("error_serper") else "" if tiktok.SERPER_KEY else " (sin Serper)")
               + f" · {len(rv.get('revisados') or [])} comparados con la huella digital.")
    ig_sin_verificar = False
    creador = rv.get("autor") or ""
    if creador and rv.get("perfil_existe") is None and not rv.get("cuenta"):
        # 11-dic (Luz trasera de bici): Instagram bloqueó la consulta del creador y salía ✅. La cuenta del creador es
        # la prueba más fuerte (el que lo grabó suele subirlo también a Instagram): si no se pudo mirar, no se afirma nada.
        ig_sin_verificar = True
        paso(None, f"⚠ INSTAGRAM SIN VERIFICAR: no pude revisar si el creador @{creador} tiene Instagram (Instagram bloqueó "
                   f"la consulta). Ábrelo tú antes de aprobar: https://www.instagram.com/{creador}/")
        log(f"  ⚠ Instagram sin verificar: no se pudo ver la cuenta de @{creador}")
        paso(None, diag_ig)
    elif rv.get("ok") and not rv.get("revisados"):
        ig_sin_verificar = True
        # Los buscadores respondieron pero ninguno trajo una publicación de Instagram para comparar: eso NO prueba que no
        # esté (11-dic: salía "✅ No está en Instagram" habiendo comparado 0). Se avisa como no verificado.
        paso(None, "⚠ INSTAGRAM SIN VERIFICAR: los buscadores respondieron, pero no trajeron ninguna publicación de Instagram "
                   "para comparar (0 comparadas). No puedo asegurar que no esté: míralo tú antes de aprobar.")
        log("  ⚠ Instagram sin verificar: 0 publicaciones comparadas")
        paso(None, diag_ig)
    elif not rv.get("ok") and not rv.get("revisados"):
        ig_sin_verificar = True
        # Ningún buscador respondió: no se dice "no está" (sería mentir). Se avisa y Luis lo mira antes de aprobar.
        paso(None, "⚠ NO PUDE REVISAR INSTAGRAM: los buscadores no respondieron ("
                   + (rv.get("error") or rv.get("error_serper") or "sin respuesta") + "). Míralo tú antes de aprobar.")
        log("  ⚠ Instagram sin revisar: ningún buscador respondió")
        paso(None, diag_ig)
    else:
        paso(True, f"No está en Instagram. Revisé {len(rv.get('revisados') or [])} publicaciones parecidas y ninguna es tu video."
                   + ("" if rv.get("lens") or tiktok.SERPER_KEY else " Sin búsqueda por imagen (Lens)."))
        paso(None, diag_ig)
    if rv.get("dudosos"):
        paso(True, "No verificado del todo: hay un video del mismo producto que ni el cálculo ni la IA pudieron confirmar. "
             "Míralo tú antes de aprobar: " + rv["dudosos"][0])
    img_v = next((b for b in (ia.bajar_imagen(u) for u in v["covers"]) if b), None)
    info = ia.identificar_video(mp4, v["titulo"]) if mp4 else None
    if not info:
        if not img_v:
            res.update(estado="error", motivo="No pude bajar ni el video ni la portada")
            return res, None
        info = identificar(img_v, v["titulo"])
        info["en"] = [info.get("en", "")]
    ULTIMO["info"] = info
    if not MANUAL and str(info.get("quien_vende") or "").lower() in ("negocio", "artesanal"):
        # Luis (14-dic): nada de negocios físicos ni artesanías; solo productos de fábrica que llegan por paquetería
        quien = "un negocio físico" if info["quien_vende"].lower() == "negocio" else "un producto artesanal o hecho a mano"
        paso(False, f"El video es de {quien}: no es lo que vendemos.")
        res.update(estado="no pasó", motivo=f"Video de {quien} (Luis: solo productos de proveedor)")
        log(f"  ✗ video de {quien}")
        return res, None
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
    # 1) AliExpress es el proveedor principal (Blueprint 2.1/3.1). CJ solo si AliExpress no lo tiene o no sirve.
    ae_p, pp_confirmar = None, False
    pp = BUSQUEDA.get(str((re.search(r"/video/(\d+)", url) or [None, url[-30:]])[1])) or {}
    if pp.get("ae_pid"):
        # Búsqueda AL REVÉS (Luis, 14-dic): el producto de AliExpress ya está elegido y este video se buscó para él.
        # Solo se mira que el video muestre ese producto o uno que hace lo mismo (si no, no sirve para venderlo).
        import ae_principal
        b_ae = ia.bajar_imagen(pp.get("ae_img")) if pp.get("ae_img") else None
        k_pp, pq_pp = (ia.elegir_parecido(mp4, [b_ae], info.get("es") or "", info.get("funcion_es") or "", video_ia=False)
                       if mp4 and b_ae else (None, "sin video o sin foto del proveedor"))
        if k_pp is None and pq_pp not in ("la IA no respondió", "sin video o sin foto del proveedor"):
            paso(False, f"El video muestra otro producto, no el de AliExpress que se buscó ({pq_pp}).")
            res.update(estado="no pasó", proveedor=pp.get("ae_img") and f"https://es.aliexpress.com/item/{pp['ae_pid']}.html",
                       motivo="El video no muestra el producto de AliExpress buscado: " + pq_pp)
            log("  ✗ búsqueda al revés: el video es de otro producto")
            return res, None
        pp_confirmar = k_pp is None  # la IA no pudo mirar: va a Revisar para que Luis compare
        p_ae, ae_msg = ae_principal.cotizar(pp["ae_pid"], fx, pp.get("ae_img", ""), pp.get("ae_nombre", ""),
                                            sku_elegido=pp.get("ae_sku"))  # 15-dic: la variante del video (ojos.py)
        if p_ae:
            ae_p = {**p_ae, "prueba": "búsqueda al revés (producto primero): " + (pq_pp or "")}
        else:
            paso(False, f"El producto de AliExpress no se puede vender en Colombia: {ae_msg}.")
            res.update(estado="no pasó", motivo="AliExpress: " + str(ae_msg))
            return res, None
    else:
        try:
            import ae_principal
            caps_ae = tiktok.fotogramas(mp4) if mp4 else ([img_v] if img_v else [])
            ae_p, ae_msg = ae_principal.buscar(mp4, caps_ae, v.get("cover"), info, fx, ia, log)
        except Exception as e:
            ae_p, ae_msg = None, f"falló la consulta ({str(e)[:80]})"
    if ae_p:
        paso(True, f"Lo encontré igual en AliExpress (proveedor principal): {ae_p['link']} · Ojo: los pedidos de AliExpress "
                   "todavía no salen solos; si se vende, el pedido se hace a mano en AliExpress.")
    else:
        paso(None, f"AliExpress: {ae_msg}. Lo busco en CJ.")
    # 2) Respaldo: CJ y otras fuentes
    cands = []
    recortes = info.get("recortes") or []  # el producto solo, sin manos ni fondo (lo sacó la búsqueda de AliExpress)
    if not ae_p:
        urls_img = []
        for k, b in enumerate(recortes[:2]):  # CJ busca por URL: se sube el recorte
            u = tiktok._subir_fotograma(b, f"recorte_{abs(hash(url)) % 10**9}_{k}")
            if u:
                urls_img.append(u)
        if v.get("cover"):
            urls_img.append(v["cover"])
        ci_total, sin_permiso = [], False
        for u in urls_img:
            ci = cj_por_imagen(tok, u)
            if ci is None:
                sin_permiso = True
                break
            ci_total += ci
        log(f"  CJ por imagen: {'sin permiso (cuenta nivel <3)' if sin_permiso else str(len(ci_total)) + ' resultados'}"
            f" ({len(urls_img) - (1 if v.get('cover') else 0)} recortes)")
        cands += [{**c, "fuente": "CJ por imagen"} for c in ci_total[:12]]
        for q in list(dict.fromkeys([*(info.get("busquedas_foto") or [])[:3], *(info.get("en") or [])[:2], info.get("es") or ""]))[:5]:
            if q:
                cands += [{**c, "fuente": "CJ por nombre"} for c in cj_por_nombre(tok, q)[:8]]
    otros = otros_por_imagen(v["cover"]) if v.get("cover") and not ae_p else []
    cands += [{"link": o["link"], "img": o["img"], "nombre": o["titulo"], "fuente": "AliExpress/Temu por imagen"} for o in otros[:4] if o.get("img")]
    vistos, uniq = set(), []
    for c in cands:
        k = c.get("pid") or c.get("link")
        if k and k not in vistos:
            vistos.add(k)
            uniq.append(c)
    if uniq and not ae_p:  # CLIP ordena por parecido con el PRODUCTO recortado: la IA compara primero los más parecidos
        try:
            import ae_principal
            caps_cj = recortes + (tiktok.fotogramas(mp4) if mp4 else ([img_v] if img_v else []))
            uniq = ae_principal.ordenar_por_parecido(caps_cj[:4], uniq)
        except Exception as e:
            log(f"  (no pude ordenar los de CJ por parecido: {str(e)[:80]})")
    log(f"  candidatos de proveedor: {len(uniq)} ({', '.join(sorted({c['fuente'] for c in uniq}))})")
    # La IA compara el VIDEO completo contra las fotos, de a 6
    elegido, por_que, posible, sin_ia = None, "", None, 0
    parecido, prueba_parecido, por_confirmar = None, "", False  # la 1.ª IA dijo "igual" y la verificación no confirmó
    por_confirmar = pp_confirmar
    if ae_p:
        elegido = {"pid": ae_p["pid"], "img": ae_p["img"], "nombre": ae_p["nombre"], "link": ae_p["link"], "fuente": "AliExpress"}
        por_que = ae_p.get("prueba", "")
    for i in range(0, min(len(uniq), 18), 6):
        grupo = [c for c in uniq[i:i + 6]]
        imgs, ok_c = [], []
        for c in grupo:
            b = ia.bajar_imagen(c["img"]) if c.get("img") else None
            if b:
                imgs.append(b)
                ok_c.append(c)
        if not imgs:
            continue
        if mp4:
            k, por_que = ia.elegir_igual_al_video(mp4, imgs, info.get("rasgos", ""))
            log(f"  fotos {i + 1}-{i + len(imgs)}: {'la IA eligió la ' + str(i + k + 1) if k is not None else 'ninguna igual'} · {por_que[:160]}")
            if k is None and por_que == "la IA no respondió":
                sin_ia += 1
        else:
            k = next((j for j, b in enumerate(imgs) if img_v and mismo(b, img_v)[0]), None)
        if k is not None:
            # Confirmación estricta: 6 detalles físicos, 2 modelos. Si no se confirma, se sigue buscando (nunca "posible").
            caps = tiktok.fotogramas(mp4) if mp4 else ([img_v] if img_v else [])
            ok, prueba = ia.mismo_producto(caps, imgs[k])
            log(f"  verificación por detalles de '{ok_c[k].get('nombre', '')[:50]}': {'IGUAL' if ok else 'DISTINTO' if ok is False else 'sin confirmar'} · {prueba}")
            if ok is False and ok_c[k].get("pid") and ia.solo_difiere_en_color():
                # Mismo producto en OTRO color: CJ suele vender varios colores. Se repite la MISMA verificación estricta
                # (6 detalles, 2 modelos) contra las fotos de las otras variantes; no se afloja ninguna regla.
                for u in fotos_variantes_cj(tok, ok_c[k]["pid"], ok_c[k].get("img")):
                    b = ia.bajar_imagen(u)
                    if not b:
                        continue
                    ok, prueba = ia.mismo_producto(caps, b)
                    log(f"    otra variante de color: {'IGUAL' if ok else 'DISTINTO' if ok is False else 'sin confirmar'} · {prueba}")
                    if ok:
                        ok_c[k] = {**ok_c[k], "img": u}
                        prueba = "(variante de otro color) " + prueba
                        break
            if ok:
                elegido, por_que = ok_c[k], prueba
                break
            if ok_c[k].get("pid") and not parecido:  # se guarda para que Luis lo confirme en vez de botarlo
                parecido, prueba_parecido = ok_c[k], prueba
            if ok is None and ia.ULTIMO_PROD.get("falto_segunda") and not posible:
                posible = ok_c[k]  # la 1.ª IA dijo "igual" pero no quedó IA con cupo para confirmar
            por_que = "La IA propuso un proveedor, pero la verificación por detalles no lo confirmó: " + prueba
    if not elegido and not posible and parecido:
        # Antes se descartaba sin que Luis lo viera (6 de 8 validaciones se caían aquí). Ahora va a Revisar marcado
        # "por confirmar": nunca se aprueba solo, Luis compara la foto del proveedor con el video y decide.
        elegido, por_que, por_confirmar = parecido, "POR CONFIRMAR: " + prueba_parecido, True
        paso(None, "🔎 Proveedor PARECIDO, la IA no lo pudo confirmar al 100%: compara tú la foto del proveedor con el video "
                   "antes de aprobar. " + (parecido.get("link") or ""))
        log(f"  🔎 proveedor parecido sin confirmar: {parecido.get('nombre', '')[:60]}")
    # 14-dic: el plan B del "más parecido" sirve para TODOS los videos (no solo los de IA): si no hay uno idéntico, se
    # busca el que hace lo mismo con forma parecida y va a Revisar POR CONFIRMAR (nunca se aprueba solo)
    if not elegido and not posible and mp4:
        # Plan B (Luis, 11-dic): en videos hechos con IA el producto exacto muchas veces NO existe. Se busca el producto
        # real más cercano (misma función y forma) y va a Revisar como POR CONFIRMAR: nunca se aprueba ni publica solo.
        try:
            import ae_principal
            pool = [{**c, "fuente": "AliExpress"} for c in (ae_principal.ULTIMOS or [])[:12]] + [c for c in uniq[:6] if c.get("pid")]
            vistos_p, imgs_p, ok_p = set(), [], []
            for c in pool:
                if c.get("pid") in vistos_p:
                    continue
                vistos_p.add(c.get("pid"))
                b = ia.bajar_imagen(c["img"]) if c.get("img") else None
                if b:
                    imgs_p.append(b)
                    ok_p.append(c)
            mejor = None
            for i in range(0, len(imgs_p), 6):
                k, pq_ = ia.elegir_parecido(mp4, imgs_p[i:i + 6], info.get("es") or "", info.get("funcion_es") or "",
                                            video_ia=bool(res.get("video_ia")))
                log(f"  plan B video IA, fotos {i + 1}-{i + len(imgs_p[i:i + 6])}: {'la ' + str(i + k + 1) if k is not None else 'ninguna'} · {pq_[:140]}")
                if k is not None and (mejor is None or pq_.startswith("[alta]")):
                    mejor = (ok_p[i + k], pq_)
                    if pq_.startswith("[alta]"):
                        break
            if mejor:
                c, pq_ = mejor
                if c["fuente"] == "AliExpress":
                    p_ae, m_ae = ae_principal.cotizar(c["pid"], fx, c["img"], c["nombre"])
                    if p_ae:
                        ae_p = {**p_ae, "prueba": "PARECIDO (video con IA) " + pq_}
                        elegido = {"pid": c["pid"], "img": c["img"], "nombre": c["nombre"], "link": c.get("link") or p_ae.get("link", ""), "fuente": "AliExpress"}
                    else:
                        log(f"  plan B: el parecido de AliExpress no se puede vender ({m_ae})")
                else:
                    elegido = c
                if elegido:
                    por_que, por_confirmar = ("POR CONFIRMAR (producto parecido" + (", video con IA" if res.get("video_ia") else "") + "): " + pq_), True
                    paso(None, ("🤖🔎 El video está hecho con IA y el producto exacto no existe en los proveedores. Encontré el "
                               if res.get("video_ia") else "🔎 No hay uno idéntico en los proveedores. Encontré el ")
                               + f"producto REAL más parecido en {elegido['fuente']}: {elegido.get('link', '')} · {pq_}. "
                               "Compáralo tú con el video: si sirve igual, apruébalo; en la edición se tapa lo que el real no tenga.")
                    log(f"  🤖🔎 plan B video IA: {elegido.get('nombre', '')[:60]}")
        except Exception as e:
            log(f"  plan B video IA falló: {str(e)[:100]}")
    if not elegido and posible:
        # No es "no hay proveedor": hay uno que parece igual, pero las IA se quedaron sin cupo para la 2.ª confirmación.
        ULTIMO["elegido"] = posible
        link = posible.get("link") or (f"https://cjdropshipping.com/product/producto-p-{posible['pid']}.html" if posible.get("pid") else "")
        paso(False, "Encontré un proveedor que parece el mismo producto, pero las IA de confirmación se quedaron sin cupo hoy. "
                    "Míralo tú o manda el video otra vez mañana: " + link)
        res.update(estado="error", proveedor=link,
                   motivo="Sin confirmar por falta de cupo de IA (no es que no haya proveedor). Posible: " + link)
        log(f"  ? posible proveedor sin confirmar (IA sin cupo): {link}")
        return res, None
    if not elegido and sin_ia and not posible:
        # No se pudo revisar: no es lo mismo que "no hay proveedor". Se deja reenviable.
        paso(False, f"No pude comparar el video con los {len(uniq)} proveedores que encontré: las IA no respondieron "
                    "(sin cupo o caídas). No significa que no exista. Mándalo otra vez más tarde.")
        res.update(estado="error", motivo=f"No se pudo revisar: las IA no respondieron ({len(uniq)} proveedores sin comparar).")
        log("  ? no se pudo comparar con los proveedores: las IA no respondieron")
        return res, None
    if not elegido:
        paso(False, "No encontré ningún proveedor que venda exactamente ese mismo producto.")
        res.update(estado="sin proveedor", motivo="Ningún proveedor es exactamente el mismo producto del video. " + por_que)
        log("  ✗ sin proveedor igual al video")
        return res, None
    ULTIMO["elegido"] = elegido
    log(f"  proveedor igual al video: {elegido['fuente']} — {elegido.get('nombre', '')[:60]} ({por_que})")
    if elegido.get("pid"):
        if not ae_p and por_confirmar:
            paso(None, "🔎 Encontré en CJ un producto PARECIDO, no confirmado como igual: compara tú la foto con el video. "
                       "Si no es el mismo, recházalo con el motivo \"proveedor distinto\".")
        elif not ae_p:
            paso(True, "Lo encontré igual en CJ (el proveedor que despacha solo).")
        radar.ULTIMO_MX[0] = ""
        p = ae_p if ae_p else radar.cotizar(tok, {**elegido, "es": info.get("es"), "funcion_es": info.get("funcion_es"), "kw": (info.get("en") or [""])[0],
                                "porque": "Video validado por Luis", "gancho": ""}, fx)
        if p:  # la cotización de AliExpress no trae el nombre del producto: sin esto todo producto de AliExpress fallaba con 'es'
            p = {**p}
            p.setdefault("es", info.get("es") or elegido.get("nombre", ""))
            p.setdefault("funcion_es", info.get("funcion_es") or "")
            p.setdefault("kw", (info.get("en") or [""])[0])
            p.setdefault("porque", "Video validado por Luis" if MANUAL else "Encontrado por la búsqueda nueva")
            p.setdefault("gancho", "")
            if ae_p:
                ae_p = p
        if not p or not p["paises"]:
            paso(False, "No se puede vender en Colombia: " + (radar.ULTIMO_MX[0] or "sin envío certificado") + ".")
            res.update(estado="rechazado", motivo=f"Está en {elegido['fuente']} pero no llega a Colombia "
                                                   "(envío ≤12 USD y ≤35 días)")
            log("  ✗ no llega a Colombia con envío ≤12 USD y ≤35 días")
            return res, None
        vid_id = (re.search(r"/video/(\d+)", url) or [None, url[-30:]])[1]
        if MANUAL:  # validación manual: sin escucha ni puntaje (no gasta IA en eso); Luis decide con el presupuesto
            cs, pq, gm = [], None, {}
        else:
            import escucha
            cs = escucha.comentarios(url)
            pq = escucha.paquete(cs, producto=info.get("es") or elegido.get("nombre", ""),
                                 video=" · ".join(str(x) for x in (v.get("title"), info.get("funcion_es")) if x),
                                 ficha=str(elegido.get("nombre", "")) + " · " + str(p.get("descripcion") or "")[:600], ia=ia)
            gm = escucha.para_radar(pq)
            escucha.guardar(vid_id, url, info.get("es") or "", pq)
            c = pq["conteo"]
            paso(None, f"Escuché {c['total']} comentarios: {c['intencion']}% piden precio o lo quieren"
                 + (f" · ángulo: {pq['angulo']}" if pq.get("angulo") else "")
                 + (f" · ⚠ {pq['alerta']}" if pq.get("alerta") else ""))
        v.update(presenta="", casa=None, motor="video")
        rv_ig = tiktok.ULTIMA_REVISION_IG or {}
        p["instagram"] = {"videos_en_instagram": 0, "videos_libres": 1, "ejemplos": [],
                          "capturas": rv_ig.get("capturas", 0), "revisados": (rv_ig.get("revisados") or [])[:10]}
        pz, fila, pasa, inten = radar.puntuar(p, v, [v], cs, gm if isinstance(gm, dict) else {})
        fin = None
        try:  # Mejora 8: puntaje final único (tendencia · proveedor · video · clientas) — solo en el automático
            if MANUAL:
                raise StopIteration
            import final
            info_b = (BUSQUEDA.get(str(vid_id)) or {})
            e1 = (info_b["e1"], "producto en tendencia en la búsqueda nueva") if info_b.get("e1") is not None else (None, "no pasó por la búsqueda nueva")
            fin = final.calcular({"e1": e1, "e2": final.e2_proveedor(p), "e3": final.e3_video(v, info_b.get("e3")),
                                  "e5": final.e5_clientas(pq)})
            dd = json.loads(fila.get("detalle") or "{}")
            dd["partes_detalle"] = dd.get("partes")
            dd["partes"] = fin["partes"]
            dd["final"] = fin
            fila["detalle"] = json.dumps(dd, ensure_ascii=False)
            fila["puntaje"] = str(fin["total"])
            pz = fin["total"]
            import fases
            fp, fn = fases.P(), fases.fase_actual()
            dd["fase"] = fn
            fila["detalle"] = json.dumps(dd, ensure_ascii=False)
            nota_fase = (f" · ✅ pasa el mínimo de {fn} ({fp['min_puntaje_final']})" if fin["total"] >= fp["min_puntaje_final"]
                         else f" · ⚠️ por debajo del mínimo de {fn} ({fp['min_puntaje_final']})")
            paso(None, f"Puntaje final {fin['total']}/100: " + " · ".join(f"{x['n']} {x['p']}/{x['m']}" for x in fin["partes"] if x["m"]) + nota_fase)
        except StopIteration:
            pass
        except Exception as e:
            paso(None, f"No pude calcular el puntaje final ({str(e)[:80]}); queda el de antes.")
        if not MANUAL and fin is not None:
            # Automático (Luis, 10-dic): balance. Lo que no llega al mínimo no se le muestra; el manual decide Luis.
            import fases
            fp = fases.P()
            icp = (pq or {}).get("intencion_icp_porcentaje")
            cnt = (pq or {}).get("conteo") or {}
            tot = int(cnt.get("total", 0) or 0)
            inten = cnt.get("intencion")
            if inten is None:
                inten = (pq or {}).get("intencion_compra_porcentaje")
            quejas = cnt.get("queja")
            info_c = BUSQUEDA.get(str(vid_id)) or {}

            def falta_con(fp):
                return (f"solo {tot} comentarios (mínimo {fp['min_comentarios_clientas']}): no se sabe si de verdad quieren comprar"
                     if tot < fp["min_comentarios_clientas"] else
                     f"solo {inten}% de los comentarios quieren comprar (mínimo {fp['min_intencion']}%)"
                     if isinstance(inten, (int, float)) and inten < fp["min_intencion"] else
                     f"{quejas}% de los comentarios son quejas (máximo {fp['max_quejas']}%)"
                     if isinstance(quejas, (int, float)) and quejas >= fp["max_quejas"] else
                     f"puntaje {fin['total']}/100 (mínimo {fp['min_puntaje_final']})" if fin["total"] < fp["min_puntaje_final"] else
                     f"solo {icp}% de mujeres 30+ hispanohablantes quieren comprar (mínimo {fp['min_intencion_icp']}%)"
                     if isinstance(icp, (int, float)) and icp < fp["min_intencion_icp"] else None)
            falta = None if fp.get("solo_instagram") else falta_con(fp)
            carril = info_c.get("carril") or "estricto"
            if fp.get("solo_instagram") and falta_con(fp):
                paso(None, "📊 Comentarios y puntaje: " + falta_con(fp) + ". Ya no descarta (Luis, 14-dic: la única regla es "
                           "que no esté en Instagram); se guarda para aprender qué importa.")
            if falta and fp.get("flexible") and int(info_c.get("cupo_flexible") or 0) > 0 and not falta_con({**fp, **fp["flexible"]}):
                # Carril flexible (prueba A/B de Luis): no llega al estricto pero sí al flexible y hay cupo hoy
                paso(None, f"🧪 Carril FLEXIBLE (prueba): no llega al estricto ({falta}) pero sí a los mínimos flexibles.")
                falta, carril = None, "flexible"
            dd = json.loads(fila.get("detalle") or "{}")
            dd["carril"] = carril
            fila["detalle"] = json.dumps(dd, ensure_ascii=False)
            if falta:
                paso(False, "No llega al mínimo de la búsqueda automática: " + falta + ".")
                res.update(estado="no pasó", proveedor=p.get("link", ""), motivo="No llega al mínimo: " + falta)
                log("  ✗ no llega al mínimo: " + falta)
                return res, None
        if True:  # Luis (11-dic): en testeo NO se descarta por oferta débil; solo se avisa y él decide
            try:
                pr = radar.precios_cop(fila.get("costo_usd"), json.loads(fila.get("detalle") or "{}").get("presupuesto") or [])
                if pr and round(100 * (1 - pr[1] / (2 * pr[0]))) < 25:
                    paso(None, f"⚠ Oferta débil: el Lleva 2 solo ahorra {round(100 * (1 - pr[1] / (2 * pr[0])))}% "
                               "(lo bueno es 25% o más). El producto cuesta mucho para ganar $50.000 y dar buen descuento.")
            except Exception:
                pass
        fila["motivo_ia"] = (("🔎 PROVEEDOR POR CONFIRMAR · " if por_confirmar else "")
                             + f"Video enviado por Luis · proveedor: {elegido['fuente']} · {por_que}")
        rv2 = tiktok.ULTIMA_REVISION_IG or {}
        fila["motivo_ia"] += (f" · Instagram verificado: {rv2.get('capturas', 0)} capturas + portada en Google Lens, "
                              f"{len(rv2.get('revisados') or [])} posts parecidos revisados por IA, ninguno es este video")
        fila["estado"] = "APROBADO" if PUBLICAR and not por_confirmar else "PENDIENTE"  # por confirmar: decide Luis
        try:
            ofs = radar.ofertas(p)
            if ofs:  # la tabla completa por país está en la página Revisar y en Telegram; aquí solo un resumen corto
                paso(None, "💰 " + radar.ofertas_resumen(ofs))
        except Exception as e:
            ofs = []
            log(f"  no pude calcular las ofertas por país: {str(e)[:80]}")
        if p.get("aviso_promo"):
            paso(None, "💲 " + p["aviso_promo"] + ".")
        paso(True, f"Se puede vender en {len(p['paises'])} de {len(radar.PAISES)} país(es): "
             + ", ".join(f"{x['nom']} ({x['envio']} USD, {x['dias']} días)" for x in p["paises"].values()) + "."
             + (f" No llega a: {', '.join(radar.PAISES[c][0] for c in p.get('sin_envio') or [])}." if p.get("sin_envio") else ""))
        try:
            dd = json.loads(fila.get("detalle") or "{}")
            dd["pasos"] = ULTIMO["pasos"]
            dd["paquete_venta"] = pq
            fila["detalle"] = json.dumps(dd, ensure_ascii=False)
        except Exception:
            pass
        # Precio de la tienda (COP) que deja la ganancia mínima en TODOS los países: lo calcula el sistema, no Luis
        try:
            max_usd = p["costo"] + max(x["envio"] for x in p["paises"].values())
            precio_todos = int(-(-((max_usd * fx["COP"] + 50000) / 0.96) // 1000) * 1000 - 100)
            fila["precio_cop"] = str(precio_todos)
            costo_cop = round(max_usd * fx["COP"])
            paso(True, (f"Presupuesto: producto + envío más caro ${costo_cop:,.0f} COP · ganancia bruta $50.000 por venta · "
                        f"comisión de pago 4% → precio en la tienda ${precio_todos:,.0f} COP. "
                        "Tú decides si ese precio es razonable para el producto.").replace(",", "."))
            dd = json.loads(fila.get("detalle") or "{}")
            dd["pasos"] = ULTIMO["pasos"]
            dd["precio_todos_cop"] = precio_todos
            dd["ofertas"] = ofs
            dd["origen"] = "manual" if MANUAL else "automatico"
            dd["proveedor_por_confirmar"] = por_confirmar
            dd["instagram_sin_verificar"] = ig_sin_verificar
            fila["detalle"] = json.dumps(dd, ensure_ascii=False)
        except Exception:
            pass
        if not ae_p:
            colombia(mp4, img_v, v, info, fx, fila, paso)
        else:  # con AliExpress Colombia ya va incluida en la cotización de los 9 países
            try:
                dd = json.loads(fila.get("detalle") or "{}")
                co = p["paises"].get("CO")
                dd["colombia"] = ({"precio_cop": co["venta"], "envio": co["envio"], "dias": co["dias"], "link": p["link"]}
                                  if co else {"no": "AliExpress no envía a Colombia"})
                dd["proveedor"] = "AliExpress"
                fila["detalle"] = json.dumps(dd, ensure_ascii=False)
            except Exception:
                pass
        res.update(estado="validado", motivo=f"{elegido['fuente']} · {pz}/100", proveedor=p["link"])
        log(f"  ✓ validado · {pz}/100")
        return res, fila
    co = colombia(mp4, img_v, v, info, fx, None, paso)
    if co:
        res["colombia"] = co
    global SOURCING_HECHOS
    ali = "aliexpress." in elegido["link"]
    alta = por_que.startswith("[alta]")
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


def colombia(mp4, img_v, v, info, fx, fila, paso):
    """Regla de Luis (9-dic): Colombia se vende con AliExpress. Busca el mismo producto con envío a Colombia y lo anota."""
    try:
        caps = tiktok.fotogramas(mp4) if mp4 else ([img_v] if img_v else [])
        co, por_que = ae_colombia.buscar(mp4, caps, v.get("cover"), info, fx["COP"], ia, log)
    except Exception as e:
        co, por_que = None, f"falló la consulta a AliExpress ({str(e)[:80]})"
    if co:
        paso(True, f"Colombia con AliExpress: el mismo producto llega en {co['dias']} días, envío {co['envio']} USD, "
                   f"precio en Colombia ${co['precio_cop']:,.0f} COP: {co['link']}".replace(",", "."))
    else:
        paso(None, "Colombia: " + por_que + ".")
    if fila is not None:
        try:
            dd = json.loads(fila.get("detalle") or "{}")
            dd["pasos"] = ULTIMO["pasos"]
            dd["colombia"] = co or {"no": por_que}
            fila["detalle"] = json.dumps(dd, ensure_ascii=False)
        except Exception:
            pass
    return co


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
        except Exception as e:  # error del sistema (no del producto): se dice claro y queda en errores para la retro
            import traceback
            donde = traceback.extract_tb(e.__traceback__)[-1]
            r, f = {"link": url, "estado": "error",
                    "motivo": f"Error del sistema (no del producto): {type(e).__name__} {str(e)[:120]} en "
                              f"{os.path.basename(donde.filename)}:{donde.lineno}. Se puede reenviar."}, None
            log("  ✗ " + r["motivo"])
        resultados.append(r)
        if f:
            filas.append(f)
        elif es_falla_de_ia(r) and INTENTO < MAX_INTENTOS:
            # Google no respondió: no es un rechazo. No se pone tarjeta; el gestor lo vuelve a intentar solo en 30 min.
            r["reintentar"] = True
            log(f"  ↻ Google no respondió: lo reintento solo en 30 minutos (intento {INTENTO + 1} de {MAX_INTENTOS})")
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
