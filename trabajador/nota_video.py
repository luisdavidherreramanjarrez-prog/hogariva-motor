"""Nota de 0 a 100 de cada video (21-dic, Luis): "parámetros de calidad que sirvan para crecer las cuentas y que
vendan". Casi sin IA: los números salen de TikTok (gratis, tikwm o la página pública). La única mirada de IA es el
inicio del video (¿se ve el producto funcionando en los primeros 2 segundos?) con las IA gratis.

| parámetro                               | peso | lleno cuando…                         |
| vistas ÷ seguidores del creador          | 25   | 10 veces o más (el video se hizo viral solo) |
| compartidos por cada 1.000 vistas        | 20   | 5 o más (lo que más empuja el alcance en IG) |
| % de comentarios que piden comprarlo     | 20   | 10 % o más                             |
| demostración en los primeros 2 segundos  | 15   | sí                                     |
| guardados por cada 1.000 vistas          | 10   | 10 o más                               |
| duración                                 | 5    | 7 a 30 s (31-60 s: 3)                  |
| calidad y frescura                       | 5    | HD (2) y de menos de 90 días (3)       |

Lo que no se pudo medir cuenta la MITAD de su peso (ni premia ni castiga del todo).
Video GANADOR: nota >= GANADOR (70). Un producto se valida con al menos MIN_GANADORES (3).
"""
import math
import os
import re
import subprocess
import tempfile
import time

GANADOR = int(os.environ.get("USA_NOTA_GANADOR", "70"))
MIN_GANADORES = int(os.environ.get("USA_MIN_GANADORES", "3"))
PESOS = {"viral": 25, "compartidos": 20, "intencion": 20, "demo": 15, "guardados": 10, "duracion": 5, "calidad": 5}
NOMBRES = {"viral": "vistas ÷ seguidores", "compartidos": "compartidos", "intencion": "piden comprarlo",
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
    for k, campo, lleno in (("compartidos", "compartidos", 5), ("guardados", "guardados", 10)):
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
    return {k: round(v, 1) for k, v in p.items()}


def nota(m):
    return round(sum(puntos(m).values()))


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

def seguidores(autor):
    """Seguidores del creador (tikwm, gratis). None si no se pudo."""
    if not autor:
        return None
    try:
        import requests
        r = requests.get("https://www.tikwm.com/api/user/info", params={"unique_id": autor}, timeout=30)
        d = (r.json() or {}).get("data") or {}
        st = d.get("stats") or {}
        n = st.get("followerCount", st.get("follower_count"))
        return int(n) if n is not None else None
    except Exception:
        return None
    finally:
        time.sleep(1.1)  # tikwm gratis: 1 consulta por segundo


def numeros(url):
    """Compartidos, guardados, duración y HD del video (tikwm o, si falla, la página pública / yt-dlp)."""
    import tiktok
    try:
        d = tiktok.tikwm_video(url) or {}
    except Exception:
        d = {}
    time.sleep(1.1)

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


def resumen_corto(m):
    return (f"nota {m['nota']} · {m.get('vistas', 0) / 1000:.0f} mil vistas"
            + (f" · {m['vistas'] / max(m['seguidores'], 1):.0f}× sus seguidores" if m.get("seguidores") else "")
            + f" · {porque(m)}")


