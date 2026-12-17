"""Sistema nuevo (Luis, 15-dic): 2 PRODUCTOS GANADORES POR SEMANA, 6 videos de TikTok por producto, 2 reels al día.

"Primero debe ser un producto validado: con varios videos ganadores, mucha intención de compra y dentro del nicho.
Son 6 videos por producto que salen de TikTok, 2 productos por semana, 2 publicaciones al día; el domingo no se publica.
Todo automatizado: yo solo superviso, apruebo y veo mejoras."

Tres pasos (MODO):

16-dic (Luis): SIN FECHA FIJA. "El sistema de búsqueda debe ser inteligente y adaptarse a la cola": cada 6 horas
VIGILAR cuenta los videos certificados que faltan por publicar; si quedan menos de 12 (una semana de reels) prueba que
todo funcione (CHEQUEO) y busca solo. Cada búsqueda es una TANDA propia (L202612161530…): elegir sus productos nunca
toca los de antes y sus videos van al final de la cola (el tiempo es ilimitado).

PROPONER (cuando la cola baja de 12 videos, o cuando Luis lo pida):
  1. Busca en TikTok (ScrapeCreators, región México, español) videos de hogar con 1 M de vistas o más: las "anclas".
  2. La IA mira cada ancla y dice qué producto es, si es del nicho y lo califica (problema, novedad, valor percibido,
     tamaño del ICP, qué tan fácil se ve el resultado).
  3. Por producto busca más videos del MISMO modelo (portada comparada 1 a 1 con la del ancla) de 100 mil vistas o más.
  4. Lee los comentarios de los mejores: % que piden comprarlo, compradores y quejas.
  5. Pasa si: 1 video de 1 M+, 6 videos de 100 mil+, 5 %+ de intención y menos de 5 % de quejas.
  6. Manda a Telegram los 5 mejores. Luis responde a Hermes "elegir 1 y 3".
ELEGIR (Hermes, con los números que dice Luis): guarda los 2 productos con sus videos ordenados por intención.
PREPARAR (cada 30 min, no gasta nada si no hay qué hacer):
  - Revisa que cada video NO esté en Instagram (la misma revisión de la validación) y deja los 6 mejores.
  - Valida el producto (proveedor AliExpress, envío a Colombia, precio) con su mejor video y, como Luis ya lo eligió,
    sale publicado en la tienda solo. Si el proveedor queda "por confirmar", llega la tarjeta a Luis para que decida.
  - Cuando está en la tienda guarda su link.
PUBLICAR (lunes a sábado, 11:30 a. m. y 5:30 p. m. Colombia; el domingo no):
  - Cola continua: primero las tandas más viejas, alternando productos. Se edita (2 CTA) y se publica de una.
"""
import datetime as dt
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

MIN_ANCLA = 1_000_000       # el producto tiene al menos 1 video de 1 M de vistas
MIN_VIDEO = 100_000         # los otros videos: 100 mil vistas o más
VIDEOS_PRODUCTO = 6         # videos de TikTok por producto en la semana
MIN_INTENCION = 5           # % de comentarios que piden el producto (promedio de los medidos)
MAX_QUEJAS = 5              # % de comentarios de compradores que se quejan
PROPONER = 5                # productos que se le proponen a Luis
PRODUCTOS_SEMANA = 2
MAX_ANCLAS = 24             # anclas que la IA identifica por vuelta
MAX_PRODUCTOS = 8           # productos a los que se les buscan videos (los mejor calificados)
COMENTARIOS_POR_PRODUCTO = 6
HORAS_PUBLICAR = (11, 17)   # hora Colombia de cada franja: producto 1 y producto 2 (los reels salen ~30 min después)

CONSULTAS = [
    "no sabía que necesitaba esto cocina", "no sabía que existía esto para la casa", "el que inventó esto se merece un aumento",
    "invento para la casa", "lo mejor que compré para mi casa", "carrito naranja cocina", "carrito naranja limpieza",
    "carrito naranja hogar", "cosas útiles para el hogar tiktok shop", "producto viral para la cocina",
    "esto me cambió la vida limpieza", "organizador que me cambió la vida",
    # 15-dic (Luis): productos tendencia 2026
    "productos tendencia 2026 hogar", "productos virales 2026 cocina", "tiktok me hizo comprarlo hogar",
    "lo más vendido en tiktok shop hogar",
]
PIDE = re.compile(r"(d[oó]nde|link|enlace|precio|cu[aá]nto|lo quiero|la quiero|quiero uno|quiero una|lo necesito|"
                  r"necesito uno|necesito una|me lo compro|lo voy a (comprar|pedir)|venden|env[ií]an|"
                  r"c[oó]mo (lo )?(compro|pido|consigo)|el dato)", re.I)
COMPRO = re.compile(r"(lo compr[eé]|la compr[eé]|ya lo (ped|compr|tengo)|yo lo tengo|lo tengo y|me lleg[oó])", re.I)
QUEJA = re.compile(r"(no sirve|no funciona|no hace nada|mentira|estafa|se rompi|se rompe|dif[ií]cil de lavar|"
                   r"complicado (de )?lavar|no vale la pena|perd[ií] (mi|el) dinero|p[eé]sim|devolv)", re.I)

SQL = """
CREATE TABLE IF NOT EXISTS bm.semana_candidatos (
  semana text NOT NULL, numero int NOT NULL, producto text, datos jsonb, creado timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (semana, numero));
CREATE TABLE IF NOT EXISTS bm.semana_productos (
  semana text NOT NULL, orden int NOT NULL, producto text, datos jsonb, link text, candidato_id bigint,
  estado text NOT NULL DEFAULT 'preparando', nota text, creado timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (semana, orden));
CREATE TABLE IF NOT EXISTS bm.semana_videos (
  semana text NOT NULL, orden int NOT NULL, video_id text NOT NULL, url text, vistas bigint, intencion int,
  instagram text, estado text NOT NULL DEFAULT 'pendiente', publicado timestamptz, franja text,
  PRIMARY KEY (semana, video_id));
ALTER TABLE bm.semana_videos ADD COLUMN IF NOT EXISTS franja text;
ALTER TABLE bm.semana_videos ADD COLUMN IF NOT EXISTS certificado jsonb;
CREATE TABLE IF NOT EXISTS bm.semana_marcas (clave text PRIMARY KEY, creada timestamptz NOT NULL DEFAULT now());
-- 16-dic: productos de TikTok Shop ya contados, para no gastar créditos contando los mismos en cada búsqueda
CREATE TABLE IF NOT EXISTS bm.semana_contados (id text PRIMARY KEY, titulo text, ganadores int, contado timestamptz DEFAULT now());
-- 16-dic (Luis): ScrapeCreators sin créditos → la búsqueda automática arranca PAUSADA (una sola vez); Luis la activa por Hermes
INSERT INTO bm.semana_marcas (clave) SELECT 'pausa_busqueda'
  WHERE NOT EXISTS (SELECT 1 FROM bm.semana_marcas WHERE clave = 'pausa_inicial_hecha') ON CONFLICT DO NOTHING;
INSERT INTO bm.semana_marcas (clave) VALUES ('pausa_inicial_hecha') ON CONFLICT DO NOTHING;
"""
UMBRAL_COLA = int(os.environ.get("SEMANA_UMBRAL_COLA", "12"))  # 16-dic (Luis): una semana de reels (2 al día, lun-sáb)


# ---------- utilidades ----------
def ahora_co():
    return dt.datetime.utcnow() - dt.timedelta(hours=5)


def semana_de(d=None):
    """Semana de lunes a domingo (hora Colombia), por ejemplo 2026-W51."""
    d = d or ahora_co()
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def semana_objetivo(d=None):
    """La semana para la que se preparan los productos: el domingo ya se trabaja para la semana que empieza mañana."""
    d = d or ahora_co()
    return semana_de(d + dt.timedelta(days=1)) if d.weekday() == 6 else semana_de(d)


def nuevo_lote(d=None):
    """16-dic: cada búsqueda es su propia tanda. Ordena después de las semanas viejas (2026-W51 < L…) y por fecha."""
    return "L" + (d or ahora_co()).strftime("%Y%m%d%H%M")


def lote_pendiente(db):
    """La tanda propuesta más reciente que Luis todavía no ha elegido (o None)."""
    r = db.execute("SELECT c.semana FROM bm.semana_candidatos c WHERE NOT EXISTS (SELECT 1 FROM bm.semana_productos p "
                   "WHERE p.semana = c.semana) AND c.creado > now() - interval '14 days' GROUP BY c.semana "
                   "ORDER BY max(c.creado) DESC LIMIT 1").fetchone()
    return r[0] if r else None


def lotes_activos(db):
    """Tandas con productos que todavía se preparan, videos por publicar o reels de los últimos 7 días."""
    return [r[0] for r in db.execute(
        "SELECT p.semana FROM bm.semana_productos p WHERE p.estado <> 'listo' OR EXISTS (SELECT 1 FROM bm.semana_videos v "
        "WHERE v.semana = p.semana AND (v.estado IN ('pendiente', 'en_cola') OR v.publicado > now() - interval '7 days')) "
        "GROUP BY p.semana ORDER BY p.semana").fetchall()]


def pausada(db):
    """16-dic (Luis): la búsqueda automática se puede pausar (por ejemplo sin créditos de ScrapeCreators) y Luis la
    vuelve a activar por Hermes. Pausada, la cola se sigue publicando; solo no se busca sola."""
    return bool(db.execute("SELECT 1 FROM bm.semana_marcas WHERE clave='pausa_busqueda'").fetchone())


def pausar_busqueda(pausar=True):
    db = conectar()
    if pausar:
        marcar(db, "pausa_busqueda")
        return {"nota": "Búsqueda automática PAUSADA. Los reels de la cola siguen saliendo. Para buscar: 'activa la búsqueda "
                        "automática' o 'propón los productos ahora'."}
    db.execute("DELETE FROM bm.semana_marcas WHERE clave='pausa_busqueda'")
    return {"nota": "Búsqueda automática ACTIVADA: cuando la cola baje de "
                    f"{UMBRAL_COLA} videos, busca sola (máximo 1 vez al día, de 6 a. m. a 6 p. m.)."}


def marcar(db, clave):
    """True la primera vez que se marca esa clave (para no repetir búsquedas ni recordatorios)."""
    return bool(db.execute("INSERT INTO bm.semana_marcas (clave) VALUES (%s) ON CONFLICT DO NOTHING RETURNING clave",
                           (clave,)).fetchone())


def sin_tildes(t):
    return "".join(c for c in unicodedata.normalize("NFD", str(t or "").lower()) if unicodedata.category(c) != "Mn")


VACIAS = {"de", "para", "la", "el", "con", "y", "en", "del", "los", "las", "un", "una", "tu", "su", "por", "sin", "al"}


def clave_producto(t):
    pal = [w.rstrip("s") for w in re.findall(r"[a-z0-9]+", sin_tildes(t)) if w not in VACIAS and len(w) > 2]
    return " ".join(sorted(set(pal))[:6])


def parecido(a, b):
    """Mismo producto por nombre: comparten la mayoría de las palabras (de la más corta)."""
    x, y = set(str(a).split()), set(str(b).split())
    return bool(x and y) and len(x & y) >= max(1, round(0.6 * min(len(x), len(y))))


def url_de(v):
    return v.get("url") or f"https://www.tiktok.com/@{(v.get('author') or {}).get('unique_id')}/video/{v.get('video_id')}"


def avisar(msg):
    try:
        from trabajador import avisar as a
        return a.enviar(msg)
    except Exception:
        return False


def conectar():
    from trabajador import cola
    db = cola.conectar()
    db.execute(SQL)
    return db


# ---------- TikTok (ScrapeCreators, con repuesto automático por Apify) ----------
REPUESTO = {"usado": 0, "motivo": ""}
RESUMEN = []  # 16-dic: qué pasó en cada paso de la búsqueda, para decirle a Luis la causa REAL si no sale nada


def _repuesto(motivo):
    REPUESTO["usado"] += 1
    if not REPUESTO["motivo"]:
        REPUESTO["motivo"] = motivo
        print(f"⚠️ {motivo}: sigo con el repuesto de Apify", flush=True)


def buscar(q, orden="most-liked", fecha="last-6-months"):
    from trabajador import descubrir, video_del_producto as vdp
    d = vdp._pedir("/v1/tiktok/search/keyword", query=q, region="MX", sort_by=orden, date_posted=fecha, trim="true")
    if not d:  # 16-dic: ScrapeCreators no respondió tras sus reintentos → Apify, sin parar la búsqueda
        _repuesto(vdp.FALLA.get("ultima") or "ScrapeCreators no respondió")
        import apify_tiktok
        return apify_tiktok.buscar(q)
    lista = d.get("search_item_list") or d.get("aweme_list") or d.get("items") or []
    out = []
    for x in lista if isinstance(lista, list) else []:
        v = descubrir._aweme(x) if isinstance(x, dict) else None
        if v:
            out.append(v)
    return out


def comentarios(v):
    from trabajador import video_del_producto as vdp
    d = vdp._pedir("/v1/tiktok/video/comments", url=url_de(v), trim="true")
    if not d:
        _repuesto(vdp.FALLA.get("ultima") or "ScrapeCreators no respondió")
        import apify_tiktok
        return apify_tiktok.comentarios(url_de(v))
    return [str(c.get("text") or "") for c in d.get("comments") or [] if isinstance(c, dict)]


def intencion(textos):
    n = max(1, len(textos))
    compradores = [t for t in textos if COMPRO.search(t)]
    quejas = [t for t in textos if QUEJA.search(t)]
    return {"leidos": len(textos), "pide": round(100 * sum(1 for t in textos if PIDE.search(t)) / n),
            "compradores": len(compradores), "quejas": round(100 * len(quejas) / n)}


def es_valido(v, minimo):
    from trabajador import descubrir, producto_primero as pp
    return int(v.get("play_count") or 0) >= minimo and descubrir.en_espanol(v) and not pp.es_negocio(v)


# ---------- IA: qué producto es y cómo califica ----------
PROMPT_ANCLA = """Esta es la portada de un video de TikTok con este texto: "{texto}".
Vendemos en Colombia productos para el HOGAR a señoras de más de 30 (cocina, limpieza, organización, baño, lavandería,
dormitorio, decoración, mascotas). Responde SOLO JSON:
{{"producto": "nombre común en español, 2 a 5 palabras (ej. desmenuzador de pollo)",
  "busqueda": "cómo lo buscaría una señora en TikTok, 2 a 5 palabras",
  "es_producto": true si el video muestra UN producto físico que se puede comprar,
  "hogar": true si es del nicho hogar o muy cerca,
  "marca": true si es un producto de marca conocida (no genérico de fábrica),
  "problema": 1-10 qué tan grande es el problema que resuelve,
  "novedad": 1-10 qué tan nuevo es (10 = nadie lo ha visto),
  "valor": 1-10 valor percibido frente a su precio,
  "icp": 1-10 qué tantas señoras lo necesitan,
  "facil": 1-10 qué tan fácil se ve el resultado en video}}"""


def identificar(v):
    """La IA mira la portada y el texto del video ancla y dice qué producto es (Claude primero, Gemini de respaldo)."""
    import ia
    import ojos
    img = ia.bajar_imagen(v.get("cover")) if v.get("cover") else None
    # 15-dic: decir "qué producto es" mirando la portada es fácil: Haiku (20 veces más barato que Sonnet)
    o = ojos.ver(PROMPT_ANCLA.format(texto=str(v.get("title") or "")[:200]), [img] if img else [], max_tokens=600,
                 modelo=ia.CLAUDE_BARATO[0])
    if isinstance(o, list) and o and isinstance(o[0], dict):
        o = o[0]
    return o if isinstance(o, dict) and o.get("producto") else None


def _portada_o_frames(v):
    """La portada; si no deja ver el producto, 4 frames del video en una cuadrícula."""
    import ia
    return ia.bajar_imagen(v.get("cover")) if v.get("cover") else None


def _frames_video(v):
    try:
        import ojos
        import tiktok
        fs = tiktok.fotogramas(tiktok.bajar_mp4(url_de(v)), 4)
        return ojos.cuadricula(fs, cols=2, lado=320) if fs else None
    except Exception:
        return None


def confirmar_videos(p, ref, videos):
    """15-dic (Luis): Claude compara el producto del video ancla (recorte del mejor frame) con los videos candidatos,
    de a 10 por pregunta. Si la portada no deja ver el producto, mira 4 frames del video. Devuelve los que son el MISMO."""
    import ojos
    if not ref or not videos:
        return []
    ves = ojos.mismos_videos(ref, p.get("producto"), p.get("rasgos"), [_portada_o_frames(v) for v in videos])
    dudosos = [i for i, e in enumerate(ves) if e == "no_se_ve"]
    if dudosos:
        ves2 = ojos.mismos_videos(ref, p.get("producto"), p.get("rasgos"), [_frames_video(videos[i]) for i in dudosos])
        for i, e in zip(dudosos, ves2):
            ves[i] = e
    return [v for v, e in zip(videos, ves) if e == "mismo"]


def mas_videos(p, ref, vistos, faltan=8):
    """15-dic: más videos del MISMO modelo con varias frases (nombre, búsqueda de la señora, "+ tiktok shop",
    "+ reseña") y en dos órdenes. Se juntan candidatos y Claude los confirma en grupo contra el recorte del producto."""
    out = []
    frases = list(dict.fromkeys(x for x in (p.get("busqueda"), p.get("producto"),
                                            f"{p.get('producto')} tiktok shop", f"{p.get('busqueda') or p.get('producto')} reseña") if x))
    for q in frases:
        for orden in ("most-liked", "relevance"):
            if len(out) >= faltan or not queda_tiempo():
                return out
            cands = []
            for v in buscar(q, orden=orden, fecha="all-time"):
                if v["video_id"] in vistos or not es_valido(v, MIN_VIDEO):
                    continue
                vistos.add(v["video_id"])
                cands.append(v)
            out += confirmar_videos(p, ref, cands[:10])
    return out[:max(faltan, 0) or None] if faltan > 0 else out


def proveedor(c, ancla, fx):
    """15-dic (Luis): el proveedor se busca como él lo hace a mano: mirar el video, el mejor frame del producto,
    buscarlo por imagen y por palabras en AliExpress, y aceptar el MISMO modelo aunque sea de otro color (ojos.py).
    Devuelve el proveedor cotizado para Colombia y deja en c la referencia (recorte) para confirmar los videos."""
    try:
        import ojos
        import tiktok
    except Exception as e:
        return {"encontrado": False, "motivo": f"no pude abrir los ojos: {str(e)[:60]}"}
    mp4 = tiktok.bajar_mp4(url_de(ancla)) if ancla else None
    if not mp4:
        return {"encontrado": False, "motivo": "no pude bajar el video para mirarlo"}
    r = ojos.encontrar(mp4, str(ancla.get("title") or ""), fx)
    c["_ref"] = r.pop("recorte", None)
    if r.get("rasgos"):
        c["rasgos"] = r["rasgos"]
    return {k: v for k, v in r.items() if k not in ("busquedas_en", "busquedas_es", "es_producto", "hogar", "marca")}


PROMPT_CALIFICAR = """Eres un comprador experto de productos para el HOGAR que se venden por TikTok/Instagram a señoras
de 30+ en COLOMBIA. Califica ESTE producto con evidencia, no de forma genérica.

PRODUCTO: {producto}
RASGOS VISTOS EN EL VIDEO: {rasgos}
PRECIO DE VENTA EN COLOMBIA: {venta} (Lleva 1, envío gratis)
DATOS: {ganadores} videos ganadores del mismo modelo · {vistas} vistas el mejor · {intencion}% de comentarios piden
comprarlo · {quejas}% quejas{vendidos}
TÍTULOS DE SUS VIDEOS: {titulos}
COMENTARIOS REALES (muestra): {comentarios}

Las fotos: el producto recortado del video y la foto del proveedor.

Escala OBLIGATORIA (usa toda la escala; un 5 sin razón es un error):
- problema: 1-3 molestia menor u opcional · 4-6 problema común pero tolerable · 7-8 problema diario que hace perder
  tiempo, dinero o ensucia · 9-10 dolor fuerte que la gente quiere resolver YA (lo dicen los comentarios).
- novedad: 1-3 se consigue en cualquier almacén de Colombia o ya está muy visto · 4-6 conocido con una mejora ·
  7-8 poca gente lo ha visto en Colombia · 9-10 nuevo: los comentarios preguntan "¿qué es eso?/¿dónde lo venden?".
- valor (lo que APARENTA frente a {venta}): 1-3 se ve barato o plástico simple para ese precio · 4-6 precio justo ·
  7-8 aparenta valer más · 9-10 aparenta valer mucho más. Mira el material, el tamaño y la terminación en las fotos.
- icp: 1-3 pocas señoras lo necesitan (nicho raro, carros, hombres, niños pequeños) · 4-6 algunas · 7-8 la mayoría
  con casa propia · 9-10 casi todas, a diario.
- facil (resultado visible en video): 1-3 hay que explicarlo · 4-6 se entiende al verlo usar · 7-8 antes/después
  claro · 9-10 efecto "wow" en 3 segundos.
Cada "por_que" debe citar algo CONCRETO de este producto (un rasgo, un comentario, el precio), 2 o 3 frases (máx 45 palabras): qué viste en las fotos, qué dicen los comentarios y por qué esa nota.
Responde SOLO JSON:
{{"problema": n, "novedad": n, "valor": n, "icp": n, "facil": n,
  "por_que": {{"problema": "...", "novedad": "...", "valor": "...", "icp": "...", "facil": "..."}},
  "veredicto": "3 o 4 frases: por qué sí o por qué no lo venderías, el riesgo principal y a quién se lo venderías"}}"""


def _muestra_comentarios(textos, n=40):
    """Primero los que piden comprar o se quejan (lo que más dice), luego el resto; sin repetidos ni vacíos."""
    vistos, out = set(), []
    clave = sorted(textos, key=lambda t: (not (PIDE.search(t) or QUEJA.search(t)), len(t)))
    for t in clave:
        t = " ".join(str(t).split())[:140]
        if len(t) >= 4 and t.lower() not in vistos:
            vistos.add(t.lower())
            out.append(t)
        if len(out) >= n:
            break
    return out


def calificar(c, ref, textos):
    """15-dic (Luis): "necesito calificación más veraz, que no sea genérica, que analice bien el producto". Antes los
    5 parámetros salían de mirar UNA portada con el modelo barato. Ahora Claude Sonnet califica con el recorte del
    producto, la foto del proveedor, el precio de venta, los rasgos, los títulos y 40 comentarios reales, con una
    escala fija por parámetro y una razón concreta para cada nota."""
    import ia
    import ojos
    pv = c.get("proveedor") or {}
    fotos = [b for b in (ref, ia.bajar_imagen(pv.get("img")) if pv.get("img") else None) if b]
    vids = c.get("videos") or []
    top = max((int(v.get("vistas") or v.get("play_count") or 0) for v in vids), default=0)
    o = ojos.ver(PROMPT_CALIFICAR.format(
        producto=c.get("producto"), rasgos=str(c.get("rasgos") or "")[:250],
        venta=cop(pv["venta"]) if pv.get("venta") else "sin proveedor todavía",
        ganadores=c.get("ganadores") or len(vids), vistas=f"{top:,}".replace(",", "."), intencion=c.get("intencion"),
        quejas=c.get("quejas"), vendidos=(f" · {c['shop']['vendidos']:,} vendidos en TikTok Shop".replace(",", ".")
                                          if c.get("shop") else ""),
        titulos=" | ".join(str(v.get("titulo") or "")[:80] for v in vids[:5]),
        comentarios=" | ".join(_muestra_comentarios(textos))), fotos, max_tokens=1600)
    if not isinstance(o, dict):
        return
    for k in ("problema", "novedad", "valor", "icp", "facil"):
        try:
            c[k] = max(1, min(10, int(o[k])))
        except Exception:
            pass
    if isinstance(o.get("por_que"), dict):
        c["razones"] = {k: str(v)[:400] for k, v in o["por_que"].items()}
    if o.get("veredicto"):
        c["veredicto"] = str(o["veredicto"])[:600]


def puntaje(c):
    """Calificación final 0-100: los 5 parámetros de Luis + videos + intención de compra."""
    p = sum(float(c.get(k) or 0) for k in ("problema", "novedad", "valor", "icp", "facil")) / 50  # 0-1
    vids = min(1.0, len(c.get("videos") or []) / VIDEOS_PRODUCTO)
    inte = min(1.0, float(c.get("intencion") or 0) / 15)
    return round(100 * (0.4 * p + 0.3 * inte + 0.3 * vids))


def pasa(c):
    motivos = []
    if not any(int(v.get("vistas") or 0) >= MIN_ANCLA for v in c.get("videos") or []):
        motivos.append("ningún video de 1 M")
    if len(c.get("videos") or []) < VIDEOS_PRODUCTO:
        motivos.append(f"solo {len(c.get('videos') or [])} videos del mismo modelo")
    if float(c.get("intencion") or 0) < MIN_INTENCION:
        motivos.append(f"intención {c.get('intencion')}%")
    if float(c.get("quejas") or 0) >= MAX_QUEJAS:
        motivos.append(f"quejas {c.get('quejas')}%")
    if c.get("marca"):
        motivos.append("es de marca")
    if c.get("libres") is not None and c["libres"] < VIDEOS_PRODUCTO:
        motivos.append(f"solo {c['libres']} videos que no están en Instagram")
    if c.get("proveedor") and not c["proveedor"].get("encontrado"):
        motivos.append("sin proveedor que llegue a Colombia")
    vp = (c.get("proveedor") or {}).get("valor_precio")
    if vp is not None and float(vp) < MIN_VALOR_PRECIO:
        motivos.append(f"caro para lo que es ({vp}/10)")
    return not motivos, motivos


MIN_VALOR_PRECIO = 6
PROMPT_VALOR_PRECIO = """Foto: {producto}, de AliExpress. Rasgos: {rasgos}.
En Colombia se vendería a {venta} pesos (Lleva 1, envío gratis) a señoras de más de 30 que compran por TikTok/Instagram.
Mirando el material, el tamaño, la calidad que aparenta y lo que resuelve: ¿lo pagaría sin sentir que es caro para lo
que es? 1 = nadie pagaría eso, 10 = se ve que vale más. Sé exigente: plástico delgado o pequeño que cuesta como algo
grande o duradero es caro.
Responde SOLO JSON: {{"valor_precio": 1-10, "por_que": "máx 15 palabras"}}"""


def valor_precio(c):
    """15-dic (Luis): "lo veo muy caro, tiene percepción de valor baja por los materiales, el tamaño". La IA mira el
    producto del proveedor CON el precio final de venta (antes calificaba el valor sin saber el precio)."""
    import ia
    import ojos
    pv = c.get("proveedor") or {}
    if not pv.get("encontrado") or not pv.get("venta"):
        return
    img = ia.bajar_imagen(pv.get("img"))
    o = ojos.ver(PROMPT_VALOR_PRECIO.format(producto=c.get("producto"), rasgos=str(c.get("rasgos") or "")[:200],
                                            venta=cop(pv["venta"])), [img] if img else [], max_tokens=200)
    if isinstance(o, dict) and o.get("valor_precio") is not None:
        try:
            pv["valor_precio"] = int(o["valor_precio"])
            pv["valor_por_que"] = str(o.get("por_que") or "")[:100]
        except Exception:
            pass


def ya_usados(db):
    """Productos de semanas anteriores (no se repiten) y lo que ya está en la tienda."""
    hechos = {clave_producto(r[0]) for r in db.execute("SELECT producto FROM bm.semana_productos").fetchall() if r[0]}
    try:  # lo que ya está en la tienda o se validó en los últimos 60 días (por nombre)
        from trabajador import n8n_tablas
        with n8n_tablas.conectar() as n8:
            for t in ("Productos publicados", "Candidatos supervisor"):
                hechos |= {clave_producto(f.get("producto")) for f in n8n_tablas.filas(
                    n8, t, '"createdAt" > now() - interval \'60 days\'', limite=2000) if f.get("producto")}
    except Exception as e:
        print("no pude leer la tienda:", str(e)[:80], flush=True)
    return hechos


def proponer(forzar=False):
    """Prepara la lista COMPLETA de una tanda nueva (proveedor, presupuesto y videos revisados en Instagram) y se la manda
    a Luis. 16-dic: ya no hay día fijo; la lanza VIGILAR cuando la cola baja, o Luis cuando la pide."""
    db = conectar()
    sem = nuevo_lote()
    r = preparar_lista_shop(db, sem) if FUENTE == "shop" else preparar_lista(db, sem)
    if FUENTE == "shop" and not any(c.get("pasa") for c in r["candidatos"]) and queda_tiempo():
        # respaldo: si TikTok Shop no dio ninguno que pase, se prueba con los videos virales (el método de antes)
        print("TikTok Shop no dio ninguno que pase: pruebo con videos virales", flush=True)
        r2 = preparar_lista(db, sem)
        if any(c.get("pasa") for c in r2["candidatos"]):
            r = r2
    if r["candidatos"]:
        enviar_lista(r["candidatos"], r["anclas"])
    else:  # 16-dic: antes decía "ScrapeCreators sin créditos" aunque la causa fuera otra
        avisar("🗓️ La búsqueda terminó sin productos que pasen. Lo que pasó:\n• " + "\n• ".join(RESUMEN or ["sin datos"])
               + f"\nLos productos ya revisados no se vuelven a contar: la próxima búsqueda revisa otros {MAX_CONTAR}.")
    if REPUESTO["usado"]:
        avisar(f"ℹ️ Esta búsqueda usó el repuesto de Apify {REPUESTO['usado']} vez/veces porque {REPUESTO['motivo']}. "
               "La lista salió igual; si fue por créditos, toca recargar ScrapeCreators.")
    return {"tanda": sem, "repuesto_apify": REPUESTO["usado"]} | {k: v for k, v in r.items() if k != "anclas"}


def enviar_lista(cs, n_anclas=0):
    if cs:
        try:
            enviar_tarjetas(cs)
            return
        except Exception as e:  # si las fichas con foto fallan, va la lista en texto
            print("no pude mandar las fichas:", str(e)[:100], flush=True)
            for m in mensajes_propuesta(cs):
                avisar(m)
    else:
        avisar(mensaje_propuesta([], n_anclas))


def certificar(pruebas, rev):
    """15-dic (Luis): "necesito mejor certificación de que no esté en Instagram". Un video solo queda LIBRE si la
    revisión de verdad funcionó: búsqueda DENTRO de Instagram con reels, al menos 2 métodos que respondieron,
    cuadros del video comparados y ninguna publicación dudosa. Si no, queda "sin_certificar" (no cuenta como libre).
    Devuelve (estado, certificado) con lo que se hizo, para mostrárselo a Luis."""
    rev = rev or {}
    dentro = str(rev.get("dentro_ig") or "")
    n_reels = int((re.match(r"(\d+) reels", dentro) or [None, 0])[1] or 0)
    cert = {"cuenta": ("tiene Instagram: " + rev["cuenta"]) if rev.get("cuenta") else
            ("sin Instagram" if rev.get("perfil_existe") is False else "no se pudo ver"),
            "reels_dentro_ig": n_reels, "por_texto": len(rev.get("texto") or []), "por_imagen": len(rev.get("lens") or {}),
            "comparados": len(rev.get("revisados") or []), "cuadros": rev.get("cuadros") or 0,
            "metodos_ok": rev.get("ok") or 0, "dudosos": rev.get("dudosos") or [], "pruebas": list(pruebas or [])[:3]}
    if pruebas:
        return "en_instagram", cert
    if cert["dudosos"]:
        return "dudoso", cert
    # 16-dic: Instagram le bloqueó la búsqueda de reels a la cuenta de búsqueda (devuelve todo vacío) y Apify no tiene
    # créditos. Un video también queda LIBRE si: el creador NO tiene Instagram (visto desde adentro de Instagram), al menos
    # 2 métodos respondieron (título e imagen con fotogramas clave), se compararon cuadros y no hay nada dudoso.
    sin_ig = rev.get("perfil_existe") is False
    if cert["metodos_ok"] >= 2 and cert["cuadros"] > 0 and (n_reels > 0 or sin_ig):
        cert["base"] = ("búsqueda de reels dentro de Instagram" if n_reels > 0 else
                        "el creador no tiene Instagram + búsqueda por título e imagen + cuadros comparados")
        return "libre", cert
    return "sin_certificar", cert


def texto_certificado(cert):
    return (f"cuenta del creador: {cert['cuenta']} · {cert['reels_dentro_ig']} reels revisados dentro de Instagram · "
            f"{cert['comparados']} publicaciones comparadas con {cert['cuadros']} cuadros del video · "
            f"{cert['metodos_ok']} métodos funcionaron · coincidencias: {len(cert['pruebas'])}"
            + (f" · certificado por: {cert['base']}" if cert.get("base") else ""))


def en_instagram(url, titulo="", producto=""):
    """'libre' (certificado), 'en_instagram', o None si no se pudo certificar. Deja el certificado en CERTS[url]."""
    import tiktok
    autor = (re.search(r"@([^/]+)/", url) or [None, ""])[1]
    try:
        pruebas = tiktok.video_en_instagram({"url": url, "autor": autor, "titulo": titulo or "", "cover": "",
                                             "producto": producto or ""})
    except Exception as e:
        print("no pude revisar Instagram:", str(e)[:100], flush=True)
        return None
    estado, cert = certificar(pruebas, getattr(tiktok, "ULTIMA_REVISION_IG", {}))
    CERTS[url] = {"estado": estado, **cert}
    print(f"    {url} → {estado} · {texto_certificado(cert)}", flush=True)
    return {"libre": "libre", "en_instagram": "en_instagram"}.get(estado)


CERTS = {}

# 15-dic: la búsqueda tiene 240 min; a los LIMITE_MIN se deja de revisar y se manda lo que haya (nunca se pierde todo)
LIMITE_MIN = int(os.environ.get("SEMANA_LIMITE_MIN", "170"))
_INICIO = time.time()


def queda_tiempo():
    return (time.time() - _INICIO) < LIMITE_MIN * 60


def verificar_instagram(c, img_ancla):
    """Revisa los videos del candidato en Instagram hasta tener 6 libres; si faltan, busca más del mismo modelo."""
    libres = sum(1 for v in c["videos"] if v.get("instagram") == "libre")
    for ronda in range(2):
        for v in c["videos"]:
            if libres >= VIDEOS_PRODUCTO or not queda_tiempo():
                break
            if v.get("instagram") is None:
                v["instagram"] = en_instagram(v["url"], v.get("titulo") or "", c.get("producto") or "")
                if v["url"] in CERTS:
                    v["cert"] = CERTS[v["url"]]
                libres += v["instagram"] == "libre"
        if libres >= VIDEOS_PRODUCTO or ronda or not queda_tiempo():
            break
        vistos = {v["video_id"] for v in c["videos"]}
        for v in mas_videos(c, img_ancla, vistos, faltan=VIDEOS_PRODUCTO - libres + 2):
            r = intencion(comentarios(v))
            c["videos"].append({"video_id": v["video_id"], "url": url_de(v), "vistas": int(v.get("play_count") or 0),
                                "intencion": r["pide"], "autor": (v.get("author") or {}).get("unique_id"),
                                "titulo": str(v.get("title") or "")[:200], "cover": v.get("cover"),
                                "t": int(v.get("create_time") or 0)})
    c["libres"] = libres
    c["videos"].sort(key=lambda v: (v.get("instagram") != "libre", -(v.get("intencion") if v.get("intencion") is not None else 3),
                                    -v["vistas"]))
    return libres


def preparar_lista(db, sem):
    from trabajador import video_del_producto as vdp
    import ia
    usados = ya_usados(db)
    # 1) anclas: videos de hogar en español de 1 M+
    anclas, ids = [], set()
    for q in CONSULTAS:
        for v in buscar(q):
            if v["video_id"] not in ids and es_valido(v, MIN_ANCLA):
                ids.add(v["video_id"])
                anclas.append(v)
        time.sleep(0.5)
    anclas.sort(key=lambda v: -int(v.get("play_count") or 0))
    print(f"anclas de 1 M+: {len(anclas)}", flush=True)
    # 2) la IA identifica y califica
    productos = {}
    for v in anclas[:MAX_ANCLAS]:
        o = identificar(v)
        if not o or not o.get("es_producto") or not o.get("hogar"):
            continue
        k = clave_producto(o["producto"])
        if not k or any(parecido(k, u) for u in usados):
            continue
        k = next((x for x in productos if parecido(k, x)), k)  # mismo producto con otro nombre: se junta
        p = productos.setdefault(k, {**o, "anclas": []})
        p["anclas"].append(v)
    ordenados = sorted(productos.values(), key=lambda p: -sum(float(p.get(x) or 0) for x in ("problema", "novedad", "valor", "icp", "facil")))
    print(f"productos del nicho: {len(ordenados)}", flush=True)
    RESUMEN.append(f"Videos virales: {len(anclas)} videos de 1 M+ → {len(ordenados)} productos del nicho")
    # 3) videos del mismo modelo + 4) intención en comentarios + 5) proveedor en AliExpress para Colombia
    try:
        import radar
        fx = radar.tasas()
    except Exception:
        fx = {}
    candidatos, refs = [], {}
    for p in ordenados[:MAX_PRODUCTOS]:
        if candidatos and (time.time() - _INICIO) > LIMITE_MIN * 60 * 0.55:
            print("tiempo: paso a revisar Instagram con los productos que ya tengo", flush=True)
            break
        ancla = p["anclas"][0]
        n_gan, _ = ganadores(p)
        if n_gan < MIN_GANADORES:
            print(f"  – {p.get('producto')}: solo {n_gan} videos ganadores (un ganador tiene {MIN_GANADORES}+), se salta", flush=True)
            RESUMEN.append(f"{p.get('producto')}: {n_gan} videos ganadores (falta llegar a {MIN_GANADORES})")
            continue
        c = {k: p.get(k) for k in ("producto", "busqueda", "problema", "novedad", "valor", "icp", "facil", "marca")}
        c["ganadores"] = n_gan
        # 15-dic: primero se MIRA el video ancla (mejor frame + recorte) y se busca el proveedor; con ese recorte
        # se confirman los demás videos del mismo modelo
        c["proveedor"] = proveedor(c, ancla, fx)
        ref = c.pop("_ref", None)
        if not ref and c["proveedor"].get("encontrado"):
            ref = ia.bajar_imagen(c["proveedor"].get("img"))
        p["rasgos"] = c.get("rasgos")
        refs[c["producto"]] = ref
        vistos, videos = set(), []
        for v in p["anclas"]:
            vistos.add(v["video_id"])
            videos.append(v)
        videos += mas_videos(p, ref, vistos, faltan=14 - len(videos)) if ref else []
        videos.sort(key=lambda v: -int(v.get("play_count") or 0))
        medidos, textos = [], []
        for v in videos[:COMENTARIOS_POR_PRODUCTO]:
            tx = comentarios(v)
            textos += tx
            r = intencion(tx)
            v["intencion"], v["quejas"], v["compradores"] = r["pide"], r["quejas"], r["compradores"]
            medidos.append(r)
        con = [m for m in medidos if m["leidos"] >= 10]
        c["intencion"] = round(sum(m["pide"] for m in con) / len(con)) if con else 0
        c["quejas"] = round(sum(m["quejas"] for m in con) / len(con)) if con else 0
        # los videos que se usarían: primero los que más venden (intención), luego vistas
        videos.sort(key=lambda v: (-(v.get("intencion") if v.get("intencion") is not None else 3), -int(v.get("play_count") or 0)))
        c["videos"] = [{"video_id": v["video_id"], "url": url_de(v), "vistas": int(v.get("play_count") or 0),
                        "intencion": v.get("intencion"), "autor": (v.get("author") or {}).get("unique_id"),
                        "titulo": str(v.get("title") or "")[:200], "cover": v.get("cover"),
                        "t": int(v.get("create_time") or 0)} for v in videos]
        c["foto"] = (c["proveedor"].get("img") if c["proveedor"].get("encontrado") else None) or ancla.get("cover")
        calificar(c, ref, textos)
        c["puntaje"] = puntaje(c)
        c["pasa"], c["motivos"] = pasa(c)
        candidatos.append(c)
        print(f"· {c['producto']}: {len(c['videos'])} videos · intención {c['intencion']}% · puntaje {c['puntaje']} · "
              f"{'PASA' if c['pasa'] else 'no: ' + ', '.join(c['motivos'])}", flush=True)
    candidatos.sort(key=lambda c: (not c["pasa"], -c["puntaje"]))
    return terminar_lista(db, sem, candidatos, refs, len(anclas))


def terminar_lista(db, sem, candidatos, refs, n_anclas, fuente="videos virales"):
    """Paso final común: Instagram de los mejores con proveedor, guardar los 5 primeros."""
    import ia
    candidatos.sort(key=lambda c: (not c["pasa"], -c["puntaje"]))
    # 6) los mejores con proveedor: se revisan sus videos en Instagram (lo lento, por eso va el domingo)
    revisados = 0
    for c in candidatos:
        if revisados >= PROPONER:
            break
        if not queda_tiempo():
            print("tiempo: mando la lista con lo revisado hasta ahora", flush=True)
            break
        if not (c.get("proveedor") or {}).get("encontrado") or c.get("libres") is not None:
            continue
        verificar_instagram(c, refs.get(c["producto"]) or ia.bajar_imagen(c["proveedor"].get("img")))
        c["pasa"], c["motivos"] = pasa(c)
        revisados += 1
        print(f"  Instagram {c['producto']}: {c['libres']} videos libres", flush=True)
    print("lista lista: guardando y mandando", flush=True)
    candidatos.sort(key=lambda c: (not c["pasa"], -c["puntaje"]))
    if not candidatos:
        # 15-dic: una búsqueda vacía (ScrapeCreators sin créditos) BORRÓ la lista buena de la semana. Nunca más:
        # si no hay nada nuevo, la lista que había se queda.
        print("búsqueda vacía: la lista anterior de la semana se conserva", flush=True)
        return {"nota": f"{fuente}: no encontré productos nuevos; la lista anterior se conserva", "candidatos": [],
                "anclas": n_anclas}
    if not any(c.get("pasa") for c in candidatos) and db.execute(
            "SELECT 1 FROM bm.semana_candidatos WHERE semana=%s AND (datos->>'pasa')::boolean LIMIT 1", (sem,)).fetchone():
        print("ninguno nuevo pasa y la lista anterior sí tenía: se conserva la anterior", flush=True)
        return {"nota": f"{fuente}: ninguno nuevo pasa; la lista anterior se conserva", "candidatos": [], "anclas": n_anclas}
    db.execute("DELETE FROM bm.semana_candidatos WHERE semana = %s", (sem,))
    for i, c in enumerate(candidatos[:PROPONER], 1):
        db.execute("INSERT INTO bm.semana_candidatos (semana, numero, producto, datos) VALUES (%s,%s,%s,%s)",
                   (sem, i, c["producto"], json.dumps(c, ensure_ascii=False)))
    return {"nota": f"{fuente}: {n_anclas} revisados · {len(candidatos)} productos completos · "
                    f"{sum(1 for c in candidatos if c['pasa'])} pasan", "candidatos": candidatos[:PROPONER],
            "anclas": n_anclas}


# ---------- 15-dic (Luis): TikTok Shop primero ----------
# El 96 % de los videos de las cuentas grandes que republican salen de afiliadas de TikTok Shop. Cada producto de
# TikTok Shop trae SUS videos de afiliadas pegados: son del mismo modelo sin adivinar. Se parte de los más vendidos
# de hogar en TikTok Shop México (en español) y se usan sus videos; los ojos le buscan el proveedor en AliExpress.
FUENTE = os.environ.get("SEMANA_FUENTE", "shop")
CONSULTAS_SHOP = ["organizador cocina", "accesorios cocina", "utensilios cocina", "gadgets cocina", "limpieza hogar",
                  "productos limpieza", "trapeador", "organizador baño", "accesorios baño", "lavandería",
                  "organizador closet", "almacenamiento hogar", "dispensador", "hogar novedades", "mascotas accesorios",
                  "decoración hogar",
                  # 15-dic (Luis): productos tendencia 2026
                  "tendencia 2026 hogar", "viral tiktok hogar", "lo más vendido hogar", "novedades cocina 2026",
                  "tiktok me hizo comprarlo"]
MAX_SHOP = int(os.environ.get("SEMANA_MAX_SHOP", "20"))
# 15-dic (Luis): "un producto ganador tiene varios videos ganadores". Prueba a mano: el desmenuzador de pollo tiene 10
# videos en español de 100 mil+ en UNA sola búsqueda; el raspador y el delantal (que no pasaron) tenían 1. Antes de
# gastar en proveedor e Instagram, el producto debe tener al menos MIN_GANADORES videos ganadores.
MIN_GANADORES = int(os.environ.get("SEMANA_MIN_GANADORES", "15"))  # Luis: 15, porque varios ya estarán en Instagram
MAX_CONTAR = int(os.environ.get("SEMANA_MAX_CONTAR", "25"))  # 16-dic: 40 → 25 para ahorrar créditos (quedan 259)  # productos de TikTok Shop a los que se les cuentan los videos


def ganadores(p):
    """Cuántos videos distintos de 100 mil+ en español tiene el producto. Devuelve (n, videos).
    16-dic: antes eran solo 2 búsquedas en un orden (una página cada una) y un producto con cientos de videos salía con
    11. Ahora: hasta 4 frases × 2 órdenes, y se PARA apenas llega a MIN_GANADORES (no gasta de más)."""
    vistos, out = set(), []
    frases = list(dict.fromkeys(x for x in (p.get("busqueda"), p.get("producto"), f"{p.get('producto')} tiktok shop",
                                            f"{p.get('busqueda') or p.get('producto')} reseña") if x))
    for q in frases:
        for orden in ("relevance", "most-liked"):
            if len(out) >= MIN_GANADORES:
                return len(out), out
            for v in buscar(q, orden=orden, fecha="all-time"):
                if v["video_id"] not in vistos and es_valido(v, MIN_VIDEO):
                    vistos.add(v["video_id"])
                    out.append(v)
    return len(out), out
PROMPT_SHOP = """Foto de un producto de TikTok Shop México. Título: "{titulo}".
Vendemos en Colombia productos para el HOGAR a señoras de más de 30 (cocina, limpieza, organización, baño, lavandería,
dormitorio, decoración, mascotas). Responde SOLO JSON:
{{"producto": "nombre común en español, 2 a 5 palabras", "busqueda": "cómo lo buscaría una señora en TikTok, 2 a 5 palabras",
  "es_producto": true, "hogar": true si es del nicho hogar o muy cerca,
  "marca": true si es de una marca conocida (no genérico de fábrica),
  "problema": 1-10, "novedad": 1-10 (10 = nadie lo ha visto), "valor": 1-10, "icp": 1-10 qué tantas señoras lo necesitan,
  "facil": 1-10 qué tan fácil se ve el resultado en video}}"""


def productos_shop():
    from trabajador import video_del_producto as vdp
    prods, ids = [], set()
    for q in CONSULTAS_SHOP:
        for x in vdp.shop_buscar(q, "MX"):
            if x["id"] not in ids:
                ids.add(x["id"])
                prods.append(x)
    prods.sort(key=lambda x: -x["vendidos"])
    return prods


def videos_ganadores_shop(x):
    from trabajador import video_del_producto as vdp
    return [v for v in vdp.shop_videos(x["url"], "MX") if es_valido(v, MIN_VIDEO)]


def candidato_shop(x, usados, fx, vids=None):
    """Un producto de TikTok Shop → candidato con el mismo formato de la lista (o (None, motivo))."""
    import ia
    import ojos
    import tiktok
    vids = list(vids) if vids is not None else videos_ganadores_shop(x)
    if len(vids) < MIN_GANADORES:
        return None, f"solo {len(vids)} videos de afiliadas de 100 mil+ en español (un ganador tiene {MIN_GANADORES}+)"
    img = ia.bajar_imagen(x["img"])
    o = ojos.ver(PROMPT_SHOP.format(titulo=x["titulo"][:200]), [img] if img else [], max_tokens=600, modelo=ia.CLAUDE_BARATO[0])
    if isinstance(o, list) and o and isinstance(o[0], dict):
        o = o[0]
    if not isinstance(o, dict) or not o.get("producto"):
        return None, "la IA no pudo decir qué es"
    if not o.get("hogar"):
        return None, f"{o['producto']}: no es del nicho"
    k = clave_producto(o["producto"])
    if any(parecido(k, u) for u in usados):
        return None, f"{o['producto']}: ya lo usamos"
    vids.sort(key=lambda v: -int(v.get("play_count") or 0))
    medidos, textos = [], []
    for v in vids[:COMENTARIOS_POR_PRODUCTO]:
        tx = comentarios(v)
        textos += tx
        r = intencion(tx)
        v["intencion"], v["quejas"], v["compradores"] = r["pide"], r["quejas"], r["compradores"]
        medidos.append(r)
    con = [m for m in medidos if m["leidos"] >= 10]
    c = {k2: o.get(k2) for k2 in ("producto", "busqueda", "problema", "novedad", "valor", "icp", "facil", "marca")}
    c["intencion"] = round(sum(m["pide"] for m in con) / len(con)) if con else 0
    c["quejas"] = round(sum(m["quejas"] for m in con) / len(con)) if con else 0
    c["shop"] = {"url": x["url"], "vendidos": x["vendidos"], "titulo": x["titulo"][:120]}
    c["ganadores"] = len(vids)
    vids.sort(key=lambda v: (-(v.get("intencion") if v.get("intencion") is not None else 3), -int(v.get("play_count") or 0)))
    c["videos"] = [{"video_id": v["video_id"], "url": url_de(v), "vistas": int(v.get("play_count") or 0),
                    "intencion": v.get("intencion"), "autor": (v.get("author") or {}).get("unique_id"),
                    "titulo": str(v.get("title") or "")[:200], "cover": v.get("cover"),
                    "t": int(v.get("create_time") or 0)} for v in vids[:30]]  # hasta 30: de ahí salen los 6 que no estén en Instagram
    # proveedor: los ojos miran el video más visto Y la foto limpia de TikTok Shop
    mejor = max(vids, key=lambda v: int(v.get("play_count") or 0))
    mp4 = tiktok.bajar_mp4(url_de(mejor))
    r = ojos.encontrar(mp4, str(mejor.get("title") or x["titulo"]), fx, foto_extra=img) if mp4 else \
        {"encontrado": False, "motivo": "no pude bajar el video para mirarlo"}
    ref = r.pop("recorte", None) or img
    if r.get("rasgos"):
        c["rasgos"] = r["rasgos"]
    c["proveedor"] = {k2: v2 for k2, v2 in r.items() if k2 not in ("busquedas_en", "busquedas_es", "es_producto", "hogar", "marca")}
    c["foto"] = (c["proveedor"].get("img") if c["proveedor"].get("encontrado") else None) or x["img"]
    calificar(c, ref, textos)
    c["puntaje"] = puntaje(c)
    c["pasa"], c["motivos"] = pasa(c)
    return (c, ref), None


def preparar_lista_shop(db, sem, max_productos=None):
    """15-dic (Luis): 1) validar el producto por la CANTIDAD de videos ganadores (entre más mejor); 2) a los
    validados, el proveedor con los ojos; 3) Instagram video por video; 4) cuando 2 productos tienen 6 videos
    que no están en Instagram, la búsqueda se detiene."""
    import ia
    usados = ya_usados(db)
    try:
        import radar
        fx = radar.tasas()
    except Exception:
        fx = {}
    prods = productos_shop()
    print(f"productos de hogar en TikTok Shop México: {len(prods)}", flush=True)
    if not prods:
        avisar("⚠️ TikTok Shop no devolvió ningún producto. Lo más probable: ScrapeCreators se quedó sin créditos "
               "(o falló su conexión). Revisa el saldo en app.scrapecreators.com. La lista que ya tenías se conserva.")
    # 15-dic (Luis): los validados que quedaron sin revisar la búsqueda anterior van PRIMERO en esta
    pend = pendientes(db)
    if pend:
        ids = {x["id"] for x in pend}
        prods = pend + [x for x in prods if x["id"] not in ids]
        print(f"pendientes de la búsqueda anterior: {len(pend)} (van primero)", flush=True)
    # 1) validar: videos ganadores de cada producto (1 crédito cada uno)
    # 16-dic: se saltan los que ya se contaron en los últimos 30 días (antes CADA búsqueda volvía a contar los mismos
    # 25 más vendidos y nunca llegaba a productos nuevos)
    ya = {r[0] for r in db.execute("SELECT id FROM bm.semana_contados WHERE contado > now() - interval '30 days'").fetchall()}
    pend_ids = {x["id"] for x in pend}
    nuevos = [x for x in prods if x["id"] in pend_ids or x["id"] not in ya]
    print(f"ya contados antes (se saltan): {len(prods) - len(nuevos)} · por contar: {len(nuevos)}", flush=True)
    contados, n_contados, mejor = [], 0, 0
    for x in nuevos[:(max_productos or MAX_CONTAR) + len(pend)]:
        x["_vids"] = videos_ganadores_shop(x)
        n_contados += 1
        mejor = max(mejor, len(x["_vids"]))
        db.execute("INSERT INTO bm.semana_contados (id, titulo, ganadores) VALUES (%s,%s,%s) ON CONFLICT (id) DO UPDATE "
                   "SET ganadores=EXCLUDED.ganadores, contado=now()", (x["id"], x["titulo"][:200], len(x["_vids"])))
        if len(x["_vids"]) >= MIN_GANADORES:
            contados.append(x)
    RESUMEN.append(f"TikTok Shop: {len(prods)} productos de hogar; conté los videos de {n_contados} nuevos (me salté "
                   f"{len(prods) - len(nuevos)} ya revisados antes); {len(contados)} con {MIN_GANADORES}+ videos ganadores"
                   + (f" (el que más tuvo: {mejor})" if not contados else ""))
    contados.sort(key=lambda x: -len(x["_vids"]))
    print(f"validados (≥{MIN_GANADORES} videos ganadores): {len(contados)} · "
          + ", ".join(f"{x['titulo'][:25]} ({len(x['_vids'])})" for x in contados[:8]), flush=True)
    candidatos, refs, listos = [], {}, 0
    hechos = set()
    for x in contados:
        if listos >= PRODUCTOS_SEMANA:
            print(f"ya hay {PRODUCTOS_SEMANA} productos con 6 videos libres: se detiene la búsqueda", flush=True)
            break
        if not queda_tiempo():
            print("tiempo: mando lo que hay", flush=True)
            break
        hechos.add(x["id"])
        try:
            res, motivo = candidato_shop(x, usados, fx, vids=x["_vids"])
        except Exception as e:
            res, motivo = None, f"falló: {str(e)[:80]}"
        if not res:
            print(f"  – {x['titulo'][:50]} ({len(x['_vids'])} ganadores): {motivo}", flush=True)
            continue
        c, ref = res
        usados.add(clave_producto(c["producto"]))
        candidatos.append(c)
        refs[c["producto"]] = ref
        pv = c["proveedor"]
        if pv.get("encontrado") and c["pasa"]:
            # 3) Instagram video por video hasta tener 6 libres
            verificar_instagram(c, ref or ia.bajar_imagen(pv.get("img")))
            c["pasa"], c["motivos"] = pasa(c)
        listos += bool(c["pasa"])
        print(f"· {c['producto']} ({len(x['_vids'])} ganadores · {x['vendidos']:,} vendidos): proveedor "
              f"{'sí ' + str(pv.get('venta')) if pv.get('encontrado') else 'no'} · libres en IG {c.get('libres')} · "
              f"{'✅ VALIDADO' if c['pasa'] else 'no: ' + ', '.join(c['motivos'])}", flush=True)
    if hechos:  # los revisados salen de pendientes; los que no se alcanzaron quedan para la próxima
        db.execute("DELETE FROM bm.semana_pendientes WHERE id = ANY(%s)", (list(hechos),))
    guardar_pendientes(db, [x for x in contados if x["id"] not in hechos])
    return terminar_lista(db, sem, candidatos, refs, len(contados), fuente="TikTok Shop")


def pendientes(db):
    """Validados (15+ ganadores) que la búsqueda anterior no alcanzó a revisar (últimos 30 días)."""
    db.execute("CREATE TABLE IF NOT EXISTS bm.semana_pendientes (id text PRIMARY KEY, datos jsonb, guardado timestamptz DEFAULT now())")
    rows = db.execute("SELECT datos FROM bm.semana_pendientes WHERE guardado > now() - interval '30 days' "
                      "ORDER BY guardado").fetchall()
    return [r[0] for r in rows if isinstance(r[0], dict) and r[0].get("id")]


def guardar_pendientes(db, xs):
    for x in xs:
        d = {k: x.get(k) for k in ("id", "titulo", "url", "img", "vendidos", "region")}
        db.execute("INSERT INTO bm.semana_pendientes (id, datos) VALUES (%s, %s) ON CONFLICT (id) DO UPDATE SET datos=EXCLUDED.datos",
                   (d["id"], json.dumps(d, ensure_ascii=False)))
    if xs:
        print(f"quedan {len(xs)} productos validados para la próxima búsqueda", flush=True)


def mensaje_propuesta(cs, n_anclas):
    """Lista para Luis: un mensaje por producto con TODOS sus videos (link, vistas e intención de compra)."""
    if not cs and not n_anclas:
        return ("🗓️ Productos de la semana: la búsqueda no trajo NADA (0 videos). Eso casi siempre es ScrapeCreators sin "
                "créditos o caído, no falta de productos. La lista que ya tenías se conserva.")
    if not cs:
        return (f"🗓️ Productos de la semana: revisé {n_anclas} videos de 1 M+ y ninguno es un producto de hogar nuevo para "
                "nosotros. Lo intento de nuevo mañana a la misma hora.")
    return "\n\n".join(mensajes_propuesta(cs))


def barra(n, total=10):
    n = max(0, min(total, int(round(float(n or 0)))))
    return "▰" * n + "▱" * (total - n)


def cop(x):
    try:
        return "$" + f"{int(round(float(x))):,}".replace(",", ".")
    except (TypeError, ValueError):
        return "—"


def tarjeta(i, c):
    """Ficha visual de un producto para Telegram: (foto, texto ≤1024, botones con los videos y el proveedor)."""
    top = max((v["vistas"] for v in c["videos"]), default=0)
    pv = c.get("proveedor") or {}
    est = "✅ PASA" if c["pasa"] else "⚠️ Le falta: " + ", ".join(c["motivos"])
    ls = [f"🏆 {i} · {c['producto'].upper()}", f"⭐ Puntaje {c['puntaje']}/100 · {est}",
          *([f"🔥 {c['ganadores']} videos ganadores en TikTok" + (f" · {c['shop']['vendidos']:,} vendidos en TikTok Shop".replace(",", ".")
             if c.get("shop") else "")] if c.get("ganadores") else []), "━━━━━━━━━━━━━━",
          f"🎬 {len(c['videos'])} videos del mismo modelo · el mejor {top / 1e6:.1f} M",
          (f"🔒 {c['libres']} videos CERTIFICADOS: NO están en Instagram" if c.get("libres") is not None
           else "🔎 Instagram: se revisa al elegirlo"),
          f"🛒 {c['intencion']}% piden comprarlo · 😠 quejas {c['quejas']}%", "━━━━━━━━━━━━━━",
          f"🔧 Problema   {barra(c.get('problema'))} {c.get('problema')}",
          f"✨ Novedad    {barra(c.get('novedad'))} {c.get('novedad')}",
          f"💎 Valor      {barra(c.get('valor'))} {c.get('valor')}",
          f"👩 ICP        {barra(c.get('icp'))} {c.get('icp')}",
          f"👀 Resultado  {barra(c.get('facil'))} {c.get('facil')}", "━━━━━━━━━━━━━━"]
    if pv.get("encontrado"):
        ped = f" · {int(pv['pedidos']):,} pedidos".replace(",", ".") if pv.get("pedidos") else ""
        ls += [f"📦 AliExpress: {pv['costo']} USD + envío {pv['envio']} USD{ped}",
               f"🚚 Llega a Colombia en {pv['dias']} días",
               *([f"🏬 Existencias: {pv['stock']} · respaldo: {len(pv.get('respaldo') or [])} proveedores más"]
                 if pv.get("stock") is not None else []),
               f"💰 Lleva 1: {cop(pv['venta'])} → ganas {cop(pv['gana'])}",
               *([f"⚖️ Vale lo que cuesta: {pv['valor_precio']}/10 · {pv.get('valor_por_que') or ''}"] if pv.get("valor_precio") is not None else []),
               f"💰 Lleva 2: {cop(pv['venta2'])} → ganas {cop(pv['gana2'])}"]
    else:
        ls.append(f"📦 Proveedor: {pv.get('motivo') or 'se busca al elegirlo'}")
    botones = []
    for j, v in enumerate([v for v in c["videos"] if v.get("instagram") != "en_instagram"][:6], 1):
        vis = f"{v['vistas'] / 1e6:.1f}M" if v["vistas"] >= 1e6 else f"{v['vistas'] // 1000}mil"
        it = f" · {v['intencion']}%" if v.get("intencion") is not None else ""
        botones.append({"text": f"▶️ {j} · {vis}{it}", "url": v["url"]})
    filas = [botones[k:k + 2] for k in range(0, len(botones), 2)]
    if pv.get("encontrado"):
        filas.append([{"text": "🛒 Ver proveedor en AliExpress", "url": pv["link"]}])
    return c.get("foto"), "\n".join(ls)[:1024], filas


def certificado_producto(i, c):
    """15-dic (Luis): certificado de Instagram por video, para ver QUÉ se revisó y no creer a ciegas."""
    vs = [v for v in c.get("videos") or [] if v.get("cert")]
    analisis = []
    if c.get("razones"):
        nombres = {"problema": "🔧 Problema", "novedad": "✨ Novedad", "valor": "💎 Valor", "icp": "👩 ICP", "facil": "👀 Resultado"}
        analisis = [f"📋 ANÁLISIS · {i} · {c['producto']}"] + [
            f"{nombres[k]} {c.get(k)}/10: {c['razones'].get(k, '')}" for k in nombres if c["razones"].get(k)]
        if c.get("veredicto"):
            analisis.append("🧠 " + c["veredicto"])
    if not vs:
        return "\n".join(analisis)
    ico = {"libre": "🔒 LIBRE", "en_instagram": "❌ YA ESTÁ", "dudoso": "⚠️ DUDOSO", "sin_certificar": "❔ SIN CERTIFICAR"}
    ls = [f"🔒 CERTIFICADO INSTAGRAM · {i} · {c['producto']}"]
    for j, v in enumerate(vs[:10], 1):
        k = v["cert"]
        ls.append(f"{j}. {ico.get(k.get('estado'), k.get('estado'))} · {v['url']}\n   {texto_certificado(k)}"
                  + (f"\n   prueba: {k['pruebas'][0]}" if k.get("pruebas") else ""))
    return "\n".join(analisis + ([""] if analisis else []) + ls)[:4000]


def enviar_tarjetas(cs):
    from trabajador import avisar as a
    a.enviar("🗓️ PRODUCTOS GANADORES DE LA SEMANA\nAbajo va cada uno con sus videos (botones ▶️ con vistas y % que pide "
             "comprarlo) y su proveedor para Colombia. Elige 2.")
    for i, c in enumerate(cs, 1):
        foto, txt, botones = tarjeta(i, c)
        a.enviar_ficha(foto, txt, botones)
        cert = certificado_producto(i, c)
        if cert:
            a.enviar(cert)
        time.sleep(1)
    a.enviar("👉 Responde a Hermes, por ejemplo: \"elegir 1 y 3\".\nLuego todo es automático: completo 6 videos por "
             "producto, reviso Instagram video por video, publico el producto en la tienda y saco 2 reels al día "
             "(lunes a sábado, 11:30 a. m. y 5:30 p. m.).")


def mensajes_propuesta(cs):
    out = ["🗓️ PRODUCTOS GANADORES DE LA SEMANA (elige 2). Abajo va cada uno con todos sus videos.\n"
           "La revisión de Instagram se hace video por video apenas eliges (los que ya estén allá se descartan solos)."]
    for i, c in enumerate(cs, 1):
        top = max((v["vistas"] for v in c["videos"]), default=0)
        ls = [f"{i}. {'✅' if c['pasa'] else '⚠️'} {c['producto']} · puntaje {c['puntaje']}/100",
              f"{len(c['videos'])} videos del mismo modelo · el mejor {top / 1e6:.1f} M vistas",
              f"{c['intencion']}% de comentarios piden comprarlo · quejas {c['quejas']}%",
              f"problema {c.get('problema')} · novedad {c.get('novedad')} · valor {c.get('valor')} · "
              f"ICP {c.get('icp')} · resultado visible {c.get('facil')}"]
        if not c["pasa"]:
            ls.append("Le falta: " + ", ".join(c["motivos"]))
        for j, v in enumerate(c["videos"][:9], 1):
            it = f" · {v['intencion']}% piden" if v.get("intencion") is not None else ""
            ls.append(f"  {j}) {v['vistas'] / 1e6:.1f} M{it}: {v['url']}" if v["vistas"] >= 1e6
                      else f"  {j}) {v['vistas'] // 1000} mil{it}: {v['url']}")
        out.append("\n".join(ls))
    out.append("Responde a Hermes, por ejemplo: \"elegir 1 y 3\". Lo demás es automático: completo 6 videos por producto, "
               "reviso Instagram, valido el proveedor, publico el producto en la tienda y saco 2 reels al día (lunes a sábado).")
    return out


# ---------- ELEGIR ----------
def elegir(numeros):
    nums = [int(x) for x in re.findall(r"\d+", str(numeros))][:PRODUCTOS_SEMANA]
    if len(nums) != PRODUCTOS_SEMANA:
        return {"error": f"necesito {PRODUCTOS_SEMANA} números de la lista (por ejemplo: 1 y 3)"}
    db = conectar()
    sem = lote_pendiente(db)  # 16-dic: la tanda que espera elección; las anteriores NUNCA se tocan
    filas = {r[0]: r[1] for r in db.execute("SELECT numero, datos FROM bm.semana_candidatos WHERE semana = %s",
                                            (sem,)).fetchall()} if sem else {}
    if not filas:
        return {"error": "no hay una lista de productos esperando tu elección; pide 'propón los productos ahora'"}
    faltan = [n for n in nums if n not in filas]
    if faltan:
        return {"error": f"no existe el número {faltan[0]} en la lista de esta semana"}
    db.execute("DELETE FROM bm.semana_videos WHERE semana = %s", (sem,))
    db.execute("DELETE FROM bm.semana_productos WHERE semana = %s", (sem,))
    elegidos = []
    for orden, n in enumerate(nums, 1):
        c = filas[n]
        db.execute("INSERT INTO bm.semana_productos (semana, orden, producto, datos) VALUES (%s,%s,%s,%s)",
                   (sem, orden, c["producto"], json.dumps(c, ensure_ascii=False)))
        for v in c["videos"]:
            ig = v.get("instagram")
            if ig == "libre" and not (v.get("cert") or {}).get("estado") == "libre":
                ig = None  # 15-dic: "libre" sin certificado (revisión vieja): se vuelve a revisar con la certificación
            db.execute("INSERT INTO bm.semana_videos (semana, orden, video_id, url, vistas, intencion, instagram, estado) "
                       "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                       (sem, orden, v["video_id"], v["url"], v["vistas"], v.get("intencion"), ig,
                        "descartado" if ig == "en_instagram" else "pendiente"))
        elegidos.append(c["producto"])
    from trabajador import cola
    cola.encolar(db, "semana_preparar", {}, clave=f"semana_preparar:elegir:{sem}:{int(time.time())}")
    return {"semana": sem, "elegidos": elegidos,
            "nota": "Listo. Ahora reviso Instagram video por video, valido el proveedor y publico los productos en la "
                    "tienda; sus reels entran al final de la cola (11:30 a. m. y 5:30 p. m., lunes a sábado)."}


# ---------- PREPARAR ----------
# ---------- ADUANA (17-dic): ningún video entra ni se publica sin mirarlo contra el producto ----------
ADUANA_V = 1  # si cambian las reglas de la aduana, se sube y se vuelven a mirar todos


def _json(x):
    if isinstance(x, dict):
        return x
    try:
        return json.loads(x or "{}") or {}
    except Exception:
        return {}


def pasa_aduana(db, sem, orden, vid, url, cache=None):
    """True / False / None (no se pudo mirar). Guarda el veredicto en certificado.aduana; si no pasa, el video queda
    descartado (estado='descartado', instagram='aduana') y nunca se publica."""
    from trabajador import aduana
    cache = {} if cache is None else cache
    fila = db.execute("SELECT certificado FROM bm.semana_videos WHERE semana=%s AND video_id=%s", (sem, vid)).fetchone()
    cert = _json(fila[0]) if fila else {}
    prev = cert.get("aduana") or {}
    if prev.get("pasa") is not None and prev.get("v") == ADUANA_V:
        return prev["pasa"]
    if (sem, orden) not in cache:
        p = db.execute("SELECT producto, datos FROM bm.semana_productos WHERE semana=%s AND orden=%s", (sem, orden)).fetchone()
        datos = _json(p[1]) if p else {}
        cache[(sem, orden)] = ((p[0] if p else "") or "", datos.get("rasgos") or "", aduana.referencia_de(datos))
    producto, rasgos, ref = cache[(sem, orden)]
    r = aduana.revisar(url, ref, producto, rasgos)
    if r.get("pasa") is None:
        print(f"  aduana: no pude mirar {url} ({r.get('motivo')})", flush=True)
        return None
    r["v"] = ADUANA_V
    cert["aduana"] = r
    if r["pasa"]:
        db.execute("UPDATE bm.semana_videos SET certificado=%s WHERE semana=%s AND video_id=%s",
                   (json.dumps(cert, ensure_ascii=False), sem, vid))
    else:
        db.execute("UPDATE bm.semana_videos SET certificado=%s, estado='descartado', instagram='aduana' "
                   "WHERE semana=%s AND video_id=%s", (json.dumps(cert, ensure_ascii=False), sem, vid))
        RECHAZOS.append((producto, url, r.get("por_que"), r.get("motivo")))
    print(f"  aduana {'✅' if r['pasa'] else '❌'} {producto} · {url} · {r.get('por_que')} ({r.get('motivo')})", flush=True)
    return r["pasa"]


RECHAZOS = []


def texto_rechazos(rs):
    return "\n".join(f"❌ {p}: {pq} — {m}\n{u}" for p, u, pq, m in rs)


def aduana_cola():
    """Revisa con la aduana todos los videos que esperan publicarse y que todavía no tienen veredicto (los de antes del
    17-dic y los nuevos). Avisa por Telegram solo si descarta alguno."""
    db = conectar()
    filas = db.execute("SELECT semana, orden, video_id, url FROM bm.semana_videos WHERE estado='pendiente' "
                       "AND coalesce(instagram, '') <> 'aduana' ORDER BY semana, orden, vistas DESC").fetchall()
    RECHAZOS.clear()
    cache, ok, sin = {}, 0, 0
    for sem, orden, vid, url in filas:
        if not queda_tiempo():
            break
        r = pasa_aduana(db, sem, orden, vid, url, cache)
        ok += r is True
        sin += r is None
    if RECHAZOS:
        avisar(f"🛃 Aduana de videos: descarté {len(RECHAZOS)} que no debían publicarse (otro modelo, combos o "
               f"negocios). Quedan {ok} buenos revisados.\n\n" + texto_rechazos(RECHAZOS)[:3500])
    return {"nota": f"aduana: {len(filas)} por revisar · {ok} pasan · {len(RECHAZOS)} descartados · {sin} sin poder mirar"}


def revisar_instagram(db, sem, orden, maximo=4):
    """Revisa hasta `maximo` videos pendientes de revisar (es la parte lenta: ~1-2 min por video)."""
    import tiktok
    filas = db.execute("SELECT video_id, url FROM bm.semana_videos WHERE semana=%s AND orden=%s AND instagram IS NULL "
                       "ORDER BY coalesce(intencion, 3) DESC, vistas DESC LIMIT %s", (sem, orden, maximo)).fetchall()
    libres = db.execute("SELECT count(*) FROM bm.semana_videos WHERE semana=%s AND orden=%s AND instagram='libre'",
                        (sem, orden)).fetchone()[0]
    try:
        producto = (db.execute("SELECT producto FROM bm.semana_productos WHERE semana=%s AND orden=%s", (sem, orden)).fetchone()
                    or [""])[0] or ""
    except Exception:
        producto = ""
    cache = {}
    for vid, url in filas:
        if libres >= VIDEOS_PRODUCTO:
            db.execute("UPDATE bm.semana_videos SET instagram='sobra', estado='sobra' WHERE semana=%s AND video_id=%s", (sem, vid))
            continue
        # 17-dic (Luis): primero la aduana (mismo modelo, sin combos, sin negocios); así no se gasta Apify en videos malos
        if pasa_aduana(db, sem, orden, vid, url, cache) is not True:
            continue  # descartado, o no se pudo mirar (se reintenta en la próxima vuelta)
        r = en_instagram(url, "", producto)
        cert = CERTS.get(url)
        if not cert:
            continue  # no se pudo revisar: se intenta en la próxima vuelta
        estado = cert["estado"]  # libre / en_instagram / dudoso / sin_certificar
        previo = db.execute("SELECT certificado FROM bm.semana_videos WHERE semana=%s AND video_id=%s", (sem, vid)).fetchone()
        previo = _json(previo[0]) if previo else {}
        if previo.get("aduana"):
            cert = {**cert, "aduana": previo["aduana"]}
        db.execute("UPDATE bm.semana_videos SET instagram=%s, estado=%s, certificado=%s WHERE semana=%s AND video_id=%s",
                   (estado, "pendiente" if r == "libre" else "descartado", json.dumps(cert, ensure_ascii=False), sem, vid))
        libres += r == "libre"
    return depurar_dudosos(db, sem, orden, libres)


def depurar_dudosos(db, sem, orden, libres=None):
    """16-dic (Luis): todos los videos de un producto quedaban "dudosos" por las MISMAS publicaciones de Instagram. Si
    una publicación sale "parecida" en 2 o más videos DISTINTOS del mismo producto, es el mismo PRODUCTO, no el mismo
    video (un reel no puede ser 5 videos distintos): no cuenta como dudosa. Un video que queda sin dudosos y cumple la
    certificación (2 métodos, cuadros comparados, sin pruebas y reels revisados o creador sin Instagram) pasa a libre."""
    filas = db.execute("SELECT video_id, certificado FROM bm.semana_videos WHERE semana=%s AND orden=%s AND "
                       "instagram='dudoso' AND certificado IS NOT NULL", (sem, orden)).fetchall()
    cuenta = {}
    for _, c in filas:
        c = c if isinstance(c, dict) else json.loads(c or "{}")
        for l in set(c.get("dudosos") or []):
            cuenta[l] = cuenta.get(l, 0) + 1
    for vid, c in filas:
        c = c if isinstance(c, dict) else json.loads(c or "{}")
        quedan = [l for l in c.get("dudosos") or [] if cuenta.get(l, 0) < 2]
        if quedan == (c.get("dudosos") or []):
            continue
        c["dudosos_mismo_producto"] = [l for l in c.get("dudosos") or [] if cuenta.get(l, 0) >= 2]
        c["dudosos"] = quedan
        ok = (not quedan and not c.get("pruebas") and int(c.get("metodos_ok") or 0) >= 2 and int(c.get("cuadros") or 0) > 0
              and (int(c.get("reels_dentro_ig") or 0) > 0 or c.get("cuenta") == "sin Instagram"))
        if ok:
            c["base"] = (c.get("base") or "certificado") + "; lo 'parecido' era el mismo producto en varios videos, no este video"
        db.execute("UPDATE bm.semana_videos SET instagram=%s, estado=%s, certificado=%s WHERE semana=%s AND video_id=%s",
                   ("libre" if ok else "dudoso", "pendiente" if ok else "descartado", json.dumps(c, ensure_ascii=False), sem, vid))
    return db.execute("SELECT count(*) FROM bm.semana_videos WHERE semana=%s AND orden=%s AND instagram='libre'",
                      (sem, orden)).fetchone()[0]


def rellenar(db, sem, orden, datos, vistos):
    import ia
    # referencia: la foto del proveedor (el producto limpio); si no hay, la portada del primer video
    ancla = (datos.get("videos") or [{}])[0]
    prov = (datos.get("proveedor") or {}).get("img")
    img = ia.bajar_imagen(prov or ancla.get("cover")) if (prov or ancla.get("cover")) else None
    nuevos = mas_videos(datos, img, vistos, faltan=VIDEOS_PRODUCTO + 3 - len(vistos)) if img else []
    for v in nuevos:
        r = intencion(comentarios(v))
        db.execute("INSERT INTO bm.semana_videos (semana, orden, video_id, url, vistas, intencion) VALUES (%s,%s,%s,%s,%s,%s) "
                   "ON CONFLICT DO NOTHING", (sem, orden, v["video_id"], url_de(v), int(v.get("play_count") or 0), r["pide"]))
    datos["rellenado"] = True
    db.execute("UPDATE bm.semana_productos SET datos=%s WHERE semana=%s AND orden=%s", (json.dumps(datos, ensure_ascii=False), sem, orden))
    print(f"  {datos.get('producto')}: {len(nuevos)} videos más del mismo modelo", flush=True)
    return len(nuevos)


def candidato_de(video_ids):
    from trabajador import n8n_tablas
    with n8n_tablas.conectar() as db:
        fs = n8n_tablas.filas(db, "Candidatos supervisor", "fecha >= to_char(now() - interval '10 days', 'YYYY-MM-DD')", limite=300)
    for f in fs:
        if any(i in str(f.get("video") or "") for i in video_ids):
            return f
    return None


def link_publicado(video_ids):
    from trabajador import n8n_tablas
    with n8n_tablas.conectar() as db:
        fs = n8n_tablas.filas(db, "Productos publicados", '"createdAt" > now() - interval \'10 days\'', limite=300)
    for f in fs:
        if any(i in str(f.get("video") or "") for i in video_ids) and str(f.get("link_tienda") or "").startswith("http"):
            return f["link_tienda"]
    return None


def aprobar(cid):
    """Luis ya eligió el producto: se aprueba igual que con el botón del panel."""
    import requests
    clave = os.environ.get("HG_CLAVE", "")
    if not clave:
        return False
    try:
        return requests.get(f"http://n8n:5678/webhook/hogariva-decidir-{clave}", params={"id": int(cid), "a": "aprobar", "v": 0},
                            timeout=180).ok
    except Exception:
        return False


def preparar():
    notas = []
    db = conectar()
    for (sem,) in db.execute("SELECT DISTINCT semana FROM bm.semana_productos WHERE estado <> 'listo' ORDER BY 1").fetchall():
        notas.append(preparar_semana(sem))
    return {"nota": " | ".join(n for n in notas if n) or "nada que preparar"}


def preparar_semana(sem):
    from trabajador import cola
    db = conectar()
    prods = db.execute("SELECT orden, producto, datos, link, candidato_id, estado FROM bm.semana_productos WHERE semana=%s "
                       "AND estado <> 'listo' ORDER BY orden", (sem,)).fetchall()
    notas = []
    for orden, producto, datos, link, cid, estado in prods:
        ids = [r[0] for r in db.execute("SELECT video_id FROM bm.semana_videos WHERE semana=%s AND orden=%s", (sem, orden)).fetchall()]
        # a0) si el producto tiene menos de 6 videos, se buscan más del mismo modelo (una vez)
        if len(ids) < VIDEOS_PRODUCTO and not (datos or {}).get("rellenado"):
            rellenar(db, sem, orden, datos or {}, set(ids))
            ids = [r[0] for r in db.execute("SELECT video_id FROM bm.semana_videos WHERE semana=%s AND orden=%s",
                                            (sem, orden)).fetchall()]
        # a) Instagram, video por video
        libres = revisar_instagram(db, sem, orden)
        # b) validar el producto con su mejor video libre (una sola vez)
        mejor = db.execute("SELECT url FROM bm.semana_videos WHERE semana=%s AND orden=%s AND estado='pendiente' "
                           "ORDER BY instagram='libre' DESC, coalesce(intencion, 3) DESC, vistas DESC LIMIT 1", (sem, orden)).fetchone()
        if estado == "preparando" and mejor:
            # 15-dic: se publica con el MISMO proveedor de la tarjeta (el que encontraron los ojos), no uno nuevo
            pv = (datos or {}).get("proveedor") or {}
            vid = (re.search(r"/video/(\d+)", mejor[0]) or [None, ""])[1]
            pid = pv.get("pid") or (re.search(r"/item/(\d+)", str(pv.get("link") or "")) or [None, None])[1]
            info = ({vid: {"ae_pid": pid, "ae_img": pv.get("img"), "ae_nombre": pv.get("nombre"),
                           "ae_sku": pv.get("sku")}} if pv.get("encontrado") and pid and vid else {})
            cola.encolar(db, "validar_links", {"links": mejor[0], "publicar": "si", "origen": "manual", "semana": "si",
                                               **({"busqueda_info": json.dumps(info)} if info else {})},
                         clave=f"semana:validar:{sem}:{orden}")
            db.execute("UPDATE bm.semana_productos SET estado='validando' WHERE semana=%s AND orden=%s", (sem, orden))
            notas.append(f"{producto}: validando proveedor")
            continue
        # c) aprobado → en la tienda → guardar link
        if not cid:
            f = candidato_de(ids)
            if f:
                cid = int(f["id"])
                db.execute("UPDATE bm.semana_productos SET candidato_id=%s WHERE semana=%s AND orden=%s", (cid, sem, orden))
                est = str(f.get("estado") or "").upper()
                if est == "PENDIENTE":
                    ok = aprobar(cid)
                    notas.append(f"{producto}: aprobado (lo elegiste tú) {'✓' if ok else '— no pude, apruébalo en Revisar'}")
                elif est == "RECHAZADO":
                    db.execute("UPDATE bm.semana_productos SET estado='sin_proveedor', nota=%s WHERE semana=%s AND orden=%s",
                               (str(f.get("motivo_ia") or "")[:300], sem, orden))
                    avisar(f"⚠️ {producto}: la validación no encontró cómo venderlo en Colombia "
                           f"({str(f.get('motivo_ia') or '')[:200]}). Elige otro de la lista: dile a Hermes 'cambiar {orden} por N'.")
                    continue
        if not link:
            link = link_publicado(ids)
            if link:
                db.execute("UPDATE bm.semana_productos SET link=%s WHERE semana=%s AND orden=%s", (link, sem, orden))
        if link and libres >= 1:
            pend = db.execute("SELECT count(*) FROM bm.semana_videos WHERE semana=%s AND orden=%s AND instagram IS NULL",
                              (sem, orden)).fetchone()[0]
            if libres >= VIDEOS_PRODUCTO or pend == 0:
                db.execute("UPDATE bm.semana_productos SET estado='listo' WHERE semana=%s AND orden=%s", (sem, orden))
                avisar(f"✅ {producto} listo para la semana: en la tienda ({link}) y con {libres} videos que no están en "
                       "Instagram. Los reels salen solos (11:30 a. m. y 5:30 p. m., lunes a sábado).")
        notas.append(f"{producto}: {libres} videos libres · {'en tienda' if link else 'esperando tienda'}")
    return " | ".join(notas)


# ---------- PUBLICAR ----------
def franja(h=None):
    """0 = producto 1 (mañana), 1 = producto 2 (tarde). None fuera de franja o domingo."""
    t = ahora_co()
    if t.weekday() == 6:
        return None
    h = t.hour if h is None else h
    for i, hp in enumerate(HORAS_PUBLICAR):
        if hp <= h < hp + 3:
            return i
    return None


SQL_COLA = ("SELECT v.semana, v.orden, v.video_id, v.url, p.producto, p.link FROM bm.semana_videos v "
            "JOIN bm.semana_productos p ON p.semana = v.semana AND p.orden = v.orden "
            "WHERE v.estado = 'pendiente' AND v.instagram = 'libre' AND p.link IS NOT NULL "
            "ORDER BY v.semana, v.orden, coalesce(v.intencion, 3) DESC, v.vistas DESC")


def ordenar_cola(pendientes, ultimo=None):
    """16-dic (Luis): se publican TODOS los videos válidos (4, 7 o 9), en una cola continua: primero las semanas más
    viejas; dentro de la semana se alternan los productos y, si uno se acaba, el otro sigue. ultimo = (semana, orden) del
    último reel publicado, para seguir la alternancia. Devuelve la lista en el orden en que van a salir."""
    por = {}
    for f in pendientes:
        por.setdefault((f[0], f[1]), []).append(f)
    out, ult = [], ultimo
    while por:
        sem = min(k[0] for k in por)
        grupos = sorted(k for k in por if k[0] == sem)
        k = next((g for g in grupos if g != ult), grupos[0])
        out.append(por[k].pop(0))
        if not por[k]:
            del por[k]
        ult = k
    return out


def _ultimo_publicado(db):
    r = db.execute("SELECT semana, orden FROM bm.semana_videos WHERE franja IS NOT NULL ORDER BY publicado DESC NULLS LAST "
                   "LIMIT 1").fetchone()
    return (r[0], r[1]) if r else None


def espacios(desde=None, n=30):
    """Los próximos n espacios de publicación (lunes a sábado, 11:30 a. m. y 5:30 p. m., hora Colombia)."""
    t = desde or ahora_co()
    out, d = [], t.replace(minute=0, second=0, microsecond=0)
    while len(out) < n:
        if d.weekday() != 6:
            for i, h in enumerate(HORAS_PUBLICAR):
                slot = d.replace(hour=h, minute=30)
                if slot >= t - dt.timedelta(minutes=30):
                    out.append((slot, i))
        d = (d + dt.timedelta(days=1)).replace(hour=0)
    return out[:n]


def programa(db, n=30):
    """Calendario para el panel: lo ya publicado (con fecha y hora) + lo que viene, espacio por espacio."""
    hechos = [{"fecha": str(f[0])[:16], "producto": f[1], "video": f[2], "estado": f[3], "orden": f[4], "semana": f[5]}
              for f in db.execute("SELECT to_char(v.publicado AT TIME ZONE 'America/Bogota', 'YYYY-MM-DD HH24:MI'), p.producto, "
                                  "v.url, v.estado, v.orden, v.semana "
                                  "FROM bm.semana_videos v JOIN bm.semana_productos p ON p.semana=v.semana AND p.orden=v.orden "
                                  "WHERE v.franja IS NOT NULL ORDER BY v.publicado DESC LIMIT 20").fetchall()]
    cola_ = ordenar_cola(db.execute(SQL_COLA).fetchall(), _ultimo_publicado(db))
    hoy = f"{ahora_co():%Y-%m-%d}"
    usados = {str(f[0]) for f in db.execute("SELECT franja FROM bm.semana_videos WHERE franja LIKE %s", (hoy + ":%",)).fetchall()}
    vienen = []
    for (slot, i), f in zip([e for e in espacios(n=n + 2) if f"{e[0]:%Y-%m-%d}:{e[1]}" not in usados], cola_):
        vienen.append({"fecha": f"{slot:%Y-%m-%d %H:%M}", "producto": f[4], "video": f[3], "estado": "programado",
                       "orden": f[1], "semana": f[0]})
    return {"publicados": list(reversed(hechos)), "programados": vienen[:n], "en_cola": len(cola_)}


def publicar(forzar_franja=None):
    i = forzar_franja if forzar_franja is not None else franja()
    if i is None:
        return {"nota": "domingo o fuera de horario: no se publica"}
    db = conectar()
    marca = f"{ahora_co():%Y-%m-%d}:{i}"
    if db.execute("SELECT 1 FROM bm.semana_videos WHERE franja=%s", (marca,)).fetchone():
        return {"nota": "esta franja ya tiene su reel"}  # nunca 2 reels en la misma franja
    cola_ = ordenar_cola(db.execute(SQL_COLA).fetchall(), _ultimo_publicado(db))
    if not cola_:
        avisar("⚠️ Ya no quedan videos certificados en la cola de publicación. Si hay una lista de productos esperando, "
               "elige 2 para llenarla; si quieres llenar antes, mándale a Hermes un video tuyo (Flow).")
        return {"nota": "cola vacía: sin videos certificados"}
    # 17-dic (Luis): el reel que sale tiene que pasar la aduana (mismo modelo, sin combos, sin negocios)
    RECHAZOS.clear()
    elegido, cache = None, {}
    for f in cola_[:6]:
        if pasa_aduana(db, f[0], f[1], f[2], f[3], cache) is True:
            elegido = f
            break
    if RECHAZOS:
        avisar(f"🛃 Aduana: no publiqué {len(RECHAZOS)} video(s) porque no muestran bien el producto:\n\n"
               + texto_rechazos(RECHAZOS)[:3500])
    if not elegido:
        avisar("⚠️ Ningún video de la cola pasó la aduana en esta franja (o no pude mirarlos). No publiqué nada para no "
               "mostrar un producto equivocado.")
        return {"nota": "ningún video pasó la aduana"}
    sem, orden, vid, url, producto, link = elegido
    from trabajador import cola
    cola.encolar(db, "preparar_video", {"video": url, "link": link, "producto": producto, "inmediato": True},
                 clave=f"semana:reel:{vid}")
    db.execute("UPDATE bm.semana_videos SET estado='en_cola', publicado=now(), franja=%s WHERE semana=%s AND video_id=%s",
               (marca, sem, vid))
    return {"nota": f"reel de {producto} en preparación ({url}) · quedan {len(cola_) - 1} en la cola"}


# ---------- VIGILAR LA COLA (cada 6 horas) ----------
def vigilar(forzar=False):
    """16-dic (Luis): "estar adelantados una semana y así no perder la cola". No gasta IA ni Apify: solo cuenta.
    - Cola con UMBRAL_COLA o más videos certificados: nada.
    - Productos elegidos todavía en revisión: se espera (van a sumar videos).
    - Lista esperando elección de Luis: no se busca otra; se le recuerda una vez al día.
    - Si no: chequeo de las piezas y, si pasa, búsqueda (máximo 1 al día, entre 6 a. m. y 6 p. m. para que la lista
      llegue de día)."""
    from trabajador import cola
    db = conectar()
    n = len(db.execute(SQL_COLA).fetchall())
    t = ahora_co()
    dias = round(n / 2, 1)
    if pausada(db) and not forzar:
        if n < 4 and 7 <= t.hour < 21 and marcar(db, f"aviso_pausa:{t:%Y-%m-%d}"):
            avisar(f"⏸️ La búsqueda automática está pausada y quedan {n} videos en la cola (≈{dias} días). Cuando quieras, "
                   "dile a Hermes 'activa la búsqueda automática'.")
        return {"nota": f"búsqueda automática pausada · cola con {n} videos", "cola": n}
    if n >= UMBRAL_COLA and not forzar:
        return {"nota": f"cola con {n} videos (≈{dias} días de reels): no hace falta buscar", "cola": n}
    revisando = db.execute("SELECT count(*) FROM bm.semana_productos WHERE estado NOT IN ('listo', 'sin_proveedor')").fetchone()[0]
    if revisando and not forzar:
        return {"nota": f"cola con {n} videos; {revisando} producto(s) elegidos todavía en revisión: espero sus videos", "cola": n}
    pend = lote_pendiente(db)
    if pend:
        viejo = db.execute("SELECT min(creado) < now() - interval '20 hours' FROM bm.semana_candidatos WHERE semana=%s",
                           (pend,)).fetchone()[0]
        if viejo and 7 <= t.hour < 21 and marcar(db, f"recordar:{t:%Y-%m-%d}"):
            avisar(f"📋 Quedan {n} videos en la cola (≈{dias} días de reels). Tienes una lista de productos esperando: "
                   "elige 2 (por ejemplo \"elegir 1 y 3\") para que no se corte la cola.")
        return {"nota": f"cola con {n} videos; esperando que Luis elija de la lista {pend}", "cola": n}
    if db.execute("SELECT 1 FROM tareas WHERE tipo IN ('semana_proponer', 'semana_chequeo') AND "
                  "estado IN ('pendiente', 'en_espera', 'en_curso') LIMIT 1").fetchone():
        return {"nota": f"cola con {n} videos; ya hay una búsqueda en marcha", "cola": n}
    if not forzar and not 6 <= t.hour < 18:
        return {"nota": f"cola con {n} videos; busco en horario de día (6 a. m. a 6 p. m.)", "cola": n}
    if not marcar(db, f"busqueda:{t:%Y-%m-%d}") and not forzar:
        return {"nota": f"cola con {n} videos; hoy ya se buscó (máximo 1 búsqueda al día)", "cola": n}
    avisar(f"📉 Quedan {n} videos en la cola (≈{dias} días de reels). Empiezo a buscar productos nuevos para ir una "
           "semana adelantados. Primero pruebo que todo funcione.")
    cola.encolar(db, "semana_chequeo", {"forzar": True, "luego_buscar": True}, clave=f"semana_chequeo:cola:{t:%Y%m%d%H%M}")
    return {"nota": f"cola con {n} videos: chequeo y búsqueda en marcha", "cola": n}


# ---------- CHEQUEO PREVIO (antes de cada búsqueda) ----------
BLOQUEAN = ("TikTok (ScrapeCreators)", "AliExpress", "Instagram (cuenta de búsqueda)")  # sin estas no sirve buscar


def chequeo(forzar=False, luego_buscar=False):
    """15-dic (Luis): "imagínate esperar una semana y que no se validen por algún problema". Antes de cada búsqueda se
    prueba cada pieza; si falla una de las que la bloquean, no se gasta en buscar y Luis lo sabe de una."""
    pruebas = {}
    try:  # TikTok (ScrapeCreators): 1 búsqueda real
        from trabajador import video_del_producto as vdp
        antes = REPUESTO["usado"]
        vs = buscar("organizador de cocina")
        quedan = vdp.DETALLE.get("créditos que quedan")
        por_apify = REPUESTO["usado"] > antes
        # 16-dic: con el repuesto de Apify, pocos créditos ya no frenan la búsqueda (solo se avisa)
        pruebas["TikTok (ScrapeCreators)"] = (bool(vs), f"{len(vs)} videos" + (
            f" por el REPUESTO de Apify ({vdp.FALLA.get('ultima') or 'ScrapeCreators no respondió'})" if por_apify else
            f" · {quedan if quedan is not None else '?'} créditos"
            + (" (recarga pronto: la lista usa unos 100; mientras tanto sigue el repuesto de Apify)"
               if quedan is not None and quedan < 150 else "")))
    except Exception as e:
        pruebas["TikTok (ScrapeCreators)"] = (False, str(e)[:80])
    try:  # AliExpress: token vigente y búsqueda para Colombia
        import aliexpress
        lista, _ = aliexpress.buscar_texto("organizador de cocina", "CO", 5)
        pruebas["AliExpress"] = (bool(lista), f"{len(lista)} productos" if lista else "no respondió (¿token vencido? corre ae_autorizar.sh)")
    except Exception as e:
        pruebas["AliExpress"] = (False, str(e)[:80])
    try:  # IA de visión (Gemini)
        import ia
        o = ia.limpiar_json(next((r for r in (ia._gemini(m, [{"text": 'Responde SOLO JSON {"ok": true}'}]) for m in ia.GEMINI_VISION) if r), None))
        pruebas["IA (Gemini)"] = (bool(o), "responde" if o else "no respondió (cupo o llave)")
    except Exception as e:
        pruebas["IA (Gemini)"] = (False, str(e)[:80])
    try:  # cuenta de búsqueda de Instagram
        import ig_busqueda
        ig_busqueda.ESTADO["nota"] = ""
        r = ig_busqueda.buscar(["organizador de cocina"], [], por_consulta=5)
        nota = ig_busqueda.ESTADO.get("nota") or ""
        # 15-dic: "0 reels" contaba como bien; ahora tiene que traer reels de verdad
        pruebas["Instagram (cuenta de búsqueda)"] = (bool(r), nota[:90] + ("" if r else " (no encuentra nada: revisar)"))
    except Exception as e:
        pruebas["Instagram (cuenta de búsqueda)"] = (False, str(e)[:80])
    try:  # publicación (Zernio)
        sys.path.insert(0, str(RAIZ / "contenido"))
        import zernio
        cs = zernio.cuentas()
        pruebas["Publicación (Zernio)"] = (bool(cs.get("instagram")), "Instagram" + (" + TikTok" if cs.get("tiktok") else " (TikTok sin conectar)"))
    except Exception as e:
        pruebas["Publicación (Zernio)"] = (False, str(e)[:80])
    malas = [k for k, (ok, _) in pruebas.items() if not ok]
    graves = [k for k in malas if k in BLOQUEAN]
    ls = ["🧪 Chequeo antes de buscar productos:"] + [f"{'✅' if ok else '❌'} {k}: {d}" for k, (ok, d) in pruebas.items()]
    if graves:
        ls.append("⚠️ No busco hasta que se arregle lo marcado con ❌ (mañana lo intento otra vez). Mándale esta captura a Claude.")
    elif luego_buscar:
        ls.append("Todo listo: empiezo la búsqueda; la lista te llega en unas horas." +
                  (" (Lo marcado con ❌ no frena la búsqueda, pero hay que revisarlo.)" if malas else ""))
    else:
        ls.append("Todo listo." if not malas else "⚠️ Hay que arreglar lo marcado con ❌. Mándale esta captura a Claude.")
    avisar("\n".join(ls))
    if luego_buscar and not graves:
        from trabajador import cola
        cola.encolar(conectar(), "semana_proponer", {"forzar": True, "motivo": "la cola bajó"},
                     clave=f"semana_proponer:cola:{ahora_co():%Y%m%d%H%M}")
    return {"nota": "chequeo: " + ("todo bien" if not malas else "fallan " + ", ".join(malas)), "pruebas": {k: list(v) for k, v in pruebas.items()}}


# ---------- estado (Hermes y panel) ----------
def _cert_texto(cert):
    try:
        return texto_certificado(cert) if cert else None
    except Exception:
        return None


def _resumen_cand(numero, d):
    d = d or {}
    pv = d.get("proveedor") or {}
    prov = {k: pv.get(k) for k in ("encontrado", "motivo", "link", "costo", "envio", "dias", "venta", "gana", "venta2",
                                   "gana2", "stock", "pedidos", "por_que")} | {"respaldo": len(pv.get("respaldo") or [])}
    return dict(numero=numero, **{k: d.get(k) for k in ("producto", "puntaje", "intencion", "quejas", "pasa", "motivos",
                                                        "problema", "novedad", "valor", "icp", "facil", "razones",
                                                        "veredicto", "ganadores", "rasgos", "libres", "foto")},
                shop=d.get("shop"), proveedor=prov, videos=len(d.get("videos") or []),
                links=[{"url": v.get("url"), "vistas": v.get("vistas"), "intencion": v.get("intencion"),
                        "instagram": v.get("instagram"),
                        "certificado": _cert_texto(v.get("cert"))}
                       for v in (d.get("videos") or [])[:12]])


def estado():
    """16-dic: la lista que espera elección (si hay) y los productos de TODAS las tandas activas, en orden de cola."""
    db = conectar()
    pend = lote_pendiente(db)
    cands = [_resumen_cand(r[0], r[1]) for r in db.execute(
        "SELECT numero, datos FROM bm.semana_candidatos WHERE semana=%s ORDER BY numero", (pend,)).fetchall()] if pend else []
    lotes = lotes_activos(db)
    prods = []
    for sem in lotes:
        for orden, producto, link, estado_p, datos in db.execute(
                "SELECT orden, producto, link, estado, datos FROM bm.semana_productos WHERE semana=%s ORDER BY orden",
                (sem,)).fetchall():
            vs = db.execute("SELECT estado, instagram, count(*) FROM bm.semana_videos WHERE semana=%s AND orden=%s "
                            "GROUP BY 1, 2", (sem, orden)).fetchall()
            det = [{"url": u, "vistas": vi, "intencion": it, "instagram": ig, "estado": e,
                    "publicado": pu,
                    "certificado": c if isinstance(c, dict) else (json.loads(c) if c else None)}
                   for u, vi, it, ig, e, pu, c in db.execute(
                       "SELECT url, vistas, intencion, instagram, estado, to_char(publicado AT TIME ZONE 'America/Bogota', "
                       "'YYYY-MM-DD HH24:MI'), certificado FROM bm.semana_videos "
                       "WHERE semana=%s AND orden=%s ORDER BY instagram='libre' DESC, vistas DESC NULLS LAST", (sem, orden)).fetchall()]
            prods.append({"semana": sem, "orden": orden, "producto": producto, "link": link, "estado": estado_p,
                          "videos": {f"{e}/{ig or 'sin revisar'}": n for e, ig, n in vs}, "detalle": det,
                          "candidato": _resumen_cand(None, datos) if isinstance(datos, dict) else None})
    try:
        prog = programa(db)
    except Exception as e:
        prog = {"error": str(e)[:120]}
    return {"semana": pend or (lotes[-1] if lotes else semana_de()), "lista_pendiente": pend, "lotes": lotes,
            "propuestos": cands, "elegidos": prods, "programa": prog, "umbral_cola": UMBRAL_COLA}


def main():
    modo = os.environ.get("MODO") or os.environ.get("TIPO_TAREA", "").replace("semana_", "")
    d = json.loads(os.environ.get("TAREA_DATOS") or "{}")
    if modo == "proponer":
        r = proponer(forzar=bool(d.get("forzar")))
    elif modo == "preparar":
        r = preparar()
    elif modo == "publicar":
        r = publicar()
    elif modo == "chequeo":
        r = chequeo(forzar=bool(d.get("forzar")), luego_buscar=bool(d.get("luego_buscar")))
    elif modo == "aduana":
        r = aduana_cola()
    elif modo == "vigilar":
        r = vigilar(forzar=bool(d.get("forzar")))
    else:
        r = estado()
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
