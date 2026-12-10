-- Lecciones de Luis para la búsqueda: "no busques X porque Y". La búsqueda descarta lo parecido (memoria por nombre).
CREATE SCHEMA IF NOT EXISTS bm;
CREATE TABLE IF NOT EXISTS bm.lecciones_busqueda (
  id      bigserial PRIMARY KEY,
  producto text NOT NULL,
  motivo   text NOT NULL DEFAULT '',
  fecha    timestamptz NOT NULL DEFAULT now(),
  activa   boolean NOT NULL DEFAULT true
);
INSERT INTO bm.lecciones_busqueda (producto, motivo)
SELECT 'vinagre blanco', 'es un ingrediente de supermercado, no un producto para dropshipping (10-dic)'
WHERE NOT EXISTS (SELECT 1 FROM bm.lecciones_busqueda WHERE producto = 'vinagre blanco');
