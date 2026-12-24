"""Respaldos de proveedor (22-dic, Luis: "que tenga varios proveedores y que cuando se agote uno, si un producto explota
en viralidad y ventas, se pase a otro: así tendríamos stock casi infinito").

Los respaldos calificados (ensayo_usa.proveedor_cj) solo se guardaban al ENTRAR un producto: los que ya estaban en la
tienda no tenían ninguno. Esta tarea, cada 3 horas, toma los 2 productos activos que más lo necesitan (los que tienen
menos respaldos y menos stock) y les busca otros proveedores del MISMO producto: misma foto, producto completo, stock,
envío rápido y ≥ 20 USD de ganancia al precio de hoy.
Solo AGREGA la lista de respaldo (metacampo proveedores_respaldo): no cambia el proveedor actual, ni la página, ni los
precios, ni los videos, ni el calendario. El cambio lo hace el vigilante de stock cuando haga falta. IA: solo gratis.
"""
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

POR_CORRIDA = 4     # 24-dic: antes 2
META = 2            # respaldos que queremos por producto
CADA_DIAS = 3       # si le faltan, se vuelve a buscar cada 3 días
REVISAR_DIAS = 14   # si ya los tiene, se renuevan cada 14 días (precios y stock cambian)

SQL = """CREATE TABLE IF NOT EXISTS bm.respaldos_usa (
  handle text PRIMARY KEY, cuantos int NOT NULL DEFAULT 0, unidades int NOT NULL DEFAULT 0, nota text,
  revisado timestamptz)"""

CONSULTA = """query($c: String) { products(first: 50, after: $c, query: "status:active") {
  nodes { id handle title featuredMedia { preview { image { url } } } variants(first: 1) { nodes { price } }
    respaldo: metafield(namespace: "hogariva", key: "proveedores_respaldo") { value }
    metafields(first: 40, namespace: "hogariva") { nodes { key value } } }
  pageInfo { hasNextPage endCursor } } }"""


def lista(n):
    try:
        x = json.loads(((n.get("respaldo") or {}).get("value")) or "[]")
        return x if isinstance(x, list) else []
    except ValueError:
        return []


def leer(gql, tok):
    out, cur = [], None
    for _ in range(20):
        d = gql(tok, CONSULTA, {"c": cur}) or {}
        ps = (d.get("data", d) or {}).get("products") or {}
        for n in ps.get("nodes") or []:
            mf = {m["key"]: m["value"] for m in (n.get("metafields") or {}).get("nodes") or []}
            if mf.get("mercado") == "US":
                out.append({"id": n["id"], "handle": n["handle"], "titulo": n["title"], "mf": mf, "respaldos": lista(n),
                            "img": (((n.get("featuredMedia") or {}).get("preview") or {}).get("image") or {}).get("url"),
                            "precio": float(((n.get("variants") or {}).get("nodes") or [{}])[0].get("price") or 0)})
        if not (ps.get("pageInfo") or {}).get("hasNextPage"):
            break
        cur = ps["pageInfo"]["endCursor"]
    return out


def juntar(actual, nuevos, viejos):
    """Los recién revisados primero; de los viejos se conservan los que no se volvieron a ver. Sin el actual ni repetidos."""
    out, vistos = [], {str(actual or "")}
    for x in list(nuevos) + list(viejos):
        pid = str((x or {}).get("pid") or "")
        if pid and pid not in vistos:
            vistos.add(pid)
            out.append(x)
    return out[:5]


def pendientes(db, ps):
    """Los que toca revisar hoy, primero los más urgentes: menos respaldos y menos stock."""
    stock = {h: u for h, u in db.execute("SELECT handle, unidades FROM bm.stock_usa").fetchall()}
    hace = {h: float(d) for h, d in db.execute(
        "SELECT handle, extract(epoch FROM now() - revisado) / 86400 FROM bm.respaldos_usa WHERE revisado IS NOT NULL").fetchall()}
    toca = [p for p in ps if p["img"] and p["precio"] > 0
            and hace.get(p["handle"], 999) >= (REVISAR_DIAS if len(p["respaldos"]) >= META else CADA_DIAS)]

    from trabajador import stock_usa
    videos = stock_usa.videos_por_handle(db)

    def orden(p):  # primero los que no aguantarían un viral: menos respaldos y menos unidades para los videos que tienen
        u = (stock.get(p["handle"]) or 0) + sum(int(x.get("stock") or 0) for x in p["respaldos"])
        return (len(p["respaldos"]), u / stock_usa.minimo(0, videos.get(p["handle"])))
    return sorted(toca, key=orden)


def correr(db, gql=None, tok=None, buscar=None, enviar=None):
    from trabajador import stock_usa
    db.execute(SQL)
    db.execute(stock_usa.SQL)
    if gql is None:
        from trabajador import finanzas
        gql, tok = finanzas.gql, tok or finanzas.token()
    if buscar is None:
        import ia
        if "respaldos_solo_gratis" not in ia._SIN_SALDO:
            ia._SIN_SALDO.append("respaldos_solo_gratis")
        from trabajador import ensayo_usa
        buscar = ensayo_usa.proveedor_cj
    if enviar is None:
        from trabajador import avisar
        enviar = avisar.enviar
    ps = leer(gql, tok)
    msgs, res = [], {"productos": len(ps), "revisados": 0, "con_respaldo": 0}
    for p in ps:  # el panel siempre dice la verdad de lo que hay guardado
        db.execute("INSERT INTO bm.respaldos_usa (handle, cuantos, unidades) VALUES (%s,%s,%s) ON CONFLICT (handle) DO UPDATE "
                   "SET cuantos = EXCLUDED.cuantos, unidades = EXCLUDED.unidades",
                   (p["handle"], len(p["respaldos"]), sum(int(x.get("stock") or 0) for x in p["respaldos"])))
    for p in pendientes(db, ps)[:POR_CORRIDA]:
        actual = p["mf"].get("ae_pid") or p["mf"].get("cj_pid")
        nota, nuevos = "", []
        try:
            pv = buscar({"titulo": p["titulo"], "nombre": p["titulo"], "en": p["titulo"][:40], "img": p["img"],
                         "precio": p["precio"]}) or {}
            if pv.get("ok"):
                nuevos = [{k: v for k, v in pv.items() if k not in ("respaldos", "ok", "coherente_ok")}] + (pv.get("respaldos") or [])
            nota = pv.get("motivo") or ""
        except Exception as e:
            nota = f"la búsqueda falló: {str(e)[:80]}"
        res["revisados"] += 1
        final = juntar(actual, nuevos, p["respaldos"])
        if final != p["respaldos"]:
            r = gql(tok, "mutation($m: [MetafieldsSetInput!]!) { metafieldsSet(metafields: $m) { userErrors { message } } }",
                    {"m": [{"ownerId": p["id"], "namespace": "hogariva", "key": "proveedores_respaldo", "type": "json",
                            "value": json.dumps(final, ensure_ascii=False)}]}) or {}
            errs = ((r.get("data", r) or {}).get("metafieldsSet") or {}).get("userErrors") or []
            if errs:
                nota, final = f"Shopify no dejó guardarlos: {errs[0]['message'][:80]}", p["respaldos"]
        n, u = len(final), sum(int(x.get("stock") or 0) for x in final)
        if not n and not nota:
            nota = "solo encontré el proveedor que ya tiene"
        db.execute("UPDATE bm.respaldos_usa SET cuantos=%s, unidades=%s, nota=%s, revisado=now() WHERE handle=%s",
                   (n, u, nota[:200], p["handle"]))
        res["con_respaldo"] += n > 0
        if n > len(p["respaldos"]):
            msgs.append(f"• {p['titulo'][:50]}: {n} proveedor(es) de respaldo listos ({u:,} unidades más)")
    if msgs:
        enviar("🔁 Respaldos de proveedor:\n" + "\n".join(msgs))
    return res


def por_handle(db):
    """{handle: (cuántos, unidades, nota, revisado)} para el panel."""
    try:
        db.execute(SQL)
        return {h: (c, u, n, r) for h, c, u, n, r in db.execute(
            "SELECT handle, cuantos, unidades, nota, revisado FROM bm.respaldos_usa").fetchall()}
    except Exception:
        return {}


def main():
    from trabajador import cola
    with cola.conectar() as db:
        r = correr(db)
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
