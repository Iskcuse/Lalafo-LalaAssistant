"""Кабинет хозяина «Управление арендой»: обзор, календарь, бронирования, объекты и цены.
Каждый запрос проверяет, что объект или бронь принадлежат текущему пользователю."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import delete, or_, select

from ..models import AvailabilityBlock, Booking, Conversation, Listing, PriceRule, Property, QuickReplyTemplate, Review
from ..schemas import (
    Alternative,
    Block,
    BulkPrice,
    Cancel,
    ConversationUpdate,
    ManualBooking,
    ManualPayment,
    Note,
    PaymentRequest,
    PropertyCreate,
    PropertyUpdate,
    ReviewReply,
    Stay,
    Template,
)
from ..security import DB, CurrentUser, booking_for_host, owned_property
from ..serializers import booking_dict, property_full, quote_dict, review_dict
from ..services import availability as av
from ..services import bookings as bsvc
from ..services import chat
from ..services import payments as psvc
from ..services import reviews as rsvc
from ..services.pricing import quote
from ..timeutil import local_at, local_today, parse_hhmm, to_local, utcnow

router = APIRouter(prefix="/api/host")


def _my_properties(db, user) -> list[Property]:
    return list(db.scalars(select(Property).where(Property.owner_id == user.id).order_by(Property.id)))


MAX_OWN_PROPERTIES = 3  # демо: не больше трёх своих объявлений на аккаунт


@router.post("/properties", status_code=201)
def create_property(body: PropertyCreate, user: CurrentUser, db: DB):
    """«Сдать жильё»: объект + объявление посуточно. Фото — примеры по типу жилья (своих загрузок в демо нет)."""
    from ..seed import _photos
    if len(_my_properties(db, user)) >= MAX_OWN_PROPERTIES:
        raise HTTPException(409, f"В демо можно добавить не больше {MAX_OWN_PROPERTIES} объявлений")
    prop = Property(owner_id=user.id, **body.model_dump(), photos=_photos({"studio": "p2", "house": "p4"}.get(
        body.kind, "p3" if body.rooms > 1 else "p1"), 3), included_guests=min(2, body.capacity),
        amenities=["wifi", "kitchen"], cancellation_policy="flexible")
    db.add(prop)
    db.flush()
    db.add(Listing(property_id=prop.id, title=f"{body.name} — посуточно", formats=["daily"]))
    db.commit()
    return property_full(prop, for_owner=True)


@router.get("/money")
def money(user: CurrentUser, db: DB):
    """Кошелёк хозяина: где сейчас деньги каждой брони (безопасная сделка). Только просмотр — реальных выплат нет."""
    now = utcnow()
    ids = [p.id for p in _my_properties(db, user)]
    bks = list(db.scalars(select(Booking).where(Booking.property_id.in_(ids)).order_by(Booking.start_at.desc()))) \
        if ids else []

    def row(b: Booking, amount: int, when: datetime | None = None) -> dict:
        return {"booking_id": b.id, "code": b.code, "property": b.property.name, "guest": b.guest_name or "Гость",
                "amount": amount, "when": when.isoformat() + "Z" if when else None, "stay": bsvc.when(b)}

    held, frozen, released, direct, awaiting = [], [], [], [], []
    for b in bks:
        p = bsvc.payout(b, now)
        if p["state"] == "HELD":
            held.append(row(b, p["amount"], p["until"]))
        elif p["state"] == "FROZEN":
            frozen.append(row(b, p["amount"]))
        elif p["state"] == "RELEASED":
            released.append(row(b, p["amount"], p["at"]))
        elif p["state"] == "DIRECT":
            direct.append(row(b, psvc.paid_amount(b)))
        elif b.status in ("CONFIRMED", "CHECKED_IN") and b.payment_status != "PAID":
            awaiting.append(row(b, psvc.summary(b)["remaining"]))
    held.sort(key=lambda r: r["when"] or "")
    total = lambda rows: sum(r["amount"] for r in rows)  # noqa: E731
    return {"balance": total(released), "held": total(held), "frozen": total(frozen), "awaiting": total(awaiting),
            "direct": total(direct), "items": {"held": held, "frozen": frozen, "released": released[:20],
                                               "direct": direct[:20], "awaiting": awaiting}}


@router.get("/overview")
def overview(user: CurrentUser, db: DB):
    """Что требует внимания сегодня. Без графиков."""
    now = utcnow()
    bsvc.expire_pending(db, now)
    bsvc.auto_close(db, now)
    db.commit()
    today = local_today(now)
    day_start, day_end = local_at(today, time(0)), local_at(today + timedelta(days=1), time(0))
    props = _my_properties(db, user)
    ids = [p.id for p in props]
    if not ids:
        return {"properties": 0, "requests": [], "checkins": [], "checkouts": [], "unpaid": [], "free_today": [],
                "to_prepare": [], "revenue_month": 0, "unanswered_chats": 0,
                "outcome": [], "disputes": [], "host_cancellations": 0}
    bks = list(db.scalars(select(Booking).where(Booking.property_id.in_(ids))))

    def short(b: Booking) -> dict:
        return {"id": b.id, "code": b.code, "guest": b.guest_name or "Без имени", "property": b.property.name,
                "when": bsvc.when(b), "total": b.total, "status": b.status, "status_label": bsvc.STATUS_RU[b.status],
                "payment_status": b.payment_status, "expires_at": b.expires_at.isoformat() + "Z"
                if b.expires_at else None}

    requests = [short(b) for b in bks if b.status == "PENDING"]
    checkins = [short(b) for b in bks if b.status == "CONFIRMED" and day_start <= b.start_at < day_end]
    checkouts = [short(b) for b in bks if b.status in ("CHECKED_IN", "CONFIRMED") and day_start <= b.end_at < day_end]
    unpaid = [short(b) for b in bks if b.status in ("CONFIRMED", "CHECKED_IN") and b.payment_status != "PAID"]
    outcome = [short(b) for b in bks if bsvc.needs_outcome(b, now)]
    disputes = [short(b) for b in bks if b.dispute]
    to_prepare = [short(b) for b in bks if b.status == "COMPLETED" and not b.cleaned and
                  b.end_at + timedelta(minutes=b.property.cleaning_minutes) > now - timedelta(hours=24)]
    free_today = []
    for p in props:
        s, e = av.window(p, "daily", today, 1)
        if p.booking_enabled and not av.find_conflict(db, p, max(s, now), e, now):
            free_today.append({"id": p.id, "name": p.name, "price": p.price_daily})
    month_start = local_at(today.replace(day=1), time(0))
    revenue = sum(psvc.paid_amount(b, "rental") - psvc.paid_amount(b, "refund") for b in bks
                  if b.created_at >= month_start or b.start_at >= month_start)
    unanswered = db.scalar(select(Conversation.id).where(Conversation.host_id == user.id,
                                                          Conversation.host_requested.is_(True)).limit(1))
    return {"properties": len(props), "requests": requests, "checkins": checkins, "checkouts": checkouts,
            "unpaid": unpaid, "free_today": free_today, "to_prepare": to_prepare, "revenue_month": revenue,
            "unanswered_chats": 1 if unanswered else 0, "outcome": outcome, "disputes": disputes,
            "host_cancellations": bsvc.host_cancellations(db, user.id, now)}


# ---------- объекты ----------

@router.get("/properties")
def properties(user: CurrentUser, db: DB):
    now = utcnow()
    out = []
    for p in _my_properties(db, user):
        nxt = db.scalar(select(Booking).where(Booking.property_id == p.id, Booking.status.in_(("CONFIRMED", "PENDING")),
                                              Booking.start_at > now).order_by(Booking.start_at).limit(1))
        s, e = av.window(p, "daily", local_today(now), 1)
        busy_now = av.find_conflict(db, p, max(s, now), e, now)
        rating = rsvc.stats(db, p.id)
        out.append(property_full(p, for_owner=True) | {
            "free_today": busy_now is None, "rating": rating[0], "reviews": rating[1],
            "next_booking": {"id": nxt.id, "when": bsvc.when(nxt), "guest": nxt.guest_name} if nxt else None})
    return out


@router.patch("/properties/{property_id}")
def update_property(property_id: int, body: PropertyUpdate, user: CurrentUser, db: DB):
    """Новые цены действуют только на будущие расчёты: у существующих броней цена зафиксирована."""
    p = owned_property(db, property_id, user)
    data = body.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(p, field, value)
    db.commit()
    return property_full(p, for_owner=True)


@router.post("/properties/{property_id}/prices", status_code=201)
def bulk_price(property_id: int, body: BulkPrice, user: CurrentUser, db: DB):
    """Цена на выбранные даты. Индивидуальные цены этих дат заменяются новой."""
    p = owned_property(db, property_id, user)
    if body.end_date < body.start_date:
        raise HTTPException(422, "Дата окончания раньше начала")
    if body.kind == "date":
        db.execute(delete(PriceRule).where(PriceRule.property_id == p.id, PriceRule.kind == "date",
                                           PriceRule.start_date >= body.start_date,
                                           PriceRule.end_date <= body.end_date))
    db.add(PriceRule(property_id=p.id, kind=body.kind, start_date=body.start_date, end_date=body.end_date,
                     price=body.price, label=body.label))
    db.commit()
    db.refresh(p)
    return property_full(p, for_owner=True)


@router.delete("/price-rules/{rule_id}")
def delete_price_rule(rule_id: int, user: CurrentUser, db: DB):
    rule = db.get(PriceRule, rule_id)
    if rule is None or rule.property.owner_id != user.id:
        raise HTTPException(404, "Правило не найдено")
    db.delete(rule)
    db.commit()
    return {"ok": True}


@router.post("/properties/{property_id}/preview")
def price_preview(property_id: int, body: Stay, user: CurrentUser, db: DB):
    """Как увидит цену гость — для проверки после изменения цен."""
    p = owned_property(db, property_id, user)
    try:
        s, e = av.window(p, body.format, body.date, body.nights, body.start_time, body.hours)
    except av.InvalidWindow as err:
        raise HTTPException(422, str(err)) from err
    return quote_dict(quote(p, p.price_rules, body.format, s, e, body.guests, now=utcnow()))


# ---------- календарь ----------

@router.get("/calendar")
def calendar(user: CurrentUser, db: DB, start: date | None = None, days: int = Query(31, ge=1, le=92)):
    now = utcnow()
    bsvc.expire_pending(db, now)
    bsvc.auto_close(db, now)
    db.commit()
    start = start or local_today(now)
    rows = []
    for p in _my_properties(db, user):
        rows.append({"property": {"id": p.id, "name": p.name, "district": p.district, "price": p.price_daily},
                     "days": av.day_calendar(db, p, start, days, now, for_host=True)})
    return {"start": start.isoformat(), "today": local_today(now).isoformat(), "rows": rows}


@router.get("/properties/{property_id}/day")
def property_day(property_id: int, day: date, user: CurrentUser, db: DB):
    """Дневная лента: почасовые слоты и брони этого дня."""
    p = owned_property(db, property_id, user)
    now = utcnow()
    frm, to = local_at(day, time(0)), local_at(day + timedelta(days=1), time(0))
    items = [{"kind": b.kind, "start": to_local(b.start).strftime("%d.%m %H:%M"),
              "end": to_local(b.end).strftime("%d.%m %H:%M"),
              "booking": {"id": b.booking.id, "code": b.booking.code, "guest": b.booking.guest_name,
                          "status": b.booking.status} if b.booking else None,
              "block": {"id": b.block.id, "reason": b.block.reason} if b.block else None}
             for b in av.busy_intervals(db, p, frm, to, now)]
    return {"slots": av.hour_slots(db, p, day, now), "items": items}


def _manual_window(body: ManualBooking) -> tuple[datetime, datetime]:
    start = local_at(body.start_date, parse_hhmm(body.start_time))
    end = local_at(body.end_date, parse_hhmm(body.end_time))
    if end <= start:
        raise HTTPException(422, "Окончание должно быть позже начала")
    return start, end


@router.post("/manual-bookings", status_code=201)
def manual_booking(body: ManualBooking, user: CurrentUser, db: DB):
    p = owned_property(db, body.property_id, user)
    start, end = _manual_window(body)
    now = utcnow()
    b = bsvc.create_manual(db, user, p, start, end, body.total, body.guest_name, body.guest_phone, body.guests,
                           body.source, body.payment_status, body.note, body.format, now)
    return booking_dict(db, b, "host", now)


@router.post("/blocks", status_code=201)
def create_block(body: Block, user: CurrentUser, db: DB):
    p = owned_property(db, body.property_id, user)
    if body.end_date < body.start_date:
        raise HTTPException(422, "Дата окончания раньше начала")
    start = local_at(body.start_date, parse_hhmm(p.checkin_time))
    end = local_at(body.end_date + timedelta(days=1), parse_hhmm(p.checkout_time))
    block = bsvc.create_block(db, p, start, end, body.reason, utcnow())
    return {"id": block.id}


@router.delete("/blocks/{block_id}")
def delete_block(block_id: int, user: CurrentUser, db: DB):
    block = db.get(AvailabilityBlock, block_id)
    if block is None:
        raise HTTPException(404, "Закрытие не найдено")
    owned_property(db, block.property_id, user)
    db.delete(block)
    db.commit()
    return {"ok": True}


# ---------- бронирования ----------

@router.get("/bookings")
def bookings(user: CurrentUser, db: DB, status: str = "", q: str = "", property_id: int | None = None):
    now = utcnow()
    bsvc.expire_pending(db, now)
    bsvc.auto_close(db, now)
    db.commit()
    query = select(Booking).join(Property).where(Property.owner_id == user.id)
    if status == "active":
        query = query.where(Booking.status.in_(("PENDING", "CONFIRMED", "CHECKED_IN")))
    elif status:
        query = query.where(Booking.status == status)
    if q:
        like = f"%{q}%"
        query = query.where(or_(Booking.guest_name.ilike(like), Booking.guest_phone.ilike(like),
                                Booking.code.ilike(like)))
    if property_id:
        query = query.where(Booking.property_id == property_id)
    items = list(db.scalars(query.order_by(Booking.start_at)))
    # заявки, ждущие ответа, — первыми
    items.sort(key=lambda b: (b.status != "PENDING", b.start_at < now, b.start_at))
    return [booking_dict(db, b, "host", now) for b in items]


@router.get("/bookings/{booking_id}")
def booking_detail(booking_id: int, user: CurrentUser, db: DB):
    now = utcnow()
    b = booking_for_host(db, booking_id, user)
    bsvc.expire_pending(db, now, b.property_id)
    db.commit()
    data = booking_dict(db, b, "host", now)
    # Повторная бронь постоянного гостя: прошлые брони по тому же телефону
    if b.guest_phone:
        data["returning"] = db.scalar(select(Booking.id).join(Property).where(
            Property.owner_id == user.id, Booking.guest_phone == b.guest_phone, Booking.id != b.id,
            Booking.status == "COMPLETED").limit(1)) is not None
    return data


@router.post("/bookings/{booking_id}/note")
def booking_note(booking_id: int, body: Note, user: CurrentUser, db: DB):
    b = booking_for_host(db, booking_id, user)
    b.internal_note = body.text
    db.commit()
    return booking_dict(db, b, "host", utcnow())


@router.post("/bookings/{booking_id}/alternative", status_code=201)
def offer_alternative(booking_id: int, body: Alternative, user: CurrentUser, db: DB):
    """Хозяин предлагает другие даты или другой свой объект. Применится после согласия гостя."""
    b = booking_for_host(db, booking_id, user)
    if b.guest_id is None:
        raise HTTPException(409, "У ручной брони нет гостя на lalafo — измените её напрямую")
    target = owned_property(db, body.property_id, user)
    try:
        start, end = av.window(target, b.format, body.date, body.nights, body.start_time, body.hours)
    except av.InvalidWindow as e:
        raise HTTPException(422, str(e)) from e
    now = utcnow()
    bsvc.propose_change(db, b, user, "host", "alternative", target, start, end, body.note, now)
    return booking_dict(db, b, "host", now)


@router.post("/bookings/{booking_id}/payment-request", status_code=201)
def payment_request(booking_id: int, body: PaymentRequest, user: CurrentUser, db: DB):
    b = booking_for_host(db, booking_id, user)
    psvc.request_payment(db, b, user, body.method, body.include_deposit)
    return booking_dict(db, b, "host", utcnow())


@router.post("/bookings/{booking_id}/payments", status_code=201)
def manual_payment(booking_id: int, body: ManualPayment, user: CurrentUser, db: DB):
    b = booking_for_host(db, booking_id, user)
    psvc.record_manual(db, b, user, body.kind, body.method, body.amount, body.note)
    return booking_dict(db, b, "host", utcnow())


# ---------- чат, шаблоны, отзывы ----------

@router.patch("/conversations/{conv_id}")
def toggle_bot(conv_id: int, body: ConversationUpdate, user: CurrentUser, db: DB):
    conv = db.get(Conversation, conv_id)
    if conv is None or conv.host_id != user.id:
        raise HTTPException(404, "Чат не найден")
    conv.bot_enabled = body.bot_enabled
    db.commit()
    return {"bot_enabled": conv.bot_enabled}


@router.get("/templates")
def templates(user: CurrentUser, db: DB):
    chat.ensure_default_templates(db, user.id)
    db.commit()
    return [{"id": t.id, "title": t.title, "body": t.body} for t in db.scalars(
        select(QuickReplyTemplate).where(QuickReplyTemplate.owner_id == user.id).order_by(QuickReplyTemplate.id))]


@router.post("/templates", status_code=201)
def add_template(body: Template, user: CurrentUser, db: DB):
    t = QuickReplyTemplate(owner_id=user.id, title=body.title, body=body.body)
    db.add(t)
    db.commit()
    return {"id": t.id, "title": t.title, "body": t.body}


@router.delete("/templates/{template_id}")
def delete_template(template_id: int, user: CurrentUser, db: DB):
    t = db.get(QuickReplyTemplate, template_id)
    if t is None or t.owner_id != user.id:
        raise HTTPException(404, "Шаблон не найден")
    db.delete(t)
    db.commit()
    return {"ok": True}


@router.get("/reviews")
def host_reviews(user: CurrentUser, db: DB):
    ids = [p.id for p in _my_properties(db, user)]
    items = db.scalars(select(Review).where(Review.property_id.in_(ids)).order_by(Review.id.desc()))
    return [review_dict(db, r, user) | {"property": db.get(Property, r.property_id).name, "reported": r.reported}
            for r in items]


@router.post("/reviews/{review_id}/reply")
def reply_review(review_id: int, body: ReviewReply, user: CurrentUser, db: DB):
    review = db.get(Review, review_id)
    if review is None or db.get(Property, review.property_id).owner_id != user.id:
        raise HTTPException(404, "Отзыв не найден")
    review.owner_reply = body.text  # оценку и текст гостя хозяин не меняет
    db.commit()
    return review_dict(db, review, user)


# Общий маршрут действий — последним, чтобы не перехватывать /note, /payments и т. п.
@router.post("/bookings/{booking_id}/{action}")
def booking_action(booking_id: int, action: str, user: CurrentUser, db: DB, body: Cancel | None = None):
    b = booking_for_host(db, booking_id, user)
    now = utcnow()
    reason = body.reason if body else ""
    if action == "confirm":
        bsvc.confirm(db, b, user, now)
    elif action == "reject":
        bsvc.reject(db, b, user, reason, now)
    elif action in bsvc.HOST_ACTIONS:
        bsvc.host_transition(db, b, user, action, now)
    elif action == "undo":
        bsvc.undo_mark(db, b, user, now)
    elif action == "cancel":
        bsvc.cancel(db, b, user, "host", reason, now)
    elif action == "ready":
        b.cleaned = True
        db.commit()
    elif action == "send_instructions":
        chat.system_message(db, b, f"Инструкция по заселению: {b.property.checkin_instructions or 'хозяин пришлёт'}. "
                                   f"Адрес: {b.property.address}. Заезд с {b.property.checkin_time}.")
        db.commit()
    else:
        raise HTTPException(404, "Неизвестное действие")
    return booking_dict(db, b, "host", now)
