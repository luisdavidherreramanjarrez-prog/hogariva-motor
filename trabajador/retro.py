"""Retroalimentación propia (aprender de lo que nos pasa, no solo de las decisiones de Luis).

Cada día revisa la última semana y responde tres preguntas con datos, nunca con suposiciones:
1. VIDEOS: de los videos que eligió la búsqueda y volvió a medir (~3 días), ¿cuáles crecieron más y QUÉ tenían
   distinto al principio? (vistas por hora, compartidos, guardados, comentarios, intención de compra, edad).
   Con eso ajusta poco a poco los pesos de la predicción de viralidad (máx ±20% por vez, mínimo 10 videos).
2. EMBUDO: ¿en qué paso se caen los productos? (ya en Instagram, sin proveedor, sin envío, sin intención...).
3. ERRORES: ¿qué falla se repite? (3+ veces en la semana) y si ya se resolvió.

Guarda todo en bm.conocimiento (ámbito 'retro') y los lunes, o cuando se pide, le manda el resumen a Luis.
"""
import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

MIN_VIDEOS = 10
PASO_MAX = 0.20
SENALES = {"vph": "vistas por hora", "comp": "compartidos", "guard": "guardados", "coment": "comentarios",
           "intencion": "intención de compra", "edad": "días que llevaba publicado"}
PESOS_BASE = {"vph": 40, "comp": 25, "guard": 20, "coment": 15}


def _rangos(xs):
    """Rangos con empates promediados (si todos son iguales, no hay correlación que medir)."""
    orden = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(orden):
        j = i
        while j + 1 < len(orden) and xs[orden[j + 1]] == xs[orden[i]]:
            j += 1
        for k in range(i, j + 1):
            r[orden[k]] = (i + j) / 2
        i = j + 1
    return r


def spearman(xs, ys):
    try:
        return round(statistics.correlation(_rangos(xs), _rangos(ys)), 2)
    except statistics.StatisticsError:
        return None


def por_que_crecieron(videos):
    """videos: [{"producto", "crecio", "vph", "comp", "guard", "coment", "intencion", "edad"}].
    Compara la mitad que más creció con la que menos y dice qué señal los separaba."""
    vs = [v for v in videos if v.get("crecio") is not None]
    if len(vs) < MIN_VIDEOS:
        return {"videos": len(vs), "nota": f"todavía pocos videos medidos ({len(vs)} de {MIN_VIDEOS}) para sacar conclusiones"}
    vs.sort(key=lambda v: -v["crecio"])
    mitad = len(vs) // 2
    arriba, abajo = vs[:mitad], vs[-mitad:]
    hallazgos, corr = [], {}
    for k, nombre in SENALES.items():
        par = [(v[k], v["crecio"]) for v in vs if v.get(k) is not None]
        if len(par) < MIN_VIDEOS:
            continue
        corr[k] = spearman([a for a, _ in par], [b for _, b in par])
        a = statistics.median([v[k] for v in arriba if v.get(k) is not None] or [0])
        b = statistics.median([v[k] for v in abajo if v.get(k) is not None] or [0])
        if b > 0 and a / b >= 1.3:
            hallazgos.append(f"los que más crecieron tenían {a / b:.1f} veces más {nombre} al elegirlos")
        elif a > 0 and b / a >= 1.3:
            hallazgos.append(f"los que más crecieron tenían {b / a:.1f} veces MENOS {nombre} al elegirlos")
    return {"videos": len(vs), "mejor": arriba[0]["producto"], "peor": abajo[-1]["producto"],
            "correlaciones": corr, "hallazgos": hallazgos}


def ajustar_pesos(pesos, correlaciones):
    """Sube el peso de lo que de verdad predijo el crecimiento y baja lo que no. Pasos chicos (±20% máx) y la suma
    siempre 100: el sistema aprende sin dar bandazos por una semana rara."""
    nuevos = {}
    for k, w in pesos.items():
        r = correlaciones.get(k)
        f = 1.0 if r is None else 1 + max(-PASO_MAX, min(PASO_MAX, r * PASO_MAX * 2))
        nuevos[k] = max(5.0, w * f)
    total = sum(nuevos.values())
    return {k: round(v * 100 / total, 1) for k, v in nuevos.items()}


CAIDAS = [("ya estaba en Instagram", r"instagram"), ("sin proveedor igual al video", r"ning[uú]n proveedor|sin proveedor|no encontr"),
          ("sin envío a México", r"env[ií]o certificado|no sirve para m[eé]xico"), ("las IA no respondieron", r"ia no respond|sin cupo"),
          ("el lector de TikTok falló", r"lector de tiktok|no pude abrir"), ("no está en CJ y no se pudo pedir", r"no est[aá] en cj")]


def embudo(validaciones, busquedas):
    """Dónde se caen los productos en la última semana."""
    g = [x for r in validaciones for x in ((r or {}).get("gestor") or []) if not x.get("reintentar")]
    pasaron = sum(1 for x in g if x.get("estado") == "validado")
    caidas = Counter()
    for x in g:
        if x.get("estado") == "validado":
            continue
        m = str(x.get("motivo") or "").lower()
        caidas[next((n for n, p in CAIDAS if re.search(p, m)), "otro motivo")] += 1
    busq = Counter()
    for r in busquedas:
        for k, n in ((r or {}).get("motivos") or {}).items():
            busq[k] += n
    return {"validados": len(g), "pasaron": pasaron, "caidas": caidas.most_common(5), "descartes_busqueda": busq.most_common(5)}


def errores_repetidos(filas, minimo=3):
    """filas: [{"proceso", "mensaje", "resuelto"}]. Agrupa por proceso + el comienzo del mensaje (sin números)."""
    c, abiertos = Counter(), Counter()
    for f in filas:
        k = (f.get("proceso") or "?", re.sub(r"\d+", "#", str(f.get("mensaje") or ""))[:70])
        c[k] += 1
        if not f.get("resuelto"):
            abiertos[k] += 1
    return [{"proceso": p, "error": m, "veces": n, "sin_resolver": abiertos[(p, m)]} for (p, m), n in c.most_common() if n >= minimo]


def texto(r):
    v, e, er = r["videos"], r["embudo"], r["errores"]
    ls = ["🧠 Lo que aprendí esta semana (con datos, no suposiciones):"]
    if v.get("hallazgos"):
        ls.append(f"📈 Videos ({v['videos']} medidos): " + "; ".join(v["hallazgos"][:3]) + f". Mejor: {v['mejor']}.")
    else:
        ls.append("📈 Videos: " + (v.get("nota") or "ninguna señal separó claramente a los que crecieron."))
    if r.get("pesos_nuevos"):
        ls.append("⚖️ Ajusté la predicción de viralidad: " + " · ".join(f"{SENALES[k]} {w}" for k, w in r["pesos_nuevos"].items()))
    if e["validados"]:
        ls.append(f"🧪 Validación: pasaron {e['pasaron']} de {e['validados']}. Se cayeron por: "
                  + ", ".join(f"{n} ({c})" for n, c in e["caidas"]) + ".")
    if e["descartes_busqueda"]:
        ls.append("🔎 La búsqueda descartó sobre todo por: " + ", ".join(f"{n} ({c})" for n, c in e["descartes_busqueda"][:3]) + ".")
    if er:
        ls.append("⚠️ Errores que se repiten: " + "; ".join(f"{x['proceso']}: {x['error']} ×{x['veces']}"
                                                         + (" (sin resolver)" if x["sin_resolver"] else "") for x in er[:3]) + ".")
    else:
        ls.append("✅ Ningún error se repitió 3 veces.")
    if e["caidas"] and e["caidas"][0][0] == "ya estaba en Instagram":
        ls.append("🔧 Propuesta: la causa principal es Instagram; el modo fresco se activa solo si pasa la mitad.")
    return "\n".join(ls)


SQL = """
CREATE TABLE IF NOT EXISTS bm.pesos_prediccion (fecha timestamptz NOT NULL DEFAULT now(), pesos jsonb NOT NULL, evidencia jsonb);
ALTER TABLE IF EXISTS bm.video_fotos ADD COLUMN IF NOT EXISTS intencion numeric;
"""


def videos_medidos(db):
    db.execute(SQL)
    filas = db.execute("""
      SELECT p.producto, p.vistas, p.compartidos, p.guardados, p.comentarios, p.intencion,
             extract(epoch FROM (p.tomada - p.creado)) / 3600 AS horas,
             (SELECT max(f.vistas) FROM bm.video_fotos f WHERE f.video_id = p.video_id AND f.tomada > p.tomada + interval '60 hours') AS final
      FROM bm.video_fotos p
      WHERE p.prediccion IS NOT NULL AND p.tomada > now() - interval '30 days'""").fetchall()
    out = []
    for prod, vis, comp, guard, com, inten, h, final in filas:
        vis = int(vis or 0)
        if not vis or final is None or h is None:
            continue
        out.append({"producto": prod, "crecio": (int(final) - vis) / vis, "vph": vis / max(1.0, float(h)),
                    "comp": int(comp or 0) / vis, "guard": int(guard or 0) / vis, "coment": int(com or 0) / vis,
                    "intencion": None if inten is None else float(inten), "edad": float(h) / 24})
    return out


def pesos_actuales(db):
    db.execute(SQL)
    f = db.execute("SELECT pesos FROM bm.pesos_prediccion ORDER BY fecha DESC LIMIT 1").fetchone()
    return dict(f[0]) if f else dict(PESOS_BASE)


def main():
    import datetime as dt
    import os
    from trabajador import cola
    datos = json.loads(os.environ.get("TAREA_DATOS") or "{}")
    with cola.conectar() as db:
        v = por_que_crecieron(videos_medidos(db))
        nuevos = None
        if v.get("correlaciones"):
            antes = pesos_actuales(db)
            nuevos = ajustar_pesos(antes, v["correlaciones"])
            if nuevos != antes:
                db.execute("INSERT INTO bm.pesos_prediccion (pesos, evidencia) VALUES (%s, %s)",
                           (json.dumps(nuevos), json.dumps({"antes": antes, **v}, default=str)))
            else:
                nuevos = None
        val = [r[0] for r in db.execute("SELECT resultado FROM bm.tareas WHERE tipo = 'validar_links' AND resultado IS NOT NULL "
                                        "AND actualizado > now() - interval '7 days'").fetchall()]
        bus = [r[0] for r in db.execute("SELECT resultado FROM bm.tareas WHERE tipo = 'descubrir' AND resultado IS NOT NULL "
                                        "AND actualizado > now() - interval '7 days'").fetchall()]
        errs = [{"proceso": p, "mensaje": m, "resuelto": rs} for p, m, rs in db.execute(
            "SELECT proceso, mensaje, resuelto FROM bm.errores WHERE fecha > now() - interval '7 days'").fetchall()]
        r = {"videos": v, "pesos_nuevos": nuevos, "embudo": embudo(val, bus), "errores": errores_repetidos(errs)}
        r["texto"] = texto(r)
        db.execute("DELETE FROM bm.conocimiento WHERE ambito = 'retro'")
        db.execute("INSERT INTO bm.conocimiento (tipo, enunciado, ambito, evidencia) VALUES ('observacion', %s, 'retro', %s)",
                   (r["texto"], json.dumps(r, ensure_ascii=False, default=str)))
    lunes = dt.datetime.now(dt.timezone.utc).weekday() == 0
    r["avisar"] = bool(lunes or datos.get("avisar") == "si")
    r["nota"] = r["texto"].split("\n")[1][:200]
    print(r["texto"])
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
