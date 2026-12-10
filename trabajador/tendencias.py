"""Motor de búsqueda v2 · E1 (producto en tendencia) + E3 (video reciente con predicción de viralidad).

E1: agrupa los videos recientes POR PRODUCTO (la IA dice qué producto muestra cada video) y califica la tendencia:
    creadores distintos, velocidad, compartidos y que no esté saturado.
E3: para cada producto en tendencia elige su video más prometedor y PREDICE su viralidad.
Aprendizaje: cada video elegido se vuelve a medir cada 24 h por 3 días (medir_videos) para saber si la predicción
acertó; aprender.py usa eso para calibrar. Nunca se inventan datos: si una medida no existe, queda vacía.
"""
import json
import re
import statistics
import time

# Parámetros iniciales (se calibran con resultados reales)
P = {
    "e1_min_creadores": 3,        # creadores distintos mostrando el producto en 14 días
    "e1_min_vel_mediana": 5000,   # vistas por día (mediana de sus videos)
    "e1_max_saturacion": 0.40,    # máximo % de videos con +1 millón (más = ya quemado)
    "e3_max_dias": 21,            # video reciente
    "e3_viejo_dias": 60,          # o viejo con muy poca circulación…
    "e3_viejo_max_vistas": 30000,
    "e1_dias": 14,                # ventana de la tendencia
    "e3_min_comentarios": 50,     # un video ganador tiene conversación (el de 5 comentarios no pasa)
    "e3_viejo_min_comentarios": 15,
}

SQL = """
CREATE TABLE IF NOT EXISTS bm.video_fotos (
  video_id   text NOT NULL,
  tomada     timestamptz NOT NULL DEFAULT now(),
  url        text, autor text, titulo text, producto text,
  creado     timestamptz,
  vistas     bigint, compartidos bigint, comentarios bigint, likes bigint, guardados bigint,
  prediccion numeric, e1 numeric,
  PRIMARY KEY (video_id, tomada)
);
"""


def horas(v, ahora):
    return max(1.0, (ahora - int(v.get("create_time") or ahora)) / 3600)


def prediccion(v, ahora=None):
    """0-100. Señales tempranas de que un video va a crecer: vistas por hora, compartidos, guardados y comentarios por vista."""
    ahora = ahora or time.time()
    vistas = int(v.get("play_count") or 0)
    if vistas <= 0:
        return 0
    h = horas(v, ahora)
    vph = vistas / h
    comp = int(v.get("share_count") or 0) / vistas
    guard = int(v.get("collect_count") or 0) / vistas
    coment = int(v.get("comment_count") or 0) / vistas
    s = (min(40, 40 * vph / 3000)            # 40 pts = 3.000 vistas por hora
         + min(25, 25 * comp / 0.01)         # 25 pts = 1% lo comparte
         + min(20, 20 * guard / 0.01)        # 20 pts = 1% lo guarda (quiere volver a verlo / comprar)
         + min(15, 15 * coment / 0.005))     # 15 pts = 0,5% comenta
    return round(s, 1)


def es_candidato_e3(v, ahora=None):
    ahora = ahora or time.time()
    dias = horas(v, ahora) / 24
    vistas = int(v.get("play_count") or 0)
    coment = int(v.get("comment_count") or 0)
    if dias <= P["e3_max_dias"]:
        return coment >= P["e3_min_comentarios"]
    return dias >= P["e3_viejo_dias"] and vistas <= P["e3_viejo_max_vistas"] and coment >= P["e3_viejo_min_comentarios"]  # viejo casi sin distribución: nadie lo resubió


def nombrar_productos(videos, ia):
    """La IA (modelo rápido) dice qué producto del hogar muestra cada video por su texto. Agrupa sin inventar."""
    out = {}
    for i in range(0, len(videos), 40):
        lote = videos[i:i + 40]
        lista = "\n".join(f'{v["video_id"]}: {str(v.get("title") or "")[:160]}' for v in lote)
        o = ia.texto("Cada línea es un video de TikTok (id: texto). Di qué PRODUCTO físico para el hogar se vende en cada uno, "
                     "con un nombre corto y genérico en español (máx 5 palabras, sin marcas, el mismo nombre para el mismo producto). "
                     'Si no se vende un producto del hogar, usa "". Responde SOLO JSON {"id":"producto"}.\n' + lista)
        if isinstance(o, dict):
            out.update({str(k): str(val or "").strip().lower() for k, val in o.items()})
    return out


def agrupar(videos, nombres, ahora=None):
    ahora = ahora or time.time()
    grupos = {}
    for v in videos:
        prod = nombres.get(str(v["video_id"]), "")
        if not prod or horas(v, ahora) / 24 > 14:
            continue
        grupos.setdefault(prod, []).append(v)
    return grupos


def calificar_e1(vs, ahora=None):
    """(puntaje 0-100, detalle) o (None, motivo) si no pasa los parámetros."""
    ahora = ahora or time.time()
    todos = vs
    vs = [v for v in todos if horas(v, ahora) <= P["e1_dias"] * 24]  # la tendencia se mide en los últimos 14 días
    if not vs:
        return None, "sin videos de los últimos 14 días", {"videos": len(todos)}
    creadores = {((v.get("author") or {}).get("unique_id") or "") for v in vs} - {""}
    vel = [int(v.get("play_count") or 0) / max(1.0, horas(v, ahora) / 24) for v in vs]
    med = statistics.median(vel) if vel else 0
    sat = sum(1 for v in todos if int(v.get("play_count") or 0) >= 1_000_000) / len(todos)  # quemado = también lo viejo
    comp = statistics.median([int(v.get("share_count") or 0) / max(1, int(v.get("play_count") or 0)) for v in vs])
    det = {"creadores": len(creadores), "videos": len(vs), "videos_total": len(todos), "vel_mediana": round(med), "saturacion": round(sat, 2), "comparte": round(comp, 4)}
    if len(creadores) < P["e1_min_creadores"]:
        return None, f"pocos creadores ({len(creadores)})", det
    if med < P["e1_min_vel_mediana"]:
        return None, f"crece lento ({round(med)} vistas/día)", det
    if sat > P["e1_max_saturacion"]:
        return None, f"ya saturado ({sat:.0%} de videos con +1 millón)", det
    s = (min(40, 40 * len(creadores) / 8) + min(30, 30 * med / 50000) + min(20, 20 * comp / 0.01)
         + 10 * (1 - sat))
    return round(s, 1), "en tendencia", det


def elegir(videos, nombres, vistos, cuantos=6, ahora=None):
    """Productos en tendencia (E1) con su mejor video reciente (E3), ordenados por E1 + E3."""
    ahora = ahora or time.time()
    res, descartes = [], []
    for prod, vs in agrupar(videos, nombres, ahora).items():
        e1, motivo, det = calificar_e1(vs, ahora)
        if e1 is None:
            descartes.append({"producto": prod, "motivo": motivo, **det})
            continue
        cand = [v for v in vs if str(v["video_id"]) not in vistos and es_candidato_e3(v, ahora)]
        if not cand:
            descartes.append({"producto": prod, "motivo": "sin video nuevo que no se haya revisado", **det})
            continue
        mejor = max(cand, key=lambda v: prediccion(v, ahora))
        res.append({"producto": prod, "e1": e1, "e3": prediccion(mejor, ahora), "video": mejor, "detalle": det})
    res.sort(key=lambda x: -(x["e1"] + x["e3"]))
    return res[:cuantos], descartes


def guardar_fotos(db, elegidos, url_de):
    db.execute(SQL)
    for x in elegidos:
        v = x["video"]
        db.execute("INSERT INTO bm.video_fotos (video_id, url, autor, titulo, producto, creado, vistas, compartidos, comentarios, likes, "
                   "guardados, prediccion, e1) VALUES (%s,%s,%s,%s,%s,to_timestamp(%s),%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                   (str(v["video_id"]), url_de(v), (v.get("author") or {}).get("unique_id"), str(v.get("title") or "")[:200],
                    x["producto"], int(v.get("create_time") or 0), v.get("play_count"), v.get("share_count"),
                    v.get("comment_count"), v.get("digg_count"), v.get("collect_count"), x["e3"], x["e1"]))


def para_medir(db):
    """Videos elegidos en los últimos 4 días a los que les toca otra foto (una cada ~24 h)."""
    db.execute(SQL)
    return db.execute("""
      SELECT p.video_id, p.url FROM bm.video_fotos p
      WHERE p.prediccion IS NOT NULL AND p.tomada > now() - interval '4 days'
        AND (SELECT max(f.tomada) FROM bm.video_fotos f WHERE f.video_id = p.video_id) < now() - interval '22 hours'""").fetchall()


def guardar_medida(db, video_id, url, d):
    db.execute("INSERT INTO bm.video_fotos (video_id, url, vistas, compartidos, comentarios, likes, guardados) "
               "VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
               (video_id, url, d.get("play_count"), d.get("share_count"), d.get("comment_count"), d.get("digg_count"), d.get("collect_count")))


def acierto(db):
    """¿La predicción acertó? Correlación entre lo predicho y lo que de verdad creció en ~72 h (solo con 5+ videos)."""
    db.execute(SQL)
    filas = db.execute("""
      SELECT f.video_id, max(f.prediccion) AS pred,
             (max(f.vistas) FILTER (WHERE f.tomada > p.t0 + interval '60 hours') - p.v0)::float
               / GREATEST(p.v0, 1) AS crecio
      FROM bm.video_fotos f
      JOIN (SELECT video_id, min(tomada) t0, min(vistas) v0 FROM bm.video_fotos GROUP BY video_id) p USING (video_id)
      GROUP BY f.video_id, p.v0, p.t0""").fetchall()
    pares = [(float(p), float(c)) for _, p, c in filas if p is not None and c is not None]
    if len(pares) < 5:
        return {"videos_medidos": len(pares), "nota": "todavía pocos videos medidos (mínimo 5)"}
    try:
        r = statistics.correlation([a for a, _ in pares], [b for _, b in pares])
    except statistics.StatisticsError:
        r = None
    return {"videos_medidos": len(pares), "correlacion": None if r is None else round(r, 2),
            "nota": "la predicción ayuda" if r and r >= 0.3 else "la predicción todavía no acierta: hay que ajustar los pesos"}
