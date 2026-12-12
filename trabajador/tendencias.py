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

# Parámetros según la FASE del negocio (motor/fases.py: testeo flexible, escalamiento exigente)
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent / "motor"))
import fases  # noqa: E402

P = fases.P()


def usar_fase(nombre):
    """Cambia los parámetros en uso (testeo o escalamiento)."""
    P.clear()
    P.update(fases.P(nombre))
    P["fase"] = nombre
    return P


P["fase"] = fases.fase_actual()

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


PESOS = {"vph": 40, "comp": 25, "guard": 20, "coment": 15}  # los ajusta retro.py con lo que de verdad creció
REF = {"vph": 3000, "comp": 0.01, "guard": 0.01, "coment": 0.005}  # valor que da el puntaje completo de cada señal


def cargar_pesos(db):
    """Usa los pesos aprendidos (bm.pesos_prediccion) si existen; si no, los de fábrica."""
    try:
        f = db.execute("SELECT pesos FROM bm.pesos_prediccion ORDER BY fecha DESC LIMIT 1").fetchone()
        if f and set(f[0]) == set(PESOS):
            PESOS.update({k: float(w) for k, w in f[0].items()})
    except Exception:
        pass
    return PESOS


def prediccion(v, ahora=None):
    """0-100. Señales tempranas de que un video va a crecer para el tiempo que lleva publicado: vistas por hora,
    compartidos, guardados y comentarios por vista. Los pesos se aprenden (retro.py)."""
    ahora = ahora or time.time()
    vistas = int(v.get("play_count") or 0)
    if vistas <= 0:
        return 0
    x = {"vph": vistas / horas(v, ahora), "comp": int(v.get("share_count") or 0) / vistas,
         "guard": int(v.get("collect_count") or 0) / vistas, "coment": int(v.get("comment_count") or 0) / vistas}
    return round(sum(min(PESOS[k], PESOS[k] * x[k] / REF[k]) for k in PESOS), 1)


def es_candidato_e3(v, ahora=None):
    ahora = ahora or time.time()
    dias = horas(v, ahora) / 24
    vistas = int(v.get("play_count") or 0)
    coment = int(v.get("comment_count") or 0)
    if dias <= P["e3_max_dias"]:
        fl = P.get("flexible") or {}  # el piso es el del carril flexible: el estricto se decide con los comentarios
        minimo = min(P["e3_min_comentarios"], fl.get("e3_min_comentarios", P["e3_min_comentarios"]))
        ratio = min(P.get("e3_min_coment_por_vista") or 0, fl.get("e3_min_coment_por_vista", P.get("e3_min_coment_por_vista") or 0))
        return coment >= minimo and (vistas <= 0 or coment / vistas >= ratio)
    return dias >= P["e3_viejo_dias"] and vistas <= P["e3_viejo_max_vistas"] and coment >= P["e3_viejo_min_comentarios"]  # viejo casi sin distribución: nadie lo resubió


TIENDA_FISICA = ("mueble", "decoracion", "almacen", "ferreteria", "boutique", "bazar", "distribuidora", "mayorista",
                 "showroom", "sucursal", "shopt", "importadora", "comercial ", "colchon", "fabrica", "taller", "tapiceria",
                 "carpinteria", "ebanisteria")
# Personajes y marcas con licencia: venderlos sin permiso trae reclamos y cierres de cuenta (11-dic, cama Paw Patrol).
PERSONAJES = ("paw patrol", "patrulla canina", "disney", "marvel", "frozen", "stitch", "mickey", "minnie", "hello kitty",
              "sanrio", "kuromi", "cinnamoroll", "pokemon", "pikachu", "barbie", "spiderman", "spider-man", "hombre arana",
              "batman", "superman", "avengers", "star wars", "harry potter", "bluey", "peppa", "minecraft", "mario bros",
              "sonic", "toy story", "nike", "adidas", "louis vuitton", "gucci", "chanel", "stanley")


def tiene_licencia(*textos):
    import unicodedata
    t = " ".join(str(x or "") for x in textos).lower()
    t = " " + "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c)) + " "
    return any(re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", t) for w in PERSONAJES)


def es_tienda_o_marca(v):
    """Videos de tiendas físicas o marcas con local: Luis no quiere problemas con ellas (10-dic)."""
    if v.get("is_ad") or v.get("_tipo") in ("tienda_fisica", "hecho_en_casa"):
        return True
    a = v.get("author") or {}
    quien = " ".join(str(x or "") for x in (a.get("nickname"), a.get("unique_id"))).lower()
    import unicodedata
    quien = "".join(c for c in unicodedata.normalize("NFKD", quien) if not unicodedata.combining(c))
    return any(w.strip() in quien for w in TIENDA_FISICA)


def nombrar_productos(videos, ia):
    """La IA (modelo rápido, gratis) dice qué producto del hogar muestra cada video y QUIÉN lo publica
    (vendedor online, tienda física o marca con local, hecho en casa, consejo). Agrupa sin inventar."""
    out = {}
    por_id = {str(v["video_id"]): v for v in videos}
    for i in range(0, len(videos), 40):
        lote = videos[i:i + 40]
        lista = "\n".join(f'{v["video_id"]}: @{(v.get("author") or {}).get("unique_id", "")} '
                          f'({(v.get("author") or {}).get("nickname", "")}): {str(v.get("title") or "")[:160]}' for v in lote)
        o = ia.texto("Cada línea es un video de TikTok (id: @cuenta (nombre): texto). Para cada uno di:\n"
                     '"p": qué PRODUCTO físico para el hogar se vende, con un nombre corto y genérico en español (máx 5 palabras, '
                     "sin marcas, el mismo nombre para el mismo producto). Solo cuentan artículos que se compran a un proveedor y "
                     "se envían por paquetería (aparatos, organizadores, textiles, utensilios). NO cuentan ingredientes, comida, "
                     "bebidas, productos de limpieza o químicos de supermercado (vinagre, bicarbonato, detergente, cloro), plantas, "
                     'mascotas ni servicios: en esos casos usa "".\n'
                     '"t": quién lo publica: "online" (vendedor por internet o creador que recomienda), "tienda_fisica" (almacén, '
                     'mueblería o marca con local que muestra su tienda o sus muebles), "hecho_en_casa" (lo fabricó o cosió la persona, '
                     'tutorial DIY) u "otro".\n'
                     'Responde SOLO JSON {"id": {"p": "producto", "t": "online"}}.\n' + lista)
        if isinstance(o, dict):
            for k, val in o.items():
                if isinstance(val, dict):
                    out[str(k)] = str(val.get("p") or "").strip().lower()
                    if str(k) in por_id:
                        por_id[str(k)]["_tipo"] = str(val.get("t") or "").strip().lower()
                else:
                    out[str(k)] = str(val or "").strip().lower()
    return out


NO_SE_VENDE = ("vinagre", "bicarbonato", "detergente", "cloro", "jabon liquido", "limon", "sal ", "aceite de cocina",
               "alcohol", "agua oxigenada", "suavizante")


def se_puede_vender(nombre):
    """Respaldo por si la IA igual nombra un ingrediente o producto de supermercado (ej. "vinagre blanco")."""
    n = " " + " ".join(sorted(_palabras(nombre))) + " "
    return bool(nombre) and not any((" " + w.rstrip("s").strip() + " ") in n or w.strip() == nombre.strip()
                                    for w in NO_SE_VENDE)


def agrupar(videos, nombres, ahora=None):
    ahora = ahora or time.time()
    grupos = {}
    for v in videos:
        prod = nombres.get(str(v["video_id"]), "")
        if (not se_puede_vender(prod) or es_tienda_o_marca(v) or tiene_licencia(prod, v.get("title"), v.get("desc"))
                or (P.get("e1_dias") and horas(v, ahora) / 24 > P["e1_dias"])):
            continue
        grupos.setdefault(prod, []).append(v)
    return grupos


def calificar_e1(vs, ahora=None):
    """(puntaje 0-100, detalle) o (None, motivo) si no pasa los parámetros."""
    ahora = ahora or time.time()
    todos = vs
    vs = [v for v in todos if not P.get("e1_dias") or horas(v, ahora) <= P["e1_dias"] * 24]  # sin ventana en testeo
    if not vs:
        return None, f"sin videos de los últimos {P['e1_dias']} días", {"videos": len(todos)}
    creadores = {((v.get("author") or {}).get("unique_id") or "") for v in vs} - {""}
    vel = [int(v.get("play_count") or 0) / max(1.0, horas(v, ahora) / 24) for v in vs]
    med = statistics.median(vel) if vel else 0
    sat = sum(1 for v in todos if int(v.get("play_count") or 0) >= 1_000_000) / len(todos)  # quemado = también lo viejo
    comp = statistics.median([int(v.get("share_count") or 0) / max(1, int(v.get("play_count") or 0)) for v in vs])
    det = {"creadores": len(creadores), "videos": len(vs), "videos_total": len(todos), "vel_mediana": round(med), "saturacion": round(sat, 2), "comparte": round(comp, 4)}
    fuerte = P.get("e1_un_creador_vel") and len(creadores) == 1 and med >= P["e1_un_creador_vel"]
    if len(creadores) < P["e1_min_creadores"] and not fuerte:
        return None, f"pocos creadores ({len(creadores)})", det
    if med < P["e1_min_vel_mediana"]:
        return None, f"crece lento ({round(med)} vistas/día)", det
    if sat > P["e1_max_saturacion"]:
        return None, f"ya saturado ({sat:.0%} de videos con +1 millón)", det
    return puntaje_e1(det), ("en tendencia (1 creador, video fuerte)" if fuerte else "en tendencia"), det


def puntaje_e1(det):
    return round(min(40, 40 * det["creadores"] / 8) + min(30, 30 * det["vel_mediana"] / 50000)
                 + min(20, 20 * det["comparte"] / 0.01) + 10 * (1 - det["saturacion"]), 1)


def unificar_nombres(nombres, umbral=0.5):
    """La IA nombra cada video por separado y el mismo producto sale con nombres distintos ("cepillo eléctrico de
    limpieza" / "cepillo de limpieza eléctrico"): eso partía un producto en varios de 1 creador. Se juntan los
    nombres parecidos bajo el más usado."""
    from collections import Counter
    cuenta = Counter(n for n in nombres.values() if n)
    canon = {}
    for n, _ in cuenta.most_common():
        destino = next((c for c in dict.fromkeys(canon.values()) if parecido(n, c) >= umbral), n)
        canon[n] = destino
    return {k: canon.get(v, v) for k, v in nombres.items()}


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
    # Testeo: si no llegan los que se piden, se completa con los que quedaron cerca (no saturados, con video nuevo),
    # marcados como "relleno". La validación decide si sirven; así nunca se queda el día en cero.
    if P.get("relleno") and len(res) < cuantos:
        cerca = []
        for d in descartes:
            if not str(d.get("motivo", "")).startswith(("pocos creadores", "crece lento")):
                continue
            vs = [v for v in agrupar(videos, nombres, ahora).get(d["producto"], [])
                  if str(v["video_id"]) not in vistos and es_candidato_e3(v, ahora)]
            if vs:
                mejor = max(vs, key=lambda v: prediccion(v, ahora))
                det = {k: d[k] for k in ("creadores", "videos", "videos_total", "vel_mediana", "saturacion", "comparte") if k in d}
                cerca.append({"producto": d["producto"], "e1": puntaje_e1(det) if len(det) == 6 else 0,
                              "e3": prediccion(mejor, ahora), "video": mejor, "detalle": det, "relleno": d["motivo"]})
        cerca.sort(key=lambda x: -(x["e1"] + x["e3"]))
        tomados = {x["producto"] for x in cerca[:cuantos - len(res)]}
        res += cerca[:cuantos - len(res)]
        descartes = [d for d in descartes if d["producto"] not in tomados]
    return res[:cuantos], descartes


def con_proveedor(elegidos, buscar_texto, comparar, normal, bajar):
    """Cuello de botella (11-dic): 21 de 23 validaciones caían por "sin proveedor igual al video". Antes de mandar a
    validar se mira, gratis, si AliExpress tiene algo que se PAREZCA de verdad (CLIP entre la portada del video y los
    10 primeros de AliExpress) y se manda primero lo que sí se puede conseguir. No descarta: solo ordena."""
    for x in elegidos:
        x["parecido_proveedor"] = None
        try:
            v = x["video"]
            portada = bajar(v.get("cover") or v.get("origin_cover") or v.get("ai_dynamic_cover") or "")
            lista, _ = buscar_texto(x["producto"], "MX", 10)
            imgs = [c["img"] for c in (normal(y) for y in (lista or [])) if c and c.get("img")]
            if portada and imgs:
                ps = [z for z in (comparar([portada], imgs) or []) if z is not None]
                x["parecido_proveedor"] = max(ps) if ps else None
        except Exception:
            pass
    elegidos.sort(key=lambda x: -(x["e1"] + x["e3"] + x.get("bono_ae", 0) + 40 * (x.get("parecido_proveedor") or 0)))
    return elegidos


LLAVES_PEDIDOS = ("orders", "lastest_volume", "latest_volume", "volume", "sale_count", "salesCount", "tradeCount", "orderCount")


def _entero(x):
    try:
        return int(float(str(x).replace(",", "").replace("+", "").split()[0]))
    except Exception:
        return None


def senal_aliexpress(producto, buscar_texto, pais="MX"):
    """Mejora 4: ¿el producto ya se vende en AliExpress? Pedidos del más vendido entre los 10 primeros resultados.
    None si AliExpress no respondió; pedidos None si AliExpress no entrega ese dato (no se inventa)."""
    try:
        lista, _ = buscar_texto(producto, pais, 10)
    except Exception:
        return None
    if not isinstance(lista, list):
        return None
    pedidos = [n for x in lista if isinstance(x, dict) for k in LLAVES_PEDIDOS if (n := _entero(x.get(k))) is not None]
    return {"resultados": len(lista), "pedidos": max(pedidos) if pedidos else None}


def bono_aliexpress(senal):
    """Hasta 15 puntos extra: 1.000+ pedidos = se vende de verdad. Sin dato = 0 (ni suma ni resta)."""
    if not senal or not senal.get("pedidos"):
        return 0
    return round(min(15, 15 * senal["pedidos"] / 1000), 1)


def con_aliexpress(elegidos, buscar_texto):
    """Agrega la señal de AliExpress a cada producto elegido y reordena por E1 + E3 + bono."""
    for x in elegidos:
        x["aliexpress"] = senal_aliexpress(x["producto"], buscar_texto)
        x["bono_ae"] = bono_aliexpress(x["aliexpress"])
    elegidos.sort(key=lambda x: -(x["e1"] + x["e3"] + x.get("bono_ae", 0)))
    return elegidos


_VACIAS = {"de", "la", "el", "los", "las", "para", "con", "y", "en", "del", "un", "una", "por", "sin", "a", "mini", "pro"}


def _palabras(t):
    import unicodedata
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return {w.rstrip("s") for w in re.findall(r"[a-z0-9]+", t) if len(w) > 2 and w not in _VACIAS}


def parecido(a, b):
    """0 a 1: qué tanto se parecen dos nombres de producto (palabras en común). Pista, no prueba."""
    x, y = _palabras(a), _palabras(b)
    return round(len(x & y) / len(x | y), 2) if x and y else 0.0


def memoria(filas, aprobados, rechazados):
    """Mejora 7: lo que Luis ya decidió. Cada fila de 'Candidatos supervisor' con su estado."""
    m = {"aprobados": [], "rechazados": []}
    for f in filas:
        nombre = f.get("producto") or f.get("nombre") or f.get("titulo")
        e = str(f.get("estado") or "").upper()
        if not nombre:
            continue
        if e in aprobados:
            m["aprobados"].append(str(nombre))
        elif e in rechazados:
            m["rechazados"].append((str(nombre), str(f.get("motivo_rechazo") or "")[:80]))
    return m


def aplicar_memoria(elegidos, mem, umbral=0.5):
    """Parecido a algo que Luis rechazó → fuera (con el porqué). Parecido a algo que aprobó → +10."""
    quedan, fuera = [], []
    for x in elegidos:
        r = max(((parecido(x["producto"], n), n, mot) for n, mot in mem.get("rechazados", [])), default=(0, "", ""))
        if r[0] >= umbral:
            fuera.append({"producto": x["producto"], "motivo": f"parecido a uno que rechazaste: {r[1]}"
                          + (f" ({r[2]})" if r[2] else "")})
            continue
        a = max(((parecido(x["producto"], n), n) for n in mem.get("aprobados", [])), default=(0, ""))
        if a[0] >= umbral:
            x["bono_memoria"], x["parecido_a"] = 10, a[1]
        quedan.append(x)
    quedan.sort(key=lambda x: -(x["e1"] + x["e3"] + x.get("bono_ae", 0) + x.get("bono_memoria", 0)))
    return quedan, fuera


UMBRAL_RECHAZO_VISUAL = 0.85   # se ve casi igual a algo que Luis rechazó
UMBRAL_APROBADO_VISUAL = 0.82


def memoria_visual(elegidos, parecidos):
    """Mejora 7 (por imagen, CLIP): parecidos(url) → [{"tipo","producto","motivo","parecido"}].
    Un % de parecido es pista, no prueba: solo se descarta con un parecido muy alto."""
    quedan, fuera = [], []
    for x in elegidos:
        cover = (x.get("video") or {}).get("cover") or (x.get("video") or {}).get("origin_cover")
        try:
            ps = parecidos(cover) if cover else []
        except Exception:
            ps = []
        rech = max((p for p in ps if p.get("tipo") == "rechazado"), key=lambda p: p["parecido"], default=None)
        apro = max((p for p in ps if p.get("tipo") == "aprobado"), key=lambda p: p["parecido"], default=None)
        if rech and rech["parecido"] >= UMBRAL_RECHAZO_VISUAL:
            fuera.append({"producto": x["producto"], "motivo": f"se ve como uno que rechazaste: {rech.get('producto', '')[:60]} "
                          f"({rech['parecido']:.0%} parecido)" + (f" · {rech['motivo']}" if rech.get("motivo") else "")})
            continue
        if apro and apro["parecido"] >= UMBRAL_APROBADO_VISUAL:
            x["bono_memoria"] = max(x.get("bono_memoria", 0), 10)
            x["parecido_a"] = f"{apro.get('producto', '')[:60]} ({apro['parecido']:.0%})"
        quedan.append(x)
    quedan.sort(key=lambda x: -(x["e1"] + x["e3"] + x.get("bono_ae", 0) + x.get("bono_memoria", 0)))
    return quedan, fuera


def guardar_fotos(db, elegidos, url_de):
    db.execute(SQL)
    for x in elegidos:
        v = x["video"]
        db.execute("ALTER TABLE bm.video_fotos ADD COLUMN IF NOT EXISTS intencion numeric")
        db.execute("INSERT INTO bm.video_fotos (video_id, url, autor, titulo, producto, creado, vistas, compartidos, comentarios, likes, "
                   "guardados, prediccion, e1, intencion) VALUES (%s,%s,%s,%s,%s,to_timestamp(%s),%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                   (str(v["video_id"]), url_de(v), (v.get("author") or {}).get("unique_id"), str(v.get("title") or "")[:200],
                    x["producto"], int(v.get("create_time") or 0), v.get("play_count"), v.get("share_count"),
                    v.get("comment_count"), v.get("digg_count"), v.get("collect_count"), x.get("e3_algoritmo", x["e3"]), x["e1"],
                    (x.get("clientas") or {}).get("intencion")))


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


def motivo_clientas(c, p):
    if c["total"] < p["min_comentarios_clientas"]:
        return f"pocos comentarios para medir ganas de comprar ({c['total']})"
    if c["intencion"] < p["min_intencion"]:
        return f"sin intención de compra en los comentarios ({c['intencion']}%)"
    if c["queja"] >= p["max_quejas"]:
        return f"muchas quejas en los comentarios ({c['queja']}%)"
    return None


def filtro_clientas(elegidos, leer_comentarios, contar, objetivo, max_revisar=30, log=print):
    """E5 en la BÚSQUEDA (gratis, sin IA): lee los comentarios del video elegido y deja solo los que tienen gente
    queriendo comprar (precio, link, dónde lo compro...). La intención también sube o baja el puntaje del video:
    viralidad = mitad rendimiento del algoritmo (vistas, compartidos, guardados) + mitad intención de compra."""
    quedan, fuera = [], []
    for x in elegidos[:max_revisar]:
        if len(quedan) >= objetivo:
            break
        url = x.get("url_video")
        try:
            cs = leer_comentarios(url) if url else []
        except Exception:
            cs = []
        c = contar(cs)
        x["clientas"] = c
        motivo = motivo_clientas(c, P)
        x["carril"] = "estricto"
        if motivo and P.get("flexible") and not motivo_clientas(c, {**P, **P["flexible"]}):
            motivo, x["carril"] = None, "flexible"  # no llega al estricto pero sí al flexible: la validación decide el cupo
        log(f"  clientas · {x['producto']}: {c['total']} comentarios · {c['intencion']}% quieren comprar · {c['queja']}% quejas"
            + (f" → fuera: {motivo}" if motivo else " → sigue"))
        if motivo:
            fuera.append({"producto": x["producto"], "motivo": motivo})
            continue
        x["e3_algoritmo"] = x["e3"]
        x["e3"] = round(0.5 * x["e3"] + 0.5 * min(100, c["intencion"] * 3), 1)  # 33%+ de intención = 100
        quedan.append(x)
    quedan.sort(key=lambda x: (x.get("carril") == "flexible", -(x["e1"] + x["e3"] + x.get("bono_ae", 0) + x.get("bono_memoria", 0)
                                                                + 40 * (x.get("parecido_proveedor") or 0))))
    return quedan, fuera


def tasa_instagram(resultados):
    """De las validaciones recientes, qué parte se cayó porque el video YA estaba en Instagram."""
    g = [x for r in resultados for x in ((r or {}).get("gestor") or []) if not x.get("reintentar")]
    ig = sum(1 for x in g if "instagram" in str(x.get("motivo") or "").lower())
    return (ig / len(g)) if g else 0.0, len(g)


def modo_fresco(tasa, total, umbral=0.5, minimo=6):
    """Regla de Luis (10-dic): si la mayoría de los videos buenos ya está en Instagram, hay que llegar ANTES:
    solo videos recién publicados (7 días) que ya crecen rápido para su edad. Los viejos virales ya están tomados."""
    if total < minimo or tasa < umbral:
        return False
    P["e3_max_dias"] = 7
    P["e3_viejo_dias"] = 10 ** 6   # sin videos viejos
    return True
