"""Aprende de las decisiones de Luis (Blueprint 8): qué aprueba y qué rechaza, y por qué.

Lee "Candidatos supervisor" de n8n y guarda en bm.conocimiento observaciones con su evidencia
(cuántos casos, tasa de aprobación por tramo). Nunca convierte un caso aislado en regla:
solo se anota un patrón con al menos MIN_CASOS decisiones, y siempre como 'observación' (no 'confirmado').
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from trabajador import n8n_tablas, cola  # noqa: E402

MIN_CASOS = 5
APROBADOS = {"APROBADO", "PUBLICADO"}
RECHAZADOS = {"RECHAZADO", "DESCARTADO"}


def numero(v):
    t = str(v or "").lower().replace(".", "").replace(",", ".").strip()
    m = re.search(r"[\d.]+", t)
    if not m:
        return None
    n = float(m.group())
    return n * 1000 if "mil" in t else n * 1_000_000 if "mill" in t else n


def tramos(decisiones, campo, cortes, nombre, unidad=""):
    grupos = {}
    for d in decisiones:
        n = numero(d.get(campo))
        if n is None:
            continue
        etiqueta = next((f"hasta {c:g}{unidad}" for c in cortes if n <= c), f"más de {cortes[-1]:g}{unidad}")
        g = grupos.setdefault(etiqueta, [0, 0])
        g[0] += d["ok"]
        g[1] += 1
    return [{"tramo": k, "aprobados": a, "casos": n, "tasa": round(a / n, 2)} for k, (a, n) in grupos.items() if n >= MIN_CASOS]


def analizar(filas):
    ds = []
    for f in filas:
        e = str(f.get("estado") or "").upper()
        if e in APROBADOS | RECHAZADOS:
            ds.append({**f, "ok": int(e in APROBADOS)})
    out = {"decisiones": len(ds), "aprobados": sum(d["ok"] for d in ds)}
    if len(ds) < MIN_CASOS:
        out["nota"] = f"todavía pocas decisiones ({len(ds)}); se necesitan {MIN_CASOS} para ver patrones"
        return out, []
    out["tasa_general"] = round(out["aprobados"] / len(ds), 2)
    motivos = Counter(str(d.get("motivo_rechazo") or "").strip().lower()[:80] for d in ds if not d["ok"] and d.get("motivo_rechazo"))
    out["motivos_rechazo"] = motivos.most_common(5)
    patrones = []
    for campo, cortes, nombre, u in (("puntaje", [50, 65, 80], "puntaje del sistema", ""),
                                     ("precio_cop", [60000, 90000, 130000], "precio en COP", ""),
                                     ("envio_usd", [3, 6, 10], "envío", " USD"),
                                     ("vistas", [50000, 300000, 1000000], "vistas del video", "")):
        t = tramos(ds, campo, cortes, nombre, u)
        if len(t) >= 2:
            mejor, peor = max(t, key=lambda x: x["tasa"]), min(t, key=lambda x: x["tasa"])
            if mejor["tasa"] - peor["tasa"] >= 0.25:
                patrones.append({"enunciado": f"Luis aprueba más cuando el {nombre} está en '{mejor['tramo']}' "
                                              f"({mejor['tasa']:.0%} de {mejor['casos']}) que en '{peor['tramo']}' "
                                              f"({peor['tasa']:.0%} de {peor['casos']})", "campo": campo, "tramos": t})
    for motivo, n in motivos.most_common(3):
        if n >= 3 and motivo:
            patrones.append({"enunciado": f"Motivo de rechazo frecuente: '{motivo}' ({n} veces)", "campo": "motivo_rechazo"})
    return out, patrones


def guardar(db, resumen, patrones):
    db.execute("DELETE FROM conocimiento WHERE ambito = 'decisiones_luis' AND tipo = 'observacion'")
    db.execute("INSERT INTO conocimiento (tipo, enunciado, ambito, evidencia) VALUES ('observacion', %s, 'decisiones_luis', %s)",
               (f"Resumen de decisiones: {resumen.get('aprobados', 0)} aprobados de {resumen.get('decisiones', 0)}", json.dumps(resumen)))
    for p in patrones:
        db.execute("INSERT INTO conocimiento (tipo, enunciado, ambito, evidencia) VALUES ('observacion', %s, 'decisiones_luis', %s)",
                   (p["enunciado"], json.dumps(p, ensure_ascii=False)))


def main():
    with n8n_tablas.conectar() as n8n:
        filas = n8n_tablas.filas(n8n, "Candidatos supervisor", limite=2000)
    resumen, patrones = analizar(filas)
    with cola.conectar() as db:
        try:
            from trabajador import tendencias
            a = tendencias.acierto(db)
            if a.get("correlacion") is not None:
                patrones.append({"enunciado": f"Predicción de viralidad: correlación {a['correlacion']} con lo que de verdad creció "
                                              f"en 72 h ({a['videos_medidos']} videos). {a['nota']}", "campo": "prediccion"})
        except Exception as e:
            print("no pude medir el acierto:", e)
        guardar(db, resumen, patrones)
    json.dump({"nota": f"{resumen['decisiones']} decisiones · {len(patrones)} patrones", "resumen": resumen,
               "patrones": [p["enunciado"] for p in patrones]}, open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
