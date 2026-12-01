// Nodo "Armar panel" del flujo "Hogariva · PANEL (entrada única)"
// Diseño: "sala de control" calmada. Verde salvia = todo bien; terracota solo para "te toca a ti".
const cand = $('Candidatos').all().map(i => i.json).filter(r => r.id);
const pub = $('Publicados').all().map(i => i.json).filter(r => r.id);
const ped = $('Ventas').all().map(i => i.json).filter(r => r.id);
const esc = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
const U = 'https://panel.hogariva.shop/';
const pend = cand.filter(r => r.estado === 'PENDIENTE');
const porPagar = ped.filter(r => r.estado === 'POR PAGAR').length;
const hoy = new Date(Date.now() - 5 * 36e5);
const fechaTxt = hoy.toLocaleDateString('es-CO', { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC' });
const hora = hoy.getUTCHours();
const saludo = hora < 12 ? 'Buenos días' : hora < 19 ? 'Buenas tardes' : 'Buenas noches';

// La siguiente acción: lo único que importa ahora mismo
let accion;
if (pend.length) accion = { t: `Tienes ${pend.length} ${pend.length === 1 ? 'producto listo' : 'productos listos'} para publicar`, d: 'Ya pasaron Instagram, proveedor y envío. Solo falta tu sí o tu no.', b: 'Revisar y publicar', u: U + 'webhook/hogariva-tablero', img: pend[pend.length - 1].imagen };
else if (porPagar) accion = { t: `Hay ${porPagar} ${porPagar === 1 ? 'pedido' : 'pedidos'} por pagar a CJ`, d: 'Recarga saldo en CJ para que se despachen.', b: 'Ver pedidos', u: '#ventas' };
else accion = { t: 'Todo al día. Manda videos nuevos', d: 'Pega los links de TikTok que validaste y el sistema revisa Instagram, proveedor y envío.', b: 'Mandar videos', u: U + 'form/hogariva-links' };

const grupos = [['Por aprobar', ['PENDIENTE'], '#B4583B'], ['Publicados', ['APROBADO', 'GANADOR'], '#4F7A63'], ['No pasaron', ['NO PASÓ', 'DESCARTADO'], '#C9CFC8'], ['Encargados a CJ', ['ENCARGADO'], '#8FB3A0'], ['Rechazados por ti', ['RECHAZADO', 'QUITADO'], '#E2D6C6']];
const dona = grupos.map(([k, v, c]) => [k, cand.filter(r => v.includes(r.estado)).length, c]).filter(x => x[1]);
const dias = [...Array(14)].map((_, k) => new Date(Date.now() - (13 - k) * 864e5).toISOString().slice(0, 10));
const fechaDe = r => String(r.createdAt || r.fecha || '').slice(0, 10);
const porDia = dias.map(d => cand.filter(r => fechaDe(r) === d).length);
const pubDia = dias.map(d => pub.filter(r => fechaDe(r) === d).length);
const tasa = cand.length ? Math.round(cand.filter(r => ['PENDIENTE', 'APROBADO', 'GANADOR'].includes(r.estado)).length * 100 / cand.length) : 0;

const nav = (activo) => `<header class="nav"><a class="logo" href="${U}webhook/hogariva-panel">Hogariva</a><nav>
${[['Inicio', U + 'webhook/hogariva-panel'], ['Revisar', U + 'webhook/hogariva-tablero'], ['Publicados', U + 'webhook/hogariva-productos-kwqpv0xh'], ['Mandar videos', U + 'form/hogariva-links']].map(([t, u]) => `<a href="${u}"${t === activo ? ' class="on"' : ''}>${t}</a>`).join('')}</nav></header>`;
const ico = n => `<i class="ti ti-${n}" aria-hidden="true"></i>`;
const fila = (i, t, d, url, badge) => `<a class="row" href="${url}"><span class="ri">${ico(i)}</span><span class="rt"><b>${t}</b><small>${d}</small></span>${badge ? `<span class="bd">${badge}</span>` : ''}<span class="rc">${ico('chevron-right')}</span></a>`;

const html = `<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Hogariva · Inicio</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500;12..96,700&family=Figtree:wght@400;500;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@tabler/icons-webfont@3.19.0/dist/tabler-icons.min.css">
<style>
:root{--papel:#EEF0EC;--tinta:#1F2A24;--salvia:#4F7A63;--salvia-2:#DCE8E0;--terra:#B4583B;--terra-2:#F6E3DA;--linea:#DDE2DC;--gris:#5E6A63}
*{box-sizing:border-box}body{margin:0;background:var(--papel);color:var(--tinta);font:16px/1.5 Figtree,system-ui,sans-serif}
a{color:inherit}a:focus-visible,button:focus-visible{outline:3px solid var(--salvia);outline-offset:2px}
.w{max-width:960px;margin:0 auto;padding:0 18px 40px}
.nav{max-width:960px;margin:0 auto;padding:16px 18px;display:flex;align-items:center;gap:18px;flex-wrap:wrap}
.logo{font:700 22px 'Bricolage Grotesque',sans-serif;text-decoration:none;letter-spacing:-.02em}
.nav nav{display:flex;gap:4px;flex-wrap:wrap}.nav nav a{text-decoration:none;padding:7px 12px;border-radius:999px;font-weight:500;font-size:14.5px;color:var(--gris)}
.nav nav a.on{background:var(--tinta);color:#fff}.nav nav a:hover:not(.on){background:#fff}
.hello{margin:10px 0 14px;color:var(--gris);font-size:15px}.hello b{color:var(--tinta);font-weight:600}
.hero{background:var(--tinta);color:#fff;border-radius:22px;padding:26px;display:flex;gap:22px;align-items:center}
.hero h1{font:700 clamp(26px,4.2vw,38px)/1.08 'Bricolage Grotesque',sans-serif;letter-spacing:-.025em;margin:0 0 10px;max-width:16ch}
.hero p{margin:0 0 18px;color:#C9D6CE;max-width:46ch}
.hero .go{display:inline-flex;gap:8px;align-items:center;background:${pend.length ? 'var(--terra)' : 'var(--salvia)'};color:#fff;text-decoration:none;font-weight:600;padding:12px 18px;border-radius:12px}
.hero img{width:120px;height:160px;object-fit:cover;border-radius:14px;margin-left:auto;transform:rotate(3deg)}
@media(max-width:620px){.hero{flex-direction:column;align-items:flex-start}.hero img{display:none}}
.nums{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin:16px 0;background:#fff;border:1px solid var(--linea);border-radius:18px}
.nums div{padding:14px 16px;border-right:1px solid var(--linea)}.nums div:last-child{border:0}
.nums b{display:block;font:700 30px/1.1 'Bricolage Grotesque',sans-serif;letter-spacing:-.02em}.nums small{color:var(--gris);font-size:13.5px}
@media(max-width:620px){.nums{grid-template-columns:repeat(2,minmax(0,1fr))}.nums div:nth-child(2){border-right:0}.nums div:nth-child(-n+2){border-bottom:1px solid var(--linea)}}
.grid{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);gap:14px}@media(max-width:760px){.grid{grid-template-columns:1fr}}
.box{background:#fff;border:1px solid var(--linea);border-radius:18px;padding:16px}
h2{font:700 19px 'Bricolage Grotesque',sans-serif;letter-spacing:-.01em;margin:0 0 4px}.box .s{color:var(--gris);font-size:13.5px;margin:0 0 10px}
.list{background:#fff;border:1px solid var(--linea);border-radius:18px;overflow:hidden;margin-top:14px}
.row{display:flex;align-items:center;gap:14px;padding:14px 16px;text-decoration:none;border-bottom:1px solid var(--linea)}.row:last-child{border:0}.row:hover{background:#F6F8F5}
.ri{width:40px;height:40px;border-radius:12px;background:var(--salvia-2);color:var(--salvia);display:grid;place-items:center;font-size:21px;flex:none}
.rt b{display:block;font-weight:600}.rt small{color:var(--gris);font-size:13.5px}.rc{margin-left:auto;color:var(--gris);font-size:20px}
.bd{background:var(--terra-2);color:var(--terra);font-weight:600;font-size:13px;padding:3px 9px;border-radius:999px;white-space:nowrap}
.sec{margin:26px 0 10px}
.v{display:flex;justify-content:space-between;gap:10px;padding:12px 16px;border-bottom:1px solid var(--linea)}.v:last-child{border:0}.v small{color:var(--gris)}
@media(prefers-reduced-motion:no-preference){.hero{animation:in .5s ease-out}@keyframes in{from{opacity:0;transform:translateY(6px)}}}
</style></head><body>
${nav('Inicio')}
<main class="w">
<div class="hello"><b>${saludo}, Luis.</b> Hoy es ${esc(fechaTxt)}.</div>
<section class="hero"><div><h1>${esc(accion.t)}</h1><p>${esc(accion.d)}</p><a class="go" href="${accion.u}">${esc(accion.b)} ${ico('arrow-right')}</a></div>${accion.img ? `<img src="${esc(accion.img)}" alt="">` : ''}</section>
<div class="nums"><div><b>${pend.length}</b><small>por aprobar</small></div><div><b>${pub.length}</b><small>publicados</small></div><div><b>${ped.length}</b><small>ventas</small></div><div><b>${cand.length}</b><small>videos analizados</small></div></div>
<div class="grid">
<div class="box"><h2>Actividad</h2><p class="s">Videos analizados y productos publicados, últimos 14 días</p><div style="height:210px"><canvas id="c1"></canvas></div></div>
<div class="box"><h2>Tus videos</h2><p class="s">De cada 100 videos que mandas, <b>${tasa}</b> sirven para vender</p><div style="height:180px"><canvas id="c2"></canvas></div></div>
</div>
<h2 class="sec">Ir a</h2>
<div class="list">
${fila('movie', 'Mandar videos', 'Pega links de TikTok; el sistema revisa todo solo', U + 'form/hogariva-links')}
${fila('checks', 'Revisar y publicar', 'Lo que pasó, lo que no pasó y por qué', U + 'webhook/hogariva-tablero', pend.length ? pend.length + ' esperando' : '')}
${fila('package', 'Productos publicados', 'Costos por país, precios, ganancia y ventas', U + 'webhook/hogariva-productos-kwqpv0xh')}
${fila('truck', 'Ventas y pedidos a CJ', 'Se crean solos en CJ', '#ventas', porPagar ? porPagar + ' por pagar' : '')}
${fila('radar', 'Búsqueda automática', 'El sistema busca productos solo (tarda ~1 hora)', U + 'form/hogariva-buscar')}
${fila('school', 'Enseñarle al sistema', 'Dile qué productos te gustan y cuáles no', U + 'form/hogariva-ensenar')}
</div>
<h2 class="sec" id="ventas">Últimas ventas</h2>
<div class="list">${ped.length ? ped.slice(-8).reverse().map(r => `<div class="v"><span><b>${esc(r.producto || r.titulo || r.pedido || 'Pedido')}</b><br><small>${esc(r.pedido || '')} ${esc(r.fecha || String(r.createdAt || '').slice(0, 10))}</small></span><span class="bd" style="background:var(--salvia-2);color:var(--salvia)">${esc(r.estado || '')}</span></div>`).join('') : '<div class="v"><span>Cuando entre tu primera venta aparece aquí, y el pedido se crea solo en CJ.</span></div>'}</div>
</main>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<script>
Chart.defaults.font.family='Figtree, system-ui, sans-serif';Chart.defaults.color='#5E6A63';
new Chart(document.getElementById('c1'),{type:'bar',data:{labels:${JSON.stringify(dias.map(d => d.slice(8) + '/' + d.slice(5, 7)))},datasets:[{label:'Analizados',data:${JSON.stringify(porDia)},backgroundColor:'#C9D8CF',borderRadius:6},{label:'Publicados',data:${JSON.stringify(pubDia)},backgroundColor:'#4F7A63',borderRadius:6}]},options:{maintainAspectRatio:false,plugins:{legend:{position:'bottom',labels:{boxWidth:10,usePointStyle:true}}},scales:{x:{grid:{display:false},ticks:{maxTicksLimit:7}},y:{beginAtZero:true,ticks:{precision:0},grid:{color:'#EEF0EC'},border:{display:false}}}}});
new Chart(document.getElementById('c2'),{type:'doughnut',data:{labels:${JSON.stringify(dona.map(x => x[0]))},datasets:[{data:${JSON.stringify(dona.map(x => x[1]))},backgroundColor:${JSON.stringify(dona.map(x => x[2]))},borderWidth:2,borderColor:'#fff'}]},options:{maintainAspectRatio:false,cutout:'66%',plugins:{legend:{position:'right',labels:{boxWidth:10,usePointStyle:true,font:{size:12.5}}}}}});
</script></body></html>`;
return [{ json: { html } }];
