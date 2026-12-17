// Чат lalafo с карточками броней, запросами оплаты, ответами Lala AI за хозяина и шаблонами хозяина.
import { api } from '../api.js';
import { $, $$, busy, esc, hhmm, money, stateView, toast } from '../ui.js';
import { session } from '../session.js';

export async function render(main, convId) {
  if (!session.require()) return;
  const list = await api.get('/api/conversations');
  main.innerHTML = `<h1>Чаты</h1><div class="chat ${convId ? 'has-open' : ''}">
    <div class="chat-list">${list.length ? list.map((c) => `<a href="#/chat/${c.id}" class="${String(c.id) === convId ? 'on' : ''}">
      <div class="row between"><b>${esc(c.property.name)}</b>${c.host_requested && c.side === 'host' ? '<span class="tag amber">Ждёт вас</span>' : ''}</div>
      <div class="small muted">${c.side === 'host' ? 'Гость' : 'Хозяин'}: ${esc(c.other)}</div><div class="small muted" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(c.last)}</div></a>`).join('') : '<div class="state small">Чатов пока нет. Напишите хозяину со страницы объявления.</div>'}</div>
    <div class="chat-main" id="cm">${convId ? '' : stateView('Выберите чат', '')}</div></div>`;
  if (!convId) return;
  let timer;
  const draw = async (data) => {
    const cm = $('#cm');
    const host = data.side === 'host';
    const initial = (data.other || '?').trim().charAt(0).toUpperCase();
    const who = host ? 'Гость' : 'Хозяин';
    // Кто сейчас отвечает гостю — главное, что нужно видеть в чате: Lala AI за хозяина или сам хозяин.
    const status = data.bot_enabled
      ? `<span class="tag">🤖 Сейчас отвечает Lala AI${host ? ' за вас' : ' за хозяина'}</span>`
      : `<span class="tag green">👤 Отвечает ${host ? 'вы' : 'хозяин'}</span>`;
    cm.innerHTML = `<div class="chat-top"><div class="chat-who"><a href="#/chat" class="small back-link">‹</a><span class="avatar ${host ? 'guest' : 'host'}">${esc(initial)}</span>
        <div><b>${esc(data.other)}</b> <span class="small muted">· ${who.toLowerCase()}</span>
        <div class="small muted">${data.listing_id ? `<a href="#/l/${data.listing_id}">${esc(data.property.name)}</a>` : esc(data.property.name)}</div><div style="margin-top:4px">${status}</div></div></div>
      ${host ? `<label class="switch small" title="Lala AI отвечает гостю за вас на типовые вопросы: даты, цена, адрес, заезд, правила"><input type="checkbox" id="bot" ${data.bot_enabled ? 'checked' : ''}>Lala AI отвечает</label>`
        : (data.bot_enabled ? '<button class="btn small" id="call" title="Lala замолчит, а хозяину придёт уведомление">👤 Позвать хозяина</button>' : '')}</div>
      ${!data.messages.length ? `<div class="chat-empty small">${host ? 'Гость ещё ничего не написал.' : `Это чат с хозяином «${esc(data.property.name)}». Спросите про даты, цену или заезд — на типовые вопросы сразу отвечает Lala AI, а «Позвать хозяина» передаст разговор человеку.`}</div>` : ''}
      <div class="msgs" id="msgs">${data.messages.map((m) => msgHtml(m, host)).join('')}</div>
      ${host && data.templates ? `<div class="quick">${data.templates.map((t) => `<button class="chip" data-tpl="${t.id}" title="${esc(t.text)}">${esc(t.title)}</button>`).join('')}</div>` : ''}
      ${!host && data.bot_enabled ? `<div class="quick">${['Свободно на выходные?', 'Сколько стоит?', 'Где находится?', 'Во сколько заезд?', 'Какие правила?'].map((q) => `<button class="chip" data-q="${esc(q)}">${esc(q)}</button>`).join('')}</div>` : ''}
      <form class="compose" id="send"><input id="text" maxlength="1000" placeholder="Сообщение" autocomplete="off" aria-label="Сообщение"><button class="btn">Отправить</button></form>`;
    const msgs = $('#msgs'); msgs.scrollTop = msgs.scrollHeight;
    const send = async (text) => {
      if (!text.trim()) return;
      try { draw(await api.post(`/api/conversations/${convId}/messages`, { text })); } catch (err) { toast(err.message); }
    };
    $('#send').onsubmit = (e) => { e.preventDefault(); const t = $('#text').value; $('#text').value = ''; send(t); };
    $$('[data-q]').forEach((b) => { b.onclick = () => send(b.dataset.q); });
    $$('[data-tpl]').forEach((b) => { b.onclick = () => { const t = data.templates.find((x) => String(x.id) === b.dataset.tpl); $('#text').value = t.text; $('#text').focus(); }; });
    const call = $('#call'); if (call) call.onclick = () => busy(call, async () => { draw(await api.post(`/api/conversations/${convId}/call-host`)); toast('Хозяин получил уведомление'); });
    const bot = $('#bot'); if (bot) bot.onchange = async () => { await api.patch(`/api/host/conversations/${convId}`, { bot_enabled: bot.checked }); toast(bot.checked ? 'Lala AI снова отвечает гостю на типовые вопросы' : 'Lala AI выключена в этом чате — отвечаете вы'); };
    $$('[data-pay]', msgs).forEach((b) => { b.onclick = () => busy(b, async () => {
      try { await api.post(`/api/payments/${b.dataset.pay}/pay`, { success: b.dataset.ok === '1' }); toast(b.dataset.ok === '1' ? 'Оплата прошла' : 'Оплата не прошла'); draw(await api.get(`/api/conversations/${convId}`)); } catch (err) { toast(err.message); }
    }); });
  };
  draw(await api.get(`/api/conversations/${convId}`));
  // чат обновляется чаще остальных страниц
  timer = setInterval(async () => {
    if (document.activeElement && document.activeElement.id === 'text' && $('#text').value) return;
    try { const data = await api.get(`/api/conversations/${convId}`); if (data.messages.length !== $$('#msgs > *').length) draw(data); } catch { /* сеть */ }
  }, 5000);
  return () => clearInterval(timer);
}

function msgHtml(m, host) {
  const t = `<span class="t">${hhmm(m.created_at)}</span>`;
  if (m.kind === 'booking' && m.booking) {
    const b = m.booking;
    return `<div class="msg ${m.mine ? 'me' : ''}"><div class="bk-card"><div class="small muted">Заявка на бронь ${esc(b.code)}</div><b>${esc(b.property)}</b>
      <div class="small">${esc(b.when)} · ${b.guests} гост.</div><div class="row between" style="margin-top:6px"><b>${money(b.total)}</b><span class="tag">${esc(b.status_label)}</span></div>
      <a class="small" href="${host ? '#/host/bookings/' : '#/booking/'}${b.id}">Открыть бронь</a></div>${t}</div>`;
  }
  if (m.kind === 'payment' && m.payment) {
    const p = m.payment;
    const actions = !host && p.status === 'requested' ? `<div class="row" style="margin-top:8px"><button class="btn small" data-pay="${p.id}" data-ok="1">Оплатить</button><button class="btn fail small" data-pay="${p.id}" data-ok="0" title="Симуляция: банк отклонил платёж">Произошла ошибка</button></div>` : '';
    return `<div class="msg ${m.mine ? 'me' : ''}"><div class="pay-card"><div class="row between"><b>Запрос на оплату</b><span class="tag">симуляция</span></div>
      <dl class="kv small" style="margin:6px 0"><dt>Получатель</dt><dd>${esc(p.recipient)}</dd><dt>Бронь</dt><dd>${esc(m.booking ? m.booking.code : '')}</dd><dt>${p.kind === 'deposit' ? 'Залог' : 'Аренда'}</dt><dd><b>${money(p.amount)}</b></dd><dt>Способ</dt><dd>${esc(p.method_label)}</dd>
      <dt>Статус</dt><dd>${{ requested: 'ждёт оплаты', succeeded: 'оплачено', failed: 'не прошла' }[p.status]}</dd></dl>${actions}</div>${t}</div>`;
  }
  const cls = m.kind === 'bot' ? 'bot' : (m.kind === 'system' ? 'system' : (m.mine ? 'me' : ''));
  // Кто пишет: имя и роль над сообщением (как «Lala AI · отвечает за хозяина» у ответов Lala).
  const who = m.author && m.kind === 'text' ? `<span class="who ${m.author.role === 'Хозяин' ? 'host' : 'guest'}">${m.mine ? 'Вы' : esc(m.author.name)} · ${m.author.role.toLowerCase()}</span>` : '';
  // Ссылки из ответов Lala (#/l/3, #/booking/7) — кнопками, как в окне Lala AI.
  const body = esc(m.text).replace(/#\/l\/(\d+)/g, '<a class="ai-link" href="#/l/$1">открыть →</a>')
    .replace(/#\/booking\/(\d+)/g, '<a class="ai-link" href="#/booking/$1">бронь →</a>');
  return `<div class="msg ${cls}">${who}${body}${m.kind === 'system' ? '' : t}</div>`;
}
