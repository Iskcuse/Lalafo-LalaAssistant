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


@lru_cache(maxsize=1)
def load() -> dict | None:
    if not MODEL_PATH.exists():
        return None
    return json.loads(MODEL_PATH.read_text(encoding="utf-8"))


def predict(text: str) -> tuple[str, float]:
    model = load()
    if model is None:
        return "other", 0.0
    label, conf, _ = predict_with(model, text)
    return (label, conf) if conf >= MIN_CONFIDENCE else ("other", conf)


def info() -> dict:
    model = load()
    return model.get("meta", {}) if model else {}
