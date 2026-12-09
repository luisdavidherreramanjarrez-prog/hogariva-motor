"""Cola de tareas de Hogariva en el servidor.

Toma tareas de bm.tareas (tomar_tarea / fallar_tarea del esquema), corre el script del
motor que corresponde y guarda el resultado. Reemplaza a GitHub Actions: lo que antes era
"correr gestor.yml" ahora es una fila en la cola.
"""
import json, os, socket, subprocess, sys, time, threading, datetime as dt
from pathlib import Path

RAIZ = Path(os.environ.get("MOTOR_DIR", Path(__file__).resolve().parent.parent))
WORKER = f"trabajador:{socket.gethostname()}"

# tipo de tarea -> (script, minutos máximos, campos de "datos" que pasan como variables)
TIPOS = {
    "validar_links":      ("motor/gestor.py", 90, {"links": "LINKS", "publicar": "PUBLICAR",
                                                   "reanalizar": "REANALIZAR", "intento": "INTENTO"}),
    "radar":              ("motor/radar.py", 60, {"busqueda": "BUSQUEDA"}),
    "vigilante":          ("motor/vigilante.py", 30, {}),
    "paises":             ("motor/paises.py", 30, {"productos": "PRODUCTOS"}),
    "aliexpress":         ("motor/aliexpress.py", 30, {}),
    "fotos":              ("motor/fotos.py", 30, {"fotos": "FOTOS", "pids": "PIDS"}),
    "cj_fotos":           ("motor/cj_fotos.py", 30, {"pids": "PIDS"}),
    "verificar_producto": ("motor/verificar_producto.py", 30, {"productos": "PRODUCTOS"}),
}
MAX_REINTENTOS_GOOGLE = 3

# Trabajos fijos (hora UTC). vigilante.yml corría 11:07 UTC = 6:07 Bogotá.
PROGRAMADAS = [("vigilante", 11, 7)]


def conectar():
    import psycopg
    return psycopg.connect(
        host=os.environ.get("PG_HOST", "postgres"), dbname=os.environ.get("PG_BASE", "hogariva"),
        user=os.environ.get("PG_USUARIO", "hogariva"), password=os.environ["PG_CLAVE"],
        options="-c search_path=bm,public", autocommit=True)


def encolar(db, tipo, datos=None, clave=None, en_minutos=0):
    """Crea una tarea. La misma clave nunca se crea dos veces (idempotente). Devuelve id o None."""
    if tipo not in TIPOS:
        raise ValueError(f"tipo desconocido: {tipo}")
    datos = datos or {}
    clave = clave or f"{tipo}:{dt.datetime.utcnow():%Y%m%d%H%M%S%f}"
    fila = db.execute(
        """INSERT INTO tareas (tipo, clave, datos, proximo_intento)
           VALUES (%s, %s, %s, now() + make_interval(mins => %s))
           ON CONFLICT (clave) DO NOTHING RETURNING id""",
        (tipo, clave, json.dumps(datos), en_minutos)).fetchone()
    return fila[0] if fila else None


def variables(tipo, datos):
    env = dict(os.environ)
    for campo, var in TIPOS[tipo][2].items():
        if datos.get(campo) not in (None, ""):
            v = datos[campo]
            env[var] = " ".join(v) if isinstance(v, list) else str(v)
    return env


def ejecutar(tipo, datos):
    """Corre el script. Devuelve (ok, resultado_dict, mensaje)."""
    script, minutos, _ = TIPOS[tipo]
    salida = RAIZ / "resultado.json"
    salida.unlink(missing_ok=True)
    try:
        p = subprocess.run([sys.executable, script], cwd=RAIZ, env=variables(tipo, datos),
                           capture_output=True, text=True, timeout=minutos * 60)
    except subprocess.TimeoutExpired:
        return False, {}, f"tardó más de {minutos} min"
    resultado = {}
    if salida.exists():
        try:
            resultado = json.loads(salida.read_text(encoding="utf-8"))
        except ValueError:
            pass
    resultado["registro"] = (p.stdout + p.stderr)[-4000:]
    return p.returncode == 0, resultado, (p.stderr or p.stdout)[-500:]


def reintentos_google(tipo, datos, resultado):
    """gestor.py marca 'reintentar' en los links que Google no dejó revisar: van a otra tarea en 30 min."""
    if tipo != "validar_links":
        return None
    links = [x["link"] for x in resultado.get("gestor", []) if x.get("reintentar")]
    intento = int(datos.get("intento") or 0) + 1
    if not links or intento > MAX_REINTENTOS_GOOGLE:
        return None
    return {**datos, "links": " ".join(links), "reanalizar": "si", "intento": str(intento)}


def una_vuelta(db):
    """Toma y procesa una tarea. Devuelve True si había algo que hacer."""
    t = db.execute("SELECT id, tipo, datos FROM tomar_tarea(%s, %s, %s)",
                   (WORKER, list(TIPOS), 100)).fetchone()
    if not t:
        return False
    tid, tipo, datos = t
    ok, resultado, mensaje = ejecutar(tipo, datos or {})
    if ok:
        db.execute("UPDATE tareas SET estado='hecha', resultado=%s, tomada_por=NULL, tomada_hasta=NULL WHERE id=%s",
                   (json.dumps(resultado, ensure_ascii=False), tid))
        nuevo = reintentos_google(tipo, datos or {}, resultado)
        if nuevo:
            encolar(db, tipo, nuevo, clave=f"{tipo}:reintento:{tid}", en_minutos=30)
    else:
        db.execute("UPDATE tareas SET resultado=%s WHERE id=%s", (json.dumps(resultado, ensure_ascii=False), tid))
        db.execute("SELECT fallar_tarea(%s, 'temporal', %s)", (tid, mensaje or "falló"))
    print(f"[{dt.datetime.utcnow():%H:%M}] tarea {tid} {tipo}: {'ok' if ok else 'falló'}", flush=True)
    return True


def programar(db, ahora=None):
    ahora = ahora or dt.datetime.utcnow()
    for tipo, h, m in PROGRAMADAS:
        if (ahora.hour, ahora.minute) >= (h, m):
            encolar(db, tipo, clave=f"{tipo}:diario:{ahora:%Y-%m-%d}")


def bucle():
    while True:
        try:
            with conectar() as db:
                while True:
                    programar(db)
                    if not una_vuelta(db):
                        time.sleep(15)
        except Exception as e:  # base caída o reinicio: esperar y volver a conectar
            print("error de conexión:", e, flush=True)
            time.sleep(30)


if __name__ == "__main__":
    if os.environ.get("COLA_API", "1") == "1":
        import uvicorn
        from trabajador.api import crear_app
        threading.Thread(target=bucle, daemon=True).start()
        uvicorn.run(crear_app(conectar, os.environ["COLA_CLAVE"]), host="0.0.0.0", port=8200, log_level="warning")
    else:
        bucle()
