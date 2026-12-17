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
    (r"\bfind\b|looking for|search|\brent\b(?! out)|need (?:a )?(?:flat|apartment|place)", "найди квартиру"),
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
    (r"cancel\w*", "отмена бронирования"),
    (r"discount", "скидка"),
    (r"\bpay\b|payment|card", "как оплатить"),
    (r"my bookings?|my reservations?", "мои брони"),
    (r"(?:talk to|call|contact) (?:the )?(?:host|owner)|real person|human", "позови хозяина"),
    (r"how (?:do i|to) get to|how far|directions? to", "как доехать до"),
    (r"airport|manas", "аэропорт"),
    (r"cholpon[\s-]?ata", "чолпон-ата"), (r"issyk[\s-]?kul|ysyk[\s-]?kol", "иссык-куль"), (r"karakol", "каракол"),
    (r"bosteri", "бостери"), (r"balykchy", "балыкчы"), (r"tokmok", "токмок"), (r"naryn", "нарын"),
    (r"son[\s-]?kul", "сон-куль"), (r"\bosh bazaar|osh market", "ошский базар"), (r"\bosh\b", "ош"),
    (r"ala[\s-]?archa", "ала-арча"), (r"ala[\s-]?too square", "площадь ала-тоо"), (r"dordoi", "дордой базар"),
    (r"asanbay|asanbai", "асанбай"), (r"bishkek", "бишкек"), (r"talas", "талас"), (r"jalal[\s-]?abad", "джалал-абад"),
    (r"(?:what'?s|what is) (?:near|nearby|around)|nearby", "что рядом"),
    (r"lake", "озеро"),
    (r"how do you work|how were you (?:made|trained)|are you chatgpt|who (?:made|created|built) you|how accurate|"
     r"are you (?:a )?real ai", "как ты устроен"),
    (r"how does booking work|double booking|at the same time|book at once", "что если двое забронируют одновременно"),
    (r"\bfees?\b|commission|hidden (?:fees|costs|charges)|make money", "есть комиссия"),
    (r"who are you|are you (?:a )?(?:bot|ai)", "кто ты"),
    (r"wi-?fi|internet", "есть вайфай"), (r"parking|park (?:my|the) car", "есть парковка"),
    (r"\bpets?\b|\bdogs?\b|\bcats?\b", "можно с собакой"), (r"\bkids?\b|children|\bbaby\b|\bchild\b", "можно с детьми"),
    (r"passport|documents?|\bid\b", "нужен паспорт"), (r"receipt|invoice", "нужен чек"),
    (r"refund|money back", "когда вернут деньги"), (r"reviews?", "отзывы"),
    (r"sign (?:up|in)|log ?in|register|account|forgot (?:my )?password", "как войти"),
    (r"list my|rent out|become a host|be a host", "хочу сдавать квартиру"),
    (r"support|customer service|operator", "служба поддержки"), (r"hourly|few hours|for hours", "почасово"),
    (r"\bmonth\b|monthly|long[\s-]term", "на месяц"), (r"scam|is it safe|can i trust|fraud", "это не мошенники"),
    (r"transfer|pick (?:me )?up|meet me", "трансфер из аэропорта"),
    (r"cleaning|towels?|bed linen|sheets", "уборка и белье"),
    (r"amenities|facilities|what'?s in the", "какие удобства"),
    (r"english|kyrgyz|language", "какие языки ты понимаешь"),
    (r"^(?:no+|nope|nah|not now|no thanks?|its not\b.*|not that)\W*$", "нет не надо"),
    (r"stupid|useless|why would you", "ты глупый"),
]
KY = [
    (r"(\d+)\s*-?\s*(?:ге|га|го|гө|ке|ка|ко|кө)\s+чейин", r"до \1"),
    (r"(\d+)\s*-?\s*(?:дан|ден|тан|тен|дон|дөн|тон|төн)\s+(\d+)\s*-?\s*(?:ге|га|го|гө|ке|ка|ко|кө)\b", r"с \1 по \2"),
    (r"борбор\w*", "в центре"),
    (r"менде эмне бар|мага эмне бар", "что у меня"),
    (r"менин брон\w*", "мои брони"),
    (r"акча качан келет|акчам качан", "когда придут деньги"),
    (r"арзандат\w*", "скидка"),
    (r"күрөө|куроо", "залог"),
    (r"дем алыш\w*", "на выходные"),
    (r"келүү|кирүү убакт\w*", "заезд"),
    (r"чыгуу", "выезд"),
    (r"(?:sen|сен) ким(?:сиң|сиз)?|сиз кимсиз", "кто ты"),
    (r"түшүнбөй жатам|тушунбойм|түшүнбөйм", "не понимаю"),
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
_EN_MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec"
_RU_MONTH = {"jan": "января", "feb": "февраля", "mar": "марта", "apr": "апреля", "may": "мая", "jun": "июня",
             "jul": "июля", "aug": "августа", "sep": "сентября", "oct": "октября", "nov": "ноября", "dec": "декабря"}
_EN_WORDS = re.compile(r"\b(?:the|is|are|how|what|where|can|you|need|for|please|night|price)\b", re.I)


def is_english(text: str) -> bool:
    latin = len(re.findall(r"[a-zA-Z]", text))
    return latin > 3 and latin > len(re.findall(r"[а-яА-ЯёЁөүңӨҮҢ]", text)) and bool(_EN_WORDS.search(text))


_QWERTY = "qwertyuiop[]asdfghjkl;'zxcvbnm,.`"
_YCUKEN = "йцукенгшщзхъфывапролджэячсмитьбюё"
_LAYOUT = str.maketrans(_QWERTY + _QWERTY.upper(), _YCUKEN + _YCUKEN.upper())
_RU_COMMON = re.compile(r"(?<![а-яё])(?:что|ты|как|где|есть|привет|умеешь|свободно|найди|квартир\w*|сколько|стоит|"
                        r"можно|бронь|хозяин\w*|когда|мне|на|в|с|по|до|цена|снять|сутки|ночь|оплат\w*)(?![а-яё])")


def fix_layout(text: str) -> str:
    """«Xnj ns evttim?» — набрано русским текстом в английской раскладке. Переводим, если выходят русские слова."""
    if re.search(r"[а-яА-ЯёЁ]", text) or not re.search(r"[a-zA-Z]", text):
        return text
    ru = text.translate(_LAYOUT)
    words = len(re.findall(r"[а-яё]+", ru.lower()))
    return ru if words and len(_RU_COMMON.findall(ru.lower())) * 2 >= words else text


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
        # Даты и бюджет — так, чтобы их понял разборщик: «from 20 to 22» → «с 20 по 22», «up to 3000» → «до 3000».
        keep = []
        for m in re.finditer(r"from (\d{1,2}) (?:to|till|until) (\d{1,2})|(\d{1,2})\s*[-–]\s*(\d{1,2})(?!\d)|"
                             r"(?:up to|under|below|max(?:imum)?|budget|less than|cheaper than|for) (\d[\d,]{2,})"
                             r"(?:\s*soms?)?|(\d[\d,]{2,})\s*soms?|(" + _EN_MONTHS + r")\w*|(\d+)", q):
            a, b, c, d, budget, budget2, month, num = m.groups()
            if a:
                keep.append(f"с {a} по {b}")
            elif c:
                keep.append(f"с {c} по {d}")
            elif budget or budget2:
                keep.append("до " + (budget or budget2).replace(",", ""))
            elif month:
                keep.append(_RU_MONTH[month[:3]])
            elif num:
                keep.append(num)
        return " ".join(dict.fromkeys(extra)) + (" " + " ".join(keep) if keep else "")
    # Кыргызский (и смесь с русским) — переводим обороты прямо в тексте, русские слова остаются.
    for pattern, ru in KY + EN:
        q = re.sub(pattern, ru, q)
    return q




_OTHER_SCRIPT = re.compile(r"[\u0600-\u06ff\u0590-\u05ff\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af\u0e00-\u0e7f"
                           r"\u0900-\u097f\u0370-\u03ff\u10a0-\u10ff\u0530-\u058f]")
# Латиница, но точно не английский: турецкий, немецкий, французский, испанский, узбекская и казахская латиница.
_OTHER_LETTERS = re.compile(r"[çğışöüßàâéèêëîïôûùÿñáíóúãõąćęłńśźżčřšžő]")  # без re.I: иначе «i» совпадёт с «ı»
_OTHER_WORDS = re.compile(r"\b(?:merhaba|nasıl|fiyat|hallo|wie|bonjour|combien|hola|cuánto|precio|qancha|salom|narxi|"
                          r"bormi|qalaysiz|ich|und|est|ist|el|la|por)\b", re.I)


def is_other_language(text: str) -> bool:
    """Язык не русский, не кыргызский и не английский — отвечаем по-английски, что понимаем три языка."""
    if _OTHER_SCRIPT.search(text):
        return True
    latin = len(re.findall(r"[a-zA-Z\u00c0-\u024f]", text))
    cyr = len(re.findall(r"[а-яА-ЯёЁөүңӨҮҢ]", text))
    return latin > 3 and latin > cyr and not is_english(text) and bool(
        _OTHER_LETTERS.search(text.lower()) or _OTHER_WORDS.search(text))


OTHER_REPLY = ("Sorry, I understand Russian, Kyrgyz and English only. Please write in one of them — for example: "
               "\"How much per night?\" or \"Is it free this weekend?\"\n"
               "Извините, я понимаю русский, кыргызский и английский.")
