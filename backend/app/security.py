"""Аутентификация (bcrypt + сессия в HttpOnly-cookie), авторизация, лимиты запросов."""
from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta
from typing import Annotated

import bcrypt
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import get_session
from .models import AuthSession, Booking, Property, User
from .timeutil import utcnow

COOKIE = "lala_session"
CSRF_HEADER = "x-requested-with"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=10)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(db: Session, user: User, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    db.add(AuthSession(token_hash=_token_hash(token), user_id=user.id,
                       expires_at=utcnow() + timedelta(days=settings.session_days)))
    db.commit()
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=settings.cookie_secure,
                        max_age=settings.session_days * 86400, path="/")


def end_session(db: Session, request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE)
    if token:
        found = db.scalar(select(AuthSession).where(AuthSession.token_hash == _token_hash(token)))
        if found:
            db.delete(found)
            db.commit()
    response.delete_cookie(COOKIE, path="/")


def optional_user(request: Request, db: Annotated[Session, Depends(get_session)]) -> User | None:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    found = db.scalar(select(AuthSession).where(AuthSession.token_hash == _token_hash(token)))
    if not found or found.expires_at <= utcnow():
        return None
    return db.get(User, found.user_id)


def current_user(user: Annotated[User | None, Depends(optional_user)]) -> User:
    if user is None:
        raise HTTPException(401, "Войдите в аккаунт, чтобы продолжить")
    return user


def owned_property(db: Session, property_id: int, user: User) -> Property:
    prop = db.get(Property, property_id)
    if prop is None or prop.owner_id != user.id:
        # 404, а не 403: не подтверждаем, что чужой объект существует
        raise HTTPException(404, "Объект не найден")
    return prop


def booking_for_host(db: Session, booking_id: int, user: User) -> Booking:
    booking = db.get(Booking, booking_id)
    if booking is None or booking.property.owner_id != user.id:
        raise HTTPException(404, "Бронь не найдена")
    return booking


def booking_for_guest(db: Session, booking_id: int, user: User) -> Booking:
    booking = db.get(Booking, booking_id)
    if booking is None or booking.guest_id != user.id:
        raise HTTPException(404, "Бронь не найдена")
    return booking


def booking_for_party(db: Session, booking_id: int, user: User) -> tuple[Booking, str]:
    booking = db.get(Booking, booking_id)
    if booking is not None:
        if booking.guest_id == user.id:
            return booking, "guest"
        if booking.property.owner_id == user.id:
            return booking, "host"
    raise HTTPException(404, "Бронь не найдена")


# ---------- CSRF и лимиты ----------

def require_csrf_header(request: Request) -> None:
    """Изменяющие запросы должны нести X-Requested-With. Чужой сайт не может отправить этот
    заголовок без CORS-разрешения, поэтому cookie нельзя использовать с другого сайта."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.headers.get(CSRF_HEADER) != "lala":
        raise HTTPException(403, "Запрос отклонён")


class RateLimiter:
    """Скользящее окно в памяти процесса. Для нескольких инстансов — Redis."""

    def __init__(self, limit: int, window: float = 60.0):
        self.limit = limit
        self.window = window
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True

    def retry_after(self, key: str) -> int:
        """Через сколько секунд освободится место в окне."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits.get(key)
            if not hits or len(hits) < self.limit:
                return 0
            return max(1, int(self.window - (now - hits[0])) + 1)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


write_limiter = RateLimiter(settings.write_rate_per_minute)


def client_ip(request: Request) -> str:
    if settings.trust_proxy and request.headers.get("x-forwarded-for"):
        return request.headers["x-forwarded-for"].split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def limit_writes(request: Request) -> None:
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and not write_limiter.check(client_ip(request)):
        raise HTTPException(429, "Слишком много запросов. Подождите минуту и попробуйте снова")


DB = Annotated[Session, Depends(get_session)]
CurrentUser = Annotated[User, Depends(current_user)]
OptionalUser = Annotated[User | None, Depends(optional_user)]
