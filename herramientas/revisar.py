"""Panel de Hogariva (página Revisar), diseño profesional (Luis, 11-dic).

Pestañas: Inicio (tablero con números y gráficas), Manual y Automático (por aprobar), Videos listos, En la tienda
(precios reales verificados por país y oferta + ventas de cada producto), No pasaron y Rechazados. Buscador sobre
todo. Cada tarjeta abre el análisis completo ("Ver análisis"). Hecho para celular y PC. Solo muestra datos; aprobar y
rechazar es el enlace de decisión con confirmación."""
import datetime as dt
import html
import json


class _Num:
    """Formato de precios igual que radar.num (la imagen de herramientas no trae el motor completo)."""
    @staticmethod
    def num(n, moneda):
        t = f"{n:,.0f}".replace(",", ".") if moneda not in ("USD", "EUR", "PEN") else f"{n:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        pre = {"PEN": "S/ "}.get(moneda, "$" if moneda in ("COP", "MXN", "CLP", "ARS", "USD") else "")
        return pre + t + (" €" if moneda == "EUR" else "")


def _e(x):
    return html.escape(str(x if x is not None else ""))


def cop(n):
    try:
        return "$" + f"{float(n):,.0f}".replace(",", ".")
    except (TypeError, ValueError):
        return "—"


def _det(f):
    try:
        return json.loads(f.get("detalle") or "{}")
    except (ValueError, TypeError):
        return {}


def origen(f, d):
    o = d.get("origen")
    if o in ("manual", "automatico"):
        return o
    m = str(f.get("motivo_ia") or "")
    return "automatico" if "búsqueda nueva" in m.lower() else "manual"


# ---------- íconos de línea (sin emojis en la interfaz) ----------
_IC = {
    "inicio": '<path d="M3.5 11L12 4l8.5 7"/><path d="M5.5 9.5V20h13V9.5"/>',
    "semana": '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M8 3v4M16 3v4M4 10h16"/>',
    "manual": '<path d="M8 13V5.5a1.5 1.5 0 013 0V11"/><path d="M11 10.5V4a1.5 1.5 0 013 0v6.5"/><path d="M14 10.5V6a1.5 1.5 0 013 0v7c0 4-2.5 7-6.5 7-2.5 0-4-1-5.5-3l-2.3-3.4a1.5 1.5 0 012.3-1.9L8 13"/>',
    "automatico": '<rect x="4" y="7" width="16" height="12" rx="3"/><path d="M12 3v4M9 12h.01M15 12h.01M9.5 15.5h5"/>',
    "videos": '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M10 9.5v5l4.5-2.5z"/>',
    "avisos": '<path d="M6 9a6 6 0 0112 0c0 6 2.5 7.5 2.5 7.5h-17S6 15 6 9z"/><path d="M10 20a2 2 0 004 0"/>',
    "publicados": '<path d="M4 8h16l-1.3 11a2 2 0 01-2 1.8H7.3a2 2 0 01-2-1.8z"/><path d="M9 8V6.5a3 3 0 016 0V8"/>',
    "nopaso": '<circle cx="12" cy="12" r="8.5"/><path d="M6 6l12 12"/>',
    "rechazados": '<path d="M6 6l12 12M18 6L6 18"/>',
    "buscar": '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
    "video": '<path d="M15 10l5-3v10l-5-3"/><rect x="3" y="6" width="12" height="12" rx="2.5"/>',
    "caja": '<path d="M3.5 7.5L12 3.5l8.5 4v9L12 20.5l-8.5-4z"/><path d="M3.5 7.5L12 11.5l8.5-4M12 11.5v9"/>',
    "tienda": '<path d="M14 4h6v6"/><path d="M20 4l-9 9"/><path d="M18 14v5a1 1 0 01-1 1H5a1 1 0 01-1-1V7a1 1 0 011-1h5"/>',
    "ok": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "alerta": '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17h.01"/>',
    "mandar": '<path d="M21 3L10 14"/><path d="M21 3l-7 18-4-7-7-4z"/>',
    "pedidos": '<path d="M3 7h13v10H3z"/><path d="M16 10h3.5l1.5 2.5V17h-5"/><circle cx="7" cy="18" r="1.6"/><circle cx="17.5" cy="18" r="1.6"/>',
    "bajar": '<path d="M12 4v11M7 10.5l5 5 5-5"/><path d="M5 20h14"/>',
}


def ic(nombre, t=18):
    return (f'<svg class="i" viewBox="0 0 24 24" width="{t}" height="{t}" fill="none" stroke="currentColor" stroke-width="1.7" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{_IC.get(nombre, "")}</svg>')


def _pasos(d):
    """El análisis completo de la validación, paso por paso (lo que antes solo se veía en Telegram)."""
    ps = d.get("pasos") or []
    if not ps:
        return ""
    li = "".join(f'<li class="{"s" if p.get("ok") is True else "n" if p.get("ok") is False else "q"}">{_e(p.get("t"))}</li>'
                 for p in ps if isinstance(p, dict))
    return f'<details class="an"><summary>Ver análisis completo ({len(ps)} pasos)</summary><ol>{li}</ol></details>'


def _links(f):
    out = []
    if f.get("video"):
        out.append(f'<a class="lk" href="{_e(f["video"])}" target="_blank">{ic("video", 15)} Video</a>')
    if f.get("proveedor_link"):
        out.append(f'<a class="lk" href="{_e(f["proveedor_link"])}" target="_blank">{ic("caja", 15)} Proveedor</a>')
    return "".join(out)


def _tabla_ofertas(d):
    filas = ""
    try:
        for o in d.get("ofertas") or []:
            m = o["moneda"]
            celdas = "".join(f"<td>{_e(_Num.num(o[k]['precio'], m))}<small>ganas {_e(_Num.num(o[k]['ganas'], m))}</small></td>"
                             for k in ("lleva1", "lleva2", "bienvenida", "lleva3"))
            filas += (f"<tr><th>{_e(o['pais'])}<small>envío {_e(o['envio_usd'])} USD · {_e(o['dias'])} días</small></th>{celdas}</tr>")
    except Exception:
        return ""
    return (f'<div class="tw"><table><thead><tr><th>País</th><th>Lleva 1</th><th>Lleva 2</th><th>Bienvenida −8%</th><th>Lleva 3</th>'
            f"</tr></thead><tbody>{filas}</tbody></table></div>") if filas else ""


def tarjeta(f, decidir=None):
    """Tarjeta por aprobar: foto, datos clave, alertas, presupuesto por país y oferta, análisis y botones."""
    d = _det(f)
    foto = f.get("foto_producto") or f.get("imagen") or ""
    pq = d.get("paquete_venta") or {}
    c = pq.get("conteo") or {}
    chips, alertas = [], []
    if d.get("carril") == "flexible":
        chips.append('<span class="bd b">Carril flexible (prueba)</span>')
    elif d.get("carril") == "estricto":
        chips.append('<span class="bd g">Carril estricto</span>')
    if f.get("puntaje"):
        chips.append(f'<span class="chip">Puntaje <b>{_e(f.get("puntaje"))}</b>/100</span>')
    precio = d.get("precio_todos_cop") or f.get("precio_cop")
    if precio:
        chips.append(f'<span class="chip">Tienda <b>{cop(precio)}</b> COP</span>')
    if c.get("total"):
        chips.append(f'<span class="chip">{_e(c.get("intencion"))}% de {_e(c["total"])} comentarios quieren comprar</span>')
        if int(c.get("total") or 0) < 20:
            alertas.append(f"Solo {c.get('total')} comentarios: dato poco confiable")
    if isinstance(pq.get("intencion_icp_porcentaje"), (int, float)):
        chips.append(f'<span class="chip">{pq["intencion_icp_porcentaje"]}% mujeres 30+</span>')
    if d.get("proveedor_por_confirmar"):
        alertas.insert(0, "PROVEEDOR POR CONFIRMAR: compara la foto del proveedor con el video antes de aprobar")
    if d.get("instagram_sin_verificar"):
        alertas.insert(0, "INSTAGRAM SIN VERIFICAR: revisa tú que no esté en Instagram antes de aprobar")
    al = "".join(f'<p class="al">{ic("alerta", 15)} {_e(a)}</p>' for a in alertas)
    botones = ""
    if decidir and f.get("id"):
        u = f"{decidir}?id={_e(f['id'])}"
        botones = (f'<div class="bs"><a class="b si" href="{u}&a=aprobar&v=0">{ic("ok", 16)} Aprobar y publicar</a>'
                   + "".join(f'<a class="b no" href="{u}&a=rechazar&m={m.replace(" ", "+")}">{m.capitalize()}</a>'
                             for m in ("precio alto", "fuera del nicho", "video malo", "no me convence")) + "</div>")
    return f"""<article class="card">
<div class="top">{f'<img src="{_e(foto)}" loading="lazy" alt="">' if foto else '<div class="ph"></div>'}<div class="tx">
<h3><span class="n">Nº {_e(f.get('id'))}</span> {_e(f.get('producto'))}</h3>
<div class="chips">{"".join(chips)}</div><div class="lks">{_links(f)}</div></div></div>
{al}{_tabla_ofertas(d)}{_pasos(d)}{botones}</article>"""


def videos_listos(medios_dir, maximo=20, ids=None):
    """Videos ya editados (carpeta con reel.mp4 + manifiesto.json + textos.json), los más nuevos primero.
    16-dic (Luis): con ids (video_id de bm.semana_videos) solo salen los del sistema de la semana; la carpeta termina
    en los últimos 6 dígitos del video de TikTok (cadena_video.slug). Las carpetas viejas no se borran."""
    from pathlib import Path
    out = []
    fin = None if ids is None else {"-" + str(i)[-6:] for i in ids if i}
    raiz = Path(medios_dir)
    if not raiz.is_dir():
        return out
    for c in raiz.iterdir():
        r, m, t = c / "reel.mp4", c / "manifiesto.json", c / "textos.json"
        if not (c.is_dir() and r.exists() and m.exists() and t.exists()):
            continue
        if fin is not None and not any(c.name.endswith(f) for f in fin):
            continue
        try:
            out.append({"carpeta": c.name, "fecha": r.stat().st_mtime, "m": json.loads(m.read_text(encoding="utf-8")),
                        "t": json.loads(t.read_text(encoding="utf-8"))})
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda x: -x["fecha"])[:maximo]


def tarjeta_video(x):
    import time
    m, t = x["m"], x["t"]
    e = m.get("edicion") or {}
    url = f"/medios/{x['carpeta']}/reel.mp4"
    caption = "\n".join(p for p in (str(t.get("descripcion") or ""), str(t.get("cta") or ""), " ".join(t.get("hashtags") or [])) if p)
    dm = str(t.get("dm") or "")
    avisos = "".join(f'<p class="al">{ic("alerta", 15)} {_e(a)}</p>' for a in (m.get("avisos") or [])[:4])
    k = _e(x["carpeta"])
    return f"""<article class="card vid">
<h3>{_e(m.get("producto") or x["carpeta"])}</h3>
<div class="chips"><span class="chip">{time.strftime("%d/%m %H:%M", time.localtime(x["fecha"] - 5 * 3600))}</span>
<span class="chip">Palabra <b>{_e(e.get("palabra") or "")}</b></span><span class="chip">{_e(", ".join(e.get("paises") or []))}</span>
{f'<span class="chip">Bienvenida −{_e(e.get("descuento"))}%</span>' if e.get("descuento") else ""}</div>
<video src="{_e(url)}" controls preload="metadata" playsinline></video>
<div class="bs"><a class="b si" href="{_e(url)}" download="{k}.mp4">{ic("bajar", 16)} Descargar video</a></div>
<label>Caption</label><textarea id="c-{k}" readonly>{_e(caption)}</textarea>
<div class="bs"><a class="b no" href="#" onclick="copiar('c-{k}',this);return false">Copiar caption</a></div>
<label>DM (comentan "{_e(e.get("palabra") or "")}" y reciben esto)</label><textarea id="d-{k}" readonly>{_e(dm)}</textarea>
<div class="bs"><a class="b no" href="#" onclick="copiar('d-{k}',this);return false">Copiar DM</a></div>
{avisos}</article>"""


# ---------- En la tienda: precios verificados + ventas ----------
def _hace(fecha):
    try:
        t = dt.datetime.fromisoformat(str(fecha).replace("Z", "+00:00"))
        h = (dt.datetime.now(t.tzinfo) - t).total_seconds() / 3600
        return "hace menos de 1 hora" if h < 1 else f"hace {int(h)} h" if h < 48 else f"hace {int(h // 24)} días"
    except (ValueError, TypeError):
        return ""


def embudo_html(t):
    """16-dic (Luis): cuánta gente entró a este producto, cuántas lo pusieron en el carrito, llegaron a pagar y compraron
    (últimos 30 días), y los carritos abandonados. Datos de Shopify; se actualizan cada 3 horas."""
    if isinstance(t, str):
        t = json.loads(t or "{}")
    if not t:
        return '<p class="mu sm">Visitas y carritos: aparecen en la próxima revisión (cada 3 horas).</p>'
    v = int(t.get("visitas") or 0)
    pasos = (("visitas", "entraron al producto"), ("carrito", "lo pusieron en el carrito"), ("pago", "llegaron a pagar"),
             ("compras", "compraron"), ("abandonados", "carritos abandonados"))
    celdas = "".join(f'<div><b>{int(t.get(k) or 0)}</b><span>{txt}</span></div>' for k, txt in pasos)
    conv = f'{round(100 * int(t.get("compras") or 0) / v, 1)} %'.replace(".", ",") if v else "—"
    nota = f'<p class="al">{ic("alerta", 15)} {_e(t["nota"])}</p>' if t.get("nota") else ""
    return (f'<h5>Visitas y carritos · últimos 30 días</h5><div class="vt">{celdas}</div>'
            f'<p class="mu sm">Conversión: {conv} de las visitas compraron. Cuenta a quien entró directo a este producto '
            f'(los reels llevan aquí).</p>{nota}')


def tarjeta_tienda(p, v=None):
    """Un producto activo en la tienda: precios reales, ganancia verificada por país y oferta, stock y ventas."""
    v = v or {}
    vt = p.get("ventas") or {}
    if isinstance(vt, str):
        vt = json.loads(vt or "{}")
    pr = p.get("precios") or {}
    if isinstance(pr, str):
        pr = json.loads(pr or "{}")
    ps = p.get("paises") or []
    if isinstance(ps, str):
        ps = json.loads(ps or "[]")
    st = p.get("stock") or ""
    u = p.get("unidades")
    try:
        u = int(u) if u not in (None, "") else None
    except (TypeError, ValueError):
        u = None
    estado = ('<span class="bd r">Agotado: sin proveedor</span>' if st == "agotado" else
              '<span class="bd a">Parte agotada</span>' if st == "parcial" else
              (f'<span class="bd {"a" if u < 50 else "g"}">Proveedor: {u:,} unidades</span>'.replace(",", ".") if u is not None
               else '<span class="bd g">Con stock</span>') if st.startswith("ok") else "")
    if "proveedor nuevo" in st:
        estado += '<span class="bd b">Proveedor cambiado hoy</span>'
    if p.get("proveedor_link"):
        estado += f'<a class="bd b" href="{_e(p["proveedor_link"])}" target="_blank" rel="noopener">Ver proveedor</a>'
    if p.get("accion") == "subir":
        estado += '<span class="bd a">Precio subido hoy</span>'
    elif p.get("accion") == "sugerir_bajar":
        estado += '<span class="bd b">Podría bajar de precio</span>'
    filas = ""
    for x in ps:
        def g(k):
            n = x.get(k)
            if n is None:
                return '<td class="mu">—</td>'
            return f'<td class="{"ok" if n >= 48500 else "bad"}">{cop(n)}</td>'
        loc = (_Num.num(x["lleva1_local"], x["moneda"]) if x.get("lleva1_local") else "—")
        loc2 = (_Num.num(x["lleva2_local"], x["moneda"]) if x.get("lleva2_local") else "—")
        loc3 = (_Num.num(x["lleva3_local"], x["moneda"]) if x.get("lleva3_local") else "—")
        nv = (vt.get("paises") or {}).get(x.get("cc"), 0)
        filas += (f'<tr><th>{_e(x.get("pais"))}</th><td>{_e(loc)}<small>Lleva 2: {_e(loc2)} · Lleva 3: {_e(loc3)}</small></td>'
                  f'<td>{_e(x["envio_usd"]) + " USD" if x.get("envio_usd") is not None else "sin envío hoy"}</td>{g("gana1")}{g("gana2")}{g("gana3")}'
                  f'<td>{"<b>" + str(nv) + "</b>" if nv else "<span class=mu>0</span>"}</td></tr>')
    tabla = (f'<div class="tw"><table><thead><tr><th>País</th><th>Precio que ve la clienta</th><th>Envío</th>'
             f'<th>Ganas Lleva 1</th><th>Ganas Lleva 2</th><th>Ganas Lleva 3</th><th>Ventas</th></tr></thead><tbody>{filas}</tbody></table></div>') if filas else ""
    ofs = vt.get("ofertas") or {}
    tot_of = sum(int(o.get("n") or 0) for o in ofs.values())
    mejor = max(ofs, key=lambda k: ofs[k].get("n") or 0) if tot_of else None
    of_html = ""
    for k, precio in (("Lleva 1", pr.get("lleva1")), ("Lleva 2", pr.get("lleva2")), ("Lleva 3", pr.get("lleva3"))):
        o = ofs.get(k) or {}
        n = int(o.get("n") or 0)
        pct = round(100 * n / tot_of) if tot_of else 0
        of_html += (f'<div class="of{" best" if k == mejor else ""}"><div class="oh"><span>{k}</span>'
                    f'{"<em>Más vendida</em>" if k == mejor else ""}</div><b>{cop(precio)}</b>'
                    f'<div class="bar"><i style="width:{pct}%"></i></div><small>{n} vendidas · {pct}%'
                    f'{" · " + cop(o.get("cop")) if o.get("cop") else ""}</small></div>')
    ofertas = f'<h5>Ofertas y cuál vende más</h5><div class="ofs">{of_html}</div>' 
    embudo = embudo_html(p.get("trafico"))
    nota = f'<p class="al">{ic("alerta", 15)} {_e(p["nota"])}</p>' if p.get("nota") else ""
    n_ped = int(vt.get("pedidos") or v.get("ventas") or 0)
    ventas = (f'<div class="vt"><div><b>{n_ped}</b><span>pedidos</span></div>'
              f'<div><b>{int(vt.get("unidades") or 0)}</b><span>unidades vendidas</span></div>'
              f'<div><b>{cop(vt.get("cop") or v.get("ingresos") or 0)}</b><span>vendido</span></div>'
              f'<div><b>{cop(v.get("ganancia")) if v.get("ganancia") is not None else "—"}</b><span>ganancia real</span></div></div>')
    url = f"https://hogariva.shop/products/{p.get('handle')}" if p.get("handle") else ""
    return f"""<article class="card">
<div class="top">{f'<img src="{_e(p.get("imagen"))}" loading="lazy" alt="">' if p.get("imagen") else '<div class="ph"></div>'}<div class="tx">
<h3>{_e(p.get("titulo"))}</h3><div class="chips">{estado}<span class="chip">{_e(p.get("proveedor"))}
{(" · costo " + _e(p.get("costo_usd")) + " USD") if p.get("costo_usd") else ""}</span></div>
<div class="lks">{f'<a class="lk" href="{_e(url)}" target="_blank">{ic("tienda", 15)} Ver en la tienda</a>' if url else ""}</div></div></div>
{ventas}{embudo}{nota}{ofertas}<h5>Presupuesto verificado por país</h5>{tabla}<p class="mu sm">Verificado con el costo y envío de hoy del proveedor · {_e(_hace(p.get("revisado")))}</p></article>"""


# ---------- Tablero ----------
def _dia(f):
    return str(f.get("createdAt") or f.get("fecha") or "")[:10]


def _resumen_semana(est):
    """Inicio: cómo va la semana (productos elegidos y videos certificados de cada uno)."""
    est = est or {}
    if est.get("error"):
        return f'<p class="mu">{_e(est["error"])}</p>'
    filas = ""
    for p in est.get("elegidos") or []:
        vs = p.get("videos") or {}
        libres = sum(n for k, n in vs.items() if k.endswith("/libre"))
        publicados = sum(n for k, n in vs.items() if k.startswith("publicado/"))
        cls = "g" if libres >= 6 else "a"
        filas += (f'<div class="hb"><span>{_e(p.get("producto"))}</span><div><i style="width:{min(100, round(100 * libres / 6))}%">'
                  f'</i></div><b>{libres}</b></div><p class="mu sm" style="margin:-4px 0 10px">'
                  f'<span class="bd {cls}">{libres} de 6 videos certificados</span> · {publicados} publicado(s)</p>')
    return filas or '<p class="mu">Todavía no hay productos elegidos esta semana.</p>'


def tablero(grupos, filas, tienda, ventas, extra):
    """16-dic (Luis): Inicio solo con lo del sistema nuevo: tienda, ventas, la semana y lo que necesita atención."""
    extra = extra or {}
    vs = list((ventas or {}).values())
    n_v = sum(int(x.get("ventas") or 0) for x in vs)
    ing = sum(float(x.get("ingresos") or 0) for x in vs)
    gan = sum(float(x.get("ganancia") or 0) for x in vs if x.get("ganancia") is not None)
    kpis = [("En la tienda", str(len(tienda or [])), "publicados"), ("Ventas", str(n_v), "pedidos"),
            ("Vendido", cop(ing), "pedidos"), ("Ganancia real", cop(gan), "pedidos")]
    k_html = "".join(f'<a class="kpi" href="?v={v}"><span>{t}</span><b>{_e(n)}</b></a>' for t, n, v in kpis)
    aten = []
    av7 = [a for a in extra.get("avisos") or [] if _reciente(a.get("creada"), 7)]
    if av7:
        aten.append(f'<a href="?v=avisos">{len(av7)} aviso(s) de stock, proveedor o precio en los últimos 7 días</a>')
    ag = [p for p in tienda or [] if p.get("stock") == "agotado"]
    if ag:
        aten.append(f'<a href="?v=publicados">{len(ag)} producto(s) agotados sin proveedor</a>')
    sinp = [p for p in tienda or [] if p.get("nota")]
    if sinp:
        aten.append(f'<a href="?v=publicados">{len(sinp)} producto(s) en la tienda con algo por revisar</a>')
    if grupos.get("videos"):
        aten.append(f'<a href="?v=videos">{len(grupos["videos"])} video(s) editados listos para publicar</a>')
    if extra.get("gasto_ia") is not None:
        NOMBRES_GASTO = {"semana_proponer": "Búsqueda de la semana", "validar_links": "Validar productos",
                         "verificar_precios": "Agente de precios y stock", "editar_video": "Edición de videos",
                         "semana_preparar": "Revisión de Instagram", "publicar_tienda": "Publicar en la tienda", "otro": "Otros"}
        det = "".join(f'<br><small>· {_e(NOMBRES_GASTO.get(o.get("origen"), o.get("origen")))}: '
                      f'{float(o.get("usd") or 0):.2f} USD ({int(o.get("llamadas") or 0)} usos)</small>'.replace(".", ",")
                      for o in (extra.get("gasto_origen") or [])[:5])
        hoy_g = (f' · hoy {extra["gasto_hoy"]:.2f}'.replace(".", ",")) if extra.get("gasto_hoy") is not None else ""
        ap = (f'<br><small>· Apify (revisión de Instagram): {extra["apify"]} de {extra.get("apify_tope") or 1500} resultados '
              f'este mes</small>') if extra.get("apify") is not None else ""
        aten.append(f'<span>Gasto de IA del mes: {extra["gasto_ia"]:.2f}'.replace(".", ",")
                    + f' USD de {extra.get("tope_ia", 4):.0f}{hoy_g}{det}{ap}</span>')
    top = sorted(vs, key=lambda x: -float(x.get("ingresos") or 0))[:5]
    top_html = "".join(f'<div class="hb"><span>{_e(x.get("titulo"))}</span><div><i style="width:'
                       f'{round(100 * float(x.get("ingresos") or 0) / max(1, float(top[0].get("ingresos") or 1)))}%"></i></div>'
                       f'<b>{int(x.get("ventas") or 0)}</b></div>' for x in top if x.get("ventas")) or \
        '<p class="mu">Todavía no hay ventas. Aquí vas a ver los productos que más venden.</p>'
    return f"""<section class="kpis">{k_html}</section>
<div class="g2"><article class="card"><h4>Esta semana</h4>{_resumen_semana(extra.get("semana"))}<a class="lk" href="?v=semana">Ver la semana completa</a></article>
<article class="card"><h4>Necesita tu atención</h4><div class="aten">{"".join(aten) or '<p class="mu">Todo al día</p>'}</div></article></div>
<article class="card"><h4>Lo que más vende</h4>{top_html}</article>"""


def pedidos(base, filas, aviso=""):
    """Pedidos de AliExpress: el número de AliExpress se pega aquí y la guía pasa sola a Shopify."""
    ok = f'<p class="okm">{ic("ok", 16)} {_e(aviso)}</p>' if aviso else ""
    if not filas:
        return ok + '<p class="vacio">Todavía no hay ventas de productos de AliExpress</p>'
    out = ""
    for p in filas:
        if p.get("despachado"):
            estado = f'<span class="bd g">En camino · guía {_e(p.get("guia"))}</span>'
            form = ""
        elif p.get("ae_pedido"):
            estado = f'<span class="bd a">Esperando guía de AliExpress</span><span class="chip">AliExpress {_e(p["ae_pedido"])}</span>'
            form = ""
        else:
            estado = '<span class="bd q">Falta hacer el pedido en AliExpress</span>'
            form = (f'<form class="pf" action="{base}accion" method="get"><input type="hidden" name="t" value="pedido">'
                    f'<input type="hidden" name="id" value="{_e(p.get("pedido_id"))}">'
                    '<input name="ae" inputmode="numeric" placeholder="Número de pedido de AliExpress" required>'
                    '<button class="b si">Guardar</button></form>')
        out += (f'<article class="card"><h3>Pedido {_e(p.get("pedido"))}</h3><div class="chips">{estado}</div>'
                f'<p class="mu sm">{_e(p.get("nota") or "")}</p>'
                f'<div class="lks"><a class="lk" target="_blank" href="https://admin.shopify.com/store/c4pttu-n2/orders/{_e(p.get("pedido_id"))}">'
                f'{ic("tienda", 15)} Ver en Shopify (dirección de la clienta)</a></div>{form}</article>')
    return ok + out


TAREAS_NOMBRE = {"validar_links": "Validar links", "descubrir": "Búsqueda automática (vieja)",
                 "semana_proponer": "Productos de la semana", "semana_preparar": "Preparar la semana", "semana_publicar": "Reel del día"}


ESTADO_PROD = {"preparando": ("q", "Revisando Instagram"), "validando": ("a", "Validando proveedor"), "listo": ("g", "Listo: reels en marcha"),
               "sin_proveedor": ("r", "Sin proveedor: elige otro")}


DIAS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")


def _fecha_bonita(f):
    try:
        d = dt.datetime.strptime(str(f)[:16], "%Y-%m-%d %H:%M")
    except Exception:
        return str(f or "")
    h = d.strftime("%I:%M %p").lstrip("0").replace("AM", "a. m.").replace("PM", "p. m.")
    return f"{DIAS[d.weekday()]} {d.day}", h


def _calendario(prog, colores):
    """Calendario visual: cada día con sus espacios (lo publicado y lo programado), con el color de cada producto."""
    prog = prog or {}
    if prog.get("error"):
        return f'<p class="mu">{_e(prog["error"])}</p>'
    items = [dict(x, hecho=True) for x in prog.get("publicados") or []] + [dict(x, hecho=False) for x in prog.get("programados") or []]
    dias = {}
    for x in items:
        dia, hora = _fecha_bonita(x.get("fecha"))
        dias.setdefault((str(x.get("fecha"))[:10], dia), []).append((hora, x))
    if not dias:
        return '<p class="mu">No hay videos en la cola todavía.</p>'
    html = ""
    for (fecha, dia), xs in sorted(dias.items()):
        cel = ""
        for hora, x in xs:
            col = colores.get(x.get("producto"), "#7A6F68")
            est = "✅ Publicado" if x["hecho"] and x.get("estado") == "publicado" else \
                "⏳ Preparando" if x["hecho"] else "Programado"
            cel += (f'<a class="sl{" hc" if x["hecho"] else ""}" style="border-left-color:{col}" href="{_e(x.get("video"))}" '
                    f'target="_blank"><b>{_e(hora)}</b><span>{_e(x.get("producto"))}</span><small>{est}</small></a>')
        html += f'<div class="dia"><h5>{_e(dia)}<small>{_e(fecha[5:])}</small></h5>{cel}</div>'
    return (f'<p class="mu sm">{int(prog.get("en_cola") or 0)} video(s) certificados en la cola · 11:30 a. m. y 5:30 p. m., '
            f'lunes a sábado · toca un espacio para ver el video</p><div class="cal">{html}</div>')


def _cuadro_producto(p, c, color):
    """Cuadro de un producto de la semana: datos, videos, encontrados en Instagram, calificación, ficha y proveedor."""
    det = p.get("detalle") or []
    a_publicar = [v for v in det if v.get("instagram") == "libre" and v.get("estado") == "pendiente"]
    publicados = [v for v in det if v.get("publicado")]
    en_ig = [v for v in det if v.get("instagram") in ("en_instagram", "dudoso")]
    link = (f'<a class="lk" href="{_e(p.get("link"))}" target="_blank">Ver en la tienda</a>' if p.get("link")
            else '<span class="mu">Aún no está en la tienda</span>')
    kp = "".join(f'<div><b>{n}</b><span>{t}</span></div>' for n, t in
                 ((len(a_publicar), "por publicar"), (len(publicados), "publicados"), (len(en_ig), "ya en Instagram / dudosos")))
    pub = "".join(f'<li>{_e(" · ".join(_fecha_bonita(v["publicado"])))} · <a href="{_e(v.get("url"))}" target="_blank">video</a>'
                  f' · <span class="mu">rendimiento: aparece cuando lleguen las estadísticas de Instagram y TikTok</span></li>'
                  for v in publicados) or '<li class="mu">Todavía no se ha publicado ninguno.</li>'
    porp = "".join(f'<li><a href="{_e(v.get("url"))}" target="_blank">{_e(v.get("vistas"))} vistas</a>'
                   + (f' · {_e(v.get("intencion"))}% piden' if v.get("intencion") is not None else "") + '</li>'
                   for v in a_publicar) or '<li class="mu">No quedan videos por publicar.</li>'
    ig_html = ""
    for v in en_ig:
        ce = v.get("certificado") or {}
        cuenta = str(ce.get("cuenta") or "")
        cu = cuenta.split("tiene Instagram: ", 1)[1] if cuenta.startswith("tiene Instagram: ") else ""
        enl = "".join(f'<a href="{_e(l)}" target="_blank">publicación {i + 1}</a> '
                      for i, l in enumerate((ce.get("pruebas") or []) + (ce.get("dudosos") or [])))
        ig_html += (f'<li><a href="{_e(v.get("url"))}" target="_blank">Video de TikTok</a> · '
                    f'{"❌ ya está en Instagram" if v.get("instagram") == "en_instagram" else "⚠️ dudoso"}'
                    + (f' · <a href="{_e(cu)}" target="_blank">cuenta del creador</a>' if cu else "")
                    + (f'<br><small>{enl}</small>' if enl else "") + '</li>')
    ig_html = ig_html or '<li class="mu">Ninguno: todos los revisados estaban libres.</li>'
    ficha = ""
    if c:
        raz = c.get("razones") or {}
        nombres = (("problema", "Problema"), ("novedad", "Novedad"), ("valor", "Valor"), ("icp", "ICP"), ("facil", "Resultado"))
        params = "".join(f'<tr><th>{n} <b>{_e(c.get(k))}/10</b></th><td>{_e(raz.get(k) or "")}</td></tr>' for k, n in nombres)
        pv = c.get("proveedor") or {}
        prov = (f'<p><a href="{_e(pv.get("link"))}" target="_blank">Proveedor en AliExpress</a> · costo {_e(pv.get("costo"))} USD'
                f' + envío {_e(pv.get("envio"))} · llega en {_e(pv.get("dias"))} días · existencias {_e(pv.get("stock"))} · '
                f'{_e(pv.get("respaldo"))} de respaldo<br>Lleva 1: {_e(pv.get("venta"))} COP → ganas {_e(pv.get("gana"))} · '
                f'Lleva 2: {_e(pv.get("venta2"))} → ganas {_e(pv.get("gana2"))}</p>') if pv.get("encontrado") else \
            f'<p class="mu">Proveedor: {_e(pv.get("motivo") or "sin datos")}</p>'
        shop = c.get("shop") or {}
        ficha = (f'<details class="an"><summary>Calificación {_e(c.get("puntaje"))}/100, ficha y proveedor</summary>'
                 f'<p>{_e(c.get("ganadores") or c.get("videos"))} videos ganadores'
                 + (f' · {_e(shop.get("vendidos"))} vendidos en TikTok Shop' if shop.get("vendidos") else "")
                 + f' · {_e(c.get("intencion"))}% piden comprarlo · quejas {_e(c.get("quejas"))}%</p>'
                 + (f'<p class="mu">Rasgos: {_e(c.get("rasgos"))}</p>' if c.get("rasgos") else "")
                 + f'<div class="tw"><table><tbody>{params}</tbody></table></div>'
                 + (f'<p>🧠 {_e(c.get("veredicto"))}</p>' if c.get("veredicto") else "") + f'<h5>Proveedor</h5>{prov}</details>')
    return (f'<article class="card" style="border-top:4px solid {color}"><h3>{_e(p.get("producto"))}</h3>'
            f'<div class="vt">{kp}</div><div class="lks">{link}</div>'
            f'<details class="an" open><summary>Por publicar ({len(a_publicar)})</summary><ol>{porp}</ol></details>'
            f'<details class="an"><summary>Publicados y su rendimiento ({len(publicados)})</summary><ol>{pub}</ol></details>'
            f'<details class="an"><summary>Encontrados en Instagram ({len(en_ig)})</summary><ul>{ig_html}</ul></details>{ficha}</article>')


def semana_html(est):
    """16-dic (Luis): la Semana solo tiene el calendario de publicación y un cuadro por producto (datos, videos,
    encontrados en Instagram, calificación, ficha y proveedor). Nada más."""
    est = est or {}
    if est.get("error"):
        return f'<p class="vacio">{_e(est["error"])}</p>'
    paleta = ("#C4512E", "#2B5FA6", "#1F7A4D", "#9A6200")
    elegidos = est.get("elegidos") or []
    colores = {p.get("producto"): paleta[i % len(paleta)] for i, p in enumerate(elegidos)}
    for x in ((est.get("programa") or {}).get("publicados") or []) + ((est.get("programa") or {}).get("programados") or []):
        colores.setdefault(x.get("producto"), paleta[len(colores) % len(paleta)])
    cands = {str(c.get("producto") or "").strip().lower(): c for c in est.get("propuestos") or []}
    cuadros = "".join(_cuadro_producto(p, p.get("candidato") or cands.get(str(p.get("producto") or "").strip().lower()),
                                       colores.get(p.get("producto")))
                      for p in elegidos) or '<p class="mu">Todavía no hay productos elegidos.</p>'
    ley = "".join(f'<span><i style="background:{c}"></i>{_e(n)}</span>' for n, c in colores.items())
    aviso = ""
    if est.get("lista_pendiente"):
        aviso = (f'<article class="card"><h4>Lista esperando tu elección</h4><p>{len(est.get("propuestos") or [])} productos '
                 f'nuevos encontrados. Elige 2 en Telegram (por ejemplo "elegir 1 y 3"); sus videos entran al final de la cola.</p></article>')
    else:
        aviso = (f'<p class="mu sm">La búsqueda de productos nuevos arranca sola cuando quedan menos de '
                 f'{int(est.get("umbral_cola") or 12)} videos en la cola.</p>')
    return (aviso + f'<article class="card"><h4>Calendario de publicación</h4><div class="ley">{ley}</div>'
            f'{_calendario(est.get("programa"), colores)}</article>'
            f'<div class="g2">{cuadros}</div>')


ESTADO_TAREA = {"pendiente": ("q", "En cola"), "en_curso": ("a", "Trabajando"), "hecha": ("g", "Terminada"),
                "en_espera": ("q", "Esperando"), "error": ("r", "Falló, se reintenta"), "muerta": ("r", "Falló")}


def mandar(base, extra, aviso=""):
    """Mandar links de TikTok a validar y arrancar la búsqueda automática, con el estado de lo último que se pidió."""
    extra = extra or {}
    ok = f'<p class="okm">{ic("ok", 16)} {_e(aviso)}</p>' if aviso else ""
    filas = ""
    for t in extra.get("tareas") or []:
        cls, nom = ESTADO_TAREA.get(t.get("estado"), ("q", t.get("estado")))
        filas += (f'<tr><th>{_e(TAREAS_NOMBRE.get(t.get("tipo"), t.get("tipo")))}<small>#{_e(t.get("id"))} · {_e(_hace(t.get("creada")))}'
                  f'</small></th><td><span class="bd {cls}">{_e(nom)}</span></td><td class="mu">{_e(t.get("nota") or "")}</td></tr>')
    hist = (f'<div class="tw"><table><thead><tr><th>Pedido</th><th>Estado</th><th>Resultado</th></tr></thead><tbody>{filas}'
            '</tbody></table></div>') if filas else '<p class="mu">Todavía no has pedido nada desde aquí.</p>'
    return f"""{ok}<div class="g2"><article class="card"><h4>Validar videos de TikTok</h4>
<form action="{base}accion" method="get"><input type="hidden" name="t" value="validar">
<textarea name="links" placeholder="Pega aquí uno o varios links de TikTok (hasta 10), uno por línea" required></textarea>
<div class="bs"><button class="b si">{ic("mandar", 16)} Mandar a validar</button></div></form>
<p class="mu sm">En 10 a 30 minutos aparecen en la pestaña Manual, con proveedor, Instagram y presupuesto por país.</p></article>
<article class="card"><h4>Productos ganadores de la semana</h4><p>La lista sale sola los lunes a las 6 a.m. Si la quieres
ya, pídela ahora.</p><form action="{base}accion" method="get"><input type="hidden" name="t" value="buscar">
<div class="bs"><button class="b si">{ic("buscar", 16)} Buscar productos ahora</button></div></form>
<p class="mu sm">Tarda de 30 a 60 minutos. La lista llega a Telegram y a la pestaña Semana.</p></article></div>
<article class="card"><h4>Lo último que pediste</h4>{hist}</article>"""


TIPOS_AVISO = {"cambio_proveedor": ("b", "🔄 Proveedor cambiado"), "sin_proveedor": ("r", "🚫 Sin proveedor"),
               "stock_bajo": ("a", "⚠️ Stock bajo"), "precio": ("a", "📈 Precio subido"), "ofertas": ("r", "🚨 Ofertas mal armadas")}


def _reciente(fecha, dias):
    import datetime as dt
    try:
        f = fecha if isinstance(fecha, dt.datetime) else dt.datetime.fromisoformat(str(fecha).replace("Z", "+00:00"))
        if f.tzinfo is None:
            f = f.replace(tzinfo=dt.timezone.utc)
        return dt.datetime.now(dt.timezone.utc) - f < dt.timedelta(days=dias)
    except Exception:
        return False


def avisos_html(avisos):
    """Sección de notificaciones (16-dic): lo que el agente de precios y stock hizo o necesita que mires."""
    if not avisos:
        return ('<p class="vacio">Sin avisos. Cuando un proveedor se agote, se cambie solo, suba un precio o algo esté mal '
                'armado, aparece aquí y en Telegram.</p>')
    out = ""
    for a in avisos:
        cls, nom = TIPOS_AVISO.get(str(a.get("tipo") or ""), ("q", str(a.get("tipo") or "Aviso")))
        cuando = str(a.get("creada") or "")[:16].replace("T", " ")
        link = (f'<div class="lks"><a href="{_e(a["link"])}" target="_blank" rel="noopener">Ver proveedor</a></div>'
                if a.get("link") else "")
        out += (f'<article class="card c"><div class="tx"><h3>{_e(a.get("producto") or "")}</h3>'
                f'<div class="chips"><span class="bd {cls}">{_e(nom)}</span><span class="mu sm">{_e(cuando)}</span></div>'
                f'<p class="mo">{_e(a.get("texto") or "")}</p>{link}</div></article>')
    return out


ESTADOS = {"PENDIENTE": ("q", "Por revisar"), "APROBADO": ("g", "Aprobado"), "PUBLICADO": ("g", "Publicado"),
           "RECHAZADO": ("r", "Rechazado"), "NO PASÓ": ("r", "No pasó"), "ENCARGADO": ("a", "Encargado a CJ")}
# 16-dic (Luis): el panel queda SOLO con lo del sistema nuevo. Se quitaron Mandar videos, Manual, Automático, No pasaron y
# Rechazados (eran del sistema viejo y enredaban).
PESTANAS = (("inicio", "Inicio"), ("semana", "Semana"), ("videos", "Videos listos"), ("publicados", "En la tienda"),
            ("avisos", "Avisos"), ("pedidos", "Pedidos"))
NOTAS = {"inicio": "Cómo va todo, de un vistazo.",
         "semana": "Calendario de publicación de todos los videos certificados (11:30 a. m. y 5:30 p. m., lunes a sábado) y un cuadro por producto con sus datos, videos, lo encontrado en Instagram, calificación, ficha y proveedor.",
         "mandar": "Pega links de TikTok para validarlos, o arranca la búsqueda automática ahora.",
         "pedidos": "Ventas de productos de AliExpress. Cuando hagas el pedido allá, pega su número aquí: la guía pasa sola a "
                    "Shopify y la clienta recibe el aviso de envío. Los de CJ los maneja la app de CJ.",
         "manual": "Los links que mandaste tú: proveedor y presupuesto. Tú decides si el precio es razonable.",
         "automatico": "La búsqueda automática: pasaron comentarios, ICP, Instagram y puntaje mínimo.",
         "videos": "Videos editados de lo que aprobaste: descárgalo, copia el caption y publícalo.",
         "avisos": "Lo que el agente de precios y stock hizo solo o necesita que mires: cambios de proveedor, productos sin "
                   "proveedor, stock bajo, precios subidos y ofertas mal armadas. También te llega por Telegram.",
         "publicados": "Lo que está activo en la tienda: precios reales, ganancia verificada por país y oferta, stock y ventas.",
         "nopaso": "Lo que la validación descartó, con el motivo y el análisis. Si alguno sí servía, mándalo otra vez.",
         "rechazados": "Lo que rechazaste tú, con tu motivo. No vuelve a aparecer."}


def _estado(f):
    return str(f.get("estado") or "").upper().strip()


def compacta(f, con_ofertas=False):
    """Tarjeta corta para no pasaron, rechazados, aprobados sin tienda y resultados de búsqueda."""
    cls, nom = ESTADOS.get(_estado(f), ("q", _estado(f).capitalize() or "Sin estado"))
    motivo = str(f.get("motivo_rechazo") or "").strip()
    foto = f.get("foto_producto") or f.get("imagen")
    extra = []
    if f.get("puntaje"):
        extra.append(f"puntaje {_e(f.get('puntaje'))}")
    if f.get("precio_cop"):
        extra.append(f"{cop(f.get('precio_cop'))} COP")
    return f"""<article class="card c">
<div class="top">{f'<img src="{_e(foto)}" loading="lazy" alt="">' if foto else '<div class="ph"></div>'}<div class="tx">
<h3><span class="n">Nº {_e(f.get("id"))}</span> {_e(f.get("producto") or "sin nombre")}</h3>
<div class="chips"><span class="bd {cls}">{_e(nom)}</span><span class="mu sm">{_e(_dia(f))}{" · " if extra else ""}{" · ".join(extra)}</span></div>
{f'<p class="mo">{_e(motivo[:300])}</p>' if motivo else ''}<div class="lks">{_links(f)}</div></div></div>{_tabla_ofertas(_det(f)) if con_ofertas else ""}{_pasos(_det(f))}</article>"""


def buscar(filas, q):
    q = str(q or "").strip().lower().lstrip("nº#").strip()
    if not q:
        return []
    campos = ("id", "producto", "video", "proveedor_link", "motivo_rechazo", "motivo_ia", "estado", "fecha")
    return [f for f in filas if any(q in str(f.get(k) or "").lower() for k in campos)][:80]


def _clave(t):
    return " ".join(str(t or "").lower().split())


def pagina(filas, vista="inicio", decidir=None, base="", videos=None, q="", tienda=None, ventas=None, extra=None, aviso=""):
    """filas: TODAS las del tablero (cualquier estado). tienda: productos activos con precios verificados
    (bm.precios_tienda). ventas: {shopify_id: {ventas, ingresos, ganancia, titulo}}."""
    grupos = {k: [] for k, _ in PESTANAS}
    for k in ("manual", "automatico", "nopaso", "rechazados"):  # del sistema viejo: ya no tienen pestaña
        grupos[k] = []
    grupos["videos"] = list(videos or [])
    aprobados = []
    for f in filas:
        e = _estado(f) or "PENDIENTE"
        if e == "PENDIENTE":
            grupos.setdefault(origen(f, _det(f)), []).append(f)
        elif e in ("APROBADO", "PUBLICADO"):
            aprobados.append(f)
        elif e in ("NO PASÓ", "NO PASO", "ENCARGADO"):
            grupos["nopaso"].append(f)
        elif e == "RECHAZADO":
            grupos["rechazados"].append(f)
    tienda = list(tienda or [])
    grupos["publicados"] = tienda if tienda else aprobados
    grupos["pedidos"] = [p for p in (extra or {}).get("pedidos") or [] if not p.get("despachado")]
    grupos["semana"] = []
    grupos["avisos"] = list((extra or {}).get("avisos") or [])
    vista = vista if vista in dict(PESTANAS) else "inicio"
    tabs = "".join(f'<a href="{base}?v={k}" class="{"on" if k == vista and not q else ""}">{ic(k, 17)}<span>{t}</span>'
                   + (f' <b>{len(grupos[k])}</b>' if k not in ("inicio", "semana") and (k != "pedidos" or grupos[k]) else "") + "</a>" for k, t in PESTANAS)
    caja = (f'<form class="bus" action="{base}" method="get">{ic("buscar", 18)}<input type="search" name="q" value="{_e(q)}" '
            f'placeholder="Buscar por nombre, Nº, link de TikTok o AliExpress, motivo…"><button>Buscar</button></form>')
    if q:
        res = buscar(filas, q)
        nota = f'{len(res)} resultado(s) para "{q}"'
        cuerpo = "".join((tarjeta(f, decidir) if _estado(f) == "PENDIENTE" else compacta(f)) for f in res) \
            or '<p class="vacio">No encontré nada con eso</p>'
    elif vista == "inicio":
        nota = NOTAS[vista]
        cuerpo = tablero(grupos, filas, tienda, ventas, extra)
    elif vista == "semana":
        nota = NOTAS[vista]
        cuerpo = semana_html((extra or {}).get("semana"))
    elif vista == "pedidos":
        nota = NOTAS[vista]
        cuerpo = pedidos(base, (extra or {}).get("pedidos") or [], aviso)
    elif vista == "avisos":
        nota = NOTAS[vista]
        cuerpo = avisos_html(grupos["avisos"])
    elif vista == "videos":
        nota = NOTAS[vista]
        cuerpo = "".join(tarjeta_video(x) for x in grupos["videos"]) or '<p class="vacio">Todavía no hay videos editados</p>'
    elif vista == "publicados" and tienda:
        nota = NOTAS[vista]
        vt = ventas or {}
        cuerpo = "".join(tarjeta_tienda(p, vt.get(p.get("shopify_id"))) for p in
                         sorted(tienda, key=lambda p: -float((vt.get(p.get("shopify_id")) or {}).get("ingresos") or 0)))
    else:
        nota = NOTAS[vista] if vista != "publicados" else ("Mientras corre la revisión de precios ves el presupuesto de la "
                                                          "validación. Cuando termine, aquí salen precios reales, ganancia por país, "
                                                          "ventas y qué oferta vende más.")
        cuerpo = "".join(compacta(f, con_ofertas=vista == "publicados") for f in grupos[vista][:60]) \
            or '<p class="vacio">Nada aquí todavía</p>'
    titulo = dict(PESTANAS).get(vista, "Buscar") if not q else "Buscar"
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Panel · Hogariva</title><style>{CSS}</style></head><body>
<header><div class="hw"><div class="br"><span class="lg">H</span><div><b>Hogariva</b><small>Panel de control</small></div></div>{caja}</div></header>
<nav><div class="nw">{tabs}</div></nav>
<main><div class="ht"><h2>{_e(titulo)}</h2><p>{_e(nota)}</p></div>{cuerpo}</main>{JS}</body></html>"""


CSS = """:root{--bg:#F6F4F1;--card:#fff;--ln:#ECE6DF;--tx:#1E1916;--mu:#7A6F68;--ac:#C4512E;--ac2:#F8E9E2;--ok:#1F7A4D;--ok2:#E6F3EC;
--bad:#B4232C;--bad2:#FBE9EA;--am:#9A6200;--am2:#FDF2DD;--bl:#2B5FA6;--bl2:#E8EFF9}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:15px/1.45 Inter,-apple-system,"Segoe UI",Roboto,sans-serif}
a{color:inherit}.i{flex:0 0 auto;vertical-align:-3px}
header{background:var(--tx);color:#fff}.hw{max-width:1180px;margin:auto;padding:14px 16px;display:flex;gap:16px;align-items:center;flex-wrap:wrap}
.br{display:flex;gap:10px;align-items:center}.br small{display:block;color:#bfb3aa;font-size:12px}.br b{font-size:17px;letter-spacing:.01em}
.lg{width:36px;height:36px;border-radius:10px;background:var(--ac);display:flex;align-items:center;justify-content:center;font-weight:800}
.bus{flex:1;min-width:260px;display:flex;align-items:center;gap:8px;background:#2c2521;border-radius:12px;padding:4px 4px 4px 12px;color:#bfb3aa}
.bus input{flex:1;background:transparent;border:0;color:#fff;font-size:15px;padding:9px 0;outline:none}.bus input::placeholder{color:#9d918a}
.bus button{border:0;background:var(--ac);color:#fff;font-weight:700;border-radius:9px;padding:9px 14px;cursor:pointer}
nav{position:sticky;top:0;z-index:5;background:rgba(246,244,241,.94);backdrop-filter:blur(8px);border-bottom:1px solid var(--ln)}
.nw{max-width:1180px;margin:auto;display:flex;gap:4px;padding:8px 12px;overflow-x:auto;white-space:nowrap}
nav a{display:flex;align-items:center;gap:7px;padding:8px 12px;border-radius:10px;text-decoration:none;color:var(--mu);font-weight:600;font-size:14px}
nav a:hover{background:#fff;color:var(--tx)}nav a.on{background:var(--tx);color:#fff}
nav a b{font-size:12px;background:var(--ln);color:var(--tx);border-radius:999px;padding:1px 8px}nav a.on b{background:var(--ac);color:#fff}
main{max-width:1180px;margin:auto;padding:16px 16px 60px;display:grid;gap:14px}.ht h2{margin:4px 0 2px;font-size:22px}.ht p{margin:0;color:var(--mu)}
.card{background:var(--card);border:1px solid var(--ln);border-radius:16px;padding:16px;box-shadow:0 1px 2px rgba(30,25,22,.04)}
.card h4,.sub{margin:0 0 12px;font-size:14px;color:var(--mu);font-weight:600;text-transform:uppercase;letter-spacing:.04em}
.top{display:flex;gap:14px}.top img,.ph{width:96px;height:96px;object-fit:cover;border-radius:12px;background:var(--ln);flex:0 0 96px}
.tx{min-width:0;flex:1}h3{margin:0 0 6px;font-size:16.5px;line-height:1.3}.n{color:var(--mu);font-weight:600;margin-right:4px}
.chips{display:flex;flex-wrap:wrap;gap:6px;align-items:center}.chip{background:var(--bg);border:1px solid var(--ln);border-radius:999px;padding:3px 10px;font-size:13px}
.bd{border-radius:999px;padding:3px 10px;font-size:12.5px;font-weight:700}.bd.g{background:var(--ok2);color:var(--ok)}.bd.r{background:var(--bad2);color:var(--bad)}
.bd.a{background:var(--am2);color:var(--am)}.bd.b{background:var(--bl2);color:var(--bl)}.bd.q{background:var(--ac2);color:var(--ac)}
.lks{display:flex;gap:14px;margin-top:8px;flex-wrap:wrap}.lk{display:inline-flex;gap:5px;align-items:center;color:var(--ac);font-weight:600;font-size:14px;text-decoration:none}
.lk:hover{text-decoration:underline}.al{display:flex;gap:7px;align-items:flex-start;background:var(--am2);color:#6d4500;border-radius:10px;padding:8px 10px;margin:10px 0 0;font-size:13.5px}
.mo{color:var(--bad);font-size:13.5px;margin:6px 0 0}.mu{color:var(--mu)}.sm{font-size:12.5px}
.tw{overflow-x:auto;margin-top:12px;border:1px solid var(--ln);border-radius:12px}table{width:100%;border-collapse:collapse;font-size:13.5px}
th,td{padding:9px 10px;text-align:left;vertical-align:top;border-bottom:1px solid var(--ln)}thead th{background:var(--bg);font-size:12px;color:var(--mu);text-transform:uppercase;letter-spacing:.03em}
tbody tr:last-child th,tbody tr:last-child td{border-bottom:0}td small,th small{display:block;color:var(--mu);font-weight:400;font-size:12px}
td.ok{color:var(--ok);font-weight:700}td.bad{color:var(--bad);font-weight:700}
.bs{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}.b{display:inline-flex;gap:6px;align-items:center;justify-content:center;padding:11px 14px;border-radius:11px;
text-decoration:none;font-weight:700;font-size:14px}.si{background:var(--ok);color:#fff;flex-basis:100%}.si:hover{filter:brightness(1.08)}
.no{background:var(--bg);border:1px solid var(--ln);color:var(--tx);flex:1}.no:hover{border-color:var(--bad);color:var(--bad)}
details.an{margin-top:12px;border-top:1px solid var(--ln);padding-top:10px}details.an summary{cursor:pointer;color:var(--ac);font-weight:600;font-size:14px}
details.an ol{margin:10px 0 0;padding-left:20px;font-size:13.5px;display:grid;gap:5px}details.an li.s::marker{color:var(--ok)}details.an li.n{color:var(--bad)}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}.kpi{background:var(--card);border:1px solid var(--ln);border-radius:16px;padding:14px 16px;text-decoration:none}
.kpi:hover{border-color:var(--ac)}.kpi span{display:block;color:var(--mu);font-size:13px}.kpi b{font-size:26px;letter-spacing:-.02em}
.g2{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px}.ch{width:100%;height:auto}.ch .b1{fill:#E9DED4}.ch .b2{fill:var(--ac)}
.ch text{font-size:9px;fill:var(--mu)}.ley{display:flex;gap:16px;font-size:13px;color:var(--mu);margin-top:6px}.ley i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px}
.l1{background:#E9DED4}.l2{background:var(--ac)}.hb{display:grid;grid-template-columns:minmax(120px,1.3fr) 2fr 34px;gap:10px;align-items:center;font-size:13.5px;margin-bottom:9px}
.hb div{background:var(--bg);border-radius:6px;height:10px;overflow:hidden}.hb i{display:block;height:100%;background:var(--ac);border-radius:6px}.hb b{text-align:right}
.hb span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.aten{display:grid;gap:8px}.aten a,.aten span{display:block;padding:10px 12px;border-radius:10px;background:var(--bg);text-decoration:none;font-weight:600;font-size:14px}
.aten a:hover{background:var(--ac2);color:var(--ac)}.prs{display:flex;gap:8px;margin-top:10px;flex-wrap:wrap}.prs div{background:var(--bg);border-radius:10px;padding:6px 12px}
.prs span{display:block;font-size:11.5px;color:var(--mu)}.prs b{font-size:15px}.vt{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:12px}
.vt div{border:1px solid var(--ln);border-radius:12px;padding:8px 12px}.vt b{display:block;font-size:17px}.vt span{font-size:12px;color:var(--mu)}
.vid video{width:100%;max-height:70vh;border-radius:12px;background:#000;margin-top:10px}label{display:block;margin-top:12px;font-weight:600;font-size:13px;color:var(--mu)}
textarea{width:100%;min-height:90px;border:1px solid var(--ln);border-radius:10px;padding:10px;font-family:inherit;font-size:14px;line-height:1.4;background:var(--bg);margin-top:4px}
.vacio{text-align:center;color:var(--mu);padding:40px;background:var(--card);border-radius:16px;border:1px dashed var(--ln)}
.c .top img,.c .ph{width:64px;height:64px;flex-basis:64px}
.card h5{margin:16px 0 8px;font-size:13px;color:var(--mu);text-transform:uppercase;letter-spacing:.04em}
.ofs{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.of{border:1px solid var(--ln);border-radius:14px;padding:12px}
.of.best{border-color:var(--ac);background:var(--ac2)}.oh{display:flex;justify-content:space-between;align-items:center;font-size:13px;color:var(--mu)}
.oh em{font-style:normal;background:var(--ac);color:#fff;border-radius:999px;padding:1px 8px;font-size:11px;font-weight:700}
.of b{display:block;font-size:19px;margin:2px 0 8px}.of .bar{height:8px;background:var(--bg);border-radius:6px;overflow:hidden}
.of .bar i{display:block;height:100%;background:var(--ac)}.of small{display:block;margin-top:6px;color:var(--mu);font-size:12.5px}
.vt{grid-template-columns:repeat(4,1fr)}@media(max-width:600px){.ofs{grid-template-columns:1fr}.vt{grid-template-columns:repeat(2,1fr)}}button.b{border:0;cursor:pointer;font:inherit;font-weight:700}
.pf{display:flex;gap:8px;margin-top:12px;flex-wrap:wrap}.pf input{flex:1;min-width:220px;border:1px solid var(--ln);border-radius:11px;padding:11px;font:inherit}
.pf .b.si{flex-basis:auto}
.cal{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;margin-top:10px}
.dia{background:var(--bg);border-radius:12px;padding:10px;display:grid;gap:6px;align-content:start}
.dia h5{margin:0 0 2px;font-size:14px;color:var(--tx);text-transform:none;letter-spacing:0;display:flex;justify-content:space-between}
.dia h5 small{color:var(--mu);font-weight:400}
.sl{display:grid;background:#fff;border:1px solid var(--ln);border-left:5px solid var(--mu);border-radius:9px;padding:7px 9px;text-decoration:none;font-size:13px}
.sl:hover{border-color:var(--ac)}.sl b{font-size:13px}.sl small{color:var(--mu);font-size:12px}.sl.hc{opacity:.75}
.okm{display:flex;gap:8px;align-items:center;background:var(--ok2);color:var(--ok);border-radius:12px;padding:12px 14px;margin:0;font-weight:600}
@media(max-width:600px){.hw{padding:12px}.top img,.ph{width:76px;height:76px;flex-basis:76px}.kpi b{font-size:22px}nav a span{display:inline}}"""

JS = """<script>function copiar(id,b){var t=document.getElementById(id);t.select();
(navigator.clipboard?navigator.clipboard.writeText(t.value):Promise.resolve(document.execCommand('copy')))
.then(function(){b.textContent='Copiado ✓'});}</script>"""
