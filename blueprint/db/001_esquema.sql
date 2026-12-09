-- =====================================================================
-- Blueprint Maestro V8.0 · Fase 2 · Base de datos (PostgreSQL 16 + pgvector)
-- Fuente de verdad de todo el sistema. Reglas del Blueprint que este
-- esquema hace cumplir:
--   · Un valor desconocido es NULL, nunca 0 (sección 7.1).
--   · Ninguna operación se duplica: claves únicas de idempotencia (16.4).
--   · El estado de cada tarea vive aquí, no en Redis (16.2).
--   · Cada dato financiero lleva fecha, fuente y confianza (7.1).
--   · Hechos, hipótesis y observaciones se guardan separados (12.4).
-- Se ejecuta en orden: 001_esquema.sql, luego 002_vistas.sql.
-- =====================================================================

CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS bm;
SET search_path = bm, public;

-- ---------------------------------------------------------------------
-- Tipos cerrados (los estados y clases que nombra el Blueprint)
-- ---------------------------------------------------------------------
CREATE TYPE linea_negocio      AS ENUM ('medio', 'alto');
CREATE TYPE origen_producto    AS ENUM ('link_manual', 'busqueda_auto');
CREATE TYPE estado_producto    AS ENUM ('investigando', 'evaluando', 'pendiente_validacion', 'aprobado',
                                        'preparando_publicacion', 'borrador', 'programado', 'publicado',
                                        'actualizando', 'despublicado', 'archivado', 'error',
                                        'pendiente_revision', 'descartado');
CREATE TYPE plataforma_video   AS ENUM ('tiktok', 'instagram', 'facebook', 'youtube');
CREATE TYPE plataforma_prov    AS ENUM ('cj', 'aliexpress', 'mercadolibre', 'dropi', '1688', 'amazon', 'otro');
CREATE TYPE resultado_cruce    AS ENUM ('mismo_video', 'mismo_video_editado', 'mismo_producto_otro_video',
                                        'parecido', 'coincidencia_parcial', 'sin_coincidencia', 'no_verificado');
CREATE TYPE nivel_confianza    AS ENUM ('alta', 'media', 'baja', 'desconocida');
CREATE TYPE estado_tarea       AS ENUM ('pendiente', 'en_curso', 'hecha', 'en_espera', 'error', 'muerta');
CREATE TYPE clase_error        AS ENUM ('temporal', 'permanente', 'configuracion', 'autenticacion', 'api',
                                        'datos', 'infraestructura', 'financiero', 'comercial',
                                        'sincronizacion', 'desconocido');
CREATE TYPE tipo_movimiento    AS ENUM ('venta', 'costo_producto', 'envio', 'impuesto', 'arancel',
                                        'comision_pago', 'comision_shopify', 'publicidad', 'operacion',
                                        'devolucion', 'reembolso', 'contracargo', 'cumplimiento');
CREATE TYPE etapa_lead         AS ENUM ('vio_anuncio', 'interactuo', 'clic', 'visito_tienda', 'vio_producto',
                                        'agrego_carrito', 'inicio_pago', 'pago_completo', 'compra_confirmada',
                                        'atencion_posterior');
CREATE TYPE tipo_conocimiento  AS ENUM ('confirmado', 'hipotesis', 'observacion');
CREATE TYPE estado_experimento AS ENUM ('planeado', 'corriendo', 'exito', 'fracaso', 'inconcluso');

-- Fecha de modificación automática
CREATE FUNCTION tocar() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN NEW.actualizado := now(); RETURN NEW; END $$;

-- ---------------------------------------------------------------------
-- Países y tasas de cambio
-- ---------------------------------------------------------------------
CREATE TABLE paises (
  codigo      char(2) PRIMARY KEY,                 -- CO, MX, CL, EC, PE, VE, US, ES
  nombre      text    NOT NULL,
  moneda      char(3) NOT NULL,                    -- COP, MXN, CLP, USD, PEN...
  activo      boolean NOT NULL DEFAULT false
);

CREATE TABLE tasas_cambio (
  moneda      char(3)       NOT NULL,
  fecha       date          NOT NULL,
  cop_por_unidad numeric(14,4) NOT NULL CHECK (cop_por_unidad > 0),
  fuente      text          NOT NULL,              -- p. ej. "TRM Banco de la República"
  PRIMARY KEY (moneda, fecha)
);

-- ---------------------------------------------------------------------
-- Proveedores y productos
-- ---------------------------------------------------------------------
CREATE TABLE proveedores (
  id            bigserial PRIMARY KEY,
  plataforma    plataforma_prov NOT NULL,
  tienda        text,                               -- nombre del vendedor / tienda
  url_tienda    text,
  calificacion  numeric(3,2),                       -- NULL si no se sabe
  notas         text,
  creado        timestamptz NOT NULL DEFAULT now(),
  UNIQUE (plataforma, url_tienda)
);

CREATE TABLE productos (
  id            bigserial PRIMARY KEY,
  nombre        text            NOT NULL,
  linea         linea_negocio   NOT NULL,
  origen        origen_producto NOT NULL,
  categoria     text,
  estado        estado_producto NOT NULL DEFAULT 'investigando',
  motivo_estado text,                               -- por qué está en ese estado (descartado, error...)
  shopify_id    text UNIQUE,                        -- gid://shopify/Product/...  (evita duplicar en Shopify)
  shopify_handle text,
  icp_resumen   text,                               -- cliente ideal basado en evidencia (5.1)
  oferta        jsonb,                              -- propuesta de valor, beneficios, garantías respaldadas (5.2)
  embedding     vector(768),                        -- para buscar productos parecidos (8.9 / 12.3)
  creado        timestamptz NOT NULL DEFAULT now(),
  actualizado   timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER productos_tocar BEFORE UPDATE ON productos FOR EACH ROW EXECUTE FUNCTION tocar();
CREATE INDEX productos_estado ON productos (estado);

-- Historial de estados: nunca se pierde por qué un producto cambió
CREATE TABLE productos_historial (
  id           bigserial PRIMARY KEY,
  producto_id  bigint NOT NULL REFERENCES productos(id) ON DELETE CASCADE,
  de_estado    estado_producto,
  a_estado     estado_producto NOT NULL,
  motivo       text,
  actor        text NOT NULL,                       -- 'luis', 'worker:gestor', 'n8n:vigilante'...
  fecha        timestamptz NOT NULL DEFAULT now()
);
CREATE FUNCTION registrar_estado() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' OR NEW.estado IS DISTINCT FROM OLD.estado THEN
    INSERT INTO productos_historial (producto_id, de_estado, a_estado, motivo, actor)
    VALUES (NEW.id, CASE WHEN TG_OP = 'UPDATE' THEN OLD.estado END, NEW.estado, NEW.motivo_estado,
            coalesce(current_setting('bm.actor', true), 'desconocido'));
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER productos_estado_hist AFTER INSERT OR UPDATE ON productos
  FOR EACH ROW EXECUTE FUNCTION registrar_estado();

-- Una oferta concreta de un proveedor para un producto (puede haber varias para comparar)
CREATE TABLE ofertas_proveedor (
  id              bigserial PRIMARY KEY,
  producto_id     bigint NOT NULL REFERENCES productos(id) ON DELETE CASCADE,
  proveedor_id    bigint REFERENCES proveedores(id),
  url             text NOT NULL,
  sku             text,
  variante        text,
  costo_usd       numeric(12,2),                    -- NULL = desconocido (nunca 0)
  resenas         integer,
  calificacion    numeric(3,2),
  mismo_producto  boolean,                          -- verificado contra el video (NULL = sin verificar)
  evidencia       jsonb,                            -- detalles físicos comparados, modelos que coincidieron
  elegido         boolean NOT NULL DEFAULT false,
  revisado        timestamptz NOT NULL DEFAULT now(),
  UNIQUE (producto_id, url)
);
CREATE UNIQUE INDEX una_oferta_elegida ON ofertas_proveedor (producto_id) WHERE elegido;

-- Costos y precios por país: cada dato con fuente, fecha y confianza
CREATE TABLE precios_pais (
  producto_id     bigint  NOT NULL REFERENCES productos(id) ON DELETE CASCADE,
  pais            char(2) NOT NULL REFERENCES paises(codigo),
  moneda          char(3) NOT NULL,
  costo_producto  numeric(14,2),                    -- en la moneda del país; NULL = desconocido
  costo_envio     numeric(14,2),
  dias_entrega_min integer,
  dias_entrega_max integer,
  impuestos       numeric(14,2),
  precio_lleva1   numeric(14,2),
  precio_lleva2   numeric(14,2),
  precio_lleva3   numeric(14,2),
  disponible      boolean NOT NULL DEFAULT false,   -- se vende o no en ese país
  fuente          text    NOT NULL,                 -- 'CJ API freightCalculate', 'manual Luis'...
  confianza       nivel_confianza NOT NULL DEFAULT 'desconocida',
  fecha           timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (producto_id, pais)
);

-- ---------------------------------------------------------------------
-- Videos, verificación entre plataformas y comentarios (fases 4, 5, 7)
-- ---------------------------------------------------------------------
CREATE TABLE videos (
  id            bigserial PRIMARY KEY,
  plataforma    plataforma_video NOT NULL,
  url           text NOT NULL UNIQUE,
  autor         text,
  seguidores    integer,
  vistas        bigint,
  me_gusta      bigint,
  comentarios   bigint,
  compartidos   bigint,
  publicado     timestamptz,
  duracion_s    numeric(6,1),
  es_ia         boolean,
  analisis      jsonb,                              -- gancho, estructura, 4 evaluaciones separadas (fase 6)
  embedding     vector(512),                        -- imagen (CLIP) para similitud visual
  revisado      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE productos_videos (
  producto_id  bigint NOT NULL REFERENCES productos(id) ON DELETE CASCADE,
  video_id     bigint NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
  principal    boolean NOT NULL DEFAULT false,
  PRIMARY KEY (producto_id, video_id)
);

-- "¿Este video ya está en la otra plataforma?" con su evidencia y límites (7)
CREATE TABLE verificaciones_cruce (
  id              bigserial PRIMARY KEY,
  video_id        bigint NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
  destino         plataforma_video NOT NULL,
  resultado       resultado_cruce  NOT NULL,
  url_encontrada  text,
  distancia_huella numeric(5,3),                    -- dHash: <=0.18 mismo, >=0.36 otro
  metodos         text[] NOT NULL,                  -- {'huella','lens','texto','ia'}
  evidencia       jsonb,
  limitaciones    text,                             -- qué no se pudo revisar
  fecha           timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE comentarios (
  id            bigserial PRIMARY KEY,
  video_id      bigint NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
  id_externo    text,
  texto         text NOT NULL,
  autor         text,
  idioma        text,
  pais          char(2),
  fecha         timestamptz,
  intencion     text,      -- compra, pregunta, objecion, queja, necesidad, comparacion, spam...
  sentimiento   text,
  categoria     text,
  objecion      text,
  es_ruido      boolean NOT NULL DEFAULT false,    -- spam, bot, duplicado, broma
  UNIQUE (video_id, id_externo)
);

-- ---------------------------------------------------------------------
-- Tareas (cola persistente), errores y gasto de servicios (fases 3 y 9.x)
-- ---------------------------------------------------------------------
CREATE TABLE tareas (
  id               bigserial PRIMARY KEY,
  tipo             text NOT NULL,                   -- 'validar_link', 'publicar_shopify', 'buscar_candidatos'...
  clave            text NOT NULL UNIQUE,            -- idempotencia: la misma operación no se crea dos veces
  estado           estado_tarea NOT NULL DEFAULT 'pendiente',
  datos            jsonb NOT NULL DEFAULT '{}',
  resultado        jsonb,
  ultimo_paso      text,                            -- para reanudar desde el último paso válido (16.7)
  intentos         integer NOT NULL DEFAULT 0,
  max_intentos     integer NOT NULL DEFAULT 5,
  proximo_intento  timestamptz NOT NULL DEFAULT now(),
  tomada_por       text,                            -- worker que la tiene
  tomada_hasta     timestamptz,                     -- si el worker muere, se libera sola
  creada           timestamptz NOT NULL DEFAULT now(),
  actualizado      timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER tareas_tocar BEFORE UPDATE ON tareas FOR EACH ROW EXECUTE FUNCTION tocar();
CREATE INDEX tareas_listas ON tareas (proximo_intento) WHERE estado IN ('pendiente', 'en_espera');

-- Toma la siguiente tarea lista sin que dos workers tomen la misma
CREATE FUNCTION tomar_tarea(p_worker text, p_tipos text[], p_minutos integer DEFAULT 15)
RETURNS SETOF tareas LANGUAGE sql AS $$
  UPDATE tareas t SET estado = 'en_curso', intentos = t.intentos + 1, tomada_por = p_worker,
         tomada_hasta = now() + make_interval(mins => p_minutos)
  WHERE t.id = (
    SELECT id FROM tareas
    WHERE tipo = ANY (p_tipos)
      AND ((estado IN ('pendiente', 'en_espera') AND proximo_intento <= now())
           OR (estado = 'en_curso' AND tomada_hasta < now()))   -- worker caído: se recupera
    ORDER BY proximo_intento
    FOR UPDATE SKIP LOCKED
    LIMIT 1)
  RETURNING t.*;
$$;

-- Cierra una tarea con error: reintenta con espera creciente o la manda a la cola de errores
CREATE FUNCTION fallar_tarea(p_id bigint, p_clase clase_error, p_mensaje text, p_evidencia jsonb DEFAULT NULL)
RETURNS estado_tarea LANGUAGE plpgsql AS $$
DECLARE t tareas; nuevo estado_tarea;
BEGIN
  SELECT * INTO t FROM tareas WHERE id = p_id FOR UPDATE;
  IF p_clase = 'temporal' AND t.intentos < t.max_intentos THEN
    nuevo := 'en_espera';
    UPDATE tareas SET estado = nuevo, tomada_por = NULL, tomada_hasta = NULL,
      -- espera progresiva con variación aleatoria: 1, 2, 4, 8... minutos (+0–30 s)
      proximo_intento = now() + make_interval(mins => power(2, t.intentos - 1)::int)
                              + make_interval(secs => floor(random() * 30)::int)
    WHERE id = p_id;
  ELSE
    nuevo := CASE WHEN p_clase = 'temporal' THEN 'muerta' ELSE 'error' END;
    UPDATE tareas SET estado = nuevo, tomada_por = NULL, tomada_hasta = NULL WHERE id = p_id;
  END IF;
  INSERT INTO errores (servicio, proceso, tarea_id, clase, mensaje, intentos, evidencia, consecuencia)
  VALUES (split_part(coalesce(t.tomada_por, 'desconocido'), ':', 1), t.tipo, p_id, p_clase, p_mensaje,
          t.intentos, p_evidencia, 'tarea → ' || nuevo);
  RETURN nuevo;
END $$;

CREATE TABLE errores (
  id            bigserial PRIMARY KEY,
  servicio      text NOT NULL,                      -- 'worker', 'n8n', 'shopify', 'gemini'...
  proceso       text NOT NULL,
  tarea_id      bigint REFERENCES tareas(id) ON DELETE SET NULL,
  clase         clase_error NOT NULL DEFAULT 'desconocido',
  codigo        text,
  mensaje       text NOT NULL,
  intentos      integer,
  evidencia     jsonb,
  consecuencia  text,
  diagnostico   text,                               -- qué pasó y por qué (9.4)
  accion        text,                               -- cómo se solucionó / cómo evitarlo
  fecha         timestamptz NOT NULL DEFAULT now(),
  resuelto      timestamptz
);
CREATE INDEX errores_abiertos ON errores (fecha DESC) WHERE resuelto IS NULL;

-- Lo que gasta cada servicio de pago, para respetar el tope mensual
CREATE TABLE gasto_servicios (
  id          bigserial PRIMARY KEY,
  servicio    text NOT NULL,                        -- 'gemini', 'claude', 'serper', 'apify', 'contabo'
  fecha       timestamptz NOT NULL DEFAULT now(),
  monto_usd   numeric(10,4) NOT NULL CHECK (monto_usd >= 0),
  unidades    numeric,                              -- tokens, búsquedas...
  tarea_id    bigint REFERENCES tareas(id) ON DELETE SET NULL
);
CREATE TABLE topes_servicios (
  servicio        text PRIMARY KEY,
  tope_mensual_usd numeric(10,2) NOT NULL CHECK (tope_mensual_usd >= 0)
);

-- ---------------------------------------------------------------------
-- Finanzas por producto y país (fase 8)
-- ---------------------------------------------------------------------
CREATE TABLE movimientos (
  id            bigserial PRIMARY KEY,
  producto_id   bigint REFERENCES productos(id),    -- NULL = gasto general (no de un producto)
  pais          char(2) REFERENCES paises(codigo),
  tipo          tipo_movimiento NOT NULL,
  monto         numeric(14,2) NOT NULL,             -- ingresos positivos, gastos negativos
  moneda        char(3) NOT NULL,
  monto_cop     numeric(14,2),                      -- convertido con tasas_cambio
  referencia    text NOT NULL UNIQUE,               -- id del pedido/cargo: nunca se registra dos veces
  confirmado    boolean NOT NULL DEFAULT false,     -- venta confirmada, no solo iniciada
  fuente        text NOT NULL,
  fecha         timestamptz NOT NULL,
  CHECK ((tipo = 'venta' AND monto >= 0) OR (tipo <> 'venta' AND monto <= 0))
);
CREATE INDEX movimientos_producto ON movimientos (producto_id, fecha);

CREATE TABLE presupuestos (
  id             bigserial PRIMARY KEY,
  pais           char(2) REFERENCES paises(codigo),
  producto_id    bigint REFERENCES productos(id),
  periodo        daterange NOT NULL,
  tope_cop       numeric(14,2) NOT NULL CHECK (tope_cop >= 0),
  limite_perdida_cop numeric(14,2),
  autorizado_por text NOT NULL,                     -- quién lo autorizó
  CHECK (pais IS NOT NULL OR producto_id IS NOT NULL)
);

CREATE TABLE campanas (
  id                  bigserial PRIMARY KEY,
  producto_id         bigint NOT NULL REFERENCES productos(id),
  pais                char(2) NOT NULL REFERENCES paises(codigo),
  plataforma          text NOT NULL,                -- 'meta', 'tiktok', 'google'
  id_externo          text UNIQUE,
  presupuesto_diario_cop numeric(14,2),
  estado              text NOT NULL DEFAULT 'borrador',
  creada              timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- Leads: recorrido de cada posible clienta (fase 9)
-- ---------------------------------------------------------------------
CREATE TABLE eventos_lead (
  id            bigserial PRIMARY KEY,
  sesion        text NOT NULL,                      -- id anónimo de la visita
  producto_id   bigint REFERENCES productos(id),
  pais          char(2),
  etapa         etapa_lead NOT NULL,
  canal         text,                               -- instagram, tiktok, whatsapp, directo...
  video_id      bigint REFERENCES videos(id),
  evento_externo text UNIQUE,                       -- evita contar dos veces la misma conversión
  datos         jsonb,
  fecha         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX eventos_lead_sesion ON eventos_lead (sesion, fecha);

-- ---------------------------------------------------------------------
-- Aprendizaje: experimentos y conocimiento (fase 10)
-- ---------------------------------------------------------------------
CREATE TABLE experimentos (
  id              bigserial PRIMARY KEY,
  producto_id     bigint REFERENCES productos(id),
  video_id        bigint REFERENCES videos(id),
  pais            char(2) REFERENCES paises(codigo),
  plataforma      text,
  hipotesis       text NOT NULL,
  variable        text NOT NULL,                    -- UNA variable por experimento
  esperado        text NOT NULL,
  obtenido        text,
  metricas        jsonb,
  diagnostico     text,
  aprendizaje     text,
  proxima_accion  text,
  confianza       nivel_confianza NOT NULL DEFAULT 'desconocida',
  estado          estado_experimento NOT NULL DEFAULT 'planeado',
  inicio          timestamptz,
  fin             timestamptz,
  creado          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE conocimiento (
  id              bigserial PRIMARY KEY,
  tipo            tipo_conocimiento NOT NULL,       -- confirmado / hipótesis / observación
  enunciado       text NOT NULL,
  ambito          text,                             -- 'videos', 'productos', 'pais:MX'...
  evidencia       jsonb,
  experimentos    bigint[],                         -- experimentos que lo respaldan
  veces_confirmado integer NOT NULL DEFAULT 0,
  embedding       vector(768),
  creado          timestamptz NOT NULL DEFAULT now(),
  actualizado     timestamptz NOT NULL DEFAULT now(),
  -- una regla "confirmada" necesita más de un resultado (regla 13 del Blueprint)
  CHECK (tipo <> 'confirmado' OR veces_confirmado >= 2)
);
CREATE TRIGGER conocimiento_tocar BEFORE UPDATE ON conocimiento FOR EACH ROW EXECUTE FUNCTION tocar();

-- Registro de quién o qué hizo cada acción importante (17)
CREATE TABLE auditoria (
  id        bigserial PRIMARY KEY,
  actor     text NOT NULL,
  accion    text NOT NULL,
  objeto    text,
  detalle   jsonb,
  fecha     timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- Datos iniciales
-- ---------------------------------------------------------------------
INSERT INTO paises (codigo, nombre, moneda, activo) VALUES
  ('CO', 'Colombia',       'COP', true),
  ('MX', 'México',         'MXN', true),
  ('CL', 'Chile',          'CLP', true),
  ('EC', 'Ecuador',        'USD', true),
  ('PE', 'Perú',           'PEN', false),
  ('VE', 'Venezuela',      'USD', false),
  ('US', 'Estados Unidos', 'USD', false),
  ('ES', 'España',         'EUR', false);

INSERT INTO topes_servicios (servicio, tope_mensual_usd) VALUES
  ('ia', 26.00),          -- ≈ COP 90.000 a COP 3.500
  ('busqueda', 4.30),     -- ≈ COP 15.000
  ('servidor', 7.50);     -- Contabo ≈ COP 25.000
