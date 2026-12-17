"""Обучение и проверка модели намерений Lala AI.

    python -m app.ml.train            # обучить, проверить на отложенных фразах, сохранить модель и отчёт

Проверка честная: каждая пятая фраза (по хешу текста, поэтому разбиение одинаковое при каждом запуске)
откладывается и в обучении не участвует. Точность считается на ней, затем финальная модель
обучается на всех фразах.
"""
from __future__ import annotations

import json
import zlib
from collections import Counter
from datetime import datetime
from pathlib import Path

from .dataset import INTENTS
from .model import MODEL_PATH, predict_with, train

REPORT = Path(__file__).resolve().parents[3] / "docs" / "ML_REPORT.md"

RU = {"greet": "приветствие", "help": "что умеешь", "thanks": "спасибо", "search": "найти жильё",
      "availability": "свободно ли", "price": "цена", "rules": "правила", "times": "заезд и выезд",
      "address": "адрес", "deposit": "залог", "cancel": "отмена и перенос", "discount": "скидки",
      "my_bookings": "мои брони", "watch": "следить за датами", "payment": "оплата", "human": "позвать хозяина",
      "how_calendar": "как пользоваться календарём", "about_ai": "о помощнике", "secrets": "секреты",
      "offtopic": "не про аренду", "complaint_ai": "недоволен помощником", "privacy": "обучение и данные",
      "listing_info": "об этом жилье",
      "host_today": "сводка хозяина", "host_requests": "заявки хозяина", "host_money": "деньги хозяина",
      "host_guests": "гости хозяина", "host_howto": "как сделать в кабинете",
      "problem": "проблема с жильём", "change_booking": "перенос и продление",
      "ack": "согласие, «ок»",
      "decline": "нет, не надо", "amenities": "удобства", "wifi": "Wi‑Fi и интернет", "parking": "парковка",
      "pets": "с животными", "kids": "с детьми", "documents": "документы", "receipt": "чек и документы об оплате",
      "refund": "возврат денег", "review": "отзывы", "account": "вход и аккаунт", "become_host": "хочу сдавать",
      "support": "поддержка", "hourly": "почасово и днём", "long_stay": "на месяц и дольше",
      "safety": "безопасность и доверие", "transfer": "трансфер", "cleaning": "уборка и бельё",
      "language": "языки", "smalltalk": "эмоции и болтовня",
      "booking_how": "как устроена бронь", "fees": "комиссия и итоговая цена"}


def split() -> tuple[list, list]:
    tr, te = [], []
    for label, phrases in INTENTS.items():
        for p in phrases:
            (te if zlib.crc32(p.encode()) % 5 == 0 else tr).append((p, label))
    return tr, te


def cross_validation(k: int = 5) -> float:
    """k-кратная проверка: каждая фраза ровно один раз оказывается в отложенной части."""
    data = [(p, label) for label, phrases in INTENTS.items() for p in phrases]
    ok = 0
    for fold in range(k):
        tr = [x for x in data if zlib.crc32(x[0].encode()) % k != fold]
        te = [x for x in data if zlib.crc32(x[0].encode()) % k == fold]
        model = train(tr)
        ok += sum(predict_with(model, t)[0] == label for t, label in te)
    return ok / len(data)


def evaluate(model: dict, test: list) -> tuple[float, dict, list]:
    per = {label: Counter() for label in INTENTS}
    errors = []
    for text, label in test:
        pred, conf, _ = predict_with(model, text)
        per[label]["n"] += 1
        per[label]["ok"] += pred == label
        if pred != label:
            errors.append((text, label, pred, conf))
    acc = sum(c["ok"] for c in per.values()) / max(1, len(test))
    return acc, per, errors


def main() -> None:
    tr, te = split()
    acc, per, errors = evaluate(train(tr), te)
    cv = cross_validation()
    full = train(tr + te)
    full["meta"] = {"trained_at": datetime.now().isoformat(timespec="minutes"), "phrases": len(tr) + len(te),
                    "intents": len(INTENTS), "test_phrases": len(te), "test_accuracy": round(acc, 3),
                    "cv_accuracy": round(cv, 3)}
    MODEL_PATH.write_text(json.dumps(full, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    lines = [
        "# Модель намерений Lala AI — отчёт обучения",
        "",
        f"Обучено: {full['meta']['trained_at']}. Фраз: {full['meta']['phrases']}, намерений: {len(INTENTS)}.",
        "",
        "Модель — наивный байесовский классификатор (части слов, буквенные триграммы, пары слов). "
        "Работает на нашем сервере без ключей и интернета. Точность — на отложенных фразах, "
        "которых модель при обучении не видела.",
        "",
        f"**Точность на отложенных фразах: {acc:.0%}** ({sum(c['ok'] for c in per.values())} из {len(te)}). "
        f"Перекрёстная проверка на 5 частях (каждая фраза один раз в проверке): **{cv:.0%}**.",
        "",
        "| Намерение | Фраз в обучении | Проверено | Угадано |",
        "|---|---|---|---|",
    ]
    train_counts = Counter(label for _, label in tr)
    for label in INTENTS:
        c = per[label]
        lines.append(f"| {RU.get(label, label)} | {train_counts[label]} | {c['n']} | {c['ok']} |")
    lines += ["", "## Ошибки на проверке", ""]
    lines += [f"- «{t}»: ожидали {RU[e]}, модель сказала {RU.get(p, p)} ({c:.0%})"
              for t, e, p, c in errors] or ["Нет."]
    lines += ["", "Дообучение: добавьте фразы в `backend/app/ml/dataset.py` "
              "и запустите `python -m app.ml.train`."]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"accuracy {acc:.1%} on {len(te)} held-out phrases, 5-fold CV {cv:.1%}; "
          f"model -> {MODEL_PATH.name}; report -> {REPORT}")
    for t, e, p, c in errors:
        print(f"  miss: {t!r}: {e} -> {p} ({c:.0%})")


if __name__ == "__main__":
    main()
