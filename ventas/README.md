# Ventas (tipo ManyChat, a la medida de Hogariva) · paso 1: "Comenta PRECIO"

1. Meta avisa por webhook que alguien comentó un Reel.
2. Si el comentario tiene una palabra clave (PRECIO, INFO, LINK, QUIERO, COSTO, CUANTO; sin importar tildes ni mayúsculas), busca qué producto muestra ese Reel en las carpetas del módulo de Contenido.
3. Manda **una** respuesta privada con el link real del producto (Shopify muestra el precio de cada país) y responde en público "¡Te escribimos por mensaje privado! 📩".
4. Registra el lead (quién, qué video, qué producto, estado).
5. Si la persona escribe de vuelta (ventana de 24 h), le reenvía el link o le avisa que una persona responde.

Reglas de Meta que respeta: una sola respuesta privada por comentario, dentro de 7 días; seguimiento solo si la persona responde y dentro de 24 h. Nunca inventa un link: si el Reel no tiene producto asociado, no manda link.

Seguridad: cada aviso de Meta se valida con su firma (`APP_SECRET`); los avisos repetidos se ignoran.

En el servidor corre como el servicio `ventas` (Docker) detrás de `https://panel.hogariva.shop/meta/webhook`.
Variables en `/opt/hogariva/.env`: `VERIFY_TOKEN` (se crea solo), `APP_SECRET`, `IG_TOKEN`, `IG_ID` (de la app de Meta).

Pruebas: `python -m pytest ventas/pruebas -q`

Asistente (ventas/asistente.py): responde DMs con los datos reales de catalogo.json (beneficios, qué recibe, precio por país en su moneda, días de envío) usando IA gratis; quejas, pedidos, reembolsos o lo que no sepa → Telegram a Luis y el asistente no le escribe a esa persona en 12 h. Comentarios: palabra general o la propia del video; respuestas públicas variadas.
Siguiente: WhatsApp (API oficial) y Messenger.
