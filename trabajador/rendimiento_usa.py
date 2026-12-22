"""Rendimiento de cada producto en redes (21-dic, Luis: "que en el panel se muestre el rendimiento del producto en
redes").

Cada 3 horas:
  1. Por cada reel de EE. UU. ya publicado (Instagram y Facebook, por Zernio): vistas, alcance, likes, comentarios,
     compartidos y guardados (bm.rendimiento, una fila por publicación; se actualiza).
  2. Ventas de la tienda por producto (Shopify, últimos 60 días): pedidos, unidades e ingresos (bm.ventas_producto).
Los leads (comentarios con palabra clave → mensaje privado) los cuenta el asistente; el panel los pide aparte.
No usa IA. Costo: 0.
"""
import json
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))
sys.path.insert(0, str(RAIZ / "contenido"))

SQL = """
CREATE TABLE IF NOT EXISTS bm.rendimiento (
  carpeta text NOT NULL, red text NOT NULL, post_id text, producto text, publicado text,
  vistas int DEFAULT 0, alcance int DEFAULT 0, likes int DEFAULT 0, comentarios int DEFAULT 0, compartidos int DEFAULT 0,
  guardados int DEFAULT 0, medido timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (carpeta, red));
CREATE TABLE IF NOT EXISTS bm.ventas_producto (
  handle text PRIMARY KEY, pedidos int DEFAULT 0, unidades int DEFAULT 0, ingresos numeric DEFAULT 0,
  medido timestamptz NOT NULL DEFAULT now());
"""

PEDIDOS = """query($c: String) { orders(first: 100, after: $c, query: "created_at:>=-60d") {
  nodes { lineItems(first: 20) { nodes { quantity product { handle } originalTotalSet { shopMoney { amount } } } } }
  pageInfo { hasNextPage endCursor } } }"""


def publicadas(medios):
    """[(carpeta, red, post_id, producto, fecha)] de los reels de EE. UU. publicados."""
    out = []
    raiz = Path(medios)
    if not raiz.is_dir():
        return out
    for m in raiz.glob("*/manifiesto.json"):
        try:
            d = json.loads(m.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for k, p in (d.get("publicaciones") or {}).items():
            if k.startswith("usa_") and (p or {}).get("estado") == "publicado" and p.get("id"):
                out.append((m.parent.name, p.get("red") or k, str(p["id"]), d.get("producto") or "", p.get("fecha") or ""))
    return out


def medir(db, medios=None, metricas=None):
    db.execute(SQL)
    if metricas is None:
        import zernio
        metricas = zernio.metricas
    n = 0
    for carpeta, red, pid, producto, fecha in publicadas(medios or os.environ.get("MEDIOS_DIR", "/medios")):
        try:
            m = metricas(pid)
        except Exception:
            continue
        db.execute("""INSERT INTO bm.rendimiento (carpeta, red, post_id, producto, publicado, vistas, alcance, likes,
                      comentarios, compartidos, guardados) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                      ON CONFLICT (carpeta, red) DO UPDATE SET vistas = EXCLUDED.vistas, alcance = EXCLUDED.alcance,
                      likes = EXCLUDED.likes, comentarios = EXCLUDED.comentarios, compartidos = EXCLUDED.compartidos,
                      guardados = EXCLUDED.guardados, producto = EXCLUDED.producto, medido = now()""",
                   (carpeta, red, pid, producto, fecha, int(m.get("views") or 0), int(m.get("reach") or 0),
                    int(m.get("likes") or 0), int(m.get("comments") or 0), int(m.get("shares") or 0), int(m.get("saved") or 0)))
        n += 1
    return n


def ventas(db, gql=None, tok=None):
    db.execute(SQL)
    if gql is None:
        from trabajador import finanzas
        gql, tok = finanzas.gql, tok or finanzas.token()
    tot, cur = {}, None
    for _ in range(20):
        d = gql(tok, PEDIDOS, {"c": cur}) or {}
        d = d.get("data", d) or {}
        o = d.get("orders") or {}
        for n in o.get("nodes") or []:
            vistos = set()
            for li in (n.get("lineItems") or {}).get("nodes") or []:
                h = (li.get("product") or {}).get("handle")
                if not h:
                    continue
                t = tot.setdefault(h, [0, 0, 0.0])
                if h not in vistos:
                    t[0] += 1
                    vistos.add(h)
                t[1] += int(li.get("quantity") or 0)
                t[2] += float(((li.get("originalTotalSet") or {}).get("shopMoney") or {}).get("amount") or 0)
        if not (o.get("pageInfo") or {}).get("hasNextPage"):
            break
        cur = o["pageInfo"]["endCursor"]
    for h, (p, u, i) in tot.items():
        db.execute("INSERT INTO bm.ventas_producto (handle, pedidos, unidades, ingresos) VALUES (%s,%s,%s,%s) "
                   "ON CONFLICT (handle) DO UPDATE SET pedidos = EXCLUDED.pedidos, unidades = EXCLUDED.unidades, "
                   "ingresos = EXCLUDED.ingresos, medido = now()", (h, p, u, round(i, 2)))
    return len(tot)


def por_carpeta(db):
    """{carpeta: {vistas, alcance, likes, comentarios, compartidos, guardados}} (sumando Instagram + Facebook)."""
    try:
        db.execute(SQL)
        out = {}
        for c, v, a, l, co, s, g in db.execute("SELECT carpeta, sum(vistas), sum(alcance), sum(likes), sum(comentarios), "
                                               "sum(compartidos), sum(guardados) FROM bm.rendimiento GROUP BY carpeta").fetchall():
            out[c] = {"vistas": int(v or 0), "alcance": int(a or 0), "likes": int(l or 0), "comentarios": int(co or 0),
                      "compartidos": int(s or 0), "guardados": int(g or 0)}
        return out
    except Exception:
        return {}


def ventas_por_handle(db):
    try:
        db.execute(SQL)
        return {h: {"pedidos": p, "unidades": u, "ingresos": float(i or 0)}
                for h, p, u, i in db.execute("SELECT handle, pedidos, unidades, ingresos FROM bm.ventas_producto").fetchall()}
    except Exception:
        return {}


def main():
    from trabajador import cola
    with cola.conectar() as db:
        r = {"publicaciones": medir(db)}
        try:
            r["productos_con_ventas"] = ventas(db)
        except Exception as e:
            r["ventas"] = f"no pude leer ventas ({type(e).__name__})"
        try:  # 22-dic: nuestros videos se miden y se comparan aparte
            from trabajador import propios
            r["propios"] = propios.medir(db)
            propios.resumen_semanal(db)
        except Exception as e:
            r["propios"] = f"no pude medir ({type(e).__name__})"
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
