// Симуляция интеграции: так раздел «Посуточная аренда» мог бы выглядеть на главной маркетплейса.
// Это не копия сайта lalafo: свои вёрстка и иллюстрации, работает только раздел аренды.
import { api } from '../api.js';
import { $, demoNotice, esc } from '../ui.js';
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
        <div class="row" style="margin-top:14px"><a class="btn big" href="#/rent">Снять жильё</a><a class="btn ghost big" href="#/host">Сдать своё жильё</a></div>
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
