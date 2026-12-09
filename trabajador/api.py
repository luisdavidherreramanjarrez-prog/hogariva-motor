"""Puerta HTTP de la cola: n8n (o Hermes) crea tareas aquí en vez de llamar a GitHub."""
import hmac
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel
from trabajador import cola


class Pedido(BaseModel):
    tipo: str
    datos: dict = {}
    clave: str | None = None
    en_minutos: int = 0


def crear_app(conectar, clave_api):
    app = FastAPI(docs_url=None, redoc_url=None)

    def revisar(x_clave):
        if not x_clave or not hmac.compare_digest(x_clave, clave_api):
            raise HTTPException(401, "clave incorrecta")

    @app.post("/cola/tareas")
    def crear(p: Pedido, x_clave: str | None = Header(None)):
        revisar(x_clave)
        if p.tipo not in cola.TIPOS:
            raise HTTPException(400, f"tipo desconocido; usa uno de {sorted(cola.TIPOS)}")
        with conectar() as db:
            tid = cola.encolar(db, p.tipo, p.datos, p.clave, p.en_minutos)
        return {"id": tid, "nueva": tid is not None}

    @app.get("/cola/estado")
    def estado(x_clave: str | None = Header(None)):
        revisar(x_clave)
        with conectar() as db:
            filas = db.execute("SELECT tipo, estado::text, count(*) FROM tareas "
                               "WHERE creada > now() - interval '7 days' GROUP BY 1, 2 ORDER BY 1, 2").fetchall()
            ultimos = db.execute("SELECT id, tipo, estado::text, actualizado FROM tareas "
                                 "ORDER BY actualizado DESC LIMIT 10").fetchall()
        return {"ultimos_7_dias": [{"tipo": t, "estado": e, "cantidad": n} for t, e, n in filas],
                "recientes": [{"id": i, "tipo": t, "estado": e, "cuando": str(c)} for i, t, e, c in ultimos]}

    @app.get("/cola/salud")
    def salud():
        return {"ok": True}

    return app
