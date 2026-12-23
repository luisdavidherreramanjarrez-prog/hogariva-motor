"""Supervisor de catálogo (21-dic, Luis: "que no vuelva a pasar… necesitamos buenos supervisores en varios campos").

Una vez al día revisa TODOS los productos activos de EE. UU. en Shopify, como los vería una clienta desconfiada:
  1. FOTOS: ¿todas muestran el mismo producto, de a una unidad? (sin collages de otros productos ni "x3 / 3PCS")
  2. PRODUCTO: ¿lo que manda el proveedor es lo que promete la página? (no un repuesto, recambio o accesorio)
  3. PROMESAS: ¿la entrega dice la verdad (bodega EE. UU. o internacional)? ¿los precios tachados son reales?
     ¿el Buy 2 ahorra lo que dice?
  4. REPETIDOS: ¿hay dos productos con la misma foto principal?
21-dic (Luis: "que sea proactivo"): lo que puede ARREGLA solo y avisa qué hizo: quita las fotos malas (nunca la
principal; siempre quedan 2 o más) y, si el proveedor no manda lo prometido, busca otro del mismo producto
(trabajador/reemplazo.py). Lo que no puede arreglar lo anota (bm.supervision) y avisa UNA vez, con qué hacer. El panel muestra los abiertos. Cuando un problema ya no aparece, queda resuelto solo.
Costo: IA gratis (Gemini/Groq/OpenRouter); Claude queda bloqueado en este proceso.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

MAX_REEMPLAZOS = 2

SQL = """CREATE TABLE IF NOT EXISTS bm.supervision (
  clave text PRIMARY KEY, area text NOT NULL, objeto text NOT NULL, url text, problema text NOT NULL,
  detalle text, primera timestamptz NOT NULL DEFAULT now(), ultima timestamptz NOT NULL DEFAULT now(),
  resuelto timestamptz)"""

CONSULTA = """query($c: String) {
  products(first: 50, after: $c, query: "status:active") {
    nodes { id handle title descriptionHtml onlineStoreUrl
      media(first: 10) { nodes { id ... on MediaImage { image { url } } } }
      variants(first: 5) { nodes { title price compareAtPrice } }
      metafields(first: 50, namespace: "hogariva") { nodes { key value } } }
    pageInfo { hasNextPage endCursor } } }"""


def productos(gql, tok):
    out, cur = [], None
    for _ in range(20):
        d = gql(tok, CONSULTA, {"c": cur})
        d = d.get("data", d)
        for n in d["products"]["nodes"]:
            mf = {m["key"]: m["value"] for m in (n.get("metafields") or {}).get("nodes") or []}
            if mf.get("mercado") != "US":
                continue
            out.append({"id": n["id"], "handle": n["handle"], "titulo": n["title"], "html": n.get("descriptionHtml") or "",
                        "url": n.get("onlineStoreUrl") or f"https://hogariva.shop/products/{n['handle']}",
                        "fotos": [((m or {}).get("image") or {}).get("url") for m in (n.get("media") or {}).get("nodes") or []
                                  if ((m or {}).get("image") or {}).get("url")],
                        "media": {((m or {}).get("image") or {}).get("url"): (m or {}).get("id")
                                  for m in (n.get("media") or {}).get("nodes") or [] if ((m or {}).get("image") or {}).get("url")},
                        "variantes": [(v["title"], v["price"], v.get("compareAtPrice"))
                                      for v in (n.get("variants") or {}).get("nodes") or []], "mf": mf})
        if not d["products"]["pageInfo"]["hasNextPage"]:
            break
        cur = d["products"]["pageInfo"]["endCursor"]
    return out


def revisar(p, coh=None):
    """[(area, problema, detalle)] de un producto."""
    if coh is None:
        from trabajador import coherencia as coh
    probs = []
    # 1. fotos; 21-dic: la referencia es la foto del producto de los VIDEOS (si la hay): así se detecta una página
    # entera con fotos de otra cosa (el trapeador tenía todas sus fotos de un engranaje). También las repetidas.
    ref = p.get("ref")
    if len(p["fotos"]) > 1 or ref:
        unicas = coh.sin_repetidas(p["fotos"]) if hasattr(coh, "sin_repetidas") else p["fotos"]
        repetidas = [(u, "foto repetida") for u in p["fotos"] if u not in unicas]
        _, malas = coh.revisar_fotos(unicas if ref else unicas[1:], ref or p["fotos"][0], p["titulo"])
        malas = repetidas + list(malas)
        malas = [(u, pq) for u, pq in malas if "no respondió" not in pq and "no se pudo" not in pq]
        if malas:
            p["_malas"] = [u for u, _ in malas]
            n = [p["fotos"].index(u) + 1 for u, _ in malas]
            probs.append(("fotos", f"{len(malas)} foto(s) no muestran solo este producto (foto {', '.join(map(str, n))})",
                          "; ".join(pq for _, pq in malas)[:300]))
    # 2. producto vs proveedor
    prov = coh.proveedor_desde_metacampos(p["mf"])
    if ref and p["fotos"] and len(p.get("_malas") or []) >= len(p["fotos"]):
        p["toda_mal"] = True
        probs.append(("proveedor", "NINGUNA foto de la página muestra el producto de los videos", "toda la página es de otra cosa"))
    elif prov:
        r = coh.revisar_producto(p["titulo"], coh.resumen_promesa(p["titulo"], p["html"]), prov)
        if r["coherente"] is False:
            probs.append(("proveedor", "lo que manda el proveedor no es lo que promete la página", r["motivo"]))
    # 2b. 21-dic (Luis: "cosas verídicas"): los números del título tienen que ser los que se ven
    if hasattr(coh, "revisar_titulo") and p["fotos"]:
        t = coh.revisar_titulo(p["titulo"], prov or "",
                               [coh._imagen(u) for u in p["fotos"][:3]])
        if t["ok"] is False and t["titulo"] and t["titulo"] != p["titulo"]:
            p["_titulo"] = t["titulo"]
            probs.append(("titulo", f"el título no dice la verdad ({t['motivo'] or 'número que no coincide'})", t["titulo"]))
    # 2c. 21-dic: cada promesa de la descripción tiene que tener respaldo
    if hasattr(coh, "revisar_bullets") and p["fotos"] and coh.bullets_de(p["html"]):
        medida = p["mf"].get("medidas") or ""  # 22-dic: comprobada con la foto de medidas del proveedor (la IA no la ve)
        b = coh.revisar_bullets(p.get("_titulo") or p["titulo"], coh.bullets_de(p["html"]),
                                (f"VERIFIED size: {medida}. " if medida else "") + (prov or ""),
                                [coh._imagen(u) for u in p["fotos"][:3]])
        if medida and b["ok"] is False and b["bullets"]:
            b = {**b, "bullets": coh.con_medida(b["bullets"], medida)}
        if b["ok"] is False and b["bullets"]:
            p["_bullets"] = b["bullets"]
            probs.append(("textos", f"la descripción promete cosas sin respaldo ({b['motivo'] or 'revisado'})", "; ".join(b["bullets"])))
    # 3. promesas
    for pr in coh.promesas(p["html"], p["mf"].get("origen_envio"), p["variantes"]):
        probs.append(("promesas", pr, ""))
    return probs


def repetidos(ps, huella=None, parecidas=None):
    if huella is None or parecidas is None:
        from trabajador import usa
        huella, parecidas = huella or usa.huella, parecidas or usa.parecidas
    hs = [(p, huella(p["fotos"][0]) if p["fotos"] else None) for p in ps]
    out = []
    for i, (a, ha) in enumerate(hs):
        for b, hb in hs[i + 1:]:
            if parecidas(ha, hb):
                out.append((a, b))
    return out


def referencias(db):
    """{handle: foto del producto de TikTok} (lo que muestran los videos)."""
    out = {}
    try:
        from trabajador import ensayo_usa
        todo = ensayo_usa.leer_todo(db)
        for producto, handle, datos in db.execute("SELECT producto, handle, datos FROM bm.usa_productos "
                                                  "WHERE handle IS NOT NULL").fetchall():
            d = datos if isinstance(datos, dict) else json.loads(datos or "{}")
            img = d.get("ref_img") or (todo.get(producto) or {}).get("img")
            if img:
                out[handle] = img
    except Exception:
        pass
    return out


MIN_FOTOS_PAGINA = 4


def completar_fotos(gql, tok, p, coh=None, candidatas=None):
    """21-dic (Luis: "por qué solo dos imágenes si el proveedor muestra varias"): si la página tiene menos de 4 fotos,
    trae más del proveedor, SOLO del modelo exacto (misma revisión de siempre) y sin repetir. Devuelve cuántas agregó."""
    faltan = MIN_FOTOS_PAGINA - len(p["fotos"])
    if faltan <= 0 or not p["fotos"]:
        return 0
    if coh is None:
        from trabajador import coherencia as coh
    mf = p.get("mf") or {}
    if candidatas is None:
        from trabajador import usa
        ae = mf.get("ae_pid")
        pv = {"fuente": "AliExpress" if ae else "CJ", "pid": ae or mf.get("cj_pid")}
        candidatas = usa.fotos(pv, None) if pv["pid"] else []
    nuevas = [u for u in candidatas if u and u not in p["fotos"]]
    if not nuevas:
        return 0
    buenas, _ = coh.revisar_fotos(nuevas, p.get("ref") or p["fotos"][0], p["titulo"], modelo=mf.get("variante") or "")
    if hasattr(coh, "sin_repetidas"):
        buenas = [u for u in coh.sin_repetidas(list(p["fotos"]) + list(buenas)) if u not in p["fotos"]]
    buenas = buenas[:max(faltan, 8 - len(p["fotos"]))]
    if not buenas:
        return 0
    r = gql(tok, "mutation($p: ProductUpdateInput!, $m: [CreateMediaInput!]) { productUpdate(product: $p, media: $m) "
                 "{ userErrors { message } } }",
            {"p": {"id": p["id"]}, "m": [{"mediaContentType": "IMAGE", "originalSource": u, "alt": p["titulo"][:100]}
                                         for u in buenas]}) or {}
    r = r.get("data", r)
    return 0 if (r.get("productUpdate") or {}).get("userErrors") else len(buenas)


def quitar_fotos(gql, tok, p):
    """21-dic (Luis: proactivo): quita del producto las fotos malas (nunca la principal, y siempre quedan 2 o más).
    El archivo queda en Shopify: se puede volver a poner. Devuelve cuántas quitó."""
    if len(p.get("_malas") or []) >= len(p["fotos"]):
        return 0  # toda la página es de otra cosa: eso lo resuelve el reemplazo de proveedor, no quitar fotos
    principal = (p["fotos"] or [None])[0]
    if principal in (p.get("_malas") or []):  # 21-dic: la principal mala → sube la primera buena y luego se quita
        buena = next((u for u in p["fotos"] if u not in p["_malas"]), None)
        if buena and p.get("media", {}).get(buena):
            gql(tok, "mutation($id: ID!, $m: [MoveInput!]!) { productReorderMedia(id: $id, moves: $m) { job { id } } }",
                {"id": p["id"], "m": [{"id": p["media"][buena], "newPosition": "0"}]})
            p["fotos"] = [buena] + [u for u in p["fotos"] if u != buena]
    malas = [u for u in p.get("_malas") or [] if u != (p["fotos"] or [None])[0]]
    if len(p["fotos"]) - len(malas) < 2:
        malas = malas[:max(0, len(p["fotos"]) - 2)]
    ids = [p.get("media", {}).get(u) for u in malas]
    ids = [i for i in ids if i]
    if not ids:
        return 0
    r = gql(tok, "mutation($f: [FileUpdateInput!]!) { fileUpdate(files: $f) { userErrors { message } } }",
            {"f": [{"id": i, "referencesToRemove": [p["id"]]} for i in ids]}) or {}
    r = r.get("data", r)
    return 0 if (r.get("fileUpdate") or {}).get("userErrors") else len(ids)


def correr(db, gql=None, tok=None, enviar=None, coh=None, huella=None, parecidas=None, reemplazar=None, fotos_extra=None):
    from trabajador import semana
    db.execute(SQL)
    if gql is None:
        from trabajador import finanzas
        gql, tok = finanzas.gql, tok or finanzas.token()
    if enviar is None:
        from trabajador import avisar
        enviar = avisar.enviar
    por_id = {}
    if reemplazar is None:
        from trabajador import reemplazo, rescate

        def reemplazar(pid, por_que):
            p = por_id.get(pid) or {}
            if p.get("toda_mal"):  # la página entera es de otra cosa → se rehace completa con el producto de los videos
                fila = db.execute("SELECT producto FROM bm.usa_productos WHERE handle = %s", (p["handle"],)).fetchone()
                if fila and reemplazo.toca(db, "rehacer:" + p["handle"]):
                    return rescate.reconstruir(db, gql, tok, fila[0], pid)
                return "", False
            return reemplazo.intentar(db, gql, tok, pid, por_que)
    ps = productos(gql, tok)
    por_id.update({p["id"]: p for p in ps})
    refs = referencias(db)
    for p in ps:
        p["ref"] = refs.get(p["handle"])
    vistos, nuevos, arreglos, intentos = set(), [], [], 0
    for p in ps:
        for area, problema, detalle in revisar(p, coh):
            # 21-dic (Luis): "en vez de avisarme solamente, que también solucione"
            if area == "fotos" and p.get("_malas"):
                n = quitar_fotos(gql, tok, p)
                if n:
                    arreglos.append(f"• {p['titulo'][:50]}: {problema} → lo SOLUCIONÉ: quité {n} foto(s) ({detalle[:100]})")
                    continue
            if area == "titulo" and p.get("toda_mal"):
                continue  # 21-dic: si la página no muestra el producto de los videos, se rehace entera; no se renombra
            if area == "titulo" and p.get("_titulo"):
                r = gql(tok, "mutation($p: ProductUpdateInput!) { productUpdate(product: $p) { userErrors { message } } }",
                        {"p": {"id": p["id"], "title": p["_titulo"]}}) or {}
                r = r.get("data", r)
                if not (r.get("productUpdate") or {}).get("userErrors"):
                    arreglos.append(f"• {p['titulo'][:50]}: {problema} → lo SOLUCIONÉ: ahora se llama «{p['_titulo']}»")
                    continue
            if area == "textos" and p.get("_bullets"):
                from trabajador import escucha_usa  # sus respuestas salían de lo corregido: se rehacen en la próxima escucha
                r = gql(tok, "mutation($p: ProductUpdateInput!) { productUpdate(product: $p) { userErrors { message } } }",
                        {"p": {"id": p["id"], "descriptionHtml": escucha_usa.BLOQUE.sub("", coh.cambiar_bullets(p["html"], p["_bullets"]))}}) or {}
                r = r.get("data", r)
                if not (r.get("productUpdate") or {}).get("userErrors"):
                    try:
                        db.execute("UPDATE bm.escucha_usa e SET actualizado = 'epoch' FROM bm.usa_productos u "
                                   "WHERE u.producto = e.producto AND u.handle = %s", (p["handle"],))
                    except Exception:
                        pass
                    arreglos.append(f"• {p['titulo'][:50]}: {problema} → lo SOLUCIONÉ: descripción corregida")
                    continue
            if area == "proveedor" and intentos < MAX_REEMPLAZOS:
                intentos += 1
                try:
                    txt, cambio = reemplazar(p["id"], "el proveedor no manda lo que promete la página")
                except Exception:
                    txt, cambio = "", False
                if cambio:
                    arreglos.append(txt)
                    continue
                if txt:
                    detalle = (detalle + " · " if detalle else "") + txt.split(". ", 1)[-1][:160]
            clave = hashlib.sha1(f"{p['handle']}|{area}|{problema}".encode()).hexdigest()[:20]
            vistos.add(clave)
            r = db.execute("INSERT INTO bm.supervision (clave, area, objeto, url, problema, detalle) VALUES (%s,%s,%s,%s,%s,%s) "
                           "ON CONFLICT (clave) DO UPDATE SET ultima = now(), resuelto = NULL, detalle = EXCLUDED.detalle "
                           "RETURNING (xmax = 0)", (clave, area, p["titulo"], p["url"], problema, detalle)).fetchone()
            if r and r[0]:
                nuevos.append((area, p, problema, detalle))
    for p in ps:  # 21-dic: ninguna página con menos de 4 fotos (si el proveedor tiene más del modelo exacto)
        if p.get("toda_mal"):
            continue
        try:
            n = completar_fotos(gql, tok, p, coh, candidatas=fotos_extra(p) if fotos_extra else None)
        except Exception:
            n = 0
        if n:
            arreglos.append(f"• {p['titulo'][:50]}: tenía solo {len(p['fotos'])} foto(s) → lo SOLUCIONÉ: agregué {n} foto(s) "
                            "del mismo modelo, revisadas")
    # 21-dic (Luis): un producto fuera de la tienda que es el MISMO que uno activo → sus videos pasan al activo
    try:
        from trabajador import usa as _usa
        activos = {}
        for prod, d in db.execute("SELECT producto, datos FROM bm.usa_productos WHERE handle IS NOT NULL "
                                  "AND NOT coalesce((datos->>'archivado')::boolean, false)").fetchall():
            d = d if isinstance(d, dict) else json.loads(d or "{}")
            activos[prod] = (str(d.get("pid") or ""), d.get("huella"))
        for prod, d in db.execute("SELECT p.producto, p.datos FROM bm.usa_productos p WHERE p.handle IS NOT NULL "
                                  "AND coalesce((p.datos->>'archivado')::boolean, false) "
                                  "AND NOT EXISTS (SELECT 1 FROM bm.usa_alias a WHERE a.producto = p.producto)").fetchall():
            d = d if isinstance(d, dict) else json.loads(d or "{}")
            pid, h = str(d.get("pid") or ""), d.get("huella")
            igual = next((a for a, (pa, ha) in activos.items()
                          if (pid and pid == pa) or (h and ha and (parecidas or _usa.parecidas)(h, ha))), None)
            if igual:
                n = _usa.unir(db, prod, igual, "mismo producto (fuera de la tienda)")
                if n:
                    arreglos.append(f"• «{prod[:45]}» estaba fuera de la tienda y es el mismo que «{igual[:45]}» → "
                                    f"lo SOLUCIONÉ: sus {n} video(s) pasaron al activo, en su mismo lugar del calendario")
    except Exception:
        pass
    for a, b in repetidos(ps, huella, parecidas):
        # 21-dic (Luis): "tener el mismo producto, que no vuelva a pasar; sus videos pasan al otro" → se une solo
        try:
            from trabajador import usa
            pa = db.execute("SELECT producto, creado FROM bm.usa_productos WHERE handle = %s", (a["handle"],)).fetchone()
            pb = db.execute("SELECT producto, creado FROM bm.usa_productos WHERE handle = %s", (b["handle"],)).fetchone()
        except Exception:
            pa = pb = None
        if pa and pb:
            queda, sale = (b, a) if pb[1] <= pa[1] else (a, b)  # queda el que se subió primero
            q, r_ = (pb, pa) if queda is b else (pa, pb)
            n = usa.unir(db, r_[0], q[0], "repetido (supervisor)", gql, tok)
            arreglos.append(f"• «{sale['titulo'][:45]}» era el mismo producto que «{queda['titulo'][:45]}» → lo SOLUCIONÉ: "
                            f"quedó uno solo (el otro en borrador) y sus {n} video(s) pasaron al que queda, en el mismo lugar "
                            "del calendario")
            continue
        problema = f"parece el mismo producto que «{b['titulo']}» (misma foto principal)"
        clave = hashlib.sha1(f"{a['handle']}|repetido|{b['handle']}".encode()).hexdigest()[:20]
        vistos.add(clave)
        r = db.execute("INSERT INTO bm.supervision (clave, area, objeto, url, problema) VALUES (%s,'repetidos',%s,%s,%s) "
                       "ON CONFLICT (clave) DO UPDATE SET ultima = now(), resuelto = NULL RETURNING (xmax = 0)",
                       (clave, a["titulo"], a["url"], problema)).fetchone()
        if r and r[0]:
            nuevos.append(("repetidos", a, problema, ""))
    # lo que ya no aparece quedó resuelto
    abiertos = db.execute("SELECT clave FROM bm.supervision WHERE resuelto IS NULL AND area IN "
                          "('fotos','proveedor','promesas','repetidos','titulo','textos')").fetchall()
    for (c,) in abiertos:
        if c not in vistos:
            db.execute("UPDATE bm.supervision SET resuelto = now() WHERE clave = %s", (c,))
    QUE_HACER = {"fotos": "quitar esas fotos del producto en Shopify", "titulo": "cambiar el título por el sugerido", "textos": "corregir la descripción",
                 "proveedor": "pasarlo a borrador y buscar el proveedor correcto",
                 "promesas": "corregir el texto o los precios de la página",
                 "repetidos": "dejar uno solo y pasar sus videos al que queda"}
    if arreglos:
        enviar("🛠️ Supervisor de catálogo — lo que arreglé solo:\n" + "\n".join(arreglos[:15]))
    if nuevos:
        lineas = [f"• {p['titulo'][:50]}: {problema}" + (f" ({detalle[:120]})" if detalle else "")
                  + f"\n   → Qué hacer: {QUE_HACER[area]}" for area, p, problema, detalle in nuevos[:15]]
        enviar("🔎 Supervisor de catálogo — lo que NO pude arreglar solo:\n" + "\n".join(lineas)
               + "\nDime y lo corrijo.")
    return {"productos": len(ps), "nuevos": len(nuevos), "abiertos": len(vistos), "arreglados": len(arreglos)}


def abiertos(db):
    try:
        db.execute(SQL)
        return [{"area": a, "objeto": o, "url": u, "problema": p, "detalle": d}
                for a, o, u, p, d in db.execute("SELECT area, objeto, url, problema, detalle FROM bm.supervision "
                                                "WHERE resuelto IS NULL ORDER BY primera").fetchall()]
    except Exception:
        return []


def main():
    from trabajador import cola
    import ia
    if "supervisor_solo_gratis" not in ia._SIN_SALDO:  # nunca gasta el saldo de Anthropic
        ia._SIN_SALDO.append("supervisor_solo_gratis")
    with cola.conectar() as db:
        r = correr(db)
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
