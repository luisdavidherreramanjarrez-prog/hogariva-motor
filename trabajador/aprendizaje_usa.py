"""Aprendizaje de Estados Unidos (22-dic). Luis: "que vaya aprendiendo y solucionando cuellos de botella, encontrando lo
que de verdad nos ayuda a crecer y lo que no, lo deseche".

El aprendizaje de Colombia (aprendizaje.py) solo leía la cuenta vieja de Instagram y clientas colombianas. Este es
APARTE (nunca se mezclan mercados) y trabaja con lo que pasa de verdad con NUESTROS videos y ventas en EE. UU.:

1. MIDE. Cada video publicado (Instagram y Facebook, vía Zernio) se mide a las 48 h y otra vez a los 7 días: personas
   alcanzadas, vistas, guardados, compartidos, comentarios. Y las ventas de cada producto en Shopify (desde el 17-dic).
2. DECIDE POR PRODUCTO, con evidencia (nunca por un caso suelto):
   - nuevo: menos de MIN_PUB publicaciones medidas → sale un poco más seguido para juntar datos rápido;
   - ganador: vendió, o despierta mucho más interés que el promedio → sale 3 veces más seguido;
   - en prueba: lo normal;
   - pausado: muchas publicaciones, la gente SÍ lo vio, casi nadie reaccionó y 0 ventas → deja de publicarse (lo que
     no sirve se desecha). No se archiva solo en Shopify: se le avisa a Luis con la evidencia para que él decida.
   Nunca se pausan todos: siempre quedan al menos MIN_ACTIVOS productos saliendo.
3. COMPARA qué funciona mejor (hora, día, red, duración, estilo del gancho, precio, ahorro del Buy 2) y anota la
   diferencia solo con casos suficientes: 'observación' y luego 'confirmado'. Lo confirmado entra solo a los textos
   en inglés. El estilo del gancho se elige así: primero se prueban todos parejo; cuando hay datos, 70 % el que mejor
   funciona y 30 % los otros (para seguir aprendiendo).
4. CUELLO DE BOTELLA. Mira el camino completo (videos en fila → publicar → alcance → interés → comentarios → ventas)
   y dice en qué paso se atasca hoy, qué hace el sistema solo y qué necesita de Luis.
5. AVISA por Telegram (una sola vez por cosa): producto pausado o ganador, algo confirmado, cuello de botella nuevo.

Costo: 0 de IA. Solo llamadas a Zernio y a Shopify.
"""
import datetime as dt
import json
import os
import random
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))
sys.path.insert(0, str(RAIZ / "contenido"))

MEDIOS = Path(os.environ.get("MEDIOS_DIR", "/medios"))
INICIO_USA = "2026-12-17"            # día del traslado a EE. UU. (ventas desde aquí)
HORAS_1, DIAS_2 = 48, 7              # se mide a las 48 h y otra vez a los 7 días
MIN_PUB = 4                          # publicaciones medidas para dejar de ser "nuevo"
MIN_PAUSA = 8                        # publicaciones medidas para poder pausar
ALCANCE_MIN = 300                    # promedio de personas alcanzadas para culpar al producto (si nadie lo vio, no es él)
MIN_ACTIVOS = 3
PESOS = {"ganador": 3.0, "nuevo": 1.5, "en prueba": 1.0, "pausado": 0.0}
MIN_COMPARAR = 6                     # casos por grupo para anotar una diferencia
ESTILOS = {
    "pregunta": "open with a question she would ask herself (e.g. 'Why is my pantry always a mess?')",
    "dolor": "name the everyday annoyance directly, no question (e.g. 'Cabinet chaos every single morning.')",
    "curiosidad": "spark curiosity (e.g. 'The $30 fix my laundry room needed')",
    "numero": "use a concrete number or time saved (e.g. '5 seconds to a clear counter')",
}
DIMS = {"hora": "hora de publicación (NY)", "dia": "día", "red": "red", "duracion": "duración del video",
        "estilo": "estilo del gancho", "precio": "precio Buy 1", "ahorro": "ahorro del Buy 2", "origen": "bodega"}
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
NY = "America/New_York"

SQL = """
CREATE TABLE IF NOT EXISTS bm.usa_medidas (
  ref text PRIMARY KEY, carpeta text, red text, producto text, post_id text, publicado timestamptz,
  atributos jsonb NOT NULL DEFAULT '{}', resultados jsonb, medido timestamptz, veces int NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS bm.usa_decisiones (
  producto text PRIMARY KEY, estado text NOT NULL, peso real NOT NULL, motivo text, evidencia jsonb,
  cambiado timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS bm.usa_aprendizaje (
  clave text PRIMARY KEY, datos jsonb NOT NULL, actualizado timestamptz NOT NULL DEFAULT now());
"""


def preparar_db(db):
    db.execute(SQL)
    return db


# ---------- 1. medir ----------

def tramo(n, cortes, unidad="", antes=""):
    if n is None:
        return None
    for c in cortes:
        if n <= c:
            return f"hasta {antes}{c:g}{unidad}"
    return f"más de {antes}{cortes[-1]:g}{unidad}"


def _fecha(txt):
    for f in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f%z"):
        try:
            return dt.datetime.strptime(str(txt or ""), f)
        except ValueError:
            pass
    return None


def publicaciones(medios=None):
    """Cada publicación de EE. UU. que salió de verdad (con id de Zernio): una por red."""
    out = []
    raiz = Path(medios or MEDIOS)
    if not raiz.is_dir():
        return out
    for mf in raiz.glob("*/manifiesto.json"):
        try:
            m = json.loads(mf.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        try:
            t = json.loads((mf.parent / "textos.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            t = {}
        for k, p in (m.get("publicaciones") or {}).items():
            if not (k.startswith("usa_") and isinstance(p, dict) and p.get("estado") == "publicado" and p.get("id")):
                continue
            fecha = _fecha(p.get("fecha"))
            if not fecha:
                continue
            out.append({"ref": f"{mf.parent.name}:{k[4:]}", "carpeta": mf.parent.name, "red": p.get("red") or k[4:],
                        "post_id": str(p["id"]), "fecha": fecha, "producto": m.get("producto") or "",
                        "duracion": (m.get("origen") or {}).get("duracion"), "estilo": t.get("estilo") or ""})
    return out


def atributos(p, datos=None):
    from zoneinfo import ZoneInfo
    datos = datos or {}
    pr = datos.get("precios") or {}
    b1, b2 = pr.get("buy1"), pr.get("buy2")
    ahorro = round(100 * (1 - b2 / (2 * b1))) if b1 and b2 else None
    f = p["fecha"].astimezone(ZoneInfo(NY))
    return {"hora": f"{f.hour:02d} h", "dia": DIAS[f.weekday()], "red": p.get("red"),
            "duracion": tramo(p.get("duracion"), [15, 30, 60], " s"), "estilo": p.get("estilo") or None,
            "precio": tramo(b1, [25, 40, 60], "", "$"), "ahorro": tramo(ahorro, [25, 35], " %"),
            "origen": "EE. UU." if datos.get("origen", "US") == "US" else "internacional"}


def resultado(met):
    """Interés = comentarios + guardados + compartidos por cada 1.000 personas alcanzadas."""
    alc = int(met.get("reach") or 0)
    acc = int(met.get("comments") or 0) + int(met.get("saved") or 0) + int(met.get("shares") or 0)
    return {"alcance": alc, "vistas": int(met.get("views") or 0), "guardados": int(met.get("saved") or 0),
            "compartidos": int(met.get("shares") or 0), "comentarios": int(met.get("comments") or 0),
            "likes": int(met.get("likes") or 0), "interes": round(acc * 1000 / alc, 2) if alc else 0.0}


def toca_medir(publicado, veces, medido, ahora):
    edad = ahora - publicado
    if veces == 0:
        return edad >= dt.timedelta(hours=HORAS_1)
    if veces == 1:
        return edad >= dt.timedelta(days=DIAS_2) and (medido is None or ahora - medido >= dt.timedelta(days=2))
    return False


def medir(db, ahora=None, medios=None, metricas=None, maximo=60):
    """Anota las publicaciones nuevas y mide las que ya tienen la edad. Devuelve cuántas midió."""
    ahora = ahora or dt.datetime.now(dt.timezone.utc)
    if metricas is None:
        import zernio
        metricas = zernio.metricas
    datos = {t: (d if isinstance(d, dict) else json.loads(d or "{}")) for t, d in
             db.execute("SELECT titulo, datos FROM bm.usa_productos WHERE titulo IS NOT NULL").fetchall()}
    for p in publicaciones(medios):
        db.execute("INSERT INTO bm.usa_medidas (ref, carpeta, red, producto, post_id, publicado, atributos) "
                   "VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (ref) DO UPDATE SET post_id = EXCLUDED.post_id, "
                   "atributos = EXCLUDED.atributos",
                   (p["ref"], p["carpeta"], p["red"], p["producto"], p["post_id"], p["fecha"],
                    json.dumps(atributos(p, datos.get(p["producto"])), ensure_ascii=False)))
    n = 0
    for ref, post_id, publicado, veces, medido in db.execute(
            "SELECT ref, post_id, publicado, veces, medido FROM bm.usa_medidas ORDER BY publicado").fetchall():
        if n >= maximo or not toca_medir(publicado, veces, medido, ahora):
            continue
        try:
            met = metricas(post_id)
        except Exception:
            continue
        db.execute("UPDATE bm.usa_medidas SET resultados = %s, medido = %s, veces = veces + 1 WHERE ref = %s",
                   (json.dumps(resultado(met)), ahora, ref))
        n += 1
    return n


VENTAS = """query($q: String!, $after: String) {
  orders(first: 50, after: $after, query: $q, sortKey: CREATED_AT) {
    nodes { cancelledAt lineItems(first: 30) { nodes { quantity product { title handle }
      originalTotalSet { shopMoney { amount } } } } }
    pageInfo { hasNextPage endCursor } } }"""


def ventas(tok=None, desde=INICIO_USA):
    """{título: {pedidos, unidades, usd}} desde el traslado a EE. UU. (sin cancelados). None si Shopify no responde."""
    from trabajador import finanzas
    try:
        tok = tok or finanzas.token()
        out, after = {}, None
        for _ in range(40):
            d = finanzas.gql(tok, VENTAS, {"q": f"created_at:>={desde}", "after": after})["orders"]
            for o in d["nodes"]:
                if o.get("cancelledAt"):
                    continue
                vistos = set()
                for li in o["lineItems"]["nodes"]:
                    t = (li.get("product") or {}).get("title")
                    if not t:
                        continue
                    v = out.setdefault(t, {"pedidos": 0, "unidades": 0, "usd": 0.0})
                    if t not in vistos:
                        v["pedidos"] += 1
                        vistos.add(t)
                    v["unidades"] += int(li.get("quantity") or 0)
                    v["usd"] += float(((li.get("originalTotalSet") or {}).get("shopMoney") or {}).get("amount") or 0)
            if not d["pageInfo"]["hasNextPage"]:
                break
            after = d["pageInfo"]["endCursor"]
        return out
    except Exception:
        return None


# ---------- 2. decidir por producto ----------

def resumen_productos(db, vts):
    """{producto: {pub, alcance, interes, comentarios, pedidos, ...}} de los productos activos."""
    prods = {}
    for producto, titulo, datos in db.execute(
            "SELECT producto, titulo, datos FROM bm.usa_productos WHERE handle IS NOT NULL").fetchall():
        d = datos if isinstance(datos, dict) else json.loads(datos or "{}")
        if d.get("archivado"):
            continue
        v = (vts or {}).get(titulo) or {}
        prods[producto] = {"titulo": titulo, "pub": 0, "alcance": 0, "acciones": 0, "comentarios": 0,
                           "pedidos": v.get("pedidos", 0), "usd": round(v.get("usd", 0.0), 2)}
    por_titulo = {p["titulo"]: k for k, p in prods.items()}
    for producto, res in db.execute("SELECT producto, resultados FROM bm.usa_medidas WHERE resultados IS NOT NULL").fetchall():
        k = por_titulo.get(producto)
        if not k:
            continue
        r = res if isinstance(res, dict) else json.loads(res)
        p = prods[k]
        p["pub"] += 1
        p["alcance"] += r["alcance"]
        p["acciones"] += r["comentarios"] + r["guardados"] + r["compartidos"]
        p["comentarios"] += r["comentarios"]
    for p in prods.values():
        p["interes"] = round(p["acciones"] * 1000 / p["alcance"], 2) if p["alcance"] else 0.0
        p["alcance_prom"] = round(p["alcance"] / p["pub"]) if p["pub"] else 0
    return prods


def decidir(prods):
    """{producto: (estado, motivo)} con evidencia. Lo que no sirve se pausa; lo que funciona sale más."""
    medidos = [p for p in prods.values() if p["pub"] >= MIN_PUB and p["alcance"]]
    prom = (sum(p["acciones"] for p in medidos) * 1000 / sum(p["alcance"] for p in medidos)) if medidos else 0.0
    out = {}
    for k, p in prods.items():
        if p["pedidos"] > 0:
            out[k] = ("ganador", f"vendió {p['pedidos']} {'pedido' if p['pedidos'] == 1 else 'pedidos'} (${p['usd']:.2f})")
        elif p["pub"] < MIN_PUB:
            out[k] = ("nuevo", f"{p['pub']} de {MIN_PUB} publicaciones medidas: juntando datos")
        elif prom and p["interes"] >= 1.5 * prom:
            out[k] = ("ganador", f"interés {p['interes']:g} por cada 1.000 personas (el promedio es {prom:.1f})")
        elif (p["pub"] >= MIN_PAUSA and prom and p["interes"] <= 0.5 * prom and p["alcance_prom"] >= ALCANCE_MIN):
            out[k] = ("pausado", f"{p['pub']} publicaciones, {p['alcance']:,} personas lo vieron, interés {p['interes']:g} "
                                 f"por cada 1.000 (el promedio es {prom:.1f}) y 0 ventas")
        else:
            out[k] = ("en prueba", f"interés {p['interes']:g} por cada 1.000 personas (promedio {prom:.1f}), 0 ventas"
                      if p["pub"] else "sin medidas todavía")
    # nunca se apaga todo: si quedarían menos de MIN_ACTIVOS saliendo, se reactivan los "menos malos"
    activos = [k for k, (e, _) in out.items() if e != "pausado"]
    if len(activos) < MIN_ACTIVOS:
        for k in sorted((k for k, (e, _) in out.items() if e == "pausado"), key=lambda k: -prods[k]["interes"]):
            if len(activos) >= MIN_ACTIVOS:
                break
            out[k] = ("en prueba", out[k][1] + " — se mantiene para no quedarnos sin productos saliendo")
            activos.append(k)
    return out, round(prom, 2)


def guardar_decisiones(db, decisiones, prods):
    """Guarda y devuelve [(producto, estado_nuevo, motivo)] de lo que CAMBIÓ (para avisar)."""
    antes = dict(db.execute("SELECT producto, estado FROM bm.usa_decisiones").fetchall())
    cambios = []
    for k, (estado, motivo) in decisiones.items():
        db.execute("INSERT INTO bm.usa_decisiones (producto, estado, peso, motivo, evidencia) VALUES (%s,%s,%s,%s,%s) "
                   "ON CONFLICT (producto) DO UPDATE SET estado = EXCLUDED.estado, peso = EXCLUDED.peso, "
                   "motivo = EXCLUDED.motivo, evidencia = EXCLUDED.evidencia, cambiado = CASE WHEN "
                   "bm.usa_decisiones.estado = EXCLUDED.estado THEN bm.usa_decisiones.cambiado ELSE now() END",
                   (k, estado, PESOS[estado], motivo, json.dumps(prods.get(k) or {})))
        if antes.get(k) != estado and estado in ("ganador", "pausado"):
            cambios.append((k, estado, motivo))
    return cambios


def pesos(db):
    """{producto: peso} para la fila (1 si todavía no hay decisiones)."""
    try:
        return {k: float(p) for k, p in db.execute("SELECT producto, peso FROM bm.usa_decisiones").fetchall()}
    except Exception:
        return {}


# ---------- 3. comparar qué funciona ----------

def comparar(registros, minimo=MIN_COMPARAR):
    """Grupos (ej. estilo='pregunta') cuyo interés se separa del promedio, con su evidencia."""
    rs = [r for r in registros if r.get("resultados") and r["resultados"].get("alcance")]
    if len(rs) < minimo * 2:
        return []
    alc = sum(r["resultados"]["alcance"] for r in rs)
    acc = sum(r["resultados"]["interes"] * r["resultados"]["alcance"] / 1000 for r in rs)
    prom = acc * 1000 / alc if alc else 0
    out = []
    for dim, nombre in DIMS.items():
        grupos = {}
        for r in rs:
            v = (r.get("atributos") or {}).get(dim)
            if v:
                grupos.setdefault(v, []).append(r["resultados"])
        validos = {k: xs for k, xs in grupos.items() if len(xs) >= minimo}
        if len(validos) < 2 or not prom:
            continue
        for valor, xs in validos.items():
            a = sum(x["alcance"] for x in xs)
            tasa = sum(x["interes"] * x["alcance"] / 1000 for x in xs) * 1000 / a if a else 0
            rel = tasa / prom
            if rel >= 1.4 or rel <= 0.7:
                out.append({"dimension": dim, "nombre": nombre, "valor": valor, "tasa": round(tasa, 2), "casos": len(xs),
                            "promedio": round(prom, 2), "mejor": rel > 1,
                            "tipo": "confirmado" if len(xs) >= minimo * 3 else "observacion"})
    return sorted(out, key=lambda h: (h["tipo"] != "confirmado", -abs(h["tasa"] - h["promedio"])))


def enunciado(h):
    return (f"{h['nombre'].capitalize()} «{h['valor']}» funciona {'MEJOR' if h['mejor'] else 'PEOR'}: "
            f"{h['tasa']:g} de interés por cada 1.000 personas contra {h['promedio']:g} de promedio ({h['casos']} publicaciones)")


def elegir_estilo(registros, azar=None):
    """Estilo del gancho del próximo video: primero todos parejo; con datos, 70 % el mejor y 30 % los otros."""
    azar = azar or random.Random()
    usos, alc, acc = {e: 0 for e in ESTILOS}, {e: 0 for e in ESTILOS}, {e: 0.0 for e in ESTILOS}
    for r in registros:
        e = (r.get("atributos") or {}).get("estilo")
        if e not in ESTILOS:
            continue
        usos[e] += 1
        res = r.get("resultados") or {}
        if res.get("alcance"):
            alc[e] += res["alcance"]
            acc[e] += res["interes"] * res["alcance"] / 1000
    if min(usos.values()) < MIN_COMPARAR:  # todavía probando: el menos usado
        return min(ESTILOS, key=lambda e: (usos[e], list(ESTILOS).index(e)))
    mejor = max(ESTILOS, key=lambda e: (acc[e] / alc[e]) if alc[e] else 0)
    return mejor if azar.random() < 0.7 else azar.choice([e for e in ESTILOS if e != mejor])


def estilo_para_video():
    """Para preparar.py: nunca falla (sin base de datos devuelve None y se escribe como siempre)."""
    try:
        from trabajador import cola
        with cola.conectar() as db:
            preparar_db(db)
            return elegir_estilo(registros(db))
    except Exception:
        return None


def lecciones_en():
    """Lo CONFIRMADO en EE. UU., para el prompt de los textos en inglés. '' si no hay nada."""
    try:
        from trabajador import cola
        with cola.conectar() as db:
            fs = db.execute("SELECT enunciado FROM bm.conocimiento WHERE ambito = 'usa' AND tipo = 'confirmado' "
                            "ORDER BY actualizado DESC LIMIT 5").fetchall()
    except Exception:
        return ""
    if not fs:
        return ""
    return ("WHAT ALREADY WORKS WITH OUR US AUDIENCE (measured, in Spanish; follow it when it applies):\n"
            + "\n".join(f"- {e}" for (e,) in fs))


def registros(db):
    return [{"atributos": a if isinstance(a, dict) else json.loads(a or "{}"),
             "resultados": (r if isinstance(r, dict) else json.loads(r)) if r else None}
            for a, r in db.execute("SELECT atributos, resultados FROM bm.usa_medidas").fetchall()]


def guardar_hallazgos(db, hallazgos):
    """Reemplaza lo aprendido (se recalcula con TODO). Devuelve los confirmados nuevos."""
    antes = {e for (e,) in db.execute("SELECT enunciado FROM bm.conocimiento WHERE ambito = 'usa' AND tipo = 'confirmado'")}
    db.execute("DELETE FROM bm.conocimiento WHERE ambito = 'usa'")
    nuevos = []
    for h in hallazgos:
        e = enunciado(h)
        db.execute("INSERT INTO bm.conocimiento (tipo, enunciado, ambito, evidencia, veces_confirmado) "
                   "VALUES (%s, %s, 'usa', %s, %s)", (h["tipo"], e, json.dumps(h, ensure_ascii=False),
                                                      h["casos"] if h["tipo"] == "confirmado" else 0))
        if h["tipo"] == "confirmado" and e not in antes:
            nuevos.append(e)
    return nuevos


# ---------- 4. cuello de botella ----------

def embudo(db, prods, ahora):
    regs = [r for r in registros(db) if r["resultados"]]
    fila = db.execute("SELECT count(*) FROM bm.usa_videos v JOIN bm.usa_productos p ON p.producto = v.producto "
                      "AND NOT coalesce((p.datos->>'archivado')::boolean, false) WHERE v.estado = 'pendiente'").fetchone()[0]
    salieron = db.execute("SELECT count(*) FROM bm.usa_videos WHERE publicado > %s",
                          (ahora - dt.timedelta(days=3),)).fetchone()[0]
    return {"fila": fila, "dias_fila": round(fila / 4, 1), "salieron_3d": salieron, "medidas": len(regs),
            "alcance": sum(r["resultados"]["alcance"] for r in regs),
            "acciones": sum(r["resultados"]["comentarios"] + r["resultados"]["guardados"] + r["resultados"]["compartidos"]
                            for r in regs),
            "comentarios": sum(r["resultados"]["comentarios"] for r in regs),
            "pedidos": sum(p["pedidos"] for p in prods.values()), "usd": round(sum(p["usd"] for p in prods.values()), 2)}


def errores_publicar(medios, ahora, dias=3):
    ok = mal = 0
    raiz = Path(medios or MEDIOS)
    for mf in (raiz.glob("*/manifiesto.json") if raiz.is_dir() else []):
        try:
            m = json.loads(mf.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for k, p in (m.get("publicaciones") or {}).items():
            if not k.startswith("usa_") or not isinstance(p, dict):
                continue
            f = _fecha(p.get("fecha")) or dt.datetime.fromtimestamp(mf.stat().st_mtime, dt.timezone.utc)
            if ahora - f > dt.timedelta(days=dias):
                continue
            if p.get("estado") == "publicado":
                ok += 1
            elif p.get("estado") in ("error", "no configurada"):
                mal += 1
    return ok, mal


def cuellos(e, ok, mal, decisiones):
    """Pasos del camino que están fallando, en orden (el primero es el cuello principal). Cada uno dice qué hace el
    sistema solo y qué necesita de Luis."""
    out = []
    if e["dias_fila"] < 3:
        out.append({"paso": "videos en fila", "grave": e["dias_fila"] < 1,
                    "que": f"solo quedan {e['fila']} videos en fila (≈{e['dias_fila']:g} días)",
                    "solo": "la búsqueda de productos y videos corre sola cada 30 minutos",
                    "tu": "si en 1 día no sube, revisa en el panel de búsqueda que haya productos aprobados"})
    if ok + mal >= 4 and mal / (ok + mal) > 0.2:
        out.append({"paso": "publicar", "grave": True, "que": f"{mal} de {ok + mal} publicaciones fallaron en 3 días",
                    "solo": "reintenta lo pasajero y el especialista de redes lo diagnostica",
                    "tu": "mira en el panel (Videos) el error y revisa que Instagram y Facebook sigan conectados en Zernio"})
    if e["medidas"] >= 10:
        prom_alc = e["alcance"] / e["medidas"]
        if prom_alc < 200:
            out.append({"paso": "alcance", "grave": prom_alc < 80,
                        "que": f"cada video llega a {prom_alc:.0f} personas en promedio: casi nadie los ve",
                        "solo": "prueba estilos de gancho distintos y da más turnos a lo que mejor funciona",
                        "tu": "las cuentas nuevas tardan en arrancar: no borres videos; si en 2 semanas sigue igual, "
                              "pensemos en historias o en una pequeña prueba pagada"})
        interes = e["acciones"] * 1000 / e["alcance"] if e["alcance"] else 0
        if interes < 5:
            out.append({"paso": "interés", "grave": interes < 2,
                        "que": f"la gente los ve pero casi no reacciona ({interes:.1f} por cada 1.000)",
                        "solo": "pausa los productos que no despiertan interés y da más turnos a los que sí",
                        "tu": "nada por ahora: el sistema va descartando"})
        if e["comentarios"] >= 30 and e["pedidos"] == 0:
            out.append({"paso": "ventas", "grave": True,
                        "que": f"{e['comentarios']} comentarios y 0 ventas: piden pero no compran",
                        "solo": "el asistente responde los DMs con el link y el precio",
                        "tu": "revisa en Mensajes qué preguntan y dónde se quedan (precio, envío o confianza)"})
    pausados = sum(1 for est, _ in decisiones.values() if est == "pausado")
    if pausados:
        out.append({"paso": "productos", "grave": False, "que": f"{pausados} productos pausados por no funcionar",
                    "solo": "ya no se publican",
                    "tu": "archívalos en Shopify si estás de acuerdo; hacen falta productos nuevos que los reemplacen"})
    return out


# ---------- 5. avisar ----------

def avisos(db, cambios, nuevos, principal, prods, hoy):
    from trabajador import avisar, semana
    msgs = []
    for k, estado, motivo in cambios:
        t = (prods.get(k) or {}).get("titulo") or k
        if semana.marcar(db, f"usa_apr:{estado}:{k}"):
            msgs.append(("🏆 Ganador: sale 3 veces más seguido" if estado == "ganador" else
                         "⏸️ Pausado: ya no se publica") + f"\n«{t}» — {motivo}")
    for e in nuevos:
        if semana.marcar(db, f"usa_apr:conf:{e[:120]}"):
            msgs.append(f"✅ Confirmado en EE. UU.\n{e}")
    if principal and semana.marcar(db, f"usa_apr:cuello:{principal['paso']}:{hoy}"):
        msgs.append(f"🚧 Cuello de botella hoy: {principal['paso']}\n{principal['que']}\n"
                    f"Lo que hace el sistema solo: {principal['solo']}\nLo que necesito de ti: {principal['tu']}")
    for m in msgs:
        try:
            avisar.enviar("🧠 Aprendizaje EE. UU.\n" + m)
        except Exception:
            pass
    return len(msgs)


def correr(db, ahora=None, medios=None, metricas=None, vts=None, avisar_luis=True):
    ahora = ahora or dt.datetime.now(dt.timezone.utc)
    preparar_db(db)
    medidos = medir(db, ahora, medios, metricas)
    vts = ventas() if vts is None else vts
    prods = resumen_productos(db, vts)
    dec, prom = decidir(prods)
    cambios = guardar_decisiones(db, dec, prods)
    hall = comparar(registros(db))
    nuevos = guardar_hallazgos(db, hall)
    e = embudo(db, prods, ahora)
    ok, mal = errores_publicar(medios, ahora)
    cs = cuellos(e, ok, mal, dec)
    principal = next((c for c in cs if c["grave"]), cs[0] if cs else None)
    estado = {"embudo": e, "cuellos": cs, "principal": principal, "promedio_interes": prom, "ventas_ok": vts is not None,
              "medidos_ahora": medidos, "hallazgos": len(hall), "fecha": ahora.isoformat()}
    db.execute("INSERT INTO bm.usa_aprendizaje (clave, datos) VALUES ('estado', %s) ON CONFLICT (clave) DO UPDATE "
               "SET datos = EXCLUDED.datos, actualizado = now()", (json.dumps(estado, ensure_ascii=False, default=str),))
    n = avisos(db, cambios, nuevos, principal, prods, f"{ahora:%Y-%m-%d}") if avisar_luis else 0
    return {"medidos": medidos, "cambios": len(cambios), "hallazgos": len(hall), "confirmados_nuevos": len(nuevos),
            "cuello": (principal or {}).get("paso"), "avisos": n}


def main():
    from trabajador import cola
    with cola.conectar() as db:
        r = correr(db)
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
