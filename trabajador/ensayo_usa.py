"""18-dic (Luis): "el mismo sistema pero adaptado al mejor mercado del mundo y hagamos volumen de 8 en dos cuentas…
conecta el sistema con eso para probarlo". ENSAYO en modo prueba: no publica, no crea productos, no toca la cola.
Corre UNA vez y deja un reporte.

Fuente: videos de AFILIADAS de TikTok Shop de EE. UU. (hechos para vender y pegados al producto: es el mismo producto).
Pregunta que responde: ¿alcanza el material para 8 reels al día en 2 cuentas (4 y 4), con productos que tienen
bodega en EE. UU. y dejan 20+ USD de ganancia?

Por producto (los más vendidos de hogar en TikTok Shop US, filtrados por la IA: nada para niños, eléctricos,
cosméticos, suplementos ni promesas de salud):
  1. sus videos de afiliadas (get_related_videos=true);
  2. Claude mira cada portada junto a la foto del producto: ¿mismo producto?, ¿texto en pantalla en qué idioma?, ¿negocio?;
  3. idioma: inglés o sin voz (texto en pantalla, descripción y audio con Whisper);
  4. comentarios: % que pide comprarlo, en inglés ("where can I get", "link", "need this", "added to cart"…);
  5. proveedor en CJ: el mismo producto (foto), con stock en bodega de EE. UU., envío dentro de EE. UU. y ganancia.
Al final: calendario simulado de una semana, 8 al día repartidos en la cuenta A y la cuenta B.
"""
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

from trabajador import ensayo_shop as base  # noqa: E402

import datetime as _dt

# 22-dic (Luis): la búsqueda ya NO tiene fecha fija. Arranca sola cuando a la fila le queda 1 semana o menos y sigue
# hasta sumar MÁS de 1 semana de videos ganadores nuevos; ahí para y espera a que vuelva a faltar. Cada búsqueda es
# una "corrida" con su propia versión (u + fecha y hora). Las semanales viejas (u2026w51…) siguen valiendo igual.
VERSION = f"u{_dt.date.today().isocalendar()[0]}w{_dt.date.today().isocalendar()[1]:02d}"
ANTERIOR = "u1"
CANDADO = 771720
POR_DIA_REAL = 3           # 3 horarios al día (Luis, 23-dic; antes 4); cada video sale en Instagram y Facebook a la vez
META_DIAS = 7              # buscar cuando a la fila le quedan 7 días o menos, y sumar más de 7 días nuevos
ESPERA_SI_FALTA_H = 24     # si una búsqueda no alcanzó la meta, la siguiente espera 24 h (no quemar créditos)
REGION = "US"
MIN_VISTAS = int(os.environ.get("USA_MIN_VISTAS", "50000"))
VENDE_PIDE = 10
VENDE_LEIDOS = 15
MAX_PRODUCTOS = int(os.environ.get("USA_MAX_PRODUCTOS", "40"))
MAX_VIDEOS = 60          # 22-dic (Luis): 3 ganadores es el MÍNIMO; se revisan todos los videos y entran todos los ganadores
MIN_GANANCIA = 20.0        # USD por venta
# 18-dic (Luis): "primero bodegas de EE. UU.; si no, desde China con el envío más corto".
ARANCEL_CN = 0.40          # arancel estimado sobre el costo del producto chino (MFN + Sección 301 25 % + 12,5 %)
ADUANA_CN = 2.0            # USD de trámite de aduana por paquete (estimado)
MAX_DIAS_CN = 7            # 22-dic (Luis): desde China solo envíos que lleguen en 7 días o menos
COMISIONES = 0.08          # pasarela + otros, sobre el precio de venta
POR_DIA = 8
CUENTAS = ("A", "B")
DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
HORAS = ["8:00", "11:00", "14:00", "19:00"]  # hora del este de EE. UU.; cada cuenta publica 4

CONSULTAS = ["kitchen gadgets", "kitchen organizer", "cleaning gadgets", "cleaning brush", "mop", "bathroom organizer",
             "laundry", "closet organizer", "home storage", "dispenser", "pet hair remover", "home decor",
             "tiktok made me buy it home", "viral home finds", "amazon home finds", "home must haves"]

PIDE = re.compile(r"(where (can|do|did) (i|you|u) (get|buy|find|order)|where.{0,12}(get|buy|find) (it|this|one)|"
                  r"\blink\b|how much|price|need (this|one|it|that)|want (this|one|it|that)|i need|"
                  r"added (it )?to (my )?cart|in my cart|adding to cart|ordering|just ordered|take my money|"
                  r"where('?s| is) it from|is it on (amazon|tiktok shop)|what('?s| is) it called|name of (this|it))", re.I)
COMPRO = re.compile(r"(i (bought|ordered|have) (this|it|one)|just got (mine|this|it)|mine came|got mine)", re.I)

PROMPT_FILTRO = """We sell in the United States to women aged 25 to 55 who run a home: kitchen, cleaning, organization, bathroom, laundry,
bedroom, pets, and also things close to that life: home decor, garden and patio, hosting, travel and bags, car organization, home office, crafts,
comfort and exercise accessories. These are TikTok Shop US best sellers (title):
{lista}
For each number say if it QUALIFIES: something that same woman would buy for herself, her home, her car or her pet, generic (not a known brand), and SAFE to sell without legal
risk: NOTHING for babies or kids, NO electrical/battery/heating devices, NO cosmetics, supplements, food, chemicals
or medical/health claims. Easy to ship.
Answer ONLY JSON: {{"sirven": [numbers], "nombres": {{"number": "nombre común en español, 2 a 5 palabras"}},
"en": {{"number": "short English catalog keywords, 2 to 5 words"}}}}"""

SQL = base.SQL


def conectar():
    from trabajador import cola
    db = cola.conectar()
    db.execute(SQL)
    return db


def guardar(db, clave, orden, datos):
    db.execute("INSERT INTO bm.ensayo_shop (version, clave, orden, datos) VALUES (%s,%s,%s,%s) "
               "ON CONFLICT (version, clave) DO UPDATE SET datos=EXCLUDED.datos, creado=now()",
               (VERSION, clave, orden, json.dumps(datos, ensure_ascii=False, default=str)))


_EN_CORRIDA = [False]


def ultima(db):
    r = db.execute("SELECT version FROM bm.ensayo_shop WHERE version LIKE 'u%%' AND clave = '__productos__' "
                   "ORDER BY creado DESC LIMIT 1").fetchone()
    return r[0] if r else VERSION


def leer(db=None):
    """Datos de la búsqueda en curso (dentro de main) o de la ÚLTIMA búsqueda (panel /usa)."""
    db = db or conectar()
    db.execute(SQL)
    v = VERSION if _EN_CORRIDA[0] else ultima(db)
    return {c: (d if isinstance(d, (dict, list)) else json.loads(d)) for c, d in db.execute(
        "SELECT clave, datos FROM bm.ensayo_shop WHERE version=%s ORDER BY orden", (v,)).fetchall()}


def probados(db):
    """ids y nombres de los productos ya probados en ensayos anteriores (cualquier versión)."""
    out = set()
    for (d,) in db.execute("SELECT datos FROM bm.ensayo_shop WHERE version LIKE 'u%%' AND clave='__productos__'").fetchall():
        for p in (d if isinstance(d, list) else json.loads(d or "[]")):
            out.add(str(p.get("id")))
            out.add(str(p.get("nombre")).lower())
    return out


def leer_todo(db=None):
    """Resultados de TODOS los ensayos de Estados Unidos (u1, u2 y los semanales). Para la tienda y la publicación.
    Los calendarios de cada semana se juntan en "__calendarios__"."""
    db = db or conectar()
    db.execute(SQL)
    out, cals = {}, []
    for v, c, d in db.execute("SELECT version, clave, datos FROM bm.ensayo_shop WHERE version LIKE 'u%%' "
                              "ORDER BY creado, orden").fetchall():
        d = d if isinstance(d, (dict, list)) else json.loads(d)
        if c == "__calendario__":
            cals.extend(d)
        elif not c.startswith("__"):
            out[c] = d
    out["__calendarios__"] = cals
    return out


def leer_version(db, version):
    return {c: (d if isinstance(d, (dict, list)) else json.loads(d)) for c, d in db.execute(
        "SELECT clave, datos FROM bm.ensayo_shop WHERE version=%s ORDER BY orden", (version,)).fetchall()}


def intencion(textos):
    n = max(1, len(textos))
    return {"leidos": len(textos), "pide": round(100 * sum(1 for t in textos if PIDE.search(t)) / n),
            "compradores": sum(1 for t in textos if COMPRO.search(t))}


def descripcion_no_inglesa(texto):
    """True si la descripción está más en español o portugués que en inglés."""
    from trabajador import descubrir
    base.descripcion_extranjera("")  # prepara el patrón de portugués
    t = " " + str(texto or "").lower() + " "
    es, en, pt = len(descubrir._ES.findall(t)), len(descubrir._EN.findall(t)), len(base._PT.findall(t))
    return max(es, pt) > en and max(es, pt) >= 2


def _oir_local(preparar, archivo):
    """El transcriptor del propio servidor, sin límite. Uno a la vez: ocupa memoria. None si tampoco se puede."""
    try:
        import fcntl
        with open("/tmp/.oido_local", "a") as turno:
            fcntl.flock(turno, fcntl.LOCK_EX)
            return preparar.transcribir(archivo, detectar=True)
    except Exception as e:
        print("oído local:", str(e)[:120], flush=True)
        return None


def idioma_audio(v):
    """'ingles', 'sin_voz' u 'otro' (None si no se pudo escuchar)."""
    import tempfile
    from contenido import preparar
    from trabajador import simulacro
    mp4 = simulacro._mp4(v["url"])
    if not mp4:
        return None
    with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
        f.write(mp4)
        f.flush()
        preparar.IDIOMA["ultimo"] = preparar.IDIOMA["voz"] = None
        palabras = preparar.transcribir_groq(f.name, detectar=True)
        if palabras is None:   # 24-dic: 15 videos quedaron en "no se pudo escuchar" porque el oído gratis tiene tope por hora: entra el del servidor
            palabras = _oir_local(preparar, f.name)
        elif len(palabras) >= 5 and preparar.IDIOMA["ultimo"] not in ("english", "en") and preparar.IDIOMA.get("voz") is False:
            # 24-dic: el rápido dudó de un video que sí hablaba hindi y pasó por "música". Para darlo por música tienen que coincidir los dos oídos
            idioma = preparar.IDIOMA["ultimo"]
            otra = _oir_local(preparar, f.name)
            if otra is None:
                preparar.IDIOMA.update(ultimo=idioma, voz=True)
            else:
                palabras = otra
    if palabras is None:
        return None
    v["voz"] = " ".join(str(p.get("t") or "") for p in palabras if isinstance(p, dict))[:2000]
    if len(palabras) < 5:
        return "sin_voz"
    if preparar.IDIOMA["ultimo"] in ("english", "en"):
        return "ingles"
    if preparar.IDIOMA.get("voz") is False:   # 24-dic: música o ruido que Whisper tomó por "otro idioma": tumbó un zapatero de 1,4 millones de vistas
        v["voz"] = ""
        return "sin_voz"
    return "otro"


# ---------- 1. productos ----------
def productos(excluir=frozenset(), consultas=None, tope=None):
    import ojos
    from trabajador import video_del_producto as vdp
    todos = {}
    for q in consultas or CONSULTAS:
        for p in vdp.shop_buscar(q, REGION):
            if str(p["id"]) not in excluir:
                todos.setdefault(p["id"], {**p, "consulta": q})
    tope = tope or MAX_PRODUCTOS
    lista = sorted(todos.values(), key=lambda p: -p["vendidos"])[:max(80, 2 * tope)]
    out = []
    for k in range(0, len(lista), 80):  # de a 80: con listas más largas la IA se salta números
        out += _filtrar(ojos, lista[k:k + 80])
        if len(out) >= tope:
            break
    vistos, unicos = set(), []
    for p in out:  # dos publicaciones con el mismo nombre no se pisan: cada una se revisa y guarda aparte
        n = p["nombre"]
        while p["nombre"].lower() in vistos:
            p["nombre"] = f"{n} ({len(vistos) + 1})"
        vistos.add(p["nombre"].lower())
        unicos.append(p)
    return [p for p in unicos if p["nombre"].lower() not in excluir][:tope]


def _filtrar(ojos, lista):
    o = ojos.ver(PROMPT_FILTRO.format(lista="\n".join(f"{i + 1}. {p['titulo'][:90]}" for i, p in enumerate(lista))),
                 [], max_tokens=4000)
    sirven, nombres, en = set(), {}, {}
    if isinstance(o, dict):
        for x in o.get("sirven") or []:
            try:
                sirven.add(int(x) - 1)
            except (TypeError, ValueError):
                pass
        nombres = {str(k): str(v) for k, v in (o.get("nombres") or {}).items()}
        en = {str(k): str(v) for k, v in (o.get("en") or {}).items()}
    return [{**p, "nombre": nombres.get(str(i + 1)) or p["titulo"][:50], "en": en.get(str(i + 1)) or p["titulo"][:40]}
            for i, p in enumerate(lista) if i in sirven]


# ---------- 2. proveedor en CJ con bodega en EE. UU. ----------
_CANT = ("storageNum", "totalInventoryNum", "totalInventory", "inventoryNum", "warehouseQuantity", "cjInventoryNum",
         "factoryInventoryNum", "quantity", "num")


def stock_eeuu(resp):
    """Unidades en bodegas de EE. UU. según /product/stock/getInventoryByPid (recorre la respuesta: el formato varía)."""
    total = 0

    def ver(x):
        nonlocal total
        if isinstance(x, dict):
            pais = str(x.get("countryCode") or x.get("areaCountryCode") or "").upper()
            area = str(x.get("areaEn") or x.get("areaName") or x.get("countryNameEn") or "")
            if pais == "US" or "US Warehouse" in area or "United States" in area:
                for k in _CANT:
                    try:
                        if x.get(k) is not None:
                            total += int(float(x[k]))
                            return
                    except (TypeError, ValueError):
                        pass
            for v in x.values():
                ver(v)
        elif isinstance(x, list):
            for v in x:
                ver(v)
    ver((resp or {}).get("data"))
    return total

def _ganancia(r, precio, costo, envio, desde_china):
    """Pone venta, ganancia y precio mínimo en r. Desde China suma arancel y aduana."""
    extra = round(costo * ARANCEL_CN + ADUANA_CN, 2) if desde_china else 0.0
    venta = precio if precio > 0 else round((costo + envio + extra) * 2.5, 2)
    r.update(venta=venta, arancel=extra, ganancia=round(venta * (1 - COMISIONES) - costo - envio - extra, 2))
    if r["ganancia"] < MIN_GANANCIA:
        r["precio_minimo"] = round((MIN_GANANCIA + costo + envio + extra) / (1 - COMISIONES), 2)
    return r


def _num(x):
    try:
        return float(re.sub(r"[^0-9.]", "", str(x or "")) or 0)
    except ValueError:
        return 0.0


def calificar(c):
    """21-dic (Luis): nota del proveedor 0-100. Stock 30 · margen 25 · envío 20 · ventas 15 · reseñas 10.
    Lo que no se pudo medir cuenta la mitad."""
    import math
    stock = c.get("stock")
    p_stock = 15 if stock is None else 30 * min(1, math.log10(stock + 1) / math.log10(5000))
    p_margen = 25 * max(0, min(1, float(c.get("ganancia") or 0) / 40))
    d = c.get("dias_max") or 99
    p_envio = ({True: 20 if d <= 5 else 17 if d <= 7 else 12 if d <= 10 else 0,
                False: 14 if d <= 5 else 10 if d <= 7 else 0}[c.get("origen") == "US"])
    ped = c.get("pedidos")
    p_ventas = 7.5 if not ped else 15 * min(1, math.log10(ped + 1) / 3)
    res = c.get("resenas")
    p_resenas = 5 if not res else 10 * max(0, min(1, (res - 90) / 10))
    return round(p_stock + p_margen + p_envio + p_ventas + p_resenas, 1)


MAX_RESPALDOS = 3


def proveedor_cj(p, tok=None, unidades=None, coherente=None):
    """21-dic (Luis: "siempre hay muchos proveedores: calificarlos y escoger el mejor; si se agota uno, pasar a otro").
    Se juntan TODOS los proveedores del MISMO producto (foto) en AliExpress y CJ, desde EE. UU. o China (≤ 7 días), se
    descartan los que no dejan ganancia, no tienen stock (< mínimo) o la IA dice que no es el mismo producto completo, y
    se califican (stock, margen, envío, ventas, reseñas). Gana el de mejor nota; los siguientes quedan como RESPALDO
    (ya validados) para cambiar solo si el elegido se está agotando."""
    cn = []
    _aliexpress(p, cn)
    r = _cj(p, tok, cn)
    unidades = unidades or unidades_proveedor
    coherente = coherente or coherencia_proveedor
    from trabajador import proveedores
    cands = [x for x in cn if (x.get("origen") == "US" and (x.get("dias_max") or 99) <= proveedores.RESPALDO_DIAS_US)
             or (x.get("origen") != "US" and (x.get("dias_max") or 99) <= MAX_DIAS_CN)]
    cands = [x for x in cands if float(x.get("ganancia") or 0) >= MIN_GANANCIA]
    if not cands:
        return {"ok": False, "motivo": (r or {}).get("motivo") if not cn else
                "hay proveedores del mismo producto, pero ninguno con envío rápido y ≥ 20 USD de ganancia"}
    for x in cands:  # nota previa sin stock para no consultar stock de todos
        x["nota"] = calificar(x)
    validos = []
    for x in sorted(cands, key=lambda c: -c["nota"])[:6]:
        x["stock"] = unidades(x)
        if x["stock"] is not None and x["stock"] < STOCK_MIN_ENTRADA:
            continue
        x["nota"] = calificar(x)
        validos.append(x)
    validos.sort(key=lambda c: -c["nota"])
    elegidos = []
    for x in validos:
        if len(elegidos) > MAX_RESPALDOS:
            break
        c = coherente(p, x)
        if c.get("coherente") is True:
            elegidos.append(x)
    if not elegidos:
        return {"ok": False, "motivo": "ningún proveedor del mismo producto pasó stock y revisión de producto completo"}
    mejor = {**elegidos[0], "ok": True, "coherente_ok": True}
    mejor["respaldos"] = [{k: x.get(k) for k in ("fuente", "pid", "vid", "variante", "link", "origen", "costo", "envio",
                                                  "dias", "dias_max", "ganancia", "stock", "nota", "img", "nombre_cj", "nombre")}
                          for x in elegidos[1:]]
    return mejor


def _dias_max(txt):
    m = re.findall(r"\d+", str(txt or ""))
    return int(m[-1]) if m else 99


def _aliexpress(p, cn):
    """Vendedores de AliExpress del mismo producto (respaldos y reemplazos). 23-dic: usa la búsqueda corregida; la de antes mandaba la
    foto mal y preguntaba el envío sin variante, así que nunca encontró ninguno."""
    import ia
    from trabajador import proveedores
    ref = ia.bajar_imagen(p["img"])
    if not ref:
        return
    p = {**p, "plazo_us": proveedores.RESPALDO_DIAS_US}
    try:
        ops, _ = proveedores.de_aliexpress(p, ref)
    except Exception as e:
        print("AliExpress:", str(e)[:120], flush=True)
        return
    for o in ops:
        v = max(o["vs"], key=lambda v: v["stock"] or 0)
        pv, _ = proveedores.cuentas({**{k: x for k, x in o.items() if k not in ("vs", "nota")}, "vid": v["vid"], "variante": v["variantKey"], "variante_img": v["variantImage"],
                                     "img": v["variantImage"] or o["img"], "costo": v["variantSellPrice"], "stock": v["stock"]}, p)
        if pv:
            cn.append(pv)


def _variante(v):
    """21-dic (Luis: coherencia): el modelo EXACTO que se vende (tamaño, pisos, color). Antes no se guardaba: la página
    del carrito mostraba 11 modelos y no decía cuál llega."""
    v = v or {}
    nombre = str(v.get("variantNameEn") or v.get("variantKey") or v.get("variantName") or "").strip()
    return {"vid": v.get("vid"), "variante": nombre[:120], "variante_img": v.get("variantImage") or ""}


def _cj(p, tok, cn):
    """CJ por foto y por nombre en inglés: devuelve el de bodega en EE. UU. (ok) o el motivo; los que solo salen de
    China quedan en cn con su envío más rápido."""
    import ia
    import gestor
    import radar
    try:
        tok = tok or radar.cj_token()
    except BaseException as e:
        return {"ok": False, "motivo": f"CJ no conectó: {str(e)[:80]}"}
    ref = ia.bajar_imagen(p["img"])
    cands = (gestor.cj_por_imagen(tok, p["img"]) or []) + gestor.cj_por_nombre(tok, p.get("en") or p["titulo"][:40])
    vistos = set()
    respaldo = None  # el mismo producto pero sin bodega en EE. UU. (se sigue buscando otro proveedor que sí tenga)
    for c in cands:
        if c["pid"] in vistos or not c.get("img"):
            continue
        vistos.add(c["pid"])
        if len(vistos) > 8:
            break
        img = ia.bajar_imagen(c["img"])
        if not (ref and img) or ia.comparar_fotos(img, ref).get("mismo") != "igual":
            continue
        d = (radar.cj_get(tok, "/product/query", pid=c["pid"]).get("data") or {})
        vs = d.get("variants") or []
        stock_us = stock_eeuu(radar.cj_get(tok, "/product/stock/getInventoryByPid", pid=c["pid"]))
        con_us = [v for v in vs if any(str(i.get("countryCode")) == "US" for i in v.get("inventories") or [])]
        if stock_us > 0 and not con_us:
            con_us = vs  # el inventario por producto dice que hay en EE. UU.: vale cualquier variante
        r_stock = stock_us
        r = {"pid": c["pid"], "nombre_cj": c.get("nombre"), "img": c.get("img"), "link": f"https://cjdropshipping.com/product/producto-p-{c['pid']}.html",
             "stock_us": r_stock}
        if not con_us:
            respaldo = respaldo or {**r, "ok": False, "motivo": "CJ lo tiene, pero sin stock en bodega de EE. UU."}
            v0 = max(vs, key=lambda x: float(x.get("variantSellPrice") or 0)) if vs else None
            if v0 and v0.get("vid"):
                c0 = float(v0.get("variantSellPrice") or c.get("precio") or 0)
                ms = (radar.cj_post(tok, "/logistic/freightCalculate", {"startCountryCode": "CN", "endCountryCode": "US",
                                                                       "products": [{"quantity": 1, "vid": v0["vid"]}]}).get("data") or [])
                ms = sorted([{"fee": float(m.get("logisticPrice") or 0), "dias": m.get("logisticAging")} for m in ms],
                            key=lambda m: (_dias_max(m["dias"]), m["fee"]))
                if ms and c0 > 0:
                    rc = {**r, **_variante(v0), "fuente": "CJ", "origen": "CN", "costo": round(c0, 2), "envio": round(ms[0]["fee"], 2),
                          "pedidos": int(c.get("tiendas") or 0),
                          "dias": ms[0]["dias"], "dias_max": _dias_max(ms[0]["dias"])}
                    cn.append(_ganancia(rc, float(p.get("precio") or 0), c0, ms[0]["fee"], True))
            continue
        v = max(con_us, key=lambda x: float(x.get("variantSellPrice") or 0))
        costo = float(v.get("variantSellPrice") or c.get("precio") or 0)
        ms = (radar.cj_post(tok, "/logistic/freightCalculate", {"startCountryCode": "US", "endCountryCode": "US",
                                                               "products": [{"quantity": 1, "vid": v["vid"]}]}).get("data") or [])
        ms = sorted([{"fee": float(m.get("logisticPrice") or 0), "dias": m.get("logisticAging")} for m in ms], key=lambda m: m["fee"])
        envio = ms[0] if ms else None
        precio = float(p.get("precio") or 0)
        r.update(_variante(v))
        r.update(fuente="CJ", origen="US", costo=round(costo, 2), envio=envio and round(envio["fee"], 2),
                 dias=envio and envio["dias"], dias_max=envio and _dias_max(envio["dias"]), precio_tiktok=precio)
        if not envio:
            respaldo = {**r, "ok": False, "motivo": "sin envío dentro de EE. UU."}
            continue
        # precio de venta: el de TikTok Shop si viene; si no, 2.5 veces el costo con envío (referencia del mercado)
        _ganancia(r, precio, costo, envio["fee"], False)
        r["pedidos"] = int(c.get("tiendas") or 0)  # CJ no da ventas: tiendas que lo venden (señal de demanda)
        cn.append(r)  # 21-dic: se califica junto con los demás
    return respaldo or {"ok": False, "motivo": "CJ no tiene el mismo producto"}


# ---------- 3. videos ----------
def coherencia_proveedor(p, pv):
    """¿Lo que vende el proveedor es el producto que vamos a anunciar? (IA gratis; sin respuesta = no se da por bueno)"""
    from trabajador import coherencia
    return coherencia.revisar_producto(p.get("titulo") or p.get("nombre"), p.get("titulo") or p.get("nombre"),
                                       pv.get("nombre_cj") or pv.get("nombre") or "",
                                       coherencia._imagen(pv["img"]) if pv.get("img") else None,
                                       coherencia._imagen(p["img"]) if p.get("img") else None)


# 21-dic (Luis: "siempre hay stock en productos ganadores… no seamos tan exigentes"): mínimo razonable para entrar;
# si baja, el vigilante busca otro proveedor del mismo producto antes de que se acabe
STOCK_MIN_ENTRADA = int(os.environ.get("USA_STOCK_MIN", "100"))


# 22-dic (Luis: "que tenga varios proveedores"): con un solo proveedor y sin respaldo, tiene que tener stock de sobra
STOCK_SIN_RESPALDO = int(os.environ.get("USA_STOCK_SIN_RESPALDO", "300"))


def unidades_proveedor(pv):
    """Unidades del proveedor elegido (mismo cálculo que el vigilante de stock). None si no se sabe."""
    from trabajador import stock_usa
    mf = ({"ae_pid": pv.get("pid"), "ae_sku": pv.get("vid")} if pv.get("fuente") == "AliExpress" else
          {"cj_pid": pv.get("pid"), "cj_vid": pv.get("vid"), "origen_envio": pv.get("origen")})
    try:
        import radar
        try:
            tok = radar.cj_token()
        except BaseException:
            tok = None
        return stock_usa.consultar(radar.cj_get if tok else None, tok, {"mf": mf, "skus": []})
    except Exception:
        return None


A_MEDIAS = "no se gastó más"


def medir_videos(p, r, vids=None, minimo=0, portada=True):
    """Los videos de afiliadas de p["url"], cada uno con su motivo de descarte o su nota. (videos, comentarios leídos).
    23-dic, en dos vueltas: primero lo GRATIS de todos (números, seguidores, idioma escrito); si no quedan `minimo` que puedan
    ganar, ahí para y no gasta ni un crédito en comentarios. portada=False: no descarta por la portada (muchas afiliadas ponen
    su cara); quien decide si es el mismo producto es el juez que mira el video entero."""
    import ia
    from trabajador import nota_video as nv
    from trabajador import semana, simulacro
    from trabajador import video_del_producto as vdp
    vids = vdp.shop_videos(p["url"], REGION) if vids is None else vids
    del_proveedor = [v for v in vids if v.get("origen") == "cj"]   # 25-dic: no tienen vistas que medir
    if del_proveedor:
        from trabajador import videos_cj
        videos_cj.medir(p, del_proveedor, ia.bajar_imagen(p["img"]))
        otros = [v for v in vids if v.get("origen") != "cj"]
        if not otros:
            r["videos_total"] = len(vids)
            return del_proveedor, []
        a, b = medir_videos(p, r, otros, max(0, minimo - sum(1 for v in del_proveedor if v["ganador"])), portada)
        r["videos_total"] = len(vids)
        return del_proveedor + a, b
    r["videos_total"] = len(vids)
    vids = sorted(vids, key=lambda v: -v["play_count"])[:MAX_VIDEOS]
    r["con_numeros"] = sum(1 for v in vids if v["play_count"] >= MIN_VISTAS)
    base.revisar_portadas(p, vids)
    ref = ia.bajar_imagen(p["img"])
    ahora = time.time()
    voces = []
    for v in vids:
        motivo, m = None, {"vistas": v["play_count"],
                           "dias": round((ahora - v["create_time"]) / 86400) if v.get("create_time") else None}
        # obligatorios (los baratos primero)
        if v["play_count"] < MIN_VISTAS:
            motivo = f"menos de {MIN_VISTAS // 1000} mil vistas"
        elif portada and v.get("mismo") is False:
            motivo = "otro producto"
        elif v.get("negocio"):
            motivo = "de un negocio"
        elif v.get("texto_pantalla") in ("es", "pt", "otro"):
            motivo = f"texto en pantalla en {v['texto_pantalla']}"
        elif descripcion_no_inglesa(v.get("title")):
            motivo = "descripción en otro idioma"
        if not motivo:
            m.update(nv.numeros(v["url"]))
            m["seguidores"] = nv.seguidores((v.get("author") or {}).get("unique_id"))
            motivo = nv.piso(m)
            if not motivo and nv.techo(m) < nv.GANADOR:
                motivo = f"no puede llegar a ganador (máximo {nv.techo(m)})"
        v["motivo"], v["medidas"] = motivo, m
    vivos = [v for v in vids if not v["motivo"]]
    if len(vivos) < minimo:
        for v in vivos:
            v["motivo"] = f"{A_MEDIAS}: solo {len(vivos)} con números para ganar"
        return vids, voces
    for i, v in enumerate(vivos):
        motivo, m = None, v["medidas"]
        if sum(1 for x in vivos[:i] if not x["motivo"]) + len(vivos) - i < minimo:
            v["motivo"] = f"{A_MEDIAS}: ya no alcanzan"
            continue
        v["idioma"] = idioma_audio(v)
        if v["idioma"] == "otro":
            motivo = "habla en otro idioma"
        elif v["idioma"] is None:
            motivo = "no se pudo escuchar"
        if not motivo:
            textos = semana.comentarios(v)
            voces.extend(textos)  # 21-dic (Luis): escucha del mercado: ya no se botan, sirven para vender el producto
            c = intencion(textos)
            v["comentarios"] = c
            m["pide"] = c["pide"] if c["leidos"] >= 5 else None
            v["vende"] = c["leidos"] >= VENDE_LEIDOS and c["pide"] >= VENDE_PIDE
            if nv.techo(m) < nv.GANADOR:
                motivo = f"no puede llegar a ganador (máximo {nv.techo(m)})"
        if not motivo:
            m["demo"], m["calidad_visual"], por_que = nv.mirar(simulacro._mp4(v["url"]), ref, p.get("en") or p["nombre"])
            m["nota"] = nv.nota(m)
            if m["nota"] < nv.GANADOR:
                motivo = f"nota {m['nota']} (ganador desde {nv.GANADOR})"
            elif m["calidad_visual"] is None or m["calidad_visual"] < nv.piso_calidad(m.get("vistas")):  # buenos números no bastan: tiene que verse bien
                motivo = f"calidad visual {m['calidad_visual'] if m['calidad_visual'] is not None else 'sin revisar'}: {por_que}"
        v["ganador"] = not motivo
        v["motivo"] = motivo
    return vids, voces


def revisar_promesas(p, r, vids):
    """Quita los videos que prometen algo que el proveedor no manda. Puede cambiar r["proveedor"] por un respaldo que sí."""
    from trabajador import nota_video as nv
    from trabajador import simulacro
    # 22-dic (Luis): lo que el video dice que trae, el proveedor lo tiene que mandar (kits, combos, regalos, cantidades)
    from trabajador import promesa_video as pvid
    con_nota = [v for v in vids if v.get("ganador")]
    if len(con_nota) >= nv.MIN_GANADORES:  # si no alcanza a validar, no se gasta IA
        promesas = {v["url"]: pvid.promesa(simulacro._mp4(v["url"]), p.get("en") or p["nombre"], v.get("voz"), v.get("title"),
                                           (v.get("medidas") or {}).get("duracion")) for v in con_nota}
        r["proveedor"], faltas = pvid.escoger(r["proveedor"], promesas)
        for v in con_nota:
            v["promete"] = [f"{x['cantidad']} {x['es']}" for x in promesas[v["url"]] or []]
            f = faltas.get(v["url"])
            if f != []:
                v["ganador"] = False
                v["motivo"] = ("no se pudo comprobar qué promete el video" if f is None
                               else "promete algo que el proveedor no manda: " + ", ".join(f[:3]))
        quedan = [v for v in con_nota if v.get("ganador") and v.get("voz")]
        if quedan:  # 22-dic: promesas que no cumplimos (entrega, garantía, medidas…): pocas se silencian al editar; muchas, no entra
            import ia
            from contenido import limpieza_en
            pv = r["proveedor"]
            datos = pvid.hechos(p["titulo"], pv, pvid.paquete(pv))
            for v in quedan:
                de_mas = limpieza_en.promesas_de_mas(v["voz"], datos, (v.get("medidas") or {}).get("duracion"), ia)
                if de_mas:
                    v["ganador"], v["motivo"] = False, "hace demasiadas promesas que no cumplimos: " + "; ".join(de_mas[:3])


def probar(p, tok=None, proveedor=None):
    """proveedor: el ya comprobado de un producto que está a la venta (ver videos_exactos): no se busca otro.
    22-dic (Luis): PRIMERO el proveedor (lo básico: bodega en EE. UU.; si no, desde China en 7 días o menos). Sin
    proveedor no se gasta nada en videos. Con proveedor (ya sabemos exactamente qué producto es), se buscan sus videos
    y cada uno saca su nota (trabajador/nota_video.py). El producto queda VALIDADO con al menos 3 videos ganadores."""
    import ia
    from trabajador import nota_video as nv
    from trabajador import simulacro
    t0 = time.time()
    r = {"producto": p["nombre"], "titulo": p["titulo"], "region": REGION, "vendidos": p["vendidos"], "url": p["url"],
         "img": p["img"], "precio": p.get("precio"), "videos_total": 0, "sirven": 0, "venden": 0, "ganadores": 0,
         "valido": False, "videos": [], "motivos": {}}
    r["proveedor"] = proveedor or proveedor_cj(p, tok)
    if not r["proveedor"].get("ok"):
        r["motivo"] = "sin proveedor: " + str(r["proveedor"].get("motivo") or "?")
        r["minutos"] = round((time.time() - t0) / 60, 1)
        return r
    # 21-dic (Luis: "el orden era primero proveedor y después videos"): el proveedor tiene que mandar EL MISMO producto
    # completo (no un repuesto, recambio o accesorio: pasó con el trapeador, cuyo proveedor era un engranaje). Se revisa
    # AQUÍ, antes de gastar en videos.
    r["coherencia"] = ({"coherente": True, "motivo": ""} if r["proveedor"].get("coherente_ok")
                       else coherencia_proveedor(p, r["proveedor"]))
    if r["coherencia"]["coherente"] is not True:
        r["proveedor"] = {**r["proveedor"], "ok": False}
        r["motivo"] = "el proveedor no manda el mismo producto completo: " + (r["coherencia"]["motivo"] or "sin revisar")
        r["minutos"] = round((time.time() - t0) / 60, 1)
        return r
    # 21-dic (Luis: "no podemos tener stock tan bajo"): sin stock de sobra el producto no entra (no se gasta en videos)
    u = unidades_proveedor(r["proveedor"])
    r["proveedor"]["stock"] = u
    if u is None or u < STOCK_MIN_ENTRADA:
        r["proveedor"] = {**r["proveedor"], "ok": False}
        r["motivo"] = ("no pude confirmar el stock del proveedor" if u is None
                       else f"el proveedor tiene solo {u} unidades (mínimo {STOCK_MIN_ENTRADA})")
        r["minutos"] = round((time.time() - t0) / 60, 1)
        return r
    if not proveedor and not r["proveedor"].get("respaldos") and u < STOCK_SIN_RESPALDO:
        r["proveedor"] = {**r["proveedor"], "ok": False}
        r["motivo"] = f"un solo proveedor, sin respaldo, y con {u} unidades (sin respaldo pedimos {STOCK_SIN_RESPALDO})"
        r["minutos"] = round((time.time() - t0) / 60, 1)
        return r
    vids, voces = medir_videos(p, r)
    revisar_promesas(p, r, vids)
    # 23-dic (Luis: "en automático, antes de validar, para no arreglar sobre el camino"): el video tiene que mostrar
    # EXACTAMENTE lo que manda el proveedor (el definitivo: arriba pudo cambiar). Sin 3 videos así, no se valida.
    con_nota = [v for v in vids if v.get("ganador")]
    if len(con_nota) >= nv.MIN_GANADORES:
        from trabajador import video_igual
        pv = r["proveedor"]
        suyas = [b for b in (ia.bajar_imagen(u) for u in dict.fromkeys([pv.get("variante_img") or pv.get("img")]) if u) if b]
        for v in con_nota:
            v["igual"], por_que = video_igual.juzgar(simulacro._mp4(v["url"]), suyas, p.get("en") or p["nombre"], pv.get("variante") or "")
            if v["igual"] != "si":
                v["ganador"] = False
                v["motivo"] = ("no es exactamente lo que manda el proveedor: " if v["igual"] else "no se pudo comprobar que sea el mismo: ") + por_que
    simulacro.MP4S.clear()
    ganadores = [v for v in vids if v.get("ganador")]
    st = r["proveedor"].get("stock")
    if ganadores and not proveedor and not r["proveedor"].get("respaldos") and st is not None and st < STOCK_SIN_RESPALDO:
        for v in ganadores:  # los otros proveedores no mandan lo que dicen los videos: vuelve a contar como uno solo
            v["ganador"], v["motivo"] = False, "un solo proveedor manda lo que dice el video, y con poco stock"
        ganadores = []
    r["ganadores"] = len(ganadores)
    r["valido"] = len(ganadores) >= nv.MIN_GANADORES
    # 'sirven' = videos que entran a la fila (usa.subir sube el producto solo si es > 0)
    r["sirven"] = len(ganadores) if r["valido"] else 0
    r["venden"] = sum(1 for v in ganadores if v.get("vende")) if r["valido"] else 0
    from trabajador import escucha_usa
    r["voces"] = escucha_usa.limpiar(voces)[:400]
    malo = escucha_usa.riesgo(voces)
    if r["valido"] and malo:  # 21-dic: viral pero se daña → no entra (quejas y reembolsos)
        r["valido"], r["sirven"], r["venden"] = False, 0, 0
        r["motivo"] = malo
    elif not r["valido"]:
        r["motivo"] = f"solo {len(ganadores)} video(s) ganador(es); hacen falta {nv.MIN_GANADORES}"
    for v in vids:
        if v.get("motivo"):
            k = re.sub(r"\(.*?\)|\d+", "", v["motivo"].split(":")[0]).strip()
            r["motivos"][k] = r["motivos"].get(k, 0) + 1
    r["videos"] = [{"url": v["url"], "vistas": v["play_count"], "autor": (v.get("author") or {}).get("unique_id"),
                    "fecha": dt.datetime.fromtimestamp(v["create_time"], dt.timezone.utc).strftime("%Y-%m-%d") if v.get("create_time") else "",
                    "texto": str(v.get("title") or "")[:100], "idioma": v.get("idioma"), "motivo": v.get("motivo"),
                    "pide": (v.get("comentarios") or {}).get("pide"), "leidos": (v.get("comentarios") or {}).get("leidos"),
                    "vende": v.get("vende"), "ganador": bool(v.get("ganador")), "nota": (v.get("medidas") or {}).get("nota"),
                    "medidas": v.get("medidas"), "promete": v.get("promete"),
                    "porque": nv.porque(v["medidas"]) if (v.get("medidas") or {}).get("nota") is not None else None}
                   for v in vids]
    r["minutos"] = round((time.time() - t0) / 60, 1)
    return r


# ---------- 4. calendario: 8 al día en 2 cuentas ----------
def _usables(x):
    """Videos de un producto que entran a la fila: corridas nuevas = solo ganadores de productos validados; las
    viejas (antes del 22-dic) = los que no tenían motivo."""
    if "valido" in x:
        vs = [v for v in x.get("videos") or [] if v.get("ganador")] if x.get("valido") else []
        return sorted(vs, key=lambda v: -(v.get("nota") or 0))
    vs = [v for v in x.get("videos") or [] if not v.get("motivo")]
    return sorted(vs, key=lambda v: (not v.get("vende"), -(v.get("vistas") or 0)))


def calendario(rs):
    """Reparte TODOS los videos que entran (los días que hagan falta), rotando productos: el mismo producto no sale
    dos veces el mismo día. Primero los de bodega en EE. UU."""
    colas = []

    def _cn(x):
        return (x.get("proveedor") or {}).get("origen", "US") != "US"
    for x in sorted(rs, key=lambda x: (_cn(x), -x.get("venden", 0), -x.get("sirven", 0))):
        if not (x.get("proveedor") or {}).get("ok"):
            continue
        vs = _usables(x)
        if vs:
            colas.append([x["producto"], list(vs)])
    cal, n = [], 0
    while any(c[1] for c in colas) and n < 400:
        dia = DIAS[n % 7] if n < 7 else f"Día {n + 1}"
        hoy = set()
        for h in HORAS:
            elegido = next((c for c in colas if c[1] and c[0] not in hoy), None)
            if not elegido:
                elegido = next((c for c in colas if c[1]), None)  # solo queda un producto: se repite antes que dejar el hueco
            if not elegido:
                break
            v = elegido[1].pop(0)
            hoy.add(elegido[0])
            colas.remove(elegido)
            colas.append(elegido)
            cal.append({"dia": dia, "hora": h, "cuenta": CUENTAS[len(cal) % 2], "producto": elegido[0], "url": v["url"],
                        "vende": bool(v.get("vende")), "vistas": v.get("vistas"), "nota": v.get("nota")})
        n += 1
    return cal


# ---------- reporte ----------
def resumen(rs, cal, falta=None):
    from trabajador import nota_video as nv
    con_prov = [x for x in rs if (x.get("proveedor") or {}).get("ok")]
    con_us = [x for x in con_prov if x["proveedor"].get("origen", "US") == "US"]
    validos = [x for x in rs if x.get("valido")]
    ganadores = sum(x.get("sirven", 0) for x in validos)
    l = [f"🇺🇸 Búsqueda Estados Unidos terminada: revisé {len(rs)} productos de hogar de TikTok Shop US.",
         f"• Con proveedor: {len(con_prov)} (🇺🇸 bodega en EE. UU.: {len(con_us)} · 🇨🇳 desde China en {MAX_DIAS_CN} días o menos: "
         f"{len(con_prov) - len(con_us)}). Sin proveedor no se revisaron videos.",
         f"• Validados (al menos {nv.MIN_GANADORES} videos con nota {nv.GANADOR}+): {len(validos)} productos · "
         f"{ganadores} videos ganadores = {ganadores / POR_DIA_REAL:.1f} días de publicaciones.",
         ]
    for x in sorted(validos, key=lambda x: -x.get("sirven", 0))[:10]:
        notas = sorted((v.get("nota") or 0 for v in x.get("videos") or [] if v.get("ganador")), reverse=True)
        l.append(f"   ✅ {x['producto']}: {x['sirven']} ganadores (notas {', '.join(map(str, notas[:5]))})")
    if falta:
        l.append(f"⚠️ No alcancé la meta: faltan {falta} videos para completar una semana. Vuelvo a buscar en "
                 f"{ESPERA_SI_FALTA_H} h con productos nuevos.")
    mot = {}
    for x in rs:
        if not x.get("valido"):
            k = str(x.get("motivo") or "?").split(":")[0]
            k = re.sub(r"\d+", "N", k)
            mot[k] = mot.get(k, 0) + 1
    if mot:
        l.append("• No validados: " + " · ".join(f"{k}: {n}" for k, n in sorted(mot.items(), key=lambda z: -z[1])))
    l.append("Los productos validados se suben solos a la tienda y sus videos entran a la fila.")
    return "\n".join(l)


_e = base._e


def pagina(datos):
    rs = [v for k, v in datos.items() if not k.startswith("__") and isinstance(v, dict)]
    cal = datos.get("__calendario__") or []
    meta = POR_DIA * len(DIAS)
    llenos = sum(1 for c in cal if c.get("producto"))
    cards = []
    for x in sorted(rs, key=lambda x: (-x.get("venden", 0), -x.get("sirven", 0))):
        pv = x.get("proveedor") or {}
        if pv.get("ok"):
            donde = "🇺🇸 bodega en EE. UU." if pv.get("origen", "US") == "US" else "🇨🇳 desde China (envío más corto)"
            prov = (f"✅ {_e(pv.get('fuente') or 'CJ')} {donde}: costo {pv.get('costo')} USD + envío {pv.get('envio')} USD ({_e(pv.get('dias'))} días)"
                    + (f" + arancel y aduana {pv.get('arancel')} USD" if pv.get("arancel") else "") + " · "
                    f"venta {pv.get('venta')} USD → <b>ganancia {pv.get('ganancia')} USD</b>"
                    + (f" · para ganar {MIN_GANANCIA:.0f} USD hay que venderlo a {pv['precio_minimo']} USD" if pv.get("precio_minimo") else "")
                    + f" · <a href='{_e(pv.get('link'))}' target=_blank>ver en CJ</a>")
        else:
            prov = "❌ Proveedor: " + _e(pv.get("motivo") or "—")
        vids = "".join(
            f"<li>{'🏆' if v.get('ganador') else ('💰' if v.get('vende') else ('✅' if not v.get('motivo') else '❌'))} "
            + (f"<b>nota {v['nota']}</b> · " if v.get("nota") is not None else "") + 
            f"<a href='{_e(v['url'])}' target=_blank>{(v.get('vistas') or 0) / 1000:.0f} mil</a> · {_e(v.get('fecha'))} · @{_e(v.get('autor'))} · "
            + (f"{_e(v.get('pide'))} % piden ({_e(v.get('leidos'))} leídos) · {_e(v.get('idioma'))}" if not v.get("motivo") else _e(v.get("motivo")))
            + f" · {_e((v.get('texto') or '')[:60])}</li>" for v in x.get("videos") or [])
        mot = " · ".join(f"{_e(k)}: {n}" for k, n in (x.get("motivos") or {}).items())
        cards.append(f"""<div class=c><h3>{_e(x['producto'])} <small>(US · {x.get('vendidos', 0):,} vendidos · {_e(x.get('precio') or '?')} USD)</small></h3>
<p><a href='{_e(x.get('url'))}' target=_blank>Ver en TikTok Shop</a> · {_e(x.get('titulo', '')[:90])}</p>
<p>Videos de afiliadas: {x.get('videos_total', 0)} · con {MIN_VISTAS // 1000} mil+: {x.get('con_numeros', 0)} ·
<b>🏆 ganadores: {x.get('ganadores', x.get('sirven', 0))}</b> · <b>{'✅ validado' if x.get('valido', x.get('sirven')) else '❌ no validado'}</b> · del último mes: {x.get('recientes', 0)} · {x.get('minutos')} min</p>
<p>{prov}</p><p style=color:#777>Descartados: {mot or '—'}</p>{('<p style=color:#b00>' + _e(x['error']) + '</p>') if x.get('error') else ''}<ol>{vids}</ol></div>""")
    filas = "".join(f"<tr><td>{_e(c['dia'])}</td><td>{_e(c['hora'])}</td><td>{_e(c['cuenta'])}</td><td>"
                    + (f"{'💰 ' if c.get('vende') else ''}<a href='{_e(c.get('url'))}' target=_blank>{_e(c['producto'])}</a>" if c.get("producto") else "<span style=color:#b00>vacío</span>")
                    + "</td></tr>" for c in cal)
    return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ensayo Estados Unidos</title><style>body{{font-family:system-ui;background:#f6f2ee;padding:16px;max-width:960px;margin:auto}}
.c,table{{background:#fff;border-radius:12px;padding:12px 16px;margin:12px 0}}td{{padding:3px 12px}}small{{color:#888;font-weight:normal}}</style>
<h2>🇺🇸 Última búsqueda de Estados Unidos</h2>
<p>Orden: primero el proveedor (bodega en EE. UU.; si no, desde China en {MAX_DIAS_CN} días o menos), después los videos.
Cada video: mismo producto, en inglés o sin voz, {MIN_VISTAS // 1000} mil+ vistas, sin negocio, y su NOTA de 0 a 100.
🏆 Ganador = nota 70+. El producto se valida con al menos 3 ganadores y solo sus ganadores entran a la fila.</p>
<h3>Calendario de la semana: {llenos} de {meta} (8 al día, cuentas A y B)</h3>
<table><tr><td><b>Día</b></td><td><b>Hora (este)</b></td><td><b>Cuenta</b></td><td><b>Video</b></td></tr>{filas}</table>
{''.join(cards) or '<p>Todavía no hay resultados: tarda 1 a 3 horas.</p>'}"""


def dias_en_fila(db):
    """Días de publicaciones que quedan: videos pendientes (de productos no archivados) + los ganadores de corridas
    terminadas que todavía no entraron a la fila, a 4 por día."""
    pend = db.execute("SELECT count(*) FROM bm.usa_videos v LEFT JOIN bm.usa_productos p ON p.producto = v.producto "
                      "WHERE v.estado = 'pendiente' AND v.igual IS DISTINCT FROM 'no' AND NOT coalesce((p.datos->>'archivado')::boolean, false) "
                      "AND NOT coalesce((p.datos->>'agotado')::boolean, false)").fetchone()[0]
    # lo que ya encontró una búsqueda terminada y todavía no pasó a la fila (usa.cargar corre cada 5 min)
    cargados = {u for (u,) in db.execute("SELECT video FROM bm.usa_videos").fetchall()}
    sin_cargar = {c.get("url") for c in leer_todo(db).get("__calendarios__") or [] if c.get("url")} - cargados
    return (pend + len(sin_cargar)) / POR_DIA_REAL


def corrida_abierta(db):
    """Versión de una búsqueda que empezó y no terminó (para seguirla sin repetir gasto), o None."""
    for (v,) in db.execute("SELECT DISTINCT version FROM bm.ensayo_shop WHERE version LIKE 'u20%%' "
                           "AND clave = '__productos__' ORDER BY version DESC").fetchall():
        if not db.execute("SELECT 1 FROM bm.semana_marcas WHERE clave = %s", (f"ensayo_usa_{v}_hecho",)).fetchone():
            return v
    return None


def en_espera(db, ahora=None):
    ahora = ahora or dt.datetime.now(dt.timezone.utc)
    r = db.execute("SELECT max(creada) FROM bm.semana_marcas WHERE clave LIKE 'usa_busqueda_corta:%%'").fetchone()
    return bool(r and r[0] and ahora - r[0] < dt.timedelta(hours=ESPERA_SI_FALTA_H))


def main(ahora=None):
    global VERSION
    from trabajador import nota_video as nv
    from trabajador import semana
    db = conectar()
    if not db.execute("SELECT pg_try_advisory_lock(%s)", (CANDADO,)).fetchone()[0]:
        return {"nota": "ya está corriendo"}
    ahora = ahora or dt.datetime.now(dt.timezone.utc)
    # 22-dic (Luis: "solo me queda un dólar en Anthropic"): la búsqueda usa SOLO IA gratis (Gemini, Groq y CLIP local).
    # Si Gemini se queda sin cupo, el video queda "sin medir" en ese punto (vale la mitad), pero no se toca Claude.
    if os.environ.get("USA_BUSQUEDA_CLAUDE") != "1":
        import ia
        if "busqueda_solo_gratis" not in ia._SIN_SALDO:
            ia._SIN_SALDO.append("busqueda_solo_gratis")
    abierta = corrida_abierta(db)
    if abierta:
        VERSION = abierta
    else:
        dias = dias_en_fila(db)
        if dias > META_DIAS:
            return {"nota": f"la fila alcanza {dias:.1f} días: todavía no hace falta buscar"}
        if en_espera(db, ahora):
            return {"nota": "la última búsqueda no alcanzó la meta: espero 24 h antes de otra"}
        VERSION = f"u{ahora:%Y%m%d%H%M}"
    _EN_CORRIDA[0] = True
    datos = leer(db)
    meta = int(META_DIAS * POR_DIA_REAL) + 1   # MÁS de una semana de videos nuevos
    if "__productos__" in datos:
        ps = datos["__productos__"]
    else:
        ps = productos(excluir=probados(db))
        if not ps:
            semana.avisar("⛔ Búsqueda Estados Unidos: ScrapeCreators no devolvió productos nuevos. Lo reintento solo en 30 min.")
            return {"nota": "sin productos"}
        guardar(db, "__productos__", -1, ps)
        semana.avisar(f"🇺🇸 A la fila le queda 1 semana o menos: empecé a buscar productos ganadores ({len(ps)} candidatos). "
                      f"Primero el proveedor, luego los videos; paro al sumar más de una semana ({meta} videos ganadores).")
    tok = None
    try:
        import radar
        tok = radar.cj_token()
    except BaseException:
        pass
    nuevos = sum(v.get("sirven", 0) for k, v in datos.items() if not k.startswith("__") and isinstance(v, dict))
    for i, p in enumerate(ps):
        if nuevos >= meta:
            break
        if p["nombre"] in datos:
            continue
        try:
            r = probar(p, tok)
        except Exception as e:
            r = {"producto": p["nombre"], "error": str(e)[:200], "sirven": 0, "venden": 0, "valido": False,
                 "motivo": "error: " + str(e)[:80]}
        guardar(db, p["nombre"], i, r)
        nuevos += r.get("sirven", 0)
        print(f"· {p['nombre']}: proveedor {(r.get('proveedor') or {}).get('ok')} · ganadores {r.get('ganadores')} · "
              f"válido {r.get('valido')} · llevo {nuevos}/{meta} · {r.get('minutos')} min", flush=True)
    rs = [v for k, v in leer(db).items() if not k.startswith("__")]
    cal = calendario(rs)
    guardar(db, "__calendario__", 9999, cal)
    semana.marcar(db, f"ensayo_usa_{VERSION}_hecho")
    falta = max(0, meta - nuevos)
    if falta:
        semana.marcar(db, f"usa_busqueda_corta:{VERSION}")
    txt = resumen(rs, cal, falta)
    semana.avisar(txt)
    return {"nota": txt, "nuevos": nuevos, "meta": meta, "version": VERSION}


def lanzar():
    """Cada 30 min: solo arranca la búsqueda (aparte, tarda horas) si hace falta o si hay una a medias."""
    import subprocess
    db = conectar()
    if not corrida_abierta(db):
        dias = dias_en_fila(db)
        if dias > META_DIAS:
            return {"nota": f"la fila alcanza {dias:.1f} días: no hace falta buscar"}
        if en_espera(db):
            return {"nota": "la última búsqueda no alcanzó la meta: espero 24 h"}
    if not db.execute("SELECT pg_try_advisory_lock(%s)", (CANDADO,)).fetchone()[0]:
        return {"nota": "ya está corriendo aparte"}
    db.execute("SELECT pg_advisory_unlock(%s)", (CANDADO,))
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--fondo"], cwd=str(RAIZ),
                     stdout=open("/tmp/ensayo_usa.log", "a"), stderr=subprocess.STDOUT, start_new_session=True)
    return {"nota": "búsqueda de Estados Unidos lanzada aparte"}


if __name__ == "__main__":
    if "--fondo" in sys.argv:
        main()
    else:
        json.dump(lanzar(), open("resultado.json", "w"), ensure_ascii=False, default=str)
