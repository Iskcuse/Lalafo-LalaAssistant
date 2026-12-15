"""Цены. Источник правды — только этот модуль: фронтенд показывает то, что посчитал сервер.

Цена ночи (посуточно): индивидуальная цена даты → праздничная → сезонная → выходные (ночи
с пятницы и субботы) → базовая. Скидки применяются потом, к сумме за ночи.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from ..models import PriceRule, Property
from ..timeutil import fmt_date, local_today, plural, to_local

RULE_PRIORITY = {"date": 0, "holiday": 1, "season": 2}
FORMAT_LABEL = {"hourly": "Почасово", "day": "Днём", "overnight": "На ночь", "daily": "Посуточно"}


@dataclass
class PriceLine:
    label: str
    amount: int
    kind: str  # night / hours / fee / guests / discount


@dataclass
class Quote:
    format: str
    start_at: datetime
    end_at: datetime
    guests: int
    lines: list[PriceLine] = field(default_factory=list)
    total: int = 0      # аренда и обязательные сборы
    deposit: int = 0    # возвратный залог, отдельно
    units: int = 0      # ночей или часов

    @property
    def grand_total(self) -> int:
        return self.total + self.deposit


def night_price(prop: Property, rules: list[PriceRule], night: date) -> tuple[int, str]:
    """Цена ночи с night на night+1 и откуда она взялась."""
    matching = [r for r in rules if r.start_date <= night <= r.end_date]
    if matching:
        rule = min(matching, key=lambda r: (RULE_PRIORITY[r.kind], -r.id))
        return rule.price, rule.kind
    if night.weekday() in (4, 5) and prop.price_weekend:
        return prop.price_weekend, "weekend"
    return prop.price_daily, "base"


def format_available(prop: Property, fmt: str) -> bool:
    return {"hourly": prop.price_hourly, "day": prop.price_day, "overnight": prop.price_overnight,
            "daily": prop.price_daily}.get(fmt, 0) > 0


def quote(prop: Property, rules: list[PriceRule], fmt: str, start_at: datetime, end_at: datetime, guests: int,
          early_checkin: bool = False, late_checkout: bool = False, now: datetime | None = None) -> Quote:
    q = Quote(format=fmt, start_at=start_at, end_at=end_at, guests=guests, deposit=prop.deposit)
    start_local = to_local(start_at)

    if fmt == "daily":
        first_night = start_local.date()
        nights = (to_local(end_at).date() - first_night).days
        q.units = nights
        nightly = 0
        for i in range(nights):
            night = first_night + timedelta(days=i)
            price, _source = night_price(prop, rules, night)
            q.lines.append(PriceLine(fmt_date(night), price, "night"))
            nightly += price
        extra = max(0, guests - prop.included_guests)
        if extra and prop.extra_guest_fee:
            amount = extra * prop.extra_guest_fee * nights
            q.lines.append(PriceLine(f"Доп. гости: {extra} × {prop.extra_guest_fee} сом × "
                                     f"{plural(nights, 'ночь', 'ночи', 'ночей')}", amount, "guests"))
        pct, label = 0, ""
        if nights >= 28 and prop.longstay_discount_pct:
            pct, label = prop.longstay_discount_pct, "Скидка от 28 ночей"
        elif nights >= 7 and prop.weekly_discount_pct:
            pct, label = prop.weekly_discount_pct, "Скидка от 7 ночей"
        if pct:
            q.lines.append(PriceLine(f"{label} −{pct}%", -(nightly * pct // 100), "discount"))
        if prop.lastminute_discount_pct and now is not None:
            days_left = (first_night - local_today(now)).days
            if 0 <= days_left <= 2:
                pct = prop.lastminute_discount_pct
                q.lines.append(PriceLine(f"Горящее предложение −{pct}%", -(nightly * pct // 100), "discount"))
    elif fmt == "hourly":
        hours = int((end_at - start_at).total_seconds() // 3600)
        q.units = hours
        q.lines.append(PriceLine(f"{plural(hours, 'час', 'часа', 'часов')} × {prop.price_hourly} сом",
                                 hours * prop.price_hourly, "hours"))
    elif fmt == "day":
        q.units = 1
        q.lines.append(PriceLine(f"Днём, {fmt_date(start_local.date())}", prop.price_day, "night"))
    elif fmt == "overnight":
        q.units = 1
        q.lines.append(PriceLine(f"На ночь, {fmt_date(start_local.date())}", prop.price_overnight, "night"))

    if prop.cleaning_fee:
        q.lines.append(PriceLine("Уборка", prop.cleaning_fee, "fee"))
    if early_checkin and prop.early_checkin_fee:
        q.lines.append(PriceLine("Ранний заезд", prop.early_checkin_fee, "fee"))
    if late_checkout and prop.late_checkout_fee:
        q.lines.append(PriceLine("Поздний выезд", prop.late_checkout_fee, "fee"))
    q.total = max(0, sum(line.amount for line in q.lines))
    return q
