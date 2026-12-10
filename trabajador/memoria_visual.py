"""Guarda en la memoria visual (CLIP) la foto de cada producto que Luis aprobó o rechazó, para que la búsqueda
reconozca después productos parecidos por la imagen. Corre cada 6 horas; solo agrega lo nuevo."""
import json
import os
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
URL = os.environ.get("MEMORIA_URL", "http://memoria:8400")


def tipo_de(estado):
    e = str(estado or "").upper()
    return "aprobado" if e in ("APROBADO", "PUBLICADO") else "rechazado" if e in ("RECHAZADO", "DESCARTADO") else None


def pendientes(filas, ya):
    """(ref, url, tipo, producto, motivo) de cada foto decidida que todavía no está en la memoria."""
    out = []
    for f in filas:
        t = tipo_de(f.get("estado"))
        if not t:
            continue
        for clase, campo in (("c", "imagen"), ("p", "foto_producto")):
            url, ref = str(f.get(campo) or ""), f"{clase}:{f.get('id')}"
            if url.startswith("http") and ref not in ya:
                out.append((ref, url, t, str(f.get("producto") or ""), str(f.get("motivo_rechazo") or "")))
    return out


def main():
    from trabajador import cola, n8n_tablas
    with n8n_tablas.conectar() as n8n:
        filas = n8n_tablas.filas(n8n, "Candidatos supervisor", limite=3000)
    with cola.conectar() as db:
        try:
            ya = {r[0] for r in db.execute("SELECT ref FROM bm.memoria_visual").fetchall()}
        except Exception:
            ya = set()
    nuevos, fallos = 0, 0
    for ref, url, t, prod, mot in pendientes(filas, ya)[:300]:
        try:
            r = requests.post(URL + "/guardar", json={"url": url, "tipo": t, "ref": ref, "producto": prod, "motivo": mot}, timeout=120)
            nuevos += r.status_code == 200
            fallos += r.status_code != 200
        except Exception:
            fallos += 1
    json.dump({"nota": f"memoria visual: {nuevos} fotos nuevas guardadas · {fallos} no se pudieron leer"},
              open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
