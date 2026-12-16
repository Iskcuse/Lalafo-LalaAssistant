"""Уведомления внутри приложения."""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import Notification


def notify(db: Session, user_id: int | None, kind: str, text: str, link: str = "") -> None:
    if user_id:
        db.add(Notification(user_id=user_id, kind=kind, text=text[:240], link=link))
        from .assistant import on_notify  # помощник пересказывает важное и подсказывает, что дальше
        on_notify(db, user_id, kind, text, link)
