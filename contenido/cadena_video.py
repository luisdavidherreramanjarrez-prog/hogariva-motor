"""Paso 2 de la cadena: baja el video de TikTok del producto aprobado y lo deja listo como Reel
(subtítulos, portada, texto con "Comenta PRECIO" y el link de la tienda con su marca de origen para medir ventas)."""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ.parent / "motor"))
import preparar  # noqa: E402

MEDIOS = Path(os.environ.get("MEDIOS_DIR", "/medios"))


def slug(texto, vid):
    s = re.sub(r"[^a-z0-9]+", "-", texto.lower().encode("ascii", "ignore").decode()).strip("-")[:40]
    return f"{s or 'video'}-{vid[-6:]}"


def link_medible(link, carpeta):
    sep = "&" if "?" in link else "?"
    return f"{link}{sep}utm_source=instagram&utm_medium=reel&utm_campaign={carpeta}"


def bajar(url):
    if url.startswith("file://"):  # pruebas
        return Path(url[7:].split("?")[0]).read_bytes()
    os.environ.setdefault("HG_CLAVE", os.environ.get("HG_CLAVE", "x"))
    import tiktok
    return tiktok.bajar_mp4(url)


def paquete_de(vid):
    try:
        import escucha
        return escucha.leer(vid)
    except Exception:
        return None


def main():
    d = json.loads(os.environ.get("TAREA_DATOS") or "{}")
    video, link = d.get("video", ""), d.get("link", "")
    m = re.search(r"/video/(\d+)", video)
    vid = m.group(1) if m else re.sub(r"\W", "", video)[-12:]
    carpeta = slug(d.get("producto", ""), vid)
    salida = MEDIOS / carpeta
    if (salida / "reel.mp4").exists() and (salida / "manifiesto.json").exists():
        r = {"nota": "ya estaba preparado", "carpeta": carpeta}
    else:
        mp4 = bajar(video)
        if not mp4:
            json.dump({"nota": "no pude bajar el video de TikTok (se reintenta)"}, open("resultado.json", "w"))
            sys.exit(1)
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "v.mp4"
            f.write_bytes(mp4)
            prod = {"titulo": d.get("producto") or "Producto Hogariva", "url": link_medible(link, carpeta)}
            pq = paquete_de(vid)
            if pq:  # lo que dijeron las clientas en los comentarios (E5): ángulo, su lenguaje y lo que les frena
                prod["lo_que_dicen_las_clientas"] = {k: pq[k] for k in ("angulo", "promesa", "lenguaje_clienta", "casos_de_uso",
                                                                         "top_objeciones", "gancho_instagram") if pq.get(k)}
            m = preparar.preparar(f, prod, salida)
        r = {"nota": f"video listo: {m.get('pasos')}", "carpeta": carpeta}
    r["siguientes"] = [{"tipo": "publicar_video", "clave": f"cm:publicar:{carpeta}", "datos": {"carpeta": carpeta},
                        "en_horario": True}]
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
