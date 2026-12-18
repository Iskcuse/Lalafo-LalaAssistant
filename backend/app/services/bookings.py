"""Бронирование: создание, статусы, истечение заявок, ручные брони, закрытия, изменения.

Все изменения занятости идут внутри одной транзакции с блокировкой объекта
(availability.lock_property), поэтому две одновременные брони на одни даты невозможны.
"""
from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import tx
from ..models import (
    AvailabilityBlock,
    Booking,
    BookingModification,
    BookingPriceItem,
    BookingStatusHistory,
    Listing,
    Payment,
    Property,
    User,
)
from ..timeutil import fmt_date, fmt_dt, fmt_money, local_today, to_local
from . import availability as av
from . import chat
from .notify import notify
from .pricing import Quote, format_available, quote

TRANSITIONS: dict[str, set[str]] = {
    "DRAFT": {"PENDING", "CANCELLED"},
    "PENDING": {"CONFIRMED", "REJECTED", "EXPIRED", "CANCELLED"},
    "CONFIRMED": {"CHECKED_IN", "CANCELLED", "NO_SHOW", "COMPLETED"},
    "CHECKED_IN": {"COMPLETED"},
    "COMPLETED": set(), "REJECTED": set(), "EXPIRED": set(), "CANCELLED": set(), "NO_SHOW": set(),
}

STATUS_RU = {"DRAFT": "Черновик", "PENDING": "Ждёт ответа хозяина", "CONFIRMED": "Подтверждена",
             "CHECKED_IN": "Гость заселился", "COMPLETED": "Завершена", "REJECTED": "Отклонена",
             "EXPIRED": "Истекла", "CANCELLED": "Отменена", "NO_SHOW": "Гость не приехал"}

# Правила отмены: сколько часов до заезда отмена бесплатна и какая доля удерживается позже.
CANCELLATION = {
    "flexible": (24, 0, "Бесплатная отмена за 24 часа до заезда, позже — удерживается стоимость первой ночи"),
    "moderate": (5 * 24, 50, "Бесплатная отмена за 5 дней до заезда, позже — удерживается 50%"),
    "strict": (14 * 24, 100, "Бесплатная отмена за 14 дней до заезда, позже деньги не возвращаются"),
}


class BookingError(Exception):
    def __init__(self, status: int, message: str, **extra):
        super().__init__(message)
        self.status = status
        self.message = message
        self.extra = extra


@dataclass
class Request:
    format: str
    day: date
    nights: int = 1
    start_time: str | None = None
    hours: int | None = None
    guests: int = 1
    early_checkin: bool = False
    late_checkout: bool = False


# ---------- общие помощники ----------

def new_code(db: Session) -> str:
    while True:
        code = "LB-" + "".join(secrets.choice("ABCDEFGHJKMNPQRSTUVWXYZ23456789") for _ in range(6))
        if not db.scalar(select(Booking.id).where(Booking.code == code)):
            return code


def set_status(db: Session, booking: Booking, to: str, actor: User | None = None, note: str = "") -> None:
    if to not in TRANSITIONS[booking.status]:
        raise BookingError(409, f"Нельзя перевести бронь из «{STATUS_RU[booking.status]}» в «{STATUS_RU[to]}»")
    db.add(BookingStatusHistory(booking_id=booking.id, from_status=booking.status, to_status=to,
                                actor_id=actor.id if actor else None, note=note))
    booking.status = to
    if to != "PENDING":
        booking.expires_at = None


def expire_pending(db: Session, now: datetime, property_id: int | None = None) -> int:
    """Просроченные заявки освобождают даты. Вызывается перед операциями с бронями и
    фоновой задачей раз в минуту. Коммит делает вызывающий код."""
    q = select(Booking).where(Booking.status == "PENDING", Booking.expires_at <= now)
    if property_id:
        q = q.where(Booking.property_id == property_id)
    expired = list(db.scalars(q))
    for b in expired:
        set_status(db, b, "EXPIRED", note="Хозяин не ответил вовремя")
        notify(db, b.guest_id, "expired", f"Заявка {b.code} истекла: хозяин не ответил. Даты снова свободны.",
               f"#/booking/{b.id}")
        chat.system_message(db, b, f"Заявка {b.code} истекла: хозяин не ответил за {settings.pending_minutes} мин.")
    return len(expired)


def auto_close(db: Session, now: datetime) -> int:
    """Гость заселён, а выезд прошёл больше 12 часов назад и хозяин не отметил — закрываем сами,
    чтобы бронь не висела в календаре. Коммит делает вызывающий код."""
    stale = list(db.scalars(select(Booking).where(Booking.status == "CHECKED_IN",
                                                  Booking.end_at <= now - timedelta(hours=12))))
    for b in stale:
        set_status(db, b, "COMPLETED", note="Закрыто автоматически: время выезда прошло")
        notify(db, b.guest_id, "completed",
               f"Спасибо за проживание! Оставьте отзыв о «{b.property.name}»", f"#/booking/{b.id}")
    return len(stale)


def needs_outcome(b: Booking, now: datetime) -> bool:
    """Подтверждённая бронь, у которой заезд прошёл, а хозяин не отметил итог."""
    return b.status == "CONFIRMED" and b.start_at + timedelta(hours=2) <= now


def build_window(prop: Property, req: Request, now: datetime | None = None) -> tuple[datetime, datetime]:
    try:
        start, end = av.window(prop, req.format, req.day, req.nights, req.start_time, req.hours)
    except av.InvalidWindow as e:
        raise BookingError(422, str(e)) from e
    if now is not None and req.format == "daily" and av.late_checkin_open(prop, req.day, now):
        # Поздний заезд сегодня: время заезда уже наступило — бронь начинается с ближайших 15 минут.
        start = av.round_up(now, 15)
    return start, end


def validate_request(prop: Property, listing: Listing | None, req: Request, start: datetime, now: datetime) -> None:
    if not prop.booking_enabled or (listing is not None and not listing.is_active):
        raise BookingError(409, "Бронирование для этого объекта сейчас выключено. Напишите хозяину в чат")
    if prop.closed_until and req.day <= prop.closed_until:
        raise BookingError(409, f"Объект закрыт до {fmt_date(prop.closed_until)}")
    if req.format not in ("hourly", "day", "overnight", "daily") or not format_available(prop, req.format) or \
            (listing is not None and req.format not in listing.formats):
        raise BookingError(422, "Этот формат аренды здесь недоступен")
    if req.guests < 1 or req.guests > prop.capacity:
        raise BookingError(422, f"Здесь можно разместить не больше {prop.capacity} гостей")
    if req.format == "daily" and req.nights > settings.max_nights:
        raise BookingError(422, f"Не больше {settings.max_nights} ночей за одну бронь")
    if start <= now:
        if req.format == "daily" and req.day == local_today(now):
            raise BookingError(422, f"Заезд на сегодня принимается до {av.LATE_CHECKIN_UNTIL:%H:%M}. "
                                    "Выберите дату с завтрашнего дня")
        raise BookingError(422, "Это время уже прошло. Выберите будущие даты")
    if req.day > local_today(now) + timedelta(days=365):
        raise BookingError(422, "Бронировать можно не дальше чем на год вперёд")


def make_quote(db: Session, prop: Property, req: Request, now: datetime) -> Quote:
    start, end = build_window(prop, req, now)
    return quote(prop, prop.price_rules, req.format, start, end, req.guests, req.early_checkin, req.late_checkout,
                 now)


def conflict_error(db: Session, prop: Property, req: Request, busy: av.Busy, now: datetime) -> BookingError:
    alts = av.alternative_dates(db, prop, req.format, req.day, req.nights, now, req.start_time, req.hours)
    others = alternative_properties(db, prop, req, now)
    return BookingError(409, "Эти даты уже заняты. Выберите другие — ближайшие свободные ниже",
                        alternatives=[d.isoformat() for d in alts],
                        alternative_properties=[{"listing_id": lid, "name": name} for lid, name in others])


def alternative_properties(db: Session, prop: Property, req: Request, now: datetime) -> list[tuple[int, str]]:
    """Другие свободные объекты того же хозяина на тот же период."""
    result = []
    others = db.scalars(select(Property).where(Property.owner_id == prop.owner_id, Property.id != prop.id,
                                               Property.booking_enabled.is_(True)))
    for other in others:
        if req.guests > other.capacity or not format_available(other, req.format):
            continue
        try:
            s, e = av.window(other, req.format, req.day, req.nights, req.start_time, req.hours)
        except av.InvalidWindow:
            continue
        if not av.find_conflict(db, other, s, e, now):
            listing = next((x for x in other.listings if x.is_active and req.format in x.formats), None)
            if listing:
                result.append((listing.id, other.name))
    return result


def _store_items(booking: Booking, q: Quote) -> None:
    booking.items = [BookingPriceItem(label=line.label, amount=line.amount, kind=line.kind) for line in q.lines]


# ---------- бронь гостем ----------

def create_guest_booking(db: Session, guest: User, listing: Listing, req: Request, name: str, phone: str,
                         comment: str, arrival_time: str | None, expected_total: int | None,
                         request_key: str | None, now: datetime) -> Booking:
    if request_key:
        existing = db.scalar(select(Booking).where(Booking.request_key == request_key))
        if existing is not None:
            if existing.guest_id != guest.id:
                raise BookingError(409, "Повторный запрос отклонён")
            return existing  # двойное нажатие «Забронировать» — та же бронь

    with tx(db):
        prop = av.lock_property(db, listing.property_id)
        if prop.owner_id == guest.id:
            raise BookingError(409, "Нельзя бронировать свой объект. Для своих броней есть «Добавить бронь»")
        expire_pending(db, now, prop.id)
        start, end = build_window(prop, req, now)
        validate_request(prop, listing, req, start, now)
        busy = av.find_conflict(db, prop, start, end, now)
        if busy:
            raise conflict_error(db, prop, req, busy, now)
        q = quote(prop, prop.price_rules, req.format, start, end, req.guests, req.early_checkin,
                  req.late_checkout, now)
        if expected_total is not None and expected_total != q.total:
            raise BookingError(409, "Цена изменилась, пока вы оформляли бронь. Проверьте новую сумму",
                               new_total=q.total, code="price_changed")
        instant = prop.instant_booking
        booking = Booking(
            code=new_code(db), property_id=prop.id, listing_id=listing.id, guest_id=guest.id, format=req.format,
            start_at=start, end_at=end, guests=req.guests, guest_name=name, guest_phone=phone, comment=comment,
            arrival_time=arrival_time, early_checkin=req.early_checkin, late_checkout=req.late_checkout,
            status="DRAFT", total=q.total, deposit=q.deposit, source="lalafo", request_key=request_key,
            deposit_status="DUE" if q.deposit else "NONE")
        _store_items(booking, q)
        db.add(booking)
        db.flush()
        if instant:
            set_status(db, booking, "PENDING", guest)
            set_status(db, booking, "CONFIRMED", None, "Мгновенное бронирование")
            notify(db, prop.owner_id, "new_booking", f"Новая бронь {booking.code}: {name}, {when(booking)}",
                   f"#/host/bookings/{booking.id}")
        else:
            booking.expires_at = now + timedelta(minutes=settings.pending_minutes)
            set_status(db, booking, "PENDING", guest)
            notify(db, prop.owner_id, "new_request",
                   f"Новая заявка {booking.code}: {name}, {when(booking)}. Ответьте за {settings.pending_minutes} мин.",
                   f"#/host/bookings/{booking.id}")
        chat.booking_card(db, booking, guest)
    return booking


def when(b: Booking) -> str:
    start, end = to_local(b.start_at), to_local(b.end_at)
    if b.format == "hourly" or start.date() == end.date():
        return f"{fmt_date(start.date())}, {start:%H:%M}–{end:%H:%M}"
    return f"{fmt_date(start.date())} {start:%H:%M} → {fmt_date(end.date())} {end:%H:%M}"


# ---------- действия хозяина ----------

def confirm(db: Session, booking: Booking, host: User, now: datetime) -> Booking:
    with tx(db):
        av.lock_property(db, booking.property_id)
        expire_pending(db, now, booking.property_id)
        db.refresh(booking)
        if booking.status == "EXPIRED":
            raise BookingError(409, "Заявка уже истекла, даты освободились. Попросите гостя отправить её снова")
        set_status(db, booking, "CONFIRMED", host)
        notify(db, booking.guest_id, "confirmed", f"Бронь {booking.code} подтверждена: {when(booking)}",
               f"#/booking/{booking.id}")
        chat.system_message(db, booking, f"Хозяин подтвердил бронь {booking.code}. Ждите запрос на оплату.")
    return booking


def reject(db: Session, booking: Booking, host: User, reason: str, now: datetime) -> Booking:
    with tx(db):
        expire_pending(db, now, booking.property_id)
        db.refresh(booking)
        set_status(db, booking, "REJECTED", host, reason)
        notify(db, booking.guest_id, "rejected", f"Хозяин отклонил заявку {booking.code}", f"#/booking/{booking.id}")
        tail = f" Причина: {reason}" if reason else ""
        chat.system_message(db, booking, f"Заявка {booking.code} отклонена.{tail}")
    return booking


HOST_ACTIONS = {"check_in": "CHECKED_IN", "check_out": "COMPLETED", "complete": "COMPLETED", "no_show": "NO_SHOW"}
UNDO_MINUTES = 15
_UNDO_LABEL = {"CHECKED_IN": "Гость заселился", "COMPLETED": "Гость прожил", "NO_SHOW": "Не приехал"}


def undo_info(booking: Booking, now: datetime) -> dict | None:
    """Хозяин нажал отметку по ошибке — 15 минут её можно отменить, пока деньги не ушли и нет спора."""
    if booking.status not in _UNDO_LABEL or booking.dispute or booking.payout_released_at:
        return None
    last = max(booking.history, key=lambda h: (h.created_at, h.id), default=None)
    if last is None or last.to_status != booking.status or last.from_status != "CONFIRMED" or not last.actor_id:
        return None
    if last.note.startswith("Ранний выезд"):
        return None  # ночи уже освободились в календаре — откат запутает гостей
    created = last.created_at if last.created_at.tzinfo else last.created_at.replace(tzinfo=now.tzinfo)
    until = created + timedelta(minutes=UNDO_MINUTES)
    return {"label": _UNDO_LABEL[booking.status], "until": until} if now <= until else None


def undo_mark(db: Session, booking: Booking, host: User, now: datetime) -> Booking:
    with tx(db):
        info = undo_info(booking, now)
        if info is None:
            raise BookingError(409, f"Отметку можно отменить только в течение {UNDO_MINUTES} минут, пока нет спора "
                                    "и деньги ещё у lalafo")
        booking.history.append(BookingStatusHistory(from_status=booking.status, to_status="CONFIRMED", actor_id=host.id,
                                                    note=f"Хозяин отменил отметку «{info['label']}»"))
        booking.status = "CONFIRMED"
        chat.system_message(db, booking, f"Хозяин отменил отметку «{info['label']}» по брони {booking.code}.")
    return booking


def host_transition(db: Session, booking: Booking, host: User, action: str, now: datetime) -> Booking:
    target = HOST_ACTIONS[action]
    with tx(db):
        note = ""
        if action == "check_in" and now < booking.start_at - timedelta(hours=6):
            raise BookingError(409, "Отметить заселение можно не раньше чем за 6 часов до заезда")
        if action == "complete" and (booking.status != "CONFIRMED" or now < booking.start_at):
            raise BookingError(409, "«Гость прожил» можно отметить только после начала брони")
        if action == "no_show":
            if now < booking.start_at:
                raise BookingError(409, "«Не приехал» можно отметить только после времени заезда. "
                                        "Если планы поменялись раньше — отмените бронь, гостю вернутся деньги")
            note = "Хозяин отметил: гость не приехал"
        if action == "check_out" and now < booking.end_at:
            # Ранний выезд: оставшиеся ночи освобождаются в календаре.
            note = f"Ранний выезд, освобождено с {fmt_dt(to_local(now))}"
            booking.end_at = max(now.replace(second=0, microsecond=0), booking.start_at + timedelta(minutes=1))
        set_status(db, booking, target, host, note)
        if target == "COMPLETED":
            notify(db, booking.guest_id, "completed",
                   f"Спасибо за проживание! Оставьте отзыв о «{booking.property.name}»", f"#/booking/{booking.id}")
        if target == "NO_SHOW":
            notify(db, booking.guest_id, "no_show",
                   f"Хозяин отметил, что вы не приехали ({booking.code}). Если это ошибка — оспорьте в брони",
                   f"#/booking/{booking.id}")
            chat.system_message(db, booking, f"Хозяин отметил, что гость не приехал ({booking.code}). "
                                             "Гость может оспорить это в течение 3 дней.")
    return booking


DISPUTE_DAYS = 3


RELEASE_HOURS = 24  # столько часов после заезда деньги ещё у lalafo: гость может сообщить о проблеме


def release_at(booking: Booking) -> datetime:
    return booking.start_at + timedelta(hours=RELEASE_HOURS)


def payout(booking: Booking, now: datetime) -> dict:
    """Безопасная сделка: где сейчас деньги гостя. Это состояние в базе и виртуальный баланс хозяина;
    сами деньги лежат на номинальном счёте платформы у платёжного шлюза (см. payments.py).

    HELD — удержаны до заезда и ещё RELEASE_HOURS; FROZEN — спор, ждём решения поддержки;
    RELEASED — выплачены хозяину (Payout API); REFUNDED — вернули гостю (Refund / Void);
    DIRECT — гость заплатил хозяину напрямую (наличные), защита не действует; NONE — ещё не платили.
    """
    from .payments import paid_amount
    paid = [p for p in booking.payments if p.kind == "rental" and p.status == "succeeded"]
    if booking.payment_status == "REFUNDED" or booking.status in ("CANCELLED", "REJECTED", "EXPIRED"):
        return {"state": "REFUNDED" if paid else "NONE"}
    if not paid:
        return {"state": "NONE"}
    if all(p.method == "cash" for p in paid):
        return {"state": "DIRECT"}
    amount = paid_amount(booking)
    if booking.dispute and not booking.dispute_result:
        return {"state": "FROZEN", "amount": amount}
    if booking.payout_released_at:
        return {"state": "RELEASED", "amount": amount, "at": booking.payout_released_at}
    if booking.status == "NO_SHOW":
        marked = max((h.created_at for h in booking.history if h.to_status == "NO_SHOW"), default=booking.updated_at)
        until = marked + timedelta(days=DISPUTE_DAYS)
        return {"state": "RELEASED", "amount": amount, "at": until} if now >= until else \
            {"state": "HELD", "amount": amount, "until": until}
    until = release_at(booking)
    if booking.status in ("CHECKED_IN", "COMPLETED") and now >= until:
        return {"state": "RELEASED", "amount": amount, "at": until}
    return {"state": "HELD", "amount": amount, "until": until}


def can_release(booking: Booking, now: datetime) -> bool:
    """Гость может сам отпустить деньги хозяину, когда заселился и всё в порядке."""
    return (payout(booking, now)["state"] == "HELD" and booking.status in ("CHECKED_IN", "COMPLETED", "CONFIRMED")
            and now >= booking.start_at)


def release_payout(db: Session, booking: Booking, guest: User, now: datetime) -> Booking:
    with tx(db):
        if not can_release(booking, now):
            raise BookingError(409, "Подтвердить можно после заезда, пока деньги ещё у lalafo и нет спора")
        booking.payout_released_at = now
        db.add(BookingStatusHistory(booking_id=booking.id, from_status=booking.status, to_status=booking.status,
                                    actor_id=guest.id, note="Гость подтвердил: всё в порядке, деньги хозяину"))
        notify(db, booking.property.owner_id, "payout", f"Гость подтвердил заселение — деньги за {booking.code} ваши",
               f"#/host/bookings/{booking.id}")
    return booking


def can_dispute(booking: Booking, now: datetime) -> bool:
    if booking.dispute:
        return False
    if booking.status in ("NO_SHOW", "COMPLETED"):
        marked = max((h.created_at for h in booking.history if h.to_status == booking.status),
                     default=booking.updated_at)
        if now <= marked + timedelta(days=DISPUTE_DAYS):
            return True
    # Заселение пошло не так (не пустили, жильё не как на фото) — пока деньги у lalafo.
    return (booking.status in ("CONFIRMED", "CHECKED_IN", "COMPLETED") and now >= booking.start_at
            and payout(booking, now)["state"] == "HELD")


def open_dispute(db: Session, booking: Booking, guest: User, text: str, now: datetime) -> Booking:
    with tx(db):
        if not can_dispute(booking, now):
            raise BookingError(409, "Сообщить о проблеме можно после заезда, пока деньги у lalafo, "
                                    f"или в течение {DISPUTE_DAYS} дней после отметки «не приехал» — один раз")
        booking.dispute = text
        booking.dispute_at = now
        db.add(BookingStatusHistory(booking_id=booking.id, from_status=booking.status, to_status=booking.status,
                                    actor_id=guest.id, note=f"Спор гостя: {text}"))
        notify(db, booking.property.owner_id, "dispute", f"Гость оспаривает бронь {booking.code}",
               f"#/host/bookings/{booking.id}")
        chat.system_message(db, booking, f"Гость оспаривает бронь {booking.code}: «{text}». Деньги остаются "
                                         "у lalafo, пока поддержка не разберётся.")
    return booking


def resolve_dispute(db: Session, booking: Booking, result: str, comment: str, now: datetime) -> Booking:
    """Поддержка lalafo решает спор по истории брони и переписке: выплатить хозяину или вернуть гостю.
    Оплата — симуляция: «возврат» и «выплата» — записи в брони, настоящие деньги не двигаются."""
    from .payments import paid_amount, recalc_payment_status
    with tx(db):
        if not booking.dispute or booking.dispute_result:
            raise BookingError(409, "Спора нет или он уже решён")
        if result not in ("host", "guest"):
            raise BookingError(422, "Решение: host или guest")
        booking.dispute_result, booking.dispute_resolved_at = result, now
        if result == "host":
            booking.payout_released_at = now
            text = "Спор решён в пользу хозяина: деньги переведены хозяину."
        else:
            paid = paid_amount(booking, "rental") - paid_amount(booking, "refund")
            if paid > 0:
                booking.payments.append(Payment(booking_id=booking.id, kind="refund", method="other", amount=paid,
                                                status="succeeded", note="Возврат по решению поддержки"))
            if booking.deposit_status == "HELD":
                booking.payments.append(Payment(booking_id=booking.id, kind="deposit_return", method="other",
                                                amount=booking.deposit, status="succeeded",
                                                note="Возврат залога по решению поддержки"))
            recalc_payment_status(booking)
            text = f"Спор решён в пользу гостя: {fmt_money(paid)} возвращены гостю."
        if comment:
            text += f" Комментарий поддержки: {comment}"
        booking.history.append(BookingStatusHistory(from_status=booking.status, to_status=booking.status,
                                                    note=f"Поддержка lalafo: {text}"))
        for uid in (booking.guest_id, booking.property.owner_id):
            if uid:
                notify(db, uid, "dispute", f"Бронь {booking.code}: {text}",
                       f"#/booking/{booking.id}" if uid == booking.guest_id else f"#/host/bookings/{booking.id}")
        chat.system_message(db, booking, f"Бронь {booking.code}. {text}")
    return booking


def cancellation_terms(booking: Booking, now: datetime) -> dict:
    hours_free, penalty_pct, text = CANCELLATION.get(booking.property.cancellation_policy, CANCELLATION["flexible"])
    hours_left = (booking.start_at - now).total_seconds() / 3600
    free = hours_left >= hours_free or booking.status == "PENDING"
    if free:
        penalty = 0
    elif booking.property.cancellation_policy == "flexible":
        night_items = [i.amount for i in booking.items if i.kind in ("night", "hours")]
        penalty = night_items[0] if night_items else 0
    else:
        penalty = booking.total * penalty_pct // 100
    return {"free": free, "penalty": penalty, "policy": text}


LATE_HOST_CANCEL_HOURS = 48


def host_cancellations(db: Session, owner_id: int, now: datetime) -> int:
    """Сколько броней хозяин отменил за год — видно гостям в объявлении."""
    from sqlalchemy import func
    return db.scalar(select(func.count(Booking.id)).join(Property, Property.id == Booking.property_id)
                     .where(Property.owner_id == owner_id, Booking.cancelled_by == "host",
                            Booking.source == "lalafo", Booking.updated_at >= now - timedelta(days=365))) or 0


def cancel(db: Session, booking: Booking, actor: User, side: str, reason: str, now: datetime) -> dict:
    from . import payments
    reason = (reason or "").strip()
    if side == "host":
        if booking.status == "CONFIRMED" and booking.start_at <= now:
            raise BookingError(409, "Бронь уже началась. Отметьте «Гость заселился», «Гость прожил» или "
                                    "«Не приехал» — так календарь освободится честно для обеих сторон")
        if booking.source == "lalafo" and len(reason) < 5:
            raise BookingError(422, "Напишите гостю причину отмены (не короче 5 символов)")
    with tx(db):
        terms = cancellation_terms(booking, now) if side == "guest" else {"free": True, "penalty": 0, "policy": ""}
        late = side == "host" and booking.start_at - now < timedelta(hours=LATE_HOST_CANCEL_HOURS)
        who = "Отменил гость" if side == "guest" else "Отменил хозяин"
        paid_before = payments.paid_amount(booking, "rental") - payments.paid_amount(booking, "refund")
        set_status(db, booking, "CANCELLED", actor, f"{who}: {reason}" if reason else who)
        booking.cancelled_by = side
        payments.refund_on_cancel(db, booking, terms["penalty"], actor)
        refund = max(0, paid_before - terms["penalty"])
        other = booking.property.owner_id if side == "guest" else booking.guest_id
        text = f"Бронь {booking.code} отменена ({when(booking)})"
        if side == "host" and refund:
            text += f". Возврат {fmt_money(refund)} оформлен полностью"
        notify(db, other, "cancelled", text,
               f"#/host/bookings/{booking.id}" if side == "guest" else f"#/booking/{booking.id}")
        kept = f" Удержано по правилам отмены: {fmt_money(terms['penalty'])}." if terms["penalty"] else ""
        back = f" Гостю возвращено {fmt_money(refund)}." if refund else ""
        msg = f"Бронь {booking.code} отменена ({who.lower()}).{kept}{back}"
        if side == "host":
            msg += f" Причина: {reason}." if reason else ""
            alts = _alternatives_for(db, booking, now)
            if alts:
                msg += " Свободные варианты у этого хозяина: " + ", ".join(name for _, name in alts) + "."
        chat.system_message(db, booking, msg)
    return terms | {"refund": refund, "late": late}


def _alternatives_for(db: Session, booking: Booking, now: datetime) -> list[tuple[int, str]]:
    start, end = to_local(booking.start_at), to_local(booking.end_at)
    nights = max(1, (end.date() - start.date()).days)
    req = Request(booking.format, start.date(), nights,
                  f"{start:%H:%M}" if booking.format == "hourly" else None,
                  max(1, round((booking.end_at - booking.start_at).total_seconds() / 3600))
                  if booking.format == "hourly" else None, booking.guests)
    try:
        return alternative_properties(db, booking.property, req, now)
    except Exception:  # подсказка необязательна, отмену она не должна ломать
        return []


def create_manual(db: Session, host: User, prop: Property, start: datetime, end: datetime, total: int,
                  guest_name: str, guest_phone: str, guests: int, source: str, payment_status: str, note: str,
                  fmt: str, now: datetime) -> Booking:
    with tx(db):
        prop = av.lock_property(db, prop.id)
        expire_pending(db, now, prop.id)
        if guests > prop.capacity:
            raise BookingError(422, f"Вместимость объекта — {prop.capacity} гостей")
        busy = av.find_conflict(db, prop, start, end, now)
        if busy:
            what = f"бронь {busy.booking.code} ({busy.booking.guest_name or 'без имени'})" if busy.booking \
                else "закрытые даты"
            raise BookingError(409, f"На это время уже есть {what}. Двойная бронь не создана")
        booking = Booking(code=new_code(db), property_id=prop.id, guest_id=None, format=fmt, start_at=start,
                          end_at=end, guests=guests, guest_name=guest_name, guest_phone=guest_phone,
                          status="DRAFT", total=total, deposit=0, source=source, internal_note=note,
                          payment_status=payment_status)
        booking.items = [BookingPriceItem(label="Согласованная цена", amount=total, kind="fee")]
        db.add(booking)
        db.flush()
        set_status(db, booking, "PENDING", host, "Ручная бронь")
        set_status(db, booking, "CONFIRMED", host, "Ручная бронь")
    return booking


def create_block(db: Session, prop: Property, start: datetime, end: datetime, reason: str,
                 now: datetime) -> AvailabilityBlock:
    with tx(db):
        av.lock_property(db, prop.id)
        expire_pending(db, now, prop.id)
        busy = av.find_conflict(db, prop, start, end, now)
        if busy and busy.booking is not None:
            raise BookingError(409, f"Нельзя закрыть даты поверх брони {busy.booking.code}. Сначала отмените или "
                                    f"перенесите её")
        block = AvailabilityBlock(property_id=prop.id, start_at=start, end_at=end, reason=reason)
        db.add(block)
    return block


# ---------- изменения брони ----------

def propose_change(db: Session, booking: Booking, actor: User, side: str, kind: str, new_prop: Property,
                   start: datetime, end: datetime, note: str, now: datetime) -> BookingModification:
    """Гость: другие даты или продление. Хозяин: альтернатива (даты или другой объект).
    Ничего не меняется, пока вторая сторона не согласится."""
    if booking.status not in ("PENDING", "CONFIRMED", "CHECKED_IN"):
        raise BookingError(409, "Эту бронь уже нельзя изменить")
    if new_prop.owner_id != booking.property.owner_id:
        raise BookingError(404, "Объект не найден")
    if booking.guests > new_prop.capacity:
        raise BookingError(422, f"В «{new_prop.name}» помещается не больше {new_prop.capacity} гостей")
    exclude = booking.id if new_prop.id == booking.property_id else None
    busy = av.find_conflict(db, new_prop, start, end, now, exclude_booking_id=exclude)
    if busy:
        raise BookingError(409, "Эти даты заняты. Выберите другие")
    if kind == "extend":
        if new_prop.id != booking.property_id or start != booking.start_at or end <= booking.end_at:
            raise BookingError(422, "Продление — это более поздний выезд в том же объекте")
        extra = quote(new_prop, new_prop.price_rules, booking.format, booking.end_at, end, booking.guests, now=now)
        new_total = booking.total + extra.total - new_prop.cleaning_fee  # уборка уже в исходной цене
    else:
        new_total = quote(new_prop, new_prop.price_rules, booking.format, start, end, booking.guests,
                          booking.early_checkin, booking.late_checkout, now).total
    mod = BookingModification(booking_id=booking.id, kind=kind, proposed_by=side, new_property_id=new_prop.id,
                              new_start_at=start, new_end_at=end, new_total=new_total, note=note)
    db.add(mod)
    db.flush()
    target = booking.property.owner_id if side == "guest" else booking.guest_id
    label = {"change_dates": "перенос дат", "extend": "продление", "alternative": "альтернативу"}[kind]
    notify(db, target, "modification", f"По брони {booking.code} предложили {label}: {fmt_dt(start)} → "
                                       f"{fmt_dt(end)}, {fmt_money(new_total)}",
           f"#/booking/{booking.id}" if side == "host" else f"#/host/bookings/{booking.id}")
    chat.system_message(db, booking, f"Предложено изменение брони {booking.code}: {new_prop.name}, "
                                     f"{fmt_dt(start)} → {fmt_dt(end)}, {fmt_money(new_total)}. Ждём ответа.")
    db.commit()
    return mod


def answer_change(db: Session, mod: BookingModification, actor: User, accept: bool, now: datetime) -> Booking:
    booking = db.get(Booking, mod.booking_id)
    with tx(db):
        if mod.status != "pending":
            raise BookingError(409, "На это предложение уже ответили")
        if not accept:
            mod.status = "declined"
            chat.system_message(db, booking, "Изменение брони отклонено. Бронь осталась прежней.")
            return booking
        new_prop = av.lock_property(db, mod.new_property_id)
        expire_pending(db, now, new_prop.id)
        exclude = booking.id if new_prop.id == booking.property_id else None
        if av.find_conflict(db, new_prop, mod.new_start_at, mod.new_end_at, now, exclude_booking_id=exclude):
            raise BookingError(409, "Пока вы решали, эти даты заняли. Предложение больше не действует")
        booking.property_id = new_prop.id
        booking.listing_id = next((x.id for x in new_prop.listings if x.is_active), booking.listing_id)
        booking.start_at, booking.end_at = mod.new_start_at, mod.new_end_at
        if mod.kind != "extend":
            q = quote(new_prop, new_prop.price_rules, booking.format, mod.new_start_at, mod.new_end_at,
                      booking.guests, booking.early_checkin, booking.late_checkout, now)
            _store_items(booking, q)
        else:
            extra = mod.new_total - booking.total
            booking.items.append(BookingPriceItem(label="Продление", amount=extra, kind="night"))
        booking.total = mod.new_total
        mod.status = "accepted"
        db.add(BookingStatusHistory(booking_id=booking.id, from_status=booking.status, to_status=booking.status,
                                    actor_id=actor.id, note=f"Изменение принято: {mod.kind}"))
        from . import payments
        payments.recalc_payment_status(booking)
        chat.system_message(db, booking, f"Изменение принято. Новые условия: {booking.property.name}, "
                                         f"{when(booking)}, {fmt_money(booking.total)}.")
        notify(db, booking.guest_id if mod.proposed_by == "host" else booking.property.owner_id, "modification",
               f"Изменение брони {booking.code} принято", f"#/booking/{booking.id}")
    return booking
