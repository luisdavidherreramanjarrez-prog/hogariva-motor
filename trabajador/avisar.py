"""Avisos directos a Luis por Telegram cuando termina algo importante (sin esperar a que pregunte).

Usa el mismo bot de Hermes solo para ENVIAR (sendMessage); no lee mensajes, así que no choca con Hermes.
Si no hay token configurado, no hace nada.
"""
import os
import re

import requests

PAISES_OK = {"validado": "✅", "sourcing pedido": "⏳"}


def texto(tipo, ok, r, mensaje="", datos=None):
    """El mensaje para Luis, o None si esa tarea no merece aviso."""
    r = r or {}
    if tipo == "retro":
        return r.get("texto") if ok and r.get("avisar") else None
    if tipo == "descubrir":
        if not ok:
            return f"🔎 La búsqueda nueva falló: {(mensaje or r.get('nota') or '')[:200]}. Se reintenta sola."
        els = r.get("elegidos") or []
        if not els:
            from collections import Counter
            motivos = Counter(r.get("motivos") or {}) or Counter(
                re.sub(r"\s*\(.*", "", str(d.get("motivo") or "")) for d in r.get("descartes") or [] if d.get("motivo"))
            top = " · ".join(f"{m}: {n}" for m, n in motivos.most_common(3))
            return ("🔎 Búsqueda nueva terminada: hoy ningún producto pasó (" + str(r.get("nota") or "")[:200] + ")."
                    + (f"\nPor qué no pasaron: {top}" if top else ""))
        lineas = [f"🔎 Búsqueda nueva: {len(els)} productos en tendencia con video nuevo. Van a validación estricta (no se publica nada solo):"]
        for x in els[:6]:
            ae = f" · {x['pedidos_ae']:,} pedidos en AliExpress".replace(",", ".") if x.get("pedidos_ae") else ""
            rel = " · (relleno de testeo: quedó cerca)" if x.get("relleno") else ""
            if x.get("intencion") is not None:
                rel = f" · {x['intencion']}% de {x.get('comentarios')} comentarios quieren comprar" + rel
            if x.get("videos") is not None:  # búsqueda al revés: producto de AliExpress + videos del mismo producto
                ped = f" · {int(x['pedidos']):,} pedidos".replace(",", ".") if x.get("pedidos") else ""
                lineas.append(f"• {str(x.get('producto'))[:90]}{ped} · {len(x.get('videos') or [])} videos del mismo producto")
                continue
            lineas.append(f"• {x.get('producto')} · tendencia {x.get('e1')} · viralidad {x.get('e3')}{ae}{rel}\n  {x.get('url')}")
        return "\n".join(lineas)
    if tipo == "validar_links" and ok:
        g = [x for x in r.get("gestor") or [] if not x.get("reintentar")]
        if not g:
            return None
        if (datos or {}).get("semana"):
            # 16-dic (Luis): "¿qué quiere decir 19/100?" — el puntaje de la validación vieja no aplica a los productos
            # de la semana: aquí la validación solo sube el producto con su proveedor
            if any(x.get("estado") in PAISES_OK for x in g):
                return ("🗓️ Producto de la semana validado con su proveedor. Se aprueba solo y sube a la tienda; "
                        "te aviso con ✅ producto listo. No tienes que hacer nada.")
            return "⚠️ Producto de la semana: " + str(g[0].get("motivo") or g[0].get("estado"))[:200]
        buenos = [x for x in g if x.get("estado") in PAISES_OK]
        lineas = [f"🧪 Validación terminada: {len(buenos)} de {len(g)} pasaron."]
        for x in g[:8]:
            icono = PAISES_OK.get(x.get("estado"), "✗")
            lineas.append(f"{icono} {str(x.get('motivo') or x.get('estado'))[:140]}")
        if buenos:
            lineas.append("Abajo te mando cada producto con su foto, proveedor, presupuesto y botones para decidir. También están en el panel → Revisar.")
        return "\n".join(lineas)
    if tipo == "publicar_video" and ok:
        return "📲 Video publicado: " + str(r.get("nota") or "")[:200]
    return None


CAMPOS = ("id", "producto", "puntaje", "precio_cop", "video", "imagen", "foto_producto", "proveedor_link", "costo_usd",
          "envio_usd", "intencion", "detalle")


def fichas_pendientes(links):
    """Los productos recién validados que esperan decisión (tabla de n8n), con todo lo que muestra el panel."""
    try:
        from trabajador import n8n_tablas
        ids = [m.group(1) for l in links for m in [re.search(r"/video/(\d+)", str(l or ""))] if m]
        if not ids:
            return []
        with n8n_tablas.conectar() as db:
            fs = n8n_tablas.filas(db, "Candidatos supervisor", "upper(coalesce(estado, '')) = 'PENDIENTE'", limite=200)
        return [{k: str(f.get(k) or "") for k in CAMPOS} for f in fs if any(i in str(f.get("video") or "") for i in ids)][:6]
    except Exception:
        return []


def _cop(x):
    try:
        return "$" + f"{int(float(x)):,}".replace(",", ".")
    except (TypeError, ValueError):
        return ""


def ficha(f, base=None, clave=None):
    """(foto, texto, botones) de un producto, como la tarjeta del panel: proveedor, presupuesto y decidir ahí mismo."""
    import json
    try:
        d = json.loads(f.get("detalle") or "{}")
    except ValueError:
        d = {}
    precio = d.get("precio_todos_cop") or f.get("precio_cop")
    origen = {"manual": "🖐 Manual (lo mandaste tú)", "automatico": "🤖 Búsqueda automática"}.get(d.get("origen"), "")
    pq = d.get("paquete_venta") or {}
    conteo = (pq.get("conteo") or {})
    compra = (f" · 🛒 {conteo['intencion']}% de {conteo.get('total')} comentarios quieren comprar" if conteo.get("total") else
              f" · 🛒 {f['intencion']}% quieren comprar" if f.get("intencion") else "")
    if conteo.get("total") is not None and int(conteo.get("total") or 0) < 20:
        compra += f"\n⚠️ Solo {conteo.get('total')} comentarios: ese % no es confiable"
    if isinstance(pq.get("intencion_icp_porcentaje"), (int, float)):
        compra += f" · 👩 {pq['intencion_icp_porcentaje']}% son mujeres 30+ que quieren"
    if d.get("instagram_sin_verificar"):
        compra += "\n⚠ INSTAGRAM SIN VERIFICAR: no se pudo confirmar que no esté en Instagram. Revísalo tú antes de aprobar"
    if d.get("proveedor_por_confirmar"):
        compra += "\n🔎 PROVEEDOR POR CONFIRMAR: la IA no lo confirmó al 100%. Compara la foto del proveedor con el video antes de aprobar"
    ls = [f"🆕 Nº {f['id']} · {f['producto']}" + (f"\n{origen}" if origen else ""), f"⭐ Puntaje {f.get('puntaje') or '?'}/100" + compra]
    pres = []
    if f.get("costo_usd"):
        pres.append(f"producto {f['costo_usd']} USD")
    if f.get("envio_usd"):
        pres.append(f"envío a México {f['envio_usd']} USD")
    if pres or precio:
        ls.append("💰 Presupuesto: " + " + ".join(pres) + (" + ganancia $50.000 + 4% de pago" if pres else "")
                  + (f" → precio en la tienda {_cop(precio)} COP" if precio else ""))
    co = d.get("colombia") or {}
    if co.get("precio_cop"):
        ls.append(f"🇨🇴 Colombia: {_cop(co['precio_cop'])} COP · llega en {co.get('dias', '?')} días")
    if d.get("envios") and not d.get("ofertas"):
        ls.append("🌎 " + str(d["envios"])[:300])
    if d.get("ofertas"):
        ls.append(f"🌎 Se vende en {len(d['ofertas'])} países (precios y ganancias abajo 👇)")
    if d.get("alerta_costo"):
        ls.append("⚠️ " + str(d["alerta_costo"])[:150])
    ls.append("Tú decides si el precio es razonable. También puedes escribirle a Hermes: aprobar " + str(f.get("id")))
    botones = [[{"text": "🎬 Video", "url": f["video"]}] if f.get("video", "").startswith("http") else []]
    if f.get("proveedor_link", "").startswith("http"):
        botones[0].append({"text": "📦 Proveedor", "url": f["proveedor_link"]})
    rk = os.environ.get("REVISAR_CLAVE", "")
    if base and len(rk) >= 32 and f.get("id"):  # página propia: decide y muestra "✅ Aprobado" o "❌ Rechazado" claro
        u = f"{base}/revisar/{rk}/decidir?id={f['id']}"
        botones.append([{"text": "✅ Aprobar y publicar", "url": u + "&a=aprobar&v=0"}])
        botones.append([{"text": "❌ Precio alto", "url": u + "&a=rechazar&m=precio+alto"},
                        {"text": "❌ Fuera del nicho", "url": u + "&a=rechazar&m=fuera+del+nicho"}])
        botones.append([{"text": "❌ Video malo", "url": u + "&a=rechazar&m=video+malo"},
                        {"text": "❌ No me convence", "url": u + "&a=rechazar&m=no+me+convence"}])
    foto = f.get("foto_producto") if f.get("foto_producto", "").startswith("http") else f.get("imagen", "")
    return (foto if foto.startswith("http") else None), "\n".join(ls)[:1000], [b for b in botones if b]


def ofertas_mensaje(f):
    """Segundo mensaje de la tarjeta: las 4 ofertas por país (Lleva 1, Lleva 2, Bienvenida −8%, Lleva 3)."""
    import json
    try:
        ofs = json.loads(f.get("detalle") or "{}").get("ofertas") or []
    except ValueError:
        ofs = []
    if not ofs:
        return None
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "motor"))
    import radar
    return (f"💰 Nº {f['id']} · {f['producto']} — presupuesto por país (ganas = lo que te queda después del producto, "
            "el envío y el 4% de pago):\n\n" + "\n\n".join(radar.ofertas_texto(o) for o in ofs))[:4000]


def enviar_ficha(foto, txt, botones):
    """True = Telegram la recibió (o puede que sí: se cortó esperando). False = Telegram dijo que no.
    Telegram tarda en bajar fotos de AliExpress: si se corta la espera, la tarjeta igual suele llegar, así que NO se
    reenvía (antes se reenviaba cada 3 minutos y llegaba repetida)."""
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_HOME_CHANNEL")
    if not (token and chat):
        return False
    marca = {"inline_keyboard": botones} if botones else None
    if foto:
        try:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendPhoto",
                              json={"chat_id": chat, "photo": foto, "caption": txt, **({"reply_markup": marca} if marca else {})},
                              timeout=90)
            if r.ok:
                return True
        except requests.exceptions.Timeout:
            return True
        except Exception:
            pass
    try:
        return requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                             json={"chat_id": chat, "text": txt, "disable_web_page_preview": True,
                                   **({"reply_markup": marca} if marca else {})}, timeout=60).ok
    except requests.exceptions.Timeout:
        return True
    except Exception:
        return False


SQL_AVISADAS = "CREATE TABLE IF NOT EXISTS bm.fichas_avisadas (id bigint PRIMARY KEY, fecha timestamptz NOT NULL DEFAULT now())"


def fichas_nuevas(db_bm, limite=6):
    """Productos en Revisar (PENDIENTE) que todavía no se mandaron por Telegram, vengan de donde vengan."""
    from trabajador import n8n_tablas
    db_bm.execute(SQL_AVISADAS)
    db_bm.execute("ALTER TABLE bm.fichas_avisadas ADD COLUMN IF NOT EXISTS fallas int NOT NULL DEFAULT 0")
    db_bm.execute("ALTER TABLE bm.fichas_avisadas ADD COLUMN IF NOT EXISTS enviado boolean NOT NULL DEFAULT true")
    ya = {r[0] for r in db_bm.execute("SELECT id FROM bm.fichas_avisadas WHERE enviado OR fallas >= 3").fetchall()}
    with n8n_tablas.conectar() as db:
        fs = n8n_tablas.filas(db, "Candidatos supervisor", "upper(coalesce(estado, '')) = 'PENDIENTE'", limite=50)
    # 16-dic: los productos de la semana se aprueban solos: no se manda tarjeta con botones (confundía)
    try:
        semana = {r[0] for r in db_bm.execute("SELECT video_id FROM bm.semana_videos").fetchall()}
    except Exception:
        semana = set()
    return [{k: str(x.get(k) or "") for k in CAMPOS} for x in reversed(fs) if int(x["id"]) not in ya
            and not any(v and v in str(x.get("video") or "") for v in semana)][:limite]


def mandar_fichas_nuevas():
    """Tarea periódica: una tarjeta por cada producto nuevo en Revisar + su presupuesto por país.
    Se anota apenas Telegram la recibe (nunca llega repetida); si Telegram dice que no, se reintenta máximo 3 veces."""
    from trabajador import cola
    base = os.environ.get("PANEL_BASE") or (os.environ.get("MEDIOS_URL") or "").rsplit("/medios", 1)[0]
    clave = os.environ.get("HG_CLAVE")
    n = 0
    with cola.conectar() as db:
        for f in fichas_nuevas(db):
            i = int(f["id"])
            try:
                ok = enviar_ficha(*ficha(f, base or None, clave))
            except Exception:
                ok = False
            if ok:  # se anota apenas Telegram la recibe: lo de después (presupuesto) nunca hace que se repita
                db.execute("INSERT INTO bm.fichas_avisadas (id, enviado) VALUES (%s, true) "
                           "ON CONFLICT (id) DO UPDATE SET enviado = true", (i,))
                try:
                    enviar(ofertas_mensaje(f))
                except Exception:
                    pass
                n += 1
            else:  # Telegram dijo que no: se reintenta en otra vuelta, máximo 3 veces
                db.execute("INSERT INTO bm.fichas_avisadas (id, enviado, fallas) VALUES (%s, false, 1) "
                           "ON CONFLICT (id) DO UPDATE SET fallas = bm.fichas_avisadas.fallas + 1", (i,))
    return n


def enviar(msg):
    """Mensaje de texto a Luis por Telegram. Lo usan el resumen de tareas, la vigilancia, los pedidos y los videos."""
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_HOME_CHANNEL")
    if not (msg and token and chat):
        return False
    try:
        return requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                             json={"chat_id": chat, "text": msg[:4000], "disable_web_page_preview": True}, timeout=20).ok
    except Exception:
        return False


def tarea(tipo, ok, r, mensaje="", datos=None):
    try:
        return enviar(texto(tipo, ok, r, mensaje, datos))
    except Exception:
        return False
