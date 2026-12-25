"""Módulo de Contenido · deja un video listo para publicar como Reel.

Entrada: un video y los datos verificados del producto (JSON).
Salida (en la carpeta indicada):
  original.<ext>   copia intacta del video recibido
  reel.mp4         1080x1920, 30 fps, H.264, audio normalizado, subtítulos quemados
  subtitulos.srt   lo que se dice en el video, con tiempos
  portada.jpg      fotograma más nítido + frase corta con la marca
  textos.json      descripción, llamada a la acción y hashtags
  manifiesto.json  qué se hizo, con qué parámetros y qué falló

Uso:
  python -m contenido.preparar VIDEO --producto producto.json --salida carpeta
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
FUENTES = RAIZ / "fuentes"
sys.path.insert(0, str(RAIZ.parent / "motor"))

# Marca Hogariva
CREMA, CARBON, TERRACOTA, ARENA = "#F7F1E8", "#2E2724", "#B4583B", "#E8D5C0"
ANCHO, ALTO, FPS = 1080, 1920, 30
MODELO_VOZ = os.environ.get("WHISPER_MODELO", "small")
PALABRA_CLAVE = os.environ.get("PALABRA_CLAVE", "PRECIO")


def _correr(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"{cmd[0]} falló: {r.stderr[-800:]}")
    return r.stdout


def sonda(video):
    """Lo básico del archivo: tamaño, duración, si tiene audio."""
    d = json.loads(_correr(["ffprobe", "-v", "error", "-print_format", "json",
                            "-show_streams", "-show_format", str(video)]))
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    if not v:
        raise ValueError("El archivo no tiene video.")
    w, h = int(v["width"]), int(v["height"])
    rot = 0
    for sd in v.get("side_data_list", []):
        rot = int(sd.get("rotation", 0) or 0)
    if abs(rot) in (90, 270):
        w, h = h, w
    return {
        "ancho": w, "alto": h,
        "duracion": round(float(d["format"]["duration"]), 2),
        "audio": any(s["codec_type"] == "audio" for s in d["streams"]),
        "hdr": v.get("color_transfer") in ("smpte2084", "arib-std-b67"),
    }


# ---------- subtítulos ----------

GROQ_WHISPER = ["whisper-large-v3-turbo", "whisper-large-v3"]


IDIOMA = {"ultimo": None}  # 17-dic: idioma que Whisper detectó en la última transcripción ("spanish", "english"…)


def hay_voz(segmentos):
    """¿Alguien habla de verdad? Con música o ruido Whisper inventa palabras de cualquier idioma, y él mismo dice que no está seguro (medido el
    24-dic: hablando 0,02 a 0,16 de "no es voz" y -0,35 a -0,44 de confianza; con música 0,35 a 0,76 y -0,9 a -1,67). None = no se sabe."""
    xs = [(float(s.get("no_speech_prob") or 0), float(s.get("avg_logprob") or 0)) for s in segmentos or [] if isinstance(s, dict)]
    if not xs:
        return None
    return sum(x for x, _ in xs) / len(xs) < 0.5 and sum(y for _, y in xs) / len(xs) > -0.8


def transcribir_groq(video, detectar=False):
    """Groq Whisper: rápido y gratis (hasta 8 h de audio al día). None si no hay llave o falla (se usa el local).
    detectar=True: no fuerza español; Whisper dice el idioma (queda en IDIOMA["ultimo"])."""
    import os
    import requests
    clave = os.environ.get("GROQ_KEY", "").strip()
    if not clave:
        return None
    audio = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
                            "-c:a", "flac", "-f", "flac", "-"], capture_output=True).stdout
    if len(audio) < 2000 or len(audio) > 24 * 1024 * 1024:
        return None
    for modelo in GROQ_WHISPER:
        try:
            r = requests.post("https://api.groq.com/openai/v1/audio/transcriptions",
                              headers={"Authorization": "Bearer " + clave},
                              files={"file": ("audio.flac", audio, "audio/flac")},
                              data={"model": modelo, **({} if detectar else {"language": "es"}),
                                    "response_format": "verbose_json", "timestamp_granularities[]": ["word", "segment"]}, timeout=120)
            if r.status_code != 200:
                print(f"  oído ({modelo}): HTTP {r.status_code} {r.text[:120]}", flush=True)
                continue
            IDIOMA["ultimo"] = str(r.json().get("language") or "").lower() or None
            IDIOMA["voz"] = hay_voz(r.json().get("segments"))
            palabras = [{"t": str(w.get("word", "")).strip(), "ini": float(w["start"]), "fin": float(w["end"])}
                        for w in (r.json().get("words") or []) if str(w.get("word", "")).strip()]
            return palabras
        except Exception:
            continue
    return None


_ES = re.compile(r"\b(que|de|el|la|los|las|para|con|una|un|es|esto|mira|y|en|mi|por|lo|se|no|muy|tu|te|me|del|al)\b")
_EN = re.compile(r"\b(the|and|this|that|you|your|is|it|for|with|my|so|just|to|of|in|on|what|how|can|look|i)\b")


def es_extranjero(palabras, idioma):
    """17-dic (Luis: "se coló un video en inglés"): True solo si hay voz de verdad (5+ palabras), Whisper dice que no es
    español Y el texto lo confirma (más palabras comunes en inglés que en español). Con música o pocas palabras: False."""
    if len(palabras) < 5 or not idioma or idioma in ("spanish", "es"):
        return False
    t = " " + " ".join(p["t"] for p in palabras).lower() + " "
    return len(_EN.findall(t)) > len(_ES.findall(t))


def transcribir_con_idioma(video):
    """(palabras, idioma). Sin forzar español, para saber si el video habla en otro idioma."""
    IDIOMA["ultimo"] = None
    p = transcribir_groq(video, detectar=True)
    if p is not None:
        return p, IDIOMA["ultimo"]
    return transcribir(video, detectar=True), IDIOMA["ultimo"]


def transcribir(video, detectar=False):
    """Palabras con sus tiempos. Lista vacía si no hay voz. Primero Groq; si no se puede, faster-whisper local."""
    p = None if detectar else transcribir_groq(video)
    if p is not None:
        return p
    import numpy as np
    from faster_whisper import WhisperModel
    # El audio lo saca ffmpeg (16 kHz, mono) para no depender de la versión de PyAV
    crudo = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
                            "-f", "f32le", "-"], capture_output=True, check=True).stdout
    audio = np.frombuffer(crudo, dtype=np.float32)
    if audio.size < 16000:
        return []
    modelo = WhisperModel(MODELO_VOZ, device="cpu", compute_type="int8")
    segmentos, inf_w = modelo.transcribe(audio, language=None if detectar else "es", word_timestamps=True,
                                         vad_filter=True, beam_size=5)
    if detectar:
        IDIOMA["ultimo"] = {"es": "spanish", "en": "english"}.get(getattr(inf_w, "language", None), getattr(inf_w, "language", None))
        segmentos = list(segmentos)
        IDIOMA["voz"] = hay_voz([{"no_speech_prob": s.no_speech_prob, "avg_logprob": s.avg_logprob} for s in segmentos])
    palabras = []
    for s in segmentos:
        for p in s.words or []:
            t = p.word.strip()
            if t:
                palabras.append({"t": t, "ini": float(p.start), "fin": float(p.end)})
    return palabras


def agrupar(palabras, max_letras=30, max_seg=2.6):
    """Junta palabras en frases cortas que se leen de un vistazo."""
    frases, actual = [], []
    for p in palabras:
        texto = " ".join(x["t"] for x in actual + [p])
        if actual and (len(texto) > max_letras or p["fin"] - actual[0]["ini"] > max_seg):
            frases.append(actual)
            actual = []
        actual.append(p)
        largo = len(" ".join(x["t"] for x in actual))
        if re.search(r"[.!?…]$", p["t"]) or (p["t"].endswith(",") and largo >= 12):
            frases.append(actual)
            actual = []
    if actual:
        frases.append(actual)
    # una palabra suelta al final se une a la frase anterior si cabe
    if len(frases) > 1 and len(frases[-1]) == 1:
        junta = " ".join(x["t"] for x in frases[-2] + frases[-1])
        if len(junta) <= max_letras + 8:
            ultima = frases.pop()
            frases[-1] = frases[-1] + ultima
    return [{"texto": " ".join(x["t"] for x in f), "ini": f[0]["ini"], "fin": f[-1]["fin"]}
            for f in frases]


def _hms(s, sep):
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}".replace(".", sep)


def escribir_srt(frases, ruta):
    with open(ruta, "w", encoding="utf-8") as f:
        for i, c in enumerate(frases, 1):
            f.write(f"{i}\n{_hms(c['ini'], ',')} --> {_hms(c['fin'], ',')}\n{c['texto']}\n\n")


def escribir_ass(frases, ruta):
    """Estilo de marca: DM Sans gruesa, blanca con borde oscuro, sobre la zona que tapa la app."""
    def t(s):
        h, s = divmod(s, 3600)
        m, s = divmod(s, 60)
        return f"{int(h)}:{int(m):02d}:{s:05.2f}"
    cab = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
        "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Marca,DM Sans,92,&H00FFFFFF,&H00FFFFFF,&H00242729,&H64000000,-1,0,0,0,100,100,0,0,1,"
        "7,0,2,80,80,600,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(cab)
        for c in frases:
            f.write(f"Dialogue: 0,{t(c['ini'])},{t(c['fin'])},Marca,,0,0,0,,{c['texto']}\n")


# ---------- video ----------

MUSICA_DIR = Path(__file__).resolve().parent / "musica"


def elegir_musica(semilla=""):
    """Una canción de fondo de contenido/musica/ (sin derechos de autor). Cambia según el video para no repetir siempre
    la misma. None si la carpeta está vacía."""
    pistas = sorted(p for p in MUSICA_DIR.glob("*") if p.suffix.lower() in (".mp3", ".m4a", ".wav", ".ogg"))
    if not pistas:
        return None
    return pistas[sum(map(ord, str(semilla))) % len(pistas)]


def llena_pantalla(ancho, alto, natural=False):
    """True si el video se puede mostrar a pantalla completa (recortando un poco los lados). 21-dic (Luis, EE. UU.):
    en modo natural un 3:4 o 4:5 también llena, porque el fondo desenfocado hace que se note editado."""
    r = ancho / alto
    if abs(r - ANCHO / ALTO) < 0.03:
        return True
    return natural and r <= 0.8


def color_natural(video, duracion):
    """21-dic: corrección de color SUAVE que se adapta a cada video (mide 6 fotogramas). Solo arregla lo que está
    mal: oscuro → un poco más de luz; lavado → un poco más de color; saturado de más → lo baja. Nunca un "filtro".
    Devuelve el filtro eq de ffmpeg, o "" si el video ya está bien."""
    try:
        import cv2
        import numpy as np
    except Exception:
        return ""
    cap = cv2.VideoCapture(str(video))
    lum, sat = [], []
    for i in range(6):
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.2, duracion * (i + 0.5) / 6) * 1000)
        ok, f = cap.read()
        if not ok or f is None:
            continue
        f = cv2.resize(f, (160, 284))
        hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
        lum.append(float(np.mean(hsv[:, :, 2])) / 255)
        sat.append(float(np.mean(hsv[:, :, 1])) / 255)
    cap.release()
    if not lum:
        return ""
    return ajuste_eq(sum(lum) / len(lum), sum(sat) / len(sat))


def ajuste_eq(luz, color):
    """luz y color promedio (0-1) → filtro eq suave. Cambios pequeños a propósito: que no se note."""
    gamma, saturacion, contraste = 1.0, 1.0, 1.0
    if luz < 0.38:
        gamma = round(min(1.18, 1 + (0.38 - luz) * 1.2), 3)
    elif luz > 0.78:
        gamma = round(max(0.92, 1 - (luz - 0.78) * 0.6), 3)
    if color < 0.18:
        saturacion = round(min(1.15, 1 + (0.18 - color) * 1.2), 3)
    elif color > 0.55:
        saturacion = round(max(0.9, 1 - (color - 0.55) * 0.6), 3)
    if 0.3 < luz < 0.75:
        contraste = 1.03
    if (gamma, saturacion, contraste) == (1.0, 1.0, 1.0):
        return ""
    return f"eq=gamma={gamma}:saturation={saturacion}:contrast={contraste}"


def cta_sutil_png(palabra, ruta):
    """21-dic (Luis): CTA sutil para EE. UU., como lo pondría una persona: texto blanco pequeño con sombra suave, sin
    caja ni colores de marca. 'Comment LINK and I'll send it to you'. PNG transparente de 1080x1920."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    texto = f"Comment {palabra} and I'll send it to you"
    f = ImageFont.truetype(str(FUENTES / "DMSans-Bold.ttf"), 50)
    capa = Image.new("RGBA", (ANCHO, ALTO), (0, 0, 0, 0))
    sombra = Image.new("RGBA", (ANCHO, ALTO), (0, 0, 0, 0))
    d, ds = ImageDraw.Draw(capa), ImageDraw.Draw(sombra)
    w = d.textlength(texto, font=f)
    if w > ANCHO - 120:
        f = ImageFont.truetype(str(FUENTES / "DMSans-Bold.ttf"), int(50 * (ANCHO - 120) / w))
        w = d.textlength(texto, font=f)
    x, y = (ANCHO - w) / 2, int(ALTO * 0.70)
    ds.text((x + 2, y + 3), texto, font=f, fill=(0, 0, 0, 170))
    d.text((x, y), texto, font=f, fill=(255, 255, 255, 255))
    Image.alpha_composite(sombra.filter(ImageFilter.GaussianBlur(5)), capa).save(ruta)
    return ruta


def exportar_reel(origen, destino, info, ass=None, ed=None, musica=None, natural=False, color="", cta=None):
    """1080x1920. Si el video no es vertical, lo centra sobre una copia desenfocada (sin recortar el producto).
    ed (edición para leads): corte del final, silencios, tapas difuminadas y rótulos.
    natural (EE. UU., 21-dic): 3:4/4:5 a pantalla completa y corrección de color suave (color = filtro eq)."""
    vertical = llena_pantalla(info["ancho"], info["alto"], natural)
    if vertical:
        cadena = f"[0:v]scale={ANCHO}:{ALTO}:force_original_aspect_ratio=increase,crop={ANCHO}:{ALTO}[v0]"
    else:
        cadena = (f"[0:v]split[a][b];[a]scale={ANCHO}:{ALTO}:force_original_aspect_ratio=increase,"
                  f"crop={ANCHO}:{ALTO},boxblur=24:6[fondo];[b]scale={ANCHO}:{ALTO}:"
                  f"force_original_aspect_ratio=decrease[frente];[fondo][frente]overlay=(W-w)/2:(H-h)/2[v0]")
    entradas, af, ultimo = ["-i", str(origen)], "", "[v0]"
    if ed:
        import edicion
        for png, *_r in ed.get("rotulos") or []:
            entradas += ["-i", png]
        extra, ultimo, af = edicion.filtro(ed.get("silencios") or [], ed.get("tapas") or [], ed.get("rotulos") or [], ed.get("corte"))
        if extra:
            cadena += ";" + extra
    if cta and not (ed or {}).get("rotulos"):  # 21-dic: CTA sutil en el último 40 % del video (o los últimos 4 s), entra suave
        dur = float((ed or {}).get("corte") or info.get("duracion") or 0)
        ini = max(0.0, min(dur * 0.6, dur - 4.0))
        entradas += ["-loop", "1", "-t", f"{max(dur, 1):.2f}", "-i", str(cta)]
        cadena += (f";[1:v]format=rgba,fade=t=in:st={ini:.2f}:d=0.6:alpha=1[cta];"
                   f"{ultimo}[cta]overlay=0:0:enable='gte(t,{ini:.2f})':shortest=1[v1]")
        ultimo = "[v1]"
    cadena += f";{ultimo}fps={FPS}" + (f",{color}" if color else "") + ",format=yuv420p"
    if ass:
        esc = str(ass).replace("\\", "/").replace(":", "\\:")
        cadena += f",subtitles='{esc}':fontsdir='{FUENTES}'"
    cadena += "[v]"
    cmd = ["ffmpeg", "-y", "-v", "error"] + entradas + ["-filter_complex", cadena, "-map", "[v]"]
    if ed and ed.get("corte"):
        cmd += ["-t", str(ed["corte"])]
    if musica:  # 17-dic: audio en otro idioma → se quita y va música de fondo (que suena todo el video y baja al final)
        dur = float(ed.get("corte") if ed and ed.get("corte") else info["duracion"])
        cmd[cmd.index("-filter_complex"):cmd.index("-filter_complex")] = ["-stream_loop", "-1", "-i", str(musica)]
        cmd += ["-map", f"{entradas.count('-i')}:a:0", "-af", f"volume=0.55,afade=t=in:d=0.4,afade=t=out:st={max(dur - 1.2, 0):.2f}:d=1.2,"
                "loudnorm=I=-16:TP=-1.5:LRA=11", "-t", f"{dur:.2f}", "-c:a", "aac", "-b:a", "128k", "-ar", "48000"]
    elif info["audio"]:
        cmd += ["-map", "0:a:0", "-af", (af + "," if af else "") + "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "128k", "-ar", "48000"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-maxrate", "8M", "-bufsize", "16M",
            "-profile:v", "high", "-movflags", "+faststart", str(destino)]
    _correr(cmd)


# ---------- portada ----------

def _fotograma_ffmpeg(video, seg):
    """Respaldo: OpenCV no abre algunos códecs de TikTok (HEVC/AV1); ffmpeg sí. Devuelve la imagen o None."""
    import tempfile
    import cv2
    with tempfile.TemporaryDirectory() as d:
        jpg = Path(d) / "f.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{seg:.2f}", "-i", str(video), "-frames:v", "1", str(jpg)],
                       capture_output=True)
        return cv2.imread(str(jpg)) if jpg.exists() else None


def elegir_fotograma(video, duracion, muestras=12):
    """El fotograma más nítido y bien iluminado del primer 70 % del video."""
    import cv2
    cap = cv2.VideoCapture(str(video))
    abre = cap.isOpened()
    mejor, puntaje_mejor, seg_mejor = None, -1, 0
    for i in range(muestras):
        seg = 0.4 + (max(duracion, 1) * 0.7 - 0.4) * i / max(muestras - 1, 1)
        img = None
        if abre:
            cap.set(cv2.CAP_PROP_POS_MSEC, seg * 1000)
            ok, img = cap.read()
            if not ok:
                img = None
        if img is None:
            img = _fotograma_ffmpeg(video, seg)
        if img is None:
            continue
        gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        nitidez = cv2.Laplacian(gris, cv2.CV_64F).var()
        brillo = gris.mean()
        puntaje = nitidez * (0.3 if brillo < 55 or brillo > 215 else 1.0)
        if puntaje > puntaje_mejor:
            mejor, puntaje_mejor, seg_mejor = img, puntaje, seg
    cap.release()
    if mejor is None:
        raise RuntimeError("No pude leer fotogramas del video (ni con OpenCV ni con ffmpeg).")
    return mejor, round(seg_mejor, 2)


def _ajustar(draw, texto, fuente_ruta, ancho_max, tam_max=104, tam_min=58, lineas_max=3):
    """Parte la frase en líneas y baja el tamaño hasta que quepa. Nunca deja texto cortado."""
    from PIL import ImageFont
    palabras = texto.split()
    for tam in range(tam_max, tam_min - 1, -4):
        f = ImageFont.truetype(str(fuente_ruta), tam)
        lineas, actual = [], ""
        for p in palabras:
            prueba = (actual + " " + p).strip()
            if draw.textlength(prueba, font=f) <= ancho_max:
                actual = prueba
            else:
                if actual:
                    lineas.append(actual)
                actual = p
        lineas.append(actual)
        if len(lineas) <= lineas_max and all(draw.textlength(l, font=f) <= ancho_max for l in lineas):
            return f, lineas
    raise ValueError(f"La frase de portada es muy larga: «{texto}»")


def _texto_del_video(img_pil):
    """Franja (y_ini, y_fin) del texto que el video ya trae arriba: letras claras con borde oscuro,
    como los textos de TikTok. None si no hay."""
    import cv2
    import numpy as np
    gris = cv2.cvtColor(np.array(img_pil.convert("RGB")), cv2.COLOR_RGB2GRAY)
    claro = gris > 215
    oscuro = cv2.dilate((gris < 70).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    letras = (claro & oscuro)[:, 70:ANCHO - 70]
    filas = letras.mean(axis=1)
    tope = int(ALTO * 0.42)
    marcadas = [y for y in range(tope) if filas[y] > 0.012]
    if len(marcadas) < 25:
        return None
    return min(marcadas), max(marcadas)


def _lugar_libre(img_pil, alto):
    """Arriba por defecto; si el video ya trae texto arriba, la frase va justo debajo de ese texto."""
    franja = _texto_del_video(img_pil)
    if not franja:
        return 230
    return min(franja[1] + 40, ALTO - alto - 380)


def componer_portada(img_bgr, frase, ruta):
    import cv2
    from PIL import Image, ImageDraw, ImageFont
    rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    from PIL import ImageFilter
    foto = Image.fromarray(rgb)
    # mismo encuadre que el Reel: lleno si es vertical; si no, centrado sobre una copia desenfocada
    escala = max(ANCHO / foto.width, ALTO / foto.height)
    base = foto.resize((round(foto.width * escala), round(foto.height * escala)), Image.LANCZOS)
    x0, y0 = (base.width - ANCHO) // 2, (base.height - ALTO) // 2
    base = base.crop((x0, y0, x0 + ANCHO, y0 + ALTO))
    if abs(foto.width / foto.height - ANCHO / ALTO) >= 0.03:
        base = base.filter(ImageFilter.GaussianBlur(40))
        e = min(ANCHO / foto.width, ALTO / foto.height)
        frente = foto.resize((round(foto.width * e), round(foto.height * e)), Image.LANCZOS)
        base.paste(frente, ((ANCHO - frente.width) // 2, (ALTO - frente.height) // 2))
    d = ImageDraw.Draw(base)
    f, lineas = _ajustar(d, frase, FUENTES / "Fraunces-SemiBold.ttf", 860)
    alto_linea = int(f.size * 1.18)
    caja_alto = alto_linea * len(lineas) + 72
    y0 = _lugar_libre(base, caja_alto + 96)
    caja = (70, y0, ANCHO - 70, y0 + caja_alto)
    d.rounded_rectangle(caja, radius=36, fill=CREMA)
    y = caja[1] + 36
    for l in lineas:
        w = d.textlength(l, font=f)
        d.text(((ANCHO - w) / 2, y), l, font=f, fill=CARBON)
        y += alto_linea
    marca = ImageFont.truetype(str(FUENTES / "DMSans-Bold.ttf"), 40)
    etiqueta = "hogariva.shop"
    w = d.textlength(etiqueta, font=marca)
    d.rounded_rectangle(((ANCHO - w) / 2 - 28, caja[3] + 28, (ANCHO + w) / 2 + 28, caja[3] + 96),
                        radius=34, fill=TERRACOTA)
    d.text(((ANCHO - w) / 2, caja[3] + 38), etiqueta, font=marca, fill=CREMA)
    base.convert("RGB").save(ruta, "JPEG", quality=92)


def componer_portada_natural(img_bgr, frase, ruta):
    """21-dic (Luis, EE. UU.): portada que no parece anuncio. El mismo encuadre del reel, sin caja, sin "hogariva.shop".
    Si el video ya trae su propio texto, va limpia; si no, una frase corta en blanco con sombra suave, como la pondría
    una persona en su video."""
    import cv2
    from PIL import Image, ImageDraw, ImageFilter
    foto = Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB))
    escala = max(ANCHO / foto.width, ALTO / foto.height)
    base = foto.resize((round(foto.width * escala), round(foto.height * escala)), Image.LANCZOS)
    x0, y0 = (base.width - ANCHO) // 2, (base.height - ALTO) // 2
    base = base.crop((x0, y0, x0 + ANCHO, y0 + ALTO)).convert("RGB")
    palabras = (frase or "").split()
    if palabras and len(palabras) <= 8 and not _texto_del_video(base):
        sombra = Image.new("RGBA", base.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(sombra)
        f, lineas = _ajustar(d, frase, FUENTES / "DMSans-Bold.ttf", 900, tam_max=78, tam_min=54, lineas_max=2)
        alto_linea = int(f.size * 1.2)
        y = 300
        capa = Image.new("RGBA", base.size, (0, 0, 0, 0))
        dc = ImageDraw.Draw(capa)
        for l in lineas:
            w = d.textlength(l, font=f)
            d.text(((ANCHO - w) / 2 + 2, y + 3), l, font=f, fill=(0, 0, 0, 150))
            dc.text(((ANCHO - w) / 2, y), l, font=f, fill=(255, 255, 255, 255))
            y += alto_linea
        sombra = sombra.filter(ImageFilter.GaussianBlur(6))
        base = Image.alpha_composite(Image.alpha_composite(base.convert("RGBA"), sombra), capa).convert("RGB")
    base.save(ruta, "JPEG", quality=92)


# ---------- textos ----------

PROHIBIDAS = re.compile(r"\d+\s*%|descuento|gratis|oferta|garant|certificad|cl[ií]nicamente|n[uú]mero 1", re.I)


def _seguro(texto, producto):
    """Bloquea promesas que no están en los datos del producto (descuentos, garantías, etc.)."""
    datos = json.dumps(producto, ensure_ascii=False).lower()
    for m in PROHIBIDAS.finditer(texto or ""):
        if m.group(0).lower() not in datos:
            return False
    return True


def textos_de_respaldo(producto):
    titulo = producto["titulo"]
    beneficios = producto.get("beneficios", [])[:3]
    desc = titulo + "."
    if beneficios:
        desc += " " + " ".join(b.rstrip(".") + "." for b in beneficios)
    return {
        "portada": " ".join(titulo.split()[:5]),
        "descripcion": desc,
        "cta": f"Comenta {PALABRA_CLAVE} y te mando el link 👇",
        "hashtags": ["#hogar", "#organizacion", "#hogariva"],
        "origen": "plantilla",
    }


def escribir_textos(producto, transcripcion):
    """Textos con IA, usando SOLO los datos verificados del producto. Si algo sale mal, plantilla segura."""
    respaldo = textos_de_respaldo(producto)
    try:
        import ia
    except Exception:
        return respaldo
    prompt = f"""Eres el community manager de Hogariva, tienda de productos para el hogar para mujeres hispanohablantes de más de 30 años.
Escribe los textos de un Reel. Usa SOLO estos datos verificados; no inventes descuentos, garantías, medidas ni beneficios:
PRODUCTO: {json.dumps(producto, ensure_ascii=False)}
LO QUE SE DICE EN EL VIDEO: {transcripcion[:800] or '(sin voz)'}
Devuelve JSON: {{"portada": "frase de máximo 5 palabras que despierte curiosidad",
"descripcion": "2 a 3 frases cortas, cálidas, en tuteo, que expliquen para qué sirve",
"hashtags": ["máximo 5, relevantes, en español"]}}"""
    try:  # lo que ya aprendimos con nuestros reels y ventas (aprendizaje propio, 12-dic)
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from trabajador import aprendizaje
        aprendido = aprendizaje.lecciones_texto()
        prompt += ("\n\n" + aprendido) if aprendido else ""
    except Exception:
        pass
    for _ in range(2):
        r = getattr(ia, "texto_fino", ia.texto)(prompt, json_mode=True)  # Claude Sonnet si está activado
        r = ia.limpiar_json(r) if isinstance(r, str) else r
        if not isinstance(r, dict):
            continue
        portada = str(r.get("portada", "")).strip().strip('"')
        desc = str(r.get("descripcion", "")).strip()
        tags = [t if t.startswith("#") else "#" + t for t in (r.get("hashtags") or []) if isinstance(t, str)][:5]
        if portada and desc and len(portada.split()) <= 6 and _seguro(portada + " " + desc, producto):
            return {"portada": portada, "descripcion": desc, "cta": respaldo["cta"],
                    "hashtags": [re.sub(r"\s+", "", t) for t in tags] or respaldo["hashtags"], "origen": "ia"}
    return respaldo


TAGS_US = ["#homehacks", "#organizedhome", "#cleaninghacks", "#momhacks", "#homeorganization", "#apartmentliving",
           "#kitchenorganization", "#laundryroom", "#pantryorganization", "#homefinds"]


def momento_us(hoy=None):
    """21-dic (Luis): la temporada que viven hoy en EE. UU. (para nombrarla en el texto) y sus hashtags."""
    import datetime as _dt
    hoy = hoy or _dt.date.today()
    m, d = hoy.month, hoy.day
    if m == 12 and d <= 25:
        return "the holidays (hosting family for Christmas, guests coming over)", ["#holidayhome", "#christmasprep"]
    if (m == 12 and d > 25) or m == 1:
        return "the New Year reset (decluttering and getting organized for the new year)", ["#newyearreset", "#declutter"]
    if m == 2:
        return "late winter at home (Valentine's week, cozy nights in)", ["#cozyhome", "#winterhome"]
    if m in (3, 4):
        return "spring cleaning season", ["#springcleaning", "#cleanwithme"]
    if m == 5:
        return "Mother's Day and getting the house ready for summer", ["#mothersday", "#summerready"]
    if m in (6, 7):
        return "summer (kids home, 4th of July cookouts)", ["#summerhome", "#momlife"]
    if m == 8 or (m == 9 and d <= 15):
        return "back-to-school season (busy mornings, routines)", ["#backtoschool", "#momhacks"]
    if m in (9, 10):
        return "fall at home (cozy season, Halloween)", ["#fallhome", "#cozyseason"]
    return "Thanksgiving (hosting family, holiday prep)", ["#thanksgivingprep", "#holidayhome"]


def escribir_textos_en(producto, hoy=None):
    """Textos del reel para Estados Unidos. 21-dic (Luis): que se note que es para clientas de EE. UU.: inglés
    americano (spelling, medidas en pulgadas, palabras como apartment, laundry room, pantry), hashtags que usan allá
    y la línea honesta "Free shipping in the US 🇺🇸" (solo enviamos a EE. UU.). Solo con el nombre del producto."""
    titulo = producto.get("titulo") or "Home find"
    momento, tags_momento = momento_us(hoy)
    oido = producto.get("escucha") or {}  # 21-dic (Luis): escucha del mercado: por qué lo quieren y cómo lo usan
    mercado = ""
    if oido.get("deseos") or oido.get("usos"):
        mercado = ("\nWhat women like her say about this kind of product: they want it because "
                   + "; ".join(oido.get("deseos") or ["(no clear reason)"]) + ". They use it for: "
                   + "; ".join(oido.get("usos") or ["(not said)"]) + ". Speak to that desire in your own words. Do NOT present it "
                   "as a review, a customer quote, a result or a proven fact.")
    import zlib
    giro = TAGS_US[zlib.crc32(titulo.encode()) % len(TAGS_US)]
    respaldo = {"portada": producto.get("portada") or " ".join(titulo.split()[:5]),
                "descripcion": f"{titulo} — the little upgrade your home needed. Free shipping in the US 🇺🇸",
                "cta": "It's in our shop — link in bio",
                "hashtags": list(dict.fromkeys(tags_momento[:1] + [giro] + TAGS_US[:2] + ["#hogariva"])), "origen": "plantilla"}
    try:
        import ia
        r = ia.texto(f"""You write Instagram/Facebook Reel captions for Hogariva, an online store that ONLY ships within the United
States. Readers: American women 30-55 who run their home (moms, homeowners, apartment renters).
Product: "{titulo}". Use ONLY this; do not invent discounts, guarantees, sizes or health claims.{mercado}
Write in casual American English (US spelling, inches not cm, everyday US words like apartment, laundry room, pantry,
mudroom, Target run, Costco haul, HOA, guest room). It must read like an American woman talking to a friend, not like an ad.
Right now in the US it is {momento}: mention it naturally ONLY if it fits the product.
Answer ONLY JSON: {{"portada": "max 5 words, curiosity hook", "descripcion": "1-2 short, warm sentences about the everyday
problem it solves", "hashtags": ["4 hashtags American home and mom accounts really use, e.g. #homehacks #organizedhome
#cleaninghacks #momhacks #apartmentliving #pantryorganization"]}}""", json_mode=True)
        r = ia.limpiar_json(r) if isinstance(r, str) else r
    except Exception:
        r = None
    if isinstance(r, dict) and str(r.get("descripcion") or "").strip() and _seguro(str(r.get("descripcion")), producto):
        tags = [t if str(t).startswith("#") else "#" + str(t) for t in (r.get("hashtags") or [])][:4]
        tags = [re.sub(r"[^#A-Za-z0-9]", "", t) for t in tags]
        tags = [t for t in tags if len(t) > 2][:2] or TAGS_US[:2]
        tags = list(dict.fromkeys(tags_momento[:1] + tags + [giro]))[:4]
        desc = str(r["descripcion"]).strip()[:280]
        if "free shipping" not in desc.lower():
            desc += " Free shipping in the US 🇺🇸"
        return {**respaldo, "portada": (producto.get("portada") or str(r.get("portada") or respaldo["portada"]))[:40],
                "descripcion": desc, "hashtags": tags + ["#hogariva"], "origen": "ia"}
    return respaldo


# ---------- todo junto ----------

def _sha(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def preparar(video, producto, salida, subtitulos=True):
    video, salida = Path(video), Path(salida)
    salida.mkdir(parents=True, exist_ok=True)
    m = {"fecha": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "producto": producto.get("titulo"),
         "pasos": {}, "avisos": []}
    original = salida / ("original" + video.suffix.lower())
    shutil.copy2(video, original)
    m["original_sha256"] = _sha(original)
    info = sonda(original)
    m["origen"] = info
    if info["duracion"] > 90:
        m["avisos"].append("Dura más de 90 s: los Reels cortos suelen retener mejor.")
    if info["hdr"]:
        m["avisos"].append("Video HDR: se convierte a SDR (8 bits) para que Instagram lo acepte.")

    transcripcion, ass, palabras, musica, voz_en = "", None, [], None, []
    if info["audio"]:
        try:
            palabras, idioma = transcribir_con_idioma(original)
            en_ingles = producto.get("idioma") == "en"
            if en_ingles:
                # 18-dic (Estados Unidos): el inglés es el idioma correcto; solo se quita si habla OTRO idioma
                otro = len(palabras) >= 5 and idioma not in (None, "english", "en")
                if otro:
                    musica = elegir_musica(salida.name)
                    m["pasos"]["audio"] = f"el audio estaba en {idioma}: lo quité" + (f" y puse música ({musica.name})" if musica else "")
                voz_en = [] if otro else palabras  # 22-dic: para saber si la voz ya pide comentar una palabra
                palabras = []
            elif es_extranjero(palabras, idioma):
                # 17-dic (Luis): no se descarta: se quita el audio, sin subtítulos, y va música de fondo
                musica = elegir_musica(salida.name)
                m["pasos"]["audio"] = (f"el audio estaba en {idioma}: lo quité y puse música de fondo ({musica.name})"
                                       if musica else f"el audio estaba en {idioma}: lo quité (no hay música en contenido/musica)")
                if not musica:
                    m["avisos"].append("Video con audio en otro idioma y sin música de fondo disponible: sale sin sonido.")
                palabras = []
            elif idioma and idioma not in ("spanish", "es"):
                palabras = transcribir(original)  # dudoso (música o poca voz): se transcribe como siempre, en español
        except Exception as e:
            m["avisos"].append(f"no pude transcribir el audio: {e}")
    ed = None
    if producto.get("leads", True):  # edición para leads: limpiar + rótulos (plan de Luis, 2 dic)
        try:
            import edicion
            try:
                import ia
            except Exception:
                ia = None
            ed = edicion.editar(original, info, palabras, producto, salida, ia=ia)
            m["edicion"] = {k: ed.get(k) for k in ("limpieza", "avisos", "palabra", "paises", "descuento", "gancho", "corte", "descartar")}
            m["edicion"]["rotulos"] = [{"rotulo": r[5], "desde": r[3], "hasta": r[4]} for r in ed.get("rotulos") or []]
            if ed.get("descartar"):
                m["estado"] = "descartado"
                m["avisos"].append("Video descartado: " + ed["descartar"])
                (salida / "manifiesto.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
                return m
        except Exception as e:
            ed = None
            m["avisos"].append(f"no pude hacer la edición para leads ({str(e)[:120]}): sale sin rótulos; míralo tú")
    if subtitulos and palabras:
        try:
            calla = (ed or {}).get("silencios") or []
            corte = (ed or {}).get("corte")
            visibles = [p for p in palabras if not any(a - 0.05 <= p["ini"] <= b for a, b in calla)
                        and not (corte and p["ini"] >= corte)]  # lo silenciado o cortado tampoco sale escrito
            frases = agrupar(visibles)
            if frases:
                escribir_srt(frases, salida / "subtitulos.srt")
                ass = salida / "subtitulos.ass"
                escribir_ass(frases, ass)
                transcripcion = " ".join(f["texto"] for f in frases)
            m["pasos"]["subtitulos"] = f"{len(frases)} frases" if frases else "sin voz: no se ponen"
        except Exception as e:
            m["pasos"]["subtitulos"] = f"error: {e}"
    else:
        m["pasos"]["subtitulos"] = "no aplica (sin audio)" if not info["audio"] else ("sin voz: no se ponen" if subtitulos else "desactivados")

    sin_audio = bool(m["pasos"].get("audio")) and not musica
    natural = producto.get("idioma") == "en"  # 21-dic: EE. UU. = edición sutil que no se note
    color = color_natural(original, info["duracion"]) if natural else ""
    if natural:
        m["pasos"]["color"] = color or "el video ya estaba bien: sin cambios"
    cta = None
    puesta = True
    ia = None
    if natural:  # 22-dic (Luis, "blanqueamiento"): precios, tiendas y carritos de otra vendedora se limpian; el video sale
        try:
            import limpieza_en
            try:
                import ia
            except Exception:
                ia = None
            ed = limpieza_en.editar(original, info, voz_en, llena_pantalla(info["ancho"], info["alto"], True), ia=ia,
                                    hechos=producto.get("hechos") or "")
            m["edicion"] = {"limpieza": ed["limpieza"], "avisos": ed["avisos"], "corte": ed["corte"], "palabra": producto.get("palabra")}
            m["avisos"] += ["Limpieza: " + a for a in ed["avisos"]]
        except Exception as e:
            ed = None
            m["avisos"].append(f"no pude limpiar el video ({str(e)[:100]}): sale como estaba")
    fin = float((ed or {}).get("corte") or info["duracion"])
    if natural and producto.get("palabra"):  # 22-dic (Luis): si el video ya pide una palabra, manda esa y no se pone otra
        import cta_video
        ya = cta_video.buscar(original, fin, [p for p in voz_en if p["ini"] < fin])  # lo cortado ya no cuenta
        m["cta_del_video"] = ya
        if ya["palabra"]:
            producto = {**producto, "palabra": ya["palabra"]}
            m["pasos"]["cta"] = f"el video ya pide comentar {ya['palabra']} ({ya['donde']}): se deja igual"
            puesta = False
        elif not ya["revisado"]:  # no se pudo mirar: mejor solo en el texto que dos palabras distintas en el video
            m["pasos"]["cta"] = f"solo en el texto (Comment {producto['palabra']}): no pude revisar si el video ya trae una"
            puesta = False
    if natural and producto.get("palabra") and puesta:
        try:
            cta = cta_sutil_png(producto["palabra"], salida / "cta.png")
            m["pasos"]["cta"] = f"Comment {producto['palabra']} (sutil, al final)"
        except Exception as e:
            m["avisos"].append(f"no pude poner el CTA sutil ({str(e)[:80]})")
    exportar_reel(original, salida / "reel.mp4", {**info, "audio": info["audio"] and not sin_audio}, ass, ed, musica=musica,
                  natural=natural, color=color, cta=cta)
    if natural and ed and ed["limpieza"]:  # se revisa el resultado; si quedó algo, una segunda pasada
        try:
            oido = transcribir_con_idioma(salida / "reel.mp4")[0] if voz_en else []
            if limpieza_en.segunda_pasada(salida / "reel.mp4", ed, oido, sonda(salida / "reel.mp4"), ia):
                exportar_reel(original, salida / "reel.mp4", {**info, "audio": info["audio"] and not sin_audio}, ass, ed,
                              musica=musica, natural=natural, color=color, cta=cta)
            m["edicion"]["limpieza"] = ed["limpieza"]
            m["pasos"]["verificacion"] = "limpieza revisada en el video final"
        except Exception as e:
            m["avisos"].append(f"no pude revisar la limpieza en el video final ({str(e)[:80]})")
    m["pasos"]["reel"] = sonda(salida / "reel.mp4")
    if ed and not natural and info["audio"] and not m["pasos"].get("audio"):
        ok, nota = edicion.verificar(salida / "reel.mp4", transcribir)
        m["pasos"]["verificacion"] = nota
        if ok is False:
            m["avisos"].append("La verificación encontró menciones en el audio final: " + nota + ". Míralo antes de publicar.")

    t = escribir_textos_en(producto) if producto.get("idioma") == "en" else escribir_textos(producto, transcripcion)
    if producto.get("idioma") == "en" and producto.get("palabra"):
        t["cta"] = f"Comment {producto['palabra']} and we'll DM you the link 💬"
        t["palabra"] = producto["palabra"]
    if producto.get("url"):
        t["link"] = producto["url"]
    if ed and ed.get("palabra"):  # la misma palabra en el rótulo, el caption y el DM
        import edicion
        t.update(edicion.textos_dm(producto.get("titulo", ""), ed["palabra"], ed.get("descuento"), producto.get("url", "")))
    (salida / "textos.json").write_text(json.dumps(t, ensure_ascii=False, indent=2), encoding="utf-8")
    m["pasos"]["textos"] = t["origen"]

    try:  # sin portada el reel igual sale: la portada nunca tumba el video entero
        # si se tapó algo en pantalla, la portada sale del video ya limpio (antes de que entre el CTA)
        limpio = natural and bool((ed or {}).get("tapas"))
        img, seg = elegir_fotograma(salida / "reel.mp4" if limpio else original, fin * (0.8 if limpio else 1))
        (componer_portada_natural if natural else componer_portada)(img, t["portada"], salida / "portada.jpg")
        m["pasos"]["portada"] = {"segundo": seg, "frase": t["portada"]}
    except Exception as e:
        m["pasos"]["portada"] = f"error: {str(e)[:150]}"
        m["avisos"].append("No pude hacer la portada; el reel está listo, elige tú la portada en Instagram.")

    # True si el video lleva voz o imágenes hechas con IA (etiqueta "Hecho con IA", obligatoria en Meta). 16-dic: lo decide
    # cadena_video.detectar_ia (lo que dijo Luis, la etiqueta oficial de TikTok o la IA mirando capturas)
    m["tiene_ia"] = bool(producto.get("es_ia"))
    m["ia_motivo"] = producto.get("ia_motivo") or ""
    m["estado"] = "listo"
    (salida / "manifiesto.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    return m


def main():
    ap = argparse.ArgumentParser(description="Deja un video listo para publicar como Reel.")
    ap.add_argument("video")
    ap.add_argument("--producto", required=True, help="JSON con titulo, url y beneficios verificados")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--sin-subtitulos", action="store_true")
    a = ap.parse_args()
    producto = json.loads(Path(a.producto).read_text(encoding="utf-8"))
    m = preparar(a.video, producto, a.salida, subtitulos=not a.sin_subtitulos)
    print(json.dumps(m, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
