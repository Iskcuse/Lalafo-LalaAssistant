"""Дообучение Lala AI из размеченного файла вопросов.

1. Пульт → «Обучить Lala AI» → «Скачать все вопросы (CSV)».
2. В Excel или Google Таблицах впишите в колонку correct_intent верную тему (ключ, список — в конце файла).
   Пустая строка — вопрос пропускается; «skip» — тоже пропуск (мусор, личные данные).
3. Сохраните как CSV и запустите из папки backend:
       python -m app.ml.import_labels путь/к/файлу.csv
   Скрипт допишет новые фразы в dataset.py и переобучит модель (intent_model.json, docs/ML_REPORT.md).
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

from .dataset import INTENTS

DATASET = Path(__file__).with_name("dataset.py")


def read_labels(path: Path) -> dict[str, list[str]]:
    known = {p.lower().strip() for phrases in INTENTS.values() for p in phrases}
    out: dict[str, list[str]] = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            text = (row.get("text") or "").strip()
            intent = (row.get("correct_intent") or "").strip()
            if not text or not intent or intent.lower() == "skip" or text.startswith("#"):
                continue
            if intent not in INTENTS:
                print(f"пропуск: неизвестная тема «{intent}» для «{text}»")
                continue
            phrase = " ".join(text.lower().split())[:200]
            if phrase in known:
                continue
            known.add(phrase)
            out.setdefault(intent, []).append(phrase)
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    labels = read_labels(Path(argv[0]))
    if not labels:
        print("Новых размеченных фраз нет.")
        return 0
    lines = ["", f"# Размечено из файла вопросов посетителей ({Path(argv[0]).name})."]
    lines += [f"INTENTS[{k!r}] += {v!r}" for k, v in sorted(labels.items())]
    with DATASET.open("a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Добавлено фраз: {sum(map(len, labels.values()))} в темы: {', '.join(sorted(labels))}")
    from . import train
    train.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
