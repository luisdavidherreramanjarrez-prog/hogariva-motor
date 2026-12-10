"""E5 · Social listening: lee los comentarios del video ganador y arma el PAQUETE DE VENTA para el ICP
(mujeres hispanohablantes 30+): qué preguntan, qué les frena, cómo hablan, y con eso el ángulo y los textos del CM.

Regla: nada de promesas inventadas. Lo que el producto "hace" sale de lo que se ve en el video y de la ficha
del proveedor; los comentarios solo dicen qué le importa a la clienta.
"""
import json
import re
import time

import requests

# Conteo fijo (sin IA) para que siempre haya un número aunque todas las IA fallen
SENALES = {
    "intencion": r"\b(precio|cu[aá]nto (vale|cuesta|sale|cobran|es)|cu[aá]nto\?|d[oó]nde (lo|la|los|las)? ?(compro|consigo|venden|encuentro)|link|enlace|lo quiero|la quiero|los quiero|las quiero|yo quiero|quiero uno|quiero una|me interesa|env[ií]an|hacen env[ií]os|lo necesito|la necesito|info|informaci[oó]n|p[aá]sa(me|lo)|v[eé]nde(me|lo)|tienen disponible|hay disponible|c[oó]mo (lo|la) (compro|pido|consigo)|me lo vendes|lo vendes|cu[aá]l es el precio)\b",
    "envio": r"\b(env[ií]o|env[ií]an|llega|demora|a (m[eé]xico|colombia|per[uú]|chile)|contra ?entrega)\b",
    "precio": r"\b(caro|barato|precio|vale|cuesta|\$|pesos|d[oó]lares)\b",
    "duda_calidad": r"\b(sirve|funciona|dura|aguanta|se rompe|calidad|de verdad|es real|estafa|fake)\b",
    "queja": r"\b(no sirve|no funciona|se da[ñn]|me lleg[oó] (mal|roto)|estafa|no me lleg[oó]|basura|p[eé]sim)\b",
}
import fases  # noqa: E402

MIN_COMENTARIOS = fases.P()["min_comentarios_clientas"]  # testeo 15 · escalamiento 50


AUTORES = {}  # texto del comentario -> nombre de quien lo escribió (para que la IA mida la intención DEL ICP)


def comentarios(url, paginas=3):
    """Hasta 50 por página de TikWM. Devuelve textos sin repetidos (y anota quién escribió cada uno en AUTORES)."""
    out, cursor = [], 0
    for _ in range(paginas):
        try:
            r = requests.get("https://www.tikwm.com/api/comment/list",
                             params={"url": url, "count": 50, "cursor": cursor}, timeout=45)
            d = (r.json() or {}).get("data") or {}
        except Exception:
            break
        finally:
            time.sleep(1.6)
        for c in d.get("comments") or []:
            t = str(c.get("text") or "").strip()
            out.append(t)
            u = c.get("user") or {}
            if t and (u.get("nickname") or u.get("unique_id")):
                AUTORES[t] = str(u.get("nickname") or u.get("unique_id"))[:40]
        if not d.get("hasMore"):
            break
        cursor = d.get("cursor") or cursor + 50
    vistos, res = set(), []
    for c in out:
        k = c.lower()
        if c and k not in vistos:
            vistos.add(k)
            res.append(c)
    return res


def contar(cs):
    n = max(1, len(cs))
    return {k: round(sum(1 for c in cs if re.search(p, c.lower())) * 100 / n, 1) for k, p in SENALES.items()} | {"total": len(cs)}


PROMPT = """Eres analista de social listening de Hogariva, tienda de productos para el hogar para MUJERES HISPANOHABLANTES DE 30+.
Producto: {producto}
Lo que se ve/dice en el video: {video}
Ficha del proveedor (lo único que se puede prometer): {ficha}

Estos son {n} comentarios reales del video (entre corchetes, el nombre de quien escribe cuando se conoce):
{lista}

Responde SOLO JSON con estas claves:
"intencion_compra_porcentaje": número 0-100 (comentarios que piden precio, link, envío, o dicen que lo quieren),
"intencion_icp_porcentaje": número 0-100: de TODOS los comentarios, qué % son de una mujer adulta hispanohablante (por su nombre y su forma de escribir) Y quieren comprar. Si no se puede saber de nadie, null,
"veredicto": "APROBADO" si hay ganas reales de comprar y pocas quejas de calidad, si no "DESCARTADO",
"top_objeciones": texto corto con las 2 dudas o miedos principales,
"gancho_instagram": frase de máximo 8 palabras para los primeros 3 segundos que ataque la objeción principal,
"clasificacion": {{"intencion": n, "preguntas": n, "objeciones": n, "quejas": n, "casos_de_uso": n, "precio": n}} (cuántos comentarios de cada tipo),
"lenguaje_clienta": lista de hasta 6 frases o palabras TAL COMO las escriben ellas,
"casos_de_uso": lista de hasta 4 situaciones de la vida real donde lo usarían,
"objeciones": lista de hasta 4 objetos {{"objecion": "...", "respuesta": "respuesta honesta SOLO con datos de la ficha o del video; si no hay dato, di qué averiguar"}},
"preguntas_frecuentes": lista de hasta 5 objetos {{"pregunta": "...", "respuesta": "..."}} con la misma regla,
"angulo": una frase: el problema de la clienta que este producto resuelve, en sus palabras,
"promesa": una sola promesa que se pueda cumplir según la ficha (nada de medidas, % o duraciones que la ficha no diga),
"guion_cm": guion de reel de 3 partes {{"gancho": "...", "demostracion": "...", "cierre": "termina pidiendo comentar PRECIO"}},
"texto_pagina": {{"titular": "máx 8 palabras", "subtitulo": "1 frase", "beneficios": ["3 beneficios verificables"]}},
"sensibilidad_precio": "alta", "media" o "baja",
"alerta": texto si los comentarios muestran un problema serio (estafa, no llega, se daña), si no "".
No inventes datos del producto. Español natural, tuteo, cálido."""


def paquete(cs, producto="", video="", ficha="", ia=None):
    """Paquete de venta. Si hay pocos comentarios o la IA falla, devuelve lo medible y lo dice."""
    base = {"conteo": contar(cs), "fuente": "comentarios de TikTok"}
    if len(cs) < MIN_COMENTARIOS or ia is None:
        return base | {"nota": f"solo {len(cs)} comentarios: muy pocos para sacar conclusiones"}
    lista = "\n".join("- " + (f"[{AUTORES[c]}] " if c in AUTORES else "") + c[:160] for c in cs[:100])  # 100 bastan para ver el patrón; más solo cuesta
    escribir = getattr(ia, "texto_barato", ia.texto)  # Claude Haiku: lee 100 comentarios por menos de 1 centavo
    o = escribir(PROMPT.format(producto=producto or "?", video=(video or "?")[:600], ficha=(ficha or "sin ficha")[:800],
                               n=len(cs), lista=lista))
    if isinstance(o, str):
        try:
            o = json.loads(o)
        except Exception:
            o = None
    if not isinstance(o, dict):
        return base | {"nota": "la IA no respondió; solo hay conteo"}
    return base | {k: v for k, v in o.items() if v not in (None, "", [], {})}


def para_radar(p):
    """Las 4 claves que ya usa radar.puntuar, sacadas del paquete (compatibilidad)."""
    out = {k: p[k] for k in ("intencion_compra_porcentaje", "veredicto", "top_objeciones", "gancho_instagram") if k in p}
    if "intencion_compra_porcentaje" not in out and p.get("conteo", {}).get("total", 0) >= MIN_COMENTARIOS:
        out["intencion_compra_porcentaje"] = p["conteo"]["intencion"]
    return out


SQL = """CREATE SCHEMA IF NOT EXISTS bm;
CREATE TABLE IF NOT EXISTS bm.paquetes_venta (
  video_id text PRIMARY KEY, url text, producto text, paquete jsonb, creado timestamptz DEFAULT now());"""


def guardar(video_id, url, producto, p):
    """En el servidor queda guardado para el CM y la atención; fuera del servidor no pasa nada."""
    try:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from trabajador import cola
        with cola.conectar() as db:
            db.execute(SQL)
            db.execute("INSERT INTO bm.paquetes_venta (video_id, url, producto, paquete) VALUES (%s,%s,%s,%s) "
                       "ON CONFLICT (video_id) DO UPDATE SET paquete = EXCLUDED.paquete, producto = EXCLUDED.producto, creado = now()",
                       (str(video_id), url, producto, json.dumps(p, ensure_ascii=False)))
        return True
    except Exception as e:
        print("  (paquete de venta no guardado en la base:", str(e)[:120], ")")
        return False


def leer(video_id):
    try:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from trabajador import cola
        with cola.conectar() as db:
            db.execute(SQL)
            r = db.execute("SELECT paquete FROM bm.paquetes_venta WHERE video_id = %s", (str(video_id),)).fetchone()
        return (r[0] if r else None) or None
    except Exception:
        return None
