"""16-dic (Luis): REPUESTO AUTOMÁTICO de ScrapeCreators para TikTok. "Que tenga un repuesto bueno automático, no solo
que avise, para que la cola siga su flujo natural."

Si ScrapeCreators no responde (caído, sin créditos o llave vencida) después de sus reintentos, la búsqueda sigue por
Apify (el plan Starter que ya está pagado):
  - videos por palabra clave: clockworks/tiktok-scraper (desde $1,70 / 1.000 resultados)
  - comentarios de un video: clockworks/tiktok-comments-scraper (desde $0,50 / 1.000 comentarios)
Lo mismo no se paga dos veces (se guarda 3 días en bm.apify_uso) y tiene su PROPIO tope del mes (APIFY_TOPE_TIKTOK),
separado del de Instagram, para que un día de repuesto no deje sin revisión de Instagram al resto del mes."""
import json
import os
import time

import requests

TOPE_MES = int(os.environ.get("APIFY_TOPE_TIKTOK", "2000"))
ACTOR_VIDEOS = os.environ.get("APIFY_TIKTOK_ACTOR", "clockworks~tiktok-scraper")
ACTOR_COMENTARIOS = os.environ.get("APIFY_COMENTARIOS_ACTOR", "clockworks~tiktok-comments-scraper")
DIAS_GUARDADO = 3
ESTADO = {"usos": 0, "nota": ""}


def _db():
    import ig_busqueda
    return ig_busqueda._uso_db()


def uso_mes():
    db = _db()
    if db is None:
        return None
    with db:
        return int(db.execute("SELECT coalesce(sum(resultados), 0) FROM bm.apify_uso WHERE clave LIKE 'tiktok:%%' "
                              "AND fecha >= date_trunc('month', now())").fetchone()[0])


def _guardado(clave):
    try:
        db = _db()
        if db is None:
            return None
        with db:
            r = db.execute("SELECT datos FROM bm.apify_uso WHERE clave=%s AND fecha > now() - make_interval(days => %s) "
                           "ORDER BY fecha DESC LIMIT 1", (clave, DIAS_GUARDADO)).fetchone()
        return json.loads(r[0]) if r and r[0] else None
    except Exception:
        return None


def _guardar(clave, n, datos):
    try:
        db = _db()
        if db is not None:
            with db:
                db.execute("INSERT INTO bm.apify_uso (clave, resultados, datos) VALUES (%s,%s,%s)",
                           (clave, n, json.dumps(datos, ensure_ascii=False)))
    except Exception as e:
        print("   (no pude guardar el uso de Apify:", str(e)[:80], ")", flush=True)


def _correr(actor, entrada, previstos):
    """Corre un actor de Apify y devuelve sus filas (None si no se pudo). Nunca se pasa del tope del mes."""
    tok = os.environ.get("APIFY_TOKEN", "").strip()
    if not tok:
        ESTADO["nota"] = "sin APIFY_TOKEN"
        return None
    try:
        usado = uso_mes()
    except Exception:
        usado = None
    if usado is not None and usado + previstos > TOPE_MES:
        ESTADO["nota"] = f"tope de TikTok por Apify del mes alcanzado ({usado} de {TOPE_MES})"
        return None
    for intento in range(2):
        try:
            r = requests.post(f"https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items",
                              params={"timeout": 160}, headers={"Authorization": "Bearer " + tok},
                              json=entrada, timeout=190)
            if r.status_code in (200, 201):
                items = r.json()
                ESTADO["usos"] += 1
                return [x for x in items if isinstance(x, dict)] if isinstance(items, list) else []
            ESTADO["nota"] = f"Apify respondió {r.status_code}"
            if r.status_code in (401, 402, 403):
                return None
        except Exception as e:
            ESTADO["nota"] = f"Apify no respondió: {str(e)[:60]}"
        time.sleep(10)
    return None


def video(x, ahora=None):
    """Una fila de clockworks/tiktok-scraper → el formato interno del sistema (el mismo de descubrir._aweme)."""
    vid = str(x.get("id") or "")
    au = x.get("authorMeta") or {}
    usuario = str(au.get("name") or au.get("uniqueId") or "")
    if not vid or not usuario:
        return None
    creado = int(float(x.get("createTime") or 0))
    return {"id": vid, "video_id": vid, "title": str(x.get("text") or ""), "create_time": creado,
            "play_count": int(float(x.get("playCount") or 0)), "share_count": int(float(x.get("shareCount") or 0)),
            "digg_count": int(float(x.get("diggCount") or 0)), "comment_count": int(float(x.get("commentCount") or 0)),
            "cover": str((x.get("videoMeta") or {}).get("coverUrl") or ""), "region": "",
            "url": str(x.get("webVideoUrl") or f"https://www.tiktok.com/@{usuario}/video/{vid}"),
            "author": {"unique_id": usuario, "nickname": str(au.get("nickName") or "")}, "fuente": "apify"}


def buscar(q, n=30, dias=180):
    """Videos de TikTok por palabra clave (como /v1/tiktok/search/keyword de ScrapeCreators): los de los últimos `dias`,
    los más vistos primero."""
    clave = f"tiktok:buscar:{q.strip().lower()}"
    items = _guardado(clave)
    if items is None:
        items = _correr(ACTOR_VIDEOS, {"searchQueries": [q], "resultsPerPage": n, "searchSection": "/video",
                                       "shouldDownloadVideos": False, "shouldDownloadCovers": False}, n)
        if items is None:
            return []
        _guardar(clave, len(items), items)
    limite = time.time() - dias * 86400
    out = [v for v in (video(x) for x in items) if v and (not v["create_time"] or v["create_time"] >= limite)]
    return sorted(out, key=lambda v: -v["play_count"])


def comentarios(url, n=25):
    """Textos de los comentarios de un video (como /v1/tiktok/video/comments de ScrapeCreators)."""
    clave = f"tiktok:comentarios:{url}"
    items = _guardado(clave)
    if items is None:
        items = _correr(ACTOR_COMENTARIOS, {"postURLs": [url], "commentsPerPost": n, "maxRepliesPerComment": 0}, n)
        if items is None:
            return []
        items = [{"text": str(x.get("text") or "")} for x in items]
        _guardar(clave, len(items), items)
    return [str(x.get("text") or "") for x in items if x.get("text")]
