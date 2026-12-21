"""Rescate de productos archivados (21-dic, Luis: "¿qué se hace con sus videos?… todo esto hay que solucionarlo antes").

Un producto que salió de la tienda por proveedor o stock (no por repetido: esos ya pasaron sus videos al que queda)
tiene videos guardados que no se publican. Durante 7 días el sistema le busca SOLO un proveedor con las reglas de
siempre (mismo producto exacto, ≥ 300 unidades, envío EE. UU. o China ≤ 7 días, ≥ 20 USD de ganancia):
  - si lo encuentra → actualiza el proveedor, reactiva el producto y sus videos vuelven al calendario en su lugar;
  - si a los 7 días no hay → sus videos pendientes se descartan (no vuelven a contar) y la búsqueda de productos
    llena ese hueco con productos nuevos. Se avisa una vez.
No toca productos que Luis archivó a mano si les pone el metacampo hogariva.no_rescatar. IA: solo gratis.
"""
import datetime as dt
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

DIAS = 7


def candidatos(db, hoy=None):
    """[(producto, handle, dias_archivado)] archivados con videos pendientes, que no son repetidos."""
    from trabajador import usa
    db.execute(usa.SQL)
    hoy = hoy or dt.date.today()
    out = []
    for producto, handle, datos in db.execute(
            "SELECT p.producto, p.handle, p.datos FROM bm.usa_productos p WHERE p.handle IS NOT NULL "
            "AND coalesce((p.datos->>'archivado')::boolean, false) "
            "AND NOT EXISTS (SELECT 1 FROM bm.usa_alias a WHERE a.producto = p.producto) "
            "AND EXISTS (SELECT 1 FROM bm.usa_videos v WHERE v.producto = p.producto AND v.estado = 'pendiente')").fetchall():
        d = datos if isinstance(datos, dict) else json.loads(datos or "{}")
        try:
            desde = dt.date.fromisoformat(d.get("archivado_desde") or hoy.isoformat())
        except ValueError:
            desde = hoy
        out.append((producto, handle, (hoy - desde).days))
    return out


def descartar(db, producto):
    return len(db.execute("UPDATE bm.usa_videos SET estado = 'descartado' WHERE producto = %s AND estado = 'pendiente' "
                          "RETURNING id", (producto,)).fetchall())


def correr(db, gql=None, tok=None, enviar=None, intentar=None, hoy=None):
    if gql is None:
        from trabajador import finanzas
        gql, tok = finanzas.gql, tok or finanzas.token()
    if enviar is None:
        from trabajador import avisar
        enviar = avisar.enviar
    if intentar is None:
        from trabajador import reemplazo

        def intentar(pid, por_que):
            return reemplazo.intentar(db, gql, tok, pid, por_que)
    msgs = []
    for producto, handle, dias in candidatos(db, hoy):
        d = gql(tok, "query($h: String!) { productByIdentifier(identifier: {handle: $h}) { id title status "
                     "no: metafield(namespace: \"hogariva\", key: \"no_rescatar\") { value } } }", {"h": handle}) or {}
        n = (d.get("data", d) or {}).get("productByIdentifier")
        if not n or (n.get("no") or {}).get("value"):
            continue
        if dias >= DIAS:
            k = descartar(db, producto)
            msgs.append(f"• {n['title'][:50]}: en {DIAS} días no apareció un proveedor que cumpla → descarté sus {k} "
                        "video(s) pendientes; la búsqueda trae productos nuevos para ese espacio del calendario")
            continue
        txt, cambio = intentar(n["id"], "está fuera de la tienda sin proveedor")
        if cambio:
            gql(tok, "mutation($p: ProductUpdateInput!) { productUpdate(product: $p) { userErrors { message } } }",
                {"p": {"id": n["id"], "status": "ACTIVE"}})
            db.execute("UPDATE bm.usa_productos SET datos = coalesce(datos, '{}'::jsonb) || "
                       "jsonb_build_object('archivado', false, 'agotado', false) WHERE producto = %s", (producto,))
            msgs.append(txt + " → volvió a la tienda y sus videos vuelven al calendario en su lugar")
    if msgs:
        enviar("♻️ Rescate de productos fuera de la tienda:\n" + "\n".join(msgs[:15]))
    return {"rescatados": sum("volvió a la tienda" in m for m in msgs), "descartados": sum("descarté" in m for m in msgs)}


def main():
    from trabajador import cola
    with cola.conectar() as db:
        r = correr(db)
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
