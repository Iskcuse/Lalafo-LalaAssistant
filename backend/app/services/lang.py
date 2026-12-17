"""Английский и кыргызский для Lala AI: короткий словарь переводит вопрос на русский перед моделью.

Модель обучена на русских фразах (с кыргызскими словами). Здесь — частые обороты гостей и хозяев на английском
и кыргызском: «how much», «is it free», «канча турат», «бош болобу». Ответ Lala остаётся на русском,
а для английского вопроса в начале ответа — короткая строка на английском.
"""

from __future__ import annotations

import re

# (шаблон, русская замена). Порядок важен: сначала длинные обороты.
EN = [
    (r"\bhello\b|\bhi\b|\bhey\b|good (?:morning|evening|afternoon)", "привет"),
    (r"thank(?:s| you)", "спасибо"),
    (r"what can you do|how can you help|\bhelp\b", "что ты умеешь"),
    (r"how much|price|cost|per night", "сколько стоит за ночь"),
    (r"is it (?:free|available)|available|vacant|free on", "свободно ли"),
    (r"\bfind\b|looking for|search|\brent\b|need (?:a )?(?:flat|apartment|place)", "найди квартиру"),
    (r"apartment|flat|\bplace\b|\broom\b", "квартира"),
    (r"in the (?:center|centre)|downtown|city cent(?:er|re)", "в центре"),
    (r"tonight|\btoday\b", "сегодня"),
    (r"tomorrow", "завтра"),
    (r"weekend", "на выходные"),
    (r"(\d+) nights?", r"\1 ночи"),
    (r"(\d+) (?:guests?|people|persons?)", r"\1 гостя"),
    (r"check[\s-]?in", "заезд"),
    (r"check[\s-]?out", "выезд"),
    (r"house rules|rules|smok\w*|pets?", "правила"),
    (r"address|where is it|location", "адрес"),
    (r"deposit", "залог"),
    (r"cancel\w*|refund", "отмена бронирования"),
    (r"discount", "скидка"),
    (r"\bpay\b|payment|card", "как оплатить"),
    (r"my bookings?|my reservations?", "мои брони"),
    (r"(?:talk to|call|contact) (?:the )?(?:host|owner)|real person|human", "позови хозяина"),
    (r"how (?:do i|to) get to|how far|directions? to", "как доехать до"),
    (r"airport", "аэропорт"),
    (r"lake", "озеро"),
    (r"who are you|are you (?:a )?(?:bot|ai)", "кто ты"),
]
KY = [
    (r"саламатсызбы|салам\b|кандайсыз", "здравствуйте"),
    (r"рахмат|ыракмат", "спасибо"),
    (r"канча турат|канча сом|баасы канча|канча болот", "сколько стоит"),
    (r"бош(?:бу| болобу| эле)?\b|бошпу", "свободно ли"),
    (r"батир|үй\b|уй\b", "квартира"),
    (r"тап(?:ып бер|чы)?\b|издеп", "найди"),
    (r"бүгүн|бугун", "сегодня"),
    (r"эртең|эртен", "завтра"),
    (r"түн|тун\b", "ночь"),
    (r"(\d+) киши", r"\1 гостя"),
    (r"дарек|кайда жайгаш", "адрес"),
    (r"эрежелер|эреже", "правила"),
    (r"кантип төлө|кантип толо|төлөм|толом", "как оплатить"),
    (r"жокко чыгар", "отменить бронь"),
    (r"ээсин чакыр|ээси менен", "позови хозяина"),
    (r"кантип бар", "как доехать до"),
    (r"менин брон", "мои брони"),
]
_EN_WORDS = re.compile(r"\b(?:the|is|are|how|what|where|can|you|need|for|please|night|price)\b", re.I)


def is_english(text: str) -> bool:
    latin = len(re.findall(r"[a-zA-Z]", text))
    return latin > 3 and latin > len(re.findall(r"[а-яА-ЯёЁөүңӨҮҢ]", text)) and bool(_EN_WORDS.search(text))


def to_russian(text: str) -> str:
    """Если в вопросе есть английские или кыргызские обороты — добавляем их русский смысл для модели."""
    q = text.lower()
    extra = []
    for pattern, ru in EN + KY:
        for m in re.finditer(pattern, q):
            extra.append(m.expand(ru) if "\\1" in ru else ru)
    if not extra:
        return text
    if is_english(text):
        # Английский вопрос целиком заменяем русским смыслом: модель не знает английских слов.
        keep = " ".join(re.findall(r"\d+(?:[./]\d+)?", q))
        return " ".join(dict.fromkeys(extra)) + (" " + keep if keep else "")
    # Кыргызский (и смесь с русским) — переводим обороты прямо в тексте, русские слова остаются.
    for pattern, ru in KY + EN:
        q = re.sub(pattern, ru, q)
    return q


EN_NOTE = "(I understood your question. Answers are in Russian for now — prices and dates are below.)\n"
