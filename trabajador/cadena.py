"""Vigila lo que Luis aprueba y arranca la cadena: producto publicado en Shopify → preparar su video para IG y FB.

Lee la tabla "Productos publicados" de n8n. Por cada producto con video de TikTok y link de la tienda crea una tarea
preparar_video (una sola vez por video: la clave lo garantiza aunque esto corra cada 10 minutos).
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from trabajador import n8n_tablas  # noqa: E402

DIAS = 30


def id_video(url):
    m = re.search(r"/video/(\d+)", url or "")
    return m.group(1) if m else re.sub(r"\W+", "", url or "")[-40:]


def siguientes(publicados):
    out = []
    for p in publicados:
        video, link = str(p.get("video") or "").strip(), str(p.get("link_tienda") or "").strip()
        if "tiktok.com" not in video or not link.startswith("http"):
            continue
        vid = id_video(video)
        out.append({"tipo": "preparar_video", "clave": f"cm:preparar:{vid}",
                    "datos": {"video": video, "link": link, "producto": str(p.get("producto") or "")[:120],
                              "pais": p.get("pais") or "", "proveedor": p.get("proveedor") or ""}})
    return out


def main():
    with n8n_tablas.conectar() as db:
        pubs = n8n_tablas.filas(db, "Productos publicados", '"createdAt" > now() - make_interval(days => %s)', (DIAS,))
    sig = siguientes(pubs)
    json.dump({"nota": f"{len(pubs)} publicados en {DIAS} días · {len(sig)} con video para la cadena", "siguientes": sig},
              open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
