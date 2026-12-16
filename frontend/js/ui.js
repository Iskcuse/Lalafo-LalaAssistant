// Общие помощники интерфейса. Всё, что пришло с сервера или от пользователя, выводим через esc().

export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

export function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

export const MONTHS = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
export const MONTHS_NOM = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'];
export const WD = ['пн', 'вт', 'ср', 'чт', 'пт', 'сб', 'вс'];

export const money = (n) => `${Number(n || 0).toLocaleString('ru-RU')} сом`;

// Даты YYYY-MM-DD без сдвигов часового пояса
export function toDate(iso) { const [y, m, d] = iso.slice(0, 10).split('-').map(Number); return new Date(y, m - 1, d); }
export function toIso(d) { const p = (n) => String(n).padStart(2, '0'); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`; }
export function addDays(iso, n) { const d = toDate(iso); d.setDate(d.getDate() + n); return toIso(d); }
export function diffDays(a, b) { return Math.round((toDate(b) - toDate(a)) / 864e5); }
export function fmtDay(iso) { const d = toDate(iso); return `${d.getDate()} ${MONTHS[d.getMonth()]}`; }
export function fmtDayShort(iso) { const d = toDate(iso); return `${d.getDate()} ${MONTHS[d.getMonth()].slice(0, 3)}`; }
// Время с сервера приходит с поясом Бишкека (+06:00): берём часы и минуты из строки как есть.
export function hhmm(isoDt) { return isoDt ? isoDt.slice(11, 16) : ''; }
export function dayOf(isoDt) { return isoDt ? isoDt.slice(0, 10) : ''; }
export function plural(n, one, few, many) {
  const m10 = n % 10, m100 = n % 100;
  const w = m10 === 1 && m100 !== 11 ? one : (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14) ? few : many);
  return `${n} ${w}`;
}

export const STATUS_TAG = {
  PENDING: 'amber', CONFIRMED: 'green', CHECKED_IN: 'blue', COMPLETED: '', REJECTED: 'red', EXPIRED: '',
  CANCELLED: 'red', NO_SHOW: 'red', DRAFT: '',
};
export const PAY_RU = { UNPAID: 'Не оплачено', PARTIALLY_PAID: 'Оплачено частично', PAID: 'Оплачено', REFUNDED: 'Возвращено' };
export const PAY_TAG = { UNPAID: 'amber', PARTIALLY_PAID: 'blue', PAID: 'green', REFUNDED: '' };
export const DEP_RU = { NONE: 'Без залога', DUE: 'Залог не внесён', HELD: 'Залог внесён, вернётся при выезде', RETURNED: 'Залог возвращён' };
export const SOURCE_RU = { lalafo: 'lalafo', phone: 'Звонок', whatsapp: 'WhatsApp', other: 'Другая площадка', walk_in: 'Пришёл сам' };

export function statusTag(b) { return `<span class="tag ${STATUS_TAG[b.status] || ''}">${esc(b.status_label)}</span>`; }
export function payTag(status) { return `<span class="tag ${PAY_TAG[status] || ''}">${esc(PAY_RU[status] || status)}</span>`; }

export function stars(rating) {
  if (!rating) return '<span class="muted">Нет отзывов</span>';
  return `<span class="stars" aria-label="Рейтинг ${rating} из 5">★</span> ${String(rating).replace('.', ',')}`;
}

export function priceLines(q, { showTotal = true } = {}) {
  const rows = q.lines.map((l) => `<tr class="${l.kind === 'discount' ? 'disc' : ''}"><td>${esc(l.label)}</td><td>${l.amount < 0 ? '−' : ''}${money(Math.abs(l.amount))}</td></tr>`).join('');
  const dep = q.deposit ? `<tr class="dep"><td>Возвратный залог <span class="muted small">(вернётся при выезде)</span></td><td>${money(q.deposit)}</td></tr>` : '';
  const total = showTotal ? `<tr class="total"><td>Всего к оплате</td><td>${money(q.total + (q.deposit || 0))}</td></tr>` : '';
  const sub = `<tr><td><b>Стоимость проживания</b></td><td><b>${money(q.total)}</b></td></tr>`;
  return `<table class="lines">${rows}${sub}${dep}${total}</table>`;
}

export function toast(text, link) {
  const el = document.createElement('div');
  el.className = 'toast';
  el.innerHTML = esc(text) + (link ? ` <a href="${esc(link)}">Открыть</a>` : '');
  $('#toasts').append(el);
  setTimeout(() => el.remove(), 6000);
}

// Мягкое сообщение «в демо этого нет»: появляется и исчезает само, не чаще раза в 4 секунды.
let lastDemo = 0;
export function demoNotice(text = 'Демо-версия: эта функция пока недоступна') {
  if (Date.now() - lastDemo < 4000) return;
  lastDemo = Date.now();
  const el = document.createElement('div');
  el.className = 'toast demo';
  el.textContent = text;
  $('#toasts').append(el);
  setTimeout(() => el.remove(), 4500);
}

export function errorBox(err) {
  return `<div class="alert err" role="alert">${esc(err.message || err)}</div>`;
}

export function stateView(title, text = '', action = '') {
  return `<div class="state"><h2>${esc(title)}</h2><p>${esc(text)}</p>${action}</div>`;
}

export function modal(html, { onOpen } = {}) {
  const root = $('#modal-root');
  root.innerHTML = `<div class="sheet" role="dialog" aria-modal="true"><div class="sheet-in">${html}</div></div>`;
  const sheet = root.firstElementChild;
  const close = () => { root.innerHTML = ''; document.removeEventListener('keydown', onKey); };
  const onKey = (e) => { if (e.key === 'Escape') close(); };
  document.addEventListener('keydown', onKey);
  sheet.addEventListener('click', (e) => { if (e.target === sheet || e.target.closest('[data-close]')) close(); });
  const first = sheet.querySelector('input, select, textarea, button');
  if (first) first.focus();
  if (onOpen) onOpen(sheet, close);
  return close;
}

// Кнопка блокируется на время запроса: защита от двойной отправки.
export async function busy(button, fn) {
  if (button.disabled) return;
  const text = button.textContent;
  button.disabled = true;
  button.textContent = 'Подождите…';
  try { return await fn(); } finally { button.disabled = false; button.textContent = text; }
}

export const icons = {
  heart: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#1d2430" stroke-width="2"><path d="M12 21s-7-4.5-9.5-9A5.5 5.5 0 0 1 12 6a5.5 5.5 0 0 1 9.5 6c-2.5 4.5-9.5 9-9.5 9z"/></svg>',
  search: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
  chat: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/></svg>',
  cal: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg>',
  home: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/></svg>',
  user: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/></svg>',
  bell: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 8a6 6 0 1 1 12 0c0 7 3 8 3 8H3s3-1 3-8M10 20a2 2 0 0 0 4 0"/></svg>',
};

// Предпочтения интерфейса (не данные): последний поиск, недавно просмотренные, черновик брони.
export const prefs = {
  get(key, fallback) { try { return JSON.parse(localStorage.getItem(`lala.${key}`)) ?? fallback; } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem(`lala.${key}`, JSON.stringify(value)); } catch { /* приватный режим */ } },
};

// Безопасная сделка: где сейчас деньги гостя. Одинаково у гостя и у хозяина.
export function safeDealHtml(b, side) {
  const p = b.payout || { state: 'NONE' };
  if (p.state === 'NONE' && !['PENDING', 'CONFIRMED'].includes(b.status)) return '';
  const when = (iso) => (iso ? `${fmtDay(dayOf(iso))}, ${hhmm(iso)}` : '');
  const step = (n, title, on, done) => `<li class="${done ? 'done' : on ? 'on' : ''}"><i>${done ? '✓' : n}</i><span>${title}</span></li>`;
  const st = p.state;
  const paid = ['HELD', 'FROZEN', 'RELEASED'].includes(st);
  const steps = `<ol class="deal-steps">${step(1, 'Гость оплатил в брони', !paid, paid)}${step(2, 'Деньги у lalafo', st === 'HELD' || st === 'FROZEN', st === 'RELEASED')}${step(3, 'Заезд и 24 часа на проверку', st === 'HELD' && b.status === 'CHECKED_IN', st === 'RELEASED')}${step(4, 'Деньги у хозяина', false, st === 'RELEASED')}</ol>`;
  const text = {
    NONE: side === 'guest' ? 'Платите только кнопкой «Оплатить» в этой брони — она появится, когда хозяин пришлёт запрос на оплату. Деньги будут у lalafo, а хозяин получит их после вашего заезда.' : 'Гость заплатит через lalafo — деньги придут вам после его заезда.',
    HELD: side === 'guest' ? `Деньги (${money(p.amount)}) у lalafo, хозяин их ещё не получил. Если жильё не такое, как обещано, или вас не пустили — сообщите до ${when(p.until)}, и мы вернём деньги.` : `${money(p.amount)} у lalafo. Придут вам ${when(p.until)}, если гость не сообщит о проблеме, — или раньше, когда гость подтвердит заселение.`,
    FROZEN: `Гость сообщил о проблеме: «${esc(b.dispute || '')}». ${money(p.amount)} остаются у lalafo, пока поддержка не разберётся.`,
    RELEASED: side === 'guest' ? `Сделка завершена: ${money(p.amount)} переведены хозяину.` : `${money(p.amount)} переведены вам.`,
    REFUNDED: 'Деньги вернулись гостю.',
    DIRECT: 'Оплачено хозяину напрямую (наличные) — безопасная сделка на эти деньги не распространяется.',
  }[st] || '';
  const btns = side === 'guest' && (p.can_release || b.can_dispute)
    ? `<div class="row" style="margin-top:10px">${p.can_release ? '<button class="btn" id="release">Всё в порядке — перевести хозяину</button>' : ''}${b.can_dispute ? `<button class="btn ghost" id="dispute">${b.status === 'NO_SHOW' ? 'Оспорить отметку' : 'Проблема с жильём'}</button>` : ''}</div>` : '';
  return `<div class="deal ${st === 'FROZEN' ? 'frozen' : ''}"><div class="deal-head"><b>🛡 Безопасная сделка lalafo</b><span class="tag ${st === 'RELEASED' ? 'green' : st === 'FROZEN' ? 'red' : ''}">${{ NONE: 'ждём оплату', HELD: 'деньги у lalafo', FROZEN: 'спор', RELEASED: 'у хозяина', REFUNDED: 'возврат', DIRECT: 'напрямую' }[st]}</span></div>${st === 'DIRECT' || st === 'REFUNDED' ? '' : steps}<p class="small" style="margin:8px 0 0">${text}</p>${btns}</div>`;
}
