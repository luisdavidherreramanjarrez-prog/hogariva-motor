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

# 20-dic (Luis): "no ha hecho la búsqueda". La búsqueda de Estados Unidos corre UNA vez por semana (lunes a domingo),
# con productos NUEVOS (los ya probados no se repiten: no se gastan créditos dos veces en lo mismo).
# (u1 = primer ensayo; u2 = reuso de los videos de u1 con el proveedor arreglado.)
_iso = _dt.date.today().isocalendar()
VERSION = f"u{_iso[0]}w{_iso[1]:02d}"
ANTERIOR = "u1"
CANDADO = 771720
REGION = "US"
MIN_VISTAS = int(os.environ.get("USA_MIN_VISTAS", "50000"))
VENDE_PIDE = 10
VENDE_LEIDOS = 15
MAX_PRODUCTOS = int(os.environ.get("USA_MAX_PRODUCTOS", "25"))
MAX_VIDEOS = 15
MIN_GANANCIA = 20.0        # USD por venta
# 18-dic (Luis): "primero bodegas de EE. UU.; si no, desde China con el envío más corto".
ARANCEL_CN = 0.40          # arancel estimado sobre el costo del producto chino (MFN + Sección 301 25 % + 12,5 %)
ADUANA_CN = 2.0            # USD de trámite de aduana por paquete (estimado)
MAX_DIAS_CN = 15           # desde China solo envíos que lleguen en 15 días o menos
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

PROMPT_FILTRO = """We sell HOME products in the United States (kitchen, cleaning, organization, bathroom, laundry,
bedroom, pets) to adults. These are TikTok Shop US best sellers (title):
{lista}
For each number say if it QUALIFIES: home or very close, generic (not a known brand), and SAFE to sell without legal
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


def leer(db=None):
    db = db or conectar()
    db.execute(SQL)
    return {c: (d if isinstance(d, (dict, list)) else json.loads(d)) for c, d in db.execute(
        "SELECT clave, datos FROM bm.ensayo_shop WHERE version=%s ORDER BY orden", (VERSION,)).fetchall()}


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
        preparar.IDIOMA["ultimo"] = None
        palabras = preparar.transcribir_groq(f.name, detectar=True)
    if palabras is None:
        return None
    if len(palabras) < 5:
        return "sin_voz"
    return "ingles" if preparar.IDIOMA["ultimo"] in ("english", "en") else "otro"


# ---------- 1. productos ----------
def productos(excluir=frozenset()):
    import ojos
    from trabajador import video_del_producto as vdp
    todos = {}
    for q in CONSULTAS:
        for p in vdp.shop_buscar(q, REGION):
            if str(p["id"]) not in excluir:
                todos.setdefault(p["id"], p)
    lista = sorted(todos.values(), key=lambda p: -p["vendidos"])[:80]
    if not lista:
        return []
    o = ojos.ver(PROMPT_FILTRO.format(lista="\n".join(f"{i + 1}. {p['titulo'][:90]}" for i, p in enumerate(lista))),
                 [], max_tokens=2500)
    sirven, nombres, en = set(), {}, {}
    if isinstance(o, dict):
        for x in o.get("sirven") or []:
            try:
                sirven.add(int(x) - 1)
            except (TypeError, ValueError):
                pass
        nombres = {str(k): str(v) for k, v in (o.get("nombres") or {}).items()}
        en = {str(k): str(v) for k, v in (o.get("en") or {}).items()}
    out = [{**p, "nombre": nombres.get(str(i + 1)) or p["titulo"][:50], "en": en.get(str(i + 1)) or p["titulo"][:40]}
           for i, p in enumerate(lista) if i in sirven]
    out = [p for p in out if p["nombre"].lower() not in excluir]
    return out[:MAX_PRODUCTOS]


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


def proveedor_cj(p, tok=None):
    """Orden (Luis, 18-dic): 1) CJ con bodega en EE. UU.; 2) AliExpress que envía desde EE. UU.;
    3) desde China con el envío MÁS CORTO (CJ o AliExpress), con arancel en la cuenta. Siempre el MISMO producto (foto)."""
    cn = []
    r = _cj(p, tok, cn)
    if r and r.get("ok"):
        return r
    ae = _aliexpress(p, cn)
    if ae:
        return ae
    cn = [x for x in cn if x.get("dias_max", 99) <= MAX_DIAS_CN]
    if cn:
        mejor = min(cn, key=lambda x: (x["dias_max"], -x["ganancia"]))
        return {**mejor, "ok": True}
    return r or {"ok": False, "motivo": "ni CJ ni AliExpress tienen el mismo producto"}


def _dias_max(txt):
    m = re.findall(r"\d+", str(txt or ""))
    return int(m[-1]) if m else 99


def _aliexpress(p, cn):
    """AliExpress por foto: si algún vendedor envía desde EE. UU., lo devuelve; los de China van a cn (opciones)."""
    import aliexpress
    import ia
    ref = ia.bajar_imagen(p["img"])
    try:
        lista, _ = aliexpress.buscar_imagen(p["img"], pais="US", n=10)
    except Exception:
        return None
    precio = float(p.get("precio") or 0)
    revisados = 0
    for x in lista:
        if revisados >= 5:
            break
        pid = aliexpress._primero(x, "product_id", "productId", "itemId")
        img = aliexpress._primero(x, "product_main_image_url", "image_url", "imageUrl", "pic")
        if not pid or not img:
            continue
        b = ia.bajar_imagen(img)
        revisados += 1
        if not (ref and b) or ia.comparar_fotos(b, ref).get("mismo") != "igual":
            continue
        try:
            costo = float(aliexpress._primero(x, "target_sale_price", "sale_price", "app_sale_price", "salePrice") or 0)
        except (TypeError, ValueError):
            costo = 0.0
        if costo <= 0:
            continue
        base = {"fuente": "AliExpress", "pid": str(pid), "link": f"https://www.aliexpress.com/item/{pid}.html",
                "costo": round(costo, 2)}
        us, _ = aliexpress.envio(pid, "", "US", desde="US", rapido=True)
        if us and us[1] <= 10:
            r = {**base, "origen": "US", "envio": us[0], "dias": f"hasta {us[1]}", "dias_max": us[1], "ok": True}
            return _ganancia(r, precio, costo, us[0], False)
        chn, _ = aliexpress.envio(pid, "", "US", desde="CN", rapido=True)
        if chn:
            r = {**base, "origen": "CN", "envio": chn[0], "dias": f"hasta {chn[1]}", "dias_max": chn[1]}
            cn.append(_ganancia(r, precio, costo, chn[0], True))
    return None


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
        r = {"pid": c["pid"], "nombre_cj": c.get("nombre"), "link": f"https://cjdropshipping.com/product/producto-p-{c['pid']}.html",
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
                    rc = {**r, "fuente": "CJ", "origen": "CN", "costo": round(c0, 2), "envio": round(ms[0]["fee"], 2),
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
        r.update(fuente="CJ", origen="US", costo=round(costo, 2), envio=envio and round(envio["fee"], 2),
                 dias=envio and envio["dias"], dias_max=envio and _dias_max(envio["dias"]), precio_tiktok=precio)
        if not envio:
            respaldo = {**r, "ok": False, "motivo": "sin envío dentro de EE. UU."}
            continue
        # precio de venta: el de TikTok Shop si viene; si no, 2.5 veces el costo con envío (referencia del mercado)
        _ganancia(r, precio, costo, envio["fee"], False)
        r["ok"] = True
        return r
    return respaldo or {"ok": False, "motivo": "CJ no tiene el mismo producto"}


# ---------- 3. videos ----------
def probar(p, tok=None):
    from trabajador import semana, simulacro
    from trabajador import video_del_producto as vdp
    t0 = time.time()
    vids = vdp.shop_videos(p["url"], REGION)
    r = {"producto": p["nombre"], "titulo": p["titulo"], "region": REGION, "vendidos": p["vendidos"], "url": p["url"],
         "img": p["img"], "precio": p.get("precio"), "videos_total": len(vids)}
    vids = sorted(vids, key=lambda v: -v["play_count"])[:MAX_VIDEOS]
    r["con_numeros"] = sum(1 for v in vids if v["play_count"] >= MIN_VISTAS)
    base.revisar_portadas(p, vids)
    hace_30 = time.time() - 30 * 86400
    sirven = []
    for v in vids:
        motivo = None
        if v["play_count"] < MIN_VISTAS:
            motivo = f"menos de {MIN_VISTAS // 1000} mil vistas"
        elif v.get("mismo") is False:
            motivo = "otro producto"
        elif v.get("negocio"):
            motivo = "negocio"
        elif v.get("texto_pantalla") in ("es", "pt", "otro"):
            motivo = f"texto en pantalla en {v['texto_pantalla']}"
        elif descripcion_no_inglesa(v.get("title")):
            motivo = "descripción en otro idioma"
        else:
            v["idioma"] = idioma_audio(v)
            if v["idioma"] == "otro":
                motivo = "habla en otro idioma"
            elif v["idioma"] is None:
                motivo = "no se pudo escuchar"
        v["motivo"] = motivo
        if not motivo:
            c = intencion(semana.comentarios(v))
            v["comentarios"] = c
            v["vende"] = c["leidos"] >= VENDE_LEIDOS and c["pide"] >= VENDE_PIDE
            sirven.append(v)
    simulacro.MP4S.clear()
    r["sirven"] = len(sirven)
    r["venden"] = sum(1 for v in sirven if v.get("vende"))
    r["recientes"] = sum(1 for v in sirven if (v.get("create_time") or 0) >= hace_30)
    r["motivos"] = {}
    for v in vids:
        if v.get("motivo"):
            r["motivos"][v["motivo"]] = r["motivos"].get(v["motivo"], 0) + 1
    r["videos"] = [{"url": v["url"], "vistas": v["play_count"], "autor": (v.get("author") or {}).get("unique_id"),
                    "fecha": dt.datetime.fromtimestamp(v["create_time"], dt.timezone.utc).strftime("%Y-%m-%d") if v.get("create_time") else "",
                    "texto": str(v.get("title") or "")[:100], "idioma": v.get("idioma"), "motivo": v.get("motivo"),
                    "pide": (v.get("comentarios") or {}).get("pide"), "leidos": (v.get("comentarios") or {}).get("leidos"),
                    "vende": v.get("vende")} for v in vids]
    # el proveedor solo se busca si hay videos que sirven (CJ no gasta créditos, pero sí tiempo)
    r["proveedor"] = proveedor_cj(p, tok) if sirven else {"ok": False, "motivo": "no se buscó: ningún video sirve"}
    r["minutos"] = round((time.time() - t0) / 60, 1)
    return r


# ---------- 4. calendario: 8 al día en 2 cuentas ----------
def calendario(rs):
    """Reparte los videos que sirven de productos con proveedor en EE. UU.: primero los que venden. Rota productos para
    que una cuenta no repita el mismo producto el mismo día."""
    colas = []
    def _cn(x):
        return (x.get("proveedor") or {}).get("origen", "US") != "US"
    for x in sorted(rs, key=lambda x: (_cn(x), -x.get("venden", 0), -x.get("sirven", 0))):  # primero bodega en EE. UU.
        if not (x.get("proveedor") or {}).get("ok"):
            continue
        vs = [v for v in x.get("videos") or [] if not v.get("motivo")]
        vs.sort(key=lambda v: (not v.get("vende"), -(v.get("vistas") or 0)))
        if vs:
            colas.append([x["producto"], vs])
    cal = []
    for dia in DIAS:
        hoy = {c: set() for c in CUENTAS}
        for h in HORAS:
            for cuenta in CUENTAS:
                elegido = None
                for item in colas:
                    if item[1] and item[0] not in hoy[cuenta]:
                        elegido = item
                        break
                if not elegido:
                    cal.append({"dia": dia, "hora": h, "cuenta": cuenta, "producto": None})
                    continue
                v = elegido[1].pop(0)
                hoy[cuenta].add(elegido[0])
                colas.remove(elegido)
                colas.append(elegido)  # rota: el siguiente turno toma otro producto
                cal.append({"dia": dia, "hora": h, "cuenta": cuenta, "producto": elegido[0], "url": v["url"],
                            "vende": bool(v.get("vende")), "vistas": v.get("vistas")})
    return cal


# ---------- reporte ----------
def resumen(rs, cal):
    meta = POR_DIA * len(DIAS)
    llenos = sum(1 for c in cal if c.get("producto"))
    con_prov = [x for x in rs if (x.get("proveedor") or {}).get("ok")]
    con_us = [x for x in con_prov if x["proveedor"].get("origen", "US") == "US"]
    con_margen = [x for x in con_prov if (x["proveedor"].get("ganancia") or 0) >= MIN_GANANCIA]
    l = [f"🇺🇸 Ensayo Estados Unidos (modo prueba, nada se publicó): {len(rs)} productos de hogar de TikTok Shop US.",
         f"• Videos que sirven (inglés o sin voz, mismo producto, {MIN_VISTAS // 1000} mil+): {sum(x.get('sirven', 0) for x in rs)} · "
         f"que VENDEN: {sum(x.get('venden', 0) for x in rs)}",
         f"• Productos con proveedor: {len(con_prov)} (🇺🇸 bodega en EE. UU.: {len(con_us)} · 🇨🇳 desde China rápido: {len(con_prov) - len(con_us)}) · "
         f"con {MIN_GANANCIA:.0f}+ USD de ganancia al precio de TikTok: {len(con_margen)}",
         f"• Calendario de la semana (8 al día en 2 cuentas): {llenos} de {meta} lugares llenos."]
    mot = {}
    for x in rs:
        pv = x.get("proveedor") or {}
        if not pv.get("ok"):
            m = str(pv.get("motivo") or "?").split(":")[0]
            mot[m] = mot.get(m, 0) + 1
    if mot:
        l.append("• Sin proveedor, por qué: " + " · ".join(f"{k}: {n}" for k, n in sorted(mot.items(), key=lambda z: -z[1])))
    base_url = os.environ.get("PANEL_BASE") or (os.environ.get("MEDIOS_URL") or "").rsplit("/medios", 1)[0]
    rk = os.environ.get("REVISAR_CLAVE", "")
    if base_url and len(rk) >= 32:
        l.append(f"Detalle: {base_url}/revisar/{rk}/usa")
    l.append("Mándale esta captura a Claude.")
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
            f"<li>{'💰' if v.get('vende') else ('✅' if not v.get('motivo') else '❌')} "
            f"<a href='{_e(v['url'])}' target=_blank>{(v.get('vistas') or 0) / 1000:.0f} mil</a> · {_e(v.get('fecha'))} · @{_e(v.get('autor'))} · "
            + (f"{_e(v.get('pide'))} % piden ({_e(v.get('leidos'))} leídos) · {_e(v.get('idioma'))}" if not v.get("motivo") else _e(v.get("motivo")))
            + f" · {_e((v.get('texto') or '')[:60])}</li>" for v in x.get("videos") or [])
        mot = " · ".join(f"{_e(k)}: {n}" for k, n in (x.get("motivos") or {}).items())
        cards.append(f"""<div class=c><h3>{_e(x['producto'])} <small>(US · {x.get('vendidos', 0):,} vendidos · {_e(x.get('precio') or '?')} USD)</small></h3>
<p><a href='{_e(x.get('url'))}' target=_blank>Ver en TikTok Shop</a> · {_e(x.get('titulo', '')[:90])}</p>
<p>Videos de afiliadas: {x.get('videos_total', 0)} · con {MIN_VISTAS // 1000} mil+: {x.get('con_numeros', 0)} ·
<b>sirven: {x.get('sirven', 0)}</b> · <b>💰 venden: {x.get('venden', 0)}</b> · del último mes: {x.get('recientes', 0)} · {x.get('minutos')} min</p>
<p>{prov}</p><p style=color:#777>Descartados: {mot or '—'}</p>{('<p style=color:#b00>' + _e(x['error']) + '</p>') if x.get('error') else ''}<ol>{vids}</ol></div>""")
    filas = "".join(f"<tr><td>{_e(c['dia'])}</td><td>{_e(c['hora'])}</td><td>{_e(c['cuenta'])}</td><td>"
                    + (f"{'💰 ' if c.get('vende') else ''}<a href='{_e(c.get('url'))}' target=_blank>{_e(c['producto'])}</a>" if c.get("producto") else "<span style=color:#b00>vacío</span>")
                    + "</td></tr>" for c in cal)
    return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ensayo Estados Unidos</title><style>body{{font-family:system-ui;background:#f6f2ee;padding:16px;max-width:960px;margin:auto}}
.c,table{{background:#fff;border-radius:12px;padding:12px 16px;margin:12px 0}}td{{padding:3px 12px}}small{{color:#888;font-weight:normal}}</style>
<h2>🇺🇸 Ensayo Estados Unidos (modo prueba: nada se publicó)</h2>
<p>Sirve = video de afiliada del MISMO producto, en inglés o sin voz, {MIN_VISTAS // 1000} mil+ vistas, sin negocio.
💰 Vende = de {VENDE_LEIDOS}+ comentarios, {VENDE_PIDE} %+ piden comprarlo. Entra al calendario si hay proveedor: primero bodega en EE. UU.; si no, desde China con envío de 15 días o menos.</p>
<h3>Calendario de la semana: {llenos} de {meta} (8 al día, cuentas A y B)</h3>
<table><tr><td><b>Día</b></td><td><b>Hora (este)</b></td><td><b>Cuenta</b></td><td><b>Video</b></td></tr>{filas}</table>
{''.join(cards) or '<p>Todavía no hay resultados: tarda 1 a 3 horas.</p>'}"""


def main():
    db = conectar()
    if not db.execute("SELECT pg_try_advisory_lock(%s)", (CANDADO,)).fetchone()[0]:
        return {"nota": "ya está corriendo"}
    from trabajador import semana
    if db.execute("SELECT 1 FROM bm.semana_marcas WHERE clave=%s", (f"ensayo_usa_{VERSION}_hecho",)).fetchone():
        return {"nota": "ya se hizo"}
    datos = leer(db)
    previo = {}
    if "__productos__" in datos:
        ps = datos["__productos__"]
    else:
        vistos = probados(db)
        ps = [p for p in productos(excluir=vistos)]
        if not ps:
            semana.avisar("⛔ Ensayo Estados Unidos: ScrapeCreators no devolvió productos. Lo reintento solo en 30 min.")
            return {"nota": "sin productos"}
        guardar(db, "__productos__", -1, ps)
        semana.avisar(f"🇺🇸 Empecé la búsqueda semanal de Estados Unidos con {len(ps)} productos de hogar NUEVOS. "
                      "Tarda 1 a 3 horas; los que pasen se suben solos a la tienda y entran al calendario.")
    tok = None
    try:
        import radar
        tok = radar.cj_token()
    except BaseException:
        pass
    for i, p in enumerate(ps):
        if p["nombre"] in datos:
            continue
        try:
            viejo = previo.get(p["nombre"])
            if isinstance(viejo, dict) and not viejo.get("error"):
                # los videos ya se revisaron en u1: no se gastan créditos otra vez, solo se busca el proveedor
                r = dict(viejo)
                r["proveedor"] = proveedor_cj(p, tok) if r.get("sirven") else {"ok": False, "motivo": "no se buscó: ningún video sirve"}
            else:
                r = probar(p, tok)
        except Exception as e:
            r = {"producto": p["nombre"], "error": str(e)[:200], "sirven": 0, "venden": 0}
        guardar(db, p["nombre"], i, r)
        print(f"· {p['nombre']}: sirven {r.get('sirven')} · venden {r.get('venden')} · "
              f"proveedor {(r.get('proveedor') or {}).get('ok')} · {r.get('minutos')} min", flush=True)
    rs = [v for k, v in leer(db).items() if not k.startswith("__")]
    cal = calendario(rs)
    guardar(db, "__calendario__", 9999, cal)
    semana.marcar(db, f"ensayo_usa_{VERSION}_hecho")
    semana.avisar(resumen(rs, cal))
    return {"nota": resumen(rs, cal)}


def lanzar():
    import subprocess
    db = conectar()
    if db.execute("SELECT 1 FROM bm.semana_marcas WHERE clave=%s", (f"ensayo_usa_{VERSION}_hecho",)).fetchone():
        return {"nota": "ya se hizo"}
    if not db.execute("SELECT pg_try_advisory_lock(%s)", (CANDADO,)).fetchone()[0]:
        return {"nota": "ya está corriendo aparte"}
    db.execute("SELECT pg_advisory_unlock(%s)", (CANDADO,))
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--fondo"], cwd=str(RAIZ),
                     stdout=open("/tmp/ensayo_usa.log", "a"), stderr=subprocess.STDOUT, start_new_session=True)
    return {"nota": "ensayo de Estados Unidos lanzado aparte"}


if __name__ == "__main__":
    if "--fondo" in sys.argv:
        main()
    else:
        json.dump(lanzar(), open("resultado.json", "w"), ensure_ascii=False, default=str)
