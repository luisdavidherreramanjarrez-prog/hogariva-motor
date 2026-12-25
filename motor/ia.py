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

import presupuesto

GEMINI_KEY = os.environ.get("GEMINI_KEY", "")
GROQ_KEY = os.environ.get("GROQ_KEY", "")
ANTHROPIC_KEY = os.environ.get("ANTHROPIC_KEY", "")
OPENROUTER_KEY = os.environ.get("OPENROUTER_KEY", "")
CLAUDE_FINO = ["claude-sonnet-5-5"]      # escribir lo que lee la clienta (textos del reel): pocos tokens, máxima calidad
CLAUDE_BARATO = ["claude-haiku-5-5"]     # leer mucho (cientos de comentarios): 20 veces más barato que Sonnet
# Precios oficiales USD por millón de tokens (entrada, salida) — platform.claude.com/docs/en/about-claude/pricing, 10-dic-2026
PRECIOS = {"claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}
TOPE_MES_USD = float(os.environ.get("CLAUDE_TOPE_MES_USD", "10"))  # al llegar aquí se usan solo las IA gratis
# 15-dic: 4 → 10 USD porque Claude ahora también es "los ojos" de la búsqueda de la semana (ojos.py, ~5 USD/mes)

# Cada modelo de Google tiene su propio cupo diario gratis: si uno se acaba, pasamos al siguiente.
GEMINI_TEXTO = [
    "gemini-flash-lite-latest",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite",
    "gemma-4-26b-a4b-it",
    "gemma-4-31b-it",
    "gemini-flash-latest",
]
GEMINI_VISION = [
    "gemini-flash-lite-latest",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite",
    "gemma-4-31b-it",
    "gemma-4-26b-a4b-it",
    # 24-dic: probados con fotos ese día. Cada uno trae su propio cupo gratis (los "flash" solo 20 al día): son el repuesto
    "gemini-3-flash-preview",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-4-hydrogen",
    "gemini-helium",
]
# Groq (9-dic, docs de Groq): texto gratis con gpt-oss-120b, qwen3.8-27b y gpt-oss-20b (1.000 al día cada uno).
# Groq ya no ofrece modelos de visión: las fotos y los videos los mira Gemini.
GROQ_TEXTO = ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b", "llama-3.3-70b-versatile"]
GROQ_VISION = []

_agotados = set()  # modelos sin cupo hoy (para no insistir)
REGISTRO = {"texto": {}, "fotos": {}}  # qué motor respondió (para el vigilante)


def _anotar(tipo, quien):
    """Solo cuenta qué motor respondió. Nunca puede tumbar el trabajo (antes "texto_fino" no existía y fallaba
    DESPUÉS de pagarle a Claude, así que cada video se reintentaba y se volvía a pagar)."""
    try:
        d = REGISTRO.setdefault(tipo, {})
        d[quien] = d.get(quien, 0) + 1
    except Exception:
        pass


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


ESPERA = {}  # modelo -> hora desde la que se puede volver a usar (límite por minuto)
AGUANTE = [0]  # segundos que un trabajo largo acepta esperar a que se libere el cupo por minuto (la búsqueda usa 70)


def _limite_429(texto):
    """("dia", 0) si se acabó el cupo del día; ("minuto", segundos) si solo hay que esperar.
    23-dic: antes cualquier 429 daba al modelo por muerto en todo el proceso: a los pocos minutos de una búsqueda ya no
    quedaba IA y nada se podía comprobar."""
    t = str(texto or "")
    if re.search(r"PerDay|per day|daily", t, re.I):
        return "dia", 0
    m = re.search(r"retry(?:Delay|\s+in)[\"':\s]*([\d.]+)\s*s", t, re.I)
    return "minuto", min(90, max(5, float(m.group(1)) + 1)) if m else 30


def libre(modelo):
    """¿Se puede llamar ahora? Si le faltan pocos segundos y el trabajo aguanta, espera."""
    if modelo in _agotados:
        return False
    falta = ESPERA.get(modelo, 0) - time.time()
    if falta <= 0:
        return True
    if falta > AGUANTE[0]:
        return False
    time.sleep(falta)
    return True


def sin_vista():
    """True si hoy ya no queda ninguna IA gratis que mire fotos."""
    return (all(m in _agotados for m in GEMINI_CONFIRMA + GEMINI_VISION) or not presupuesto.puede()) and not OPENROUTER_KEY and not puede_pagar()


def puede_pagar():
    """¿Queda bolsa de pago para esta parte y Anthropic tiene saldo?"""
    return bool(ANTHROPIC_KEY) and 1 not in _SIN_SALDO and presupuesto.puede_pagar()


def buenos_agotados():
    """¿Ya no queda cupo hoy en los modelos gratis que rinden (500 al día cada uno)?"""
    return all(m in _agotados for m in ("gemini-3.1-flash-lite", "gemini-3.5-flash-lite")) or not presupuesto.puede()


def ver_pagando(prompt, fotos, max_tokens=300):
    """Claude Haiku mira las fotos con la bolsa de Luis. None si no se puede o no contesta."""
    if not puede_pagar():
        return None
    o = limpiar_json(_claude(CLAUDE_BARATO[0], prompt, timeout=120, max_tokens=max_tokens, bloques=fotos, diario=False, bolsa=True))
    if o is not None:
        _anotar("ver", "bolsa")
    return o


def turno(lista):
    """Los modelos de la lista, en cada paso el que se pueda usar antes: no se espera a uno ocupado si hay otro libre."""
    faltan = list(dict.fromkeys(lista))
    while faltan:
        m = min(faltan, key=lambda x: max(0, ESPERA.get(x, 0) - time.time()))
        faltan.remove(m)
        yield m


def _gemini(modelo, partes, json_mode=True, timeout=60):
    if not GEMINI_KEY or not modelo.startswith("gemma") and not presupuesto.puede() or not libre(modelo):
        return None
    cfg = {"response_mime_type": "application/json"} if json_mode and not modelo.startswith("gemma") else {}
    body = {"contents": [{"parts": partes}]}
    if cfg:
        body["generationConfig"] = cfg
    for intento in range(3):
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
                headers={"x-goog-api-key": GEMINI_KEY},
                json=body,
                timeout=timeout,
            )
        except requests.exceptions.Timeout:   # 24-dic: uno colgado se comía 3 minutos; sigue otro y a este se vuelve después
            ESPERA[modelo] = max(ESPERA.get(modelo, 0), time.time() + 120)
            return None
        except Exception:
            time.sleep(3)
            continue
        if r.status_code == 429:
            tipo, seg = _limite_429(r.text)
            if tipo == "dia":
                if modelo not in _agotados:
                    print(f"  (IA sin cupo hoy: {modelo})", flush=True)
                _agotados.add(modelo)
            else:
                ESPERA[modelo] = time.time() + seg
            return None
        if r.status_code in (500, 502, 503, 504):  # Google saturado: suele pasar en segundos
            if intento:  # 23-dic: insistir aquí gastaba hasta un minuto por consulta; mejor sigue otro modelo y a este se vuelve después
                print(f"  (IA {modelo} caída: error {r.status_code})", flush=True)
                ESPERA[modelo] = max(ESPERA.get(modelo, 0), time.time() + 45)
                return None
            time.sleep(5)
            continue
        if r.status_code == 404:  # modelo retirado por Google: no insistir en esta corrida
            print(f"  (IA {modelo} ya no existe en Google: se salta)", flush=True)
            _agotados.add(modelo)
            return None
        if r.status_code != 200:
            print(f"  (IA {modelo} respondió error {r.status_code}: {r.text[:120]!r})", flush=True)
            return None
        presupuesto.anota(modelo)
        try:
            ps = r.json()["candidates"][0]["content"]["parts"]
            return " ".join(p.get("text", "") for p in ps if not p.get("thought"))
        except Exception:
            return None
    return None


def _groq(modelo, contenido, json_mode=True, timeout=60):
    if not GROQ_KEY or not libre(modelo):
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
        tipo, seg = _limite_429(r.text)
        if tipo == "dia":
            _agotados.add(modelo)
        else:
            ESPERA[modelo] = time.time() + seg
        return None
    if r.status_code != 200:
        return None
    try:
        return r.json()["choices"][0]["message"]["content"]
    except Exception:
        return None


# ---------- OpenRouter: SOLO modelos gratis (22-dic, Luis: "¿es totalmente gratis?") ----------
# Se usa de respaldo cuando Groq y Gemini no responden (antes de Claude o de CLIP). Nunca un modelo de pago: la lista
# se pide a OpenRouter y solo entran los que cobran 0 por entrada Y por salida (y cuyo nombre termina en ":free").
# Si OpenRouter no responde la lista, se usan los de respaldo (también ":free").
OR_RESPALDO_TEXTO = ["qwen/qwen3-235b-a22b:free", "meta-llama/llama-3.3-70b-instruct:free", "deepseek/deepseek-r1:free"]
OR_RESPALDO_VISION = ["qwen/qwen2.5-vl-72b-instruct:free", "qwen/qwen-2.5-vl-7b-instruct:free", "google/gemma-3-27b-it:free"]
_OR_LISTA = {}


def es_gratis(m):
    """True solo si el modelo cobra 0 por entrada y por salida y su id termina en ':free'."""
    if not str(m.get("id") or "").endswith(":free"):
        return False
    pr = m.get("pricing") or {}
    try:
        return float(pr.get("prompt") or 1) == 0 and float(pr.get("completion") or 1) == 0
    except (TypeError, ValueError):
        return False


def modelos_gratis(vision=False):
    """ids de modelos GRATIS de OpenRouter (texto o que ven imágenes). Se piden una vez por corrida."""
    if not OPENROUTER_KEY:
        return []
    clave = "vision" if vision else "texto"
    if clave in _OR_LISTA:
        return _OR_LISTA[clave]
    lista = []
    try:
        r = requests.get("https://openrouter.ai/api/v1/models", timeout=30)
        for m in (r.json() or {}).get("data") or []:
            if not es_gratis(m):
                continue
            entra = ((m.get("architecture") or {}).get("input_modalities")) or []
            if vision and "image" not in entra:
                continue
            lista.append((m["id"], int(m.get("context_length") or 0)))
        lista = [i for i, _ in sorted(lista, key=lambda x: -x[1])][:6]
    except Exception:
        lista = []
    _OR_LISTA[clave] = lista or (OR_RESPALDO_VISION if vision else OR_RESPALDO_TEXTO)
    return _OR_LISTA[clave]


def _openrouter(modelo, contenido, json_mode=True, timeout=90):
    """Llamada a OpenRouter SOLO con modelos ':free' (si no termina en ':free' no se llama: nunca cobra)."""
    if not OPENROUTER_KEY or modelo in _agotados or not modelo.endswith(":free"):
        return None
    body = {"model": modelo, "messages": [{"role": "user", "content": contenido}]}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    try:
        r = requests.post("https://openrouter.ai/api/v1/chat/completions", timeout=timeout,
                          headers={"Authorization": "Bearer " + OPENROUTER_KEY, "X-Title": "Hogariva"}, json=body)
    except Exception:
        return None
    if r.status_code in (402, 429):  # 402 = pediría pagar; 429 = cupo gratis del día: se salta
        _agotados.add(modelo)
        return None
    if r.status_code != 200:
        return None
    try:
        return r.json()["choices"][0]["message"]["content"]
    except Exception:
        return None


def _openai_partes(bloques, prompt):
    """Textos y fotos (bytes) en formato OpenAI (OpenRouter)."""
    out = []
    for b in bloques or []:
        if isinstance(b, bytes):
            out.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(b).decode()}})
        else:
            out.append({"type": "text", "text": str(b)})
    out.append({"type": "text", "text": prompt})
    return out


def _gasto_db():
    try:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from trabajador import cola
        db = cola.conectar()
        db.execute("CREATE TABLE IF NOT EXISTS bm.gasto_ia (fecha timestamptz DEFAULT now(), modelo text, "
                   "tokens_entrada int, tokens_salida int, usd numeric(10,5))")
        db.execute("ALTER TABLE bm.gasto_ia ADD COLUMN IF NOT EXISTS origen text")  # 16-dic: qué parte del sistema gastó
        return db
    except Exception:
        return None


def gasto_mes():
    """USD gastados en Claude este mes (None si no hay base de datos: entonces no se usa Claude, por seguridad)."""
    db = _gasto_db()
    if db is None:
        return None
    with db:
        r = db.execute("SELECT coalesce(sum(usd), 0) FROM bm.gasto_ia WHERE fecha >= date_trunc('month', now())").fetchone()
    return float(r[0])


def _anotar_gasto(modelo, uso):
    ent, sal = int(uso.get("input_tokens") or 0), int(uso.get("output_tokens") or 0)
    pe, ps = PRECIOS.get(modelo, (2.0, 10.0))
    db = _gasto_db()
    if db is not None:
        with db:
            db.execute("INSERT INTO bm.gasto_ia (modelo, tokens_entrada, tokens_salida, usd, origen) VALUES (%s,%s,%s,%s,%s)",
                       (modelo, ent, sal, round((ent * pe + sal * ps) / 1e6, 5), os.environ.get("TIPO_TAREA") or "otro"))


def cupo_hoy(gastado_mes, gastado_hoy, hoy=None):
    """Reparte el tope del mes: hoy se puede gastar hasta el doble de lo que queda dividido entre los días que faltan
    (con hoy). Lo que no se gasta un día queda para los siguientes. Así no se acaba a mitad de mes."""
    import calendar
    import datetime
    hoy = hoy or datetime.date.today()
    dias_restantes = calendar.monthrange(hoy.year, hoy.month)[1] - hoy.day + 1
    queda = TOPE_MES_USD - (gastado_mes - gastado_hoy)
    # Un día cargado puede usar hasta el DOBLE de su parte (nunca más de lo que queda del mes): los días tranquilos lo compensan
    return max(0.0, min(queda, 2 * queda / dias_restantes))


def gasto_hoy():
    db = _gasto_db()
    if db is None:
        return None
    with db:
        r = db.execute("SELECT coalesce(sum(usd), 0) FROM bm.gasto_ia WHERE fecha >= date_trunc('day', now())").fetchone()
    return float(r[0])


def _cache(clave, texto=None):
    """Mismo pedido, misma respuesta: si un video se reintenta, no se le vuelve a pagar a Claude por el mismo texto."""
    db = _gasto_db()
    if db is None:
        return None
    try:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS bm.cache_ia (clave text PRIMARY KEY, texto text, fecha timestamptz DEFAULT now())")
            if texto is None:
                r = db.execute("SELECT texto FROM bm.cache_ia WHERE clave = %s AND fecha > now() - interval '30 days'", (clave,)).fetchone()
                return r[0] if r else None
            db.execute("INSERT INTO bm.cache_ia (clave, texto) VALUES (%s, %s) ON CONFLICT (clave) DO UPDATE SET texto = EXCLUDED.texto, "
                       "fecha = now()", (clave, texto))
    except Exception:
        return None


_SIN_SALDO = []  # 20-dic: si Anthropic dice que no hay saldo, no se insiste en esta corrida (cada intento es tiempo perdido)


def _claude(modelo, prompt, json_mode=True, timeout=90, max_tokens=4000, bloques=None, diario=True, bolsa=False):
    """bloques (15-dic): lista de textos y fotos (bytes JPG) en orden, para que Claude VEA. diario=False: la búsqueda
    semanal gasta de una vez lo de la semana (solo respeta el tope del mes, no el reparto por día)."""
    if not ANTHROPIC_KEY or (1 in _SIN_SALDO if bolsa else _SIN_SALDO):   # "…_solo_gratis" frena a Claude, menos lo que sale de la bolsa
        return None
    import hashlib
    h = hashlib.sha256(f"{modelo}|{json_mode}|{prompt}".encode())
    for b in bloques or []:
        h.update(b if isinstance(b, bytes) else str(b).encode())
    clave = h.hexdigest()
    guardado = _cache(clave)
    if guardado:
        return guardado
    g = None if bolsa else gasto_mes()   # la bolsa tiene sus propios topes (total y por día): el del mes la dejaba muda sin avisar
    if not bolsa and (g is None or g >= TOPE_MES_USD):  # tope del mes alcanzado (o sin forma de medirlo): IA gratis
        return None
    if diario:
        gh = gasto_hoy()
        if gh is None or gh >= cupo_hoy(g, gh):  # cupo de hoy usado: IA gratis hasta mañana (el tope alcanza todo el mes)
            return None
    if json_mode:
        prompt += "\n\nResponde SOLO con el JSON, sin texto antes ni después."
    contenido = prompt
    if bloques:
        contenido = []
        for b in bloques:
            if isinstance(b, bytes):
                contenido.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                               "data": base64.b64encode(b).decode()}})
            else:
                contenido.append({"type": "text", "text": str(b)})
        contenido.append({"type": "text", "text": prompt})
    # 16-dic: con 80-150 de espacio el modelo se quedaba sin lugar para responder (cobraba y devolvía vacío: hashtags,
    # variante de AliExpress, etiqueta de IA). El espacio mínimo es 1024; solo se cobra lo que de verdad usa.
    # 24-dic: mirando fotos piensa más y con 1024 volvía vacío (cobrado y sin respuesta): lo que piensa cuenta en este límite.
    max_tokens = max(int(max_tokens or 0), 6000 if bloques else 1024)
    try:
        r = requests.post("https://api.anthropic.com/v1/messages", timeout=timeout,
                          headers={"x-api-key": ANTHROPIC_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                          json={"model": modelo, "max_tokens": max_tokens, "messages": [{"role": "user", "content": contenido}]})
        if r.status_code != 200:
            print(f"  Claude {modelo}: HTTP {r.status_code} {r.text[:120]}", flush=True)
            if "credit balance" in r.text.lower() or r.status_code in (401, 402):
                _SIN_SALDO.append(1)
                print("  Claude sin saldo: el resto de esta corrida usa solo las IA gratis", flush=True)
                if bolsa:
                    presupuesto.avisar_una_vez("saldo", "💳 Anthropic dice que no hay saldo: la búsqueda sigue solo con la IA gratis (más lenta). Se recarga en console.anthropic.com → Billing.")
            return None
        j = r.json()
        _anotar_gasto(modelo, j.get("usage") or {})
        t = "".join(b.get("text", "") for b in j.get("content") or [] if b.get("type") == "text")
        if t:
            _cache(clave, t)
        else:
            print(f"  Claude {modelo}: respuesta vacía (stop_reason={j.get('stop_reason')}, "
                  f"bloques={[b.get('type') for b in j.get('content') or []]})", flush=True)
        return t
    except Exception as e:
        print(f"  Claude {modelo}: {str(e)[:120]}", flush=True)
        return None


def texto_barato(prompt, json_mode=True):
    """Leer mucho y resumir (comentarios, reseñas). 20-dic (Luis, saldo de Claude casi en 0): primero las IA gratis
    (Groq/Gemini); Claude Haiku solo si las gratis no responden."""
    o = texto(prompt, json_mode)
    if o is not None:
        return o
    for m in CLAUDE_BARATO:
        t = _claude(m, prompt, json_mode)
        if t:
            o = limpiar_json(t) if json_mode else t.strip()
            if o is not None:
                _anotar("texto_barato", "claude:" + m)
                return o
    return None


def texto_fino(prompt, json_mode=True):
    """Textos que lee la clienta (paquete de venta, textos del reel). 20-dic: primero las IA gratis; Claude Sonnet solo
    de respaldo si ninguna gratis responde."""
    o = texto(prompt, json_mode)
    if o is not None:
        return o
    for m in CLAUDE_FINO:
        t = _claude(m, prompt, json_mode)
        if t:
            o = limpiar_json(t) if json_mode else t.strip()
            if o is not None:
                _anotar("texto_fino", "claude:" + m)
                return o
    return None


def corto(prompt, max_tokens=400):
    """JSON corto (búsquedas, hashtags, elegir una variante): IA gratis primero, Claude Haiku de respaldo."""
    o = texto(prompt, True)
    if o is not None:
        return o
    t = _claude(CLAUDE_BARATO[0], prompt, max_tokens=max_tokens, diario=False)
    return limpiar_json(t) if t else None


def ver_json(prompt, bloques, max_tokens=2000, modelo=None, gemini=None):
    """Ver fotos (bytes JPG) + textos y devolver JSON. 20-dic: Gemini gratis primero; Claude solo de respaldo."""
    partes = []
    for b in bloques or []:
        if isinstance(b, bytes):
            partes.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(b).decode()}})
        else:
            partes.append({"text": str(b)})
    partes.append({"text": prompt})
    lista = gemini or GEMINI_VISION
    if buenos_agotados():   # 24-dic: sin cupo en los dos que rinden, los demás casi nunca contestan y se iban minutos por foto
        o = ver_pagando(prompt, bloques, max_tokens)
        if o is not None:
            return o
    for vuelta in range(2 if AGUANTE[0] else 1):
        for m in turno(lista):
            o = limpiar_json(_gemini(m, partes, timeout=120))
            if o is not None:
                _anotar("ver", m)
                return o
        vivos = [ESPERA[m] for m in lista if m not in _agotados and ESPERA.get(m, 0) > time.time()]
        if not vuelta and AGUANTE[0] and vivos:  # todos ocupados este minuto: esperar al primero que se libere
            time.sleep(max(0, min(AGUANTE[0], min(vivos) - time.time())))
    for m in modelos_gratis(vision=True):
        o = limpiar_json(_openrouter(m, _openai_partes(bloques, prompt), timeout=120))
        if o is not None:
            _anotar("ver", "openrouter:" + m)
            return o
    o = ver_pagando(prompt, bloques, max_tokens)
    if o is not None:
        return o
    modelo = modelo or CLAUDE_BARATO[0]
    t = _claude(modelo, prompt, json_mode=True, timeout=120, max_tokens=max_tokens, bloques=bloques, diario=False)
    o = limpiar_json(t) if t else None
    if o is not None:
        _anotar("ver", modelo)
    return o


def texto(prompt, json_mode=True):
    """Texto simple (clasificar, nombrar, traducir): Groq primero (gratis, rápido, 1.000 al día por modelo) y Gemini
    solo de respaldo. Así el cupo gratis de Gemini queda para lo único que solo él hace: ver videos e imágenes."""
    for m in GROQ_TEXTO:
        t = _groq(m, prompt, json_mode)
        if t:
            o = limpiar_json(t) if json_mode else t.strip()
            if o is not None:
                _anotar("texto", "groq:" + m)
                return o
    for m in GEMINI_TEXTO:
        t = _gemini(m, [{"text": prompt}], json_mode)
        if t:
            o = limpiar_json(t) if json_mode else t.strip()
            if o is not None:
                _anotar("texto", m)
                return o
    for m in modelos_gratis():
        t = _openrouter(m, prompt, json_mode)
        if t:
            o = limpiar_json(t) if json_mode else t.strip()
            if o is not None:
                _anotar("texto", "openrouter:" + m)
                return o
    _anotar("texto", "ninguna")
    return None


PROMPT_RECORTE = """En esta imagen de un video de TikTok se muestra un producto: {nombre}.
Devuelve SOLO JSON {{"x": 0-1, "y": 0-1, "ancho": 0-1, "alto": 0-1}} con el recuadro que encierra SOLO ese producto
(sin manos, personas, letreros ni fondo). Si el producto no se ve, {{"x": null}}."""


PROMPT_TITULOS = """Esta foto muestra un producto que se vende en AliExpress ({nombre}).
Escribe 4 búsquedas en INGLÉS como las escribiría un comprador experto de AliExpress para encontrar EXACTAMENTE este
producto: material, forma, uso, rasgos visibles (ej. "foldable silicone dish drying rack with drain"). Cortas, 3 a 7
palabras, sin marcas. Responde SOLO JSON {{"busquedas": ["...", "...", "...", "..."]}}."""


def busquedas_desde_foto(img, nombre=""):
    """Búsquedas de texto escritas mirando el PRODUCTO (no el video): AliExpress indexa títulos en inglés llenos de
    rasgos, y una búsqueda con esos rasgos encuentra el mismo producto mucho mejor que el nombre en español."""
    partes = [{"text": PROMPT_TITULOS.format(nombre=str(nombre or "")[:80])},
              {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(img).decode()}}]
    for m in turno(GEMINI_VISION):
        o = limpiar_json(_gemini(m, partes))
        if isinstance(o, dict) and isinstance(o.get("busquedas"), list):
            qs = [str(q).strip()[:80] for q in o["busquedas"] if str(q).strip()]
            if qs:
                _anotar("busquedas_foto", m)
                return qs[:4]
    return []


def recortar_producto(img, nombre):
    """Recorta el producto del fotograma (sin manos ni fondo). La búsqueda por imagen de AliExpress y la comparación
    CLIP fallan cuando la foto trae personas, muebles y letreros: con el producto solo encuentran el mismo.
    Devuelve los bytes JPG del recorte o None (y se usa el fotograma completo)."""
    try:
        import cv2
        import numpy as np
    except Exception:
        return None
    partes = [{"text": PROMPT_RECORTE.format(nombre=str(nombre or "el producto")[:80])},
              {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(img).decode()}}]
    for m in turno(GEMINI_VISION):
        o = limpiar_json(_gemini(m, partes))
        if not isinstance(o, dict) or o.get("x") is None:
            continue
        try:
            x, y, w, h = (float(o[k]) for k in ("x", "y", "ancho", "alto"))
            if w < 0.08 or h < 0.08 or w * h > 0.95:  # muy chico (error) o la imagen entera (no ayuda)
                return None
            a = cv2.imdecode(np.frombuffer(img, np.uint8), cv2.IMREAD_COLOR)
            H, W = a.shape[:2]
            mx, my = 0.06 * w, 0.06 * h  # un poco de margen
            x0, y0 = max(0, int((x - mx) * W)), max(0, int((y - my) * H))
            x1, y1 = min(W, int((x + w + mx) * W)), min(H, int((y + h + my) * H))
            if x1 - x0 < 60 or y1 - y0 < 60:
                return None
            ok, jpg = cv2.imencode(".jpg", a[y0:y1, x0:x1], [cv2.IMWRITE_JPEG_QUALITY, 92])
            if ok:
                _anotar("recorte", m)
                return jpg.tobytes()
        except Exception:
            continue
    return None


def a_jpeg(datos):
    """15-dic: las portadas de TikTok llegan en WebP o HEIC y se mandaban a la IA como "image/jpeg"; Gemma y los
    otros modelos respondían 400 "Unable to process input image". Ahora toda foto se pasa a JPEG de verdad.
    Si no es una imagen (una página de error, por ejemplo), devuelve None."""
    if not datos:
        return None
    if datos[:3] == b"\xff\xd8\xff":
        return datos
    try:
        import io
        from PIL import Image
        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
        except Exception:
            pass
        im = Image.open(io.BytesIO(datos))
        im = im.convert("RGB")
        if max(im.size) > 1600:
            im.thumbnail((1600, 1600))
        sal = io.BytesIO()
        im.save(sal, "JPEG", quality=88)
        return sal.getvalue()
    except Exception:
        return None


def bajar_imagen(url):
    if str(url).startswith("data:image"):
        try:
            return a_jpeg(base64.b64decode(url.split(",", 1)[1]))
        except Exception:
            return None
    try:
        r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0", "Accept": "image/jpeg,image/*;q=0.8"})
        if r.status_code == 200 and len(r.content) > 500:
            return a_jpeg(r.content)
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
    for m in turno(GEMINI_VISION):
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
    for m in modelos_gratis(vision=True):
        o = limpiar_json(_openrouter(m, contenido))
        if isinstance(o, dict) and o.get("mismo"):
            _anotar("fotos", "openrouter:" + m)
            o["motor"] = "openrouter:" + m
            return o
    import clip_memoria  # plan final: sin créditos, corre en nuestro servidor
    ps = clip_memoria.parecido(img_prov, [img_video])
    if ps:
        _anotar("fotos", "clip")
        return {"mismo": "probable" if (ps[0] or 0) >= clip_memoria.PARECE else "distinto", "presenta": "nadie", "tienda": False, "casa": False, "similitud": ps[0], "motor": "clip"}
    try:
        from clip_local import comparar  # en GitHub no existe el servicio
        o = comparar(img_prov, img_video)
        _anotar("fotos", "clip")
        return o
    except Exception as e:  # 23-dic: faltaba el programa en el servidor y tumbaba la búsqueda entera
        print("sin comparador local:", str(e)[:100], flush=True)
        return {"mismo": "", "presenta": "nadie", "tienda": False, "casa": False, "motor": "ninguno"}


# ---------- Video completo (Gemini ve el video, no solo la portada) ----------
GEMINI_VIDEO = ["gemini-flash-lite-latest", "gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-flash-latest"]


def _video_parte(mp4):
    return {"inline_data": {"mime_type": "video/mp4", "data": base64.b64encode(mp4).decode()}}


def identificar_video(mp4, titulo=""):
    """Gemini mira el video y dice qué producto se vende, con palabras para buscarlo."""
    partes = [_video_parte(mp4), {"text": "Este video de TikTok vende un producto. Míralo completo. Responde SOLO JSON: "
              '{"es":"nombre corto en español (máx 6 palabras)","en":["3 búsquedas distintas en inglés para encontrarlo en AliExpress o CJ, '
              'de 2 a 5 palabras cada una"],"funcion_es":"qué hace, 3 a 6 palabras","rasgos":"forma, color, tamaño y detalles que lo distinguen",'
              '"es_ia":true si el video o el producto se ven generados por IA o animación 3D (no grabados con cámara real), si no false,'
              '"quien_vende":"negocio" si es una tienda, local, almacén o marca mostrando su negocio físico (mostrador, estantes, '
              'dirección, "visítanos"), "artesanal" si el producto es hecho a mano o de taller (tejido, resina, carpintería, '
              'manualidades, personalizado), o "creadora" si es una persona mostrando en su casa un producto de fábrica}. '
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


def elegir_parecido(mp4, imagenes, producto="", funcion="", video_ia=True):
    """Plan B para videos hechos con IA (Luis, 11-dic): el producto del video es una versión 'ideal' que muchas veces
    no existe idéntica. Busca el producto REAL más cercano: mismo tipo, misma función y misma forma general; puede
    cambiar en detalles, tamaño o color. Devuelve (índice, por qué) o (None, por qué). Nunca aprueba solo: Luis decide."""
    if not imagenes:
        return None, ""
    intro = ("Arriba está un video hecho con inteligencia artificial que vende un producto: " if video_ia else
             "Arriba está un video que muestra un producto: ")
    nota = ("Como el video es IA, el producto exacto puede no existir. " if video_ia else
            "El proveedor puede venderlo en otro color, tamaño o con detalles distintos. ")
    partes = [_video_parte(mp4), {"text": intro + producto[:120]
              + (" (" + funcion[:200] + ")" if funcion else "") + ". " + nota +
              "Abajo vienen fotos numeradas de productos reales de proveedores. ¿Cuál es el producto REAL más cercano: "
              "mismo tipo de producto, MISMA FUNCIÓN y misma forma general, que una clienta que vio el video reconocería "
              "como 'lo del video'? Puede variar en detalles, tamaño, color o acabado. Si ninguno cumple la misma función "
              "con una forma parecida, responde -1. "
              'Responde SOLO JSON: {"indice": número o -1, "seguridad": "alta|media|baja", "diferencias": "qué cambia frente al video, 1 frase"}'}]
    for i, img in enumerate(imagenes):
        partes += [{"text": f"Foto {i}:"}, {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(img).decode()}}]
    for m in GEMINI_VIDEO:
        o = limpiar_json(_gemini(m, partes, timeout=120))
        if isinstance(o, dict) and "indice" in o:
            _anotar("fotos", "parecido:" + m)
            try:
                k = int(o["indice"])
            except Exception:
                k = -1
            if 0 <= k < len(imagenes) and o.get("seguridad") in ("alta", "media"):
                return k, f"[{o.get('seguridad')}] diferencias con el video: " + (o.get("diferencias") or "no dijo")
            return None, o.get("diferencias", "")
    return None, "la IA no respondió"


# ---------- ¿Es EXACTAMENTE el mismo producto? (verificación por detalles, 2 modelos) ----------
PROMPT_MISMO_PRODUCTO = (
    "Las primeras imágenes son capturas de un video que vende UN producto. La ÚLTIMA imagen es la foto de un proveedor. "
    "Muchos proveedores venden el MISMO producto de fábrica con OTRA MARCA (marca blanca): por eso IGNORA por completo la marca, "
    "el logo, los textos impresos, el diseño y los colores de la etiqueta o calcomanía, y la caja o empaque. "
    "Compara solo el PRODUCTO FÍSICO. Paso 1: anota 6 detalles físicos concretos del producto del video que otro producto "
    "parecido no tendría (forma del cuerpo o envase, tamaño comparado con la mano, forma de la boquilla, tapa, gatillo o botones, "
    "cantidad de piezas, luces o accesorios, mecanismo, material y color del cuerpo SIN contar la etiqueta). "
    "Paso 2: para cada detalle di si en la foto del proveedor es IGUAL (true), DISTINTO (false) o no se ve (null). "
    "Mismo tipo de producto NO es el mismo producto: una linterna grande no es igual a una pequeña; otra forma de envase no es igual. "
    'Responde SOLO JSON: {"detalles":[{"detalle":"...","igual":true|false|null}],"por_que":"1 frase"}')


def _veredicto_prod(o):
    ds = [d for d in (o.get("detalles") or []) if isinstance(d, dict)]
    si = sum(1 for d in ds if d.get("igual") is True)
    no = sum(1 for d in ds if d.get("igual") is False)
    if no >= 1:
        return False, si, no
    if si >= 4:
        return True, si, no
    return None, si, no


ULTIMO_PROD = {"distintos": []}  # detalles que la primera IA vio DISTINTOS en la última verificación
_SOLO_COLOR = re.compile(r"colou?r|tono|blanc|negr|transparen|opac|rosad|azul|verde|naranj|amarill|gris|morad|rojo|roja", re.I)


def solo_difiere_en_color():
    """True si en la última verificación TODO lo distinto fue de color (otra variante de color del mismo producto)."""
    ds = ULTIMO_PROD.get("distintos") or []
    return bool(ds) and all(_SOLO_COLOR.search(d) for d in ds)


def mismo_producto(capturas, img_prov):
    """True solo si DOS modelos distintos ven >=4 detalles físicos iguales y ninguno distinto. False si alguno ve uno distinto."""
    caps = [x for x in (_a_jpeg(c) for c in capturas if c) if x][:4]
    pv = _a_jpeg(img_prov) if img_prov else None
    if not caps or not pv:
        return None, "imagen ilegible"
    partes = [{"text": PROMPT_MISMO_PRODUCTO}] + [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(c).decode()}}
                                                   for c in caps + [pv]]

    def preguntar(modelos, excepto=None):
        for m in modelos:
            if m == excepto:
                continue
            o = limpiar_json(_gemini(m, partes, timeout=90))
            if isinstance(o, list) and o and isinstance(o[0], dict):
                o = o[0]
            if isinstance(o, dict) and isinstance(o.get("detalles"), list):
                _anotar("fotos", "prod:" + m)
                return m, o
        return None, None

    m1, o1 = preguntar(GEMINI_CONFIRMA + GEMINI_VISION)  # modelo grande primero; si están caídos, los de visión
    ULTIMO_PROD["distintos"] = []
    ULTIMO_PROD["falto_segunda"] = False
    if not o1:
        ULTIMO_PROD["falto_segunda"] = True  # no se pudo verificar: no es lo mismo que "distinto"
        return None, "ninguna IA respondió"
    v1, si1, no1 = _veredicto_prod(o1)
    ULTIMO_PROD["distintos"] = [str(d.get("detalle") or "") for d in (o1.get("detalles") or [])
                                if isinstance(d, dict) and d.get("igual") is False]
    det = "; ".join(f"{d.get('detalle', '')[:28]}={'sí' if d.get('igual') is True else 'no' if d.get('igual') is False else '?'}"
                    for d in (o1.get("detalles") or [])[:6] if isinstance(d, dict))
    if v1 is not True:
        return v1, f"[{m1}] {si1} iguales, {no1} distintos · {det}"[:240]
    m2, o2 = preguntar(GEMINI_CONFIRMA + GEMINI_VISION, excepto=m1)
    if not o2:
        ULTIMO_PROD["falto_segunda"] = True
        return None, f"[{m1}] parece el mismo pero no hubo segunda IA para confirmar · {det}"[:240]
    v2, si2, no2 = _veredicto_prod(o2)
    if v2 is True:
        return True, f"[{m1}+{m2}] confirmado por detalles · {det}"[:240]
    return (False if v2 is False else None), f"[{m1} dice sí, {m2} dice {'no' if v2 is False else 'no sé'}] · {det}"[:240]


# ---------- ¿Es el MISMO video? (no solo el mismo producto) ----------
PROMPT_MISMO_VIDEO = (
    "Las primeras imágenes son capturas de UN video de TikTok. La ÚLTIMA imagen es una publicación de Instagram. "
    "Paso 1: anota 5 detalles MUY concretos de las capturas que no tendría otro video del mismo producto (accesorios como piercings "
    "o anillos, uñas, tatuajes, color y textura del fondo, muebles u objetos alrededor, texto escrito en pantalla, ropa, ángulo). "
    "Paso 2: para cada detalle di si se ve IGUAL en la última imagen (true), si se ve DISTINTO (false) o si no se puede ver (null). "
    "No inventes: si no lo ves claramente, pon null. Mismo producto en otra foto NO es el mismo video. "
    'Responde SOLO JSON: {"detalles":[{"detalle":"...","en_instagram":true|false|null}], "por_que":"1 frase"}')

# modelos que confirman (más grandes que el primero); deben estar de acuerdo para decir "mismo video"
GEMINI_CONFIRMA = ["gemini-flash-latest", "gemini-3.1-flash-lite", "gemma-4-31b-it"]  # gemini-2.5-flash: Google lo retiró (404)


def _veredicto(o):
    """De la lista de detalles saca: True (mismo video), False (otro) o None (no se sabe)."""
    ds = [d for d in (o.get("detalles") or []) if isinstance(d, dict)]
    si = sum(1 for d in ds if d.get("en_instagram") is True)
    no = sum(1 for d in ds if d.get("en_instagram") is False)
    if no >= 1:
        return False, si, no
    if si >= 3:
        return True, si, no
    return None, si, no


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
    """True solo si DOS modelos distintos ven >=3 detalles concretos iguales y ninguno distinto. False si alguno ve un detalle
    distinto. None si no se pudo confirmar."""
    caps = [x for x in (_a_jpeg(c) for c in capturas if c) if x][:4]
    ig = _a_jpeg(img_ig) if img_ig else None
    if not caps or not ig:
        return None, "imagen ilegible"
    partes = [{"text": PROMPT_MISMO_VIDEO}] + [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(c).decode()}}
                                               for c in caps + [ig]]

    def preguntar(modelos, excepto=None):
        # 16-dic: si las IA gratis de Google no responden (cupo agotado), confirma Claude. Antes quedaba "no se pudo
        # confirmar" = dudoso y se perdían todos los videos de la semana.
        for m in list(modelos) + [c for c in (CLAUDE_BARATO + CLAUDE_FINO) if c not in modelos]:
            if m == excepto:
                continue
            if m.startswith("claude"):
                t = _claude(m, PROMPT_MISMO_VIDEO, max_tokens=1500, bloques=caps + [ig], diario=False)
                o = limpiar_json(t) if t else None
            else:
                o = limpiar_json(_gemini(m, partes, timeout=90))
            if isinstance(o, list) and o and isinstance(o[0], dict):
                o = o[0]
            if isinstance(o, dict) and isinstance(o.get("detalles"), list):
                _anotar("fotos", "ig:" + m)
                return m, o
        return None, None

    m1, o1 = preguntar(GEMINI_VISION)
    if not o1:
        return None, f"ninguna IA respondió (agotados: {','.join(sorted(_agotados))[:80]})"
    v1, si1, no1 = _veredicto(o1)
    det = "; ".join(f"{d.get('detalle', '')[:30]}={'sí' if d.get('en_instagram') is True else 'no' if d.get('en_instagram') is False else '?'}"
                    for d in (o1.get("detalles") or [])[:5] if isinstance(d, dict))
    if v1 is not True:
        return v1, f"[{m1}] {si1} iguales, {no1} distintos · {det}"[:220]
    m2, o2 = preguntar(GEMINI_CONFIRMA, excepto=m1)  # segunda opinión obligatoria para acusar
    if not o2:
        return None, f"[{m1}] parece el mismo ({det}) pero no hubo segunda IA para confirmar"[:220]
    v2, si2, no2 = _veredicto(o2)
    if v2 is True:
        return True, f"[{m1}+{m2}] confirmado · {det}"[:220]
    return (False if v2 is False else None), f"[{m1} dice sí, {m2} dice {'no' if v2 is False else 'no sé'}] · {det}"[:220]
