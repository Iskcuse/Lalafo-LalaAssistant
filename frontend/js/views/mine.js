// «Мои бронирования» и «Избранное».
import { api } from '../api.js';
import { $, $$, dayOf, esc, fmtDay, hhmm, money, payTag, statusTag, stateView } from '../ui.js';
import { session } from '../session.js';
import { bindFavorites, cardHtml } from './search.js';

const GROUPS = [
  ['pending', 'Заявки', (b) => b.status === 'PENDING'],
  ['upcoming', 'Предстоящие', (b) => b.status === 'CONFIRMED'],
  ['active', 'Сейчас', (b) => b.status === 'CHECKED_IN'],
  ['done', 'Завершённые', (b) => b.status === 'COMPLETED'],
  ['cancelled', 'Отменённые', (b) => ['CANCELLED', 'REJECTED', 'EXPIRED', 'NO_SHOW'].includes(b.status)],
];

export function bookingRow(b, href) {
  return `<a class="card bcard" href="${href}"><img src="${esc(b.property.photo)}" alt="">
    <div><b>${esc(b.property.name)}</b><div class="small muted">${fmtDay(dayOf(b.start))}, ${hhmm(b.start)} → ${fmtDay(dayOf(b.end))}, ${hhmm(b.end)}</div>
    <div class="row small" style="margin-top:4px">${statusTag(b)} ${payTag(b.payment_status)} <span class="muted">${esc(b.code)}</span></div></div>
    <div style="text-align:right"><b>${money(b.total)}</b>${b.status === 'PENDING' ? `<div class="small muted">ответ до ${hhmm(b.expires_at)}</div>` : ''}${b.can_review ? '<div class="small" style="color:var(--green-d)">Оставьте отзыв</div>' : ''}</div></a>`;
}

export async function renderBookings(main) {
  if (!session.require()) return;
  const items = await api.get('/api/me/bookings');
  const tab = new URLSearchParams(location.hash.split('?')[1] || '').get('tab') || (items.some(GROUPS[0][2]) ? 'pending' : 'upcoming');
  const soon = items.filter((b) => b.status === 'CONFIRMED' && (new Date(b.start) - Date.now()) < 2 * 864e5 && new Date(b.start) > Date.now());
  main.innerHTML = `<h1>Мои бронирования</h1>
    ${soon.map((b) => `<div class="alert info" style="margin-bottom:10px">Скоро заезд: <b>${esc(b.property.name)}</b>, ${fmtDay(dayOf(b.start))} в ${hhmm(b.start)}. <a href="#/booking/${b.id}">Инструкция и адрес</a></div>`).join('')}
    <div class="tabs" role="tablist">${GROUPS.map(([k, label, f]) => `<a role="tab" href="#/me/bookings?tab=${k}" class="${k === tab ? 'on' : ''}">${label} ${items.filter(f).length || ''}</a>`).join('')}</div>
    <div class="blist" id="list"></div>`;
  const group = GROUPS.find((g) => g[0] === tab) || GROUPS[1];
  const list = items.filter(group[2]);
  $('#list').innerHTML = list.length ? list.map((b) => bookingRow(b, `#/booking/${b.id}`)).join('')
    : stateView(items.length ? 'Здесь пусто' : 'Вы ещё ничего не бронировали', items.length ? '' : 'Найдите жильё и выберите даты — бронь появится здесь.', '<a class="btn" href="#/rent">Найти жильё</a>');
}

export async function renderFavorites(main) {
  if (!session.require()) return;
  const draw = async () => {
    const items = await api.get('/api/me/favorites');
    main.innerHTML = `<h1>Избранное</h1><div class="results" id="favs">${items.length ? items.map((x) => cardHtml(x)).join('') : ''}</div>`;
    if (!items.length) main.insertAdjacentHTML('beforeend', stateView('В избранном пока пусто', 'Нажмите на сердечко в объявлении, чтобы сохранить его.', '<a class="btn" href="#/rent">Найти жильё</a>'));
    bindFavorites($('#favs'), draw);
  };
  await draw();
  void $$;
}
