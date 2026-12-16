"""Вход, поиск объявлений, карточка объекта, календарь и расчёт цены — доступно всем."""
from __future__ import annotations

import secrets
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..config import settings
from ..models import Favorite, Listing, Property, Review, User
from ..schemas import Login, ProfileUpdate, Register, Stay
from ..security import DB, CurrentUser, OptionalUser, end_session, hash_password, start_session, verify_password
from ..serializers import listing_card, property_full, quote_dict, review_dict, user_me, user_public
from ..services import availability as av
from ..services import bookings as bsvc
from ..services import reviews as rsvc
from ..services.pricing import format_available, quote
from ..timeutil import local_today, utcnow

router = APIRouter(prefix="/api")

DEMO_ACCOUNTS = [
    {"role": "Гость", "email": "guest@demo.kg", "password": "demo12345", "name": "Айгерим Садыкова"},
    {"role": "Хозяин", "email": "host@demo.kg", "password": "demo12345", "name": "Бакыт Осмонов"},
]


# ---------- аккаунт ----------

@router.post("/auth/register", status_code=201)
def register(body: Register, response: Response, db: DB):
    user = User(email=body.email.lower(), name=body.name, phone=body.phone, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Аккаунт с такой почтой уже есть. Войдите") from None
    start_session(db, user, response)
    return user_me(user)


@router.post("/auth/login")
def login(body: Login, response: Response, db: DB):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Неверная почта или пароль")
    start_session(db, user, response)
    return user_me(user)


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: DB):
    end_session(db, request, response)
    return {"ok": True}


@router.get("/auth/me")
def me(user: OptionalUser):
    return user_me(user) if user else None


@router.patch("/auth/me")
def update_me(body: ProfileUpdate, user: CurrentUser, db: DB):
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(user, field, value)
    db.commit()
    return user_me(user)


@router.post("/auth/demo-guest", status_code=201)
def demo_guest(response: Response, db: DB):
    """Демо: отдельный гостевой аккаунт для каждого посетителя, чтобы брони разных людей не смешивались."""
    if not settings.seed_demo:
        raise HTTPException(404, "Доступно только на демо-стенде")
    visitors = db.scalar(select(func.count(User.id)).where(User.email.like("%@guest.demo"))) or 0
    if visitors >= settings.max_visitors:
        raise HTTPException(429, "Демо переполнено. Войдите общим демо-аккаунтом гостя")
    tag = secrets.token_hex(3)
    user = User(email=f"visitor-{tag}@guest.demo", name=f"Гость {tag[:4].upper()}", phone="+996 700 000 000",
                password_hash=hash_password(secrets.token_urlsafe(24)))  # пароль никто не знает: вход только по сессии
    db.add(user)
    db.commit()
    start_session(db, user, response)
    return user_me(user)


@router.get("/auth/demo-accounts")
def demo_accounts():
    """Только в демо-режиме: чтобы жюри могло войти в один клик."""
    return DEMO_ACCOUNTS if settings.seed_demo else []


# ---------- поиск ----------

def _stay_from_query(fmt: str, check_in: date | None, check_out: date | None, start_time: str | None,
                     hours: int | None, guests: int) -> bsvc.Request | None:
    if check_in is None:
        return None
    if fmt == "daily":
        nights = (check_out - check_in).days if check_out else 1
        if nights < 1:
            raise HTTPException(422, "Дата выезда должна быть позже даты заезда")
        return bsvc.Request("daily", check_in, nights=nights, guests=guests)
    return bsvc.Request(fmt, check_in, start_time=start_time or "12:00", hours=hours or 2, guests=guests)


@router.get("/listings")
def search(db: DB, user: OptionalUser, q: str = "", district: str = "", fmt: str = Query("daily", alias="format"),
           check_in: date | None = None, check_out: date | None = None, start_time: str | None = None,
           hours: int | None = None, guests: int = Query(1, ge=1, le=30), price_min: int | None = None,
           price_max: int | None = None, available_only: bool = False, amenities: str = "", sort: str = "popular"):
    now = utcnow()
    bsvc.expire_pending(db, now)
    db.commit()
    req = _stay_from_query(fmt, check_in, check_out, start_time, hours, guests)
    wanted = {a for a in amenities.split(",") if a}
    fav_ids = set(db.scalars(select(Favorite.listing_id).where(Favorite.user_id == user.id))) if user else set()
    results = []
    for listing in db.scalars(select(Listing).join(Property).where(Listing.is_active.is_(True))):
        p = listing.property
        text = f"{listing.title} {p.name} {p.district} {p.city} {p.description}".lower()
        if q and q.lower() not in text:
            continue
        if district and district.lower() not in (p.district + " " + p.city).lower():
            continue
        if fmt not in listing.formats or not format_available(p, fmt):
            continue
        if guests > p.capacity or (wanted and not wanted <= set(p.amenities)):
            continue
        qt, available = None, None
        if req is not None and p.booking_enabled:
            try:
                s, e = av.window(p, fmt, req.day, req.nights, req.start_time, req.hours)
                if fmt == "daily" and av.late_checkin_open(p, req.day, now):
                    s = av.round_up(now, 15)
                available = s > now and not av.find_conflict(db, p, s, e, now) and \
                    not (p.closed_until and req.day <= p.closed_until)
                qt = quote(p, p.price_rules, fmt, s, e, guests, now=now)
            except av.InvalidWindow:
                available = False
        if available_only and req is not None and not available:
            continue
        price = qt.total if qt else {"hourly": p.price_hourly, "day": p.price_day, "overnight": p.price_overnight,
                                     "daily": p.price_daily}[fmt]
        if (price_min is not None and price < price_min) or (price_max is not None and price > price_max):
            continue
        results.append(listing_card(db, listing, rsvc.stats(db, p.id), fav_ids, qt, available))
    if sort == "price":
        results.sort(key=lambda r: r["quote"]["total"] if r["quote"] else r["price_daily"])
    elif sort == "rating":
        results.sort(key=lambda r: -(r["rating"] or 0))
    else:
        results.sort(key=lambda r: (r["available"] is False, -(r["reviews"] or 0)))
    districts = sorted({p.district for p in db.scalars(select(Property))})
    # Объявления с выключенным бронированием остаются в ленте (это всё ещё объявление lalafo, можно
    # написать хозяину), но идут в конце списка. sort стабильный — порядок внутри групп сохраняется.
    results.sort(key=lambda r: not r["booking_enabled"])
    return {"items": results, "districts": districts}


def _listing(db, listing_id: int) -> Listing:
    listing = db.get(Listing, listing_id)
    if listing is None or not listing.is_active:
        raise HTTPException(404, "Объявление не найдено или снято с публикации")
    return listing


@router.get("/listings/{listing_id}")
def listing_detail(listing_id: int, db: DB, user: OptionalUser):
    listing = _listing(db, listing_id)
    p = listing.property
    rating = rsvc.stats(db, p.id)
    fav = bool(user) and bool(db.scalar(select(Favorite.id).where(Favorite.user_id == user.id,
                                                                  Favorite.listing_id == listing.id)))
    reviews = db.scalars(select(Review).where(Review.property_id == p.id, Review.reported.is_(False))
                         .order_by(Review.id.desc()).limit(20))
    card = listing_card(db, listing, rating, {listing.id} if fav else set())
    same_owner = [{"id": x.id, "title": x.title} for prop in db.scalars(
        select(Property).where(Property.owner_id == p.owner_id, Property.id != p.id))
        for x in prop.listings if x.is_active][:3]
    return card | {
        "property": property_full(p), "owner": user_public(p.owner) | {
            "properties": len(same_owner) + 1,
            "cancellations_year": bsvc.host_cancellations(db, p.owner_id, utcnow())},
        "reviews_list": [review_dict(db, r, user) for r in reviews], "is_owner": bool(user) and user.id == p.owner_id,
        "other_listings": same_owner,
        # Рейтинг 2ГИС — макет с пометкой: интеграции нет, чужие отзывы не копируем.
        "external_rating": {"source": "2ГИС", "rating": 4.6, "count": 31, "mock": True}
        if p.kind in ("house", "hotel", "hostel") else None,
    }


@router.get("/listings/{listing_id}/calendar")
def listing_calendar(listing_id: int, db: DB, user: OptionalUser, start: date | None = None,
                     days: int = Query(None, ge=1, le=180)):
    listing = _listing(db, listing_id)
    now = utcnow()
    bsvc.expire_pending(db, now, listing.property_id)
    db.commit()
    today = local_today(now)
    start = start or today.replace(day=1)
    return {"today": today.isoformat(), "days": av.day_calendar(db, listing.property, start,
                                                                days or settings.calendar_days, now,
                                                                viewer_id=user.id if user else None)}


@router.get("/listings/{listing_id}/slots")
def listing_slots(listing_id: int, day: date, db: DB):
    listing = _listing(db, listing_id)
    return {"date": day.isoformat(), "slots": av.hour_slots(db, listing.property, day, utcnow())}


@router.post("/listings/{listing_id}/quote")
def listing_quote(listing_id: int, body: Stay, db: DB, user: OptionalUser):
    """Цена и доступность выбранного периода. Это единственный источник цены для интерфейса."""
    listing = _listing(db, listing_id)
    prop, now = listing.property, utcnow()
    req = bsvc.Request(body.format, body.date, body.nights, body.start_time, body.hours, body.guests,
                       body.early_checkin, body.late_checkout)
    start, end = bsvc.build_window(prop, req, now)
    bsvc.validate_request(prop, listing, req, start, now)
    q = quote(prop, prop.price_rules, req.format, start, end, req.guests, req.early_checkin, req.late_checkout, now)
    busy = av.find_conflict(db, prop, start, end, now)
    result = quote_dict(q) | {"available": busy is None, "checkin_time": prop.checkin_time,
                              "checkout_time": prop.checkout_time}
    if busy is not None:
        err = bsvc.conflict_error(db, prop, req, busy, now)
        result |= {"alternatives": err.extra["alternatives"],
                   "alternative_properties": err.extra["alternative_properties"]}
    if user is not None and req.format == "daily" and prop.owner_id != user.id:
        # Lala AI запоминает даты, которые гость смотрел: если их займут или освободят — подскажет.
        from ..services.assistant import add_watch
        add_watch(db, user, listing, req.day, req.nights, req.guests, True, now)
        db.commit()
    return result


@router.get("/properties/{property_id}/reviews")
def property_reviews(property_id: int, db: DB, user: OptionalUser):
    if db.get(Property, property_id) is None:
        raise HTTPException(404, "Объект не найден")
    reviews = db.scalars(select(Review).where(Review.property_id == property_id, Review.reported.is_(False))
                         .order_by(Review.id.desc()))
    return [review_dict(db, r, user) for r in reviews]


_ = timedelta
