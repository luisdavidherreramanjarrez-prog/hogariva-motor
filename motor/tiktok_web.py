"""Búsqueda directa en tiktok.com con un navegador escondido (Playwright).
Solo lee lo público que muestra la página de búsqueda, despacio y sin cuenta.
Si TikTok pide verificación (captcha) o bloquea, se detiene y devuelve vacío: NO intenta saltarse nada."""
import json
import sys
import time
import urllib.parse


def buscar(consulta, max_scroll=4, region="MX"):
    from playwright.sync_api import sync_playwright

    items = {}
    estado = {"bloqueado": False}

    def leer(resp):
        url = resp.url
        if "/api/search/" not in url and "/api/search/item" not in url:
            return
        try:
            j = resp.json()
        except Exception:
            return
        for d in j.get("item_list") or [x.get("item") for x in j.get("data") or [] if isinstance(x, dict) and x.get("item")]:
            if not isinstance(d, dict) or not d.get("id"):
                continue
            st = d.get("stats") or d.get("statsV2") or {}
            au = d.get("author") or {}
            vid = d.get("video") or {}
            items[d["id"]] = {
                "url": f"https://www.tiktok.com/@{au.get('uniqueId', '')}/video/{d['id']}",
                "views": int(st.get("playCount") or 0), "shares": int(st.get("shareCount") or 0),
                "likes": int(st.get("diggCount") or 0), "coments": int(st.get("commentCount") or 0),
                "t": int(d.get("createTime") or 0), "cover": vid.get("cover") or vid.get("originCover") or "",
                "covers": [c for c in (vid.get("cover"), vid.get("originCover"), vid.get("dynamicCover")) if c],
                "autor": au.get("uniqueId", ""), "titulo": str(d.get("desc") or "")[:200], "region": d.get("locationCreated", ""),
                "fuente": "tiktok",
            }

    with sync_playwright() as p:
        nav = p.chromium.launch(headless=True)
        ctx = nav.new_context(locale="es-MX", viewport={"width": 1280, "height": 900},
                              user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
        pg = ctx.new_page()
        pg.on("response", leer)
        pg.goto("https://www.tiktok.com/search/video?q=" + urllib.parse.quote(consulta), wait_until="domcontentloaded", timeout=60000)
        time.sleep(6)
        for _ in range(max_scroll):
            html = pg.content().lower()
            if "captcha" in html or "verify to continue" in html or "verificar" in html and "captcha" in html:
                estado["bloqueado"] = True
                break
            pg.mouse.wheel(0, 2500)
            time.sleep(3.5)
        nav.close()
    return list(items.values()), estado["bloqueado"]


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "rodillo quita pelusa"
    vs, bloq = buscar(q)
    vs.sort(key=lambda v: -v["views"])
    print(json.dumps({"consulta": q, "bloqueado": bloq, "videos": len(vs),
                      "mas_300mil": sum(1 for v in vs if v["views"] >= 300000),
                      "top": [{k: v[k] for k in ("url", "views", "t", "titulo")} for v in vs[:8]]}, ensure_ascii=False, indent=1))
