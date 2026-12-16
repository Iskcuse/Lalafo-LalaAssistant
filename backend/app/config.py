"""Настройки приложения из переменных окружения."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/


def _split(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def _db_url() -> str:
    url = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'lala.db'}")
    # Render и Heroku отдают postgres://, SQLAlchemy ждёт postgresql+psycopg://
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=_db_url)
    frontend_dir: Path = Path(os.getenv("FRONTEND_DIR", str(BASE_DIR.parent / "frontend")))
    timezone: str = os.getenv("TZ_NAME", "Asia/Bishkek")

    seed_demo: bool = os.getenv("SEED_DEMO", "1") == "1"
    # Демо-стенд: при каждом запуске стереть данные и создать демо заново (даты — от сегодняшнего дня).
    reset_demo_on_start: bool = os.getenv("RESET_DEMO_ON_START", "0") == "1"
    # Код пульта демо-стенда (#/admin). Пусто — пульт выключен. Никогда не коммитьте значение.
    admin_token: str = os.getenv("ADMIN_TOKEN", "")
    max_visitors: int = int(os.getenv("MAX_VISITORS", "2000"))
    # Lala AI. Без ключа помощник работает в базовом режиме (правила + те же инструменты).
    # AI_PROVIDER: anthropic (Claude) или openai (любой OpenAI-совместимый API: OpenAI, Gemini, Groq, OpenRouter).
    ai_provider: str = os.getenv("AI_PROVIDER", "anthropic").strip().lower()
    ai_api_key: str = os.getenv("AI_API_KEY", "").strip()
    ai_model: str = os.getenv("AI_MODEL", "claude-haiku-5-5").strip()
    ai_base_url: str = os.getenv("AI_BASE_URL", "").strip()
    ai_timeout: float = float(os.getenv("AI_TIMEOUT", "25"))
    auto_migrate: bool = os.getenv("AUTO_MIGRATE", "1") == "1"

    # Заявка гостя держит даты, пока хозяин не ответит.
    pending_minutes: int = int(os.getenv("PENDING_MINUTES", "30"))
    session_days: int = int(os.getenv("SESSION_DAYS", "14"))
    cookie_secure: bool = os.getenv("COOKIE_SECURE", "0") == "1"
    allowed_origins: list[str] = field(default_factory=lambda: _split(os.getenv("ALLOWED_ORIGINS", "")))

    write_rate_per_minute: int = int(os.getenv("WRITE_RATE_PER_MINUTE", "60"))
    trust_proxy: bool = os.getenv("TRUST_PROXY", "0") == "1"
    expire_every_seconds: int = int(os.getenv("EXPIRE_EVERY_SECONDS", "60"))

    calendar_days: int = int(os.getenv("CALENDAR_DAYS", "120"))
    max_nights: int = int(os.getenv("MAX_NIGHTS", "60"))


settings = Settings()
