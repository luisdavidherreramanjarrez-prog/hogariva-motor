"""Avisos directos a Luis por Telegram cuando termina algo importante (sin esperar a que pregunte).

Usa el mismo bot de Hermes solo para ENVIAR (sendMessage); no lee mensajes, así que no choca con Hermes.
Si no hay token configurado, no hace nada.
"""
import os
import re

import requests

PAISES_OK = {"validado": "✅", "sourcing pedido": "⏳"}


def texto(tipo, ok, r, mensaje=""):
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
            lineas.append(f"• {x.get('producto')} · tendencia {x.get('e1')} · viralidad {x.get('e3')}{ae}{rel}\n  {x.get('url')}")
        return "\n".join(lineas)
    if tipo == "validar_links" and ok:
        g = [x for x in r.get("gestor") or [] if not x.get("reintentar")]
        if not g:
            return None
        buenos = [x for x in g if x.get("estado") in PAISES_OK]
        lineas = [f"🧪 Validación terminada: {len(buenos)} de {len(g)} pasaron."]
        for x in g[:8]:
            icono = PAISES_OK.get(x.get("estado"), "✗")
            lineas.append(f"{icono} {str(x.get('motivo') or x.get('estado'))[:140]}")
        if buenos:
            fichas = fichas_pendientes([x.get("link") for x in buenos])
            for f in fichas:
                lineas.append(f"\n🆕 Nº {f['id']} · {f['producto']} · puntaje {f['puntaje']}/100"
                              + (f" · ${int(float(f['precio_cop'])):,} COP".replace(",", ".") if f.get("precio_cop") else "")
                              + f"\n  video: {f['video']}\n  foto: {f['imagen']}")
            if fichas:
                n = fichas[0]["id"]
                lineas.append(f"\nPara decidir escríbele a Hermes: \"aprobar {n}\" o \"rechazar {n} motivo\". También puedes usar el panel → Revisar.")
            else:
                lineas.append("Los que pasaron te esperan en el panel → Revisar.")
        return "\n".join(lineas)
    if tipo == "publicar_video" and ok:
        return "📲 Video publicado: " + str(r.get("nota") or "")[:200]
    return None


def fichas_pendientes(links):
    """Número, nombre, puntaje y foto de los productos recién validados que esperan decisión (tabla de n8n)."""
    try:
        from trabajador import n8n_tablas
        ids = [m.group(1) for l in links for m in [re.search(r"/video/(\d+)", str(l or ""))] if m]
        if not ids:
            return []
        with n8n_tablas.conectar() as db:
            fs = n8n_tablas.filas(db, "Candidatos supervisor", "upper(coalesce(estado, '')) = 'PENDIENTE'", limite=200)
        return [{k: str(f.get(k) or "") for k in ("id", "producto", "puntaje", "precio_cop", "video", "imagen")}
                for f in fs if any(i in str(f.get("video") or "") for i in ids)][:6]
    except Exception:
        return []


def enviar(msg):
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_HOME_CHANNEL")
    if not (msg and token and chat):
        return False
    try:
        return requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                             json={"chat_id": chat, "text": msg[:4000], "disable_web_page_preview": True}, timeout=20).ok
    except Exception:
        return False


def tarea(tipo, ok, r, mensaje=""):
    try:
        return enviar(texto(tipo, ok, r, mensaje))
    except Exception:
        return False
