"""17-dic (Luis): PRUEBA DE VOLUMEN de la validación nueva, en MODO ENSAYO. No publica, no toca la cola, no toca la
tienda ni la tanda actual: solo busca, mira y deja un reporte.

"Si no valida fácil hay que cambiarlo; la idea es que valide fácil." La regla que se prueba:
  Un producto está validado cuando tiene VARIOS videos del MISMO modelo con buenos números (100 mil vistas o más) y
  gente pidiéndolo. Se cuentan solo los del mismo modelo, confirmado mirando CUADROS del video (no la portada).

Para elegir el umbral con datos, el reporte dice cuántos productos pasarían con 5, 8, 10 y 15 videos del mismo modelo
(siempre con al menos 1 video de 1 millón).

Por producto:
  1. 3 búsquedas en TikTok por Apify (exacta en español, general en español, en inglés), de cualquier año.
  2. Ganadores = 100 mil vistas o más (cualquier idioma: el audio en otro idioma ya sale con música).
  3. Agrupar por modelo: el video más visto es el ancla del grupo A; Claude mira 4 cuadros de cada video junto al
     producto del ancla (mismo / otro / no se ve, y si es negocio o combo). El más visto que quedó fuera es el ancla del
     grupo B, y así hasta 3 grupos. Se queda el grupo más grande.
  4. Comentarios de los 3 mejores del grupo: % que pide comprarlo y cuántos dicen que ya lo tienen.
Se corre UNA vez (tarea ensayo_validacion) y el resultado queda en bm.ensayo_validacion y en el panel (/ensayo).
"""
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "motor"))

VERSION = "v1"
MIN_VISTAS = int(os.environ.get("ENSAYO_MIN_VISTAS", "100000"))
MILLON = 1_000_000
MAX_GANADORES = int(os.environ.get("ENSAYO_MAX_GANADORES", "24"))  # por producto (los más vistos)
MAX_GRUPOS = 3
POR_LOTE = 8
UMBRALES = (5, 8, 10, 15)
APIFY_EXTRA = int(os.environ.get("ENSAYO_APIFY_EXTRA", "2500"))  # resultados de Apify permitidos SOLO para esta prueba

SQL = """
CREATE TABLE IF NOT EXISTS bm.ensayo_validacion (
  version text NOT NULL, producto text NOT NULL, orden int, datos jsonb, creado timestamptz DEFAULT now(),
  PRIMARY KEY (version, producto));
"""

# Los 5 de la prueba a mano (para comparar con lo que vio Luis) + los que propone la IA con el filtro de Hogariva
SEMILLA = [
    {"producto": "Rodillo quita pelos de mascota reutilizable",
     "busquedas": ["rodillo quita pelos mascotas", "quita pelusa reutilizable", "reusable lint roller pet hair"]},
    {"producto": "Organizador deslizante debajo del fregadero",
     "busquedas": ["organizador debajo del fregadero", "organizador deslizante cocina", "under sink organizer"]},
    {"producto": "Cepillo eléctrico giratorio de limpieza",
     "busquedas": ["cepillo eléctrico limpieza baño", "cepillo giratorio inalámbrico", "electric spin scrubber"]},
    {"producto": "Ducha turbo de alta presión con filtro",
     "busquedas": ["regadera alta presión filtro", "ducha turbo", "high pressure shower head filter"]},
    {"producto": "Dispensador de arroz con medidor",
     "busquedas": ["dispensador de arroz", "dispensador de granos cocina", "rice dispenser"]},
]

PROMPT_CANDIDATOS = """Eres experto en productos virales de TikTok para dropshipping.
Hogariva vende en Colombia productos para el HOGAR (cocina, limpieza, organización, baño, lavandería, mascotas) a
señoras de más de 30 que llevan la casa. Trabaja con productos YA VIRALES que demostraron que venden con sus números en
videos (de 2026 o de años anteriores), que resuelven un problema diario que se ve en video (antes/después o demostración),
que son una solución permanente (no una moda), genéricos (no de marca), fáciles de enviar (livianos, no frágiles, sin
tallas ni colores obligatorios) y sin registro sanitario (nada de químicos, alimentos, cosméticos ni medicamentos).
Lo que más importa: que el ICP sea ENORME (muchísimas señoras lo necesitan).
No incluyas estos (ya están en la prueba): {excluir}.
Dame {n} productos distintos entre sí. Para cada uno, 3 búsquedas de TikTok: la más exacta en español, una general en
español y una en inglés (como lo busca la gente, 2 a 5 palabras).
Responde SOLO JSON: {{"productos": [{{"producto": "nombre común en español", "busquedas": ["...", "...", "..."]}}]}}"""

PROMPT_GRUPO = """La FOTO 1 (REFERENCIA) es este producto: {producto}. Rasgos: {rasgos}.
Después vienen videos de TikTok, cada uno como 4 cuadros en una sola imagen con su número.
Para CADA video responde:
- "es": "mismo" si el producto principal es el MISMO modelo de la referencia (misma forma, estructura, piezas y
  mecanismo; el color o el tamaño pueden cambiar); "otro" si es otro producto o un modelo diferente aunque haga lo
  mismo; "no_se_ve" si los cuadros no dejan ver el producto.
- "negocio": true si es un negocio o tienda (bodega, local, estantes de mercancía, cajas apiladas para vender, logo de
  tienda, mostrador). Una persona en su casa NO es negocio.
- "combo": true si vende o muestra como protagonistas otros productos además de este.
Sé estricto: la clienta compra lo que ve en el video.
Responde SOLO JSON: {{"videos": [{{"n": 1, "es": "mismo|otro|no_se_ve", "negocio": false, "combo": false}}, ...]}}"""


# ---------- base de datos ----------
def conectar():
    from trabajador import cola
    db = cola.conectar()
    db.execute(SQL)
    return db


def guardar(db, producto, orden, datos):
    db.execute("INSERT INTO bm.ensayo_validacion (version, producto, orden, datos) VALUES (%s,%s,%s,%s) "
               "ON CONFLICT (version, producto) DO UPDATE SET datos=EXCLUDED.datos, creado=now()",
               (VERSION, producto, orden, json.dumps(datos, ensure_ascii=False, default=str)))


def hechos(db):
    return {r[0] for r in db.execute("SELECT producto FROM bm.ensayo_validacion WHERE version=%s", (VERSION,)).fetchall()}


def resultados(db=None, version=VERSION):
    db = db or conectar()
    out = [r[0] if isinstance(r[0], (dict, list)) else json.loads(r[0]) for r in db.execute(
        "SELECT datos FROM bm.ensayo_validacion WHERE version=%s AND producto <> '__candidatos__' ORDER BY orden",
        (version,)).fetchall()]
    return [x for x in out if isinstance(x, dict) and x.get("producto")]


# ---------- candidatos ----------
def candidatos(n_ia=15):
    import ojos
    excluir = ", ".join(c["producto"] for c in SEMILLA)
    o = ojos.ver(PROMPT_CANDIDATOS.format(n=n_ia, excluir=excluir), [], max_tokens=2500)
    extra = []
    for c in (o or {}).get("productos") or [] if isinstance(o, dict) else []:
        if isinstance(c, dict) and c.get("producto") and len(c.get("busquedas") or []) >= 2:
            extra.append({"producto": str(c["producto"])[:80], "busquedas": [str(b)[:60] for b in c["busquedas"][:3]],
                          "fuente": "IA"})
    return [{**c, "fuente": "prueba a mano"} for c in SEMILLA] + extra[:n_ia]


# ---------- videos ----------
def buscar_videos(busquedas):
    import apify_tiktok
    vistos, out = set(), []
    for q in busquedas:
        for v in apify_tiktok.buscar(q, n=30, dias=3650):
            if v["video_id"] not in vistos:
                vistos.add(v["video_id"])
                v["q"] = q
                out.append(v)
    return out


def hoja(v):
    """4 cuadros del video en una imagen (None si no se pudo bajar)."""
    try:
        import ojos
        import tiktok
        mp4 = tiktok.bajar_mp4(v["url"])
        fs = tiktok.fotogramas(mp4, 4) if mp4 else []
        return (ojos.cuadricula(fs, cols=2, lado=256), mp4) if fs else (None, mp4)
    except Exception:
        return None, None


def comparar(ref, producto, rasgos, hojas):
    """hojas: lista de (indice, jpg). Devuelve {indice: {"es", "negocio", "combo"}}."""
    import ojos
    out = {}
    for ini in range(0, len(hojas), POR_LOTE):
        lote = hojas[ini:ini + POR_LOTE]
        bloques = ["FOTO 1 (REFERENCIA):", ref]
        for j, (_, h) in enumerate(lote, 1):
            bloques += [f"Video {j}:", h]
        o = ojos.ver(PROMPT_GRUPO.format(producto=producto, rasgos=str(rasgos or "-")[:200]), bloques, max_tokens=900)
        for r in (o or {}).get("videos") or [] if isinstance(o, dict) else []:
            try:
                j = int(r.get("n")) - 1
            except Exception:
                continue
            if 0 <= j < len(lote):
                out[lote[j][0]] = {"es": str(r.get("es") or "no_se_ve"), "negocio": bool(r.get("negocio")),
                                   "combo": bool(r.get("combo"))}
    return out


def agrupar(ganadores):
    """Grupos del MISMO modelo. Cada grupo: ancla (el más visto que queda), qué producto es y sus videos."""
    import ojos
    hojas, mp4s = {}, {}
    for i, v in enumerate(ganadores):
        h, mp4 = hoja(v)
        if h:
            hojas[i], mp4s[i] = h, mp4
    libres = [i for i in range(len(ganadores)) if i in hojas]
    grupos, sin_ver = [], [i for i in range(len(ganadores)) if i not in hojas]
    while libres and len(grupos) < MAX_GRUPOS:
        a = libres[0]
        info = ojos.identificar(mp4s[a], ganadores[a].get("title") or "") if mp4s.get(a) else None
        if not info or not info.get("es_producto", True):
            libres.remove(a)
            sin_ver.append(a)
            continue
        ref = (info.get("recortes") or [None])[0] or hojas[a]
        veredictos = comparar(ref, info["producto"], info.get("rasgos"), [(i, hojas[i]) for i in libres if i != a])
        miembros = [a] + [i for i in libres if i != a and veredictos.get(i, {}).get("es") == "mismo"]
        malos = {i: veredictos[i] for i in miembros if i != a and (veredictos[i]["negocio"] or veredictos[i]["combo"])}
        grupos.append({"producto": info["producto"], "rasgos": str(info.get("rasgos") or "")[:200],
                       "miembros": [i for i in miembros if i not in malos],
                       "descartados": [{"i": i, "por": "negocio" if r["negocio"] else "combo"} for i, r in malos.items()]})
        libres = [i for i in libres if i not in miembros]
    return grupos, sin_ver


def comentarios_grupo(videos):
    import apify_tiktok
    from trabajador import semana
    textos = []
    for v in videos[:3]:
        textos += apify_tiktok.comentarios(v["url"], n=40)
    r = semana.intencion(textos)
    return {"leidos": r["leidos"], "pide_pct": r["pide"], "ya_lo_tienen": r["compradores"], "quejas_pct": r["quejas"]}


def ficha_video(v):
    from trabajador import descubrir
    return {"url": v["url"], "vistas": v["play_count"], "me_gusta": v.get("digg_count"), "comentarios": v.get("comment_count"),
            "fecha": dt.datetime.fromtimestamp(v["create_time"], dt.timezone.utc).strftime("%Y-%m-%d") if v.get("create_time") else "",
            "espanol": descubrir.en_espanol(v), "autor": (v.get("author") or {}).get("unique_id"),
            "texto": str(v.get("title") or "")[:120], "busqueda": v.get("q")}


def probar(c):
    """Un candidato de punta a punta. Devuelve el dict del reporte."""
    t0 = time.time()
    todos = buscar_videos(c["busquedas"])
    ganadores = sorted([v for v in todos if v["play_count"] >= MIN_VISTAS], key=lambda v: -v["play_count"])[:MAX_GANADORES]
    r = {"producto": c["producto"], "fuente": c.get("fuente"), "busquedas": c["busquedas"], "videos_vistos": len(todos),
         "ganadores": len(ganadores)}
    if not ganadores:
        r.update({"grupo": None, "pasa": {str(u): False for u in UMBRALES}, "segundos": round(time.time() - t0)})
        return r
    grupos, sin_ver = agrupar(ganadores)
    grupos.sort(key=lambda g: -len(g["miembros"]))
    r["sin_poder_ver"] = len(sin_ver)
    r["grupos"] = [{"producto": g["producto"], "videos": len(g["miembros"]), "descartados": len(g["descartados"])} for g in grupos]
    clasificados = sum(len(g["miembros"]) + len(g["descartados"]) for g in grupos) + len(sin_ver)
    r["modelos_distintos_en_la_busqueda"] = len(grupos) + (1 if clasificados < len(ganadores) else 0)  # +1: quedaron más modelos
    if grupos:
        g = grupos[0]
        vids = [ganadores[i] for i in g["miembros"]]
        hace_un_ano = time.time() - 365 * 86400
        r["grupo"] = {"producto": g["producto"], "rasgos": g["rasgos"], "videos": [ficha_video(v) for v in vids],
                      "n": len(vids), "de_1_millon": sum(1 for v in vids if v["play_count"] >= MILLON),
                      "en_espanol": sum(1 for v in vids if ficha_video(v)["espanol"]),
                      "ultimo_ano": sum(1 for v in vids if (v.get("create_time") or 0) >= hace_un_ano),
                      "descartados": [{"url": ganadores[d["i"]]["url"], "por": d["por"]} for d in g["descartados"]],
                      "comentarios": comentarios_grupo(vids)}
        n, m = r["grupo"]["n"], r["grupo"]["de_1_millon"]
        r["pasa"] = {str(u): n >= u and m >= 1 for u in UMBRALES}
    else:
        r["grupo"] = None
        r["pasa"] = {str(u): False for u in UMBRALES}
    r["segundos"] = round(time.time() - t0)
    return r


# ---------- reporte ----------
def resumen(rs):
    lineas = [f"🧪 Prueba de volumen de la validación nueva (modo ensayo, nada se publicó): {len(rs)} productos."]
    for u in UMBRALES:
        ok = [x["producto"] for x in rs if (x.get("pasa") or {}).get(str(u))]
        lineas.append(f"• Con {u} videos del mismo modelo (y 1 de 1 M): pasan {len(ok)}" + (f" → {', '.join(ok)[:300]}" if ok else ""))
    mezcla = [x for x in rs if (x.get("modelos_distintos_en_la_busqueda") or 0) >= 2]
    lineas.append(f"• Búsquedas que mezclaban varios modelos: {len(mezcla)} de {len(rs)} (el sistema viejo los contaba juntos).")
    base = os.environ.get("PANEL_BASE") or (os.environ.get("MEDIOS_URL") or "").rsplit("/medios", 1)[0]
    rk = os.environ.get("REVISAR_CLAVE", "")
    if base and len(rk) >= 32:
        lineas.append(f"Detalle con los videos agrupados: {base}/revisar/{rk}/ensayo")
    lineas.append("Mándale esta captura a Claude.")
    return "\n".join(lineas)


def _e(x):
    import html
    return html.escape(str(x if x is not None else ""))


def pagina(rs):
    """La pestaña Ensayo del panel: cuántos pasan con cada umbral y, por producto, sus videos agrupados con su link."""
    fil = "".join(f"<tr><td>{u}</td><td><b>{sum(1 for x in rs if (x.get('pasa') or {}).get(str(u)))}</b> de {len(rs)}</td></tr>"
                  for u in UMBRALES)
    cards = []
    for x in rs:
        g = x.get("grupo") or {}
        pasa = " ".join(("✅" if (x.get("pasa") or {}).get(str(u)) else "·") + str(u) for u in UMBRALES)
        vids = "".join(f"<li><a href='{_e(v['url'])}' target='_blank'>{v['vistas'] / 1e6:.1f} M</a> · {_e(v['fecha'])} · "
                       f"{'ES' if v['espanol'] else 'otro idioma'} · @{_e(v['autor'])} · {_e(v['texto'][:70])}</li>"
                       for v in g.get("videos") or [])
        desc = "".join(f"<li>❌ {_e(d['por'])}: <a href='{_e(d['url'])}' target='_blank'>video</a></li>" for d in g.get("descartados") or [])
        grupos = " · ".join(f"{_e(o['producto'])} ({o['videos']})" for o in x.get("grupos") or [])
        com = g.get("comentarios") or {}
        cards.append(f"""<div class=c><h3>{_e(x['producto'])} <small>({_e(x.get('fuente'))})</small></h3>
<p>{pasa}</p><p>Videos vistos: {x.get('videos_vistos', 0)} · con 100 mil+ vistas: {x.get('ganadores', 0)} ·
modelos distintos en la búsqueda: {x.get('modelos_distintos_en_la_busqueda', 0)} · sin poder mirar: {x.get('sin_poder_ver', 0)}</p>
<p><b>Modelo con más videos:</b> {_e(g.get('producto') or '—')} — <b>{g.get('n', 0)} videos</b> ({g.get('de_1_millon', 0)} de 1 M+,
{g.get('en_espanol', 0)} en español, {g.get('ultimo_ano', 0)} del último año)</p>
<p>Comentarios: {com.get('leidos', 0)} leídos · {com.get('pide_pct', 0)} % piden comprarlo · {com.get('ya_lo_tienen', 0)} ya lo tienen</p>
<p style=color:#777>Grupos: {grupos or '—'}</p><ol>{vids}</ol>{('<ul>' + desc + '</ul>') if desc else ''}
{('<p style=color:#b00>Error: ' + _e(x['error']) + '</p>') if x.get('error') else ''}</div>""")
    return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ensayo de validación</title><style>body{{font-family:system-ui;background:#f6f2ee;padding:16px;max-width:900px;margin:auto}}
.c{{background:#fff;border-radius:12px;padding:12px 16px;margin:12px 0}}table{{background:#fff;border-radius:10px;padding:8px}}
td{{padding:4px 12px}}small{{color:#888;font-weight:normal}}</style>
<h2>🧪 Prueba de volumen (modo ensayo: nada se publicó)</h2>
<p>Un producto pasa con N videos del <b>mismo modelo</b> con 100 mil vistas o más, y al menos 1 de 1 millón.</p>
<table><tr><td><b>Umbral</b></td><td><b>Productos que pasan</b></td></tr>{fil}</table>
{''.join(cards) or '<p>Todavía no hay resultados: la prueba tarda 1 a 2 horas.</p>'}"""


def main():
    db = conectar()
    if not db.execute("SELECT pg_try_advisory_lock(771717)").fetchone()[0]:
        return {"nota": "ya hay un ensayo corriendo"}
    from trabajador import semana
    if db.execute("SELECT 1 FROM bm.semana_marcas WHERE clave=%s", (f"ensayo_{VERSION}_hecho",)).fetchone():
        return {"nota": "el ensayo ya se hizo"}
    import apify_tiktok
    try:
        usado = apify_tiktok.uso_mes() or 0
        apify_tiktok.TOPE_MES = max(apify_tiktok.TOPE_MES, usado + APIFY_EXTRA)
    except Exception:
        pass
    lista_guardada = db.execute("SELECT datos FROM bm.ensayo_validacion WHERE version=%s AND producto='__candidatos__'",
                                (VERSION,)).fetchone()
    if lista_guardada:
        cs = lista_guardada[0] if isinstance(lista_guardada[0], list) else json.loads(lista_guardada[0])
    else:
        cs = candidatos()
        guardar(db, "__candidatos__", -1, cs)
        semana.avisar(f"🧪 Empecé la prueba de volumen en modo ensayo con {len(cs)} productos (no se publica nada). "
                      "Tarda 1 a 2 horas; te aviso al terminar.")
    ya = hechos(db) - {"__candidatos__"}
    for i, c in enumerate(cs):
        if c["producto"] in ya:
            continue
        try:
            r = probar(c)
        except Exception as e:
            r = {"producto": c["producto"], "error": str(e)[:200], "pasa": {str(u): False for u in UMBRALES}}
        r["orden"] = i
        guardar(db, c["producto"], i, r)
        print(f"· {c['producto']}: {r.get('ganadores')} ganadores · grupo {((r.get('grupo') or {}).get('n'))} · "
              f"{r.get('segundos')} s · pasa {r.get('pasa')}", flush=True)
    rs = resultados(db)
    semana.marcar(db, f"ensayo_{VERSION}_hecho")
    semana.avisar(resumen(rs))
    return {"nota": resumen(rs)}


def lanzar():
    """17-dic (Luis: "¿por qué no publicó el video de las 11:30?"): el trabajador hace UNA tarea a la vez, y el ensayo
    (1 a 2 horas) tenía la cola parada: no se publicaba nada mientras corría. Ahora la tarea solo LANZA el ensayo como
    proceso aparte y termina de una; la cola sigue publicando. Si el contenedor se reinicia, la tarea de cada hora lo
    vuelve a lanzar y sigue donde iba (los productos ya probados no se repiten)."""
    import subprocess
    db = conectar()
    if db.execute("SELECT 1 FROM bm.semana_marcas WHERE clave=%s", (f"ensayo_{VERSION}_hecho",)).fetchone():
        return {"nota": "el ensayo ya se hizo"}
    if not db.execute("SELECT pg_try_advisory_lock(771717)").fetchone()[0]:
        return {"nota": "el ensayo ya está corriendo aparte"}
    db.execute("SELECT pg_advisory_unlock(771717)")
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--fondo"], cwd=str(RAIZ),
                     stdout=open("/tmp/ensayo.log", "a"), stderr=subprocess.STDOUT, start_new_session=True)
    return {"nota": "ensayo lanzado aparte (la cola sigue libre)"}


if __name__ == "__main__":
    if "--fondo" in sys.argv:
        main()  # en fondo NO escribe resultado.json: ese archivo es de la tarea que esté corriendo en la cola
    else:
        out = lanzar()
        json.dump(out, open("resultado.json", "w"), ensure_ascii=False, default=str)
