-- Pruebas del esquema: cada bloque verifica una regla del Blueprint y falla (ERROR) si no se cumple.
-- Uso: psql -v ON_ERROR_STOP=1 -f 001_esquema.sql -f 002_vistas.sql -f prueba.sql
SET search_path = bm, public;
\set QUIET on

-- 1) Cola de tareas: idempotencia, un worker por tarea, reintentos con espera y recuperación
INSERT INTO tareas (tipo, clave, datos) VALUES ('validar_link', 'link:123', '{"url":"https://www.tiktok.com/@x/video/123"}');
DO $$ BEGIN
  BEGIN
    INSERT INTO tareas (tipo, clave) VALUES ('validar_link', 'link:123');
    RAISE EXCEPTION 'FALLO: se creó una tarea duplicada';
  EXCEPTION WHEN unique_violation THEN RAISE NOTICE 'OK 1a: la misma tarea no se crea dos veces';
  END;
END $$;
DO $$ DECLARE a int; b int; BEGIN
  SELECT count(*) INTO a FROM tomar_tarea('worker:A', ARRAY['validar_link']);
  SELECT count(*) INTO b FROM tomar_tarea('worker:B', ARRAY['validar_link']);
  IF a <> 1 OR b <> 0 THEN RAISE EXCEPTION 'FALLO: dos workers tomaron la misma tarea (%/%)', a, b; END IF;
  RAISE NOTICE 'OK 1b: solo un worker toma la tarea';
END $$;
DO $$ DECLARE e estado_tarea; espera interval; BEGIN
  e := fallar_tarea((SELECT id FROM tareas WHERE clave='link:123'), 'temporal', 'Gemini 503');
  SELECT proximo_intento - now() INTO espera FROM tareas WHERE clave='link:123';
  IF e <> 'en_espera' OR espera < interval '50 seconds' THEN RAISE EXCEPTION 'FALLO: no programó el reintento (% / %)', e, espera; END IF;
  IF (SELECT count(*) FROM errores WHERE clase='temporal') <> 1 THEN RAISE EXCEPTION 'FALLO: el error no quedó registrado'; END IF;
  RAISE NOTICE 'OK 1c: error temporal → reintento en % y queda registrado', date_trunc('second', espera);
END $$;
DO $$ DECLARE e estado_tarea; BEGIN
  UPDATE tareas SET intentos = max_intentos, estado = 'en_curso' WHERE clave='link:123';
  e := fallar_tarea((SELECT id FROM tareas WHERE clave='link:123'), 'temporal', 'Gemini 503 otra vez');
  IF e <> 'muerta' THEN RAISE EXCEPTION 'FALLO: reintentó sin fin'; END IF;
  RAISE NOTICE 'OK 1d: después del máximo de intentos pasa a la cola de errores (muerta), no reintenta sin fin';
END $$;
DO $$ DECLARE e estado_tarea; BEGIN
  INSERT INTO tareas (tipo, clave) VALUES ('publicar_shopify', 'pub:9');
  PERFORM tomar_tarea('worker:A', ARRAY['publicar_shopify']);
  e := fallar_tarea((SELECT id FROM tareas WHERE clave='pub:9'), 'autenticacion', 'token vencido');
  IF e <> 'error' THEN RAISE EXCEPTION 'FALLO: reintentó un error permanente'; END IF;
  RAISE NOTICE 'OK 1e: un error de autenticación no se reintenta a ciegas';
END $$;
DO $$ DECLARE n int; BEGIN
  INSERT INTO tareas (tipo, clave) VALUES ('validar_link', 'link:456');
  PERFORM tomar_tarea('worker:A', ARRAY['validar_link'], 15);
  UPDATE tareas SET tomada_hasta = now() - interval '1 minute' WHERE clave='link:456';  -- el worker A "murió"
  SELECT count(*) INTO n FROM tomar_tarea('worker:B', ARRAY['validar_link']);
  IF n <> 1 OR (SELECT tomada_por FROM tareas WHERE clave='link:456') <> 'worker:B' THEN RAISE EXCEPTION 'FALLO: tarea huérfana no recuperada'; END IF;
  RAISE NOTICE 'OK 1f: si un worker se cae, otro recupera su tarea';
END $$;

-- 2) Productos: historial de estados y Shopify sin duplicar
SET bm.actor = 'worker:gestor';
INSERT INTO productos (nombre, linea, origen, shopify_id) VALUES ('Pinza antiescaldones', 'medio', 'link_manual', 'gid://shopify/Product/15577139413155');
UPDATE productos SET estado = 'publicado', motivo_estado = 'aprobado por Luis' WHERE shopify_id LIKE '%15577139413155';
DO $$ BEGIN
  IF (SELECT count(*) FROM productos_historial) <> 2 THEN RAISE EXCEPTION 'FALLO: historial incompleto'; END IF;
  BEGIN
    INSERT INTO productos (nombre, linea, origen, shopify_id) VALUES ('Pinza copia', 'medio', 'link_manual', 'gid://shopify/Product/15577139413155');
    RAISE EXCEPTION 'FALLO: el mismo producto de Shopify se registró dos veces';
  EXCEPTION WHEN unique_violation THEN NULL; END;
  RAISE NOTICE 'OK 2: cada cambio de estado queda con quién y por qué; un producto de Shopify no se duplica';
END $$;

-- 3) Desconocido = NULL, nunca 0: el margen queda vacío en vez de inventarse
INSERT INTO precios_pais (producto_id, pais, moneda, costo_producto, costo_envio, precio_lleva1, disponible, fuente, confianza)
VALUES ((SELECT id FROM productos LIMIT 1), 'MX', 'MXN', 60, NULL, 349, true, 'CJ API', 'media'),
       ((SELECT id FROM productos LIMIT 1), 'CL', 'CLP', 5000, 3500, 19990, true, 'CJ API', 'alta');
DO $$ DECLARE mx numeric; cl numeric; roas numeric; BEGIN
  SELECT margen_unidad INTO mx FROM v_unidad_economica WHERE pais='MX';
  SELECT margen_unidad, roas_equilibrio INTO cl, roas FROM v_unidad_economica WHERE pais='CL';
  IF mx IS NOT NULL THEN RAISE EXCEPTION 'FALLO: calculó margen sin conocer el envío'; END IF;
  IF cl <> 11490 OR roas <> 1.74 THEN RAISE EXCEPTION 'FALLO: cuentas de Chile mal (% / %)', cl, roas; END IF;
  RAISE NOTICE 'OK 3: sin costo de envío no hay margen inventado; Chile: margen 11.490 CLP, ROAS de equilibrio 1,74';
END $$;

-- 4) Finanzas: una venta no se registra dos veces
INSERT INTO movimientos (producto_id, pais, tipo, monto, moneda, monto_cop, referencia, confirmado, fuente, fecha)
VALUES ((SELECT id FROM productos LIMIT 1), 'CO', 'venta', 97900, 'COP', 97900, 'shopify:order:1001', true, 'Shopify', now());
DO $$ BEGIN
  BEGIN
    INSERT INTO movimientos (producto_id, pais, tipo, monto, moneda, monto_cop, referencia, confirmado, fuente, fecha)
    VALUES ((SELECT id FROM productos LIMIT 1), 'CO', 'venta', 97900, 'COP', 97900, 'shopify:order:1001', true, 'Shopify', now());
    RAISE EXCEPTION 'FALLO: venta duplicada';
  EXCEPTION WHEN unique_violation THEN RAISE NOTICE 'OK 4: la misma venta no se cuenta dos veces'; END;
END $$;

-- 5) Regla 7.4: publicidad de ticket alto solo con SUS ganancias y dentro del presupuesto
INSERT INTO productos (nombre, linea, origen) VALUES ('Mueble de baño', 'alto', 'busqueda_auto'), ('Otro alto', 'alto', 'link_manual');
INSERT INTO movimientos (producto_id, pais, tipo, monto, moneda, monto_cop, referencia, confirmado, fuente, fecha) VALUES
  ((SELECT id FROM productos WHERE nombre='Otro alto'), 'CO', 'venta', 900000, 'COP', 900000, 'o:2001', true, 'Shopify', now()),
  ((SELECT id FROM productos WHERE nombre='Mueble de baño'), 'CO', 'venta', 450000, 'COP', 450000, 'o:2002', true, 'Shopify', now()),
  ((SELECT id FROM productos WHERE nombre='Mueble de baño'), 'CO', 'costo_producto', -250000, 'COP', -250000, 'c:2002', true, 'ML', now());
DO $$ DECLARE a boolean; m text; BEGIN
  SELECT autorizado, motivo INTO a, m FROM autorizar_publicidad((SELECT id FROM productos WHERE nombre='Mueble de baño'), 300000);
  IF a THEN RAISE EXCEPTION 'FALLO: autorizó usando ganancias de otro producto'; END IF;
  RAISE NOTICE 'OK 5a: 300.000 negado (%)', m;
  SELECT autorizado, motivo INTO a, m FROM autorizar_publicidad((SELECT id FROM productos WHERE nombre='Mueble de baño'), 100000);
  IF a THEN RAISE EXCEPTION 'FALLO: autorizó sin presupuesto aprobado'; END IF;
  RAISE NOTICE 'OK 5b: 100.000 negado (%)', m;
  INSERT INTO presupuestos (producto_id, periodo, tope_cop, autorizado_por)
  VALUES ((SELECT id FROM productos WHERE nombre='Mueble de baño'), daterange(current_date - 1, current_date + 30), 150000, 'luis');
  SELECT autorizado, motivo INTO a, m FROM autorizar_publicidad((SELECT id FROM productos WHERE nombre='Mueble de baño'), 100000);
  IF NOT a THEN RAISE EXCEPTION 'FALLO: negó una inversión válida (%)', m; END IF;
  RAISE NOTICE 'OK 5c: 100.000 autorizado con ganancia propia de 200.000 y presupuesto de 150.000';
END $$;

-- 6) Tope de gasto de IA
INSERT INTO gasto_servicios (servicio, monto_usd) VALUES ('ia', 25.50);
DO $$ BEGIN
  IF puede_gastar('ia', 1.00) THEN RAISE EXCEPTION 'FALLO: dejó pasar el tope de IA'; END IF;
  IF NOT puede_gastar('ia', 0.40) THEN RAISE EXCEPTION 'FALLO: bloqueó un gasto dentro del tope'; END IF;
  RAISE NOTICE 'OK 6: con 25,50 de 26 USD gastados, deja pasar 0,40 y frena 1,00';
END $$;

-- 7) Un resultado aislado no se vuelve regla
DO $$ BEGIN
  BEGIN
    INSERT INTO conocimiento (tipo, enunciado, veces_confirmado) VALUES ('confirmado', 'Mostrar el producto en el segundo 1 retiene más', 1);
    RAISE EXCEPTION 'FALLO: una sola observación se guardó como regla confirmada';
  EXCEPTION WHEN check_violation THEN RAISE NOTICE 'OK 7: una sola observación no puede guardarse como regla confirmada'; END;
END $$;

-- 8) Similitud con pgvector
INSERT INTO conocimiento (tipo, enunciado, embedding) VALUES ('hipotesis', 'prueba vector', array_fill(0.1::real, ARRAY[768])::vector);
DO $$ BEGIN
  IF (SELECT embedding <=> array_fill(0.1::real, ARRAY[768])::vector FROM conocimiento WHERE enunciado='prueba vector') > 0.0001 THEN
    RAISE EXCEPTION 'FALLO: pgvector no calcula distancias'; END IF;
  RAISE NOTICE 'OK 8: pgvector funciona para buscar productos y patrones parecidos';
END $$;

\echo '== TODAS LAS PRUEBAS PASARON =='
