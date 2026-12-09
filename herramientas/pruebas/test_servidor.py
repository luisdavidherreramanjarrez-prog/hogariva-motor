"""Prueba de punta a punta contra PostgreSQL local: Hermes llama las herramientas por MCP con la clave."""
import asyncio, os, sys, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("PRUEBA_PG"), reason="necesita PostgreSQL local (PRUEBA_PG=1)")


def test_herramientas_por_mcp():
    os.environ.update(HERRAMIENTAS_CLAVE="secreta", PG_CLAVE="x", PG_HOST="/tmp")
    import psycopg
    from trabajador import cola
    cola.conectar = lambda: psycopg.connect(host="/tmp", port=55432, dbname="hogariva", user="hogariva",
                                            options="-c search_path=bm,public", autocommit=True)
    from herramientas import servidor
    servidor._n8n = lambda: psycopg.connect(host="/tmp", port=55432, dbname="n8n", user="hogariva", autocommit=True)
    import uvicorn
    envuelta, inner = servidor.app()

    async def app(scope, receive, send):
        return await (inner if scope["type"] == "lifespan" else envuelta)(scope, receive, send)
    srv = uvicorn.Server(uvicorn.Config(app, port=8391, log_level="error"))
    threading.Thread(target=srv.run, daemon=True).start()
    time.sleep(2)
    import requests
    assert requests.post("http://127.0.0.1:8391/mcp", json={}).status_code == 401

    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    async def usar():
        async with streamablehttp_client("http://127.0.0.1:8391/mcp", headers={"Authorization": "Bearer secreta"}) as (r, w, _):
            async with ClientSession(r, w) as s:
                await s.initialize()
                nombres = sorted(t.name for t in (await s.list_tools()).tools)
                est = await s.call_tool("estado_general", {"horas": 24})
                mal = await s.call_tool("encolar_tarea", {"tipo": "publicar_shopify"})
                bien = await s.call_tool("encolar_tarea", {"tipo": "validar_links", "links": "https://www.tiktok.com/@a/video/1 x"})
                return nombres, est, mal, bien
    nombres, est, mal, bien = asyncio.run(usar())
    srv.should_exit = True
    assert nombres == ["cadena_videos", "candidatos_pendientes", "encolar_tarea", "errores_recientes", "estado_general", "lo_que_aprendi", "revisar_webs", "tarea"]
    texto = est.content[0].text
    assert "PANEL" in texto and "flujos_encendidos" in texto
    assert "no permitido" in mal.content[0].text
    assert '"id"' in bien.content[0].text
