"""Пульт демо-стенда: состояние, освобождение дат, полный сброс.

Включается, только если задан ADMIN_TOKEN (в коде и в репозитории его нет). Токен передаётся
заголовком X-Admin-Token. Неверные попытки ограничены, чтобы токен нельзя было подобрать.
"""
from __future__ import annotations

import hmac
import logging
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..config import settings
from ..db import tx
from ..models import AvailabilityBlock, Booking, User
from ..security import DB, RateLimiter, client_ip
from ..services import bookings as bsvc
from ..timeutil import utcnow

log = logging.getLogger("lala")
VISITOR_DOMAIN = "@guest.demo"  # аккаунты «Попробовать как новый гость»
SEED_DOMAIN = "@demo.kg"        # аккаунты из демо-данных
_failures = RateLimiter(limit=10, window=600)


def require_admin(request: Request) -> None:
    if not settings.admin_token:
        raise HTTPException(404, "Пульт выключен: задайте ADMIN_TOKEN в настройках сервера")
    ip = client_ip(request)
    given = request.headers.get("x-admin-token", "")
    if hmac.compare_digest(given.encode(), settings.admin_token.encode()):
        return
    if not _failures.check(ip):
        raise HTTPException(429, "Слишком много неверных попыток. Подождите 10 минут")
    raise HTTPException(403, "Неверный код пульта")


router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


def seeded_at(db) -> datetime | None:
    """Когда созданы демо-данные: всё, что появилось позже, сделали посетители."""
    return db.scalar(select(User.created_at).where(User.email == "guest@demo.kg"))


def _after_seed(db, column):
    base = seeded_at(db)
    return column > (base + timedelta(minutes=1)) if base else column.is_not(None)


@router.get("/status")
def status(db: DB):
    now = utcnow()
    bsvc.expire_pending(db, now)
    db.commit()
    active = Booking.status.in_(("PENDING", "CONFIRMED", "CHECKED_IN"))
    count = lambda q: db.scalar(q) or 0  # noqa: E731
    base = seeded_at(db)
    last = count(select(func.max(Booking.start_at)).where(active))
    return {
        "seeded_at": base.isoformat() + "Z" if base else None,
        "users": count(select(func.count(User.id))),
        "visitors": count(select(func.count(User.id)).where(User.email.like(f"%{VISITOR_DOMAIN}"))),
        "registered": count(select(func.count(User.id)).where(~User.email.like(f"%{VISITOR_DOMAIN}"),
                                                              ~User.email.like(f"%{SEED_DOMAIN}"))),
        "bookings_total": count(select(func.count(Booking.id))),
        "bookings_active": count(select(func.count(Booking.id)).where(active)),
        "visitor_bookings_active": count(select(func.count(Booking.id))
                                         .where(active, _after_seed(db, Booking.created_at))),
        "visitor_blocks": count(select(func.count(AvailabilityBlock.id))
                                .where(_after_seed(db, AvailabilityBlock.created_at))),
        "latest_booking": last.isoformat() + "Z" if last else None,
        "auto_reset_on_start": settings.reset_demo_on_start,
        "assistant_mode": _assistant_mode(),
    }


def _assistant_mode() -> str:
    if settings.ai_api_key:
        return f"нейросеть ({settings.ai_provider}, {settings.ai_model})"
    from ..ml.model import info
    meta = info()
    if meta:
        return (f"своя ML-модель: {meta['phrases']} фраз, {meta['intents']} намерений, "
                f"точность на отложенных фразах {meta['test_accuracy']:.0%}")
    return "базовый (правила)"


@router.post("/free-dates")
def free_dates(db: DB):
    """Отменить брони и закрытия, которые сделали посетители. Демо-данные остаются."""
    now = utcnow()
    with tx(db):
        bookings = list(db.scalars(select(Booking).where(Booking.status.in_(("PENDING", "CONFIRMED", "CHECKED_IN")),
                                                         _after_seed(db, Booking.created_at))))
        for b in bookings:
            if b.status == "CHECKED_IN":
                bsvc.set_status(db, b, "COMPLETED", note="Демо: даты освобождены с пульта")
            else:
                bsvc.set_status(db, b, "CANCELLED", note="Демо: даты освобождены с пульта")
        blocks = list(db.scalars(select(AvailabilityBlock).where(_after_seed(db, AvailabilityBlock.created_at))))
        for blk in blocks:
            db.delete(blk)
    log.info("admin: freed %s bookings, %s blocks", len(bookings), len(blocks))
    return {"bookings": len(bookings), "blocks": len(blocks), "at": now.isoformat() + "Z"}


@router.post("/reset")
def reset(db: DB):
    """Полный сброс: все данные стираются, демо создаётся заново с датами от сегодняшнего дня."""
    from ..seed import seed, wipe
    wipe(db)
    seed(db)
    log.info("admin: demo data reset")
    return {"ok": True, "seeded_at": utcnow().isoformat() + "Z"}


@router.get("/unknown-questions")
def unknown_questions(db: DB):
    """Вопросы, которые Lala AI не понял или понял неуверенно, — материал для дообучения модели.

    В пульте команда выбирает, что хотел человек, — модель дообучается сразу (POST /learn).
    Имена и контакты сюда не попадают — только текст.
    """
    from ..ml.train import RU
    from ..models import AiQuestion, LearnedPhrase
    learned = {p.text.lower() for p in db.scalars(select(LearnedPhrase))}
    total = db.scalar(select(func.count(AiQuestion.id))) or 0
    rows = db.scalars(select(AiQuestion).where(AiQuestion.unknown.is_(True)).order_by(AiQuestion.id.desc()).limit(1000))
    seen, items = set(), []
    for m in rows:
        key = m.text.strip().lower()
        if key not in learned and key not in seen:
            seen.add(key)
            items.append({"text": m.text, "guess": m.guess, "at": m.created_at.isoformat() + "Z"})
    return {"items": items[:50], "intents": RU, "learned": len(learned), "stored": total}


@router.get("/questions")
def all_questions(db: DB, limit: int = 300):
    """Все сохранённые вопросы к Lala AI (только текст): команда проверяет, правильно ли модель их поняла.

    Одинаковые вопросы собираются в одну строку с числом повторов. Ошибку исправляют той же кнопкой «Научить».
    """
    from ..ml.train import RU
    from ..models import AiQuestion
    rows = db.scalars(select(AiQuestion).order_by(AiQuestion.id.desc()).limit(min(max(limit, 1), 2000) * 3))
    by_text: dict[str, dict] = {}
    for m in rows:
        key = m.text.strip().lower()
        if key in by_text:
            by_text[key]["count"] += 1
            continue
        by_text[key] = {"text": m.text, "guess": m.guess, "intent": m.intent, "confidence": m.confidence,
                        "unknown": m.unknown, "count": 1, "at": m.created_at.isoformat() + "Z"}
    items = list(by_text.values())[:limit]
    return {"items": items, "intents": RU, "stored": db.scalar(select(func.count(AiQuestion.id))) or 0}


@router.get("/questions.csv")
def export_questions(db: DB):
    """Все вопросы к Lala AI файлом CSV (UTF-8, открывается в Excel и Google Таблицах) — для разметки и дообучения.

    Колонка correct_intent пустая: команда вписывает туда верную тему (ключ из intents), и файл идёт в dataset.py.
    Только тексты вопросов — без имён, телефонов и id пользователей.
    """
    import csv
    import io

    from ..ml.train import RU
    data = all_questions(db, limit=2000)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["text", "model_intent", "model_topic", "confidence", "count", "unknown", "last_at", "correct_intent"])
    for x in data["items"]:
        w.writerow([x["text"], x["intent"], RU.get(x["intent"], x["guess"]), round(float(x["confidence"] or 0), 3),
                    x["count"], int(bool(x["unknown"])), x["at"],
                    x["intent"] if str(x["intent"]).startswith("new:") else ""])
    w.writerow([])
    w.writerow(["# темы для correct_intent:"] + [f"{k} = {v}" for k, v in RU.items()])
    name = f"lala-questions-{utcnow():%Y-%m-%d}.csv"
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


class Skip(BaseModel):
    text: str = Field(min_length=1, max_length=600)


@router.post("/skip-question")
def skip_question(body: Skip, db: DB):
    """Убрать вопрос из списка без обучения (мусор, личные данные)."""
    from sqlalchemy import delete

    from ..models import AiQuestion
    text = body.text.strip()
    db.execute(delete(AiQuestion).where(func.lower(AiQuestion.text) == text.lower()))
    db.commit()
    return {"ok": True}


class Learn(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    intent: str = Field(min_length=2, max_length=40)


@router.post("/learn")
def learn(body: Learn, db: DB):
    """Разметить фразу: модель дообучается на ней сразу, без деплоя и без перезапуска."""
    from ..ml.dataset import INTENTS
    from ..ml.model import predict
    from ..models import LearnedPhrase
    from ..services.assistant import load_learned
    if body.intent not in INTENTS:
        raise HTTPException(422, "Нет такой темы")
    db.add(LearnedPhrase(text=body.text.strip(), intent=body.intent))
    db.commit()
    n = load_learned(db)
    now, conf = predict(body.text)
    return {"learned": n, "now": now, "confidence": round(conf, 2)}


class Propose(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    topic: str = Field(min_length=2, max_length=34)


@router.post("/propose-topic")
def propose_topic(body: Propose, db: DB):
    """Вопрос не подходит ни к одной теме — помечаем его новой темой. Модель на нём не учится, пока у темы
    нет ответа: разработчик добавит тему в dataset.py и ответ в assistant.py, когда наберутся примеры."""
    from sqlalchemy import update

    from ..models import AiQuestion
    topic = " ".join(body.topic.split()).lower()
    db.execute(update(AiQuestion).where(func.lower(AiQuestion.text) == body.text.strip().lower())
               .values(intent=f"new:{topic}"[:40], guess=f"новая тема: {topic}"[:60], unknown=False))
    db.commit()
    return {"ok": True, "topic": topic}


@router.get("/proposed-topics")
def proposed_topics(db: DB):
    from ..models import AiQuestion
    rows = list(db.scalars(select(AiQuestion).where(AiQuestion.intent.like("new:%")).order_by(AiQuestion.id.desc())))
    by: dict[str, list[str]] = {}
    for q in rows:
        by.setdefault(q.intent[4:], [])
        if q.text not in by[q.intent[4:]]:
            by[q.intent[4:]].append(q.text)
    items = sorted(({"topic": k, "count": len(v), "examples": v[:5]} for k, v in by.items()), key=lambda x: -x["count"])
    return {"items": items}


@router.get("/learned")
def learned_phrases(db: DB):
    """Размеченные фразы — чтобы перенести их в backend/app/ml/dataset.py и закоммитить."""
    from ..models import LearnedPhrase
    rows = list(db.scalars(select(LearnedPhrase).order_by(LearnedPhrase.intent, LearnedPhrase.id)))
    by: dict[str, list[str]] = {}
    for p in rows:
        by.setdefault(p.intent, []).append(p.text)
    snippet = "# Размечено в пульте — вставить в конец dataset.py\n" + "\n".join(
        f'INTENTS["{k}"] += {v!r}' for k, v in by.items())
    return {"items": [{"text": p.text, "intent": p.intent} for p in rows], "dataset_snippet": snippet}


# ---------- споры: поддержка lalafo решает по истории брони и переписке ----------

class DisputeDecision(BaseModel):
    result: str = Field(pattern=r"^(host|guest)$")
    comment: str = Field(default="", max_length=300)


def _dispute_dict(db, b: Booking) -> dict:
    from ..models import Conversation, Message
    from ..serializers import iso
    from ..services.payments import paid_amount
    conv = db.scalar(select(Conversation).where(Conversation.property_id == b.property_id,
                                                Conversation.guest_id == b.guest_id)) if b.guest_id else None
    msgs = list(db.scalars(select(Message).where(Message.conversation_id == conv.id)
                           .order_by(Message.id.desc()).limit(30)))[::-1] if conv else []
    owner_id = b.property.owner_id

    def who(m) -> str:
        if m.kind == "bot":
            return "Lala AI"
        if m.kind in ("system", "booking", "payment"):
            return "система"
        return "хозяин" if m.sender_id == owner_id else "гость"

    return {"id": b.id, "code": b.code, "property": b.property.name, "status": bsvc.STATUS_RU[b.status],
            "guest": b.guest_name or (b.guest.name if b.guest else ""), "host": b.property.owner.name,
            "when": bsvc.when(b), "dispute": b.dispute, "dispute_at": iso(b.dispute_at),
            "paid": paid_amount(b, "rental") - paid_amount(b, "refund"), "result": b.dispute_result,
            "resolved_at": iso(b.dispute_resolved_at),
            "history": [{"at": iso(h.created_at), "from": bsvc.STATUS_RU.get(h.from_status or "", ""),
                         "to": bsvc.STATUS_RU.get(h.to_status, h.to_status), "note": h.note} for h in b.history],
            "payments": [{"at": iso(p.created_at), "kind": p.kind, "amount": p.amount, "status": p.status,
                          "method": p.method} for p in b.payments],
            "chat": [{"at": iso(m.created_at), "who": who(m), "text": m.text[:400]} for m in msgs]}


@router.get("/disputes")
def disputes(db: DB):
    """Открытые споры — сверху, решённые — ниже. Всё, что нужно для решения: история, оплаты, переписка."""
    rows = list(db.scalars(select(Booking).where(Booking.dispute != "").order_by(Booking.dispute_at.desc())))
    items = [_dispute_dict(db, b) for b in rows]
    return {"open": [x for x in items if not x["result"]], "resolved": [x for x in items if x["result"]]}


@router.post("/disputes/{booking_id}/resolve")
def resolve_dispute(booking_id: int, body: DisputeDecision, db: DB):
    b = db.get(Booking, booking_id)
    if b is None:
        raise HTTPException(404, "Бронь не найдена")
    bsvc.resolve_dispute(db, b, body.result, body.comment.strip(), utcnow())
    log.info("dispute %s resolved for %s", b.code, body.result)
    return _dispute_dict(db, b)
