// Страница объявления: галерея, календарь доступности, расчёт цены сервером, панель брони.
import { api } from '../api.js';
import { $, $$, MONTHS_NOM, WD, addDays, busy, diffDays, esc, fmtDay, icons, modal, money, plural, prefs, priceLines, stars, toDate, toIso, toast } from '../ui.js';
import { session } from '../session.js';

const STATE_RU = { available: 'свободно', booked: 'занято', pending: 'ждёт подтверждения', blocked: 'закрыто хозяином', past: 'прошло', closed: 'закрыто', partial: 'занято частично', cleaning: 'уборка', checked_in: 'занято', mine: 'ваша бронь', mine_pending: 'ваша заявка — ждёт хозяина' };

// Отмеченные ночи → непрерывные отрезки: каждый отрезок — отдельная бронь (как места в кино).
export function nightRuns(picked) {
  const runs = [];
  for (const d of [...picked].sort()) {
    const last = runs[runs.length - 1];
    if (last && last.end === d) last.end = addDays(d, 1);
    else runs.push({ start: d, end: addDays(d, 1) });
  }
  return runs;
}

export function calendarHtml(days, monthStart, months, sel = {}) {
  const byDate = Object.fromEntries(days.map((d) => [d.date, d]));
  const today = days.find((d) => d.state !== 'past')?.date;
  let html = '<div class="cal-months">';
  for (let m = 0; m < months; m++) {
    const first = toDate(monthStart); first.setMonth(first.getMonth() + m);
    const y = first.getFullYear(), mo = first.getMonth();
    const count = new Date(y, mo + 1, 0).getDate();
    const pad = (first.getDay() + 6) % 7;
    html += `<div><div style="font-weight:600;margin-bottom:6px">${MONTHS_NOM[mo]} ${y}</div><div class="cal">${WD.map((w) => `<div class="wd">${w}</div>`).join('')}${'<div class="day pad"></div>'.repeat(pad)}`;
    for (let d = 1; d <= count; d++) {
      const iso = toIso(new Date(y, mo, d));
      const info = byDate[iso] || { state: 'past', price: 0 };
      let cls = info.state;
      if (sel.picked) { if (sel.picked.has(iso)) cls += ' sel'; } else if (sel.start && iso === sel.start) cls += ' sel';
      else if (!sel.picked && sel.end && iso === addDays(sel.end, -1) && sel.start) cls += ' sel';
      else if (!sel.picked && sel.start && sel.end && iso > sel.start && iso < sel.end) cls += ' inrange';
      if (iso === today) cls += ' today';
      const clickable = info.state === 'available';
      const mine = info.mine ? `data-mine="${info.mine.id}"` : '';
      const tip = { pending: 'заявка', mine: 'ваша', mine_pending: 'ждёт' }[info.state] || '';
      html += `<button type="button" class="day ${cls}" data-date="${iso}" ${mine} ${clickable || mine ? '' : 'aria-disabled="true"'} aria-label="${fmtDay(iso)}: ${STATE_RU[info.state] || info.state}${clickable ? `, ${info.price} сом` : ''}">${d}<small>${clickable ? info.price.toLocaleString('ru-RU') : tip}</small></button>`;
    }
    html += '</div></div>';
  }
  return `${html}</div><div class="legend"><span><i style="background:#fff"></i>свободно</span><span><i class="busy"></i>занято</span><span><i class="wait"></i>ждёт подтверждения хозяина</span><span><i style="background:var(--green)"></i>выбрано сейчас</span>${days.some((x) => x.state === 'partial') ? '<span><i class="part"></i>занято на часть дня</span>' : ''}${days.some((x) => x.mine) ? '<span><i class="mine"></i>ваша бронь</span><span><i class="mine_pending"></i>ваша заявка ждёт хозяина</span>' : ''}</div>`;
}

export async function render(main, id) {
  const params = new URLSearchParams(location.hash.split('?')[1] || '');
  const data = await api.get(`/api/listings/${id}`);
  const p = data.property;
  const draftKey = `draft:${id}`;
  const draft = prefs.get(draftKey, {});
  const st = {
    format: params.get('format') && data.formats.some((f) => f.code === params.get('format')) ? params.get('format') : (draft.format || data.formats[0]?.code || 'daily'),
    start: params.get('check_in') || draft.start || null,
    end: params.get('check_out') || draft.end || null,
    guests: Number(params.get('guests') || draft.guests || 1),
    startTime: draft.startTime || null, hours: draft.hours || 2,
    early: false, late: false, quote: null, error: null,
  };
  if (st.format !== 'daily') st.end = null;
  st.picked = new Set();
  // Сохранённые даты из прошлого визита могли устареть — не подставляем прошедшие.
  const todayStr = toIso(new Date());
  if (st.start && st.start < todayStr) { st.start = null; st.end = null; }
  if (st.format === 'daily' && st.start && st.end) for (let d = st.start; d < st.end; d = addDays(d, 1)) st.picked.add(d);
  const recent = prefs.get('recent', []).filter((r) => r.id !== data.id);
  prefs.set('recent', [{ id: data.id, name: data.name }, ...recent].slice(0, 6));

  const todayIso = toIso(new Date());
  let monthStart = (st.start || todayIso).slice(0, 8) + '01';
  const months = window.matchMedia('(max-width: 900px)').matches ? 1 : 2;

  main.innerHTML = `
    <div class="crumbs"><a href="#/search">Посуточная аренда</a> › ${esc(p.district)} › ${esc(data.name)}</div>
    <div class="row between"><h1 style="margin:0">${esc(data.title)}</h1>
      <div class="row"><button class="icon-btn fav ${data.favorite ? 'on' : ''}" id="fav" aria-label="В избранное">${icons.heart}</button></div></div>
    <div class="row small muted" style="margin:6px 0 14px">${stars(data.rating)} ${data.reviews ? `· <a href="#" data-goto="reviews">${plural(data.reviews, 'отзыв', 'отзыва', 'отзывов')}</a>` : ''} · ${esc(p.city)}, ${esc(p.district)} · <a href="${esc(p.map_url)}" target="_blank" rel="noopener">На карте</a></div>
    <nav class="anchors" id="anchors" aria-label="Разделы объявления">
      <button data-goto="gallery"><span aria-hidden="true">📷</span>Фото</button><button data-goto="cal-title"><span aria-hidden="true">📅</span>Даты и цена</button><button data-goto="amen-title"><span aria-hidden="true">✓</span>Удобства</button><button data-goto="rules"><span aria-hidden="true">📋</span>Правила</button><button data-goto="reviews"><span aria-hidden="true">⭐</span>Отзывы${data.reviews ? ` · ${data.reviews}` : ''}</button><button data-goto="host-block"><span aria-hidden="true">👤</span>Хозяин</button>
    </nav>
    <div class="gallery" id="gallery">${p.photos.slice(0, 5).map((src, i) => `<img src="${esc(src)}" alt="${esc(data.name)}, фото ${i + 1}" data-i="${i}">`).join('')}</div>
    <div class="listing">
      <div>
        <div class="row" style="gap:16px;font-size:15px"><b>${plural(p.rooms, 'комната', 'комнаты', 'комнат')}</b>${p.area_m2 ? `<span>${p.area_m2} м²</span>` : ''}<span>до ${plural(p.capacity, 'гостя', 'гостей', 'гостей')}</span><span>заезд с ${esc(p.checkin_time)}, выезд до ${esc(p.checkout_time)}</span></div>
        <hr>
        <div class="protect"><h3>Защита брони на lalafo</h3><ul class="small">
          <li>Пока хозяин отвечает, даты удержаны за вами — в календаре они станут зелёными.</li>
          <li>Если хозяин откажет или отменит бронь — оплата возвращается полностью, залог тоже.</li>
          <li>Платите только кнопкой в брони. Не переводите предоплату хозяину напрямую до подтверждения.</li></ul></div>
        <hr>
        <div class="row" style="gap:12px" id="host-block"><div class="logo-mark" style="width:44px;height:44px;border-radius:50%">${esc(data.owner.name[0])}</div><div><b>${esc(data.owner.name)}</b><div class="small muted">Хозяин · на lalafo с ${data.owner.since} года · ${plural(data.owner.properties, 'объект', 'объекта', 'объектов')}</div><div class="small ${data.owner.cancellations_year ? 'warn-text' : 'muted'}">${data.owner.cancellations_year ? `Отменил ${plural(data.owner.cancellations_year, 'бронь', 'брони', 'броней')} гостей за год` : 'Не отменял брони гостей за последний год'}</div></div>
          <div class="grow"></div>${data.is_owner ? '<a class="btn ghost" href="#/host/properties/' + p.id + '">Управлять</a>' : '<button class="btn ghost" id="write">Написать в чат</button>'}</div>
        <hr>
        <p style="white-space:pre-line">${esc(p.description)}</p>
        <h2 id="amen-title">Удобства</h2><div class="amen">${p.amenities.map((a) => `<span>${esc(a.label)}</span>`).join('')}</div>
        <h2 style="margin-top:24px" id="cal-title">Свободные даты</h2>
        <p class="small muted" style="margin:-4px 0 10px">${st.format === 'daily' ? 'Отмечайте ночи, как места в кино: нажали — ночь ваша, нажали ещё раз — снята. Под числом — цена ночи, сумма считается сразу.' : 'Нажмите день, затем выберите свободный час.'}</p>
        <div class="cal-head"><button class="btn ghost small" id="prev" aria-label="Предыдущий месяц">‹</button><span class="small muted" id="cal-hint"></span><button class="btn ghost small" id="next" aria-label="Следующий месяц">›</button></div>
        <div id="cal"></div>
        <div id="slots" style="margin-top:12px"></div>
        <details class="more" open id="rules"><summary>Заселение и правила</summary><dl class="kv" style="margin-top:10px"><dt>Заезд</dt><dd>с ${esc(p.checkin_time)}</dd><dt>Выезд</dt><dd>до ${esc(p.checkout_time)}</dd><dt>Правила</dt><dd>${esc(p.rules || 'Особых правил нет')}</dd><dt>Залог</dt><dd>${p.deposit ? `${money(p.deposit)}, возвращается при выезде` : 'Без залога'}</dd></dl></details>
        <details class="more"><summary>Условия отмены</summary><p>${esc(p.cancellation_text)}</p></details>
        <details class="more"><summary>Как проходит бронирование</summary><p>${p.instant_booking ? 'Мгновенное бронирование: подтверждение приходит сразу.' : 'Вы отправляете заявку, даты держатся за вами 30 минут. Хозяин подтверждает — и в чате появляется запрос на оплату.'} Оплата: QR, MBANK, О!Деньги или при заселении (в прототипе — симуляция).</p></details>
        <h2 id="reviews" style="margin-top:24px">Отзывы ${data.reviews ? `· ${stars(data.rating)} · ${data.reviews}` : ''}</h2>
        <p class="small muted">Отзывы оставляют только гости, которые прожили здесь по брони на lalafo.</p>
        <div class="stack" id="review-list">${data.reviews_list.length ? data.reviews_list.map(reviewHtml).join('') : '<p class="muted">Пока нет отзывов.</p>'}</div>
        ${data.external_rating ? `<div class="card small" style="margin-top:12px"><b>Рейтинг на ${esc(data.external_rating.source)}:</b> ★ ${String(data.external_rating.rating).replace('.', ',')} (${data.external_rating.count}) <span class="tag">макет: интеграции нет</span><div class="muted">Внешние оценки показываются отдельно и не смешиваются с отзывами lalafo.</div></div>` : ''}
        ${data.other_listings.length ? `<h2 style="margin-top:24px">Другие объекты хозяина</h2><div class="row">${data.other_listings.map((o) => `<a class="chip" href="#/l/${o.id}">${esc(o.title)}</a>`).join('')}</div>` : ''}
      </div>
      <aside class="book-panel card" id="panel" aria-label="Бронирование"></aside>
    </div>
    <div class="mobile-bar" id="mbar"></div>`;

  const panel = $('#panel');

  async function loadCalendar() {
    $('#cal').innerHTML = '<div class="skeleton" style="height:260px"></div>';
    const cal = await api.get(`/api/listings/${id}/calendar?start=${monthStart}&days=${months * 31 + 7}`);
    st.days = cal.days;
    drawCalendar();
  }
  function drawCalendar() {
    $('#cal').innerHTML = calendarHtml(st.days, monthStart, months, st.format === 'daily' ? { picked: st.picked } : { start: st.start });
    const n = st.picked.size, runs = nightRuns(st.picked);
    $('#cal-hint').innerHTML = st.format === 'daily'
      ? (!n ? 'Нажмите ночи, которые хотите забрать' : `Выбрано ${plural(n, 'ночь', 'ночи', 'ночей')}${runs.length > 1 ? ` · ${runs.length} брони` : ''} · <button type="button" class="linkbtn" id="clear-pick">очистить</button>`)
      : (st.start ? fmtDay(st.start) : 'Выберите день');
    const clr = $('#clear-pick'); if (clr) clr.onclick = () => { st.picked.clear(); st.start = st.end = null; drawCalendar(); requestQuote(); };
    $('#prev').disabled = monthStart <= todayIso.slice(0, 8) + '01';
    $('#next').disabled = monthStart >= addMonth(todayIso.slice(0, 8) + '01', 12 - months);
  }
  async function loadSlots() {
    const box = $('#slots');
    if (st.format !== 'hourly' || !st.start) { box.innerHTML = ''; return; }
    const res = await api.get(`/api/listings/${id}/slots?day=${st.start}`);
    box.innerHTML = `<h3>Свободное время ${fmtDay(st.start)}</h3><div class="slots">${res.slots.map((s) => `<button type="button" class="slot ${s.state === 'available' ? '' : 'busy'} ${st.startTime === s.hour ? 'sel' : ''}" data-slot="${s.hour}" ${s.state === 'available' ? '' : 'disabled'} aria-label="${s.hour} ${s.state === 'available' ? 'свободно' : 'занято'}">${s.hour}</button>`).join('')}</div>`;
    $$('[data-slot]', box).forEach((b) => { b.onclick = () => { st.startTime = b.dataset.slot; loadSlots(); requestQuote(); }; });
  }

  function stayBody() {
    const body = { format: st.format, date: st.start, guests: st.guests, early_checkin: st.early, late_checkout: st.late };
    if (st.format === 'daily') body.nights = diffDays(st.start, st.end);
    if (st.format === 'hourly') { body.start_time = st.startTime; body.hours = st.hours; }
    return body;
  }
  const ready = () => (st.format === 'daily' ? st.picked.size > 0 : st.start && (st.format !== 'hourly' || st.startTime));

  let quoteSeq = 0;
  async function requestQuote() {
    prefs.set(draftKey, { format: st.format, start: st.start, end: st.end, guests: st.guests, startTime: st.startTime, hours: st.hours });
    st.quote = null; st.error = null;
    if (!ready()) { drawPanel(); return; }
    const seq = ++quoteSeq;
    drawPanel(true);
    try {
      let q;
      const runs = st.format === 'daily' ? nightRuns(st.picked) : [];
      if (runs.length > 1) {
        // Несколько отрезков — несколько броней: считаем каждую на сервере и складываем.
        const parts = await Promise.all(runs.map((r) => api.post(`/api/listings/${id}/quote`, { ...stayBody(), date: r.start, nights: diffDays(r.start, r.end) })));
        const busyPart = parts.find((x) => !x.available);
        q = busyPart || {
          available: true, multi: parts.length, parts, runs,
          total: parts.reduce((a, x) => a + x.total, 0), deposit: parts.reduce((a, x) => a + x.deposit, 0),
          lines: parts.map((x, i) => ({ label: `Бронь ${i + 1}: ${fmtDay(runs[i].start)} → ${fmtDay(runs[i].end)}`, amount: x.total, kind: 'night' })),
        };
      } else {
        q = await api.post(`/api/listings/${id}/quote`, stayBody());
      }
      if (seq !== quoteSeq) return;
      st.quote = q;
    } catch (err) { if (seq === quoteSeq) st.error = err.message; }
    drawPanel();
  }

  function drawPanel(loading = false) {
    const fmt = data.formats.find((f) => f.code === st.format);
    const q = st.quote;
    const unit = { daily: 'сутки', hourly: 'час', day: 'день (10:00–20:00)', overnight: 'ночь (22:00–10:00)' }[st.format];
    let body = `<div class="row between"><div style="font-size:22px;font-weight:700">${money(fmt?.price || data.price_daily)} <span class="small muted" style="font-weight:400">за ${unit}</span></div>${data.instant ? '<span class="tag green">Мгновенно</span>' : ''}</div>`;
    if (data.formats.length > 1) body += `<div class="seg" style="margin-top:12px" role="group" aria-label="Формат аренды">${data.formats.map((f) => `<button type="button" data-fmt="${f.code}" class="${f.code === st.format ? 'on' : ''}">${esc(f.label)}</button>`).join('')}</div>`;
    body += `<div class="grid2" style="margin-top:12px">
      ${st.format === 'daily'
    ? `<div class="field" style="grid-column:1/-1">Ночи<button type="button" class="datebtn ${st.picked.size ? '' : 'empty'}" data-pick="start">${st.picked.size ? nightRuns(st.picked).map((r) => `${fmtDay(r.start)} → ${fmtDay(r.end)}`).join(', ') : 'Отметить в календаре'}</button></div>`
    : `<div class="field">Дата<button type="button" class="datebtn ${st.start ? '' : 'empty'}" data-pick="start">${st.start ? fmtDay(st.start) : 'Выбрать'}</button></div>`}
      ${st.format === 'hourly' ? `<label class="field">Часов<select id="p-hours">${[2, 3, 4, 5, 6, 8, 10, 12].map((h) => `<option ${h === st.hours ? 'selected' : ''}>${h}</option>`).join('')}</select></label>` : ''}
      <label class="field">Гостей<select id="p-guests">${Array.from({ length: p.capacity }, (_, i) => `<option ${i + 1 === st.guests ? 'selected' : ''}>${i + 1}</option>`).join('')}</select></label></div>`;
    const lateToday = st.format === 'daily' && st.start && (st.days || []).some((x) => x.date === st.start && x.late_checkin);
    if (lateToday) body += '<div class="small" style="margin-top:6px;color:var(--green-dark, #0c5c36)">Сегодня — поздний заезд: обычный заезд с 14:00 уже прошёл, но забронировать на эту ночь можно до 23:00.</div>';
    else if (st.format === 'daily') body += `<div class="small muted" style="margin-top:6px">Заезд с ${esc(p.checkin_time)}, выезд до ${esc(p.checkout_time)}</div>
      <div class="row" style="margin-top:8px">${p.prices.early_checkin_fee || true ? '<label class="check"><input type="checkbox" id="p-early" ' + (st.early ? 'checked' : '') + '>Ранний заезд</label>' : ''}<label class="check"><input type="checkbox" id="p-late" ${st.late ? 'checked' : ''}>Поздний выезд</label></div>`;
    if (st.format === 'hourly' && st.start && !st.startTime) body += '<div class="alert info" style="margin-top:10px">Выберите время начала в календаре слева</div>';
    if (loading) body += '<div class="skeleton" style="height:120px;margin-top:12px"></div>';
    else if (st.error) body += `<div class="alert err" style="margin-top:12px">${esc(st.error)}</div>`;
    else if (q && !q.available) {
      body += `<div class="alert warn" style="margin-top:12px">Эти даты уже заняты.${q.alternatives?.length ? ' Свободно рядом:' : ''}</div>
        <div class="row" style="margin-top:8px">${(q.alternatives || []).map((d) => `<button type="button" class="chip" data-alt="${d}">${fmtDay(d)}</button>`).join('')}</div>
        ${q.alternative_properties?.length ? `<div class="small" style="margin-top:10px">Или другой объект этого хозяина: ${q.alternative_properties.map((o) => `<a href="#/l/${o.listing_id}">${esc(o.name)}</a>`).join(', ')}</div>` : ''}`;
    } else if (q) {
      body += `<div style="margin-top:12px">${priceLines(q)}</div>`;
      if (q.multi) body += `<div class="alert info small" style="margin-top:8px">Ночи идут не подряд — отправим ${plural(q.multi, 'заявку', 'заявки', 'заявок')} сразу, по одной на каждый отрезок. Залог — за каждую бронь.</div>`;
    } else if (!st.start) {
      body += '<p class="small muted" style="margin-top:12px">Выберите даты в календаре — покажем точную цену со всеми сборами.</p>';
    }
    const canBook = q && q.available && !data.is_owner && data.booking_enabled;
    body += `<button class="btn wide" id="book" style="margin-top:14px" ${canBook ? '' : 'disabled'}>${data.instant ? 'Забронировать' : 'Отправить заявку'}</button>
      <p class="small muted" style="text-align:center;margin:8px 0 0">${data.is_owner ? 'Это ваше объявление' : (data.booking_enabled ? 'Деньги сейчас не списываются' : 'Хозяин временно выключил бронирование — напишите в чат')}</p>
      ${data.is_owner ? '' : '<button class="btn ghost wide" id="write2" style="margin-top:8px">Задать вопрос в чате</button>'}`;
    panel.innerHTML = body;
    $('#mbar').innerHTML = `<div class="grow"><b>${q && q.available ? money(q.total + q.deposit) : money(fmt?.price || data.price_daily)}</b><div class="small muted">${q && q.available ? 'всего с залогом' : `за ${unit}`}</div></div><button class="btn" id="mbook" ${canBook || !st.quote ? '' : 'disabled'}>${canBook ? (data.instant ? 'Забронировать' : 'Отправить заявку') : 'Выберите даты'}</button>`;
    bindPanel();
  }

  function bindPanel() {
    $$('[data-fmt]', panel).forEach((b) => { b.onclick = () => { st.format = b.dataset.fmt; st.end = null; st.startTime = null; drawCalendar(); loadSlots(); requestQuote(); }; });
    // Даты выбираются в большом календаре: там видно, что свободно и сколько стоит каждая ночь.
    $$('[data-pick]', panel).forEach((b) => { b.onclick = () => showCalendar(st.format === 'daily' ? 'Отметьте ночи в календаре' : 'Выберите день в календаре'); });
    const hours = $('#p-hours', panel); if (hours) hours.onchange = (e) => { st.hours = Number(e.target.value); requestQuote(); };
    $('#p-guests', panel).onchange = (e) => { st.guests = Number(e.target.value); requestQuote(); };
    const early = $('#p-early', panel); if (early) early.onchange = (e) => { st.early = e.target.checked; requestQuote(); };
    const late = $('#p-late', panel); if (late) late.onchange = (e) => { st.late = e.target.checked; requestQuote(); };
    $$('[data-alt]', panel).forEach((b) => { b.onclick = () => {
      const n = st.picked.size || 1; st.start = b.dataset.alt;
      if (st.format === 'daily') { st.end = addDays(st.start, n); st.picked = new Set(); for (let d = st.start; d < st.end; d = addDays(d, 1)) st.picked.add(d); }
      syncMonth(); requestQuote();
    }; });
    const go = () => {
      if (!session.require(`#/l/${id}`)) return;
      if (st.quote && st.quote.multi) { multiBook(); return; }
      location.hash = `#/checkout/${id}?${new URLSearchParams({ ...stayBody(), early_checkin: st.early ? 1 : '', late_checkout: st.late ? 1 : '' })}`;
    };
    $('#book', panel).onclick = go;
    $('#mbook').onclick = () => (st.quote && st.quote.available ? go() : showCalendar('Выберите даты в календаре'));
    const w2 = $('#write2', panel); if (w2) w2.onclick = openChat;
  }

  // Несколько отрезков ночей — несколько заявок одним действием.
  function multiBook() {
    const q = st.quote; const u = session.user || {};
    modal(`<h2>${data.instant ? 'Забронировать' : 'Отправить заявки на'} ${plural(q.multi, 'отрезок', 'отрезка', 'отрезков')}?</h2>
      <p class="small">${q.runs.map((r, i) => `${i + 1}. ${fmtDay(r.start)} → ${fmtDay(r.end)} — ${money(q.parts[i].total)}`).join('<br>')}</p>
      <label class="field">Имя<input id="mb-name" value="${esc(u.name || '')}" maxlength="80"></label>
      <label class="field">Телефон<input id="mb-phone" value="${esc(u.phone || '')}" placeholder="+996 555 123 456"></label>
      <div id="mb-err"></div>
      <div class="row" style="margin-top:12px"><button class="btn" id="mb-go">${data.instant ? 'Забронировать' : 'Отправить'} · ${money(q.total + q.deposit)}</button><button class="btn ghost" data-close>Назад</button></div>`,
    { onOpen: (sh, close) => { $('#mb-go', sh).onclick = () => busy($('#mb-go', sh), async () => {
      const name = $('#mb-name', sh).value.trim(); const raw = $('#mb-phone', sh).value.replace(/[^\d+]/g, '');
      if (!name || !/^\+996\d{9}$/.test(raw)) { $('#mb-err', sh).innerHTML = '<div class="alert err">Укажите имя и телефон в формате +996 555 123 456</div>'; return; }
      const phone = `+996 ${raw.slice(4, 7)} ${raw.slice(7, 10)} ${raw.slice(10)}`;
      const made = [];
      for (const [i, r] of q.runs.entries()) {
        try {
          made.push(await api.post(`/api/listings/${id}/bookings`, { ...stayBody(), date: r.start, nights: diffDays(r.start, r.end), name, phone, expected_total: q.parts[i].total, request_key: crypto.randomUUID() }));
        } catch (err) { $('#mb-err', sh).innerHTML = `<div class="alert err">${esc(fmtDay(r.start))}: ${esc(err.message)}${made.length ? ` Остальные (${made.length}) отправлены.` : ''}</div>`; return; }
      }
      close(); prefs.set(draftKey, null); toast(`Отправлено: ${plural(made.length, 'заявка', 'заявки', 'заявок')}`);
      location.hash = '#/me/bookings';
    }); } });
  }

  function showCalendar(text) {
    const box = $('.cal-wrap') || $('#cal');
    box.scrollIntoView({ behavior: 'smooth', block: 'center' });
    box.classList.remove('flash'); void box.offsetWidth; box.classList.add('flash');
    toast(text);
  }

  function syncMonth() {
    const m = (st.start || todayIso).slice(0, 8) + '01';
    if (m !== monthStart && !(months === 2 && m === addMonth(monthStart, 1))) { monthStart = m; loadCalendar(); } else drawCalendar();
  }
  const addMonth = (iso, n) => { const d = toDate(iso); d.setMonth(d.getMonth() + n); return toIso(d).slice(0, 8) + '01'; };

  $('#cal').addEventListener('click', (e) => {
    const b = e.target.closest('.day[data-date]');
    if (b && b.dataset.mine) { location.hash = `#/booking/${b.dataset.mine}`; return; }
    if (!b || b.getAttribute('aria-disabled')) return;
    const d = b.dataset.date;
    if (st.format !== 'daily') { st.start = d; st.startTime = null; drawCalendar(); loadSlots(); requestQuote(); return; }
    // Как места в кино: нажали — ночь выбрана, нажали ещё раз — снята.
    if (st.picked.has(d)) st.picked.delete(d);
    else if (st.picked.size >= 60) { toast('Не больше 60 ночей за раз'); return; }
    else st.picked.add(d);
    const first = nightRuns(st.picked)[0];
    st.start = first ? first.start : null; st.end = first ? first.end : null;
    drawCalendar(); requestQuote();
  });
  $('#prev').onclick = () => { monthStart = addMonth(monthStart, -1); loadCalendar(); };
  $('#next').onclick = () => { monthStart = addMonth(monthStart, 1); loadCalendar(); };
  // Свайп по календарю на телефоне: влево — следующий месяц, вправо — предыдущий.
  let touchX = null;
  $('#cal').addEventListener('touchstart', (e) => { touchX = e.touches[0].clientX; }, { passive: true });
  $('#cal').addEventListener('touchend', (e) => {
    if (touchX === null) return;
    const dx = e.changedTouches[0].clientX - touchX; touchX = null;
    if (Math.abs(dx) < 50) return;
    const btn = dx < 0 ? $('#next') : $('#prev');
    if (!btn.disabled) btn.click();
  }, { passive: true });

  async function openChat() {
    if (!session.require(`#/l/${id}`)) return;
    try { const c = await api.post(`/api/listings/${id}/conversation`); location.hash = `#/chat/${c.id}`; } catch (err) { toast(err.message); }
  }
  const write = $('#write'); if (write) write.onclick = openChat;
  $('#fav').onclick = async () => {
    if (!session.require()) return;
    const r = await api.post(`/api/listings/${id}/favorite`);
    $('#fav').classList.toggle('on', r.favorite);
    toast(r.favorite ? 'Добавлено в избранное' : 'Убрано из избранного');
  };
  // Навигация по разделам: кнопки вверху страницы, подсвечивается раздел, который сейчас на экране.
  main.addEventListener('click', (e) => {
    const g = e.target.closest('[data-goto]');
    if (!g) return;
    e.preventDefault();
    const el = document.getElementById(g.dataset.goto);
    if (el) window.scrollTo({ top: el.getBoundingClientRect().top + window.scrollY - (innerWidth > 1100 ? 130 : innerWidth > 760 ? 185 : 125), behavior: 'smooth' });
  });
  const anchorIds = ['gallery', 'cal-title', 'amen-title', 'rules', 'reviews', 'host-block'];
  const spy = () => {
    let cur = anchorIds[0], best = -Infinity;
    for (const aid of anchorIds) {
      const el = document.getElementById(aid); if (!el) continue;
      const t = el.getBoundingClientRect().top;
      if (t < 200 && t > best) { best = t; cur = aid; }
    }
    $$('#anchors [data-goto]').forEach((b) => b.classList.toggle('on', b.dataset.goto === cur));
  };
  window.addEventListener('scroll', spy, { passive: true }); spy();
  $('#gallery').onclick = (e) => {
    const img = e.target.closest('img'); if (!img) return;
    let i = Number(img.dataset.i);
    const show = () => { lb.innerHTML = `<img src="${esc(p.photos[i])}" alt="Фото ${i + 1} из ${p.photos.length}">`; };
    const lb = document.createElement('div'); lb.className = 'lightbox'; lb.tabIndex = 0; show(); document.body.append(lb); lb.focus();
    lb.onclick = (ev) => { if (ev.target === lb) lb.remove(); else { i = (i + 1) % p.photos.length; show(); } };
    lb.onkeydown = (ev) => { if (ev.key === 'Escape') lb.remove(); if (ev.key === 'ArrowRight') { i = (i + 1) % p.photos.length; show(); } if (ev.key === 'ArrowLeft') { i = (i - 1 + p.photos.length) % p.photos.length; show(); } };
  };
  $('#review-list').onclick = async (e) => {
    const h = e.target.closest('[data-helpful]'); const r = e.target.closest('[data-report]');
    if (!h && !r) return;
    if (!session.require()) return;
    if (h) { const res = await api.post(`/api/reviews/${h.dataset.helpful}/helpful`); h.textContent = `Полезно · ${res.helpful}`; }
    if (r) modal(`<h2>Пожаловаться на отзыв?</h2><p>Отзыв скроется до проверки модератором.</p><div class="row"><button class="btn danger" id="rep">Пожаловаться</button><button class="btn ghost" data-close>Отмена</button></div>`, { onOpen: (s, close) => { $('#rep', s).onclick = async () => { await api.post(`/api/reviews/${r.dataset.report}/report`); close(); toast('Спасибо, отзыв отправлен на проверку'); r.closest('.card').remove(); }; } });
  };

  await loadCalendar();
  drawPanel();
  loadSlots();
  requestQuote();
  return () => window.removeEventListener('scroll', spy);
}

function reviewHtml(r) {
  return `<div class="card"><div class="row between"><b>${esc(r.author)}</b><span><span class="stars">${'★'.repeat(r.rating)}</span><span style="color:#ddd">${'★'.repeat(5 - r.rating)}</span></span></div>
    <div class="small muted">${r.created_at ? fmtDay(r.created_at.slice(0, 10)) : ''} · <span class="tag green">Проживание подтверждено</span></div>
    <p style="margin:8px 0">${esc(r.text)}</p>
    ${r.owner_reply ? `<div class="small" style="border-left:3px solid var(--line);padding-left:10px"><b>Ответ хозяина:</b> ${esc(r.owner_reply)}</div>` : ''}
    <div class="row small" style="margin-top:8px"><button class="btn ghost small" data-helpful="${r.id}">Полезно · ${r.helpful}</button><button class="btn ghost small" data-report="${r.id}">Пожаловаться</button></div></div>`;
}
