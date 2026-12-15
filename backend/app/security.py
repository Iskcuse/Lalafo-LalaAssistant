"""Доступ хозяина и ограничение частоты запросов."""
from __future__ import annotations

import secrets
import threading
import time
from collections import defaultdict, deque

from fastapi import Header, HTTPException, Request

from .config import settings


def require_host(x_host_token: str | None = Header(default=None)) -> None:
    """Приватные данные (имена и телефоны гостей, смена статусов) — только по токену хозяина.

    Для хакатона это один общий токен из HOST_TOKEN; в продукте здесь будет вход
    хозяина через аккаунт lalafo.
    """
    if not settings.host_token:
        raise HTTPException(503, "Кабинет хозяина выключен: не задан HOST_TOKEN")
    if not x_host_token or not secrets.compare_digest(x_host_token, settings.host_token):
        raise HTTPException(401, "Нужен код хозяина")


class RateLimiter:
    """Скользящее окно в памяти процесса: не больше limit запросов за window секунд с одного IP.
    Для одного инстанса хакатона этого достаточно; при нескольких инстансах — Redis."""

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

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


write_limiter = RateLimiter(settings.write_rate_per_minute)


def client_ip(request: Request) -> str:
    if settings.trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def limit_writes(request: Request) -> None:
    if not write_limiter.check(client_ip(request)):
        raise HTTPException(429, "Слишком много запросов, попробуйте через минуту")
