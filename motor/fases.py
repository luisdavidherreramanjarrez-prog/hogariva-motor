"""Parámetros por FASE del negocio (ticket medio). Decisión de Luis, 10-dic-2026:

- TESTEO: menos exigente, para llegar al volumen de 4 productos al día. Aquí se descubre qué vende.
- ESCALAMIENTO: más exigente, porque ahí se invierte más en el producto (cuenta monoproducto, más videos).

Un solo lugar para cambiar los números. Cada producto se evalúa con los de su fase.
Hoy la búsqueda y la validación trabajan en TESTEO; ESCALAMIENTO se usa para decidir qué producto escalar.
"""
import os

FASES = {
    "testeo": {
        "productos_dia": 4,            # meta del Blueprint (2.1)
        # Tendencia del producto (14 días)
        "e1_dias": 14,
        "e1_min_creadores": 2,
        "e1_min_vel_mediana": 2000,     # vistas por día (mediana)
        "e1_max_saturacion": 0.60,      # % de videos con +1 millón
        # Video ganador
        "e3_max_dias": 30,
        "e3_min_comentarios": 15,
        "e3_viejo_dias": 60, "e3_viejo_max_vistas": 50000, "e3_viejo_min_comentarios": 5,
        # Clientas (comentarios)
        "min_comentarios_clientas": 15,
        "min_intencion": 15,            # % que quiere comprar
        "max_quejas": 15,               # % de quejas
        # Puntaje final mínimo para llegar a Revisar
        "min_puntaje_final": 40,
    },
    "escalamiento": {
        "productos_dia": None,          # no busca productos nuevos: trabaja los que ya vendieron
        "e1_dias": 14,
        "e1_min_creadores": 5,
        "e1_min_vel_mediana": 10000,
        "e1_max_saturacion": 0.30,
        "e3_max_dias": 21,
        "e3_min_comentarios": 100,
        "e3_viejo_dias": 60, "e3_viejo_max_vistas": 30000, "e3_viejo_min_comentarios": 30,
        "min_comentarios_clientas": 50,
        "min_intencion": 30,
        "max_quejas": 5,
        "min_puntaje_final": 70,
    },
}


def fase_actual():
    f = os.environ.get("FASE", "testeo").strip().lower()
    return f if f in FASES else "testeo"


def P(fase=None):
    return dict(FASES[fase or fase_actual()])
