const d = $('Qué hacer').first().json; const r = d.row || {};
// Precios de las 3 ofertas, calculados con el país de envío más caro (así se gana en TODOS los países).
// Lleva 1 = ancla (cara). Lleva 2 = la oferta irresistible (~2 por 1,35). Lleva 3 = ancla (más caro por unidad que el Lleva 2).
// Cada oferta tiene una ganancia mínima que aguanta también el 8% de la oferta de bienvenida.
const num = v => Number(String(v ?? '').replace(/[^\d.]/g, '')) || 0;
const r9 = v => Math.ceil(v / 1000) * 1000 - 100;
let p1 = 0, p2 = 0, p3 = 0, paises = '';
const COD = { 'méxico': 'MX', 'mexico': 'MX', 'colombia': 'CO', 'chile': 'CL', 'ecuador': 'EC', 'perú': 'PE', 'peru': 'PE', 'venezuela': 'VE', 'estados unidos': 'US', 'españa': 'ES', 'espana': 'ES' };
try {
  const det = JSON.parse(r.detalle || '{}');
  const pres = det.presupuesto || [];
  const cu = num(r.costo_usd);
  // Países donde sí hay envío (Colombia siempre): el producto solo se vende en esos países.
  paises = [...new Set([...pres.map(x => COD[String(x.pais || '').toLowerCase().replace(/ \(.*\)/, '').trim()]).filter(Boolean)])].join(',');
  if (pres.length && cu) {
    let copUsd = 0;
    const co = pres.find(x => /colombia/i.test(x.pais));
    if (co && num(co.costo_total)) copUsd = num(co.costo_total) / (cu + Number(co.envio_usd || 0));
    if (!copUsd) {
      const fx = await this.helpers.httpRequest({ url: 'https://open.er-api.com/v6/latest/USD', json: true, timeout: 20000 });
      copUsd = Number(fx?.rates?.COP) || 4100;
    }
    const c = cu * copUsd, e = Math.max(...pres.map(x => Number(x.envio_usd || 0))) * copUsd;
    p1 = r9((c + e + 50000) / 0.96);
    // Lleva 2 = para VENDER: el precio más bajo que aún deja $50.000 en el país más caro, incluso con el 8% de bienvenida.
    p2 = r9((2 * c + 1.5 * e + 50000) / 0.96 / 0.92);
    if (p2 >= p1 * 2) p2 = r9(p1 * 1.9);
        p3 = p1 * 3; // Lleva 3 = precio normal de 3 unidades (sin descuento): así el Lleva 2 es la oferta clara.
  }
  if (!p1) p1 = Number(det.precio_todos_cop) || 0;
} catch (e) {}
return [{ json: { 'Link del proveedor (Mercado Libre, AliExpress o CJ)': r.proveedor_link || '', 'Link del video (opcional)': d.video || r.video || '', 'Precio de venta en COP (opcional)': p1 ? String(p1) : '', 'Precio Lleva 2': p2 ? String(p2) : '', 'Precio Lleva 3': p3 ? String(p3) : '', 'Países de envío': paises } }];