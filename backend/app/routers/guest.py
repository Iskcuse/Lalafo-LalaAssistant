"""Гость: бронирование, мои брони, оплата, изменения, отзывы, избранное, чат, уведомления."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from sqlalchemy import func, or_, select, update

from ..models import (
    Booking,
    BookingModification,
    Conversation,
    Favorite,
    Listing,
    Message,
    Notification,
    Payment,
    Review,
)
from ..schemas import Answer, BookingCreate, Cancel, ChangeRequest, Dispute, MessageCreate, Pay, ReviewCreate
from ..security import DB, CurrentUser, booking_for_guest, booking_for_party
from ..serializers import booking_dict, conversation_dict, listing_card, message_dict, review_dict
from ..services import availability as av
from ..services import bookings as bsvc
from ..services import chat, ics
from ..services import payments as psvc
from ..services import reviews as rsvc
from ..timeutil import utcnow

router = APIRouter(prefix="/api")


@router.post("/listings/{listing_id}/bookings", status_code=201)
def create_booking(listing_id: int, body: BookingCreate, user: CurrentUser, db: DB):
    listing = db.get(Listing, listing_id)
    if listing is None or not listing.is_active:
        raise HTTPException(404, "Объявление не найдено")
    now = utcnow()
    req = bsvc.Request(body.format, body.date, body.nights, body.start_time, body.hours, body.guests,
                       body.early_checkin, body.late_checkout)
    booking = bsvc.create_guest_booking(db, user, listing, req, body.name, body.phone, body.comment,
                                        body.arrival_time, body.expected_total, body.request_key, now)
    return booking_dict(db, booking, "guest", now)


@router.get("/me/bookings")
def my_bookings(user: CurrentUser, db: DB):
    now = utcnow()
    bsvc.expire_pending(db, now)
    bsvc.auto_close(db, now)
    db.commit()
    items = db.scalars(select(Booking).where(Booking.guest_id == user.id).order_by(Booking.start_at.desc()))
    return [booking_dict(db, b, "guest", now) for b in items]


@router.get("/bookings/{booking_id}")
def booking_detail(booking_id: int, user: CurrentUser, db: DB):
    now = utcnow()
    booking, side = booking_for_party(db, booking_id, user)
    bsvc.expire_pending(db, now, booking.property_id)
    db.commit()
    return booking_dict(db, booking, side, now) | {"side": side}


@router.post("/bookings/{booking_id}/cancel")
def cancel_booking(booking_id: int, body: Cancel, user: CurrentUser, db: DB):
    booking = booking_for_guest(db, booking_id, user)
    now = utcnow()
    terms = bsvc.cancel(db, booking, user, "guest", body.reason, now)
    return booking_dict(db, booking, "guest", now) | {"terms": terms}


@router.post("/bookings/{booking_id}/release")
def release_booking(booking_id: int, user: CurrentUser, db: DB):
    """Безопасная сделка: гость заселился, всё в порядке — деньги уходят хозяину раньше срока."""
    booking = booking_for_guest(db, booking_id, user)
    now = utcnow()
    bsvc.release_payout(db, booking, user, now)
    return booking_dict(db, booking, "guest", now)


@router.post("/bookings/{booking_id}/dispute")
def dispute_booking(booking_id: int, body: Dispute, user: CurrentUser, db: DB):
    """Гость не согласен с отметкой «не приехал» или с итогом брони — выплата хозяину замораживается."""
    booking = booking_for_guest(db, booking_id, user)
    now = utcnow()
    bsvc.open_dispute(db, booking, user, body.text.strip(), now)
    return booking_dict(db, booking, "guest", now)


@router.post("/bookings/{booking_id}/changes", status_code=201)
def request_change(booking_id: int, body: ChangeRequest, user: CurrentUser, db: DB):
    """Перенос дат или продление. Бронь не меняется, пока хозяин не согласится."""
    booking = booking_for_guest(db, booking_id, user)
    if booking.format != "daily":
        raise HTTPException(422, "Перенос и продление доступны для посуточной брони. Для других — напишите в чат")
    now = utcnow()
    prop = booking.property
    try:
        start, end = av.window(prop, "daily", body.date, body.nights)
    except av.InvalidWindow as e:
        raise HTTPException(422, str(e)) from e
    if body.kind == "extend":
        start = booking.start_at
    bsvc.propose_change(db, booking, user, "guest", body.kind, prop, start, end, body.note, now)
    return booking_dict(db, booking, "guest", now)


@router.post("/modifications/{mod_id}/answer")
def answer_modification(mod_id: int, body: Answer, user: CurrentUser, db: DB):
    """Отвечает сторона, которая изменение не предлагала."""
    mod = db.get(BookingModification, mod_id)
    if mod is None:
        raise HTTPException(404, "Предложение не найдено")
    booking, side = booking_for_party(db, mod.booking_id, user)
    if side == mod.proposed_by:
        raise HTTPException(409, "Ответить на предложение должна другая сторона")
    now = utcnow()
    bsvc.answer_change(db, mod, user, body.accept, now)
    return booking_dict(db, booking, side, now)


@router.post("/payments/{payment_id}/pay")
def pay(payment_id: int, body: Pay, user: CurrentUser, db: DB):
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(404, "Платёж не найден")
    booking = booking_for_guest(db, payment.booking_id, user)
    psvc.pay(db, booking, payment, user, body.success)
    return booking_dict(db, booking, "guest", utcnow())


@router.get("/bookings/{booking_id}/calendar.ics")
def booking_ics(booking_id: int, user: CurrentUser, db: DB):
    booking, _ = booking_for_party(db, booking_id, user)
    if booking.status not in ("CONFIRMED", "CHECKED_IN", "COMPLETED"):
        raise HTTPException(409, "Событие для календаря доступно после подтверждения брони")
    return Response(ics.booking_event(booking), media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{booking.code}.ics"'})


@router.post("/bookings/{booking_id}/review", status_code=201)
def create_review(booking_id: int, body: ReviewCreate, user: CurrentUser, db: DB):
    booking = booking_for_guest(db, booking_id, user)
    review = rsvc.create(db, booking, user, body.rating, body.text)
    return review_dict(db, review, user)


@router.post("/reviews/{review_id}/helpful")
def review_helpful(review_id: int, user: CurrentUser, db: DB):
    review = db.get(Review, review_id)
    if review is None:
        raise HTTPException(404, "Отзыв не найден")
    return {"helpful": rsvc.helpful(db, review, user)}


@router.post("/reviews/{review_id}/report")
def review_report(review_id: int, user: CurrentUser, db: DB):
    review = db.get(Review, review_id)
    if review is None:
        raise HTTPException(404, "Отзыв не найден")
    review.reported = True  # скрываем до проверки модератором
    db.commit()
    return {"ok": True}


# ---------- избранное ----------

@router.get("/me/favorites")
def favorites(user: CurrentUser, db: DB):
    ids = set(db.scalars(select(Favorite.listing_id).where(Favorite.user_id == user.id)))
    listings = db.scalars(select(Listing).where(Listing.id.in_(ids), Listing.is_active.is_(True)))
    return [listing_card(db, x, rsvc.stats(db, x.property_id), ids) for x in listings]


@router.post("/listings/{listing_id}/favorite")
def toggle_favorite(listing_id: int, user: CurrentUser, db: DB):
    if db.get(Listing, listing_id) is None:
        raise HTTPException(404, "Объявление не найдено")
    found = db.scalar(select(Favorite).where(Favorite.user_id == user.id, Favorite.listing_id == listing_id))
    if found:
        db.delete(found)
    else:
        db.add(Favorite(user_id=user.id, listing_id=listing_id))
    db.commit()
    return {"favorite": not found}


# ---------- чат ----------

def _conversation(db, conv_id: int, user) -> Conversation:
    conv = db.get(Conversation, conv_id)
    if conv is None or user.id not in (conv.guest_id, conv.host_id):
        raise HTTPException(404, "Чат не найден")
    return conv


@router.get("/conversations")
def conversations(user: CurrentUser, db: DB):
    items = db.scalars(select(Conversation).where(or_(Conversation.guest_id == user.id,
                                                      Conversation.host_id == user.id))
                       .order_by(Conversation.updated_at.desc()))
    return [conversation_dict(db, c, user) for c in items]


@router.post("/listings/{listing_id}/conversation")
def open_conversation(listing_id: int, user: CurrentUser, db: DB):
    listing = db.get(Listing, listing_id)
    if listing is None:
        raise HTTPException(404, "Объявление не найдено")
    if listing.property.owner_id == user.id:
        raise HTTPException(409, "Это ваше объявление")
    conv = chat.conversation_for(db, listing.property, user, listing.id)
    if not db.scalar(select(Message.id).where(Message.conversation_id == conv.id)):
        chat._add(db, conv, "bot", f"Здравствуйте! Я Lala AI, отвечаю за хозяина «{listing.property.name}». "
                                   "Спросите про свободные даты, цену, адрес или заселение. "
                                   "Чтобы написать хозяину лично, нажмите «Позвать хозяина».")
    db.commit()
    return {"id": conv.id}


@router.get("/conversations/{conv_id}")
def conversation(conv_id: int, user: CurrentUser, db: DB):
    conv = _conversation(db, conv_id, user)
    now = utcnow()
    side = "host" if conv.host_id == user.id else "guest"
    msgs = db.scalars(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id))
    data = conversation_dict(db, conv, user)
    data["messages"] = [message_dict(db, m, user, side, now) for m in msgs]
    # Открыл чат — сообщения в нём прочитаны, цифра у «Чатов» уменьшается.
    db.execute(update(Notification).where(Notification.user_id == user.id, Notification.is_read.is_(False),
                                          Notification.link == f"#/chat/{conv.id}").values(is_read=True))
    db.commit()
    if side == "host":
        from ..models import QuickReplyTemplate
        chat.ensure_default_templates(db, user.id)
        db.commit()
        data["templates"] = [{"id": t.id, "title": t.title, "text": chat.render_template(t.body, conv.property)}
                             for t in db.scalars(select(QuickReplyTemplate).where(
                                 QuickReplyTemplate.owner_id == user.id).order_by(QuickReplyTemplate.id))]
    return data


@router.post("/conversations/{conv_id}/messages", status_code=201)
def send_message(conv_id: int, body: MessageCreate, user: CurrentUser, db: DB):
    conv = _conversation(db, conv_id, user)
    now = utcnow()
    if user.id == conv.host_id:
        chat.host_message(db, conv, user, body.text)
    else:
        chat.guest_message(db, conv, user, body.text, now)
    db.commit()
    return conversation(conv_id, user, db)


@router.post("/conversations/{conv_id}/call-host")
def call_host(conv_id: int, user: CurrentUser, db: DB):
    conv = _conversation(db, conv_id, user)
    if user.id != conv.guest_id:
        raise HTTPException(409, "Эта кнопка для гостя")
    if not conv.host_requested:
        chat.call_host(db, conv, user, utcnow())
        db.commit()
    return conversation(conv_id, user, db)


# ---------- уведомления ----------

@router.get("/notifications")
def notifications(user: CurrentUser, db: DB):
    items = list(db.scalars(select(Notification).where(Notification.user_id == user.id)
                            .order_by(Notification.id.desc()).limit(30)))
    unread = sum(1 for n in items if not n.is_read)
    # Отдельно — непрочитанные сообщения в чатах: это цифра у вкладки «Чаты», а не у колокольчика.
    chat_unread = db.scalar(select(func.count(Notification.id)).where(
        Notification.user_id == user.id, Notification.is_read.is_(False), Notification.link.like("#/chat/%"))) or 0
    return {"unread": unread, "chat_unread": chat_unread, "last_id": items[0].id if items else 0,
            "items": [{"id": n.id, "kind": n.kind, "text": n.text, "link": n.link, "read": n.is_read,
                       "created_at": n.created_at.isoformat() + "Z"}
                      for n in items]}


@router.post("/notifications/read")
def notifications_read(user: CurrentUser, db: DB):
    db.execute(update(Notification).where(Notification.user_id == user.id).values(is_read=True))
    db.commit()
    return {"ok": True}
