// Пульт демо-стенда (#/admin): состояние, «Освободить даты», «Полный сброс».
// Код пульта хранится только в памяти вкладки (sessionStorage) и уходит на сервер заголовком.
import { api } from '../api.js';
import { $, $$, busy, esc, modal, plural, toast } from '../ui.js';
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
      <h2 style="margin:0">Споры — поддержка lalafo</h2>
      <p class="small" style="margin:0">Гость нажал «Проблема с жильём» или «Оспорить отметку» — выплата хозяину заморожена. Здесь видно всё для решения: история брони, оплаты и переписка в чате (как чек и переписка на FunPay). Оплата — симуляция: решение меняет записи в брони, настоящие деньги не двигаются.</p>
      <div id="disp" class="small muted">Загрузка…</div>
    </div>
    <div class="card stack">
      <h2 style="margin:0">Обучить Lala AI</h2>
      <p class="small" style="margin:0">Вопросы посетителей, которые модель не поняла или поняла неуверенно. Выберите, что хотел человек, и нажмите «Научить» — модель дообучится сразу, без деплоя. Личные данные (имена, телефоны) не размечайте.</p>
      <div id="unk" class="small muted">Загрузка…</div>
      <div class="row" style="margin:10px 0"><button class="btn ghost small" id="export-q">⬇ Скачать все вопросы (CSV)</button>
        <span class="small muted">Файл для разметки в Excel или для дообучения модели в коде: колонка correct_intent — верная тема.</span></div>
      <details><summary class="small">Предложенные новые темы</summary><div id="proposed" style="margin-top:8px"></div></details>
      <details><summary class="small">Перенести выученное в код (для коммита)</summary><div id="learned" class="small muted" style="margin-top:8px"></div></details>
    </div>
    <button class="btn ghost small" id="reload" style="justify-self:start">Обновить цифры</button>
  </div>`;
  loadTraining();
  loadDisputes();
  loadProposed();
}

function disputeCard(d, open) {
  const day = (iso) => (iso ? new Date(iso).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '');
  const KIND = { rental: 'аренда', deposit: 'залог', refund: 'возврат', deposit_return: 'возврат залога' };
  return `<div class="card" style="margin-top:8px"><div class="row between"><b>${esc(d.code)} · ${esc(d.property)}</b><span class="tag ${open ? 'red' : 'green'}">${open ? 'ждёт решения' : (d.result === 'host' ? 'решён: хозяину' : 'решён: гостю')}</span></div>
    <div class="small">Гость: <b>${esc(d.guest)}</b> · хозяин: <b>${esc(d.host)}</b> · ${esc(d.when)} · статус: ${esc(d.status)} · оплачено через lalafo: <b>${d.paid.toLocaleString('ru-RU')} сом</b></div>
    <div class="alert warn" style="margin:8px 0">Жалоба гостя (${day(d.dispute_at)}): «${esc(d.dispute)}»</div>
    <details><summary>История брони (${d.history.length})</summary><ul class="small">${d.history.map((h) => `<li>${day(h.at)} — ${esc(h.from ? `${h.from} → ` : '')}${esc(h.to)}${h.note ? ` · ${esc(h.note)}` : ''}</li>`).join('')}</ul></details>
    <details><summary>Оплаты (${d.payments.length})</summary><ul class="small">${d.payments.map((p) => `<li>${day(p.at)} — ${esc(KIND[p.kind] || p.kind)} ${p.amount.toLocaleString('ru-RU')} сом · ${esc(p.status)} · ${esc(p.method)}</li>`).join('')}</ul></details>
    <details><summary>Переписка в чате (${d.chat.length})</summary><ul class="small">${d.chat.map((m) => `<li><b>${esc(m.who)}</b> ${day(m.at)}: ${esc(m.text)}</li>`).join('') || '<li>Чата нет</li>'}</ul></details>
    ${open ? `<label class="field" style="margin-top:8px">Комментарий для гостя и хозяина<input data-cmt="${d.id}" maxlength="300" placeholder="Например: фото в чате подтверждают, что квартира не как в объявлении"></label>
      <div class="row" style="margin-top:6px"><button class="btn" data-res="${d.id}" data-r="guest">Вернуть деньги гостю</button><button class="btn ghost" data-res="${d.id}" data-r="host">Выплатить хозяину</button></div>` : ''}</div>`;
}

// Вопрос не подходит ни к одной теме — команда предлагает новую. Такие вопросы копятся в «Предложенных темах»:
// когда примеров достаточно, разработчик добавляет тему и ответ в код (dataset.py + assistant.py).
function proposeTopic(text) {
  modal(`<h2>Новая тема</h2><p class="small">Вопрос: «${esc(text)}»</p>
    <label class="field">Как назвать тему<input id="topic" maxlength="34" placeholder="Например: еда рядом, эмоции, погода"></label>
    <div class="row" style="margin-top:10px"><button class="btn" id="tgo">Сохранить</button><button class="btn ghost" data-close>Назад</button></div>`,
  { onOpen: (sh, close) => { $('#tgo', sh).onclick = () => busy($('#tgo', sh), async () => {
    const topic = $('#topic', sh).value.trim();
    if (topic.length < 2) { toast('Напишите название темы'); return; }
    try {
      await api.raw('POST', '/api/admin/propose-topic', { text, topic }, { 'X-Admin-Token': getCode() });
      close(); toast(`Сохранено в «Предложенные темы»: ${topic}`); loadTraining();
    } catch (err) { toast(err.message); }
  }); } });
}

function loadProposed() {
  call('GET', '/api/admin/proposed-topics').then((r) => {
    const el = $('#proposed');
    if (!el) return;
    el.innerHTML = r.items.length
      ? `<p class="small muted" style="margin:0 0 6px">Вопросы, для которых команда предложила новую тему. Когда примеров 10+, тему добавляют в модель и пишут для неё ответ.</p>${r.items.map((x) => `<div class="card" style="margin-top:6px"><b>${esc(x.topic)}</b> <span class="tag">${x.count}</span><div class="small muted">${x.examples.map((e) => `«${esc(e)}»`).join(', ')}</div></div>`).join('')}`
      : '<p class="small muted" style="margin:0">Пока нет. В списке вопросов выберите «＋ Новая тема…», если вопрос не подходит ни к одной теме.</p>';
  }).catch(() => {});
}

function loadDisputes() {
  call('GET', '/api/admin/disputes').then((r) => {
    const el = $('#disp');
    el.innerHTML = (r.open.length ? r.open.map((d) => disputeCard(d, true)).join('') : '<p style="margin:0">Открытых споров нет.</p>')
      + (r.resolved.length ? `<details style="margin-top:8px"><summary>Решённые (${r.resolved.length})</summary>${r.resolved.map((d) => disputeCard(d, false)).join('')}</details>` : '');
    $$('[data-res]', el).forEach((b) => { b.onclick = () => busy(b, async () => {
      const comment = ($(`[data-cmt="${b.dataset.res}"]`, el) || {}).value || '';
      try {
        await api.raw('POST', `/api/admin/disputes/${b.dataset.res}/resolve`, { result: b.dataset.r, comment }, { 'X-Admin-Token': getCode() });
        toast(b.dataset.r === 'guest' ? 'Деньги возвращены гостю, обе стороны получили уведомление' : 'Деньги переведены хозяину, обе стороны получили уведомление');
        loadDisputes();
      } catch (err) { toast(err.message); }
    }); });
  }).catch(() => { $('#disp').textContent = ''; });
}

let trainMode = 'unknown'; // «Непонятые» или «Все вопросы»: во втором режиме видно, как модель поняла каждый вопрос

function loadTraining() {
  const url = trainMode === 'all' ? '/api/admin/questions' : '/api/admin/unknown-questions';
  call('GET', url).then((r) => {
    const opts = Object.entries(r.intents).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join('')
      + '<option value="__new">＋ Новая тема…</option>';
    const tabs = `<div class="chip-row" style="margin:0 0 10px"><button class="chip${trainMode === 'unknown' ? ' on' : ''}" data-mode="unknown">Непонятые</button>
      <button class="chip${trainMode === 'all' ? ' on' : ''}" data-mode="all">Все вопросы${r.stored ? ` (${r.stored})` : ''}</button></div>`;
    const guess = (x) => (trainMode === 'all'
      ? `${esc(x.guess)} <span class="muted small">· ${Math.round((x.confidence || 0) * 100)}%</span>${x.count > 1 ? ` <span class="tag">×${x.count}</span>` : ''}`
      : esc(x.guess));
    $('#unk').innerHTML = tabs + (r.learned ? `<p style="margin:0 0 8px">Уже выучено фраз: <b>${r.learned}</b></p>` : '')
      + (trainMode === 'all' ? '<p class="small muted" style="margin:0 0 8px">Все вопросы посетителей, новые сверху. Если модель поняла неправильно — выберите верную тему и нажмите «Научить».</p>' : '')
      + (r.items.length
        ? `<div class="train-wrap"><table class="lines train"><tr><th>Вопрос</th><th>Модель подумала</th><th>${trainMode === 'all' ? 'Исправить на' : 'На самом деле'}</th><th></th></tr>${r.items.map((x, i) => `<tr><td>${esc(x.text)}</td><td>${guess(x)}</td><td><select data-i="${i}"><option value="">— выберите —</option>${opts}</select></td><td class="row" style="gap:4px;flex-wrap:nowrap"><button class="btn small" data-learn="${i}">Научить</button>${trainMode === 'all' ? '' : `<button class="btn ghost small" data-skip="${i}" title="Убрать без обучения: мусор или личные данные">✕</button>`}</td></tr>`).join('')}</table></div>`
        : (trainMode === 'all' ? 'Вопросов пока нет.' : 'Пока всё понятно — непонятых вопросов нет.'));
    $$('[data-mode]').forEach((b) => { b.onclick = () => { trainMode = b.dataset.mode; loadTraining(); }; });
    $$('[data-learn]').forEach((b) => { b.onclick = () => busy(b, async () => {
      const i = b.dataset.learn; const intent = $(`select[data-i="${i}"]`).value;
      if (!intent) { toast('Выберите, что хотел человек'); return; }
      if (intent === '__new') { proposeTopic(r.items[i].text); return; }
      try {
        const res = await api.raw('POST', '/api/admin/learn', { text: r.items[i].text, intent }, { 'X-Admin-Token': getCode() });
        toast(`Выучено. Теперь модель понимает это как «${r.intents[res.now] || res.now}» · ${Math.round(res.confidence * 100)}%`);
        loadTraining();
      } catch (err) { toast(err.message); }
    }); });
    $$('[data-skip]').forEach((b) => { b.onclick = async () => {
      try { await api.raw('POST', '/api/admin/skip-question', { text: r.items[b.dataset.skip].text }, { 'X-Admin-Token': getCode() }); loadTraining(); } catch (err) { toast(err.message); }
    }; });
  }).catch(() => { $('#unk').textContent = ''; });
  call('GET', '/api/admin/learned').then((r) => {
    $('#learned').innerHTML = r.items.length
      ? `<p style="margin:0 0 6px">Скопируйте и вставьте в конец <code>backend/app/ml/dataset.py</code>, затем <code>python -m app.ml.train</code> и коммит — так выученное попадёт в модель для всех.</p><textarea readonly rows="6" style="width:100%;font-family:monospace;font-size:12px">${esc(r.dataset_snippet)}</textarea>`
      : 'Пока ничего не выучено.';
  }).catch(() => {});
  $('#export-q').onclick = () => busy($('#export-q'), async () => {
    try {
      const res = await fetch('/api/admin/questions.csv', { headers: { 'X-Admin-Token': getCode(), 'X-Requested-With': 'lala' } });
      if (!res.ok) throw new Error('Не удалось скачать: проверьте код пульта');
      const url = URL.createObjectURL(await res.blob());
      const a = Object.assign(document.createElement('a'), { href: url, download: `lala-questions-${new Date().toISOString().slice(0, 10)}.csv` });
      document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) { toast(err.message); }
  });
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
