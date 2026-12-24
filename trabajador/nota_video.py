"""Nota de 0 a 100 de cada video (21-dic, Luis): "parámetros de calidad que sirvan para crecer las cuentas y que
vendan". Casi sin IA: los números salen de TikTok (gratis, tikwm o la página pública). La única mirada de IA es el
inicio del video (¿se ve el producto funcionando en los primeros 2 segundos?) con las IA gratis.

| parámetro                               | peso | lleno cuando…                         |
| vistas ÷ seguidores del creador          | 25   | 10 veces o más (el video se hizo viral solo) |
| compartidos por cada 1.000 vistas        | 20   | 2 o más (lo que más empuja el alcance en IG) |
| % de comentarios que piden comprarlo     | 20   | 10 % o más                             |
| demostración en los primeros 2 segundos  | 15   | sí                                     |
| guardados por cada 1.000 vistas          | 10   | 3 o más                                |
| duración                                 | 5    | 7 a 30 s (31-60 s: 3)                  |
| calidad y frescura                       | 5    | HD (2) y de menos de 90 días (3)       |
| extra: alcance ya probado                | +10  | 5 millones de vistas o más             |

Lo que no se pudo medir cuenta la MITAD de su peso (ni premia ni castiga del todo).
Video GANADOR: nota >= GANADOR (70). Un producto se valida con al menos MIN_GANADORES (1; Luis, 24-dic 11:54: "un agente de cruces exactos". Lo que vale es la pareja exacta, no cuántos videos tenga).
"""
import math
import os
import re
import subprocess
import tempfile
import time

GANADOR = int(os.environ.get("USA_NOTA_GANADOR", "70"))
MIN_GANADORES = int(os.environ.get("USA_MIN_GANADORES", "1"))
# 23-dic: la vara de compartidos (5) y guardados (10 por mil) era de videos de entretenimiento. Medidos 11 videos de afiliadas con
# 0,3 a 17 millones de vistas, comparten 0,3-1,5 y guardan 0,4-4,8 por mil: con la vara vieja ni uno podía llegar a 70.
COMPARTIDOS_LLENO, GUARDADOS_LLENO = 2, 3
PESOS = {"alcance": 10, "viral": 25, "compartidos": 20, "intencion": 20, "demo": 15, "guardados": 10, "duracion": 5, "calidad": 5}
NOMBRES = {"alcance": "alcance probado", "viral": "vistas ÷ seguidores", "compartidos": "compartidos", "intencion": "piden comprarlo",
           "demo": "demostración al inicio", "guardados": "guardados", "duracion": "duración", "calidad": "calidad"}


def _lin(x, lleno):
    return max(0.0, min(1.0, x / lleno)) if lleno else 0.0


def puntos(m):
    """m: medidas del video (None = no se pudo medir). Devuelve {parámetro: puntos}."""
    p = {}
    vistas = m.get("vistas") or 0
    seg = m.get("seguidores")
    if seg is None or not vistas:
        p["viral"] = PESOS["viral"] / 2
    else:  # 1 vez = 0 · 10 veces o más = lleno (escala logarítmica)
        p["viral"] = PESOS["viral"] * max(0.0, min(1.0, math.log10(max(vistas / max(seg, 100), 1))))
    for k, campo, lleno in (("compartidos", "compartidos", COMPARTIDOS_LLENO), ("guardados", "guardados", GUARDADOS_LLENO)):
        n = m.get(campo)
        p[k] = PESOS[k] / 2 if n is None or not vistas else PESOS[k] * _lin(n * 1000 / vistas, lleno)
    pide = m.get("pide")
    p["intencion"] = PESOS["intencion"] / 2 if pide is None else PESOS["intencion"] * _lin(pide, 10)
    demo = m.get("demo")
    p["demo"] = PESOS["demo"] / 2 if demo is None else (PESOS["demo"] if demo else 0)
    d = m.get("duracion")
    p["duracion"] = PESOS["duracion"] / 2 if not d else (5 if 7 <= d <= 30 else 3 if 30 < d <= 60 else 0)
    edad = m.get("dias")
    p["calidad"] = (2 if m.get("hd") else 0 if m.get("hd") is False else 1) + \
                   (3 if edad is not None and edad <= 90 else 1.5 if edad is None else 0)
    # 23-dic: alcance ya probado (extra, hasta 10): 100 mil = 0 · 1 millón = 6 · 5 millones = 10. Mientras más gente lo ve, menor es el
    # porcentaje que comparte: sin esto un video de 17 millones de vistas sacaba 58.
    p["alcance"] = max(0.0, min(10.0, 10 * math.log10(max(vistas, 1) / 100_000) / math.log10(50)))
    return {k: round(v, 1) for k, v in p.items()}


def nota(m):
    return min(100, round(sum(puntos(m).values())))


def techo(m):
    """La nota máxima posible si lo que falta medir saliera perfecto (para no gastar en videos que no pueden ganar)."""
    falta = {**m}
    if falta.get("pide") is None:
        falta["pide"] = 100
    if falta.get("demo") is None:
        falta["demo"] = True
    return nota(falta)


def porque(m):
    """Una línea: lo fuerte y lo flojo del video."""
    pts = puntos(m)
    fuertes = [NOMBRES[k] for k, v in pts.items() if v >= 0.8 * PESOS[k]]
    flojos = [NOMBRES[k] for k, v in pts.items() if v <= 0.3 * PESOS[k]]
    t = []
    if fuertes:
        t.append("fuerte en " + ", ".join(fuertes[:3]))
    if flojos:
        t.append("flojo en " + ", ".join(flojos[:3]))
    return "; ".join(t) or "parejo"


# ---------- medir (gratis) ----------

_SEG = {}


def seguidores(autor):
    """Seguidores del creador: su página pública de TikTok (gratis); si no responde, ScrapeCreators (1 crédito). None si nada.
    23-dic: antes salía de tikwm, que puso una verificación: devolvía None siempre y cada video perdía 12 puntos sin merecerlo."""
    import requests
    if not autor:
        return None
    if autor in _SEG:
        return _SEG[autor]
    n = None
    for u in (f"https://www.tiktok.com/embed/@{autor}", f"https://www.tiktok.com/@{autor}"):
        try:
            r = requests.get(u, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"}, timeout=30)
            m = re.search(r'"followerCount":\s*(\d+)', r.text)
            if m:
                n = int(m.group(1))
                break
        except Exception:
            pass
    if n is None:
        try:
            from trabajador import video_del_producto as vdp
            d = vdp._pedir("/v1/tiktok/profile", handle=autor) or {}
            x = (d.get("stats") or (d.get("userInfo") or {}).get("stats") or {}).get("followerCount")
            n = int(x) if x is not None else None
        except Exception:
            n = None
    if n is not None:
        _SEG[autor] = n
    return n


def numeros(url):
    """Compartidos, guardados, duración y HD del video (tikwm o, si falla, la página pública / yt-dlp)."""
    import tiktok
    try:
        d = tiktok.tikwm_video(url) or {}
    except Exception:
        d = {}

    def n(k):
        try:
            return int(float(d[k])) if d.get(k) is not None else None
        except (TypeError, ValueError):
            return None
    return {"compartidos": n("share_count"), "guardados": n("collect_count"), "comentarios": n("comment_count"),
            "duracion": n("duration"), "hd": bool(d.get("hdplay")) if d else None,
            "vistas_ahora": n("play_count")}


PROMPT_DEMO = """Image 1 is the product we sell ({producto}). Images 2 and 3 are the video at 0.5 s and 1.8 s.
Answer ONLY JSON: {{"demo": true/false}}
true = in those first 2 seconds the SAME product is clearly visible AND being used or showing its result (not a talking
face, not a box, not a blank or text-only screen)."""


def fotogramas(mp4, segundos=(0.5, 1.8)):
    out = []
    with tempfile.TemporaryDirectory() as d:
        ruta = os.path.join(d, "v.mp4")
        with open(ruta, "wb") as f:
            f.write(mp4)
        for i, s in enumerate(segundos):
            jpg = os.path.join(d, f"{i}.jpg")
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", str(s), "-i", ruta, "-frames:v", "1",
                            "-vf", "scale=480:-2", jpg], timeout=60)
            if os.path.exists(jpg):
                out.append(open(jpg, "rb").read())
    return out


def demo(mp4, ref_img, producto):
    """True/False con las IA gratis; None si no se pudo mirar."""
    if not mp4 or not ref_img:
        return None
    try:
        import ojos
        fs = fotogramas(mp4)
        if len(fs) < 2:
            return None
        o = ojos.ver(PROMPT_DEMO.format(producto=producto), ["Image 1:", ref_img, "Image 2:", fs[0], "Image 3:", fs[1]],
                     max_tokens=60)
        return bool(o.get("demo")) if isinstance(o, dict) and "demo" in o else None
    except Exception:
        return None


# 23-dic (Luis: "hay videos con pésimos números y calidad baja; si no, entra cualquier porquería"): además de la nota, un
# piso que ningún video ganador puede incumplir. Una nota alta en una cosa no tapa que en otra esté mal.
PISO_VISTAS = 50_000      # 23-dic (Luis: "menos exigente"): antes 100 mil. La nota de 70 y la calidad visual no cambian
PISO_CALIDAD = 7


def piso_calidad(vistas):
    """24-dic: un video con más de un millón de vistas entra desde 6 (uno de 2,9 millones cayó por "la tabla azul rompe la coherencia")."""
    return PISO_CALIDAD - (1 if (vistas or 0) >= 1_000_000 else 0)


def piso(m):
    """Motivo por el que NO puede ser ganador aunque la nota le alcance, o None."""
    v = m.get("vistas") or 0
    if v < PISO_VISTAS:
        return f"menos de {PISO_VISTAS // 1000} mil vistas"
    sin = [NOMBRES[k] for k, c in (("viral", "seguidores"), ("compartidos", "compartidos"), ("guardados", "guardados")) if m.get(c) is None]
    if len(sin) >= 2:
        return "no se pudieron medir sus números (" + ", ".join(sin) + ")"
    if m.get("compartidos") is not None and m["compartidos"] * 1000 / v < 0.5:
        return "casi nadie lo comparte"
    d = m.get("duracion")
    if d and not 5 <= d <= 90:
        return f"dura {d} segundos"
    return None


PROMPT_CALIDAD = """A short video promotes: {producto}. "Start" images are its first 2 seconds; "Frames" sheets cover the whole video. Rate it as a
demanding social media editor would. Answer ONLY JSON: {{"demo": true/false, "calidad": 1-10, "se_entiende": true/false, "motivo": "in Spanish, max 12 words"}}
demo = in the Start images the product is clearly visible AND being used or showing its result (not a talking face, a box or a text-only screen).
calidad = image quality and execution: light, focus, framing, clean scene, visually satisfying. 10 = looks professional, 7 = good and clear phone
video, 5 = dull or messy, 3 = dark, blurry, pixelated, screen recording, still photos or a slideshow.
se_entiende = someone seeing it without sound understands what the product does."""


def _baja_resolucion(mp4):
    try:
        with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
            f.write(mp4)
            f.flush()
            o = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", f.name],
                               capture_output=True, text=True, timeout=60).stdout
        lados = [int(x) for x in re.findall(r"\d+", o)[:2]]
        return f"resolución baja ({lados[0]}×{lados[1]})" if len(lados) == 2 and min(lados) < 540 else ""
    except Exception:
        return ""


def mirar(mp4, ref_img, producto, ver=None):
    """UNA mirada para todo (la IA gratis tiene cupo): (demostración al inicio, calidad 1-10, motivo). None = no se pudo mirar: entonces
    el video no entra."""
    from trabajador import video_igual
    if not mp4:
        return None, None, "no se pudo bajar el video"
    mala = _baja_resolucion(mp4)
    if mala:
        return None, 3, mala
    try:
        ini, hs = fotogramas(mp4), video_igual.hojas(mp4)
        b = (["Product we sell:", ref_img] if ref_img else []) + [x for i, h in enumerate(ini, 1) for x in (f"Start {i}:", h)]
        o = (ver or _ver)(PROMPT_CALIDAD.format(producto=producto), b + [x for i, h in enumerate(hs, 1) for x in (f"Frames {i}:", h)])
        n = int(float(o["calidad"]))
        return (bool(o["demo"]) if "demo" in o else None), (min(n, 5) if o.get("se_entiende") is False else n), str(o.get("motivo") or "")[:90]
    except Exception:
        return None, None, "la IA no pudo mirarlo"


def _ver(p, b):
    import ia
    return ia.ver_json(p, b, max_tokens=300)


def resumen_corto(m):
    return (f"nota {m['nota']} · {m.get('vistas', 0) / 1000:.0f} mil vistas"
            + (f" · {m['vistas'] / max(m['seguidores'], 1):.0f}× sus seguidores" if m.get("seguidores") else "")
            + f" · {porque(m)}")


