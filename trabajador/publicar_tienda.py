"""Respaldo del servidor para PUBLICAR EN SHOPIFY lo que Luis aprueba (11-dic).

El flujo de n8n solo sabe leer productos de CJ: con un link de AliExpress no consigue título, fotos ni precio, falla
callado y el panel igual dice "PUBLICADO" (pasó con la Cortina: Shopify nunca recibió nada). Aquí, cada 5 minutos:

1. Busca lo aprobado en las últimas 48 horas que lleva más de 6 minutos aprobado (n8n tuvo su oportunidad).
2. Si ya existe en Shopify (mismo título) o ya se publicó aquí, no hace nada: nunca duplica.
3. Si es de AliExpress, arma el producto con la conexión oficial de AliExpress (fotos, sin leer la página) y los
   precios de la validación: Lleva 1, Lleva 2 y Lleva 3, iguales a los que calcula el panel.
4. Lo publica en los canales y SOLO en los países donde hay envío, CONFIRMA que existe en Shopify y lo anota en
   "Productos publicados" para que arranque la cadena del video.
5. Avisa a Luis por Telegram con el link, o con el error real si no se pudo. Nunca dice "publicado" sin confirmar.
"""
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

ESPERA_MIN = 6
HORAS = 48
CANALES = ["224648462499", "225599914147", "225601519779"]  # tienda online, Facebook e Instagram, TikTok
CATALOGOS = {"CO": "237837353123", "MX": "237512523939", "CL": "237512556707", "EC": "237512589475",
             "PE": "237512622243", "US": "237512655011", "ES": "237512687779", "VE": "237512917155",
             "AR": "240393552035"}
COD = {"mexico": "MX", "colombia": "CO", "chile": "CL", "ecuador": "EC", "peru": "PE", "venezuela": "VE",
       "estados unidos": "US", "espana": "ES", "argentina": "AR"}
OPCION = "Elige cuántas quieres"
OPCION_COLOR = "Color"
MAX_COLORES = 6
COLORES_ES = {"red": "Rojo", "black": "Negro", "white": "Blanco", "blue": "Azul", "green": "Verde", "gray": "Gris",
              "grey": "Gris", "pink": "Rosado", "yellow": "Amarillo", "purple": "Morado", "orange": "Naranja",
              "brown": "Café", "beige": "Beige", "khaki": "Caqui", "navy": "Azul marino", "navy blue": "Azul marino",
              "sky blue": "Azul cielo", "light blue": "Azul claro", "dark blue": "Azul oscuro", "dark gray": "Gris oscuro",
              "light gray": "Gris claro", "dark grey": "Gris oscuro", "light grey": "Gris claro", "gold": "Dorado",
              "silver": "Plateado", "transparent": "Transparente", "clear": "Transparente", "wine red": "Vino tinto",
              "rose red": "Rosa fuerte", "coffee": "Café", "camel": "Camel", "cream": "Crema", "ivory": "Marfil",
              "multicolor": "Multicolor", "rose gold": "Oro rosa", "light green": "Verde claro", "dark green": "Verde oscuro"}


def _sin_tildes(t):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", str(t or "").lower()) if not unicodedata.combining(c))


from radar import precios_cop, r9  # noqa: E402,F401  (los mismos 3 precios que el panel)


def paises_de(presupuesto):
    out = []
    for x in presupuesto or []:
        cc = COD.get(re.sub(r" \(.*", "", _sin_tildes(x.get("pais"))).strip())
        if cc and cc not in out:
            out.append(cc)
    return out


def pid_aliexpress(link):
    m = re.search(r"aliexpress\.[a-z.]+/item/(\d+)", str(link or ""))
    return m.group(1) if m else None


def colores(detalle_ae, maximo=MAX_COLORES):
    """Colores reales del proveedor (Luis, 11-dic: que la clienta pueda escoger, ej. la cortina roja).
    Solo variantes con stock, una por color, con su foto si AliExpress la trae. Menos de 2 colores = sin opción de color.
    Todas salen al MISMO precio: el costo usado es el mayor entre variantes, así ningún color deja menos ganancia."""
    import aliexpress
    import ae_colombia
    skus = aliexpress._primero(detalle_ae or {}, "ae_item_sku_info_d_t_o", "ae_item_sku_info_dtos") or []
    if isinstance(skus, dict):
        skus = aliexpress._primero(skus, "ae_item_sku_info_d_t_o") or [skus]
    out, vistos = [], set()
    for sk in skus if isinstance(skus, list) else []:
        stock = sk.get("sku_available_stock")
        if stock is not None and int(ae_colombia._num(stock) or 0) <= 0:
            continue
        props = (sk.get("ae_sku_property_dtos") or {}).get("ae_sku_property_d_t_o") or []
        props = [props] if isinstance(props, dict) else props
        c = (next((a for a in props if "color" in _sin_tildes(a.get("sku_property_name"))), None)
             or next((a for a in props if a.get("sku_image")), None))
        if not c:
            continue
        nombre = str(c.get("property_value_definition_name") or c.get("sku_property_value") or "").strip()
        nombre = re.sub(r"[\s_-]*\d+$", "", nombre).strip() or nombre  # 16-dic: "black1" / "WHITE1" → "black" / "WHITE"
        nombre = COLORES_ES.get(_sin_tildes(nombre), nombre)[:40].strip()
        nombre = nombre[:1].upper() + nombre[1:].lower() if nombre.isupper() or nombre.islower() else nombre
        clave = _sin_tildes(nombre)
        if not nombre or clave in vistos:
            continue
        vistos.add(clave)
        img = str(c.get("sku_image") or "")
        out.append({"nombre": nombre, "sku_id": str(sk.get("sku_id") or ""), "img": img if img.startswith("http") else ""})
    return out[:maximo] if len(out) >= 2 else []


def sku_del_video(fila, dd):
    """sku_id de AliExpress que eligió la validación (la variante del video), si quedó guardado."""
    for d in (fila or {}, dd or {}, (dd or {}).get("proveedor") or {}, (dd or {}).get("ae") or {}):
        if isinstance(d, dict):
            for k in ("ae_sku", "sku_id", "sku"):
                v = str(d.get(k) or "").strip()
                if v.isdigit() and len(v) >= 8:
                    return v
    return ""


def armar(fila, detalle_ae, cop_usd=None):
    """(input de productSet, países) o (None, motivo) con lo que ya trae la validación."""
    dd = json.loads(fila.get("detalle") or "{}")
    link = str(fila.get("proveedor_link") or "")
    pid = pid_aliexpress(link)
    if not pid:
        return None, "no es de AliExpress (CJ lo publica el flujo de n8n)"
    pres = dd.get("presupuesto") or []
    pr = precios_cop(fila.get("costo_usd"), pres, cop_usd)
    if not pr:
        return None, "la validación no dejó costo y presupuesto por país para calcular los precios"
    p1, p2, p3 = pr
    paises = paises_de(pres)
    if not paises:
        return None, "no hay ningún país con envío"
    import ae_principal
    imgs = ae_principal._fotos(detalle_ae or {}, fila.get("foto_producto") or "")
    imgs = [u for u in dict.fromkeys(imgs) if str(u).startswith("http")][:8]
    if not imgs:
        return None, "AliExpress no devolvió fotos del producto"
    titulo = str(fila.get("producto") or "").strip()[:120]
    if not titulo:
        return None, "el producto no tiene nombre"
    from contenido import copy_tienda
    desc = copy_tienda.armar(dd.get("paquete_venta") or {}) or f"<p>{copy_tienda._t(titulo, 120)}</p>"
    sku = f"AE-{pid}"
    v = lambda nombre, precio, sufijo, antes=None: {
        "optionValues": [{"optionName": OPCION, "name": nombre}], "price": str(precio), "sku": sku + sufijo,
        "inventoryPolicy": "CONTINUE", "inventoryItem": {"tracked": False}, **({"compareAtPrice": str(antes)} if antes else {})}
    variantes = [v("Lleva 1", p1, ""), v("Lleva 2", p2, "-X2", p1 * 2), v("Lleva 3", p3, "-X3")]
    opciones = [{"name": OPCION, "values": [{"name": x["optionValues"][0]["name"]} for x in variantes]}]
    # 16-dic (Luis): SOLO 3 ofertas (Lleva 1, 2 y 3), nunca colores ni otras variaciones: la página mezclaba colores y
    # cantidades ("Lleva 4 por el precio de 1"). Se publica UNA variante del proveedor: la del video si se conoce, si no la
    # primera con stock; su sku_id va en el SKU para que el pedido a AliExpress salga con el color correcto.
    sku_id = sku_del_video(fila, dd) or next((c["sku_id"] for c in colores(detalle_ae) if c.get("sku_id")), "")
    if sku_id:
        for x in variantes:
            x["sku"] = x["sku"].replace(sku, f"{sku}-{sku_id}", 1)
    if [x["optionValues"][0]["name"] for x in variantes] != ["Lleva 1", "Lleva 2", "Lleva 3"] or len(opciones) != 1:
        return None, "el producto no quedó con exactamente 3 ofertas (Lleva 1, 2 y 3): no lo publico"
    mf = [{"namespace": "hogariva", "key": k, "type": "single_line_text_field", "value": str(val)[:250]}
          for k, val in (("proveedor", "AliExpress"), ("proveedor_link", link), ("ae_pid", pid),
                         ("candidato_id", fila.get("id")), ("publicado_por", "servidor"))]
    entrada = {"title": titulo, "descriptionHtml": desc, "vendor": "Hogariva", "status": "ACTIVE",
               "tags": ["hogariva", "auto-servidor"], "metafields": mf,
               "productOptions": opciones,
               "variants": variantes, "files": [{"originalSource": u, "contentType": "IMAGE"} for u in imgs]}
    return entrada, paises


def costo_real_usd(detalle_ae):
    """El costo de HOY en AliExpress (precio normal, el mayor entre las variantes con stock; nunca el de promoción ni
    el de nuevo comprador). None si AliExpress no lo dio."""
    import ae_principal
    try:
        precios = [p for _, p in ae_principal._skus(detalle_ae or {}) if p]
    except Exception:
        return None
    return max(precios) if precios else None


def costo_para_publicar(fila, detalle_ae):
    """(costo_usd, aviso) — se publica con el MAYOR entre el costo de la validación y el real de hoy. Una tarjeta vieja
    (11-dic, Protectores de aluminio: validados con el precio de nuevo comprador, 3.927 COP vs 69.836 normal) no puede
    salir con precios que den pérdida. Sin precio real de AliExpress no se publica: (None, motivo)."""
    real = costo_real_usd(detalle_ae)
    if real is None:
        return None, "AliExpress no dio el precio real de hoy: no publico sin confirmar el costo"
    try:
        validado = float(fila.get("costo_usd") or 0)
    except (TypeError, ValueError):
        validado = 0.0
    if real > validado * 1.05:
        return real, f"el costo de la validación era {validado:.2f} USD y el real de hoy es {real:.2f} USD: usé el real"
    return max(real, validado), ""


def ya_existe(gql, tok, titulo, candidato_id):
    t = str(titulo).replace('"', "")
    d = gql(tok, 'query($q: String!) { products(first: 5, query: $q) { nodes { id handle title '
                 'metafield(namespace: "hogariva", key: "candidato_id") { value } } } }', {"q": f'title:"{t}"'})
    for n in ((d or {}).get("products") or {}).get("nodes") or []:
        if n["title"].strip().lower() == t.strip().lower() or (n.get("metafield") or {}).get("value") == str(candidato_id):
            return n
    return None


def productos_por_proveedor(gql, tok):
    """{pid del proveedor: {handle, title}} de TODOS los productos de Shopify (activos o en borrador), por el pid
    guardado o por el link del proveedor. Así un mismo producto nunca se crea dos veces aunque cambie el nombre."""
    out, cur = {}, None
    while True:
        d = gql(tok, 'query($c: String) { products(first: 100, after: $c) { pageInfo { hasNextPage endCursor } nodes { handle title '
                     'ae: metafield(namespace: "hogariva", key: "ae_pid") { value } '
                     'link: metafield(namespace: "hogariva", key: "proveedor_link") { value } } } }', {"c": cur}) or {}
        pr = d.get("products") or {}
        for n in pr.get("nodes") or []:
            pid = ((n.get("ae") or {}).get("value")) or pid_aliexpress((n.get("link") or {}).get("value"))
            if pid:
                out.setdefault(str(pid), {"handle": n["handle"], "title": n["title"]})
        if not (pr.get("pageInfo") or {}).get("hasNextPage"):
            return out
        cur = pr["pageInfo"]["endCursor"]


def publicar(gql, tok, entrada, paises):
    """Crea, publica y CONFIRMA. Devuelve {"ok": True, id, handle, url, aviso} o {"ok": False, "error"}."""
    d = gql(tok, "mutation($input: ProductSetInput!) { productSet(synchronous: true, input: $input) "
                 "{ product { id handle } userErrors { field message } } }", {"input": entrada})
    r = (d or {}).get("productSet") or {}
    if r.get("userErrors"):
        return {"ok": False, "error": "; ".join(e["message"] for e in r["userErrors"])[:300]}
    prod = r.get("product") or {}
    if not prod.get("id"):
        return {"ok": False, "error": "Shopify no devolvió el producto"}
    pubs = [{"publicationId": f"gid://shopify/Publication/{x}"} for x in CANALES + [CATALOGOS[c] for c in paises if c in CATALOGOS]]
    aviso = ""
    try:
        p = gql(tok, "mutation($id: ID!, $input: [PublicationInput!]!) { publishablePublish(id: $id, input: $input) "
                     "{ userErrors { message } } }", {"id": prod["id"], "input": pubs})
        aviso = "; ".join(e["message"] for e in ((p or {}).get("publishablePublish") or {}).get("userErrors") or [])
    except Exception as e:
        aviso = str(e)[:200]
    c = gql(tok, "query($id: ID!) { product(id: $id) { id handle status onlineStoreUrl } }", {"id": prod["id"]})
    pc = (c or {}).get("product")
    if not pc:
        return {"ok": False, "error": "se creó pero al revisar Shopify no aparece"}
    return {"ok": True, "id": pc["id"], "handle": pc["handle"], "url": f"https://hogariva.shop/products/{pc['handle']}",
            "admin": "https://admin.shopify.com/store/c4pttu-n2/products/" + pc["id"].split("/")[-1], "aviso": aviso}


def anotar_publicado(n8n, fila, res, paises):
    """Fila en "Productos publicados" (de ahí sale la cadena del video). Solo llena las columnas que existan."""
    t = n8n.execute("SELECT id FROM data_table WHERE name = %s", ("Productos publicados",)).fetchone()
    if not t:
        return False
    tabla = f"data_table_user_{t[0]}"
    cols = {r[0] for r in n8n.execute("SELECT column_name FROM information_schema.columns WHERE table_name = %s", (tabla,))}
    datos = {"producto": fila.get("producto"), "video": fila.get("video"), "link_tienda": res["url"],
             "link_admin": res["admin"], "proveedor": "AliExpress", "proveedor_link": fila.get("proveedor_link"),
             "pais": ",".join(paises), "precio_cop": None, "estado": "PUBLICADO"}
    datos = {k: (None if v is None else str(v)) for k, v in datos.items() if k in cols}
    if not datos:
        return False
    nombres = ", ".join(f'"{k}"' for k in datos)
    n8n.execute(f'INSERT INTO "{tabla}" ({nombres}) VALUES ({", ".join(["%s"] * len(datos))})', tuple(datos.values()))
    return True


def main():
    from trabajador import avisar, cola, finanzas, n8n_tablas
    import aliexpress
    import radar
    with cola.conectar() as db:
        db.execute("CREATE TABLE IF NOT EXISTS bm.publicados_servidor (candidato_id bigint PRIMARY KEY, producto text, "
                   "resultado jsonb, fecha timestamptz DEFAULT now())")
        # 14-dic (N° 177): un fallo ya no queda para siempre: se reintenta solo cada 6 horas (el arreglo puede haber
        # llegado entre tanto) y Hermes puede pedir el reintento ya (herramienta reintentar_publicacion)
        hechos = {r[0] for r in db.execute("SELECT candidato_id FROM bm.publicados_servidor WHERE "
                                           "coalesce(resultado->>'ok', 'false') = 'true' OR fecha > now() - interval '6 hours'")}
    with n8n_tablas.conectar() as n8n:
        filas = n8n_tablas.filas(n8n, "Candidatos supervisor",
                                 "upper(estado) IN ('APROBADO', 'PUBLICADO') AND \"updatedAt\" > now() - make_interval(hours => %s) "
                                 "AND \"updatedAt\" < now() - make_interval(mins => %s)", (HORAS, ESPERA_MIN), limite=50)
    filas = [f for f in filas if int(f["id"]) not in hechos and pid_aliexpress(f.get("proveedor_link"))]
    if not filas:
        json.dump({"nota": "nada aprobado de AliExpress por publicar"}, open("resultado.json", "w"), ensure_ascii=False)
        return
    tok = finanzas.token()
    fx = None
    notas = []
    try:
        en_tienda = productos_por_proveedor(finanzas.gql, tok)
    except Exception:
        en_tienda = None
    if en_tienda is None:  # sin poder comprobar duplicados no se publica nada (se reintenta en 5 minutos)
        json.dump({"nota": "no pude leer los productos de Shopify para evitar duplicados; reintento"}, open("resultado.json", "w"))
        return
    for f in filas:
        nombre = str(f.get("producto") or "")[:80]
        res = None
        try:
            existe = ya_existe(finanzas.gql, tok, f.get("producto") or "", f["id"]) or \
                en_tienda.get(str(pid_aliexpress(f.get("proveedor_link"))))
            if existe:
                res = {"ok": True, "ya_estaba": True, "url": f"https://hogariva.shop/products/{existe['handle']}"}
            else:
                if fx is None:
                    fx = (radar.tasas() or {}).get("COP")
                det = aliexpress.detalle(pid_aliexpress(f.get("proveedor_link")), "MX")
                costo, aviso_costo = costo_para_publicar(f, det)
                if costo is None:
                    entrada, paises = None, aviso_costo
                else:
                    entrada, paises = armar({**f, "costo_usd": str(costo)}, det, fx)
                if entrada is None:
                    res = {"ok": False, "error": paises}
                else:
                    res = publicar(finanzas.gql, tok, entrada, paises)
                    if aviso_costo:
                        res["aviso"] = (aviso_costo + ("; " + res["aviso"] if res.get("aviso") else ""))
                    if res["ok"]:
                        with n8n_tablas.conectar() as n8n:
                            res["cadena_video"] = anotar_publicado(n8n, f, res, paises)
                        res["paises"] = paises
                        en_tienda[str(pid_aliexpress(f.get("proveedor_link")))] = {"handle": res["handle"], "title": nombre}
                        try:  # que aparezca en el panel "En la tienda" con precios y ganancia por país en minutos
                            with cola.conectar() as db:
                                cola.encolar(db, "verificar_precios", {"silencioso": "si"}, en_minutos=3)
                        except Exception:
                            pass
        except Exception as e:
            res = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}
        with cola.conectar() as db:
            db.execute("INSERT INTO bm.publicados_servidor (candidato_id, producto, resultado) VALUES (%s, %s, %s) "
                       "ON CONFLICT (candidato_id) DO UPDATE SET resultado = EXCLUDED.resultado, fecha = now()",
                       (int(f["id"]), nombre, json.dumps(res, ensure_ascii=False)))
        if res.get("ya_estaba"):
            notas.append(f"Nº {f['id']} ya estaba en la tienda")
            continue
        if res["ok"]:
            msg = (f"🛍️ Publicado en tu tienda (confirmado en Shopify): Nº {f['id']} · {nombre}\n{res['url']}\n"
                   f"Países: {', '.join(res.get('paises') or [])}" + (f"\n⚠️ {res['aviso']}" if res.get("aviso") else "")
                   + ("" if res.get("cadena_video") else "\n⚠️ No pude anotarlo para la cadena del video"))
        else:
            msg = f"❌ NO se pudo publicar en Shopify: Nº {f['id']} · {nombre}\nMotivo: {res['error']}"
        avisar.enviar(msg)
        notas.append(msg.split("\n")[0])
    json.dump({"nota": " · ".join(notas)[:900]}, open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
