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
from ventas import zernio_comentarios as zc
from ventas.social import Social


def crear_app(ventas=None, verify_token=None, app_secret=None, cerebro=None):
    verify_token = verify_token if verify_token is not None else os.environ.get("VERIFY_TOKEN", "")
    app_secret = app_secret if app_secret is not None else os.environ.get("APP_SECRET", "")
    if ventas is None:
        ventas = Ventas(Almacen(os.environ.get("VENTAS_DB", "/datos/ventas.db")),
                        Productos(os.environ.get("MEDIOS_DIR", "/medios")),
                        Instagram(os.environ.get("IG_TOKEN", ""), os.environ.get("IG_ID", "")),
                        asistente=Asistente(Catalogo(os.path.join(os.environ.get("MEDIOS_DIR", "/medios"),
                                                         "catalogo_usa.json" if os.environ.get("MERCADO", "US").upper() == "US"
                                                         else "catalogo.json"))))
    if cerebro is None:
        cerebro = CerebroVocero(getattr(ventas, "asis", None), getattr(ventas, "a", None), avisar=avisar_luis)
    app = FastAPI(title="Hogariva · Ventas", docs_url=None, redoc_url=None)
    secreto_z = os.environ.get("ZERNIO_WEBHOOK_SECRET", "")
    ventas_z = Ventas(ventas.a, ventas.p, zc.InstagramZernio(), asistente=getattr(ventas, "asis", None)) \
        if os.environ.get("ZERNIO_KEY") and hasattr(ventas, "a") else None

    es_usa = os.environ.get("MERCADO", "US").upper() == "US"
    social = Social(ventas_z) if ventas_z and es_usa and getattr(ventas_z, "asis", None) else None
    if social and os.environ.get("DOMINIO"):  # 22-dic: Emma aprende de sus conversaciones reales (una vez al día, IA gratis)
        from ventas import aprender, asistente
        aprender.en_fondo(ventas_z.a, asistente.ia, avisar_luis)
    guardia = None
    if social:  # 22-dic (Luis: "ninguno que no pueda solucionarse en 5 minutos y automático")
        from ventas.guardia import Guardia
        guardia = Guardia(social, avisar_luis, registrar=lambda: zc.registrar_webhook(
            f"https://{os.environ.get('DOMINIO', '')}/zernio/webhook", secreto_z))
        if os.environ.get("DOMINIO") and secreto_z:
            guardia.en_fondo()

    def _fondo(f, *args):
        """Zernio espera máximo 5 s: se le contesta ya y se atiende en segundo plano (queda en el registro)."""
        import threading

        def correr():
            try:
                print("social:", json.dumps(f(*args), ensure_ascii=False)[:400], flush=True)
            except Exception as e:
                print("social falló:", repr(e)[:300], flush=True)
                avisar_luis(f"⚠️ Emma falló contestando en redes ({str(e)[:160]}). Revisa los comentarios y mensajes tú.")
        threading.Thread(target=correr, daemon=True).start()

    @app.post("/zernio/webhook")
    async def zernio(request: Request):
        """Comentarios de Instagram y Facebook por Zernio: respuesta privada con la tarjeta del producto + respuesta pública."""
        cuerpo = await request.body()
        if not zc.firma_ok(cuerpo, request.headers.get("x-zernio-signature", ""), secreto_z):
            return Response("firma inválida", status_code=401)
        try:
            ev = json.loads(cuerpo)
        except ValueError:
            return Response("json inválido", status_code=400)
        if ev.get("test") is True:
            return {"ok": True, "hecho": "prueba"}
        if ev.get("event") == "message.received" and social:  # 22-dic: los DM de las cuentas nuevas (antes, Vocero)
            _fondo(social.mensaje, ev)
            return {"ok": True, "hecho": "atendiendo mensaje"}
        if ev.get("event") != "comment.received" or ventas_z is None:
            return {"ok": True, "hecho": "ignorado"}
        valor = zc.convertir(ev)
        if valor["_zernio"]["plataforma"] not in ("instagram", "facebook") or not valor["id"]:  # 22-dic: también Facebook
            return {"ok": True, "hecho": "no es un comentario de Instagram ni de Facebook"}
        if social:
            data = ev.get("data") if isinstance(ev.get("data"), dict) else ev
            _fondo(social.comentario, valor, data.get("comment") if isinstance(data.get("comment"), dict) else {})
            return {"ok": True, "hecho": "atendiendo comentario"}
        return {"ok": True, "hecho": ventas_z._comentario(valor)}

    @app.on_event("startup")
    def registrar_zernio():
        dominio = os.environ.get("DOMINIO", "")
        if os.environ.get("ZERNIO_KEY") and secreto_z and dominio:
            import threading
            def alta():
                try:
                    zc.registrar_webhook(f"https://{dominio}/zernio/webhook", secreto_z)
                except Exception as e:
                    print("no pude dar de alta el aviso de comentarios en Zernio:", str(e)[:150], flush=True)
            threading.Thread(target=alta, daemon=True).start()

    @app.post("/vocero/dispatch")
    async def vocero(request: Request):
        """Vocero CRM le pasa cada turno de una clienta (Instagram, TikTok, WhatsApp) a nuestro asistente."""
        crudo = await request.body()
        if social:  # 22-dic: Instagram y Facebook ya los contesta Emma por Zernio: nunca dos respuestas
            try:
                canal = str((json.loads(crudo).get("conversation") or {}).get("channel") or "").lower()
            except (ValueError, AttributeError):
                canal = ""
            if canal in ("instagram", "facebook", "messenger", "ig", "fb"):
                return {"ok": True}
        codigo, cuerpo = cerebro.recibir(crudo, request.headers.get("X-Vocero-Signature", ""))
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

    @app.post("/meta/toque")
    async def toque(request: Request):
        """22-dic: la tienda avisa qué duda tocó una visita (sin datos personales). Siempre contesta igual."""
        from ventas import toques
        try:
            if 0 < int(request.headers.get("content-length") or 0) <= 600:
                toques.guardar(ventas.a.db, (await request.body()).decode("utf-8", "ignore"))
        except Exception as e:
            print("toque:", repr(e)[:150], flush=True)
        return Response(status_code=204, headers={"Access-Control-Allow-Origin": "https://hogariva.shop"})

    @app.get("/panel/toques")
    def panel_toques(request: Request):
        """22-dic: qué dudas tocan en la tienda, para la sección Vías del panel."""
        from ventas import toques
        clave = os.environ.get("REVISAR_CLAVE", "")
        if len(clave) < 32 or request.headers.get("x-clave") != clave:
            return Response(status_code=404)
        a = getattr(ventas, "a", None)
        return toques.resumen(a.db) if a else {}

    @app.get("/panel/mensajes")
    def panel_mensajes(request: Request):
        """21-dic: las conversaciones con su traducción al español, para el panel de Luis (red interna, con clave)."""
        clave = os.environ.get("REVISAR_CLAVE", "")
        if len(clave) < 32 or request.headers.get("x-clave") != clave:
            return Response(status_code=404)
        a = getattr(ventas, "a", None)
        return {"conversaciones": a.conversaciones() if a and hasattr(a, "conversaciones") else []}

    @app.get("/panel/leads")
    def panel_leads(request: Request):
        """21-dic: leads (comentarios con palabra clave) y personas que escribieron, por producto, para el panel."""
        clave = os.environ.get("REVISAR_CLAVE", "")
        if len(clave) < 32 or request.headers.get("x-clave") != clave:
            return Response(status_code=404)
        a = getattr(ventas, "a", None)
        if not a:
            return {"productos": {}}
        filas = a.db.execute("SELECT coalesce(producto, ''), count(*), count(DISTINCT usuario) FROM leads GROUP BY 1").fetchall()
        # 22-dic: personas que pidieron el link en cada publicación (para calificar nuestros videos)
        vids = a.db.execute("SELECT media_id, count(DISTINCT usuario) FROM leads WHERE coalesce(media_id,'') <> '' GROUP BY 1").fetchall()
        return {"productos": {p: {"leads": n, "personas": u} for p, n, u in filas if p}, "videos": {str(m): n for m, n in vids}}

    @app.get("/panel/personas")
    def panel_personas(request: Request):
        """22-dic: cada persona que escribió o pidió el link: de dónde vino, por cuál producto y en qué va."""
        clave = os.environ.get("REVISAR_CLAVE", "")
        if len(clave) < 32 or request.headers.get("x-clave") != clave:
            return Response(status_code=404)
        a = getattr(ventas, "a", None)
        return {"personas": a.personas() if a and hasattr(a, "personas") else []}

    @app.get("/panel/voces")
    def panel_voces(request: Request):
        """21-dic: qué escriben nuestras clientas de cada producto (para la escucha del mercado). Sin nombres ni
        usuarios, y sin correos, teléfonos ni números de pedido."""
        import re
        clave = os.environ.get("REVISAR_CLAVE", "")
        if len(clave) < 32 or request.headers.get("x-clave") != clave:
            return Response(status_code=404)
        a = getattr(ventas, "a", None)
        if not a:
            return {"productos": {}}
        filas = a.db.execute("SELECT producto, texto FROM leads WHERE coalesce(producto,'') <> '' UNION ALL "
                             "SELECT (SELECT l.producto FROM leads l WHERE l.usuario = m.usuario ORDER BY l.fecha DESC LIMIT 1), "
                             "m.texto FROM mensajes m WHERE m.sentido = 'entra' LIMIT 3000").fetchall()
        out = {}
        for p, t in filas:
            if p and t:
                t = re.sub(r"\S+@\S+|#?\+?\d[\d\s().-]{3,}\d", " ", str(t))
                out.setdefault(p, []).append(t[:300])
        return {"productos": out}

    @app.get("/salud")
    def salud():
        """Lo mira el vigilante del servidor cada 5 minutos: si no responde bien, reinicia a Emma."""
        ok = guardia is None or guardia.vivo()
        return Response(json.dumps({"ok": ok, "leads": ventas.a.contar("leads"), "mensajes": ventas.a.contar("mensajes")}),
                        status_code=200 if ok else 503, media_type="application/json")

    return app


app = crear_app() if os.environ.get("VENTAS_ARRANCAR", "1") == "1" else None
