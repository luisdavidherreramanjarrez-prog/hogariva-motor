"""PROVEEDOR PRIMERO (23-dic, Luis: "prioridad bodega en EE. UU.; si no hay, China con envío de 7 días o menos; así va
validando los proveedores, y luego que esté validado ahí sí empieza a buscarle videos").

opciones(p) junta los vendedores que tienen el producto y deja solo los que YA cumplen todo: stock, plazo de envío y al menos
20 USD de ganancia a un precio que alguien pague. Nada de esto gasta créditos. Orden: AliExpress en EE. UU., CJ en EE. UU.,
AliExpress en China, CJ en China (AliExpress es el principal; CJ, el auxiliar).

Hasta hoy AliExpress nunca aportó nada en la búsqueda de EE. UU.: la foto se mandaba mal (su API la rechazaba siempre), el envío
se preguntaba sin la variante (respondía "SelectSkuId is Required") y nunca se usó el filtro de bodega en EE. UU.
"""
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

SALE_DE = 200007763      # propiedad "Ships From" de AliExpress
MAX_DIAS_US = 7          # 23-dic (Luis, 15:50): "lo único, envío de menos de 7 días". CJ en EE. UU. llega en 3 a 7; AliExpress promete 12 o 13 y queda fuera
RESPALDO_DIAS_US = 14    # 24-dic (Luis: "varios proveedores, como AliExpress"): de respaldo, si el principal se agota, vale AliExpress en EE. UU.; la página cambia el plazo sola
AE_US_MINIMO = 12        # lo más rápido que promete AliExpress en EE. UU. (87 envíos medidos): con menos días permitidos ni se consulta
MIRAR = 12               # vendedores del mismo producto a los que se les piden detalle y envío
RESPALDOS = 1             # 23-dic, 14:57 (Luis: "hay que validar con facilidad"): 1 proveedor de respaldo del mismo producto exacto (antes 2)
RESPALDO_OBLIGATORIO = 0   # punto de equilibrio (Luis, 23-dic 15:04): se busca respaldo, pero no tenerlo no descarta. Si se agota, stock_usa ya pausa el producto y sus videos
CARO = 25.0              # puesto en casa de la clienta (producto + envío + impuestos) por encima de esto, se consulta también a CJ


NO_CONTESTA = "no contestó"
VECINOS, VECINO_MIN = 3, 0.8   # búsquedas extra con la foto de los más parecidos


def motivo_corto(ms):
    """El motivo que más se repite, para decir por qué no hubo proveedor. Si alguno no contestó, eso manda: no se sabe si lo tiene."""
    if any(NO_CONTESTA in m for m in ms):
        return next(m for m in ms if NO_CONTESTA in m)
    if not ms:
        return "nadie tiene este producto"
    tipo = lambda m: re.sub(r"[\d.,]+", "N", m)  # "vender a $83.99" y "vender a $91.99" son el mismo motivo
    ts = [tipo(m) for m in ms]
    k = max(set(ts), key=ts.count)
    return next(m for m in ms if tipo(m) == k)


def cuentas(base, p):
    """base: fuente, origen, costo, envio, dias_max, stock… → (proveedor listo, "") o (None, motivo)."""
    from trabajador import ensayo_usa as eu, usa
    us = base["origen"] == "US"
    if not base.get("costo"):
        return None, "el proveedor no dice el precio"
    if base.get("stock") is not None and base["stock"] < eu.STOCK_MIN_ENTRADA:
        return None, "sin stock suficiente"
    plazo = (p.get("plazo_us") or MAX_DIAS_US) if us else eu.MAX_DIAS_CN
    if (base.get("dias_max") or 99) > plazo:
        return None, f"el envío desde {'EE. UU.' if us else 'China'} tarda más de {plazo} días"
    pv, tk = dict(base), float(p.get("precio") or 0)
    eu._ganancia(pv, tk, pv["costo"], pv["envio"], not us)
    if not tk:  # sin precio de referencia no se inventa uno: el que deja la ganancia
        pv["venta"] = 0
    pr = usa.precios3(pv, tk)
    pv.update(venta=pr["buy1"], ganancia=pr["g1"], ok=True, coherente_ok=True)
    pv.pop("precio_minimo", None)
    # Orden 5 (Luis, 23-dic: "no competimos con nadie"): el precio de otras tiendas no descarta; la ganancia sale de la fórmula
    pv["puesto"] = round(pv["costo"] + pv["envio"] + float(pv.get("arancel") or 0), 2)
    pv["nota"] = eu.calificar(pv)
    return pv, ""


# ---------- AliExpress ----------
def variantes_ae(det, img=""):
    """{"US": [variantes], "CN": […], "?": […]} con costo real, stock y foto de cada una. "?" = no dice de dónde sale."""
    import ae_colombia
    import aliexpress
    skus = aliexpress._primero(det or {}, "ae_item_sku_info_d_t_o", "ae_item_sku_info_dtos") or []
    if isinstance(skus, dict):
        skus = aliexpress._primero(skus, "ae_item_sku_info_d_t_o") or [skus]
    out = {}
    for s in skus if isinstance(skus, list) else []:
        ps = (s.get("ae_sku_property_dtos") or {}).get("ae_sku_property_d_t_o") or []
        origen, nombre, foto = "?", [], ""
        for a in [ps] if isinstance(ps, dict) else ps:
            val = str(a.get("property_value_definition_name") or a.get("sku_property_value") or "")
            if a.get("sku_property_id") == SALE_DE or re.search(r"ships? from|enviado desde", str(a.get("sku_property_name")), re.I):
                v = str(a.get("sku_property_value") or val)
                origen = "US" if re.search(r"united states|estados unidos|^us$", v, re.I) else "CN" if re.search(r"china|^cn$", v, re.I) else "otro"
            else:
                nombre.append(val)
                foto = foto or a.get("sku_image") or ""
        costo, st = ae_colombia.precio_real(s), ae_colombia._num(s.get("sku_available_stock"))
        if origen == "otro" or not costo or not s.get("sku_id"):
            continue
        out.setdefault(origen, []).append({"vid": str(s["sku_id"]), "variantKey": " · ".join(x for x in nombre if x)[:120], "variantImage": foto or img,
                                           "variantSellPrice": round(float(costo), 2), "stock": None if st is None else int(st)})
    return out


def _envio_ae(pid, vid, origen):
    """({"envio", "dias", "dias_max"}, de dónde sale de verdad) o (None, "")."""
    import aliexpress
    m, crudo = aliexpress.envio(pid, vid, "US", desde=origen, rapido=True)
    if not m:
        return None, ""
    sale = str(aliexpress._primero(crudo, "ship_from_country") or origen).upper()
    minimo = aliexpress._primero(crudo, "min_delivery_days")
    return {"envio": m[0], "dias": f"{minimo}-{m[1]}" if minimo and int(minimo) < m[1] else str(m[1]), "dias_max": m[1], "servicio": m[2]}, sale


class NoContesta(RuntimeError):
    pass


class SinCupo(NoContesta):
    """CJ (el auxiliar) gastó sus consultas del día. No es una falla: AliExpress, el principal, sigue decidiendo."""


FALTA_CJ = "falta mirar en CJ (sin cupo de CJ hoy)"


def candidatos_ae(p, ref, textos=None, mismos=None, bajar=None):
    """Vendedores de AliExpress cuya foto muestra el mismo producto; primero los que ya se sabe que despachan desde EE. UU.
    textos: frases a buscar solo en EE. UU.
    23-dic (Luis: "busca muchísimo mejor con imagen"): la API da SOLO 10 resultados por foto. Con la foto de los más parecidos se
    vuelve a buscar, "de vecino en vecino": en las pruebas, de 4 a 13, de 8 a 18 y de 4 a 14 vendedores del mismo producto. La comparadora
    propia (CLIP, gratis y sin cupo) ordena, y la IA de Google solo confirma a los mejores."""
    import ae_colombia
    import ae_principal
    import aliexpress
    import ia
    from trabajador import video_del_producto as vdp
    bajar = bajar or ia.bajar_imagen
    en, vistos, rs = p.get("en") or p["titulo"][:40], {}, []

    def meter(r, us=False):
        rs.append(r)
        for x in r[0]:
            c = ae_colombia._normal(x)
            if c:
                c = vistos.setdefault(c["pid"], {**c, "tiendas": int(ae_colombia._num(aliexpress._primero(x, "orders", "lastest_volume")) or 0),
                                                 "resenas": ae_colombia._num(str(aliexpress._primero(x, "evaluateRate", "evaluate_rate") or "").replace("%", "")) or 0})
                c["us"] = c.get("us") or us
    for q in textos or [en, p["titulo"][:70]]:
        meter(aliexpress.buscar_texto(q, "US", 20, desde="US"), True)
    if not textos:
        meter(aliexpress.buscar_imagen(None, "US", 20, imagen_bytes=ref))
    if all(not l and aliexpress.fallo(d) for l, d in rs):
        raise NoContesta("AliExpress " + NO_CONTESTA)

    def parecidos():
        nuevos = [c for c in vistos.values() if "clip" not in c]
        ae_principal.ordenar_por_parecido([ref], nuevos[:60])
        for c in nuevos:
            c.setdefault("clip", None)
        return sorted(vistos.values(), key=lambda c: -(c["clip"] or 0))
    cands, usados = parecidos(), set()
    for _ in range(0 if textos else VECINOS):
        c = next((c for c in cands if (c["clip"] or 0) >= VECINO_MIN and c["pid"] not in usados), None)
        foto = c and bajar(c["img"])
        if not c:
            break
        usados.add(c["pid"])
        if foto:
            meter(aliexpress.buscar_imagen(None, "US", 20, imagen_bytes=foto))
            cands = parecidos()
    if any(c["clip"] is not None for c in cands):  # 24 fotos = 3 consultas a la IA; la mitad del cupo, para los de EE. UU.
        us = [c for c in cands if c["us"]][:12]
        cands = us + [c for c in cands if c["pid"] not in {u["pid"] for u in us}][:24 - len(us)]
    else:
        cands = list(vistos.values())[:40]
    m = (mismos or vdp.mismos)(ref, [bajar(c["img"]) for c in cands], "fotos de vendedores de AliExpress") if cands else {}
    for i, t in m.items():
        cands[i]["igual"] = t == "igual"
    return [cands[i] for i, _ in sorted(m.items(), key=lambda x: (x[1] != "igual", not cands[x[0]]["us"], -cands[x[0]]["tiendas"]))]


AE_CN_MINIMO = 13         # AliExpress desde China promete 8 a 16 días (a veces 18)


def de_aliexpress(p, ref, candidatos=None, detalle=None, envio=None, desde=0, cuantos=MIRAR):
    import aliexpress
    from trabajador import ensayo_usa as eu
    out, porque = [], []
    for c in (candidatos or candidatos_ae)(p, ref)[desde:desde + cuantos]:
        det = (detalle or (lambda pid: aliexpress.detalle(pid, "US")))(c["pid"])
        if aliexpress.fallo(det):
            porque.append("AliExpress " + NO_CONTESTA)
            continue
        for origen, vs in variantes_ae(det, c["img"]).items():
            vs = [v for v in vs if v["stock"] is None or v["stock"] > 0]
            if not vs:
                porque.append("sin stock suficiente")
                continue
            if origen == "CN" and eu.MAX_DIAS_CN < AE_CN_MINIMO:  # medido el 23-dic: 0 de 38 llegan en 12 días o menos; no se gasta ni la consulta
                porque.append(f"el envío desde China tarda más de {eu.MAX_DIAS_CN} días")
                continue
            con = max(vs, key=lambda v: v["stock"] or 0)
            e, sale = (envio or _envio_ae)(c["pid"], con["vid"], "CN" if origen == "?" else origen)
            if not e:
                porque.append("no envía a EE. UU.")
                continue
            origen = ("US" if sale == "US" else "CN") if origen == "?" else origen
            base = {"fuente": "AliExpress", "pid": c["pid"], "origen": origen, "img": c["img"], "nombre": c["nombre"], "nombre_cj": c["nombre"],
                    "link": f"https://www.aliexpress.com/item/{c['pid']}.html", "pedidos": c["tiendas"], "resenas": c["resenas"], "igual": c.get("igual", True), **e}
            buenas = []
            for v in vs:
                pv, m = cuentas({**base, "costo": v["variantSellPrice"], "stock": v["stock"]}, p)
                porque.append(m) if m else buenas.append(v)
            if buenas:
                v0 = min(buenas, key=lambda v: v["variantSellPrice"])
                c0 = cuentas({**base, "costo": v0["variantSellPrice"], "stock": v0["stock"]}, p)[0]
                out.append({**base, "vs": buenas[:30], "nota": c0["nota"], "puesto": c0["puesto"], "stock": con["stock"]})
    return out, porque


# ---------- CJ (auxiliar) ----------
def de_cj(p, tok, en_cj, cj_get, cj_post):
    from trabajador import costos_usa, ensayo_usa as eu, stock_usa
    import radar
    out, porque = [], []
    if radar.cj_sin_cupo():
        raise SinCupo(FALTA_CJ)
    for c in en_cj(p, tok):
        d = cj_get(tok, "/product/query", pid=c["pid"]).get("data") or {}
        if not d and p.get("fijo"):   # el producto salió de su propio catálogo: si no lo muestra, es que no contestó
            porque.append("CJ " + NO_CONTESTA)
            continue
        vs = [{**v, "variantKey": str(v.get("variantKey") or v.get("variantNameEn") or ""), "stock": None} for v in d.get("variants") or []
              if v.get("vid") and v.get("variantImage") and costos_usa._n(v.get("variantSellPrice"))][:30]
        if not vs:
            continue
        inv = cj_get(tok, "/product/stock/getInventoryByPid", pid=c["pid"])
        for origen in ("US", "CN"):
            u = stock_usa.unidades(inv, origen)
            if u is not None and u < eu.STOCK_MIN_ENTRADA:
                if origen == "US" and (stock_usa.unidades(inv, "CN") or 0) >= eu.STOCK_MIN_ENTRADA:
                    continue  # no está en EE. UU., pero sí en China: el motivo lo da esa
                porque.append("sin stock suficiente")
                continue
            v0 = min(vs, key=lambda v: costos_usa._n(v["variantSellPrice"]))
            fl = (cj_post(tok, "/logistic/freightCalculate", {"startCountryCode": origen, "endCountryCode": "US", "products": [{"quantity": 1, "vid": v0["vid"]}]}) or {}).get("data")
            if fl is None and p.get("fijo"):
                porque.append("CJ " + NO_CONTESTA + " cuánto cuesta el envío")
                continue
            env = costos_usa.mejor_envio(fl, origen == "US")
            if not env:
                porque.append("no envía a EE. UU.")
                continue
            base = {"fuente": "CJ", "pid": str(c["pid"]), "origen": origen, "img": c.get("img"), "nombre": c.get("nombre"), "nombre_cj": d.get("productNameEn") or c.get("nombre") or "",
                    "link": f"https://cjdropshipping.com/product/producto-p-{c['pid']}.html", "pedidos": int(c.get("tiendas") or 0),
                    "envio": round(env["usd"], 2), "dias": env["dias"], "dias_max": env["max"]}
            buenas = []
            for v in vs:
                pv, m = cuentas({**base, "costo": costos_usa._n(v["variantSellPrice"]), "stock": u}, p)
                porque.append(m) if m else buenas.append(v)
            if buenas:
                c0 = cuentas({**base, "costo": costos_usa._n(v0["variantSellPrice"]), "stock": u}, p)[0]
                out.append({**base, "vs": buenas, "nota": c0["nota"] if c0 else 0, "puesto": c0["puesto"] if c0 else None, "stock": u, "igual": c.get("igual", True)})
    return out, porque


def orden(o):
    """Ruta de la Orden 5: EE. UU. a buen costo total; si sale caro, el que llega de China en el plazo; y de último, EE. UU. caro."""
    us, caro = o["origen"] == "US", (o.get("puesto") or 0) > CARO
    return (0 if us and not caro else 1 if not us else 2, o["fuente"] != "AliExpress", -(o.get("nota") or 0))


def barato(out):
    return any(o["origen"] == "US" and (o.get("puesto") or 0) <= CARO for o in out)


def distintos(ops):
    """Vendedores distintos con el mismo producto exacto: el principal y sus respaldos."""
    return len({(o["fuente"], o["pid"]) for o in ops if o.get("igual", True)})


def opciones(p, tok, en_cj, cj_get, cj_post, bajar=None, ae=None, anotar=None):
    """Todos los proveedores que YA cumplen, en el orden de Luis. ([opciones], por qué no los demás). Si la primera vuelta no da ninguno,
    reacciona según el motivo (ver reacciones.REGLAS) antes de rendirse."""
    import ia
    ref = (bajar or ia.bajar_imagen)(p["img"])
    if not ref:
        return [], "no se pudo ver la foto del producto"
    anotar = anotar or (lambda *a: None)
    vistos, sin_cj = {}, []

    def cands(p, ref, textos=None):
        k = "|".join(textos or ["*"])
        if k not in vistos:
            vistos[k] = candidatos_ae(p, ref, textos)
        return vistos[k]

    def sumar(f):
        try:
            a, b = f()
            out.extend(a)
            porque.extend(b)
        except SinCupo:
            sin_cj.append(1)
        except Exception as e:  # si uno de los dos está caído, el otro sigue
            print("proveedores:", type(e).__name__, str(e)[:160], flush=True)
            porque.append(str(e) if isinstance(e, NoContesta) else "un proveedor " + NO_CONTESTA)
    out, porque = [], []

    def motivo():
        return "" if out else " · ".join(([motivo_corto(porque)] if porque or not sin_cj else []) + [FALTA_CJ] * bool(sin_cj))
    if p.get("fijo"):  # segunda puerta: el proveedor ya se conoce, solo se le hacen las cuentas
        c = p["fijo"]
        sumar((lambda: de_aliexpress(p, ref, lambda *a: [c])) if c["fuente"] == "AliExpress" else (lambda: de_cj(p, tok, lambda *a: [c], cj_get, cj_post)))
        if out and c["fuente"] != "CJ":  # los de CJ no gastan cupo buscando respaldos: si se agota, se pausa y entra otro
            # el producto sirve: ahora sus respaldos (otros vendedores de lo mismo)
            sumar(lambda: de_aliexpress(p, ref, lambda *a: [x for x in cands(p, ref) if x["pid"] != c["pid"]]))
            if distintos(out) <= RESPALDOS or not barato(out):
                sumar(lambda: ([o for o in de_cj(p, tok, en_cj, cj_get, cj_post)[0] if o["pid"] != c["pid"]], []))
        return sorted(out, key=orden), motivo()
    sumar(lambda: ae(p, ref) if ae else de_aliexpress(p, ref, cands))
    if not barato(out) or distintos(out) <= RESPALDOS:  # CJ es el auxiliar y su cupo es limitado: solo si en EE. UU. no hay, sale caro o faltan respaldos
        sumar(lambda: de_cj(p, tok, en_cj, cj_get, cj_post))
    if not out and not ae:
        hay = vistos.get("*") or []
        if hay and any("China tarda" in m for m in porque):  # existe, pero no en EE. UU.: con el nombre que usan los vendedores
            sumar(lambda: de_aliexpress(p, ref, lambda *a: [c for c in cands(p, ref, [h["nombre"][:60] for h in hay[:2]]) if c["pid"] not in {h["pid"] for h in hay}]))
            anotar("sin_eeuu", p["titulo"][:80], bool(out))
        if not out and len(hay) > MIRAR:
            sumar(lambda: de_aliexpress(p, ref, lambda *a: sorted(hay[MIRAR:], key=lambda c: c.get("precio") or 999), cuantos=12))
            anotar("pocos_vendedores", p["titulo"][:80], bool(out))
    return sorted(out, key=orden), motivo()


def desde_foto(p, foto, ya=()):
    """Proveedores del producto que se ve en `foto` (recortado de un video ganador): cuando la publicación y los videos no coinciden,
    mandan los videos."""
    ops, _ = de_aliexpress(p, foto, lambda p, r: [c for c in candidatos_ae(p, r) if c["pid"] not in set(ya)])
    return sorted(ops, key=orden)


def a_precio(ops, p):
    """Las opciones que siguen dando las cuentas cuando por fin se sabe a cuánto se vende en TikTok Shop."""
    from trabajador import costos_usa
    out = []
    for o in ops:
        base = {k: v for k, v in o.items() if k not in ("vs", "nota")}
        vs = [v for v in o["vs"] if cuentas({**base, "costo": costos_usa._n(v["variantSellPrice"]), "stock": v.get("stock")}, p)[0]]
        if vs:
            out.append({**o, "vs": vs})
    return out


# ---------- segunda puerta: del catálogo de proveedores a los videos ----------
def usa_ae():
    """¿El plazo que fijó Luis deja entrar algo de AliExpress?"""
    from trabajador import ensayo_usa as eu
    return MAX_DIAS_US >= AE_US_MINIMO or eu.MAX_DIAS_CN >= AE_CN_MINIMO


def catalogo(consultas, tok, ya=frozenset(), por_consulta=5, cj_get=None, buscar_ae=None, pagina=None, paises=("US", "CN")):
    """Lo más vendido de cada búsqueda que YA está en bodega de EE. UU. (AliExpress y CJ) o en CJ China (llega en 7 días). Gratis."""
    import ae_colombia
    import aliexpress
    out, titulos = {}, set()
    for q in consultas:
        try:
            xs = [] if not (buscar_ae or usa_ae()) else (buscar_ae or (lambda q: aliexpress.buscar_texto(q, "US", 20, desde="US")[0]))(q)
        except Exception:
            xs = []
        n = 0
        for x in sorted(xs, key=lambda x: -int(ae_colombia._num(aliexpress._primero(x, "orders")) or 0)):
            c = ae_colombia._normal(x)
            if c and 5 <= (c["precio"] or 0) <= 60 and f"ae:{c['pid']}" not in ya and n < por_consulta:
                n += 1
                out.setdefault(f"ae:{c['pid']}", {"consulta": q, "titulo": c["nombre"], "img": c["img"], "fijo": {**c, "fuente": "AliExpress", "resenas": 0,
                               "tiendas": int(ae_colombia._num(aliexpress._primero(x, "orders")) or 0)}})
        for pais, tope, cuantos in [x for x in (("US", 45, 40), ("CN", 20, 15)) if x[0] in paises] if tok else ():
            # 60 puntos traen 40 productos con precio y stock. CJ en EE. UU. va primero: los de nuestra tienda llegan en 3 a 7 días con envío en 0. CJ desde China llega en 7 días (29 de 48 pasaron el 23-dic): es la puerta que más da
            d = cj_get(tok, "/product/listV2", page=(pagina or {}).get(q, 1), size=40, keyWord=q, countryCode=pais, orderBy=1, startWarehouseInventory=100) or {}
            n = 0
            for c in [x for g in (d.get("data") or {}).get("content") or [] for x in g.get("productList") or []]:
                precio = float(str(c.get("sellPrice") or "0").split("-")[0].strip() or 0)
                if c.get("bigImage") and 5.0 <= precio <= tope and f"cj:{c['id']}" not in ya and f"cj:{c['id']}" not in out and n < cuantos:
                    t = re.sub(r"[^a-z]+", " ", str(c.get("nameEn") or "").lower())[:45]
                    if t in titulos:  # CJ repite el mismo producto en muchas fichas
                        continue
                    titulos.add(t)
                    n += 1
                    out[f"cj:{c['id']}"] = {"consulta": q, "titulo": c.get("nameEn") or "", "img": c["bigImage"], "fijo": {
                        "fuente": "CJ", "pid": str(c["id"]), "img": c["bigImage"], "nombre": c.get("nameEn"), "tiendas": int(c.get("listedNum") or 0), "pais": pais, "costo_lista": precio}}
    return [{**p, "id": k, "url": p["fijo"].get("link") or f"https://cjdropshipping.com/product/producto-p-{p['fijo']['pid']}.html", "precio": 0.0,
             "vendidos": p["fijo"]["tiendas"]} for k, p in out.items()]


def cerrar(o, v, p, tok, cj_get, cj_post, envio=None, unidades=None):
    """Las cuentas finales de la variante EXACTA que eligieron los videos, con su propio envío y stock de este momento."""
    from trabajador import costos_usa, stock_usa
    us = o["origen"] == "US"
    base = {k: x for k, x in o.items() if k not in ("vs", "nota")}
    base.update(vid=str(v["vid"]), variante=str(v.get("variantNameEn") or v.get("variantKey") or "")[:120], variante_img=v["variantImage"], img=v["variantImage"],
                costo=round(costos_usa._n(v["variantSellPrice"]), 2), respaldos=[])
    if o["fuente"] == "AliExpress":
        e, _ = (envio or _envio_ae)(o["pid"], v["vid"], o["origen"])
        if not e:
            return None, "no envía esa variante a EE. UU."
        base.update(e, stock=v["stock"])
    else:
        env = costos_usa.mejor_envio((cj_post(tok, "/logistic/freightCalculate", {"startCountryCode": o["origen"], "endCountryCode": "US", "products": [
            {"quantity": 1, "vid": v["vid"]}]}) or {}).get("data"), us)
        if not env:
            return None, "no envía esa variante a EE. UU."
        u = (unidades or (lambda m: stock_usa.consultar(cj_get, tok, {"mf": m, "skus": []})))(
            {"cj_pid": o["pid"], "cj_vid": base["vid"], "origen_envio": o["origen"]})
        if u is None:
            return None, "no se pudo confirmar el stock"
        base.update(envio=round(env["usd"], 2), dias=env["dias"], dias_max=env["max"], stock=u)
    return cuentas(base, p)
