// Оформление: короткая форма, цена с сервера, защита от двойной отправки и смены цены.
import { api } from '../api.js';
import { $, busy, esc, fmtDay, hhmm, dayOf, money, plural, prefs, priceLines } from '../ui.js';
import { session } from '../session.js';

export async function render(main, id) {
  if (!session.require()) return;
  const params = Object.fromEntries(new URLSearchParams(location.hash.split('?')[1] || ''));
  const stay = { format: params.format, date: params.date, guests: Number(params.guests || 1), early_checkin: !!params.early_checkin, late_checkout: !!params.late_checkout };
  if (params.nights) stay.nights = Number(params.nights);
  if (params.start_time) { stay.start_time = params.start_time; stay.hours = Number(params.hours); }

  const [listing, quote] = await Promise.all([api.get(`/api/listings/${id}`), api.post(`/api/listings/${id}/quote`, stay).catch((e) => ({ error: e }))]);
  if (quote.error || !quote.available) {
    main.innerHTML = `<div class="state"><h2>Эти даты больше недоступны</h2><p>${esc(quote.error ? quote.error.message : 'Пока вы выбирали, их заняли.')}</p><a class="btn" href="#/l/${id}">Выбрать другие даты</a></div>`;
    return;
  }
  const p = listing.property;
  const key = `checkout:${id}:${JSON.stringify(stay)}`;
  const saved = prefs.get(key, {});
  const requestKey = saved.requestKey || crypto.randomUUID();
  prefs.set(key, { ...saved, requestKey });
  const u = session.user;
  let expected = quote.total;

  main.innerHTML = `
    <div class="steps"><span>1. Даты</span>›<b>2. Данные и проверка</b>›<span>3. Ответ хозяина и оплата</span></div>
    <div class="listing" style="margin-top:0">
      <form id="form" class="stack" novalidate>
        <h1>${listing.instant ? 'Бронирование' : 'Заявка на бронирование'}</h1>
        <div class="card pcard"><img src="${esc(p.photos[0])}" alt=""><div><b>${esc(listing.name)}</b><div class="small muted">${esc(p.city)}, ${esc(p.district)}</div>
          <div style="margin-top:6px">${esc(fmtDay(dayOf(quote.start)))}, ${hhmm(quote.start)} → ${esc(fmtDay(dayOf(quote.end)))}, ${hhmm(quote.end)}</div>
          <div class="small muted">${quote.format === 'daily' ? plural(quote.units, 'ночь', 'ночи', 'ночей') : (quote.format === 'hourly' ? plural(quote.units, 'час', 'часа', 'часов') : '')} · ${plural(stay.guests, 'гость', 'гостя', 'гостей')}</div>
          <a class="small" href="#/l/${id}">Изменить даты</a></div></div>
        <h2>Кто заедет</h2>
        <div class="grid2"><label class="field">Имя<input name="name" required minlength="2" autocomplete="name" value="${esc(saved.name || u.name)}"></label>
          <label class="field">Телефон<input name="phone" required type="tel" autocomplete="tel" placeholder="+996 555 123 456" value="${esc(saved.phone || u.phone)}"></label></div>
        ${quote.format === 'daily' ? `<label class="field" style="max-width:240px">Во сколько примерно приедете<input name="arrival_time" type="time" value="${esc(saved.arrival_time || '')}"></label>` : ''}
        <label class="field">Комментарий хозяину<textarea name="comment" maxlength="500" placeholder="Например: нужен чек для командировки">${esc(saved.comment || '')}</textarea></label>
        <details class="more" open><summary>Оплата</summary><p class="small">${listing.instant ? 'Бронь подтвердится сразу.' : 'Сейчас деньги не списываются. Даты держатся за вами 30 минут, пока хозяин подтверждает заявку.'} После подтверждения хозяин пришлёт запрос на оплату в чат: QR, MBANK, О!Деньги или VISA. <b>Безопасная сделка:</b> деньги держит lalafo и переводит хозяину через 24 часа после вашего заезда — если что-то не так, сообщите, и мы вернём деньги.</p></details>
        <details class="more"><summary>Условия отмены</summary><p class="small">${esc(p.cancellation_text)}</p></details>
        <div id="err"></div>
        <button class="btn wide" id="submit">${listing.instant ? 'Забронировать' : 'Отправить заявку'} · ${money(quote.total + quote.deposit)}</button>
        <p class="small muted" style="text-align:center">Нажимая кнопку, вы соглашаетесь с правилами объекта и условиями отмены.</p>
      </form>
      <aside class="book-panel card"><h2>Стоимость</h2><div id="lines">${priceLines(quote)}</div></aside>
    </div>`;

  const form = $('#form');
  form.addEventListener('input', () => prefs.set(key, { requestKey, ...Object.fromEntries(new FormData(form)) }));
  form.onsubmit = (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    const phone = data.phone.replace(/[^\d+]/g, '');
    if (!/^\+996\d{9}$/.test(phone)) { $('#err').innerHTML = '<div class="alert err">Укажите телефон в формате +996 555 123 456</div>'; form.phone.focus(); return; }
    data.phone = `+996 ${phone.slice(4, 7)} ${phone.slice(7, 10)} ${phone.slice(10)}`;
    busy($('#submit'), async () => {
      $('#err').innerHTML = '';
      try {
        const body = { ...stay, name: data.name, phone: data.phone, comment: data.comment || '', expected_total: expected, request_key: requestKey };
        if (data.arrival_time) body.arrival_time = data.arrival_time;
        const b = await api.post(`/api/listings/${id}/bookings`, body);
        prefs.set(key, null);
        prefs.set(`draft:${id}`, null);
        location.hash = `#/booking/${b.id}?new=1`;
      } catch (err) {
        if (err.data.code === 'price_changed') {
          const q = await api.post(`/api/listings/${id}/quote`, stay);
          expected = q.total;
          $('#lines').innerHTML = priceLines(q);
          $('#err').innerHTML = `<div class="alert warn">Хозяин изменил цену. Новая сумма — ${money(q.total + q.deposit)}. Проверьте и нажмите кнопку ещё раз.</div>`;
          $('#submit').textContent = `${listing.instant ? 'Забронировать' : 'Отправить заявку'} · ${money(q.total + q.deposit)}`;
        } else if (err.status === 409 && err.data.alternatives) {
          $('#err').innerHTML = `<div class="alert err">${esc(err.message)} <a href="#/l/${id}">Выбрать другие даты</a></div>`;
        } else {
          $('#err').innerHTML = `<div class="alert err">${esc(err.message)}</div>`;
        }
      }
    });
  };
}
