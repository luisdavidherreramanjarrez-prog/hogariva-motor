"""Qué IA hace cada trabajo (Blueprint 10.7: enrutador de modelos).

Cada tarea tiene una cadena: se usa el primero que responda y tenga cupo; si falla, el siguiente.
Regla: cada IA hace lo que mejor sabe hacer, y ninguna tarea depende de una sola IA.
Revisado el 9-dic-2026 contra la documentación de Google y Groq. Los nombres y cupos cambian: revisar cada mes.
"""

TAREAS = {
    # Ver videos e imágenes: solo Gemini/Gemma pueden mirar un video completo.
    "ver_video":            {"ia": ["gemini"], "por_que": "única que ve el video completo con audio"},
    "comparar_fotos":       {"ia": ["gemini", "clip_local"], "por_que": "visión; CLIP en el servidor como respaldo gratis"},
    "mismo_video_mismo_producto": {"ia": ["gemini", "gemini_otro_modelo"], "por_que": "dos modelos distintos tienen que coincidir para acusar"},
    # Voz a texto (subtítulos del CM): Groq Whisper es rápido y gratis (8 h de audio al día); faster-whisper local de respaldo.
    "transcribir":          {"ia": ["groq_whisper", "whisper_local"], "por_que": "rápido, gratis, no gasta la CPU del servidor"},
    # Texto rápido y en volumen: clasificar comentarios, intención de mensajes, filtros.
    "clasificar":           {"ia": ["groq", "gemini_flash"], "por_que": "respuestas en menos de 1 s y 1.000 al día por modelo; Gemini solo de respaldo para cuidar su cupo de visión"},
    # Proteger a Atención al Cliente de mensajes que intentan manipular al bot.
    "vigilar_mensajes":     {"ia": ["groq_prompt_guard"], "por_que": "modelo especial para detectar trampas, 14.400 al día"},
    # Textos de venta, ofertas, objeciones (Blueprint 10.3 pide Claude Sonnet: se activa cuando Luis elija IA de pago).
    "redactar_venta":       {"ia": ["claude_sonnet", "gemini", "groq"], "por_que": "mejor español y criterio; las gratis de respaldo (aprobado por Luis 10-dic)"},
    # Razonar sobre resultados, diagnósticos, decisiones.
    "razonar":              {"ia": ["claude_sonnet", "gemini", "groq"], "por_que": "razonar con matices: paquete de venta, auditar promesas"},
    # Coordinar, vigilar, avisar a Luis.
    "coordinar":            {"ia": ["hermes_claude_haiku"], "por_que": "agente 24/7; Haiku entiende bien órdenes y herramientas por centavos"},
    # Cuentas de dinero: nunca una IA.
    "finanzas":             {"ia": ["codigo"], "por_que": "fórmulas verificables (Blueprint 7.2)"},
}


def quien(tarea):
    return TAREAS.get(tarea, {}).get("ia", [])
