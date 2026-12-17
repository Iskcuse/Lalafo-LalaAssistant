"""Чат гостя с хозяином: карточки броней, запросы оплаты, ответы Lala AI за хозяина и шаблоны хозяина.

Пока хозяин не выключил Lala AI в чате (bot_enabled), на типовые вопросы гостя отвечает Lala — та же
ML-модель, что и в окне помощника, а факты (свободные даты, цена, правила) берутся из календаря объекта.
Кнопка «Позвать хозяина» выключает Lala в этом чате и уведомляет хозяина.
"""
from __future__ import annotations

import re
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Booking, Conversation, Message, Payment, Property, QuickReplyTemplate, User
from ..timeutil import fmt_money, parse_hhmm, to_local, utcnow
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
    return _add(db, conv, "system", "Гость попросил ответить хозяина. Lala AI больше не отвечает в этом чате." + tail)


def host_message(db: Session, conv: Conversation, host: User, text: str) -> Message:
    conv.host_requested = False
    notify(db, conv.guest_id, "message", f"Хозяин ответил: {text[:120]}", f"#/chat/{conv.id}")
    return _add(db, conv, "text", text, host.id)


# На что Lala отвечает в чате за хозяина. Остальное (поиск другого жилья, личные вопросы) — не её дело в чужом чате.
CHAT_INTENTS = {"availability", "price", "rules", "times", "address", "deposit", "cancel", "discount", "listing_info",
                "how_calendar", "payment", "watch", "amenities", "wifi", "parking", "pets", "kids", "hourly",
                "long_stay", "cleaning", "documents", "transfer", "receipt", "refund", "safety", "language", "geo"}


def bot_reply(db: Session, conv: Conversation, text: str, now: datetime) -> str:
    """Ответ Lala AI в чате объявления — на языке гостя: русском, английском или кыргызском."""
    from . import i18n, lang
    text = lang.fix_layout(text)
    return i18n.translate(_bot_reply_ru(db, conv, lang.to_russian(text), now), i18n.detect(text))


def _bot_reply_ru(db: Session, conv: Conversation, text: str, now: datetime) -> str:
    """Ответ Lala AI в чате объявления: намерение — своя ML-модель, факты — календарь и данные объекта."""
    from ..models import Listing
    from . import assistant as ai

    listing = db.get(Listing, conv.listing_id) if conv.listing_id else None
    if listing is None:
        listing = db.scalars(select(Listing).where(Listing.property_id == conv.property_id).limit(1)).first()
    guest = db.get(User, conv.guest_id)
    ent = ai.understand(text, listing, now)
    intent = ent["intent"]
    if intent == "search" and ent["parsed"].found:
        intent = ent["intent"] = "availability"
    if intent in ("secrets",):
        return ai.secret_reply(text)
    if intent in ("greet", "thanks"):
        return ("Здравствуйте! Я Lala AI, отвечаю за хозяина на типовые вопросы: свободные даты, цена, адрес, "
                "заезд, правила. Спросите, например: «свободно ли с 20 по 22?»" if intent == "greet" else
                "Пожалуйста! Если нужно что-то обсудить лично — нажмите «Позвать хозяина».")
    if intent == "human":
        return "Нажмите «Позвать хозяина» вверху чата — я замолчу, а хозяину придёт уведомление."
    if listing is not None and intent in CHAT_INTENTS:
        return ai.basic_answer(db, guest, text, listing, now, ent)
    return ("Этот вопрос лучше задать хозяину — нажмите «Позвать хозяина». Я, Lala AI, отвечаю здесь на типовые "
            "вопросы: свободные даты, цена, адрес, заезд, правила.")
