// Lala AI — плавающая кнопка помощника справа внизу и панель чата с ним.
// Помощник отвечает по данным сервера (свободные даты, цены, брони) и сам пишет о событиях:
// хозяин подтвердил или отменил, даты, которые вы смотрели, заняли или освободились.
import { api } from './api.js';
import { $, esc } from './ui.js';
import { session } from './session.js';

const state = { open: false, unread: 0, mode: 'basic', messages: [], busy: false, lastEvent: 0, hasOlder: false, chat: null, current: true, view: 'chat', chats: [], isHost: false, cooldownUntil: 0, training: true };
let cooldownTimer = null;
const mmss = (ms) => { const t = Math.ceil(ms / 1000); return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`; };
const DIVIDER = '— Новый разговор —';

const SPARK = '<svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 2l1.9 5.6L19.5 9.5l-5.6 1.9L12 17l-1.9-5.6L4.5 9.5l5.6-1.9L12 2zm7 11l.95 2.55L22.5 16.5l-2.55.95L19 20l-.95-2.55L15.5 16.5l2.55-.95L19 13zM6 15l.7 1.8 1.8.7-1.8.7L6 20l-.7-1.8-1.8-.7 1.8-.7L6 15z"/></svg>';

function listingId() {
  const m = location.hash.match(/^#\/l\/(\d+)/);
  return m ? Number(m[1]) : null;
}

function chips() {
  const lid = listingId();
  if (lid) return ['Свободно на эти выходные?', 'Сколько за 3 ночи с завтра?', 'Какие правила и залог?', 'Сообщи, если освободится'];
  if (/^#\/host/.test(location.hash)) return ['Что у меня сегодня?', 'Какие заявки ждут ответа?', 'Кто заезжает сегодня?'];
  if (state.isHost) return ['Что у меня сегодня?', 'Найди квартиру в центре на 2 ночи', 'Где моя бронь?', 'Что ты умеешь?'];
  return ['Найди квартиру в центре на 2 ночи', 'Что свободно на Иссык-Куле?', 'Где моя бронь?', 'Что ты умеешь?'];
}

// На телефоне клавиатура уменьшает видимую часть экрана — подгоняем окно Lala, чтобы поле ввода было видно.
if (window.visualViewport) {
  const fit = () => {
    document.documentElement.style.setProperty('--vvh', `${Math.round(window.visualViewport.height)}px`);
    const panel = document.getElementById('ai-panel');
    if (panel && window.matchMedia('(max-width: 760px)').matches) panel.style.top = `${Math.round(window.visualViewport.offsetTop)}px`;
  };
  window.visualViewport.addEventListener('resize', fit);
  window.visualViewport.addEventListener('scroll', fit);
  fit();
}

// Ссылки вида #/l/3 и #/booking/7 в тексте помощника превращаются в кнопки.
// Подписи кнопок — на языке ответа: Lala отвечает по-русски, по-английски или по-кыргызски.
const LINKS = {
  ru: { open: 'открыть →', chat: 'в чат →', money: 'открыть «Деньги» →', booking: 'бронь →' },
  en: { open: 'open →', chat: 'to chat →', money: 'open wallet →', booking: 'booking →' },
  ky: { open: 'ачуу →', chat: 'чатка →', money: '«Деньги» ачуу →', booking: 'брон →' },
};
function langOf(text) {
  const latin = (text.match(/[a-z]/gi) || []).length, cyr = (text.match(/[а-яёөүң]/gi) || []).length;
  if (latin > cyr) return 'en';
  return /[өүң]/i.test(text) ? 'ky' : 'ru';
}
function formatText(text) {
  const L = LINKS[langOf(text)];
  return esc(text)
    .replace(/#\/host\/bookings\/(\d+)/g, `<a class="ai-link" href="#/host/bookings/$1">${L.open}</a>`)
    .replace(/#\/chat\/(\d+)/g, `<a class="ai-link" href="#/chat/$1">${L.chat}</a>`)
    .replace(/#\/host\/money/g, `<a class="ai-link" href="#/host/money">${L.money}</a>`)
    .replace(/#\/l\/(\d+)/g, `<a class="ai-link" href="#/l/$1">${L.open}</a>`)
    .replace(/#\/booking\/(\d+)/g, `<a class="ai-link" href="#/booking/$1">${L.booking}</a>`)
    .replace(/\n/g, '<br>');
}

function bubble(m) {
  if (m.role === 'event' && m.text === DIVIDER) {
    const d = new Date(m.created_at);
    return `<div class="ai-sep"><span>Новый разговор · ${d.toLocaleDateString('ru-RU', { day: 'numeric', month: 'long' })}, ${d.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' })}</span></div>`;
  }
  const links = m.role === 'event' && m.links && m.links.length
    ? `<div class="ai-links">${m.links.map((l) => `<a class="ai-chip" href="${esc(l.href)}">${esc(l.label)}</a>`).join('')}</div>` : '';
  // Событие с действием: пока не сделано — жёлтое, сделано (заявку подтвердили, оплатили…) — зелёное.
  const evLabel = m.done === true ? '✅ Lala AI · сделано' : (m.done === false ? '🔔 Lala AI · ждёт действия' : '🔔 Lala AI · событие');
  const label = m.role === 'user' ? '' : `<span class="ai-who">${m.role === 'event' ? evLabel : 'Lala AI'}</span>`;
  // Своя ML-модель: показываем, как она поняла вопрос, — это видно и жюри, и нам для дообучения.
  const meta = m.meta && m.meta.intent ? `<span class="ai-meta">понял как: ${esc(m.meta.intent)} · ${Math.round(m.meta.confidence * 100)}%</span>` : '';
  return `<div class="ai-msg ${m.role}${m.done === true ? ' done' : ''}">${label}${formatText(m.text)}${links}${meta}</div>`;
}

function cooling() { return state.cooldownUntil > Date.now(); }

// Лимит вопросов: показываем настоящий таймер в поле ввода, по окончании поле снова активно.
function startCooldown(seconds) {
  state.cooldownUntil = Date.now() + seconds * 1000;
  clearInterval(cooldownTimer);
  cooldownTimer = setInterval(() => {
    const input = $('#ai-input');
    if (!cooling()) { clearInterval(cooldownTimer); state.cooldownUntil = 0; renderPanel(); return; }
    if (input) input.placeholder = `⏳ Можно снова через ${mmss(state.cooldownUntil - Date.now())}`;
  }, 1000);
}

// Настройки: можно ли учиться на вопросах этого человека. Только текст, без имени и аккаунта.
function settingsView() {
  return `<div class="ai-settings">
    <h3>Настройки Lala AI</h3>
    <label class="ai-switch"><input type="checkbox" id="ai-train" ${state.training ? 'checked' : ''}><span></span>
      <div><b>Помогать обучать Lala AI</b><small>Ваши вопросы помощнику (только текст — без имени, телефона и аккаунта) помогают команде учить модель понимать людей лучше. Выключите — новые вопросы не будут сохраняться для обучения.</small></div></label>
    <p class="small muted">История ваших чатов видна только вам — её можно открыть кнопкой ☰.</p>
    <button class="btn ghost wide" id="ai-set-back">Готово</button></div>`;
}

// Список разговоров: «Чат 3 · текущий», «Чат 2», «Чат 1» — название по первому вопросу.
function chatList() {
  const n = state.chats.length;
  if (!n) return '<div class="small muted" style="padding:8px">Пока один разговор.</div>';
  return `<div class="ai-chats">${state.chats.map((c, i) => `<button class="ai-chatrow ${c.current ? 'on' : ''}" data-chat="${c.chat}">
    <b>Чат ${n - i}${c.current ? ' · текущий' : ''}</b><span>${esc(c.title)}</span>
    <small>${c.at ? new Date(c.at).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : ''}${c.questions ? ` · вопросов: ${c.questions}` : ''}</small></button>`).join('')}</div>`;
}

function renderPanel() {
  const panel = $('#ai-panel');
  if (!panel) return;
  const greeting = !state.messages.some((m) => m.text !== DIVIDER) ? bubble({ role: 'assistant', text: `Привет${session.user ? ', ' + session.user.name.split(' ')[0] : ''}! Я Lala AI. Подберу свободное жильё на ваши даты, проверю объявление, подскажу правила и статус брони. А если даты, которые вы смотрели, займут или освободят — напишу сам.` }) : '';
  panel.innerHTML = `
    <div class="ai-head"><span class="ai-logo">${SPARK}</span><div><b>Lala AI</b><div class="small">ИИ-помощник</div></div>
      ${session.user ? `<button class="ai-new" id="ai-list" title="Все разговоры" aria-label="Все разговоры">☰</button><button class="ai-new" id="ai-new" title="Начать с чистого листа — прошлые сообщения сохранятся" aria-label="Новый чат">✎</button><button class="ai-new ai-gear" id="ai-gear" title="Настройки помощника" aria-label="Настройки помощника">⚙</button>` : ''}
      <button class="ai-x" id="ai-close" aria-label="Закрыть">×</button></div>
    <div class="ai-body" id="ai-body">${state.view === 'settings' ? settingsView() : state.view === 'list' ? chatList() : `${!state.current ? '<div class="ai-past">Прошлый разговор — только просмотр. <button class="linkbtn" id="ai-back">Вернуться к текущему</button></div>' : ''}${state.current ? greeting : ''}${state.messages.map(bubble).join('')}`}${state.busy ? '<div class="ai-msg assistant typing"><span></span><span></span><span></span></div>' : ''}</div>
    ${session.user ? `<div class="ai-chips">${chips().map((c) => `<button class="ai-chip" data-q="${esc(c)}">${esc(c)}</button>`).join('')}</div>
    <form class="ai-form" id="ai-form">${cooling() ? `<input id="ai-input" disabled placeholder="⏳ Можно снова через ${mmss(state.cooldownUntil - Date.now())}"><button class="btn" disabled>⏳</button>` : `<input id="ai-input" maxlength="600" placeholder="Спросите что угодно про аренду…" autocomplete="off"><button class="btn" ${state.busy ? 'disabled' : ''}>➤</button>`}</form>`
    : '<div class="ai-login"><p>Войдите, чтобы я мог следить за вашими бронями и датами.</p><button class="btn wide" id="ai-login">Войти</button></div>'}`;
  const body = $('#ai-body');
  body.scrollTop = body.scrollHeight;
  // Колёсико мыши над подсказками листает их вбок — не нужно искать горизонтальную полосу.
  const chipRow = $('.ai-chips');
  if (chipRow) chipRow.onwheel = (e) => { if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) { chipRow.scrollLeft += e.deltaY; e.preventDefault(); } };
  $('#ai-close').onclick = () => toggle(false);
  // Нажали ссылку в ответе или событии («Открыть бронь», «открыть →») — закрываем окно, чтобы страница была видна.
  body.onclick = (e) => { if (e.target.closest('a[href^="#/"]')) toggle(false); };
  if (!session.user) {
    // Окно помощника закрывает экран на телефоне — сначала закрываем его, потом открываем вход.
    $('#ai-login').onclick = () => { toggle(false); location.hash = `#/login?next=${encodeURIComponent(location.hash || '#/')}`; };
    return;
  }
  $('#ai-new').onclick = async () => {
    try { const data = await api.post('/api/assistant/new'); Object.assign(state, { messages: data.messages, chat: null, current: true, view: 'chat' }); } catch { /* оставим как есть */ }
    renderPanel();
  };
  $('#ai-list').onclick = async () => {
    if (state.view === 'list') { state.view = 'chat'; renderPanel(); return; }
    try { state.chats = (await api.get('/api/assistant/chats')).items; } catch { state.chats = []; }
    state.view = 'list'; renderPanel();
  };
  panel.querySelectorAll('[data-chat]').forEach((b) => { b.onclick = async () => {
    const c = state.chats.find((x) => String(x.chat) === b.dataset.chat);
    state.chat = c && c.current ? null : Number(b.dataset.chat); state.view = 'chat'; await load(); renderPanel();
  }; });
  $('#ai-gear').onclick = () => { state.view = state.view === 'settings' ? 'chat' : 'settings'; renderPanel(); };
  const tr = $('#ai-train');
  if (tr) tr.onchange = async () => {
    try { const r = await api.post('/api/assistant/settings', { training: tr.checked }); state.training = r.training; } catch (err) { tr.checked = state.training; }
  };
  const sb = $('#ai-set-back');
  if (sb) sb.onclick = () => { state.view = 'chat'; renderPanel(); };
  const back = $('#ai-back');
  if (back) back.onclick = async () => { state.chat = null; await load(); renderPanel(); };
  panel.querySelectorAll('[data-q]').forEach((b) => { b.onclick = () => send(b.dataset.q); });
  $('#ai-form').onsubmit = (e) => { e.preventDefault(); send($('#ai-input').value); };
  if (state.open && window.matchMedia('(min-width: 721px)').matches) $('#ai-input').focus();
  const inp = $('#ai-input');
  if (inp) inp.addEventListener('focus', () => setTimeout(() => { const b = $('#ai-body'); if (b) b.scrollTop = b.scrollHeight; inp.scrollIntoView({ block: 'nearest' }); }, 300));
}

function renderFab() {
  const fab = $('#ai-fab');
  if (!fab) return;
  fab.innerHTML = `${SPARK}<span>Lala AI</span>${state.unread && !state.open ? `<b class="ai-badge">${state.unread}</b>` : ''}`;
  fab.classList.toggle('raised', !!document.querySelector('#mbar'));
  fab.classList.toggle('hidden', state.open);
}

async function load() {
  if (!session.user) { state.messages = []; state.unread = 0; return; }
  const data = await api.get(`/api/assistant${state.chat !== null ? `?chat=${state.chat}` : ''}`);
  Object.assign(state, { messages: data.messages, unread: data.unread, mode: data.mode, current: data.current, isHost: data.is_host, training: data.training !== false });
}

async function toggle(open) {
  state.open = open;
  document.body.classList.toggle('ai-open', open);
  $('#ai-panel').hidden = !open;
  renderFab();
  if (!open) return;
  try { await load(); } catch { /* покажем то, что есть */ }
  renderPanel();
  if (session.user && state.unread) { api.post('/api/assistant/read').catch(() => {}); state.unread = 0; renderFab(); }
}

async function send(text) {
  text = (text || '').trim();
  if (!text || state.busy || cooling()) return;
  if (!state.current || state.view !== 'chat') { state.chat = null; state.view = 'chat'; try { await load(); } catch { /* */ } }
  state.messages.push({ role: 'user', text });
  state.busy = true;
  renderPanel();
  try {
    const data = await api.post('/api/assistant/messages', { text, listing_id: listingId() });
    Object.assign(state, { messages: data.messages, mode: data.mode, unread: 0, chat: null, current: true, view: 'chat' });
  } catch (err) {
    if (err.status === 429 && err.data && err.data.retry_after) {
      state.messages.pop();  // вопрос не ушёл — вернём его в поле ввода после паузы
      startCooldown(err.data.retry_after);
    }
    state.messages.push({ role: 'assistant', text: err.message || 'Не получилось ответить. Попробуйте ещё раз.' });
  }
  state.busy = false;
  renderPanel();
  api.post('/api/assistant/read').catch(() => {});
}

// Опрос раз в 15 секунд: новое событие помощника — бейдж на кнопке и короткое всплывающее окно.
async function poll() {
  if (!session.user || document.hidden) return;
  try {
    const data = await api.get('/api/assistant/unread');
    state.mode = data.mode;
    if (state.open) {
      if (data.unread) { await load(); renderPanel(); api.post('/api/assistant/read').catch(() => {}); state.unread = 0; } else refreshDone();
    } else {
      if (data.unread > state.unread) peek();
      state.unread = data.unread;
    }
    renderFab();
  } catch { /* сеть пропала — попробуем позже */ }
}

// Хозяин подтвердил заявку или гость оплатил — событие в ленте становится зелёным «сделано».
const doneSig = (list) => list.filter((m) => m.role === 'event').map((m) => `${m.id}:${m.done}`).join(',');
async function refreshDone() {
  if (!state.open || state.busy || state.view !== 'chat' || !session.user) return;
  try {
    const before = doneSig(state.messages);
    await load();
    const input = $('#ai-input');
    if (doneSig(state.messages) !== before && !(input && input.value)) renderPanel();
  } catch { /* не важно */ }
}
window.addEventListener('hashchange', () => setTimeout(refreshDone, 700));

async function peek() {
  try {
    const data = await api.get('/api/assistant');
    const last = [...data.messages].reverse().find((m) => m.role === 'event' && !m.is_read);
    if (!last || last.id === state.lastEvent) return;
    state.lastEvent = last.id;
    const el = document.createElement('div');
    el.className = 'ai-peek';
    el.innerHTML = `<b>Lala AI</b><div>${formatText(last.text.split('\n')[0])}</div>`;
    el.onclick = () => { el.remove(); toggle(true); };
    document.body.append(el);
    setTimeout(() => el.remove(), 7000);
  } catch { /* не важно */ }
}

export function mountAssistant() {
  if ($('#ai-fab')) return;
  const fab = document.createElement('button');
  fab.id = 'ai-fab';
  fab.className = 'ai-fab';
  fab.setAttribute('aria-label', 'Открыть помощника Lala AI');
  fab.onclick = () => toggle(true);
  const panel = document.createElement('section');
  panel.id = 'ai-panel';
  panel.className = 'ai-panel';
  panel.hidden = true;
  panel.setAttribute('aria-label', 'Помощник Lala AI');
  document.body.append(fab, panel);
  renderFab();
  load().then(renderFab).catch(() => {});
  setInterval(poll, 15000);
  window.addEventListener('hashchange', () => setTimeout(() => { renderFab(); if (state.open) renderPanel(); }, 300));
}

// Вызывается после входа и выхода, чтобы помощник переключился на нового пользователя.
export function refreshAssistant() {
  load().then(() => { renderFab(); if (state.open) renderPanel(); }).catch(() => {});
}
