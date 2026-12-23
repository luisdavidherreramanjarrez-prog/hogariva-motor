"""Turnos entre procesos: los servicios gratis dejan ~1 consulta por segundo EN TOTAL, y la búsqueda trabaja con varios a la vez."""
import os
import time


def esperar(nombre, seg=1.1):
    try:
        import fcntl
        with open(f"/tmp/.turno_{nombre}", "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.seek(0)
            falta = seg - (time.time() - float(f.read() or 0))
            if 0 < falta <= seg:
                time.sleep(falta)
            f.seek(0)
            f.truncate()
            f.write(str(time.time()))
    except Exception:
        time.sleep(seg)


def guardar(nombre, valor):
    r = f"/tmp/.guardado_{nombre}"
    with os.fdopen(os.open(r, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(valor)


def leer(nombre, horas):
    try:
        r = f"/tmp/.guardado_{nombre}"
        return open(r).read().strip() if time.time() - os.path.getmtime(r) < horas * 3600 else ""
    except OSError:
        return ""


def tomar(nombre, seg):
    """True solo para el primero que lo pide en los últimos `seg` segundos."""
    try:
        import fcntl
        with open(f"/tmp/.turno_{nombre}", "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.seek(0)
            if time.time() - float(f.read() or 0) < seg:
                return False
            f.seek(0)
            f.truncate()
            f.write(str(time.time()))
            return True
    except Exception:
        return True
