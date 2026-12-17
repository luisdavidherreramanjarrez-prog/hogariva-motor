"""17-dic (Luis): "probemos TikTok Shop solamente, a ver qué tal funciona". ENSAYO en modo prueba: no publica, no crea
productos, no toca la cola. Corre UNA vez y deja un reporte.

Por qué TikTok Shop: las cuentas que estudiamos (17-nov: herfinds999, myfinds999, hyyhy9…) sacan el 96 % de sus videos
de TikTok, sobre todo de AFILIADAS de TikTok Shop: videos hechos para vender (la afiliada cobra solo si vende), no
virales de entretenimiento. Y los videos vienen pegados al producto de la tienda: son del mismo producto.

Pregunta que responde: ¿hay suficientes videos de afiliadas EN ESPAÑOL, del mismo producto, con números y con gente
pidiendo comprarlo, para 30 reels por semana?

Por producto (los más vendidos de hogar en TikTok Shop México):
  1. sus videos de afiliadas (los que TikTok Shop pega al producto);
  2. Claude mira la portada de cada uno junto a la foto del producto: ¿es el mismo?, ¿hay texto en pantalla en otro
     idioma?, ¿es un negocio?;
  3. idioma: descripción en español y, en los que pasan, se escucha el audio (nada en inglés ni portugués);
  4. comentarios de cada video: % que pide comprarlo ("¿dónde lo compro?", "precio", "link"…).
Resultado: cuántos productos tienen 3 / 5 / 8 videos que sirven y cuántos tienen videos que VENDEN.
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

VERSION = "t1"
CANDADO = 771719
MIN_VISTAS = int(os.environ.get("SHOP_MIN_VISTAS", "50000"))
VENDE_PIDE = 10           # % de comentarios que piden comprarlo para decir que el video VENDE
VENDE_LEIDOS = 15         # comentarios mínimos leídos para poder juzgarlo
MAX_PRODUCTOS = int(os.environ.get("SHOP_MAX_PRODUCTOS", "20"))
MAX_VIDEOS = 15           # videos por producto que se revisan (los más vistos)
UMBRALES = (3, 5, 8)
REGIONES = ("MX", "ES", "US")

SQL = """
CREATE TABLE IF NOT EXISTS bm.ensayo_shop (
  version text NOT NULL, clave text NOT NULL, orden int, datos jsonb, creado timestamptz DEFAULT now(),
  PRIMARY KEY (version, clave));
"""

PROMPT_FILTRO = """Hogariva vende en Colombia productos para el HOGAR (cocina, limpieza, organización, baño, lavandería,
dormitorio, mascotas) a señoras de más de 30. Estos son productos de TikTok Shop (título):
{lista}
Para cada número responde si SIRVE: del hogar o muy cerca, genérico (no de una marca conocida), sin registro sanitario
(nada de químicos de limpieza líquidos, alimentos, suplementos, cosméticos ni medicamentos), que se pueda enviar fácil.
Responde SOLO JSON: {{"sirven": [números], "nombres": {{"número": "nombre común en español, 2 a 5 palabras"}}}}"""

PROMPT_PORTADAS = """FOTO 1 (REFERENCIA): el producto de TikTok Shop "{producto}".
Después vienen portadas de videos de afiliadas de ese producto, cada una con su número.
Para CADA portada responde:
- "mismo": true si muestra el MISMO producto de la referencia (misma forma; el color puede cambiar); false si es otro.
- "texto": idioma del texto escrito en pantalla: "es", "en", "pt", "otro" o "ninguno".
- "negocio": true si es una bodega, local o mostrador con mercancía.
Responde SOLO JSON: {{"videos": [{{"n": 1, "mismo": true, "texto": "es", "negocio": false}}, ...]}}"""


def conectar():
    from trabajador import cola
    db = cola.conectar()
    db.execute(SQL)
    return db


def guardar(db, clave, orden, datos):
    db.execute("INSERT INTO bm.ensayo_shop (version, clave, orden, datos) VALUES (%s,%s,%s,%s) "
               "ON CONFLICT (version, clave) DO UPDATE SET datos=EXCLUDED.datos, creado=now()",
               (VERSION, clave, orden, json.dumps(datos, ensure_ascii=False, default=str)))


def leer(db=None):
    db = db or conectar()
    db.execute(SQL)
    return {c: (d if isinstance(d, (dict, list)) else json.loads(d)) for c, d in db.execute(
        "SELECT clave, datos FROM bm.ensayo_shop WHERE version=%s ORDER BY orden", (VERSION,)).fetchall()}


# ---------- 1. productos ----------
def productos():
    """Los más vendidos de hogar en TikTok Shop México (y España/EE. UU. de respaldo), filtrados por la IA."""
    import ojos
    from trabajador import semana
    from trabajador import video_del_producto as vdp
    todos = {}
    for region in REGIONES:
        for q in semana.CONSULTAS_SHOP:
            for p in vdp.shop_buscar(q, region):
                todos.setdefault(p["id"], p)
        if len(todos) >= 120:
            break
    lista = sorted(todos.values(), key=lambda p: -p["vendidos"])[:80]
    if not lista:
        return []
    o = ojos.ver(PROMPT_FILTRO.format(lista="\n".join(f"{i + 1}. {p['titulo'][:90]}" for i, p in enumerate(lista))),
                 [], max_tokens=1500)
    sirven = set()
    nombres = {}
    if isinstance(o, dict):
        for x in o.get("sirven") or []:
            try:
                sirven.add(int(x) - 1)
            except (TypeError, ValueError):
                pass
        nombres = {str(k): str(v) for k, v in (o.get("nombres") or {}).items()}
    out = []
    for i, p in enumerate(lista):
        if i in sirven:
            out.append({**p, "nombre": nombres.get(str(i + 1)) or p["titulo"][:50]})
    return out[:MAX_PRODUCTOS]


# ---------- 2. videos ----------
def revisar_portadas(p, videos):
    import ia
    import ojos
    ref = ia.bajar_imagen(p["img"])
    if not ref:
        return
    con = [(v, ia.bajar_imagen(v.get("cover"))) for v in videos if v.get("cover")]
    con = [(v, b) for v, b in con if b]
    for ini in range(0, len(con), 6):
        lote = con[ini:ini + 6]
        bloques = ["FOTO 1 (REFERENCIA):", ref]
        for j, (_, b) in enumerate(lote, 1):
            bloques += [f"Portada {j}:", b]
        o = ojos.ver(PROMPT_PORTADAS.format(producto=p["nombre"]), bloques, max_tokens=700)
        for r in (o or {}).get("videos") or [] if isinstance(o, dict) else []:
            try:
                v = lote[int(r.get("n")) - 1][0]
            except Exception:
                continue
            v["mismo"] = bool(r.get("mismo"))
            v["texto_pantalla"] = str(r.get("texto") or "ninguno")
            v["negocio"] = bool(r.get("negocio"))


_PT = None


def descripcion_extranjera(texto):
    """True si la descripción está en inglés o portugués (más palabras comunes de esos idiomas que de español)."""
    import re
    from trabajador import descubrir
    global _PT
    if _PT is None:
        _PT = re.compile(r"\b(com|você|voce|não|nao|muito|isso|essa|esse|minha|meu|para o|uma|está|tá|faxina|casa de banho)\b")
    t = " " + str(texto or "").lower() + " "
    es, en, pt = len(descubrir._ES.findall(t)), len(descubrir._EN.findall(t)), len(_PT.findall(t))
    return max(en, pt) > es


def idioma_audio(v):
    from trabajador import simulacro
    mp4 = simulacro._mp4(v["url"])
    return simulacro.idioma_de(mp4) if mp4 else None


def probar(p):
    from trabajador import descubrir, semana
    from trabajador import video_del_producto as vdp
    t0 = time.time()
    vids = vdp.shop_videos(p["url"], p["region"])
    r = {"producto": p["nombre"], "titulo": p["titulo"], "region": p["region"], "vendidos": p["vendidos"], "url": p["url"],
         "img": p["img"], "videos_total": len(vids)}
    vids = sorted(vids, key=lambda v: -v["play_count"])[:MAX_VIDEOS]
    r["con_numeros"] = sum(1 for v in vids if v["play_count"] >= MIN_VISTAS)
    revisar_portadas(p, vids)
    hace_30 = time.time() - 30 * 86400
    sirven = []
    for v in vids:
        motivo = None
        if v["play_count"] < MIN_VISTAS:
            motivo = f"menos de {MIN_VISTAS // 1000} mil vistas"
        elif v.get("mismo") is False:
            motivo = "otro producto"
        elif v.get("negocio"):
            motivo = "negocio"
        elif v.get("texto_pantalla") in ("en", "pt", "otro"):
            motivo = f"texto en pantalla en {v['texto_pantalla']}"
        elif descripcion_extranjera(v.get("title")):
            motivo = "descripción en otro idioma"
        else:
            v["idioma"] = idioma_audio(v)
            if v["idioma"] == "otro":
                motivo = "habla en otro idioma"
            elif v["idioma"] is None:
                motivo = "no se pudo escuchar"
        v["motivo"] = motivo
        if not motivo:
            textos = semana.comentarios(v)
            c = semana.intencion(textos)
            v["comentarios"] = c
            v["vende"] = c["leidos"] >= VENDE_LEIDOS and c["pide"] >= VENDE_PIDE
            sirven.append(v)
    from trabajador import simulacro
    simulacro.MP4S.clear()
    r["sirven"] = len(sirven)
    r["venden"] = sum(1 for v in sirven if v.get("vende"))
    r["recientes"] = sum(1 for v in sirven if (v.get("create_time") or 0) >= hace_30)
    r["motivos"] = {}
    for v in vids:
        if v.get("motivo"):
            r["motivos"][v["motivo"]] = r["motivos"].get(v["motivo"], 0) + 1
    r["videos"] = [{"url": v["url"], "vistas": v["play_count"], "autor": (v.get("author") or {}).get("unique_id"),
                    "fecha": dt.datetime.fromtimestamp(v["create_time"], dt.timezone.utc).strftime("%Y-%m-%d") if v.get("create_time") else "",
                    "texto": str(v.get("title") or "")[:100], "idioma": v.get("idioma"), "motivo": v.get("motivo"),
                    "pide": (v.get("comentarios") or {}).get("pide"), "leidos": (v.get("comentarios") or {}).get("leidos"),
                    "vende": v.get("vende")} for v in vids]
    r["minutos"] = round((time.time() - t0) / 60, 1)
    return r


# ---------- reporte ----------
def resumen(rs):
    l = [f"🛍️ Ensayo de TikTok Shop (modo prueba, nada se publicó): {len(rs)} productos de hogar de los más vendidos."]
    for u in UMBRALES:
        s = sum(1 for x in rs if x.get("sirven", 0) >= u)
        v = sum(1 for x in rs if x.get("venden", 0) >= u)
        l.append(f"• Con {u}+ videos que sirven (español, mismo producto, {MIN_VISTAS // 1000} mil+): {s} · con {u}+ que VENDEN: {v}")
    tot_s = sum(x.get("sirven", 0) for x in rs)
    tot_v = sum(x.get("venden", 0) for x in rs)
    l.append(f"• En total: {tot_s} videos que sirven y {tot_v} que venden (meta: 30 por semana).")
    base = os.environ.get("PANEL_BASE") or (os.environ.get("MEDIOS_URL") or "").rsplit("/medios", 1)[0]
    rk = os.environ.get("REVISAR_CLAVE", "")
    if base and len(rk) >= 32:
        l.append(f"Detalle con cada video: {base}/revisar/{rk}/shop")
    l.append("Mándale esta captura a Claude.")
    return "\n".join(l)


def _e(x):
    import html
    return html.escape(str(x if x is not None else ""))


def pagina(datos):
    rs = [v for k, v in datos.items() if not k.startswith("__") and isinstance(v, dict)]
    fil = "".join(f"<tr><td>{u}+</td><td>{sum(1 for x in rs if x.get('sirven', 0) >= u)}</td>"
                  f"<td>{sum(1 for x in rs if x.get('venden', 0) >= u)}</td></tr>" for u in UMBRALES)
    cards = []
    for x in rs:
        vids = "".join(
            f"<li>{'💰' if v.get('vende') else ('✅' if not v.get('motivo') else '❌')} "
            f"<a href='{_e(v['url'])}' target=_blank>{(v.get('vistas') or 0) / 1000:.0f} mil</a> · {_e(v.get('fecha'))} · @{_e(v.get('autor'))} · "
            + (f"{_e(v.get('pide'))} % piden ({_e(v.get('leidos'))} leídos) · {_e(v.get('idioma'))}" if not v.get("motivo") else _e(v.get("motivo")))
            + f" · {_e((v.get('texto') or '')[:60])}</li>" for v in x.get("videos") or [])
        mot = " · ".join(f"{_e(k)}: {n}" for k, n in (x.get("motivos") or {}).items())
        cards.append(f"""<div class=c><h3>{_e(x['producto'])} <small>({_e(x.get('region'))} · {x.get('vendidos', 0):,} vendidos)</small></h3>
<p><a href='{_e(x.get('url'))}' target=_blank>Ver en TikTok Shop</a> · {_e(x.get('titulo', '')[:90])}</p>
<p>Videos de afiliadas: {x.get('videos_total', 0)} · con {MIN_VISTAS // 1000} mil+: {x.get('con_numeros', 0)} ·
<b>sirven: {x.get('sirven', 0)}</b> · <b>💰 venden: {x.get('venden', 0)}</b> · del último mes: {x.get('recientes', 0)} · {x.get('minutos')} min</p>
<p style=color:#777>Descartados: {mot or '—'}</p>{('<p style=color:#b00>' + _e(x['error']) + '</p>') if x.get('error') else ''}<ol>{vids}</ol></div>""")
    return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ensayo TikTok Shop</title><style>body{{font-family:system-ui;background:#f6f2ee;padding:16px;max-width:960px;margin:auto}}
.c,table{{background:#fff;border-radius:12px;padding:12px 16px;margin:12px 0}}td{{padding:3px 12px}}small{{color:#888;font-weight:normal}}</style>
<h2>🛍️ Ensayo de TikTok Shop (modo prueba: nada se publicó)</h2>
<p>Sirve = video de afiliada del MISMO producto, en español o sin voz (audio, texto en pantalla y descripción), {MIN_VISTAS // 1000} mil+ vistas,
sin negocio. 💰 Vende = de {VENDE_LEIDOS}+ comentarios, {VENDE_PIDE} %+ piden comprarlo.</p>
<table><tr><td><b>Videos por producto</b></td><td><b>Productos (sirven)</b></td><td><b>Productos (venden)</b></td></tr>{fil}</table>
{''.join(cards) or '<p>Todavía no hay resultados: tarda 1 a 2 horas.</p>'}"""


def main():
    db = conectar()
    if not db.execute("SELECT pg_try_advisory_lock(%s)", (CANDADO,)).fetchone()[0]:
        return {"nota": "ya está corriendo"}
    from trabajador import semana
    if db.execute("SELECT 1 FROM bm.semana_marcas WHERE clave=%s", (f"ensayo_shop_{VERSION}_hecho",)).fetchone():
        return {"nota": "ya se hizo"}
    datos = leer(db)
    if "__productos__" in datos:
        ps = datos["__productos__"]
    else:
        ps = productos()
        if not ps:
            semana.avisar("⛔ Ensayo de TikTok Shop: ScrapeCreators no devolvió productos. Lo reintento solo en 30 min.")
            return {"nota": "sin productos"}
        guardar(db, "__productos__", -1, ps)
        semana.avisar(f"🛍️ Empecé el ensayo de TikTok Shop con {len(ps)} productos de hogar (no se publica nada). "
                      "Tarda 1 a 2 horas; te aviso al terminar.")
    for i, p in enumerate(ps):
        if p["nombre"] in datos:
            continue
        try:
            r = probar(p)
        except Exception as e:
            r = {"producto": p["nombre"], "error": str(e)[:200], "sirven": 0, "venden": 0}
        guardar(db, p["nombre"], i, r)
        print(f"· {p['nombre']}: sirven {r.get('sirven')} · venden {r.get('venden')} · {r.get('minutos')} min", flush=True)
    rs = [v for k, v in leer(db).items() if not k.startswith("__")]
    semana.marcar(db, f"ensayo_shop_{VERSION}_hecho")
    semana.avisar(resumen(rs))
    return {"nota": resumen(rs)}


def lanzar():
    import subprocess
    db = conectar()
    if db.execute("SELECT 1 FROM bm.semana_marcas WHERE clave=%s", (f"ensayo_shop_{VERSION}_hecho",)).fetchone():
        return {"nota": "ya se hizo"}
    if not db.execute("SELECT pg_try_advisory_lock(%s)", (CANDADO,)).fetchone()[0]:
        return {"nota": "ya está corriendo aparte"}
    db.execute("SELECT pg_advisory_unlock(%s)", (CANDADO,))
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--fondo"], cwd=str(RAIZ),
                     stdout=open("/tmp/ensayo_shop.log", "a"), stderr=subprocess.STDOUT, start_new_session=True)
    return {"nota": "ensayo de TikTok Shop lanzado aparte"}


if __name__ == "__main__":
    if "--fondo" in sys.argv:
        main()
    else:
        json.dump(lanzar(), open("resultado.json", "w"), ensure_ascii=False, default=str)
