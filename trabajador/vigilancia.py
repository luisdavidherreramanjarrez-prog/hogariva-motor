"""Vigilancia del sistema (mejora 14): cada 5 minutos revisa que todo responda y avisa por Telegram
solo cuando algo CAMBIA (se cae, o vuelve). Para no molestar por un parpadeo, una falla se avisa
cuando se repite 2 veces seguidas."""
import json
import shutil
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
SQL = ("CREATE TABLE IF NOT EXISTS bm.vigilancia (nombre text PRIMARY KEY, ok boolean NOT NULL, fallas int NOT NULL DEFAULT 0, "
       "avisado_caida boolean NOT NULL DEFAULT false, detalle text, desde timestamptz DEFAULT now())")
FALLAS_PARA_AVISAR = 2


def web(url, esperado=(200,), timeout=20):
    def f():
        r = requests.get(url, timeout=timeout, allow_redirects=True)
        return r.status_code in esperado, f"HTTP {r.status_code}"
    return f


def chequeos(db):
    def base():
        db.execute("SELECT 1")
        return True, "responde"

    def disco():
        u = shutil.disk_usage("/medios")
        libre = u.free / u.total
        return libre >= 0.10, f"{libre:.0%} libre ({u.free // 2**30} GB)"

    def cola():
        trabadas = db.execute("SELECT count(*) FROM bm.tareas WHERE estado = 'en_curso' AND actualizado < now() - interval '2 hours'").fetchone()[0]
        errores = db.execute("SELECT count(*) FROM bm.errores WHERE fecha > now() - interval '1 hour'").fetchone()[0]
        return trabadas == 0 and errores < 15, f"{trabadas} tareas trabadas · {errores} errores en la última hora"

    return {"Tienda (hogariva.shop)": web("https://hogariva.shop"),
            "Panel y n8n": web("http://n8n:5678/healthz"),
            "Herramientas de Hermes": web("http://herramientas:8300/mcp", esperado=tuple(range(200, 500))),
            "Memoria visual (CLIP)": web("http://memoria:8400/salud"),
            "Base de datos": base, "Disco del servidor": disco, "Cola de tareas": cola}


def revisar(db, checks, enviar):
    db.execute(SQL)
    avisos, estado = [], {}
    for nombre, f in checks.items():
        try:
            ok, det = f()
        except Exception as e:
            ok, det = False, str(e)[:150]
        r = db.execute("SELECT fallas, avisado_caida FROM bm.vigilancia WHERE nombre = %s", (nombre,)).fetchone()
        fallas, avisado = (r or (0, False))
        if ok:
            if avisado:
                avisos.append(f"✅ Volvió: {nombre} ({det})")
            db.execute("INSERT INTO bm.vigilancia (nombre, ok, fallas, avisado_caida, detalle) VALUES (%s, true, 0, false, %s) "
                       "ON CONFLICT (nombre) DO UPDATE SET ok = true, fallas = 0, avisado_caida = false, detalle = EXCLUDED.detalle, "
                       "desde = CASE WHEN bm.vigilancia.ok THEN bm.vigilancia.desde ELSE now() END", (nombre, det))
        else:
            fallas += 1
            avisar_ahora = fallas >= FALLAS_PARA_AVISAR and not avisado
            if avisar_ahora:
                avisos.append(f"🔴 Se cayó: {nombre} — {det}")
            db.execute("INSERT INTO bm.vigilancia (nombre, ok, fallas, avisado_caida, detalle) VALUES (%s, false, %s, %s, %s) "
                       "ON CONFLICT (nombre) DO UPDATE SET ok = false, fallas = EXCLUDED.fallas, avisado_caida = EXCLUDED.avisado_caida, "
                       "detalle = EXCLUDED.detalle, desde = CASE WHEN bm.vigilancia.ok THEN now() ELSE bm.vigilancia.desde END",
                       (nombre, fallas, avisado or avisar_ahora, det))
        estado[nombre] = {"ok": ok, "detalle": det}
    if avisos:
        enviar("Vigilancia del sistema:\n" + "\n".join(avisos))
    return estado, avisos


def main():
    from trabajador import avisar, cola
    with cola.conectar() as db:
        estado, avisos = revisar(db, chequeos(db), avisar.enviar)
    malos = [n for n, e in estado.items() if not e["ok"]]
    json.dump({"nota": "todo responde" if not malos else "con problemas: " + ", ".join(malos), "estado": estado, "avisos": avisos},
              open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
