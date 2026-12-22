"""Cerebro de Vocero CRM (Luis, 14-dic): Vocero es la bandeja (Instagram, TikTok y WhatsApp en un solo lugar, con
pipeline de ventas) y NUESTRO asistente contesta (el que conoce el catálogo, los precios y las reglas de Hogariva).

Contrato de Vocero (specs/021-despacho-estandar): cuando una clienta escribe, Vocero hace POST a
/vocero/dispatch con el turno firmado (HMAC-SHA256 del cuerpo crudo con BOT_API_KEY). Se responde 200 rápido y la
respuesta sale después por POST {VOCERO_URL}/api/bot/messages con X-API-Key. Si el asistente no sabe, pasa a persona
(/api/bot/handoff) y le avisa a Luis por Telegram.
"""
import hashlib
import hmac
import json
import os
import threading

import requests

VOCERO_URL = os.environ.get("VOCERO_URL", "http://vocero:3000")


def firma_ok(cuerpo: bytes, cabecera: str, llave: str) -> bool:
    if not llave or not cabecera or not cabecera.startswith("sha256="):
        return False
    esperado = hmac.new(llave.encode(), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperado, cabecera.split("=", 1)[1])


def texto_del_turno(d):
    """Lo que la clienta dijo en la ráfaga, en un solo texto (los adjuntos se nombran para que el asistente sepa)."""
    partes = []
    for m in d.get("messages") or []:
        t = (m.get("text") or m.get("caption") or "").strip()
        if m.get("type") not in (None, "text") and not t:
            t = {"image": "[mandó una foto]", "audio": "[mandó un audio]", "video": "[mandó un video]"}.get(m.get("type"), "[adjunto]")
        if t:
            partes.append(t)
    return "\n".join(partes)


class CerebroVocero:
    def __init__(self, asistente, almacen, llave=None, url=None, sesion=None, avisar=None):
        self.asis, self.a = asistente, almacen
        self.llave = llave if llave is not None else os.environ.get("BOT_API_KEY", "")
        self.url = (url or VOCERO_URL).rstrip("/")
        self.s = sesion or requests
        self.avisar = avisar

    def _post(self, ruta, cuerpo):
        return self.s.post(self.url + ruta, json=cuerpo, headers={"X-API-Key": self.llave}, timeout=30)

    def _lead(self, usuario, contacto):
        """22-dic: el video que comentó. El comentario se guardó con su id de la red ("55") y aquí llega como "ig:55":
        antes no se encontraban y el asistente no sabía de cuál producto hablaba."""
        ident = str(contacto.get("identity") or "")
        for u in (usuario, ident, ident.split(":", 1)[-1]):
            ld = self.a.ultimo_lead(u) if u else None
            if ld:
                return ld
        return None

    def atender(self, d):
        """Contesta un turno. Devuelve lo que hizo (para pruebas y registro)."""
        if d.get("type"):  # eventos que no son un turno (conversation.deleted): nada que contestar
            return {"hecho": "evento " + str(d["type"])}
        conv = (d.get("conversation") or {})
        cid, contacto = conv.get("id"), d.get("contact") or {}
        usuario = "vocero:" + str(contacto.get("identity") or contacto.get("id") or cid)
        if not cid or not self.a.primera_vez("vocero:" + str(d.get("dispatchId"))):
            return {"hecho": "repetido"}
        texto = texto_del_turno(d)
        if not texto:
            return {"hecho": "sin texto"}
        mid = self.a.mensaje(usuario, "entra", texto)
        if not conv.get("windowOpen", True):
            return {"hecho": "ventana cerrada"}
        try:
            self._post("/api/bot/typing", {"conversationId": cid})
        except Exception:
            pass
        r = self.asis.responder(texto, self.a.historial(usuario)[:-1], self._lead(usuario, contacto),
                                contacto.get("displayName") or "")
        self._post("/api/bot/messages", {"conversationId": cid, "text": r["respuesta"], "dispatchId": d.get("dispatchId"),
                                         "dropIfSuperseded": True})
        self.a.mensaje(usuario, "sale", r["respuesta"], r.get("respuesta_es") or "")
        if hasattr(self.a, "traducir"):
            self.a.traducir(mid, r.get("traduccion") or "")
        if r.get("escalar"):
            self._post("/api/bot/handoff", {"conversationId": cid, "reason": "modelo"})
            if self.avisar:
                trad = f"\n🇪🇸 En español: {r['traduccion'][:300]}" if r.get("traduccion") else ""
                sug = (f"\n\n✍️ Respuesta lista para copiar y pegar en Vocero:\n{r['sugerencia']}" if r.get("sugerencia") else "")
                self.avisar(f"🙋 Vocero ({conv.get('channel')}): {contacto.get('displayName') or 'una clienta'} necesita una "
                            f"persona — {r.get('motivo') or 'el asistente no supo'}.\nElla dijo: {texto[:300]}{trad}{sug}\n"
                            "Contesta desde la bandeja de Vocero.")
        return {"hecho": "contestado", "escalar": bool(r.get("escalar"))}

    def recibir(self, cuerpo: bytes, firma: str):
        """(código, cuerpo) para el webhook. Contesta en segundo plano: Vocero espera solo 20 s."""
        if not firma_ok(cuerpo, firma, self.llave):
            return 401, {"error": "firma inválida"}
        try:
            d = json.loads(cuerpo)
        except ValueError:
            return 400, {"error": "json inválido"}
        threading.Thread(target=self._seguro, args=(d,), daemon=True).start()
        return 200, {"ok": True}

    def _seguro(self, d):
        try:
            self.atender(d)
        except Exception as e:  # nunca deja a la clienta sin nadie: pasa a persona
            try:
                cid = (d.get("conversation") or {}).get("id")
                if cid:
                    self._post("/api/bot/handoff", {"conversationId": cid, "reason": "error"})
            except Exception:
                pass
            if self.avisar:
                self.avisar(f"⚠️ El asistente de Vocero falló ({str(e)[:120]}); la conversación pasó a persona.")
