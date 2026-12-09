# Blueprint Maestro V8.0 · Fase 2 · Base de datos

PostgreSQL 16 + pgvector. Todo vive en el esquema `bm`.

| Archivo | Qué tiene |
| --- | --- |
| `001_esquema.sql` | Tablas, tipos, cola de tareas, registro de errores, datos iniciales (países y topes de gasto) |
| `002_vistas.sql` | Cálculos deterministas: gasto contra tope, finanzas por producto y país, margen y ROAS de equilibrio, regla de reinversión de ticket alto, embudo, errores abiertos |
| `prueba.sql` | 15 comprobaciones de las reglas del Blueprint; falla si alguna no se cumple |

Instalar y probar en una base vacía:

```bash
createdb bm
psql -v ON_ERROR_STOP=1 -d bm -f 001_esquema.sql -f 002_vistas.sql -f prueba.sql
```

`prueba.sql` deja datos de ejemplo: en producción se instalan solo los dos primeros archivos.

## Reglas que el esquema hace cumplir

- Un dato desconocido es `NULL`, nunca 0: si falta el envío, el margen sale vacío en vez de inventarse.
- Nada se duplica: tareas, productos de Shopify, ventas y conversiones tienen clave única.
- La cola de tareas vive en PostgreSQL: un worker por tarea, reintentos con espera creciente, recuperación si un worker se cae, cola de errores después del máximo.
- La publicidad de un producto de ticket alto solo se autoriza con sus propias ganancias y dentro de un presupuesto aprobado (`autorizar_publicidad`).
- Antes de llamar a una IA de pago, el worker pregunta `puede_gastar('ia', monto)`.
- Una regla "confirmada" necesita al menos 2 confirmaciones.

## Tablas

`paises`, `tasas_cambio`, `proveedores`, `productos` (+ `productos_historial`), `ofertas_proveedor`, `precios_pais`, `videos`, `productos_videos`, `verificaciones_cruce`, `comentarios`, `tareas`, `errores`, `gasto_servicios`, `topes_servicios`, `movimientos`, `presupuestos`, `campanas`, `eventos_lead`, `experimentos`, `conocimiento`, `auditoria`.
