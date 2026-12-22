"""Comentarios de Instagram y Facebook por Zernio (Luis, 14-dic: "¿a los que comentan también se les envía mensaje?").

Sí: cuando alguien comenta un reel (PRECIO, INFO, LINK, QUIERO... o la palabra del video), Zernio nos avisa
(evento comment.received), y se le manda:
  - por privado (DM): saludo + la tarjeta del producto (beneficios, precios, envío gratis y link con foto);
  - en público: una respuesta corta y variada ("¡Te escribí por DM! 💛").
Cada comentario admite UNA respuesta privada en los 7 días siguientes (regla de Instagram).
Lo que ella conteste por DM llega a Vocero y lo atiende el asistente.

Zernio (API v1): POST /inbox/comments/{postId}/{commentId}/private-reply {accountId, message}
                  POST /inbox/comments/{postId} {accountId, message, commentId}
Webhook: POST /webhooks/settings {name, url, events, secret, isActive, accountIds}; firma x-zernio-signature (HMAC-SHA256
hex del cuerpo crudo con el secreto).
"""
import hashlib
import hmac
import os

import requests

API = os.environ.get("ZERNIO_API_V1", "https://zernio.com/api/v1")
NOMBRE_WEBHOOK = "hogariva-comentarios"


def firma_ok(cuerpo: bytes, firma: str, secreto: str) -> bool:
    if not secreto or not firma:
        return False
    esperado = hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperado, firma.strip().lower())


def _primero(d, *llaves):
    for k in llaves:
        if isinstance(d, dict) and d.get(k) not in (None, ""):
            return d[k]
    return None


def convertir(evento):
    """El aviso de Zernio en la forma que ya entiende Ventas._comentario (la de Meta) + lo que Zernio necesita."""
    data = evento.get("data") if isinstance(evento.get("data"), dict) else evento
    c = data.get("comment") if isinstance(data.get("comment"), dict) else data
    autor = _primero(c, "author", "from", "user") or {}
    post = data.get("post") if isinstance(data.get("post"), dict) else {}
    cuenta = data.get("account") if isinstance(data.get("account"), dict) else {}
    cid = _primero(c, "id", "commentId", "platformCommentId")
    post_id = _primero(c, "postId") or _primero(post, "id", "_id") or _primero(data, "postId")
    post_red = _primero(c, "platformPostId") or _primero(post, "platformPostId") or _primero(data, "platformPostId")
    return {
        "id": str(cid) if cid else None,
        "text": _primero(c, "text", "message", "content") or "",
        "propio": autor.get("isOwnAccount") is True if isinstance(autor, dict) else False,
        "from": {"id": str(_primero(autor, "id", "platformUserId") or ""), "username": _primero(autor, "username", "name") or ""},
        "media": {"id": str(post_red or post_id or "")},
        "_zernio": {"post": str(post_id or post_red or ""), "post_red": str(post_red or ""),
                    "cuenta": str(_primero(cuenta, "accountId", "id", "_id") or _primero(c, "accountId") or _primero(data, "accountId") or ""),
                    "usuario": str(_primero(cuenta, "username") or ""),
                    "plataforma": str(_primero(cuenta, "platform") or _primero(c, "platform") or _primero(data, "platform") or "instagram").lower()},
    }


class InstagramZernio:
    """Misma cara que ventas.nucleo.Instagram (respuesta_privada, responder_comentario), pero por Zernio."""

    def __init__(self, llave=None, sesion=None):
        self.llave = llave if llave is not None else os.environ.get("ZERNIO_KEY", "")
        self.s = sesion or requests
        self.ig_id = None
        self._donde = {}  # comentario → (post, cuenta)

    def recordar(self, valor):
        z = valor.get("_zernio") or {}
        self._donde[valor.get("id")] = (z.get("post_red") or z.get("post"), z.get("cuenta"))  # Zernio pide el id de la red

    def _post(self, ruta, cuerpo):
        r = self.s.post(API + ruta, json=cuerpo, headers={"Authorization": f"Bearer {self.llave}"}, timeout=30)
        if r.status_code >= 400:
            try:
                d = r.json()
            except ValueError:
                d = {}
            raise RuntimeError(f"Zernio {r.status_code}: {str(d.get('error') or d.get('message') or d)[:160]}")
        return r.json() if getattr(r, "content", b"") else {}

    def respuesta_privada(self, comentario_id, texto):
        post, cuenta = self._donde.get(comentario_id, (None, None))
        return self._post(f"/inbox/comments/{post}/{comentario_id}/private-reply", {"accountId": cuenta, "message": texto})

    def responder_comentario(self, comentario_id, texto):
        post, cuenta = self._donde.get(comentario_id, (None, None))
        return self._post(f"/inbox/comments/{post}", {"accountId": cuenta, "message": texto, "commentId": comentario_id})

    def mensaje(self, usuario_id, texto):
        raise RuntimeError("los DMs los atiende Vocero")


def registrar_webhook(url, secreto, llave=None, sesion=None):
    """Da de alta (o actualiza) el aviso de comentarios en Zernio, limitado a nuestras cuentas. Devuelve el id."""
    llave = llave if llave is not None else os.environ.get("ZERNIO_KEY", "")
    s = sesion or requests
    h = {"Authorization": f"Bearer {llave}"}
    cuentas = []
    try:
        d = s.get(API + "/accounts", headers=h, timeout=30).json()
        lista = d if isinstance(d, list) else d.get("accounts") or d.get("data") or []
        cuentas = [str(x.get("_id") or x.get("id")) for x in lista if str(x.get("platform") or "").lower() in ("instagram", "facebook", "tiktok")]
    except Exception:
        pass
    try:
        ws = s.get(API + "/webhooks/settings", headers=h, timeout=30).json()
        ws = ws if isinstance(ws, list) else ws.get("webhooks") or ws.get("data") or []
    except Exception:
        ws = []
    previo = next((w for w in ws if w.get("name") == NOMBRE_WEBHOOK), None)
    cuerpo = {"name": NOMBRE_WEBHOOK, "url": url, "events": ["comment.received", "message.received"], "secret": secreto, "isActive": True,
              **({"accountIds": cuentas} if cuentas else {})}
    if previo:
        cuerpo["webhookId"] = previo.get("_id") or previo.get("id")
    r = s.request("PUT" if previo else "POST", API + "/webhooks/settings", json=cuerpo, headers=h, timeout=30)
    if r.status_code >= 400:
        raise RuntimeError(f"Zernio no aceptó el aviso de comentarios ({r.status_code})")
    d = r.json() if getattr(r, "content", b"") else {}
    return ((d.get("webhook") or {}).get("_id")) or cuerpo.get("webhookId")
