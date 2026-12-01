"""Cadenas de inteligencia artificial con planes B y C.

Texto:  varios modelos de Gemini (cada uno con su propio cupo diario) -> Groq -> None
Fotos:  varios modelos de Gemini/Gemma con visión -> Groq visión -> CLIP local (nunca se acaba)
"""
import base64
import io
import json
import os
import re
import time

import requests

GEMINI_KEY = os.environ.get("GEMINI_KEY", "")
GROQ_KEY = os.environ.get("GROQ_KEY", "")

# Cada modelo de Google tiene su propio cupo diario gratis: si uno se acaba, pasamos al siguiente.
GEMINI_TEXTO = [
    "gemini-flash-lite-latest",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
    "gemma-4-26b-a4b-it",
    "gemma-4-31b-it",
    "gemini-flash-latest",
]
GEMINI_VISION = [
    "gemini-flash-lite-latest",
    "gemma-4-26b-a4b-it",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
    "gemma-4-31b-it",
]
GROQ_TEXTO = ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "llama-3.1-8b-instant"]
GROQ_VISION = ["meta-llama/llama-4-scout-17b-16e-instruct"]

_agotados = set()  # modelos sin cupo hoy (para no insistir)
REGISTRO = {"texto": {}, "fotos": {}}  # qué motor respondió (para el vigilante)


def _anotar(tipo, quien):
    REGISTRO[tipo][quien] = REGISTRO[tipo].get(quien, 0) + 1


def limpiar_json(t):
    t = re.sub(r"```json|```", "", str(t or "")).strip()
    try:
        return json.loads(t)
    except Exception:
        m = re.search(r"(\{.*\}|\[.*\])", t, re.S)
        if m:
            try:
                return json.loads(m.group(1))
            except Exception:
                return None
    return None


def _gemini(modelo, partes, json_mode=True, timeout=60):
    if not GEMINI_KEY or modelo in _agotados:
        return None
    cfg = {"response_mime_type": "application/json"} if json_mode and not modelo.startswith("gemma") else {}
    body = {"contents": [{"parts": partes}]}
    if cfg:
        body["generationConfig"] = cfg
    for intento in range(2):
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
                headers={"x-goog-api-key": GEMINI_KEY},
                json=body,
                timeout=timeout,
            )
        except Exception:
            time.sleep(3)
            continue
        if r.status_code == 429:
            _agotados.add(modelo)
            return None
        if r.status_code in (500, 502, 503, 504):
            time.sleep(4 + intento * 4)
            continue
        if r.status_code != 200:
            return None
        try:
            ps = r.json()["candidates"][0]["content"]["parts"]
            return " ".join(p.get("text", "") for p in ps if not p.get("thought"))
        except Exception:
            return None
    return None


def _groq(modelo, contenido, json_mode=True, timeout=60):
    if not GROQ_KEY or modelo in _agotados:
        return None
    body = {"model": modelo, "messages": [{"role": "user", "content": contenido}]}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    try:
        r = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": "Bearer " + GROQ_KEY},
            json=body,
            timeout=timeout,
        )
    except Exception:
        return None
    if r.status_code == 429:
        _agotados.add(modelo)
        return None
    if r.status_code != 200:
        return None
    try:
        return r.json()["choices"][0]["message"]["content"]
    except Exception:
        return None


def texto(prompt, json_mode=True):
    """Devuelve el JSON (o texto) de la primera IA que responda."""
    for m in GEMINI_TEXTO:
        t = _gemini(m, [{"text": prompt}], json_mode)
        if t:
            o = limpiar_json(t) if json_mode else t.strip()
            if o is not None:
                _anotar("texto", m)
                return o
    for m in GROQ_TEXTO:
        t = _groq(m, prompt, json_mode)
        if t:
            o = limpiar_json(t) if json_mode else t.strip()
            if o is not None:
                _anotar("texto", "groq:" + m)
                return o
    _anotar("texto", "ninguna")
    return None


def bajar_imagen(url):
    if str(url).startswith("data:image"):
        try:
            return base64.b64decode(url.split(",", 1)[1])
        except Exception:
            return None
    try:
        r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code == 200 and len(r.content) > 500:
            return r.content
    except Exception:
        pass
    return None


PROMPT_FOTOS = (
    "Imagen 1: foto del producto del proveedor. Imagen 2: portada de un video de TikTok. "
    'Responde SOLO este JSON: {"mismo":"igual|probable|distinto","presenta":"mujer|manos|hombre|nadie|otro","tienda":true,"casa":true}. '
    "mismo=igual si es el mismo modelo de producto (misma forma, mismo diseño, mismos detalles), aunque en el video se vea en uso, desde otro ángulo, con otra luz o más pequeño; probable si se parece pero no se distingue bien; distinto si es otro producto o la portada no lo muestra. "
    "tienda=true si parece anuncio de una tienda, marca o supermercado (logos, precios, estantes). casa=true si se ve un hogar real."
)


def comparar_fotos(img_prov, img_video):
    """Compara 2 fotos. Siempre devuelve un resultado (el último plan es CLIP local)."""
    a, b = base64.b64encode(img_prov).decode(), base64.b64encode(img_video).decode()
    partes = [
        {"text": PROMPT_FOTOS},
        {"inline_data": {"mime_type": "image/jpeg", "data": a}},
        {"inline_data": {"mime_type": "image/jpeg", "data": b}},
    ]
    for m in GEMINI_VISION:
        o = limpiar_json(_gemini(m, partes))
        if isinstance(o, dict) and o.get("mismo"):
            _anotar("fotos", m)
            o["motor"] = m
            return o
    contenido = [
        {"type": "text", "text": PROMPT_FOTOS},
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + a}},
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b}},
    ]
    for m in GROQ_VISION:
        o = limpiar_json(_groq(m, contenido))
        if isinstance(o, dict) and o.get("mismo"):
            _anotar("fotos", "groq:" + m)
            o["motor"] = "groq:" + m
            return o
    from clip_local import comparar  # plan final: sin créditos, corre aquí mismo

    o = comparar(img_prov, img_video)
    _anotar("fotos", "clip")
    return o


# ---------- Video completo (Gemini ve el video, no solo la portada) ----------
GEMINI_VIDEO = ["gemini-flash-lite-latest", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite", "gemini-flash-latest"]


def _video_parte(mp4):
    return {"inline_data": {"mime_type": "video/mp4", "data": base64.b64encode(mp4).decode()}}


def identificar_video(mp4, titulo=""):
    """Gemini mira el video y dice qué producto se vende, con palabras para buscarlo."""
    partes = [_video_parte(mp4), {"text": "Este video de TikTok vende un producto. Míralo completo. Responde SOLO JSON: "
              '{"es":"nombre corto en español (máx 6 palabras)","en":["3 búsquedas distintas en inglés para encontrarlo en AliExpress o CJ, '
              'de 2 a 5 palabras cada una"],"funcion_es":"qué hace, 3 a 6 palabras","rasgos":"forma, color, tamaño y detalles que lo distinguen"}. '
              "Texto del video: " + titulo[:300]}]
    for m in GEMINI_VIDEO:
        o = limpiar_json(_gemini(m, partes, timeout=120))
        if isinstance(o, dict) and o.get("en"):
            if isinstance(o["en"], str):
                o["en"] = [o["en"]]
            _anotar("fotos", "video:" + m)
            return o
    return None


def elegir_igual_al_video(mp4, imagenes, rasgos=""):
    """Le muestra a Gemini el video y varias fotos de proveedores; devuelve el índice de la que es EXACTAMENTE
    el mismo producto, o None. Una sola llamada para todas las fotos."""
    if not imagenes:
        return None, ""
    partes = [_video_parte(mp4), {"text": "Arriba está el video. Abajo vienen fotos numeradas de productos de proveedores. "
              "¿Cuál es EXACTAMENTE el mismo producto que se vende en el video (misma forma, diseño y detalles; el color puede variar)? "
              "Si ninguna lo es con seguridad, responde -1. Rasgos del producto: " + rasgos[:300] +
              ' Responde SOLO JSON: {"indice": número o -1, "seguridad": "alta|media|baja", "por_que": "1 frase"}'}]
    for i, img in enumerate(imagenes):
        partes += [{"text": f"Foto {i}:"}, {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(img).decode()}}]
    for m in GEMINI_VIDEO:
        o = limpiar_json(_gemini(m, partes, timeout=120))
        if isinstance(o, dict) and "indice" in o:
            _anotar("fotos", "video:" + m)
            try:
                k = int(o["indice"])
            except Exception:
                k = -1
            if 0 <= k < len(imagenes) and o.get("seguridad") in ("alta", "media"):
                return k, f"[{o.get('seguridad')}] " + o.get("por_que", "")
            return None, o.get("por_que", "")
    return None, "la IA no respondió"


# ---------- ¿Es el MISMO video? (no solo el mismo producto) ----------
PROMPT_MISMO_VIDEO = ("Las primeras imágenes son capturas de un video de TikTok. La ÚLTIMA imagen es una publicación de Instagram. "
                      "¿La publicación de Instagram es el MISMO video (o una captura de ese mismo video)? Para decir que sí debe coincidir "
                      "la ESCENA: mismo fondo, mismo lugar, misma persona o mismas manos, mismo encuadre/ángulo. Si solo es el mismo "
                      "producto en otra foto, otro fondo, foto de catálogo o de otra marca, responde que NO. "
                      'Responde SOLO JSON: {"mismo_video": true/false, "seguridad": "alta|media|baja", "por_que": "1 frase"}')


def _a_jpeg(b, lado=640):
    """Convierte cualquier imagen (webp, png, heic...) a JPG real y pequeño; None si no es imagen."""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(b)).convert("RGB")
        im.thumbnail((lado, lado))
        o = io.BytesIO()
        im.save(o, "JPEG", quality=82)
        return o.getvalue()
    except Exception:
        return None


def mismo_video(capturas, img_ig):
    """True si la imagen de Instagram es del mismo video que las capturas; False si no; None si ninguna IA respondió."""
    caps = [x for x in (_a_jpeg(c) for c in capturas if c) if x][:4]
    ig = _a_jpeg(img_ig) if img_ig else None
    if not caps or not ig:
        return None, "imagen ilegible"
    partes = [{"text": PROMPT_MISMO_VIDEO}] + [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(c).decode()}}
                                               for c in caps + [ig]]
    for m in GEMINI_VISION:
        o = limpiar_json(_gemini(m, partes))
        if isinstance(o, list) and o and isinstance(o[0], dict):
            o = o[0]
        if isinstance(o, dict) and "mismo_video" in o:
            _anotar("fotos", "ig:" + m)
            v = o.get("mismo_video")
            si = (v is True or str(v).lower() in ("true", "si", "sí")) and o.get("seguridad") in ("alta", "media")
            return si, f"[{m.split('-')[0]} {o.get('seguridad')}] {o.get('por_que', '')}"
    try:  # plan final sin créditos: CLIP, muy exigente (casi idénticas)
        from clip_local import comparar
        mejor = max(float(comparar(c, ig).get("similitud", 0)) for c in caps)
        _anotar("fotos", "ig:clip")
        return (mejor >= 0.93), f"[clip] similitud {mejor:.2f}"
    except Exception as e:
        return None, f"ninguna IA respondió ({str(e)[:60]}; agotados: {','.join(sorted(_agotados))[:80]})"
