"""Лала — ИИ-помощник хозяина. Отвечает гостю по календарю и создаёт бронь."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from ..config import settings
from ..schemas import ChatRequest, ChatResponse, Quote
from . import bookings as svc
from .date_parser import ParsedDates, detect_intent, parse_dates
from .llm import parse_with_llm

PREPAY_WARNING = ("Бронь подтверждает хозяин, обычно в течение 2 часов. "
                  "Не переводите предоплату, пока не придёт подтверждение.")

MONTHS_GEN = ["янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]


def fmt_date(d: date) -> str:
    return f"{d.day} {MONTHS_GEN[d.month - 1]}"


def fmt_money(n: int) -> str:
    return f"{n:,}".replace(",", " ") + " сом"


def plural_nights(n: int) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} ночь"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n} ночи"
    return f"{n} ночей"


def _parse(text: str, today: date) -> tuple[ParsedDates, str]:
    rules = parse_dates(text, today)
    if rules.found:
        return rules, "rules"
    llm = parse_with_llm(text, today)
    if llm and llm.found:
        return llm, "llm"
    return rules, "rules"


def reply(conn: sqlite3.Connection, listing_id: int, req: ChatRequest, today: date, now: datetime) -> ChatResponse:
    listing = svc.get_listing(conn, listing_id)
    intent = detect_intent(req.message)
    parsed, parsed_by = _parse(req.message, today)
    horizon_end = today + timedelta(days=settings.calendar_days)

    def answer(text: str, offer: Quote | None = None) -> ChatResponse:
        return ChatResponse(reply=text, intent=intent, offer=offer, parsed_by=parsed_by)

    if intent == "where":
        return answer(f"{listing.district}, {listing.city}. Точный адрес и код от подъезда хозяин пришлёт после брони.")
    if intent == "times":
        return answer(f"Заезд с {listing.checkin_time}, выезд до {listing.checkout_time}. "
                      "Ранний заезд — по договорённости, я спрошу хозяина.")
    if intent == "receipt":
        return answer("Да, хозяин выдаёт чек с датами и суммой для отчёта по командировке."
                      if listing.gives_receipt else "Чек хозяин не выдаёт, но я уточню, можно ли сделать исключение.")
    if intent == "discount":
        return answer(f"От 7 ночей хозяин обычно делает скидку, размер я уточню. Будни: "
                      f"{fmt_money(listing.price_weekday)}, пт и сб: {fmt_money(listing.price_weekend)} за ночь.")

    # «Да, бронирую»: сам чат бронь не создаёт (иначе ботом можно занять весь календарь).
    # Лала переносит даты в форму, где гость оставляет имя и телефон.
    if intent == "book" and not parsed.found and req.pending:
        q = svc.quote(conn, listing_id, req.pending.check_in, req.pending.check_out, now)
        if not q.available:
            return answer("Пока мы общались, эти даты заняли. Подобрать другие?")
        return answer(f"Отметила {fmt_date(q.check_in)} → {fmt_date(q.check_out)} в календаре. Впишите имя и "
                      "телефон и нажмите «Отправить заявку». " + PREPAY_WARNING, offer=q)

    if not parsed.found:
        example_in, example_out = today + timedelta(days=3), today + timedelta(days=5)
        return answer(f"Подскажите даты заезда и выезда, например «с {example_in.day} по {example_out.day}». "
                      f"Будни {fmt_money(listing.price_weekday)}, пт и сб {fmt_money(listing.price_weekend)} за ночь.")

    nights = parsed.nights or 1
    check_in = parsed.check_in
    check_out = check_in + timedelta(days=nights)
    if check_out > horizon_end:
        return answer("Календарь открыт на 5 недель вперёд. На более поздние даты хозяин ответит сам, "
                      "я передала ему вопрос.")

    q = svc.quote(conn, listing_id, check_in, check_out, now)
    if q.available:
        return answer(f"Свободно: {fmt_date(check_in)} → {fmt_date(check_out)}, {plural_nights(nights)}, "
                      f"итого {fmt_money(q.total)} по календарю хозяина. Забронировать?", offer=q)

    conflict = svc.find_conflict(conn, listing_id, check_in, check_out, now)
    alt = svc.nearest_free(conn, listing_id, check_in, nights, today, now)
    text = f"На {fmt_date(check_in)} → {fmt_date(check_out)} занято (с {fmt_date(conflict.check_in)} по {fmt_date(conflict.check_out)})."
    if alt is None:
        return answer(text + " Могу поставить вас в лист ожидания.")
    alt_q = svc.quote(conn, listing_id, alt, alt + timedelta(days=nights), now)
    return answer(text + f" Ближайшее свободное на {plural_nights(nights)}: {fmt_date(alt)} → "
                  f"{fmt_date(alt_q.check_out)}, {fmt_money(alt_q.total)}. Забронировать?", offer=alt_q)
