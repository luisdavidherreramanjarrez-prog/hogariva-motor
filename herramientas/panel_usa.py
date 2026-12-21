"""Panel de Estados Unidos (21-dic). Luis: "cambio total, muy visual, por secciones, con calendario visual, dashboard y
una sección que me traduzca las conversaciones con leads".

Secciones (?t=): inicio (dashboard), calendario (semana con fotos), productos, videos, mensajes (conversaciones con la
traducción al español). Todo en español para Luis. Solo lee: nunca publica ni cambia nada (lo único que "escribe" es pasar
el calendario del ensayo a la fila, que el sistema igual hace en cada horario y no repite nada)."""
import datetime as dt
import html
import json
import os
import re
from pathlib import Path

NY = "America/New_York"
CO = "America/Bogota"
RED = {"A": "Instagram", "B": "Facebook"}
DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
SECCIONES = [("inicio", "🏠", "Inicio"), ("calendario", "📅", "Calendario"), ("productos", "🛍️", "Productos"),
             ("videos", "🎬", "Videos"), ("mensajes", "💬", "Mensajes")]


def _e(x):
    return html.escape(str(x if x is not None else ""))


def _vid(url):
    m = re.search(r"/video/(\d+)", str(url or ""))
    return m.group(1) if m else re.sub(r"\D", "", str(url or ""))[-19:]


def carpetas(medios):
    """{últimos 6 dígitos del video: {carpeta, manifiesto, ...}} de los reels ya preparados."""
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
        out[c.name[-6:]] = {"carpeta": c.name, "m": d, "reel": (c / "reel.mp4").exists(),
                            "portada": (c / "portada.jpg").exists()}
    return out


def estado_video(estado, man):
    """(texto, clase) del estado de un video del calendario."""
    if estado == "pendiente":
        return "en fila", "fila"
    pubs = ((man or {}).get("m") or {}).get("publicaciones") or {}
    redes = [p for k, p in pubs.items() if k.startswith("usa_") and (p or {}).get("estado")]
    if redes:
        if all(p["estado"] not in ("error", "no configurada") for p in redes):
            return "publicado", "ok"
        return "con problema", "mal"
    if man and man.get("reel"):
        return "publicando", "va"
    return "preparando", "va"


def proximos(ahora=None, horas=None, n=4):
    from zoneinfo import ZoneInfo
    horas = horas or [8, 11, 14, 19]
    ahora = ahora or dt.datetime.now(ZoneInfo(NY))
    out, d = [], ahora.date()
    while len(out) < n:
        for h in sorted(horas):
            t = dt.datetime(d.year, d.month, d.day, h, 0, tzinfo=ZoneInfo(NY))
            if t + dt.timedelta(minutes=45) > ahora and len(out) < n:
                out.append(t)
        d += dt.timedelta(days=1)
    return out


def mensajes(url=None, clave=None):
    """Conversaciones del asistente (servicio de ventas, red interna). [] si no se pueden leer."""
    url = url or os.environ.get("VENTAS_URL", "")
    clave = clave or os.environ.get("REVISAR_CLAVE", "")
    if not url or not clave:
        return []
    try:
        import requests
        r = requests.get(url.rstrip("/") + "/panel/mensajes", headers={"x-clave": clave}, timeout=8)
        return ((r.json() or {}).get("conversaciones") or []) if r.status_code == 200 else []
    except Exception:
        return []


def leer(db=None, medios=None, ahora=None, conversaciones=None):
    from zoneinfo import ZoneInfo
    from trabajador import usa
    db = db or usa.conectar()
    try:
        usa.cargar(db)
    except Exception:
        pass
    ahora = ahora or dt.datetime.now(ZoneInfo(NY))
    medios = medios or os.environ.get("MEDIOS_DIR", "/medios")
    url_medios = os.environ.get("MEDIOS_URL", "").rstrip("/")
    man = carpetas(medios)
    prods = {}
    for producto, handle, url, titulo, datos in db.execute(
            "SELECT producto, handle, url, titulo, datos FROM bm.usa_productos WHERE handle IS NOT NULL ORDER BY creado").fetchall():
        d = datos if isinstance(datos, dict) else json.loads(datos or "{}")
        prods[producto] = {"titulo": titulo, "url": url, "d": d, "imagen": d.get("imagen") or "",
                           "archivado": bool(d.get("archivado")), "fila": 0, "salieron": 0}
    cal = []
    for vid, orden, producto, video, estado, franja, publicado in db.execute(
            "SELECT id, orden, producto, video, estado, franja, publicado FROM bm.usa_videos ORDER BY orden, id").fetchall():
        p = prods.get(producto)
        m = man.get(_vid(video)[-6:]) if estado != "pendiente" else None
        txt, clase = estado_video(estado, m)
        if p:
            p["fila" if estado == "pendiente" else "salieron"] += 1
        portada = f"{url_medios}/{m['carpeta']}/portada.jpg" if m and m.get("portada") and url_medios else ""
        reel = f"{url_medios}/{m['carpeta']}/reel.mp4" if m and m.get("reel") and url_medios else ""
        cal.append({"id": vid, "producto": (p or {}).get("titulo") or producto, "url": (p or {}).get("url") or "",
                    "imagen": portada or (p or {}).get("imagen") or "", "video": video, "estado": txt, "clase": clase,
                    "archivado": bool(p and p["archivado"]), "sin_tienda": p is None, "franja": franja or "",
                    "publicado": publicado, "reel": reel,
                    "redes": {k[4:]: v for k, v in (((m or {}).get("m") or {}).get("publicaciones") or {}).items()
                              if k.startswith("usa_")}})
    fila = [c for c in cal if c["clase"] == "fila" and not c["archivado"] and not c["sin_tienda"]]
    enviados = [c for c in cal if c["clase"] != "fila"]
    horas = list(usa.HORAS_ET)
    por_franja = {c["franja"][:13]: c for c in enviados if c["franja"]}  # también la franja vieja "…:08:A"
    futuros = proximos(ahora, horas, n=7 * len(horas))
    semana, hoy, i_fila = [], ahora.date(), 0
    for k in range(7):
        dia = hoy + dt.timedelta(days=k)
        slots = []
        for h in sorted(horas):
            t = dt.datetime(dia.year, dia.month, dia.day, h, 0, tzinfo=ZoneInfo(NY))
            marca = f"{dia:%Y-%m-%d}:{h:02d}"
            if marca in por_franja:
                slots.append({"t": t, "v": por_franja[marca], "pasado": True})
            elif t in futuros:
                v = fila[i_fila] if i_fila < len(fila) else None
                i_fila += 1
                slots.append({"t": t, "v": v, "pasado": False})
            else:
                slots.append({"t": t, "v": None, "pasado": True, "perdido": True})
        semana.append({"dia": dia, "slots": slots})
    barras = []
    for k in range(13, -1, -1):
        dia = hoy - dt.timedelta(days=k)
        barras.append((dia, sum(1 for c in enviados if c["franja"].startswith(f"{dia:%Y-%m-%d}"))))
    cuentas = {letra: ":" in os.environ.get(f"USA_CUENTA_{letra}", "") for letra in ("A", "B")}
    gasto = None
    try:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "motor"))
        import ia
        gasto = ia.gasto_mes()
    except Exception:
        pass
    convs = mensajes() if conversaciones is None else conversaciones
    return {"cuentas": cuentas, "productos": prods, "calendario": cal, "fila": fila, "enviados": enviados,
            "semana": semana, "barras": barras, "proximos": proximos(ahora, horas, n=4), "gasto": gasto, "horas": horas,
            "conversaciones": convs}


CSS = """
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,Segoe UI,sans-serif;background:#F3F5F9;color:#0B1F38}
a{color:inherit}
header{background:#0B1F38;color:#fff;padding:16px 18px 0;position:sticky;top:0;z-index:5}
.tope{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
header h1{margin:0;font-size:21px}header .sub{color:#C9D3E3;font-size:13px}
.ext{display:flex;gap:8px;flex-wrap:wrap}.ext a{font-size:12px;color:#FFD5D7;text-decoration:none;border:1px solid #2C4468;border-radius:999px;padding:5px 10px}
nav{display:flex;gap:4px;overflow-x:auto;margin-top:12px}
nav a{flex:none;display:flex;align-items:center;gap:6px;color:#C9D3E3;text-decoration:none;font-weight:700;font-size:15px;padding:11px 14px;border-radius:12px 12px 0 0}
nav a.on{background:#F3F5F9;color:#0B1F38}nav a span.n{background:#DE7176;color:#0B1F38;border-radius:999px;font-size:12px;padding:1px 7px}
main{max-width:1180px;margin:0 auto;padding:16px}
.card{background:#fff;border:1px solid #E3E8F0;border-radius:18px;padding:18px;margin:0 0 16px}
.card h2{margin:0 0 12px;font-size:19px}
.aviso{background:#FDE8E7;border:1px solid #F3B7B3;color:#7A1C16;border-radius:14px;padding:14px;margin:0 0 16px;font-weight:600}
.ok{color:#1E6B3A}.mal{color:#B3261E}.va{color:#8A5A00}.fila{color:#4A5A72}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:0 0 16px}
.tile{background:#fff;border:1px solid #E3E8F0;border-radius:18px;padding:16px;display:flex;gap:12px;align-items:center}
.tile .ic{font-size:28px;width:52px;height:52px;border-radius:14px;display:grid;place-items:center;background:#F3F5F9;flex:none}
.tile b{display:block;font-size:28px;line-height:1}.tile span{font-size:13px;color:#4A5A72}
.estado{display:flex;gap:10px;flex-wrap:wrap;margin:0 0 16px}
.chip{display:flex;align-items:center;gap:8px;background:#fff;border:1px solid #E3E8F0;border-radius:999px;padding:9px 14px;font-weight:700}
.chip i{width:10px;height:10px;border-radius:50%;background:#B3261E;display:inline-block}.chip i.si{background:#2E9E57}
.hoy{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}
.slot{border-radius:16px;overflow:hidden;border:1px solid #E3E8F0;background:#fff;display:flex;flex-direction:column}
.slot .img{aspect-ratio:4/5;background:#E9EDF4 center/cover no-repeat;position:relative}
.slot .img .h{position:absolute;left:8px;top:8px;background:rgba(11,31,56,.88);color:#fff;font-weight:800;font-size:13px;border-radius:10px;padding:4px 8px}
.slot .tx{padding:10px 12px}.slot .tx b{display:block;font-size:14px;line-height:1.25}
.pill{display:inline-block;border-radius:999px;padding:3px 10px;font-size:12px;font-weight:800;margin-top:6px}
.pill.ok{background:#E3F5E9}.pill.mal{background:#FDE8E7}.pill.va{background:#FFF1CF}.pill.fila{background:#EEF1F6}.pill.no{background:#EEF1F6;color:#8391A7}
.barras{display:flex;align-items:flex-end;gap:6px;height:160px}
.barras div{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;gap:4px;height:100%}
.barras .b{display:block;width:100%;background:#DE7176;border-radius:8px 8px 3px 3px}.barras .b.cero{background:#E3E8F0}
.barras small{font-size:11px;color:#4A5A72}.barras em{font-style:normal;font-size:12px;font-weight:800}
.semana{display:grid;grid-template-columns:repeat(7,minmax(150px,1fr));gap:10px;overflow-x:auto;padding-bottom:6px}
.dia{background:#F7F8FB;border-radius:16px;padding:10px}.dia h3{margin:0 0 8px;font-size:15px;display:flex;justify-content:space-between}
.dia h3 small{color:#4A5A72;font-weight:600}.dia.hoyd{background:#FFF4F4;outline:2px solid #DE7176}
.mini{display:flex;gap:8px;align-items:center;background:#fff;border:1px solid #E3E8F0;border-radius:12px;padding:6px;margin:0 0 8px}
.mini .im{width:46px;height:56px;border-radius:8px;background:#E9EDF4 center/cover no-repeat;flex:none}
.mini b{display:block;font-size:12px}.mini span{display:block;font-size:12px;line-height:1.25}
.mini.vacio{opacity:.55}
.prods{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:14px}
.prod{background:#fff;border:1px solid #E3E8F0;border-radius:18px;overflow:hidden}
.prod .img{aspect-ratio:1/1;background:#E9EDF4 center/cover no-repeat;position:relative}
.prod .img .badge{position:absolute;left:10px;top:10px;background:#DE7176;color:#0B1F38;font-weight:800;font-size:12px;border-radius:999px;padding:4px 10px}
.prod .img .or{position:absolute;right:10px;bottom:10px;background:#fff;border-radius:999px;font-size:12px;font-weight:700;padding:4px 8px}
.prod .tx{padding:12px 14px}.prod h4{margin:0 0 8px;font-size:15px;line-height:1.25}
.precios{display:flex;gap:8px}.precios div{flex:1;background:#F3F5F9;border-radius:10px;padding:6px 8px}.precios small{display:block;font-size:11px;color:#4A5A72}
.precios b{font-size:16px}.prod .pie{display:flex;justify-content:space-between;font-size:13px;color:#4A5A72;margin-top:8px}
.prod.arch{opacity:.5}
.vids{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:14px}
.chat{display:grid;gap:14px}
.conv{background:#fff;border:1px solid #E3E8F0;border-radius:18px;padding:14px}
.conv h3{margin:0 0 10px;font-size:16px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.msg{max-width:85%;border-radius:16px;padding:10px 12px;margin:0 0 8px;font-size:15px;line-height:1.4}
.msg.entra{background:#F3F5F9;border-top-left-radius:4px}.msg.sale{background:#0B1F38;color:#fff;margin-left:auto;border-top-right-radius:4px}
.msg .es{display:block;margin-top:6px;padding-top:6px;border-top:1px dashed #C9D3E3;font-size:14px}
.msg.sale .es{border-color:#2C4468;color:#FFD5D7}
.msg small{display:block;font-size:11px;opacity:.7;margin-top:4px}
.vacio-g{color:#4A5A72;text-align:center;padding:30px}
@media(max-width:640px){main{padding:12px}.tile b{font-size:24px}}
"""


def _co(t):
    from zoneinfo import ZoneInfo
    c = t.astimezone(ZoneInfo(CO))
    return c.strftime("%I:%M %p").lstrip("0").lower().replace("am", "a. m.").replace("pm", "p. m.")


def _bg(url):
    return f" style=\"background-image:url('{_e(url)}')\"" if url else ""


def _cabecera(d, base, t):
    n_conv = sum(1 for c in d["conversaciones"] if c.get("con_persona"))
    tabs = "".join(f"<a href='{base}?t={k}' class='{'on' if k == t else ''}'>{ic} {tx}"
                   + (f" <span class='n'>{n_conv}</span>" if k == "mensajes" and n_conv else "") + "</a>"
                   for k, ic, tx in SECCIONES)
    return ("<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>Panel Hogariva · EE. UU.</title><style>{CSS}</style>"
            "<header><div class='tope'><div><h1>Hogariva · Estados Unidos 🇺🇸</h1>"
            "<div class='sub'>Tu sistema en un vistazo</div></div>"
            f"<div class='ext'><a href='https://hogariva.shop' target='_blank'>Ver la tienda ↗</a>"
            f"<a href='{base}usa'>Búsqueda de productos</a><a href='{base}colombia/'>Panel viejo</a></div></div>"
            f"<nav>{tabs}</nav></header><main>")


def _enlaces(v):
    out = []
    for letra, p in (v.get("redes") or {}).items():
        if (p or {}).get("enlace"):
            out.append(f"<a href='{_e(p['enlace'])}' target='_blank'>{RED.get(letra, letra)} ↗</a>")
    if v.get("reel"):
        out.append(f"<a href='{_e(v['reel'])}' target='_blank'>Ver reel ↗</a>")
    return ("<div style='font-size:13px;margin-top:6px;display:flex;gap:10px;flex-wrap:wrap'>" + "".join(out) + "</div>") if out else ""


def _slot_grande(s):
    v = s.get("v")
    hora = _co(s["t"])
    if not v:
        txt = "pasó sin video" if s.get("perdido") else "no hay nada en fila"
        return (f"<div class='slot'><div class='img'><span class='h'>{hora}</span></div><div class='tx'><b>Sin video</b>"
                f"<span class='pill no'>{txt}</span></div></div>")
    pill, clase = (v["estado"], v["clase"]) if s.get("pasado") else ("programado", "fila")
    return (f"<div class='slot'><div class='img'{_bg(v['imagen'])}><span class='h'>{hora}</span></div><div class='tx'>"
            f"<b>{_e(v['producto'])}</b><span class='pill {clase}'>{_e(pill)}</span>{_enlaces(v)}</div></div>")


def _inicio(d):
    c = d["cuentas"]
    out = []
    faltan = [RED[x] for x in ("A", "B") if not c.get(x)]
    if faltan:
        out.append(f"<div class='aviso'>⚠️ Falta configurar {' y '.join(faltan)} en el servidor: ahí no se publica.</div>")
    prox = d["proximos"][0] if d["proximos"] else None
    out.append("<div class='estado'>"
               + "".join(f"<div class='chip'><i class='{'si' if c.get(x) else ''}'></i>{RED[x]} "
                         f"{'conectado' if c.get(x) else 'sin configurar'}</div>" for x in ("A", "B"))
               + (f"<div class='chip'>⏰ Próxima publicación: {_co(prox)} (hora Colombia)</div>" if prox else "") + "</div>")
    activos = [p for p in d["productos"].values() if not p["archivado"]]
    dias = len(d["fila"]) / max(len(d["horas"]), 1)
    ok = sum(1 for v in d["enviados"] if v["clase"] == "ok")
    mal = sum(1 for v in d["enviados"] if v["clase"] == "mal")
    pend = sum(1 for x in d["conversaciones"] if x.get("con_persona"))
    gasto = "—" if d["gasto"] is None else f"${d['gasto']:.2f}"
    tiles = [("🛍️", len(activos), "productos en la tienda"), ("🎬", len(d["fila"]), f"videos en fila · alcanzan {dias:.0f} días"),
             ("✅", ok, "videos publicados"), ("⚠️", mal, "videos con problema"),
             ("💬", len(d["conversaciones"]), f"conversaciones · {pend} esperan tu respuesta"),
             ("🤖", gasto, "gastado en Claude este mes")]
    out.append("<div class='tiles'>" + "".join(f"<div class='tile'><div class='ic'>{i}</div><div><b>{_e(n)}</b>"
                                              f"<span>{_e(tx)}</span></div></div>" for i, n, tx in tiles) + "</div>")
    hoy = d["semana"][0]["slots"] if d["semana"] else []
    out.append("<section class='card'><h2>📅 Hoy</h2><div class='hoy'>" + "".join(_slot_grande(s) for s in hoy)
               + "</div><p style='color:#4A5A72;font-size:13px;margin:10px 0 0'>Horas de Colombia. "
               "Cada video sale en Instagram y Facebook a la vez.</p></section>")
    mx = max([n for _, n in d["barras"]] + [1])
    out.append("<section class='card'><h2>📊 Videos publicados por día (últimos 14 días)</h2><div class='barras'>"
               + "".join(f"<div><em>{n or ''}</em><span class='b {'cero' if not n else ''}' "
                         f"style='height:{max(4, int(120 * n / mx))}px'></span><small>{DIAS[dia.weekday()][0]}{dia.day}</small></div>"
                         for dia, n in d["barras"]) + "</div></section>")
    aten = []
    for x in d["conversaciones"]:
        if x.get("con_persona"):
            aten.append(f"💬 {_e(x.get('nombre') or 'Una clienta')} necesita que le respondas "
                        f"({_e(x.get('motivo') or 'el asistente no supo')})")
    for v in d["enviados"]:
        if v["clase"] == "mal":
            aten.append(f"🎬 El video de «{_e(v['producto'])}» tuvo un problema al publicarse")
    for p in activos:
        if not p["fila"]:
            aten.append(f"🛍️ «{_e(p['titulo'])}» no tiene videos en fila")
    out.append("<section class='card'><h2>👀 Necesita tu atención</h2>"
               + ("<ul style='margin:0;padding-left:20px;line-height:1.8'>" + "".join(f"<li>{a}</li>" for a in aten[:12]) + "</ul>"
                  if aten else "<p class='ok' style='margin:0;font-weight:700'>✓ Todo en orden</p>") + "</section>")
    return "".join(out)


def _calendario(d):
    out = ["<section class='card'><h2>📅 Calendario de la semana</h2>"
           "<p style='color:#4A5A72;font-size:13px;margin:-4px 0 12px'>Horas de Colombia. Cada video sale en Instagram y "
           "Facebook a la vez. En el celular desliza a los lados.</p><div class='semana'>"]
    for k, dia in enumerate(d["semana"]):
        out.append(f"<div class='dia {'hoyd' if k == 0 else ''}'><h3>{'Hoy' if k == 0 else DIAS[dia['dia'].weekday()]}"
                   f"<small>{dia['dia']:%d/%m}</small></h3>")
        for s in dia["slots"]:
            v = s.get("v")
            if not v:
                txt = "pasó sin video" if s.get("perdido") else "sin video en fila"
                out.append(f"<div class='mini vacio'><div class='im'></div><span><b>{_co(s['t'])}</b>{txt}</span></div>")
                continue
            clase, est = (v["clase"], v["estado"]) if s.get("pasado") else ("fila", "programado")
            out.append(f"<div class='mini'><div class='im'{_bg(v['imagen'])}></div><span><b>{_co(s['t'])}</b>"
                       f"{_e(v['producto'][:42])}<br><em class='pill {clase}' style='font-style:normal'>{_e(est)}</em></span></div>")
        out.append("</div>")
    out.append("</div></section>")
    return "".join(out)


def _productos(d):
    ps = sorted(d["productos"].values(), key=lambda p: (p["archivado"], p["titulo"] or ""))
    if not ps:
        return "<section class='card'><p class='vacio-g'>Todavía no hay productos de EE. UU. en la tienda.</p></section>"
    out = ["<section class='card'><h2>🛍️ Productos de la tienda</h2><div class='prods'>"]
    for p in ps:
        pr = p["d"].get("precios") or {}
        b1, b2 = pr.get("buy1"), pr.get("buy2")
        ah = round(100 * (1 - b2 / (2 * b1))) if b1 and b2 else None
        origen = "🇺🇸 bodega EE. UU." if p["d"].get("origen", "US") == "US" else "🌏 internacional"
        out.append(f"<div class='prod {'arch' if p['archivado'] else ''}'><a href='{_e(p['url'])}' target='_blank'>"
                   f"<div class='img'{_bg(p['imagen'])}>"
                   + (f"<span class='badge'>Buy 2 ahorra {ah}%</span>" if ah else "")
                   + f"<span class='or'>{origen}</span></div></a><div class='tx'><h4>{_e(p['titulo'])}</h4>"
                   f"<div class='precios'><div><small>Buy 1</small><b>${_e(b1)}</b></div><div><small>Buy 2</small><b>${_e(b2)}</b></div>"
                   f"<div><small>Ganas</small><b>${_e(pr.get('ganancia1'))}</b></div></div>"
                   f"<div class='pie'><span>🎬 {p['fila']} en fila · {p['salieron']} enviados</span>"
                   + ("<span class='mal'>archivado</span>" if p["archivado"] else "") + "</div></div></div>")
    out.append("</div></section>")
    return "".join(out)


def _videos(d):
    env = list(reversed(d["enviados"]))[:24]
    out = ["<section class='card'><h2>🎬 Videos enviados</h2>"]
    if not env:
        out.append("<p class='vacio-g'>Todavía no ha salido ningún video.</p>")
    else:
        out.append("<div class='vids'>" + "".join(
            f"<div class='slot'><div class='img'{_bg(v['imagen'])}>"
            + (f"<span class='h'>{_e(v['franja'][8:10])}/{_e(v['franja'][5:7])} · {_e(v['franja'][11:])}h NY</span>" if v["franja"] else "")
            + f"</div><div class='tx'><b>{_e(v['producto'])}</b><span class='pill {v['clase']}'>{_e(v['estado'])}</span>{_enlaces(v)}</div></div>"
            for v in env) + "</div>")
    out.append("</section><section class='card'><h2>⏭️ Siguientes en la fila</h2><div class='vids'>")
    out.append("".join(f"<div class='slot'><div class='img'{_bg(v['imagen'])}><span class='h'>#{i}</span></div><div class='tx'>"
                       f"<b>{_e(v['producto'])}</b><a href='{_e(v['video'])}' target='_blank' style='font-size:13px'>Video original ↗</a>"
                       "</div></div>" for i, v in enumerate(d["fila"][:12], 1)) or "<p class='vacio-g'>La fila está vacía.</p>")
    out.append("</div></section>")
    return "".join(out)


def _mensajes(d):
    from zoneinfo import ZoneInfo
    cs = d["conversaciones"]
    out = ["<section class='card'><h2>💬 Conversaciones con clientas</h2>"
           "<p style='color:#4A5A72;font-size:13px;margin:-4px 0 12px'>Lo que escribe la clienta y lo que responde el asistente, "
           "con la traducción al español debajo (🇪🇸). Para contestar tú, usa la bandeja de Vocero.</p>"]
    if not cs:
        out.append("<p class='vacio-g'>Todavía no hay conversaciones.</p></section>")
        return "".join(out)
    out.append("<div class='chat'>")
    for c in cs:
        nombre = c.get("nombre") or str(c.get("usuario") or "").split(":")[-1][:18] or "Clienta"
        out.append(f"<div class='conv'><h3>👤 {_e(nombre)}"
                   + (f" <span class='pill fila'>{_e(c.get('plataforma'))}</span>" if c.get("plataforma") else "")
                   + (" <span class='pill mal'>espera tu respuesta</span>" if c.get("con_persona") else "") + "</h3>")
        for m in c.get("mensajes") or []:
            hora = dt.datetime.fromtimestamp(m.get("fecha") or 0, ZoneInfo(CO)).strftime("%d/%m %I:%M %p")
            es = (m.get("es") or "").strip()
            out.append(f"<div class='msg {'sale' if m.get('sentido') == 'sale' else 'entra'}'>{_e(m.get('texto'))}"
                       + (f"<span class='es'>🇪🇸 {_e(es)}</span>" if es else "") + f"<small>{hora}</small></div>")
        out.append("</div>")
    out.append("</div></section>")
    return "".join(out)


def pagina(d, base="", t="inicio"):
    t = t if t in {k for k, _, _ in SECCIONES} else "inicio"
    cuerpo = {"inicio": _inicio, "calendario": _calendario, "productos": _productos, "videos": _videos,
              "mensajes": _mensajes}[t](d)
    return _cabecera(d, base, t) + cuerpo + "</main>"
