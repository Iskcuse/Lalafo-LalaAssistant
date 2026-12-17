"""Преобразование моделей в ответы API. Гостю не уходят чужие имена, телефоны и заметки хозяина."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import (
    Booking,
    BookingModification,
    Conversation,
    Listing,
    Message,
    Payment,
    Property,
    Review,
    ReviewReaction,
    User,
)
from .services import bookings as bsvc
from .services import payments as psvc
from .services.chat import PAYMENT_METHOD_RU
from .services.pricing import FORMAT_LABEL, Quote, format_available
from .timeutil import to_local

AMENITY_RU = {"wifi": "Wi-Fi", "parking": "Парковка", "washer": "Стиральная машина", "kitchen": "Кухня",
              "ac": "Кондиционер", "tv": "Телевизор", "workspace": "Рабочее место", "balcony": "Балкон",
              "sauna": "Баня", "bbq": "Мангал", "kids": "Подходит для детей", "pets": "Можно с животными",
              "elevator": "Лифт", "heating": "Отопление", "lake": "Рядом озеро"}
POLICY_RU = {k: v[2] for k, v in bsvc.CANCELLATION.items()}


def iso(dt: datetime | None) -> str | None:
    """UTC из базы → ISO-строка по Бишкеку с часовым поясом."""
    if dt is None:
        return None
    from .timeutil import TZ
    return to_local(dt).replace(tzinfo=TZ).isoformat()


def user_public(u: User) -> dict:
    return {"id": u.id, "name": u.name, "since": u.created_at.year}


def user_me(u: User) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email, "phone": u.phone, "work_from": u.work_from,
            "work_to": u.work_to}


def formats_of(listing: Listing) -> list[dict]:
    p = listing.property
    prices = {"hourly": p.price_hourly, "day": p.price_day, "overnight": p.price_overnight, "daily": p.price_daily}
    return [{"code": f, "label": FORMAT_LABEL[f], "price": prices[f]} for f in listing.formats
            if format_available(p, f)]


def listing_card(db: Session, listing: Listing, rating: tuple, fav_ids: set[int], quote: Quote | None = None,
                 available: bool | None = None) -> dict:
    p = listing.property
    return {
        "id": listing.id, "title": listing.title, "property_id": p.id, "name": p.name, "kind": p.kind,
        "city": p.city, "district": p.district, "photos": p.photos, "capacity": p.capacity, "rooms": p.rooms,
        "area_m2": p.area_m2, "amenities": p.amenities[:4], "formats": formats_of(listing),
        "price_daily": p.price_daily, "rating": rating[0], "reviews": rating[1], "favorite": listing.id in fav_ids,
        "instant": p.instant_booking, "booking_enabled": p.booking_enabled,
        "quote": quote_dict(quote) if quote else None, "available": available,
    }


def quote_dict(q: Quote) -> dict:
    return {"format": q.format, "start": iso(q.start_at), "end": iso(q.end_at), "guests": q.guests,
            "units": q.units, "lines": [{"label": x.label, "amount": x.amount, "kind": x.kind} for x in q.lines],
            "total": q.total, "deposit": q.deposit, "grand_total": q.grand_total}


def property_full(p: Property, for_owner: bool = False) -> dict:
    data = {
        "id": p.id, "name": p.name, "kind": p.kind, "city": p.city, "district": p.district,
        "address": p.address if for_owner else f"{p.city}, {p.district}",
        "map_url": f"https://2gis.kg/bishkek/search/{p.city}%20{p.district}",
        "description": p.description, "rooms": p.rooms, "area_m2": p.area_m2, "capacity": p.capacity,
        "amenities": [{"code": a, "label": AMENITY_RU.get(a, a)} for a in p.amenities], "rules": p.rules,
        "photos": p.photos, "checkin_time": p.checkin_time, "checkout_time": p.checkout_time,
        "cleaning_minutes": p.cleaning_minutes, "instant_booking": p.instant_booking,
        "booking_enabled": p.booking_enabled, "cancellation_policy": p.cancellation_policy,
        "cancellation_text": POLICY_RU.get(p.cancellation_policy, ""), "deposit": p.deposit,
        "prices": {k: getattr(p, k) for k in (
            "price_hourly", "min_hours", "price_day", "price_overnight", "price_daily", "price_weekend",
            "included_guests", "extra_guest_fee", "cleaning_fee", "deposit", "weekly_discount_pct",
            "longstay_discount_pct", "lastminute_discount_pct", "early_checkin_fee", "late_checkout_fee")},
        "closed_until": p.closed_until.isoformat() if p.closed_until else None,
    }
    if for_owner:
        data["checkin_instructions"] = p.checkin_instructions
        data["price_rules"] = [{"id": r.id, "kind": r.kind, "start": r.start_date.isoformat(),
                                "end": r.end_date.isoformat(), "price": r.price, "label": r.label}
                               for r in sorted(p.price_rules, key=lambda r: r.start_date)]
        data["listings"] = [{"id": x.id, "title": x.title, "formats": x.formats, "is_active": x.is_active}
                            for x in p.listings]
    return data


def payment_dict(p: Payment) -> dict:
    return {"id": p.id, "kind": p.kind, "method": p.method, "method_label": PAYMENT_METHOD_RU.get(p.method, p.method),
            "amount": p.amount, "status": p.status, "note": p.note, "created_at": iso(p.created_at)}


def _payout(b: Booking, now: datetime) -> dict:
    p = bsvc.payout(b, now)
    return {"state": p["state"], "amount": p.get("amount", 0), "until": iso(p.get("until")), "at": iso(p.get("at"))}


def booking_dict(db: Session, b: Booking, side: str, now: datetime) -> dict:
    """side: guest / host. Заметки, история и телефоны — только участникам брони."""
    p = b.property
    reviewed = db.scalar(select(Review.id).where(Review.booking_id == b.id))
    mods = db.scalars(select(BookingModification).where(BookingModification.booking_id == b.id)
                      .order_by(BookingModification.id.desc()))
    data = {
        "id": b.id, "code": b.code, "status": b.status, "status_label": bsvc.STATUS_RU[b.status],
        "payment_status": b.payment_status, "deposit_status": b.deposit_status, "format": b.format,
        "format_label": FORMAT_LABEL[b.format], "start": iso(b.start_at), "end": iso(b.end_at),
        "when": bsvc.when(b), "guests": b.guests, "total": b.total, "deposit": b.deposit,
        "items": [{"label": i.label, "amount": i.amount, "kind": i.kind} for i in b.items],
        "expires_at": iso(b.expires_at), "comment": b.comment, "arrival_time": b.arrival_time,
        "early_checkin": b.early_checkin, "late_checkout": b.late_checkout, "source": b.source,
        "guest_name": b.guest_name, "guest_phone": b.guest_phone, "listing_id": b.listing_id,
        "property": {"id": p.id, "name": p.name, "photo": (p.photos or [None])[0], "city": p.city,
                     "district": p.district, "checkin_time": p.checkin_time, "checkout_time": p.checkout_time,
                     "map_url": f"https://2gis.kg/bishkek/search/{p.city}%20{p.district}"},
        "payments": [payment_dict(x) for x in b.payments],
        "payment_summary": psvc.summary(b),
        "can_review": side == "guest" and b.status == "COMPLETED" and not reviewed,
        "reviewed": bool(reviewed),
        "modifications": [{"id": m.id, "kind": m.kind, "proposed_by": m.proposed_by, "status": m.status,
                           "start": iso(m.new_start_at), "end": iso(m.new_end_at), "total": m.new_total,
                           "property_id": m.new_property_id, "note": m.note,
                           "property_name": db.get(Property, m.new_property_id).name} for m in mods],
        "cancellation": bsvc.cancellation_terms(b, now) if b.status in ("PENDING", "CONFIRMED") else None,
        "created_at": iso(b.created_at),
        "cancelled_by": b.cancelled_by, "dispute": b.dispute, "dispute_at": iso(b.dispute_at),
        "dispute_result": b.dispute_result,
        "can_dispute": side == "guest" and bsvc.can_dispute(b, now),
        "payout": _payout(b, now) | {"can_release": side == "guest" and bsvc.can_release(b, now)},
        "needs_outcome": bsvc.needs_outcome(b, now),
        "refunded": sum(x.amount for x in b.payments if x.kind == "refund" and x.status == "succeeded"),
        "deposit_returned": sum(x.amount for x in b.payments if x.kind == "deposit_return" and x.status == "succeeded"),
    }
    confirmed = b.status in ("CONFIRMED", "CHECKED_IN", "COMPLETED")
    # История брони видна обоим участникам: что и когда менялось и почему.
    data["history"] = [{"from": h.from_status, "to": h.to_status, "note": h.note, "at": iso(h.created_at)}
                       for h in b.history]
    if side == "guest":
        owner = p.owner
        data["owner"] = {"name": owner.name, "phone": owner.phone if confirmed else None}
        data["address"] = p.address if confirmed else f"{p.city}, {p.district}"
        data["checkin_instructions"] = p.checkin_instructions if confirmed else ""
    else:
        data["internal_note"] = b.internal_note
        data["cleaned"] = b.cleaned
        data["address"] = p.address
        undo = bsvc.undo_info(b, now)
        data["undo"] = {"label": undo["label"], "until": iso(undo["until"])} if undo else None
        conv = db.scalar(select(Conversation.id).where(Conversation.property_id == b.property_id,
                                                       Conversation.guest_id == b.guest_id)) if b.guest_id else None
        data["conversation_id"] = conv
    return data


def message_dict(db: Session, m: Message, viewer: User, side: str, now: datetime) -> dict:
    data = {"id": m.id, "kind": m.kind, "text": m.text, "mine": m.sender_id == viewer.id,
            "sender": "bot" if m.kind == "bot" else ("system" if m.sender_id is None else
                                                    ("me" if m.sender_id == viewer.id else "other")),
            "created_at": iso(m.created_at)}
    if m.sender_id is not None and m.kind in ("text", "booking", "payment"):
        author = db.get(User, m.sender_id)
        conv = db.get(Conversation, m.conversation_id)
        role = "Хозяин" if conv is not None and author is not None and author.id == conv.host_id else "Гость"
        data["author"] = {"name": author.name if author else "", "role": role}
    if m.booking_id and m.kind in ("booking", "payment"):
        b = db.get(Booking, m.booking_id)
        if b is not None:
            data["booking"] = {"id": b.id, "code": b.code, "when": bsvc.when(b), "guests": b.guests,
                               "total": b.total, "deposit": b.deposit, "status": b.status,
                               "status_label": bsvc.STATUS_RU[b.status], "property": b.property.name}
    if m.payment_id:
        p = db.get(Payment, m.payment_id)
        if p is not None:
            data["payment"] = payment_dict(p) | {"recipient": db.get(Booking, p.booking_id).property.owner.name}
    return data


def conversation_dict(db: Session, c: Conversation, viewer: User) -> dict:
    side = "host" if c.host_id == viewer.id else "guest"
    other = db.get(User, c.guest_id if side == "host" else c.host_id)
    last = db.scalar(select(Message).where(Message.conversation_id == c.id).order_by(Message.id.desc()).limit(1))
    return {"id": c.id, "side": side, "property": {"id": c.property_id, "name": c.property.name,
                                                   "photo": (c.property.photos or [None])[0]},
            "listing_id": c.listing_id, "other": other.name, "bot_enabled": c.bot_enabled,
            "host_requested": c.host_requested, "last": last.text[:80] if last else "",
            "updated_at": iso(c.updated_at)}


def review_dict(db: Session, r: Review, viewer: User | None) -> dict:
    helpful = db.scalar(select(func.count()).where(ReviewReaction.review_id == r.id))
    mine = bool(viewer) and bool(db.scalar(select(ReviewReaction.id).where(
        ReviewReaction.review_id == r.id, ReviewReaction.user_id == viewer.id)))
    return {"id": r.id, "rating": r.rating, "text": r.text, "author": r.author.name.split(" ")[0],
            "verified": True, "owner_reply": r.owner_reply, "helpful": helpful, "helpful_mine": mine,
            "created_at": iso(r.created_at)}
