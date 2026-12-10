-- Interés compuesto por producto (decisión de Luis, 10-dic-2026)
-- Lo que genera un producto se reinvierte SOLO en ese producto: en ticket medio en videos con IA para su cuenta
-- monoproducto, en ticket alto en pauta (TikTok y Meta). Nunca con plata de otro producto. Idempotente.
SET search_path = bm, public;
ALTER TYPE tipo_movimiento ADD VALUE IF NOT EXISTS 'contenido_ia';
ALTER TABLE productos ADD COLUMN IF NOT EXISTS fase text NOT NULL DEFAULT 'testeo'
  CHECK (fase IN ('testeo', 'escalamiento', 'apagado'));
ALTER TABLE productos ADD COLUMN IF NOT EXISTS cuenta_mono text;          -- la cuenta monoproducto (ticket medio)
ALTER TABLE productos ADD COLUMN IF NOT EXISTS tasa_reinversion numeric(4,3) NOT NULL DEFAULT 1.000
  CHECK (tasa_reinversion BETWEEN 0 AND 1);                               -- 1 = se reinvierte todo lo ganado

-- Ganancia propia de cada producto y cuánto ya reinvirtió (las dos líneas)
CREATE OR REPLACE VIEW v_reinversion AS
SELECT p.id AS producto_id, p.nombre, p.linea, p.fase, p.tasa_reinversion,
       coalesce(sum(m.monto_cop) FILTER (WHERE m.tipo::text NOT IN ('publicidad', 'contenido_ia')), 0) AS ganancia_antes_inversion_cop,
       coalesce(-sum(m.monto_cop) FILTER (WHERE m.tipo::text = 'publicidad'), 0)    AS pauta_cop,
       coalesce(-sum(m.monto_cop) FILTER (WHERE m.tipo::text = 'contenido_ia'), 0)  AS videos_ia_cop,
       coalesce(sum(m.monto_cop), 0)                                                 AS disponible_cop,
       count(*) FILTER (WHERE m.tipo::text = 'venta')                                AS ventas,
       count(*) FILTER (WHERE m.id IS NOT NULL AND m.monto_cop IS NULL)              AS movimientos_sin_convertir
FROM productos p
LEFT JOIN movimientos m ON m.producto_id = p.id AND m.confirmado
GROUP BY p.id, p.nombre, p.linea, p.fase, p.tasa_reinversion;

-- Interés compuesto semana a semana: cuánto ganó, cuánto reinvirtió y cuánto creció la ganancia
CREATE OR REPLACE VIEW v_interes_compuesto AS
WITH s AS (
  SELECT m.producto_id, date_trunc('week', m.fecha)::date AS semana,
         sum(m.monto_cop) FILTER (WHERE m.tipo::text NOT IN ('publicidad', 'contenido_ia')) AS ganancia_cop,
         -sum(m.monto_cop) FILTER (WHERE m.tipo::text IN ('publicidad', 'contenido_ia'))   AS reinvertido_cop
  FROM movimientos m WHERE m.confirmado GROUP BY 1, 2)
SELECT s.*, round(100 * (s.ganancia_cop - lag(s.ganancia_cop) OVER w) / nullif(lag(s.ganancia_cop) OVER w, 0), 1) AS crecimiento_pct
FROM s WINDOW w AS (PARTITION BY s.producto_id ORDER BY s.semana);

-- Presupuesto del periodo = ganancia disponible del producto × tasa de reinversión (interés compuesto).
-- Lo crea la regla que aprobó Luis; gastar sigue pasando por autorizar_inversion y por su aprobación.
CREATE OR REPLACE FUNCTION presupuestar_producto(p_producto bigint, p_dias integer DEFAULT 7)
RETURNS numeric LANGUAGE plpgsql AS $$
DECLARE r v_reinversion; monto numeric;
BEGIN
  SELECT * INTO r FROM v_reinversion WHERE producto_id = p_producto;
  IF NOT FOUND OR r.movimientos_sin_convertir > 0 OR r.disponible_cop <= 0 THEN RETURN 0; END IF;
  monto := round(r.disponible_cop * r.tasa_reinversion, 0);
  INSERT INTO presupuestos (producto_id, periodo, tope_cop, autorizado_por)
  VALUES (p_producto, daterange(current_date, current_date + p_dias), monto, 'regla interés compuesto (Luis, 10-dic-2026)');
  RETURN monto;
END $$;

-- ¿Se puede invertir este monto en este producto? Pauta (ticket alto) o videos con IA (ticket medio).
CREATE OR REPLACE FUNCTION autorizar_inversion(p_producto bigint, p_monto_cop numeric, p_tipo text)
RETURNS TABLE (autorizado boolean, motivo text) LANGUAGE plpgsql STABLE AS $$
DECLARE r v_reinversion; tope numeric; gastado numeric;
BEGIN
  IF p_tipo NOT IN ('publicidad', 'contenido_ia') THEN
    RETURN QUERY SELECT false, 'tipo debe ser publicidad o contenido_ia'; RETURN; END IF;
  SELECT * INTO r FROM v_reinversion WHERE producto_id = p_producto;
  IF NOT FOUND THEN RETURN QUERY SELECT false, 'producto no existe'; RETURN; END IF;
  IF p_tipo = 'publicidad' AND r.linea::text <> 'alto' THEN
    RETURN QUERY SELECT false, 'la pauta es solo para ticket alto; ticket medio escala con cuenta monoproducto'; RETURN; END IF;
  IF r.movimientos_sin_convertir > 0 THEN
    RETURN QUERY SELECT false, 'hay movimientos sin costo o sin convertir a COP: no se puede saber la ganancia real'; RETURN; END IF;
  IF r.disponible_cop < p_monto_cop THEN
    RETURN QUERY SELECT false, format('solo hay %s COP de ganancia propia disponible', r.disponible_cop); RETURN; END IF;
  SELECT pr.tope_cop INTO tope FROM presupuestos pr
   WHERE pr.producto_id = p_producto AND pr.periodo @> current_date ORDER BY pr.id DESC LIMIT 1;
  IF tope IS NULL THEN RETURN QUERY SELECT false, 'no hay presupuesto vigente para este producto'; RETURN; END IF;
  SELECT coalesce(-sum(m.monto_cop), 0) INTO gastado FROM movimientos m
   JOIN presupuestos pr ON pr.producto_id = m.producto_id AND pr.periodo @> m.fecha::date AND pr.periodo @> current_date
   WHERE m.producto_id = p_producto AND m.tipo::text IN ('publicidad', 'contenido_ia');
  IF gastado + p_monto_cop > tope THEN
    RETURN QUERY SELECT false, format('pasaría el presupuesto: %s + %s > %s COP', gastado, p_monto_cop, tope); RETURN; END IF;
  RETURN QUERY SELECT true, 'autorizado (falta la aprobación de Luis para gastar)';
END $$;
