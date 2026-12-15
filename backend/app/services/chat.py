"""Чат гостя с хозяином: карточки броней, запросы оплаты, быстрые ответы бота и шаблоны хозяина.

Бот — не ИИ: он отвечает на типовые вопросы (свободно ли, цена, адрес, заезд, правила) по данным
объекта и календаря. Кнопка «Позвать хозяина» выключает бота в этом чате и уведомляет хозяина.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Booking, Conversation, Message, Payment, Property, QuickReplyTemplate, User
from ..timeutil import fmt_date, fmt_money, local_today, parse_hhmm, plural, to_local, utcnow
from .date_parser import detect_intent, parse_dates
from .notify import notify

PAYMENT_METHOD_RU = {"qr": "QR-код", "mbank": "MBANK", "odengi": "О!Деньги", "visa": "Карта VISA",
                     "cash": "При заселении", "other": "Другое"}

DEFAULT_TEMPLATES = [
    ("Свободно", "Здравствуйте! Да, на эти даты свободно. Цена — от {price} за сутки. Бронируйте прямо в объявлении."),
    ("Цена", "Сутки — {price}, ночи пт и сб — {weekend}. Залог {deposit} возвращается при выезде."),
    ("Адрес", "Адрес: {address}. Точное место отправлю после подтверждения брони."),
    ("Заселение", "Заезд с {checkin}, выезд до {checkout}. {instructions}"),
    ("Правила", "Правила: {rules}"),
    ("Оплата", "Отправил запрос на оплату в этом чате. Залог {deposit} — отдельно, вернётся при выезде."),
]


def conversation_for(db: Session, prop: Property, guest: User, listing_id: int | None = None) -> Conversation:
    conv = db.scalar(select(Conversation).where(Conversation.property_id == prop.id,
                                                Conversation.guest_id == guest.id))
    if conv is None:
        conv = Conversation(property_id=prop.id, listing_id=listing_id, guest_id=guest.id, host_id=prop.owner_id)
        db.add(conv)
        db.flush()
    return conv


def _add(db: Session, conv: Conversation, kind: str, text: str, sender_id: int | None = None,
         booking_id: int | None = None, payment_id: int | None = None) -> Message:
    msg = Message(conversation_id=conv.id, sender_id=sender_id, kind=kind, text=text, booking_id=booking_id,
                  payment_id=payment_id)
    db.add(msg)
    conv.updated_at = msg.created_at = utcnow()
    db.flush()
    return msg


def _booking_conv(db: Session, booking: Booking) -> Conversation | None:
    if booking.guest_id is None:
        return None  # ручная бронь хозяина: гостя на lalafo нет
    guest = db.get(User, booking.guest_id)
    return conversation_for(db, booking.property, guest, booking.listing_id)


def booking_card(db: Session, booking: Booking, guest: User) -> None:
    conv = conversation_for(db, booking.property, guest, booking.listing_id)
    _add(db, conv, "booking", f"Заявка на бронь {booking.code}", guest.id, booking_id=booking.id)


def system_message(db: Session, booking: Booking, text: str) -> None:
    conv = _booking_conv(db, booking)
    if conv is not None:
        _add(db, conv, "system", text, booking_id=booking.id)


def payment_message(db: Session, booking: Booking, payment: Payment, sender_id: int) -> None:
    conv = _booking_conv(db, booking)
    if conv is not None:
        _add(db, conv, "payment", f"Запрос на оплату: {fmt_money(payment.amount)}", sender_id,
             booking_id=booking.id, payment_id=payment.id)


def render_template(body: str, prop: Property) -> str:
    values = {
        "price": fmt_money(prop.price_daily), "weekend": fmt_money(prop.price_weekend or prop.price_daily),
        "deposit": fmt_money(prop.deposit), "address": f"{prop.city}, {prop.district}",
        "checkin": prop.checkin_time, "checkout": prop.checkout_time,
        "instructions": prop.checkin_instructions or "Подробности пришлю перед заездом.",
        "rules": prop.rules or "без особых правил", "name": prop.name,
    }
    return re.sub(r"\{(\w+)\}", lambda m: values.get(m.group(1), m.group(0)), body)


def ensure_default_templates(db: Session, owner_id: int) -> None:
    if not db.scalar(select(QuickReplyTemplate.id).where(QuickReplyTemplate.owner_id == owner_id)):
        for title, body in DEFAULT_TEMPLATES:
            db.add(QuickReplyTemplate(owner_id=owner_id, title=title, body=body))


def _host_off_hours(host: User, now: datetime) -> bool:
    t = to_local(now).time()
    start, end = parse_hhmm(host.work_from), parse_hhmm(host.work_to)
    return not (start <= t < end)


def guest_message(db: Session, conv: Conversation, guest: User, text: str, now: datetime) -> list[Message]:
    out = [_add(db, conv, "text", text, guest.id)]
    if conv.bot_enabled:
        reply = bot_reply(db, conv, text, now)
        if reply:
            out.append(_add(db, conv, "bot", reply))
    else:
        notify(db, conv.host_id, "message", f"{guest.name}: {text[:120]}", f"#/chat/{conv.id}")
    return out


def call_host(db: Session, conv: Conversation, guest: User, now: datetime) -> Message:
    conv.bot_enabled = False
    conv.host_requested = True
    host = db.get(User, conv.host_id)
    tail = " Сейчас нерабочее время хозяина, он ответит утром." if _host_off_hours(host, now) else ""
    notify(db, conv.host_id, "call_host", f"{guest.name} просит ответить лично в чате по «{conv.property.name}»",
           f"#/chat/{conv.id}")
    return _add(db, conv, "system", "Гость попросил ответить хозяина. Бот больше не отвечает в этом чате." + tail)


def host_message(db: Session, conv: Conversation, host: User, text: str) -> Message:
    conv.host_requested = False
    notify(db, conv.guest_id, "message", f"Хозяин ответил: {text[:120]}", f"#/chat/{conv.id}")
    return _add(db, conv, "text", text, host.id)


def bot_reply(db: Session, conv: Conversation, text: str, now: datetime) -> str:
    """Быстрый ответ по данным объекта. Цены и свободные даты считает тот же код, что и бронь."""
    from . import availability as av
    from .pricing import quote

    prop = conv.property
    q = text.lower()
    intent = detect_intent(text)
    if re.search(r"правил|кур|животн|шум|вечеринк", q):
        return f"Правила: {prop.rules or 'особых правил нет'}"
    if intent == "where":
        return f"{prop.city}, {prop.district}. Точный адрес хозяин пришлёт после подтверждения брони."
    if intent == "times":
        return (f"Заезд с {prop.checkin_time}, выезд до {prop.checkout_time}. Ранний заезд или поздний выезд можно "
                f"запросить при бронировании.")
    if intent == "discount":
        parts = []
        if prop.weekly_discount_pct:
            parts.append(f"от 7 ночей −{prop.weekly_discount_pct}%")
        if prop.longstay_discount_pct:
            parts.append(f"от 28 ночей −{prop.longstay_discount_pct}%")
        return "Скидки: " + ", ".join(parts) + "." if parts else "Скидок сейчас нет, цена указана в календаре."
    parsed = parse_dates(text, local_today(now))
    if parsed.found:
        nights = parsed.nights or 1
        start, end = av.window(prop, "daily", parsed.check_in, nights)
        if start <= now:
            return "Эта дата уже прошла. Напишите даты заезда и выезда, например «с 20 по 22»."
        if av.find_conflict(db, prop, start, end, now):
            alts = av.alternative_dates(db, prop, "daily", parsed.check_in, nights, now)
            tail = f" Свободно с {fmt_date(alts[0])} на {plural(nights, 'ночь', 'ночи', 'ночей')}." if alts else ""
            return f"На {fmt_date(parsed.check_in)} занято.{tail} Выберите даты в календаре объявления."
        price = quote(prop, prop.price_rules, "daily", start, end, 1, now=now)
        return (f"Свободно: {fmt_date(parsed.check_in)} → {fmt_date(parsed.check_in + timedelta(days=nights))}, "
                f"{plural(nights, 'ночь', 'ночи', 'ночей')}, {fmt_money(price.total)}"
                + (f" + залог {fmt_money(prop.deposit)}" if prop.deposit else "")
                + ". Бронируйте в объявлении — даты закрепятся за вами.")
    if re.search(r"цен|сколько|стоит|стоимост", q):
        return (f"Сутки — {fmt_money(prop.price_daily)}"
                + (f", ночи пт и сб — {fmt_money(prop.price_weekend)}" if prop.price_weekend else "")
                + (f", почасово — {fmt_money(prop.price_hourly)}/ч" if prop.price_hourly else "")
                + ". Точную сумму покажет календарь, когда выберете даты.")
    return ("Я бот-помощник, отвечаю на типовые вопросы: свободные даты, цена, адрес, заезд, правила. "
            "Чтобы написать хозяину лично, нажмите «Позвать хозяина».")
