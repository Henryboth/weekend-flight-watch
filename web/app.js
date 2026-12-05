/* Renders data.json (written by page_data.py on every run) as one list per route. */
{
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const rand = n => 'R' + Number(n).toLocaleString('en-ZA').replace(/\s/g, ',');
const ago = iso => {
  const h = (Date.now() - new Date(iso)) / 36e5;
  if (h < 1) return 'just now';
  if (h < 24) return `${Math.round(h)}h ago`;
  const d = Math.round(h / 24);
  return d === 1 ? 'yesterday' : `${d} days ago`;
};

function row(w, target) {
  if (!w.checked) return `<li class="none"><a href="${esc(w.link)}" rel="noopener"><span class="when">${esc(w.label)}</span><span class="price">not checked yet</span></a></li>`;
  if (w.price == null) {
    const note = w.last_price ? `was ${rand(w.last_price)}, none found last check` : 'no flights found';
    return `<li class="none"><a href="${esc(w.link)}" rel="noopener"><span class="when">${esc(w.label)}</span><span class="price">${esc(note)}</span><span class="detail">checked ${esc(ago(w.checked))}</span></a></li>`;
  }
  const level = ['low', 'typical', 'high'].includes(w.level) ? w.level : '';
  const deal = target && w.price <= target;
  const time = (w.departs || '').slice(-5);
  const range = Array.isArray(w.typical) ? ` · usual ${rand(w.typical[0])}–${rand(w.typical[1])}` : '';
  return `<li class="${level}${deal ? ' deal' : ''}"><a href="${esc(w.link)}" rel="noopener">
    <span class="when">${esc(w.label)}</span><span class="price">${rand(w.price)}</span>
    <span class="detail">${esc(w.airline)} ${esc(w.flight)}${time ? `, leaves Fri ${esc(time)}` : ''}${esc(range)} · checked ${esc(ago(w.checked))}</span>
    <span class="tag">${deal ? 'Deal' : esc(level)}</span></a></li>`;
}

function render(d) {
  $('updated').textContent = `Updated ${ago(d.updated)}.`;
  const hours = (Date.now() - new Date(d.updated)) / 36e5;
  if (hours > 36) { $('stale').textContent = `No update for ${Math.round(hours / 24)} days. The daily check may be failing.`; $('stale').hidden = false; }
  $('routes').innerHTML = d.routes.map(r => `<section class="route">
    <h2>${esc(r.name)}</h2>
    <p class="sub">Alert at <b>${rand(r.target)}</b> or less${r.usual ? ` · usual lately <b>${rand(r.usual)}</b>` : ''}${r.status === 'no_flights' ? ' · <b>nothing on sale, checking weekly</b>' : ''}</p>
    <ul>${r.weekends.map(w => row(w, r.target)).join('')}</ul></section>`).join('');
  $('usage').textContent = `Searches this month: ${d.searches.used} of ${d.searches.max}.`;
}

fetch('data.json', { cache: 'no-cache' }).then(r => r.ok ? r.json() : Promise.reject(r.status)).then(render)
  .catch(() => { $('updated').textContent = 'Couldn’t load prices. Check your connection.'; });
}
