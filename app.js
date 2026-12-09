'use strict';
/* Мониторинг цен квартир Ижевск. Данные: data/data.json (+meta, history, streets). */

const state = {
  items: [], meta: null, history: null, streets: [],
  fav: JSON.parse(localStorage.getItem('fav') || '[]'),
  hid: JSON.parse(localStorage.getItem('hid') || '[]'),
  map: null, chart: null, markers: null,
};

const $ = (id) => document.getElementById(id);
const fmtR = (n) => (n == null ? '—' : n.toLocaleString('ru-RU') + ' ₽');
const esc = (s) => String(s ?? '').replace(/[<>&"]/g, (c) =>
  ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;' }[c]));

async function loadJSON(url) {
  const r = await fetch(url + '?v=' + Date.now());
  if (!r.ok) throw new Error(url + ' ' + r.status);
  return r.json();
}

/* ---------- загрузка ---------- */
async function init() {
  try {
    const [data, meta, history, streets] = await Promise.all([
      loadJSON('data/data.json'), loadJSON('data/meta.json'),
      loadJSON('data/history.json'), loadJSON('data/central_streets.json'),
    ]);
    state.items = data.items || [];
    state.meta = meta; state.history = history; state.streets = streets;
    $('updated').textContent = 'Обновлено: ' + (data.updated || '—') +
      ' · объявлений: ' + state.items.length;
  } catch (e) {
    $('updated').textContent = 'Данные ещё не собраны — запусти workflow или scraper.py';
    $('list').innerHTML = '<div class="empty">Нет данных (data/data.json пуст или отсутствует).</div>';
  }
  renderSources(); renderChart(); bind(); apply();
}

/* ---------- фильтры ---------- */
function currentFilters() {
  return {
    pmin: +$('f-price-min').value || 0,
    pmax: +$('f-price-max').value || Infinity,
    amin: +$('f-area-min').value || 0,
    amax: +$('f-area-max').value || Infinity,
    rooms: [0, 1, 2].filter((r) => $('r' + r).checked),
    zone: $('f-zone').value,
    type: $('f-type').value,
    street: $('f-street').value.trim().toLowerCase(),
    sort: $('f-sort').value,
    favOnly: $('f-fav').checked,
    hidMode: $('f-hidden').value,
  };
}

function filtered() {
  const f = currentFilters();
  let a = state.items.filter((i) =>
    i.price >= f.pmin && i.price <= f.pmax &&
    (i.area == null || (i.area >= f.amin && i.area <= f.amax)) &&
    f.rooms.includes(i.rooms ?? 1) &&
    (f.zone !== 'central' || i.district === 'Центр') &&
    (f.type === 'all' || (f.type === 'new') === !!i.is_new) &&
    (!f.street || (i.street || '').toLowerCase().includes(f.street)) &&
    (!f.favOnly || state.fav.includes(i.id)) &&
    (f.hidMode === 'show' ||
      (f.hidMode === 'only') === state.hid.includes(i.id)));
  const s = f.sort;
  a.sort((x, y) =>
    s === 'price-asc' ? x.price - y.price :
    s === 'price-desc' ? y.price - x.price :
    s === 'pm2-asc' ? pm2(x) - pm2(y) :
    s === 'pm2-desc' ? pm2(y) - pm2(x) :
    (y.date_found || '').localeCompare(x.date_found || ''));
  return a;
}
const pm2 = (i) => (i.area ? i.price / i.area : Infinity);

/* ---------- отрисовка ---------- */
function renderStats(a) {
  const prices = a.map((i) => i.price).sort((x, y) => x - y);
  const p2 = a.map(pm2).filter((v) => isFinite(v)).sort((x, y) => x - y);
  const med = (arr) => (arr.length ? Math.round(arr[Math.floor(arr.length / 2)]) : null);
  $('stats').innerHTML =
    stat(a.length, 'объявлений') +
    stat(med(prices), 'медианная цена') +
    stat(med(p2), 'медиана ₽/м²') +
    stat(a.filter((i) => i.district === 'Центр').length, 'в центре') +
    stat(state.fav.length, 'в избранном') +
    stat(state.hid.length, 'скрытых');
}
const stat = (v, t) => `<div class="stat"><b>${v ?? '—'}</b><span>${t}</span></div>`;

function deltaHtml(i) {
  const h = i.price_history || [];
  if (h.length < 2) return '';
  const first = h[0].p, d = i.price - first;
  if (!d) return '';
  const pct = Math.round((d / first) * 100);
  const cls = d < 0 ? 'delta-down' : 'delta-up';
  const sign = d < 0 ? '↓' : '↑';
  return `<span class="${cls}">${sign}${Math.abs(d).toLocaleString('ru-RU')} ₽ (${pct}%)</span>`;
}

function renderList(a) {
  $('list').innerHTML = a.length ? a.map((i) => {
    const hidden = state.hid.includes(i.id);
    return `
    <div class="row${hidden ? ' is-hidden' : ''}">
      <span class="acts">
        <span class="fav ${state.fav.includes(i.id) ? 'on' : ''}" data-id="${i.id}"
              title="в избранное">★</span>
        <span class="hid ${hidden ? 'on' : ''}" data-id="${i.id}"
              title="${hidden ? 'вернуть в список' : 'не нравится — скрыть'}">${hidden ? '↩' : '✕'}</span>
      </span>
      <span class="price">${fmtR(i.price)}</span>
      <span class="pm2">${i.area ? Math.round(pm2(i)).toLocaleString('ru-RU') + ' ₽/м²' : ''}</span>
      <div class="row-main">
        <div class="title">
          ${i.district === 'Центр' ? '<span class="badge center">Центр</span>' : ''}
          <span class="badge">${i.is_new ? 'новостройка' : 'вторичка'}</span>
          <a href="${esc(i.url)}" target="_blank" rel="noopener">${esc(i.title || i.id)}</a>
        </div>
        <div class="meta">
          ${i.rooms != null ? roomWord(i.rooms) + ' · ' : ''}${i.area ? i.area + ' м² · ' : ''}${esc(i.floor || '')}
          ${i.street ? '· ' + esc(i.street) + (i.house ? ', ' + esc(i.house) : '') : ''}
        </div>
        <div class="meta">${deltaHtml(i)} · источник: ${esc(i.source)} · с ${esc(i.date_found)}</div>
      </div>
    </div>`;
  }).join('') : '<div class="empty">Ничего не найдено по фильтрам.</div>';
}
const roomWord = (r) => r === 0 ? 'студия' : r + '-комн.';

/* ---------- избранное и скрытые ---------- */
function toggleFav(id) {
  const k = state.fav.indexOf(id);
  k >= 0 ? state.fav.splice(k, 1) : state.fav.push(id);
  localStorage.setItem('fav', JSON.stringify(state.fav));
}

function toggleHid(id) {
  const k = state.hid.indexOf(id);
  k >= 0 ? state.hid.splice(k, 1) : state.hid.push(id);
  localStorage.setItem('hid', JSON.stringify(state.hid));
}

/* ---------- источники ---------- */
function renderSources() {
  const s = state.meta && state.meta.sources || {};
  $('src-table').innerHTML =
    '<tr><th>Источник</th><th>Статус</th><th>Найдено</th><th>Последний успех</th><th>Ошибка</th></tr>' +
    Object.entries(s).map(([k, v]) =>
      `<tr><td>${esc(k)}</td>
       <td>${v.ok ? '<span class="ok-dot">●</span> ок' : '<span class="bad-dot">●</span> сбой'}</td>
       <td>${v.count}</td><td>${esc(v.at)}</td><td class="muted">${esc(v.err || '—')}</td></tr>`).join('') +
    '<tr><td colspan="5" class="muted">последний запуск: ' +
    esc(state.meta && state.meta.last_run || '—') + '</td></tr>';
}

/* ---------- график ---------- */
function renderChart() {
  const h = state.history;
  if (!h || !h.dates || !h.dates.length) return;
  const ctx = $('chart');
  if (state.chart) state.chart.destroy();
  state.chart = new Chart(ctx, {
    type: 'line',
    data: {
      labels: h.dates,
      datasets: [{
        label: 'медианная цена, ₽/м²',
        data: h.median_pm2,
        borderColor: '#0b62d6', tension: 0.25, pointRadius: 3,
      }, {
        label: 'кол-во объявлений',
        data: h.counts, yAxisID: 'y2',
        borderColor: '#e5a50a', borderDash: [5, 4], tension: 0.25, pointRadius: 2,
      }],
    },
    options: {
      scales: {
        y: { ticks: { callback: (v) => v.toLocaleString('ru-RU') } },
        y2: { position: 'right', grid: { display: false }, beginAtZero: true },
      },
    },
  });
}

/* ---------- карта ---------- */
function ensureMap() {
  if (state.map) return;
  state.map = L.map('map').setView([56.852, 53.204], 12);
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '© OpenStreetMap',
  }).addTo(state.map);
  state.markers = L.layerGroup().addTo(state.map);
}

function renderMap(a) {
  ensureMap();
  state.markers.clearLayers();
  a.filter((i) => i.lat && i.lon).forEach((i) => {
    L.marker([i.lat, i.lon]).addTo(state.markers)
      .bindPopup(`<b>${fmtR(i.price)}</b><br>${esc(i.title || '')}<br>` +
        `<a href="${esc(i.url)}" target="_blank" rel="noopener">объявление</a>`);
  });
  setTimeout(() => state.map.invalidateSize(), 100);
}

/* ---------- вкладки ---------- */
function switchTab(map) {
  $('view-list').hidden = map;
  $('view-map').hidden = !map;
  $('tab-list').classList.toggle('active', !map);
  $('tab-map').classList.toggle('active', map);
  if (map) { renderMap(filtered()); }
}

/* ---------- первичная отрисовка ---------- */
function apply() {
  const a = filtered();
  renderStats(a);
  renderList(a);
}

/* ---------- события ---------- */
function bind() {
  $('tab-list').onclick = () => switchTab(false);
  $('tab-map').onclick = () => switchTab(true);
  const rerun = () => { renderStats(filtered()); renderList(filtered()); };
  for (const id of ['f-price-min', 'f-price-max', 'f-area-min', 'f-area-max',
    'r0', 'r1', 'r2', 'f-zone', 'f-type', 'f-street', 'f-sort', 'f-fav', 'f-hidden']) {
    $(id).addEventListener('input', rerun);
    $(id).addEventListener('change', rerun);
  }
  $('list').addEventListener('click', (e) => {
    const star = e.target.closest('.fav');
    if (star) { toggleFav(star.dataset.id); rerun(); return; }
    const hidBtn = e.target.closest('.hid');
    if (hidBtn) { toggleHid(hidBtn.dataset.id); rerun(); }
  });
}

init();
