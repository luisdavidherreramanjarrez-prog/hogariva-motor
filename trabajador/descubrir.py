"""Búsqueda nueva (9-dic): encontrar productos ANTES de que exploten, por VELOCIDAD y no por tamaño.

Por qué: el radar viejo empezaba por una lista fija del catálogo de CJ y buscaba videos que YA eran virales
(llegaba tarde y casi no encontraba nada). Este parte de la señal real de demanda (Blueprint 3.1, fase 1):
videos de TikTok en español de las últimas semanas que crecen rápido y que la gente comparte.

Cómo:
 1. Busca en TikTok (tikwm) frases de compra del hogar ("cosas para la casa", "me hizo comprarlo"...).
 2. Se queda con videos en español de 1 a 30 días, con al menos 20 mil vistas y gente que los comparte.
 3. Ordena por velocidad: vistas por día × frescura (llegar antes) × qué tanto lo comparten.
 4. Quita lo que ya se revisó antes.
 5. Los mejores pasan por la MISMA validación estricta de los links de Luis (gestor: Instagram, mismo
    producto con 2 IA, proveedor CJ, Colombia con AliExpress, precios) y aparecen en "Revisar".
"""
import json
import math
import os
import re
import sys
import time
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

CONSULTAS = [
    "cosas para la casa", "productos virales hogar", "tiktok me hizo comprarlo casa", "gadgets de cocina",
    "organizador de cocina", "organización del hogar", "limpieza del hogar trucos", "productos de limpieza virales",
    "cosas de amazon para la casa", "temu hogar", "lámpara recargable", "accesorios para el baño",
    "ideas para la cocina", "inventos para la casa", "mamá organizada", "hogar práctico",
]
MAX_DIAS, MIN_VISTAS, MIN_COMPARTE, CUANTOS = 30, 20000, 0.0015, 6
_ES = re.compile(r"\b(para|casa|cocina|que|con|los|las|una|esto|mira|compra|hogar|limpieza|mamá|necesitas|el|la)\b")
_EN = re.compile(r"\b(the|and|this|for|with|you|your|home|kitchen|must|have|my)\b")


def buscar(consulta, cuantos=30):
    """Videos de TikTok para una búsqueda (tikwm). [] si el servicio no responde."""
    for espera in (2, 5):
        try:
            r = requests.post("https://www.tikwm.com/api/feed/search",
                              data={"keywords": consulta, "count": cuantos, "cursor": 0, "HD": 1}, timeout=40)
            j = r.json() or {}
            vs = (j.get("data") or {}).get("videos") or []
            if vs:
                return vs
        except Exception:
            pass
        time.sleep(espera)
    return []


def en_espanol(v):
    t = " " + str(v.get("title") or "").lower() + " "
    es, en = len(_ES.findall(t)), len(_EN.findall(t))
    return es > en or (es == en and str(v.get("region") or "").upper() in {"MX", "CO", "AR", "CL", "PE", "EC", "VE", "ES", "US", "GT", "DO", "BO", "UY", "PY", "CR", "PA", "HN", "SV", "NI", "PR"})


def puntaje(v, ahora=None):
    """Velocidad: vistas por día × frescura × (1 + 40 × tasa de compartidos). None si no califica."""
    ahora = ahora or time.time()
    vistas, comp, t = int(v.get("play_count") or 0), int(v.get("share_count") or 0), int(v.get("create_time") or 0)
    if not t or vistas < MIN_VISTAS:
        return None
    dias = max(1.0, (ahora - t) / 86400)
    if dias > MAX_DIAS:
        return None
    tasa = comp / vistas if vistas else 0
    if tasa < MIN_COMPARTE:
        return None
    frescura = (MAX_DIAS - dias + 5) / MAX_DIAS  # llegar antes: lo de esta semana pesa más que lo de hace un mes
    return round(vistas / dias * frescura * (1 + 40 * tasa))


def url_de(v):
    autor = ((v.get("author") or {}).get("unique_id") or "").strip()
    vid = str(v.get("video_id") or v.get("id") or "")
    return f"https://www.tiktok.com/@{autor}/video/{vid}" if autor and vid else ""


def ya_vistos():
    """Videos que el sistema ya revisó o que Luis ya decidió (para no repetir)."""
    try:
        from trabajador import n8n_tablas
        with n8n_tablas.conectar() as db:
            fs = []
            for t in ("Candidatos supervisor", "Registro de videos", "Productos publicados"):
                fs += n8n_tablas.filas(db, t, limite=3000)
        return {m.group(1) for f in fs for m in [re.search(r"/video/(\d+)", str(f.get("video") or ""))] if m}
    except Exception as e:
        print("no pude leer lo ya revisado:", e)
        return set()


def elegir(videos, vistos, cuantos=CUANTOS, ahora=None):
    mejores, ids = [], set()
    for v in videos:
        vid = str(v.get("video_id") or v.get("id") or "")
        if not vid or vid in vistos or vid in ids or not en_espanol(v):
            continue
        p = puntaje(v, ahora)
        if p is None:
            continue
        ids.add(vid)
        mejores.append((p, v))
    mejores.sort(key=lambda x: -x[0])
    return mejores[:cuantos]


def main():
    """Motor v2: videos recientes → producto en tendencia (E1) → mejor video con predicción (E3) → validación estricta."""
    sys.path.insert(0, str(RAIZ / "motor"))
    import ia  # noqa: E402
    from trabajador import cola, tendencias
    datos = json.loads(os.environ.get("TAREA_DATOS") or "{}")
    hoy = int(time.time() // 86400)
    consultas = datos.get("consultas") or [CONSULTAS[(hoy * 5 + i * 3) % len(CONSULTAS)] for i in range(8)]
    todos, ids = [], set()
    for q in consultas:
        vs = buscar(q)
        print(f"· {q}: {len(vs)} videos", flush=True)
        for v in vs:
            vid = str(v.get("video_id") or v.get("id") or "")
            if vid and vid not in ids and en_espanol(v):
                ids.add(vid)
                todos.append({**v, "video_id": vid})
        time.sleep(1.2)
    if not todos:
        json.dump({"nota": "TikTok no respondió"}, open("resultado.json", "w"))
        sys.exit(1)
    nombres = tendencias.nombrar_productos(todos, ia)
    elegidos, descartes = tendencias.elegir(todos, nombres, ya_vistos())
    for x in elegidos:
        print(f"  ✓ {x['producto']}: E1 {x['e1']} · E3 {x['e3']} · {x['detalle']} · {url_de(x['video'])}")
    with cola.conectar() as db:
        tendencias.guardar_fotos(db, elegidos, url_de)
    links = [url_de(x["video"]) for x in elegidos if url_de(x["video"])]
    r = {"nota": f"{len(todos)} videos en español · {len(set(nombres.values()) - {''})} productos · "
                 f"{len(elegidos)} en tendencia con video nuevo → validación",
         "elegidos": [{"producto": x["producto"], "e1": x["e1"], "e3": x["e3"], "url": url_de(x["video"]), **x["detalle"]} for x in elegidos],
         "descartes": descartes[:30], "parametros": tendencias.P}
    if links:
        r["siguientes"] = [{"tipo": "validar_links", "clave": f"descubrir:{hoy}:{','.join(sorted(l[-6:] for l in links))}",
                            "datos": {"links": " ".join(links), "publicar": "no", "origen": "descubrir"}}]
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
