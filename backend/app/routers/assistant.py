"""Lala AI: лента помощника, вопросы, слежение за датами."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import Field
from sqlalchemy import func, select, update

from ..models import AssistantMessage, DateWatch, Listing, Property
from ..schemas import Strict
from ..security import DB, CurrentUser, RateLimiter
from ..services import assistant as ai
from ..timeutil import fmt_date, local_today, utcnow

router = APIRouter(prefix="/api/assistant", tags=["assistant"])
_ask_limit = RateLimiter(limit=20, window=600)  # не больше 20 вопросов за 10 минут на пользователя


class Ask(Strict):
    text: str = Field(min_length=1, max_length=600)
    listing_id: int | None = None


class Watch(Strict):
    listing_id: int
    date: date
    nights: int = Field(1, ge=1, le=60)
    guests: int = Field(1, ge=1, le=30)


def _state(db, user, history: bool = False) -> dict:
    """По умолчанию — только текущий разговор (после «Новый чат»); history=1 — и прошлые."""
    since = 0 if history else ai.last_divider_id(db, user.id)
    msgs = list(db.scalars(select(AssistantMessage).where(AssistantMessage.user_id == user.id,
                                                          AssistantMessage.id > since)
                           .order_by(AssistantMessage.id.desc()).limit(80 if history else 40)))[::-1]
    unread = db.scalar(select(func.count(AssistantMessage.id)).where(AssistantMessage.user_id == user.id,
                                                                     AssistantMessage.is_read.is_(False))) or 0
    older = bool(since) and not history
    is_host = bool(db.scalar(select(Property.id).where(Property.owner_id == user.id).limit(1)))
    return {"mode": ai.mode(), "unread": unread, "has_older": older, "is_host": is_host,
            "messages": [ai.message_dict(m) for m in msgs]}


@router.get("")
def feed(user: CurrentUser, db: DB, history: bool = False):
    return _state(db, user, history)


@router.post("/new")
def new_chat(user: CurrentUser, db: DB):
    """«Новый чат»: начинаем с чистого листа, прошлые сообщения остаются в истории."""
    last = db.scalar(select(func.max(AssistantMessage.id)).where(AssistantMessage.user_id == user.id))
    if last and last != ai.last_divider_id(db, user.id):
        m = ai.add(db, user.id, "event", ai.DIVIDER)
        m.is_read = True
        db.commit()
    return _state(db, user)


@router.get("/unread")
def unread(user: CurrentUser, db: DB):
    n = db.scalar(select(func.count(AssistantMessage.id)).where(AssistantMessage.user_id == user.id,
                                                                AssistantMessage.is_read.is_(False))) or 0
    return {"unread": n, "mode": ai.mode()}


@router.post("/read")
def mark_read(user: CurrentUser, db: DB):
    db.execute(update(AssistantMessage).where(AssistantMessage.user_id == user.id,
                                              AssistantMessage.is_read.is_(False)).values(is_read=True))
    db.commit()
    return {"ok": True}


@router.post("/messages")
def ask(body: Ask, user: CurrentUser, db: DB):
    if not _ask_limit.check(f"user:{user.id}"):
        raise HTTPException(429, "Слишком много вопросов подряд. Подождите пару минут")
    listing = db.get(Listing, body.listing_id) if body.listing_id else None
    reply = ai.answer(db, user, body.text.strip(), listing, utcnow())
    db.commit()
    return {"reply": ai.message_dict(reply), **_state(db, user)}


@router.get("/watches")
def watches(user: CurrentUser, db: DB):
    rows = db.scalars(select(DateWatch).where(DateWatch.user_id == user.id, DateWatch.active.is_(True),
                                              DateWatch.auto.is_(False)).order_by(DateWatch.start_date))
    return {"items": [{"id": w.id, "listing_id": w.listing_id, "date": w.start_date.isoformat(), "nights": w.nights,
                       "state": w.state} for w in rows]}


@router.post("/watches", status_code=201)
def add_watch(body: Watch, user: CurrentUser, db: DB):
    listing = db.get(Listing, body.listing_id)
    if listing is None:
        raise HTTPException(404, "Объявление не найдено")
    if body.date < local_today(utcnow()):
        raise HTTPException(422, "Эта дата уже прошла")
    w = ai.add_watch(db, user, listing, body.date, body.nights, body.guests, False, utcnow())
    db.flush()
    text = (f"Слежу за датами {fmt_date(w.start_date)} ({w.nights} н.) в «{listing.property.name}». "
            + ("Сейчас они свободны — если их займут, я скажу." if w.state == "free"
               else "Как только освободятся — сразу напишу."))
    ai.add(db, user.id, "event", text, [{"label": "Объявление", "href": f"#/l/{listing.id}"}])
    db.commit()
    return {"id": w.id, "state": w.state}


@router.delete("/watches/{watch_id}")
def stop_watch(watch_id: int, user: CurrentUser, db: DB):
    w = db.get(DateWatch, watch_id)
    if w is None or w.user_id != user.id:
        raise HTTPException(404, "Не найдено")
    w.active = False
    db.commit()
    return {"ok": True}
