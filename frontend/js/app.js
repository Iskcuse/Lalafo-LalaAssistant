import { createApi } from './api.js';
import { addDays, diffDays, fmtDate, fmtMoney, pluralNights, toDate } from './dates.js';

const SOURCES = {
  lalafo: { label: 'lalafo', color: '#0a5cff' },
  call: { label: 'Звонок', color: '#e6261f' },
  whatsapp: { label: 'WhatsApp', color: '#00a05a' },
  assistant: { label: 'Лала · чат', color: '#b8860b' },
};
const STATUS = {
  hold: 'Заявка, ждёт подтверждения',
  pending_prepayment: 'Ожидает предоплаты',
  prepaid: 'Предоплата',
  paid: 'Оплачено',
  cancelled: 'Отменено',
};
const WEEKDAYS = ['пн', 'вт', 'ср', 'чт', 'пт', 'сб', 'вс'];

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmtTime = (iso) => new Date(iso).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });

const state = {
  api: null,
  listing: null,
  calendar: [],
  hostCalendar: [],
  bookings: [],
  hostReady: false,
  selStart: null, // ISO дата заезда
  selEnd: null,   // ISO дата выезда
  pending: null,  // последнее предложение Лалы {check_in, check_out}
  viaAssistant: false,
  answered: 0,
};

// ---------- данные ----------
async function refreshGuest() {
  [state.listing, state.calendar] = await Promise.all([state.api.getListing(), state.api.getCalendar()]);
}

async function refreshHost() {
  if (state.api.needsHostToken && !state.hostReady) return;
  try {
    [state.hostCalendar, state.bookings] = await Promise.all([state.api.getHostCalendar(), state.api.listBookings()]);
    state.hostReady = true;
  } catch (err) {
    state.hostReady = false;
    $('toast-host').textContent = err.status === 401 ? 'Неверный код хозяина.' : err.message;
  }
}

async function refresh() {
  await refreshGuest();
  await refreshHost();
  render();
}

const priceOf = (start, end) => state.calendar.filter((d) => d.date >= start && d.date < end).reduce((s, d) => s + d.price, 0);
const rangeFree = (start, end) => state.calendar.filter((d) => d.date >= start && d.date < end).every((d) => d.available);

// ---------- отрисовка ----------
function padCells(days) {
  if (!days.length) return '';
  const offset = (toDate(days[0].date).getDay() + 6) % 7;
  return WEEKDAYS.map((w) => `<div class="wd">${w}</div>`).join('') + '<div class="day pad"></div>'.repeat(offset);
}

function freshness(iso) {
  if (!iso) return 'Хозяин ещё не обновлял календарь';
  const d = new Date(iso);
  const days = Math.floor((Date.now() - d) / 864e5);
  const when = days < 1 ? `сегодня в ${fmtTime(iso)}` : days === 1 ? 'вчера' : `${days} дн. назад`;
  return `Хозяин обновлял календарь ${when}`;
}

function renderGuest() {
  const L = state.listing;
  $('listing-title').textContent = L.title;
  $('listing-meta').innerHTML = `${esc(`${L.city}, ${L.district} · ${L.description} · заезд с ${L.checkin_time}, выезд до ${L.checkout_time}${L.gives_receipt ? ' · чек для отчёта' : ''}`)}<span class="fresh">${esc(freshness(L.calendar_updated_at))}</span>`;

  const { selStart, selEnd } = state;
  $('cal-guest').innerHTML = padCells(state.calendar) + state.calendar.map((d) => {
    const selected = selStart && (selEnd ? d.date >= selStart && d.date < selEnd : d.date === selStart);
    const cls = ['day', d.available ? '' : 'busy', selected ? 'sel' : ''].join(' ');
    const label = `${fmtDate(d.date)}, ${d.available ? `${d.price} сом` : 'занято'}`;
    return `<button type="button" class="${cls}" data-date="${d.date}" ${d.available ? '' : 'disabled'} aria-label="${label}">${toDate(d.date).getDate()}<small>${d.available ? d.price : '—'}</small></button>`;
  }).join('');

  const nights = selEnd ? diffDays(selStart, selEnd) : 0;
  $('summary').innerHTML = !selStart
    ? 'Выберите дату заезда, потом дату выезда.'
    : !selEnd
      ? `Заезд ${fmtDate(selStart)}. Теперь выберите последнюю ночь.`
      : `<b>${fmtDate(selStart)} → ${fmtDate(selEnd)}</b> · ${pluralNights(nights)} · <b>${fmtMoney(priceOf(selStart, selEnd))}</b>`;
  $('book-btn').disabled = !selEnd;
}

function renderHost() {
  const locked = state.api.needsHostToken && !state.hostReady;
  $('token-form').hidden = !state.api.needsHostToken || state.hostReady;
  for (const el of $('pane-host').children) if (el.id !== 'token-form') el.hidden = locked;
  if (locked) return;

  $('cal-host').innerHTML = padCells(state.hostCalendar) + state.hostCalendar.map((d) => {
    const src = d.source && SOURCES[d.source];
    const style = src ? `style="background:${src.color}${d.status === 'hold' ? ';opacity:.6' : ''}"` : '';
    const sub = d.guest ? esc(d.guest.split(/[ ,]/)[0]) : d.price;
    return `<div class="day ${src ? 'owned' : ''}" ${style} title="${d.guest ? esc(d.guest) : ''}">${toDate(d.date).getDate()}<small>${sub}</small></div>`;
  }).join('');
  $('legend-host').innerHTML = Object.values(SOURCES).map((s) => `<span style="--c:${s.color}">${s.label}</span>`).join('') + '<span style="--c:#b8860b80">заявка, ждёт вас</span>';

  $('bookings').innerHTML = state.bookings.map((b) => {
    const hold = b.status === 'hold';
    const status = hold ? `${STATUS.hold} до ${fmtTime(b.hold_expires_at)}` : STATUS[b.status];
    const actions = hold
      ? `<button class="btn ghost" data-id="${b.id}" data-status="pending_prepayment">Подтвердить</button><button class="btn ghost" data-id="${b.id}" data-status="cancelled">Отклонить</button>`
      : b.status !== 'paid' ? `<button class="btn ghost" data-id="${b.id}" data-status="paid">Оплачено</button>` : '';
    return `<div class="booking ${hold ? 'hold' : ''}">
      <i style="background:${SOURCES[b.source].color}"></i>
      <div><b>${esc(b.guest_name)} · ${fmtDate(b.check_in)} → ${fmtDate(b.check_out)}</b>
        <small>${SOURCES[b.source].label} · ${pluralNights(diffDays(b.check_in, b.check_out))} · ${fmtMoney(b.total)} · ${esc(status)}${b.contact ? ` · ${esc(b.contact)}` : ''}</small></div>
      <div class="actions">${actions}</div>
    </div>`;
  }).join('');

  $('kpi-answers').textContent = state.answered;
  $('kpi-nights').textContent = state.hostCalendar.filter((d) => !d.available).length;
}

function render() {
  renderGuest();
  renderHost();
}

function conflictText(err) {
  const c = err.payload?.conflict;
  return c ? `Эти даты уже заняты (с ${fmtDate(c.check_in)} по ${fmtDate(c.check_out)}). Двойная бронь не создана.` : err.message;
}

// ---------- гость ----------
$('cal-guest').addEventListener('click', (e) => {
  const btn = e.target.closest('button[data-date]');
  if (!btn) return;
  const date = btn.dataset.date;
  const { selStart, selEnd } = state;
  $('toast-guest').textContent = '';
  state.viaAssistant = false;
  if (!selStart || selEnd || date < selStart) {
    Object.assign(state, { selStart: date, selEnd: null });
  } else {
    const end = addDays(date, 1); // кликнутая ночь — последняя, выезд на следующий день
    if (rangeFree(selStart, end)) state.selEnd = end;
    else {
      $('toast-guest').textContent = 'Внутри есть занятые ночи. Выберите другие даты.';
      Object.assign(state, { selStart: date, selEnd: null });
    }
  }
  renderGuest();
});

$('book-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const { selStart, selEnd } = state;
  try {
    const b = await state.api.requestBooking({
      check_in: selStart, check_out: selEnd,
      guest_name: $('guest-name').value.trim(), contact: $('guest-phone').value.trim(),
      via_assistant: state.viaAssistant,
    });
    $('toast-guest').textContent = `Заявка отправлена: ${fmtDate(b.check_in)} → ${fmtDate(b.check_out)}. Даты держатся за вами до ${fmtTime(b.hold_expires_at)}, хозяин подтвердит. Не переводите предоплату до подтверждения.`;
    Object.assign(state, { selStart: null, selEnd: null, viaAssistant: false });
  } catch (err) {
    $('toast-guest').textContent = err.status === 409 ? conflictText(err) : err.message;
  }
  await refresh();
});

// ---------- хозяин ----------
$('token-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  state.api.setHostToken($('host-token').value.trim());
  state.hostReady = true;
  $('toast-host').textContent = '';
  await refresh();
});

$('bookings').addEventListener('click', async (e) => {
  const btn = e.target.closest('[data-status]');
  if (!btn) return;
  try {
    await state.api.setStatus(Number(btn.dataset.id), btn.dataset.status);
    $('toast-host').textContent = '';
  } catch (err) {
    $('toast-host').textContent = err.status === 409 ? conflictText(err) : err.message;
  }
  await refresh();
});

$('add-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const checkIn = $('add-date').value;
  const nights = Math.max(1, Number($('add-nights').value) || 1);
  try {
    await state.api.addHostBooking({
      check_in: checkIn, check_out: addDays(checkIn, nights),
      guest_name: $('add-name').value.trim() || 'Гость со звонка', source: 'call', status: 'prepaid',
    });
    $('toast-host').textContent = 'Бронь добавлена, даты закрыты и в объявлении.';
  } catch (err) {
    $('toast-host').textContent = err.status === 409 ? conflictText(err) : err.message;
  }
  await refresh();
});

// ---------- чат с Лалой ----------
function addMessage(kind, text, withBookButton = false) {
  const el = document.createElement('div');
  el.className = `msg ${kind}`;
  el.textContent = text;
  if (withBookButton) {
    const btn = document.createElement('button');
    btn.className = 'btn';
    btn.textContent = 'Забронировать';
    btn.addEventListener('click', () => sendChat('Да, бронирую'));
    el.append(btn);
  }
  $('messages').append(el);
  $('messages').scrollTop = $('messages').scrollHeight;
}

async function sendChat(text) {
  const message = text.trim().slice(0, 500);
  if (!message) return;
  addMessage('me', message);
  try {
    const res = await state.api.chat(message, state.pending);
    const offer = res.offer?.available ? res.offer : null;
    state.pending = offer ? { check_in: offer.check_in, check_out: offer.check_out } : null;
    state.answered += 1;
    if (res.intent === 'book' && offer) {
      // Чат не бронирует сам: переносит даты в форму, гость оставляет имя и телефон.
      Object.assign(state, { selStart: offer.check_in, selEnd: offer.check_out, viaAssistant: true, pending: null });
      $('guest-name').focus();
    }
    addMessage('bot', res.reply, Boolean(state.pending));
  } catch (err) {
    addMessage('sys', err.status === 429 ? 'Слишком много сообщений, подождите минуту.' : 'Не удалось получить ответ. Попробуйте ещё раз.');
  }
  await refresh();
}

$('chat-form').addEventListener('submit', (e) => {
  e.preventDefault();
  sendChat($('chat-text').value);
  $('chat-text').value = '';
});
$('chips').addEventListener('click', (e) => {
  if (e.target.tagName === 'BUTTON') sendChat(e.target.textContent);
});

// ---------- вкладки ----------
function showTab(guest) {
  $('tab-guest').setAttribute('aria-selected', guest);
  $('tab-host').setAttribute('aria-selected', !guest);
  $('pane-guest').hidden = !guest;
  $('pane-host').hidden = guest;
}
$('tab-guest').addEventListener('click', () => showTab(true));
$('tab-host').addEventListener('click', () => showTab(false));

// ---------- старт ----------
async function init() {
  state.api = await createApi(window.LALA_CONFIG || {});
  $('mode').textContent = state.api.mode === 'api' ? 'Данные с сервера.' : 'Демо-режим в браузере.';
  await refresh();

  const day = (n) => toDate(state.calendar[Math.min(n, state.calendar.length - 1)].date).getDate();
  const busy = state.calendar.findIndex((d, i) => i > 3 && !d.available);
  const free = state.calendar.findIndex((d, i) => i > 12 && d.available && state.calendar[i + 1]?.available);
  const chips = [
    busy > 0 ? `свободно с ${day(busy)} по ${day(busy + 2)}?` : null,
    free > 0 ? `а с ${day(free)} по ${day(free + 2)}?` : null,
    'на выходные сколько?', 'нужен чек для командировки', 'во сколько заезд?',
  ].filter(Boolean);
  $('chips').innerHTML = chips.map((c) => `<button type="button">${esc(c)}</button>`).join('');
  $('add-date').value = state.calendar[19]?.date || '';
  addMessage('bot', 'Здравствуйте! Я Лала, администратор этой квартиры. Спросите про даты, цену, заезд или документы — отвечу по календарю хозяина.');
}

init().catch((err) => {
  $('listing-title').textContent = 'Не удалось загрузить объявление';
  console.error(err);
});
