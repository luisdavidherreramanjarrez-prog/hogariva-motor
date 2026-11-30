# hogariva-motor

Motor pesado de Hogariva. Corre gratis en GitHub Actions y manda los resultados al tablero de n8n.

## Radar (`.github/workflows/radar.yml`)
Corre solo 2 veces al día (7:17 a. m. y 2:17 p. m., hora Colombia) o a mano: pestaña **Actions → Radar Hogariva → Run workflow**.

Cadena con planes B y C:

| Parte | A | B | C |
|---|---|---|---|
| Videos de TikTok | Apify | Google (Serper) + TikWM | — |
| IA de texto | Modelos de Gemini (cada uno con su cupo) | Groq | Reglas por palabras |
| Fotos (¿mismo producto?) | Gemini / Gemma | Groq visión | CLIP local (sin créditos) |

## Claves (Settings → Secrets and variables → Actions)
`CJ_API_KEY`, `GEMINI_KEY`, `SERPER_KEY` (obligatorias) · `GROQ_KEY`, `APIFY_TOKEN` (opcionales).
