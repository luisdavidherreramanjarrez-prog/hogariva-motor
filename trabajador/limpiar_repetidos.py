"""Lo que Luis rechazó no vuelve a aparecer, y nunca hay dos tarjetas del mismo producto (11-dic).

Pasaba que un producto rechazado volvía a Revisar (otra validación del mismo video o del mismo proveedor) y Luis tenía
que rechazarlo otra vez. Corre cada 3 minutos, antes de mandar tarjetas:

1. Si un PENDIENTE es el mismo producto que uno que Luis ya RECHAZÓ (mismo video o mismo proveedor), se rechaza solo
   con el motivo "ya lo rechazaste antes (Nº X): <tu motivo>".
2. Si hay varios PENDIENTES del mismo producto, queda el más nuevo y los viejos se cierran ("tarjeta vieja").
3. Si un PENDIENTE es un producto que YA está aprobado o en la tienda (mismo video, mismo proveedor o el mismo nombre),
   se cierra como "NO PASÓ: ya está en tu tienda" — nunca se publica dos veces (Luis, 11-dic). No cuenta como rechazo
   tuyo, así la IA no aprende nada raro de eso.
"""
import re


def clave_video(u):
    m = re.search(r"/video/(\d+)", str(u or ""))
    return "v" + m.group(1) if m else ""


def clave_proveedor(u):
    u = str(u or "")
    m = re.search(r"aliexpress\.[a-z.]+/item/(\d+)", u) or re.search(r"-p-(\d+)", u)
    return "p" + m.group(1) if m else ""


def claves(f):
    return {k for k in (clave_video(f.get("video")), clave_proveedor(f.get("proveedor_link"))) if k}


def _palabras(t):
    import unicodedata
    t = "".join(c for c in unicodedata.normalize("NFKD", str(t or "").lower()) if not unicodedata.combining(c))
    return {w for w in re.findall(r"[a-z0-9]+", t) if len(w) > 2}


def mismo_nombre(a, b, umbral=0.8):
    x, y = _palabras(a), _palabras(b)
    return bool(x and y) and len(x & y) / len(x | y) >= umbral


def decidir(filas):
    """[(id, motivo, estado)] de los PENDIENTES que hay que cerrar. filas: todas las del tablero de las últimas semanas."""
    rechazados, en_tienda = {}, {}
    for f in filas:
        e = str(f.get("estado") or "").upper()
        if e == "RECHAZADO":
            for k in claves(f):
                rechazados.setdefault(k, f)
        elif e in ("APROBADO", "PUBLICADO"):
            for k in claves(f):
                en_tienda.setdefault(k, f)
    aprobados = list({id(f): f for f in en_tienda.values()}.values()) + [
        f for f in filas if str(f.get("estado") or "").upper() in ("APROBADO", "PUBLICADO") and not claves(f)]
    cerrar, vistos = [], {}
    pend = [f for f in filas if str(f.get("estado") or "").upper() == "PENDIENTE"]
    for f in sorted(pend, key=lambda x: -int(x["id"])):  # el más nuevo primero
        ks = claves(f)
        ya = next((en_tienda[k] for k in ks if k in en_tienda), None) or \
            next((a for a in aprobados if mismo_nombre(a.get("producto"), f.get("producto"))), None)
        if ya:
            cerrar.append((int(f["id"]), f"Ya está en tu tienda (Nº {ya['id']} · {str(ya.get('producto') or '')[:60]}): no se "
                                         "publica dos veces. Este video sirve como otro video del mismo producto.", "NO PASÓ"))
            continue
        previo = next((rechazados[k] for k in ks if k in rechazados), None)
        if previo:
            m = str(previo.get("motivo_rechazo") or "").strip()
            cerrar.append((int(f["id"]), f"Ya lo rechazaste antes (Nº {previo['id']})" + (f": {m}" if m else ""), "RECHAZADO"))
            continue
        nuevo = next((vistos[k] for k in ks if k in vistos), None)
        if nuevo:
            cerrar.append((int(f["id"]), f"Tarjeta vieja: la reemplaza la Nº {nuevo}", "RECHAZADO"))
            continue
        for k in ks:
            vistos[k] = int(f["id"])
    return cerrar


def main(log=print):
    from trabajador import n8n_tablas
    with n8n_tablas.conectar() as db:
        t = db.execute("SELECT id FROM data_table WHERE name = %s", ("Candidatos supervisor",)).fetchone()
        if not t:
            return 0
        tabla = f"data_table_user_{t[0]}"
        fs = n8n_tablas.filas(db, "Candidatos supervisor", "\"createdAt\" > now() - interval '60 days'", (), limite=2000)
        cerrar = decidir(fs)
        cols = {r[0] for r in db.execute("SELECT column_name FROM information_schema.columns WHERE table_name = %s", (tabla,))}
        for i, motivo, estado in cerrar:
            sets = ["estado = %s"] + (["motivo_rechazo = %s"] if "motivo_rechazo" in cols else []) \
                + (['"updatedAt" = now()'] if "updatedAt" in cols else [])
            db.execute(f'UPDATE "{tabla}" SET {", ".join(sets)} WHERE id = %s AND upper(estado) = \'PENDIENTE\'',
                       ((estado, motivo, i) if "motivo_rechazo" in cols else (estado, i)))
            log(f"  cerrado Nº {i}: {motivo}")
    return len(cerrar)
