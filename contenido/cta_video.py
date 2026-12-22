"""22-dic (Luis: "hay veces que un video ya tiene un CTA de comentario; el que se mencione en el video debe ser el mismo; si
no tiene, ahí sí lo creamos nosotros"). Busca, en la voz y en el texto de la pantalla, si el video ya pide comentar una
palabra ("Comment SHELF and I'll send you the link")."""
import re

# después de "comment" pero que no son una palabra clave ("comment below", "comment if you want it")
NO = set("below down here if what your you me my this that it the a an and or for to with on in at now yes no something "
         "anything someone who how where when why which i we they please section box more any some let tell because so as "
         "from is are was were like love just only word words out up".split())
PIDE = re.compile(r"\b(?:comment|type|drop)\s+(?:down\s+below\s+|below\s+)?(?:with\s+)?(?:the\s+)?(?:words?\s+)?"
                  r"[\"'“”‘’«:\s]*([a-z][a-z0-9]{1,14})", re.I)


def en_texto(t, solo_comment=False):
    """La palabra que pide un texto, en mayúsculas, o ''. "type/drop X" solo cuenta si habla de comentarios o de enviar."""
    t = re.sub(r"\s+", " ", str(t or ""))
    for m in PIDE.finditer(t):
        w = m.group(1).lower()
        verbo = m.group(0).split()[0].lower()
        if w in NO:
            continue
        if verbo != "comment" and not re.search(r"\b(comments?|below|dm|send)\b", t[m.end():m.end() + 60], re.I):
            continue
        # "comment" en la voz: tiene que prometer algo después (link, enviar…), si no puede ser charla
        if solo_comment and not re.search(r"\b(send|sent|link|dm|message|info|details|get|below)\b", t[m.end():m.end() + 90], re.I):
            continue
        return w.upper()
    return ""


def en_voz(palabras):
    return en_texto(" ".join(str(p.get("t") or "") for p in palabras or []), solo_comment=True)


PROMPT = """These are frames of one short video, in order. Read ONLY text that was added on screen (captions, stickers).
Does any text ask viewers to COMMENT a specific word or short phrase to get the link or info (e.g. Comment "SHELF" for the
link)? Text printed on products does not count. Answer ONLY JSON:
{"texto": "that on-screen sentence copied exactly, or empty", "palabra": "the word they must comment, copied exactly, or empty"}"""


def cuadros(video, dur, n=8):
    """n capturas repartidas (más hacia el final, donde suele ir el CTA), en JPG."""
    import cv2
    out, cap = [], cv2.VideoCapture(str(video))
    try:
        for i in range(n):
            f = 0.04 + 0.94 * (i / (n - 1)) ** 0.8
            cap.set(cv2.CAP_PROP_POS_MSEC, 1000 * f * max(float(dur or 0), 0.5))
            ok, img = cap.read()
            if not ok:
                continue
            h, w = img.shape[:2]
            e = min(1.0, 960 / max(h, w))
            ok, b = cv2.imencode(".jpg", cv2.resize(img, (int(w * e), int(h * e))), [cv2.IMWRITE_JPEG_QUALITY, 82])
            if ok:
                out.append(b.tobytes())
    finally:
        cap.release()
    return out


def en_pantalla(video, dur, ver=None):
    """(palabra, revisado). revisado=False si no se pudo mirar: entonces no se sabe si ya trae una."""
    try:
        if ver is None:
            import ia
            ver = lambda p, b: ia.ver_json(p, b, max_tokens=150)
        r = ver(PROMPT, cuadros(video, dur))
    except Exception:
        r = None
    if not isinstance(r, dict):
        return "", False
    t = str(r.get("texto") or "")
    w = re.sub(r"[^A-Za-z0-9 ]", "", str(r.get("palabra") or "")).strip()
    # la palabra tiene que estar en la frase, justo después de pedir el comentario: no se confía solo en la IA
    if w and len(w.split()) <= 3 and w.lower() not in NO and re.search(
            r"\b(comment|type|drop)\b.{0,30}\b" + re.escape(w) + r"\b", t, re.I):
        return w.upper(), True
    return en_texto(t), True


def buscar(video, dur, palabras=(), ver=None):
    """{"palabra", "donde", "revisado"}. Manda la pantalla (se lee exacta); la voz puede venir mal escrita."""
    p, ok = en_pantalla(video, dur, ver)
    if p:
        return {"palabra": p, "donde": "pantalla", "revisado": True}
    v = en_voz(palabras)
    return {"palabra": v, "donde": "voz" if v else "", "revisado": ok or bool(v)}
