"""LA BÚSQUEDA (23-dic, reforma pedida por Luis): producto, video y proveedor son EXACTAMENTE lo mismo, o no entra.

La vieja buscaba un proveedor "parecido" al de TikTok y tomaba su variante más cara; después nadie comparaba los videos.
Ahora, por cada producto de hogar que se vende en TikTok Shop de EE. UU., en el orden de Luis (23-dic):

  1. PROVEEDOR PRIMERO, GRATIS (trabajador/proveedores.py): bodega en EE. UU.; si no hay, China en 7 días o menos. AliExpress es
     el principal y CJ el auxiliar. Tiene que cumplir ya stock, envío y 20 USD de ganancia. Sin eso no se gasta ni un crédito.
  2. Videos: 1 crédito trae los de las afiliadas. Los números de todos se miran gratis; si no quedan 3 que puedan ganar, se
     buscan en otras publicaciones del mismo producto; si ni así, ahí para.
  3. Ganador = nota 70+ (trabajador/nota_video.py), el piso de números y calidad visual 7 o más.
  4. LOS VIDEOS GANADORES ELIGEN LA VARIANTE entre las del proveedor (color, tamaño, niveles) y cada uno pasa un juicio
     estricto parte por parte. Antes de publicarse, dos miradas más contra la página ya hecha (trabajador/video_igual.py).
  5. Las cuentas finales de ESA variante, y otros vendedores de lo mismo quedan de respaldo.
  6. Lo que promete el video, el proveedor lo manda (kits, cantidades).
  7. Con 3 o más videos que pasaron todo, queda VALIDADO: la página se arma con esa variante y sus fotos.

Mientras ACTIVA sea False es un ENSAYO: guarda todo en versiones "x…", que la tienda y la fila no leen, y deja en /medios
las pruebas (foto del proveedor contra cuadros de cada video) para revisarlas a ojo en el panel. Solo IA gratis.
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

ACTIVA = False            # True: lo validado entra solo a la tienda y a la fila
ENSAYOS = 2               # corridas de prueba antes de activarla
META_ENSAYO = 8           # productos validados que bastan en un ensayo
MAX_PRODUCTOS = 120       # mirar un producto es gratis hasta que tiene proveedor; solo ahí empieza a gastar créditos
MAX_CREDITOS = 450        # tope de créditos por corrida
MAX_PIDS = 4              # productos del proveedor que se comparan por cada uno
CREDITOS_MIN = int(os.environ.get("BUSQUEDA_CREDITOS_MIN", "400"))
CANDADO = 771225
PRECIO_MIN = 11.0         # por debajo de esto en TikTok Shop es imposible ganar 20 USD a un precio creíble


# ---------- 1. ¿el proveedor lo tiene? ----------
def en_cj(p, tok, por_imagen=None, por_nombre=None, bajar=None, comparar=None):
    """pids de CJ cuya foto muestra este tipo de producto (igual o probable; la variante exacta se decide después)."""
    import gestor
    import ia
    from trabajador import video_del_producto as vdp
    bajar = bajar or ia.bajar_imagen
    cands = list((por_imagen or gestor.cj_por_imagen)(tok, p["img"]) or []) + list((por_nombre or gestor.cj_por_nombre)(tok, p.get("en") or p["titulo"][:40]) or [])
    vistos = {}
    for c in cands:
        if c.get("img"):
            vistos.setdefault(str(c["pid"]), c)
    cands = list(vistos.values())[:14]
    ref = bajar(p["img"])
    if not ref or not cands:
        return []
    m = (comparar or vdp.mismos)(ref, [bajar(c["img"]) for c in cands], "fotos de productos de un proveedor mayorista")
    return [cands[i] for i, _ in sorted(m.items(), key=lambda x: (x[1] != "igual", -int(cands[x[0]].get("tiendas") or 0)))][:MAX_PIDS]


# ---------- 2. la variante la eligen los videos ----------
PROMPT_CUAL = """The VIDEO frames show one product being used. A supplier sells the numbered variants below (image and name).
Which variant is EXACTLY the item in the video? Same shape and design, same color, same material, same number of tiers/shelves/drawers/parts,
same size class. "Similar" is not enough. Count the parts one by one.
{lista}
Answer ONLY JSON: {{"n": number or null, "motivo": "in Spanish, max 14 words"}}. null if none is exactly it."""


def _mirar(p, b):
    """El modelo que sacó 10 de 10 en el examen del 23-dic va primero; después, los de siempre."""
    import ia
    return ia.ver_json(p, b, max_tokens=500, gemini=list(dict.fromkeys(["gemini-3.1-flash-lite", "gemini-flash-lite-latest", "gemma-4-31b-it"] + ia.GEMINI_VISION)))


def variante_del_video(mp4, variantes, imgs, ver=None):
    """Número (0..) de la variante que sale en el video, o None."""
    from trabajador import video_igual
    import ojos
    hs = video_igual.hojas(mp4) if mp4 else []
    if not hs:
        return None, "no pude ver el video"
    lista = "\n".join(f"{i}. {str(v.get('variantKey') or '')[:80]}" for i, v in enumerate(variantes, 1))
    b = [x for i, h in enumerate(hs, 1) for x in (f"VIDEO frames, sheet {i}:", h)]
    b += [x for i, im in enumerate(imgs, 1) if im for x in (f"Variant {i}:", ojos._jpg(ojos._img(im), 420, 82))]
    try:
        o = (ver or _mirar)(PROMPT_CUAL.format(lista=lista), b)
        n = int(o["n"]) - 1
        return (n, str(o.get("motivo") or "")) if 0 <= n < len(variantes) else (None, "respuesta sin sentido")
    except Exception:
        return None, str((o if isinstance(locals().get("o"), dict) else {}).get("motivo") or "ninguna es exactamente la del video")[:120]


def _unidades(v):
    """Paquetes de 2, 3… no: la tienda vende de a uno y arma Buy 2 y Buy 3."""
    m = re.search(r"(\d+)\s*(pcs|pc|pieces|pack|set of)\b", str(v.get("variantKey") or v.get("variantNameEn") or ""), re.I)
    return int(m.group(1)) if m else 1


def elegir_con_videos(ops, ganadores, p, tok, bajar, mp4_de, cerrar, ver=None, minimo=3):
    """El primer proveedor (en el orden de Luis) que tiene EXACTAMENTE lo que muestran al menos `minimo` videos ganadores y cuyas
    cuentas cierran con esa variante. Si le quedan menos de la mitad de los videos, se mira también el siguiente.
    ({"op", "variante", "pv", "videos"}, motivo)."""
    mejor, porque = None, "ningún proveedor tiene exactamente el de los videos"
    for op in ops:
        vs = op["vs"]
        imgs = [bajar(v["variantImage"]) for v in vs]
        votos = {}
        for i, v in enumerate(ganadores):
            if len(ganadores) - i + max([len(x) for x in votos.values()] + [0]) < minimo:
                break  # ya no alcanza: no gastar más IA en este proveedor
            n, motivo = variante_del_video(mp4_de(v["url"]), vs, imgs, ver)
            if n is None:
                v["otra"] = motivo
            else:
                votos.setdefault(n, []).append(v)
        for n, suyos in sorted(votos.items(), key=lambda x: (-len(x[1]), _unidades(vs[x[0]]))):
            if len(suyos) < minimo or (mejor and len(suyos) <= len(mejor["videos"])):
                break
            pv, motivo = cerrar(op, vs[n])
            if pv:
                mejor = {"op": op, "variante": vs[n], "pv": pv, "videos": suyos}
                break
            porque = f"el producto exacto está en el proveedor, pero {motivo}"
        if mejor and 2 * len(mejor["videos"]) >= len(ganadores):
            break
    return mejor, "" if mejor else porque


def variante_de_foto(foto, vs, imgs, ver=None):
    """Índice de la variante de otro vendedor que es exactamente la de la foto, o None."""
    import ojos
    lista = "\n".join(f"{i}. {str(v.get('variantKey') or '')[:80]}" for i, v in enumerate(vs, 1))
    b = ["Photo of the exact item (treat it as the VIDEO frames):", ojos._jpg(ojos._img(foto), 600, 85)]
    b += [x for i, im in enumerate(imgs, 1) if im for x in (f"Variant {i}:", ojos._jpg(ojos._img(im), 420, 82))]
    try:
        n = int((ver or _mirar)(PROMPT_CUAL.format(lista=lista), b)["n"]) - 1
        return n if 0 <= n < len(vs) else None
    except Exception:
        return None


def buscar_respaldos(e, ops, bajar, cerrar, ver=None, maximo=2):
    """Otros vendedores de la MISMA variante, con sus cuentas ya hechas: si el elegido se agota, se pasa a otro solo."""
    foto, out = bajar(e["pv"]["img"]), []
    for op in ops:
        if len(out) >= maximo:
            break
        if op["pid"] == e["op"]["pid"] or not foto:
            continue
        n = variante_de_foto(foto, op["vs"], [bajar(v["variantImage"]) for v in op["vs"]], ver)
        pv = cerrar(op, op["vs"][n])[0] if n is not None else None
        if pv:
            out.append({k: x for k, x in pv.items() if k not in ("ok", "respaldos", "coherente_ok")})
    return out


# ---------- 3. más videos del mismo producto ----------
def mas_publicaciones(p, buscar=None, mismos=None, bajar=None, maximo=2):
    """Otras publicaciones de TikTok Shop del MISMO producto (otra tienda, mismas fotos): 1 crédito la búsqueda."""
    import ia
    from trabajador import video_del_producto as vdp
    bajar = bajar or ia.bajar_imagen
    xs = [x for x in (buscar or vdp.shop_buscar)(p.get("en") or p["titulo"][:50], "US") if x["id"] != str(p.get("id"))][:16]
    m = (mismos or vdp.mismos)(bajar(p["img"]), [bajar(x["img"]) for x in xs], "fotos de productos de TikTok Shop") if xs else {}
    return sorted([xs[i] for i, t in m.items() if t == "igual"], key=lambda x: -(x.get("vendidos") or 0))[:maximo]


# ---------- 4. pruebas para revisar a ojo ----------
def guardar_prueba(version, producto, i, mp4, medios=None):
    """Cuadros del video en /medios/busqueda/… (se ven en el panel al lado de la foto del proveedor)."""
    from trabajador import video_igual
    hs = video_igual.hojas(mp4)
    if not hs:
        return ""
    slug = re.sub(r"[^a-z0-9]+", "-", producto.lower())[:40]
    nombre = f"busqueda/{version}/{slug}-{i}.jpg"
    f = Path(medios or os.environ.get("MEDIOS_DIR", "/medios")) / nombre
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(hs[0])
    return nombre


# ---------- un producto de punta a punta ----------
def probar(p, tok, version="x", f=None):
    """f: funciones de repuesto para las pruebas."""
    import ia
    import radar
    from trabajador import ensayo_usa as eu, escucha_usa, nota_video as nv, proveedores, simulacro, video_del_producto as vdp, video_igual
    f = {"opciones": None, "medir": eu.medir_videos, "bajar": ia.bajar_imagen, "mp4": simulacro._mp4, "ver": None, "cerrar": None, "mas": mas_publicaciones,
         "videos_de": vdp.shop_videos, "promesas": eu.revisar_promesas, "prueba": guardar_prueba, "juzgar": video_igual.juzgar, **(f or {})}
    ops_de = f["opciones"] or (lambda p: proveedores.opciones(p, tok, en_cj, radar.cj_get, radar.cj_post))
    cerrar_v = f["cerrar"] or (lambda o, v: proveedores.cerrar(o, v, p, tok, radar.cj_get, radar.cj_post))
    t0 = time.time()
    r = {"producto": p["nombre"], "titulo": p["titulo"], "region": "US", "vendidos": p.get("vendidos") or 0, "url": p["url"], "img": p["img"],
         "precio": p.get("precio"), "videos_total": 0, "sirven": 0, "venden": 0, "ganadores": 0, "valido": False, "videos": [], "motivos": {},
         "proveedor": {"ok": False, "motivo": "sin revisar"}, "pasos": []}

    def fin(motivo, paso):
        r["motivo"], r["paso"], r["minutos"] = motivo, paso, round((time.time() - t0) / 60, 1)
        simulacro.MP4S.clear()
        return r
    ops, por_que = ops_de(p)
    if not ops:
        r["proveedor"]["motivo"] = por_que
        return fin("sin proveedor: " + por_que, "proveedor")
    o = ops[0]
    r["pasos"].append(f"{len(ops)} proveedor(es) que cumplen; primero {o['fuente']} {'🇺🇸' if o['origen'] == 'US' else '🇨🇳'} ({o['dias']} días)")
    vids, voces = f["medir"](p, r, minimo=nv.MIN_GANADORES, portada=False)
    if sum(1 for v in vids if v.get("ganador")) < nv.MIN_GANADORES:  # antes de rendirse: el mismo producto en otras tiendas
        vistos, otros = {v["url"] for v in vids}, []
        for x in f["mas"](p):
            nuevos = [v for v in f["videos_de"](x["url"], "US") if v["url"] not in vistos]
            vistos |= {v["url"] for v in nuevos}
            otros += nuevos
        if otros:  # los que se quedaron a medias por falta de compañía vuelven a contar, junto con los nuevos
            medias = [v for v in vids if v.get("motivo") and v["motivo"].startswith(eu.A_MEDIAS)]
            vids = [v for v in vids if v not in medias]
            a, b = f["medir"](p, r, vids=medias + otros, minimo=nv.MIN_GANADORES - sum(1 for v in vids if v.get("ganador")), portada=False)
            vids, voces = vids + a, voces + b
    con_nota = [v for v in vids if v.get("ganador")]
    r["pasos"].append(f"{len(vids)} videos, {len(con_nota)} ganadores")

    def cerrar(motivo, paso):
        ganan = [v for v in vids if v.get("ganador")]
        r["ganadores"] = len(ganan)
        r["valido"] = not motivo and len(ganan) >= nv.MIN_GANADORES
        r["sirven"] = len(ganan) if r["valido"] else 0
        r["venden"] = sum(1 for v in ganan if v.get("vende")) if r["valido"] else 0
        for v in vids:
            if v.get("motivo"):
                k = re.sub(r"\(.*?\)|\d+", "", v["motivo"].split(":")[0]).strip()
                r["motivos"][k] = r["motivos"].get(k, 0) + 1
        r["videos"] = [{"url": v["url"], "vistas": v["play_count"], "autor": (v.get("author") or {}).get("unique_id"),
                        "texto": str(v.get("title") or "")[:100], "idioma": v.get("idioma"), "motivo": v.get("motivo"), "ganador": bool(v.get("ganador")),
                        "nota": (v.get("medidas") or {}).get("nota"), "medidas": v.get("medidas"), "vende": v.get("vende"), "promete": v.get("promete"),
                        "igual": v.get("igual"), "por_que": v.get("por_que"), "prueba": v.get("prueba"),
                        "pide": (v.get("comentarios") or {}).get("pide"), "leidos": (v.get("comentarios") or {}).get("leidos")} for v in vids]
        return fin(motivo or ("" if r["valido"] else f"solo {len(ganan)} video(s) del producto exacto; hacen falta {nv.MIN_GANADORES}"), paso)
    if len(con_nota) < nv.MIN_GANADORES:
        return cerrar(f"solo {len(con_nota)} video(s) con nota de ganador; hacen falta {nv.MIN_GANADORES}", "videos")
    con_nota.sort(key=lambda v: -(v["medidas"].get("nota") or 0))
    e, motivo = elegir_con_videos(ops, con_nota[:10], p, tok, f["bajar"], f["mp4"], cerrar_v, f["ver"], nv.MIN_GANADORES)
    if not e:
        r["proveedor"]["motivo"] = motivo
        return cerrar(motivo, "cuentas" if "está en el proveedor" in motivo else "variante")
    pv = r["proveedor"] = e["pv"]
    r["pasos"].append(f"variante de los videos: {pv['variante'][:60]}")
    foto = [f["bajar"](pv["img"])]
    votaron = {v["url"] for v in e["videos"]}
    for i, v in enumerate(con_nota, 1):
        if v["url"] in votaron:  # 1.ª mirada: entre todas las variantes eligió esta. 2.ª: el juicio estricto, parte por parte
            v["igual"], v["por_que"] = f["juzgar"](f["mp4"](v["url"]), foto, p.get("en") or p["titulo"][:80], pv["variante"], f["ver"], 1)
        else:
            v["igual"], v["por_que"] = "no", v.get("otra") or "muestra otra variante u otro modelo"
        try:
            v["prueba"] = f["prueba"](version, p["nombre"], i, f["mp4"](v["url"]))
        except Exception:
            v["prueba"] = ""
        if v["igual"] != "si":
            v["ganador"] = False
            v["motivo"] = ("no es exactamente lo que manda el proveedor: " if v["igual"] else "no se pudo comprobar que sea el mismo: ") + v["por_que"]
    r["pasos"].append(f"{sum(1 for v in con_nota if v['igual'] == 'si')} videos del producto exacto")
    if sum(1 for v in con_nota if v["igual"] == "si") >= nv.MIN_GANADORES:
        pv["respaldos"] = buscar_respaldos(e, ops, f["bajar"], cerrar_v, f["ver"])
        r["pasos"].append(f"{len(pv['respaldos'])} proveedor(es) de respaldo")
    f["promesas"](p, r, vids)
    r["voces"] = escucha_usa.limpiar(voces)[:400]
    malo = escucha_usa.riesgo(voces)
    return cerrar(malo or "", "riesgo" if malo else "final")


# ---------- la corrida ----------
CONSULTAS_MAS = ["storage rack", "shoe rack", "over the door organizer", "under sink organizer", "laundry basket", "spice rack", "drying rack", "shower caddy",
                 "storage bins", "vegetable chopper", "dish rack", "wall shelf", "trash can", "pet bed", "entryway bench", "garden tools"]


def productos(ya):
    """Los más vendidos de TikTok Shop EE. UU. Si una tanda de búsquedas ya se vio casi toda, la otra (16 créditos por tanda)."""
    from trabajador import ensayo_usa as eu
    out = []
    for qs in (eu.CONSULTAS, CONSULTAS_MAS):
        out += [p for p in eu.productos(ya, qs, MAX_PRODUCTOS) if p["id"] not in {x["id"] for x in out}]
        if len(out) >= MAX_PRODUCTOS // 2:
            break
    vistos = set()
    for p in out:  # dos publicaciones con el mismo nombre se guardan aparte
        while p["nombre"].lower() in vistos:
            p["nombre"] += " bis"
        vistos.add(p["nombre"].lower())
    return sorted(out, key=lambda p: -p["vendidos"])


def _version(db):
    r = db.execute("SELECT version FROM bm.ensayo_shop WHERE version LIKE 'x20%%b' AND clave='__productos__' ORDER BY creado DESC LIMIT 1").fetchone()
    return r[0] if r else None


def terminada(db, v):
    return bool(db.execute("SELECT 1 FROM bm.ensayo_shop WHERE version=%s AND clave='__fin__'", (v,)).fetchone())


def pendiente(db):
    """(versión a seguir o nueva, None) si hay que correr; (None, motivo) si no."""
    v = _version(db)
    if v and not terminada(db, v):
        return v, None
    n = db.execute("SELECT count(DISTINCT version) FROM bm.ensayo_shop WHERE version LIKE 'x20%%b' AND clave='__fin__'").fetchone()[0]
    if not ACTIVA and n >= ENSAYOS:
        return None, f"los {ENSAYOS} ensayos terminaron: esperan revisión"
    return f"x{dt.datetime.now(dt.timezone.utc):%Y%m%d%H%M%S}b", None  # b: proveedor primero (las del 23-dic en la mañana, solo con CJ, no cuentan)


def correr(db, version, buscar=None, tok=None, probar_fn=None, enviar=None):
    from trabajador import ensayo_usa as eu, video_del_producto as vdp
    if enviar is None:
        from trabajador import avisar
        enviar = avisar.enviar
    eu.VERSION = version
    eu._EN_CORRIDA[0] = True
    datos = eu.leer_version(db, version)
    if "__productos__" in datos:
        ps = datos["__productos__"]
    else:
        ya = {str(p.get("id")) for (d,) in db.execute("SELECT datos FROM bm.ensayo_shop WHERE version LIKE 'x20%%b' AND clave='__productos__'").fetchall()
              for p in (d if isinstance(d, list) else json.loads(d))}
        ps = [p for p in (buscar or productos)(ya) if not p.get("precio") or p["precio"] >= PRECIO_MIN][:MAX_PRODUCTOS]
        if not ps:
            return {"nota": "ScrapeCreators no devolvió productos"}
        eu.guardar(db, "__productos__", -1, ps)
        enviar(f"🧪 Empecé una búsqueda {'nueva' if ACTIVA else 'de ENSAYO (no publica nada)'}: {len(ps)} productos de TikTok Shop. "
               "Producto, video y proveedor tienen que ser exactamente lo mismo.")
    if tok is None:
        import radar
        tok = radar.cj_token()
    validos = sum(1 for k, x in datos.items() if not k.startswith("__") and x.get("valido"))
    for i, p in enumerate(ps):
        if p["nombre"] in datos:
            continue
        quedan = vdp.DETALLE.get("créditos que quedan")
        if validos >= META_ENSAYO or (quedan is not None and quedan < CREDITOS_MIN) or vdp.DETALLE.get("créditos usados", 0) >= MAX_CREDITOS:
            break
        try:
            r = (probar_fn or probar)(p, tok, version)
        except Exception as e:
            r = {"producto": p["nombre"], "titulo": p["titulo"], "error": str(e)[:200], "sirven": 0, "venden": 0, "valido": False,
                 "motivo": "error: " + str(e)[:120], "paso": "error", "videos": [], "proveedor": {"ok": False, "motivo": "error"}}
        eu.guardar(db, p["nombre"], i, r)
        validos += bool(r.get("valido"))
        if r.get("valido"):
            pv = r.get("proveedor") or {}
            entro = activar(db, version, p["nombre"])[0] if ACTIVA else False
            enviar(f"✅ Producto validado: {p['titulo'][:70]}\n{r.get('sirven')} videos del producto exacto · se vende a ${pv.get('venta')} · ganas ${pv.get('ganancia')}\n"
                   + ("Ya entra a la tienda y a la fila." if entro else "Míralo en el panel (Búsqueda de productos) y toca Aprobar para que entre a la tienda y a la fila."))
        print(f"· {p['nombre']}: {'VALIDADO' if r.get('valido') else r.get('motivo')} · {r.get('minutos')} min · créditos {quedan}", flush=True)
    datos = {k: v for k, v in eu.leer_version(db, version).items() if not k.startswith("__")}
    fin = {"validos": validos, "vistos": len(datos), "creditos": vdp.DETALLE.get("créditos que quedan"), "usados": vdp.DETALLE.get("créditos usados")}
    eu.guardar(db, "__fin__", 9999, fin)
    enviar(resumen(datos, fin))
    return {"nota": f"{validos} validados de {len(datos)}", **fin}


# ---------- activar un producto ----------
def activar(db, version, producto):
    """Pasa UN producto validado a la tienda y a la fila, sin esperar a que termine la búsqueda (23-dic, Luis: "hoy todo
    enseguida"). Lo copia, con el calendario de sus videos exactos, a una versión "ux…", que es lo que leen usa.subir y
    usa.cargar. (True, nombre) o (False, motivo). Tocar dos veces el botón no lo duplica."""
    from trabajador import ensayo_usa as eu, usa
    db.execute(usa.SQL)
    x = eu.leer_version(db, version).get(producto)
    if not isinstance(x, dict) or producto.startswith("__"):
        return False, "ese producto ya no está en la búsqueda"
    if x.get("activado"):
        return True, x["activado"]
    if not x.get("valido") or not (x.get("proveedor") or {}).get("ok"):
        return False, "ese producto no pasó las pruebas"
    exactos = [v for v in x.get("videos") or [] if v.get("ganador") and v.get("igual") == "si"]
    if len(exactos) < 3:
        return False, "no tiene 3 videos del producto exacto"
    # un nombre que nadie haya usado: el de un producto viejo (u otra variante) no puede heredar su página ni sus videos
    usados = {str(n).lower() for (n,) in db.execute("SELECT producto FROM bm.usa_productos UNION SELECT producto FROM bm.usa_alias UNION "
                                                    "SELECT producto FROM bm.usa_videos UNION SELECT clave FROM bm.ensayo_shop WHERE version LIKE 'u%%'").fetchall()}
    nombre, n = producto, 2
    while nombre.lower() in usados:
        nombre, n = f"{producto} {n}", n + 1
    y = {**x, "producto": nombre, "videos": exactos, "sirven": len(exactos), "ganadores": len(exactos),
         "venden": sum(1 for v in exactos if v.get("vende"))}
    destino = f"ux{version[1:]}-{re.sub(r'[^a-z0-9]+', '-', nombre.lower())[:40]}"
    with db.transaction():
        for i, (clave, d) in enumerate(((nombre, y), ("__calendario__", eu.calendario([y])))):
            db.execute("INSERT INTO bm.ensayo_shop (version, clave, orden, datos) VALUES (%s,%s,%s,%s)",
                       (destino, clave, i, json.dumps(d, ensure_ascii=False, default=str)))
        # un video exacto que estaba en la fila con el producto equivocado pasa al correcto (los ya publicados no se repiten)
        db.execute("UPDATE bm.usa_videos SET producto = %s, estado = 'pendiente', franja = NULL, igual = NULL, igual_firma = NULL, igual_motivo = NULL "
                   "WHERE publicado IS NULL AND video = ANY(%s)", (nombre, [q["url"] for q in exactos]))
        db.execute("UPDATE bm.ensayo_shop SET datos = %s WHERE version = %s AND clave = %s",
                   (json.dumps({**x, "activado": nombre}, ensure_ascii=False, default=str), version, producto))
    try:  # que suba ya, sin esperar la vuelta de cada hora
        from trabajador import cola
        cola.encolar(db, "usa_subir", {"modo": "subir"}, clave=f"usa_subir:{destino}")
    except Exception as err:
        print("usa_subir:", str(err)[:160], flush=True)
    return True, nombre


PASOS = {"proveedor": "sin proveedor que cumpla (gratis, sin gastar créditos)", "videos": "sin 3 videos ganadores", "variante": "ningún proveedor tiene el mismo modelo o color", "cuentas": "no dan las cuentas (stock, envío o precio)",
         "riesgo": "las compradoras dicen que se daña", "final": "no quedaron 3 videos exactos", "error": "error"}


def resumen(datos, fin):
    vs = [x for x in datos.values() if x.get("valido")]
    l = [f"{'🎯 Búsqueda' if ACTIVA else '🧪 Ensayo de la búsqueda'} terminada: {fin['validos']} validados de {fin['vistos']} productos."]
    for x in sorted(vs, key=lambda x: -x["sirven"]):
        pv = x["proveedor"]
        l.append(f"✅ {x['titulo'][:55]}: {x['sirven']} videos exactos · {pv['variante'][:40]} · se vende a ${pv['venta']:.2f} y ganas ${pv['ganancia']:.2f}")
    m = {}
    for x in datos.values():
        if not x.get("valido"):
            m[x.get("paso") or "error"] = m.get(x.get("paso") or "error", 0) + 1
    if m:
        l.append("Descartados: " + " · ".join(f"{PASOS.get(k, k)}: {n}" for k, n in sorted(m.items(), key=lambda z: -z[1])))
    if fin.get("creditos") is not None:
        l.append(f"Créditos usados: {fin.get('usados')} · quedan {fin['creditos']}")
    if not ACTIVA:
        l.append("No publiqué nada. Las pruebas, foto contra video, están en el panel: Búsqueda de productos.")
    return "\n".join(l)


def pagina(db, medios_url=None, activar_url=""):
    """Panel: cada producto con la foto del proveedor al lado de los cuadros de sus videos."""
    from trabajador import ensayo_usa as eu
    e, v = eu._e, _version(db)
    if not v:
        return ""
    url = (medios_url if medios_url is not None else os.environ.get("MEDIOS_URL", "")).rstrip("/")
    d = eu.leer_version(db, v)
    fin = d.get("__fin__")
    xs = [x for k, x in d.items() if not k.startswith("__")]
    orden = list(PASOS)
    xs.sort(key=lambda x: (not x.get("valido"), -orden.index(x["paso"]) if x.get("paso") in orden else 9))
    out = [f"<h2>{'🎯 Búsqueda' if ACTIVA else '🧪 Ensayo de la búsqueda nueva (no publica nada)'}</h2><p>{'Terminada' if fin else 'En curso'} · "
           f"{sum(1 for x in xs if x.get('valido'))} validados de {len(xs)} revisados, de {len(d.get('__productos__') or [])}.</p>"]
    for x in xs:
        pv = x.get("proveedor") or {}
        cab = (f"<div class=c><h3>{'✅' if x.get('valido') else '❌'} {e(x.get('titulo', x['producto'])[:90])}</h3>"
               f"<p><b>{'VALIDADO: ' + str(x['sirven']) + ' videos del producto exacto' if x.get('valido') else e(x.get('motivo'))}</b></p>")
        if pv.get("ok"):
            cab += (f"<p>Proveedor: {e(pv['variante'])} · {pv['stock']:,} unidades · {'🇺🇸 bodega EE. UU.' if pv['origen'] == 'US' else '🇨🇳 China'} · costo ${pv['costo']} + envío ${pv['envio']}"
                    f" + impuestos ${pv.get('arancel') or 0} · se vende a <b>${pv['venta']}</b> (TikTok Shop: ${e(x.get('precio'))}) · ganas <b>${pv['ganancia']}</b></p>")
        if x.get("activado"):
            cab += "<p>🟢 <b>Aprobado</b>: ya va para la tienda y la fila.</p>"
        elif x.get("valido") and activar_url:
            cab += (f"<form method=post action='{e(activar_url)}' onsubmit=\"this.querySelector('button').disabled=true\"><input type=hidden name=version value='{e(v)}'>"
                    f"<input type=hidden name=producto value='{e(x['producto'])}'><button style='background:#1d7a46;color:#fff;border:0;border-radius:10px;padding:12px 22px;"
                    "font-size:16px'>Aprobar: a la tienda y a la fila</button></form>")
        fotos = ""
        if any(y.get("prueba") for y in x.get("videos") or []):
            fotos = f"<div class=g><figure><img src='{e(pv.get('img'))}'><figcaption>LO QUE MANDA EL PROVEEDOR</figcaption></figure>" + "".join(
                f"<figure><img src='{url}/{e(y['prueba'])}'><figcaption>{'✅' if y.get('igual') == 'si' else '⛔'} nota {y.get('nota')} · {e(y.get('por_que'))} "
                f"<a href='{e(y['url'])}' target=_blank>ver</a></figcaption></figure>" for y in x["videos"] if y.get("prueba")) + "</div>"
        out.append(cab + fotos + f"<p style=color:#777>{e(' → '.join(x.get('pasos') or []))}</p></div>")
    return ("<style>.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:10px}figure{margin:0}.g img{width:100%;height:250px;object-fit:contain;"
            "background:#f3f3f3;border-radius:8px}figcaption{font-size:12px;margin-top:4px}</style>" + "".join(out))


def fondo():
    import ia
    if "busqueda_exacta_solo_gratis" not in ia._SIN_SALDO:
        ia._SIN_SALDO.append("busqueda_exacta_solo_gratis")
    ia.AGUANTE[0] = 70  # trabajo largo: espera el cupo por minuto en vez de rendirse
    from trabajador import ensayo_usa as eu
    db = eu.conectar()
    if not db.execute("SELECT pg_try_advisory_lock(%s)", (CANDADO,)).fetchone()[0]:
        return
    v, motivo = pendiente(db)
    print(correr(db, v) if v else motivo, flush=True)


def lanzar():
    """Cada 30 min: arranca aparte si falta un ensayo (o sigue el que un reinicio dejó a medias)."""
    from trabajador import ensayo_usa as eu
    db = eu.conectar()
    v, motivo = pendiente(db)
    if not v:
        return {"nota": motivo}
    if not db.execute("SELECT pg_try_advisory_lock(%s)", (CANDADO,)).fetchone()[0]:
        return {"nota": "ya está corriendo aparte"}
    db.execute("SELECT pg_advisory_unlock(%s)", (CANDADO,))
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--fondo"], cwd=str(RAIZ), stdout=open("/tmp/busqueda_exacta.log", "a"),
                     stderr=subprocess.STDOUT, start_new_session=True)
    return {"nota": f"búsqueda {v} lanzada aparte"}


if __name__ == "__main__":
    if "--fondo" in sys.argv:
        fondo()
    else:
        json.dump(lanzar(), open("resultado.json", "w"), ensure_ascii=False, default=str)
