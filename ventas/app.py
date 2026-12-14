"""Servicio web del módulo de Ventas: recibe los avisos (webhooks) de Meta.

GET  /meta/webhook   Meta verifica el servicio (hub.challenge con VERIFY_TOKEN)
POST /meta/webhook   Meta avisa comentarios y mensajes; se valida la firma con APP_SECRET
GET  /salud          estado y contadores
POST /vocero/dispatch Vocero CRM (bandeja de Instagram, TikTok y WhatsApp) le pasa cada turno al asistente (14-dic)

Variables: VERIFY_TOKEN, APP_SECRET, IG_TOKEN, IG_ID, MEDIOS_DIR, VENTAS_DB.
Correr: uvicorn ventas.app:app --host 0.0.0.0 --port 8100
"""
import json
import os

from fastapi import FastAPI, Request, Response

from ventas.asistente import Asistente, Catalogo, avisar_luis
from ventas.nucleo import Almacen, Instagram, Productos, Ventas, firma_valida
from ventas.vocero import CerebroVocero


def crear_app(ventas=None, verify_token=None, app_secret=None, cerebro=None):
    verify_token = verify_token if verify_token is not None else os.environ.get("VERIFY_TOKEN", "")
    app_secret = app_secret if app_secret is not None else os.environ.get("APP_SECRET", "")
    if ventas is None:
        ventas = Ventas(Almacen(os.environ.get("VENTAS_DB", "/datos/ventas.db")),
                        Productos(os.environ.get("MEDIOS_DIR", "/medios")),
                        Instagram(os.environ.get("IG_TOKEN", ""), os.environ.get("IG_ID", "")),
                        asistente=Asistente(Catalogo(os.path.join(os.environ.get("MEDIOS_DIR", "/medios"), "catalogo.json"))))
    if cerebro is None:
        cerebro = CerebroVocero(getattr(ventas, "asis", None), getattr(ventas, "a", None), avisar=avisar_luis)
    app = FastAPI(title="Hogariva · Ventas", docs_url=None, redoc_url=None)

    @app.post("/vocero/dispatch")
    async def vocero(request: Request):
        """Vocero CRM le pasa cada turno de una clienta (Instagram, TikTok, WhatsApp) a nuestro asistente."""
        codigo, cuerpo = cerebro.recibir(await request.body(), request.headers.get("X-Vocero-Signature", ""))
        return Response(json.dumps(cuerpo), status_code=codigo, media_type="application/json")

    @app.get("/meta/webhook")
    def verificar(request: Request):
        q = request.query_params
        if verify_token and q.get("hub.mode") == "subscribe" and q.get("hub.verify_token") == verify_token:
            return Response(q.get("hub.challenge", ""), media_type="text/plain")
        return Response("no", status_code=403)

    @app.post("/meta/webhook")
    async def recibir(request: Request):
        cuerpo = await request.body()
        if not firma_valida(cuerpo, request.headers.get("X-Hub-Signature-256", ""), app_secret):
            return Response("firma inválida", status_code=403)
        try:
            aviso = json.loads(cuerpo)
        except ValueError:
            return Response("json inválido", status_code=400)
        return {"ok": True, "hechos": ventas.procesar(aviso)}

    @app.get("/salud")
    def salud():
        return {"ok": True, "leads": ventas.a.contar("leads"), "mensajes": ventas.a.contar("mensajes")}

    return app


app = crear_app() if os.environ.get("VENTAS_ARRANCAR", "1") == "1" else None
