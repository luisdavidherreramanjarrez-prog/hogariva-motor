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


def avisar_listo(carpeta, m, salida):
    """Telegram: el video editado (link para verlo o bajarlo), el caption, la palabra y el texto del DM."""
    try:
        sys.path.insert(0, str(RAIZ.parent))
        from trabajador import avisar
        base = os.environ.get("MEDIOS_URL", "").rstrip("/")
        e = m.get("edicion") or {}
        if salida is None:
            avisar.enviar(f"🎬 {m.get('producto')}: no se pudo editar. " + "; ".join(m.get("avisos") or [])[:600])
            return
        t = json.loads((salida / "textos.json").read_text(encoding="utf-8"))
        ls = [f"🎬 Video editado listo: {m.get('producto')}",
              f"▶️ Verlo / bajarlo: {base}/{carpeta}/reel.mp4" if base else "",
              f"🔑 Palabra: {e.get('palabra')} · 🌎 {', '.join(e.get('paises') or []) or 'sin países'}"
              + (f" · 🎁 bienvenida −{e.get('descuento')} %" if e.get("descuento") else ""),
              "🧹 Limpieza: " + ("; ".join(e.get("limpieza") or []) or "no había menciones de otras tiendas"),
              "✅ " + str((m.get("pasos") or {}).get("verificacion") or ""),
              "\n📝 Caption:\n" + str(t.get("descripcion", "")) + "\n" + str(t.get("cta", "")) + "\n" + " ".join(t.get("hashtags") or []),
              "\n💬 DM automático (Meta, comentario → DM con la palabra " + str(e.get("palabra")) + "):\n" + str(t.get("dm", ""))]
        ls += ["⚠️ " + a for a in (m.get("avisos") or [])]
        avisar.enviar("\n".join(x for x in ls if x))
    except Exception as ex:
        print("no pude avisar por Telegram:", ex)


PROMPT_IA = """Mira estas 4 capturas de un video de redes sociales que vende un producto para el hogar.
¿El video (personas, manos, objetos o escenas) fue GENERADO con IA (Sora, Veo/Flow, Kling, Runway, avatares de IA)?
La edición normal NO cuenta: cortes, filtros, textos, stickers, música o subtítulos no lo hacen "IA".
Señales de IA: manos o dedos raros, texto deformado, objetos que se derriten o cambian de forma, piel de plástico,
movimientos imposibles, fondos que cambian. Si no estás seguro, responde "duda".
Responde SOLO JSON: {"ia": "si" | "no" | "duda", "por_que": "máximo 15 palabras"}"""


def detectar_ia(video_url, mp4, d):
    """16-dic (Luis): un video hecho con IA DEBE salir con la etiqueta "Hecho con IA" (si no, Instagram no lo recomienda);
    los que no, sin etiqueta. (es_ia, motivo). Orden: lo que dijo Luis → la etiqueta oficial de TikTok → la IA mirando
    4 capturas (Haiku, centavos). Solo se etiqueta con un "sí" claro."""
    if str(d.get("ia") or d.get("flow") or "").lower() in ("true", "si", "sí", "1"):
        return True, "video hecho con IA (Flow) que mandaste tú"
    import tiktok
    if "tiktok.com" in str(video_url):
        try:
            if tiktok.es_video_ia(video_url) is True:
                return True, "TikTok lo tiene marcado como contenido generado con IA"
        except Exception:
            pass
    try:
        import ia
        caps = tiktok.fotogramas(mp4)
        if caps:
            r = ia.ver_json(PROMPT_IA, caps, max_tokens=150)
            if isinstance(r, dict) and str(r.get("ia")).lower() in ("si", "sí"):
                return True, "la IA lo vio generado con IA: " + str(r.get("por_que") or "")[:80]
            if isinstance(r, dict):
                return False, "no es IA (" + str(r.get("por_que") or r.get("ia") or "")[:80] + ")"
    except Exception as e:
        return False, f"no pude revisar si es IA ({str(e)[:60]}): sale sin etiqueta"
    return False, "no es IA"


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
            if d.get("usa"):  # 18-dic: Estados Unidos: en inglés, sin rótulos ni subtítulos en español, sin DM
                prod.update(idioma="en", leads=False, portada=d.get("portada") or "", escucha=d.get("escucha") or {}, hechos=d.get("hechos") or "",
                            palabra=d.get("palabra") or os.environ.get("PALABRA_USA", "LINK"))  # 22-dic: la palabra del producto
                prod["es_ia"], prod["ia_motivo"] = detectar_ia(video, mp4, d)
                m = preparar.preparar(f, prod, salida, subtitulos=False)
                pq = None
            else:
                pq = paquete_de(vid)
            if not d.get("usa") and not pq:  # validación manual (sin escucha): se escucha al aprobar, para el ángulo, las objeciones y el copy
                try:
                    import escucha
                    import ia
                    cs = escucha.comentarios(video)
                    pq = escucha.paquete(cs, producto=d.get("producto", ""), ia=ia)
                    escucha.guardar(vid, video, d.get("producto", ""), pq)
                except Exception as e:
                    print("no pude escuchar los comentarios:", str(e)[:100])
            if not d.get("usa") and pq:  # lo que dijeron las clientas en los comentarios (E5): ángulo, su lenguaje y lo que les frena
                prod["lo_que_dicen_las_clientas"] = {k: pq[k] for k in ("angulo", "promesa", "lenguaje_clienta", "casos_de_uso",
                                                                         "top_objeciones", "gancho_instagram") if pq.get(k)}
                prod["gancho"] = pq.get("gancho_instagram") or ""
            if not d.get("usa"):
                prod["gancho"] = d.get("gancho") or prod.get("gancho", "")
            try:  # el social listening también va a la página del producto en la tienda
                import copy_tienda
                import edicion
                h = edicion.handle_de(link)
                if h and pq and not d.get("usa"):
                    print("copy de la tienda:", copy_tienda.aplicar(h, pq))
            except Exception as e:
                print("no pude poner el copy en la tienda:", str(e)[:120])
            if not d.get("usa"):
                prod["palabra"] = d.get("palabra") or None
                prod["es_ia"], prod["ia_motivo"] = detectar_ia(video, mp4, d)
                m = preparar.preparar(f, prod, salida)
        if m.get("estado") == "descartado":
            r = {"nota": "video descartado: " + "; ".join(m.get("avisos") or []), "carpeta": carpeta, "descartado": True}
            avisar_listo(carpeta, m, None)
            json.dump(r, open("resultado.json", "w"), ensure_ascii=False)
            return
        r = {"nota": f"video listo: {m.get('pasos')}", "carpeta": carpeta}
        avisar_listo(carpeta, m, salida)
    # 15-dic: los reels del sistema de la semana ya llegan en su franja (11:30 / 5:30): se publican apenas están listos
    r["siguientes"] = [{"tipo": "publicar_video", "clave": f"cm:publicar:{carpeta}" + (f":{d.get('cuenta')}" if d.get("usa") else ""),
                        "datos": {"carpeta": carpeta, **({"semana": True} if d.get("inmediato") else {}),
                                  **({"usa": True, "cuenta": d.get("cuenta") or "A"} if d.get("usa") else {})},
                        **({} if d.get("inmediato") else {"en_horario": True})}]
    json.dump(r, open("resultado.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
