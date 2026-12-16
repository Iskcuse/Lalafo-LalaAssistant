"""Своя модель понимания запросов Lala AI: наивный байесовский классификатор намерений.

Почему так: модель обучается за доли секунды на наших фразах, весит десятки килобайт, работает
на бесплатном сервере без ключей и интернета и понимает опечатки (признаки — части слов и
буквенные триграммы). Что спросил человек, решает модель; факты (даты, цены, брони) берутся с сервера.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

MODEL_PATH = Path(__file__).with_name("intent_model.json")
MIN_CONFIDENCE = 0.40     # ниже — помощник переспрашивает


def normalize(text: str) -> str:
    text = text.lower().replace("ё", "е").replace("-", " ")
    text = re.sub(r"\d+([.,:]\d+)*", " 0 ", text)          # числа и даты — одним признаком
    return re.sub(r"[^a-zа-я0-9ңөү ]+", " ", text).strip()


def features(text: str) -> list[str]:
    words = normalize(text).split()
    out = []
    for i, w in enumerate(words):
        out.append(f"w:{w}")
        if len(w) > 4:
            out.append(f"s:{w[:5]}")                        # грубая основа: «квартира» = «квартиру»
        padded = f"^{w}$"
        out += [f"c:{padded[j:j + 3]}" for j in range(len(padded) - 2)]  # опечатки и формы слова
        if i:
            out.append(f"b:{words[i - 1]}_{w}")             # пары слов: «где моя», «сколько стоит»
    return out


def train(samples: list[tuple[str, str]], alpha: float = 0.1) -> dict:
    """Multinomial Naive Bayes со сглаживанием Лапласа."""
    class_docs = Counter(label for _, label in samples)
    counts: dict[str, Counter] = {label: Counter() for label in class_docs}
    for text, label in samples:
        counts[label].update(features(text))
    vocab = sorted({f for c in counts.values() for f in c})
    total_docs = sum(class_docs.values())
    model = {"alpha": alpha, "vocab_size": len(vocab), "classes": {}}
    for label, c in counts.items():
        total = sum(c.values())
        model["classes"][label] = {
            "prior": math.log(class_docs[label] / total_docs),
            "unseen": math.log(alpha / (total + alpha * len(vocab))),
            "logp": {f: round(math.log((n + alpha) / (total + alpha * len(vocab))), 5) for f, n in c.items()},
        }
    return model


def predict_with(model: dict, text: str) -> tuple[str, float, list[tuple[str, float]]]:
    feats = features(text)
    if not feats:
        return "other", 0.0, []
    scores = {}
    for label, c in model["classes"].items():
        logp, unseen = c["logp"], c["unseen"]
        scores[label] = c["prior"] + sum(logp.get(f, unseen) for f in feats)
    top = max(scores.values())
    exp = {k: math.exp(v - top) for k, v in scores.items()}
    z = sum(exp.values())
    ranked = sorted(((k, v / z) for k, v in exp.items()), key=lambda x: -x[1])
    return ranked[0][0], ranked[0][1], ranked[:3]


_live: dict | None = None  # модель, дообученная на фразах из пульта (поверх файла)


@lru_cache(maxsize=1)
def _from_file() -> dict | None:
    if not MODEL_PATH.exists():
        return None
    return json.loads(MODEL_PATH.read_text(encoding="utf-8"))


def load() -> dict | None:
    return _live or _from_file()


def retrain(extra: list[tuple[str, str]]) -> dict:
    """Дообучение на лету: базовые фразы из dataset.py + размеченные в пульте. Меньше секунды."""
    global _live
    from .dataset import INTENTS
    samples = [(p, label) for label, phrases in INTENTS.items() for p in phrases]
    samples += [(t, label) for t, label in extra if label in INTENTS]
    model = train(samples)
    model["meta"] = dict((_from_file() or {}).get("meta", {}), phrases=len(samples), learned=len(extra))
    _live = model if extra else None
    known_words.cache_clear()
    return model


# Служебные слова не говорят о смысле: «я хочу …», «где моя …», «ты …».
STOP = set("""я ты вы мы он она мне меня мой моя мое мои твой ваш у в во на с со к ко по за из от до о об и а но или
не нет да ну же ли бы то это этот эта как где что кто когда куда зачем почему какой какая какие ок окей
хочу хотел хотела надо нужно можно можешь сможешь пожалуйста плиз че чё так тут там вот еще ещё уже очень""".split())


@lru_cache(maxsize=1)
def known_words() -> frozenset[str]:
    model = load() or {"classes": {}}
    out = set()
    for c in model["classes"].values():
        out.update(f[2:] for f in c["logp"] if f.startswith(("w:", "s:")))
    return frozenset(out)


def _near(word: str, vocab: frozenset[str]) -> bool:
    """Слово знакомо, если оно есть в обучении, совпадает основой или отличается одной опечаткой."""
    if word in vocab or word[:5] in vocab or word.isdigit() or len(word) <= 2:
        return True
    if len(word) < 4:
        return False
    return any(abs(len(v) - len(word)) <= 1 and v[:2] == word[:2] and _one_edit(v, word) for v in vocab)


def _one_edit(a: str, b: str) -> bool:
    """Строки отличаются не больше чем одной буквой: замена, пропуск или лишняя."""
    if a == b:
        return True
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b, strict=True)) == 1
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:]


def unknown_words(text: str) -> list[str]:
    """Значимые слова, которых модель никогда не видела. Если незнакомо всё — модель не угадывает, а переспрашивает."""
    vocab = known_words()
    words = [w for w in normalize(text).split() if w not in STOP and w != "0"]
    return [w for w in words if not _near(w, vocab)]


def predict(text: str) -> tuple[str, float]:
    model = load()
    if model is None:
        return "other", 0.0
    label, conf, _ = predict_with(model, text)
    words = [w for w in normalize(text).split() if w not in STOP and w != "0"]
    unknown = unknown_words(text)
    # Наивный Байес уверенно «угадывает» и на незнакомых словах («я хочу кушать» → позвать хозяина).
    # Поэтому: если почти все значимые слова незнакомы — честно говорим «не понял».
    share = len(unknown) / len(words) if words else 0
    if share > 0.5 or (share == 0.5 and conf < 0.9):
        return "other", conf
    return (label, conf) if conf >= MIN_CONFIDENCE else ("other", conf)


def info() -> dict:
    model = load()
    return model.get("meta", {}) if model else {}
