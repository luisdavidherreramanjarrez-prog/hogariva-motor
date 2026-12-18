"""Paso 3 de la cadena: publica el Reel en Instagram y Facebook en su horario.
Si falta la app de Meta, la tarea espera (código 75) sin contarse como error, y sale sola cuando haya permisos."""
import json
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))
import publicar  # noqa: E402

MEDIOS = Path(os.environ.get("MEDIOS_DIR", "/medios"))
ESPERAR = 75


def main():
    d = json.loads(os.environ.get("TAREA_DATOS") or "{}")
    if d.get("usa"):  # 18-dic: reels de Estados Unidos, cuenta A o B
        carpeta = MEDIOS / d.get("carpeta", "")
        if not (carpeta / "manifiesto.json").exists():
            json.dump({"nota": "no existe la carpeta del video"}, open("resultado.json", "w"))
            sys.exit(2)
        letra = d.get("cuenta") or "A"
        pubs = publicar.publicar_usa(carpeta, letra)
        est = (pubs.get(f"usa_{letra}") or {}).get("estado")
        json.dump({"nota": f"cuenta {letra}: {est}", "publicaciones": pubs}, open("resultado.json", "w"),
                  ensure_ascii=False, default=str)
        if est == "no configurada":
            sys.exit(ESPERAR)
        if est == "error":
            sys.exit(1)
        return
    # 15-dic (Luis): solo se publican los reels del sistema de la semana (2 al día). Los que quedaron esperando de la
    # cadena vieja (8 esperaban la app de Meta) NO salen: si no, se publicarían todos juntos el mismo día.
    if not d.get("semana") and os.environ.get("SOLO_SEMANA", "si").lower().startswith("s"):
        json.dump({"nota": "no se publica: ahora solo salen los 2 reels diarios del sistema de la semana"},
                  open("resultado.json", "w"), ensure_ascii=False)
        return
    carpeta = MEDIOS / d.get("carpeta", "")
    if not (carpeta / "manifiesto.json").exists():
        json.dump({"nota": "no existe la carpeta del video"}, open("resultado.json", "w"))
        sys.exit(2)
    pubs = publicar.publicar(carpeta)
    estados = {k: v.get("estado") for k, v in pubs.items()}
    r = {"nota": f"publicación: {estados}", "publicaciones": pubs}
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False, default=str)
    if estados.get("instagram") == "no configurada":
        json.dump({**r, "nota": "esperando la app de Meta (falta " +
                   ", ".join(sorted({x for v in pubs.values() for x in v.get("falta", [])})) + ")", "esperar_min": 360},
                  open("resultado.json", "w"), ensure_ascii=False, default=str)
        sys.exit(ESPERAR)
    if estados.get("instagram") == "error" or estados.get("facebook") == "error":
        sys.exit(1)  # la cola reintenta con espera creciente; nunca publica dos veces (publicar lo controla)


if __name__ == "__main__":
    main()
