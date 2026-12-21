"""Panel de Estados Unidos (21-dic, Luis: "cambio total de mi panel con las nuevas sesiones, productos, calendario y
videos"). Una sola página, en español para Luis, con lo que hoy maneja el sistema:

- Cuentas: el Instagram y la página de Facebook donde se publica (si falta alguna, lo dice).
- Próximas publicaciones: los siguientes horarios (hora de Nueva York y de Colombia) y qué video sale en cada uno.
- Calendario: cada video con su producto y su estado (en fila, preparándose, publicado en Instagram / Facebook, error).
- Productos de la tienda: precios Buy 1/2/3, ahorro real del Buy 2, ganancia, de dónde sale y cuántos videos tiene.
- Gasto de IA del mes.

Solo lee. Nunca publica ni cambia nada (el único "escribir" es pasar el calendario del ensayo a la fila, que el sistema
igual hace en cada horario y no repite nada)."""
import datetime as dt
import html
import json
import os
import re
from pathlib import Path

NY = "America/New_York"
CO = "America/Bogota"
RED = {"A": "Instagram", "B": "Facebook"}


def _e(x):
    return html.escape(str(x if x is not None else ""))


def _vid(url):
    m = re.search(r"/video/(\d+)", str(url or ""))
    return m.group(1) if m else re.sub(r"\D", "", str(url or ""))[-19:]


def carpetas(medios):
    """{últimos 6 dígitos del video: manifiesto} de los reels ya preparados (la carpeta termina en esos 6 dígitos)."""
    out = {}
    raiz = Path(medios)
    if not raiz.is_dir():
        return out
    for c in raiz.iterdir():
        m = c / "manifiesto.json"
        if not (c.is_dir() and m.exists()):
            continue
        try:
            d = json.loads(m.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out[c.name[-6:]] = {"carpeta": c.name, "m": d, "reel": (c / "reel.mp4").exists()}
    return out


def estado_video(estado, man):
    """Texto corto del estado de un video del calendario."""
    if estado == "pendiente":
        return "en fila", "fila"
    pubs = ((man or {}).get("m") or {}).get("publicaciones") or {}
    redes = []
    for letra in ("A", "B"):
        p = pubs.get(f"usa_{letra}") or {}
        if p.get("estado"):
            ok = p["estado"] not in ("error", "no configurada")
            redes.append((RED[letra], ok, p.get("enlace") or "", p.get("estado")))
    if redes:
        if all(r[1] for r in redes):
            return "publicado", "ok"
        return "con problema", "mal"
    if man and man.get("reel"):
        return "listo, publicando", "va"
    return "preparando el video", "va"


def proximos(ahora=None, horas=None, n=4):
    from zoneinfo import ZoneInfo
    from trabajador import usa
    horas = horas or usa.HORAS_ET
    ahora = ahora or dt.datetime.now(ZoneInfo(NY))
    out, d = [], ahora.date()
    while len(out) < n:
        for h in sorted(horas):
            t = dt.datetime(d.year, d.month, d.day, h, 0, tzinfo=ZoneInfo(NY))
            if t + dt.timedelta(minutes=45) > ahora and len(out) < n:
                out.append(t)
        d += dt.timedelta(days=1)
    return out


def leer(db=None, medios=None, ahora=None):
    from trabajador import usa
    db = db or usa.conectar()
    try:
        usa.cargar(db)
    except Exception:
        pass
    medios = medios or os.environ.get("MEDIOS_DIR", "/medios")
    man = carpetas(medios)
    prods = {}
    for producto, handle, url, titulo, datos in db.execute(
            "SELECT producto, handle, url, titulo, datos FROM bm.usa_productos WHERE handle IS NOT NULL ORDER BY creado").fetchall():
        d = datos if isinstance(datos, dict) else json.loads(datos or "{}")
        prods[producto] = {"titulo": titulo, "url": url, "d": d, "videos": {"fila": 0, "salieron": 0}}
    cal = []
    for vid, orden, cuenta, producto, video, estado, franja, publicado in db.execute(
            "SELECT id, orden, cuenta, producto, video, estado, franja, publicado FROM bm.usa_videos ORDER BY orden, id").fetchall():
        p = prods.get(producto)
        m = man.get(_vid(video)[-6:]) if estado != "pendiente" else None
        txt, clase = estado_video(estado, m)
        archivado = bool(p and p["d"].get("archivado"))
        if p:
            p["videos"]["fila" if estado == "pendiente" else "salieron"] += 1
        cal.append({"id": vid, "producto": (p or {}).get("titulo") or producto, "url": (p or {}).get("url"), "video": video,
                    "estado": txt, "clase": "arch" if archivado and estado == "pendiente" else clase,
                    "archivado": archivado, "sin_tienda": p is None, "franja": franja, "publicado": publicado,
                    "redes": (((m or {}).get("m") or {}).get("publicaciones") or {})})
    cuentas = {letra: ":" in os.environ.get(f"USA_CUENTA_{letra}", "") for letra in ("A", "B")}
    gasto = None
    try:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "motor"))
        import ia
        gasto = ia.gasto_mes()
    except Exception:
        pass
    fila = [c for c in cal if c["clase"] == "fila"]
    return {"cuentas": cuentas, "productos": prods, "calendario": cal, "fila": fila,
            "proximos": proximos(ahora), "gasto": gasto, "horas": list(usa.HORAS_ET)}


CSS = """
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,Segoe UI,sans-serif;background:#F4F6FA;color:#0B1F38}
header{background:#0B1F38;color:#fff;padding:18px 18px 14px}header h1{margin:0;font-size:22px}header p{margin:4px 0 0;color:#C9D3E3;font-size:14px}
header nav{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}header nav a{color:#0B1F38;background:#FFD5D7;border-radius:999px;padding:7px 12px;font-size:13px;font-weight:700;text-decoration:none}
main{max-width:1100px;margin:0 auto;padding:14px}
.card{background:#fff;border:1px solid #E3E8F0;border-radius:16px;padding:16px;margin:0 0 14px}
.card h2{margin:0 0 10px;font-size:18px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.k{background:#F4F6FA;border-radius:12px;padding:12px}.k b{display:block;font-size:24px}.k span{font-size:13px;color:#4A5A72}
.ok{color:#1E6B3A}.mal{color:#B3261E}.va{color:#8A5A00}.fila{color:#4A5A72}.arch{color:#8391A7;text-decoration:line-through}
.pill{display:inline-block;border-radius:999px;padding:3px 9px;font-size:12px;font-weight:800}
.pill.ok{background:#E7F6EC}.pill.mal{background:#FDE8E7}.pill.va{background:#FFF3D6}.pill.fila{background:#EEF1F6}.pill.arch{background:#EEF1F6}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:8px 6px;border-bottom:1px solid #EEF1F6;vertical-align:top}
th{font-size:12px;color:#4A5A72;text-transform:uppercase;letter-spacing:.04em}
td a{color:#0B1F38}.num{font-variant-numeric:tabular-nums;white-space:nowrap}
.prox{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}
.prox div{border:1px solid #E3E8F0;border-radius:12px;padding:12px}.prox b{font-size:16px}.prox small{display:block;color:#4A5A72}
.aviso{background:#FDE8E7;border:1px solid #F3B7B3;color:#7A1C16;border-radius:12px;padding:12px;margin:0 0 14px;font-weight:600}
@media(max-width:700px){.oc{display:none}}
"""


def _hora(t):
    from zoneinfo import ZoneInfo
    co = t.astimezone(ZoneInfo(CO))
    dias = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
    return f"{dias[t.weekday()]} {t:%d} · {t:%I:%M %p} Nueva York", f"{co:%I:%M %p} en Colombia"


def pagina(d, base=""):
    c = d["cuentas"]
    prods = d["productos"]
    activos = {k: v for k, v in prods.items() if not v["d"].get("archivado")}
    fila = [x for x in d["fila"] if not x["archivado"] and not x["sin_tienda"]]
    salieron = [x for x in d["calendario"] if x["clase"] in ("ok", "mal", "va")]
    dias = len(fila) / max(len(d["horas"]), 1)
    out = [f"<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
           f"<title>Panel Hogariva · EE. UU.</title><style>{CSS}</style>",
           "<header><h1>Hogariva · Estados Unidos 🇺🇸</h1><p>Lo que hace el sistema ahora: productos, calendario y videos.</p>"
           f"<nav><a href='{base}usa'>Búsqueda de productos</a><a href='{base}colombia/'>Panel viejo (Colombia)</a>"
           "<a href='https://hogariva.shop' target='_blank'>Ver la tienda</a></nav></header><main>"]
    faltan = [RED[x] for x in ("A", "B") if not c.get(x)]
    if faltan:
        out.append(f"<div class='aviso'>⚠️ Falta configurar {' y '.join(faltan)}: ahí no se publica. "
                   "Ponla con claves.sh (USA_CUENTA_A / USA_CUENTA_B).</div>")
    gasto = "—" if d["gasto"] is None else f"${d['gasto']:.2f}"
    out.append("<section class='card'><h2>Resumen</h2><div class='grid'>"
               f"<div class='k'><b>{len(activos)}</b><span>productos en la tienda</span></div>"
               f"<div class='k'><b>{len(fila)}</b><span>videos en fila</span></div>"
               f"<div class='k'><b>{dias:.0f} días</b><span>de publicaciones ({len(d['horas'])} al día)</span></div>"
               f"<div class='k'><b>{len(salieron)}</b><span>videos ya enviados</span></div>"
               f"<div class='k'><b class='{'ok' if c.get('A') else 'mal'}'>{'✓' if c.get('A') else '✗'} Instagram</b>"
               f"<span>@hogariva</span></div>"
               f"<div class='k'><b class='{'ok' if c.get('B') else 'mal'}'>{'✓' if c.get('B') else '✗'} Facebook</b>"
               f"<span>página Hogariva.</span></div>"
               f"<div class='k'><b>{gasto}</b><span>gasto de Claude este mes (las IA gratis van primero)</span></div>"
               "</div></section>")
    out.append("<section class='card'><h2>Próximas publicaciones</h2><div class='prox'>")
    for i, t in enumerate(d["proximos"]):
        ny, co = _hora(t)
        v = fila[i] if i < len(fila) else None
        que = f"<a href='{_e(v['url'])}' target='_blank'>{_e(v['producto'])}</a>" if v else "no hay video en fila"
        out.append(f"<div><b>{_e(ny)}</b><small>{_e(co)}</small><p style='margin:8px 0 0'>{que}</p>"
                   "<small>sale en Instagram y Facebook a la vez</small></div>")
    out.append("</div></section>")
    out.append("<section class='card'><h2>Productos de la tienda</h2><table><tr><th>Producto</th><th>Buy 1</th>"
               "<th>Buy 2</th><th class='oc'>Ahorro Buy 2</th><th class='oc'>Gana</th><th class='oc'>Envío</th><th>Videos</th></tr>")
    for k, p in sorted(prods.items(), key=lambda x: (bool(x[1]["d"].get("archivado")), x[1]["titulo"] or "")):
        pr = p["d"].get("precios") or {}
        b1, b2 = pr.get("buy1"), pr.get("buy2")
        ah = f"{round(100 * (1 - b2 / (2 * b1)))}%" if b1 and b2 else "—"
        arch = p["d"].get("archivado")
        nombre = f"<a href='{_e(p['url'])}' target='_blank'>{_e(p['titulo'])}</a>" + (" <span class='pill arch'>archivado</span>" if arch else "")
        origen = "🇺🇸 bodega EE. UU." if p["d"].get("origen", "US") == "US" else "🌏 internacional"
        out.append(f"<tr class='{'arch' if arch else ''}'><td>{nombre}</td><td class='num'>${_e(b1)}</td><td class='num'>${_e(b2)}</td>"
                   f"<td class='num oc'>{ah}</td><td class='num oc'>${_e(pr.get('ganancia1'))}</td><td class='oc'>{origen}</td>"
                   f"<td class='num'>{p['videos']['fila']} en fila · {p['videos']['salieron']} enviados</td></tr>")
    if not prods:
        out.append("<tr><td colspan='7'>Todavía no hay productos de EE. UU. en la tienda.</td></tr>")
    out.append("</table></section>")
    out.append("<section class='card'><h2>Calendario de videos</h2><table><tr><th>#</th><th>Producto</th><th>Estado</th>"
               "<th class='oc'>Video original</th></tr>")
    vistos = ([x for x in d["calendario"] if x["clase"] in ("ok", "mal", "va")][-15:]
              + [x for x in d["calendario"] if x["clase"] in ("fila", "arch")][:40])
    for i, x in enumerate(vistos, 1):
        redes = ""
        for letra in ("A", "B"):
            p = x["redes"].get(f"usa_{letra}") or {}
            if p.get("enlace"):
                redes += f" <a href='{_e(p['enlace'])}' target='_blank'>ver en {RED[letra]}</a>"
            elif p.get("estado") in ("error", "no configurada"):
                redes += f" <span class='mal'>{RED[letra]}: {_e(p['estado'])}</span>"
        est = "producto archivado: no sale" if x["archivado"] and x["clase"] in ("fila", "arch") else x["estado"]
        if x["sin_tienda"]:
            est = "su producto no está en la tienda: espera"
        out.append(f"<tr><td class='num'>{i}</td><td>{_e(x['producto'])}</td>"
                   f"<td><span class='pill {_e(x['clase'])}'>{_e(est)}</span>{redes}</td>"
                   f"<td class='oc'><a href='{_e(x['video'])}' target='_blank'>TikTok</a></td></tr>")
    if not vistos:
        out.append("<tr><td colspan='4'>El calendario está vacío.</td></tr>")
    out.append("</table><p style='color:#4A5A72;font-size:13px'>Se muestran los últimos enviados y los próximos 40 de la fila.</p></section>")
    out.append("</main>")
    return "".join(out)
