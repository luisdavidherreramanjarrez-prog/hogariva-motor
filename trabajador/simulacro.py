"""17-dic (Luis: "quiero probar cómo fluye el sistema que estamos planteando"). SIMULACRO DE UNA SEMANA, en modo ensayo:
no publica, no crea productos, no toca la cola de videos ni la tanda actual. Corre UNA vez, cuando terminó el ensayo
de volumen, y reutiliza lo que ese ensayo ya buscó y agrupó (no se repite ese gasto).

El sistema nuevo ("ser agua"): ranking del mercado en vez de umbrales fijos, y solo 4 reglas fijas:
  1. el video muestra el MISMO producto (ya lo garantiza el agrupado del ensayo, con cuadros del video);
  2. nada que pida INVIMA (filtro de la IA al proponer candidatos);
  3. proveedor con stock que envíe a Colombia dejando el margen;
  4. nada de negocios con local (el agrupado ya los descartó).
Meta de la semana: 24 reels (4 al día, de lunes a sábado). Un producto entra con mínimo 3 videos buenos libres.

Flujo, producto por producto en orden de ranking, hasta cubrir los 24 reels:
  a. proveedor del modelo exacto en AliExpress (ojos.encontrar: mira el video y cotiza a Colombia);
  b. ¿ya están en Instagram? (la misma revisión certificada del sistema de la semana) → videos libres;
  c. calificación de cada video libre con los 5 parámetros de Luis: conexión con el ICP, intención de compra,
     calidad visual, gancho y formato;
  d. calendario simulado de los 24 reels.
Mide tiempo, llamadas y dónde se traba. Resultado en Telegram y en el panel (/revisar/<clave>/simulacro).
"""
import json
import os
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

VERSION = "s1"
META_SEMANA = int(os.environ.get("SIMULACRO_META", "24"))   # 4 reels × 6 días
POR_DIA = 4
DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado"]
MIN_BUENOS = 3
MAX_PRODUCTOS = int(os.environ.get("SIMULACRO_MAX_PRODUCTOS", "8"))  # tope de seguridad
CANDADO = 771718

SQL = """
CREATE TABLE IF NOT EXISTS bm.simulacro (
  version text NOT NULL, clave text NOT NULL, orden int, datos jsonb, creado timestamptz DEFAULT now(),
  PRIMARY KEY (version, clave));
"""

PROMPT_VIDEOS = """Hogariva vende en Colombia este producto: {producto}. Su clienta: señoras de más de 30 que llevan la casa.
Cada imagen es un video de TikTok que Hogariva va a republicar en Instagram: 4 cuadros (el PRIMERO es el segundo 1,
para juzgar el gancho), con su número y su texto. En los comentarios de los mejores videos de este producto, el
{pide}% pide comprarlo.
Califica CADA video de 1 a 10 (usa toda la escala; un 5 sin razón es un error):
- icp: qué tanto conecta con la clienta (su casa, su problema, alguien como ella).
- intencion: qué tantas ganas de comprar genera (muestra el resultado, el problema resuelto, el "lo quiero").
- calidad: nitidez, luz, el producto se ve bien, sin marcas de agua grandes ni textos que tapen.
- gancho: si el primer segundo atrapa (algo que sorprende, un antes, una pregunta, el producto en acción).
- formato: "ugc" (persona real en su casa), "antes_despues", "demostracion", "ia" (hecho con IA) u "otro".
Responde SOLO JSON: {{"videos": [{{"n": 1, "icp": n, "intencion": n, "calidad": n, "gancho": n, "formato": "...",
"por_que": "máx 20 palabras, concreto"}}, ...]}}"""


def conectar():
    from trabajador import cola
    db = cola.conectar()
    db.execute(SQL)
    return db


def guardar(db, clave, orden, datos):
    db.execute("INSERT INTO bm.simulacro (version, clave, orden, datos) VALUES (%s,%s,%s,%s) "
               "ON CONFLICT (version, clave) DO UPDATE SET datos=EXCLUDED.datos, creado=now()",
               (VERSION, clave, orden, json.dumps(datos, ensure_ascii=False, default=str)))


def leer(db=None):
    db = db or conectar()
    db.execute(SQL)
    out = {}
    for clave, d in db.execute("SELECT clave, datos FROM bm.simulacro WHERE version=%s ORDER BY orden", (VERSION,)).fetchall():
        out[clave] = d if isinstance(d, (dict, list)) else json.loads(d)
    return out


# ---------- ranking ----------
def puntaje_previo(r):
    """Antes de revisar Instagram: más videos del mismo modelo, videos de 1 M y gente pidiéndolo = más arriba."""
    g = r.get("grupo") or {}
    return g.get("n", 0) * 10 + g.get("de_1_millon", 0) * 5 + float((g.get("comentarios") or {}).get("pide_pct") or 0)


def ranking(resultados):
    """Los productos del ensayo con al menos MIN_BUENOS videos del mismo modelo, de mejor a peor."""
    ok = [r for r in resultados if (r.get("grupo") or {}).get("n", 0) >= MIN_BUENOS]
    return sorted(ok, key=lambda r: -puntaje_previo(r))


# ---------- pasos ----------
LLAMADAS = {"claude": 0, "instagram": 0, "aliexpress": 0}


def paso_proveedor(g, fx):
    import ojos
    import tiktok
    top = (g.get("videos") or [{}])[0]
    mp4 = tiktok.bajar_mp4(top.get("url")) if top.get("url") else None
    if not mp4:
        return {"encontrado": False, "motivo": "no pude bajar el video para mirarlo"}
    LLAMADAS["aliexpress"] += 1
    r = ojos.encontrar(mp4, top.get("texto") or "", fx)
    r.pop("recorte", None)
    return {k: v for k, v in r.items() if k in ("encontrado", "motivo", "producto", "nombre", "link", "img", "costo",
                                                  "envio", "dias", "venta", "gana", "stock", "pedidos", "respaldo")}


def paso_instagram(videos, producto):
    from trabajador import semana
    for v in videos:
        if v.get("instagram") is None:
            LLAMADAS["instagram"] += 1
            v["instagram"] = semana.en_instagram(v["url"], v.get("texto") or "", producto) or "sin_certificar"
            cert = semana.CERTS.get(v["url"]) or {}
            v["prueba_ig"] = semana.texto_certificado(cert)[:160] if cert else ""
    return [v for v in videos if v.get("instagram") == "libre"]


def _hoja(url):
    import ojos
    import tiktok
    mp4 = tiktok.bajar_mp4(url)
    if not mp4:
        return None
    fs = ojos.frames(mp4)
    if not fs:
        return None
    sel = [fs[min(1, len(fs) - 1)]] + [fs[int(len(fs) * p)] for p in (0.3, 0.55, 0.8)]
    return ojos.cuadricula(sel, cols=2, lado=256)


def paso_calificar(videos, producto, pide):
    import ojos
    hojas = [(v, _hoja(v["url"])) for v in videos]
    hojas = [(v, h) for v, h in hojas if h]
    for ini in range(0, len(hojas), 6):
        lote = hojas[ini:ini + 6]
        bloques = []
        for j, (v, h) in enumerate(lote, 1):
            bloques += [f"Video {j} — texto: {str(v.get('texto') or '')[:100]}", h]
        LLAMADAS["claude"] += 1
        o = ojos.ver(PROMPT_VIDEOS.format(producto=producto, pide=pide), bloques, max_tokens=1200)
        for r in (o or {}).get("videos") or [] if isinstance(o, dict) else []:
            try:
                v = lote[int(r.get("n")) - 1][0]
            except Exception:
                continue
            notas = {}
            for k in ("icp", "intencion", "calidad", "gancho"):
                try:
                    notas[k] = max(1, min(10, int(r.get(k))))
                except Exception:
                    pass
            v["notas"] = notas
            v["formato"] = str(r.get("formato") or "otro")[:20]
            v["por_que"] = str(r.get("por_que") or "")[:200]
            v["nota"] = round(sum(notas.values()) / len(notas), 1) if notas else None
    return videos


def calendario(elegidos):
    """24 reels de lunes a sábado, 4 al día, alternando productos y empezando por los videos con mejor nota."""
    colas = [sorted(p["libres"], key=lambda v: -(v.get("nota") or 0)) for p in elegidos]
    nombres = [p["producto"] for p in elegidos]
    orden, i = [], 0
    while len(orden) < META_SEMANA and any(colas):
        k = i % len(colas)
        if colas[k]:
            v = colas[k].pop(0)
            orden.append({"producto": nombres[k], "url": v["url"], "nota": v.get("nota"), "formato": v.get("formato")})
        i += 1
    for n, x in enumerate(orden):
        x["dia"], x["turno"] = DIAS[n // POR_DIA] if n // POR_DIA < len(DIAS) else "siguiente semana", n % POR_DIA + 1
    return orden


# ---------- el simulacro ----------
def correr(db, resultados, fx):
    t0 = time.time()
    lista = ranking(resultados)
    hecho = leer(db)
    elegidos, descartados, reels = [], [], 0
    for i, r in enumerate(lista[:MAX_PRODUCTOS]):
        if reels >= META_SEMANA:
            break
        prod = r["producto"]
        if prod in hecho:  # retomar donde iba
            p = hecho[prod]
        else:
            t1 = time.time()
            g = r["grupo"]
            videos = [dict(v) for v in g.get("videos") or []]
            p = {"producto": prod, "modelo": g.get("producto"), "videos_mismo_modelo": len(videos),
                 "pide_pct": (g.get("comentarios") or {}).get("pide_pct"), "puntaje_previo": round(puntaje_previo(r), 1)}
            try:
                p["proveedor"] = paso_proveedor(g, fx)
                if not p["proveedor"].get("encontrado"):
                    p["descarte"] = "sin proveedor: " + str(p["proveedor"].get("motivo") or "")[:120]
                else:
                    libres = paso_instagram(videos, prod)
                    p["en_instagram"] = sum(1 for v in videos if v.get("instagram") == "en_instagram")
                    p["sin_certificar"] = sum(1 for v in videos if v.get("instagram") == "sin_certificar")
                    if len(libres) < MIN_BUENOS:
                        p["descarte"] = f"solo {len(libres)} videos libres (ya están en Instagram o no se pudo certificar)"
                    else:
                        p["libres"] = paso_calificar(libres, prod, p.get("pide_pct") or 0)
                        notas = [v["nota"] for v in p["libres"] if v.get("nota")]
                        p["nota_promedio"] = round(sum(notas) / len(notas), 1) if notas else None
                p["videos"] = videos
            except Exception as e:
                p["descarte"] = f"error: {str(e)[:150]}"
            p["minutos"] = round((time.time() - t1) / 60, 1)
            guardar(db, prod, i, p)
            print(f"· {prod}: {p.get('descarte') or str(len(p.get('libres') or [])) + ' libres'} · {p['minutos']} min", flush=True)
        if p.get("descarte"):
            descartados.append(p)
        else:
            elegidos.append(p)
            reels += len(p["libres"])
    cal = calendario(elegidos)
    resumen = {"elegidos": [x["producto"] for x in elegidos], "descartados": [(x["producto"], x["descarte"]) for x in descartados],
               "reels": len(cal), "meta": META_SEMANA, "revisados": len(elegidos) + len(descartados),
               "en_ranking": len(lista), "minutos": round((time.time() - t0) / 60, 1), "llamadas": dict(LLAMADAS),
               "calendario": cal}
    guardar(db, "__resumen__", 999, resumen)
    return resumen


def texto(res):
    l = [f"🗓️ Simulacro de una semana (modo ensayo, nada se publicó): {res['reels']} de {res['meta']} reels cubiertos.",
         f"• Productos elegidos ({len(res['elegidos'])}): {', '.join(res['elegidos']) or '—'}",
         f"• Revisados: {res['revisados']} de {res['en_ranking']} en el ranking."]
    for p, m in res["descartados"][:6]:
        l.append(f"  ❌ {p}: {m[:90]}")
    l.append(f"• Tardó {res['minutos']} min · Claude {res['llamadas']['claude']} · Instagram {res['llamadas']['instagram']} · "
             f"AliExpress {res['llamadas']['aliexpress']}")
    base = os.environ.get("PANEL_BASE") or (os.environ.get("MEDIOS_URL") or "").rsplit("/medios", 1)[0]
    rk = os.environ.get("REVISAR_CLAVE", "")
    if base and len(rk) >= 32:
        l.append(f"Calendario y videos: {base}/revisar/{rk}/simulacro")
    l.append("Mándale esta captura a Claude.")
    return "\n".join(l)


def _e(x):
    import html
    return html.escape(str(x if x is not None else ""))


def pagina(datos):
    res = datos.get("__resumen__") or {}
    prods = [v for k, v in datos.items() if k != "__resumen__" and isinstance(v, dict)]
    cal = "".join(f"<tr><td>{_e(x['dia'])}</td><td>{x['turno']}</td><td>{_e(x['producto'])}</td><td>{_e(x.get('formato'))}</td>"
                  f"<td>{_e(x.get('nota'))}</td><td><a href='{_e(x['url'])}' target=_blank>video</a></td></tr>"
                  for x in res.get("calendario") or [])
    cards = []
    for p in prods:
        pv = p.get("proveedor") or {}
        vids = "".join(
            f"<li><a href='{_e(v['url'])}' target=_blank>{(v.get('vistas') or 0) / 1e6:.1f} M</a> · {_e(v.get('instagram'))} · "
            + (f"nota <b>{_e(v.get('nota'))}</b> (ICP {_e((v.get('notas') or {}).get('icp'))}, intención {_e((v.get('notas') or {}).get('intencion'))}, "
               f"calidad {_e((v.get('notas') or {}).get('calidad'))}, gancho {_e((v.get('notas') or {}).get('gancho'))}) · {_e(v.get('formato'))} · {_e(v.get('por_que'))}"
               if v.get("nota") is not None else "") + "</li>" for v in p.get("libres") or p.get("videos") or [])
        cards.append(f"""<div class=c><h3>{'✅' if not p.get('descarte') else '❌'} {_e(p['producto'])}</h3>
<p>Modelo: {_e(p.get('modelo'))} · {p.get('videos_mismo_modelo', 0)} videos del mismo modelo · {p.get('pide_pct', 0)} % piden comprarlo
· ya en Instagram: {p.get('en_instagram', '—')} · sin certificar: {p.get('sin_certificar', '—')} · {p.get('minutos')} min</p>
<p>Proveedor: {('<a href="' + _e(pv.get('link')) + '" target=_blank>' + _e(pv.get('nombre', '')[:60]) + '</a> · costo ' + _e(pv.get('costo')) + ' USD · venta ' + _e(pv.get('venta')) + ' · ganas ' + _e(pv.get('gana')) + ' · stock ' + _e(pv.get('stock'))) if pv.get('encontrado') else '—'}</p>
{('<p style=color:#b00>' + _e(p['descarte']) + '</p>') if p.get('descarte') else ''}
<p>Nota promedio de sus videos: <b>{_e(p.get('nota_promedio'))}</b></p><ol>{vids}</ol></div>""")
    return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Simulacro de una semana</title><style>body{{font-family:system-ui;background:#f6f2ee;padding:16px;max-width:960px;margin:auto}}
.c,table{{background:#fff;border-radius:12px;padding:12px 16px;margin:12px 0}}td{{padding:3px 10px}}</style>
<h2>🗓️ Simulacro de una semana (modo ensayo: nada se publicó)</h2>
<p>{res.get('reels', 0)} de {res.get('meta', META_SEMANA)} reels cubiertos con {len(res.get('elegidos') or [])} productos ·
revisados {res.get('revisados', 0)} de {res.get('en_ranking', 0)} · {res.get('minutos', '…')} min</p>
<table><tr><td><b>Día</b></td><td><b>#</b></td><td><b>Producto</b></td><td><b>Formato</b></td><td><b>Nota</b></td><td></td></tr>{cal}</table>
{''.join(cards) or '<p>Todavía no hay resultados.</p>'}"""


def main():
    db = conectar()
    if not db.execute("SELECT pg_try_advisory_lock(%s)", (CANDADO,)).fetchone()[0]:
        return {"nota": "el simulacro ya está corriendo"}
    from trabajador import ensayo, semana
    if db.execute("SELECT 1 FROM bm.semana_marcas WHERE clave=%s", (f"simulacro_{VERSION}_hecho",)).fetchone():
        return {"nota": "el simulacro ya se hizo"}
    if not db.execute("SELECT 1 FROM bm.semana_marcas WHERE clave=%s", (f"ensayo_{ensayo.VERSION}_hecho",)).fetchone():
        return {"nota": "esperando que termine el ensayo de volumen"}
    try:
        import radar
        fx = radar.tasas()
    except Exception:
        fx = {}
    if not leer(db):
        semana.avisar("🗓️ Empecé el simulacro de una semana (modo ensayo, no se publica nada). Tarda más o menos 1 hora.")
    res = correr(db, ensayo.resultados(db), fx)
    semana.marcar(db, f"simulacro_{VERSION}_hecho")
    semana.avisar(texto(res))
    return {"nota": texto(res)}


def lanzar():
    """La tarea solo lanza el simulacro aparte y termina (el trabajador hace una tarea a la vez: no frenar la cola)."""
    import subprocess
    from trabajador import ensayo
    db = conectar()
    if db.execute("SELECT 1 FROM bm.semana_marcas WHERE clave=%s", (f"simulacro_{VERSION}_hecho",)).fetchone():
        return {"nota": "el simulacro ya se hizo"}
    if not db.execute("SELECT 1 FROM bm.semana_marcas WHERE clave=%s", (f"ensayo_{ensayo.VERSION}_hecho",)).fetchone():
        return {"nota": "esperando que termine el ensayo de volumen"}
    if not db.execute("SELECT pg_try_advisory_lock(%s)", (CANDADO,)).fetchone()[0]:
        return {"nota": "el simulacro ya está corriendo aparte"}
    db.execute("SELECT pg_advisory_unlock(%s)", (CANDADO,))
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--fondo"], cwd=str(RAIZ),
                     stdout=open("/tmp/simulacro.log", "a"), stderr=subprocess.STDOUT, start_new_session=True)
    return {"nota": "simulacro lanzado aparte"}


if __name__ == "__main__":
    if "--fondo" in sys.argv:
        main()
    else:
        json.dump(lanzar(), open("resultado.json", "w"), ensure_ascii=False, default=str)
