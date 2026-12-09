"""Aprendizaje experimental: vuelve a medir los videos que el motor eligió (una foto cada ~24 h por 3 días)
para saber si su predicción de viralidad acertó."""
import json
import os
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))


def main():
    from trabajador import cola, tendencias
    os.environ.setdefault("HG_CLAVE", "x")
    import tiktok
    n = 0
    with cola.conectar() as db:
        for vid, url in tendencias.para_medir(db):
            d = tiktok.tikwm_video(url)
            if d:
                tendencias.guardar_medida(db, vid, url, d)
                n += 1
            time.sleep(1.2)
        a = tendencias.acierto(db)
    json.dump({"nota": f"{n} videos medidos · acierto: {a}", "acierto": a}, open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
