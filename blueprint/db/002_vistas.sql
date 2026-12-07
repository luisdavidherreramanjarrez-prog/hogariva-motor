-- =====================================================================
-- Blueprint Maestro V8.0 · Fase 2 · Cálculos deterministas (sección 7.2)
-- Las cuentas se hacen aquí, en SQL verificable, no "a ojo" por una IA.
-- =====================================================================
SET search_path = bm, public;

-- Gasto del mes por grupo de servicio contra su tope ---------------------
CREATE VIEW v_gasto_mes AS
SELECT t.servicio,
       t.tope_mensual_usd,
       coalesce(sum(g.monto_usd), 0)                         AS gastado_usd,
       t.tope_mensual_usd - coalesce(sum(g.monto_usd), 0)    AS disponible_usd
FROM topes_servicios t
LEFT JOIN gasto_servicios g
  ON g.servicio = t.servicio AND g.fecha >= date_trunc('month', now())
GROUP BY t.servicio, t.tope_mensual_usd;

-- ¿Puedo gastar este monto sin pasar el tope? (un worker lo pregunta ANTES de llamar a una IA de pago)
CREATE FUNCTION puede_gastar(p_servicio text, p_monto_usd numeric) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT coalesce((SELECT disponible_usd >= p_monto_usd FROM v_gasto_mes WHERE servicio = p_servicio), false);
$$;

-- Resultado por producto y país (solo movimientos confirmados) ------------
CREATE VIEW v_finanzas_producto AS
SELECT p.id AS producto_id, p.nombre, p.linea, m.pais,
       sum(m.monto_cop) FILTER (WHERE m.tipo = 'venta')                              AS ventas_cop,
       -sum(m.monto_cop) FILTER (WHERE m.tipo IN ('costo_producto','envio','impuesto','arancel',
                                                  'comision_pago','comision_shopify','cumplimiento')) AS costos_cop,
       -sum(m.monto_cop) FILTER (WHERE m.tipo = 'publicidad')                         AS publicidad_cop,
       -sum(m.monto_cop) FILTER (WHERE m.tipo IN ('devolucion','reembolso','contracargo')) AS devoluciones_cop,
       sum(m.monto_cop)                                                               AS ganancia_cop,
       count(*) FILTER (WHERE m.tipo = 'venta')                                       AS pedidos,
       count(*) FILTER (WHERE m.monto_cop IS NULL)                                    AS movimientos_sin_convertir
FROM productos p
JOIN movimientos m ON m.producto_id = p.id AND m.confirmado
GROUP BY p.id, p.nombre, p.linea, m.pais;

-- Margen de contribución por pedido y ROAS de equilibrio, desde precios_pais
-- (NULL si falta un dato: no se inventa un costo)
CREATE VIEW v_unidad_economica AS
SELECT pp.producto_id, pp.pais, pp.moneda,
       pp.precio_lleva1,
       pp.costo_producto + pp.costo_envio + coalesce(pp.impuestos, 0)            AS costo_puesto,
       pp.precio_lleva1 - (pp.costo_producto + pp.costo_envio + coalesce(pp.impuestos, 0)) AS margen_unidad,
       round(100 * (pp.precio_lleva1 - (pp.costo_producto + pp.costo_envio + coalesce(pp.impuestos, 0)))
             / nullif(pp.precio_lleva1, 0), 1)                                     AS margen_pct,
       -- ROAS de equilibrio = precio / margen: por debajo de esto la publicidad pierde plata
       round(pp.precio_lleva1 / nullif(pp.precio_lleva1 - (pp.costo_producto + pp.costo_envio
             + coalesce(pp.impuestos, 0)), 0), 2)                                  AS roas_equilibrio,
       -- CPA máximo = lo más que se puede pagar en anuncios por una venta sin perder
       pp.precio_lleva1 - (pp.costo_producto + pp.costo_envio + coalesce(pp.impuestos, 0)) AS cpa_maximo,
       pp.confianza, pp.fuente, pp.fecha
FROM precios_pais pp;

-- Regla 7.4: la publicidad de un producto de ticket alto solo sale de SUS ganancias
CREATE VIEW v_reinversion_alto AS
SELECT p.id AS producto_id, p.nombre,
       coalesce(sum(m.monto_cop) FILTER (WHERE m.tipo <> 'publicidad'), 0)   AS ganancia_antes_publicidad_cop,
       coalesce(-sum(m.monto_cop) FILTER (WHERE m.tipo = 'publicidad'), 0)   AS publicidad_gastada_cop,
       coalesce(sum(m.monto_cop), 0)                                          AS disponible_para_reinvertir_cop,
       count(*) FILTER (WHERE m.monto_cop IS NULL)                            AS movimientos_sin_convertir
FROM productos p
LEFT JOIN movimientos m ON m.producto_id = p.id AND m.confirmado
WHERE p.linea = 'alto'
GROUP BY p.id, p.nombre;

-- ¿Se autoriza esta inversión en publicidad? Sí solo si: el producto es de ticket alto,
-- todos sus movimientos están convertidos, tiene ganancia propia suficiente y cabe en su presupuesto vigente.
CREATE FUNCTION autorizar_publicidad(p_producto bigint, p_monto_cop numeric)
RETURNS TABLE (autorizado boolean, motivo text) LANGUAGE plpgsql STABLE AS $$
DECLARE r v_reinversion_alto; tope numeric; gastado numeric;
BEGIN
  SELECT * INTO r FROM v_reinversion_alto WHERE producto_id = p_producto;
  IF NOT FOUND THEN RETURN QUERY SELECT false, 'no es un producto de ticket alto'; RETURN; END IF;
  IF r.movimientos_sin_convertir > 0 THEN
    RETURN QUERY SELECT false, 'hay movimientos sin convertir a COP: no se puede saber la ganancia real'; RETURN; END IF;
  IF r.disponible_para_reinvertir_cop < p_monto_cop THEN
    RETURN QUERY SELECT false, format('solo hay %s COP de ganancia propia disponible', r.disponible_para_reinvertir_cop); RETURN; END IF;
  SELECT pr.tope_cop INTO tope FROM presupuestos pr
   WHERE pr.producto_id = p_producto AND pr.periodo @> current_date ORDER BY pr.id DESC LIMIT 1;
  IF tope IS NULL THEN RETURN QUERY SELECT false, 'no hay presupuesto autorizado vigente para este producto'; RETURN; END IF;
  SELECT coalesce(-sum(m.monto_cop), 0) INTO gastado FROM movimientos m
   JOIN presupuestos pr ON pr.producto_id = m.producto_id AND pr.periodo @> m.fecha::date
   WHERE m.producto_id = p_producto AND m.tipo = 'publicidad' AND pr.periodo @> current_date;
  IF gastado + p_monto_cop > tope THEN
    RETURN QUERY SELECT false, format('pasaría el presupuesto: %s + %s > %s COP', gastado, p_monto_cop, tope); RETURN; END IF;
  RETURN QUERY SELECT true, 'autorizado';
END $$;

-- Embudo por producto: en qué etapa se pierden las visitas (fase 9) -------
CREATE VIEW v_embudo AS
SELECT producto_id, etapa, count(DISTINCT sesion) AS sesiones
FROM eventos_lead
GROUP BY producto_id, etapa;

-- Errores sin resolver agrupados, para el panel (fase 3) -------------------
CREATE VIEW v_errores_abiertos AS
SELECT servicio, proceso, clase, count(*) AS veces, max(fecha) AS ultimo, (array_agg(mensaje ORDER BY fecha DESC))[1] AS ultimo_mensaje
FROM errores WHERE resuelto IS NULL
GROUP BY servicio, proceso, clase
ORDER BY ultimo DESC;
