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
import tiktok  # noqa: E402
from radar import log, mil  # noqa: E402

LINKS = os.environ.get("LINKS", "")
PUBLICAR = os.environ.get("PUBLICAR", "si").lower().startswith("s")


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


def procesar(tok, fx, url, ya_videos):
    res = {"link": url, "estado": "", "motivo": ""}
    if "instagram.com" in url:
        res.update(estado="rechazado", motivo="Es un link de Instagram: manda el link de TikTok del video")
        return res, None
    d = tiktok.tikwm_video(url)
    if not d:
        res.update(estado="error", motivo="No pude leer el video (link roto o privado)")
        return res, None
    v = {"url": url, "views": int(d.get("play_count") or 0), "shares": int(d.get("share_count") or 0),
         "likes": int(d.get("digg_count") or 0), "coments": int(d.get("comment_count") or 0), "t": int(d.get("create_time") or 0),
         "cover": d.get("origin_cover") or d.get("cover") or "", "covers": [c for c in (d.get("origin_cover"), d.get("cover")) if c],
         "autor": (d.get("author") or {}).get("unique_id") or "", "titulo": str(d.get("title") or "")[:200], "fuente": "luis"}
    log(f"· {url} — {mil(v['views'])} vistas")
    ig = tiktok.video_en_instagram(v)
    if ig:
        res.update(estado="rechazado", motivo="Ese video ya está en Instagram: " + ig[0])
        log("  ✗ ya está en Instagram")
        return res, None
    img_v = next((b for b in (ia.bajar_imagen(u) for u in v["covers"]) if b), None)
    if not img_v:
        res.update(estado="error", motivo="No pude bajar la portada del video")
        return res, None
    info = identificar(img_v, v["titulo"])
    log(f"  producto: {info.get('es')} ({info.get('en')})")
    # 1) CJ por imagen, 2) CJ por nombre — la IA confirma que sea el MISMO producto
    candidatos = cj_por_imagen(tok, v["cover"])
    via = "CJ por imagen"
    log(f"  CJ por imagen: {'sin permiso (cuenta nivel <3)' if candidatos is None else str(len(candidatos)) + ' resultados'}")
    if candidatos is None:
        log("  (CJ no permite búsqueda por imagen en esta cuenta: uso nombre)")
        candidatos = []
    if not candidatos:
        candidatos, via = cj_por_nombre(tok, info.get("en", "")), "CJ por nombre"
        log(f"  CJ por nombre '{info.get('en')}': {len(candidatos)} resultados")
    elegido = None
    for c in candidatos[:6]:
        img_c = ia.bajar_imagen(c["img"]) if c.get("img") else None
        if img_c:
            ok, r = mismo(img_c, img_v)
            if ok:
                elegido = c
                break
    if elegido:
        p = radar.cotizar(tok, {**elegido, "es": info.get("es"), "funcion_es": info.get("funcion_es"), "kw": info.get("en"),
                                "porque": "Video validado por Luis", "gancho": ""}, fx)
        if not p or not p["paises"]:
            res.update(estado="rechazado", motivo=f"Está en CJ ({via}) pero sin envío certificado a tus países (máx 12 USD y 35 días)")
            return res, None
        cs = tiktok.tikwm_comentarios(url)
        gm = ia.texto(radar.PROMPT_COM + "\n\nComentarios:\n" + "\n".join("- " + c for c in cs)) if cs else {}
        v.update(presenta="", casa=None, motor="luis")
        p["instagram"] = {"videos_en_instagram": 0, "videos_libres": 1, "ejemplos": []}
        pz, fila, pasa, inten = radar.puntuar(p, v, [v], cs, gm if isinstance(gm, dict) else {})
        fila["motivo_ia"] = f"Video enviado por Luis · proveedor encontrado: {via}"
        fila["estado"] = "APROBADO" if PUBLICAR else "PENDIENTE"
        res.update(estado="validado", motivo=f"{via} · {pz}/100", proveedor=p["link"])
        log(f"  ✓ proveedor en {via} · {pz}/100")
        return res, fila
    # 3) AliExpress/Temu/Alibaba por imagen (Google Lens) — la IA confirma que sea el MISMO producto
    otros = otros_por_imagen(v["cover"])
    log(f"  búsqueda por imagen en AliExpress/Temu/Alibaba: {len(otros)} resultados")
    ali = None
    claves = {w for w in re.findall(r"[a-z]{4,}", (info.get("en", "") + " " + info.get("es", "")).lower())}
    for o in otros[:6]:
        if claves and not claves & set(re.findall(r"[a-z]{4,}", (o.get("titulo", "") + " " + o["link"]).lower())):
            continue  # el título no tiene nada que ver con el producto (ej. ropa)
        img_o = ia.bajar_imagen(o["img"]) if o.get("img") else None
        if img_o and mismo(img_o, img_v)[0]:
            ali = o
            break
    if ali:
        # con la foto limpia del proveedor, CJ por imagen suele encontrarlo mejor
        for c in (cj_por_imagen(tok, ali["img"]) or [])[:6]:
            img_c = ia.bajar_imagen(c["img"]) if c.get("img") else None
            if img_c and mismo(img_c, img_v)[0]:
                p = radar.cotizar(tok, {**c, "es": info.get("es"), "funcion_es": info.get("funcion_es"), "kw": info.get("en"),
                                        "porque": "Video validado por Luis", "gancho": ""}, fx)
                if p and p["paises"]:
                    cs = tiktok.tikwm_comentarios(url)
                    gm = ia.texto(radar.PROMPT_COM + "\n\nComentarios:\n" + "\n".join("- " + c for c in cs)) if cs else {}
                    v.update(presenta="", casa=None, motor="luis")
                    p["instagram"] = {"videos_en_instagram": 0, "videos_libres": 1, "ejemplos": []}
                    pz, fila, pasa, inten = radar.puntuar(p, v, [v], cs, gm if isinstance(gm, dict) else {})
                    fila["motivo_ia"] = "Video enviado por Luis · proveedor encontrado: CJ por imagen (vía foto de AliExpress)"
                    fila["estado"] = "APROBADO" if PUBLICAR else "PENDIENTE"
                    res.update(estado="validado", motivo=f"CJ por imagen · {pz}/100", proveedor=p["link"])
                    log(f"  ✓ proveedor en CJ (vía foto de AliExpress) · {pz}/100")
                    return res, fila
        # NO se pide sourcing automático todavía: la IA se equivocó en las pruebas. Queda como propuesta para que Luis lo confirme.
        res.update(estado="proponer sourcing", motivo=f"No está en CJ. Posible proveedor: {ali['link']} — revísalo y, si es el mismo, pide el sourcing en CJ.",
                   proveedor=ali["link"])
        log(f"  … no está en CJ; posible proveedor para revisar: {ali['link']}")
        return res, None
    res.update(estado="sin proveedor", motivo="No lo encontré en CJ ni en AliExpress/otros por imagen")
    return res, None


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
        try:
            r, f = procesar(tok, fx, url, ya_videos)
        except Exception as e:
            r, f = {"link": url, "estado": "error", "motivo": str(e)[:200]}, None
        resultados.append(r)
        if f:
            filas.append(f)
    resumen = {"filas": filas, "publicar": PUBLICAR, "gestor": resultados, "log": radar.LOG[-150:], "minutos": round((time.time() - t0) / 60, 1),
               "nota": f"GESTOR: {sum(1 for r in resultados if r['estado'] == 'validado')} validados de {len(links)} links",
               "motores": {"texto": ia.REGISTRO["texto"], "fotos": ia.REGISTRO["fotos"], "tiktok": tiktok.REGISTRO}}
    log(resumen["nota"])
    requests.post(f"{radar.N8N}/webhook/{radar.PUERTA}", json=resumen, timeout=180)
    json.dump(resumen, open("resultado.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
