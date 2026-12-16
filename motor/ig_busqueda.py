"""Búsqueda DENTRO de Instagram (como la lupa de la app) para saber si un video ya fue resubido por cualquier cuenta.

Usa una CUENTA DE BÚSQUEDA secundaria de Luis (nunca la de la tienda): si Instagram la limita, la tienda no se
entera. La sesión se guarda en el servidor para no iniciar sesión cada vez (iniciar sesión seguido es lo que
Instagram vigila). Busca:
- Reels por palabras (la pestaña "Reels" de la búsqueda): las palabras del video y el nombre del producto.
- Reels por hashtags del video.
Cada resultado trae su miniatura, que después se compara con la huella digital del video (cálculo, no "parece").
Si no hay cuenta configurada o Instagram pide verificación, devuelve [] con la nota: nunca dice "no está".
"""
import json
import os
import time
from pathlib import Path

USUARIO = os.environ.get("IG_BUSCADOR_USER", "").strip()
CLAVE = os.environ.get("IG_BUSCADOR_CLAVE", "").strip()
SESION = Path(os.environ.get("IG_SESION", "/medios/.ig_busqueda_sesion.json"))
_CLIENTE = [None]
ESTADO = {"nota": ""}


class PideCodigo(Exception):
    pass


def _pide_codigo(usuario, metodo):
    marca = Path(os.environ.get("MEDIOS_DIR", "/medios")) / ".ig_busqueda_aviso"
    try:  # un aviso por día como máximo
        if not marca.exists() or time.time() - marca.stat().st_mtime > 86400:
            marca.touch()
            import sys as _s
            _s.path.insert(0, str(Path(__file__).resolve().parent.parent))
            from trabajador import avisar
            avisar.enviar(f"🔐 Instagram pide un código para la cuenta de búsqueda {usuario}. Mientras tanto las tarjetas "
                          "salen como INSTAGRAM SIN VERIFICAR. Para arreglarlo, en el servidor escribe:\n"
                          "bash /opt/hogariva/.repo/blueprint/servidor/ig_probar.sh\n"
                          "y pon el código que te llegue al correo de esa cuenta.")
    except Exception:
        pass
    raise PideCodigo("Instagram pide código de verificación (aviso enviado a Luis)")


def cliente():
    if _CLIENTE[0] is not None:
        return _CLIENTE[0]
    if not (USUARIO and CLAVE):
        ESTADO["nota"] = "sin cuenta de búsqueda de Instagram configurada"
        return None
    try:
        from instagrapi import Client
        c = Client()
        c.delay_range = [2, 5]  # pausas humanas entre llamadas
        if os.environ.get("IG_INTERACTIVO") != "1":
            # Trabajando solo no hay nadie para escribir el código: no se queda esperando, avisa a Luis y sigue.
            # Luis lo resuelve con: bash /opt/hogariva/.repo/blueprint/servidor/ig_probar.sh
            c.challenge_code_handler = _pide_codigo
        if SESION.exists():
            c.load_settings(SESION)
        c.login(USUARIO, CLAVE)
        try:
            SESION.parent.mkdir(parents=True, exist_ok=True)
            c.dump_settings(SESION)
        except OSError:
            pass
        _CLIENTE[0] = c
        return c
    except Exception as e:
        ESTADO["nota"] = "Instagram no dejó entrar a la cuenta de búsqueda: " + str(e)[:80]
        return None


def perfil(usuario):
    """La cuenta del creador vista desde ADENTRO de Instagram (cuenta de búsqueda): (existe, posts, nota).
    Instagram bloquea (429) las consultas de afuera; adentro no. None = no se pudo saber."""
    c = cliente()
    if c is None:
        return None, [], ESTADO.get("nota") or "sin cuenta de búsqueda"
    try:
        u = c.user_info_by_username_v1(usuario)
    except Exception as e:
        if "notfound" in type(e).__name__.lower() or "not found" in str(e).lower():
            return False, [], "no existe esa cuenta en Instagram"
        return None, [], "la cuenta de búsqueda no pudo ver el perfil: " + str(e)[:60]
    if getattr(u, "is_private", False):
        return True, [], "cuenta privada: no se ven sus publicaciones"
    try:
        medias = c.user_medias_v1(u.pk, 30)  # 12-dic: con 12 se podía escapar un video un poco más viejo del creador
    except Exception:
        medias = []
    posts = [{"link": f"https://www.instagram.com/p/{m.code}/", "imgs": [str(m.thumbnail_url)] if m.thumbnail_url else [],
              "texto": str(getattr(m, "caption_text", "") or "")[:200]} for m in medias]
    return True, posts, f"{len(posts)} publicaciones recientes"


def _medios(obj, out):
    """Encuentra los reels en la respuesta cruda (la forma cambia según la versión de Instagram)."""
    if isinstance(obj, dict):
        if obj.get("code") and (obj.get("image_versions2") or obj.get("thumbnail_url")):
            cands = ((obj.get("image_versions2") or {}).get("candidates") or [])
            thumb = obj.get("thumbnail_url") or (cands[-1].get("url") if cands else "")
            cap = obj.get("caption") or {}
            out.append({"link": f"https://www.instagram.com/reel/{obj['code']}/", "thumbnailUrl": thumb,
                        "title": (cap.get("text") if isinstance(cap, dict) else str(cap or ""))[:160]})
        for v in obj.values():
            _medios(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _medios(v, out)
    return out


def buscar(consultas, hashtags=(), por_consulta=30, producto=""):
    """[{"link","thumbnailUrl","title"}] de reels de Instagram para esas palabras y hashtags.
    1.º la cuenta de búsqueda (gratis). Respaldo: Apify (scraper oficial de hashtags, crédito gratis mensual)."""
    c = cliente()
    if c is None:
        r = apify_hashtags(hashtags or [x.replace(" ", "") for x in consultas if x][:1], por_consulta)
        if r:
            ESTADO["nota"] = f"{len(r)} reels revisados dentro de Instagram (respaldo Apify)"
        return r
    out, vistos = [], set()
    for q in [x for x in consultas if x][:3]:
        try:
            for m in _medios(c.fbsearch_reels_v2(q), [])[:por_consulta]:
                if m["link"] not in vistos:
                    vistos.add(m["link"])
                    out.append(m)
        except Exception as e:
            ESTADO["nota"] = f"la búsqueda '{q}' falló: {str(e)[:60]}"
        time.sleep(2)
    # 15-dic: el chequeo del sábado mostró "0 reels" con la búsqueda por palabras (Instagram cambió esa respuesta). Si no
    # trae nada, se busca por hashtag con las mismas palabras (#organizadordecocina), que sí devuelve reels.
    if not out:
        import unicodedata
        extra = ["".join(ch for ch in unicodedata.normalize("NFD", x.lower()) if ch.isalnum() and unicodedata.category(ch) != "Mn")
                 for x in consultas if x]
        hashtags = list(dict.fromkeys(list(hashtags) + [h for h in extra if 4 <= len(h) <= 40]))
    for h in [x.lstrip("#") for x in hashtags if x][:2]:
        try:
            for m in c.hashtag_medias_reels_v1(h, amount=por_consulta):
                link = f"https://www.instagram.com/reel/{m.code}/"
                if link not in vistos:
                    vistos.add(link)
                    out.append({"link": link, "thumbnailUrl": str(m.thumbnail_url or ""), "title": (m.caption_text or "")[:160]})
        except Exception as e:
            ESTADO["nota"] = f"el hashtag #{h} falló: {str(e)[:60]}"
        time.sleep(2)
    if out:
        ESTADO["nota"] = f"{len(out)} reels revisados dentro de Instagram"
        return out
    # 16-dic: la cuenta de búsqueda entra, pero Instagram le devuelve TODO vacío ("status: ok", 0 reels): le limitó la
    # búsqueda. Respaldo: Apify (hashtags), con las mismas palabras. Si tampoco hay nada, la nota lo dice (nunca "no está").
    # 16-dic: Apify se consulta UNA vez por producto (no por video) con 2 hashtags del producto: todos sus videos se comparan
    # contra los mismos reels. Así el plan rinde (Luis: "que rinda hasta el final de enero").
    r = apify_hashtags(hashtags_producto(producto) if producto else list(hashtags or []), por_consulta)
    if r:
        ESTADO["nota"] = f"{len(r)} reels revisados dentro de Instagram (respaldo Apify: la cuenta de búsqueda está limitada)"
        return r
    ESTADO["nota"] = ESTADO["nota"] or "0 reels: Instagram le limitó la búsqueda a la cuenta de búsqueda y el respaldo no trajo nada"
    return out


APIFY_TOPE_MES = int(os.environ.get("APIFY_TOPE_MES", "1500"))  # resultados por mes (Starter cubre 8.200; Free ~1.900)
APIFY_DIAS = 7  # lo consultado de un producto sirve 7 días


def hashtags_producto(producto):
    """2 hashtags en español que usan las tiendas para este producto (ej. organizadordecocina). La IA barata los saca una
    sola vez (la respuesta queda guardada); si no responde, se arman con las palabras del nombre."""
    import re
    import unicodedata

    def limpio(t):
        t = "".join(ch for ch in unicodedata.normalize("NFD", str(t).lower()) if unicodedata.category(ch) != "Mn")
        return re.sub(r"[^a-z0-9]", "", t)
    out = []
    try:
        import ia
        t = ia._claude(ia.CLAUDE_BARATO[0], "Producto para el hogar que venden tiendas en Instagram (Colombia/México): "
                       f"{producto}. Dame los 2 hashtags en español MÁS usados para este producto exacto (sin #, sin "
                       'espacios, ej. organizadordecocina). JSON: {"hashtags": ["...", "..."]}', max_tokens=80, diario=False)
        out = [limpio(h) for h in (ia.limpiar_json(t) or {}).get("hashtags") or []] if t else []
    except Exception:
        out = []
    if not out:
        ps = [w for w in re.findall(r"[a-záéíóúñ]{4,}", str(producto).lower())][:3]
        out = [limpio("".join(ps[:2])), limpio(ps[0]) if ps else ""]
    return [h for h in dict.fromkeys(out) if 4 <= len(h) <= 40][:2]


def _uso_db():
    try:
        import sys as _s
        _s.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from trabajador import cola
        db = cola.conectar()
        db.execute("CREATE TABLE IF NOT EXISTS bm.apify_uso (fecha timestamptz DEFAULT now(), clave text, resultados int, "
                   "datos text)")
        return db
    except Exception:
        return None


def uso_mes():
    """Resultados de Apify usados este mes (None si no hay base)."""
    db = _uso_db()
    if db is None:
        return None
    with db:
        return int(db.execute("SELECT coalesce(sum(resultados), 0) FROM bm.apify_uso "
                              "WHERE fecha >= date_trunc('month', now()) AND clave NOT LIKE 'tiktok:%%'").fetchone()[0])


def apify_hashtags(hashtags, n=30):
    """Respaldo: scraper oficial de hashtags de Apify. 16-dic (ahorro): lo de un producto se guarda 7 días y lo usan todos
    sus videos; nunca se pasa del tope del mes (APIFY_TOPE_MES resultados).
    16-dic (arreglo): cada consulta a la base abre su propia conexión (antes se reusaba una ya cerrada, el resultado no se
    guardaba y CADA video volvía a pagar Apify)."""
    tok = os.environ.get("APIFY_TOKEN", "").strip()
    hs = [h.lstrip("#") for h in hashtags if h][:2]
    if not (tok and hs):
        return []
    clave = "|".join(sorted(hs))
    try:
        db = _uso_db()
        if db is not None:
            with db:
                r = db.execute("SELECT datos FROM bm.apify_uso WHERE clave=%s AND fecha > now() - make_interval(days => %s) "
                               "ORDER BY fecha DESC LIMIT 1", (clave, APIFY_DIAS)).fetchone()
            if r and r[0]:
                return json.loads(r[0])
    except Exception:
        pass
    try:
        usado = uso_mes()
    except Exception:
        usado = None
    if usado is not None and usado + n * len(hs) > APIFY_TOPE_MES:
        ESTADO["nota"] = f"tope de Apify del mes alcanzado ({usado} de {APIFY_TOPE_MES} resultados)"
        return []
    items = _apify_pedir(tok, hs, n)
    try:
        db = _uso_db()
        if db is not None:
            with db:
                db.execute("INSERT INTO bm.apify_uso (clave, resultados, datos) VALUES (%s,%s,%s)",
                           (clave, len(items), json.dumps(items, ensure_ascii=False)))
    except Exception as e:
        print("no pude guardar lo de Apify:", str(e)[:80], flush=True)
    return items


def _apify_pedir(tok, hs, n):
    import requests
    try:
        r = requests.post("https://api.apify.com/v2/acts/apify~instagram-hashtag-scraper/run-sync-get-dataset-items",
                          params={"timeout": 150}, headers={"Authorization": "Bearer " + tok},
                          json={"hashtags": hs, "resultsLimit": n}, timeout=180)
        items = r.json() if r.status_code in (200, 201) else []
    except Exception:
        return []
    return [{"link": x.get("url", ""), "thumbnailUrl": x.get("displayUrl", ""), "title": str(x.get("caption") or "")[:160]}
            for x in items if isinstance(x, dict) and x.get("url")]


def lens_exacto(url_imagen):
    """Google Lens 'coincidencias exactas' con varios proveedores, uno detrás del otro (si uno se cae o se
    queda sin búsquedas, sigue el siguiente): SerpApi (250 gratis/mes) → SearchApi (100 gratis/mes)."""
    for f in (serpapi_lens, searchapi_lens):
        r = f(url_imagen)
        if r:
            return r
    return []


def searchapi_lens(url_imagen):
    import requests
    llave = os.environ.get("SEARCHAPI_KEY", "").strip()
    if not (llave and url_imagen):
        return []
    try:
        r = requests.get("https://www.searchapi.io/api/v1/search", timeout=60,
                         params={"engine": "google_lens", "url": url_imagen, "api_key": llave})
        d = r.json() if r.status_code == 200 else {}
    except Exception:
        return []
    return [{"link": x.get("link", ""), "title": x.get("title", ""), "thumbnailUrl": x.get("thumbnail", "")}
            for x in (d.get("exact_matches") or []) + (d.get("visual_matches") or [])]


def serpapi_lens(url_imagen):
    """Google Lens 'coincidencias exactas' con SerpApi (plan gratis: 250 al mes). Formato de Serper."""
    import requests
    llave = os.environ.get("SERPAPI_KEY", "").strip()
    if not (llave and url_imagen):
        return []
    try:
        r = requests.get("https://serpapi.com/search.json", timeout=60,
                         params={"engine": "google_lens", "url": url_imagen, "type": "exact_matches", "api_key": llave})
        d = r.json() if r.status_code == 200 else {}
    except Exception:
        return []
    return [{"link": x.get("link", ""), "title": x.get("title", ""), "thumbnailUrl": x.get("thumbnail", "")}
            for x in (d.get("exact_matches") or d.get("visual_matches") or [])]
