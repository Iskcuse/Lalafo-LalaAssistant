// Демо-движок в браузере: повторяет контракт и правила backend (см. backend/app),
// чтобы прототип работал без сервера. Данные выдуманы и живут до перезагрузки.

import { ApiError } from './errors.js';
import { addDays, diffDays, fmtDate, fmtMoney, pluralNights, toDate, todayIso } from './dates.js';

const HORIZON = 35;
const MAX_NIGHTS = 30;
const HOLD_MINUTES = 120;
const PHONE = /^\+?[0-9][0-9 ()-]{6,18}[0-9]$/;
const PREPAY_WARNING = 'Бронь подтверждает хозяин, обычно в течение 2 часов. Не переводите предоплату, пока не придёт подтверждение.';
const TRANSITIONS = {
  hold: ['pending_prepayment', 'prepaid', 'paid', 'cancelled'],
  pending_prepayment: ['prepaid', 'paid', 'cancelled'],
  prepaid: ['paid', 'cancelled'],
  paid: ['cancelled'],
  cancelled: [],
};

export function createDemoApi(today = todayIso()) {
  const listing = {
    id: 1,
    title: '1-комн. квартира у ЦУМа, для командировок',
    city: 'Бишкек',
    district: 'Центр',
    description: 'Wi-Fi, рабочий стол, стиральная машина',
    price_weekday: 2500,
    price_weekend: 3000,
    checkin_time: '14:00',
    checkout_time: '12:00',
    gives_receipt: true,
    calendar_updated_at: new Date().toISOString(),
  };
  let nextId = 1;
  const bookings = [];
  const seed = (offset, nights, guest_name, source, status) => bookings.push({
    id: nextId++, listing_id: 1, check_in: addDays(today, offset), check_out: addDays(today, offset + nights),
    guest_name, contact: null, source, status, hold_expires_at: null,
  });
  seed(2, 2, 'Азамат', 'call', 'paid');
  seed(9, 3, 'Елена', 'lalafo', 'paid');
  seed(16, 1, 'Тимур', 'whatsapp', 'prepaid');
  seed(23, 4, 'Марат, 2 чел.', 'lalafo', 'pending_prepayment');

  // --- занятость и цены (как backend/app/services) ---
  const now = () => new Date();
  const isActive = (b) => b.status !== 'cancelled' && !(b.status === 'hold' && new Date(b.hold_expires_at) <= now());
  const active = () => bookings.filter(isActive);
  const nightPrice = (iso) => ([5, 6].includes(toDate(iso).getDay()) ? listing.price_weekend : listing.price_weekday);
  const total = (ci, co) => {
    let sum = 0;
    for (let i = 0; i < diffDays(ci, co); i++) sum += nightPrice(addDays(ci, i));
    return sum;
  };
  const conflict = (ci, co) => active().find((b) => b.check_in < co && b.check_out > ci);
  const quote = (ci, co) => ({ check_in: ci, check_out: co, total: total(ci, co), available: !conflict(ci, co) });
  const nearest = (around, nights) => {
    const last = addDays(today, HORIZON - nights);
    for (let s = 1; s < HORIZON; s++) {
      for (const c of [addDays(around, s), addDays(around, -s)]) {
        if (c >= today && c <= last && !conflict(c, addDays(c, nights))) return c;
      }
    }
    return null;
  };
  const forGuest = ({ contact, ...b }) => ({ ...b, total: total(b.check_in, b.check_out) });
  const forHost = (b) => ({ ...b, total: total(b.check_in, b.check_out) });
  const touch = () => { listing.calendar_updated_at = new Date().toISOString(); };

  function validate({ check_in, check_out, guest_name }) {
    if (!check_in || !check_out || check_out <= check_in) throw new ApiError('Дата выезда должна быть позже заезда', 422);
    if (diffDays(check_in, check_out) > MAX_NIGHTS) throw new ApiError(`Не больше ${MAX_NIGHTS} ночей за одну бронь`, 422);
    if (check_in < today) throw new ApiError('Нельзя забронировать прошедшую дату', 422);
    if (!guest_name || guest_name.length > 80) throw new ApiError('Укажите имя', 422);
  }
  function assertFree(ci, co) {
    const c = conflict(ci, co);
    if (c) throw new ApiError('Эти даты уже заняты', 409, { conflict: { check_in: c.check_in, check_out: c.check_out } });
  }

  function requestBooking({ check_in, check_out, guest_name, contact, via_assistant = false }) {
    validate({ check_in, check_out, guest_name });
    if (!PHONE.test(contact || '')) throw new ApiError('Укажите телефон, например +996 555 123 456', 422);
    if (active().some((b) => b.status === 'hold' && b.contact === contact)) {
      throw new ApiError('У вас уже есть заявка, которая ждёт подтверждения хозяина', 429);
    }
    assertFree(check_in, check_out);
    const b = {
      id: nextId++, listing_id: 1, check_in, check_out, guest_name, contact,
      source: via_assistant ? 'assistant' : 'lalafo', status: 'hold',
      hold_expires_at: new Date(Date.now() + HOLD_MINUTES * 60000).toISOString(),
    };
    bookings.push(b);
    return forGuest(b);
  }

  function addHostBooking({ check_in, check_out, guest_name, contact = null, source = 'call', status = 'prepaid' }) {
    validate({ check_in, check_out, guest_name });
    assertFree(check_in, check_out);
    const b = { id: nextId++, listing_id: 1, check_in, check_out, guest_name, contact, source, status, hold_expires_at: null };
    bookings.push(b);
    touch();
    return forHost(b);
  }

  function setStatus(id, status) {
    const b = bookings.find((x) => x.id === id);
    if (!b) throw new ApiError('Бронь не найдена', 404);
    if (!TRANSITIONS[b.status].includes(status)) throw new ApiError('Такая смена статуса невозможна', 409);
    if (b.status === 'hold' && !isActive(b) && status !== 'cancelled') {
      b.status = 'cancelled';
      assertFree(b.check_in, b.check_out);
    }
    b.status = status;
    b.hold_expires_at = null;
    touch();
    return forHost(b);
  }

  // --- разбор дат (как backend/app/services/date_parser.py) ---
  const MONTH = { янв: 1, фев: 2, мар: 3, апр: 4, ма: 5, июн: 6, июл: 7, авг: 8, сен: 9, окт: 10, ноя: 11, дек: 12 };
  const resolveDay = (day, month, from) => {
    for (let i = 0; i < 400; i++) {
      const iso = addDays(from, i);
      const d = toDate(iso);
      if (d.getDate() === day && (month == null || d.getMonth() + 1 === month)) return iso;
    }
    return null;
  };
  function parseDates(text) {
    const q = text.toLowerCase();
    const mm = q.match(/(янв|фев|мар|апр|ма[йя]|июн|июл|авг|сен|окт|ноя|дек)/);
    const month = mm ? MONTH[mm[1].startsWith('ма') ? 'ма' : mm[1].slice(0, 3)] : null;
    let checkIn = null;
    let nights = null;
    let m;
    if ((m = q.match(/(\d{1,2})(?:\.(\d{1,2}))?\s*(?:-|–|—|по|до)\s*(\d{1,2})(?:\.(\d{1,2}))?/))) {
      const start = resolveDay(+m[1], m[2] ? +m[2] : month, today);
      const end = resolveDay(+m[3], m[4] ? +m[4] : month, start || today);
      checkIn = start;
      if (start && end && end > start) nights = diffDays(start, end);
    } else if ((m = q.match(/(?:^|\s)(?:с|на)\s+(\d{1,2})(?:\.(\d{1,2}))?(?!\s*(?:ноч|сут|дн|дня|дней|\d))/))) {
      checkIn = resolveDay(+m[1], m[2] ? +m[2] : month, today);
    }
    if (q.includes('послезавтра')) checkIn = addDays(today, 2);
    else if (q.includes('завтра')) checkIn = addDays(today, 1);
    else if (q.includes('сегодня')) checkIn = today;
    if (q.includes('выходн')) {
      checkIn = addDays(today, (5 - toDate(today).getDay() + 7) % 7);
      nights = 2;
    }
    if ((m = q.match(/(\d{1,2})\s*(?:ноч|сут|дн|дня|дней)/))) nights = +m[1];
    else if (q.includes('недел')) nights = 7;
    return { checkIn, nights };
  }
  const INTENTS = [
    ['book', /брон|бер[уём]|давайте|подходит|оформ/],
    ['where', /адрес|где(\s|$|\?)|располож|район/],
    ['times', /заезд|заселен|выезд|во сколько|ключ/],
    ['receipt', /чек|документ|отч[её]т|безнал|сч[её]т/],
    ['discount', /скидк|дешевле|торг/],
  ];
  const detectIntent = (t) => (INTENTS.find(([, re]) => re.test(t.toLowerCase())) || ['availability'])[0];

  function chat(message, pending) {
    if (!message || message.length > 500) throw new ApiError('Сообщение до 500 символов', 422);
    const intent = detectIntent(message);
    const { checkIn, nights: n } = parseDates(message);
    const res = (reply, offer = null) => ({ reply, intent, offer, parsed_by: 'rules' });
    const L = listing;
    if (intent === 'where') return res(`${L.district}, ${L.city}. Точный адрес и код от подъезда хозяин пришлёт после брони.`);
    if (intent === 'times') return res(`Заезд с ${L.checkin_time}, выезд до ${L.checkout_time}. Ранний заезд — по договорённости, я спрошу хозяина.`);
    if (intent === 'receipt') return res('Да, хозяин выдаёт чек с датами и суммой для отчёта по командировке.');
    if (intent === 'discount') return res(`От 7 ночей хозяин обычно делает скидку, размер я уточню. Будни: ${fmtMoney(L.price_weekday)}, пт и сб: ${fmtMoney(L.price_weekend)} за ночь.`);
    // Чат бронь не создаёт: переносит даты в форму, где гость оставляет имя и телефон.
    if (intent === 'book' && !checkIn && pending) {
      const q = quote(pending.check_in, pending.check_out);
      if (!q.available) return res('Пока мы общались, эти даты заняли. Подобрать другие?');
      return res(`Отметила ${fmtDate(q.check_in)} → ${fmtDate(q.check_out)} в календаре. Впишите имя и телефон и нажмите «Отправить заявку». ${PREPAY_WARNING}`, q);
    }
    if (!checkIn) {
      return res(`Подскажите даты заезда и выезда, например «с ${toDate(addDays(today, 3)).getDate()} по ${toDate(addDays(today, 5)).getDate()}». Будни ${fmtMoney(L.price_weekday)}, пт и сб ${fmtMoney(L.price_weekend)} за ночь.`);
    }
    const nights = n || 1;
    const checkOut = addDays(checkIn, nights);
    if (checkOut > addDays(today, HORIZON)) return res('Календарь открыт на 5 недель вперёд. На более поздние даты хозяин ответит сам, я передала ему вопрос.');
    const q = quote(checkIn, checkOut);
    if (q.available) return res(`Свободно: ${fmtDate(checkIn)} → ${fmtDate(checkOut)}, ${pluralNights(nights)}, итого ${fmtMoney(q.total)} по календарю хозяина. Забронировать?`, q);
    const c = conflict(checkIn, checkOut);
    const alt = nearest(checkIn, nights);
    const head = `На ${fmtDate(checkIn)} → ${fmtDate(checkOut)} занято (с ${fmtDate(c.check_in)} по ${fmtDate(c.check_out)}).`;
    if (!alt) return res(`${head} Могу поставить вас в лист ожидания.`);
    const aq = quote(alt, addDays(alt, nights));
    return res(`${head} Ближайшее свободное на ${pluralNights(nights)}: ${fmtDate(alt)} → ${fmtDate(aq.check_out)}, ${fmtMoney(aq.total)}. Забронировать?`, aq);
  }

  const calendar = (host) => Array.from({ length: HORIZON }, (_, i) => {
    const date = addDays(today, i);
    const owner = active().find((b) => b.check_in <= date && date < b.check_out);
    const show = host && owner;
    return { date, price: nightPrice(date), available: !owner,
      guest: show ? owner.guest_name : null, source: show ? owner.source : null, status: show ? owner.status : null };
  });

  const wrap = (fn) => (...args) => Promise.resolve().then(() => fn(...args));
  return {
    mode: 'demo',
    needsHostToken: false,
    setHostToken: () => {},
    getListing: wrap(() => ({ ...listing })),
    getCalendar: wrap(() => calendar(false)),
    requestBooking: wrap(requestBooking),
    chat: wrap(chat),
    getHostCalendar: wrap(() => calendar(true)),
    listBookings: wrap(() => active().slice().sort((a, b) => a.check_in.localeCompare(b.check_in)).map(forHost)),
    addHostBooking: wrap(addHostBooking),
    setStatus: wrap(setStatus),
  };
}
