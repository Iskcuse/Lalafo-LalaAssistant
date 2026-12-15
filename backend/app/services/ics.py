"""Событие календаря (.ics, RFC 5545). Время в UTC (суффикс Z) — так его верно покажут
Google, Apple и Outlook в часовом поясе телефона."""
from __future__ import annotations

from datetime import datetime

from ..models import Booking
from ..timeutil import utcnow


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fmt(dt: datetime) -> str:
    return dt.strftime("%Y%m%dT%H%M%SZ")


def booking_event(booking: Booking) -> str:
    prop = booking.property
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Asman//Lala Booking//RU", "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH", "BEGIN:VEVENT",
        f"UID:{booking.code}@lala-booking",
        f"DTSTAMP:{_fmt(utcnow())}",
        f"DTSTART:{_fmt(booking.start_at)}",
        f"DTEND:{_fmt(booking.end_at)}",
        f"SUMMARY:{_esc(f'Бронь {booking.code}: {prop.name}')}",
        f"LOCATION:{_esc(f'{prop.city}, {prop.address}')}",
        "DESCRIPTION:" + _esc(f"Заезд с {prop.checkin_time}, выезд до {prop.checkout_time}. "
                              f"Хозяин: {prop.owner.name}, {prop.owner.phone}"),
        "BEGIN:VALARM", "TRIGGER:-PT3H", "ACTION:DISPLAY", f"DESCRIPTION:{_esc('Скоро заселение')}", "END:VALARM",
        "END:VEVENT", "END:VCALENDAR",
    ]
    return "\r\n".join(lines) + "\r\n"
