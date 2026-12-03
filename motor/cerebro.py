"""Cerebro de Hogariva.

En vez de reglas fijas iguales para todo (que fallaban con cada producto nuevo), el cerebro:
1. ENTIENDE el producto del video y arma una FICHA: qué es, qué lo identifica de verdad, qué puede variar
   sin ser otro producto (color, talla, estampado…) y cómo se vende (unidad, pack de N, juego).
2. JUZGA cada proveedor con TODAS las pruebas juntas: capturas del video + la ficha + las fotos de TODAS las
   variantes del proveedor con su precio. Compara solo lo que identifica al producto según su tipo.
3. Responde en TRES estados: "igual" (seguro, confirmado por 2 IA distintas), "distinto" (seguro) o
   "incierto" (no hay pruebas suficientes o las IA no están de acuerdo). Nunca convierte un "no sé" en un "no".
4. Elige la VARIANTE que sale en el video, para que el costo y el envío sean los de esa variante.

Los modelos se pueden cambiar sin tocar código (variables CEREBRO_FICHA / CEREBRO_JUEZ), por ejemplo al pasar
a la API de pago de Gemini.
"""
import base64
import json
import os
import re

import ia

_lista = lambda v, d: [x.strip() for x in (os.environ.get(v) or "").split(",") if x.strip()] or d
# Modelos que ven el video completo (para la ficha)
MODELOS_FICHA = _lista("CEREBRO_FICHA", ["gemini-flash-latest", "gemini-flash-lite-latest", "gemini-3.1-flash-lite",
                                          "gemini-2.5-flash-lite"])
# Modelos que juzgan (capturas + fotos). Para "igual" deben estar de acuerdo DOS modelos distintos.
MODELOS_JUEZ = _lista("CEREBRO_JUEZ", ["gemini-flash-latest", "gemini-flash-lite-latest", "gemini-3.1-flash-lite",
                                        "gemma-4-31b-it", "gemini-2.5-flash-lite", "gemma-4-26b-a4b-it"])

CATEGORIAS = "ropa, calzado, belleza, cocina, limpieza, organizacion, iluminacion, electronico, herramienta, mascotas, bebe, decoracion, bienestar, otro"

PROMPT_FICHA = (
    "Eres el comprador experto de una tienda de dropshipping. Este video de TikTok vende UN producto. Míralo completo y arma su "
    "FICHA para encontrarlo EXACTO en un proveedor chino (CJ, AliExpress). Piensa como un experto en ESE tipo de producto: "
    "en ropa lo que lo identifica es la tela, el corte, las costuras y la pretina, no el color; en una herramienta o aparato es la forma, "
    "los botones y el mecanismo; en un envase es la forma del envase y la tapa, no la etiqueta. Responde SOLO JSON: "
    '{"es":"nombre corto en español (máx 6 palabras)",'
    '"categoria":"una de: ' + CATEGORIAS + '",'
    '"en":["3 búsquedas DISTINTAS en inglés para encontrarlo en CJ o AliExpress, de 2 a 5 palabras, como las escribiría el vendedor chino"],'
    '"funcion_es":"qué hace, 3 a 6 palabras",'
    '"identifica":["4 a 6 rasgos FÍSICOS de forma, material, construcción o mecanismo que distinguen ESTE producto de otros parecidos. '
    'NUNCA pongas aquí color, marca, logo, letras o texto impreso, estampado, empaque ni cantidad de piezas: eso cambia entre vendedores"],'
    '"puede_variar":["lo que puede cambiar sin que sea otro producto: color, talla, estampado, marca, empaque…"],'
    '"venta":{"tipo":"unidad|pack|juego","piezas":número de piezas que se ven vendiendo juntas (1 si es una sola)},'
    '"es_ia":true si el video o el producto se ven generados por IA o animación 3D (no grabados con cámara real), si no false,'
    '"seguridad":"alta|media|baja (qué tan claro se ve el producto en el video)"}. Texto del video: ')

PROMPT_JUEZ = (
    "Eres el control de calidad de una tienda. Tienes que decidir si un proveedor vende EXACTAMENTE el mismo producto que un video. "
    "Las primeras imágenes son CAPTURAS DEL VIDEO. Después vienen FOTOS DEL PROVEEDOR numeradas (la principal y sus variantes, con precio). "
    "FICHA del producto del video:\n{ficha}\n"
    "Reglas:\n"
    "- Compara SOLO los rasgos de 'identifica'. Lo que está en 'puede_variar' NO cuenta como diferencia (ej. otro color o talla de la misma prenda).\n"
    "- Ignora marca, logo, etiqueta, texto impreso y empaque: muchos proveedores venden el mismo producto de fábrica con otra marca.\n"
    "- Mismo TIPO de producto NO es el mismo producto: otra forma, otro mecanismo u otro tamaño es DISTINTO.\n"
    "- La CANTIDAD de piezas (suelto o pack) NO cambia el producto: eso se resuelve en el precio. Juzga la pieza, no el pack.\n"
    "- Si las fotos no dejan ver los rasgos importantes, el veredicto es 'incierto' (no inventes).\n"
    "- 'igual' solo si ningún rasgo de 'identifica' se ve distinto y al menos 3 se ven iguales.\n"
    'Responde SOLO JSON: {{"rasgos":[{{"rasgo":"...","coincide":true|false|null}}],"veredicto":"igual|distinto|incierto",'
    '"confianza":0-100,"foto":número de la foto del proveedor que más se parece al video (la variante que sale en el video) o -1,'
    '"piezas_proveedor":cuántas piezas trae lo que vende esa foto (número) o null,"razon":"1 frase en español"}}')

PROMPT_FILTRO = (
    "Las primeras imágenes son CAPTURAS de un video que vende: {nombre}. Rasgos que lo identifican: {rasgos}. "
    "Después vienen fotos numeradas de productos de proveedores. ¿Cuáles PODRÍAN ser exactamente el mismo producto (aunque sea de "
    "otro color o talla)? Descarta las que claramente son otro producto. "
    'Responde SOLO JSON: {{"candidatas":[números, de la más parecida a la menos, máximo 3],"razon":"1 frase"}}')

ULTIMO = {"modelos": [], "llamadas": 0}  # para el log


def _img(b):
    j = ia._a_jpeg(b, 768) if b else None
    return {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(j).decode()}} if j else None


def _preguntar(modelos, partes, excepto=None, timeout=120):
    for m in modelos:
        if m == excepto:
            continue
        ULTIMO["llamadas"] += 1
        o = ia.limpiar_json(ia._gemini(m, partes, timeout=timeout))
        if isinstance(o, list) and o and isinstance(o[0], dict):
            o = o[0]
        if isinstance(o, dict) and o:
            ULTIMO["modelos"].append(m)
            return m, o
    return None, None


# ---------------------------------------------------------------- 1. FICHA
def ficha(mp4=None, titulo="", portada=None):
    """Lo que el cerebro entiende del producto. None si ninguna IA pudo verlo."""
    if mp4:
        partes = [ia._video_parte(mp4)]
    else:
        im = _img(portada)
        if not im:
            return None
        partes = [im]
    partes.append({"text": PROMPT_FICHA + (titulo or "")[:300]})
    m, o = _preguntar(MODELOS_FICHA, partes, timeout=150)
    if not o or not o.get("en"):
        return None
    if isinstance(o.get("en"), str):
        o["en"] = [o["en"]]
    for k in ("identifica", "puede_variar"):
        if isinstance(o.get(k), str):
            o[k] = [o[k]]
        o[k] = [str(x) for x in (o.get(k) or []) if x][:6]
    v = o.get("venta") if isinstance(o.get("venta"), dict) else {}
    try:
        v["piezas"] = max(1, int(v.get("piezas") or 1))
    except (TypeError, ValueError):
        v["piezas"] = 1
    v["tipo"] = v.get("tipo") or ("pack" if v["piezas"] > 1 else "unidad")
    o["venta"] = v
    o["rasgos"] = "; ".join(o["identifica"])  # compatibilidad con el código anterior
    o["modelo"] = m
    return o


def ficha_texto(f):
    return json.dumps({k: f.get(k) for k in ("es", "categoria", "identifica", "puede_variar", "venta")}, ensure_ascii=False)


# ---------------------------------------------------------------- 2. FILTRO (barato: 1 llamada para muchos candidatos)
def filtrar(capturas, f, candidatos, maximo=3):
    """De muchos candidatos, deja los que podrían ser el mismo producto. Devuelve (lista, razón)."""
    if not candidatos:
        return [], "sin candidatos"
    partes = [p for p in (_img(c) for c in capturas[:4]) if p]
    validos = []
    for c in candidatos:
        p = _img(c.get("_foto"))
        if p:
            partes += [{"text": f"Foto {len(validos)}:"}, p]
            validos.append(c)
    if not validos:
        return [], "no pude bajar las fotos de los proveedores"
    partes.append({"text": PROMPT_FILTRO.format(nombre=f.get("es", ""), rasgos=f.get("rasgos", ""))})
    m, o = _preguntar(MODELOS_FICHA, partes)
    if not o:
        return None, "la IA no respondió"  # None = no se pudo filtrar (no es lo mismo que "ninguno sirve")
    out = []
    for k in o.get("candidatas") or []:
        try:
            k = int(k)
        except (TypeError, ValueError):
            continue
        if 0 <= k < len(validos) and validos[k] not in out:
            out.append(validos[k])
    return out[:maximo], str(o.get("razon") or "")


# ---------------------------------------------------------------- 3. JUEZ
_COLOR = re.compile(r"colou?r|tono|blanc|negr|opac|rosad|azul|verde|naranj|amarill|gris|morad|rojo|roja|estampad|talla|"
                    r"letra|logo|marca|texto|impres|etiqueta|empaque|caja|pack|piezas|cantidad", re.I)


def _veredicto_codigo(o, f):
    """El código revisa a la IA: si un rasgo de 'identifica' sale distinto, no puede ser 'igual' (salvo que sea algo que puede variar)."""
    ds = [d for d in (o.get("rasgos") or []) if isinstance(d, dict)]
    # Diferencias de color, talla, marca/letras impresas, empaque o cantidad de piezas no hacen otro producto
    no = [d for d in ds if d.get("coincide") is False and not _COLOR.search(str(d.get("rasgo")))]
    si = [d for d in ds if d.get("coincide") is True]
    v = str(o.get("veredicto") or "").lower()
    try:
        conf = int(o.get("confianza") or 0)
    except (TypeError, ValueError):
        conf = 0
    if v == "igual" and (no or len(si) < 3 or conf < 60):
        v = "incierto"
    if v not in ("igual", "distinto", "incierto"):
        v = "incierto"
    return v, conf, len(si), len(no)


def _resumen(o):
    return "; ".join(f"{str(d.get('rasgo', ''))[:30]}={'sí' if d.get('coincide') is True else 'no' if d.get('coincide') is False else '?'}"
                     for d in (o.get("rasgos") or [])[:6] if isinstance(d, dict))


def juzgar(capturas, f, fotos):
    """fotos: lista de (bytes, etiqueta). Devuelve dict con veredicto final, foto elegida y pruebas."""
    base = [p for p in (_img(c) for c in capturas[:5]) if p]
    if not base:
        return {"veredicto": "incierto", "razon": "no hay capturas del video"}
    partes = list(base)
    etiquetas = []
    for b, etq in fotos:
        p = _img(b)
        if p:
            partes += [{"text": f"Foto {len(etiquetas)} del proveedor ({etq}):"}, p]
            etiquetas.append(etq)
    if not etiquetas:
        return {"veredicto": "incierto", "razon": "no pude bajar las fotos del proveedor"}
    partes.append({"text": PROMPT_JUEZ.format(ficha=ficha_texto(f))})
    m1, o1 = _preguntar(MODELOS_JUEZ, partes)
    if not o1:
        return {"veredicto": "incierto", "razon": "ninguna IA respondió (sin cupo o caídas)", "sin_ia": True}
    v1, c1, si1, no1 = _veredicto_codigo(o1, f)
    foto = o1.get("foto")
    try:
        foto = int(foto)
    except (TypeError, ValueError):
        foto = -1
    r = {"veredicto": v1, "confianza": c1, "foto": foto if 0 <= foto < len(etiquetas) else -1,
         "piezas_proveedor": o1.get("piezas_proveedor"), "razon": str(o1.get("razon") or ""),
         "pruebas": f"[{m1}] {si1} iguales, {no1} distintos · {_resumen(o1)}", "modelos": [m1]}
    if v1 != "igual":
        return r
    # Segunda opinión obligatoria, con OTRO modelo
    m2, o2 = _preguntar(MODELOS_JUEZ, partes, excepto=m1)
    if not o2:  # Google suele estar saturado unos segundos: se espera y se intenta una vez más antes de rendirse
        import time
        time.sleep(25)
        m2, o2 = _preguntar(MODELOS_JUEZ, partes, excepto=m1)
    if not o2:
        r.update(veredicto="incierto", razon="la 1.ª IA dice que es el mismo, pero no hubo 2.ª IA para confirmar", sin_ia=True)
        return r
    v2, c2, si2, no2 = _veredicto_codigo(o2, f)
    r["modelos"].append(m2)
    r["pruebas"] = f"[{m1}+{m2}] " + r["pruebas"].split("] ", 1)[-1] + f" · 2.ª IA: {si2} iguales, {no2} distintos"
    if v2 != "igual":
        r.update(veredicto="incierto", razon=f"las IA no están de acuerdo ({m2}: {str(o2.get('razon') or v2)[:120]})")
    return r


# ---------------------------------------------------------------- 4. FOTOS DE UN CANDIDATO (con variantes y precios)
def fotos_cj(tok, cj_get, pid, foto_principal=None):
    """Foto principal + fotos de cada variante con su precio. Devuelve (lista[(url, etiqueta, vid)], detalle)."""
    d = (cj_get(tok, "/product/query", pid=pid).get("data") or {})
    out, vistas = [], set()
    principal = foto_principal or d.get("bigImage")
    if principal:
        out.append((principal, "foto principal", None))
        vistas.add(principal)
    for v in d.get("variants") or []:
        u = v.get("variantImage")
        if u and u not in vistas:
            vistas.add(u)
            etq = f"variante {str(v.get('variantNameEn') or v.get('variantKey') or '')[:40]} · {v.get('variantSellPrice')} USD"
            out.append((u, etq, v.get("vid")))
    return out[:7], d


def decidir(capturas, f, candidatos, tok=None, cj_get=None, bajar=None, log=print):
    """Recorre los candidatos (ya filtrados) y devuelve (elegido, decision, mejor_incierto).
    elegido: candidato con veredicto 'igual' (y 'vid' de la variante del video si es de CJ)."""
    bajar = bajar or ia.bajar_imagen
    mejor_incierto, sin_ia = None, 0
    for c in candidatos:
        if c.get("pid") and tok and cj_get:
            lista, _ = fotos_cj(tok, cj_get, c["pid"], c.get("img"))
        else:
            lista = [(c.get("img"), "foto del proveedor", None)]
        fotos, vids = [], []
        for u, etq, vid in lista:
            b = bajar(u) if u else None
            if b:
                fotos.append((b, etq))
                vids.append((u, vid))
        r = juzgar(capturas, f, fotos)
        log(f"  juez · '{str(c.get('nombre', ''))[:50]}': {r['veredicto'].upper()} ({r.get('confianza', 0)}%) · {r.get('razon', '')[:120]}")
        if r.get("pruebas"):
            log(f"     {r['pruebas'][:230]}")
        if r.get("sin_ia"):
            sin_ia += 1
        if r["veredicto"] == "igual":
            k = r.get("foto", -1)
            el = dict(c)
            if 0 <= k < len(vids):
                el["img"], el["vid"] = vids[k][0], vids[k][1] or c.get("vid")
            el["piezas_proveedor"] = r.get("piezas_proveedor")
            return el, r, None
        if r["veredicto"] == "incierto" and (mejor_incierto is None or r.get("confianza", 0) > mejor_incierto[1].get("confianza", 0)):
            mejor_incierto = (c, r)
    return None, {"sin_ia": sin_ia, "revisados": len(candidatos)}, mejor_incierto


def alerta_piezas(f, elegido):
    """Si el video vende un pack y el proveedor una pieza (o al revés), el costo no es comparable: avisar."""
    try:
        pv = int(elegido.get("piezas_proveedor") or 0)
    except (TypeError, ValueError):
        pv = 0
    pf = (f.get("venta") or {}).get("piezas") or 1
    if pv and pf and pv != pf:
        return (f"El video muestra {pf} pieza(s) y la variante del proveedor trae {pv}: el precio de venta debe ser por "
                f"{pf} pieza(s). Revisa el costo antes de publicar.")
    return ""
