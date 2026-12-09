# Contenido (CM) · paso 1: preparar el video

Recibe un video y los datos **verificados** del producto, y deja todo listo para publicar como Reel en Instagram y Facebook.

| Sale | Qué es |
|---|---|
| `original.*` | Copia intacta del video recibido (nunca se toca) |
| `reel.mp4` | 1080×1920, 30 fps, H.264, audio normalizado, subtítulos quemados con la marca |
| `subtitulos.srt` | Lo que se dice en el video, con tiempos (faster-whisper, en el servidor, gratis) |
| `portada.jpg` | El fotograma más nítido + frase corta en Fraunces sobre crema + etiqueta hogariva.shop |
| `textos.json` | Descripción, "Comenta PRECIO y te mando el link", hashtags y link del producto |
| `manifiesto.json` | Qué se hizo, con qué parámetros, avisos y errores |

## Uso

```
python -m contenido.preparar video.mp4 --producto producto.json --salida salida/
```

`producto.json` (solo datos verificados; la IA no puede agregar nada que no esté aquí):

```json
{"titulo": "Torre Slim organizador de baño de 3 niveles",
 "url": "https://hogariva.shop/products/torre-slim-organizador-de-bano-3-niveles",
 "beneficios": ["Tres niveles para frascos y toallas", "Se arma sin herramientas"]}
```

## Reglas que aplica

- Video horizontal o cuadrado: se centra sobre una copia desenfocada; no recorta el producto.
- Sin voz: no pone subtítulos. Sin audio: no inventa música.
- Textos con IA (Gemini → Groq); si mencionan descuentos, garantías, "gratis" o porcentajes que no están en el producto, se descartan y se usa una plantilla segura.
- La frase de portada se achica hasta que quepa; nunca queda cortada.

## Requisitos

`ffmpeg` y `pip install -r contenido/requisitos.txt`. La primera vez baja el modelo de voz `small` (~470 MB); se cambia con `WHISPER_MODELO`.

Pruebas: `python -m pytest contenido/pruebas -q`

## Siguiente

Publicar `reel.mp4` + `portada.jpg` + textos en Instagram y Facebook por la API oficial (necesita la app de Meta aprobada).

# Contenido (CM) · paso 2: publicar

```
python -m contenido.publicar salida/reel-001            # publica en Instagram y Facebook
python -m contenido.publicar salida/reel-001 --prueba   # muestra lo que haría, sin publicar
```

- API oficial de Meta: Instagram = contenedor `REELS` → esperar `FINISHED` → `media_publish`; Facebook = `video_reels` start → subida por `file_url` → finish `PUBLISHED`.
- Cada plataforma por su lado; el resultado (id, enlace, error) queda en `manifiesto.json → publicaciones`.
- Nunca publica dos veces; errores pasajeros de Meta se reintentan; sin credenciales queda "no configurada".
- Etiqueta de IA (`is_ai_generated`) solo si `manifiesto.tiene_ia` es verdadero.
- Variables: `META_TOKEN`, `IG_USER_ID`, `FB_PAGE_ID`, `MEDIOS_URL` (en el servidor: `https://panel.hogariva.shop/medios`, carpeta `/opt/hogariva/medios`).
