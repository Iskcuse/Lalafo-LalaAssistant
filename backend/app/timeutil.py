"""Время: в базе — UTC без часового пояса, на экране — Asia/Bishkek."""
from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .config import settings

TZ = ZoneInfo(settings.timezone)

MONTHS_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа",
              "сентября", "октября", "ноября", "декабря"]
WEEKDAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]


_now_override: datetime | None = None


def utcnow() -> datetime:
    """Текущее время UTC без tzinfo — так оно хранится в базе. В тестах можно «перемотать» часы."""
    if _now_override is not None:
        return _now_override
    return datetime.now(UTC).replace(tzinfo=None)


def set_now_override(value: datetime | None) -> None:
    """Только для тестов: подменить текущее время (например, чтобы истекла заявка)."""
    global _now_override
    _now_override = value


def local_today(now_utc: datetime | None = None) -> date:
    return to_local(now_utc or utcnow()).date()  # noqa: B008


def to_utc(local_dt: datetime) -> datetime:
    """Местное (Бишкек) время без tzinfo → UTC без tzinfo."""
    return local_dt.replace(tzinfo=TZ).astimezone(UTC).replace(tzinfo=None)


def to_local(utc_dt: datetime) -> datetime:
    """UTC без tzinfo → местное время без tzinfo."""
    return utc_dt.replace(tzinfo=UTC).astimezone(TZ).replace(tzinfo=None)


def local_at(day: date, at: time) -> datetime:
    """День и время по Бишкеку → UTC для хранения."""
    return to_utc(datetime.combine(day, at))


def parse_hhmm(value: str) -> time:
    hours, minutes = value.split(":")
    return time(int(hours), int(minutes))


def fmt_date(day: date) -> str:
    return f"{day.day} {MONTHS_GEN[day.month - 1]}"


def fmt_dt(utc_dt: datetime) -> str:
    local = to_local(utc_dt)
    return f"{local.day} {MONTHS_GEN[local.month - 1]}, {local:%H:%M}"


def fmt_money(amount: int) -> str:
    return f"{amount:,}".replace(",", " ") + " сом"


def plural(n: int, one: str, few: str, many: str) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} {one}"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n} {few}"
    return f"{n} {many}"


def daterange(start: date, end: date):
    """Дни [start, end)."""
    d = start
    while d < end:
        yield d
        d += timedelta(days=1)
