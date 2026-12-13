'use strict';
/* Seasons · мобильный пульт. Чистый JS, без сборки.
   Состояние живёт на ПК (server-authoritative): UI обновляется оптимистично, затем сверяется с WebSocket. */
const TOKEN_KEY = 'sd_token';
let token = localStorage.getItem(TOKEN_KEY);
let S = null;                       // снимок состояния с сервера
let tab = localStorage.getItem('sd_tab') || 'player';
let ws = null, retry = 0, retryTimer = null, seeking = false, posAt = 0, lastMsg = 0, volTimer = null;
let sysTimer, libKind = 'all', libSel = null, libData = {}, devices = [], found = null, query = '', favOnly = false, total = 0;

const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = ms => { const s = Math.floor(Math.max(0, ms | 0) / 1000); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };
const EMO = { winter: '❄', autumn: '🍂', spring: '🌧', summer: '🌻' };
const ICON = {
  prev: '<svg viewBox="0 0 24 24"><path d="M6 5h2v14H6zM20 5v14L9 12z"/></svg>',
  next: '<svg viewBox="0 0 24 24"><path d="M16 5h2v14h-2zM4 5v14l11-7z"/></svg>',
  play: '<svg viewBox="0 0 24 24"><path d="M7 4v16l14-8z"/></svg>',
  pause: '<svg viewBox="0 0 24 24"><path d="M6 4h4v16H6zM14 4h4v16h-4z"/></svg>',
  shuffle: '<svg viewBox="0 0 24 24"><path d="M16 3h5v5l-2-2-4.6 4.6-1.4-1.4L17.6 5zM3 6h4.5l9 11H21v2h-5.5l-9-11H3zM3 17h3.5l2-2.4 1.4 1.5L7.5 19H3zM19 16l2 2-2 2v-1.5h-1V17h1z"/></svg>',
  repeat: '<svg viewBox="0 0 24 24"><path d="M7 7h10v3l4-4-4-4v3H5v6h2zM17 17H7v-3l-4 4 4 4v-3h12v-6h-2z"/></svg>',
  repeat1: '<svg viewBox="0 0 24 24"><path d="M7 7h10v3l4-4-4-4v3H5v6h2zM17 17H7v-3l-4 4 4 4v-3h12v-6h-2zM11 9h1.5v6H11v-4.4l-1 .5V10z"/></svg>'
};

/* ---------------- сеть ---------------- */
async function api(path, method = 'GET', body) {
  const r = await fetch(path, { method, headers: { 'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json' },
                                body: body === undefined ? undefined : JSON.stringify(body) });
  if (r.status === 401) { expired(); throw new Error('unauthorized'); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
  return j;
}
/* оптимистичное обновление: меняем UI сразу, при ошибке — берём правду с сервера */
function cmd(optimistic, path, body) {
  if (optimistic) { optimistic(); renderAll(); }
  return api(path, 'POST', body).then(() => true, e => { if (e.message !== 'unauthorized') { toast('Не удалось: ' + e.message); loadState(); } return false; });
}
async function loadState() { try { S = await api('/api/state'); renderAll(); } catch (e) { /* покажет баннер */ } }

function connect() {
  if (!token) return screen('nopair');
  clearTimeout(retryTimer);
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  ws = new WebSocket(`${proto}://${location.host}/ws?token=${encodeURIComponent(token)}`);
  ws.onopen = () => { retry = 0; lastMsg = Date.now(); setConn(true); banner(null); };
  ws.onmessage = ev => { lastMsg = Date.now(); try { onEvent(JSON.parse(ev.data)); } catch (e) { /* игнор */ } };
  ws.onclose = ev => {
    setConn(false);
    if (ev.code === 4401) return expired();                      // токен отозван / недействителен
    banner(ev.code === 1001 ? 'Соединение потеряно — управление отключено или приложение закрыто'
                            : 'Соединение потеряно, переподключаюсь…');
    const d = Math.min(30, 2 ** retry++);                          // 1, 2, 4, 8 … максимум 30 сек
    retryTimer = setTimeout(connect, d * 1000);
  };
  ws.onerror = () => {};
}
function expired() {
  localStorage.removeItem(TOKEN_KEY); token = null; S = null;
  clearTimeout(retryTimer); if (ws) { ws.onclose = null; try { ws.close(); } catch (e) {} }
  setConn(false); screen('expired');
}

/* ---------------- события WebSocket ---------------- */
function onEvent(m) {
  const d = m.data || {};
  if (m.event === 'state') { S = d; posAt = performance.now(); renderAll(); return; }
  if (!S) return;
  switch (m.event) {
    case 'track_changed': S.track = d.track; S.position_ms = d.position_ms || 0; S.duration_ms = d.duration_ms || (d.track ? d.track.duration_ms : 0); posAt = performance.now(); break;
    case 'position_update': S.position_ms = d.position_ms; S.duration_ms = d.duration_ms; posAt = performance.now(); updateProgress(); return;
    case 'play_state_changed': S.playing = d.playing; posAt = performance.now(); break;
    case 'volume_changed': S.volume = d.volume; break;
    case 'shuffle_changed': S.shuffle = d.enabled; break;
    case 'repeat_changed': S.repeat = d.mode; break;
    case 'queue_changed': S.queue = d; break;
    case 'season_changed': S.season = d.season; S.effective_season = d.effective_season; break;
    case 'theme_changed': S.theme = d.theme; break;
    case 'effects_paused': S.effects_paused = d.paused; break;
    case 'widget_toggled': { const w = S.widgets.find(x => x.id === d.id); if (w) w.enabled = d.enabled; break; }
    case 'tractor_called': toast('🚜 Трактор выехал'); return;
    case 'device_connected': case 'device_disconnected': if (tab === 'devices') loadDevices(); return;
    default: return;
  }
  renderAll();
}

/* ---------------- интерфейс ---------------- */
function setConn(ok) { const c = $('#conn'); c.className = 'dot ' + (ok ? 'on' : 'off'); c.title = ok ? 'подключено' : 'нет соединения'; }
function banner(t) { const b = $('#banner'); b.textContent = t || ''; b.classList.toggle('hidden', !t); }
let toastT; function toast(t) { const e = $('#toast'); e.textContent = t; e.classList.remove('hidden'); clearTimeout(toastT); toastT = setTimeout(() => e.classList.add('hidden'), 2200); }
function screen(kind) {
  const s = $('#screen');
  s.innerHTML = kind === 'expired'
    ? '<div class="big">⌛</div><h2 style="font-size:20px;color:#f2f3f5;text-transform:none;letter-spacing:0">Сопряжение истекло</h2><p>Устройство отключено или токен недействителен. Отсканируйте QR-код в приложении заново (Настройки → Телефон).</p>'
    : '<div class="big">📷</div><h2 style="font-size:20px;color:#f2f3f5;text-transform:none;letter-spacing:0">Нужно сопряжение</h2><p>Откройте на ПК Seasons Desktop → Настройки → Телефон, включите управление и отсканируйте QR-код камерой телефона.</p>';
  s.classList.remove('hidden');
}
function setTab(t) {
  tab = t; localStorage.setItem('sd_tab', t);
  document.querySelectorAll('#tabs button').forEach(b => b.classList.toggle('active', b.dataset.tab === t));
  if (t === 'devices') loadDevices();
  renderAll();
}

function renderAll() {
  if (!S) { $('#view').innerHTML = '<p class="empty">Загрузка…</p>'; return; }
  if (tab === 'queue' && document.activeElement && document.activeElement.id === 'q') return;   // не мешаем вводу в поиск
  document.body.dataset.season = S.effective_season || 'winter';
  document.body.dataset.theme = S.theme || 'seasonal';
  { const m = document.querySelector('meta[name=theme-color]'), c = getComputedStyle(document.body).getPropertyValue('--bg').trim(); if (m && c) m.content = c; }
  $('#logo').textContent = EMO[S.effective_season] || '❄';
  document.body.dataset.tab = tab;
  ({ player: viewPlayer, queue: viewQueue, widgets: viewWidgets, look: viewLook, devices: viewDevices })[tab]();
  miniBar();
}

/* мини-плеер над меню: управление музыкой с любой вкладки */
function miniBar() {
  let m = $('#mini');
  if (!m) { m = document.createElement('div'); m.id = 'mini'; $('#app').insertBefore(m, $('#tabs'));
    m.onclick = e => { const b = e.target.closest('button'); if (!b) return setTab('player');
      cmd(b.dataset.m === 'play' ? () => { S.playing = !S.playing; posAt = performance.now(); } : null, '/api/player/' + (b.dataset.m === 'play' ? 'toggle' : b.dataset.m)); }; }
  const t = S && S.track;
  m.classList.toggle('hidden', tab === 'player' || !t);
  if (!t || tab === 'player') return;
  m.innerHTML = `<img alt="" src="${esc(t.cover)}&token=${encodeURIComponent(token)}" onerror="this.style.visibility='hidden'"><div class="tx"><b>${esc(t.title)}</b><span>${esc(t.artist || 'Неизвестный исполнитель')}</span></div>
    <button data-m="prev">${ICON.prev}</button><button data-m="play" class="pp">${S.playing ? ICON.pause : ICON.play}</button><button data-m="next">${ICON.next}</button>`;
}

/* ----- плеер ----- */
function viewPlayer() {
  const v = $('#view');
  if (!$('#ttl', v)) {
    v.innerHTML = `<div class="pl"><div class="pl-a"><div class="cover"><img id="cov" alt="" hidden><div class="ph" id="ph">♪</div></div></div><div class="pl-b">
      <div class="head"><div class="tt"><h1 id="ttl"></h1><p id="art"></p></div><button id="bFav" aria-label="В избранное">♡</button></div>
      <div class="seek"><span id="pos">0:00</span><input id="seek" type="range" min="0" max="1000" value="0"><span id="dur">0:00</span></div>
      <div class="ctrls">
        <button id="bShuf" aria-label="Перемешать">${ICON.shuffle}</button>
        <button id="bPrev" aria-label="Назад">${ICON.prev}</button>
        <button id="bPlay" class="big" aria-label="Играть / пауза"></button>
        <button id="bNext" aria-label="Вперёд">${ICON.next}</button>
        <button id="bRep" aria-label="Повтор"></button>
      </div>
      <div class="vol"><span>🔈</span><input id="vol" type="range" min="0" max="100"><span id="volv"></span></div>
      <div class="vol" id="sysrow" hidden><span title="Громкость Windows">🖥</span><input id="sysv" type="range" min="0" max="100"><span id="sysvv"></span></div>
      <div class="wave"><b>🌊 Моя волна <small id="wlab"></small></b><div class="wchips">${[['mix', 'Микс'], ['fav', 'Любимое'], ['new', 'Открытия'], ['auto', '🕐 Сейчас'], ['morning', 'Утро'], ['work', 'Работа'], ['evening', 'Вечер'], ['weather', '🌦 Погода']].map(([k, n]) => `<button class="chip" data-wave="${k}">${n}</button>`).join('')}</div><button id="wexc" class="wx" hidden>🚫 Исполнитель не в волну</button></div></div></div>`;
    $('#wexc').onclick = () => cmd(null, '/api/wave/exclude', {});
    document.querySelectorAll('[data-wave]').forEach(b => b.onclick = () => cmd(null, '/api/wave', { mode: b.dataset.wave }));
    api('/api/system/volume').then(r => { if (!r.available) return; $('#sysrow').hidden = false; const sv = $('#sysv'); sv.value = r.volume; sv.style.setProperty('--p', r.volume + '%'); $('#sysvv').textContent = r.volume;
      sv.oninput = () => { sv.style.setProperty('--p', sv.value + '%'); $('#sysvv').textContent = sv.value; clearTimeout(sysTimer); sysTimer = setTimeout(() => api('/api/system/volume', 'POST', { volume: +sv.value }).catch(() => {}), 120); }; }).catch(() => {});
    $('#bFav').onclick = () => { const t = S.track; if (t) cmd(() => { t.fav = !t.fav; }, '/api/player/favorite', { track_id: t.id }); };
    $('#bPlay').onclick = () => cmd(() => { S.playing = !S.playing; posAt = performance.now(); }, '/api/player/toggle');
    $('#bPrev').onclick = () => cmd(null, '/api/player/prev');
    $('#bNext').onclick = () => cmd(null, '/api/player/next');
    $('#bShuf').onclick = () => cmd(() => { S.shuffle = !S.shuffle; }, '/api/player/shuffle', { enabled: !S.shuffle });
    $('#bRep').onclick = () => { const n = { off: 'all', all: 'one', one: 'off' }[S.repeat]; cmd(() => { S.repeat = n; }, '/api/player/repeat', { mode: n }); };
    const sk = $('#seek');
    sk.oninput = () => { seeking = true; sk.style.setProperty('--p', sk.value / 10 + '%'); $('#pos').textContent = fmt(S.duration_ms * sk.value / 1000); };
    sk.onchange = () => { const ms = Math.round(S.duration_ms * sk.value / 1000); S.position_ms = ms; posAt = performance.now(); seeking = false; cmd(null, '/api/player/seek', { position_ms: ms }); };
    const vl = $('#vol');
    vl.oninput = () => { S.volume = +vl.value; $('#volv').textContent = vl.value; vl.style.setProperty('--p', vl.value + '%');
      clearTimeout(volTimer); volTimer = setTimeout(() => api('/api/player/volume', 'POST', { volume: S.volume }).catch(() => {}), 120); };
  }
  const t = S.track;
  $('#ttl').textContent = t ? t.title : 'Ничего не играет';
  $('#art').textContent = t ? (t.artist || 'Неизвестный исполнитель') : 'Выберите трек на ПК или в очереди';
  const img = $('#cov');
  if (t) { const u = t.cover + '&token=' + encodeURIComponent(token); if (img.dataset.u !== u) { img.dataset.u = u; img.src = u; } img.hidden = false; $('#ph').hidden = true; img.onerror = () => { img.hidden = true; $('#ph').hidden = false; }; }
  else { img.hidden = true; $('#ph').hidden = false; }
  const fb = $('#bFav'); fb.textContent = t && t.fav ? '♥' : '♡'; fb.classList.toggle('on', !!(t && t.fav)); fb.disabled = !t;
  $('#bPlay').innerHTML = S.playing ? ICON.pause : ICON.play;
  $('#bShuf').classList.toggle('on', S.shuffle);
  const rb = $('#bRep'); rb.classList.toggle('on', S.repeat !== 'off'); rb.innerHTML = S.repeat === 'one' ? ICON.repeat1 : ICON.repeat;
  const vl = $('#vol'); if (document.activeElement !== vl) { vl.value = S.volume; vl.style.setProperty('--p', S.volume + '%'); }
  $('#volv').textContent = S.volume;
  document.querySelectorAll('[data-wave]').forEach(b => b.classList.toggle('active', S.queue && S.queue.wave === b.dataset.wave));
  if ($('#wlab')) { $('#wlab').textContent = S.queue && S.queue.wave ? (S.queue.wave_label || '').replace('Моя волна · ', '· ') : ''; $('#wexc').hidden = !(S.queue && S.queue.wave && S.track); }
  updateProgress();
}
function updateProgress() {
  if (tab !== 'player' || !$('#seek') || seeking || !S) return;
  const dur = S.duration_ms || 0;
  const pos = Math.min(dur || 1e12, S.position_ms + (S.playing ? performance.now() - posAt : 0));
  const sk = $('#seek'); sk.value = dur ? Math.round(pos / dur * 1000) : 0; sk.style.setProperty('--p', sk.value / 10 + '%');
  $('#pos').textContent = fmt(pos); $('#dur').textContent = fmt(dur);
}
setInterval(updateProgress, 500);

/* ----- очередь ----- */
function trow(t, cls, btns) {
  const th = t.cover ? `<img loading="lazy" alt="" src="${esc(t.cover)}&token=${encodeURIComponent(token)}" onerror="this.style.visibility='hidden'">` : '<div class="th"></div>';
  return `<div class="row ${cls || ''}">${th}<div class="tx" data-play="${t.id}"><b>${esc(t.title)}</b><span>${esc(t.artist || 'Неизвестный исполнитель')}</span></div>${btns || ''}</div>`;
}
const addBtns = id => `<button data-act="next" data-id="${id}" title="Играть следующим">⏭</button><button data-act="add" data-id="${id}" title="В очередь">＋</button>`;
function viewQueue() {
  const q = S.queue, u = q.user, v = $('#view');
  const kinds = [['all', 'Все'], ['artists', 'Артисты'], ['albums', 'Альбомы'], ['lists', 'Плейлисты']];
  v.innerHTML = `<h2>${q.wave ? '🌊 Моя волна' : 'Сейчас играет'}</h2><div class="card">${q.current ? trow(q.current, 'cur') : '<div class="empty">Ничего не играет</div>'}</div>
    <h2>Моя очередь (${u.length}) ${u.length ? '<button data-act="clear">Очистить</button>' : ''}</h2>
    <div class="card" id="uq">${u.length ? u.map((t, i) => trow(t, '', `<button class="drag" data-i="${i}" title="Перетащить">⋮⋮</button><button data-act="rm" data-i="${i}">✕</button>`)).join('')
      : '<div class="empty">Пусто. Добавьте треки ниже — «⏭» играть следующим, «＋» в конец очереди.</div>'}</div>
    <h2>Дальше</h2><div class="card">${q.next.length ? q.next.slice(0, 30).map(t => trow(t, '', addBtns(t.id))).join('') : '<div class="empty">Больше нет треков</div>'}</div>
    <h2>Библиотека</h2><div class="kinds">${kinds.map(([k, n]) => `<button class="chip ${libKind === k ? 'active' : ''}" data-kind="${k}">${n}</button>`).join('')}</div><div id="lib"></div>`;
  drawLib();
}
const grpBody = g => g.kind === 'artists' ? { artist: g.key } : g.kind === 'albums' ? { album: g.key, album_artist: g.artist } : { playlist: g.id };
const grpQS = g => Object.entries(grpBody(g)).map(([k, x]) => `${k}=${encodeURIComponent(x)}`).join('&');
async function drawLib() {
  const el = $('#lib'); if (!el) return;
  if (libKind === 'all') {
    el.innerHTML = `<div class="libtools"><button id="favF" class="${favOnly ? 'on' : ''}">♥ Избранное</button></div><input type="search" id="q" placeholder="Поиск по библиотеке…" value="${esc(query)}">
      <div class="card" id="found">${foundHtml()}</div><div id="more"></div>`;
    $('#favF').onclick = () => { favOnly = !favOnly; found = null; search(); $('#favF').classList.toggle('on', favOnly); };
    if (found === null) search();
    const qi = $('#q'); let tm; qi.oninput = () => { query = qi.value; clearTimeout(tm); tm = setTimeout(search, 250); };
    return;
  }
  if (libSel) {
    el.innerHTML = '<div class="empty">Загрузка…</div>';
    let r; try { r = await api(`/api/tracks?limit=300&${grpQS(libSel)}`); } catch (e) { return; }
    if (!$('#lib') || !libSel) return;
    el.innerHTML = `<div class="grphead"><button data-lib="back">‹ Назад</button><b>${esc(libSel.name)}</b></div>
      <div class="grpact"><button class="primary" data-lib="play">▶ Играть</button><button data-lib="shuf">🔀 Вперемешку</button></div>
      <div class="card">${r.items.map(t => trow(t, S.track && S.track.id === t.id ? 'cur' : '', addBtns(t.id)).replace('data-play=', 'data-lplay=')).join('') || '<div class="empty">Пусто</div>'}</div>`;
    return;
  }
  if (!libData[libKind]) { el.innerHTML = '<div class="empty">Загрузка…</div>'; try { libData[libKind] = await api('/api/library/' + libKind); } catch (e) { return; } }
  if (!$('#lib') || libSel) return;
  const rows = libData[libKind].map((g, i) => `<div class="row" data-grp="${i}">${g.cover ? `<img loading="lazy" alt="" src="${esc(g.cover)}?token=${encodeURIComponent(token)}" onerror="this.style.visibility='hidden'">` : '<div class="th">♪</div>'}
    <div class="tx"><b>${esc(g.name)}</b><span>${libKind === 'albums' ? esc(g.artist || '') + ' · ' : ''}${g.count} ${g.count === 1 ? 'трек' : 'треков'}</span></div><span class="chev">›</span></div>`).join('');
  el.innerHTML = `<div class="card">${rows || '<div class="empty">Ничего нет</div>'}</div>`;
}
function foundHtml() { return found === null ? '<div class="empty">Загрузка…</div>' : found.length ? found.map(t => trow(t, S.track && S.track.id === t.id ? 'cur' : '', addBtns(t.id))).join('') : `<div class="empty">${favOnly ? 'В избранном пока пусто' : 'Ничего не найдено'}</div>`; }
async function search(more) {
  const off = more ? found.length : 0;
  try { const r = await api(`/api/tracks?limit=40&offset=${off}&fav=${favOnly ? 1 : 0}&q=${encodeURIComponent(query)}`); total = r.total; found = more ? found.concat(r.items) : r.items; } catch (e) { return; }
  const f = $('#found'); if (f) f.innerHTML = foundHtml();
  const m = $('#more'); if (m) { m.innerHTML = found.length < total ? `<button class="primary" id="moreB">Показать ещё (${total - found.length})</button>` : ''; if ($('#moreB')) $('#moreB').onclick = () => search(true); }
}
/* вкладки библиотеки, группы, перетаскивание очереди */
document.addEventListener('click', e => {
  if (tab !== 'queue') return;
  const k = e.target.closest('[data-kind]');
  if (k) { libKind = k.dataset.kind; libSel = null; document.querySelectorAll('[data-kind]').forEach(b => b.classList.toggle('active', b === k)); return void drawLib(); }
  const g = e.target.closest('[data-grp]');
  if (g) { const d = libData[libKind][+g.dataset.grp]; libSel = { kind: libKind, name: d.name, key: d.key, artist: d.artist, id: d.id }; return void drawLib(); }
  const l = e.target.closest('[data-lib]');
  if (l) { const a = l.dataset.lib; if (a === 'back') { libSel = null; return void drawLib(); }
    return void cmd(null, '/api/player/play_list', { ...grpBody(libSel), shuffle: a === 'shuf' }); }
  const lp = e.target.closest('[data-lplay]');
  if (lp && libSel) return void cmd(null, '/api/player/play_list', { ...grpBody(libSel), track_id: +lp.dataset.lplay });
});
let dragI = null, dragTo = null;
document.addEventListener('pointerdown', e => {
  const h = e.target.closest('.drag'); if (!h) return;
  dragI = +h.dataset.i; dragTo = dragI; h.setPointerCapture(e.pointerId); h.closest('.row').classList.add('dragging');
});
document.addEventListener('pointermove', e => {
  if (dragI === null) return;
  const rows = [...document.querySelectorAll('#uq .row')];
  const hit = document.elementFromPoint(e.clientX, e.clientY), row = hit && hit.closest('#uq .row');
  rows.forEach(r => r.classList.remove('over'));
  if (row) { dragTo = rows.indexOf(row); row.classList.add('over'); }
});
document.addEventListener('pointerup', () => {
  if (dragI === null) return;
  const from = dragI, to = dragTo; dragI = null;
  if (from !== to) cmd(() => S.queue.user.splice(to, 0, S.queue.user.splice(from, 1)[0]), '/api/queue/reorder', { from_index: from, to_index: to });
  else document.querySelectorAll('#uq .row').forEach(r => r.classList.remove('dragging', 'over'));
});
document.addEventListener('click', e => {
  if (tab !== 'queue') return;
  const p = e.target.closest('[data-play]');
  if (p) return void cmd(null, '/api/player/play_track', { track_id: +p.dataset.play });
  const b = e.target.closest('button[data-act]'); if (!b) return;
  const a = b.dataset.act, id = +b.dataset.id, i = +b.dataset.i;
  if (a === 'next') cmd(null, '/api/queue/play_next', { track_id: id }).then(ok => ok && toast('Будет играть следующим'));
  else if (a === 'add') cmd(null, '/api/queue/add', { track_id: id }).then(ok => ok && toast('Добавлено в очередь'));
  else if (a === 'clear') cmd(null, '/api/queue/clear');
  else if (a === 'rm') cmd(() => S.queue.user.splice(i, 1), '/api/queue/remove', { index: i });
  else if (a === 'up') cmd(() => S.queue.user.splice(i - 1, 0, S.queue.user.splice(i, 1)[0]), '/api/queue/reorder', { from_index: i, to_index: i - 1 });
  else if (a === 'down') cmd(() => S.queue.user.splice(i + 1, 0, S.queue.user.splice(i, 1)[0]), '/api/queue/reorder', { from_index: i, to_index: i + 1 });
});

/* ----- виджеты ----- */
function sw(checked, attrs) { return `<label class="sw"><input type="checkbox" ${checked ? 'checked' : ''} ${attrs}><i></i></label>`; }
function viewWidgets() {
  $('#view').innerHTML = `<h2>Виджеты на рабочем столе</h2><div class="card">${S.widgets.map(w =>
    `<div class="row"><div class="tx"><b>${esc(w.name)}</b></div>${sw(w.enabled, `data-w="${w.id}"`)}</div>`).join('')}</div>
    <p class="empty">Положение виджетов меняется на ПК (Настройки → Виджеты → «Режим перемещения»).</p>`;
  document.querySelectorAll('[data-w]').forEach(c => c.onchange = () => {
    const w = S.widgets.find(x => x.id === c.dataset.w); cmd(() => { w.enabled = c.checked; }, `/api/widgets/${c.dataset.w}/toggle`, { enabled: c.checked });
  });
}

/* ----- оформление ----- */
function viewLook() {
  const seasons = [['auto', '🗓 Авто'], ['winter', '❄ Зима'], ['autumn', '🍂 Осень'], ['spring', '🌧 Весна'], ['summer', '🌻 Лето']];
  const themes = [['seasonal', 'Сезонная'], ['discord', 'Discord'], ['spotify', 'Spotify'], ['light', 'Светлая']];
  $('#view').innerHTML = `<h2>Сезон</h2><div class="chips">${seasons.map(([k, n]) => `<button class="chip ${S.season === k ? 'active' : ''}" data-season="${k}">${n}</button>`).join('')}</div>
    <h2>Тема приложения</h2><div class="chips">${themes.map(([k, n]) => `<button class="chip ${S.theme === k ? 'active' : ''}" data-theme="${k}">${n}</button>`).join('')}</div>
    <h2>Эффекты</h2><div class="card"><div class="row"><div class="tx"><b>Пауза эффектов</b><span>Скрыть снег, листья, дождь</span></div>${sw(S.effects_paused, 'id="pause"')}</div></div>
    <button class="primary" id="tractor">🚜 Вызвать трактор</button>`;
  document.querySelectorAll('button[data-season]').forEach(b => b.onclick = () => cmd(() => { S.season = b.dataset.season; }, '/api/season', { season: b.dataset.season }));
  document.querySelectorAll('button[data-theme]').forEach(b => b.onclick = () => cmd(() => { S.theme = b.dataset.theme; }, '/api/theme', { theme: b.dataset.theme }));
  $('#pause').onchange = e => cmd(() => { S.effects_paused = e.target.checked; }, '/api/effects/pause', { paused: e.target.checked });
  $('#tractor').onclick = () => cmd(null, '/api/tractor/call');
}

/* ----- устройства ----- */
async function loadDevices() { try { devices = await api('/api/devices'); if (tab === 'devices') renderAll(); } catch (e) { /* 401 обработан */ } }
function ago(ts) { const d = Math.floor(Date.now() / 1000 - ts); return d < 60 ? 'только что' : d < 3600 ? Math.floor(d / 60) + ' мин назад' : d < 86400 ? Math.floor(d / 3600) + ' ч назад' : new Date(ts * 1000).toLocaleDateString(); }
function viewDevices() {
  $('#view').innerHTML = `<h2>Подключённые устройства</h2><div class="card">${devices.length ? devices.map(d =>
    `<div class="row"><div class="tx"><b>${d.online ? '🟢' : '⚪'} ${esc(d.name)}${d.current ? ' (это устройство)' : ''}</b><span>${esc(d.ip)} · ${ago(d.last_seen)}</span></div>
     <button class="danger" data-rev="${d.id}" style="width:auto;padding:0 14px">Отключить</button></div>`).join('') : '<div class="empty">Нет устройств</div>'}</div>
    <button class="primary danger" id="revAll">Отключить все устройства</button>`;
  document.querySelectorAll('[data-rev]').forEach(b => b.onclick = async () => { try { await api(`/api/devices/${b.dataset.rev}/revoke`, 'POST'); loadDevices(); } catch (e) { /* ok */ } });
  $('#revAll').onclick = async () => { if (confirm('Отключить все устройства, включая это?')) { try { await api('/api/devices/revoke_all', 'POST'); } catch (e) { /* ok */ } } };
}

/* ---------------- запуск ---------------- */
document.querySelectorAll('#tabs button').forEach(b => b.onclick = () => setTab(b.dataset.tab));
document.addEventListener('visibilitychange', () => {            // телефон проснулся — быстро переподключаемся
  if (!document.hidden && token && (!ws || ws.readyState > 1)) { retry = 0; connect(); }
});
setInterval(() => { if (ws && ws.readyState === 1) { try { ws.send('ping'); } catch (e) { /* ok */ } } }, 25000);
document.querySelectorAll('#tabs button').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
if (!token) screen('nopair'); else { loadState().then(connect); }

/* PWA: service worker работает только в защищённом контексте (https или localhost) */
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
