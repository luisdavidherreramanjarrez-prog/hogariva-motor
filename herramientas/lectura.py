"""Conector de SOLO LECTURA para Claude (el asistente de Luis en claude.ai).

Para que Claude revise el sistema por su cuenta (errores completos, tareas, búsqueda, finanzas) sin capturas.
- Solo herramientas que leen: ninguna aprueba, publica, encola, gasta ni borra.
- Se publica en https://<dominio>/lectura/<LECTURA_CLAVE>/mcp. La clave larga y secreta en la dirección es la
  protección; si se filtra, se cambia LECTURA_CLAVE en el .env y la dirección vieja deja de funcionar.
"""
import os

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from herramientas import servidor as s

CLAVE = os.environ.get("LECTURA_CLAVE", "")
RUTA = f"/lectura/{CLAVE}/mcp"

lectura = FastMCP("hogariva-lectura", host="0.0.0.0", port=8301, stateless_http=True, json_response=True,
                  streamable_http_path=RUTA,
                  transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
                  instructions="Sistema Hogariva de Luis, solo lectura. Datos reales; si algo no está, dilo. "
                               "Para cambiar algo, Luis usa Telegram (Hermes) o el panel.")

SOLO_LECTURA = [s.estado_general, s.errores_recientes, s.tarea, s.lo_que_aprendi, s.cadena_videos, s.productos_semana,
                s.paquete_venta, s.gasto_ia, s.finanzas_productos, s.candidatos_pendientes, s.revisar_webs]
for f in SOLO_LECTURA:
    lectura.add_tool(f)


@lectura.tool()
def detalle_tarea(id: int) -> dict:
    """Todo lo de una tarea: datos de entrada, resultado completo y los errores registrados con su mensaje entero."""
    with s._bm() as db:
        t = s._filas(db, "SELECT id, tipo, estado::text AS estado, intentos, creada, actualizado, datos, resultado "
                         "FROM tareas WHERE id = %s", (int(id),))
        e = s._filas(db, "SELECT fecha, clase::text AS clase, codigo, mensaje, evidencia FROM errores WHERE tarea_id = %s "
                         "ORDER BY fecha DESC LIMIT 5", (int(id),))
    return {"tarea": t[0] if t else None, "errores": e}


@lectura.tool()
def tareas_recientes(horas: int = 24, tipo: str = "", estado: str = "", limite: int = 30) -> dict:
    """Tareas de la cola de las últimas horas, filtrables por tipo (descubrir, validar_links, preparar_video...) y estado
    (pendiente, en_curso, hecha, en_espera, error, muerta)."""
    cond, params = ["creada > now() - make_interval(hours => %s)"], [max(1, min(int(horas), 24 * 14))]
    if tipo:
        cond.append("tipo = %s")
        params.append(tipo)
    if estado:
        cond.append("estado::text = %s")
        params.append(estado)
    with s._bm() as db:
        fs = s._filas(db, f"SELECT id, tipo, estado::text AS estado, intentos, creada, actualizado, "
                          f"left(coalesce(resultado->>'nota', ''), 200) AS nota FROM tareas WHERE {' AND '.join(cond)} "
                          f"ORDER BY id DESC LIMIT %s", (*params, max(1, min(int(limite), 100))))
    return {"tareas": fs}


@lectura.tool()
def vigilancia() -> dict:
    """Último estado de cada pieza vigilada (tienda, panel, herramientas, memoria, base, disco, cola) y desde cuándo."""
    with s._bm() as db:
        try:
            return {"piezas": s._filas(db, "SELECT nombre, ok, fallas, detalle, desde FROM bm.vigilancia ORDER BY ok, nombre")}
        except Exception as e:
            return {"error": f"la vigilancia todavía no ha corrido: {str(e)[:100]}"}


# ---------- Página Revisar (manual / automático) y decisiones con confirmación clara ----------
# Ruta propia con su clave (REVISAR_CLAVE), separada del conector: el conector sigue siendo solo lectura.
REVISAR = os.environ.get("REVISAR_CLAVE", "")


def _html(t, code=200):
    from starlette.responses import HTMLResponse
    return HTMLResponse(t, status_code=code)


if len(REVISAR) >= 32:
    @lectura.custom_route(f"/revisar/{REVISAR}/", methods=["GET"], include_in_schema=False)
    async def pagina_revisar(request):
        """21-dic (Luis: "cambio total del panel"): la entrada SIEMPRE es el panel de Estados Unidos, con cualquier
        pestaña vieja (?v=semana, ?v=videos…). El panel viejo de Colombia vive aparte en /colombia/."""
        import asyncio
        from herramientas import panel_usa
        try:
            datos = await asyncio.to_thread(panel_usa.leer)
        except Exception as e:
            return _html(f"<p>No pude leer el panel: {html_escape(str(e)[:200])}</p>", 500)
        try:
            return _html(panel_usa.pagina(datos, base=f"/revisar/{REVISAR}/", t=request.query_params.get("t", "inicio"),
                                          c=request.query_params.get("c")))
        except Exception as e:
            return _html(f"<p>No pude dibujar esta sección: {html_escape(str(e)[:200])}</p>", 500)

    @lectura.custom_route(f"/revisar/{REVISAR}/propios", methods=["POST"], include_in_schema=False)
    async def subir_propio(request):
        """22-dic (Luis): sube un video nuestro. Llega por partes a la base: nunca se carga entero en memoria."""
        import asyncio
        from starlette.responses import JSONResponse
        from trabajador import propios, usa
        q, db, pid = request.query_params, await asyncio.to_thread(usa.conectar), None
        try:
            pid = await asyncio.to_thread(propios.crear, db, q.get("producto", ""), q.get("titulo", ""), q.get("formato", ""),
                                          q.get("gancho", ""), q.get("texto", ""), float(q.get("duracion") or 0), q.get("ia") != "0")
            buf, n, total = bytearray(), 0, 0
            async for parte in request.stream():
                buf += parte
                total += len(parte)
                if total > propios.MAX_MB * 1_000_000:
                    raise ValueError(f"pesa más de {propios.MAX_MB} MB")
                if len(buf) >= 2_000_000:
                    await asyncio.to_thread(propios.guardar_parte, db, pid, n, bytes(buf))
                    buf, n = bytearray(), n + 1
            if buf:
                await asyncio.to_thread(propios.guardar_parte, db, pid, n, bytes(buf))
            await asyncio.to_thread(propios.terminar, db, pid)
            return JSONResponse({"ok": True, "id": pid})
        except Exception as e:
            if pid:
                await asyncio.to_thread(db.execute, "DELETE FROM bm.propios WHERE id=%s AND estado='subiendo'", (pid,))
            print("subir video propio:", repr(e)[:200], flush=True)
            return JSONResponse({"error": str(e)[:140] if isinstance(e, ValueError) else "algo falló al guardarlo"}, status_code=400)
        finally:
            await asyncio.to_thread(db.close)

    @lectura.custom_route(f"/revisar/{REVISAR}/propios/quitar", methods=["POST"], include_in_schema=False)
    async def quitar_propio(request):
        import asyncio
        from starlette.responses import JSONResponse
        from trabajador import propios, usa
        pid = request.query_params.get("id", "")
        if not pid.isdigit():
            return JSONResponse({"error": "falta el número"}, status_code=400)
        def quitar():
            with usa.conectar() as db:
                return propios.retirar(db, int(pid))
        return JSONResponse({"ok": await asyncio.to_thread(quitar)})

    @lectura.custom_route(f"/revisar/{REVISAR}/colombia/", methods=["GET"], include_in_schema=False)
    async def pagina_colombia(request):
        """El panel viejo (Colombia, sistema de la semana), sin borrar nada."""
        from trabajador import n8n_tablas
        from herramientas import revisar
        with n8n_tablas.conectar() as db:
            fs = n8n_tablas.filas(db, "Candidatos supervisor", "\"createdAt\" > now() - interval '90 days'", limite=1500)
        fs = [{k: (str(v) if v is not None else "") for k, v in f.items()} for f in fs]
        vista = request.query_params.get("v", "inicio")
        tienda, ventas, extra = datos_tienda()
        vids = revisar.videos_listos(os.environ.get("MEDIOS_DIR", "/medios"), ids=extra.get("ids_semana"))
        return _html(revisar.pagina(fs, vista, decidir=f"/revisar/{REVISAR}/decidir", base=f"/revisar/{REVISAR}/colombia/", videos=vids,
                                    q=request.query_params.get("q", ""), tienda=tienda, ventas=ventas, extra=extra,
                                    aviso=request.query_params.get("aviso", "")))

    @lectura.custom_route(f"/revisar/{REVISAR}/ensayo", methods=["GET"], include_in_schema=False)
    async def pagina_ensayo(request):
        """17-dic: el reporte de la prueba de volumen (modo ensayo, solo lectura)."""
        import asyncio
        from trabajador import ensayo
        try:
            rs = await asyncio.to_thread(ensayo.resultados)
        except Exception as e:
            return _html(f"<p>No pude leer el ensayo: {html_escape(str(e)[:200])}</p>", 500)
        return _html(ensayo.pagina(rs))

    @lectura.custom_route(f"/revisar/{REVISAR}/simulacro", methods=["GET"], include_in_schema=False)
    async def pagina_simulacro(request):
        """17-dic: el simulacro de una semana (modo ensayo, solo lectura)."""
        import asyncio
        from trabajador import simulacro
        try:
            datos = await asyncio.to_thread(simulacro.leer)
        except Exception as e:
            return _html(f"<p>No pude leer el simulacro: {html_escape(str(e)[:200])}</p>", 500)
        return _html(simulacro.pagina(datos))

    @lectura.custom_route(f"/revisar/{REVISAR}/shop", methods=["GET"], include_in_schema=False)
    async def pagina_ensayo_shop(request):
        """17-dic: el ensayo de TikTok Shop (modo prueba, solo lectura)."""
        import asyncio
        from trabajador import ensayo_shop
        try:
            datos = await asyncio.to_thread(ensayo_shop.leer)
        except Exception as e:
            return _html(f"<p>No pude leer el ensayo: {html_escape(str(e)[:200])}</p>", 500)
        return _html(ensayo_shop.pagina(datos))

    @lectura.custom_route(f"/revisar/{REVISAR}/usa", methods=["GET"], include_in_schema=False)
    async def pagina_ensayo_usa(request):
        """18-dic: el ensayo de Estados Unidos (modo prueba, solo lectura)."""
        import asyncio
        from trabajador import ensayo_usa
        try:
            datos = await asyncio.to_thread(ensayo_usa.leer)
        except Exception as e:
            return _html(f"<p>No pude leer el ensayo: {html_escape(str(e)[:200])}</p>", 500)
        try:  # 23-dic: la búsqueda nueva, con la foto del proveedor al lado de cada video
            from trabajador import busqueda_exacta
            nueva = await asyncio.to_thread(lambda: busqueda_exacta.pagina(
                ensayo_usa.conectar(), activar_url=f"/revisar/{REVISAR}/usa/activar"))
        except Exception:
            nueva = ""
        return _html(ensayo_usa.pagina(datos).replace("<h2>", nueva + "<h2>", 1) if nueva else ensayo_usa.pagina(datos))

    @lectura.custom_route(f"/revisar/{REVISAR}/usa/activar", methods=["POST"], include_in_schema=False)
    async def activar_producto(request):
        """23-dic: Luis aprueba un producto validado y entra de una vez a la tienda y a la fila."""
        import asyncio
        from urllib.parse import parse_qs
        from starlette.responses import RedirectResponse
        from trabajador import busqueda_exacta, ensayo_usa
        q = parse_qs((await request.body()).decode("utf-8", "replace"))
        if q.get("auto"):
            await asyncio.to_thread(lambda: busqueda_exacta.encender(ensayo_usa.conectar(), q["auto"][0] == "si"))
            return RedirectResponse(f"/revisar/{REVISAR}/usa", status_code=303)
        try:
            ok, que = await asyncio.to_thread(lambda: busqueda_exacta.activar(
                ensayo_usa.conectar(), q.get("version", [""])[0], q.get("producto", [""])[0]))
        except Exception as e:
            ok, que = False, str(e)[:160]
        if not ok:
            return _html(f"<p>No lo activé: {html_escape(que)}</p><p><a href='/revisar/{REVISAR}/usa'>Volver</a></p>", 409)
        return RedirectResponse(f"/revisar/{REVISAR}/usa", status_code=303)

    @lectura.custom_route(f"/revisar/{REVISAR}/colombia/accion", methods=["GET"], include_in_schema=False)
    @lectura.custom_route(f"/revisar/{REVISAR}/accion", methods=["GET"], include_in_schema=False)
    async def accion(request):
        """Mandar links a validar o arrancar la búsqueda automática (lo mismo que Hermes con encolar_tarea)."""
        import asyncio
        from urllib.parse import quote
        from starlette.responses import RedirectResponse
        q = request.query_params
        if q.get("t") == "validar":
            r = await asyncio.to_thread(s.encolar_tarea, "validar_links", " ".join(q.get("links", "").split()), "desde el panel")
            aviso = (f"Listo: mandé {len(r.get('links', '').split()) or 'los'} link(s) a validar (tarea #{r['id']})." if r.get("id")
                     else "No mandé nada: " + str(r.get("error") or "esa tarea ya estaba en la cola"))
        elif q.get("t") == "pedido":
            r = await asyncio.to_thread(s.registrar_pedido_ae, q.get("id", ""), q.get("ae", ""))
            aviso = (f"Listo: pedido {r['pedido']} con AliExpress {r['ae_pedido']}. La guía pasa sola a Shopify cuando despachen."
                     if r.get("ok") else "No guardé: " + str(r.get("error")))
            return RedirectResponse(f"/revisar/{REVISAR}/colombia/?v=pedidos&aviso={quote(aviso)}", status_code=303)
        elif q.get("t") == "buscar":
            r = await asyncio.to_thread(s.proponer_productos_semana)
            aviso = (f"Listo: estoy buscando los productos ganadores de la semana (tarea #{r['id']}). La lista llega a Telegram "
                     "y a la pestaña Semana en 30 a 60 minutos.") if r.get("id") else "No pude arrancarla: " + str(r.get("error"))
        else:
            aviso = "Acción desconocida"
        return RedirectResponse(f"/revisar/{REVISAR}/colombia/?v=mandar&aviso={quote(aviso)}", status_code=303)

    @lectura.custom_route(f"/revisar/{REVISAR}/decidir", methods=["GET"], include_in_schema=False)
    async def decidir(request):
        import asyncio
        q = request.query_params
        try:
            r = await asyncio.to_thread(s.decidir_producto, int(q.get("id", "0")), q.get("a", ""), q.get("m", ""))
        except Exception as e:
            r = {"error": str(e)[:200]}
        ok = not r.get("error")
        titulo = ("✅ Aprobado: se publica en la tienda en 1-2 minutos" if q.get("a") == "aprobar" else
                  f"❌ Rechazado ({q.get('m', '')}): el sistema aprende de esto") if ok else "⚠️ No se pudo"
        detalle = html_escape(r.get("producto") or "") if ok else html_escape(r.get("error", ""))
        return _html(f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<body style="font-family:system-ui;padding:24px;background:#f6f2ee"><h2>{titulo}</h2><p>Nº {html_escape(q.get('id', ''))} · {detalle}</p>
<p><a href="/revisar/{REVISAR}/" style="display:inline-block;padding:12px 16px;background:#222;color:#fff;border-radius:10px;text-decoration:none">
Volver a Revisar</a></p><p style="color:#777">Ya puedes cerrar esta página y volver a Telegram.</p></body>""", 200 if ok else 400)


def datos_tienda():
    """(productos activos con precios verificados, ventas por producto, extra) desde la base. Si algo aún no existe
    (la revisión de precios no ha corrido), devuelve vacío y el panel lo explica."""
    tienda, ventas, extra = [], {}, {}
    try:
        with s._bm() as db:
            tienda = s._filas(db, "SELECT shopify_id, titulo, handle, imagen, proveedor, costo_usd::float AS costo_usd, precios, "
                                  "paises, stock, accion, nota, revisado, unidades, proveedor_link, trafico FROM bm.precios_tienda ORDER BY titulo")
    except Exception:
        try:  # antes de la primera revisión con visitas (16-dic) la tabla no tiene la columna trafico
            with s._bm() as db:
                tienda = s._filas(db, "SELECT shopify_id, titulo, handle, imagen, proveedor, costo_usd::float AS costo_usd, precios, "
                                      "paises, stock, accion, nota, revisado, unidades, proveedor_link FROM bm.precios_tienda ORDER BY titulo")
        except Exception:
            try:
                with s._bm() as db:
                    tienda = s._filas(db, "SELECT shopify_id, titulo, handle, imagen, proveedor, costo_usd::float AS costo_usd, "
                                          "precios, paises, stock, accion, nota, revisado FROM bm.precios_tienda ORDER BY titulo")
            except Exception:
                tienda = []
    try:
        with s._bm() as db:
            for v in s._filas(db, """SELECT p.shopify_id, max(p.nombre) AS titulo,
                    count(*) FILTER (WHERE m.tipo = 'venta') AS ventas,
                    coalesce(sum(m.monto_cop) FILTER (WHERE m.tipo = 'venta'), 0)::float AS ingresos,
                    CASE WHEN bool_or(m.monto_cop IS NULL) THEN NULL ELSE sum(m.monto_cop)::float END AS ganancia
                    FROM bm.movimientos m JOIN bm.productos p ON p.id = m.producto_id
                    WHERE p.shopify_id IS NOT NULL GROUP BY p.shopify_id"""):
                ventas[v["shopify_id"]] = v
    except Exception:
        ventas = {}
    if tienda:  # 16-dic (Luis): ventas y "lo que más vende" solo de los productos que hoy están en la tienda
        activos = {p.get("shopify_id") for p in tienda}
        ventas = {k: v for k, v in ventas.items() if k in activos}
    try:  # 16-dic: "Videos listos" solo con los videos del sistema de la semana
        with s._bm() as db:
            extra["ids_semana"] = [r["video_id"] for r in s._filas(db, "SELECT video_id FROM bm.semana_videos")]
    except Exception:
        extra["ids_semana"] = None
    try:
        with s._bm() as db:
            extra["avisos"] = s._filas(db, "SELECT id, creada, tipo, producto, texto, link FROM bm.notificaciones "
                                           "ORDER BY creada DESC LIMIT 100")
    except Exception:
        extra["avisos"] = []
    try:
        with s._bm() as db:
            extra["tareas"] = s._filas(db, "SELECT id, tipo, estado::text AS estado, creada, left(coalesce(resultado->>'nota', ''), 160) AS nota "
                                           "FROM tareas WHERE tipo IN ('validar_links', 'semana_proponer', 'semana_publicar') AND creada > now() - interval '3 days' "
                                           "ORDER BY id DESC LIMIT 12")
    except Exception:
        extra["tareas"] = []
    try:
        with s._bm() as db:
            extra["pedidos"] = s._filas(db, "SELECT pedido_id, pedido, ae_pedido, guia, despachado, nota FROM bm.pedidos_proveedor "
                                            "WHERE actualizado > now() - interval '60 days' ORDER BY despachado, actualizado DESC LIMIT 60")
    except Exception:
        extra["pedidos"] = []
    try:
        from trabajador import semana
        extra["semana"] = semana.estado()
    except Exception as e:
        extra["semana"] = {"error": f"el sistema de la semana todavía no ha corrido: {str(e)[:80]}"}
    try:
        g = s.gasto_ia()
        extra.update(gasto_ia=g.get("mes_usd"), tope_ia=g.get("tope_usd", 4), gasto_origen=g.get("por_origen") or [],
                     gasto_hoy=g.get("hoy_usd"), apify=g.get("apify_resultados_mes"), apify_tope=g.get("apify_tope_mes"))
    except Exception:
        pass
    return tienda, ventas, extra


def html_escape(x):
    import html
    return html.escape(str(x))


if __name__ == "__main__":
    if len(CLAVE) < 32:
        raise SystemExit("LECTURA_CLAVE falta o es muy corta (mínimo 32 caracteres)")
    lectura.run(transport="streamable-http")
