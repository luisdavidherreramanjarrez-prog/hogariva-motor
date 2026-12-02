// Nodo "Armar página" del flujo "Hogariva · Hoja de productos publicados (página)"
const tok = $('Token Shopify').first().json.access_token;
const API = 'https://c4pttu-n2.myshopify.com/admin/api/2026-10/graphql.json';
const gql = async (query, variables) => {
  try {
    const r = await this.helpers.httpRequest({ method: 'POST', url: API, headers: { 'X-Shopify-Access-Token': tok, 'Content-Type': 'application/json' }, body: { query, variables }, json: true, timeout: 40000 });
    return r.data || {};
  } catch (e) { return {}; }
};
const P = (await gql('{ products(first:60, sortKey:CREATED_AT, reverse:true){ nodes{ id title handle status createdAt featuredMedia{ preview{ image{ url } } } variants(first:5){ nodes{ id title price compareAtPrice } } } } }')).products?.nodes || [];
const desde = new Date(Date.now() - 30 * 864e5).toISOString().slice(0, 10);
const O = (await gql(`{ orders(first:200, query:"created_at:>=${desde}"){ nodes{ name createdAt test cancelledAt totalPriceSet{shopMoney{amount}} lineItems(first:10){nodes{ quantity originalTotalSet{shopMoney{amount}} product{ id } variant{ title } }} } } }`)).orders?.nodes || [];
const pedidos = O.filter(o => !o.test && !o.cancelledAt);

const pubRows = $('Leer publicados').all().map(i => i.json).filter(r => r && r.producto);
const cands = $('Leer candidatos').all().map(i => i.json);
const q = $('Abrir hoja').first().json.query || {};
const msg = String(q.msg || '');
let vig = null; try { vig = await this.helpers.httpRequest({ method: 'GET', url: 'https://panel.hogariva.shop/webhook/hg-frame-ENGOD9gjuc/hg-frame-ENGOD9gjuc/vigilante_out.jpg', json: true, timeout: 15000 }); if (typeof vig === 'string') vig = JSON.parse(vig); } catch (e) { vig = null; }

const esc = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
const cop = v => '$' + Math.round(Number(v || 0)).toLocaleString('es-CO');
const num = v => Number(String(v ?? '').replace(/[^\d.-]/g, '')) || 0;
const handleDe = l => (String(l || '').match(/\/products\/([^/?#]+)/) || [])[1] || '';

// ventas por producto y por día
const porProd = {}, porDia = {};
for (let k = 29; k >= 0; k--) porDia[new Date(Date.now() - k * 864e5).toISOString().slice(0, 10)] = { n: 0, cop: 0 };
for (const o of pedidos) {
  const d = String(o.createdAt).slice(0, 10);
  if (porDia[d]) { porDia[d].n++; porDia[d].cop += num(o.totalPriceSet?.shopMoney?.amount); }
  for (const li of o.lineItems?.nodes || []) {
    const id = li.product?.id; if (!id) continue;
    const x = porProd[id] = porProd[id] || { u: 0, cop: 0, ped: 0 };
    const mult = /3/.test(li.variant?.title || '') ? 3 : /2/.test(li.variant?.title || '') ? 2 : 1;
    x.u += (li.quantity || 1) * mult; x.cop += num(li.originalTotalSet?.shopMoney?.amount); x.ped++;
  }
}

// unir: producto de Shopify + fila de la hoja (costos) + candidato (presupuesto por país)
const items = P.map(p => {
  const row = pubRows.find(r => handleDe(r.link_tienda) === p.handle) || {};
  // Un mismo video puede tener varios intentos (rechazados y el que pasó): se usa el que SÍ trae los datos por país
  const presDe = c => { try { return (JSON.parse(c?.detalle || '{}').presupuesto) || []; } catch (e) { return []; } };
  const delVideo = cands.filter(c => c.video && row.video && String(c.video).split('?')[0] === String(row.video).split('?')[0]);
  const cand = delVideo.filter(c => presDe(c).length).pop() || delVideo.pop();
  const pres = presDe(cand);
  const vs = p.variants.nodes;
  const v1 = vs.find(v => /1/.test(v.title)) || vs[0] || {}, v2 = vs.find(v => /2/.test(v.title)), v3 = vs.find(v => /3/.test(v.title));
  const costo = num(row.costo_total_cop);
  const s = porProd[p.id] || { u: 0, cop: 0, ped: 0 };
  const gan1 = costo ? num(v1.price) * 0.96 - costo : null;
  return { p, row, pres, cand, v1, v2, v3, costo, s, gan1, img: p.featuredMedia?.preview?.image?.url || '' };
});
const activos = items.filter(i => i.p.status === 'ACTIVE');
const ingresos = pedidos.reduce((a, o) => a + num(o.totalPriceSet?.shopMoney?.amount), 0);
const ganTotal = items.reduce((a, i) => a + (i.costo ? i.s.cop * 0.96 - i.s.u * i.costo : 0), 0);

const kpi = (t, v, sub) => `<div class="k"><div class="kt">${t}</div><div class="kv">${v}</div>${sub ? `<div class="ks">${sub}</div>` : ''}</div>`;
const editor = i => {
  if (!i.v1.id) return '';
  const fp = filasPais(i).map(x => ({ n: x.pais, pc: Math.round(x.pc || 0), ec: Math.round(x.ec || 0), m: x.m, t: x.ctCOP ? (num(x.ct) / x.ctCOP) : 1 }));
  const selP = fp.length ? `<label class="selp">País<select name="pais" onchange="calc(this.form)">${fp.map((x, k) => `<option value="${k}">${esc(x.n)}</option>`).join('')}</select></label>` : '';
  return `<form class="ed" method="POST" action="https://panel.hogariva.shop/webhook/hogariva-precio" onsubmit="return confirmar(this)">
    <input type="hidden" name="producto" value="${esc(i.p.id)}"><input type="hidden" name="handle" value="${esc(i.p.handle)}">
    <input type="hidden" name="costo" value="${i.costo}">
    <input type="hidden" name="v1" value="${esc(i.v1.id)}"><input type="hidden" name="v2" value="${esc(i.v2?.id || '')}"><input type="hidden" name="v3" value="${esc(i.v3?.id || '')}">
    <script type="application/json" data-paises>${JSON.stringify(fp).replace(/</g, '\\u003c')}</script>
    <div class="edt">✏️ Cambiar precio de venta</div>
    <div class="sub" style="font-size:12px;margin:-2px 0 8px">El precio de la tienda es uno solo, en pesos colombianos. Elige un país para ver cuánto paga la clienta en su moneda y cuánto ganas allá.</div>
    <div class="edr">${selP}
      <label>Lleva 1<input name="p1" inputmode="numeric" value="${Math.round(num(i.v1.price))}" oninput="calc(this.form)"></label>
      <label>Lleva 2<input name="p2" inputmode="numeric" value="${Math.round(num(i.v2?.price))}" oninput="calc(this.form)"></label>
      <label>Lleva 3<input name="p3" inputmode="numeric" value="${Math.round(num(i.v3?.price))}" oninput="calc(this.form)"></label>
      <button>Guardar en la tienda</button>
    </div>
    <div class="edc" data-c>${i.costo ? '' : 'Sin costo registrado: no puedo calcular la ganancia.'}</div>
  </form>`;
};
const fmt = (v, m) => (m === 'USD' || m === 'EUR' ? Number(v || 0).toFixed(2) : Math.round(Number(v || 0)).toLocaleString('es-CO')) + ' ' + m;
const filasPais = i => {
  const cu = num(i.cand?.costo_usd);
  const out = i.pres.map(x => {
    const ct = num(x.costo_total) || 0, eu = Number(x.envio_usd || 0);
    const tasa = (cu + eu) ? ct / (cu + eu) : 0;
    const cp = x.costo_producto != null ? Number(x.costo_producto) : cu * tasa;
    const en = x.envio != null ? Number(x.envio) : eu * tasa;
    return { pais: x.pais, m: x.moneda, cp, en, eu, ct, precio: x.precio, p2: x.precio_x2, gan: x.ganancia, mg: x.margen, dias: x.dias,
             usd: cu + eu };
  });
  const copUsd = (num(i.row.costo_producto_cop) && cu) ? num(i.row.costo_producto_cop) / cu : 4100;
  out.forEach(x => { x.ctCOP = x.usd != null ? x.usd * copUsd : x.ct; x.pc = x.usd != null ? cu * copUsd : num(x.cp); x.ec = Math.max(0, x.ctCOP - x.pc); });
  if (!out.length && i.costo) {  // solo si no hay datos por país (producto manual)  // Colombia: de la hoja de publicados (precio real de la tienda)
    const pr = num(i.v1.price), ct = num(i.costo);
    out.unshift({ pais: 'Colombia (tu tienda)', m: 'COP', cp: num(i.row.costo_producto_cop), en: num(i.row.envio_cop), eu: null, ct, precio: pr,
                  p2: num(i.v2?.price), gan: Math.round(pr * 0.96 - ct), mg: pr ? Math.round((pr * 0.96 - ct) * 100 / pr) : 0, dias: String(i.row.entrega || '').replace(/ días.*/, ''),
                  usd: null, ctCOP: ct, pc: num(i.row.costo_producto_cop), ec: num(i.row.envio_cop) });
  }
  return out;
};
// El costo de arriba (Te cuesta / Ganas) = el del país MÁS CARO donde de verdad se vende (no Colombia si no se vende allá)
for (const i of items) { const f = filasPais(i); if (i.pres.length && f.length) { i.costo = Math.max(...f.map(x => x.ctCOP || 0)); i.gan1 = i.costo ? num(i.v1.price) * 0.96 - i.costo : null; } }
const ganTotal2 = items.reduce((a, i) => a + (i.costo ? i.s.cop * 0.96 - i.s.u * i.costo : 0), 0);
const presTabla = i => {
  const f = filasPais(i);
  if (!f.length) return '<div class="sub" style="margin-top:10px">Sin costos por país todavía (este producto se publicó con el sistema anterior).</div>';
  // Costo de cada paquete: n productos + envío (el envío de 2 o 3 unidades se calcula 1,5× y 2× el de 1, para ir seguros).
  const costoN = (x, n) => n * x.pc + x.ec * (1 + 0.5 * (n - 1));
  const pr = [num(i.v1.price), num(i.v2?.price), num(i.v3?.price)];
  const MIN = [50000, 75000, 95000];
  const r9 = v => Math.ceil(v / 1000) * 1000 - 100;
  const caro = f.reduce((a, x) => (x.ec > (a.ec || -1) ? x : a), {});
  // Precios recomendados (la misma fórmula que usa el sistema al publicar)
  const rec1 = r9((caro.pc + caro.ec + MIN[0]) / 0.96);
  const rec2 = r9((costoN(caro, 2) + 50000) / 0.96 / 0.92); // Lleva 2 para vender: lo mínimo que deja $50.000 aun con la bienvenida
  const rec3 = rec1 * 3; // regla de Luis: Lleva 3 = precio de comprar 3, sin oferta
  const g = (x, n) => pr[n - 1] ? Math.round(pr[n - 1] * 0.96 - costoN(x, n)) : null;
  const gB = x => pr[1] ? Math.round(pr[1] * 0.92 * 0.96 - costoN(x, 2)) : null;
  const malos = [];
  f.forEach(x => { [1, 2, 3].forEach(n => { const v = g(x, n); if (v != null && v < 50000) malos.push(x.pais + ' (Lleva ' + n + ')'); }); const b = gB(x); if (b != null && b < 30000) malos.push(x.pais + ' (Lleva 2 con bienvenida)'); });
  const ok = !malos.length;
  const aviso = `<div class="${ok ? 'okb' : 'al'}" style="margin-top:10px">${ok ? '✅ Con tus precios ganas en <b>todos</b> los países y en los 3 paquetes.' : '⚠️ Ganas poco o pierdes en: <b>' + esc(malos.join(', ')) + '</b>.'}
    <br>Precios recomendados (el envío más caro es a ${esc(caro.pais)}): <b>Lleva 1 ${cop(rec1)}</b> · <b>Lleva 2 ${cop(rec2)}</b> · <b>Lleva 3 ${cop(rec3)}</b>.
    <button type="button" class="btn" style="margin-left:6px;padding:4px 10px;font-size:13px" onclick="var fm=this.closest('.pr').parentNode.querySelector('form');if(fm){fm.p1.value=${rec1};fm.p2.value=${rec2};if(fm.p3)fm.p3.value=${rec3};calc(fm);fm.scrollIntoView({block:'center'})}">Usar estos precios</button></div>`;
  const c2 = (cost, gan, min, n, k) => gan == null ? `<td data-n="${n}" data-k="${k}">—</td>` : `<td data-n="${n}" data-k="${k}"><small style="color:#5E6A63">Te cuesta ${cop(cost)}</small><br><b class="${gan < min ? 'lo' : 'hi'}">Ganas ${cop(gan)}</b></td>`;
  const pB = pr[1] ? Math.round(pr[1] * 0.92) : 0;
  return `<div class="pr"><div class="edt" style="margin-top:12px">🌎 Costos y ganancia por país y por paquete</div>${aviso}<div style="overflow-x:auto"><table>
  <tr><th>País</th><th>Producto<br><small>por unidad</small></th><th>Envío<br><small>de 1 unidad</small></th><th>Lleva 1<br><small data-h="1">vendes a ${cop(pr[0])}</small></th><th>Lleva 2<br><small data-h="2">vendes a ${pr[1] ? cop(pr[1]) : '—'}</small></th><th>Lleva 2 con oferta de bienvenida<br><small data-h="b">vendes a ${pB ? cop(pB) + ' (−8%)' : '—'}</small></th><th>Lleva 3<br><small data-h="3">vendes a ${pr[2] ? cop(pr[2]) : '—'}</small></th><th>Llega en</th></tr>
  ${f.map((x, k) => `<tr><td><b>${esc(x.pais)}</b></td><td>${fmt(x.cp, x.m)}<br><small>${cop(x.pc)}</small></td><td>${fmt(x.en, x.m)}<br><small>${cop(x.ec)}</small></td>${c2(costoN(x, 1), g(x, 1), 50000, 1, k)}${c2(costoN(x, 2), g(x, 2), 50000, 2, k)}${c2(costoN(x, 2), gB(x), 30000, 'b', k)}${c2(costoN(x, 3), g(x, 3), 50000, 3, k)}<td>${esc(x.dias)} días</td></tr>`).join('')}
  </table></div><div class="sub" style="font-size:12px;margin-top:4px">"Te cuesta" = productos + envío de ese paquete a ese país (el envío de 2 y 3 unidades se calcula 1,5× y 2× el de una, para ir seguros). "Ganas" = precio de venta − lo que te cuesta − 4% de pasarela, sin anuncios. Verde = ganas $50.000 o más ($30.000 en la oferta de bienvenida).</div></div>`;
};
const card = i => {
  const st = i.p.status === 'ACTIVE' ? '<span class="b ok">En venta</span>' : '<span class="b no">Borrador</span>';
  const g = i.gan1 == null ? '—' : cop(i.gan1);
  const alerta = i.gan1 != null && i.gan1 < 50000 ? `<div class="al">⚠️ Ganancia por unidad ${cop(i.gan1)}: está por debajo de tu mínimo de $50.000.</div>` : '';
  return `<div class="c">
    <div class="top">${i.img ? `<img src="${esc(i.img)}">` : '<div class="ph"></div>'}
      <div class="tt"><div class="n">${esc(i.p.title)}</div><div class="m">${st} · publicado ${esc(String(i.p.createdAt).slice(0, 10))}</div>
      <div class="lk"><a target="_blank" href="https://hogariva.shop/products/${esc(i.p.handle)}">Ver en la tienda</a>${i.row.video ? ` · <a target="_blank" href="${esc(i.row.video)}">Video</a>` : ''}${i.row.link_proveedor ? ` · <a target="_blank" href="${esc(i.row.link_proveedor)}">Proveedor</a>` : ''}</div></div></div>
    <div class="g4">${kpi('Precio Lleva 1', cop(i.v1.price))}${kpi('Te cuesta', i.costo ? cop(i.costo) : '—', 'producto + envío')}${kpi('Ganas por unidad', g, 'sin anuncios, −4% pasarela')}${kpi('Vendidas (30 días)', i.s.u, i.s.ped ? i.s.ped + ' pedidos · ' + cop(i.s.cop) : 'aún sin ventas')}</div>
    ${alerta}${presTabla(i)}${editor(i)}</div>`;
};
const dias = Object.keys(porDia);
const datos = {
  dias: dias.map(d => d.slice(8) + '/' + d.slice(5, 7)), ventas: dias.map(d => porDia[d].n), cop: dias.map(d => Math.round(porDia[d].cop)),
  prods: items.map(i => i.p.title.slice(0, 22)), gan: items.map(i => Math.round(i.gan1 || 0)), und: items.map(i => i.s.u),
};
const html = `<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Hogariva · Productos publicados</title>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500;12..96,700&family=Figtree:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>.selp select{display:block;margin-top:4px;padding:9px 10px;border:1px solid #DDE2DC;border-radius:10px;font:inherit;background:#fff;min-width:170px}
body{margin:0;line-height:1.5;background:#EEF0EC;color:#1F2A24;font-family:Figtree,system-ui,sans-serif}
.w{max-width:1000px;margin:0 auto;padding:0 18px 40px}.nav{max-width:1000px;margin:0 auto;padding:16px 18px;display:flex;align-items:center;gap:18px;flex-wrap:wrap}.logo{font:700 22px 'Bricolage Grotesque',sans-serif;text-decoration:none;color:#1F2A24;letter-spacing:-.02em}.nav nav{display:flex;gap:4px;flex-wrap:wrap}.nav nav a{text-decoration:none;padding:7px 12px;border-radius:999px;font-weight:500;font-size:14.5px;color:#5E6A63}.nav nav a.on{background:#1F2A24;color:#fff}.nav nav a:hover:not(.on){background:#fff}.c,.box,.k{border:1px solid #DDE2DC}.nav a.logo{color:#1F2A24!important}.c .k{border:0}
h1{font-family:'Bricolage Grotesque',sans-serif;letter-spacing:-.02em;font-size:26px;margin:4px 0}h2{font-family:'Bricolage Grotesque',sans-serif;letter-spacing:-.02em;font-size:19px;margin:22px 0 10px}
.sub{color:#5E6A63;font-size:14px}.nav a{color:#B4583B;font-weight:700;text-decoration:none;margin-right:14px;font-size:14px}
.g4{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}@media(max-width:700px){.g4{grid-template-columns:repeat(2,minmax(0,1fr))}}
.k{background:#fff;border-radius:12px;padding:12px}.kt{font-size:12.5px;color:#5E6A63}.kv{font-size:22px;font-weight:700;margin-top:2px}.ks{font-size:11.5px;color:#7C8780;margin-top:2px}
.ch{display:grid;grid-template-columns:minmax(0,1.4fr) minmax(0,1fr);gap:12px}@media(max-width:700px){.ch{grid-template-columns:1fr}}
.box{background:#fff;border-radius:14px;padding:14px}.bt{font-weight:700;margin-bottom:8px}
.c{background:#fff;border-radius:16px;padding:16px;margin-bottom:14px}.c .k{background:#EEF0EC}
.top{display:flex;gap:14px;margin-bottom:12px}.top img,.ph{width:84px;height:84px;object-fit:cover;border-radius:12px;background:#DCE8E0}
.n{font-weight:700;font-size:17px}.m{font-size:13px;color:#5E6A63;margin:3px 0}.lk a{color:#4F7A63;font-size:13.5px}
.b{display:inline-block;padding:2px 8px;border-radius:20px;font-size:12px;font-weight:700}.ok{background:#E2F1E6;color:#1E6B3A}.no{background:#EEE7DF;color:#5E6A63}
.al{background:#FBE9E6;color:#9A2F22;border-radius:10px;padding:8px 10px;margin-top:10px;font-size:13.5px}
.ed{margin-top:12px;border:1px dashed #C9D3CB;border-radius:12px;padding:10px}.edt{font-weight:700;font-size:14px;margin-bottom:6px}
.edr{display:flex;gap:8px;flex-wrap:wrap;align-items:flex-end}.edr label{font-size:12px;color:#5E6A63;display:flex;flex-direction:column;gap:3px}
.edr input{width:110px;padding:8px;border:1px solid #C9D3CB;border-radius:8px;font-size:15px;font-family:inherit}
.edr button{background:#B4583B;color:#fff;border:0;border-radius:8px;padding:10px 14px;font-weight:700;font-family:inherit;cursor:pointer}
.edc{font-size:13px;margin-top:6px;color:#1F2A24}
.pr{margin-top:10px}.pr summary{cursor:pointer;color:#4F7A63;font-weight:700;font-size:14px}.pr table{width:100%;border-collapse:collapse;font-size:13px;margin-top:6px}
.pr th{background:#DCE8E0;text-align:left;padding:7px;white-space:nowrap}.pr td{padding:7px;border-bottom:1px solid #E6EAE5;white-space:nowrap}.pr small{color:#7C8780}.hi{color:#1E6B3A}.okb{background:#E2F1E6;color:#1E6B3A;border-radius:10px;padding:8px 10px;font-size:13.5px}.lo{color:#9A2F22}
.msg{background:#E2F1E6;color:#1E6B3A;border-radius:12px;padding:10px 12px;margin:10px 0;font-weight:700}.msg.err{background:#FBE9E6;color:#9A2F22}
</style></head><body><header class="nav"><a class="logo" href="https://panel.hogariva.shop/webhook/hogariva-panel">Hogariva</a><nav><a href="https://panel.hogariva.shop/webhook/hogariva-panel">Inicio</a><a href="https://panel.hogariva.shop/webhook/hogariva-tablero">Revisar</a><a class="on" href="https://panel.hogariva.shop/webhook/hogariva-productos-kwqpv0xh">Publicados</a><a href="https://panel.hogariva.shop/form/hogariva-links">Mandar videos</a></nav></header><div class="w">

<h1>Productos publicados</h1><div class="sub">Precios en pesos colombianos · ganancia sin anuncios y con 4% de pasarela descontado · se actualiza al abrir</div>
${msg ? `<div class="msg ${msg.startsWith('❌') ? 'err' : ''}">${esc(msg)}</div>` : ''}
<h2>Resumen de los últimos 30 días</h2>
<div class="g4">${kpi('En venta', activos.length, items.length - activos.length ? (items.length - activos.length) + ' en borrador' : '')}${kpi('Pedidos', pedidos.length, '')}${kpi('Ingresos', cop(ingresos), '')}${kpi('Ganancia estimada', cop(ganTotal2), 'sin anuncios')}</div>
<div class="ch" style="margin-top:12px"><div class="box"><div class="bt">Pedidos e ingresos por día</div><div style="height:210px"><canvas id="c1"></canvas></div></div>
<div class="box"><div class="bt">Ganancia por unidad de cada producto</div><div style="height:210px"><canvas id="c2"></canvas></div></div></div>
${vig ? `<div style="border:1px solid ${(vig.alertas||[]).length ? '#C4512E' : '#2E7D46'};background:${(vig.alertas||[]).length ? '#FFF5EF' : '#EEF8EF'};border-radius:12px;padding:12px 14px;margin:10px 0 16px"><b>${(vig.alertas||[]).length ? '⚠️ El vigilante encontró ' + vig.alertas.length + ' problema(s)' : '✅ Vigilante: todo en orden'}</b> <small style="color:#6b5f59">· revisó ${vig.revisados} productos · ${new Date(vig.fecha).toLocaleString('es-CO', { timeZone: 'America/Bogota' })} · se revisa solo cada 6 horas</small>${(vig.arreglos||[]).length ? `<div style="margin-top:6px">Arreglado solo: ${vig.arreglos.map(esc).join(' · ')}</div>` : ''}${(vig.alertas||[]).map(x => `<div style="margin-top:6px">• <b>${esc(x.producto)}</b>: ${esc(x.problema)}. <small>${esc(x.como)}</small></div>`).join('')}</div>` : ''}<h2>Tus productos (${items.length})</h2>
${items.map(card).join('') || '<div class="c">Todavía no hay productos en la tienda.</div>'}
<div class="sub" style="margin:14px 0">Visitas por producto: falta un permiso de Shopify (reportes). Cuando se active, aquí salen visitas, carritos y conversión.</div>
</div>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<script>
const D=${JSON.stringify(datos)};
const g='#7C8780';
new Chart(document.getElementById('c1'),{data:{labels:D.dias,datasets:[{type:'bar',label:'Pedidos',data:D.ventas,backgroundColor:'#4F7A63',borderRadius:5,yAxisID:'y'},{type:'line',label:'Ingresos (COP)',data:D.cop,borderColor:'#1F2A24',pointRadius:0,tension:.3,yAxisID:'y1'}]},options:{maintainAspectRatio:false,plugins:{legend:{labels:{color:g,boxWidth:10}}},scales:{x:{ticks:{color:g,maxTicksLimit:8},grid:{display:false}},y:{ticks:{color:g,precision:0},beginAtZero:true},y1:{position:'right',grid:{display:false},ticks:{color:g},beginAtZero:true}}}});
new Chart(document.getElementById('c2'),{type:'bar',data:{labels:D.prods,datasets:[{label:'Ganancia por unidad',data:D.gan,backgroundColor:D.gan.map(v=>v<50000?'#E0A458':'#4F7A63')}]},options:{indexAxis:'y',maintainAspectRatio:false,plugins:{legend:{display:false}},scales:{x:{ticks:{color:g},beginAtZero:true},y:{ticks:{color:'#1F2A24',font:{size:11}}}}}});
function paisesDe(f){try{return JSON.parse(f.querySelector('[data-paises]').textContent)}catch(e){return[]}}
function ganN(x,n,p){return Math.round(p*0.96-(n*x.pc+x.ec*(1+0.5*(n-1))))}
function tablaViva(f,P,p){const box=f.parentNode.querySelector('.pr');if(!box)return;const c$=v=>'$'+Math.round(v).toLocaleString('es-CO');const cN=(x,n)=>n*x.pc+x.ec*(1+0.5*(n-1));const pb=Math.round(p[1]*0.92);
box.querySelectorAll('[data-h]').forEach(h=>{const n=h.dataset.h;const v=n==='b'?pb:p[n-1];h.textContent='vendes a '+(v?c$(v)+(n==='b'?' (−8%)':''):'—')});
box.querySelectorAll('td[data-n]').forEach(td=>{const x=P[+td.dataset.k];if(!x)return;const n=td.dataset.n;const q=n==='b'?2:+n;const v=n==='b'?pb:p[q-1];if(!v){td.textContent='—';return}const cost=cN(x,q);const g=Math.round(v*0.96-cost);const min=n==='b'?30000:50000;td.innerHTML='<small style="color:#5E6A63">Te cuesta '+c$(cost)+'</small><br><b class="'+(g<min?'lo':'hi')+'">Ganas '+c$(g)+'</b>'});}
function calc(f){const el=f.querySelector('[data-c]');const P=paisesDe(f);const p=[+f.p1.value||0,+f.p2.value||0,+f.p3.value||0];
if(!P.length){const c=+f.costo.value||0;if(!c)return;const g=p.map((v,k)=>Math.round(v*0.96-c*(k+1)));el.innerHTML=(g[0]<50000?'⚠️ ':'✅ ')+g.map((v,k)=>'Lleva '+(k+1)+': ganas $'+v.toLocaleString('es-CO')).join(' · ');return}
const x=P[+(f.pais?f.pais.value:0)]||P[0];const loc=v=>{const n=v*x.t;return (x.m==='USD'||x.m==='EUR'?n.toFixed(2):Math.round(n).toLocaleString('es-CO'))+' '+x.m};
const filas=p.map((v,k)=>{if(!v)return'';const g=ganN(x,k+1,v);return '<div>'+(g<50000?'⚠️':'✅')+' <b>Lleva '+(k+1)+'</b>: la clienta paga <b>'+loc(v)+'</b> · ganas <b style="color:'+(g<50000?'#B4583B':'#2F7A43')+'">$'+g.toLocaleString('es-CO')+'</b></div>'}).join('');
const malos=[];P.forEach(y=>p.forEach((v,k)=>{if(v&&ganN(y,k+1,v)<50000)malos.push(y.n+' (Lleva '+(k+1)+')')}));
tablaViva(f,P,p);el.innerHTML='<div style="margin-bottom:4px"><b>'+x.n+'</b>:</div>'+filas+(malos.length?'<div style="margin-top:6px;color:#B4583B">⚠️ Con estos precios ganas menos de $50.000 en: '+malos.join(', ')+'</div>':'<div style="margin-top:6px;color:#2F7A43">✅ Ganas $50.000 o más en todos los países.</div>')}
document.addEventListener('DOMContentLoaded',()=>document.querySelectorAll('form.ed').forEach(calc));
function confirmar(f){const P=paisesDe(f);const p=[+f.p1.value||0,+f.p2.value||0,+f.p3.value||0];const pierde=[];P.forEach(y=>p.forEach((v,k)=>{if(v&&ganN(y,k+1,v)<=0)pierde.push(y.n+' (Lleva '+(k+1)+')')}));if(pierde.length){alert('Con esos precios pierdes plata en: '+pierde.join(', '));return false}const c=+f.costo.value||0;const p1=+f.p1.value||0;if(!P.length&&c&&p1*0.96<=c){alert('Con ese precio pierdes plata: te cuesta $'+c.toLocaleString('es-CO'));return false}return confirm('¿Cambiar los precios en la tienda?')}
document.querySelectorAll('form.ed').forEach(calc);
</script></body></html>`;
return [{ json: { html } }];
