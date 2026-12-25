"""Los ojos de Claude (24-dic, Luis: "¿qué necesitas para armar esto de una vez por todas?"). Cada 10 minutos el servidor deja un resumen de cómo
va todo en un dato privado de la tienda (metafield hogariva.diagnostico), que Claude puede leer con el conector de Shopify aunque Luis no tenga
computador. No lleva claves, ni datos de clientas, ni mensajes; la tienda pública no lo muestra."""
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))
MAXIMO = 60_000


def limpio(t, n=220):
    """Sin nada que parezca una llave, un correo o un teléfono."""
    t = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "(correo)", str(t or ""))
    t = re.sub(r"\+?\d[\d\s().-]{8,}\d", lambda m: m.group() if re.fullmatch(r"\d{15,20}", m.group()) else "(número)", t)
    t = re.sub(r"(?i)((?:key|token|secret|clave|password|authorization|bearer)\W{1,4})\S+", r"\1***", t)
    return re.sub(r"(?=[A-Za-z0-9_-]*[A-Za-z])(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{28,}", "***", t)[:n]


def _j(x):
    return x if isinstance(x, (dict, list)) else json.loads(x or "{}")


def _seguro(f):
    try:
        return f()
    except Exception as e:
        return {"error": limpio(f"{type(e).__name__}: {e}")}


def corriendo():
    """Los trabajos largos que están vivos y hace cuántos minutos."""
    import os
    import time
    out, arranque = [], float(next(l for l in open("/proc/stat") if l.startswith("btime")).split()[1])
    for p in os.listdir("/proc"):
        try:
            c = open(f"/proc/{p}/cmdline").read().split("\0") if p.isdigit() else []
            if "--llenar" in c or "--fondo" in c or "--obrero" in c:
                t = int(open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split()[19]) / os.sysconf("SC_CLK_TCK")
                out.append([Path(c[1]).stem + (" obrero" if "--obrero" in c else " llenar" if "--llenar" in c else ""), round((time.time() - arranque - t) / 60)])
        except (OSError, IndexError, ValueError):
            pass
    return sorted(out)


def busquedas(db, n=4):
    out = []
    for (v,) in db.execute("SELECT version FROM bm.ensayo_shop WHERE version LIKE 'x20%%b' GROUP BY 1 ORDER BY 1 DESC LIMIT %s", (n,)).fetchall():
        d = {c: _j(x) for c, x in db.execute("SELECT clave, datos FROM bm.ensayo_shop WHERE version=%s", (v,)).fetchall()}
        fin = d.get("__fin__") or {}
        ps = [x for c, x in d.items() if not c.startswith("__") and isinstance(x, dict)]
        out.append({"version": v, "album": "__album__" in d, "lista": len(d.get("__productos__") or []), "fin": limpio(fin.get("por_que")) if fin else None, "productos": [
            {"t": limpio(x.get("titulo"), 60), "paso": x.get("paso"), "motivo": limpio(x.get("motivo")), "reintentar": limpio(x.get("reintentar")) or None, "valido": bool(x.get("valido")), "activado": x.get("activado"),
             "prov": {k: limpio((x.get("proveedor") or {}).get(k), 160) for k in ("ok", "motivo", "pid", "venta", "ganancia", "dias", "variante") if (x.get("proveedor") or {}).get(k) is not None},
             "min": x.get("minutos"), "cred": x.get("creditos"), "pasos": [limpio(z, 140) for z in (x.get("pasos") or [])[-5:]],
             "videos": [{"u": limpio(z.get("url"), 90), "v": z.get("vistas") or z.get("play_count"), "n": (z.get("medidas") or {}).get("nota") or z.get("nota"), "g": bool(z.get("ganador")), "ig": z.get("igual"), "m": limpio(z.get("motivo") or z.get("igual_motivo"), 110)}
                        for z in sorted(x.get("videos") or [], key=lambda z: -(z.get("vistas") or z.get("play_count") or 0))[:5]]} for x in ps[:25]]})
    return out


def armar(db):
    from trabajador import cruces
    from herramientas import estado_usa
    filas = lambda q: [list(map(lambda x: limpio(x) if isinstance(x, str) else x, f)) for f in db.execute(q).fetchall()]
    d = {"hora": str(db.execute("SELECT date_trunc('second', now() AT TIME ZONE 'America/Bogota')").fetchone()[0]),
         "album": _seguro(lambda: cruces.estado(db)),
         "recursos": _seguro(lambda: estado_usa.recursos(db)),
         "ultimos_cruces": _seguro(lambda: filas("SELECT c.datos->>'titulo', t.clase, t.vistas, x.igual, round(x.parecido::numeric, 2)::float, c.envio, c.dias, c.estado, to_char(x.creado AT TIME ZONE 'America/Bogota', 'DD HH24:MI') "
                                                 "FROM bm.cruces x JOIN bm.album_cj c ON c.id=x.cj JOIN bm.album_tt t ON t.id=x.tt WHERE x.igual<>'no' ORDER BY x.creado DESC LIMIT 25")),
         "fila": _seguro(lambda: filas("SELECT estado, coalesce(igual, 'sin mirar'), count(*) FROM bm.usa_videos GROUP BY 1, 2 ORDER BY 3 DESC")),
         "publicados": _seguro(lambda: filas("SELECT producto, to_char(publicado AT TIME ZONE 'America/New_York', 'DD HH24:MI'), estado FROM bm.usa_videos WHERE publicado IS NOT NULL ORDER BY publicado DESC LIMIT 6")),
         "tareas_3h": _seguro(lambda: filas("SELECT tipo, estado::text, count(*), max(left(coalesce(resultado->>'error', resultado->>'nota', ''), 200)) FROM bm.tareas WHERE creada > now() - interval '3 hours' GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 45")),
         "subir": _seguro(lambda: filas("SELECT left(resultado->>'problemas', 900) FROM bm.tareas WHERE tipo='usa_subir' AND resultado ? 'problemas' ORDER BY creada DESC LIMIT 1")),
         "si_sin_salir": _seguro(lambda: filas("SELECT v.producto, v.orden, v.video, p.datos->>'archivado', p.datos->>'agotado' FROM bm.usa_videos v LEFT JOIN bm.usa_productos p ON p.producto=v.producto WHERE v.estado='pendiente' AND v.igual='si' ORDER BY v.orden, v.id LIMIT 30")),
         "corriendo": _seguro(corriendo),
         "memoria_mb": _seguro(lambda: {k: open(f"/sys/fs/cgroup/memory.{k}").read().strip()[:140].replace("\n", " ") for k in ("current", "max", "events") if Path(f"/sys/fs/cgroup/memory.{k}").exists()}),
         "en_fila": _seguro(lambda: filas("SELECT tipo, estado::text, round(extract(epoch FROM now() - creada) / 60)::int FROM bm.tareas WHERE estado::text IN ('pendiente', 'en_curso') ORDER BY creada LIMIT 25")),
         "claude": _seguro(lambda: filas("SELECT coalesce(origen, ''), count(*), round(sum(usd)::numeric, 3)::float, to_char(max(fecha) AT TIME ZONE 'America/Bogota', 'DD HH24:MI') FROM bm.gasto_ia WHERE fecha >= date_trunc('month', now()) GROUP BY 1 ORDER BY 3 DESC LIMIT 12")),
         "errores_claude": _seguro(lambda: [limpio(l, 200) for n in ("cruces", "busqueda_exacta", "video_igual") if Path(f"/tmp/{n}.log").exists() for l in open(f"/tmp/{n}.log", errors="ignore").read().splitlines() if "Claude" in l][-6:]),
         "ultima_nota": _seguro(lambda: filas("SELECT DISTINCT ON (tipo) tipo, to_char(creada AT TIME ZONE 'America/Bogota', 'HH24:MI'), left(coalesce(resultado->>'error', resultado->>'nota', ''), 200) FROM bm.tareas "
                                              "WHERE tipo IN ('busqueda_exacta', 'cruces', 'usa_subir', 'usa_publicar', 'video_igual') AND estado::text = 'hecha' ORDER BY tipo, creada DESC")),
         "busquedas": _seguro(lambda: busquedas(db))}
    for nombre in ("cruces", "busqueda_exacta", "video_igual"):
        d["log_" + nombre] = _seguro(lambda nombre=nombre: [limpio(l, 200) for l in open(f"/tmp/{nombre}.log", errors="ignore").read()[-9000:].splitlines()[-25:]])
    while len(json.dumps(d, ensure_ascii=False, default=str)) > MAXIMO and isinstance(d["busquedas"], list) and len(d["busquedas"]) > 1:
        d["busquedas"].pop()
    return d


def guardar(d, gql=None, tok=None):
    from trabajador import finanzas
    gql, tok = gql or finanzas.gql, tok or finanzas.token()
    valor = json.dumps(d, ensure_ascii=False, default=str)[:120_000]
    pon = lambda dueno: gql(tok, "mutation($m: [MetafieldsSetInput!]!) { metafieldsSet(metafields: $m) { userErrors { message } } }",
                            {"m": [{"ownerId": dueno, "namespace": "hogariva", "key": "diagnostico", "type": "json", "value": valor}]})["metafieldsSet"]["userErrors"]
    dueno = gql(tok, "{ shop { id } }", {})["shop"]["id"]
    try:
        mal = pon(dueno)
        if not mal:
            return {"nota": "diagnóstico en la tienda"}
    except Exception as e:
        mal = str(e)
    # sin permiso para escribir en la tienda: en un producto archivado o en borrador, que nadie ve
    ps = gql(tok, "{ products(first: 1, query: \"status:draft OR status:archived\", sortKey: CREATED_AT) { nodes { id } } }", {})["products"]["nodes"]
    if not ps:
        return {"nota": "no se pudo guardar: " + limpio(mal)}
    mal2 = pon(ps[0]["id"])
    return {"nota": "diagnóstico en " + ps[0]["id"] if not mal2 else "no se pudo guardar: " + limpio(mal2)}


def main():
    from trabajador import cola
    json.dump(guardar(armar(cola.conectar())), open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
