"""18-dic (Luis): "a montar todo… adapta todo al mercado gringo… que el ensayo sirva para publicar (sin gastar
créditos)". El sistema de Estados Unidos, en 3 pasos que corren solos:

1. SUBIR (cada hora): los productos del ensayo (bm.ensayo_shop, versión de ensayo_usa) que tienen proveedor y videos
   que sirven se crean en Shopify, en INGLÉS y en dólares, con 2 ofertas: "Buy 1" y "Buy 2" (más barato por unidad).
   Precio: el que deja al menos 20 USD de ganancia (el que calculó el ensayo). Nunca duplica (mismo título o mismo
   proveedor). Tiempo de entrega REAL en la página (bodega de EE. UU. o desde China): nada de prometer de más.
2. CARGAR: el calendario del ensayo (8 al día, cuentas A y B) pasa a la cola bm.usa_videos. No se buscan videos de nuevo.
3. PUBLICAR (cada 5 min): en cada horario (8, 11, 14 y 19 h del este de EE. UU.) cada cuenta toma su siguiente video
   cuyo producto ya está en la tienda, se prepara en inglés (sin rótulos ni subtítulos en español) y se publica en
   la cuenta de esa letra (Zernio).

Regla legal (Luis: "todo legal, nada de fraude"): si una creadora reclama un video, se baja apenas llegue el aviso y
ese video no se vuelve a usar (estado 'reclamado').
"""
import datetime as dt
import json
import math
import os
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

ET = "America/New_York"
HORAS_ET = [11, 14, 19]             # 23-dic (Luis): 3 videos al día. Se quitó el de las 8: en la costa oeste son las 5 de la mañana
CUENTAS = ("A", "B")
MIN_GANANCIA = 20.0
GANANCIA1, GANANCIA2 = 25.0, 20.0   # Orden 2
MIN_FOTOS = 3   # 21-dic: fotos buenas del modelo exacto para que un producto entre
COMISIONES = 0.08
OPCION = "Bundle"

SQL = """
CREATE TABLE IF NOT EXISTS bm.usa_productos (
  producto text PRIMARY KEY, handle text, url text, titulo text, datos jsonb, creado timestamptz DEFAULT now());
CREATE TABLE IF NOT EXISTS bm.usa_videos (
  id serial PRIMARY KEY, orden int, cuenta text, producto text, video text UNIQUE, vende boolean,
  estado text DEFAULT 'pendiente', franja text UNIQUE, publicado timestamptz, creado timestamptz DEFAULT now());
ALTER TABLE bm.usa_videos ADD COLUMN IF NOT EXISTS igual text;
ALTER TABLE bm.usa_videos ADD COLUMN IF NOT EXISTS igual_firma text;
ALTER TABLE bm.usa_videos ADD COLUMN IF NOT EXISTS igual_motivo text;
ALTER TABLE bm.usa_videos ADD COLUMN IF NOT EXISTS igual_visto timestamptz;
CREATE TABLE IF NOT EXISTS bm.usa_alias (
  producto text PRIMARY KEY, destino text NOT NULL, motivo text, creado timestamptz DEFAULT now());
"""


def conectar():
    from trabajador import cola
    db = cola.conectar()
    db.execute(SQL)
    return db


def ahora_et():
    from zoneinfo import ZoneInfo
    return dt.datetime.now(ZoneInfo(ET))


# ---------- precios ----------
def redondear99(x):
    """19.12 → 19.99; 20.00 → 20.99 (precio de tienda)."""
    return round(math.floor(x) + 0.99, 2)


def precios3(pv, precio_tiktok=0.0):
    """Orden 2 (Luis, 23-dic): Buy 1 deja GANANCIA1, Buy 2 deja GANANCIA2 en total (la 2.ª unidad sale casi a costo: la ganga) y Buy 3 vale
    3 veces el Buy 1, sin descuento, para que resalte el Buy 2. El % de ahorro es el que resulte. El precio de otras tiendas no cuenta
    ("no competimos con nadie"). El precio tachado es siempre el real de comprarlas sueltas."""
    costo = float(pv.get("costo") or 0) + float(pv.get("arancel") or 0)
    envio = float(pv.get("envio") or 0)
    neto = 1 - COMISIONES
    p1 = redondear99((GANANCIA1 + costo + envio) / neto)
    p2 = redondear99((GANANCIA2 + 2 * costo + envio * 1.5) / neto)   # 2 en un paquete ≈ 1,5 envíos
    p3 = round(3 * p1, 2)
    return {"buy1": p1, "buy2": p2, "buy3": p3, "g1": round(p1 * neto - costo - envio, 2), "g2": round(p2 * neto - 2 * costo - envio * 1.5, 2),
            "g3": round(p3 * neto - 3 * costo - envio * 2, 2)}


def precios(pv, precio_tiktok=0.0):
    """(buy1, buy2, compare_buy2, ganancia1, ganancia2) — compatibilidad."""
    pr = precios3(pv, precio_tiktok)
    return pr["buy1"], pr["buy2"], round(2 * pr["buy1"], 2), pr["g1"], pr["g2"]


# ---------- textos en inglés ----------
PROMPT = """You write product pages for Hogariva, a US online store of practical HOME products (kitchen, cleaning,
organization, bathroom, laundry, storage). Product (TikTok Shop title): "{titulo}".
Use ONLY what the title says: do not invent sizes, materials, discounts, guarantees, certifications or health claims.
Answer ONLY JSON: {{"title": "clear product name, max 60 characters, Title Case, no brand names",
"hook": "one short sentence about the problem it solves",
"bullets": ["3 to 4 short benefits, each max 12 words"],
"cover": "max 5 words for a video cover",
"model": "if the title names an exact model (size, tiers, color), describe it in max 8 plain words; else empty"}}"""


def textos_en(titulo):
    t = re.sub(r"\s+", " ", re.sub(r"[|#\[\]{}]", " ", str(titulo or ""))).strip()
    respaldo = {"title": t[:60].strip(" ,-") or "Home Essential", "hook": "", "bullets": [], "cover": " ".join(t.split()[:4])}
    try:
        import ia
        r = ia.texto(PROMPT.format(titulo=t[:200]), json_mode=True)
        r = ia.limpiar_json(r) if isinstance(r, str) else r
    except Exception:
        r = None
    if not isinstance(r, dict) or not str(r.get("title") or "").strip():
        return respaldo
    return {"title": str(r["title"]).strip()[:70], "hook": str(r.get("hook") or "").strip()[:160],
            "bullets": [str(b).strip()[:100] for b in (r.get("bullets") or []) if str(b).strip()][:4],
            "cover": str(r.get("cover") or respaldo["cover"]).strip()[:40], "model": str(r.get("model") or "").strip()[:80]}


def entrega(pv):
    """Texto HONESTO de entrega, según de dónde sale."""
    dias = int(pv.get("dias_max") or 0) or None
    if pv.get("origen", "US") == "US":
        return f"Ships from a US warehouse · Estimated delivery: {dias or 7} business days or less."
    return (f"Ships internationally with tracking · Estimated delivery: up to {dias or 15} business days. "
            "Import duties are already included in the price.")


def modelo_en(pv):
    """Lo que de verdad se manda, tal como lo nombra el proveedor: "White 900g Queen", "40 x 60 cm (15.7 x 23.6 in)". "" si no dice nada útil."""
    t = re.sub(r"\s+", " ", re.sub(r"[_/|]+", " ", str(pv.get("variante") or ""))).strip(" -")
    if not t or len(t) > 45 or re.fullmatch(r"(default|as shown|picture color|style|color|photo|\W|\d)*", t, re.I) or re.search(r"\b(CJ|sku)\w*\d{4}", t, re.I):
        return ""
    return re.sub(r"(\d+(?:\.\d+)?)\s*(?:cm)?\s*[x*×]?\s*(\d+(?:\.\d+)?)\s*cm\b", lambda m: f"{m[1]} x {m[2]} cm ({float(m[1]) / 2.54:.1f} x {float(m[2]) / 2.54:.1f} in)", t, flags=re.I)


def descripcion(tx, pv):
    import html
    partes = []
    if tx.get("hook"):
        partes.append(f"<p><strong>{html.escape(tx['hook'])}</strong></p>")
    if tx.get("bullets"):
        partes.append("<ul>" + "".join(f"<li>{html.escape(b)}</li>" for b in tx["bullets"]) + "</ul>")
    if tx.get("model"):
        partes.append(f"<p>What you get: 1 unit, {html.escape(tx['model'])}.</p>")
    partes.append(f"<p>🚚 {html.escape(entrega(pv))}</p>")
    partes.append("<p>🔁 Questions or problems with your order? Message us and we'll help.</p>")
    return "".join(partes)


# ---------- fotos del proveedor ----------
def fotos(pv, img_tiktok):
    out = []
    try:
        if pv.get("fuente") == "AliExpress" and pv.get("pid"):
            import aliexpress
            import ae_principal
            out = ae_principal._fotos(aliexpress.detalle(pv["pid"], "US"), "", 14)
        elif pv.get("pid"):
            import radar
            d = (radar.cj_get(radar.cj_token(), "/product/query", pid=pv["pid"]).get("data") or {})
            imgs = d.get("productImageSet") or d.get("productImage") or []
            if isinstance(imgs, str):
                try:
                    imgs = json.loads(imgs)
                except ValueError:
                    imgs = [x.strip() for x in imgs.split(",")]
            out = [d.get("bigImage")] + list(imgs)
    except Exception:
        out = []
    if pv.get("variante_img"):  # 21-dic: la foto del modelo que se vende va primero (y es la referencia)
        out = [pv["variante_img"]] + list(out)
    out = [u for u in dict.fromkeys(out) if str(u or "").startswith("http")][:16]  # 21-dic: más candidatas → más fotos buenas
    return out or ([img_tiktok] if img_tiktok else [])


def revisar_coherencia(r, pv, tx, imgs):
    """21-dic (Luis: "que todo genere confianza y mantenga firmemente la coherencia"). (fotos buenas, motivo).
    Solo quedan las fotos del MISMO producto (sin collages de otros productos ni packs x2/x3), y el producto se sube
    solo si lo que manda el proveedor es lo que promete la página (no un repuesto, recambio o accesorio)."""
    from trabajador import coherencia
    modelo = pv.get("variante") or ""
    buenas, malas = coherencia.revisar_fotos(imgs, pv.get("variante_img") or r.get("img"), tx.get("title") or r.get("titulo"),
                                             modelo=modelo)
    buenas = coherencia.sin_repetidas(buenas)
    if not buenas:
        return [], "ninguna foto del proveedor muestra el producto"
    if len(buenas) < MIN_FOTOS:  # 21-dic (Luis): nunca una página con 1 o 2 fotos
        return [], f"solo {len(buenas)} foto(s) buenas del modelo exacto (mínimo {MIN_FOTOS})"
    foto_prov = coherencia._imagen(buenas[0])
    # 21-dic (Luis: "cosas verídicas"): los números del título (pisos, cubos, piezas, medidas) tienen que ser los que se ven
    t = coherencia.revisar_titulo(tx.get("title") or r.get("titulo"), pv.get("nombre_cj") or pv.get("nombre") or "",
                                  [foto_prov] + [coherencia._imagen(u) for u in buenas[1:3]])
    if t["ok"] is False and t["titulo"]:
        tx["title"] = t["titulo"]
    b = coherencia.revisar_bullets(tx.get("title"), tx.get("bullets") or [], pv.get("nombre_cj") or pv.get("nombre") or "",
                                   [foto_prov] + [coherencia._imagen(u) for u in buenas[1:3]])
    if b["ok"] is False and b["bullets"]:
        tx["bullets"] = b["bullets"]
    foto_ref = coherencia._imagen(r.get("img")) if r.get("img") else None
    promesa = " ".join([tx.get("title") or "", tx.get("hook") or ""] + list(tx.get("bullets") or []))
    res = coherencia.revisar_producto(tx.get("title") or r.get("titulo"), promesa,
                                      pv.get("nombre_cj") or pv.get("nombre") or r.get("titulo"), foto_prov, foto_ref)
    if res["coherente"] is not True:
        return [], "lo que manda el proveedor no coincide con lo que promete la página: " + (res["motivo"] or "sin revisar")
    return buenas, ""


def armar(r):
    """Input de productSet para un producto del ensayo, o (None, motivo)."""
    pv = r.get("proveedor") or {}
    if not pv.get("ok"):
        return None, "sin proveedor"
    base_titulo = r.get("titulo") or r.get("producto")
    tx = textos_en(f"{base_titulo} (model: {pv['variante']})" if pv.get("variante") else base_titulo)
    modelo = modelo_en(pv)
    claves = lambda t: set(re.findall(r"\d+|twin|full|queen|king|california", str(t or "").lower()))
    if modelo and (not tx.get("model") or claves(tx["model"]) != claves(pv["variante"])):   # 24-dic: la página del topper decía "450G, 900G, 1200GSM" y la clienta no sabía que recibe el Queen blanco de 900 g
        tx["model"] = modelo
        if modelo.lower() not in tx["title"].lower() and len(tx["title"]) + len(modelo) <= 66:
            tx["title"] = f"{tx['title'].rstrip(' ,-')}, {modelo}"
    pr = precios3(pv, r.get("precio"))
    p1, p2, p3 = pr["buy1"], pr["buy2"], pr["buy3"]
    imgs = fotos(pv, r.get("img"))
    if not imgs:
        return None, "sin fotos"
    pid = str(pv.get("pid") or "")
    sku = f"AE-{pid}" + (f"-{pv['vid']}" if pv.get("vid") else "") if pv.get("fuente") == "AliExpress" else f"CJ-{pid}"
    v = lambda nombre, precio, suf, compara=None: {
        "optionValues": [{"optionName": OPCION, "name": nombre}], "price": f"{precio:.2f}", "sku": sku + suf,
        "inventoryPolicy": "CONTINUE", "inventoryItem": {"tracked": False},
        **({"compareAtPrice": f"{compara:.2f}"} if compara else {})}
    a2 = round(100 * (1 - p2 / (2 * p1)))
    if a2 < 1 or pr["g1"] < GANANCIA1 or pr["g2"] < GANANCIA2:   # comprobación de la Orden 2 antes de publicar
        return None, f"los precios no cuadran: Buy 1 deja {pr['g1']}, Buy 2 deja {pr['g2']} y ahorra {a2}%"
    imgs, motivo = revisar_coherencia(r, pv, tx, imgs)
    if not imgs:
        return None, motivo
    # el "antes" es el precio real de comprarlos sueltos (no inventado)
    variantes = [v("Buy 1", p1, ""), v(f"Buy 2 · BEST DEAL (save {a2}%)", p2, "-X2", round(2 * p1, 2)),
                 v("Buy 3", p3, "-X3")]
    mf = [{"namespace": "hogariva", "key": k, "type": "single_line_text_field", "value": str(val)[:250]}
          for k, val in (("proveedor", pv.get("fuente") or "CJ"), ("proveedor_link", pv.get("link") or ""),
                         ("ae_pid" if pv.get("fuente") == "AliExpress" else "cj_pid", pid),
                         ("origen_envio", pv.get("origen", "US")), ("mercado", "US"), ("producto_ensayo", r.get("producto")),
                         ("variante", pv.get("variante")), ("ae_sku" if pv.get("fuente") == "AliExpress" else "cj_vid", pv.get("vid")), ("proveedor_nota", pv.get("nota")),
                         ("publicado_por", "servidor-usa")) if val]
    if pv.get("respaldos"):  # 21-dic: proveedores de respaldo ya validados (para cambiar solo si se agota)
        mf.append({"namespace": "hogariva", "key": "proveedores_respaldo", "type": "json",
                   "value": json.dumps(pv["respaldos"], ensure_ascii=False)[:60000]})
    # 22-dic: botón "What's in the box?" (solo lo que se sabe seguro; los productos de antes tienen el detalle a mano)
    mf.append({"namespace": "hogariva", "key": "caja", "type": "json", "value": json.dumps(
        {"si": [f"1 × {tx['title']}" + (f" (model: {tx['model']})" if tx.get("model") else "")], "no": []}, ensure_ascii=False)})
    entrada = {"title": tx["title"], "descriptionHtml": descripcion(tx, pv), "vendor": "Hogariva", "status": "ACTIVE",
               "tags": ["hogariva", "usa", "auto-servidor"], "metafields": mf,
               "productOptions": [{"name": OPCION, "values": [{"name": x["optionValues"][0]["name"]} for x in variantes]}],
               "variants": variantes, "files": [{"originalSource": u, "contentType": "IMAGE"} for u in imgs[:8]]}
    return {"entrada": entrada, "textos": tx, "precios": {"buy1": p1, "buy2": p2, "buy3": p3, "ganancia1": pr["g1"],
                                                       "ganancia2": pr["g2"], "ganancia3": pr["g3"]}}, ""


def huella(url):
    """21-dic: huella de la foto principal (promedio 8x8 en grises, 64 bits en hex). Dos productos con casi la misma
    foto (ej. dos portarrollos iguales de proveedores distintos) tienen huellas casi iguales. None si no se pudo."""
    try:
        import io
        import requests
        from PIL import Image
        r = requests.get(url, timeout=20)
        im = Image.open(io.BytesIO(r.content)).convert("L").resize((8, 8))
        px = list(im.getdata())
        m = sum(px) / len(px)
        return "%016x" % int("".join("1" if v > m else "0" for v in px), 2)
    except Exception:
        return None


def parecidas(a, b, max_bits=8):
    return bool(a and b) and bin(int(a, 16) ^ int(b, 16)).count("1") <= max_bits


BULLETS = {}  # 21-dic: beneficios como están HOY en la página (el asistente no repite los que ya se corrigieron)
TITULOS = {}  # 21-dic: título actual en Shopify (si se corrige en la tienda, el panel y los videos usan el nuevo)


def activos(tok=None):
    """21-dic: {handle: foto principal} de los productos ACTIVOS en Shopify (si Luis archiva uno, sus videos no salen;
    la foto la usa el panel)."""
    import html
    from trabajador import coherencia, finanzas
    tok = tok or finanzas.token()
    out, cur = {}, None
    for _ in range(20):
        d = finanzas.gql(tok, "query($c:String){ products(first:100, after:$c, query:\"status:active\"){ nodes{ handle title descriptionHtml "
                              "featuredImage{ url } } pageInfo{ hasNextPage endCursor } } }", {"c": cur})
        d = d.get("data", d)
        for n in d["products"]["nodes"]:
            out[n["handle"]] = ((n.get("featuredImage") or {}).get("url") or "")
            TITULOS[n["handle"]] = n.get("title") or ""
            BULLETS[n["handle"]] = [html.unescape(b) for b in coherencia.bullets_de(n.get("descriptionHtml") or "")]
        if not d["products"]["pageInfo"]["hasNextPage"]:
            break
        cur = d["products"]["pageInfo"]["endCursor"]
    return out


# 21-dic (Luis: "corrige eso"): productos repetidos. El de la izquierda queda en borrador y sus videos pendientes pasan
# al de la derecha (mismo producto), así no se pierde ningún video.
FUSIONES = {"winter-pet-care-deal-electrostatic-pet-hair-remover-glove-fo": "pet-hair-remover-glove"}


def fusionar(db):
    """21-dic (Luis): "no desordenemos el calendario: sus videos pasan al otro porque es el mismo producto". Los videos
    pendientes de un producto repetido pasan al que queda, en su MISMO lugar de la fila (no se mueve el orden)."""
    db.execute(SQL)
    for viejo, nuevo in FUSIONES.items():
        a = db.execute("SELECT producto FROM bm.usa_productos WHERE handle = %s", (viejo,)).fetchone()
        b = db.execute("SELECT producto FROM bm.usa_productos WHERE handle = %s", (nuevo,)).fetchone()
        if a and b and a[0] != b[0]:
            db.execute("INSERT INTO bm.usa_alias (producto, destino, motivo) VALUES (%s,%s,'repetido') ON CONFLICT DO NOTHING",
                       (a[0], b[0]))
    return len(db.execute("UPDATE bm.usa_videos v SET producto = a.destino, igual = NULL, igual_firma = NULL FROM bm.usa_alias a "
                          "WHERE v.producto = a.producto AND v.estado = 'pendiente' RETURNING v.id").fetchall())


def unir(db, repetido, queda, motivo="repetido", gql=None, tok=None):
    """Junta dos productos que son el mismo: el repetido queda en borrador en Shopify (si tiene página), sus videos
    pendientes pasan al que queda y todo lo que llegue después con ese nombre también (alias). Devuelve videos movidos."""
    db.execute(SQL)
    if repetido == queda:
        return 0
    db.execute("INSERT INTO bm.usa_alias (producto, destino, motivo) VALUES (%s,%s,%s) ON CONFLICT (producto) DO UPDATE "
               "SET destino = EXCLUDED.destino", (repetido, queda, motivo))
    db.execute("UPDATE bm.usa_alias SET destino = %s WHERE destino = %s", (queda, repetido))  # cadenas: A→B→C = A→C
    fila = db.execute("SELECT handle FROM bm.usa_productos WHERE producto = %s", (repetido,)).fetchone()
    if fila and fila[0] and gql:
        d = gql(tok, "query($h: String!) { productByIdentifier(identifier: {handle: $h}) { id } }", {"h": fila[0]}) or {}
        pid = ((d.get("data", d) or {}).get("productByIdentifier") or {}).get("id")
        if pid:
            gql(tok, "mutation($p: ProductUpdateInput!) { productUpdate(product: $p) { userErrors { message } } }",
                {"p": {"id": pid, "status": "DRAFT"}})
        db.execute("UPDATE bm.usa_productos SET datos = coalesce(datos, '{}'::jsonb) || jsonb_build_object('archivado', true) "
                   "WHERE producto = %s", (repetido,))
    return fusionar(db)


def sincronizar(db, tok=None):
    """Marca 'archivado' los productos que ya no están activos en la tienda (y los vuelve a activar si Luis los
    reactiva) y guarda su foto para el panel. Así nunca se publica un video que lleva a una página que no existe."""
    try:
        ok = activos(tok)
    except Exception:
        return 0
    if not ok:
        return 0  # sin respuesta útil de Shopify: mejor no tocar nada
    fotos = ok if isinstance(ok, dict) else {}
    try:
        fusionar(db)
    except Exception:
        pass
    n = 0
    for producto, handle, datos in db.execute(
            "SELECT producto, handle, datos FROM bm.usa_productos WHERE handle IS NOT NULL").fetchall():
        d = datos if isinstance(datos, dict) else json.loads(datos or "{}")
        nuevo = {"archivado": handle not in ok}
        if nuevo["archivado"] and not d.get("archivado"):  # 21-dic: desde cuándo (para el rescate de 7 días)
            nuevo["archivado_desde"] = dt.date.today().isoformat()
        if fotos.get(handle):
            nuevo["imagen"] = fotos[handle]
        if BULLETS.get(handle):
            nuevo["bullets"] = BULLETS[handle]
        if TITULOS.get(handle) and str(d.get("incluye_en") or "").startswith("1 × ") and "(model:" not in d["incluye_en"]:
            nuevo["incluye_en"] = f"1 × {TITULOS[handle]}"
        if TITULOS.get(handle):
            db.execute("UPDATE bm.usa_productos SET titulo = %s WHERE producto = %s AND titulo IS DISTINCT FROM %s",
                       (TITULOS[handle], producto, TITULOS[handle]))
        if any(d.get(k) != v for k, v in nuevo.items() if k != "archivado_desde"):
            db.execute("UPDATE bm.usa_productos SET datos = coalesce(datos, '{}'::jsonb) || %s::jsonb WHERE producto = %s",
                       (json.dumps(nuevo), producto))
            n += 1
    return n


def del_mismo_video(db, r, duenos):
    """Posición en `duenos` del producto de la tienda que ya tiene en la fila un video comprobado de este; None si ninguno."""
    urls = [v["url"] for v in r.get("videos") or [] if isinstance(v, dict) and v.get("igual") == "si" and v.get("url")]
    f = db.execute("SELECT producto FROM bm.usa_videos WHERE video = ANY(%s) AND producto = ANY(%s) AND igual = 'si' AND producto <> %s ORDER BY id LIMIT 1",
                   (urls, duenos, r["producto"])).fetchone()
    return duenos.index(f[0]) if f else None


def subir():
    """Crea en Shopify los productos del ensayo que todavía no están. Devuelve las notas."""
    from trabajador import avisar, ensayo_usa, finanzas, publicar_tienda
    db = conectar()
    sincronizar(db)
    hechos = {f[0] for f in db.execute("SELECT producto FROM bm.usa_productos WHERE handle IS NOT NULL").fetchall()}
    rs = [v for k, v in ensayo_usa.leer_todo().items() if not k.startswith("__") and isinstance(v, dict)]
    db.execute(SQL)
    hechos |= {a for (a,) in db.execute("SELECT producto FROM bm.usa_alias").fetchall()}
    rs = [x for x in rs if (x.get("proveedor") or {}).get("ok") and x.get("sirven") and x.get("producto") not in hechos]
    # 24-dic: solo sube lo que pasó el examen exacto (video = proveedor). Los de las listas viejas nunca se compararon así
    rs = [x for x in rs if any(v.get("igual") == "si" for v in x.get("videos") or [] if isinstance(v, dict))]
    if not rs:
        escribir_catalogo(db)
        return {"nota": "no hay productos nuevos del ensayo por subir"}
    tok = finanzas.token()
    notas, nuevos = [], []
    # 21-dic (Luis: "repitió producto"): no subir uno que ya está en la tienda con otro nombre (misma foto o mismo pid)
    vistos = []
    duenos = []
    for (prod, d) in db.execute("SELECT producto, datos FROM bm.usa_productos WHERE handle IS NOT NULL "
                                "AND NOT coalesce((datos->>'archivado')::boolean, false)").fetchall():
        d = d if isinstance(d, dict) else json.loads(d or "{}")
        vistos.append((d.get("huella"), str(d.get("pid") or "")))
        duenos.append(prod)
    for r in rs:
        try:
            a, motivo = armar(r)
            if not a:
                notas.append(f"{r['producto']}: {motivo}")
                continue
            pid = str((r.get("proveedor") or {}).get("pid") or "")
            fotos_a = [f["originalSource"] for f in a["entrada"].get("files") or []]
            h = huella(fotos_a[0]) if fotos_a else None
            igual = next((i for i, (x, p) in enumerate(vistos) if (pid and pid == p) or parecidas(h, x)), None)
            if igual is None:   # 24-dic (Luis: "si se repite el producto, agrega el video al anterior"): mismo video ganador = mismo producto
                igual = del_mismo_video(db, r, duenos)
            if igual is not None:
                # 21-dic (Luis): "que no vuelva a pasar" → no se crea; sus videos van al que ya está, sin desordenar
                n = unir(db, r["producto"], duenos[igual], "repetido al subir")
                notas.append(f"{r['producto']}: ya estaba en la tienda (misma foto, mismo proveedor o mismo video) → no lo dupliqué; "
                             f"sus {n} video(s) pasaron al que ya está")
                continue
            existe = publicar_tienda.ya_existe(finanzas.gql, tok, a["entrada"]["title"], "")
            if existe:
                res = {"ok": True, "handle": existe["handle"], "url": f"https://hogariva.shop/products/{existe['handle']}"}
            else:
                res = publicar_tienda.publicar(finanzas.gql, tok, a["entrada"], ["US"])
            if not res.get("ok"):
                notas.append(f"{r['producto']}: {res.get('error')}")
                continue
            db.execute("INSERT INTO bm.usa_productos (producto, handle, url, titulo, datos) VALUES (%s,%s,%s,%s,%s) "
                       "ON CONFLICT (producto) DO UPDATE SET handle=EXCLUDED.handle, url=EXCLUDED.url, titulo=EXCLUDED.titulo, "
                       "datos=EXCLUDED.datos",
                       (r["producto"], res["handle"], res["url"], a["entrada"]["title"],
                        json.dumps({"precios": a["precios"], "cover": a["textos"]["cover"], "origen": r["proveedor"].get("origen"),
                                    "bullets": a["textos"].get("bullets") or [], "entrega": entrega(r["proveedor"]),
                                    "huella": h, "pid": pid, "ref_img": r.get("img") or "",
                                    "incluye_en": f"1 × {a['entrada']['title']}" + (f" (model: {a['textos']['model']})"
                                                                                    if a["textos"].get("model") else "")})))
            try:  # 21-dic: los comentarios que ya se leyeron quedan para la escucha del mercado
                from trabajador import escucha_usa
                escucha_usa.guardar_voces(db, r["producto"], r.get("voces") or [])
            except Exception:
                pass
            vistos.append((h, pid))
            duenos.append(r["producto"])
            nuevos.append(f"• {a['entrada']['title']} — Buy 1 ${a['precios']['buy1']} (gana ${a['precios']['ganancia1']}) · "
                          f"Buy 2 ${a['precios']['buy2']} · Buy 3 ${a['precios']['buy3']} {'🇺🇸' if r['proveedor'].get('origen', 'US') == 'US' else '🇨🇳'}")
        except Exception as e:
            notas.append(f"{r.get('producto')}: {type(e).__name__}: {str(e)[:120]}")
    escribir_catalogo(db)
    if nuevos:
        avisar.enviar("🇺🇸 Subí a la tienda (en inglés y en dólares):\n" + "\n".join(nuevos)
                      + (("\n⚠️ No subí: " + "; ".join(notas)[:600]) if notas else ""))
    return {"nota": f"{len(nuevos)} productos subidos" + (f" · {len(notas)} con problema" if notas else ""), "problemas": notas}


# 22-dic (Luis: "si en todos piden LINK, el de atención no va a saber cuál es"): cada producto tiene SU palabra. Primero
# las que dicen qué es; se usa la primera que esté en el título y que no tenga ya otro producto.
SUSTANTIVOS = ("ottoman dresser bookshelf cart mop deck olive glove soap shoe basket toilet towel scrub closet bench rack "
               "lamp rug pillow blanket curtain mirror vacuum steamer hanger drawer bin jar knife pan sink shower faucet "
               "table chair stool desk shelf plant tree pet brush box bag holder organizer dispenser").split()
VACIAS = set("with for and the from set pack tier tall wide size inch gallon cube metal plastic wood fabric mesh self pure "
             "white black gray grey khaki brown beige blue green pink large small narrow mini new durable portable foldable "
             "expandable adjustable rotating rolling wall mounted mount over under door drill drilling press down no free "
             "price info link links cost details home house kitchen storage wheels tray top look style pads refill disposable".split())


# 22-dic (Luis: "que represente el producto y que las gringas la entiendan"): cómo lo diría una mujer de allá
DE_ALLA = [("bookshelf", "SHELFIE"), ("ottoman", "OTTOMAN"), ("dresser", "DRESSER"), ("deck", "BACKYARD"), ("patio", "BACKYARD"),
           ("shoe", "SNEAKERS"), ("cart", "PANTRY"), ("pantry", "PANTRY"), ("grout", "GROUT"), ("scrub", "GROUT"), ("toilet", "RESTROOM"),
           ("pet hair", "FURBABY"), ("artificial", "FAUX"), ("faux", "FAUX"), ("soap", "SUDS"), ("paper towel", "TOWELS"),
           ("over-the-door", "ENTRYWAY"), ("closet", "CLOSET"), ("laundry", "LAUNDRY"), ("trash", "TRASHCAN"), ("garage", "GARAGE"),
           ("blanket", "COZY"), ("throw", "COZY"), ("fridge", "FRIDGE"), ("freezer", "FRIDGE"), ("spice", "SPICES"),
           ("vacuum", "VACUUM"), ("christmas", "HOLIDAY"), ("porch", "PORCH"), ("sink", "SINK")]


def elegir_palabra(titulo, usadas):
    """Una palabra en inglés de EE. UU., fácil de escribir y que no tenga otro producto (PANTRY, SUDS, OTTOMAN)."""
    usadas = {str(u).upper() for u in usadas}
    ws = re.findall(r"[a-z]+", str(titulo or "").lower())
    resto = [w for w in reversed(ws) if 3 <= len(w) <= 10 and w not in VACIAS]
    tl = str(titulo or "").lower()
    cand = [w for k, w in DE_ALLA if re.search(r"\b" + re.escape(k) + r"\b", tl)] + [w.upper() for w in [s for s in SUSTANTIVOS if s in ws] + resto]
    for c in cand:
        if c not in usadas:
            return c
    base = (cand or ["HOME"])[0]
    return next(f"{base}{i}" for i in range(2, 999) if f"{base}{i}" not in usadas)


def asignar_palabras(db):
    """Le pone palabra a los productos que no tienen. La que ya tiene uno NO cambia nunca: está escrita en sus videos."""
    filas = [(p, t, d if isinstance(d, dict) else json.loads(d or "{}")) for p, t, d in db.execute(
        "SELECT producto, titulo, datos FROM bm.usa_productos WHERE handle IS NOT NULL ORDER BY creado, producto").fetchall()]
    puestas = {p: d["palabra"] for p, _, d in filas if d.get("palabra")}
    for p, t, d in filas:
        if p not in puestas:
            puestas[p] = elegir_palabra(t, puestas.values())
            db.execute("UPDATE bm.usa_productos SET datos = coalesce(datos, '{}'::jsonb) || %s::jsonb WHERE producto = %s",
                       (json.dumps({"palabra": puestas[p]}), p))
    return puestas


def palabras_de_videos(carpeta, principales):
    """{handle: [palabras]} que ya traían los videos ("Comment SHELF"): también sirven por mensaje directo. Fuera las que
    no dicen cuál producto es (LINK, INFO…) y las que son de otro producto."""
    de = {}
    for f in Path(carpeta).glob("*/textos.json"):
        try:
            t = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        w, link = str(t.get("palabra") or "").upper(), str(t.get("link") or "").split("?")[0].rstrip("/")
        if w and "/products/" in link:
            de.setdefault(w, set()).add(link.rsplit("/", 1)[-1])
    out = {}
    for w, hs in de.items():
        if len(hs) == 1 and w not in principales and w.lower() not in VACIAS and w not in ("ME", "YES", "SEND", "WANT", "NEED", "SHOP"):
            out.setdefault(next(iter(hs)), []).append(w)
    return out


def escribir_catalogo(db=None):
    """/medios/catalogo_usa.json: lo lee el asistente de mensajes (Vocero) para contestar con datos REALES."""
    db = db or conectar()
    ps = []
    stock = {}
    from trabajador import escucha_usa
    oido = escucha_usa.leer(db)
    palabras = asignar_palabras(db)
    de_videos = palabras_de_videos(os.environ.get("MEDIOS_DIR", "/medios"), set(palabras.values()))
    try:  # 21-dic (Luis): el de atención sabe el stock y si se puede vender, igual que el panel
        for h, u, e, a in db.execute("SELECT handle, unidades, estado, actualizado FROM bm.stock_usa").fetchall():
            stock[h] = (u, e, a)
    except Exception:
        pass
    for producto, handle, url, titulo, datos in db.execute(
            "SELECT producto, handle, url, titulo, datos FROM bm.usa_productos WHERE handle IS NOT NULL "
            "AND NOT coalesce((datos->>'archivado')::boolean, false) ORDER BY creado").fetchall():
        d = datos if isinstance(datos, dict) else json.loads(datos or "{}")
        u, e, a = stock.get(handle, (None, None, None))
        ps.append({"titulo": titulo, "handle": handle, "palabra": palabras.get(producto) or "",
                   "palabras_video": sorted(de_videos.get(handle) or []), "url": url, "precios": d.get("precios") or {},
                   "beneficios": [{"t": b} for b in d.get("bullets") or []], "entrega": d.get("entrega") or "",
                   "incluye": d.get("incluye_en") or f"1 × {titulo}",
                   "dudas": escucha_usa.dudas(oido.get(producto)),
                   "deseos": [x["en"] for x in (oido.get(producto) or {}).get("deseos") or []][:2],
                   "disponible": not (d.get("agotado") or e == "agotado"), "stock": u,
                   "stock_revisado": a.strftime("%Y-%m-%d %H:%M") if hasattr(a, "strftime") else None})
    carpeta = Path(os.environ.get("MEDIOS_DIR", "/medios"))
    if not carpeta.exists():
        return len(ps)
    tmp = carpeta / "catalogo_usa.json.tmp"
    tmp.write_text(json.dumps({"productos": ps}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(carpeta / "catalogo_usa.json")
    return len(ps)


# ---------- calendario → cola ----------
# Videos revisados a ojo que no deben salir. No se borran: quedan en 'descartado'.
APARTADOS = ["https://www.tiktok.com/@dannikafaith/video/7640517472990285069"]   # 24-dic: promete protección contra microplásticos, dice "Amazon" en pantalla y su tabla es más pequeña


def cargar(db=None):
    """Pasa el calendario del ensayo a bm.usa_videos (una sola vez por video)."""
    from trabajador import ensayo_usa
    db = db or conectar()
    db.execute("UPDATE bm.usa_videos SET estado='descartado' WHERE estado='pendiente' AND video = ANY(%s)", (APARTADOS,))
    cal = ensayo_usa.leer_todo(db).get("__calendarios__") or []
    n = 0
    for i, c in enumerate(cal):
        if not c.get("producto") or not c.get("url"):
            continue
        r = db.execute("INSERT INTO bm.usa_videos (orden, cuenta, producto, video, vende) VALUES (%s,%s,%s,%s,%s) "
                       "ON CONFLICT (video) DO NOTHING RETURNING id",
                       (i, c["cuenta"], c["producto"], c["url"], bool(c.get("vende")))).fetchone()
        n += 1 if r else 0
    return n


def turno(t=None):
    """'AAAA-MM-DD:HH' si ahora es un horario de publicación (dentro de los primeros 45 min), si no None."""
    t = t or ahora_et()
    if t.hour in HORAS_ET and t.minute < 45:
        return f"{t:%Y-%m-%d}:{t.hour:02d}"
    return None


def hay_stock(db, producto):
    """True/False según el proveedor AHORA; None si no se pudo saber (entonces se publica: el vigilante cuida la tienda).
    Si está en 0, el producto queda Agotado (videos fuera del calendario) en el acto."""
    try:
        from trabajador import stock_usa
        return stock_usa.revisar_producto(db, producto)
    except Exception:
        return None


def siguiente(db, cuenta=None):
    """21-dic (Luis): una sola cuenta por red. Los calendarios A y B se juntan en UNA fila (por su orden): no se borra
    ningún video, solo salen uno detrás de otro."""
    return db.execute("SELECT v.id, v.video, v.producto, p.url, p.titulo, p.datos FROM bm.usa_videos v "
                      "JOIN bm.usa_productos p ON p.producto = v.producto AND p.handle IS NOT NULL "
                      "AND NOT coalesce((p.datos->>'archivado')::boolean, false) "
                      "AND NOT coalesce((p.datos->>'agotado')::boolean, false) "  # 21-dic: sin stock no se anuncia
                      "WHERE v.estado = 'pendiente' AND v.igual = 'si' " + (  # 23-dic: solo los que muestran lo que vendemos
                      "AND v.cuenta = %s " if cuenta else "") +
                      "ORDER BY v.orden, v.id LIMIT 1", ((cuenta,) if cuenta else ())).fetchone()


def rehacer_cuenta_vieja(db):
    """21-dic (Luis): los videos que salieron antes del cambio de cuentas (franja vieja 'AAAA-MM-DD:HH:A') se publicaron
    en la cuenta VIEJA. Vuelven a la fila (los primeros) para salir en @hogariva y en la página nueva."""
    return db.execute("UPDATE bm.usa_videos SET estado='pendiente', franja=NULL, publicado=NULL "
                      "WHERE franja ~ '^[0-9-]+:[0-9]{2}:[AB]$' RETURNING id").fetchall()


def publicar(t=None):
    """21-dic (Luis): Zernio solo deja 2 cuentas → 1 Instagram (A) + 1 Facebook (B). En cada horario sale el siguiente
    video de la fila única y se publica en las DOS redes configuradas (4 horarios = 8 publicaciones al día)."""
    from trabajador import avisar, cola
    sys.path.insert(0, str(RAIZ / "contenido"))
    import publicar as pub
    marca = turno(t)
    if not marca:
        # 21-dic: cada 30 min se mira la tienda igual, para que el calendario no muestre productos en borrador
        if dt.datetime.now().minute % 30 < 5:
            try:
                db = conectar()
                cargar(db)
                sincronizar(db)
                escribir_catalogo(db)  # 22-dic: el de atención ve precio, stock y palabra al día
            except Exception:
                pass
            try:
                fechas_en_tienda(conectar())
            except Exception as e:
                print("fechas de videos en la tienda:", str(e)[:200], flush=True)
        return {"nota": "fuera de horario"}
    db = conectar()
    cargar(db)
    if db.execute("SELECT 1 FROM bm.usa_videos WHERE franja=%s", (marca,)).fetchone():
        return {"nota": "nada que hacer"}
    sincronizar(db)  # 21-dic: si Luis archivó un producto, sus videos no salen
    rehacer_cuenta_vieja(db)
    listas, faltan = [], []
    for letra in CUENTAS:
        try:
            ok = pub.cuenta_usa(letra)
        except Exception:
            ok = None
        (listas if ok else faltan).append(letra)
    if faltan:
        from trabajador import semana
        if semana.marcar(db, f"usa_sin_cuenta:{''.join(faltan)}:{marca[:10]}"):
            redes = " y ".join({"A": "Instagram", "B": "Facebook"}[x] for x in faltan)
            avisar.enviar(f"⚠️ {redes} de Estados Unidos no está configurado: ahí no se publica (nunca en una cuenta "
                          "vieja). Conéctalo en Zernio y pon su usuario con claves.sh en "
                          + ", ".join(f"USA_CUENTA_{x}" for x in faltan) + " (ej. instagram:@tuusuario / facebook:@tupagina). "
                          f"Zernio ve ahora: {pub.cuentas_vistas() or 'nada'}.")
    if not listas:
        return {"nota": "sin cuentas configuradas: los videos esperan"}
    try:  # 22-dic (Luis): nuestros videos tienen su espacio; si no hay uno listo, sale uno normal
        from trabajador import propios
        o = propios.publicar(db, marca, "".join(listas), hay_stock, asignar_palabras(db))
    except Exception as e:
        print("videos propios:", str(e)[:200], flush=True)
        o = None
    if o:
        return {"nota": f"video propio «{o['titulo']}» → " + " + ".join({"A": "Instagram", "B": "Facebook"}[x] for x in listas)}
    f = siguiente(db)
    for _ in range(5):  # 21-dic (Luis): nunca anunciar algo que no hay → stock en vivo antes de publicar
        if not f:
            break
        from trabajador import video_igual  # 23-dic: última comprobación, contra la tienda de este momento
        if video_igual.vigente(db, "usa_videos", f[0]) and hay_stock(db, f[2]) is not False:
            break
        f = siguiente(db)
    else:
        f = None  # ninguno pasó las dos comprobaciones
    if not f:  # 23-dic (Luis): mejor un horario vacío que un video de otro producto
        from trabajador import semana
        if semana.marcar(db, f"usa_sin_video_igual:{marca}"):
            avisar.enviar(f"⏸ A las {marca[-2:]}:00 no salió video: no hay ninguno comprobado del producto exacto. La búsqueda sigue.")
        return {"nota": "no hay videos comprobados del producto exacto"}
    vid_id, video, producto, url, titulo, datos = f
    datos = datos if isinstance(datos, dict) else json.loads(datos or "{}")
    cuentas = "".join(listas)
    from trabajador import escucha_usa, promesa_video
    fila = db.execute("SELECT handle FROM bm.usa_productos WHERE producto = %s", (producto,)).fetchone()
    oido = escucha_usa.para_reel(escucha_usa.leer(db).get(producto))  # 21-dic: qué desean, en sus palabras
    cola.encolar(db, "preparar_video", {"video": video, "producto": titulo, "link": url, "usa": True, "cuenta": cuentas,
                                        "palabra": asignar_palabras(db).get(producto) or "",
                                        "portada": oido.get("gancho") or datos.get("cover") or "", "escucha": oido,
                                        # 22-dic: con esto se limpian las promesas del video que no cumplimos
                                        "hechos": promesa_video.hechos_de_tienda(fila[0]) if fila and fila[0] else "",
                                        "inmediato": True},
                 clave=f"usa:reel:{vid_id}:{marca}")
    db.execute("UPDATE bm.usa_videos SET estado='en_cola', franja=%s, publicado=now() WHERE id=%s", (marca, vid_id))
    return {"nota": f"{titulo} → " + " + ".join({"A": "Instagram", "B": "Facebook"}[x] for x in listas)}


def fechas_en_tienda(db, gql=None, tok=None):
    """22-dic (Luis): la página "As seen in our videos" (link del perfil) muestra primero el producto del video más nuevo.
    Escribe en cada producto (metacampo hogariva.ultimo_video) cuándo salió su último video. Solo escribe lo que cambió y
    espera 30 minutos, para que el video ya esté en las redes. Devuelve cuántos actualizó."""
    db.execute("CREATE TABLE IF NOT EXISTS bm.usa_video_tienda (handle text PRIMARY KEY, fecha text NOT NULL)")
    filas = db.execute("SELECT p.handle, to_char(max(v.publicado) AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI') FROM bm.usa_videos v "
                       "JOIN bm.usa_productos p ON p.producto = v.producto LEFT JOIN bm.usa_video_tienda t ON t.handle = p.handle "
                       "WHERE p.handle IS NOT NULL AND v.franja IS NOT NULL AND v.publicado < now() - interval '30 minutes' "
                       "AND coalesce((p.datos->>'archivado')::boolean, false) = false GROUP BY p.handle, t.fecha "
                       "HAVING t.fecha IS DISTINCT FROM to_char(max(v.publicado) AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI')").fetchall()
    if not filas:
        return 0
    if gql is None:
        from trabajador import finanzas
        gql, tok = finanzas.gql, tok or finanzas.token()
    n = 0
    for handle, fecha in filas:
        d = gql(tok, "query($h: String!) { productByIdentifier(identifier: {handle: $h}) { id } }", {"h": handle}) or {}
        pid = ((d.get("data", d) or {}).get("productByIdentifier") or {}).get("id")
        if not pid:
            continue
        r = gql(tok, "mutation($m: [MetafieldsSetInput!]!) { metafieldsSet(metafields: $m) { userErrors { message } } }",
                {"m": [{"ownerId": pid, "namespace": "hogariva", "key": "ultimo_video", "type": "single_line_text_field", "value": fecha}]}) or {}
        if ((r.get("data", r) or {}).get("metafieldsSet") or {"userErrors": [1]}).get("userErrors"):
            continue
        db.execute("INSERT INTO bm.usa_video_tienda (handle, fecha) VALUES (%s,%s) ON CONFLICT (handle) DO UPDATE SET fecha = EXCLUDED.fecha", (handle, fecha))
        n += 1
    return n


def main():
    d = json.loads(os.environ.get("TAREA_DATOS") or "{}")
    modo = d.get("modo") or ("subir" if os.environ.get("TIPO_TAREA") == "usa_subir" else "publicar")
    r = subir() if modo == "subir" else publicar()
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
