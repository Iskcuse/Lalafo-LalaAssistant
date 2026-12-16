// Точка входа: шапка, маршрутизация по хэшу, опрос уведомлений для синхронизации гостя и хозяина.
import { api } from './api.js';
import { $, demoNotice, esc, icons, toast } from './ui.js';
import { session } from './session.js';
import * as search from './views/search.js';
import * as home from './views/home.js';
import * as listing from './views/listing.js';
import * as checkout from './views/checkout.js';
import * as booking from './views/booking.js';
import * as mine from './views/mine.js';
import * as chat from './views/chat.js';
import * as auth from './views/auth.js';
import * as host from './views/host.js';
import * as admin from './views/admin.js';
import { mountAssistant, refreshAssistant } from './assistant.js';

const routes = [
  [/^#?\/?$/, home.render],
  [/^#\/(rent|search)/, search.render],
  [/^#\/l\/(\d+)/, listing.render],
  [/^#\/checkout\/(\d+)/, checkout.render],
  [/^#\/booking\/(\d+)/, booking.render],
  [/^#\/me\/bookings/, mine.renderBookings],
  [/^#\/favorites/, mine.renderFavorites],
  [/^#\/chat\/?(\d+)?/, chat.render],
  [/^#\/login/, auth.render],
  [/^#\/admin/, admin.render],
  [/^#\/post/, home.renderPost],
  [/^#\/host\/calendar/, host.renderCalendar],
  [/^#\/host\/bookings\/(\d+)/, host.renderBooking],
  [/^#\/host\/bookings/, host.renderBookings],
  [/^#\/host\/properties\/(\d+)/, host.renderProperty],
  [/^#\/host\/properties/, host.renderProperties],
  [/^#\/host\/reviews/, host.renderReviews],
  [/^#\/host\/money/, host.renderMoney],
  [/^#\/host/, host.renderOverview],
];

let current = { hash: null, cleanup: null };

let assistantUser;
export async function route({ silent = false } = {}) {
  const hash = location.hash || '#/';
  const uid = session.user ? session.user.id : null;
  if (assistantUser !== undefined && uid !== assistantUser) refreshAssistant();  // вошли или вышли
  assistantUser = uid;
  const main = $('#app');
  if (!silent) {
    if (current.hash && /^#\/(rent|search)/.test(current.hash) || current.hash === '#/') {
      sessionStorage.setItem(`scroll:${current.hash}`, String(window.scrollY));
    }
    main.innerHTML = '<div class="state">Загрузка…</div>';
  }
  if (current.cleanup) { current.cleanup(); current.cleanup = null; }
  for (const [re, view] of routes) {
    const m = hash.match(re);
    if (m) {
      current.hash = hash;
      try {
        current.cleanup = await view(main, ...m.slice(1)) || null;
      } catch (err) {
        if (err.status === 401) { location.hash = `#/login?next=${encodeURIComponent(hash)}`; return; }
        main.innerHTML = `<div class="state"><h2>Не удалось открыть страницу</h2><p>${esc(err.message)}</p><button class="btn ghost" onclick="location.reload()">Обновить</button></div>`;
      }
      if (!silent) {
        const saved = sessionStorage.getItem(`scroll:${hash}`);
        window.scrollTo(0, saved ? Number(saved) : 0);
      }
      renderNav();
      return;
    }
  }
  main.innerHTML = '<div class="state"><h2>Этого раздела в демо-версии пока нет</h2><p class="muted">Мы показываем основной сценарий: поиск, бронь, оплата, календарь хозяина.</p><a class="btn" href="#/">На главную</a></div>';
}

export function renderNav() {
  const user = session.user;
  const unread = session.unread;
  const bell = `<a class="navlink" href="#/me/bookings" title="Уведомления" id="bell">${icons.bell}${unread ? `<span class="badge">${unread}</span>` : ''}</a>`;
  $('#topnav').innerHTML = user ? `
    <a class="navlink icon-only" href="#/favorites" title="Избранное" aria-label="Избранное">${icons.heart.replace('#1d2430', 'currentColor')}</a>
    <div class="menu">
      <button class="navlink" id="notif-btn" aria-haspopup="true" aria-label="Уведомления">${icons.bell}${unread ? `<span class="badge">${unread}</span>` : ''}</button>
      <div class="menu-list" id="notif-list" hidden></div>
    </div>
    <div class="menu">
      <button class="navlink" id="user-btn" aria-haspopup="true">${esc(user.name.split(' ')[0])} ▾</button>
      <div class="menu-list" id="user-menu" hidden>
        <div class="small muted" style="padding:8px 12px">${esc(user.email)}</div>
        <a href="#/me/bookings">Мои бронирования</a><a href="#/favorites">Избранное</a><a href="#/chat">Чаты</a>
        <a href="#/host">Кабинет хозяина</a><button id="logout">Выйти</button>
      </div>
    </div>
    <a class="btn post-btn" href="#/post">+ Сдать жильё</a>` : '<a class="btn ghost" href="#/login">Войти</a><a class="btn post-btn" href="#/post">+ Сдать жильё</a>';
  // Главная навигация: всегда видна под шапкой, активный раздел подчёркнут.
  const hh = location.hash || '#/';
  const mode = (re) => (re.test(hh) ? 'on' : '');
  $('#modebar').innerHTML = `<div class="wrap modebar-in">
    <a href="#/" class="${mode(/^#?\/?$/)}">Все объявления</a>
    <a href="#/rent" class="${mode(/^#\/(rent|search|l\/|checkout)/)}">🔑 Снять жильё</a>
    <a href="#/me/bookings" class="${mode(/^#\/(me\/bookings|booking\/)/)}">📅 Мои брони</a>
    <a href="#/chat" class="${mode(/^#\/chat/)}">💬 Чаты${session.chatUnread ? ` <span class="badge-inline">${session.chatUnread}</span>` : ''}</a>
    <a href="#/favorites" class="${mode(/^#\/favorites/)}">♡ Избранное</a>
    <span class="grow"></span>
    <a href="#/host" class="host-link ${mode(/^#\/host/)}">🏠 Кабинет хозяина</a>
  </div>`;
  document.getElementById('app').classList.toggle('host-layout', /^#\/host/.test(hh));
  document.getElementById('app').classList.toggle('listing-layout', /^#\/l\//.test(hh));
  void bell;
  const h = location.hash;
  const on = (re) => (re.test(h) ? 'on' : '');
  $('#tabbar').innerHTML = `
    <a href="#/rent" class="${on(/^#?\/?$|^#\/(rent|search)|^#\/l\//)}">${icons.search}Снять</a>
    <a href="#/favorites" class="${on(/^#\/favorites/)}">${icons.heart.replace('#1d2430', 'currentColor')}Избранное</a>
    <a href="#/chat" class="${on(/^#\/chat/)}">${icons.chat}Чаты${session.chatUnread ? '<span class="badge" style="right:22%">' + session.chatUnread + '</span>' : ''}</a>
    <a href="#/me/bookings" class="${on(/^#\/me|^#\/booking/)}">${icons.cal}Брони</a>
    <a href="${user ? '#/host' : '#/login'}" class="${on(/^#\/host|^#\/login/)}">${icons.home}${user ? 'Аренда' : 'Войти'}</a>`;
  if (!user) return;
  $('#user-btn').onclick = () => { $('#user-menu').hidden = !$('#user-menu').hidden; $('#notif-list').hidden = true; };
  $('#notif-btn').onclick = async () => {
    const list = $('#notif-list');
    $('#user-menu').hidden = true;
    list.hidden = !list.hidden;
    if (list.hidden) return;
    const data = await api.get('/api/notifications');
    list.innerHTML = '<div class="notif-head">Уведомления</div>' + (data.items.length ? data.items.map((n) => `<a class="notif${n.read ? '' : ' unread'}" href="${esc(n.link || '#/')}">
      <span class="notif-ic">${NOTIF_IC[n.kind] || '🔔'}</span><span class="notif-txt">${esc(n.text)}<small>${n.created_at ? ago(n.created_at) : ''}</small></span></a>`).join('') : '<div class="small muted" style="padding:10px">Уведомлений пока нет</div>');
    await api.post('/api/notifications/read');
    session.unread = 0;
    session.chatUnread = 0;
  };
  $('#logout').onclick = async () => { await api.post('/api/auth/logout'); session.user = null; location.hash = '#/'; route(); };
}

document.addEventListener('click', (e) => {
  if (!e.target.closest('.menu')) for (const el of document.querySelectorAll('.menu-list')) el.hidden = true;
});

$('#topsearch').addEventListener('submit', (e) => {
  e.preventDefault();
  location.hash = `#/rent?q=${encodeURIComponent(($('#topsearch-q').value.trim() || $('#topsearch-city').value))}`;
});

// Синхронизация: раз в 10 секунд проверяем уведомления. Новое событие (подтверждение,
// новая заявка, оплата) — показываем и перерисовываем текущую страницу с сервера.
async function poll() {
  if (!session.user || document.hidden) return;
  try {
    const data = await api.get('/api/notifications');
    const fresh = data.items.filter((n) => n.id > session.lastNotif && !n.read);
    session.unread = data.unread;
    session.chatUnread = data.chat_unread || 0;
    if (session.lastNotif && fresh.length) {
      for (const n of fresh.slice(0, 2)) toast(n.text, n.link);
      const typing = document.activeElement && ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName);
      if (!typing && !document.querySelector('.sheet')) route({ silent: true });
    }
    session.lastNotif = Math.max(session.lastNotif, data.last_id);
    renderNav();
  } catch { /* сеть пропала — попробуем позже */ }
}

// Стоковое фото не загрузилось (нет сети до Pexels) — показываем иллюстрацию. Имя — после # в адресе фото.
document.addEventListener('error', (e) => {
  const img = e.target;
  if (!(img instanceof HTMLImageElement) || img.dataset.fallback) return;
  const name = (img.getAttribute('src') || '').split('#')[1];
  if (!name || !/^p\d-\d$/.test(name)) return;
  img.dataset.fallback = '1';
  img.src = `/assets/img/${name}.svg`;
}, true);

// Что-то пошло не так, чего мы не предусмотрели в демо: не пугаем ошибкой, а мягко сообщаем.
window.addEventListener('unhandledrejection', () => demoNotice());
window.addEventListener('error', (e) => { if (!(e.target instanceof HTMLElement)) demoNotice(); });
// Ссылки-заглушки (href="#") в демо ничего не делают — подсказываем.
document.addEventListener('click', (e) => {
  const a = e.target.closest && e.target.closest('a[href="#"]:not([data-ob])');
  if (a && !a.onclick) { e.preventDefault(); demoNotice(); }
});

// Значки уведомлений: по ним сразу видно, о чём сообщение, и строки не сливаются.
const NOTIF_IC = { new_request: '📩', confirmed: '✅', rejected: '❌', expired: '⌛', cancelled: '🚫', payment: '💳', paid: '💰',
  message: '💬', call_host: '🙋', review: '⭐', modification: '🔁', dispute: '⚠️', completed: '🏁', reminder: '⏰', payout: '💸', new_booking: '📅', no_show: '🚪' };
const ago = (iso) => {
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  if (m < 1) return 'только что';
  if (m < 60) return `${m} мин назад`;
  if (m < 1440) return `${Math.round(m / 60)} ч назад`;
  return new Date(iso).toLocaleDateString('ru-RU', { day: 'numeric', month: 'long' });
};
window.addEventListener('hashchange', () => { document.getElementById('modal-root').innerHTML = ''; route(); });
// Открыли чат — через полсекунды обновим цифру у «Чатов» (сервер уже отметил сообщения прочитанными).
window.addEventListener('hashchange', () => { if (/^#\/chat\/\d+/.test(location.hash)) setTimeout(poll, 600); });
(async () => {
  await session.load();
  if (session.user) {
    const data = await api.get('/api/notifications').catch(() => null);
    if (data) { session.lastNotif = data.last_id; session.unread = data.unread; session.chatUnread = data.chat_unread || 0; }
  }
  await route();
  setInterval(poll, 10000);
  mountAssistant();
})();
