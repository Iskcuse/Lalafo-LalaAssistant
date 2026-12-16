// Пульт демо-стенда (#/admin): состояние, «Освободить даты», «Полный сброс».
// Код пульта хранится только в памяти вкладки (sessionStorage) и уходит на сервер заголовком.
import { api } from '../api.js';
import { $, busy, esc, modal, plural, toast } from '../ui.js';
import { session } from '../session.js';

const KEY = 'lala-admin-code';
const getCode = () => sessionStorage.getItem(KEY) || '';
const call = (method, url) => api.raw(method, url, method === 'GET' ? undefined : {}, { 'X-Admin-Token': getCode() });
const when = (iso) => (iso ? new Date(iso).toLocaleString('ru-RU', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' }) : '—');

export async function render(main) {
  if (!getCode()) return renderLogin(main);
  let st;
  try { st = await call('GET', '/api/admin/status'); } catch (err) {
    if (err.status === 403 || err.status === 404) sessionStorage.removeItem(KEY);
    return renderLogin(main, err.message);
  }
  main.innerHTML = `<div style="max-width:720px;margin:0 auto" class="stack">
    <div class="row between"><h1 style="margin:0">Пульт демо-стенда</h1><button class="btn ghost small" id="out">Выйти из пульта</button></div>
    <p class="small muted">Видят только те, у кого есть код. Демо-данные созданы: <b>${when(st.seeded_at)}</b>${st.auto_reset_on_start ? ' · автосброс при каждом запуске включён' : ''}. Lala AI: <b>${esc(st.assistant_mode || '')}</b>.</p>
    <div class="tiles">
      <div class="tile"><h3>Посетители</h3><div class="n">${st.visitors}</div><div class="small muted">«Новый гость» в один клик${st.registered ? ` · ещё ${st.registered} зарегистрировались сами` : ''}</div></div>
      <div class="tile"><h3>Брони посетителей</h3><div class="n">${st.visitor_bookings_active}</div><div class="small muted">активные, созданные после сброса${st.visitor_blocks ? ` · ${plural(st.visitor_blocks, 'закрытие', 'закрытия', 'закрытий')} дат` : ''}</div></div>
      <div class="tile"><h3>Все активные брони</h3><div class="n">${st.bookings_active}</div><div class="small muted">Самая дальняя: ${when(st.latest_booking)}</div></div>
    </div>
    <div class="card stack">
      <h2 style="margin:0">Освободить даты</h2>
      <p class="small" style="margin:0">Отменяет брони и закрытия дат, которые сделали посетители. Демо-брони, отзывы и чаты остаются. Удобно в перерывах между показами.</p>
      <button class="btn" id="free">Освободить даты</button>
    </div>
    <div class="card stack">
      <h2 style="margin:0">Полный сброс</h2>
      <p class="small" style="margin:0">Стирает всё: посетителей, их брони, чаты. Демо создаётся заново с датами от сегодняшнего дня. Все, кто сейчас в демо, выйдут из аккаунтов. Делайте за 5–10 минут до выступления.</p>
      <button class="btn danger" id="reset">Полный сброс демо</button>
    </div>
    <div class="card stack">
      <h2 style="margin:0">Lala AI: что не понял</h2>
      <p class="small" style="margin:0">Вопросы посетителей, которые модель не поняла или поняла неуверенно. Это материал для дообучения: подпишите, что человек хотел, добавьте фразу в <code>backend/app/ml/dataset.py</code> и запустите <code>python -m app.ml.train</code>.</p>
      <div id="unk" class="small muted">Загрузка…</div>
    </div>
    <button class="btn ghost small" id="reload" style="justify-self:start">Обновить цифры</button>
  </div>`;
  call('GET', '/api/admin/unknown-questions').then((r) => {
    $('#unk').innerHTML = r.items.length ? `<table class="lines"><tr><th style="text-align:left">Вопрос</th><th style="text-align:left">Модель подумала</th></tr>${r.items.map((x) => `<tr><td>${esc(x.text)}</td><td>${esc(x.guess)}</td></tr>`).join('')}</table>` : 'Пока всё понятно — непонятых вопросов нет.';
  }).catch(() => { $('#unk').textContent = ''; });
  $('#out').onclick = () => { sessionStorage.removeItem(KEY); render(main); };
  $('#reload').onclick = () => render(main);
  $('#free').onclick = () => busy($('#free'), async () => {
    try { const r = await call('POST', '/api/admin/free-dates'); toast(`Освобождено: ${plural(r.bookings, 'бронь', 'брони', 'броней')}, ${plural(r.blocks, 'закрытие', 'закрытия', 'закрытий')}`); render(main); } catch (err) { toast(err.message); }
  });
  $('#reset').onclick = () => modal(`<h2>Полный сброс демо?</h2><p>Все данные посетителей будут удалены, демо создастся заново. Это нельзя отменить.</p>
    <div class="row"><button class="btn danger" id="yes">Да, сбросить</button><button class="btn ghost" data-close>Назад</button></div>`,
  { onOpen: (sh, close) => { $('#yes', sh).onclick = () => busy($('#yes', sh), async () => {
    try { await call('POST', '/api/admin/reset'); close(); await session.load(); toast('Демо создано заново'); render(main); } catch (err) { toast(err.message); }
  }); } });
}

function renderLogin(main, error = '') {
  main.innerHTML = `<form id="af" class="card stack" style="max-width:420px;margin:24px auto">
    <h1 style="margin:0">Пульт демо-стенда</h1>
    <p class="small muted" style="margin:0">Введите код пульта (ADMIN_TOKEN из настроек сервера на Render).</p>
    <label class="field">Код<input name="code" type="password" required autocomplete="off"></label>
    ${error ? `<div class="alert err">${esc(error)}</div>` : ''}
    <button class="btn wide">Открыть пульт</button></form>`;
  $('#af').onsubmit = (e) => { e.preventDefault(); sessionStorage.setItem(KEY, new FormData(e.target).get('code').trim()); render(main); };
}
