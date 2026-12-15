"""Цены: ночь с пятницы и субботы считается по тарифу выходного дня."""
from __future__ import annotations

from datetime import date, timedelta

from ..schemas import Listing

WEEKEND_NIGHTS = {4, 5}  # date.weekday(): пятница = 4, суббота = 5


def night_price(listing: Listing, night: date) -> int:
    return listing.price_weekend if night.weekday() in WEEKEND_NIGHTS else listing.price_weekday


def total_price(listing: Listing, check_in: date, check_out: date) -> int:
    nights = (check_out - check_in).days
    return sum(night_price(listing, check_in + timedelta(days=i)) for i in range(nights))
