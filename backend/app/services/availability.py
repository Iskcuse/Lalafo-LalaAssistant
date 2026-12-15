"""Единая доступность объекта для всех форматов аренды.

Занятость объекта — это действующие брони (подтверждённые, с заселением, и неистёкшие заявки)
и ручные закрытия. После каждой брони добавляется время уборки (cleaning_minutes), поэтому
следующий гость может заехать не раньше, чем через этот интервал.

Два интервала пересекаются, если new_start < busy_end и new_end > busy_start.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from ..models import AvailabilityBlock, Booking, Property
from ..timeutil import daterange, local_at, local_today, parse_hhmm, to_local

HOLDING = ("CONFIRMED", "CHECKED_IN")
# До скольки можно забронировать посуточно «на сегодня», если обычное время заезда уже прошло.
LATE_CHECKIN_UNTIL = time(23, 0)


def late_checkin_open(prop: Property, day: date, now: datetime) -> bool:
    """Сегодня, время заезда прошло, но ещё не 23:00 — можно заехать поздно вечером."""
    if day != local_today(now):
        return False
    return local_at(day, parse_hhmm(prop.checkin_time)) <= now < local_at(day, LATE_CHECKIN_UNTIL)


def round_up(dt: datetime, minutes: int) -> datetime:
    dt = dt.replace(second=0, microsecond=0)
    extra = (-dt.minute) % minutes
    return dt + timedelta(minutes=extra or minutes)


class InvalidWindow(ValueError):
    pass


@dataclass
class Busy:
    start: datetime          # начало занятости
    end: datetime            # конец занятости с учётом уборки
    kind: str                # booked / pending / blocked / checked_in
    booking: Booking | None = None
    block: AvailabilityBlock | None = None


def window(prop: Property, fmt: str, day: date, nights: int = 1, start_time: str | None = None,
           hours: int | None = None) -> tuple[datetime, datetime]:
    """Интервал брони в UTC для формата. Время заезда и выезда посуточно берётся у хозяина."""
    if fmt == "daily":
        if nights < 1:
            raise InvalidWindow("Выберите хотя бы одну ночь")
        return (local_at(day, parse_hhmm(prop.checkin_time)),
                local_at(day + timedelta(days=nights), parse_hhmm(prop.checkout_time)))
    if fmt == "day":
        return local_at(day, time(10)), local_at(day, time(20))
    if fmt == "overnight":
        return local_at(day, time(22)), local_at(day + timedelta(days=1), time(10))
    if fmt == "hourly":
        if not start_time or not hours:
            raise InvalidWindow("Выберите время начала и количество часов")
        if hours < prop.min_hours:
            raise InvalidWindow(f"Минимум {prop.min_hours} ч.")
        if hours > 12:
            raise InvalidWindow("Почасово — не больше 12 часов. Для дольше выберите посуточно")
        start = local_at(day, parse_hhmm(start_time))
        return start, start + timedelta(hours=hours)
    raise InvalidWindow("Неизвестный формат аренды")


def _active_booking_filter(now: datetime):
    return or_(Booking.status.in_(HOLDING), and_(Booking.status == "PENDING", Booking.expires_at > now))


def busy_intervals(db: Session, prop: Property, frm: datetime, to: datetime, now: datetime,
                   exclude_booking_id: int | None = None) -> list[Busy]:
    buffer = timedelta(minutes=prop.cleaning_minutes)
    q = select(Booking).where(Booking.property_id == prop.id, _active_booking_filter(now),
                              Booking.start_at < to + buffer, Booking.end_at > frm - buffer)
    if exclude_booking_id:
        q = q.where(Booking.id != exclude_booking_id)
    result: list[Busy] = []
    for b in db.scalars(q):
        kind = {"PENDING": "pending", "CHECKED_IN": "checked_in"}.get(b.status, "booked")
        result.append(Busy(b.start_at, b.end_at, kind, booking=b))
    blocks = db.scalars(select(AvailabilityBlock).where(
        AvailabilityBlock.property_id == prop.id, AvailabilityBlock.start_at < to, AvailabilityBlock.end_at > frm))
    result += [Busy(bl.start_at, bl.end_at, "blocked", block=bl) for bl in blocks]
    return result


def find_conflict(db: Session, prop: Property, start: datetime, end: datetime, now: datetime,
                  exclude_booking_id: int | None = None) -> Busy | None:
    """Первая занятость, мешающая интервалу [start, end). Между бронями — время уборки:
    новый гость не заезжает раньше, чем убрали после прошлого, и уезжает с запасом на уборку
    до следующего."""
    buffer = timedelta(minutes=prop.cleaning_minutes)
    for busy in sorted(busy_intervals(db, prop, start - buffer, end + buffer, now, exclude_booking_id),
                       key=lambda b: b.start):
        pad = buffer if busy.booking is not None and not busy.booking.cleaned else timedelta(0)
        if start < busy.end + pad and end + pad > busy.start:
            return busy
    return None


def lock_property(db: Session, property_id: int) -> Property | None:
    """PostgreSQL: блокировка строки объекта до конца транзакции. SQLite: запись уже
    сериализована BEGIN IMMEDIATE (см. db.py), FOR UPDATE там игнорируется."""
    return db.scalar(select(Property).where(Property.id == property_id).with_for_update())


def day_calendar(db: Session, prop: Property, start: date, days: int, now: datetime,
                 for_host: bool = False, viewer_id: int | None = None) -> list[dict]:
    """Состояние каждой ночи для календаря. Гостю — без имён и телефонов.
    Свои брони гость видит отдельно (state mine / mine_pending), чужие — просто «занято»."""
    from .pricing import night_price  # локальный импорт: избегаем циклов

    today = local_today(now)
    frm = local_at(start, time(0))
    to = local_at(start + timedelta(days=days + 1), time(23, 59))
    busies = busy_intervals(db, prop, frm, to, now)
    rules = prop.price_rules
    buffer = timedelta(minutes=prop.cleaning_minutes)
    out = []
    for day in daterange(start, start + timedelta(days=days)):
        night_start, night_end = window(prop, "daily", day, 1)
        price, price_source = night_price(prop, rules, day)
        item: dict = {"date": day.isoformat(), "price": price, "price_source": price_source, "state": "available"}
        late = late_checkin_open(prop, day, now)
        if late:
            item["late_checkin"] = True
        if day < today or (night_start <= now and not late) or (prop.closed_until and day <= prop.closed_until):
            item["state"] = "closed" if day >= today and prop.closed_until and day <= prop.closed_until else "past"
        else:
            hit = None
            for busy in busies:
                pad = buffer if busy.booking is not None and not busy.booking.cleaned else timedelta(0)
                if night_start < busy.end + pad and night_end + pad > busy.start:
                    hit = busy
                    if busy.kind != "pending":
                        break
            mine = None
            if viewer_id is not None and not for_host:
                mine = next((b.booking for b in busies if b.booking is not None and b.booking.guest_id == viewer_id
                             and b.booking.start_at < night_end and b.booking.end_at > night_start), None)
            if mine is not None:
                item["state"] = "mine_pending" if mine.status == "PENDING" else "mine"
                item["mine"] = {"id": mine.id, "code": mine.code, "status": mine.status}
            elif hit is not None:
                state = hit.kind
                if hit.booking is not None and hit.booking.format == "hourly" and hit.kind != "pending":
                    state = "partial"  # днём есть почасовая бронь: сутки заняты, часы — частично
                elif hit.booking is not None and hit.kind != "pending" \
                        and not (hit.booking.start_at < night_end and hit.booking.end_at > night_start):
                    state = "cleaning"  # ночь задевает только время уборки
                item["state"] = state
                if for_host:
                    if hit.booking is not None:
                        b = hit.booking
                        item["booking"] = {"id": b.id, "code": b.code, "guest": b.guest_name or "Без имени",
                                           "status": b.status, "source": b.source, "format": b.format}
                    elif hit.block is not None:
                        item["block"] = {"id": hit.block.id, "reason": hit.block.reason}
        out.append(item)
    return out


def hour_slots(db: Session, prop: Property, day: date, now: datetime) -> list[dict]:
    """Почасовые слоты дня: свободен ли час для начала/продолжения брони."""
    buffer = timedelta(minutes=prop.cleaning_minutes)
    frm, to = local_at(day, time(0)), local_at(day + timedelta(days=1), time(0))
    busies = busy_intervals(db, prop, frm - buffer, to + buffer, now)
    slots = []
    for hour in range(24):
        s = local_at(day, time(hour))
        e = s + timedelta(hours=1)
        state = "past" if e <= now else "available"
        if state == "available":
            for busy in busies:
                pad = buffer if busy.booking is not None and not busy.booking.cleaned else timedelta(0)
                if s < busy.end + pad and e > busy.start:
                    state = "cleaning" if busy.booking is not None and s >= busy.end else busy.kind
                    break
        slots.append({"hour": f"{hour:02d}:00", "state": state})
    return slots


def alternative_dates(db: Session, prop: Property, fmt: str, day: date, nights: int, now: datetime,
                      start_time: str | None = None, hours: int | None = None, limit: int = 3) -> list[date]:
    """Ближайшие даты с тем же количеством ночей (или то же время в другие дни)."""
    today = local_today(now)
    found: list[date] = []
    for shift in range(1, 45):
        for candidate in (day + timedelta(days=shift), day - timedelta(days=shift)):
            if candidate < today or candidate in found:
                continue
            try:
                s, e = window(prop, fmt, candidate, nights, start_time, hours)
            except InvalidWindow:
                return []
            if s > now and not find_conflict(db, prop, s, e, now):
                found.append(candidate)
                if len(found) >= limit:
                    return sorted(found)
    return sorted(found)


def to_local_date(dt: datetime) -> date:
    return to_local(dt).date()
