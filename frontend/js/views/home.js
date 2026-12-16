// Симуляция интеграции: так раздел «Посуточная аренда» мог бы выглядеть на главной маркетплейса.
// Это не копия сайта lalafo: свои вёрстка и иллюстрации, работает только раздел аренды.
import { api } from '../api.js';
import { session } from '../session.js';
import { $, busy, demoNotice, esc, toast } from '../ui.js';
import { cardHtml, bindFavorites } from './search.js';

const CATEGORIES = [
  ['🚗', 'Транспорт'], ['🏢', 'Недвижимость'], ['🛠', 'Услуги'], ['🧱', 'Ремонт и строительство'],
  ['🪴', 'Дом и сад'], ['📱', 'Техника и электроника'], ['💼', 'Работа'], ['🏭', 'Оборудование для бизнеса'],
  ['🏖', 'Отдых на Иссык-Куле', '#/rent?q=Иссык'], ['⚽', 'Спорт и хобби'], ['🐾', 'Животные'], ['👕', 'Личные вещи'],
  ['🧸', 'Детский мир'], ['💊', 'Медтовары'],
];

export async function render(main) {
  main.innerHTML = `
    <div class="sim-note"><b>Прототип для хакатона lalafo. Неофициальный сервис.</b><span>Демо интеграции: раздел «Посуточная аренда» внутри маркетплейса. Работает только он — остальные категории для наглядности.</span></div>
    <section class="hero-rent">
      <div>
        <span class="tag green">Новое на lalafo</span>
        <h1>Посуточная аренда — без звонков и переписки</h1>
        <p>Свободные даты и точная цена прямо в объявлении. Бронь за минуту, оплата с защитой, помощник Lala AI на связи.</p>
        <div class="row" style="margin-top:14px"><a class="btn big" href="#/rent">Снять жильё</a><a class="btn ghost big" href="#/post">Сдать своё жильё</a></div>
      </div>
      <ul class="hero-points"><li><b>13 из 15</b> гостей в нашем опросе хотят видеть календарь с ценой в объявлении</li><li>Одна ночь не продаётся дважды</li><li>Хозяин отменил — деньги вернутся полностью</li></ul>
    </section>
    <h2 class="sec-h">Категории</h2>
    <div class="cats">
      <a class="cat featured" href="#/rent"><span class="ico">🔑</span><span>Посуточная аренда</span><span class="tag green">новое</span></a>
      ${CATEGORIES.map(([i, n, href]) => `<a class="cat" href="${href || '#'}" ${href ? '' : 'data-soon'}><span class="ico">${i}</span><span>${esc(n)}</span></a>`).join('')}
    </div>
    <div class="row between" style="margin-top:26px"><h2 class="sec-h" style="margin:0">Посуточно в Бишкеке и на Иссык-Куле</h2><a href="#/rent">Все объявления →</a></div>
    <div class="results grid4" id="home-results">${'<div class="skeleton" style="aspect-ratio:4/3"></div>'.repeat(4)}</div>`;
  main.querySelectorAll('[data-soon]').forEach((a) => { a.onclick = (e) => { e.preventDefault(); demoNotice('Демо-версия: работает раздел «Посуточная аренда»'); }; });
  try {
    const data = await api.get('/api/listings');
    $('#home-results').innerHTML = data.items.slice(0, 4).map((x) => cardHtml(x)).join('');
    bindFavorites($('#home-results'));
  } catch { $('#home-results').innerHTML = ''; }
}

// «+ Сдать жильё»: как хозяин подключает посуточную аренду. Публикации объявлений в демо нет — честно говорим об этом.
export async function renderPost(main) {
  // «Сдать жильё»: настоящая форма — объявление сразу появляется в поиске, а вы становитесь хозяином со своим кабинетом.
  main.innerHTML = `<div class="post-page">
    <div class="crumbs"><a href="#/">Главная</a> › Сдать жильё</div>
    <h1>Сдать жильё посуточно</h1>
    <p class="muted">Заполните главное — объявление сразу появится в поиске с календарём и точной ценой. Заявки подтверждаете сами, деньги гостя держит lalafo до заезда.</p>
    ${session.user ? `<form id="post-form" class="card stack post-form">
      <label class="field">Название<input name="name" required minlength="3" maxlength="120" placeholder="Например: Светлая квартира у парка Панфилова"></label>
      <div class="grid3">
        <label class="field">Тип<select name="kind"><option value="apartment">Квартира</option><option value="studio">Студия</option><option value="house">Дом</option></select></label>
        <label class="field">Комнат<input name="rooms" type="number" min="1" max="10" value="1" required></label>
        <label class="field">Гостей до<input name="capacity" type="number" min="1" max="20" value="2" required></label>
      </div>
      <div class="grid3">
        <label class="field">Город<select name="city"><option>Бишкек</option><option>Ош</option><option>Чолпон-Ата</option><option>Каракол</option></select></label>
        <label class="field">Район<input name="district" required minlength="2" maxlength="60" placeholder="Центр"></label>
        <label class="field">Адрес<input name="address" required minlength="3" maxlength="160" placeholder="ул. Токтогула, 100"></label>
      </div>
      <div class="grid3">
        <label class="field">Цена за ночь, сом<input name="price_daily" type="number" min="300" max="200000" value="2500" required></label>
        <label class="field">Цена пт и сб, сом<input name="price_weekend" type="number" min="0" max="200000" placeholder="как обычно"></label>
        <label class="field">Залог, сом<input name="deposit" type="number" min="0" max="100000" placeholder="0"></label>
      </div>
      <div class="grid3">
        <label class="field">Заезд с<input name="checkin_time" type="time" value="14:00" required></label>
        <label class="field">Выезд до<input name="checkout_time" type="time" value="12:00" required></label>
      </div>
      <label class="field">Описание<textarea name="description" maxlength="2000" placeholder="Что рядом, что есть в квартире"></textarea></label>
      <label class="field">Правила<input name="rules" maxlength="1000" placeholder="Не курить. Тишина после 23:00"></label>
      <p class="small muted" style="margin:0">Фото в демо — примеры по типу жилья. Загрузка своих фото — как в обычной подаче объявления lalafo.</p>
      <div id="post-err"></div>
      <div class="row"><button class="btn" id="post-btn">Опубликовать</button><a class="btn ghost" href="#/host/properties">Мои объекты</a></div>
    </form>` : `<div class="alert info">Чтобы сдать жильё, войдите — можно новым демо-аккаунтом в один клик.</div>
      <div class="row"><a class="btn" href="#/login?next=%23%2Fpost">Войти</a></div>`}
  </div>`;
  const form = $('#post-form');
  if (!form) return;
  form.onsubmit = (e) => {
    e.preventDefault();
    busy($('#post-btn'), async () => {
      const d = Object.fromEntries(new FormData(form));
      for (const k of ['rooms', 'capacity', 'price_daily', 'price_weekend', 'deposit']) d[k] = Number(d[k] || 0);
      try {
        const p = await api.post('/api/host/properties', d);
        toast('Объявление опубликовано — оно уже в поиске');
        location.hash = `#/host/properties/${p.id}`;
      } catch (err) { $('#post-err').innerHTML = `<div class="alert err">${esc(err.message)}</div>`; }
    });
  };
}
