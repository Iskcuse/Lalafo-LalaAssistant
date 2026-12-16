// Поиск жилья: компактные фильтры, карточки с фото, точная цена при выбранных датах.
import { api, qs } from '../api.js';
import { $, $$, addDays, diffDays, esc, fmtDayShort, icons, money, plural, prefs, stars, stateView, toast } from '../ui.js';
import { session } from '../session.js';

const AMENITIES = { wifi: 'Wi-Fi', parking: 'Парковка', washer: 'Стиралка', kitchen: 'Кухня', ac: 'Кондиционер', workspace: 'Рабочее место', kids: 'Можно с детьми', sauna: 'Баня' };
const FORMATS = { daily: 'Посуточно', hourly: 'Почасово', overnight: 'На ночь', day: 'Днём' };

function readParams() {
  const raw = location.hash.split('?')[1];
  const p = Object.fromEntries(new URLSearchParams(raw || ''));
  if (p.reset) { prefs.set('search', {}); return {}; }
  if (!raw) Object.assign(p, prefs.get('search', {}), { q: '' });  // вернулись в раздел — восстановить фильтры
  return p;
}

export function cardHtml(item, { nights } = {}) {
  const photos = item.photos.length ? item.photos : ['/assets/img/p1-1.svg'];
  const q = item.quote;
  const priceLine = q
    ? `${money(q.total)} <span class="small muted" style="font-weight:400">за ${item.formats.length && q.format === 'daily' ? plural(nights || q.units, 'ночь', 'ночи', 'ночей') : 'выбранное время'}${q.deposit ? ` + залог ${money(q.deposit)}` : ''}</span>`
    : `${money(item.price_daily)} <span class="small muted" style="font-weight:400">за сутки</span>`;
  const av = item.available === false ? '<span class="tag red badge-av">Занято на эти даты</span>'
    : item.available ? '<span class="tag green badge-av">Свободно</span>' : '';
  return `<a class="lcard" href="#/l/${item.id}" data-id="${item.id}">
    <div class="ph">
      <div class="strip">${photos.map((src, i) => `<img src="${esc(src)}" alt="${esc(item.name)}, фото ${i + 1}" loading="lazy">`).join('')}</div>
      ${photos.length > 1 ? `<span class="ph-count">1/${photos.length}</span>` : ''}
      ${av}
      <button class="icon-btn fav ${item.favorite ? 'on' : ''}" data-fav="${item.id}" aria-label="${item.favorite ? 'Убрать из избранного' : 'В избранное'}">${icons.heart}</button>
    </div>
    <div class="lc-body">
    <div class="price">${priceLine}</div>
    <div class="title">${esc(item.title)}</div>
    <div class="ctags"><span class="tag">${item.formats.some((f) => f.code === 'daily') ? 'Квартиры посуточно' : 'Почасово'}</span></div>
    <div class="meta">${esc(item.district)}, ${esc(item.city)} · ${stars(item.rating)}${item.reviews ? ` <span class="muted">(${item.reviews})</span>` : ''}</div>
    <div class="meta">${plural(item.rooms, 'комната', 'комнаты', 'комнат')} · до ${plural(item.capacity, 'гостя', 'гостей', 'гостей')}${item.area_m2 ? ` · ${item.area_m2} м²` : ''}${item.booking_enabled === false ? ' · <span class="tag" title="Хозяин временно выключил онлайн-бронь. Можно написать ему в чат">только через чат</span>' : (item.instant ? ' · <b style="color:var(--green-d)">мгновенная бронь</b>' : '')}</div>
    <div class="lc-foot"><span class="lc-online">⚡ Бронь онлайн</span><span class="lc-cta">Выбрать даты</span></div>
    </div>
  </a>`;
}

export function bindFavorites(root, onChange) {
  // Счётчик фото «2/3» при листании карусели в карточке
  root.addEventListener('scroll', (e) => {
    const strip = e.target.closest && e.target.closest('.strip');
    if (!strip) return;
    const n = strip.children.length, i = Math.round(strip.scrollLeft / strip.clientWidth) + 1;
    const c = strip.parentElement.querySelector('.ph-count'); if (c) c.textContent = `${Math.min(i, n)}/${n}`;
  }, true);
  root.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-fav]');
    if (!btn) return;
    e.preventDefault();
    if (!session.require()) return;
    try {
      const r = await api.post(`/api/listings/${btn.dataset.fav}/favorite`);
      btn.classList.toggle('on', r.favorite);
      toast(r.favorite ? 'Добавлено в избранное' : 'Убрано из избранного');
      if (onChange) onChange();
    } catch (err) { toast(err.message); }
  });
}

export async function render(main) {
  const p = readParams();
  const today = new Date();
  const todayIso = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
  const amen = new Set((p.amenities || '').split(',').filter(Boolean));
  const fmt = p.format || 'daily';
  main.innerHTML = `
    <div class="crumbs"><a href="#/">Главная</a> › Недвижимость › Посуточная аренда</div>
    <div class="row between" style="align-items:flex-end"><h1 style="margin:4px 0 0">Посуточная аренда — Бишкек и Иссык-Куль</h1>
      <label class="small muted">Сортировать <select id="sort" aria-label="Сортировка"><option value="popular">Сначала популярные</option><option value="price">Сначала дешевле</option><option value="rating">По рейтингу</option></select></label></div>
    <div class="fmt-chips" role="tablist" aria-label="Формат аренды">${Object.entries(FORMATS).map(([k, v]) => `<button type="button" class="chip ${fmt === k ? 'on' : ''}" data-fmt="${k}">${v}</button>`).join('')}</div>
    <div class="search-layout">
      <form class="side-filters" id="filters">
        <input type="hidden" name="format" value="${esc(fmt)}">
        <div class="sf-head"><b>Фильтры</b><a href="#/rent?reset=1" class="small">Сбросить все</a></div>
        <label class="field">Местоположение<input name="q" value="${esc(p.q || '')}" placeholder="Район или название" list="districts"></label>
        <datalist id="districts"></datalist>
        <div class="grid2"><label class="field">Заезд<input type="date" name="check_in" min="${todayIso}" value="${esc(p.check_in || '')}"></label>
        <label class="field">Выезд<input type="date" name="check_out" min="${todayIso}" value="${esc(p.check_out || '')}"></label></div>
        <label class="field">Гостей<input type="number" name="guests" min="1" max="20" value="${esc(p.guests || 1)}"></label>
        <div class="field">Цена, сом<div class="grid2"><input type="number" name="price_min" min="0" step="100" value="${esc(p.price_min || '')}" placeholder="от"><input type="number" name="price_max" min="0" step="100" value="${esc(p.price_max || '')}" placeholder="до"></div></div>
        <label class="check"><input type="checkbox" name="available_only" ${p.available_only ? 'checked' : ''}>Только свободные на даты</label>
        <div class="field">Удобства<div class="amen-list">${Object.entries(AMENITIES).map(([k, v]) => `<label class="check"><input type="checkbox" data-amen="${k}" ${amen.has(k) ? 'checked' : ''}>${v}</label>`).join('')}</div></div>
        <button class="btn wide">Показать</button>
      </form>
      <div>
        <button type="button" class="btn ghost wide only-mobile" id="more-btn">Фильтры</button>
        <div id="recent"></div>
        <h2 id="count" class="count-h">Ищем…</h2>
        <div class="results grid3" id="results">${'<div class="skeleton" style="aspect-ratio:4/3"></div>'.repeat(3)}</div>
      </div>
    </div>`;
  const form = $('#filters');
  $('#sort').value = p.sort || 'popular';
  $('#more-btn').onclick = () => form.classList.toggle('open');
  $$('[data-fmt]').forEach((b) => { b.onclick = () => { form.format.value = b.dataset.fmt; submit(); }; });
  form.check_in.addEventListener('change', () => {
    if (form.check_in.value && (!form.check_out.value || form.check_out.value <= form.check_in.value)) form.check_out.value = addDays(form.check_in.value, 1);
    form.check_out.min = form.check_in.value ? addDays(form.check_in.value, 1) : todayIso;
  });
  const submit = () => {
    const data = Object.fromEntries(new FormData(form));
    data.available_only = form.available_only.checked ? 1 : '';
    data.amenities = $$('[data-amen]:checked').map((b) => b.dataset.amen).join(',');
    data.sort = $('#sort').value;
    if (data.format !== 'daily' && data.check_in) data.check_out = '';
    prefs.set('search', data);
    location.hash = `#/rent${qs(data)}`;
  };
  form.onsubmit = (e) => { e.preventDefault(); submit(); };
  $('#sort').onchange = submit;

  // Недавно просмотренные — только в этом браузере
  const recent = prefs.get('recent', []);
  if (recent.length) {
    $('#recent').innerHTML = `<div class="small muted" style="margin-top:14px">Недавно смотрели: ${recent.map((r) => `<a href="#/l/${r.id}">${esc(r.name)}</a>`).join(' · ')}</div>`;
  }

  const params = { q: '', district: '', format: p.format || 'daily', check_in: p.check_in, check_out: p.check_out, guests: p.guests, price_min: p.price_min, price_max: p.price_max, available_only: p.available_only, amenities: p.amenities, sort: p.sort };
  // поле «Где»: если совпало с районом — фильтр по району, иначе текстовый поиск
  let data;
  try {
    data = await api.get(`/api/listings${qs({ ...params, q: p.q })}`);
  } catch (err) {
    $('#results').innerHTML = stateView('Не удалось загрузить объявления', err.message, '<button class="btn ghost" onclick="location.reload()">Повторить</button>');
    $('#count').textContent = '';
    return;
  }
  $('#districts').innerHTML = data.districts.map((d) => `<option value="${esc(d)}">`).join('');
  const nights = p.check_in && p.check_out ? diffDays(p.check_in, p.check_out) : null;
  const label = p.check_in ? ` на ${fmtDayShort(p.check_in)}${p.check_out ? `–${fmtDayShort(p.check_out)}` : ''}` : '';
  $('#count').textContent = data.items.length ? `${plural(data.items.length, 'вариант', 'варианта', 'вариантов')}${label}` : 'Ничего не нашли';
  $('#results').innerHTML = data.items.length ? data.items.map((x) => cardHtml(x, { nights })).join('')
    : stateView('По этим условиям ничего нет', 'Попробуйте другие даты, район или уберите часть фильтров.', '<a class="btn ghost" href="#/rent?reset=1">Сбросить фильтры</a>');
  // Даты из поиска передаём на страницу объявления
  $$('.lcard').forEach((a) => { if (p.check_in) a.href += `?${new URLSearchParams({ check_in: p.check_in, check_out: p.check_out || '', guests: p.guests || 1, format: params.format })}`; });
  bindFavorites($('#results'));
}
