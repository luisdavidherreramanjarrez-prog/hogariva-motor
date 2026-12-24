"""24-dic (Luis: "tienes que estar al tanto de todo… optimizar para que el sistema pueda llevar a cabo sus procesos").
Cada recurso con cupo se reparte ANTES de gastarlo, para que una parte del sistema no deje sin nada a las demás.
  IA que mira fotos: los dos modelos gratis que rinden dan 500 consultas al día cada uno (se renuevan a las 3 a. m. de Colombia).
  ScrapeCreators y CJ: se guarda cuánto queda y cuánto se gastó hoy; si no alcanza para 7 días, se avisa una vez al día.
Si la base no contesta no se frena nada: el control nunca puede tumbar el trabajo."""
import datetime as dt
import os
import time

REPARTO = {"busqueda_exacta": 450, "cruces": 300, "video_igual": 150}   # examen final, cruces, juez antes de publicar
OTROS = 100                                                              # todo lo demás junto
TOTAL = sum(REPARTO.values()) + OTROS
_cache = {}


def dia():
    from zoneinfo import ZoneInfo
    return f"{dt.datetime.now(ZoneInfo('America/Los_Angeles')):%Y-%m-%d}"


def tarea():
    return os.environ.get("TIPO_TAREA") or "otro"


def _db():
    try:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from trabajador import cola
        db = cola.conectar()
        db.execute("CREATE TABLE IF NOT EXISTS bm.gasto_gratis (dia text, tarea text, modelo text, n int NOT NULL DEFAULT 0, PRIMARY KEY (dia, tarea, modelo))")
        db.execute("CREATE TABLE IF NOT EXISTS bm.recursos (nombre text, dia text, queda bigint, mas bigint, visto timestamptz DEFAULT now(), avisado boolean DEFAULT false, PRIMARY KEY (nombre, dia))")
        return db
    except Exception:
        return None


def gastado(db, t):
    """Consultas de hoy de esta parte (las que no tienen cupo propio comparten el de OTROS)."""
    q = "SELECT coalesce(sum(n), 0) FROM bm.gasto_gratis WHERE dia=%s AND modelo NOT LIKE 'gemma%%' AND "
    if t in REPARTO:
        return db.execute(q + "tarea=%s", (dia(), t)).fetchone()[0]
    return db.execute(q + "NOT (tarea = ANY(%s))", (dia(), list(REPARTO))).fetchone()[0]


def quedan(t=None):
    """Consultas que le quedan hoy a esta parte; None si no se sabe."""
    t = t or tarea()
    v = _cache.get(t)
    if v and time.time() - v[0] < 20:
        return v[1]
    db = _db()
    if db is None:
        return None
    try:
        with db:
            q = max(0, REPARTO.get(t, OTROS) - gastado(db, t))
    except Exception:
        return None
    _cache[t] = (time.time(), q)
    return q


def puede():
    q = quedan()
    return q is None or q > 0


def anota(modelo):
    db = _db()
    if db is None:
        return
    try:
        with db:
            db.execute("INSERT INTO bm.gasto_gratis (dia, tarea, modelo, n) VALUES (%s,%s,%s,1) ON CONFLICT (dia, tarea, modelo) DO UPDATE SET n=bm.gasto_gratis.n + 1", (dia(), tarea(), modelo))
    except Exception:
        pass


def queda(nombre, valor, cada=120):
    """Anota cuánto queda de un servicio (como mucho cada dos minutos)."""
    if time.time() - _cache.get("q:" + nombre, 0) < cada:
        return
    _cache["q:" + nombre] = time.time()
    db = _db()
    if db is None:
        return
    try:
        with db:
            db.execute("INSERT INTO bm.recursos (nombre, dia, queda, mas) VALUES (%s,%s,%s,%s) ON CONFLICT (nombre, dia) DO UPDATE SET queda=EXCLUDED.queda, mas=greatest(bm.recursos.mas, EXCLUDED.queda), visto=now()",
                       (nombre, dia(), int(valor), int(valor)))
    except Exception:
        pass


def dias_que_alcanza(db, nombre):
    """(queda, gasto de un día, días que alcanza) con el día que más gastó de los últimos 4."""
    fs = db.execute("SELECT queda, mas - queda FROM bm.recursos WHERE nombre=%s ORDER BY dia DESC LIMIT 4", (nombre,)).fetchall()
    if not fs:
        return None
    gasto = max(g for _, g in fs)
    return fs[0][0], gasto, round(fs[0][0] / gasto, 1) if gasto else None


def avisar_si_no_alcanza(db, enviar):
    """ScrapeCreators es lo único que se acaba y hay que recargar: se avisa con una semana de tiempo, una vez al día."""
    r = dias_que_alcanza(db, "scrapecreators")
    if not r or r[2] is None or r[2] >= 7:
        return False
    if not db.execute("UPDATE bm.recursos SET avisado=true WHERE nombre='scrapecreators' AND dia=(SELECT max(dia) FROM bm.recursos WHERE nombre='scrapecreators') AND NOT avisado RETURNING 1").fetchone():
        return False
    enviar(f"⚠️ Créditos para buscar videos: quedan {r[0]} y se gastan unos {r[1]} al día. Alcanzan para {r[2]} días. Cuando puedas, recarga ScrapeCreators.")
    return True
