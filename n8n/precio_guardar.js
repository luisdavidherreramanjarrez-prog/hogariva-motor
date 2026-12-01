// Nodo "Cambiar precio" del flujo "Hogariva · Cambiar precio (desde la hoja)"
const b = $('Recibe precio').first().json.body || {};
const tok = $('Token Shopify').first().json.access_token;
const API = 'https://c4pttu-n2.myshopify.com/admin/api/2026-10/graphql.json';
const num = v => Math.round(Number(String(v ?? '').replace(/[^\d]/g, '')) || 0);
const p = [num(b.p1), num(b.p2), num(b.p3)];
const costo = num(b.costo);
const vuelve = m => [{ json: { url: 'https://panel.hogariva.shop/webhook/hogariva-productos-kwqpv0xh?msg=' + encodeURIComponent(m) } }];
if (!String(b.producto || '').startsWith('gid://shopify/Product/') || !b.v1) return vuelve('❌ No reconocí el producto.');
if (p[0] < 1000) return vuelve('❌ El precio de Lleva 1 no es válido.');
if (costo && p[0] * 0.96 <= costo) return vuelve('❌ No guardé: con ese precio pierdes plata (te cuesta $' + costo.toLocaleString('es-CO') + ').');
const vs = [{ id: b.v1, price: String(p[0]), compareAtPrice: null }];
if (b.v2 && p[1]) vs.push({ id: b.v2, price: String(p[1]), compareAtPrice: String(p[0] * 2) });  // tachado real: 2 x Lleva 1
if (b.v3 && p[2]) vs.push({ id: b.v3, price: String(p[2]), compareAtPrice: String(p[0] * 3) });
for (const v of vs.slice(1)) if (Number(v.price) >= Number(v.compareAtPrice)) v.compareAtPrice = null;  // sin descuento real, no se tacha
const r = await this.helpers.httpRequest({
  method: 'POST', url: API, json: true, timeout: 40000,
  headers: { 'X-Shopify-Access-Token': tok, 'Content-Type': 'application/json' },
  body: { query: 'mutation($p:ID!,$v:[ProductVariantsBulkInput!]!){productVariantsBulkUpdate(productId:$p,variants:$v){userErrors{field message}}}', variables: { p: b.producto, v: vs } },
});
const errs = r?.data?.productVariantsBulkUpdate?.userErrors || r?.errors || [];
if (errs.length) return vuelve('❌ Shopify no aceptó el cambio: ' + String(errs[0].message || JSON.stringify(errs[0])).slice(0, 120));
const g = costo ? ' · ganas $' + Math.round(p[0] * 0.96 - costo).toLocaleString('es-CO') + ' por unidad' : '';
return vuelve('✅ Precio guardado en la tienda: Lleva 1 $' + p[0].toLocaleString('es-CO') + g);
