"""Beneficios, qué recibe y preguntas propias de cada producto de la tienda (11-dic).

Luis: la página tiene que decir qué gana la clienta y QUÉ RECIBE exactamente (en los Protectores "Lleva 2" se podía
entender como 2 sobres cuando son 2 paquetes de 20). Cada hora toma hasta 5 productos activos que todavía no tienen
beneficios, lee los datos del proveedor (título, propiedades, paquete) y escribe en metafields:
  hogariva.beneficios  [{"i": emoji, "t": título corto, "d": explicación}] (4)
  hogariva.unidades    cuántas piezas trae 1 unidad de la oferta (Lleva 1)
  hogariva.unidad      cómo se llaman esas piezas ("protectores")
  hogariva.incluye     qué trae el Lleva 1, en una frase
  hogariva.faq         [{"p", "r"}] preguntas propias del producto
El tema de la tienda los muestra debajo del precio y antes de las ofertas. IA gratis (Groq/Gemini). Costo: 0.
Solo dice lo que está en los datos del proveedor: nada de promesas inventadas.
12-dic (Luis): beneficios que remarquen el DOLOR y le hablen directo a la clienta con SU jerga, nada genérico. Usa lo
que ellas escribieron en los comentarios del video (paquete de venta) y lo que ya aprendimos con nuestras ventas
(aprendizaje.py). Si la IA devuelve frases de catálogo ("práctico", "alta calidad"...) se pide otra vez. Los productos
con la versión vieja (sin hogariva.ben_v = 2) se reescriben solos, 5 por hora.
"""
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

POR_VUELTA = 5

VERSION = "2"  # 12-dic: beneficios que nombran el DOLOR de la clienta con sus palabras. Los de la versión 1 se reescriben solos.

PROMPT = """Eres la redactora de Hogariva. Le escribes a UNA mujer concreta: hispanohablante de 30 a 55 años que lleva su casa
(muchas son mamás y trabajan también), que pierde tiempo y paciencia con tareas de la casa que nadie le agradece.
No le hablas "al público": le hablas a ella, de tú, como una amiga que ya lo probó.

PRODUCTO EN LA TIENDA: {titulo}
DATOS DEL PROVEEDOR (la única fuente de lo que el producto ES y HACE):
{datos}
{voz}{lecciones}
Escribe lo que va debajo del precio. Cada beneficio arranca del DOLOR que ella ya vive y termina en el alivio:
- "t" (máx 7 palabras): el dolor resuelto, con palabras de ella. Bien: "Se acabó restregar la estufa", "La ropa ya no
  sale con pelos del perro". Mal (PROHIBIDO, genérico): "Práctico y fácil de usar", "Alta calidad", "Ahorra tiempo",
  "Diseño moderno", "Versátil", "Duradero", "Multifuncional", "Ideal para tu hogar".
- "d" (máx 18 palabras): la escena concreta de SU día donde lo nota (después de cocinar, cuando llegan visitas, el
  domingo de aseo, con los niños encima...). Nada de frases que sirvan para cualquier producto.
- Si arriba vienen palabras de las clientas, úsalas tal cual (su jerga y su forma de decirlo), sin copiar groserías.
- Nada inventado: medidas, cantidades, materiales y usos SOLO si están en los datos del proveedor. Sin promesas de
  salud, sin porcentajes ni "para siempre".
- "unidades": cuántas piezas trae UNA unidad que se vende (si el título dice "20 piezas" o "20PCS", es 20; si es un solo
  objeto, 1). "unidad": cómo se llaman esas piezas en plural, en español sencillo (ej. "protectores", "bolsas").
- Español latino neutro, cálido y claro.

Responde SOLO JSON:
{{"beneficios": [{{"i": "un emoji", "t": "título", "d": "explicación"}}, ... 4],
  "unidades": número, "unidad": "plural", "incluye": "qué trae el Lleva 1, en una frase",
  "faq": [{{"p": "pregunta que haría ella, como la escribiría", "r": "respuesta corta y cierta"}}, ... 3]}}
Las 3 preguntas: las dudas reales de las clientas si vienen arriba; si no: cuántos trae / con qué sirve / cómo se usa."""

# Frases que sirven para cualquier producto: si un beneficio es solo eso, no le habla a nadie.
GENERICAS = ("práctic", "fácil de usar", "alta calidad", "ahorra tiempo", "ahorras tiempo", "diseño moderno", "versátil",
             "duradero", "multifuncional", "ideal para tu hogar", "ideal para el hogar", "de calidad", "resistente",
             "elegante", "innovador", "perfecto para", "gran calidad", "excelente")


def generico(b):
    """True si el título del beneficio es una frase de catálogo y no un dolor concreto."""
    t = str(b.get("t") or "").lower()
    return any(g in t for g in GENERICAS) or len(t.split()) <= 1


def voz_clienta(db, titulo):
    """Lo que dijeron las clientas en los comentarios del video de este producto (paquete de venta), o ''."""
    from trabajador.aprendizaje import parecido
    try:
        fs = db.execute("SELECT producto, paquete FROM bm.paquetes_venta ORDER BY creado DESC LIMIT 500").fetchall()
    except Exception:
        return ""
    mejor = max(fs, key=lambda f: parecido(f[0], titulo), default=None)
    if not mejor or parecido(mejor[0], titulo) < 0.35:
        return ""
    pq = mejor[1] if isinstance(mejor[1], dict) else json.loads(mejor[1] or "{}")
    partes = []
    if pq.get("angulo"):
        partes.append(f"El problema que ellas dicen tener: {pq['angulo']}")
    if pq.get("lenguaje_clienta"):
        partes.append("Cómo lo dicen ellas (sus palabras): " + " | ".join(map(str, pq["lenguaje_clienta"][:6])))
    if pq.get("casos_de_uso"):
        partes.append("Dónde lo usarían: " + " | ".join(map(str, pq["casos_de_uso"][:4])))
    if pq.get("top_objeciones"):
        partes.append(f"Sus dudas y miedos: {pq['top_objeciones']}")
    return ("\nLO QUE DIJERON LAS CLIENTAS EN LOS COMENTARIOS DEL VIDEO:\n" + "\n".join(partes) + "\n") if partes else ""


def datos_ae(pid):
    import aliexpress
    det = aliexpress.detalle(pid, "ES") or {}
    base = aliexpress._primero(det, "ae_item_base_info_dto") or {}
    props = aliexpress._primero(det, "ae_item_properties") or {}
    if isinstance(props, dict):
        props = aliexpress._primero(props, "ae_item_property") or []
    pk = aliexpress._primero(det, "package_info_dto") or {}
    lineas = [f"Título: {base.get('subject') or ''}"]
    for p in (props if isinstance(props, list) else [])[:25]:
        if p.get("attr_name") and p.get("attr_value"):
            lineas.append(f"{p['attr_name']}: {p['attr_value']}")
    skus = aliexpress._primero(det, "ae_item_sku_info_dtos") or {}
    skus = aliexpress._primero(skus, "ae_item_sku_info_d_t_o") or []
    for s in (skus if isinstance(skus, list) else [])[:6]:
        for a in (aliexpress._primero(s, "ae_sku_property_dtos") or {}).get("ae_sku_property_d_t_o") or []:
            v = a.get("property_value_definition_name") or a.get("sku_property_value")
            if v:
                lineas.append(f"Variante: {v}")
    if pk:
        lineas.append(f"Paquete: {pk.get('package_length')}x{pk.get('package_width')}x{pk.get('package_height')} cm, "
                      f"{pk.get('gross_weight')} kg")
    return "\n".join(dict.fromkeys(lineas))[:3500]


def datos_cj(pid):
    import radar
    d = (radar.cj_get(radar.cj_token(), "/product/query", pid=pid).get("data") or {})
    desc = re.sub(r"<[^>]+>", " ", str(d.get("description") or ""))
    vs = [v.get("variantNameEn") or v.get("variantKey") for v in d.get("variants") or [] if v][:8]
    desc = re.sub(r"\s+", " ", desc)[:2500]
    variantes = ", ".join(x for x in vs if x)
    return (f"Título: {d.get('productNameEn') or ''}\nMaterial: {d.get('materialNameEn') or ''}\n"
            f"Variantes: {variantes}\nDescripción: {desc}")[:3500]


def valida(o):
    """La respuesta de la IA, limpia; None si no sirve."""
    if not isinstance(o, dict):
        return None
    bs = [{"i": str(b.get("i") or "✓")[:4], "t": str(b.get("t") or "").strip()[:60], "d": str(b.get("d") or "").strip()[:140]}
          for b in (o.get("beneficios") or []) if isinstance(b, dict) and str(b.get("t") or "").strip()][:4]
    if len(bs) < 3 or sum(generico(b) for b in bs) > 1:
        return None
    try:
        n = int(float(o.get("unidades") or 1))
    except (TypeError, ValueError):
        n = 1
    n = n if 1 <= n <= 500 else 1
    faq = [{"p": str(f.get("p") or "").strip()[:120], "r": str(f.get("r") or "").strip()[:300]}
           for f in (o.get("faq") or []) if isinstance(f, dict) and f.get("p") and f.get("r")][:4]
    return {"beneficios": bs, "unidades": n, "unidad": str(o.get("unidad") or ("unidad" if n == 1 else "unidades")).strip()[:30],
            "incluye": str(o.get("incluye") or "").strip()[:160], "faq": faq}


def metafields(pid_shopify, f):
    m = lambda k, t, v: {"ownerId": pid_shopify, "namespace": "hogariva", "key": k, "type": t, "value": v}
    out = [m("beneficios", "json", json.dumps(f["beneficios"], ensure_ascii=False)),
           m("unidades", "number_integer", str(f["unidades"])), m("unidad", "single_line_text_field", f["unidad"]),
           m("ben_v", "single_line_text_field", VERSION)]
    if f["incluye"]:
        out.append(m("incluye", "single_line_text_field", f["incluye"]))
    if f["faq"]:
        out.append(m("faq", "json", json.dumps(f["faq"], ensure_ascii=False)))
    return out


def main():
    from trabajador import finanzas
    import ia
    from trabajador.verificar_precios import proveedor, proveedor_por_titulo
    tok = finanzas.token()
    try:
        from trabajador import n8n_tablas
        with n8n_tablas.conectar() as db:
            tablero = n8n_tablas.filas(db, "Candidatos supervisor", "proveedor_link IS NOT NULL AND proveedor_link <> ''", (), limite=3000)
    except Exception:
        tablero = []
    d = finanzas.gql(tok, """{ products(first: 100, query: "status:active") { nodes { id title
        ae: metafield(namespace: "hogariva", key: "ae_pid") { value } cj: metafield(namespace: "hogariva", key: "cj_pid") { value }
        link: metafield(namespace: "hogariva", key: "proveedor_link") { value } mercado: metafield(namespace: "hogariva", key: "mercado") { value }
        ben: metafield(namespace: "hogariva", key: "beneficios") { value }
        v: metafield(namespace: "hogariva", key: "ben_v") { value } } } }""", {}) or {}
    # los que no tienen beneficios primero; después los de la versión vieja (se reescriben solos, 5 por hora)
    from trabajador.verificar_precios import solo_colombia  # 23-dic: escribe en español; las páginas de EE. UU. las arma usa.py
    nodos = solo_colombia((d.get("products") or {}).get("nodes") or [])
    faltan = sorted([n for n in nodos if not n.get("ben") or (n.get("v") or {}).get("value") != VERSION],
                    key=lambda n: bool(n.get("ben")))[:POR_VUELTA]
    try:
        from trabajador import cola, aprendizaje
        db = cola.conectar()
        lecciones = aprendizaje.lecciones(db)
    except Exception:
        db, lecciones = None, ""
    hechos, notas = 0, []
    for n in faltan:
        tipo, pid = proveedor(n)
        if not tipo:  # productos viejos sin el proveedor guardado: se busca por nombre en el tablero
            link, _ = proveedor_por_titulo(n["title"], tablero)
            tipo, pid = proveedor({"link": {"value": link}}) if link else (None, None)
        try:
            datos = datos_ae(pid) if tipo == "ae" else datos_cj(pid) if tipo == "cj" else ""
        except Exception as e:
            datos = ""
            notas.append(f"{n['title'][:40]}: no pude leer el proveedor ({str(e)[:60]})")
        if not datos:
            continue
        voz = voz_clienta(db, n["title"]) if db else ""
        prompt = PROMPT.format(titulo=n["title"], datos=datos, voz=voz,
                               lecciones=("\n" + lecciones + "\n") if lecciones else "")
        f = None
        for _ in range(2):  # si sale genérico, otra vez
            f = valida(ia.texto(prompt))
            if f:
                break
        if not f:
            notas.append(f"{n['title'][:40]}: la IA no dio beneficios válidos")
            continue
        r = finanzas.gql(tok, "mutation($m: [MetafieldsSetInput!]!) { metafieldsSet(metafields: $m) { userErrors { message } } }",
                         {"m": metafields(n["id"], f)}) or {}
        err = (r.get("metafieldsSet") or {}).get("userErrors") or []
        if err:
            notas.append(f"{n['title'][:40]}: {err[0]['message']}")
        else:
            hechos += 1
    if db:
        db.close()
    json.dump({"nota": f"beneficios escritos en {hechos} de {len(faltan)} productos" + (" · " + " · ".join(notas) if notas else "")},
              open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
