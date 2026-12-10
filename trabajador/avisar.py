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
    if tipo == "descubrir":
        if not ok:
            return f"🔎 La búsqueda nueva falló: {(mensaje or r.get('nota') or '')[:200]}. Se reintenta sola."
        els = r.get("elegidos") or []
        if not els:
            from collections import Counter
            motivos = Counter(re.sub(r"\s*\(.*", "", str(d.get("motivo") or "")) for d in r.get("descartes") or [] if d.get("motivo"))
            top = " · ".join(f"{m}: {n}" for m, n in motivos.most_common(3))
            return ("🔎 Búsqueda nueva terminada: hoy ningún producto pasó (" + str(r.get("nota") or "")[:200] + ")."
                    + (f"\nPor qué no pasaron: {top}" if top else ""))
        lineas = [f"🔎 Búsqueda nueva: {len(els)} productos en tendencia con video nuevo. Van a validación estricta (no se publica nada solo):"]
        for x in els[:6]:
            ae = f" · {x['pedidos_ae']:,} pedidos en AliExpress".replace(",", ".") if x.get("pedidos_ae") else ""
            lineas.append(f"• {x.get('producto')} · tendencia {x.get('e1')} · viralidad {x.get('e3')}{ae}\n  {x.get('url')}")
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
            lineas.append("Los que pasaron te esperan en el panel → Revisar.")
        return "\n".join(lineas)
    if tipo == "publicar_video" and ok:
        return "📲 Video publicado: " + str(r.get("nota") or "")[:200]
    return None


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
