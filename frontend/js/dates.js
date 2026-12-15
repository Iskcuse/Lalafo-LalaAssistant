// Даты как строки YYYY-MM-DD в местном времени (без сдвигов UTC).

export const MONTHS = ['янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];

export function toDate(iso) {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d);
}

export function toIso(date) {
  const p = (n) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${p(date.getMonth() + 1)}-${p(date.getDate())}`;
}

export function addDays(iso, n) {
  const d = toDate(iso);
  d.setDate(d.getDate() + n);
  return toIso(d);
}

export function diffDays(a, b) {
  return Math.round((toDate(b) - toDate(a)) / 864e5);
}

export function todayIso() {
  return toIso(new Date());
}

export function fmtDate(iso) {
  const d = toDate(iso);
  return `${d.getDate()} ${MONTHS[d.getMonth()]}`;
}

export function fmtMoney(n) {
  return `${n.toLocaleString('ru-RU')} сом`;
}

export function pluralNights(n) {
  if (n % 10 === 1 && n % 100 !== 11) return `${n} ночь`;
  if (n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14)) return `${n} ночи`;
  return `${n} ночей`;
}
