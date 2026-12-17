// «Кабинет хозяина»: обзор, календарь всех объектов, бронирования, объекты и цены.
import { api, qs } from '../api.js';
import { $, $$, WD, addDays, busy, dayOf, diffDays, esc, fmtDay, fmtDayShort, hhmm, modal, money, payTag, plural, priceLines, safeDealHtml, statusTag, stateView, toDate, toIso, toast, DEP_RU, SOURCE_RU } from '../ui.js';
import { session } from '../session.js';

function nav(active, sub = '') {
  const items = [['#/host', '📊', 'Обзор'], ['#/host/calendar', '📅', 'Календарь'], ['#/host/bookings', '🧾', 'Бронирования'], ['#/host/money', '💰', 'Деньги'], ['#/host/properties', '🏠', 'Мои объекты'], ['#/host/reviews', '⭐', 'Отзывы']];
  return `<h1>Кабинет хозяина</h1><nav class="host-nav" aria-label="Кабинет хозяина">${items.map(([h, i, l]) => `<a href="${h}" class="${h === active ? 'on' : ''}"><span aria-hidden="true">${i}</span>${l}</a>${h === active ? sub : ''}`).join('')}
    <a href="#/host/calendar?add=1" class="host-cta">+ Бронь со звонка</a></nav>`;
}

function guard() { return session.require(); }

const CANCEL_REASONS = ['Объект неисправен (вода, свет, отопление)', 'Двойная бронь с другой площадки', 'Срочно нужен ремонт', 'Личные обстоятельства'];

const HIST_RU = { DRAFT: 'черновик', PENDING: 'заявка', CONFIRMED: 'подтверждена', CHECKED_IN: 'гость заселился', COMPLETED: 'завершена',
  REJECTED: 'отклонена', EXPIRED: 'истекла', CANCELLED: 'отменена', NO_SHOW: 'гость не приехал' };
// История брони: каждое изменение статуса и кто его сделал — понятными словами, по времени.
export function historyHtml(history) {
  if (!history || !history.length) return '<p class="small muted">Пока без изменений.</p>';
  return `<ol class="timeline small">${history.map((h) => `<li><span class="muted">${fmtDay(dayOf(h.at))}, ${hhmm(h.at)}</span> — ${h.from && h.from !== h.to
    ? `${esc(HIST_RU[h.from] || h.from)} → <b>${esc(HIST_RU[h.to] || h.to)}</b>` : `<b>${esc(HIST_RU[h.to] || h.to)}</b>`}${h.note ? `<div class="muted">${esc(h.note)}</div>` : ''}</li>`).join('')}</ol>`;
}

// Действия над бронью — одинаковые в календаре, обзоре и карточке брони.
export function bookingActions(b) {
  const started = new Date(b.start) <= new Date();
  const a = [];
  if (b.status === 'PENDING') a.push(['confirm', 'Подтвердить', ''], ['reject', 'Отклонить', 'danger']);
  if (b.status === 'CONFIRMED') {
    if (b.needs_outcome) a.push(['complete', 'Гость прожил', ''], ['check_in', 'Гость сейчас живёт', 'ghost'], ['no_show', 'Не приехал', 'ghost']);
    else if (started) a.push(['check_in', 'Гость заселился', ''], ['no_show', 'Не приехал', 'ghost']);
    else a.push(['check_in', 'Гость заселился', ''], ['cancel', 'Отменить бронь', 'danger']);
  }
  if (b.status === 'CHECKED_IN') a.push(['check_out', new Date(b.end) > new Date() ? 'Гость выехал раньше' : 'Гость выехал', '']);
  return a;
}

const DONE_RU = { confirm: 'Бронь подтверждена, гость получил уведомление', check_in: 'Отмечено: гость заселился. Ошиблись — в карточке брони 15 минут можно отменить', check_out: 'Отмечено: гость выехал', complete: 'Бронь закрыта — гость прожил. Ошиблись — 15 минут можно отменить в карточке брони', no_show: 'Отмечено: гость не приехал. Гость может оспорить в течение 3 дней', reject: 'Заявка отклонена', cancel: 'Бронь отменена, гостю оформлен возврат' };

// Выполняет действие; для отмены/отказа/раннего выезда сначала спрашивает подтверждение.
export function runAction(b, a, done) {
  const post = (body) => api.post(`/api/host/bookings/${b.id}/${a}`, body).then((r) => { toast(DONE_RU[a] || 'Готово'); done(r); return r; });
  if (a === 'cancel' || a === 'reject') {
    const ps = b.payment_summary || { paid: 0 };
    const late = a === 'cancel' && (new Date(b.start) - new Date()) < 48 * 3600e3;
    modal(`<h2>${a === 'reject' ? 'Отклонить заявку' : 'Отменить бронь'}?</h2>
      <label class="field">Причина для гостя${a === 'cancel' && b.source === 'lalafo' ? ' (обязательно)' : ''}<select id="whysel"><option value="">— выберите —</option>${CANCEL_REASONS.map((r) => `<option>${esc(r)}</option>`).join('')}<option value="other">Другое…</option></select></label>
      <input id="why" maxlength="200" placeholder="Своими словами" style="display:none;margin-top:6px">
      ${a === 'cancel' ? `<div class="protect warn" style="margin-top:10px"><h3>Защита гостя</h3><ul class="small">
        <li>${ps.paid ? `Гостю автоматически вернётся <b>${money(ps.paid)}</b>${b.deposit_status === 'HELD' ? ' и залог' : ''}.` : 'Гость ещё не платил — возврат не нужен.'}</li>
        ${b.source === 'lalafo' ? '<li>Отмена попадёт в счётчик «Отменил броней за год» в ваших объявлениях.</li>' : ''}
        ${late ? '<li><b>До заезда меньше 48 часов</b> — гостю будет сложно найти замену. Предложите другой объект, если можете.</li>' : ''}</ul></div>` : ''}
      <div id="cerr"></div><div class="row" style="margin-top:12px"><button class="btn danger" id="yes">${a === 'reject' ? 'Отклонить' : 'Отменить бронь'}</button><button class="btn ghost" data-close>Назад</button></div>`,
    { onOpen: (sh, close) => {
      $('#whysel', sh).onchange = (e) => { $('#why', sh).style.display = e.target.value === 'other' ? '' : 'none'; };
      $('#yes', sh).onclick = () => busy($('#yes', sh), async () => {
        const sel = $('#whysel', sh).value;
        const reason = sel === 'other' ? $('#why', sh).value.trim() : sel;
        try { await post({ reason }); close(); } catch (err) { $('#cerr', sh).innerHTML = `<div class="alert err" style="margin-top:8px">${esc(err.message)}</div>`; }
      });
    } });
    return;
  }
  // Гость заселяется или бронь закрывается, а аренда не оплачена — переспрашиваем хозяина.
  if (['check_in', 'complete', 'check_out'].includes(a) && b.payment_status && b.payment_status !== 'PAID' && !b._paidOk) {
    const left = b.payment_summary ? money(b.payment_summary.remaining) : '';
    modal(`<h2>Вы уверены?</h2><p>Оплата за аренду ещё не прошла${left ? ` — осталось получить <b>${left}</b>` : ''}.</p>
      <p class="small muted">Если гость платит наличными, сначала отметьте оплату в брони: «Отметить оплату».</p>
      <div class="row" style="margin-top:12px"><button class="btn" id="yes">Да, продолжить</button><button class="btn ghost" data-close>Назад</button></div>`,
    { onOpen: (sh, close) => { $('#yes', sh).onclick = () => { close(); runAction({ ...b, _paidOk: true }, a, done); }; } });
    return;
  }
  if (a === 'check_out' && new Date(b.end) > new Date()) {
    modal(`<h2>Гость выехал раньше?</h2><p>Оставшиеся ночи до ${fmtDay(dayOf(b.end))} освободятся в календаре, и их снова смогут забронировать.</p><div class="row"><button class="btn" id="yes">Да, освободить даты</button><button class="btn ghost" data-close>Назад</button></div>`,
      { onOpen: (sh, close) => { $('#yes', sh).onclick = () => busy($('#yes', sh), async () => { try { await post(); close(); } catch (err) { toast(err.message); } }); } });
    return;
  }
  if (a === 'no_show') {
    modal(`<h2>Гость не приехал?</h2><p class="small">Бронь закроется, даты освободятся. Гость получит уведомление и сможет оспорить отметку в течение 3 дней — тогда выплата будет заморожена до решения поддержки.</p><div class="row"><button class="btn danger" id="yes">Да, не приехал</button><button class="btn ghost" data-close>Назад</button></div>`,
      { onOpen: (sh, close) => { $('#yes', sh).onclick = () => busy($('#yes', sh), async () => { try { await post(); close(); } catch (err) { toast(err.message); } }); } });
    return;
  }
  return post().catch((err) => toast(err.message));
}

function bookingSheet(id, done) {
  api.get(`/api/host/bookings/${id}`).then((b) => {
    const acts = bookingActions(b);
    modal(`<h2>${esc(b.guest_name || 'Гость без имени')}</h2><div class="row" style="margin-bottom:8px">${statusTag(b)} ${payTag(b.payment_status)}</div>
      <p class="small">${esc(b.property.name)}<br>${fmtDay(dayOf(b.start))}, ${hhmm(b.start)} → ${fmtDay(dayOf(b.end))}, ${hhmm(b.end)}<br>${money(b.total)} · ${esc(SOURCE_RU[b.source])}</p>
      ${b.needs_outcome ? '<div class="alert warn small">Заезд прошёл — отметьте, чем закончилась бронь, чтобы календарь был честным.</div>' : ''}
      ${b.dispute ? `<div class="alert err small">Гость сообщил о проблеме: «${esc(b.dispute)}»</div>` : ''}
      <div class="stack" style="margin-top:10px">${acts.map(([k, l, c]) => `<button class="btn ${c} wide" data-sa="${k}">${l}</button>`).join('')}<a class="btn ghost wide" href="#/host/bookings/${b.id}">Открыть бронь полностью</a></div>`,
    { onOpen: (sh, close) => { $$('[data-sa]', sh).forEach((btn) => { btn.onclick = () => { close(); runAction(b, btn.dataset.sa, done); }; }); } });
  }).catch((err) => toast(err.message));
}

// ---------- обзор ----------
export async function renderOverview(main) {
  if (!guard()) return;
  const o = await api.get('/api/host/overview');
  if (!o.properties) {
    main.innerHTML = nav('#/host') + stateView('У вас пока нет объектов', 'Подключите бронирование в объявлении о посуточной аренде — и здесь появятся заявки и календарь.');
    return;
  }
  const li = (b, extra = '') => `<li><a href="#/host/bookings/${b.id}">${esc(b.guest)}</a> · ${esc(b.property)}<div class="small muted">${esc(b.when)}${extra}</div></li>`;
  const tile = (title, items, empty, render = li, tone = '') => `<div class="tile"><h3>${title}<span class="${tone}">${items.length}</span></h3>${items.length ? `<ul>${items.slice(0, 5).map((x) => render(x)).join('')}</ul>` : `<div class="small muted">${empty}</div>`}</div>`;
  main.innerHTML = nav('#/host') + `
    ${o.requests.length ? `<div class="alert warn attn" style="margin-bottom:12px"><button class="btn small jump" data-jump="tile-req">Показать →</button><div><b>${plural(o.requests.length, 'заявка ждёт', 'заявки ждут', 'заявок ждут')} ответа.</b> Неотвеченная заявка истекает через 30 минут, и даты освобождаются.</div></div>` : ''}
    ${o.outcome.length ? `<div class="alert warn attn" style="margin-bottom:12px"><button class="btn small jump" data-jump="tile-out">Показать →</button><div><b>${plural(o.outcome.length, 'бронь прошла', 'брони прошли', 'броней прошли')} без отметки.</b> Отметьте, прожил ли гость или не приехал — иначе бронь висит в календаре.</div></div>` : ''}
    ${o.disputes.length ? `<div class="alert err" style="margin-bottom:12px"><b>Гость оспаривает бронь:</b> ${o.disputes.map((b) => `<a href="#/host/bookings/${b.id}">${esc(b.code)}</a>`).join(', ')}. Выплата заморожена до решения поддержки.</div>` : ''}
    ${o.unanswered_chats ? '<div class="alert info" style="margin-bottom:12px">Гость просит ответить лично в чате. <a href="#/chat">Открыть чаты</a></div>' : ''}
    <div class="row" style="margin-bottom:14px"><button class="btn" id="q-add">Добавить бронь</button><button class="btn ghost" id="q-block">Закрыть даты</button><a class="btn ghost" href="#/host/calendar">Посмотреть календарь</a></div>
    <div class="tiles">
      <div class="tile" id="tile-req"><h3>Новые заявки<span>${o.requests.length}</span></h3>${o.requests.length ? `<ul>${o.requests.map((b) => `<li><a href="#/host/bookings/${b.id}"><b>${esc(b.guest)}</b></a> · ${esc(b.property)}<div class="small muted">${esc(b.when)} · ${money(b.total)}</div>
        <div class="row" style="margin-top:6px"><button class="btn small" data-confirm="${b.id}">Подтвердить</button><a class="btn ghost small" href="#/host/bookings/${b.id}">Подробнее</a></div></li>`).join('')}</ul>` : '<div class="small muted">Новых заявок нет</div>'}</div>
      ${o.outcome.length ? `<div class="tile" id="tile-out"><h3>Отметьте итог<span class="warn-text">${o.outcome.length}</span></h3><ul>${o.outcome.slice(0, 5).map((b) => `<li><a href="#/host/bookings/${b.id}"><b>${esc(b.guest)}</b></a> · ${esc(b.property)}<div class="small muted">${esc(b.when)}</div>
        <div class="row" style="margin-top:6px"><button class="btn small" data-out="${b.id}" data-a="complete">Прожил</button><button class="btn ghost small" data-out="${b.id}" data-a="no_show">Не приехал</button></div></li>`).join('')}</ul></div>` : ''}
      ${tile('Заезды сегодня', o.checkins, 'Сегодня никто не заезжает')}
      ${tile('Выезды сегодня', o.checkouts, 'Сегодня никто не выезжает')}
      ${tile('Ждут оплаты', o.unpaid, 'Все брони оплачены', (b) => li(b, ` · ${money(b.total)}`))}
      ${tile('Свободно сегодня', o.free_today, 'Все объекты заняты', (p) => `<li>${esc(p.name)} <span class="muted small">· ${money(p.price)}</span></li>`)}
      ${tile('Подготовить после выезда', o.to_prepare, 'Всё готово к заезду')}
      <div class="tile"><h3>Получено за месяц</h3><div class="n">${money(o.revenue_month)}</div><div class="small muted">Аренда без залогов, с учётом возвратов</div></div>
      <div class="tile"><h3>Отмены за год</h3><div class="n ${o.host_cancellations ? 'warn-text' : ''}">${o.host_cancellations}</div><div class="small muted">Гости видят это число в ваших объявлениях</div></div>
    </div>`;
  // «Показать →»: прокрутить к блоку, который требует внимания, и подсветить его на пару секунд
  $$('[data-jump]').forEach((btn) => { btn.onclick = () => {
    const el = document.getElementById(btn.dataset.jump);
    if (!el) return;
    el.scrollIntoView({ behavior: 'smooth', block: 'center' });
    el.classList.remove('flash-tile'); void el.offsetWidth; el.classList.add('flash-tile');
  }; });
  $$('[data-out]').forEach((btn) => { btn.onclick = () => { const b = o.outcome.find((x) => String(x.id) === btn.dataset.out); runAction({ ...b, start: new Date(0).toISOString(), end: new Date(0).toISOString() }, btn.dataset.a, () => renderOverview(main)); }; });
  $$('[data-confirm]').forEach((b) => { b.onclick = () => busy(b, async () => { try { await api.post(`/api/host/bookings/${b.dataset.confirm}/confirm`); toast('Бронь подтверждена'); renderOverview(main); } catch (err) { toast(err.message); } }); });
  const props = await api.get('/api/host/properties');
  $('#q-add').onclick = () => manualSheet(props, {}, () => renderOverview(main));
  $('#q-block').onclick = () => blockSheet(props, {}, () => renderOverview(main));
}

// ---------- общие формы ----------
function propSelect(props, selected) {
  return `<select name="property_id">${props.map((p) => `<option value="${p.id}" ${p.id === selected ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}</select>`;
}

function manualSheet(props, { propertyId, start, end }, done) {
  const p0 = props.find((p) => p.id === propertyId) || props[0];
  const s = start || toIso(new Date());
  modal(`<h2>Добавить бронь</h2><p class="small muted">Для гостей со звонка, WhatsApp или других площадок. Даты сразу закроются для всех.</p>
    <form id="mf" class="stack"><label class="field">Объект${propSelect(props, p0.id)}</label>
    <div class="grid2"><label class="field">Заезд<input type="date" name="start_date" value="${s}" required></label><label class="field">Время<input type="time" name="start_time" value="${esc(p0.checkin_time)}" required></label>
    <label class="field">Выезд<input type="date" name="end_date" value="${end || addDays(s, 1)}" required></label><label class="field">Время<input type="time" name="end_time" value="${esc(p0.checkout_time)}" required></label></div>
    <label class="field">Согласованная цена, сом<input type="number" name="total" min="0" step="100" value="${p0.prices.price_daily}" required></label>
    <details class="more"><summary>Гость и оплата (необязательно)</summary><div class="grid2" style="margin-top:8px">
      <label class="field">Имя<input name="guest_name" maxlength="80"></label><label class="field">Телефон<input name="guest_phone" type="tel" placeholder="+996"></label>
      <label class="field">Гостей<input type="number" name="guests" min="1" value="1"></label>
      <label class="field">Откуда<select name="source">${Object.entries(SOURCE_RU).map(([k, v]) => `<option value="${k}" ${k === 'phone' ? 'selected' : ''}>${v}</option>`).join('')}</select></label>
      <label class="field">Оплата<select name="payment_status"><option value="UNPAID">Не оплачено</option><option value="PARTIALLY_PAID">Частично</option><option value="PAID">Оплачено</option></select></label></div>
      <label class="field" style="margin-top:8px">Заметка для себя<input name="note" maxlength="500"></label></details>
    <div id="merr"></div><div class="row"><button class="btn">Сохранить бронь</button><button type="button" class="btn ghost" data-close>Отмена</button></div></form>`,
  { onOpen: (sh, close) => {
    const f = $('#mf', sh);
    f.onsubmit = (e) => { e.preventDefault(); const d = Object.fromEntries(new FormData(f)); busy(e.submitter, async () => {
      try {
        const days = diffDays(d.start_date, d.end_date);
        const fmt = days >= 1 ? 'daily' : 'hourly';
        await api.post('/api/host/manual-bookings', { ...d, property_id: Number(d.property_id), total: Number(d.total), guests: Number(d.guests), format: fmt });
        close(); toast('Бронь добавлена, даты закрыты'); done();
      } catch (err) { $('#merr', sh).innerHTML = `<div class="alert err">${esc(err.message)}</div>`; }
    }); };
  } });
}

function blockSheet(props, { propertyId, start, end }, done) {
  const s = start || toIso(new Date());
  modal(`<h2>Закрыть даты</h2><p class="small muted">Например, ремонт или личное использование. Поверх броней закрыть нельзя.</p>
    <form id="bf" class="stack"><label class="field">Объект${propSelect(props, propertyId)}</label>
    <div class="grid2"><label class="field">С ночи<input type="date" name="start_date" value="${s}" required></label><label class="field">По ночь включительно<input type="date" name="end_date" value="${end || s}" required></label></div>
    <label class="field">Причина<input name="reason" maxlength="120" placeholder="Например: ремонт"></label>
    <div id="berr"></div><div class="row"><button class="btn">Закрыть даты</button><button type="button" class="btn ghost" data-close>Отмена</button></div></form>`,
  { onOpen: (sh, close) => {
    const f = $('#bf', sh);
    f.onsubmit = (e) => { e.preventDefault(); const d = Object.fromEntries(new FormData(f)); busy(e.submitter, async () => {
      try { await api.post('/api/host/blocks', { ...d, property_id: Number(d.property_id) }); close(); toast('Даты закрыты'); done(); } catch (err) { $('#berr', sh).innerHTML = `<div class="alert err">${esc(err.message)}</div>`; }
    }); };
  } });
}

function priceSheet(prop, { start, end }, done) {
  modal(`<h2>Цена на даты</h2><p class="small muted">${esc(prop.name)}. Новая цена действует только для новых броней.</p>
    <form id="pf" class="stack"><div class="grid2"><label class="field">С ночи<input type="date" name="start_date" value="${start}" required></label><label class="field">По ночь включительно<input type="date" name="end_date" value="${end || start}" required></label></div>
    <label class="field">Цена за сутки, сом<input type="number" name="price" min="1" step="100" value="${prop.price}" required></label>
    <label class="field">Тип<select name="kind"><option value="date">Цена на эти даты</option><option value="holiday">Праздник</option><option value="season">Сезон</option></select></label>
    <label class="field">Подпись (необязательно)<input name="label" maxlength="80" placeholder="Например: концерт в городе"></label>
    <div id="perr"></div><div class="row"><button class="btn">Сохранить цену</button><button type="button" class="btn ghost" data-close>Отмена</button></div></form>`,
  { onOpen: (sh, close) => {
    const f = $('#pf', sh);
    f.onsubmit = (e) => { e.preventDefault(); const d = Object.fromEntries(new FormData(f)); busy(e.submitter, async () => {
      try { await api.post(`/api/host/properties/${prop.id}/prices`, { ...d, price: Number(d.price) }); close(); toast('Цена сохранена. Гости уже видят новую'); done(); } catch (err) { $('#perr', sh).innerHTML = `<div class="alert err">${esc(err.message)}</div>`; }
    }); };
  } });
}

// ---------- календарь ----------
export async function renderCalendar(main) {
  if (!guard()) return;
  const params = new URLSearchParams(location.hash.split('?')[1] || '');
  const view = params.get('view') || 'month';
  const days = view === 'week' ? 7 : 31;
  const todayIso = toIso(new Date());
  const start = params.get('start') || addDays(todayIso, -((toDate(todayIso).getDay() + 6) % 7));
  const [cal, props] = await Promise.all([api.get(`/api/host/calendar?start=${start}&days=${days}`), api.get('/api/host/properties')]);
  const go = (s, v = view) => { location.hash = `#/host/calendar?${new URLSearchParams({ start: s, view: v })}`; };
  const dates = cal.rows[0] ? cal.rows[0].days.map((d) => d.date) : [];
  main.innerHTML = nav('#/host/calendar') + `
    <div class="row between" style="margin-bottom:10px"><div class="row"><button class="btn ghost small" id="prev" aria-label="Назад">‹</button><button class="btn ghost small" id="today">Сегодня</button><button class="btn ghost small" id="next" aria-label="Вперёд">›</button>
      <b>${fmtDay(start)} — ${fmtDay(addDays(start, days - 1))}</b></div>
      <div class="row"><div class="seg"><button data-v="month" class="${view === 'month' ? 'on' : ''}">Месяц</button><button data-v="week" class="${view === 'week' ? 'on' : ''}">Неделя</button><button data-v="day" class="${view === 'day' ? 'on' : ''}">День</button></div>
      <button class="btn small" id="add">Добавить бронь</button></div></div>
    <p class="small muted" id="hint">Нажмите на свободную ночь, затем на последнюю ночь периода — появятся действия: бронь, закрытие, цена. Нажмите на бронь — можно отменить, отметить заезд, выезд или «не приехал».</p>
    <div id="outcome"></div>
    ${view === 'day' ? '<div id="dayview"></div>' : `<div class="mcal-wrap"><table class="mcal"><thead><tr><th class="pname">Объект</th>${dates.map((d) => { const wd = (toDate(d).getDay() + 6) % 7; return `<th class="${wd >= 5 ? 'we' : ''}">${WD[wd]}<br>${toDate(d).getDate()}</th>`; }).join('')}</tr></thead>
    <tbody>${cal.rows.map((r) => `<tr><td class="pname"><b>${esc(r.property.name)}</b><div class="small muted">${esc(r.property.district)}</div></td>${r.days.map((d) => cellHtml(r.property, d, cal.today)).join('')}</tr>`).join('')}</tbody></table></div>`}
    <div class="legend host"><span><i class="today"></i>сегодня</span><span><i></i>свободно (цена)</span><span><i class="part"></i>занято на часть дня</span><span><i class="booked"></i>подтверждённая бронь</span><span><i class="pending"></i>заявка ждёт ответа</span><span><i class="cleaning"></i>уборка</span><span><i class="blocked"></i>закрыто вами</span></div>`;
  $('#prev').onclick = () => go(addDays(start, -days));
  $('#next').onclick = () => go(addDays(start, days));
  $('#today').onclick = () => go(addDays(todayIso, -((toDate(todayIso).getDay() + 6) % 7)));
  $$('[data-v]').forEach((b) => { b.onclick = () => go(start, b.dataset.v); });
  $('#add').onclick = () => manualSheet(props, {}, () => renderCalendar(main));
  if (new URLSearchParams(location.hash.split('?')[1] || '').get('add')) { history.replaceState(null, '', '#/host/calendar'); manualSheet(props, {}, () => renderCalendar(main)); }

  api.get('/api/host/overview').then((o) => {
    if (!o.outcome || !o.outcome.length || !$('#outcome')) return;
    $('#outcome').innerHTML = `<div class="alert warn" style="margin-bottom:10px"><b>${plural(o.outcome.length, 'бронь прошла', 'брони прошли', 'броней прошли')} без отметки</b> — система предлагает закрыть их: ${o.outcome.map((b) => `<a href="#" data-ob="${b.id}">${esc(b.guest)} (${esc(b.when)})</a>`).join(', ')}</div>`;
    $$('[data-ob]').forEach((x) => { x.onclick = (e) => { e.preventDefault(); bookingSheet(x.dataset.ob, () => renderCalendar(main)); }; });
  }).catch(() => {});
  if (view === 'day') return renderDay(main, props, params.get('day') || todayIso, params.get('p'));

  let pick = null;
  $('.mcal').addEventListener('click', (e) => {
    const btn = e.target.closest('button[data-date]');
    if (!btn) return;
    const td = btn.parentElement;
    const pid = Number(btn.dataset.p);
    if (btn.dataset.booking) { bookingSheet(btn.dataset.booking, () => renderCalendar(main)); return; }
    if (btn.dataset.block) {
      modal(`<h2>Закрытые даты</h2><p>${esc(btn.dataset.reason || 'Без причины')}</p><div class="row"><button class="btn danger" id="open">Открыть даты</button><button class="btn ghost" data-close>Оставить</button></div>`,
        { onOpen: (sh, close) => { $('#open', sh).onclick = async () => { await api.del(`/api/host/blocks/${btn.dataset.block}`); close(); toast('Даты снова открыты'); renderCalendar(main); }; } });
      return;
    }
    if (td.classList.contains('past')) return;
    if (!pick || pick.pid !== pid) {
      $$('.mcal td.picked').forEach((x) => x.classList.remove('picked'));
      pick = { pid, start: btn.dataset.date };
      td.classList.add('picked');
      $('#hint').textContent = `Начало: ${fmtDay(pick.start)}. Нажмите последнюю ночь (или ту же ночь ещё раз).`;
      return;
    }
    const a = pick.start <= btn.dataset.date ? pick.start : btn.dataset.date;
    const b = pick.start <= btn.dataset.date ? btn.dataset.date : pick.start;
    $$(`.mcal button[data-p="${pid}"]`).forEach((x) => { if (x.dataset.date >= a && x.dataset.date <= b) x.parentElement.classList.add('picked'); });
    const prop = cal.rows.find((r) => r.property.id === pid).property;
    pick = null;
    modal(`<h2>${esc(prop.name)}</h2><p>${fmtDay(a)} — ${fmtDay(b)}, ${plural(diffDays(a, b) + 1, 'ночь', 'ночи', 'ночей')}</p>
      <div class="stack"><button class="btn wide" id="a1">Добавить бронь</button><button class="btn ghost wide" id="a2">Закрыть даты</button><button class="btn ghost wide" id="a3">Изменить цену</button></div>`,
    { onOpen: (sh, close) => {
      const reload = () => renderCalendar(main);
      $('#a1', sh).onclick = () => { close(); manualSheet(props, { propertyId: pid, start: a, end: addDays(b, 1) }, reload); };
      $('#a2', sh).onclick = () => { close(); blockSheet(props, { propertyId: pid, start: a, end: b }, reload); };
      $('#a3', sh).onclick = () => { close(); priceSheet(prop, { start: a, end: b }, reload); };
    } });
    $$('.mcal td.picked').forEach((x) => x.classList.remove('picked'));
    $('#hint').textContent = 'Нажмите на свободную ночь, затем на последнюю ночь периода.';
  });
}

function cellHtml(prop, d, today) {
  const label = { available: 'свободно', booked: 'бронь', pending: 'заявка', blocked: 'закрыто', past: 'прошло', cleaning: 'уборка', partial: 'почасовая бронь', checked_in: 'гость заселён', closed: 'закрыто' }[d.state] || d.state;
  const bk = d.booking;
  const text = bk ? esc(bk.guest.split(' ')[0]) : (d.block ? 'закрыто' : (d.state === 'available' ? d.price.toLocaleString('ru-RU') : ''));
  const data = bk ? `data-booking="${bk.id}"` : (d.block ? `data-block="${d.block.id}" data-reason="${esc(d.block.reason)}"` : '');
  return `<td class="${d.state} ${d.date === today ? 'today' : ''}"><button type="button" data-date="${d.date}" data-p="${prop.id}" ${data} aria-label="${esc(prop.name)}, ${fmtDay(d.date)}: ${label}${bk ? `, ${esc(bk.guest)}` : ''}" title="${label}${bk ? `: ${esc(bk.guest)} (${esc(bk.code)})` : ''}">${text}</button></td>`;
}

async function renderDay(main, props, day, pid) {
  const prop = props.find((p) => String(p.id) === pid) || props[0];
  const box = $('#dayview');
  const data = await api.get(`/api/host/properties/${prop.id}/day?day=${day}`);
  box.innerHTML = `<div class="row" style="margin-bottom:10px"><label class="field">Объект<select id="dp">${props.map((p) => `<option value="${p.id}" ${p.id === prop.id ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}</select></label>
    <label class="field">День<input type="date" id="dd" value="${day}"></label></div>
    <div class="slots">${data.slots.map((s) => `<div class="slot ${s.state === 'available' ? '' : 'busy'}" style="text-decoration:none">${s.hour}<div class="small">${{ available: 'свободно', booked: 'бронь', pending: 'заявка', blocked: 'закрыто', past: '—', cleaning: 'уборка', checked_in: 'гость' }[s.state] || ''}</div></div>`).join('')}</div>
    <h3 style="margin-top:16px">В этот день</h3>${data.items.length ? data.items.map((i) => `<div class="card small" style="margin-bottom:6px">${i.start} → ${i.end} · ${i.booking ? `<a href="#/host/bookings/${i.booking.id}">${esc(i.booking.guest || 'Без имени')} (${esc(i.booking.code)})</a>` : `закрыто: ${esc(i.block.reason)}`}</div>`).join('') : '<p class="muted">Броней нет</p>'}`;
  const go = () => { location.hash = `#/host/calendar?${new URLSearchParams({ view: 'day', day: $('#dd').value, p: $('#dp').value })}`; };
  $('#dp').onchange = go; $('#dd').onchange = go;
  void main;
}

// ---------- бронирования ----------
const FILTERS = [['PENDING', 'Требуют ответа'], ['active', 'Активные'], ['COMPLETED', 'Завершённые'], ['CANCELLED', 'Отменённые'], ['', 'Все']];

export async function renderBookings(main) {
  if (!guard()) return;
  const params = new URLSearchParams(location.hash.split('?')[1] || '');
  const status = params.has('status') ? params.get('status') : 'active';
  const q = params.get('q') || '';
  const items = await api.get(`/api/host/bookings${qs({ status, q })}`);
  // Фильтр статусов: на компьютере — в меню слева под «Бронированиями», на телефоне — чипами над списком.
  const sub = `<div class="host-sub" aria-label="Статус брони">${FILTERS.map(([k, l]) => `<a href="#/host/bookings?${new URLSearchParams({ status: k, q })}" class="${k === status ? 'on' : ''}">${l}</a>`).join('')}</div>`;
  main.innerHTML = nav('#/host/bookings', sub) + `
    <div class="row between" style="margin-bottom:10px"><div class="chip-row bk-filter" role="tablist" aria-label="Статус брони">${FILTERS.map(([k, l]) => `<a role="tab" href="#/host/bookings?${new URLSearchParams({ status: k, q })}" class="chip ${k === status ? 'on' : ''}">${l}</a>`).join('')}</div>
      <form id="sf" class="row"><input name="q" value="${esc(q)}" placeholder="Имя, телефон или номер брони" aria-label="Поиск броней"><button class="btn ghost">Найти</button></form></div>
    <div class="blist">${items.length ? items.map((b) => `<a class="card bcard" href="#/host/bookings/${b.id}"><img src="${esc(b.property.photo)}" alt="">
      <div class="bc-body"><div class="bc-top"><b>${esc(b.guest_name || 'Без имени')}</b><b class="bc-sum">${money(b.total)}</b></div>
      <div class="small muted">${esc(b.property.name)} · ${esc(SOURCE_RU[b.source])}</div>
      <div class="small">${esc(b.when)} · ${esc(b.format_label)} · ${b.guests} гост.</div>
      <div class="row small" style="margin-top:6px">${statusTag(b)} ${payTag(b.payment_status)} <span class="muted">${esc(b.code)}</span></div>
      ${b.status === 'PENDING' ? `<div class="small" style="color:var(--amber);margin-top:4px">Ответить до ${hhmm(b.expires_at)}</div>` : ''}</div></a>`).join('') : stateView('Броней нет', q ? 'Попробуйте другой запрос' : '')}</div>`;
  $('#sf').onsubmit = (e) => { e.preventDefault(); location.hash = `#/host/bookings?${new URLSearchParams({ status, q: e.target.q.value })}`; };
}

export async function renderBooking(main, id) {
  if (!guard()) return;
  const [b, props] = await Promise.all([api.get(`/api/host/bookings/${id}`), api.get('/api/host/properties')]);
  const ps = b.payment_summary;
  // Оплата: запросить можно, только если что-то не оплачено и запрос ещё не ждёт гостя.
  const depDue = b.deposit && b.deposit_status === 'DUE';
  const reqPending = (b.payments || []).some((p) => p.status === 'requested');
  const payBtn = reqPending ? '<button class="btn ghost" disabled title="Гость увидит кнопку «Оплатить» в брони">Запрос отправлен · ждём оплату</button>'
    : ps.remaining > 0 ? '<button class="btn" id="payreq">Запросить оплату</button>'
      : depDue ? '<button class="btn ghost" id="payreq">Запросить залог</button>' : '';
  const cashBtn = ps.remaining > 0 || depDue ? '<button class="btn ghost" id="cash">Отметить оплату</button>' : '';
  const act = (name, label, cls = 'ghost') => `<button class="btn ${cls}" data-act="${name}">${label}</button>`;
  const extra = {
    PENDING: ['<button class="btn ghost" id="alt">Предложить другое</button>'],
    CONFIRMED: [payBtn, cashBtn, act('send_instructions', 'Отправить инструкцию')],
    CHECKED_IN: [payBtn, cashBtn],
    COMPLETED: [b.cleaned ? '' : act('ready', 'Объект готов к заезду', ''), b.deposit_status === 'HELD' && !b.dispute ? '<button class="btn ghost" id="depret">Вернуть залог</button>' : ''],
  }[b.status] || [];
  const actions = [...bookingActions(b).map(([k, l, c]) => act(k, l, c)), ...extra];
  const mods = b.modifications.filter((m) => m.status === 'pending');
  main.innerHTML = nav('#/host/bookings') + `
    <div class="crumbs"><a href="#/host/bookings">Бронирования</a> › ${esc(b.code)}</div>
    ${b.undo ? `<div class="alert info row between">Вы отметили «${esc(b.undo.label)}». Ошиблись? Отменить можно до ${hhmm(b.undo.until)}. <button class="btn ghost small" id="undo">Отменить отметку</button></div>` : ''}
    ${b.needs_outcome ? '<div class="alert warn">Заезд прошёл, а итог не отмечен. Нажмите «Гость прожил» или «Не приехал» — так бронь уйдёт из активных.</div>' : ''}
    ${safeDealHtml(b, 'host')}
    ${b.status === 'CANCELLED' && b.cancelled_by ? `<div class="alert info">Отменил ${b.cancelled_by === 'host' ? 'хозяин' : 'гость'}.${b.refunded ? ` Гостю возвращено ${money(b.refunded)}.` : ''}</div>` : ''}
    ${b.status === 'PENDING' ? `<div class="alert warn">Ответьте до ${hhmm(b.expires_at)} — потом заявка истечёт, и даты освободятся.</div>` : ''}
    <div class="listing" style="margin-top:12px"><div class="stack">
      <div class="row between"><h2 style="margin:0">${esc(b.guest_name || 'Гость без имени')} ${b.returning ? '<span class="tag blue">Постоянный гость</span>' : ''}</h2><div class="row">${statusTag(b)} ${payTag(b.payment_status)}</div></div>
      <div class="card"><dl class="kv">
        <dt>Объект</dt><dd>${esc(b.property.name)}</dd><dt>Заезд</dt><dd><b>${fmtDay(dayOf(b.start))}, ${hhmm(b.start)}</b></dd><dt>Выезд</dt><dd><b>${fmtDay(dayOf(b.end))}, ${hhmm(b.end)}</b></dd>
        <dt>Формат</dt><dd>${esc(b.format_label)} · ${b.guests} гост.</dd><dt>Телефон</dt><dd>${b.guest_phone ? `<a href="tel:${esc(b.guest_phone.replace(/\s/g, ''))}">${esc(b.guest_phone)}</a>` : '—'}</dd>
        <dt>Источник</dt><dd>${esc(SOURCE_RU[b.source])}</dd>${b.arrival_time ? `<dt>Приезд</dt><dd>около ${esc(b.arrival_time)}</dd>` : ''}
        ${b.early_checkin || b.late_checkout ? `<dt>Просьбы</dt><dd>${[b.early_checkin && 'ранний заезд', b.late_checkout && 'поздний выезд'].filter(Boolean).join(', ')}</dd>` : ''}
        ${b.comment ? `<dt>Комментарий</dt><dd>${esc(b.comment)}</dd>` : ''}</dl></div>
      ${mods.map((m) => `<div class="card"><b>${m.proposed_by === 'guest' ? `Гость просит ${m.kind === 'extend' ? 'продлить' : 'перенести'} бронь` : 'Вы предложили изменение — ждём гостя'}</b>
        <div style="margin:6px 0">${esc(m.property_name)}: ${fmtDay(dayOf(m.start))} → ${fmtDay(dayOf(m.end))} · новая сумма <b>${money(m.total)}</b></div>
        ${m.proposed_by === 'guest' ? `<div class="row"><button class="btn" data-mod="${m.id}" data-a="1">Согласиться</button><button class="btn ghost" data-mod="${m.id}" data-a="0">Отказать</button></div>` : ''}</div>`).join('')}
      <div class="row">${actions.join('')}${b.conversation_id ? `<a class="btn ghost" href="#/chat/${b.conversation_id}">Написать гостю</a>` : ''}</div>
      <label class="field">Заметка для себя (гость не видит)<textarea id="note" maxlength="1000">${esc(b.internal_note)}</textarea></label><button class="btn ghost small" id="savenote" style="justify-self:start">Сохранить заметку</button>
      <details class="more" open><summary>История брони — что и когда происходило</summary>${historyHtml(b.history)}</details>
    </div>
    <aside class="book-panel card"><h2>Оплата</h2><table class="lines">${b.items.map((i) => `<tr class="${i.amount < 0 ? 'disc' : ''}"><td>${esc(i.label)}</td><td>${i.amount < 0 ? '−' : ''}${money(Math.abs(i.amount))}</td></tr>`).join('')}
      <tr class="total"><td>Аренда</td><td>${money(ps.total)}</td></tr><tr><td>Получено</td><td>${money(ps.paid)}</td></tr><tr><td><b>Осталось</b></td><td><b>${money(ps.remaining)}</b></td></tr>
      <tr class="dep"><td>Залог (не выручка)</td><td>${b.deposit ? money(b.deposit) : '—'}</td></tr></table>
      <div class="small muted">${DEP_RU[b.deposit_status]}</div>
      ${b.payments.length ? `<h3 style="margin-top:12px">Платежи</h3><ul class="small" style="padding-left:16px">${b.payments.map((p) => `<li>${esc({ rental: 'Аренда', deposit: 'Залог', refund: 'Возврат', deposit_return: 'Возврат залога' }[p.kind])} ${money(p.amount)} · ${esc(p.method_label)} · ${esc({ requested: 'запрошено', succeeded: 'получено', failed: 'не прошло' }[p.status])}</li>`).join('')}</ul>` : ''}</aside></div>`;

  const reload = () => renderBooking(main, id);
  const undo = $('#undo');
  if (undo) undo.onclick = () => busy(undo, async () => {
    try { await api.post(`/api/host/bookings/${id}/undo`); toast('Отметка отменена — бронь снова подтверждена'); reload(); } catch (err) { toast(err.message); }
  });
  $$('[data-act]').forEach((btn) => { btn.onclick = () => {
    const a = btn.dataset.act;
    if (a === 'ready' || a === 'send_instructions') {
      busy(btn, async () => { try { await api.post(`/api/host/bookings/${id}/${a}`); toast({ ready: 'Объект готов — следующий гость может заехать раньше', send_instructions: 'Инструкция отправлена в чат' }[a]); reload(); } catch (err) { toast(err.message); } });
      return;
    }
    runAction(b, a, reload);
  }; });
  $$('[data-mod]').forEach((btn) => { btn.onclick = () => busy(btn, async () => { try { await api.post(`/api/modifications/${btn.dataset.mod}/answer`, { accept: btn.dataset.a === '1' }); reload(); } catch (err) { toast(err.message); } }); });
  $('#savenote').onclick = () => busy($('#savenote'), async () => { await api.post(`/api/host/bookings/${id}/note`, { text: $('#note').value }); toast('Заметка сохранена'); });
  const payreq = $('#payreq');
  if (payreq) payreq.onclick = () => modal(`<h2>Запрос на оплату</h2><p>${ps.remaining > 0 ? `Гость увидит запрос в чате и в брони: аренда ${money(ps.remaining)}. Деньги подержит lalafo и переведёт вам через 24 часа после заезда.` : 'Аренда уже оплачена. Можно запросить только залог.'}</p>
    <div class="row"><label class="check"><input type="radio" name="m" value="qr" checked>QR-код</label><label class="check"><input type="radio" name="m" value="mbank">MBANK</label><label class="check"><input type="radio" name="m" value="odengi">О!Деньги</label><label class="check"><input type="radio" name="m" value="visa">Карта VISA</label></div>
    ${b.deposit && b.deposit_status === 'DUE' ? `<label class="check" style="margin-top:8px"><input type="checkbox" id="dep"${ps.remaining > 0 ? '' : ' checked'}>Запросить залог ${money(b.deposit)} сейчас</label><p class="small muted" style="margin:4px 0 0">Обычно залог берут при заселении: отметьте «Отметить оплату → Залог получен», а после выезда — «Вернуть залог».</p>` : ''}
    <p class="small muted">Симуляция: деньги не списываются, банк не подключён.</p><div class="row"><button class="btn" id="send">Отправить запрос</button><button class="btn ghost" data-close>Отмена</button></div>`,
  { onOpen: (sh, close) => { $('#send', sh).onclick = () => busy($('#send', sh), async () => { try { await api.post(`/api/host/bookings/${id}/payment-request`, { method: $('input[name=m]:checked', sh).value, include_deposit: !!($('#dep', sh) || {}).checked }); close(); toast('Запрос отправлен гостю'); reload(); } catch (err) { toast(err.message); } }); } });
  const cash = $('#cash');
  if (cash) cash.onclick = () => paymentSheet(id, [['rental', 'Аренда'], ['deposit', 'Залог получен']], ps.remaining, reload);
  const depret = $('#depret');
  if (depret) depret.onclick = () => busy(depret, async () => { try { await api.post(`/api/host/bookings/${id}/payments`, { kind: 'deposit_return', method: 'cash', amount: b.deposit }); toast('Залог возвращён'); reload(); } catch (err) { toast(err.message); } });
  const alt = $('#alt');
  if (alt) alt.onclick = () => modal(`<h2>Предложить другой вариант</h2><p class="small muted">Цена пересчитается. Изменение применится, только если гость согласится.</p>
    <form id="af" class="stack"><label class="field">Объект${propSelect(props, b.property.id)}</label>
    <div class="grid2"><label class="field">Заезд<input type="date" name="date" value="${dayOf(b.start)}"></label><label class="field">Ночей<input type="number" name="nights" min="1" value="${Math.max(1, diffDays(dayOf(b.start), dayOf(b.end)))}"></label></div>
    <label class="field">Комментарий<input name="note" maxlength="200" placeholder="Например: эти даты заняты, могу предложить студию"></label>
    <div id="aerr"></div><div class="row"><button class="btn">Предложить</button><button type="button" class="btn ghost" data-close>Отмена</button></div></form>`,
  { onOpen: (sh, close) => { $('#af', sh).onsubmit = (e) => { e.preventDefault(); const d = Object.fromEntries(new FormData(e.target)); busy(e.submitter, async () => {
    try { await api.post(`/api/host/bookings/${id}/alternative`, { property_id: Number(d.property_id), date: d.date, nights: Number(d.nights), note: d.note }); close(); toast('Предложение отправлено гостю'); reload(); } catch (err) { $('#aerr', sh).innerHTML = `<div class="alert err">${esc(err.message)}</div>`; }
  }); }; } });
}

function paymentSheet(id, kinds, amount, done) {
  modal(`<h2>Отметить оплату</h2><p class="small muted">Деньги, полученные наличными или переводом вне платформы.</p><form id="cf" class="stack">
    <label class="field">Что<select name="kind">${kinds.map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select></label>
    <label class="field">Сумма, сом<input type="number" name="amount" min="1" value="${amount || ''}" required></label>
    <label class="field">Способ<select name="method"><option value="cash">Наличные</option><option value="mbank">MBANK</option><option value="odengi">О!Деньги</option><option value="qr">QR</option><option value="visa">Карта VISA</option><option value="other">Другое</option></select></label>
    <div id="cerr"></div><div class="row"><button class="btn">Сохранить</button><button type="button" class="btn ghost" data-close>Отмена</button></div></form>`,
  { onOpen: (sh, close) => { $('#cf', sh).onsubmit = (e) => { e.preventDefault(); const d = Object.fromEntries(new FormData(e.target)); busy(e.submitter, async () => {
    try { await api.post(`/api/host/bookings/${id}/payments`, { ...d, amount: Number(d.amount) }); close(); toast('Платёж отмечен'); done(); } catch (err) { $('#cerr', sh).innerHTML = `<div class="alert err">${esc(err.message)}</div>`; }
  }); }; } });
}

// ---------- объекты ----------
export async function renderProperties(main) {
  if (!guard()) return;
  const props = await api.get('/api/host/properties');
  main.innerHTML = nav('#/host/properties') + `<div class="row between" style="margin-bottom:12px"><span class="muted">${plural(props.length, 'объект', 'объекта', 'объектов')}</span><a href="#/host/reviews">Отзывы гостей</a></div>
    <div class="blist">${props.map((p) => `<div class="card pcard"><img src="${esc(p.photos[0])}" alt="">
      <div><div class="row between"><b>${esc(p.name)}</b><label class="switch small"><input type="checkbox" data-toggle="${p.id}" ${p.booking_enabled ? 'checked' : ''}>Бронирование</label></div>
      <div class="small muted">${esc(p.city)}, ${esc(p.district)} · ${money(p.prices.price_daily)} / сутки${p.prices.price_weekend ? ` · пт и сб ${money(p.prices.price_weekend)}` : ''}</div>
      <div class="row small" style="margin-top:6px">${p.free_today ? '<span class="tag green">Свободно сегодня</span>' : '<span class="tag">Занято сегодня</span>'}${p.closed_until ? `<span class="tag red">Закрыт до ${fmtDayShort(p.closed_until)}</span>` : ''}${p.instant_booking ? '<span class="tag blue">Мгновенная бронь</span>' : ''}${p.rating ? `<span>★ ${String(p.rating).replace('.', ',')} (${p.reviews})</span>` : ''}</div>
      <div class="small" style="margin-top:4px">${p.next_booking ? `Следующая бронь: <a href="#/host/bookings/${p.next_booking.id}">${esc(p.next_booking.guest || 'без имени')}, ${esc(p.next_booking.when)}</a>` : 'Ближайших броней нет'}</div>
      <div class="row" style="margin-top:8px"><a class="btn ghost small" href="#/host/calendar">Календарь</a><a class="btn ghost small" href="#/host/properties/${p.id}">Цены и настройки</a>${p.listings[0] ? `<a class="btn ghost small" href="#/l/${p.listings[0].id}">Как видит гость</a>` : ''}</div></div></div>`).join('')}</div>`;
  $$('[data-toggle]').forEach((c) => { c.onchange = async () => { try { await api.patch(`/api/host/properties/${c.dataset.toggle}`, { booking_enabled: c.checked }); toast(c.checked ? 'Бронирование включено' : 'Бронирование выключено: объявление осталось, бронь недоступна'); } catch (err) { toast(err.message); c.checked = !c.checked; } }; });
}

export async function renderProperty(main, id) {
  if (!guard()) return;
  const props = await api.get('/api/host/properties');
  const p = props.find((x) => String(x.id) === id);
  if (!p) { main.innerHTML = nav('#/host/properties') + stateView('Объект не найден'); return; }
  const pr = p.prices;
  const num = (name, label, step = 100) => `<label class="field">${label}<input type="number" name="${name}" min="0" step="${step}" value="${pr[name] ?? p[name] ?? 0}"></label>`;
  const today = toIso(new Date());
  main.innerHTML = nav('#/host/properties') + `<div class="crumbs"><a href="#/host/properties">Мои объекты</a> › ${esc(p.name)}</div>
    <div class="listing" style="margin-top:0"><form id="pf" class="stack">
      <h2>${esc(p.name)}</h2>
      <label class="switch"><input type="checkbox" name="booking_enabled" ${p.booking_enabled ? 'checked' : ''}>Подключить бронирование</label>
      <label class="switch"><input type="checkbox" name="instant_booking" ${p.instant_booking ? 'checked' : ''}>Мгновенное подтверждение (без заявки)</label>
      <h3>Основные цены</h3><div class="grid3">${num('price_daily', 'Сутки, сом')}${num('price_weekend', 'Ночь пт и сб, сом')}${num('deposit', 'Залог, сом')}</div>
      <h3>Заселение</h3><div class="grid3"><label class="field">Заезд с<input type="time" name="checkin_time" value="${esc(p.checkin_time)}"></label><label class="field">Выезд до<input type="time" name="checkout_time" value="${esc(p.checkout_time)}"></label><label class="field">Уборка между гостями, мин<input type="number" name="cleaning_minutes" min="0" step="30" value="${p.cleaning_minutes}"></label></div>
      <div class="grid2"><label class="field">Гостей максимум<input type="number" name="capacity" min="1" value="${p.capacity}"></label>
        <label class="field">Отмена<select name="cancellation_policy">${[['flexible', 'Гибкая: бесплатно за 24 ч'], ['moderate', 'Умеренная: за 5 дней'], ['strict', 'Строгая: за 14 дней']].map(([k, l]) => `<option value="${k}" ${p.cancellation_policy === k ? 'selected' : ''}>${l}</option>`).join('')}</select></label></div>
      <details class="more"><summary>Другие форматы и скидки</summary><div class="grid3" style="margin-top:10px">
        ${num('price_hourly', 'Почасово, сом/ч')}${num('min_hours', 'Минимум часов', 1)}${num('price_day', 'Днём 10–20, сом')}${num('price_overnight', 'Ночь 22–10, сом')}
        ${num('included_guests', 'Гостей в цене', 1)}${num('extra_guest_fee', 'Доп. гость за ночь')}${num('cleaning_fee', 'Плата за уборку')}
        ${num('weekly_discount_pct', 'Скидка от 7 ночей, %', 1)}${num('longstay_discount_pct', 'Скидка от 28 ночей, %', 1)}${num('lastminute_discount_pct', 'Горящая скидка, %', 1)}
        ${num('early_checkin_fee', 'Ранний заезд, сом')}${num('late_checkout_fee', 'Поздний выезд, сом')}</div></details>
      <details class="more"><summary>Правила и инструкции</summary><label class="field" style="margin-top:8px">Правила<textarea name="rules">${esc(p.rules)}</textarea></label><label class="field">Как заселиться (гость увидит после подтверждения)<textarea name="checkin_instructions">${esc(p.checkin_instructions)}</textarea></label>
        <label class="field" style="max-width:240px">Временно закрыть до<input type="date" name="closed_until" value="${p.closed_until || ''}"></label></details>
      <div id="perr"></div><button class="btn" style="justify-self:start">Сохранить</button>
      <p class="small muted">Новые цены действуют для новых броней. Подтверждённые брони сохраняют свою цену.</p>
    </form>
    <aside class="book-panel stack"><div class="card"><h3>Цены на даты</h3>
      ${p.price_rules.length ? `<ul class="small" style="padding-left:16px">${p.price_rules.map((r) => `<li>${fmtDayShort(r.start)}${r.end !== r.start ? `–${fmtDayShort(r.end)}` : ''}: <b>${money(r.price)}</b> ${esc(r.label || { date: '', holiday: 'праздник', season: 'сезон' }[r.kind])} <button class="btn ghost small" data-del="${r.id}" aria-label="Удалить">×</button></li>`).join('')}</ul>` : '<p class="small muted">Особых цен нет</p>'}
      <button class="btn ghost small" id="addprice">Цена на даты</button>
      <p class="small muted">Приоритет: цена даты → праздник → сезон → выходные → базовая.</p></div>
      <div class="card"><h3>Как увидит гость</h3><div class="grid2"><label class="field">Заезд<input type="date" id="pv-d" value="${addDays(today, 7)}"></label><label class="field">Ночей<input type="number" id="pv-n" min="1" value="2"></label></div><div id="pv" style="margin-top:8px"></div></div></aside></div>`;
  const f = $('#pf');
  f.onsubmit = (e) => {
    e.preventDefault();
    const body = {};
    for (const el of f.elements) {
      if (!el.name) continue;
      if (el.type === 'checkbox') body[el.name] = el.checked;
      else if (el.type === 'number') body[el.name] = Number(el.value);
      else if (el.name === 'closed_until') body[el.name] = el.value || null;
      else body[el.name] = el.value;
    }
    busy(e.submitter, async () => { try { await api.patch(`/api/host/properties/${id}`, body); toast('Сохранено'); preview(); } catch (err) { $('#perr').innerHTML = `<div class="alert err">${esc(err.message)}${err.data.fields ? `: ${esc(Object.keys(err.data.fields).join(', '))}` : ''}</div>`; } });
  };
  $$('[data-del]').forEach((b) => { b.onclick = async () => { await api.del(`/api/host/price-rules/${b.dataset.del}`); renderProperty(main, id); }; });
  $('#addprice').onclick = () => priceSheet({ id: p.id, name: p.name, price: pr.price_daily }, { start: addDays(today, 1) }, () => renderProperty(main, id));
  const preview = async () => {
    try { const q = await api.post(`/api/host/properties/${id}/preview`, { format: 'daily', date: $('#pv-d').value, nights: Number($('#pv-n').value), guests: 2 }); $('#pv').innerHTML = priceLines(q); } catch (err) { $('#pv').innerHTML = `<div class="alert err">${esc(err.message)}</div>`; }
  };
  $('#pv-d').onchange = preview; $('#pv-n').onchange = preview;
  preview();
}

export async function renderReviews(main) {
  if (!guard()) return;
  const items = await api.get('/api/host/reviews');
  main.innerHTML = nav('#/host/reviews') + `<h2>Отзывы гостей</h2><p class="small muted">Отвечать можно на любой отзыв. Оценку и текст гостя изменить нельзя.</p>
    <div class="stack">${items.length ? items.map((r) => `<div class="card"><div class="row between"><b>${esc(r.author)} · ${esc(r.property)}</b><span class="stars">${'★'.repeat(r.rating)}</span></div><p>${esc(r.text)}</p>
    ${r.owner_reply ? `<div class="small"><b>Ваш ответ:</b> ${esc(r.owner_reply)}</div>` : `<form class="row" data-reply="${r.id}"><input name="text" class="grow" maxlength="1000" placeholder="Ответить гостю" required><button class="btn small">Ответить</button></form>`}</div>`).join('') : '<p class="muted">Отзывов пока нет</p>'}</div>`;
  $$('[data-reply]').forEach((form) => { form.onsubmit = (e) => { e.preventDefault(); busy(e.submitter, async () => { await api.post(`/api/host/reviews/${form.dataset.reply}/reply`, { text: form.text.value }); renderReviews(main); }); }; });
}

// «Деньги» — кошелёк хозяина, как личный кабинет на маркетплейсах: где сейчас деньги каждой брони.
export async function renderMoney(main) {
  if (!guard()) return;
  const m = await api.get('/api/host/money');
  const when = (iso) => (iso ? `${fmtDay(dayOf(iso))}, ${hhmm(iso)}` : '');
  const list = (rows, note) => (rows.length ? `<div class="money-list">${rows.map((r) => `<a class="money-row" href="#/host/bookings/${r.booking_id}">
      <span><b>${esc(r.guest)}</b> · ${esc(r.property)}<small>${esc(r.code)} · ${esc(r.stay)}${note(r)}</small></span><b>${money(r.amount)}</b></a>`).join('')}</div>`
    : '<p class="small muted" style="margin:4px 0 0">Пусто</p>');
  main.innerHTML = nav('#/host/money') + `<h2>Деньги</h2>
    <p class="small muted">Гость платит через lalafo. Деньги лежат у lalafo до заезда и ещё 24 часа — потом переходят вам. Демо: настоящих переводов нет.</p>
    <div class="money-tiles">
      <div class="money-tile ok"><span>На вашем балансе</span><b>${money(m.balance)}</b><small>Выплачено по безопасной сделке</small></div>
      <div class="money-tile hold"><span>У lalafo</span><b>${money(m.held)}</b><small>Придут после заезда гостей</small></div>
      <div class="money-tile ${m.frozen ? 'warn' : ''}"><span>Заморожено спором</span><b>${money(m.frozen)}</b><small>Ждём решения поддержки</small></div>
      <div class="money-tile"><span>Ждём оплату</span><b>${money(m.awaiting)}</b><small>Подтверждены, гость ещё не заплатил</small></div>
    </div>
    <button class="btn ghost" disabled title="После интеграции с lalafo">Вывести на карту · после интеграции</button>
    <div class="card"><h3>🛡 У lalafo — придут вам</h3>${list(m.items.held, (r) => ` · переведём ${when(r.when)}`)}</div>
    ${m.items.frozen.length ? `<div class="card"><h3>❄️ Заморожено спором</h3>${list(m.items.frozen, () => ' · ответьте гостю в чате')}</div>` : ''}
    <div class="card"><h3>💳 Ждём оплату</h3>${list(m.items.awaiting, () => ' · нажмите в брони «Запросить оплату»')}</div>
    <div class="card"><h3>✅ Выплачено вам</h3>${list(m.items.released, (r) => (r.when ? ` · ${when(r.when)}` : ''))}</div>
    ${m.items.direct.length ? `<div class="card"><h3>💵 Наличными напрямую</h3><p class="small muted" style="margin:0 0 6px">Без защиты lalafo: деньги сразу у вас.</p>${list(m.items.direct, () => '')}</div>` : ''}`;
}
