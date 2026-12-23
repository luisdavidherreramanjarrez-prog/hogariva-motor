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
             ("videos", "🎬", "Videos"), ("nuestros", "✨", "Nuestros"), ("vias", "🧭", "Vías"), ("mensajes", "💬", "Mensajes")]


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
    horas = horas or [11, 14, 19]
    ahora = ahora or dt.datetime.now(ZoneInfo(NY))
    out, d = [], ahora.date()
    while len(out) < n:
        for h in sorted(horas):
            t = dt.datetime(d.year, d.month, d.day, h, 0, tzinfo=ZoneInfo(NY))
            if t + dt.timedelta(minutes=45) > ahora and len(out) < n:
                out.append(t)
        d += dt.timedelta(days=1)
    return out


def mensajes_detalle(url=None, clave=None):
    """(conversaciones, problema). problema = None si se leyeron bien; si no, por qué no (para mostrarlo en el panel)."""
    url = url or os.environ.get("VENTAS_URL", "")
    clave = clave or os.environ.get("REVISAR_CLAVE", "")
    if not url:
        return [], "falta VENTAS_URL en el servidor"
    if not clave:
        return [], "falta REVISAR_CLAVE en el servidor"
    try:
        import requests
        r = requests.get(url.rstrip("/") + "/panel/mensajes", headers={"x-clave": clave}, timeout=8)
        if r.status_code != 200:
            return [], f"el asistente respondió {r.status_code}"
        return ((r.json() or {}).get("conversaciones") or []), None
    except Exception as e:
        return [], f"no pude hablar con el asistente ({type(e).__name__})"


def leads_por_producto(url=None, clave=None):
    """{título del producto: {leads, personas}} del asistente. {} si no se puede leer."""
    url = url or os.environ.get("VENTAS_URL", "")
    clave = clave or os.environ.get("REVISAR_CLAVE", "")
    if not (url and clave):
        return {}
    try:
        import requests
        r = requests.get(url.rstrip("/") + "/panel/leads", headers={"x-clave": clave}, timeout=8)
        return (r.json() or {}).get("productos") or {} if r.status_code == 200 else {}
    except Exception:
        return {}


def _k(n):
    n = float(n or 0)
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.1f}k" if n >= 1e3 else f"{n:.0f}"


def _rend(r):
    """Bloque de rendimiento en redes para la ficha del producto."""
    r = r or {}
    inter = (r.get("likes", 0) + r.get("comentarios", 0) + r.get("compartidos", 0) + r.get("guardados", 0))
    tasa = f"{100 * inter / r['vistas']:.1f}%" if r.get("vistas") else "—"
    celdas = [("👁️", _k(r.get("vistas")), "vistas"), ("❤️", _k(r.get("likes")), "likes"),
              ("💬", _k(r.get("comentarios")), "coment."), ("🔁", _k(r.get("compartidos")), "compart."),
              ("🔖", _k(r.get("guardados")), "guard."), ("📩", _k(r.get("leads")), "leads"),
              ("🛒", _k(r.get("pedidos")), "ventas"), ("⚡", tasa, "interac.")]
    return ("<div class='rend'>" + "".join(f"<div><b>{i} {v}</b><small>{t}</small></div>" for i, v, t in celdas)
            + "</div>")


def _tienda(t):
    """Ficha del producto: quién entró por su página y cuánto vendió (30 días)."""
    from trabajador import vias
    if t is None:
        return "<div class='oido vac'>🛍️ Visitas a su página: se miden en las próximas 3 horas</div>"
    if any(f.startswith("entradas") for f in t["falla"]):
        return "<div class='oido vac'>🛍️ No pude leer las visitas a su página</div>"
    v = t["visitas"]
    por = " · ".join(f"{_e(vias.NOMBRES.get(k, k))} {n}" for k, n in sorted(t["vias"].items(), key=lambda kv: -kv[1]))
    venta = (f"{t['compras']} venta{'' if t['compras'] == 1 else 's'} · ${t['ingresos']:,.2f}" + (f" · compra 1 de cada {max(1, round(v / t['compras']))} visitas" if v and t["compras"] else "")
             if not t["falla"] else "ventas: no las pude leer")
    return (f"<div class='oido'><b>🛍️ Su página, últimos 30 días</b><br>{v} visita{'' if v == 1 else 's'} · {t['usa']} de EE. UU. · {t['carrito']} al carrito · {t['pago']} llegaron al pago"
            f"<br><b>{venta}</b>" + (f"<br><small>Llegaron por: {por}</small>" if por else "") + "</div>")


def _costos(c):
    """Ficha del producto: qué cuesta vender cada oferta y cuánto queda (23-dic, Luis)."""
    if not c or not c.get("ofertas"):
        return "<div class='oido vac'>💵 Costos: se calculan en la próxima hora</div>"
    os_, us = c["ofertas"], c.get("us")
    filas = [("Producto", "producto"), ("Envío", "envio"), ("Impuestos y aduana" + (" (estimado)" if c.get("estimado") else ""), "impuestos"),
             ("Comisiones del pago (8%)", "comisiones"), ("Costo total", "total"), ("Se vende en", "precio"), ("Te queda", "ganancia")]
    cel = lambda k, o: ("incluido" if k == "envio" and not o[k] else "$0" if k == "impuestos" and us else _m(o[k]))
    tabla = "".join(f"<tr class='{k}'><td>{t}</td>" + "".join(f"<td>{cel(k, o)}</td>" for o in os_) + "</tr>" for t, k in filas)
    nota = ("Sale de una bodega de EE. UU.: no paga impuestos de importación." if us else
            "Sale de China: el impuesto lo calculo yo (40% del producto + $2 de aduana) porque el proveedor no lo separa en su cotización. "
            "El valor exacto se confirma con el primer pedido." if c.get("estimado") else "Sale de China: impuesto informado por el proveedor.")
    if not c.get("variante_segura", True):
        nota += " El proveedor tiene varias opciones y usé la más cara: " + (c.get("variante") or "sin nombre") + "."
    peor = min(o["ganancia"] for o in os_)
    return (f"<details class='oido costos'><summary>💵 <b>Costo total {_m(os_[0]['total'])}</b><small>Buy 1 · impuestos "
            + ("$0" if us else _m(os_[0]["impuestos"]) + (" estimado" if c.get("estimado") else "")) + " · toca para ver la cuenta</small></summary>"
            + (f"<p class='al'>⚠️ Una oferta deja solo {_m(peor)}</p>" if peor < 20 else "")
            + "<table><thead><tr><th></th>" + "".join(f"<th>Buy {o['unidades']}</th>" for o in os_) + f"</tr></thead><tbody>{tabla}</tbody></table>"
            f"<p class='nota'>{_e(nota)} No incluye publicidad ni devoluciones.</p></details>")


def _mismo(x):
    """Ficha: el proveedor manda exactamente lo de la página (si no, sus videos no salen)."""
    if not x or x[0] is None:
        return "<div class='oido vac'>🔎 Proveedor contra tienda: por comprobar (sus videos esperan)</div>"
    if x[0] == "no":
        return f"<p class='al'>🚨 El proveedor manda otra cosa: {_e(x[1])}. Sus videos no salen.</p>"
    return "<div class='oido'>✅ El proveedor manda exactamente lo que muestra la página</div>"


def _escucha(e):
    """Ficha del producto: qué dice el mercado (social listening), en español y con cuántos comentarios lo respaldan."""
    if not e:
        return "<div class='oido vac'>👂 Escucha del mercado: pendiente</div>"
    n = e.get("utiles") or 0
    aviso = f"<p class='al'>⚠️ {_e(e['alerta'])}</p>" if e.get("alerta") else ""
    if e.get("estado") != "listo":
        txt = {"pocos": f"solo {n} comentarios útiles (mínimo 30): sin conclusiones", "sin_ia": "la IA gratis no respondió; se reintenta",
               "sin_temas": f"{n} comentarios, sin un tema claro"}.get(e.get("estado"), "sin datos")
        return f"<div class='oido vac'>👂 {_e(txt)}</div>{aviso}"

    def temas(t, xs, duda=False):
        if not xs:
            return ""
        filas = "".join(
            f"<li><b>{_e(x['es'])}</b> <i>{x['n']}</i>"
            + ((f"<span class='si'>✔ {_e(x['respuesta'])}</span>" if x.get("respuesta") else
                "<span class='no'>sin dato: por averiguar (no se publica)</span>") if duda else "")
            + f"<q>{_e(x.get('cita'))}</q></li>" for x in xs)
        return f"<h5>{t}</h5><ul>{filas}</ul>"
    c = e.get("compradoras") or {}
    top = (e.get("deseos") or e.get("usos") or e.get("preguntas") or e.get("objeciones") or e.get("quejas") or [{}])[0].get("es", "")
    return (f"{aviso}<details class='oido'><summary>👂 <b>Lo que dice el mercado</b><small>{_e(top)} · {n} comentarios</small></summary>"
            + temas("💛 Por qué lo quieren", e.get("deseos")) + temas("🛑 Qué las frena", e.get("objeciones"), True)
            + temas("❓ Qué preguntan", e.get("preguntas"), True) + temas("🏠 Cómo lo usan", e.get("usos"))
            + temas("😕 Quejas", e.get("quejas"))
            + (f"<p>{c['n']} dicen que ya lo compraron; {c['fallas']} que se dañó o no sirve.</p>" if c.get("n") else "")
            + (f"<p>Portada que usan los reels: «{_e(e['gancho'])}»</p>" if e.get("gancho") else "")
            + "<p class='nota'>Comentarios de TikTok sobre este tipo de producto: solo para ti, nunca se muestran como reseñas.</p></details>")


def mensajes(url=None, clave=None):
    """Conversaciones del asistente (servicio de ventas, red interna). [] si no se pueden leer."""
    return mensajes_detalle(url, clave)[0]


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
                           "archivado": bool(d.get("archivado") or d.get("agotado")), "agotado": bool(d.get("agotado")) and not d.get("archivado"),
                           "fila": 0, "salieron": 0, "handle": handle,
                           "stock": None}
    try:  # 21-dic (Luis): el stock del proveedor en la ficha de cada producto
        from trabajador import stock_usa
        db.execute(stock_usa.SQL)
        por_handle = {h: (u, e, a) for h, u, e, a in db.execute(
            "SELECT handle, unidades, estado, actualizado FROM bm.stock_usa").fetchall()}
        for pr in prods.values():
            pr["stock"] = por_handle.get(pr["handle"])
        from trabajador import respaldos
        resp = respaldos.por_handle(db)
        for pr in prods.values():
            pr["respaldos"] = resp.get(pr["handle"])
    except Exception:
        pass
    try:  # 23-dic: ¿el proveedor manda lo que muestra la página?
        mismo = {h: (i, m) for h, i, m in db.execute("SELECT handle, igual, motivo FROM bm.proveedor_igual").fetchall()}
    except Exception:
        mismo = {}
    for pr in prods.values():
        pr["mismo"] = mismo.get(pr["handle"])
    from trabajador import costos_usa
    costos = costos_usa.leer(db)
    for pr in prods.values():
        pr["costos"] = costos.get(pr["handle"])
    from trabajador import escucha_usa
    oido = escucha_usa.leer(db)
    for clave_p, pr in prods.items():
        pr["escucha"] = oido.get(clave_p)
    # 21-dic (Luis): rendimiento de cada producto en redes (vistas, likes, comentarios, compartidos, guardados),
    # leads del asistente y ventas de la tienda
    from trabajador import rendimiento_usa
    redes_carpeta = rendimiento_usa.por_carpeta(db)
    ventas_h = rendimiento_usa.ventas_por_handle(db)
    for pr in prods.values():
        pr["rend"] = {"vistas": 0, "alcance": 0, "likes": 0, "comentarios": 0, "compartidos": 0, "guardados": 0,
                      "leads": 0, "personas": 0, **(ventas_h.get(pr["handle"]) or {"pedidos": 0, "unidades": 0, "ingresos": 0.0})}
    from trabajador import vias
    med_vias = vias.leer(db)
    m30 = med_vias.get(30) or {}
    for pr in prods.values():  # 22-dic (Luis): visitas a la página y ventas de cada producto, últimos 30 días
        if "productos" not in m30:
            continue
        pr["tienda"] = {**vias.PROD0, "vias": {}, **(m30["productos"].get(pr["handle"]) or {}),
                        "falla": [f for f in m30.get("faltan") or [] if f.startswith(("entradas", "compras"))]}
        if not any(f.startswith("compras") for f in pr["tienda"]["falla"]):  # las mismas ventas en toda la ficha
            pr["rend"].update(pedidos=pr["tienda"]["compras"], unidades=pr["tienda"]["unidades"], ingresos=pr["tienda"]["ingresos"])
    titulo_a_prod = {}
    cal = []
    try:
        from trabajador import video_igual
        db.execute(video_igual.SQL)
    except Exception:  # sin permiso para cambiar la tabla: el servicio del sistema ya puso las columnas
        pass
    for vid, orden, producto, video, estado, franja, publicado, igual, por_que in db.execute(
            "SELECT id, orden, producto, video, estado, franja, publicado, igual, igual_motivo FROM bm.usa_videos ORDER BY orden, id").fetchall():
        p = prods.get(producto)
        m = man.get(_vid(video)[-6:]) if estado != "pendiente" else None
        txt, clase = estado_video(estado, m)
        if p:
            if estado != "pendiente" or igual != "no":  # 23-dic: los apartados no cuentan como fila
                p["fila" if estado == "pendiente" else "salieron"] += 1
            if m:
                for k, v in (redes_carpeta.get(m["carpeta"]) or {}).items():
                    p["rend"][k] += v
                if (m.get("m") or {}).get("producto"):
                    titulo_a_prod[m["m"]["producto"]] = p
        portada = f"{url_medios}/{m['carpeta']}/portada.jpg" if m and m.get("portada") and url_medios else ""
        reel = f"{url_medios}/{m['carpeta']}/reel.mp4" if m and m.get("reel") and url_medios else ""
        cal.append({"id": vid, "producto": (p or {}).get("titulo") or producto, "url": (p or {}).get("url") or "",
                    "imagen": portada or (p or {}).get("imagen") or "", "video": video, "estado": txt, "clase": clase,
                    "archivado": bool(p and p["archivado"]), "sin_tienda": p is None, "franja": franja or "",
                    "publicado": publicado, "reel": reel, "igual": igual, "por_que": por_que or "",
                    "redes": {k[4:]: v for k, v in (((m or {}).get("m") or {}).get("publicaciones") or {}).items()
                              if k.startswith("usa_")}})
    en_espera = [c for c in cal if c["clase"] == "fila" and not c["archivado"] and not c["sin_tienda"]]
    fila = [c for c in en_espera if c["igual"] == "si"]  # 23-dic (Luis): solo sale lo que muestra exactamente lo que vendemos
    enviados = [c for c in cal if c["clase"] != "fila"]
    horas = list(usa.HORAS_ET)
    por_franja = {c["franja"][:13]: c for c in enviados if c["franja"]}  # también la franja vieja "…:08:A"
    futuros = proximos(ahora, horas, n=7 * len(horas))
    mios, mis_horas = [], []
    try:  # 22-dic: nuestros videos ocupan su espacio en el calendario
        from trabajador import propios
        mios, mis_horas = propios.lista(db), propios.horas()
        for v in mios:
            if v["carpeta"] and url_medios:
                v["portada"] = f"{url_medios}/{v['carpeta']}/portada.jpg"
    except Exception:
        pass
    mi_fila = [{"id": v["id"], "producto": f"✨ {v['titulo']} · {v['nombre']}", "url": "", "imagen": v["imagen"], "video": "", "estado": "programado",
                "clase": "fila", "franja": "", "reel": "", "redes": {}} for v in mios
               if v["estado"] == "en fila" and v.get("igual") == "si" and not (prods.get(v["producto"]) or {"archivado": True})["archivado"]]
    semana, hoy, i_fila = [], ahora.date(), 0
    for k in range(7):
        dia = hoy + dt.timedelta(days=k)
        slots = []
        # lo que ya salió en un horario que se quitó (el de las 8) se sigue viendo
        for h in sorted(set(horas) | {int(m[11:13]) for m in por_franja if m.startswith(f"{dia:%Y-%m-%d}:") and m[11:13].isdigit()}):
            t = dt.datetime(dia.year, dia.month, dia.day, h, 0, tzinfo=ZoneInfo(NY))
            marca = f"{dia:%Y-%m-%d}:{h:02d}"
            if marca in por_franja:
                slots.append({"t": t, "v": por_franja[marca], "pasado": True})
            elif t in futuros:
                if h in mis_horas and mi_fila:
                    v = mi_fila.pop(0)
                else:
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
    from trabajador import pinterest
    pines = pinterest.resumen(db)
    gasto = None
    try:
        # 21-dic: el panel no trae motor/ia.py (por eso mostraba "—"): se lee directo de la base
        gasto = float(db.execute("SELECT coalesce(sum(usd), 0) FROM bm.gasto_ia WHERE fecha >= date_trunc('month', now())").fetchone()[0])
        tope = float(os.environ.get("CLAUDE_TOPE_MES_USD", "10")) or None
    except Exception:
        tope = None
    try:  # 21-dic: problemas abiertos que encontró el supervisor de catálogo
        from trabajador import supervisor_catalogo
        supervision = supervisor_catalogo.abiertos(db)
    except Exception:
        supervision = []
    convs, problema = mensajes_detalle() if conversaciones is None else (conversaciones, None)
    try:
        for t, x in leads_por_producto().items():
            pr = titulo_a_prod.get(t) or next((q for q in prods.values() if q["titulo"] == t), None)
            if pr:
                pr["rend"]["leads"] += x.get("leads") or 0
                pr["rend"]["personas"] += x.get("personas") or 0
    except Exception:
        pass
    return {"cuentas": cuentas, "productos": prods, "calendario": cal, "fila": fila, "apartados": [c for c in en_espera if c["igual"] == "no"],
            "por_comprobar": sum(1 for c in en_espera if c["igual"] is None), "enviados": enviados,
            "semana": semana, "barras": barras, "proximos": proximos(ahora, horas, n=4), "gasto": gasto, "tope": tope, "pines": pines, "horas": horas,
            "conversaciones": convs, "propios": mios, "vias": med_vias,
            "personas": vias.leads_emma() if conversaciones is None else [], "toques": vias.toques() if conversaciones is None else {},
            "titulos": {pr["handle"]: pr["titulo"] for pr in prods.values() if pr.get("handle")}, "problema_mensajes": problema, "ahora": ahora, "supervision": supervision}



# ─────────────────────────────── Vista (22-dic: diseño profesional) ───────────────────────────────
# Luis: "muy genérico, algo más profesional y avanzado, dashboard más visual, y a mensajes no puedo entrar".
# En el celular la pestaña Mensajes quedaba escondida a la derecha de la barra: ahora hay una barra fija abajo con las 5
# secciones siempre a la vista, y en computador una barra lateral. Gráficas en SVG propio (sin librerías externas).

ICON = {
    "inicio": '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
    "calendario": '<rect x="3" y="4.5" width="18" height="16.5" rx="2.5"/><path d="M16 2.5v4M8 2.5v4M3 10h18"/>',
    "productos": '<path d="M5 7.5h14l-1.2 12.1a1.5 1.5 0 0 1-1.5 1.4H7.7a1.5 1.5 0 0 1-1.5-1.4z"/><path d="M9 7.5V7a3 3 0 0 1 6 0v.5"/>',
    "videos": '<rect x="2.5" y="5" width="14" height="14" rx="2.5"/><path d="m16.5 10 5-3v10l-5-3"/>',
    "mensajes": '<path d="M21 11.5a8.5 8.5 0 0 1-12.3 7.6L3 21l1.9-5.4A8.5 8.5 0 1 1 21 11.5z"/>',
    "nuestros": '<path d="M12 3l2.2 5.3L20 10l-4.6 3.6L17 20l-5-3.3L7 20l1.6-6.4L4 10l5.8-1.7z"/>',
    "vias": '<circle cx="12" cy="12" r="9"/><path d="m15.5 8.5-2 5-5 2 2-5z"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "alerta": '<path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>',
    "reloj": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "ia": '<rect x="5" y="5" width="14" height="14" rx="3"/><path d="M9 1.5v3.5M15 1.5v3.5M9 19v3.5M15 19v3.5M1.5 9H5M1.5 15H5M19 9h3.5M19 15h3.5"/><path d="M9.5 9.5h5v5h-5z"/>',
    "fila": '<path d="M4 6h16M4 12h16M4 18h10"/>',
    "tienda": '<path d="M7 17 17 7M8 7h9v9"/>',
    "lupa": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "persona": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "volver": '<path d="M15 18l-6-6 6-6"/>',
}
NOMBRE_SEC = {"nuestros": "Nuestros videos", "vias": "Vías", "inicio": "Inicio", "calendario": "Calendario", "productos": "Productos", "videos": "Videos",
              "mensajes": "Mensajes"}


def _i(nombre, cls=""):
    return (f"<svg class='ico {cls}' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.8' "
            f"stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>{ICON[nombre]}</svg>")


CSS = """
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');
:root{--navy:#0B1F38;--navy2:#132B4B;--ink:#0B1F38;--mut:#5B6B82;--line:#E4E9F1;--bg:#F4F6FA;--card:#fff;
--rosa:#DE7176;--rosa2:#FCE9EA;--verde:#1F9D55;--verde2:#E3F6EA;--rojo:#D14343;--rojo2:#FDECEC;--ambar:#C07A00;--ambar2:#FFF3D6;
--azul:#3B6FD8;--azul2:#E8EFFD;--r:16px}
*{box-sizing:border-box}
body{margin:0;font-family:'Plus Jakarta Sans',system-ui,-apple-system,Segoe UI,sans-serif;background:var(--bg);color:var(--ink);
font-feature-settings:'tnum' 1;-webkit-font-smoothing:antialiased}
a{color:inherit;text-decoration:none}
.ico{width:20px;height:20px;flex:none}
/* barra lateral (computador) */
.lado{position:fixed;inset:0 auto 0 0;width:236px;background:var(--navy);color:#C9D3E3;display:flex;flex-direction:column;padding:22px 14px;z-index:20}
.marca{display:flex;align-items:center;gap:10px;padding:0 8px 22px;color:#fff}
.marca .logo{width:36px;height:36px;border-radius:11px;background:linear-gradient(135deg,#F2A0A4,var(--rosa));display:grid;place-items:center;
font-weight:800;color:var(--navy);font-size:17px}
.marca b{display:block;font-size:16px;letter-spacing:-.01em}.marca small{font-size:12px;color:#8FA1BC}
.lado nav{display:flex;flex-direction:column;gap:4px}
.lado nav a{display:flex;align-items:center;gap:12px;padding:11px 12px;border-radius:12px;font-weight:600;font-size:14.5px;position:relative}
.lado nav a:hover{background:var(--navy2);color:#fff}
.lado nav a.on{background:#fff;color:var(--navy)}
.lado nav a .n{margin-left:auto;background:var(--rosa);color:var(--navy);border-radius:999px;font-size:11.5px;font-weight:800;padding:1px 8px}
.lado .abajo{margin-top:auto;display:flex;flex-direction:column;gap:6px;font-size:13px}
.lado .abajo a{display:flex;align-items:center;gap:10px;padding:9px 12px;border-radius:10px;color:#AEBBD0}
.lado .abajo a:hover{background:var(--navy2);color:#fff}.lado .abajo .ico{width:16px;height:16px}
/* contenido */
.cont{margin-left:236px;min-height:100vh}
.top{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:22px 32px 6px;flex-wrap:wrap}
.top h1{margin:0;font-size:26px;letter-spacing:-.02em}.top p{margin:2px 0 0;color:var(--mut);font-size:14px}
.pills{display:flex;gap:8px;flex-wrap:wrap}
.pill{display:inline-flex;align-items:center;gap:7px;border-radius:999px;padding:6px 12px;font-size:12.5px;font-weight:700;
background:#fff;border:1px solid var(--line);white-space:nowrap}
.pill i{width:8px;height:8px;border-radius:50%;background:var(--rojo);display:inline-block}.pill i.si{background:var(--verde);
box-shadow:0 0 0 3px var(--verde2)}
.pill.ok{background:var(--verde2);border-color:transparent;color:#146C3B}.pill.mal{background:var(--rojo2);border-color:transparent;color:#A22B2B}
.pill.va{background:var(--ambar2);border-color:transparent;color:#8A5600}.pill.fila{background:var(--azul2);border-color:transparent;color:#28509F}
.pill.no{background:#EEF1F6;border-color:transparent;color:#7D8AA0}
main{padding:14px 32px 40px;max-width:1320px}
.aviso{display:flex;gap:10px;align-items:center;background:var(--rojo2);color:#8A1F1F;border-radius:14px;padding:12px 16px;
margin:0 0 16px;font-weight:600;font-size:14px}
.grid{display:grid;gap:16px}
.g-kpi{grid-template-columns:repeat(6,minmax(0,1fr))}
.g-2{grid-template-columns:1.65fr 1fr}.g-3{grid-template-columns:repeat(3,minmax(0,1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:18px 20px;box-shadow:0 1px 2px rgba(11,31,56,.04)}
.card h2{margin:0;font-size:15.5px;letter-spacing:-.01em}.card .sub{color:var(--mut);font-size:12.5px;margin:2px 0 0}
.card .cab{display:flex;justify-content:space-between;align-items:flex-start;gap:10px;margin:0 0 14px}
.kpi{display:flex;flex-direction:column;gap:10px;position:relative;overflow:hidden}
.kpi .ic{width:38px;height:38px;border-radius:11px;display:grid;place-items:center}
.ic.a{background:var(--azul2);color:var(--azul)}.ic.v{background:var(--verde2);color:var(--verde)}
.ic.r{background:var(--rojo2);color:var(--rojo)}.ic.p{background:var(--rosa2);color:#B9474D}
.ic.m{background:var(--ambar2);color:var(--ambar)}.ic.n{background:#E9ECF3;color:var(--navy)}
.kpi b{font-size:30px;line-height:1;letter-spacing:-.03em}.kpi span{font-size:12.5px;color:var(--mut);line-height:1.35}
.kpi .spark{position:absolute;right:14px;top:18px;width:76px;height:30px}
.barra{height:6px;border-radius:99px;background:#EDF0F5;overflow:hidden}.barra i{display:block;height:100%;border-radius:99px;background:var(--rosa)}
.leyenda{display:flex;flex-direction:column;gap:8px;font-size:13px}
.leyenda div{display:flex;align-items:center;gap:8px}.leyenda i{width:10px;height:10px;border-radius:3px;display:inline-block}
.leyenda b{margin-left:auto}
.dona{display:flex;align-items:center;gap:20px}
.anillo{display:flex;align-items:center;gap:18px}
.anillo .tx b{font-size:22px;display:block}.anillo .tx span{font-size:12.5px;color:var(--mut)}
.slots{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
.slot{border-radius:14px;overflow:hidden;border:1px solid var(--line);background:#fff;display:flex;flex-direction:column}
.slot .img{aspect-ratio:4/3;background:#E9EDF4 center/cover no-repeat;position:relative}
.slot .img:after{content:'';position:absolute;inset:auto 0 0 0;height:45%;background:linear-gradient(transparent,rgba(11,31,56,.55))}
.slot .h{position:absolute;left:10px;top:10px;background:rgba(255,255,255,.94);color:var(--navy);font-weight:800;font-size:12.5px;
border-radius:9px;padding:4px 9px;z-index:1;display:flex;gap:5px;align-items:center}.slot .h .ico{width:14px;height:14px}
.slot .tx{padding:10px 12px 12px}.slot .tx b{display:block;font-size:13.5px;line-height:1.3;margin:0 0 7px}
.slot.vacio .img{background:repeating-linear-gradient(135deg,#F1F3F8 0 10px,#EAEEF4 10px 20px)}.slot.vacio .img:after{display:none}
.links{font-size:12.5px;margin-top:8px;display:flex;gap:10px;flex-wrap:wrap;font-weight:700;color:var(--azul)}
.lista{display:flex;flex-direction:column}
.lista .it{display:flex;gap:12px;align-items:center;padding:11px 0;border-top:1px solid var(--line);font-size:13.5px}
.lista .it:first-child{border-top:0}
.lista .it .ic{width:32px;height:32px;border-radius:10px;display:grid;place-items:center;flex:none}
.lista .it .ic .ico{width:16px;height:16px}
.ok-todo{display:flex;align-items:center;gap:10px;color:#146C3B;font-weight:700;font-size:14px}
.hb{display:flex;flex-direction:column;gap:11px}
.hb .f{display:grid;grid-template-columns:40px 1fr 40px;gap:10px;align-items:center;font-size:13px}
.hb .f .im{width:40px;height:40px;border-radius:10px;background:#E9EDF4 center/cover no-repeat}
.hb .f .nm{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:600;margin:0 0 5px}
.hb .f em{font-style:normal;font-weight:800;text-align:right}
/* calendario */
.semana{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px}@media(max-width:1250px){.semana{grid-template-columns:repeat(4,minmax(0,1fr))}}@media(max-width:860px){.semana{grid-template-columns:1fr}.dia .slots-d{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}.dia .slots-d .mini{margin:0}}
.dia{background:#F8F9FC;border:1px solid var(--line);border-radius:14px;padding:10px}
.dia h3{margin:0 0 10px;font-size:13.5px;display:flex;justify-content:space-between;align-items:center}
.dia h3 small{color:var(--mut);font-weight:600}.dia.hoyd{background:#FFF7F7;border-color:#F2C2C4}
.dia.hoyd h3 span{background:var(--rosa);color:var(--navy);border-radius:7px;padding:2px 8px}
.mini{display:flex;gap:9px;background:#fff;border:1px solid var(--line);border-radius:11px;padding:6px;margin:0 0 7px;position:relative}
.mini:before{content:'';position:absolute;left:0;top:8px;bottom:8px;width:3px;border-radius:0 3px 3px 0;background:var(--c,#C9D3E3)}
.mini>div:last-child{min-width:0}.mini .im{width:30px;height:40px;border-radius:8px;background:#E9EDF4 center/cover no-repeat;flex:none}
.mini .p{overflow-wrap:anywhere}.mini .t{font-size:11.5px;font-weight:800;color:var(--mut)}.mini .p{font-size:12px;line-height:1.3;font-weight:600;margin:2px 0 4px}
.mini .pill{padding:2px 7px;font-size:10.5px;max-width:100%;white-space:normal}
.rend{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px;margin:8px 0}.rend div{background:#F6F8FC;border-radius:10px;padding:6px 4px;text-align:center}.rend b{display:block;font-size:13px}.rend small{font-size:10px;color:var(--mut);white-space:nowrap}.rend div{min-width:0;overflow:hidden}.oido{background:#F6F8FC;border-radius:10px;padding:9px 11px;margin:8px 0;font-size:12.5px}.oido.vac{color:var(--mut)}.oido summary{cursor:pointer;list-style:none}.oido summary small{display:block;color:var(--mut);margin-top:2px}.oido h5{margin:12px 0 4px;font-size:12px}.oido ul{margin:0;padding:0;list-style:none}.oido li{padding:6px 0;border-top:1px solid #E3E8F1}.oido li i{font-style:normal;color:var(--mut);font-size:11px}.oido li i:before{content:\"· \"}.oido li i:after{content:\" coment.\"}.oido q,.oido .si,.oido .no{display:block;margin-top:2px}.oido q{color:var(--mut);font-size:11.5px}.oido .si{color:#16794A}.oido .no{color:#9A6700}.oido p{margin:8px 0 0}.oido .nota{color:var(--mut);font-size:11px}.costos table{width:100%;border-collapse:collapse;margin-top:8px;font-size:12px}.costos th,.costos td{padding:5px 3px;text-align:right;border-top:1px solid #E3E8F1;font-variant-numeric:tabular-nums}.costos th{border:0;color:var(--mut);font-weight:600}.costos td:first-child{text-align:left}.costos .total td,.costos .ganancia td{font-weight:700}.costos .ganancia td{color:#16794A}.slot .al{color:#B42318;font-size:12.5px;margin:6px 0}.prod .al{color:#B42318;font-size:12.5px;margin:6px 0}.mini.vacio{opacity:.6}.mini.vacio .im{background:repeating-linear-gradient(135deg,#F1F3F8 0 6px,#EAEEF4 6px 12px)}
.leg{display:flex;gap:14px;flex-wrap:wrap;font-size:12.5px;color:var(--mut)}.leg span{display:flex;gap:6px;align-items:center}
.leg i{width:10px;height:10px;border-radius:3px;display:inline-block}
/* productos */
.prods{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:16px}
.prod{background:#fff;border:1px solid var(--line);border-radius:var(--r);overflow:hidden;display:flex;flex-direction:column}
.prod .img{aspect-ratio:4/3;background:#EEF1F6 center/cover no-repeat;position:relative}
.prod .badge{position:absolute;left:10px;top:10px;background:var(--navy);color:#fff;font-weight:800;font-size:11.5px;border-radius:8px;padding:4px 9px}
.prod .or{position:absolute;right:10px;top:10px;background:rgba(255,255,255,.95);border-radius:8px;font-size:11.5px;font-weight:700;padding:4px 8px}
.prod .tx{padding:14px}.prod h4{margin:0 0 12px;font-size:14px;line-height:1.35;min-height:38px}
.precios{display:grid;grid-template-columns:repeat(3,1fr);gap:6px}
.precios div{background:#F6F8FB;border-radius:10px;padding:7px 9px}.precios small{display:block;font-size:10.5px;color:var(--mut);font-weight:700;
text-transform:uppercase;letter-spacing:.04em}.precios b{font-size:15.5px}.precios .g b{color:var(--verde)}
.prod .pie{display:flex;justify-content:space-between;align-items:center;font-size:12.5px;color:var(--mut);margin-top:12px}
.prod.arch{opacity:.5;filter:grayscale(.6)}
.resumen{display:flex;gap:24px;flex-wrap:wrap}.resumen div b{display:block;font-size:22px}.resumen div span{font-size:12.5px;color:var(--mut)}
.tabla{width:100%;border-collapse:collapse;font-size:13.5px}
.tabla th{text-align:left;font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:var(--mut);font-weight:700;padding:0 10px 10px}
.tabla td{padding:10px;border-top:1px solid var(--line);vertical-align:middle}
.tabla td.n{text-align:center;font-weight:800;font-size:15px;width:84px}.tabla td.n.cero{color:var(--rojo)}
.tabla .pr{display:flex;align-items:center;gap:10px;min-width:0}.tabla .pr .im{width:40px;height:40px;border-radius:10px;
background:#EEF1F6 center/cover no-repeat;flex:none}.tabla .pr span{font-weight:600}
.tabla .bar{display:flex;height:10px;border-radius:99px;overflow:hidden;background:#EDF0F5;min-width:120px}
.tabla .bar i{display:block;height:100%}
.vtot{display:flex;align-items:baseline;gap:6px;margin:0 0 10px}.vtot b{font-size:26px;letter-spacing:-.02em}.vtot span{font-size:12.5px;color:var(--mut)}
@media(max-width:860px){.tabla .col-bar{display:none}.tabla td.n{width:56px;font-size:14px}.tabla{font-size:12.5px}}
/* videos */
.vids{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:14px}
.vids .slot .img{aspect-ratio:9/14}
/* mensajes */
.inbox{display:grid;grid-template-columns:320px 1fr;background:#fff;border:1px solid var(--line);border-radius:var(--r);overflow:hidden;min-height:560px}
.inbox .lst{border-right:1px solid var(--line);overflow-y:auto;max-height:72vh}
.inbox .lst a{display:flex;gap:11px;padding:13px 16px;border-bottom:1px solid var(--line)}
.inbox .lst a:hover{background:#F8F9FC}.inbox .lst a.on{background:var(--azul2)}
.av{width:40px;height:40px;border-radius:50%;background:var(--rosa2);color:#B9474D;display:grid;place-items:center;font-weight:800;flex:none}
.inbox .lst .q{min-width:0;flex:1}.inbox .lst .q b{display:flex;justify-content:space-between;gap:6px;font-size:13.5px}
.inbox .lst .q b small{color:var(--mut);font-weight:600;font-size:11.5px}
.inbox .lst .q p{margin:3px 0 0;font-size:12.5px;color:var(--mut);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.inbox .lst .dot{width:9px;height:9px;border-radius:50%;background:var(--rojo);display:inline-block;margin-right:4px}
.hilo{display:flex;flex-direction:column;max-height:72vh}
.hilo .hc{display:flex;gap:12px;align-items:center;padding:14px 18px;border-bottom:1px solid var(--line);flex-wrap:wrap}
.hilo .hc b{font-size:15px}.hilo .hc .volver{display:none}
.hilo .ms{padding:18px;overflow-y:auto;flex:1;background:#FAFBFD}
.msg{max-width:78%;border-radius:16px;padding:10px 13px;margin:0 0 10px;font-size:14px;line-height:1.45}
.msg.entra{background:#fff;border:1px solid var(--line);border-top-left-radius:5px}
.msg.sale{background:var(--navy);color:#fff;margin-left:auto;border-top-right-radius:5px}
.msg .es{display:block;margin-top:7px;padding-top:7px;border-top:1px dashed #CCD5E3;font-size:13.5px;color:#3E5170}
.msg.sale .es{border-color:#2E4A70;color:#FFC9CB}
.msg small{display:block;font-size:11px;opacity:.6;margin-top:5px}
.hilo .nota{padding:12px 18px;border-top:1px solid var(--line);font-size:12.5px;color:var(--mut)}
.vacio-g{color:var(--mut);text-align:center;padding:40px 20px}
/* barra de abajo (celular) */
.abajo-m{display:none}
@media(max-width:1180px){.g-kpi{grid-template-columns:repeat(3,minmax(0,1fr))}.slots{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:980px){.g-2,.g-3{grid-template-columns:1fr}}
@media(max-width:860px){
 .lado{display:none}.cont{margin-left:0;padding-bottom:78px}
 .top{padding:16px 16px 4px}.top h1{font-size:22px}main{padding:10px 16px 24px}
 .g-kpi{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.kpi b{font-size:25px}.kpi .spark{display:none}
 .card{padding:15px}
 .abajo-m{display:grid;grid-template-columns:repeat(7,1fr);position:fixed;left:0;right:0;bottom:0;background:#fff;
 border-top:1px solid var(--line);padding:6px 4px calc(6px + env(safe-area-inset-bottom));z-index:30;box-shadow:0 -4px 18px rgba(11,31,56,.06)}
 .abajo-m a{display:flex;flex-direction:column;align-items:center;gap:3px;font-size:10px;font-weight:700;color:#7D8AA0;padding:6px 0;min-width:0;letter-spacing:-.02em;position:relative}
 .abajo-m a.on{color:var(--navy)}.abajo-m a.on .ico{stroke-width:2.3}
 .abajo-m a .n{position:absolute;top:1px;left:calc(50% + 6px);background:var(--rosa);color:var(--navy);border-radius:999px;font-size:10px;padding:0 6px;font-weight:800}
 .marca-m{display:flex}
 .inbox{grid-template-columns:1fr;min-height:0}.inbox .lst{border-right:0;max-height:none}
 .inbox.ver .lst{display:none}.inbox:not(.ver) .hilo{display:none}.hilo{max-height:none}
 .hilo .hc .volver{display:flex;align-items:center;gap:4px;font-weight:700;color:var(--azul);font-size:13px;width:100%}
 .msg{max-width:90%}
}
"""


def _co(t):
    from zoneinfo import ZoneInfo
    c = t.astimezone(ZoneInfo(CO))
    return c.strftime("%I:%M %p").lstrip("0").lower().replace("am", "a. m.").replace("pm", "p. m.")


def _bg(url):
    return f" style=\"background-image:url('{_e(url)}')\"" if url else ""


def _pendientes(d):
    return sum(1 for c in d["conversaciones"] if c.get("con_persona"))


def _cabecera(d, base, t):
    n = _pendientes(d)
    badge = f"<span class='n'>{n}</span>" if n else ""
    lado = "".join(f"<a href='{base}?t={k}' class='{'on' if k == t else ''}'>{_i(k)}{tx}{badge if k == 'mensajes' else ''}</a>"
                   for k, _, tx in SECCIONES)
    c = d["cuentas"]
    pills = "".join(f"<span class='pill'><i class='{'si' if c.get(x) else ''}'></i>{RED[x]} "
                    f"{'conectado' if c.get(x) else 'sin configurar'}</span>" for x in ("A", "B"))
    prox = d["proximos"][0] if d.get("proximos") else None
    if prox:
        pills += (f"<span class='pill' data-t='{int(prox.timestamp())}'>{_i('reloj')}Próxima: {_co(prox)} "
                  f"<em class='falta' style='font-style:normal;color:var(--mut)'></em></span>")
    titulo = {"inicio": "Resumen del sistema", "calendario": "Calendario de publicaciones", "productos": "Productos de la tienda",
              "videos": "Videos", "nuestros": "Nuestros videos", "vias": "Vías y leads", "mensajes": "Conversaciones con clientas"}[t]
    sub = {"inicio": "Estados Unidos · todo en hora de Colombia", "calendario": "Cada video sale en Instagram y Facebook a la vez",
           "productos": "Precios, oferta Buy 2 y videos de cada producto", "videos": "Lo que ya salió y lo que sigue en la fila", "nuestros": "Los que creamos nosotros: se suben aquí y se comparan solo entre ellos",
           "vias": "De dónde llega la gente y qué pasa con cada persona",
           "mensajes": "Lo que escriben en inglés, con la traducción al español"}[t]
    return ("<!doctype html><html lang='es'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1,viewport-fit=cover'>"
            f"<title>{NOMBRE_SEC[t]} · Hogariva</title><style>{CSS}</style>"
            "<aside class='lado'><div class='marca'><div class='logo'>H</div><div><b>Hogariva</b><small>Panel · Estados Unidos</small></div></div>"
            f"<nav>{lado}</nav><div class='abajo'>"
            f"<a href='https://hogariva.shop' target='_blank'>{_i('tienda')}Ver la tienda</a>"
            f"<a href='{base}usa'>{_i('lupa')}Búsqueda de productos</a>"
            f"<a href='{base}colombia/'>{_i('volver')}Panel viejo (Colombia)</a></div></aside>"
            f"<div class='cont'><div class='top'><div><h1>{titulo}</h1><p>{sub}</p></div><div class='pills'>{pills}</div></div><main>")


def _pie(d, base, t):
    n = _pendientes(d)
    movil = "".join(f"<a href='{base}?t={k}' class='{'on' if k == t else ''}'>{_i(k)}{tx}"
                    + (f"<span class='n'>{n}</span>" if k == "mensajes" and n else "") + "</a>" for k, _, tx in SECCIONES)
    js = ("<script>(function(){var e=document.querySelector('[data-t]');if(!e)return;var f=e.querySelector('.falta');"
          "function p(){var s=+e.dataset.t-Date.now()/1000;if(s<0){f.textContent='· ahora';return;}var h=Math.floor(s/3600),"
          "m=Math.floor(s%3600/60);f.textContent='· en '+(h?h+' h ':'')+m+' min';}p();setInterval(p,30000);})();</script>")
    return f"</main></div><nav class='abajo-m'>{movil}</nav>{js}</html>"


def _enlaces(v):
    out = []
    for letra, p in (v.get("redes") or {}).items():
        if (p or {}).get("enlace"):
            out.append(f"<a href='{_e(p['enlace'])}' target='_blank'>{RED.get(letra, letra)} ↗</a>")
    if v.get("reel"):
        out.append(f"<a href='{_e(v['reel'])}' target='_blank'>Ver reel ↗</a>")
    return ("<div class='links'>" + "".join(out) + "</div>") if out else ""


def _slot_grande(s):
    v = s.get("v")
    hora = _co(s["t"])
    if not v:
        txt = "pasó sin video" if s.get("perdido") else "no hay nada en fila"
        return (f"<div class='slot vacio'><div class='img'><span class='h'>{_i('reloj')}{hora}</span></div><div class='tx'><b>Sin video</b>"
                f"<span class='pill no'>{txt}</span></div></div>")
    pill, clase = (v["estado"], v["clase"]) if s.get("pasado") else ("programado", "fila")
    return (f"<div class='slot'><div class='img'{_bg(v['imagen'])}><span class='h'>{_i('reloj')}{hora}</span></div><div class='tx'>"
            f"<b>{_e(v['producto'])}</b><span class='pill {clase}'>{_e(pill)}</span>{_enlaces(v)}</div></div>")


def _spark(vals, color="#DE7176"):
    if not vals or max(vals) == 0:
        return ""
    mx, n = max(vals), len(vals)
    pts = " ".join(f"{i * 76 / max(n - 1, 1):.1f},{28 - 24 * v / mx:.1f}" for i, v in enumerate(vals))
    return (f"<svg class='spark' viewBox='0 0 76 30'><polyline points='{pts}' fill='none' stroke='{color}' stroke-width='2' "
            "stroke-linecap='round' stroke-linejoin='round'/></svg>")


def _area(barras):
    """Gráfica de área de los videos publicados por día."""
    w, h, pl, pb, pt = 640, 200, 28, 26, 14
    vals = [n for _, n in barras]
    mx = max(vals + [4])
    mx = int(mx + (4 - mx % 4) % 4) or 4
    n = len(vals)
    xs = [pl + i * (w - pl - 8) / max(n - 1, 1) for i in range(n)]
    ys = [pt + (h - pt - pb) * (1 - v / mx) for v in vals]
    linea = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(zip(xs, ys)))
    area = linea + f" L{xs[-1]:.1f},{h - pb} L{xs[0]:.1f},{h - pb} Z"
    rejilla = "".join(f"<line x1='{pl}' x2='{w - 8}' y1='{pt + (h - pt - pb) * k / 4:.1f}' y2='{pt + (h - pt - pb) * k / 4:.1f}' "
                      f"stroke='#EDF0F5'/><text x='{pl - 8}' y='{pt + (h - pt - pb) * k / 4 + 4:.1f}' text-anchor='end' "
                      f"font-size='10' fill='#8391A7'>{int(mx * (4 - k) / 4)}</text>" for k in range(5))
    etiquetas = "".join(f"<text x='{x:.1f}' y='{h - 8}' text-anchor='middle' font-size='10' fill='#8391A7'>"
                        f"{DIAS[dia.weekday()][0]}{dia.day}</text>" for x, (dia, _) in zip(xs, barras) if True)
    puntos = "".join(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='3.2' fill='#fff' stroke='#DE7176' stroke-width='2'><title>{v} videos</title></circle>"
                     for x, y, v in zip(xs, ys, vals) if v)
    return (f"<svg viewBox='0 0 {w} {h}' width='100%' role='img' aria-label='Videos publicados por día'>"
            "<defs><linearGradient id='ga' x1='0' y1='0' x2='0' y2='1'><stop offset='0' stop-color='#DE7176' stop-opacity='.35'/>"
            "<stop offset='1' stop-color='#DE7176' stop-opacity='0'/></linearGradient></defs>"
            f"{rejilla}<path d='{area}' fill='url(#ga)'/><path d='{linea}' fill='none' stroke='#DE7176' stroke-width='2.5' "
            f"stroke-linejoin='round' stroke-linecap='round'/>{puntos}{etiquetas}</svg>")


def _dona(partes, centro, sub):
    total = sum(v for _, v, _ in partes) or 1
    r, c = 52, 2 * 3.14159 * 52
    acc, arcos = 0, []
    for _, v, color in partes:
        if not v:
            continue
        lg = c * v / total
        arcos.append(f"<circle r='{r}' cx='70' cy='70' fill='none' stroke='{color}' stroke-width='16' "
                     f"stroke-dasharray='{max(lg - 2, 0.1):.1f} {c:.1f}' stroke-dashoffset='{-acc:.1f}' transform='rotate(-90 70 70)'/>")
        acc += lg
    if not arcos:
        arcos.append(f"<circle r='{r}' cx='70' cy='70' fill='none' stroke='#EDF0F5' stroke-width='16'/>")
    ley = "".join(f"<div><i style='background:{col}'></i>{_e(n)}<b>{v}</b></div>" for n, v, col in partes)
    return (f"<div class='dona'><svg viewBox='0 0 140 140' width='140' height='140' role='img'>{''.join(arcos)}"
            f"<text x='70' y='68' text-anchor='middle' font-size='26' font-weight='800' fill='#0B1F38'>{_e(centro)}</text>"
            f"<text x='70' y='88' text-anchor='middle' font-size='11' fill='#5B6B82'>{_e(sub)}</text></svg>"
            f"<div class='leyenda' style='flex:1'>{ley}</div></div>")


def _anillo(valor, meta, color, centro):
    r, c = 34, 2 * 3.14159 * 34
    k = max(0.0, min(1.0, valor / meta)) if meta else 0
    return (f"<svg viewBox='0 0 84 84' width='84' height='84'><circle r='{r}' cx='42' cy='42' fill='none' stroke='#EDF0F5' stroke-width='9'/>"
            f"<circle r='{r}' cx='42' cy='42' fill='none' stroke='{color}' stroke-width='9' stroke-linecap='round' "
            f"stroke-dasharray='{c * k:.1f} {c:.1f}' transform='rotate(-90 42 42)'/>"
            f"<text x='42' y='47' text-anchor='middle' font-size='15' font-weight='800' fill='#0B1F38'>{_e(centro)}</text></svg>")


def _inicio(d):
    c = d["cuentas"]
    out = []
    faltan = [RED[x] for x in ("A", "B") if not c.get(x)]
    if faltan:
        out.append(f"<div class='aviso'>{_i('alerta')}Falta configurar {' y '.join(faltan)} en el servidor: ahí no se publica. "
                   f"({' · '.join(f'{x} sin configurar' for x in faltan)})</div>")
    activos = [p for p in d["productos"].values() if not p["archivado"]]
    dias = len(d["fila"]) / max(len(d["horas"]), 1)
    ok = sum(1 for v in d["enviados"] if v["clase"] == "ok")
    mal = sum(1 for v in d["enviados"] if v["clase"] == "mal")
    va = sum(1 for v in d["enviados"] if v["clase"] == "va")
    pend = _pendientes(d)
    serie = [n for _, n in d["barras"]]
    gasto = "—" if d["gasto"] is None else f"${d['gasto']:.2f}"
    tope = d.get("tope")
    kpis = [
        ("productos", "a", len(activos), "productos activos en la tienda", ""),
        ("fila", "n", len(d["fila"]), f"videos en fila · alcanzan {dias:.0f} días", ""),
        ("check", "v", ok, "videos publicados", _spark(serie[-7:], "#1F9D55")),
        ("alerta", "r" if mal else "v", mal, "videos con problema", ""),
        ("mensajes", "p", len(d["conversaciones"]), f"conversaciones · {pend} esperan tu respuesta", ""),
        ("ia", "m", gasto, "gastado en Claude este mes" + (f" de ${tope:.0f}" if tope else ""), ""),
    ]
    html_k = []
    for ic, col, n, tx, extra in kpis:
        barra = ""
        if ic == "ia" and tope and d["gasto"] is not None:
            barra = f"<div class='barra'><i style='width:{min(100, 100 * d['gasto'] / tope):.0f}%'></i></div>"
        html_k.append(f"<div class='card kpi'><div class='ic {col}'>{_i(ic)}</div>{extra}<b>{_e(n)}</b><span>{_e(tx)}</span>{barra}</div>")
    out.append("<div class='grid g-kpi'>" + "".join(html_k) + "</div>")
    total14 = sum(serie)
    out.append("<div class='grid g-2' style='margin-top:16px'>"
               "<section class='card'><div class='cab'><div><h2>Publicaciones · últimos 14 días</h2>"
               f"<p class='sub'>{total14} videos en total · {total14 / 14:.1f} por día</p></div>"
               "<span class='pill fila'>Instagram + Facebook</span></div>" + _area(d["barras"]) + "</section>"
               "<section class='card'><div class='cab'><div><h2>Estado de los videos</h2><p class='sub'>Todo lo que ha pasado por el sistema</p></div></div>"
               + _dona([("Publicados", ok, "#1F9D55"), ("Publicando / preparando", va, "#E3A21A"), ("Con problema", mal, "#D14343"),
                        ("En fila", len(d["fila"]), "#3B6FD8")], ok + va + mal + len(d["fila"]), "videos")
               + "<div class='anillo' style='margin-top:16px;padding-top:14px;border-top:1px solid var(--line)'>"
               + _anillo(dias, 14, "#3B6FD8", f"{dias:.0f}d")
               + f"<div class='tx'><b>{dias:.0f} de 14 días</b><span>La fila de videos alcanza para {dias:.0f} días "
                 f"publicando {len(d['horas'])} al día. Meta: 2 semanas.</span></div></div></section></div>")
    hoy = d["semana"][0]["slots"] if d["semana"] else []
    out.append("<section class='card' style='margin-top:16px'><div class='cab'><div><h2>Hoy</h2>"
               "<p class='sub'>Horas de Colombia · cada video sale en Instagram y Facebook a la vez</p></div></div>"
               "<div class='slots'>" + "".join(_slot_grande(s) for s in hoy) + "</div></section>")
    aten = []
    for x in d.get("supervision") or []:
        aten.append(("alerta", "r", f"Supervisor de catálogo · «{_e(x['objeto'][:50])}»: {_e(x['problema'])}"))
    for x in d["conversaciones"]:
        if x.get("con_persona"):
            aten.append(("mensajes", "p", f"{_e(x.get('nombre') or 'Una clienta')} necesita que le respondas "
                                          f"({_e(x.get('motivo') or 'el asistente no supo')})"))
    for v in d["enviados"]:
        if v["clase"] == "mal":
            aten.append(("alerta", "r", f"El video de «{_e(v['producto'])}» tuvo un problema al publicarse"))
    for p in activos:
        if not p["fila"]:
            aten.append(("videos", "m", f"«{_e(p['titulo'])}» no tiene videos en fila"))
    lista = ("<div class='lista'>" + "".join(f"<div class='it'><div class='ic {col}'>{_i(ic)}</div><div>{t}</div></div>"
                                            for ic, col, t in aten[:10]) + "</div>"
             if aten else f"<div class='ok-todo'>{_i('check')}Todo en orden</div>")
    top = sorted(activos, key=lambda p: -(p["fila"] + p["salieron"]))[:6]
    mx = max([p["fila"] + p["salieron"] for p in top] + [1])
    barras_p = "".join(f"<div class='f'><div class='im'{_bg(p['imagen'])}></div><div><div class='nm'>{_e(p['titulo'])}</div>"
                       f"<div class='barra'><i style='width:{100 * (p['fila'] + p['salieron']) / mx:.0f}%;background:var(--azul)'></i></div></div>"
                       f"<em>{p['fila'] + p['salieron']}</em></div>" for p in top) or "<p class='vacio-g'>Sin productos.</p>"
    out.append("<div class='grid g-2' style='margin-top:16px'>"
               f"<section class='card'><div class='cab'><div><h2>Necesita tu atención</h2><p class='sub'>{len(aten)} pendientes</p></div></div>{lista}</section>"
               "<section class='card'><div class='cab'><div><h2>Productos con más videos</h2><p class='sub'>En fila + ya enviados</p></div></div>"
               f"<div class='hb'>{barras_p}</div></section></div>")
    out.append(_pinterest(d.get("pines")))
    return "".join(out)


COLOR_CLASE = {"ok": "#1F9D55", "mal": "#D14343", "va": "#E3A21A", "fila": "#3B6FD8"}


def _calendario(d):
    out = ["<section class='card'><div class='cab'><div><h2>Esta semana</h2><p class='sub'>Horas de Colombia."
           "</p></div><div class='leg'>"
           "<span><i style='background:#1F9D55'></i>publicado</span><span><i style='background:#3B6FD8'></i>programado</span>"
           "<span><i style='background:#E3A21A'></i>publicando</span><span><i style='background:#D14343'></i>con problema</span></div></div>"
           "<div class='semana'>"]
    for k, dia in enumerate(d["semana"]):
        out.append(f"<div class='dia {'hoyd' if k == 0 else ''}'><h3><span>{'Hoy' if k == 0 else DIAS[dia['dia'].weekday()]}</span>"
                   f"<small>{dia['dia']:%d/%m}</small></h3><div class='slots-d'>")
        for s in dia["slots"]:
            v = s.get("v")
            if not v:
                txt = "pasó sin video" if s.get("perdido") else "sin video en fila"
                out.append(f"<div class='mini vacio'><div class='im'></div><div><div class='t'>{_co(s['t'])}</div>"
                           f"<div class='p'>{txt}</div></div></div>")
                continue
            clase, est = (v["clase"], v["estado"]) if s.get("pasado") else ("fila", "programado")
            out.append(f"<div class='mini' style='--c:{COLOR_CLASE.get(clase, '#C9D3E3')}'><div class='im'{_bg(v['imagen'])}></div><div>"
                       f"<div class='t'>{_co(s['t'])}</div><div class='p'>{_e(v['producto'][:46])}</div>"
                       f"<span class='pill {clase}'>{_e(est)}</span></div></div>")
        out.append("</div></div>")
    out.append("</div></section>")
    return "".join(out)


def _stock(st):
    """(texto, clase) del stock del proveedor para la ficha."""
    if not st:
        return "stock: sin revisar aún", "no"
    u, e, _ = st
    if e == "sin_datos" or u is None:
        return "stock: el proveedor no respondió", "no"
    if e == "agotado" or not u:
        return "AGOTADO en el proveedor", "mal"
    if e == "pocas":
        return f"quedan solo {u:,} unidades", "va"
    return f"{u:,} unidades en el proveedor", "ok"


def _respaldos(r):
    """22-dic (Luis: varios proveedores por producto): cuántos hay listos para cambiar solo si se agota el actual."""
    if not r or (not r[0] and not r[3]):
        return "🔁 respaldos: buscando"
    if not r[0]:
        return "🔁 sin respaldo todavía"
    return f"🔁 {r[0]} de respaldo" + (f" · {r[1]:,} unidades más" if r[1] else "")


def _pinterest(x):
    """22-dic: pines creados, ventas que vinieron de Pinterest y los links que se pegan una sola vez en Pinterest."""
    if not x:
        return ""
    fotos = "".join(f"<a href='{_e(p['link'])}' target='_blank'><img src='{_e(p['imagen'])}' alt='{_e(p['titulo'])}' loading='lazy' "
                    "style='width:92px;border-radius:10px;display:block'></a>" for p in x["ultimos"])
    listas = "".join(f"<div class='it'><div><b>{_e(l['nombre'])}</b> · {l['pines']} pines<br><code style='font-size:11px;word-break:break-all'>"
                     f"{_e(l['url'])}</code></div></div>" for l in x["listas"])
    v = "todavía sin medir" if x["pedidos"] is None else f"{x['pedidos']} pedidos · ${x['ingresos']:.2f}"
    return ("<section class='card' style='margin-top:16px'><div class='cab'><div><h2>Pinterest</h2>"
            f"<p class='sub'>{x['total']} pines listos · ventas de los últimos 60 días: {_e(v)}</p></div></div>"
            f"<div style='display:flex;gap:10px;flex-wrap:wrap;margin-bottom:12px'>{fotos}</div>"
            "<details><summary>Links para conectar en Pinterest (se pegan una sola vez)</summary>"
            f"<div class='lista'>{listas}</div></details></section>")


def _productos(d):
    ps = sorted(d["productos"].values(), key=lambda p: (p["archivado"], p["titulo"] or ""))
    if not ps:
        return "<section class='card'><p class='vacio-g'>Todavía no hay productos de EE. UU. en la tienda.</p></section>"
    activos = [p for p in ps if not p["archivado"]]
    ganancias = [float((((p.get("costos") or {}).get("ofertas") or [{}])[0]).get("ganancia") or (p["d"].get("precios") or {}).get("ganancia1") or 0)
                 for p in activos]
    prom = sum(ganancias) / len(ganancias) if ganancias else 0
    filas = sorted(activos, key=lambda p: (-(p["fila"] + p["salieron"]), p["titulo"] or ""))
    mx = max([p["fila"] + p["salieron"] for p in filas] + [1])
    tabla = ["<section class='card' style='margin-bottom:16px'><div class='cab'><div><h2>Videos por producto</h2>"
             f"<p class='sub'>{sum(p['fila'] + p['salieron'] for p in filas)} videos en total entre {len(filas)} productos activos. "
             "Un producto con 0 en fila deja de salir.</p></div><div class='leg'><span><i style='background:#1F9D55'></i>ya salieron</span>"
             "<span><i style='background:#3B6FD8'></i>en fila</span></div></div><div style='overflow-x:auto'><table class='tabla'><thead><tr><th>Producto</th>"
             "<th style='text-align:center'>Total</th><th style='text-align:center'>Salieron</th><th style='text-align:center'>En fila</th>"
             "<th style='text-align:center'>Stock</th><th style='text-align:center'>Vistas</th><th style='text-align:center'>Visitas</th>"
             "<th style='text-align:center'>Leads</th><th style='text-align:center'>Ventas</th>"
             "<th class='col-bar'></th></tr></thead><tbody>"]
    for p in filas:
        tot = p["fila"] + p["salieron"]
        tabla.append(f"<tr><td><a class='pr' href='{_e(p['url'])}' target='_blank'><div class='im'{_bg(p['imagen'])}></div>"
                     f"<span>{_e(p['titulo'])}</span></a></td><td class='n {'cero' if not tot else ''}'>{tot}</td>"
                     f"<td class='n'>{p['salieron']}</td><td class='n {'cero' if not p['fila'] else ''}'>{p['fila']}</td>"
                     f"<td class='n'><span class='pill {_stock(p['stock'])[1]}'>{_e(_stock(p['stock'])[0].replace(' en el proveedor', ''))}</span>"
                     f"<br><small style='font-weight:500;color:#64748B'>{_e(_respaldos(p.get('respaldos')))}</small></td>"
                     f"<td class='n'>{_k((p.get('rend') or {}).get('vistas'))}</td><td class='n'>{'—' if p.get('tienda') is None or any(f.startswith('entradas') for f in p['tienda']['falla']) else _k(p['tienda']['visitas'])}</td><td class='n'>{_k((p.get('rend') or {}).get('leads'))}</td>"
                     f"<td class='n'>{_k((p.get('rend') or {}).get('pedidos'))}</td>"
                     f"<td class='col-bar'><div class='bar' style='width:{max(8, 100 * tot / mx):.0f}%'>"
                     f"<i style='width:{100 * p['salieron'] / max(tot, 1):.0f}%;background:#1F9D55'></i>"
                     f"<i style='width:{100 * p['fila'] / max(tot, 1):.0f}%;background:#3B6FD8'></i></div></td></tr>")
    tabla.append("</tbody></table></div></section>")
    out = ["".join(tabla) + "<section class='card' style='margin-bottom:16px'><div class='resumen'>"
           f"<div><b>{len(activos)}</b><span>activos</span></div><div><b>{len(ps) - len(activos)}</b><span>en pausa o fuera</span></div>"
           f"<div><b>${prom:.2f}</b><span>ganancia promedio (Buy 1)</span></div>"
           f"<div><b>{sum(p['fila'] for p in activos)}</b><span>videos en fila</span></div></div></section><div class='prods'>"]
    for p in ps:
        pr = p["d"].get("precios") or {}
        of = {o["unidades"]: o for o in (p.get("costos") or {}).get("ofertas") or []}
        if of.get(1):  # 23-dic: precio y ganancia con la tienda y los costos de hoy, no los del día que se publicó
            pr = {**pr, "buy1": of[1]["precio"], "ganancia1": of[1]["ganancia"], **({"buy2": of[2]["precio"]} if of.get(2) else {})}
        b1, b2 = pr.get("buy1"), pr.get("buy2")
        ah = round(100 * (1 - b2 / (2 * b1))) if b1 and b2 else None
        origen = "🇺🇸 bodega EE. UU." if p["d"].get("origen", "US") == "US" else "🌏 internacional"
        out.append(f"<div class='prod {'arch' if p['archivado'] else ''}'><a href='{_e(p['url'])}' target='_blank'>"
                   f"<div class='img'{_bg(p['imagen'])}>"
                   + (f"<span class='badge'>Buy 2 ahorra {ah}%</span>" if ah else "")
                   + f"<span class='or'>{origen}</span></div></a><div class='tx'><h4>{_e(p['titulo'])}</h4>"
                   f"<div class='vtot'><b>{p['fila'] + p['salieron']}</b><span>videos · {p['salieron']} salieron · {p['fila']} en fila</span></div>"
                   + (f"<div class='vtot'><span>🔑 Palabra: <b>{_e(p['d']['palabra'])}</b></span></div>" if p["d"].get("palabra") else "")
                   + _rend(p.get("rend")) + _tienda(p.get("tienda")) + _escucha(p.get("escucha")) +
                   f"<div class='precios'><div><small>Buy 1</small><b>{_m(b1)}</b></div><div><small>Buy 2</small><b>{_m(b2)}</b></div>"
                   f"<div class='g'><small>Ganas</small><b>{_m(pr.get('ganancia1'))}</b></div></div>" + (_costos(p.get("costos")) + _mismo(p.get("mismo")) if not p["archivado"] else "") +
                   f""
                   f"<div class='pie'><span class='pill {_stock(p['stock'])[1]}'>📦 {_e(_stock(p['stock'])[0])}</span>"
                   + ("<span class='pill va'>en pausa · buscando proveedor</span>" if p.get("agotado") else
                      "<span class='pill mal'>fuera de la tienda</span>" if p["archivado"] else "<span class='pill ok'>activo</span>")
                   + "</div></div></div>")
    out.append("</div>")
    return "".join(out)


def _videos(d):
    env = list(reversed(d["enviados"]))[:24]
    out = ["<section class='card'><div class='cab'><div><h2>Videos enviados</h2>"
           f"<p class='sub'>Los últimos {len(env)}</p></div></div>"]
    if not env:
        out.append("<p class='vacio-g'>Todavía no ha salido ningún video.</p>")
    else:
        out.append("<div class='vids'>" + "".join(
            f"<div class='slot'><div class='img'{_bg(v['imagen'])}>"
            + (f"<span class='h'>{_e(v['franja'][8:10])}/{_e(v['franja'][5:7])} · {_e(v['franja'][11:13])}h NY</span>" if v["franja"] else "")
            + f"</div><div class='tx'><b>{_e(v['producto'])}</b><span class='pill {v['clase']}'>{_e(v['estado'])}</span>{_enlaces(v)}</div></div>"
            for v in env) + "</div>")
    out.append("</section><section class='card' style='margin-top:16px'><div class='cab'><div><h2>Siguientes en la fila</h2>"
               f"<p class='sub'>{len(d['fila'])} videos comprobados: muestran exactamente lo que vendemos"
               + (f" · {d['por_comprobar']} sin revisar todavía (no salen hasta comprobarlos)" if d.get("por_comprobar") else "") + "</p></div></div><div class='vids'>")
    out.append("".join(f"<div class='slot'><div class='img'{_bg(v['imagen'])}><span class='h'>#{i}</span></div><div class='tx'>"
                       f"<b>{_e(v['producto'])}</b><div class='links'><a href='{_e(v['video'])}' target='_blank'>Video original ↗</a></div>"
                       "</div></div>" for i, v in enumerate(d["fila"][:12], 1)) or "<p class='vacio-g'>Ningún video comprobado todavía.</p>")
    out.append("</div></section>")
    if d.get("apartados"):
        out.append("<section class='card' style='margin-top:16px'><div class='cab'><div><h2>Apartados: no son el mismo producto</h2>"
                   f"<p class='sub'>{len(d['apartados'])} videos que no salen. No se borran.</p></div></div><div class='vids'>"
                   + "".join(f"<div class='slot'><div class='img'{_bg(v['imagen'])}><span class='h'>lo que vendemos</span></div><div class='tx'>"
                             f"<b>{_e(v['producto'])}</b><p class='al'>{_e(v['por_que'])}</p><div class='links'><a href='{_e(v['video'])}' target='_blank'>Ver el video ↗</a>"
                             "</div></div></div>" for v in d["apartados"]) + "</div></section>")
    return "".join(out)


def _m(x):
    try:
        return f"${float(x):.2f}"
    except (TypeError, ValueError):
        return "—"


def _nombre(c):
    return c.get("nombre") or str(c.get("usuario") or "").split(":")[-1][:18] or "Clienta"


def _mensajes(d, base="", sel=None):
    from zoneinfo import ZoneInfo
    cs = d["conversaciones"]
    out = []
    if d.get("problema_mensajes"):
        out.append(f"<div class='aviso'>{_i('alerta')}No pude leer las conversaciones: {_e(d['problema_mensajes'])}.</div>")
    if not cs:
        out.append("<section class='card'><p class='vacio-g'>Todavía no hay conversaciones. Cuando alguien escriba o comente "
                   "LINK en Instagram o Facebook, aparece aquí con la traducción.</p></section>")
        return "".join(out)
    try:
        k = int(sel) if sel is not None else 0
    except ValueError:
        k = 0
    k = k if 0 <= k < len(cs) else 0
    lst = []
    for i, c in enumerate(cs):
        ms = c.get("mensajes") or []
        ult = ms[-1] if ms else {}
        prev = (ult.get("es") or ult.get("texto") or "").strip()
        hora = dt.datetime.fromtimestamp(float(ult.get("fecha") or 0), ZoneInfo(CO)).strftime("%d/%m") if ult else ""
        nm = _nombre(c)
        lst.append(f"<a href='{base}?t=mensajes&c={i}' class='{'on' if i == k else ''}'><div class='av'>{_e(nm[:1].upper())}</div>"
                   f"<div class='q'><b><span>{'<i class=dot></i>' if c.get('con_persona') else ''}{_e(nm)}</span><small>{hora}</small></b>"
                   f"<p>{_e(prev[:80])}</p></div></a>")
    c = cs[k]
    nm = _nombre(c)
    hilo = [f"<div class='hc'><a class='volver' href='{base}?t=mensajes'>{_i('volver')}Todas las conversaciones</a>"
            f"<div class='av'>{_e(nm[:1].upper())}</div><b>{_e(nm)}</b>"
            + (f"<span class='pill fila'>{_e(c.get('plataforma'))}</span>" if c.get("plataforma") else "")
            + (f"<span class='pill'>{_e(c.get('producto'))}</span>" if c.get("producto") else "")
            + (f"<span class='pill mal'>espera tu respuesta · {_e(c.get('motivo') or '')}</span>" if c.get("con_persona") else "")
            + "</div><div class='ms'>"]
    for m in c.get("mensajes") or []:
        hora = dt.datetime.fromtimestamp(float(m.get("fecha") or 0), ZoneInfo(CO)).strftime("%d/%m %I:%M %p")
        es = (m.get("es") or "").strip()
        hilo.append(f"<div class='msg {'sale' if m.get('sentido') == 'sale' else 'entra'}'>{_e(m.get('texto'))}"
                    + (f"<span class='es'>🇪🇸 {_e(es)}</span>" if es else "") + f"<small>{hora}</small></div>")
    hilo.append("</div><div class='nota'>Blanco: lo que escribe la clienta · Azul oscuro: lo que responde el asistente. "
                "Debajo de cada mensaje va la traducción al español. Para contestar tú, usa la bandeja de Vocero.</div>")
    out.append(f"<div class='inbox {'ver' if sel is not None else ''}'><div class='lst'>{''.join(lst)}</div>"
               f"<div class='hilo'>{''.join(hilo)}</div></div>")
    return "".join(out)


def _nuestros(d, base=""):
    """22-dic (Luis): subir nuestros videos, ver la fila y qué va funcionando, solo entre ellos."""
    from trabajador import propios
    vs, a = d.get("propios") or [], propios.aprendido(d.get("propios") or [])
    ops = lambda x: "".join(f"<option value='{_e(k)}'>{_e(v)}</option>" for k, v in x.items())
    prods = {k: p["titulo"] for k, p in d["productos"].items() if not p["archivado"]}
    horas = " y ".join(_co(dt.datetime.combine(d["ahora"].date(), dt.time(h), tzinfo=d["ahora"].tzinfo)) for h in propios.horas())
    out = [f"""<style>.fp{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}}.fp label{{font-size:13px;font-weight:700;display:block}}
.fp input,.fp select,.fp textarea{{width:100%;margin-top:5px;padding:11px;border:1px solid var(--line);border-radius:10px;font:inherit;font-size:16px;background:#fff;color:var(--ink);box-sizing:border-box}}
.fp .todo{{grid-column:1/-1}}.fp button,.qp{{background:var(--navy);color:#fff;border:0;border-radius:11px;padding:13px 18px;font:inherit;font-weight:800;cursor:pointer}}
.qp{{background:var(--rojo2);color:var(--rojo);padding:7px 11px;font-size:12.5px}}#fp-e{{font-weight:700;margin:4px 0 0}}.fp video{{max-width:150px;border-radius:12px;display:none}}
@media(max-width:700px){{.fp{{grid-template-columns:1fr}}}}</style>
<section class='card'><div class='cab'><div><h2>Subir un video nuestro</h2><p class='sub'>Sale en el próximo espacio de las {_e(horas)} (hora de Colombia),
en Instagram y Facebook. Si no hay uno nuestro, sale uno normal.</p></div></div>
<form class='fp' id='fp'><label class='todo'>Video MP4<input type='file' name='video' accept='video/mp4' required></label>
<video id='fp-v' muted playsinline controls></video>
<label class='todo'>Nombre para reconocerlo<input name='titulo' maxlength='80' placeholder='La silla de la ropa' required></label>
<label class='todo'>Producto<select name='producto' required><option value=''>Escoge…</option>{ops(prods)}</select></label>
<label>Formato<select name='formato'>{ops(propios.FORMATOS)}</select></label><label>Gancho<select name='gancho'>{ops(propios.GANCHOS)}</select></label>
<label class='todo'>Texto de la publicación en inglés (opcional)<textarea name='texto' rows='2' maxlength='600' placeholder='Si lo dejas vacío, lo escribe el sistema'></textarea></label>
<label class='todo' style='display:flex;gap:9px;align-items:center'><input type='checkbox' name='ia' checked style='width:20px;height:20px;margin:0'>Está hecho con IA (lleva la etiqueta)</label>
<div class='todo'><button>Subir y poner en la fila</button><p id='fp-e' role='status'></p></div></form></section>
<script>(function(){{var f=document.getElementById('fp'),e=document.getElementById('fp-e'),v=document.getElementById('fp-v'),dur=0;
f.video.onchange=function(){{var a=f.video.files[0];if(!a)return;dur=0;v.style.display='block';v.src=URL.createObjectURL(a);v.onloadedmetadata=function(){{dur=v.duration;
e.textContent=v.videoWidth<v.videoHeight?Math.round(dur)+' segundos, vertical. Listo para subir.':'Ojo: este video no es vertical.'}}}};
f.onsubmit=function(x){{x.preventDefault();var a=f.video.files[0];if(!a||!dur){{e.textContent='Espera a que cargue el video.';return}}
var b=f.querySelector('button');b.disabled=true;var q=new URLSearchParams({{producto:f.producto.value,titulo:f.titulo.value,formato:f.formato.value,gancho:f.gancho.value,
texto:f.texto.value,ia:f.ia.checked?'1':'0',duracion:dur.toFixed(1)}});var r=new XMLHttpRequest();r.open('POST','{_e(base)}propios?'+q);r.setRequestHeader('Content-Type','video/mp4');
r.upload.onprogress=function(p){{e.textContent='Subiendo '+Math.round(100*p.loaded/p.total)+' %'}};
r.onload=function(){{var j={{}};try{{j=JSON.parse(r.responseText)}}catch(_){{}}if(r.status==200){{e.textContent='✅ Quedó en la fila.';location.reload()}}else{{b.disabled=false;e.textContent='No se subió: '+(j.error||'intenta otra vez')}}}};
r.onerror=function(){{b.disabled=false;e.textContent='Se cortó la conexión. Intenta otra vez.'}};r.send(a)}};
document.addEventListener('click',function(x){{var i=x.target.dataset&&x.target.dataset.quitar;if(!i)return;x.target.disabled=true;
fetch('{_e(base)}propios/quitar?id='+i,{{method:'POST'}}).then(function(){{location.reload()}})}})}})();</script>"""]
    ps = [{"producto": k, "titulo": p["titulo"], "agotado": p.get("agotado") or (p.get("stock_estado") == "agotado")} for k, p in d["productos"].items() if not p["archivado"] or p.get("agotado")]
    rt = propios.ruta(ps, vs, {k: p.get("escucha") or {} for k, p in d["productos"].items()})
    faltan = [x for x in rt if x["estado"] == "falta"]
    out.append(f"<section class='card' style='margin-top:16px'><div class='cab'><div><h2>La ruta: qué video sigue</h2><p class='sub'>{len(faltan)} "
               f"{'producto' if len(faltan) == 1 else 'productos'} sin video nuestro. Los productos nuevos entran solos. A cada uno le toca el formato menos probado que le queda bien.</p></div></div>")
    for i, x in enumerate(rt, 1):
        pil = {"falta": ("fila", "falta su video"), "hecho": ("ok", f"{x['videos']} hecho{'' if x['videos'] == 1 else 's'}"), "agotado": ("no", "agotado")}[x["estado"]]
        out.append(f"<div style='border-top:1px solid var(--line);padding:12px 0;display:flex;gap:10px;flex-wrap:wrap;align-items:center'><b style='min-width:22px'>{i}</b>"
                   f"<div style='flex:1;min-width:170px'><b>{_e(x['titulo'])}</b><br><small>{_e(propios.FORMATOS.get(x['formato'], 'Cuando vuelva a tener unidades'))}</small></div>"
                   f"<span class='pill {pil[0]}'>{pil[1]}</span>"
                   + (f"<button class='qp' style='background:var(--navy);color:#fff' data-ficha='{_e(propios.ficha(x, a))}'>Copiar para Claude</button>" if x["formato"] else "") + "</div>")
    out.append("<script>document.addEventListener('click',function(e){var b=e.target.closest('[data-ficha]');if(!b)return;var t=b.dataset.ficha,ok=function(){b.textContent='✅ Copiado: pégalo en el chat'};"
               "var viejo=function(){var a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();document.execCommand('copy');a.remove();ok()};"
               "navigator.clipboard?navigator.clipboard.writeText(t).then(ok,viejo):viejo()});</script></section>")
    out.append(f"<section class='card' style='margin-top:16px'><div class='cab'><div><h2>Qué va funcionando</h2><p class='sub'>{a['n']} videos nuestros · "
               f"{a['medidos']} medidos. Nota viral por cada 1.000 personas: compartir vale 3, guardar vale 1 y pedir el link vale 1.</p></div></div>"
               f"<p><b>El siguiente:</b> {_e(a['sigue'])}</p>")
    if not a["medidos"]:
        out.append("<p class='vacio-g'>La primera medición sale 48 horas después de publicar.</p>")
    for tema, tx in (("formato", "Formato"), ("gancho", "Gancho"), ("duracion", "Duración")):
        if a["grupos"][tema]:
            out.append(f"<h3 style='margin:14px 0 4px;font-size:14px'>{tx}</h3>" + "".join(
                f"<p style='margin:3px 0'>{_e(k)}: <b>{m:g}</b> <span class='pill {'ok' if ok else 'fila'}'>{n} · {'confiable' if ok else 'solo una pista'}</span></p>"
                for k, m, n, ok in a["grupos"][tema]))
    out.append("</section><section class='card' style='margin-top:16px'><div class='cab'><div><h2>Todos</h2></div></div><div class='vids'>")
    clase = {"en fila": "fila", "publicado": "ok", "con problema": "mal", "retirado": "no"}
    for v in reversed(vs):
        res = ("" if v["hito"] is None else f"<p style='font-size:12.5px;margin:6px 0 0'>Nota <b>{'—' if v['nota'] is None else format(float(v['nota']), 'g')}</b> · "
               f"{_k(v['vistas'] or 0)} vistas · {v['compartidos']} compartidos · {v['piden']} pidieron link</p>")
        out.append(f"<div class='slot'><div class='img'{_bg(v.get('portada') or v['imagen'])}></div><div class='tx'><b>{_e(v['titulo'])}</b>"
                   f"<span class='pill {clase.get(v['estado'], 'fila')}'>{_e(v['estado'])}</span><p style='font-size:12.5px;margin:6px 0 0'>{_e(v['nombre'])}<br>"
                   f"{_e(propios.FORMATOS.get(v['formato'], ''))} · {float(v['duracion'] or 0):.0f} s</p>{res}"
                   + ("" if v["estado"] != "en fila" else "<p style='font-size:12.5px;margin:6px 0 0'>" + ("✅ Muestra lo que vendemos" if v.get("igual") == "si" else
                      f"<span class='al'>⛔ No sale: {_e(v.get('igual_motivo'))}</span>" if v.get("igual") == "no" else "⏳ Se comprueba en unos minutos") + "</p>")
                   + (f"<button class='qp' data-quitar='{v['id']}' style='margin-top:8px'>Quitar de la fila</button>" if v["estado"] == "en fila" else "")
                   + "</div></div>")
    return "".join(out) + ("" if vs else "<p class='vacio-g'>Todavía no has subido ninguno.</p>") + "</div></section>"


# 22-dic (Luis): "muy pero muy visual y ordenado, que yo pueda saber qué pasa con cada lead y sus vías".
# vía: (color, (texto de estado, clase), pasos de lo que pasa ahí)
VIA_INFO = {
    "emma_ig": ("#C13584", ("automático", "ok"), ["Comenta LINK o escribe", "Emma le manda el link", "Entra directo al producto", "Precio con reloj, sin pedirle el correo"]),
    "emma_fb": ("#1877F2", ("automático", "ok"), ["Comenta LINK o escribe", "Emma le manda el link", "Entra directo al producto", "Precio con reloj, sin pedirle el correo"]),
    "instagram": ("#E1306C", ("automático", "ok"), ["Ve el video o el perfil", "Toca el link del perfil", "Precio con reloj 30 minutos", "Si no compra: 8 % por su correo"]),
    "facebook": ("#4267B2", ("automático", "ok"), ["Ve el video o la página", "Toca el link", "Precio con reloj 30 minutos", "Si no compra: 8 % por su correo"]),
    "pinterest": ("#BD081C", ("automático", "ok"), ["Ve el pin", "Entra directo al producto", "Lista gratis y 8 % por su correo"]),
    "buscador": ("#1F9D55", ("automático", "ok"), ["Busca en Google o Bing", "Entra a la tienda", "8 % por su correo"]),
    "correo": ("#C07A00", ("falta activar", "va"), ["Dejó su correo", "Recibe la oferta", "Vuelve a la tienda"]),
    "directo": ("#5B6B82", ("automático", "ok"), ["Escribe la dirección o llega sin rastro", "8 % por su correo"]),
    "tiktok": ("#111111", ("sin cuenta de EE. UU.", "no"), []), "otra": ("#8FA1BC", ("", ""), []), "nada": ("#B6C0CF", ("", ""), []),
}
TIPO_INFO = {  # tipo: (color, icono, qué ve primero en la página)
    "ready": ("#1F9D55", "🟢", "«Este es el que pediste» y cómo comprarlo"), "ship": ("#3B6FD8", "🚚", "De dónde sale y en cuánto llega"),
    "size": ("#8A4FD0", "📏", "Las medidas del producto"), "trust": ("#C07A00", "🛡️", "Cómo paga y qué pasa si no llega o llega dañado"),
    "price": ("#C13584", "💲", "Qué incluye el precio y a cómo sale con Buy 2"), "returns": ("#5B6B82", "↩️", "Las reglas exactas de la devolución"),
    "": ("#B6C0CF", "💬", "La página normal")}
POR_VIA = [("Pinterest", "¿Me cabe? (o la entrega, si no hay medidas)"), ("Google o directo", "¿Primera vez aquí? Cómo se protege su pedido"), ("Instagram o Facebook", "¿Cuándo llega?")]
TEMA_ES = {k: f"<br><small>{t}</small>" for k, t in {"ready": "🟢 Ya lo quería: sin dudas", "ship": "❓ Preguntó por la entrega", "size": "❓ Preguntó por la medida",
           "trust": "❓ Quería saber si es confiable", "returns": "❓ Preguntó por devoluciones", "price": "❓ Preguntó por el precio"}.items()}
VIAS_CSS = """<style>
.vtab{position:absolute;opacity:0;pointer-events:none}.vtabs{display:inline-flex;background:#E9EDF4;border-radius:12px;padding:4px;margin-bottom:14px}
.vtabs label{padding:9px 18px;border-radius:9px;font-weight:700;font-size:14px;cursor:pointer;color:var(--mut)}
.vpan{display:none}#v7:checked~.vtabs label[for=v7],#v30:checked~.vtabs label[for=v30]{background:#fff;color:var(--navy);box-shadow:0 1px 4px rgba(11,31,56,.12)}
#v7:checked~.p7,#v30:checked~.p30{display:block}.vtab:focus-visible~.vtabs{outline:3px solid var(--azul)}
.vdice{background:var(--navy);color:#fff;border-radius:var(--r);padding:16px 18px;font-weight:600;line-height:1.5;margin-bottom:14px}
.vk{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:14px}.vk div{background:#fff;border:1px solid var(--line);border-radius:14px;padding:12px 14px}
.vk b{display:block;font-size:26px;letter-spacing:-.02em}.vk span{font-size:12.5px;color:var(--mut);font-weight:600}
.vg{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:14px;margin-bottom:26px}
.vc{background:#fff;border:1px solid var(--line);border-radius:var(--r);padding:16px;min-width:0}.vc.cero{background:#FAFBFD}
.vc header{display:flex;align-items:center;gap:10px;margin-bottom:12px}.vc header i{width:14px;height:14px;border-radius:5px;background:var(--c);flex:none}
.vc h3{margin:0;font-size:16px;flex:1}.vc .f{display:grid;grid-template-columns:92px 1fr 34px;gap:8px;align-items:center;font-size:12.5px;margin:5px 0}
.vc .f u{display:block;height:12px;border-radius:99px;background:#EEF1F6;text-decoration:none;overflow:hidden}.vc .f u i{display:block;height:100%;border-radius:99px;background:var(--c)}
.vc .f b{text-align:right;font-size:14px}.vc ol{margin:14px 0 0;padding:12px 0 0;border-top:1px solid var(--line);list-style:none;font-size:12.5px;color:var(--mut);display:flex;flex-direction:column;gap:5px}
.vc ol li:before{content:'→ ';color:var(--c);font-weight:800}
.vp{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:6px;margin:14px 0}
.vp button{border:1px solid var(--line);background:#fff;border-radius:12px;padding:11px 4px;font:inherit;color:var(--ink);cursor:pointer;min-width:0}
.vp button b{display:block;font-size:22px}.vp button span{display:block;font-size:11.5px;color:var(--mut);font-weight:600;line-height:1.25}
.vp button.on{background:var(--navy);border-color:var(--navy);color:#fff}.vp button.on span{color:#C9D3E3}.vp button:focus-visible{outline:3px solid var(--azul)}
.vl{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:12px}
.vq{border:1px solid var(--line);border-radius:14px;padding:14px;min-width:0}.vq[hidden]{display:none}
.vq .n{display:flex;gap:10px;align-items:center}.vq .av{width:38px;height:38px;border-radius:50%;background:var(--c);color:#fff;display:grid;place-items:center;font-weight:800;flex:none}
.vq .n div:nth-child(2){min-width:0;flex:1}.vq .n b{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.vq small{color:var(--mut);font-size:12.5px}
.vs{display:flex;margin:14px 0 10px}.vs i{flex:1;height:8px;background:#E9EDF4;margin-right:3px}.vs i:first-child{border-radius:99px 0 0 99px}.vs i:last-child{border-radius:0 99px 99px 0;margin:0}.vs i.si{background:var(--verde)}
.vq p{margin:0;font-size:13.5px;line-height:1.45}.vq .pill{margin-top:8px;white-space:normal}
@media(max-width:860px){.vk{grid-template-columns:repeat(2,minmax(0,1fr))}.vp{grid-template-columns:repeat(3,minmax(0,1fr))}.vl,.vg{grid-template-columns:minmax(0,1fr)}}
</style>"""


def _via_tarjeta(k, v):
    from trabajador import vias
    color, (est, cl), pasos = VIA_INFO[k]
    filas = [("Visitas", v["visitas"]), ("De EE. UU.", v["usa"]), ("Leads", v["leads"]), ("Al carrito", v["carrito"]), ("Al pago", v["pago"]), ("Compras", v["compras"])]
    mx = max([n for _, n in filas] + [1])
    return (f"<article class='vc {'' if any(n for _, n in filas) else 'cero'}' style='--c:{color}'><header><i></i><h3>{_e(vias.NOMBRES[k])}</h3>"
            + (f"<span class='pill {cl}'>{_e(est)}</span>" if est else "") + "</header>"
            + ("" if any(n for _, n in filas) else "<p class='sub' style='margin:0'>Sin movimiento en estos días.</p>")
            + "".join(f"<div class='f'><span>{t}</span><u><i style='width:{max(4, 100 * n / mx) if n else 0:.0f}%'></i></u><b>{n}</b></div>" for t, n in filas if any(m for _, m in filas))
            + (f"<p style='margin:8px 0 0;font-weight:800;color:var(--verde)'>${v['ingresos']:,.2f} vendidos</p>" if v["ingresos"] else "")
            + (f"<ol>{''.join(f'<li>{_e(p)}</li>' for p in pasos)}</ol>" if pasos else "") + "</article>")


def _perfil(p):
    """La página del link del perfil: las que vieron un video y no comentaron. Sus visitas ya están contadas en su vía."""
    p = {"visitas": 0, "usa": 0, "carrito": 0, "pago": 0, **(p or {})}
    filas = [("Entraron", p["visitas"]), ("De EE. UU.", p["usa"]), ("Al carrito", p["carrito"]), ("Al pago", p["pago"])]
    mx = max(1, p["visitas"])
    return (f"<article class='vc {'' if p['visitas'] else 'cero'}' style='--c:#DE7176'><header><i></i><h3>Link del perfil: tus videos</h3></header>"
            + ("".join(f"<div class='f'><span>{t}</span><u><i style='width:{min(100, max(4, 100 * n / mx)) if n else 0:.0f}%'></i></u><b>{n}</b></div>" for t, n in filas)
               if p["visitas"] else "<p class='sub' style='margin:0'>Todavía nadie ha entrado por aquí.</p>")
            + "<ol><li>Vio el video y no comentó</li><li>Toca el link del perfil</li><li>Ve primero el producto del video más nuevo</li></ol>"
            "<p class='sub' style='margin:8px 0 0'>Ya están contadas dentro de Instagram o Facebook.</p></article>")


def _persona(p):
    """Una persona y hasta dónde llegó, en palabras."""
    from zoneinfo import ZoneInfo
    from trabajador import vias
    c, k = p["camino"], {"instagram": "emma_ig", "facebook": "emma_fb"}.get(p.get("red"), "nada")
    paso, veces = c["paso"], f"{c['visitas']} {'vez' if c['visitas'] == 1 else 'veces'}"
    txt = {0: "Está conversando con Emma. Todavía no tiene link.", 1: "No ha entrado a la tienda.",
           2: f"Ha entrado {veces} y no ha agregado nada al carrito.", 3: "No siguió al pago.",
           4: "No terminó la compra.", 5: f"Gastó ${c['ingresos']:,.2f}."}[paso]
    if c["sin_rastro"]:
        txt = "Recibió el link antes de tener marca: no se puede saber qué hizo en la tienda."
    if p.get("fallo"):
        txt = "Pidió el link y no le llegó. Escríbele tú."
    nom = p.get("nombre") or "Sin nombre"
    chip = ("<span class='pill mal'>espera tu respuesta</span>" if p.get("estado") == "espera tu respuesta" else
            "<span class='pill ok'>lista para comprar</span>" if p.get("estado") == "lista para comprar" and paso < 5 else "")
    return (f"<article class='vq' data-p='{paso}' style='--c:{VIA_INFO[k][0]}'><div class='n'><div class='av'>{_e(nom[:1].upper())}</div><div><b>{_e(nom)}</b>"
            f"<small>{_e(vias.NOMBRES[k])}</small></div><small>{dt.datetime.fromtimestamp(float(p.get('ultima') or 0), ZoneInfo(CO)):%d/%m}</small></div>"
            f"<div class='vs' role='img' aria-label='Paso {paso + 1} de 6: {vias.PASOS[paso]}'>" + "".join(f"<i class='{'si' if n <= paso else ''}'></i>" for n in range(6)) + "</div>"
            f"<p><b>{vias.PASOS[paso]}.</b> {txt}</p><small>{_e(p.get('producto') or 'Sin producto todavía')}</small>{TEMA_ES.get(p.get('tema'), '')}{'<br>' + chip if chip else ''}</article>")


def _tipos(ps, marcas):
    """Qué tipo de persona llega, qué ve primero y cuántas compran."""
    from trabajador import vias
    ts = vias.tipos(ps, marcas)
    out = ["<section class='card' style='margin-bottom:16px'><div class='cab'><div><h2>Qué tipo de persona llega</h2><p class='sub'>Emma le dice a la página qué frena a cada una, "
           f"y eso es lo primero que ve.</p></div></div><p style='font-weight:700;margin:0 0 14px'>➡️ {_e(vias.que_frena(ts))}</p><div class='vg' style='margin:0'>"]
    for t in vias.TIPOS + ([""] if "" in ts else []):
        color, ico, ve = TIPO_INFO[t]
        x = ts.get(t) or {"personas": 0, "entraron": 0, "carrito": 0, "pago": 0, "compraron": 0, "ingresos": 0, "productos": {}}
        n = x["personas"]
        pr = sorted(x["productos"].items(), key=lambda kv: -kv[1])[:2]
        out.append(f"<article class='vc {'' if n else 'cero'}' style='--c:{color}'><header><span style='font-size:20px' aria-hidden='true'>{ico}</span><h3>{_e(vias.TIPO_ES[t])}</h3><b style='font-size:22px'>{n}</b></header>"
                   + ("".join(f"<div class='f'><span>{a}</span><u><i style='width:{max(4, 100 * m / n) if m else 0:.0f}%'></i></u><b>{m}</b></div>"
                              for a, m in (("Entraron", x["entraron"]), ("Al carrito", x["carrito"]), ("Al pago", x["pago"]), ("Compraron", x["compraron"])))
                      if n else "<p class='sub' style='margin:0'>Todavía ninguna.</p>")
                   + (f"<p style='margin:8px 0 0;font-size:12.5px'>Más por: <b>{_e(' · '.join(f'{a} ({m})' for a, m in pr))}</b></p>" if pr else "")
                   + f"<ol><li>Ve primero: {_e(ve)}</li></ol></article>")
    out.append("</div><p class='sub' style='margin:14px 0 0'>Las que no hablan con Emma ven lo que más suele preguntar la gente de su vía. "
               + " · ".join(f"<b>{_e(a)}</b>: {_e(b)}" for a, b in POR_VIA) + "</p></section>")
    return "".join(out)


def _dudas(t, titulos):
    """Qué botón de duda tocan en la página del producto y cuántas siguen al carrito."""
    from trabajador import vias
    ini = ("<section class='card' style='margin-bottom:16px'><div class='cab'><div><h2>Qué duda tocan en la tienda</h2>"
           "<p class='sub'>Los botones debajo del precio. Últimos 30 días, sin importar por dónde llegaron.</p></div></div>")
    if t is None:
        return ini + "<div class='aviso'>No pude leer los toques de la tienda en este momento.</div></section>"
    ds, vis = t.get("dudas") or {}, t.get("visitas") or 0
    nom = lambda h: (titulos.get(h) or h.replace("-", " ").capitalize())[:44]
    total = sum((ds.get(k) or {}).get("personas", 0) for k in vias.DUDAS)
    if total >= 10:
        k = max(vias.DUDAS, key=lambda k: (ds.get(k) or {}).get("personas", 0))
        dice = f"La duda que más tocan: {vias.DUDAS[k][1]} ({ds[k]['personas']} personas). Contéstala en los videos."
    else:
        dice = f"{vis} {'visita vio' if vis == 1 else 'visitas vieron'} un producto. Desde 10 toques te digo qué duda pesa más." if vis else "Todavía nadie ha pasado por aquí."
    out = [ini, f"<p style='font-weight:700;margin:0 0 14px'>➡️ {_e(dice)}</p><div class='vg' style='margin:0'>"]
    for (k, (ico, txt)), color in zip(vias.DUDAS.items(), ("#8A4FD0", "#3B6FD8", "#C07A00", "#1F9D55")):
        x = ds.get(k) or {"personas": 0, "carrito": 0, "productos": {}, "vias": {}}
        n = x["personas"]
        pr = list(x["productos"].items())[:2]
        out.append(f"<article class='vc {'' if n else 'cero'}' style='--c:{color}'><header><span style='font-size:20px' aria-hidden='true'>{ico}</span><h3>{_e(txt)}</h3><b style='font-size:22px'>{n}</b></header>"
                   + (f"<div class='f'><span>Al carrito</span><u><i style='width:{max(4, 100 * x['carrito'] / n) if x['carrito'] else 0:.0f}%'></i></u><b>{x['carrito']}</b></div>"
                      f"<p style='margin:8px 0 0;font-size:12.5px'>Más en: <b>{_e(' · '.join(f'{nom(h)} ({m})' for h, m in pr))}</b></p>"
                      f"<p style='margin:4px 0 0;font-size:12.5px'>Llegaron por: {_e(' · '.join(f'{vias.NOMBRES.get(v, v)} {m}' for v, m in list(x['vias'].items())[:3]))}</p>"
                      if n else "<p class='sub' style='margin:0'>Todavía ninguna.</p>") + "</article>")
    out.append("</div>")
    if t.get("midieron"):
        out.append(f"<p class='sub' style='margin:14px 0 0'>📐 {t['midieron']} {'persona escribió' if t['midieron'] == 1 else 'personas escribieron'} cuánto mide su espacio.</p>")
    if t.get("giraron"):
        out.append(f"<p class='sub' style='margin:14px 0 0'>🧊 {t['giraron']} {'persona abrió' if t['giraron'] == 1 else 'personas abrieron'} el producto en 3D.</p>")
    vd = list((t.get("videos") or {}).items())[:5]
    if vd:
        out.append("<p class='sub' style='margin:14px 0 0'>🎬 Desde la página de los videos abrieron: <b>" + _e(" · ".join(f"{nom(h)} ({m})" for h, m in vd)) + "</b></p>")
    return "".join(out) + "</section>"


def _vias(d):
    from zoneinfo import ZoneInfo
    from trabajador import vias
    todo = d.get("vias") or {}
    if not todo:
        return "<section class='card'><p class='vacio-g'>La primera medición sale en las próximas 3 horas.</p></section>"
    dias = sorted(todo)
    out = [VIAS_CSS, "<section style='position:relative'>"]
    out += [f"<input class='vtab' type='radio' name='vt' id='v{n}' {'checked' if n == dias[0] else ''}>" for n in dias]
    out.append("<div class='vtabs'>" + "".join(f"<label for='v{n}'>Últimos {n} días</label>" for n in dias) + "</div>")
    for n in dias:
        x = todo[n]
        vs = {k: {**vias.CERO, **((x.get("vias") or {}).get(k) or {})} for k in VIA_INFO}
        t = {k: sum(v[k] for v in vs.values()) for k in vias.CERO}
        ver = sorted(VIA_INFO, key=lambda k: (k == "nada", -vs[k]["compras"], -vs[k]["leads"], -vs[k]["visitas"]))
        ver = [k for k in ver if k not in ("tiktok", "otra", "nada") or any(vs[k].values())]
        out.append(f"<div class='vpan p{n}'><div class='vdice'>{_e(vias.conclusion(x, n))}</div>"
                   + (f"<div class='aviso'>{_i('alerta')}No pude leer: {_e(', '.join(x['faltan']))}.</div>" if x.get("faltan") else "")
                   + f"<div class='vk'><div><b>{t['visitas']}</b><span>visitas</span></div><div><b>{t['usa']}</b><span>de Estados Unidos</span></div>"
                   f"<div><b>{t['leads']}</b><span>leads</span></div><div><b>{t['compras']}</b><span>compras · ${t['ingresos']:,.2f}</span></div></div>"
                   f"<div class='vg'>{_perfil(x.get('perfil'))}{''.join(_via_tarjeta(k, vs[k]) for k in ver)}</div></div>")
    x = todo[dias[-1]]
    out.append("</section>" + _dudas(d.get("toques"), d.get("titulos") or {}) + (_tipos(d["personas"], x.get("marcas")) if d.get("personas") is not None else ""))
    out.append(f"<section class='card'><div class='cab'><div><h2>Qué pasó con cada persona</h2><p class='sub'>Las que le escribieron a Emma. "
               f"Su paso en la tienda se actualiza cada 3 horas (última: {x['medido'].astimezone(ZoneInfo(CO)):%d/%m %I:%M %p}).</p></div></div>")
    if d.get("personas") is None:
        out.append("<div class='aviso'>No pude leer los leads de Emma en este momento.</div>")
    ps = [{**p, "camino": vias.camino(p, x.get("marcas"))} for p in d.get("personas") or [] if not p.get("prueba")]
    if any(f.startswith("el camino") for f in x.get("faltan") or []):
        out.append(f"<div class='aviso'>{_i('alerta')}No pude leer qué hicieron en la tienda: los pasos de abajo pueden estar atrasados.</div>")
    if ps:
        cuenta = [sum(1 for p in ps if p["camino"]["paso"] == k) for k in range(6)]
        out.append("<p class='sub'>Cuántas se quedaron en cada paso. Toca uno para ver quiénes son.</p><div class='vp'>"
                   + "".join(f"<button type='button' data-f='{k}' aria-pressed='false'><b>{cuenta[k]}</b><span>{vias.PASOS[k]}</span></button>" for k in range(6))
                   + f"</div><div class='vl'>{''.join(_persona(p) for p in ps[:100])}</div>"
                   "<script>(function(){var f='',b=document.querySelectorAll('.vp button');b.forEach(function(x){x.onclick=function(){f=f===x.dataset.f?'':x.dataset.f;"
                   "b.forEach(function(y){var o=y.dataset.f===f;y.classList.toggle('on',o);y.setAttribute('aria-pressed',o)});"
                   "document.querySelectorAll('.vq').forEach(function(q){q.hidden=f!==''&&q.dataset.p!==f})}})})();</script>")
    elif d.get("personas") is not None:
        out.append("<p class='vacio-g'>Todavía nadie le ha escrito a Emma. Cuando alguien comente LINK, aparece aquí con su camino.</p>")
    co = (x.get("correos") or {}).get("lista") or []
    out.append("</section><section class='card' style='margin-top:16px'><div class='cab'><div><h2>Las que dejaron el correo</h2>"
               f"<p class='sub'>Últimos {dias[-1]} días. Toca una para verla en Shopify.</p></div></div>")
    out.append("<div class='vl'>" + "".join(
        f"<a class='vq' style='--c:{VIA_INFO[c['via']][0]}' href='https://admin.shopify.com/store/c4pttu-n2/customers/{_e(c['id'])}' target='_blank' rel='noopener'>"
        f"<div class='n'><div class='av'>@</div><div><b>Dejó su correo el {dt.datetime.fromtimestamp(c['fecha'], ZoneInfo(CO)):%d/%m}</b>"
        f"<small>Llegó por: {_e(vias.NOMBRES[c['via']])}</small></div></div><p style='margin-top:10px'>"
        + (f"<b>Compró.</b> {c['compras']} pedido{'' if c['compras'] == 1 else 's'} · ${c['gastado']:,.2f}" if c["compras"] else "Todavía no ha comprado.")
        + "</p></a>" for c in sorted(co, key=lambda c: -c["fecha"])[:60]) + "</div>" if co else "<p class='vacio-g'>Todavía nadie.</p>")
    out.append("</section><p style='margin-top:14px;font-size:13px;color:var(--mut)'>Cada compra se le cuenta a la última vía por la que entró la clienta. \"Sin rastro\" es quien llega sin que "
               "el navegador diga de dónde viene. Los leads son las personas que le escribieron a Emma o dejaron su correo.</p>")
    return "".join(out)


def pagina(d, base="", t="inicio", c=None):
    t = t if t in {k for k, _, _ in SECCIONES} else "inicio"
    if t == "mensajes":
        cuerpo = _mensajes(d, base, c)
    elif t == "nuestros":
        cuerpo = _nuestros(d, base)
    elif t == "vias":
        cuerpo = _vias(d)
    else:
        cuerpo = {"inicio": _inicio, "calendario": _calendario, "productos": _productos, "videos": _videos}[t](d)
    return _cabecera(d, base, t) + cuerpo + _pie(d, base, t)
