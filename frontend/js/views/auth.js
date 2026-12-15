// Вход и регистрация. В демо-режиме — вход в один клик за гостя или хозяина.
import { api } from '../api.js';
import { $, $$, busy, esc } from '../ui.js';
import { session } from '../session.js';

export async function render(main) {
  const next = decodeURIComponent(new URLSearchParams(location.hash.split('?')[1] || '').get('next') || '#/');
  const demo = await api.get('/api/auth/demo-accounts').catch(() => []);
  main.innerHTML = `<div style="max-width:420px;margin:24px auto" class="stack">
    <h1>Вход</h1>
    ${demo.length ? `<div class="card stack" style="border-color:var(--green)"><b>Попробовать как гость</b><div class="small muted">Для вас создастся свой гостевой аккаунт: ваши брони не смешаются с бронями других посетителей.</div>
      <button class="btn wide" id="newguest">Войти как новый гость</button></div>` : ''}
    ${demo.length ? `<div class="card stack"><b>Демо-аккаунты для показа</b><div class="small muted">Общие для всех. Хозяин видит заявки всех гостей. Пароль: <code>demo12345</code></div>
      ${demo.map((d) => `<button class="btn ghost wide" data-demo="${esc(d.email)}">Войти как ${esc(d.role.toLowerCase())}: ${esc(d.name)}</button>`).join('')}</div>` : ''}
    <form class="card stack" id="login"><label class="field">Почта<input name="email" type="email" required autocomplete="email"></label>
      <label class="field">Пароль<input name="password" type="password" required autocomplete="current-password"></label>
      <div id="lerr"></div><button class="btn wide">Войти</button></form>
    <details class="card"><summary style="cursor:pointer;font-weight:600">Нет аккаунта? Регистрация</summary>
      <form class="stack" id="reg" style="margin-top:12px"><label class="field">Имя<input name="name" required minlength="2" autocomplete="name"></label>
      <label class="field">Телефон<input name="phone" type="tel" required placeholder="+996 555 123 456" autocomplete="tel"></label>
      <label class="field">Почта<input name="email" type="email" required autocomplete="email"></label>
      <label class="field">Пароль, не меньше 8 символов<input name="password" type="password" minlength="8" required autocomplete="new-password"></label>
      <div id="rerr"></div><button class="btn wide">Создать аккаунт</button></form></details></div>`;

  const done = async () => { await session.load(); location.hash = next.startsWith('#/login') ? '#/' : next; };
  const login = async (email, password, errBox, btn) => busy(btn, async () => {
    try { await api.post('/api/auth/login', { email, password }); await done(); } catch (err) { $(errBox).innerHTML = `<div class="alert err">${esc(err.message)}</div>`; }
  });
  const ng = $('#newguest');
  if (ng) ng.onclick = () => busy(ng, async () => { try { await api.post('/api/auth/demo-guest'); await done(); } catch (err) { $('#lerr').innerHTML = `<div class="alert err">${esc(err.message)}</div>`; } });
  $$('[data-demo]').forEach((b) => { b.onclick = () => login(b.dataset.demo, 'demo12345', '#lerr', b); });
  $('#login').onsubmit = (e) => { e.preventDefault(); const f = new FormData(e.target); login(f.get('email'), f.get('password'), '#lerr', e.submitter); };
  $('#reg').onsubmit = (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    busy(e.submitter, async () => {
      try { await api.post('/api/auth/register', f); await done(); } catch (err) {
        const fields = err.data.fields ? ` (${Object.keys(err.data.fields).join(', ')})` : '';
        $('#rerr').innerHTML = `<div class="alert err">${esc(err.message + fields)}</div>`;
      }
    });
  };
}
