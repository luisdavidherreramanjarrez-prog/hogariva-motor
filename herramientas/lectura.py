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

SOLO_LECTURA = [s.estado_general, s.errores_recientes, s.tarea, s.lo_que_aprendi, s.cadena_videos, s.busqueda_nueva,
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


if __name__ == "__main__":
    if len(CLAVE) < 32:
        raise SystemExit("LECTURA_CLAVE falta o es muy corta (mínimo 32 caracteres)")
    lectura.run(transport="streamable-http")
