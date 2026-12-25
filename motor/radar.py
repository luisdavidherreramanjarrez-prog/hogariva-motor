"""Radar Hogariva (motor en GitHub Actions).
Busca productos de CJ por función, confirma con videos de TikTok en español que venden,
verifica que sea el mismo producto (fotos) y que los comentarios quieran comprar.
Manda los mejores al tablero de n8n."""
import datetime as dt
import json
import math
import os
import re
import sys
import time

import requests
import turnos  # noqa: E402

sys.path.insert(0, os.path.dirname(__file__))
import ia  # noqa: E402
import tiktok  # noqa: E402

CJ_KEY = os.environ.get("CJ_API_KEY", "")
import rutas  # noqa: E402
N8N = rutas.BASE
PUERTA = rutas.puerta()
BUSQUEDA = os.environ.get("BUSQUEDA", "").strip()
CJ = "https://developers.cjdropshipping.com/api2.0/v1"
AHORA = time.time()
LOG = []


def log(*a):
    s = " ".join(str(x) for x in a)
    LOG.append(s)
    print(s, flush=True)


# ---------- Palabras de búsqueda (banco por función) ----------
BANCO = json.load(open(os.path.join(os.path.dirname(__file__), "banco.json"), encoding="utf-8"))
MAPA = {"ropa": "ropa", "lavanderia": "ropa", "planchar": "ropa", "cocina": "cocina", "limpieza": "limpieza", "limpiar": "limpieza",
        "bano": "limpieza", "orden": "orden", "organizar": "orden", "organizador": "orden", "luz": "luz", "luces": "luz", "lampara": "luz",
        "decoracion": "luz", "mascota": "mascotas", "mascotas": "mascotas", "perro": "mascotas", "gato": "mascotas", "belleza": "belleza",
        "maquillaje": "belleza", "cabello": "belleza", "bienestar": "bienestar", "masaje": "bienestar", "espalda": "bienestar", "dormir": "bienestar"}


def sin_tildes(s):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def palabras(ronda=0):
    if BUSQUEDA:
        nichos = list(dict.fromkeys(MAPA[p] for p in re.split(r"[,\s]+", sin_tildes(BUSQUEDA.lower())) if p in MAPA))
        if nichos:
            return [k for n in nichos for k in BANCO[n][ronda * 6:ronda * 6 + 8]][:12]
        t = ia.texto("Traduce estas búsquedas de productos para el hogar al inglés, como palabras clave cortas que usaría un catálogo "
                     "de proveedor chino (CJ Dropshipping). Si es una categoría amplia, da 6 productos concretos para mujer en casa. "
                     "Responde SOLO la lista separada por comas. Búsquedas: " + BUSQUEDA, json_mode=False)
        ks = [s.strip().lower() for s in re.split(r"[,\n]", t or BUSQUEDA) if s.strip() and len(s.strip()) < 60]
        return ks[:12] if ronda == 0 else []
    dia = int(AHORA // 86400)
    core, piv = ["limpieza", "cocina", "orden", "luz"], ["mascotas", "ropa", "belleza", "bienestar"]
    hoy = [core[(dia + ronda * 2) % 4], core[(dia + ronda * 2 + 1) % 4], piv[(dia + ronda) % 4]]
    base = []
    for k, n in enumerate(hoy):
        L = BANCO[n]
        for i in range(5 if k < 2 else 4):
            w = L[(dia * 3 + i * 7 + ronda * 5) % len(L)]
            if w not in base:
                base.append(w)
    return base


# ---------- CJ ----------
def cj_token():
    """23-dic: CJ deja pedir la llave 1 vez cada 5 minutos (dura 15 días): se comparte entre todos los procesos por 6 horas."""
    guardada = turnos.leer("cj", 6)
    if guardada:
        return guardada
    for n in range(4):   # 24-dic: con varios procesos a la vez CJ contesta "demasiadas consultas" y la búsqueda se quedaba sin proveedor
        turnos.esperar("cj")
        r = requests.post(CJ + "/authentication/getAccessToken", json={"apiKey": CJ_KEY}, timeout=30).json()
        tok = (r.get("data") or {}).get("accessToken")
        if tok or not re.search(r"too many|qps", str(r.get("message") or ""), re.I):
            break
        time.sleep(3 + 3 * n)
        if turnos.leer("cj", 6):   # otro proceso ya la consiguió
            return turnos.leer("cj", 6)
    if not tok:
        raise SystemExit("CJ no conectó: " + str(r.get("message")))
    try:
        turnos.guardar("cj", tok)
    except OSError:
        pass
    return tok


# 23-dic: CJ cobra puntos por consulta (lista 60, detalle 20, envío 20, inventario 10-20) y da 50.000 al día. Al acabarse, todo
# parecía "sin stock". Ahora: lo que no cambia en el día no se pregunta dos veces, y la búsqueda deja una reserva para la tienda.
GUARDAR_H = {"/product/query": 20, "/product/listV2": 12, "/logistic/freightCalculate": 12}
RESERVA = [0]            # la búsqueda la pone en CUPO_TIENDA; la tienda (stock, ventas) trabaja sin reserva
CUPO_TIENDA = 10_000
CARPETA_CJ = os.environ.get("CJ_GUARDADO", "/tmp/cj_guardado")


def cj_quedan():
    """Puntos que quedan hoy según la última respuesta (None si no se sabe o el dato tiene más de media hora)."""
    t = turnos.leer("cj_puntos", 0.5)
    return int(t) if t.isdigit() else None


def reserva(ahora=None):
    """Lo que se guarda para la tienda baja a medida que se acerca la renovación (00:00 UTC, 7 p. m. de Colombia): 600 puntos por cada hora
    que falta, hasta el tope. Lo que no se use a esa hora se pierde."""
    t = ahora or time.time()
    return min(RESERVA[0], int(600 * (86400 - t % 86400) / 3600))


def cj_sin_cupo():
    q = cj_quedan()
    return q is not None and q < max(60, reserva())


def cj_libres():
    """Puntos que la búsqueda puede gastar ahora (None si no se sabe)."""
    q = cj_quedan()
    return None if q is None else max(0, q - reserva())


def _cj(metodo, tok, ruta, datos):
    clave = None
    if ruta in GUARDAR_H:
        import hashlib
        clave = os.path.join(CARPETA_CJ, hashlib.sha1((ruta + json.dumps(datos, sort_keys=True, default=str)).encode()).hexdigest() + ".json")
        try:
            if time.time() - os.path.getmtime(clave) < GUARDAR_H[ruta] * 3600:
                return json.load(open(clave))
        except (OSError, ValueError):
            pass
    if cj_sin_cupo():
        return {"sin_cupo": True}
    for _ in range(3):
        turnos.esperar("cj")
        try:
            r = requests.request(metodo, CJ + ruta, headers={"CJ-Access-Token": tok}, timeout=30, **({"params": datos} if metodo == "GET" else {"json": datos}))
            if r.status_code == 429:
                time.sleep(2)
                continue
            if r.status_code == 200:
                j = r.json()
                # 24-dic: "demasiadas consultas" llega con 200 y sin datos. Se tomaba como "CJ no lo tiene" y tumbaba productos buenos
                if isinstance(j, dict) and not j.get("data") and re.search(r"too many|qps|frequen|rate limit", str(j.get("message") or ""), re.I):
                    time.sleep(2)
                    continue
                q = ((j.get("pointsInfo") or {}) if isinstance(j, dict) else {}).get("remaining")
                if q is not None:
                    turnos.guardar("cj_puntos", str(int(q)))
                    import presupuesto
                    presupuesto.queda("cj", q)
                if clave and isinstance(j, dict) and j.get("data"):
                    try:
                        os.makedirs(CARPETA_CJ, exist_ok=True)
                        with open(clave + ".tmp", "w") as f:
                            json.dump(j, f)
                        os.replace(clave + ".tmp", clave)
                    except OSError:
                        pass
                return j
        except Exception:
            time.sleep(2)
    return {}


def cj_get(tok, ruta, **params):
    return _cj("GET", tok, ruta, params)


def cj_post(tok, ruta, body):
    return _cj("POST", tok, ruta, body)


def dias_prom(s):
    m = re.search(r"(\d+)\D*(\d+)?", str(s or ""))
    return (int(m.group(1)) + int(m.group(2) or m.group(1))) / 2 if m else None


def redondear(v, cur):
    if cur in ("USD", "EUR"):
        return math.ceil(v) - 0.01
    if cur == "PEN":
        return math.ceil(v) - 0.10
    if cur == "CLP":
        return math.ceil(v / 1000) * 1000 - 10
    if cur == "MXN":
        return math.ceil(v / 10) * 10 - 1
    return math.ceil(v / 1000) * 1000 - 100


# Orden según la audiencia de Luis: México principal, luego Colombia, Chile, Ecuador, Perú, EE. UU., Venezuela y España
PAISES_TODOS = {"MX": ("México", "MXN"), "CO": ("Colombia", "COP"), "CL": ("Chile", "CLP"), "EC": ("Ecuador", "USD"), "PE": ("Perú", "PEN"),
                "US": ("Estados Unidos", "USD"), "VE": ("Venezuela", "USD"), "AR": ("Argentina", "USD"), "ES": ("España", "EUR")}
# Luis (14-dic): solo Colombia hasta tener una pasarela que cobre en la moneda de cada país. Para volver a abrir países:
# PAISES_VENTA=CO,MX,CL... en el .env del servidor (sin tocar código).
PAISES = {cc: PAISES_TODOS[cc] for cc in (os.environ.get("PAISES_VENTA") or "CO").upper().replace(" ", "").split(",")
          if cc in PAISES_TODOS} or {"CO": PAISES_TODOS["CO"]}


def tasas():
    try:
        return requests.get("https://open.er-api.com/v6/latest/USD", timeout=20).json().get("rates", {})
    except Exception:
        return {}


ULTIMO_MX = [""]


def cotizar(tok, p, fx):
    """Completa un producto de CJ: fotos, costo y envío/precio por país. Devuelve p (con p['paises']) o None."""
    d = (cj_get(tok, "/product/query", pid=p["pid"]).get("data") or {})
    vs = [x for x in d.get("variants") or [] if x.get("vid")]
    if not vs:
        return None

    def _pv(x):
        try:
            return float(x.get("variantSellPrice") or 0)
        except (TypeError, ValueError):
            return 0.0
    # Costo CONSERVADOR: la variante más cara (talla grande, pack completo…). Antes se tomaba la primera, que a veces
    # es la más barata (ej. 1 pieza de un pack) y la ganancia salía inflada. Así la ganancia real nunca es menor.
    v = max(vs, key=_pv)
    precios = sorted({round(_pv(x), 2) for x in vs if _pv(x) > 0})
    if len(precios) > 1:
        p["rango_costo"] = f"{precios[0]}-{precios[-1]} USD ({len(vs)} variantes; se usa la más cara)"
        if precios[-1] >= 3 * precios[0]:
            p["alerta_costo"] = (f"Las variantes cuestan entre {precios[0]} y {precios[-1]} USD: revisa en CJ cuál es la que "
                                 "sale en el video antes de publicar")
    p.setdefault("nombre", d.get("productNameEn"))
    p["img"] = p.get("img") or d.get("bigImage")
    p.setdefault("tiendas", int(d.get("listedNum") or 0))
    p.setdefault("precio", float(str(d.get("sellPrice") or "0").split("-")[0] or 0))
    inv = [i.get("countryCode") for i in v.get("inventories") or [] if i.get("countryCode")]
    origen = "CN" if not inv or "CN" in inv else inv[0]
    costo = float(v.get("variantSellPrice") or p["precio"])
    imgs = d.get("productImageSet") or d.get("productImage") or []
    if isinstance(imgs, str):
        try:
            imgs = json.loads(imgs)
        except Exception:
            imgs = [x.strip() for x in imgs.split(",") if x.strip().startswith("http")]
    p["imgs"] = [x for x in [p.get("img")] + list(imgs) + [v.get("variantImage")] if x][:4]
    p.update(costo=costo, paises={}, sin_envio=[], link=f"https://cjdropshipping.com/product/producto-p-{p['pid']}.html")
    for cc, (nom, cur) in PAISES.items():
        f = {}
        for q in (1,):  # el pack x2 se calcula con 2 envíos de 1 (más rápido y conservador)
            ms = (cj_post(tok, "/logistic/freightCalculate", {"startCountryCode": origen, "endCountryCode": cc,
                                                              "products": [{"quantity": q, "vid": v["vid"]}]}).get("data") or [])
            ms = sorted([{"fee": float(m.get("logisticPrice") or 0), "dias": dias_prom(m.get("logisticAging")), "txt": m.get("logisticAging")}
                         for m in ms], key=lambda m: m["fee"])
            ms = [m for m in ms if m["dias"] is None or m["dias"] <= 35]
            if ms:
                f[q] = ms[0]
            if q == 1 and (not ms or ms[0]["fee"] > 12):
                break
        if 1 not in f or f[1]["fee"] > 12:
            if cc == "MX":  # para explicarle a Luis en palabras simples (México ya no es obligatorio: Luis, 10-dic)
                p["mx_info"] = (f"el envío más barato a México cuesta {f[1]['fee']:.2f} USD (el tope es 12 USD)" if 1 in f
                                else "CJ no tiene un envío a México que llegue en 35 días o menos")
            p["sin_envio"].append(cc)  # ese país no tiene envío certificado: se marca, no tumba el producto
            continue
        tasa = 1 if cur == "USD" else fx.get(cur)
        if not tasa:
            continue
        c1 = costo + f[1]["fee"]
        c2 = 2 * costo + (f[2]["fee"] if 2 in f else 2 * f[1]["fee"])
        gan = max(14, c1 * 0.8)
        v1 = redondear((c1 + gan) / 0.96 * tasa, cur)
        v2 = redondear(max((c1 + gan) / 0.96 * 1.5, (c2 + gan) / 0.96) * tasa, cur)
        p["paises"][cc] = {"nom": nom, "cur": cur, "envio": f[1]["fee"], "dias": f[1]["txt"], "venta": v1, "venta2": v2,
                           "gana1": round(v1 - c1 * tasa), "gana2": round(v2 - c2 * tasa)}
    if len(p["paises"]) < MIN_PAISES:  # vendible en todos los países activos (hoy solo Colombia)
        ULTIMO_MX[0] = (f"solo se puede vender en {len(p['paises'])} país(es) ({', '.join(x['nom'] for x in p['paises'].values()) or 'ninguno'}); "
                        f"el mínimo es {MIN_PAISES} con envío ≤12 USD y ≤35 días")
        return None
    if p["sin_envio"]:
        log(f"   sin envío certificado a: {', '.join(p['sin_envio'])} (el resto sí)")
    return p


MIN_PAISES = len(PAISES) if len(PAISES) < 3 else 3  # solo Colombia: tiene que llegar a Colombia


def productos_cj(tok, kws):
    vistos = {}
    for kw in kws:
        r = cj_get(tok, "/product/listV2", page=1, size=30, keyWord=kw, orderBy=1, sort="desc")
        for c in ((r.get("data") or {}).get("content") or []):
            for p in c.get("productList") or []:
                precio = float(str(p.get("sellPrice") or "0").split("-")[0] or 0)
                if 2 <= precio <= 25 and p.get("id") not in vistos:
                    vistos[p["id"]] = {"pid": p["id"], "nombre": p.get("nameEn"), "img": p.get("bigImage"), "precio": precio,
                                       "tiendas": int(p.get("listedNum") or 0), "kw": kw}
    top = sorted(vistos.values(), key=lambda x: -x["tiendas"])[:24]
    for p in top:
        p["costo"] = p["precio"]  # provisional para que la IA elija; cotizar() pone el costo real de la variante
    log(f"CJ: {len(vistos)} productos encontrados; la IA elige entre {len(top)} y solo esos se cotizan")
    return top


# ---------- Elegir con IA ----------
SISTEMA = ("Eres la compradora de Hogariva, tienda de productos para el hogar para mujeres hispanas de más de 30 años (Latinoamérica). "
           "Elige productos que resuelvan un problema visible del hogar, que se puedan demostrar en un video corto y que no sean frágiles ni de "
           "baja calidad aparente. Productos del HOGAR (limpieza profunda, cocina inteligente, organización, iluminación y confort) y sus pivotes: "
           "mascotas en casa, cuidado de la ropa, belleza y cuidado personal en casa, y bienestar y descanso. SOLO productos que compra y usa una "
           "MUJER de 30 años o más en su casa. PROHIBIDO productos para hombres: herramientas, ferretería, auto, gadgets tecnológicos, deportes, "
           "medición o construcción. Prioriza productos con antes y después visible en 3 segundos. Descarta suplementos, juguetes, repuestos de "
           "carro, electrónica compleja y lo que parezca barato, frágil o desechable.")


def elegir(prods):
    lista = "\n".join(f"{i}. {p['nombre']} · USD {p['costo']} · {p['tiendas']} tiendas" for i, p in enumerate(prods))
    o = ia.texto(SISTEMA + "\n\nProductos:\n" + lista + '\nResponde SOLO JSON: {"elegidos":[{"i":número,"nombre":"nombre corto en español '
                 '(máx 6 palabras)","porque":"1 frase: qué problema resuelve y por qué vende","gancho":"idea de gancho para el video, 1 frase",'
                 '"funcion_es":"cómo buscaría la gente este producto en TikTok por LO QUE HACE, en español, 3 a 6 palabras",'
                 '"funcion_en":"lo mismo en inglés"}]} con entre 10 y 25 productos (todos los que cumplan las reglas), del mejor al peor.')
    E = o if isinstance(o, list) else (o or {}).get("elegidos") or next((v for v in (o or {}).values() if isinstance(v, list)), [])
    out = []
    for e in E:
        try:
            p = prods[int(e["i"])]
        except Exception:
            continue
        out.append({**p, "es": e.get("nombre") or p["nombre"], "porque": e.get("porque", ""), "gancho": e.get("gancho", ""),
                    "funcion_es": e.get("funcion_es") or e.get("nombre") or p["kw"]})
    log(f"IA eligió {len(out)} productos")
    return out


# ---------- Comentarios ----------
INT = re.compile(r"precio|cu[aá]nto|cuesta|vale|d[oó]nde|link|enlace|lo quiero|la quiero|quiero uno|quiero una|lo necesito|la necesito|comprar|"
                 r"compro|venden|vendes|env[ií]o|env[ií]an|llega a|tienda|how much|where|need this|want this|disponible|domicilio", re.I)
MALO = re.compile(r"no sirve|no funciona|estafa|mala calidad|se rompi|se da[nñ]|no lleg|basura|p[eé]sim|enga[nñ]o|fake|scam|broke", re.I)
PROMPT_COM = ("Eres un analista experto en ecommerce y dropshipping. Analiza esta lista de comentarios de un video de TikTok y responde ÚNICAMENTE "
              "en formato JSON válido con estas 4 claves: 1) 'intencion_compra_porcentaje' (número del 0 al 100 basado en preguntas de precio, "
              "envíos, dónde comprar o etiquetas reales), 2) 'veredicto' ('APROBADO' si supera el 40% y tiene pocas quejas de calidad, o "
              "'DESCARTADO' si son burlas o producto genérico barato), 3) 'top_objeciones' (resumen de las 2 dudas o miedos principales, en "
              "español), 4) 'gancho_instagram' (frase corta de 3 segundos en español para destruir la objeción principal en Reels).")


def mil(n):
    return f"{int(n or 0):,}".replace(",", ".")


def puntuar(p, v, lista, cs, gm):
    intencion = round(float(gm["intencion_compra_porcentaje"])) if gm.get("intencion_compra_porcentaje") is not None else (
        round(sum(1 for t in cs if INT.search(t)) * 100 / len(cs)) if cs else None)
    quejas = round(sum(1 for t in cs if MALO.search(t)) * 100 / len(cs)) if cs else 0
    dias = round((AHORA - v["t"]) / 86400) if v.get("t") else None
    ps = list(p["paises"].values())
    env = min(x["envio"] for x in ps) if ps else None
    tasa = v["shares"] / v["views"] if v["views"] else 0
    partes = [
        {"n": "Vistas del mejor video", "p": min(25, round(v["views"] / 4e6 * 25)), "m": 25, "t": mil(v["views"]) + " vistas (25 pts = 4 millones)"},
        {"n": "Lo comparten", "p": min(15, round(tasa / 0.01 * 15)), "m": 15, "t": f"{mil(v['shares'])} compartidos = {tasa * 100:.2f}% de las vistas (15 pts = 1%)"},
        {"n": "Comentarios queriendo comprar", "p": 0 if intencion is None else min(20, round(intencion / 40 * 20)), "m": 20,
         "t": "No se pudieron leer comentarios" if intencion is None else f"{intencion}% de {len(cs)} comentarios quieren comprar según la IA (20 pts = 40%)"},
        {"n": "Videos que lo confirman", "p": min(15, len(lista) * 5), "m": 15, "t": f"{len(lista)} videos en español del mismo producto (15 pts = 3 o más)"},
        ({"n": "Pedidos en AliExpress", "p": min(10, round(p["tiendas"] / 1000 * 10)), "m": 10, "t": mil(p["tiendas"]) + " pedidos (10 pts = 1.000)"}
         if p.get("proveedor") == "AliExpress" else
         {"n": "Tiendas que ya lo venden (CJ)", "p": min(10, round(p["tiendas"] / 1000 * 10)), "m": 10, "t": mil(p["tiendas"]) + " tiendas (10 pts = 1.000)"}),
        {"n": "Video reciente", "p": 0 if dias is None else 10 if dias <= 30 else 7 if dias <= 60 else 4 if dias <= 90 else 2, "m": 10,
         "t": "Sin fecha" if dias is None else f"Publicado hace {dias} días"},
        {"n": "Envío barato", "p": 0 if env is None else 5 if env <= 8 else 3 if env <= 12 else 1, "m": 5, "t": "Sin dato" if env is None else f"Envío desde {env} USD"},
    ]
    if gm.get("veredicto") == "DESCARTADO":
        partes.append({"n": "Veredicto de los comentarios", "p": -15, "m": 0, "t": "La IA lo descartó: burlas, curiosos o quejas de calidad"})
    if quejas:
        partes.append({"n": "Quejas en comentarios", "p": -quejas * 2, "m": 0, "t": f"{quejas}% de comentarios con quejas"})
    if p.get("alerta_costo"):  # 0 puntos: es un aviso visible en la calificación, no cambia el puntaje
        partes.append({"n": "⚠️ Revisa el costo", "p": 0, "m": 0, "t": p["alerta_costo"]})
    pz = max(1, min(100, sum(x["p"] for x in partes)))
    motores = sorted({x.get("motor", "") for x in lista if x.get("motor")})
    detalle = {"partes": partes, "mismo": f"Confirmado en {len(lista)} video(s) que es el mismo producto (revisó: {', '.join(motores)})",
               "verificado": True, "limitada": any(x.get("fuente") == "google" for x in lista),
               "presenta": ", ".join(sorted({x.get("presenta") for x in lista if x.get("presenta")})), "casa": any(x.get("casa") for x in lista),
               "comentarios": len(cs), "intencion": intencion, "quejas": quejas, "tiendas": p["tiendas"], "costo": p["costo"],
               "rango_costo": p.get("rango_costo", ""), "alerta_costo": p.get("alerta_costo", ""),
               "envios": " · ".join(f"{x['nom']}: {x['venta']} {x['cur']} ({x['dias']} días)" for x in ps), "porque": p.get("porque", ""),
               "nombre_cj": p["nombre"], "veredicto": gm.get("veredicto", ""),
               "objeciones": " · ".join(gm["top_objeciones"]) if isinstance(gm.get("top_objeciones"), list) else str(gm.get("top_objeciones") or "")}
    detalle["presupuesto"] = presupuesto(p)
    detalle["instagram"] = p.get("instagram") or {}

    co = next((x for x in ps if x["nom"] == "Colombia"), {})
    fila = {"fecha": dt.datetime.now(dt.timezone(dt.timedelta(hours=-5))).strftime("%Y-%m-%d"), "producto": p["es"], "imagen": v.get("cover", ""),
            "foto_producto": p.get("img") or "", "video": v["url"], "vistas": mil(v["views"]), "compartidos": mil(v["shares"]),
            "intencion": "" if intencion is None else str(intencion), "proveedor_link": p["link"], "costo_usd": str(p["costo"]),
            "envio_usd": "" if env is None else str(env), "precio_cop": str(int(co["venta"])) if co.get("venta") else "", "puntaje": str(pz),
            "motivo_ia": p.get("porque", ""), "gancho": gm.get("gancho_instagram") or p.get("gancho", ""), "estado": "PENDIENTE",
            "motivo_rechazo": "", "videos": json.dumps([{"url": x["url"], "vistas": x["views"], "comp": x["shares"],
                                                         "dias": round((AHORA - x["t"]) / 86400) if x.get("t") else None, "autor": x.get("autor", ""),
                                                         "presenta": x.get("presenta", "")} for x in lista], ensure_ascii=False),
            "detalle": json.dumps(detalle, ensure_ascii=False)}
    import fases
    fp = fases.P()  # testeo: 15% de intención y menos de 15% de quejas · escalamiento: 30% y menos de 5%
    pasa = gm.get("veredicto") != "DESCARTADO" and intencion is not None and intencion >= fp["min_intencion"] and quejas < fp["max_quejas"]
    return pz, fila, pasa, intencion


# ---------- Principal ----------
PENDIENTES = set()  # videos que ya están en el tablero esperando decisión de Luis


def existentes():
    try:
        r = requests.get(f"{N8N}/webhook/{PUERTA}", timeout=120).json()
        global PENDIENTES
        PENDIENTES = set(r.get("pendientes") or [])
        return set(r.get("pids") or []), set(r.get("videos") or [])
    except Exception as e:
        log("Aviso: no pude leer el tablero para evitar repetidos:", e)
        return set(), set()


REVISADOS = []  # productos revisados en esta corrida (para no repetirlos en las próximas)


def evaluar(p, ya_videos):
    """Revisa un producto: videos, fotos y comentarios. Devuelve (puntaje, fila) o None."""
    if True:
        todos, camino = tiktok.buscar_videos(p["funcion_es"], p["es"], ya_videos)
        esp = [v for v in todos if v.get("espanol")]
        vs = [v for v in esp if v["views"] >= 300000]
        log(f"· {p['es']}: {len(todos)} videos encontrados ({camino}), {len(esp)} en español, {len(vs)} con +300 mil"
            + (f" · el más visto en español: {mil(max(v['views'] for v in esp))}" if esp else ""))
        if camino == "apify" and not any(v["views"] >= 1e6 for v in vs):
            log(f"✗ {p['es']}: ningún video de +1 millón"); return None
        if not vs:
            log(f"✗ {p['es']}: sin videos en español de +300 mil"); return None
        # Primero los videos NUEVOS (menos de 6 meses: menos probable que ya estén en Instagram), luego los viejos
        nuevo = lambda v: bool(v["t"]) and AHORA - v["t"] <= 180 * 86400
        vs = sorted(vs, key=lambda v: (not nuevo(v), -v["views"]))[:5]
        fotos_p = [b for b in (ia.bajar_imagen(u) for u in p.get("imgs") or [p.get("img")]) if b][:3]
        if not fotos_p:
            log(f"✗ {p['es']}: no pude bajar la foto del proveedor"); return None
        buenos = []
        for v in vs:
            fotos_v = [b for b in (ia.bajar_imagen(u) for u in (v.get("covers") or [v.get("cover")])[:2] if u) if b]
            mejor_r = None
            for fv in fotos_v:
                for fp in fotos_p:
                    r = ia.comparar_fotos(fp, fv)
                    if mejor_r is None or (r.get("mismo") == "igual" and mejor_r.get("mismo") != "igual"):
                        mejor_r = r
                    if r.get("mismo") == "igual":
                        break
                if mejor_r and mejor_r.get("mismo") == "igual":
                    break
            if not mejor_r:
                continue
            log(f"   video {mil(v['views'])} vistas → {mejor_r.get('mismo')}, presenta {mejor_r.get('presenta')}, tienda {mejor_r.get('tienda')} ({mejor_r.get('motor')})")
            if mejor_r.get("mismo") == "igual" and mejor_r.get("presenta") != "hombre" and not mejor_r.get("tienda"):
                # Verificación estricta (regla de Luis, 2-dic): 6 detalles físicos con 2 modelos, mirando el VIDEO, no solo la portada.
                mp4 = tiktok.bajar_mp4(v.get("url") or "")
                caps = tiktok.fotogramas(mp4) if mp4 else fotos_v
                ok_p, prueba = (None, "sin capturas")
                for fp in fotos_p:
                    ok_p, prueba = ia.mismo_producto(caps, fp)
                    if ok_p:
                        break
                log(f"     verificación por detalles: {'IGUAL' if ok_p else 'DISTINTO' if ok_p is False else 'sin confirmar'} · {prueba[:160]}")
                if not ok_p:
                    continue
                es_ia = tiktok.es_video_ia(v.get("url") or "") is True
                if es_ia:
                    log("     · video con IA: permitido; en edición se tapan las promesas medibles sin respaldo")
                buenos.append({**v, "presenta": mejor_r.get("presenta"), "casa": mejor_r.get("casa"), "motor": mejor_r.get("motor"),
                               "video_ia": es_ia, "verificacion": prueba})
        ok = any(v["views"] >= 3e5 for v in buenos) if camino == "google" else (len(buenos) >= 2 and any(v["views"] >= 1e6 for v in buenos))
        if not ok:
            log(f"✗ {p['es']}: los videos no muestran exactamente el mismo producto ({len(buenos)}/{len(vs)})"); return None
        # Regla de Luis: un video que ya está en Instagram no sirve. Si TODOS los videos están en Instagram, se rechaza el producto.
        libres, en_ig = [], []
        for v in buenos:
            ig = tiktok.video_en_instagram(v)
            if ig:
                en_ig.append({**v, "en_instagram": ig})
                log(f"   video {mil(v['views'])} vistas → YA está en Instagram ({ig[0]})")
            else:
                libres.append(v)
        p["instagram"] = {"videos_en_instagram": len(en_ig), "videos_libres": len(libres), "ejemplos": [x["en_instagram"][0] for x in en_ig]}
        ok2 = any(v["views"] >= 3e5 for v in libres) if camino == "google" else any(v["views"] >= 1e6 for v in libres)
        if not ok2:
            log(f"✗ {p['es']}: todos sus videos buenos ya están en Instagram ({len(en_ig)}/{len(buenos)})"); return None
        buenos = libres
        mejor = buenos[0]
        cs = tiktok.tikwm_comentarios(mejor["url"])
        gm = ia.texto(PROMPT_COM + "\n\nComentarios:\n" + "\n".join("- " + c for c in cs)) if cs else {}
        pz, fila, pasa, inten = puntuar(p, mejor, buenos, cs, gm if isinstance(gm, dict) else {})
        if not pasa:
            log(f"✗ {p['es']}: los comentarios no muestran ganas de comprar (intención {inten}, {len(cs)} comentarios)"); return None
        log(f"✓ {p['es']}: {pz}/100")
        return pz, fila


META = int(os.environ.get("META") or 4)
TOPE_MIN = float(os.environ.get("TOPE_MIN") or 50)


BANDERA = {"MX": "🇲🇽", "CO": "🇨🇴", "CL": "🇨🇱", "EC": "🇪🇨", "PE": "🇵🇪", "US": "🇺🇸", "AR": "🇦🇷", "ES": "🇪🇸", "VE": "🇻🇪"}
DESC_BIENVENIDA = 0.08   # código BIENVENIDA8: 8% extra en el Lleva 2 (30 min al entrar)
COMISION = 0.04          # pasarela de pago


def ofertas(p):
    """Las 4 ofertas de la tienda por país, con su costo y lo que de verdad queda (después del 4% de pago):
    Lleva 1, Lleva 2, Lleva 2 con precio de bienvenida (−8%) y Lleva 3 (= 3 × Lleva 1, regla del vigilante)."""
    out = []
    for cc, x in (p.get("paises") or {}).items():
        c1 = x["venta"] - x["gana1"]          # costo de 1 unidad puesta en la casa (producto + envío), moneda local
        c2 = x["venta2"] - x["gana2"]
        v3 = 3 * x["venta"]
        vb = x["venta2"] * (1 - DESC_BIENVENIDA)
        fila = lambda precio, costo: {"precio": round(precio), "costo": round(costo), "ganas": round(precio * (1 - COMISION) - costo)}
        out.append({"cc": cc, "pais": x["nom"], "bandera": BANDERA.get(cc, ""), "moneda": x["cur"], "envio_usd": x["envio"],
                    "dias": x["dias"], "lleva1": fila(x["venta"], c1), "lleva2": fila(x["venta2"], c2),
                    "bienvenida": fila(vb, c2), "lleva3": fila(v3, 3 * c1)})
    return out


def num(n, moneda):
    t = f"{n:,.0f}".replace(",", ".") if moneda not in ("USD", "EUR") else f"{n:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("$" if moneda in ("COP", "MXN", "CLP", "ARS", "USD") else "") + t + (" €" if moneda == "EUR" else "")


def ofertas_texto(o):
    """Un bloque corto por país para Telegram: una oferta por línea, fácil de leer en el celular."""
    m = o["moneda"]
    f = lambda k, nom: f"  {nom}: {num(o[k]['precio'], m)} → ganas {num(o[k]['ganas'], m)}"
    return "\n".join([f"{o['bandera']} {o['pais']} ({m}) · envío {o['envio_usd']} USD · {o['dias']} días",
                      f("lleva1", "Lleva 1"), f("lleva2", "Lleva 2"), f("bienvenida", "Bienvenida −8%"), f("lleva3", "Lleva 3")])


def ofertas_resumen(ofs):
    """Una sola línea corta para el panel: Colombia (o el primer país) con las 4 ofertas y en cuántos países se vende."""
    o = next((x for x in ofs if x["cc"] == "CO"), ofs[0])
    m = o["moneda"]
    g = lambda k: f"{num(o[k]['precio'], m)} (ganas {num(o[k]['ganas'], m)})"
    return (f"Presupuesto en {len(ofs)} países — {o['bandera']} {o['pais']}: Lleva 1 {g('lleva1')} · Lleva 2 {g('lleva2')} · "
            f"Bienvenida {g('bienvenida')} · Lleva 3 {g('lleva3')}. La tabla de todos los países está en la página Revisar.")


def _sin_tildes_pt(t):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", str(t or "").lower()) if not unicodedata.combining(c))


def r9(v):
    import math
    return math.ceil(v / 1000) * 1000 - 100


def precios_cop(costo_usd, presupuesto, cop_usd=None):
    """Los mismos 3 precios que calcula el panel (tablero_datos_para_publicar.js): ganancia de 50.000 COP en el país
    con el envío más caro, y el Lleva 2 aguanta también el 8 % de bienvenida. (p1, p2, p3) o None."""
    try:
        cu = float(costo_usd)
    except (TypeError, ValueError):
        return None
    if not presupuesto or cu <= 0:
        return None
    co = next((x for x in presupuesto if "colombia" in _sin_tildes_pt(x.get("pais"))), None)
    if co and co.get("costo_total") and (cu + float(co.get("envio_usd") or 0)):
        cop_usd = float(co["costo_total"]) / (cu + float(co.get("envio_usd") or 0))
    if not cop_usd:
        return None
    c = cu * cop_usd
    e = max(float(x.get("envio_usd") or 0) for x in presupuesto) * cop_usd
    p1 = r9((c + e + 50000) / 0.96)
    p2 = r9((2 * c + 1.5 * e + 50000) / 0.96 / 0.92)
    if p2 >= p1 * 2:
        p2 = r9(p1 * 1.9)
    return p1, p2, p1 * 3


def presupuesto(p):
    """Para cada país: precio, costo, ganancia y cuánto se puede pagar en anuncios por venta sin perder."""
    out = []
    for cc, x in p["paises"].items():
        cpa = x["gana1"]  # punto de equilibrio: si conseguir un cliente cuesta más que esto en anuncios, se pierde plata
        ct = x["venta"] - x["gana1"]  # costo total en moneda local = (producto + envío) x tasa
        tasa = ct / (p["costo"] + x["envio"]) if (p.get("costo") or 0) + x["envio"] else 0
        out.append({"pais": x["nom"], "moneda": x["cur"], "precio": x["venta"], "precio_x2": x["venta2"],
                    "costo_total": round(ct), "envio_usd": x["envio"], "dias": x["dias"],
                    "costo_usd": p.get("costo"), "costo_producto": round((p.get("costo") or 0) * tasa), "envio": round(x["envio"] * tasa),
                    "ganancia": x["gana1"], "ganancia_x2": x["gana2"], "margen": round(x["gana1"] * 100 / x["venta"]) if x["venta"] else 0,
                    "cpa_max": round(cpa), "roas_minimo": round(x["venta"] / cpa, 2) if cpa else None, "prueba_3_ventas": round(cpa * 3)})
    return out


def main():
    t0 = time.time()
    log("Radar Hogariva —", "búsqueda: " + BUSQUEDA if BUSQUEDA else "rotación del día", f"· meta {META} ganadores")
    ya_pids, ya_videos = existentes()
    tok = cj_token()
    fx = tasas()
    filas = []
    for ronda in range(6):
        if len(filas) >= META or (time.time() - t0) / 60 > TOPE_MIN:
            break
        kws = palabras(ronda)
        if not kws:
            break
        log(f"=== Ronda {ronda + 1} · palabras: " + ", ".join(kws))
        prods = [p for p in productos_cj(tok, kws) if str(p["pid"]) not in ya_pids]
        if not prods:
            log("CJ no devolvió productos nuevos")
            continue
        for p in elegir(prods)[:18]:
            if len(filas) >= META or (time.time() - t0) / 60 > TOPE_MIN:
                break
            ya_pids.add(str(p["pid"]))
            ULTIMO_MX[0] = ""
            if not cotizar(tok, p, fx):
                log(f"✗ {p['es']}: no sirve para México ({ULTIMO_MX[0] or 'CJ no tiene datos de la variante o del envío'})")
                REVISADOS.append({"pid": str(p["pid"]), "producto": p.get("es", ""), "resultado": "rechazado"})
                continue
            r = evaluar(p, ya_videos)
            REVISADOS.append({"pid": str(p["pid"]), "producto": p.get("es", ""), "resultado": "validado" if r else "rechazado"})
            if r:
                filas.append(r)
                for x in json.loads(r[1]["videos"]):
                    ya_videos.add(x["url"].split("/video/")[-1])
    filas = [f for _, f in sorted(filas, key=lambda x: -x[0])[:META]]
    return terminar(filas, t0)


def terminar(filas, t0, nota=""):
    resumen = {"revisados": REVISADOS, "filas": filas, "log": LOG[-150:], "nota": nota, "minutos": round((time.time() - t0) / 60, 1),
               "motores": {"texto": ia.REGISTRO["texto"], "fotos": ia.REGISTRO["fotos"], "tiktok": tiktok.REGISTRO}}
    log(f"Listo: {len(filas)} candidatos en {resumen['minutos']} min. Motores: {json.dumps(resumen['motores'])}")
    try:
        r = requests.post(f"{N8N}/webhook/{PUERTA}", json=resumen, timeout=180)
        log("Tablero:", r.status_code, r.text[:200])
    except Exception as e:
        log("No pude enviar al tablero:", e)
        raise
    with open("resultado.json", "w", encoding="utf-8") as f:
        json.dump(resumen, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
