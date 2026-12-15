"""Необязательный разбор дат с помощью LLM.

ИИ здесь только извлекает даты из свободной фразы. Свободно ли и сколько стоит,
всегда считает код по базе, поэтому ИИ не может «выдумать» свободную ночь.
Без ANTHROPIC_API_KEY или при ошибке возвращается None и работают правила.
"""
from __future__ import annotations

import json
import logging
from datetime import date

from ..config import settings
from .date_parser import ParsedDates

log = logging.getLogger(__name__)

PROMPT = (
    "Сегодня {today}. Гость пишет хозяину квартиры посуточно: «{text}».\n"
    "Извлеки даты проживания. Ответь только JSON без пояснений: "
    '{{"check_in": "YYYY-MM-DD" или null, "nights": число или null}}. '
    "Если указан день выезда, nights = разница в днях."
)


def parse_with_llm(text: str, today: date) -> ParsedDates | None:
    if not settings.anthropic_api_key:
        return None
    try:
        import anthropic  # импорт здесь: пакет нужен, только если ключ задан

        client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        msg = client.messages.create(
            model=settings.llm_model,
            max_tokens=100,
            messages=[{"role": "user", "content": PROMPT.format(today=today.isoformat(), text=text)}],
        )
        raw = msg.content[0].text.strip()
        data = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
        check_in = date.fromisoformat(data["check_in"]) if data.get("check_in") else None
        nights = int(data["nights"]) if data.get("nights") else None
        if check_in and check_in < today:
            return None
        return ParsedDates(check_in=check_in, nights=nights)
    except Exception:  # сеть, лимиты, неожиданный ответ — тихо откатываемся на правила
        log.warning("LLM date parsing failed, falling back to rules", exc_info=True)
        return None
