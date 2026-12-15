"""Настройки приложения из переменных окружения."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _split(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    db_path: str = os.getenv("DB_PATH", "lala.db")
    # По умолчанию только локальная разработка. На проде — адрес GitHub Pages.
    allowed_origins: list[str] = field(
        default_factory=lambda: _split(os.getenv("ALLOWED_ORIGINS", "http://localhost:5500,http://127.0.0.1:5500"))
    )
    seed_demo: bool = os.getenv("SEED_DEMO", "1") == "1"
    timezone: str = os.getenv("TZ_NAME", "Asia/Bishkek")
    calendar_days: int = int(os.getenv("CALENDAR_DAYS", "35"))
    booking_horizon_days: int = int(os.getenv("BOOKING_HORIZON_DAYS", "365"))
    max_nights: int = int(os.getenv("MAX_NIGHTS", "30"))

    # Доступ хозяина. Пустой токен — приватные эндпоинты выключены (503).
    host_token: str = os.getenv("HOST_TOKEN", "")
    # Заявка гостя держит даты, пока хозяин не подтвердит, но не дольше этого.
    hold_minutes: int = int(os.getenv("HOLD_MINUTES", "120"))

    # Ограничение частоты: запросов на изменение с одного IP в минуту.
    write_rate_per_minute: int = int(os.getenv("WRITE_RATE_PER_MINUTE", "20"))
    # За прокси (Render) реальный IP приходит в X-Forwarded-For.
    trust_proxy: bool = os.getenv("TRUST_PROXY", "0") == "1"

    # LLM необязателен: без ключа даты разбирают правила.
    anthropic_api_key: str | None = os.getenv("ANTHROPIC_API_KEY") or None
    llm_model: str = os.getenv("LLM_MODEL", "claude-haiku-5-5")


settings = Settings()
