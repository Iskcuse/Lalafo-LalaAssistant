"""Пульт демо-стенда: состояние, освобождение дат, полный сброс.

Включается, только если задан ADMIN_TOKEN (в коде и в репозитории его нет). Токен передаётся
заголовком X-Admin-Token. Неверные попытки ограничены, чтобы токен нельзя было подобрать.
"""
from __future__ import annotations

import hmac
import logging
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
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

    Команда размечает их (какое это намерение) и добавляет в backend/app/ml/dataset.py,
    затем `python -m app.ml.train` переобучает модель. Имена и контакты сюда не попадают — только текст.
    """
    from ..models import AssistantMessage
    rows = db.scalars(select(AssistantMessage).where(AssistantMessage.role == "user")
                      .order_by(AssistantMessage.id.desc()).limit(500))
    items = [{"text": m.text, "guess": (m.meta or {}).get("guess", ""), "at": m.created_at.isoformat() + "Z"}
             for m in rows if (m.meta or {}).get("unknown")]
    return {"items": items[:50]}
