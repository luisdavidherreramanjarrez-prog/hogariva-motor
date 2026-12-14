"""Aprendizaje propio con NUESTROS resultados (Luis, 12-dic): "lo que funciona se replica, lo que no, no, y entender POR QUÉ".

aprender.py aprende de las decisiones de Luis y retro.py de los videos de TikTok que la búsqueda mira.
Este aprende de lo que pasa con lo que NOSOTROS publicamos y vendemos:

1. BITÁCORA. Cada producto de la tienda y cada reel publicado queda anotado con todo lo que se puede medir de él:
   - producto: subnicho, problema que ataca, tipo de clienta (subtipo del ICP), precio, carril A/B, puntaje,
     si el video de origen era de IA, intención de compra en los comentarios.
   - reel: hora y día, duración, tipo de gancho, hashtags, palabra del CTA, rótulos, subtítulos, IA,
     y el producto con su problema y su clienta.
   Y sus resultados: ventas (Shopify) y, del reel, alcance, guardados, compartidos, comentarios y LEADS
   (comentarios con la palabra clave) por cada 1.000 personas alcanzadas.
2. COMPARACIÓN. Para cada cosa anotada compara los grupos (ej. reels de 15-30 s contra 30-60 s) y anota la
   diferencia solo si hay casos suficientes (nunca un caso suelto se vuelve regla):
   - observación: el grupo tiene al menos MIN casos y la diferencia es grande;
   - confirmado: lo mismo con 3 veces más casos.
3. POR QUÉ. Para cada producto que no vende dice en qué paso del camino se cae:
   nadie lo vio (gancho/hora) → lo vieron pero nadie pidió (contenido/CTA) → pidieron pero no compraron
   (precio, página o confianza).
4. SE USA. Lo confirmado entra solo a: los textos de la página (ficha_producto), los textos del reel (preparar)
   y la búsqueda de productos (descubrir busca más de la familia de lo que vende).
5. AVISA. Los lunes, o cuando algo pasa a confirmado, le manda a Luis el resumen por Telegram.

Todo queda en bm.conocimiento (ámbito 'resultados') y en bm.bitacora. Memoria que crece: no se borra la bitácora.
Costo: la clasificación de cada producto (problema y clienta) es 1 llamada de IA gratis (Groq), una sola vez.
"""
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

MEDIOS = Path(os.environ.get("MEDIOS_DIR", "/medios"))
MIN = {"producto": 4, "video": 6}       # casos mínimos por grupo para anotar algo
CONFIRMA = 3                            # confirmado = MIN x 3 casos
DIF_MIN = 0.15                          # 15 puntos de diferencia contra el promedio
DIAS_PRODUCTO = 14                      # un producto se juzga después de 14 días en la tienda
HORAS_VIDEO = 48                        # un reel se mide después de 48 horas
BOGOTA = timezone(timedelta(hours=-5))

PROBLEMAS = ["suciedad y limpieza difícil", "desorden y falta de espacio", "cocinar toma mucho tiempo",
             "plagas e insectos", "humedad y malos olores", "incomodidad y cansancio", "seguridad de la casa",
             "cuidado de la ropa", "cuidado de mascotas", "gastar de más", "la casa se ve fea o vieja"]
CLIENTAS = ["mamá con hijos pequeños", "ama de casa que cocina a diario", "mujer que trabaja fuera y tiene poco tiempo",
            "mujer de 50+ que busca comodidad", "dueña de mascota", "vive en apartamento pequeño"]

DIMS_PRODUCTO = {"subnicho": "subnicho", "problema": "problema que ataca", "clienta": "tipo de clienta",
                 "precio": "precio", "carril": "carril de validación", "video_ia": "video de origen",
                 "intencion": "intención de compra en comentarios"}
DIMS_VIDEO = {"franja": "hora de publicación", "dia": "día", "duracion": "duración del reel", "gancho": "tipo de gancho",
              "hashtags": "cantidad de hashtags", "rotulos": "rótulos en el video", "subtitulos": "subtítulos",
              "video_ia": "video con IA", "problema": "problema que ataca", "clienta": "tipo de clienta",
              "subnicho": "subnicho"}

SQL = """CREATE TABLE IF NOT EXISTS bm.bitacora (
  tipo text NOT NULL, ref text NOT NULL, producto text, atributos jsonb NOT NULL, resultados jsonb,
  creado timestamptz NOT NULL DEFAULT now(), medido timestamptz, PRIMARY KEY (tipo, ref));
CREATE TABLE IF NOT EXISTS bm.clasificacion_producto (
  titulo text PRIMARY KEY, problema text, clienta text, creado timestamptz NOT NULL DEFAULT now());"""


# ---------- tramos: convertir números en grupos comparables ----------

def tramo(n, cortes, unidad=""):
    if n is None:
        return None
    for c in cortes:
        if n <= c:
            return f"hasta {c:g}{unidad}"
    return f"más de {cortes[-1]:g}{unidad}"


def tipo_gancho(g):
    g = (g or "").strip().lower()
    if not g:
        return "sin gancho"
    if "?" in g or g.startswith("¿"):
        return "pregunta"
    if re.search(r"\d", g):
        return "con número"
    if re.match(r"(si |cuando |tú también|te pasa|odias|cansada|harta|deja de|no más|adiós)", g):
        return "dolor directo"
    if re.match(r"(mira|esto|así|nadie|el truco|el secreto|lo que)", g):
        return "curiosidad"
    return "afirmación"


def franja(dt):
    h = dt.astimezone(BOGOTA).hour
    return f"{h - h % 2:02d}-{h - h % 2 + 2:02d} h"


DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


# ---------- 1. bitácora ----------

def atributos_producto(n, fila=None, clasif=None, subnicho=""):
    """n: producto de Shopify {title, precio}; fila: su fila del tablero (n8n); clasif: {problema, clienta}."""
    fila, clasif = fila or {}, clasif or {}
    det = fila.get("detalle") if isinstance(fila.get("detalle"), dict) else {}
    try:
        intencion = float(str(fila.get("intencion_compra") or det.get("intencion_compra") or "").replace("%", ""))
    except ValueError:
        intencion = None
    try:
        precio = float(n.get("precio") or 0) or None
    except (TypeError, ValueError):
        precio = None
    return {"subnicho": subnicho or None, "problema": clasif.get("problema"), "clienta": clasif.get("clienta"),
            "precio": tramo(precio, [60000, 90000, 130000], " COP"),
            "carril": det.get("carril") or fila.get("carril") or ("estricto" if fila else None),
            "video_ia": ("IA" if det.get("video_ia") or det.get("por_confirmar") else "real") if fila else None,
            "intencion": tramo(intencion, [10, 20, 35], "%")}


def resultado_producto(ventas, creado, ahora=None):
    """None si el producto todavía es muy nuevo para juzgarlo."""
    ahora = ahora or datetime.now(timezone.utc)
    dias = (ahora - creado).days
    if dias < DIAS_PRODUCTO:
        return None
    v = ventas or {}
    return {"dias": dias, "pedidos": int(v.get("pedidos") or 0), "cop": float(v.get("cop") or 0),
            "exito": int((v.get("pedidos") or 0) > 0)}


def atributos_video(m, t, clasif=None, subnicho=""):
    """m: manifiesto.json del reel; t: textos.json."""
    pub = (m.get("publicaciones") or {}).get("instagram") or {}
    try:
        dt = datetime.strptime(pub.get("fecha", ""), "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        dt = None
    ed = m.get("edicion") or {}
    dur = (m.get("origen") or {}).get("duracion")
    clasif = clasif or {}
    return {"franja": franja(dt) if dt else None, "dia": DIAS[dt.astimezone(BOGOTA).weekday()] if dt else None,
            "duracion": tramo(dur, [15, 30, 60], " s"), "gancho": tipo_gancho(ed.get("gancho")),
            "hashtags": str(len(t.get("hashtags") or [])), "rotulos": "sí" if ed.get("rotulos") else "no",
            "subtitulos": "sí" if re.match(r"\d+ frases", str((m.get("pasos") or {}).get("subtitulos") or "")) else "no",
            "video_ia": "sí" if m.get("tiene_ia") else "no", "problema": clasif.get("problema"),
            "clienta": clasif.get("clienta"), "subnicho": subnicho or None,
            "_gancho": ed.get("gancho"), "_palabra": ed.get("palabra"), "_fecha": pub.get("fecha")}


def resultado_video(insights, comentarios, palabra="PRECIO"):
    """insights: {reach, saved, shares, comments, views}; comentarios: textos. Éxito = leads por cada 1.000 alcanzadas."""
    alcance = int(insights.get("reach") or 0)
    p = (palabra or "PRECIO").lower()
    if comentarios is None:  # sin el texto de los comentarios (Zernio): cada comentario cuenta como interesada
        leads = int(insights.get("comments") or 0)
    else:
        leads = sum(1 for c in comentarios if p in c.lower() or "precio" in c.lower() or "link" in c.lower())
    return {"alcance": alcance, "vistas": int(insights.get("views") or 0), "guardados": int(insights.get("saved") or 0),
            "compartidos": int(insights.get("shares") or 0), "comentarios": int(insights.get("comments") or 0),
            "leads": leads, "leads_x_mil": round(leads * 1000 / alcance, 2) if alcance else 0.0}


# ---------- 2. comparación ----------

def comparar(registros, dims, exito, minimo):
    """registros: [{"atributos", "resultados"}]; exito(resultados) -> 0/1 o número.
    Devuelve hallazgos: el grupo que se separa del promedio, con su evidencia."""
    rs = [r for r in registros if r.get("resultados") is not None]
    if len(rs) < minimo * 2:
        return []
    total = sum(exito(r["resultados"]) for r in rs) / len(rs)
    out = []
    for dim, nombre in dims.items():
        grupos = {}
        for r in rs:
            v = (r.get("atributos") or {}).get(dim)
            if v:
                grupos.setdefault(v, []).append(exito(r["resultados"]))
        validos = {k: (sum(xs) / len(xs), len(xs)) for k, xs in grupos.items() if len(xs) >= minimo}
        if len(validos) < 2:
            continue  # sin al menos dos grupos con casos suficientes no hay contra qué comparar
        escala = max(total, 0.01)
        for valor, (tasa, n) in validos.items():
            dif = tasa - total
            relativa = tasa / escala
            if abs(dif) >= DIF_MIN * (1 if total <= 1 else total) and (relativa >= 1.5 or relativa <= 0.67):
                out.append({"dimension": dim, "nombre": nombre, "valor": valor, "tasa": round(tasa, 3), "casos": n,
                            "promedio": round(total, 3), "mejor": dif > 0,
                            "tipo": "confirmado" if n >= minimo * CONFIRMA else "observacion"})
    return sorted(out, key=lambda h: (h["tipo"] != "confirmado", -abs(h["tasa"] - h["promedio"])))


def enunciado(h, que):
    signo = "funciona MEJOR" if h["mejor"] else "funciona PEOR"
    if que == "Reels":
        med = lambda x: f"{x:g} leads por cada 1.000 personas"
    else:
        med = lambda x: f"{x:.0%} vendieron"
    return (f"{que}: {h['nombre']} = '{h['valor']}' {signo} ({med(h['tasa'])} contra {med(h['promedio'])} "
            f"de promedio, {h['casos']} casos)")


# ---------- 3. por qué ----------

def diagnostico(prod, videos):
    """En qué paso del camino se cae un producto: la respuesta al 'por qué' para decidir qué cambiar."""
    r = prod.get("resultados") or {}
    if r.get("exito"):
        return "vende: replicar (mismo problema, misma clienta, mismo tipo de video)"
    vs = [v["resultados"] for v in videos if v.get("resultados")]
    if not vs:
        return "no tuvo reel medido: sin datos para saber por qué (¿se publicó?)"
    alcance = sum(v["alcance"] for v in vs)
    leads = sum(v["leads"] for v in vs)
    if alcance < 1000 * len(vs):
        return "casi nadie lo vio: falla el gancho de los primeros 3 segundos o la hora"
    if leads == 0 or leads * 1000 / alcance < 1:
        return "lo vieron pero nadie lo pidió: el video no mostró el dolor o el CTA no convenció"
    return f"pidieron ({leads} leads) pero no compraron: revisar precio, página o confianza (atención de DMs)"


# ---------- 4. se usa ----------

def lecciones(db, limite=6):
    """Texto corto con lo aprendido para meter en los prompts de la IA. Vacío si todavía no hay nada."""
    try:
        fs = db.execute("SELECT tipo, enunciado FROM bm.conocimiento WHERE ambito = 'resultados' "
                        "AND tipo IN ('confirmado', 'observacion') ORDER BY (tipo = 'confirmado') DESC, actualizado DESC "
                        "LIMIT %s", (limite,)).fetchall()
    except Exception:
        return ""
    if not fs:
        return ""
    return "LO QUE YA APRENDIMOS CON NUESTRAS VENTAS (úsalo):\n" + "\n".join(
        f"- {'[confirmado] ' if t == 'confirmado' else '[observación] '}{e}" for t, e in fs)


def lecciones_texto():
    """Para quien no tiene conexión abierta: nunca falla (sin base devuelve '')."""
    try:
        from trabajador import cola
        with cola.conectar() as db:
            return lecciones(db)
    except Exception:
        return ""


def consultas_ganadoras(db, n=4):
    """Búsquedas de la familia de lo que de verdad vendió (para descubrir): lo que funciona se replica."""
    try:
        fs = db.execute("SELECT titulo FROM bm.precios_tienda WHERE COALESCE((ventas->>'pedidos')::int, 0) > 0 "
                        "ORDER BY (ventas->>'pedidos')::int DESC LIMIT %s", (n,)).fetchall()
    except Exception:
        return []
    out = []
    for (t,) in fs:
        w = [x for x in re.findall(r"[a-záéíóúñ]+", str(t).lower()) if len(x) > 2][:4]
        if w:
            out.append(" ".join(w))
    return out


# ---------- recoger datos ----------

def clasificar(db, titulo, ia=None):
    """Problema que ataca y tipo de clienta (una sola vez por producto, con IA gratis)."""
    r = db.execute("SELECT problema, clienta FROM bm.clasificacion_producto WHERE titulo = %s", (titulo,)).fetchone()
    if r:
        return {"problema": r[0], "clienta": r[1]}
    if ia is None:
        return {}
    o = ia.texto(f"""Producto de una tienda para el hogar (clientas: mujeres hispanohablantes de 30+): {titulo}
Elige el problema PRINCIPAL que resuelve, UNO de: {json.dumps(PROBLEMAS, ensure_ascii=False)}
y la clienta que MÁS lo necesita, UNA de: {json.dumps(CLIENTAS, ensure_ascii=False)}
Responde SOLO JSON: {{"problema": "...", "clienta": "..."}} (escríbelos igual que en las listas)""")
    o = o if isinstance(o, dict) else {}
    p = o.get("problema") if o.get("problema") in PROBLEMAS else None
    c = o.get("clienta") if o.get("clienta") in CLIENTAS else None
    if p or c:
        db.execute("INSERT INTO bm.clasificacion_producto (titulo, problema, clienta) VALUES (%s,%s,%s) "
                   "ON CONFLICT (titulo) DO NOTHING", (titulo, p, c))
    return {"problema": p, "clienta": c}


def parecido(a, b):
    wa = set(re.findall(r"[a-záéíóúñ0-9]{3,}", str(a).lower()))
    wb = set(re.findall(r"[a-záéíóúñ0-9]{3,}", str(b).lower()))
    return len(wa & wb) / max(len(wa | wb), 1)


def ig_medir(media_id):
    """Insights y comentarios del reel (Instagram con inicio de sesión de Instagram). {} si no hay token."""
    import requests
    tok, ver = os.environ.get("IG_TOKEN"), os.environ.get("GRAPH_VERSION", "v25.0")
    if not tok:
        return None
    base = f"https://graph.instagram.com/{ver}/{media_id}"
    r = requests.get(base + "/insights", params={"metric": "reach,saved,shares,comments,views", "access_token": tok}, timeout=30)
    ins = {d["name"]: (d.get("values") or [{}])[0].get("value", 0) for d in (r.json() or {}).get("data") or []}
    cs = requests.get(base + "/comments", params={"fields": "text", "limit": 100, "access_token": tok}, timeout=30)
    return ins, [c.get("text", "") for c in (cs.json() or {}).get("data") or []]


def reels_publicados():
    for mf in MEDIOS.glob("*/manifiesto.json"):
        try:
            m = json.loads(mf.read_text(encoding="utf-8"))
            t = json.loads((mf.parent / "textos.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        pub = (m.get("publicaciones") or {}).get("instagram") or {}
        if pub.get("estado") == "publicado" and pub.get("id"):
            yield mf.parent.name, m, t, pub


def anotar(db, tipo, ref, producto, atr, res):
    db.execute("INSERT INTO bm.bitacora (tipo, ref, producto, atributos, resultados, medido) VALUES (%s,%s,%s,%s,%s,%s) "
               "ON CONFLICT (tipo, ref) DO UPDATE SET atributos = EXCLUDED.atributos, resultados = "
               "COALESCE(EXCLUDED.resultados, bm.bitacora.resultados), medido = COALESCE(EXCLUDED.medido, bm.bitacora.medido)",
               (tipo, ref, producto, json.dumps(atr, ensure_ascii=False),
                json.dumps(res, ensure_ascii=False) if res is not None else None, datetime.now(timezone.utc) if res else None))


def guardar(db, hallazgos):
    """Reemplaza lo aprendido de resultados (se recalcula entero con TODA la bitácora). Devuelve los confirmados nuevos."""
    antes = {e for (e,) in db.execute("SELECT enunciado FROM bm.conocimiento WHERE ambito = 'resultados' "
                                      "AND tipo = 'confirmado'").fetchall()}
    db.execute("DELETE FROM bm.conocimiento WHERE ambito = 'resultados'")
    nuevos = []
    for que, h in hallazgos:
        e = enunciado(h, que)
        db.execute("INSERT INTO bm.conocimiento (tipo, enunciado, ambito, evidencia, veces_confirmado) "
                   "VALUES (%s, %s, 'resultados', %s, %s)",
                   (h["tipo"], e, json.dumps(h, ensure_ascii=False), h["casos"] if h["tipo"] == "confirmado" else 0))
        if h["tipo"] == "confirmado" and e not in antes:
            nuevos.append(e)
    return nuevos


def main():
    from trabajador import cola, finanzas, avisar
    try:
        import ia
    except Exception:
        ia = None
    notas = []
    with cola.conectar() as db:
        db.execute(SQL)
        # productos de la tienda + su fila del tablero + sus ventas
        tok = finanzas.token()
        d = finanzas.gql(tok, """{ products(first: 150, query: "status:active") { nodes { id title createdAt
            variants(first: 1) { nodes { price } } sub: metafield(namespace: "hogariva", key: "subnicho") { value } } } }""", {}) or {}
        prods = (d.get("products") or {}).get("nodes") or []
        ventas = {sid: v for sid, v in db.execute("SELECT shopify_id, ventas FROM bm.precios_tienda").fetchall()}
        try:
            from trabajador import n8n_tablas
            with n8n_tablas.conectar() as n8n:
                tablero = n8n_tablas.filas(n8n, "Candidatos supervisor", "upper(estado) IN ('APROBADO', 'PUBLICADO')", (), limite=2000)
        except Exception as e:
            tablero = []
            notas.append(f"sin tablero ({str(e)[:60]})")
        info = {}
        for n in prods:
            fila = max(tablero, key=lambda f: parecido(f.get("producto"), n["title"]), default=None)
            fila = fila if fila and parecido(fila.get("producto"), n["title"]) >= 0.4 else None
            clasif = clasificar(db, n["title"], ia)
            sub = (n.get("sub") or {}).get("value") or ""
            precio = ((n.get("variants") or {}).get("nodes") or [{}])[0].get("price")
            atr = atributos_producto({"precio": precio}, fila, clasif, sub)
            creado = datetime.fromisoformat(n["createdAt"].replace("Z", "+00:00"))
            res = resultado_producto(ventas.get(n["id"]), creado)
            anotar(db, "producto", n["id"], n["title"], atr, res)
            info[n["title"]] = (clasif, sub)
        # reels publicados, medidos después de 48 h
        medidos = 0
        for carpeta, m, t, pub in reels_publicados():
            titulo = m.get("producto") or ""
            clasif, sub = max(info.items(), key=lambda kv: parecido(kv[0], titulo), default=("", ({}, "")))[1]
            atr = atributos_video(m, t, clasif, sub)
            res = None
            try:
                fecha = datetime.strptime(pub.get("fecha", ""), "%Y-%m-%dT%H:%M:%S%z")
                if datetime.now(timezone.utc) - fecha >= timedelta(hours=HORAS_VIDEO):
                    if pub.get("via") == "zernio":  # publicado por Zernio: métricas de Zernio (sin texto de comentarios)
                        sys.path.insert(0, str(RAIZ / "contenido"))
                        import zernio
                        r = (zernio.metricas(pub["id"]), None)
                    else:
                        r = ig_medir(pub["id"])
                    if r:
                        res = resultado_video(r[0], r[1], atr.get("_palabra"))
                        medidos += 1
            except Exception as e:
                notas.append(f"no pude medir el reel {carpeta} ({str(e)[:60]})")
            anotar(db, "video", pub["id"], titulo, atr, res)
        # comparar con TODA la bitácora (la memoria crece, no se borra)
        regs = [{"producto": p, "atributos": a, "resultados": r, "tipo": t}
                for t, p, a, r in db.execute("SELECT tipo, producto, atributos, resultados FROM bm.bitacora").fetchall()]
        rp = [r for r in regs if r["tipo"] == "producto"]
        rv = [r for r in regs if r["tipo"] == "video"]
        hallazgos = [("Productos", h) for h in comparar(rp, DIMS_PRODUCTO, lambda x: x["exito"], MIN["producto"])]
        hallazgos += [("Reels", h) for h in comparar(rv, DIMS_VIDEO, lambda x: x["leads_x_mil"], MIN["video"])]
        nuevos = guardar(db, hallazgos)
        por_que = []
        for p in rp:
            if p["resultados"] and not p["resultados"].get("exito"):
                vs = [v for v in rv if parecido(v["producto"], p["producto"]) >= 0.5]
                por_que.append(f"• {p['producto'][:45]}: {diagnostico(p, vs)}")
    juzgados = sum(1 for r in rp if r["resultados"])
    resumen = (f"🧠 Aprendizaje propio\nBitácora: {len(rp)} productos ({juzgados} con 14+ días) · {len(rv)} reels "
               f"({sum(1 for r in rv if r['resultados'])} medidos)\n")
    if hallazgos:
        resumen += "\nLo que se ve:\n" + "\n".join("• " + enunciado(h, q) for q, h in hallazgos[:8])
    else:
        faltan_p = max(MIN["producto"] * 2 - juzgados, 0)
        resumen += (f"\nTodavía sin conclusiones: hacen falta al menos {MIN['producto'] * 2} productos juzgados "
                    f"(faltan {faltan_p}) y {MIN['video'] * 2} reels medidos. Se sigue anotando todo.")
    if por_que:
        resumen += "\n\nPor qué no venden:\n" + "\n".join(por_que[:8])
    lunes = datetime.now(BOGOTA).weekday() == 0
    if nuevos or (lunes and os.environ.get("TIPO_TAREA") == "aprendizaje"):
        if nuevos:
            resumen = "🆕 Regla confirmada:\n" + "\n".join("• " + e for e in nuevos) + "\n\n" + resumen
        avisar.enviar(resumen)
    json.dump({"nota": f"{len(rp)} productos · {len(rv)} reels · {len(hallazgos)} hallazgos · {len(nuevos)} confirmados nuevos"
               + (" · " + " · ".join(notas) if notas else ""), "resumen": resumen},
              open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
