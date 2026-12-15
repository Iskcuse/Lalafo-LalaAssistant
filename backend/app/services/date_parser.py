"""Разбор дат и намерения из сообщения гостя на русском языке (правила, без ИИ).

Поддерживает: «с 20 по 22», «20-22 декабря», «20.12-22.12», «с 25 на 3 ночи»,
«завтра», «послезавтра», «сегодня», «на выходные», «на неделю».
Дата выезда — день выезда, поэтому «с 20 по 22» = 2 ночи.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

MONTHS = {
    "янв": 1, "фев": 2, "мар": 3, "апр": 4, "ма": 5, "июн": 6,
    "июл": 7, "авг": 8, "сен": 9, "окт": 10, "ноя": 11, "дек": 12,
}
_MONTH_RE = re.compile(r"(янв|фев|мар|апр|ма[йя]|июн|июл|авг|сен|окт|ноя|дек)")
_RANGE_RE = re.compile(
    r"(\d{1,2})(?:\.(\d{1,2}))?\s*(?:-|–|—|по|до)\s*(\d{1,2})(?:\.(\d{1,2}))?"
)
_FROM_RE = re.compile(r"(?:^|\s)(?:с|на)\s+(\d{1,2})(?:\.(\d{1,2}))?(?!\s*(?:ноч|сут|дн|дня|дней|\d))")
_NIGHTS_RE = re.compile(r"(\d{1,2})\s*(?:ноч|сут|дн|дня|дней)")


@dataclass(frozen=True)
class ParsedDates:
    check_in: date | None = None
    nights: int | None = None

    @property
    def found(self) -> bool:
        return self.check_in is not None


def _resolve_day(day: int, month: int | None, today: date) -> date | None:
    """Ближайшая дата не раньше сегодняшней с таким числом (и месяцем, если указан)."""
    for i in range(400):
        d = today + timedelta(days=i)
        if d.day == day and (month is None or d.month == month):
            return d
    return None


def parse_dates(text: str, today: date) -> ParsedDates:
    q = text.lower()
    month_match = _MONTH_RE.search(q)
    month = None
    if month_match:
        word = month_match.group(1)
        month = MONTHS["ма" if word.startswith("ма") else word[:3]]

    check_in: date | None = None
    nights: int | None = None

    if m := _RANGE_RE.search(q):
        m1 = int(m.group(2)) if m.group(2) else month
        m2 = int(m.group(4)) if m.group(4) else month
        start = _resolve_day(int(m.group(1)), m1, today)
        end = _resolve_day(int(m.group(3)), m2, start or today)
        if start and end and end > start:
            check_in, nights = start, (end - start).days
        else:
            check_in = start
    elif m := _FROM_RE.search(q):
        check_in = _resolve_day(int(m.group(1)), int(m.group(2)) if m.group(2) else month, today)

    if "послезавтра" in q:
        check_in = today + timedelta(days=2)
    elif "завтра" in q:
        check_in = today + timedelta(days=1)
    elif "сегодня" in q:
        check_in = today
    if "выходн" in q:
        check_in = today + timedelta(days=(4 - today.weekday()) % 7)  # ближайшая пятница
        nights = 2

    if m := _NIGHTS_RE.search(q):
        nights = int(m.group(1))
    elif "недел" in q:
        nights = 7

    return ParsedDates(check_in=check_in, nights=nights)


INTENTS: list[tuple[str, re.Pattern[str]]] = [
    ("book", re.compile(r"брон|бер[уём]|давайте|подходит|оформ")),
    ("where", re.compile(r"адрес|где\b|располож|район")),
    ("times", re.compile(r"заезд|заселен|выезд|во сколько|ключ")),
    ("receipt", re.compile(r"чек|документ|отч[её]т|безнал|счет|счёт")),
    ("discount", re.compile(r"скидк|дешевле|торг")),
]


def detect_intent(text: str) -> str:
    q = text.lower()
    for name, pattern in INTENTS:
        if pattern.search(q):
            return name
    return "availability"
