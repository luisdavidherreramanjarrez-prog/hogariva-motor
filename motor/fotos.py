"""Ordena las fotos de un producto: primero la más limpia (sin texto, sin diagramas, producto en uso en una casa).

Entrada: FOTOS = JSON [{"productId": "gid://shopify/Product/..", "imgs": ["url1", "url2", ...], "video": "link de TikTok (opcional)"}]
Regla: mínimo 4 fotos. Si el proveedor trae menos, se completan con las mejores escenas del video
(nítidas, distintas entre sí y SIN texto encima). Si aun así no llega a 4, el producto pasa a borrador.
(las urls en el mismo orden en que están las fotos del producto en Shopify).
Salida: le manda a n8n el orden nuevo y n8n reordena las fotos en Shopify.
"""
import base64
import json
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(__file__))
import ia  # noqa: E402
import tiktok  # noqa: E402

MINIMO, META = 4, 6

import rutas  # noqa: E402
N8N = rutas.fotos_orden()

PROMPT = (
    "Eres la directora de arte de una tienda de productos para el hogar para mujeres de 30+. "
    "Te doy {n} fotos de un mismo producto, numeradas desde 0 en el orden en que llegan. Para cada una responde: "
    "texto=true si tiene letras, palabras o números sobrepuestos (en cualquier idioma, incluido chino o inglés); "
    "diagrama=true si es un dibujo técnico, medidas, flechas o etiquetas de partes; "
    "uso=true si se ve el producto usado en una casa real o por una persona; "
    "fondo=true si el fondo es limpio y bonito; calidad de 1 a 5 (nitidez, luz, que se entienda el producto). "
    'Responde SOLO este JSON: {{"fotos":[{{"i":0,"texto":false,"diagrama":false,"uso":true,"fondo":true,"calidad":4}}]}}'
)


def puntaje(f):
    return (3 * bool(f.get("uso")) + 1 * bool(f.get("fondo")) + float(f.get("calidad") or 0)
            - 5 * bool(f.get("texto")) - 5 * bool(f.get("diagrama")))


def ordenar(imgs):
    partes, idx = [], []
    for i, u in enumerate(imgs[:10]):
        b = ia.bajar_imagen(u)
        j = ia._a_jpeg(b, 512) if b else None
        if j:
            partes.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(j).decode()}})
            idx.append(i)
    if len(idx) < 2:
        return None
    if len(idx) > 5:
        return una_por_una(imgs)
    partes.insert(0, {"text": PROMPT.format(n=len(idx))})
    for m in ia.GEMINI_VISION:
        o = ia.limpiar_json(ia._gemini(m, partes, timeout=90))
        fs = (o or {}).get("fotos") if isinstance(o, dict) else None
        if isinstance(fs, list) and fs:
            notas = {int(f.get("i", -1)): f for f in fs if isinstance(f, dict)}
            orden = sorted(range(len(idx)), key=lambda k: -puntaje(notas.get(k, {})))
            final = [idx[k] for k in orden] + [i for i in range(len(imgs)) if i not in idx]
            print("  modelo", m, "| notas:", {idx[k]: round(puntaje(notas.get(k, {})), 1) for k in range(len(idx))})
            return final
    print("  la revisión en grupo no respondió: reviso foto por foto")
    return una_por_una(imgs)


PROMPT_UNA = ("Foto de un producto de una tienda para el hogar. Responde SOLO este JSON: "
              '{"texto":false,"diagrama":false,"uso":true,"fondo":true,"calidad":4}. '
              "texto=true si tiene letras o números sobrepuestos (cualquier idioma); diagrama=true si es dibujo técnico, medidas o flechas; "
              "uso=true si se ve usado en una casa real o por una persona; fondo=true si el fondo es limpio y bonito; calidad 1 a 5.")


def nota_una(j):
    parte = {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(j).decode()}}
    for m in ia.GEMINI_VISION:
        o = ia.limpiar_json(ia._gemini(m, [{"text": PROMPT_UNA}, parte], timeout=45))
        if isinstance(o, dict) and "texto" in o:
            return o
    contenido = [{"type": "text", "text": PROMPT_UNA},
                 {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + parte["inline_data"]["data"]}}]
    for m in ia.GROQ_VISION:
        o = ia.limpiar_json(ia._groq(m, contenido))
        if isinstance(o, dict) and "texto" in o:
            return o
    return None


def una_por_una(imgs):
    notas = {}
    for i, u in enumerate(imgs[:10]):
        b = ia.bajar_imagen(u)
        j = ia._a_jpeg(b, 512) if b else None
        o = nota_una(j) if j else None
        if o:
            notas[i] = puntaje(o)
    if len(notas) < 2:
        return None
    print("  notas una por una:", {k: round(v, 1) for k, v in notas.items()})
    orden = sorted(notas, key=lambda k: -notas[k])
    return orden + [i for i in range(len(imgs)) if i not in notas]


def nitidez(im):
    from PIL import ImageFilter, ImageStat
    return ImageStat.Stat(im.convert("L").resize((360, 640)).filter(ImageFilter.FIND_EDGES)).var[0]


def escenas_del_video(video, cuantas):
    """Las mejores escenas del video para usar como foto: nítidas, distintas y sin texto (verificado por IA)."""
    import io, subprocess, tempfile, glob
    from PIL import Image
    mp4 = tiktok.bajar_mp4(video) if video else None
    if not mp4 or cuantas <= 0:
        return []
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "v.mp4")
        open(f, "wb").write(mp4)
        subprocess.run(["ffmpeg", "-v", "quiet", "-y", "-i", f, "-vf", "fps=1,scale='min(1080,iw)':-2", "-frames:v", "60", "-q:v", "3",
                        os.path.join(d, "e%03d.jpg")], timeout=180)
        cuadros = [open(x, "rb").read() for x in sorted(glob.glob(os.path.join(d, "e*.jpg")))]
    cands = []
    for b in cuadros[1:-1] or cuadros:  # el primero y el último suelen ser portada/cierre con texto
        try:
            im = Image.open(io.BytesIO(b)).convert("RGB")
            cands.append((nitidez(im), b, tiktok._huella(im)))
        except Exception:
            pass
    cands.sort(key=lambda x: -x[0])
    distintas = []
    for n, b, h in cands:
        if all(bin(h ^ h2).count("1") / 256.0 >= 0.22 for _, _, h2 in distintas):
            distintas.append((n, b, h))
        if len(distintas) >= 10:
            break
    buenas = []
    for n, b, h in distintas:
        if len(buenas) >= cuantas:
            break
        # Los videos de TikTok casi siempre traen subtítulos: se prueba la escena completa y, si tiene texto,
        # recortes cuadrados (arriba, centro, abajo) para quedarse con la parte limpia. Cada recorte se verifica.
        im = Image.open(io.BytesIO(b)).convert("RGB")
        w, h2 = im.size
        lado = min(w, h2)
        pruebas = [("completa", b)] + [(nom, _jpg(im.crop((0, y, w, y + lado)))) for nom, y in
                                        (("centro", (h2 - lado) // 2), ("arriba", int(h2 * 0.12)), ("abajo", h2 - lado - int(h2 * 0.12)))
                                        if 0 <= y <= h2 - lado]
        for nom, bb in pruebas:
            j = ia._a_jpeg(bb, 512)
            o = nota_una(j) if j else None
            if not o:
                print("  escena sin verificar (la IA no respondió): no se usa")
                break
            ok = not o.get("texto") and not o.get("diagrama") and float(o.get("calidad") or 0) >= 3
            print(f"  escena nitidez {round(n)} [{nom}] -> {'sirve' if ok else 'no sirve'} {o}")
            if ok:
                buenas.append((puntaje(o), bb))
                break
    buenas.sort(key=lambda x: -x[0])
    return [b for _, b in buenas[:cuantas]]


def _jpg(im):
    import io
    o = io.BytesIO()
    im.save(o, "JPEG", quality=90)
    return o.getvalue()


def avisar(cuerpo):
    try:
        r = requests.post(N8N, json=cuerpo, timeout=180)
        print("  n8n:", r.status_code, r.text[:300])
        return r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    except Exception as e:
        print("  no pude avisar a n8n:", e)
        return {}


def main():
    for p in json.loads(os.environ.get("FOTOS") or "[]"):
        pid = p.get("productId")
        imgs = [u for u in p.get("imgs") or [] if u]
        print(pid, "->", len(imgs), "fotos del proveedor")
        extra = [u for u in p.get("extra") or [] if u and u not in imgs][:META - len(imgs)]
        if extra and len(imgs) < META:  # otras fotos del proveedor (ej. las de la descripción de CJ)
            print("  agrego", len(extra), "fotos extra del proveedor")
            avisar({"productId": pid, "agregar": extra})
            imgs += extra
        if len(imgs) < META and p.get("video"):
            falta = META - len(imgs)
            escenas = escenas_del_video(p["video"], falta)
            urls = [u for u in (tiktok._subir_fotograma(b, f"foto_{pid.split('/')[-1]}_{k}") for k, b in enumerate(escenas)) if u]
            if urls:
                print("  agrego", len(urls), "escenas del video")
                avisar({"productId": pid, "agregar": urls})
                imgs += urls
        if len(imgs) < MINIMO:
            print(f"  ✗ solo {len(imgs)} fotos (mínimo {MINIMO}): el producto pasa a borrador")
            avisar({"productId": pid, "borrador": True, "motivo": f"solo {len(imgs)} fotos"})
            try:  # nunca se saca un producto de la tienda sin que Luis se entere (11-dic)
                import sys
                from pathlib import Path
                sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
                from trabajador import avisar as tg
                tg.enviar(f"📷 Pasé a BORRADOR (ya no se ve en la tienda): {p.get('titulo') or p.get('title') or 'un producto'}\n"
                          f"https://admin.shopify.com/store/c4pttu-n2/products/{pid.split('/')[-1]}\n"
                          f"Motivo: solo tiene {len(imgs)} fotos limpias y el mínimo es {MINIMO}. "
                          "Si quieres que vuelva, agrégale fotos en Shopify y ponlo en Activo.")
            except Exception as e:
                print("  no pude avisar por Telegram:", e)
            continue
        orden = ordenar(imgs)
        if not orden or orden == list(range(len(imgs))):
            print("  orden: sin cambios")
            continue
        print("  orden nuevo:", orden)
        avisar({"productId": pid, "orden": orden})


if __name__ == "__main__":
    main()
