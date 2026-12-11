"""Página "Revisar" con dos pestañas separadas: 🖐 MANUAL (los links que manda Luis: él decide el precio) y
🤖 AUTOMÁTICO (la búsqueda nueva, con todos los filtros). Cada tarjeta trae foto, puntaje, intención de compra,
presupuesto por país con las 4 ofertas, proveedor, video y botones para aprobar o rechazar (el mismo enlace de
decisión del panel). Hecha para verse bien en el celular. Solo muestra datos; decidir es el enlace de n8n."""
import html
import json
import sys
from pathlib import Path



class _Num:
    """Formato de precios igual que radar.num (la imagen de herramientas no trae el motor completo)."""
    @staticmethod
    def num(n, moneda):
        t = f"{n:,.0f}".replace(",", ".") if moneda not in ("USD", "EUR") else f"{n:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return ("$" if moneda in ("COP", "MXN", "CLP", "ARS", "USD") else "") + t + (" €" if moneda == "EUR" else "")


def origen(f, d):
    o = d.get("origen")
    if o in ("manual", "automatico"):
        return o
    m = str(f.get("motivo_ia") or "")
    return "automatico" if "búsqueda nueva" in m.lower() else "manual"


def _e(x):
    return html.escape(str(x if x is not None else ""))


def tarjeta(f, decidir=None):
    try:
        d = json.loads(f.get("detalle") or "{}")
    except ValueError:
        d = {}
    foto = f.get("foto_producto") or f.get("imagen") or ""
    pq = d.get("paquete_venta") or {}
    c = pq.get("conteo") or {}
    compra = f"🛒 {c['intencion']}% de {c['total']} comentarios quieren comprar" if c.get("total") else ""
    if c.get("total") is not None and int(c.get("total") or 0) < 20:
        compra += f" · ⚠️ solo {c.get('total')} comentarios: poco confiable"
    if isinstance(pq.get("intencion_icp_porcentaje"), (int, float)):
        compra += f" · 👩 {pq['intencion_icp_porcentaje']}% mujeres 30+"
    if d.get("instagram_sin_verificar"):
        compra = "⚠ INSTAGRAM SIN VERIFICAR: revisa tú que no esté en Instagram antes de aprobar · " + compra
    if d.get("proveedor_por_confirmar"):
        compra = "🔎 PROVEEDOR POR CONFIRMAR: compara la foto del proveedor con el video antes de aprobar · " + compra
    filas = ""
    try:
        radar = _Num
        for o in d.get("ofertas") or []:
            m = o["moneda"]
            celdas = "".join(f"<td>{_e(radar.num(o[k]['precio'], m))}<small>ganas {_e(radar.num(o[k]['ganas'], m))}</small></td>"
                             for k in ("lleva1", "lleva2", "bienvenida", "lleva3"))
            filas += (f"<tr><th>{_e(o['bandera'])} {_e(o['pais'])}<small>envío {_e(o['envio_usd'])} USD · {_e(o['dias'])} días"
                      f"</small></th>{celdas}</tr>")
    except Exception:
        filas = ""
    tabla = (f"<table><tr><th></th><th>Lleva 1</th><th>Lleva 2</th><th>Bienvenida −8%</th><th>Lleva 3</th></tr>{filas}</table>"
             if filas else "")
    precio = d.get("precio_todos_cop") or f.get("precio_cop")
    botones = ""
    if decidir and f.get("id"):
        u = f"{decidir}?id={_e(f['id'])}"
        botones = (f'<a class="b si" href="{u}&a=aprobar&v=0">✅ Aprobar y publicar</a>'
                   + "".join(f'<a class="b no" href="{u}&a=rechazar&m={m.replace(" ", "+")}">❌ {m.capitalize()}</a>'
                             for m in ("precio alto", "fuera del nicho", "video malo", "no me convence")))
    links = "".join(f'<a href="{_e(u)}" target="_blank">{t}</a>' for t, u in
                    (("🎬 Video", f.get("video")), ("📦 Proveedor", f.get("proveedor_link"))) if u)
    return f"""<article>
<div class="top">{f'<img src="{_e(foto)}" loading="lazy">' if foto else ''}<div>
<h3>Nº {_e(f.get('id'))} · {_e(f.get('producto'))}</h3>
<p class="pz">⭐ {_e(f.get('puntaje') or '?')}/100{(' · 💰 tienda $' + f'{int(float(precio)):,}'.replace(',', '.') + ' COP') if precio else ''}</p>
<p>{_e(compra)}</p><p class="ln">{links}</p></div></div>
{tabla}<div class="bs">{botones}</div></article>"""


CSS = """body{font-family:system-ui,sans-serif;margin:0;background:#f6f2ee;color:#222}header{background:#C4512E;color:#fff;padding:14px}
h1{margin:0;font-size:20px}nav{display:flex;gap:6px;padding:8px 10px;position:sticky;top:0;background:#f6f2ee;overflow-x:auto;white-space:nowrap;z-index:2}
nav a{flex:0 0 auto;text-align:center;padding:10px 12px;border-radius:12px;background:#fff;color:#222;text-decoration:none;font-weight:700;font-size:14px}nav a b{background:#eee;border-radius:8px;padding:1px 6px;margin-left:4px;color:#222}nav a.on b{background:#555;color:#fff}
nav a.on{background:#222;color:#fff}main{padding:10px;display:grid;gap:12px}article{background:#fff;border-radius:14px;padding:12px}
.top{display:flex;gap:10px}.top img{width:96px;height:96px;object-fit:cover;border-radius:10px}h3{margin:0 0 4px;font-size:16px}
p{margin:2px 0;font-size:14px}.pz{font-weight:700}.ln a{margin-right:10px}table{width:100%;border-collapse:collapse;margin-top:8px;font-size:12px}
td,th{border-top:1px solid #eee;padding:4px;text-align:left;vertical-align:top}small{display:block;color:#777;font-weight:400}
.bs{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}.b{padding:10px;border-radius:10px;text-decoration:none;font-size:13px;font-weight:700}
.si{background:#1d7a3a;color:#fff;flex-basis:100%;text-align:center}.no{background:#f3e3df;color:#8a2a14;flex:1;text-align:center}
.vacio{text-align:center;color:#777;padding:30px}\n.bus{display:flex;gap:6px;padding:10px 10px 0}.bus input{flex:1;padding:12px;border-radius:12px;border:1px solid #ddd;font-size:15px}.bus button{padding:0 14px;border:0;border-radius:12px;background:#C4512E;color:#fff;font-weight:700}.tag{display:inline-block;background:#f3e3df;border-radius:8px;padding:1px 8px;font-size:12px;font-weight:700}.mo{color:#8a2a14;font-size:13px}.c .top img{width:64px;height:64px}\ntextarea{width:100%;min-height:90px;box-sizing:border-box;border:1px solid #ddd;border-radius:10px;padding:8px;font:13px system-ui}"""


def videos_listos(medios_dir, maximo=20):
    """Videos ya editados (carpeta con reel.mp4 + manifiesto.json + textos.json), los más nuevos primero."""
    from pathlib import Path
    out = []
    raiz = Path(medios_dir)
    if not raiz.is_dir():
        return out
    for c in raiz.iterdir():
        r, m, t = c / "reel.mp4", c / "manifiesto.json", c / "textos.json"
        if not (c.is_dir() and r.exists() and m.exists() and t.exists()):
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
    avisos = "".join(f"<p>⚠️ {_e(a)}</p>" for a in (m.get("avisos") or [])[:4])
    k = _e(x["carpeta"])
    return f"""<article>
<h3>🎬 {_e(m.get("producto") or x["carpeta"])}</h3>
<p><small>{time.strftime("%d/%m %H:%M", time.localtime(x["fecha"] - 5 * 3600))} · 🔑 Palabra: <b>{_e(e.get("palabra") or "")}</b>
· 🌎 {_e(", ".join(e.get("paises") or []))}{f" · 🎁 bienvenida −{_e(e.get('descuento'))}%" if e.get("descuento") else ""}</small></p>
<video src="{_e(url)}" controls preload="metadata" playsinline style="width:100%;max-height:70vh;border-radius:10px;background:#000;margin-top:6px"></video>
<div class="bs"><a class="b si" href="{_e(url)}" download="{k}.mp4">⬇️ Descargar video</a></div>
<p class="pz" style="margin-top:8px">📝 Caption</p><textarea id="c-{k}" readonly>{_e(caption)}</textarea>
<div class="bs"><a class="b no" href="#" onclick="copiar('c-{k}',this);return false">📋 Copiar caption</a></div>
<p class="pz" style="margin-top:8px">💬 DM (comentan "{_e(e.get("palabra") or "")}" → reciben esto)</p><textarea id="d-{k}" readonly>{_e(dm)}</textarea>
<div class="bs"><a class="b no" href="#" onclick="copiar('d-{k}',this);return false">📋 Copiar DM</a></div>
{avisos}</article>"""


JS = """<script>function copiar(id,b){var t=document.getElementById(id);t.select();
(navigator.clipboard?navigator.clipboard.writeText(t.value):Promise.resolve(document.execCommand('copy')))
.then(function(){b.textContent='✅ Copiado'});}</script>"""


ESTADOS = {"PENDIENTE": ("⏳", "Por revisar"), "APROBADO": ("✅", "Aprobado"), "PUBLICADO": ("🛍️", "Publicado"),
           "RECHAZADO": ("❌", "Rechazado"), "NO PASÓ": ("🚫", "No pasó"), "ENCARGADO": ("📦", "Encargado a CJ")}
PESTANAS = (("manual", "🖐 Manual"), ("automatico", "🤖 Automático"), ("videos", "🎬 Videos listos"),
            ("publicados", "🛍️ Publicados"), ("nopaso", "🚫 No pasaron"), ("rechazados", "❌ Rechazados"))
NOTAS = {"manual": "Los links que mandaste tú: solo proveedor y presupuesto. Tú decides si el precio es razonable.",
         "automatico": "La búsqueda automática: pasaron comentarios, ICP, Instagram y puntaje mínimo.",
         "videos": "Videos ya editados de lo que aprobaste: descárgalo, copia el caption y publícalo.",
         "publicados": "Lo que aprobaste y ya está (o va) a la tienda.",
         "nopaso": "Videos que la validación descartó, con el motivo. Si crees que alguno sí servía, mándalo otra vez.",
         "rechazados": "Lo que rechazaste tú, con tu motivo. No vuelve a aparecer."}


def _estado(f):
    return str(f.get("estado") or "").upper().strip()


def compacta(f):
    """Tarjeta corta para publicados, no pasaron, rechazados y resultados de búsqueda."""
    ic, nom = ESTADOS.get(_estado(f), ("•", _estado(f).capitalize() or "Sin estado"))
    motivo = str(f.get("motivo_rechazo") or "").strip()
    links = "".join(f'<a href="{_e(u)}" target="_blank">{t}</a>' for t, u in
                    (("🎬 Video", f.get("video")), ("📦 Proveedor", f.get("proveedor_link"))) if u)
    foto = f.get("foto_producto") or f.get("imagen")
    return f"""<article class="c">
<div class="top">{f'<img src="{_e(foto)}" loading="lazy">' if foto else ''}<div>
<h3>Nº {_e(f.get("id"))} · {_e(f.get("producto") or "sin nombre")}</h3>
<p><span class="tag">{ic} {_e(nom)}</span> <small style="display:inline">{_e(f.get("fecha") or "")}
{(" · puntaje " + _e(f.get("puntaje"))) if f.get("puntaje") else ""}{(" · $" + _e(f.get("precio_cop")) + " COP") if f.get("precio_cop") else ""}</small></p>
{f'<p class="mo">{_e(motivo[:300])}</p>' if motivo else ''}<p class="ln">{links}</p></div></div></article>"""


def buscar(filas, q):
    q = str(q or "").strip().lower().lstrip("nº#").strip()
    if not q:
        return []
    campos = ("id", "producto", "video", "proveedor_link", "motivo_rechazo", "motivo_ia", "estado", "fecha")
    return [f for f in filas if any(q in str(f.get(k) or "").lower() for k in campos)][:80]


def pagina(filas, vista="manual", decidir=None, base="", videos=None, q=""):
    """filas: TODAS las del tablero (cualquier estado). Pestañas ordenadas + buscador sobre todo."""
    grupos = {k: [] for k, _ in PESTANAS}
    grupos["videos"] = list(videos or [])
    for f in filas:
        e = _estado(f) or "PENDIENTE"
        if e == "PENDIENTE":
            try:
                d = json.loads(f.get("detalle") or "{}")
            except ValueError:
                d = {}
            grupos[origen(f, d)].append(f)
        elif e in ("APROBADO", "PUBLICADO"):
            grupos["publicados"].append(f)
        elif e in ("NO PASÓ", "NO PASO", "ENCARGADO"):
            grupos["nopaso"].append(f)
        elif e == "RECHAZADO":
            grupos["rechazados"].append(f)
    vista = vista if vista in grupos else "manual"
    tabs = "".join(f'<a href="{base}?v={k}" class="{"on" if k == vista and not q else ""}">{t} <b>{len(grupos[k])}</b></a>'
                   for k, t in PESTANAS)
    caja = (f'<form class="bus" action="{base}" method="get"><input type="search" name="q" value="{_e(q)}" '
            f'placeholder="🔎 Buscar: nombre, Nº, link de TikTok o AliExpress, motivo…"><button>Buscar</button></form>')
    if q:
        res = buscar(filas, q)
        nota = f'{len(res)} resultado(s) para "{q}"'
        cuerpo = "".join((tarjeta(f, decidir) if _estado(f) == "PENDIENTE" else compacta(f)) for f in res) \
            or '<p class="vacio">No encontré nada con eso</p>'
    elif vista == "videos":
        nota = NOTAS[vista]
        cuerpo = "".join(tarjeta_video(x) for x in grupos["videos"]) or '<p class="vacio">Todavía no hay videos editados</p>'
    elif vista in ("manual", "automatico"):
        nota = NOTAS[vista]
        cuerpo = "".join(tarjeta(f, decidir) for f in grupos[vista]) or '<p class="vacio">Nada esperando aquí 🙌</p>'
    else:
        nota = NOTAS[vista]
        cuerpo = "".join(compacta(f) for f in grupos[vista][:60]) or '<p class="vacio">Nada aquí todavía</p>'
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Panel · Hogariva</title><style>{CSS}</style></head><body><header><h1>Hogariva · Panel</h1><p>{_e(nota)}</p></header>
{caja}<nav>{tabs}</nav><main>{cuerpo}</main>{JS}</body></html>"""
