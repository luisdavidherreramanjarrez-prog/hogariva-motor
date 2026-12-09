// Nodo "Revisar y arreglar" del flujo "Hogariva · Vigilante" (cada 6 horas + webhook)
// Revisa cada producto activo y ARREGLA solo lo que es seguro arreglar. Lo demás queda como alerta en el panel.
const tok = $('Token Shopify').first().json.access_token;
const API = 'https://c4pttu-n2.myshopify.com/admin/api/2026-10/graphql.json';
const gql = async (query, variables) => { const r = await this.helpers.httpRequest({ method: 'POST', url: API, headers: { 'X-Shopify-Access-Token': tok, 'Content-Type': 'application/json' }, body: { query, variables }, json: true, timeout: 40000 }); if (r.errors) throw new Error(JSON.stringify(r.errors).slice(0, 300)); return r.data; };
const PUB = { CO: '237837353123', MX: '237512523939', CL: '237512556707', EC: '237512589475', PE: '237512622243', US: '237512655011', ES: '237512687779', VE: '237512917155', AR: '240393552035' };
const NOMBRE = { CO: 'Colombia', MX: 'México', CL: 'Chile', EC: 'Ecuador', PE: 'Perú', US: 'EE. UU.', ES: 'España', VE: 'Venezuela' };
const TIPOS = ['Belleza en casa', 'Iluminación', 'Cocina', 'Baño', 'Limpieza', 'Lavandería', 'Organización', 'Dormitorio', 'Mascotas', 'Bienestar y descanso', 'Sala y comedor', 'Decoración', 'Hogar'];
const campos = Object.entries(PUB).map(([k, v]) => `${k}: publishedOnPublication(publicationId: "gid://shopify/Publication/${v}")`).join(' ');
const d = await gql(`{ products(first: 100, query: "status:active") { nodes { id title handle productType mediaCount { count }
  metafields(first: 10, namespace: "hogariva") { nodes { key value } } variants(first: 5) { nodes { title price compareAtPrice } } ${campos} } } }`);
const P = d.products.nodes;
const alertas = [], arreglos = [];
const num = v => Number(v || 0);
for (const p of P) {
  const mf = Object.fromEntries((p.metafields.nodes || []).map(m => [m.key, m.value]));
  const esCJ = /cjdropshipping/i.test(mf.proveedor_link || '') || !!mf.cj_pid || mf.proveedor === 'CJ';
  const paises = Object.keys(PUB).filter(k => p[k]);
  const a = (problema, como) => alertas.push({ producto: p.title, handle: p.handle, problema, como });
  // 1) Regla de Luis (2-dic): los productos de CJ NO se venden en Colombia (Colombia será AliExpress). Se arregla solo.
  if (esCJ && p.CO) {
    const r = await gql('mutation($id: ID!, $i: [PublicationInput!]!) { publishableUnpublish(id: $id, input: $i) { userErrors { message } } }', { id: p.id, i: [{ publicationId: 'gid://shopify/Publication/' + PUB.CO }] });
    const e = (r.publishableUnpublish.userErrors || []).map(x => x.message).join('; ');
    if (e) a('Es de CJ y está a la venta en Colombia', 'No pude quitarlo solo: ' + e); else { arreglos.push(p.title + ': quitado de Colombia (es de CJ)'); paises.splice(paises.indexOf('CO'), 1); }
  }
  // 2) Que se venda en algún país
  if (!paises.length) a('No se vende en ningún país', 'Revisa a qué países envía el proveedor y publícalo en esos catálogos');
  // 3) Fotos (mínimo 4)
  if (p.mediaCount.count < 4) a(`Solo tiene ${p.mediaCount.count} foto(s), mínimo 4`, 'El sistema completa con escenas del video al publicar; si no alcanza, súbele fotos');
  // 4) Precios de los 3 paquetes
  const v = p.variants.nodes, v1 = v.find(x => /1/.test(x.title)), v2 = v.find(x => /2/.test(x.title)), v3 = v.find(x => /3/.test(x.title));
  if (!v1 || !v2 || !v3) a('No tiene los 3 paquetes (Lleva 1, 2 y 3)', 'Revisa las variantes en Shopify');
  else {
    const p1 = num(v1.price), p2 = num(v2.price), p3 = num(v3.price);
    if (!(p2 > p1 && p2 < 2 * p1)) a(`El Lleva 2 ($${p2.toLocaleString('es-CO')}) no es una oferta real frente a 2 × Lleva 1`, 'Usa "Usar estos precios" en Publicados');
    if (Math.abs(p3 - 3 * p1) > 1) a(`El Lleva 3 debe ser 3 × Lleva 1 ($${(3 * p1).toLocaleString('es-CO')}) y es $${p3.toLocaleString('es-CO')}`, 'Corrige el precio del Lleva 3');
    if (num(v2.compareAtPrice) && Math.abs(num(v2.compareAtPrice) - 2 * p1) > 1) a('El precio tachado del Lleva 2 no es 2 × Lleva 1', 'Corrige el precio tachado');
  }
  // 5) Subnicho válido (para las secciones de la tienda)
  if (!TIPOS.includes(p.productType)) a(`Subnicho "${p.productType || 'vacío'}" no está en la lista`, 'Ponle uno de: ' + TIPOS.join(', '));
}
const informe = { fecha: new Date().toISOString(), revisados: P.length, arreglos, alertas };
try {
  await this.helpers.httpRequest({ method: 'POST', url: 'https://panel.hogariva.shop/webhook/hg-frame-ENGOD9gjuc-up', json: true,
    body: { id: 'vigilante_out', b64: Buffer.from(JSON.stringify(informe)).toString('base64') }, timeout: 30000 });
} catch (e) { informe.errorGuardar = e.message; }
return [{ json: informe }];
