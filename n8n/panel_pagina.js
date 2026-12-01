// Nodo "Armar panel" del flujo "Hogariva · PANEL (entrada única)"
const cand = $('Candidatos').all().map(i => i.json).filter(r => r.id);
const pub = $('Publicados').all().map(i => i.json).filter(r => r.id);
const ped = $('Ventas').all().map(i => i.json).filter(r => r.id);
const esc = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
const U = 'https://panel.hogariva.shop/';
const pend = cand.filter(r => r.estado === 'PENDIENTE');
const porPagar = ped.filter(r => r.estado === 'POR PAGAR').length;
const grupos = { 'Pasaron (por aprobar)': ['PENDIENTE'], 'Publicados': ['APROBADO', 'GANADOR'], 'No pasaron': ['NO PASÓ', 'DESCARTADO'], 'Encargados a CJ': ['ENCARGADO'], 'Rechazados por ti': ['RECHAZADO', 'QUITADO'] };
const dona = Object.entries(grupos).map(([k, v]) => [k, cand.filter(r => v.includes(r.estado)).length]).filter(x => x[1]);
const dias = [...Array(14)].map((_, k) => new Date(Date.now() - (13 - k) * 864e5).toISOString().slice(0, 10));
const porDia = dias.map(d => cand.filter(r => String(r.createdAt || r.fecha || '').slice(0, 10) === d).length);
const pubDia = dias.map(d => pub.filter(r => String(r.createdAt || r.fecha || '').slice(0, 10) === d).length);
const kpi = (t, v, cls, sub) => `<div class="k ${cls || ''}"><div class="kt">${t}</div><div class="kv">${v}</div>${sub ? `<div class="ks">${sub}</div>` : ''}</div>`;
const btn = (ico, t, d, url, hot) => `<a class="b${hot ? ' hot' : ''}" href="${url}"><span class="i">${ico}</span><span><b>${t}</b><small>${d}</small></span><span class="ar">→</span></a>`;
const ult = pend.slice(-3).reverse();
const html = `<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Hogariva · Panel</title>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:wght@600&family=DM+Sans:wght@400;500;700&display=swap" rel="stylesheet">
<style>
body{margin:0;background:#F7F1E8;color:#2E2724;font-family:'DM Sans',system-ui,sans-serif}.w{max-width:1000px;margin:0 auto;padding:18px}
h1{font-family:Fraunces,serif;font-size:28px;margin:4px 0}h2{font-family:Fraunces,serif;font-size:19px;margin:24px 0 10px}.sub{color:#7A6A5F}
.g4{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}@media(max-width:700px){.g4{grid-template-columns:repeat(2,minmax(0,1fr))}}
.k{background:#fff;border-radius:14px;padding:14px}.kt{font-size:13px;color:#7A6A5F}.kv{font-size:28px;font-weight:700}.ks{font-size:12px;color:#9A8A7F}
.k.hot{background:#B4583B;color:#fff}.k.hot .kt,.k.hot .ks{color:#F7E3D9}
.ch{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);gap:12px;margin-top:12px}@media(max-width:700px){.ch{grid-template-columns:1fr}}
.box{background:#fff;border-radius:14px;padding:14px}.bt{font-weight:700;margin-bottom:8px}
.bs{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}@media(max-width:700px){.bs{grid-template-columns:1fr}}
.b{display:flex;gap:12px;align-items:center;background:#fff;border-radius:14px;padding:14px;text-decoration:none;color:#2E2724;border:2px solid transparent}
.b:hover{border-color:#E8D5C0}.b.hot{border-color:#B4583B}.b b{display:block;font-size:16px}.b small{color:#7A6A5F;font-size:13px}.i{font-size:28px}.ar{margin-left:auto;color:#B4583B;font-size:20px}
.p{display:flex;gap:10px;align-items:center;background:#fff;border-radius:12px;padding:10px;margin-bottom:8px;text-decoration:none;color:#2E2724}.p img{width:46px;height:60px;object-fit:cover;border-radius:8px;background:#E8D5C0}
</style></head><body><div class="w">
<h1>🏠 Hogariva</h1><div class="sub">Tu negocio de un vistazo. Toca cualquier botón para entrar.</div>
<h2>Hoy</h2>
<div class="g4">${kpi('Por aprobar', pend.length, pend.length ? 'hot' : '', pend.length ? 'te están esperando' : 'nada pendiente')}${kpi('Productos publicados', pub.length)}${kpi('Ventas', ped.length, '', porPagar ? porPagar + ' por pagar a CJ' : '')}${kpi('Videos analizados', cand.length, '', 'desde el inicio')}</div>
<div class="ch"><div class="box"><div class="bt">Actividad de los últimos 14 días</div><div style="height:200px"><canvas id="c1"></canvas></div></div>
<div class="box"><div class="bt">Qué pasó con tus videos</div><div style="height:200px"><canvas id="c2"></canvas></div></div></div>
${ult.length ? `<h2>Esperando tu decisión</h2>${ult.map(r => `<a class="p" href="${U}webhook/hogariva-tablero">${r.imagen ? `<img src="${esc(r.imagen)}">` : ''}<span><b>${esc(r.producto)}</b><br><small style="color:#7A6A5F">${esc(r.vistas)} vistas · puntaje ${esc(r.puntaje)}</small></span><span class="ar">Revisar →</span></a>`).join('')}` : ''}
<h2>¿Qué quieres hacer?</h2>
<div class="bs">
${btn('🎬', 'Mandar videos', 'Pega links de TikTok y el sistema revisa todo', U + 'form/hogariva-links', !pend.length)}
${btn('✅', 'Aprobar productos' + (pend.length ? ' (' + pend.length + ')' : ''), 'Publicar o rechazar lo que pasó', U + 'webhook/hogariva-tablero', pend.length)}
${btn('📦', 'Productos publicados', 'Precios, ganancia, ventas y gráficos', U + 'webhook/hogariva-productos-kwqpv0xh')}
${btn('🛒', 'Ventas y pedidos a CJ' + (porPagar ? ' (' + porPagar + ')' : ''), 'Se crean solos en CJ', '#ventas')}
${btn('🔎', 'Buscar productos solo', 'Búsqueda automática (tarda ~1 hora)', U + 'form/hogariva-buscar')}
${btn('🧠', 'Enseñarle al sistema', 'Dile qué te gusta y qué no', U + 'form/hogariva-ensenar')}
</div>
<h2 id="ventas">Últimas ventas</h2>${ped.length ? ped.slice(-8).reverse().map(r => `<div class="p"><span><b>${esc(r.producto || r.titulo || r.pedido || 'Pedido')}</b><br><small style="color:#7A6A5F">${esc(r.pedido || r.shopify_pedido || '')} · ${esc(r.fecha || String(r.createdAt || '').slice(0, 10))}</small></span><span class="ar" style="font-size:14px">${esc(r.estado || '')}</span></div>`).join('') : '<div class="box">Todavía no hay ventas. Cuando entre la primera, aparece aquí y se pide sola a CJ.</div>'}
</div>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<script>
const g='#9A8A7F';
new Chart(document.getElementById('c1'),{type:'bar',data:{labels:${JSON.stringify(dias.map(d => d.slice(8) + '/' + d.slice(5, 7)))},datasets:[{label:'Videos analizados',data:${JSON.stringify(porDia)},backgroundColor:'#E8D5C0'},{label:'Publicados',data:${JSON.stringify(pubDia)},backgroundColor:'#B4583B'}]},options:{maintainAspectRatio:false,plugins:{legend:{labels:{color:g,boxWidth:10}}},scales:{x:{ticks:{color:g,maxTicksLimit:7},grid:{display:false}},y:{ticks:{color:g,precision:0},beginAtZero:true}}}});
new Chart(document.getElementById('c2'),{type:'doughnut',data:{labels:${JSON.stringify(dona.map(x => x[0]))},datasets:[{data:${JSON.stringify(dona.map(x => x[1]))},backgroundColor:['#E0A458','#1E8A4C','#C94C3B','#7FA7C9','#B8ABA0'],borderWidth:0}]},options:{maintainAspectRatio:false,cutout:'60%',plugins:{legend:{position:'right',labels:{color:'#2E2724',boxWidth:10,font:{size:12}}}}}});
</script></body></html>`;
return [{ json: { html } }];
