"""Брони: календарь, проверка пересечений, заявки гостей, брони хозяина, статусы.

Время в базе — UTC в формате 'YYYY-MM-DD HH:MM:SS' (как у SQLite datetime('now')),
поэтому строки можно сравнивать прямо в SQL.
"""
from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime, timedelta

from ..config import settings
from ..db import transaction
from ..schemas import (
    Booking,
    CalendarDay,
    GuestBookingCreate,
    HostBooking,
    HostBookingCreate,
    Listing,
    Quote,
    Source,
    Status,
)
from .pricing import night_price, total_price

TS = "%Y-%m-%d %H:%M:%S"


class NotFound(Exception):
    pass


class DatesTaken(Exception):
    """Даты пересекаются с действующей бронью."""

    def __init__(self, conflict: Booking):
        super().__init__(f"Даты заняты: {conflict.check_in} → {conflict.check_out}")
        self.conflict = conflict


class HoldLimit(Exception):
    """У этого контакта уже есть неподтверждённая заявка."""


class BadTransition(Exception):
    pass


# Какие смены статуса разрешены хозяину.
TRANSITIONS: dict[Status, set[Status]] = {
    Status.hold: {Status.pending_prepayment, Status.prepaid, Status.paid, Status.cancelled},
    Status.pending_prepayment: {Status.prepaid, Status.paid, Status.cancelled},
    Status.prepaid: {Status.paid, Status.cancelled},
    Status.paid: {Status.cancelled},
    Status.cancelled: set(),
}


def ts(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime(TS)


def _parse_ts(value: str | None) -> datetime | None:
    return datetime.strptime(value, TS).replace(tzinfo=UTC) if value else None


def active_where(now: datetime) -> tuple[str, tuple]:
    """Бронь держит даты, если не отменена и не является просроченной заявкой."""
    return "status != 'cancelled' AND NOT (status = 'hold' AND hold_expires_at <= ?)", (ts(now),)


def get_listing(conn: sqlite3.Connection, listing_id: int) -> Listing:
    row = conn.execute("SELECT * FROM listings WHERE id = ?", (listing_id,)).fetchone()
    if row is None:
        raise NotFound(f"Объявление {listing_id} не найдено")
    data = dict(row)
    data["gives_receipt"] = bool(data["gives_receipt"])
    data["calendar_updated_at"] = _parse_ts(data["calendar_updated_at"])
    return Listing(**data)


def _touch_calendar(conn: sqlite3.Connection, listing_id: int, now: datetime) -> None:
    conn.execute("UPDATE listings SET calendar_updated_at = ? WHERE id = ?", (ts(now), listing_id))


def _to_booking(row: sqlite3.Row, listing: Listing, host: bool = False) -> Booking:
    data = dict(row)
    contact = data.pop("contact", None)
    data.pop("created_at", None)
    data["hold_expires_at"] = _parse_ts(data["hold_expires_at"])
    ci, co = date.fromisoformat(data["check_in"]), date.fromisoformat(data["check_out"])
    data["total"] = total_price(listing, ci, co)
    return HostBooking(**data, contact=contact) if host else Booking(**data)


def list_bookings(conn: sqlite3.Connection, listing_id: int, now: datetime) -> list[HostBooking]:
    listing = get_listing(conn, listing_id)
    where, args = active_where(now)
    rows = conn.execute(
        f"SELECT * FROM bookings WHERE listing_id = ? AND {where} ORDER BY check_in", (listing_id, *args)
    ).fetchall()
    return [_to_booking(r, listing, host=True) for r in rows]


def find_conflict(conn: sqlite3.Connection, listing_id: int, check_in: date, check_out: date,
                  now: datetime) -> Booking | None:
    # Полуинтервалы [check_in, check_out): выезд одного гостя в день заезда другого — не конфликт.
    where, args = active_where(now)
    row = conn.execute(
        f"""SELECT * FROM bookings WHERE listing_id = ? AND {where} AND check_in < ? AND check_out > ?
            ORDER BY check_in LIMIT 1""",
        (listing_id, *args, check_out.isoformat(), check_in.isoformat()),
    ).fetchone()
    return _to_booking(row, get_listing(conn, listing_id)) if row else None


def quote(conn: sqlite3.Connection, listing_id: int, check_in: date, check_out: date, now: datetime) -> Quote:
    listing = get_listing(conn, listing_id)
    return Quote(
        check_in=check_in, check_out=check_out,
        total=total_price(listing, check_in, check_out),
        available=find_conflict(conn, listing_id, check_in, check_out, now) is None,
    )


def nearest_free(conn: sqlite3.Connection, listing_id: int, around: date, nights: int,
                 today: date, now: datetime) -> date | None:
    """Ближайшая к желаемой дата заезда, на которую свободно nights ночей подряд."""
    horizon = settings.calendar_days
    last_start = today + timedelta(days=horizon - nights)
    for shift in range(1, horizon):
        for candidate in (around + timedelta(days=shift), around - timedelta(days=shift)):
            if today <= candidate <= last_start and not find_conflict(
                conn, listing_id, candidate, candidate + timedelta(days=nights), now
            ):
                return candidate
    return None


def calendar(conn: sqlite3.Connection, listing_id: int, start: date, days: int, now: datetime,
             for_host: bool = False) -> list[CalendarDay]:
    listing = get_listing(conn, listing_id)
    end = start + timedelta(days=days)
    where, args = active_where(now)
    rows = conn.execute(
        f"SELECT * FROM bookings WHERE listing_id = ? AND {where} AND check_in < ? AND check_out > ?",
        (listing_id, *args, end.isoformat(), start.isoformat()),
    ).fetchall()
    booked = [_to_booking(r, listing) for r in rows]
    result = []
    for i in range(days):
        night = start + timedelta(days=i)
        owner = next((b for b in booked if b.check_in <= night < b.check_out), None)
        show = owner is not None and for_host
        result.append(CalendarDay(
            date=night, price=night_price(listing, night), available=owner is None,
            guest=owner.guest_name if show else None,
            source=owner.source if show else None,
            status=owner.status if show else None,
        ))
    return result


def _insert(conn: sqlite3.Connection, listing_id: int, check_in: date, check_out: date, guest_name: str,
            contact: str | None, source: Source, status: Status, hold_expires_at: datetime | None,
            now: datetime) -> int:
    conflict = find_conflict(conn, listing_id, check_in, check_out, now)
    if conflict:
        raise DatesTaken(conflict)
    cur = conn.execute(
        """INSERT INTO bookings (listing_id, check_in, check_out, guest_name, contact, source, status,
               hold_expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (listing_id, check_in.isoformat(), check_out.isoformat(), guest_name, contact, source.value,
         status.value, ts(hold_expires_at) if hold_expires_at else None),
    )
    return cur.lastrowid


def create_guest_hold(conn: sqlite3.Connection, listing_id: int, data: GuestBookingCreate,
                      now: datetime) -> Booking:
    """Заявка гостя держит даты hold_minutes, пока хозяин не подтвердит.
    Один контакт — одна действующая заявка на объявление: так календарь не забить фейками."""
    listing = get_listing(conn, listing_id)
    with transaction(conn):
        where, args = active_where(now)
        holds = conn.execute(
            f"SELECT COUNT(*) FROM bookings WHERE listing_id = ? AND contact = ? AND status = 'hold' AND {where}",
            (listing_id, data.contact, *args),
        ).fetchone()[0]
        if holds:
            raise HoldLimit("У вас уже есть заявка, которая ждёт подтверждения хозяина")
        booking_id = _insert(
            conn, listing_id, data.check_in, data.check_out, data.guest_name, data.contact,
            Source.assistant if data.via_assistant else Source.lalafo, Status.hold,
            now + timedelta(minutes=settings.hold_minutes), now,
        )
        row = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    return _to_booking(row, listing)


def create_host_booking(conn: sqlite3.Connection, listing_id: int, data: HostBookingCreate,
                        now: datetime) -> HostBooking:
    if data.status in (Status.hold, Status.cancelled):
        raise BadTransition("Хозяин вносит бронь сразу подтверждённой")
    listing = get_listing(conn, listing_id)
    with transaction(conn):
        booking_id = _insert(conn, listing_id, data.check_in, data.check_out, data.guest_name,
                             data.contact, data.source, data.status, None, now)
        _touch_calendar(conn, listing_id, now)
        row = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    return _to_booking(row, listing, host=True)


def set_status(conn: sqlite3.Connection, booking_id: int, status: Status, now: datetime) -> HostBooking:
    with transaction(conn):
        row = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
        if row is None:
            raise NotFound(f"Бронь {booking_id} не найдена")
        current = Status(row["status"])
        if status not in TRANSITIONS[current]:
            raise BadTransition(f"Нельзя сменить статус {current.value} на {status.value}")
        expired = current == Status.hold and _parse_ts(row["hold_expires_at"]) <= now
        if expired and status != Status.cancelled:
            # Заявка просрочена: даты могли занять. Подтверждаем, только если они свободны.
            conn.execute("UPDATE bookings SET status = 'cancelled' WHERE id = ?", (booking_id,))
            conflict = find_conflict(conn, row["listing_id"], date.fromisoformat(row["check_in"]),
                                     date.fromisoformat(row["check_out"]), now)
            if conflict:
                raise DatesTaken(conflict)
        conn.execute("UPDATE bookings SET status = ?, hold_expires_at = NULL WHERE id = ?",
                     (status.value, booking_id))
        _touch_calendar(conn, row["listing_id"], now)
        row = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    return _to_booking(row, get_listing(conn, row["listing_id"]), host=True)
