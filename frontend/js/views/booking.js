// Бронь глазами гостя: статус, оплата, подтверждение, изменения, отзыв.
import { api } from '../api.js';
import { $, $$, busy, dayOf, esc, fmtDay, hhmm, modal, money, payTag, safeDealHtml, statusTag, toast, DEP_RU } from '../ui.js';
import { session } from '../session.js';
import { calendarHtml } from './listing.js';
import { historyHtml } from './host.js';

const METHOD_HELP = { qr: 'Сканируйте QR в приложении банка', mbank: 'Подтвердите платёж в MBANK', odengi: 'Подтвердите платёж в О!Деньги', visa: 'Введите данные карты на странице банка' };

let shownPay = '';

export async function render(main, id) {
  if (!session.require()) return;
  const b = await api.get(`/api/bookings/${id}`);
  if (b.side === 'host') { location.hash = `#/host/bookings/${id}`; return; }
  const isNew = location.hash.includes('new=1');
  const ok = ['CONFIRMED', 'CHECKED_IN', 'COMPLETED'].includes(b.status);
  const requested = b.payments.filter((p) => p.status === 'requested');
  const mods = b.modifications.filter((m) => m.status === 'pending');

  const back = b.refunded + b.deposit_returned;
  const paidNothing = b.payment_summary.paid === 0 && !back;
  const box = (tone, title, lines) => `<div class="protect ${tone}"><h3>${title}</h3><ul class="small">${lines.filter(Boolean).map((x) => `<li>${x}</li>`).join('')}</ul></div>`;
  let banner = '';
  if (b.status === 'PENDING') banner = box('', '✓ Даты заняты за вами — ждём ответ хозяина', [
    `Хозяин свяжется с вами и подтвердит заявку до <b>${hhmm(b.expires_at)}</b>. В календаре объявления эти даты уже отмечены зелёным.`,
    'Если хозяин откажет или не ответит вовремя — заявка снимется сама, деньги не списываются.',
    'Пока заявка не подтверждена, не переводите предоплату хозяину напрямую.']);
  else if (b.status === 'CONFIRMED') banner = box('', b.payment_status === 'PAID' ? '✓ Бронь подтверждена и оплачена' : '✓ Бронь подтверждена — даты ваши', [
    b.payment_status === 'PAID' ? 'Ждём вас! Адрес и телефон хозяина — ниже.' : (requested.length ? 'Хозяин прислал запрос на оплату ниже.' : 'Хозяин пришлёт запрос на оплату в чат, или оплатите при заселении.'),
    'Если хозяин отменит бронь, вся оплата и залог вернутся вам автоматически.',
    `Отмена с вашей стороны: ${esc(b.cancellation?.policy || 'по правилам объекта')}.`]);
  else if (b.status === 'CHECKED_IN') banner = box('', 'Вы заселились', ['Хорошего отдыха! Вопросы — в чат хозяину.']);
  else if (b.status === 'CANCELLED' && b.cancelled_by === 'host') banner = box('bad', 'Хозяин отменил бронь', [
    back ? `Возврат <b>${money(b.refunded)}</b>${b.deposit_returned ? ` и залог ${money(b.deposit_returned)}` : ''} оформлен полностью (в демо — симуляция).` : 'Вы ничего не платили — списаний не будет.',
    'Причина и свободные варианты у этого хозяина — в чате.',
    `<a href="#/l/${b.listing_id}">Выбрать другие даты</a> или <a href="#/rent">найти похожее жильё</a>.`]);
  else if (b.status === 'CANCELLED') banner = box('warn', 'Вы отменили бронь', [
    back ? `Возвращено ${money(b.refunded)}${b.deposit_returned ? ` и залог ${money(b.deposit_returned)}` : ''}.` : (paidNothing ? 'Вы ничего не платили — списаний нет.' : 'Оплата удержана по правилам отмены.')]);
  else if (b.status === 'REJECTED' || b.status === 'EXPIRED') banner = box('warn', b.status === 'REJECTED' ? 'Хозяин не смог принять заявку' : 'Хозяин не ответил вовремя', [
    'Даты освободились. Деньги не списывались.',
    `<a href="#/l/${b.listing_id}">Посмотреть другие даты</a>`]);
  else if (b.status === 'NO_SHOW') banner = box('bad', 'Хозяин отметил, что вы не приехали', [
    b.dispute ? (b.dispute_result ? `Спор решён поддержкой lalafo: ${b.dispute_result === 'guest' ? 'деньги возвращены вам' : 'деньги переведены хозяину'}.` : `Вы оспорили отметку: «${esc(b.dispute)}». Деньги у lalafo, пока поддержка разбирается.`) : 'Если вы приезжали или хозяин не пустил вас — оспорьте отметку в течение 3 дней. Выплата хозяину будет заморожена до решения.']);
  else if (b.status === 'COMPLETED') banner = box('', 'Проживание завершено', ['Спасибо, что выбрали это жильё!', b.dispute ? (b.dispute_result ? `Ваш спор решён поддержкой lalafo: ${b.dispute_result === 'guest' ? 'деньги возвращены вам' : 'деньги переведены хозяину'}. Подробности — в истории брони.` : `Ваш спор: «${esc(b.dispute)}» — на рассмотрении у поддержки lalafo.`) : '']);
  banner += safeDealHtml(b, 'guest');
  const showCal = b.listing_id && ['PENDING', 'CONFIRMED'].includes(b.status) && b.format !== 'hourly';

  main.innerHTML = `
    <div class="crumbs"><a href="#/me/bookings">Мои бронирования</a> › ${esc(b.code)}</div>
    ${isNew && b.status === 'PENDING' ? '<div class="steps"><span>1. Даты</span>›<span>2. Данные</span>›<b>3. Ответ хозяина и оплата</b></div>' : ''}
    ${banner}
    <div class="listing">
      <div class="stack">
        <div class="pcard"><img src="${esc(b.property.photo)}" alt=""><div><div class="row"><h1 style="margin:0">${esc(b.property.name)}</h1></div>
          <div class="row" style="margin-top:6px">${statusTag(b)} ${payTag(b.payment_status)} <span class="muted small">Бронь ${esc(b.code)}</span></div>
          <div class="small muted" style="margin-top:6px">${esc(b.address)}</div></div></div>
        <div class="card"><dl class="kv">
          <dt>Заезд</dt><dd><b>${fmtDay(dayOf(b.start))}, ${hhmm(b.start)}</b></dd>
          <dt>Выезд</dt><dd><b>${fmtDay(dayOf(b.end))}, ${hhmm(b.end)}</b></dd>
          <dt>Формат</dt><dd>${esc(b.format_label)} · ${b.guests} гост.</dd>
          ${b.arrival_time ? `<dt>Приезд</dt><dd>около ${esc(b.arrival_time)}</dd>` : ''}
          ${b.early_checkin || b.late_checkout ? `<dt>Запросы</dt><dd>${[b.early_checkin && 'ранний заезд', b.late_checkout && 'поздний выезд'].filter(Boolean).join(', ')}</dd>` : ''}
          <dt>Хозяин</dt><dd>${esc(b.owner.name)}${b.owner.phone ? ` · <a href="tel:${esc(b.owner.phone.replace(/\s/g, ''))}">${esc(b.owner.phone)}</a>` : ' · телефон после подтверждения'}</dd>
          <dt>Залог</dt><dd>${b.deposit ? `${money(b.deposit)} · ${DEP_RU[b.deposit_status]}` : 'нет'}</dd></dl></div>
        ${ok ? `<div class="row">
          <a class="btn ghost" href="/api/bookings/${b.id}/calendar.ics" download>Добавить в календарь</a>
          <a class="btn ghost" href="${esc(b.property.map_url)}" target="_blank" rel="noopener">Открыть на карте</a>
          <button class="btn ghost" id="copy">Скопировать адрес</button>
          <button class="btn ghost" id="print">Сохранить подтверждение</button></div>` : ''}
        ${ok && b.checkin_instructions ? `<div class="card"><h3>Как заселиться</h3><p style="margin:0">${esc(b.checkin_instructions)}</p></div>` : ''}
        ${showCal ? '<div class="card"><h3>Ваши даты в календаре</h3><div id="mycal" class="small muted">Загружаем…</div></div>' : ''}
        <div id="mods"></div>
        <div id="review"></div>
        <div class="row">
          <button class="btn ghost" id="chat">Написать хозяину</button>
          ${b.format === 'daily' && ['PENDING', 'CONFIRMED', 'CHECKED_IN'].includes(b.status) ? '<button class="btn ghost" id="change">Перенести или продлить</button>' : ''}
          ${['PENDING', 'CONFIRMED'].includes(b.status) ? '<button class="btn danger" id="cancel">Отменить бронь</button>' : ''}
        </div>
        <details class="more"><summary>История брони</summary>${historyHtml(b.history)}</details>
      </div>
      <aside class="book-panel card"><h2>Стоимость</h2>
        <table class="lines">${b.items.map((i) => `<tr class="${i.amount < 0 ? 'disc' : ''}"><td>${esc(i.label)}</td><td>${i.amount < 0 ? '−' : ''}${money(Math.abs(i.amount))}</td></tr>`).join('')}
        <tr class="total"><td>Проживание</td><td>${money(b.total)}</td></tr>
        ${b.deposit ? `<tr class="dep"><td>Возвратный залог</td><td>${money(b.deposit)}</td></tr>` : ''}
        <tr><td>Оплачено</td><td>${money(b.payment_summary.paid)}</td></tr>
        ${['CANCELLED', 'REJECTED', 'EXPIRED', 'NO_SHOW'].includes(b.status) ? (back ? `<tr><td>Возвращено</td><td>${money(back)}</td></tr>` : '') : `<tr><td><b>Осталось</b></td><td><b>${money(b.payment_summary.remaining)}</b></td></tr>`}</table>
        <p class="small muted">Цена зафиксирована при бронировании и не изменится, даже если хозяин поменяет цены.</p>
        <div id="pay"></div></aside>
    </div>`;

  if (showCal) {
    const ms = dayOf(b.start).slice(0, 8) + '01';
    const months = dayOf(b.end).slice(0, 7) > dayOf(b.start).slice(0, 7) ? 2 : 1;
    api.get(`/api/listings/${b.listing_id}/calendar?start=${ms}&days=${months * 31 + 7}`)
      .then((cal) => { $('#mycal').innerHTML = calendarHtml(cal.days, ms, months); $('#mycal').classList.remove('small', 'muted'); })
      .catch(() => { $('#mycal').textContent = ''; });
  }
  const rel = $('#release');
  if (rel) rel.onclick = () => modal(`<h2>Перевести деньги хозяину?</h2><p class="small">Подтвердите, только если вы заселились и всё как в объявлении. После этого вернуть деньги через lalafo будет нельзя.</p>
    <div class="row" style="margin-top:10px"><button class="btn" id="relgo">Да, всё в порядке</button><button class="btn ghost" data-close>Назад</button></div>`,
  { onOpen: (sh, close) => { $('#relgo', sh).onclick = () => busy($('#relgo', sh), async () => {
    try { await api.post(`/api/bookings/${id}/release`); close(); toast('Готово: деньги переведены хозяину'); render(main, id); } catch (err) { toast(err.message); }
  }); } });
  const disp = $('#dispute');
  if (disp) disp.onclick = () => modal(`<h2>Сообщить о проблеме</h2><p class="small muted">Опишите, что произошло. Хозяин и поддержка lalafo увидят это, деньги останутся у lalafo до решения.</p>
    <label class="field">Что случилось<textarea id="dtext" maxlength="500" placeholder="Например: я приехал в 15:00, хозяин не отвечал на звонки"></textarea></label>
    <div class="row" style="margin-top:10px"><button class="btn" id="dsend">Отправить</button><button class="btn ghost" data-close>Назад</button></div>`,
  { onOpen: (sh, close) => { $('#dsend', sh).onclick = () => busy($('#dsend', sh), async () => {
    try { await api.post(`/api/bookings/${id}/dispute`, { text: $('#dtext', sh).value }); close(); toast('Спор открыт, хозяин уведомлён'); render(main, id); } catch (err) { toast(err.message); }
  }); } });

  // Оплата: запросы хозяина приходят и сюда, и в чат
  if (requested.length) {
    $('#pay').innerHTML = requested.map((p) => `<div class="pay-card"><div class="row between"><b>К оплате: ${p.kind === 'deposit' ? 'залог' : 'аренда'}</b><span class="tag">симуляция</span></div>
      <dl class="kv small" style="margin:8px 0"><dt>Получатель</dt><dd>${esc(b.owner.name)}</dd><dt>Бронь</dt><dd>${esc(b.code)}</dd><dt>Сумма</dt><dd><b>${money(p.amount)}</b></dd><dt>Способ</dt><dd>${esc(p.method_label)}</dd></dl>
      <div class="small muted">${esc(METHOD_HELP[p.method] || '')}. В прототипе банк не подключён: выберите результат.</div>
      <div class="row" style="margin-top:8px"><button class="btn" data-pay="${p.id}" data-ok="1">Оплатить ${money(p.amount)}</button><button class="btn fail small" data-pay="${p.id}" data-ok="0" title="Симуляция: банк отклонил платёж">Произошла ошибка</button></div></div>`).join('');
    // Пришли по ссылке «Открыть бронь» из запроса на оплату — сразу показываем кнопку «Оплатить» (один раз).
    const key = `${id}:${requested.map((p) => p.id).join(',')}`;
    if (shownPay !== key) {
      shownPay = key;
      const card = $('#pay .pay-card');
      setTimeout(() => { card.scrollIntoView({ behavior: 'smooth', block: 'center' }); card.classList.add('flash-tile'); }, 150);
    }
    $$('[data-pay]').forEach((btn) => { btn.onclick = () => busy(btn, async () => {
      try {
        const res = await api.post(`/api/payments/${btn.dataset.pay}/pay`, { success: btn.dataset.ok === '1' });
        toast(btn.dataset.ok === '1' ? 'Оплата прошла' : 'Оплата не прошла — попробуйте снова');
        render(main, id); void res;
      } catch (err) { toast(err.message); }
    }); });
  } else if (b.payment_status !== 'PAID' && b.payment_status !== 'REFUNDED' && ['PENDING', 'CONFIRMED', 'CHECKED_IN'].includes(b.status)) {
    // Кнопки «Оплатить» пока нет: объясняем почему и что делать, а не оставляем гостя гадать.
    const waitText = b.status === 'PENDING'
      ? 'Сначала хозяин подтвердит заявку — потом пришлёт запрос на оплату, и здесь появится кнопка «Оплатить».'
      : 'Хозяин ещё не прислал запрос на оплату. Как только пришлёт — здесь появится кнопка «Оплатить», и Lala AI сразу напишет вам.';
    $('#pay').innerHTML = `<div class="pay-card"><div class="row between"><b>Оплата</b><span class="tag">ждём хозяина</span></div>
      <p class="small muted" style="margin:6px 0 10px">${waitText} Переводить деньги хозяину напрямую не нужно.</p>
      ${b.status === 'PENDING' ? '' : '<button class="btn ghost small" id="ask-pay">Попросить запрос на оплату в чате</button>'}</div>`;
    const ask = $('#ask-pay');
    if (ask) ask.onclick = () => busy(ask, async () => {
      try {
        const c = await api.post(`/api/listings/${b.listing_id}/conversation`);
        // Зовём хозяина (ему придёт уведомление), потом пишем просьбу — Lala в этом чате уже не перебивает.
        await api.post(`/api/conversations/${c.id}/call-host`).catch(() => {});
        await api.post(`/api/conversations/${c.id}/messages`, { text: `Здравствуйте! Пришлите, пожалуйста, запрос на оплату по брони ${b.code} — хочу оплатить через lalafo.` });
        toast('Попросили хозяина прислать запрос на оплату');
        location.hash = `#/chat/${c.id}`;
      } catch (err) { toast(err.message); }
    });
  }

  if (mods.length) {
    $('#mods').innerHTML = mods.map((m) => `<div class="card"><b>${m.proposed_by === 'host' ? 'Хозяин предлагает изменить бронь' : 'Вы запросили изменение'}</b>
      <div style="margin:6px 0">${esc(m.property_name)}: ${fmtDay(dayOf(m.start))} ${hhmm(m.start)} → ${fmtDay(dayOf(m.end))} ${hhmm(m.end)} · <b>${money(m.total)}</b></div>
      ${m.note ? `<div class="small muted">${esc(m.note)}</div>` : ''}
      ${m.proposed_by === 'host' ? `<div class="row" style="margin-top:8px"><button class="btn" data-mod="${m.id}" data-a="1">Согласиться</button><button class="btn ghost" data-mod="${m.id}" data-a="0">Отказаться</button></div>` : '<div class="small muted">Ждём ответа хозяина. До его согласия бронь не меняется.</div>'}</div>`).join('');
    $$('[data-mod]').forEach((btn) => { btn.onclick = () => busy(btn, async () => {
      try { await api.post(`/api/modifications/${btn.dataset.mod}/answer`, { accept: btn.dataset.a === '1' }); render(main, id); } catch (err) { toast(err.message); }
    }); });
  }

  if (b.can_review) {
    $('#review').innerHTML = `<form class="card stack" id="rf"><h3>Оцените проживание</h3><div class="row" role="radiogroup" aria-label="Оценка">${[1, 2, 3, 4, 5].map((n) => `<label class="chip"><input type="radio" name="rating" value="${n}" ${n === 5 ? 'checked' : ''} style="min-height:0">${'★'.repeat(n)}</label>`).join('')}</div>
      <textarea name="text" maxlength="2000" placeholder="Что понравилось, что можно улучшить"></textarea><button class="btn">Оставить отзыв</button></form>`;
    $('#rf').onsubmit = (e) => { e.preventDefault(); const f = new FormData(e.target); busy(e.submitter, async () => {
      try { await api.post(`/api/bookings/${id}/review`, { rating: Number(f.get('rating')), text: f.get('text') }); toast('Спасибо за отзыв!'); render(main, id); } catch (err) { toast(err.message); }
    }); };
  } else if (b.reviewed) $('#review').innerHTML = '<div class="small muted">Вы оставили отзыв об этом проживании.</div>';

  const copy = $('#copy'); if (copy) copy.onclick = async () => { try { await navigator.clipboard.writeText(b.address); toast('Адрес скопирован'); } catch { toast(b.address); } };
  const print = $('#print'); if (print) print.onclick = () => window.print();
  $('#chat').onclick = async () => { const c = await api.post(`/api/listings/${b.listing_id}/conversation`); location.hash = `#/chat/${c.id}`; };
  const cancel = $('#cancel');
  if (cancel) cancel.onclick = () => {
    const t = b.cancellation;
    modal(`<h2>Отменить бронь ${esc(b.code)}?</h2><p>${esc(t.policy)}</p>
      <div class="alert ${t.free ? 'ok' : 'warn'}">${t.free ? 'Отмена сейчас бесплатная.' : `По правилам будет удержано ${money(t.penalty)}.`}${b.payment_summary.paid ? ' Остальное вернётся тем же способом.' : ''}</div>
      <label class="field" style="margin-top:10px">Причина (необязательно)<input id="reason" maxlength="200"></label>
      <div class="row" style="margin-top:14px"><button class="btn danger" id="do">Отменить бронь</button><button class="btn ghost" data-close>Не отменять</button></div>`,
    { onOpen: (s, close) => { $('#do', s).onclick = () => busy($('#do', s), async () => { try { await api.post(`/api/bookings/${id}/cancel`, { reason: $('#reason', s).value }); close(); toast('Бронь отменена'); render(main, id); } catch (err) { toast(err.message); } }); } });
  };
  const change = $('#change');
  if (change) change.onclick = () => modal(`<h2>Изменить даты</h2><p class="small muted">Хозяин увидит запрос и новую цену. Пока он не согласится, бронь остаётся прежней.</p>
    <div class="seg" style="margin-bottom:10px"><button type="button" class="on" data-k="extend">Продлить</button><button type="button" data-k="change_dates">Другие даты</button></div>
    <div class="grid2"><label class="field">Заезд<input type="date" id="cd" value="${dayOf(b.start)}"></label><label class="field">Выезд<input type="date" id="co" value="${dayOf(b.end)}"></label></div>
    <label class="field" style="margin-top:8px">Комментарий<input id="cn" maxlength="200"></label>
    <div id="cerr" style="margin-top:8px"></div><div class="row" style="margin-top:12px"><button class="btn" id="send">Отправить запрос</button><button class="btn ghost" data-close>Отмена</button></div>`,
  { onOpen: (s, close) => {
    let kind = 'extend';
    const cd = $('#cd', s); cd.disabled = true;
    $$('[data-k]', s).forEach((x) => { x.onclick = () => { kind = x.dataset.k; $$('[data-k]', s).forEach((y) => y.classList.toggle('on', y === x)); cd.disabled = kind === 'extend'; }; });
    $('#send', s).onclick = () => busy($('#send', s), async () => {
      const start = kind === 'extend' ? dayOf(b.start) : cd.value;
      const nights = Math.round((new Date($('#co', s).value) - new Date(start)) / 864e5);
      try { await api.post(`/api/bookings/${id}/changes`, { kind, date: start, nights, note: $('#cn', s).value }); close(); toast('Запрос отправлен хозяину'); render(main, id); } catch (err) { $('#cerr', s).innerHTML = `<div class="alert err">${esc(err.message)}</div>`; }
    });
  } });
}
