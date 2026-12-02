// Nodo "Reordenar fotos" del flujo "Ordenar fotos" (webhook hogariva-fotos-orden-x7k2qp)
// Recibe: { productId, agregar?: [urls], orden?: [índices sobre la lista FINAL], borrador?: true, motivo?: "..." }
const b = $('Webhook fotos').first().json.body || {};
const tok = $json.access_token;
const API = 'https://c4pttu-n2.myshopify.com/admin/api/2026-10/graphql.json';
const gql = async (query, variables) => { const r = await this.helpers.httpRequest({ method: 'POST', url: API, headers: { 'X-Shopify-Access-Token': tok, 'Content-Type': 'application/json' }, body: { query, variables }, json: true, timeout: 40000 }); if (r.errors) throw new Error(JSON.stringify(r.errors).slice(0, 300)); return r.data; };
const pid = String(b.productId || '');
if (!/^gid:\/\/shopify\/Product\/\d+$/.test(pid)) return [{ json: { ok: false, error: 'datos inválidos' } }];
const out = { ok: true };
const agregar = (b.agregar || []).filter(u => /^https:\/\//.test(String(u))).slice(0, 8);
if (agregar.length) {
  const r = await gql('mutation($p: ProductUpdateInput!, $m: [CreateMediaInput!]) { productUpdate(product: $p, media: $m) { userErrors { message } } }',
    { p: { id: pid }, m: agregar.map(u => ({ originalSource: u, mediaContentType: 'IMAGE', alt: String(b.alt || '') })) });
  out.agregadas = agregar.length; out.erroresAgregar = r.productUpdate.userErrors;
}
let media = [];
for (let i = 0; i < 12; i++) { const d = await gql('query($id: ID!) { product(id: $id) { media(first: 20) { nodes { id status } } } }', { id: pid }); media = d.product?.media?.nodes || []; if (media.length && media.every(m => m.status === 'READY' || m.status === 'FAILED')) break; await new Promise(r => setTimeout(r, 5000)); }
out.fotos = media.filter(m => m.status === 'READY').length;
const orden = (b.orden || []).map(Number);
if (orden.length) {
  const moves = orden.filter(i => media[i]).map((i, k) => ({ id: media[i].id, newPosition: String(k) }));
  const r = await gql('mutation($id: ID!, $moves: [MoveInput!]!) { productReorderMedia(id: $id, moves: $moves) { job { id } mediaUserErrors { message } } }', { id: pid, moves });
  out.movidas = moves.length; out.erroresOrden = r.productReorderMedia.mediaUserErrors;
}
if (b.borrador) {
  const r = await gql('mutation($p: ProductUpdateInput!) { productUpdate(product: $p) { userErrors { message } } }',
    { p: { id: pid, status: 'DRAFT' } });
  out.borrador = !(r.productUpdate.userErrors || []).length; out.motivo = b.motivo || '';
}
return [{ json: out }];
