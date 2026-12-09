// Subnicho fijo (la tienda agrupa los productos por este tipo: secciones de inicio y "Completa tu espacio").
const SUB = [['Belleza en casa', /belleza|maquillaje|labial|cosm|piel|u[ñn]a|cabello|pesta[ñn]|facial|perfume|spa/i], ['Iluminación', /ilumin|l[aá]mpara|luz|led|foco|bombill/i], ['Cocina', /cocina|cocinar|utensilio|cuchill|olla|sart[eé]n|especia|alimento|comida/i], ['Baño', /ba[ñn]o|ducha|inodoro|toalla|jab[oó]n/i], ['Limpieza', /limpi|polvo|trapear|escoba|mancha|desinfect|aspira/i], ['Lavandería', /lavander|ropa|planch|pelusa|tender|lavar/i], ['Organización', /organiz|almacen|estante|caj[oó]n|gancho|percha|repisa/i], ['Dormitorio', /dormit|cama|almohad|s[aá]bana|colch/i], ['Mascotas', /mascota|perro|gato/i], ['Bienestar y descanso', /bienestar|descanso|relaj|masaj|aroma|sue[ñn]o/i], ['Sala y comedor', /sala|comedor|sof[aá]|mesa/i], ['Decoración', /decora/i]];
const subnicho = t => { const s = String(t || ''); const ex = SUB.find(([n]) => n.toLowerCase() === s.toLowerCase()); if (ex) return ex[0]; const k = SUB.find(([, re]) => re.test(s + ' ' + String(($input && A && A.json && A.json.titulo) || ''))); return k ? k[0] : 'Hogar'; };
const A = $('Armar archivo Shopify').first();
const s = A.json.shop || {}; const tok = $json.access_token;
const API = 'https://c4pttu-n2.myshopify.com/admin/api/2026-10/graphql.json';
const gql = async (query, variables) => { const r = await this.helpers.httpRequest({ method: 'POST', url: API, headers: { 'X-Shopify-Access-Token': tok, 'Content-Type': 'application/json' }, body: { query, variables }, json: true, timeout: 40000 }); if (r.errors) throw new Error(JSON.stringify(r.errors).slice(0, 300)); return r.data; };
let res = { ok: false };
try {
  if (!tok) throw new Error('Sin token de Shopify');
  if (/distint/i.test(String(A.json.mismo || ''))) throw new Error('NO se publicó: el producto del proveedor es DISTINTO al del video (no es el mismo producto).');
  if (!s.precio) throw new Error('Sin precio');
  const op = 'Elige cuántas quieres';
  const fmt = n => '$' + String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  const L1 = 'Lleva 1';
  const L2 = 'Lleva 2';
  const r9 = v => Math.ceil(v / 1000) * 1000 - 100; let precio3 = s.precio2 ? s.precio * 3 : 0;
  const v1 = { optionValues: [{ optionName: op, name: L1 }], price: String(s.precio), sku: s.sku, inventoryPolicy: 'CONTINUE', inventoryItem: { tracked: false } };
  const variants = [v1];
  if (s.precio2) variants.push({ optionValues: [{ optionName: op, name: L2 }], price: String(s.precio2), compareAtPrice: String(s.precio * 2), sku: s.sku + '-X2', inventoryPolicy: 'CONTINUE', inventoryItem: { tracked: false } });
  if (precio3) variants.push({ optionValues: [{ optionName: op, name: 'Lleva 3' }], price: String(precio3), sku: s.sku + '-X3', inventoryPolicy: 'CONTINUE', inventoryItem: { tracked: false } });
  const files = (s.imgs || []).slice(0, 8).map(u => ({ originalSource: u, contentType: 'IMAGE' }));
  let cjSrc = {}; try { cjSrc = $('Leer CJ').first().json || {}; } catch (e) {}
  const linkProv = (() => { try { return String($('Normalizar').first().json.link || ''); } catch (e) { return ''; } })();
  const mf = [];
  if (cjSrc.vid) mf.push({ namespace: 'hogariva', key: 'cj_vid', type: 'single_line_text_field', value: String(cjSrc.vid) });
  if (cjSrc.pid) mf.push({ namespace: 'hogariva', key: 'cj_pid', type: 'single_line_text_field', value: String(cjSrc.pid) });
  if (linkProv) mf.push({ namespace: 'hogariva', key: 'proveedor_link', type: 'single_line_text_field', value: linkProv.slice(0, 250) });
  mf.push({ namespace: 'hogariva', key: 'proveedor', type: 'single_line_text_field', value: cjSrc.vid ? 'CJ' : (/aliexpress/i.test(linkProv) ? 'AliExpress' : 'Otro') });
  const input = { title: s.title, metafields: mf, descriptionHtml: s.html, vendor: 'Hogariva', productType: subnicho(s.tipo || s.title), status: 'ACTIVE', tags: ['hogariva', 'auto-n8n'], productOptions: [{ name: op, values: variants.map(v => ({ name: v.optionValues[0].name })) }], variants, files };
  const d = await gql('mutation($input: ProductSetInput!) { productSet(synchronous: true, input: $input) { product { id handle } userErrors { field message } } }', { input });
  const ue = d.productSet.userErrors || []; if (ue.length) throw new Error(ue.map(e => e.message).join('; '));
  const pid = d.productSet.product.id;
  const pubs = ['224648462499', '225599914147', '225601519779'].map(x => ({ publicationId: 'gid://shopify/Publication/' + x }));
  let pubErr = '';
  try { const p2 = await gql('mutation($id: ID!, $input: [PublicationInput!]!) { publishablePublish(id: $id, input: $input) { userErrors { message } } }', { id: pid, input: pubs }); pubErr = (p2.publishablePublish.userErrors || []).map(e => e.message).join('; '); } catch (e) { pubErr = e.message; }
  // Catálogo de cada país: el producto solo se puede comprar en los países donde hay envío.
  try { const CAT = { CO: '237837353123', MX: '237512523939', CL: '237512556707', EC: '237512589475', PE: '237512622243', US: '237512655011', ES: '237512687779', VE: '237512917155', AR: '240393552035' }; let ps = ''; try { ps = String($('Normalizar').first().json.paises || ''); } catch (e) {} const ins = ps.split(',').map(x => CAT[x.trim()]).filter(Boolean).map(x => ({ publicationId: 'gid://shopify/Publication/' + x })); if (ins.length) { const p3 = await gql('mutation($id: ID!, $input: [PublicationInput!]!) { publishablePublish(id: $id, input: $input) { userErrors { message } } }', { id: pid, input: ins }); const e3 = (p3.publishablePublish.userErrors || []).map(e => e.message).join('; '); if (e3) pubErr = (pubErr ? pubErr + '; ' : '') + e3; } } catch (e) { pubErr = (pubErr ? pubErr + '; ' : '') + 'países: ' + e.message; }
  res = { ok: true, id: pid, handle: d.productSet.product.handle, url: 'https://hogariva.shop/products/' + d.productSet.product.handle, admin: 'https://admin.shopify.com/store/c4pttu-n2/products/' + pid.split('/').pop(), pubErr, paises: ps.split(',').filter(Boolean) };
} catch (e) { res = { ok: false, error: String(e.message || e).slice(0, 300) }; }
const box = res.ok
  ? '<div style="border:2px solid #2E7D32;border-radius:10px;padding:10px 12px;margin:0 0 12px;font-family:Arial"><b style="color:#2E7D32">✅ Publicado en Shopify</b> · <a href="' + res.url + '">ver en la tienda</a> · <a href="' + res.admin + '">editar</a><br><span style="font-size:13px;color:#555">Se vende en: Colombia (único mercado activo de la tienda) · canales: tienda online, Facebook/Instagram, TikTok' + (res.pubErr ? ' · aviso: ' + res.pubErr : '') + '</span></div>'
  : '<div style="border:2px solid #C62828;border-radius:10px;padding:10px 12px;margin:0 0 12px;font-family:Arial"><b style="color:#C62828">⚠️ No se pudo publicar en Shopify</b><br><span style="font-size:13px">' + (res.error || '') + ' · Usa el archivo adjunto para importarlo.</span></div>';
return [{ json: { ...A.json, html: box + (A.json.html || ''), shopify: res }, binary: A.binary }];