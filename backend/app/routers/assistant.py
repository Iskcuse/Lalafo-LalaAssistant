"""Lala AI: лента помощника, вопросы, слежение за датами."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import Field
from sqlalchemy import func, select, update

from ..models import AssistantMessage, DateWatch, Listing, Property
from ..schemas import Strict
from ..security import DB, CurrentUser, RateLimiter, client_ip
from ..services import assistant as ai
from ..timeutil import fmt_date, local_today, utcnow

router = APIRouter(prefix="/api/assistant", tags=["assistant"])
ASK_LIMIT = 25  # вопросов за 10 минут на человека (пользователь + IP) — защита сервера от спама
_ask_limit = RateLimiter(limit=ASK_LIMIT, window=600)


class Ask(Strict):
    text: str = Field(min_length=1, max_length=600)
    listing_id: int | None = None


class Watch(Strict):
    listing_id: int
    date: date
    nights: int = Field(1, ge=1, le=60)
    guests: int = Field(1, ge=1, le=30)


def _dividers(db, user) -> list[int]:
    return list(db.scalars(select(AssistantMessage.id).where(AssistantMessage.user_id == user.id,
                                                             AssistantMessage.role == "event",
                                                             AssistantMessage.text == ai.DIVIDER)
                           .order_by(AssistantMessage.id)))


def _state(db, user, chat: int | None = None) -> dict:
    """Текущий разговор (после последнего «Новый чат») или прошлый чат: chat = id его начала (0 — самый первый)."""
    divs = _dividers(db, user)
    current = divs[-1] if divs else 0
    start = current if chat is None else chat
    later = [d for d in divs if d > start]
    q = select(AssistantMessage).where(AssistantMessage.user_id == user.id, AssistantMessage.id > start)
    if later:
        q = q.where(AssistantMessage.id < later[0])
    msgs = list(db.scalars(q.order_by(AssistantMessage.id.desc()).limit(60)))[::-1]
    unread = db.scalar(select(func.count(AssistantMessage.id)).where(AssistantMessage.user_id == user.id,
                                                                     AssistantMessage.is_read.is_(False))) or 0
    is_host = bool(db.scalar(select(Property.id).where(Property.owner_id == user.id).limit(1)))
    return {"mode": ai.mode(), "unread": unread, "chat": start, "current": start == current,
            "training": user.ai_training, "chats_count": len(divs) + 1, "is_host": is_host, "has_older": bool(divs),
            "messages": [ai.message_dict(m, db) for m in msgs]}


@router.get("")
def feed(user: CurrentUser, db: DB, chat: int | None = None):
    return _state(db, user, chat)


@router.get("/chats")
def chats(user: CurrentUser, db: DB):
    """Список разговоров: «Чат 1», «Чат 2»… — название по первому вопросу."""
    starts = [0, *_dividers(db, user)]
    out = []
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else None
        q = select(AssistantMessage).where(AssistantMessage.user_id == user.id, AssistantMessage.id > start,
                                           AssistantMessage.role == "user")
        if end:
            q = q.where(AssistantMessage.id < end)
        first = db.scalars(q.order_by(AssistantMessage.id).limit(1)).first()
        n = db.scalar(select(func.count()).select_from(q.subquery())) or 0
        out.append({"chat": start, "title": (first.text[:60] if first else "Без вопросов"), "questions": n,
                    "at": (first.created_at.isoformat() + "Z") if first else None, "current": i == len(starts) - 1})
    return {"items": out[::-1]}


class Settings(Strict):
    training: bool


@router.get("/settings")
def get_settings(user: CurrentUser):
    return {"training": user.ai_training}


@router.post("/settings")
def set_settings(body: Settings, user: CurrentUser, db: DB):
    """Тумблер «Помогать обучать Lala AI»: выключен — новые вопросы не сохраняются для обучения."""
    user.ai_training = body.training
    db.commit()
    return {"training": user.ai_training}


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
def ask(body: Ask, user: CurrentUser, db: DB, request: Request):
    # Лимит на человека: пользователь + IP. Общий демо-аккаунт жюри не упрётся в один лимит на всех.
    key = f"user:{user.id}:{client_ip(request)}"
    if not _ask_limit.check(key):
        wait = _ask_limit.retry_after(key)
        return JSONResponse(status_code=429, headers={"Retry-After": str(wait)}, content={
            "detail": f"Слишком много вопросов подряд ({ASK_LIMIT} за 10 минут). "
                      f"Можно снова через {wait // 60}:{wait % 60:02d}",
            "retry_after": wait})
    listing = db.get(Listing, body.listing_id) if body.listing_id else None
    reply = ai.answer(db, user, body.text.strip(), listing, utcnow())
    db.commit()
    return {"reply": ai.message_dict(reply, db), **_state(db, user)}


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
