// Lala AI — плавающая кнопка помощника справа внизу и панель чата с ним.
// Помощник отвечает по данным сервера (свободные даты, цены, брони) и сам пишет о событиях:
// хозяин подтвердил или отменил, даты, которые вы смотрели, заняли или освободились.
import { api } from './api.js';
import { $, esc } from './ui.js';
import { session } from './session.js';

const state = { open: false, unread: 0, mode: 'basic', messages: [], busy: false, lastEvent: 0, hasOlder: false, history: false, isHost: false };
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

// Ссылки вида #/l/3 и #/booking/7 в тексте помощника превращаются в кнопки.
function formatText(text) {
  return esc(text)
    .replace(/#\/host\/bookings\/(\d+)/g, '<a class="ai-link" href="#/host/bookings/$1">ответить →</a>')
    .replace(/#\/l\/(\d+)/g, '<a class="ai-link" href="#/l/$1">открыть →</a>')
    .replace(/#\/booking\/(\d+)/g, '<a class="ai-link" href="#/booking/$1">бронь →</a>')
    .replace(/\n/g, '<br>');
}

function bubble(m) {
  if (m.role === 'event' && m.text === DIVIDER) {
    const d = new Date(m.created_at);
    return `<div class="ai-sep"><span>Новый разговор · ${d.toLocaleDateString('ru-RU', { day: 'numeric', month: 'long' })}, ${d.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' })}</span></div>`;
  }
  const links = m.role === 'event' && m.links && m.links.length
    ? `<div class="ai-links">${m.links.map((l) => `<a class="ai-chip" href="${esc(l.href)}">${esc(l.label)}</a>`).join('')}</div>` : '';
  const label = m.role === 'user' ? '' : `<span class="ai-who">${m.role === 'event' ? '🔔 Lala AI · событие' : 'Lala AI'}</span>`;
  // Своя ML-модель: показываем, как она поняла вопрос, — это видно и жюри, и нам для дообучения.
  const meta = m.meta && m.meta.intent ? `<span class="ai-meta">понял как: ${esc(m.meta.intent)} · ${Math.round(m.meta.confidence * 100)}%</span>` : '';
  return `<div class="ai-msg ${m.role}">${label}${formatText(m.text)}${links}${meta}</div>`;
}

function renderPanel() {
  const panel = $('#ai-panel');
  if (!panel) return;
  const greeting = !state.messages.some((m) => m.text !== DIVIDER) ? bubble({ role: 'assistant', text: `Привет${session.user ? ', ' + session.user.name.split(' ')[0] : ''}! Я Lala AI. Подберу свободное жильё на ваши даты, проверю объявление, подскажу правила и статус брони. А если даты, которые вы смотрели, займут или освободят — напишу сам.` }) : '';
  panel.innerHTML = `
    <div class="ai-head"><span class="ai-logo">${SPARK}</span><div><b>Lala AI</b><div class="small">${'ИИ-помощник по аренде'}</div></div>
      ${session.user ? '<button class="ai-new" id="ai-new" title="Начать с чистого листа — прошлые сообщения сохранятся">✎ Новый чат</button>' : ''}
      <button class="ai-x" id="ai-close" aria-label="Закрыть">×</button></div>
    <div class="ai-body" id="ai-body">${state.hasOlder ? '<button class="ai-older" id="ai-older">↑ Показать прошлые разговоры</button>' : ''}${state.history ? '<button class="ai-older" id="ai-hide">Скрыть прошлые разговоры</button>' : ''}${greeting}${state.messages.map(bubble).join('')}${state.busy ? '<div class="ai-msg assistant typing"><span></span><span></span><span></span></div>' : ''}</div>
    ${session.user ? `<div class="ai-chips">${chips().map((c) => `<button class="ai-chip" data-q="${esc(c)}">${esc(c)}</button>`).join('')}</div>
    <form class="ai-form" id="ai-form"><input id="ai-input" maxlength="600" placeholder="Спросите что угодно про аренду…" autocomplete="off"><button class="btn" ${state.busy ? 'disabled' : ''}>➤</button></form>`
    : '<div class="ai-login">Войдите, чтобы я мог следить за вашими бронями и датами.<br><a class="btn wide" href="#/login" style="margin-top:8px">Войти</a></div>'}`;
  const body = $('#ai-body');
  body.scrollTop = body.scrollHeight;
  $('#ai-close').onclick = () => toggle(false);
  if (!session.user) return;
  $('#ai-new').onclick = async () => {
    try { const data = await api.post('/api/assistant/new'); Object.assign(state, { messages: data.messages, hasOlder: data.has_older, history: false }); } catch { /* оставим как есть */ }
    renderPanel();
  };
  const older = $('#ai-older');
  if (older) older.onclick = async () => { state.history = true; await load(); renderPanel(); $('#ai-body').scrollTop = 0; };
  const hide = $('#ai-hide');
  if (hide) hide.onclick = async () => { state.history = false; await load(); renderPanel(); };
  panel.querySelectorAll('[data-q]').forEach((b) => { b.onclick = () => send(b.dataset.q); });
  $('#ai-form').onsubmit = (e) => { e.preventDefault(); send($('#ai-input').value); };
  if (state.open && window.matchMedia('(min-width: 721px)').matches) $('#ai-input').focus();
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
  const data = await api.get(`/api/assistant${state.history ? '?history=true' : ''}`);
  Object.assign(state, { messages: data.messages, unread: data.unread, mode: data.mode, hasOlder: data.has_older, isHost: data.is_host });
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
  if (!text || state.busy) return;
  state.messages.push({ role: 'user', text });
  state.busy = true;
  renderPanel();
  try {
    const data = await api.post('/api/assistant/messages', { text, listing_id: listingId() });
    Object.assign(state, { messages: data.messages, mode: data.mode, unread: 0, hasOlder: data.has_older, history: false });
  } catch (err) {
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
      if (data.unread) { await load(); renderPanel(); api.post('/api/assistant/read').catch(() => {}); state.unread = 0; }
    } else {
      if (data.unread > state.unread) peek();
      state.unread = data.unread;
    }
    renderFab();
  } catch { /* сеть пропала — попробуем позже */ }
}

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
