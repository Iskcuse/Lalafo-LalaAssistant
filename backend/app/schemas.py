"""Модели запросов и ответов API.

Входные модели запрещают лишние поля (extra="forbid"): гость не может
прислать, например, status="paid" или source="call".
"""
from __future__ import annotations

from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .config import settings

PHONE = r"^\+?[0-9][0-9 ()-]{6,18}[0-9]$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Source(str, Enum):
    lalafo = "lalafo"
    call = "call"
    whatsapp = "whatsapp"
    assistant = "assistant"


class Status(str, Enum):
    hold = "hold"                              # заявка гостя, ждёт хозяина
    pending_prepayment = "pending_prepayment"  # хозяин подтвердил, ждёт предоплаты
    prepaid = "prepaid"
    paid = "paid"
    cancelled = "cancelled"


class DateRange(Strict):
    check_in: date
    check_out: date

    @model_validator(mode="after")
    def _order(self) -> DateRange:
        if self.check_out <= self.check_in:
            raise ValueError("check_out должен быть позже check_in")
        if (self.check_out - self.check_in).days > settings.max_nights:
            raise ValueError(f"Не больше {settings.max_nights} ночей за одну бронь")
        return self


class Listing(BaseModel):
    id: int
    title: str
    city: str
    district: str
    description: str
    price_weekday: int
    price_weekend: int
    checkin_time: str
    checkout_time: str
    gives_receipt: bool
    calendar_updated_at: datetime | None = None


class CalendarDay(BaseModel):
    date: date
    price: int
    available: bool
    guest: str | None = None  # только в кабинете хозяина
    source: Source | None = None
    status: Status | None = None


class Quote(BaseModel):
    check_in: date
    check_out: date
    total: int
    available: bool


class GuestBookingCreate(DateRange):
    """Заявка гостя: статус и источник ставит сервер."""
    guest_name: str = Field(min_length=1, max_length=80)
    contact: str = Field(pattern=PHONE)
    via_assistant: bool = False


class HostBookingCreate(DateRange):
    """Бронь, которую хозяин вносит сам: со звонка, из WhatsApp и т.п."""
    guest_name: str = Field(min_length=1, max_length=80)
    contact: str | None = Field(default=None, pattern=PHONE)
    source: Source = Source.call
    status: Status = Status.prepaid


class Booking(BaseModel):
    id: int
    listing_id: int
    check_in: date
    check_out: date
    guest_name: str
    source: Source
    status: Status
    total: int
    hold_expires_at: datetime | None = None


class HostBooking(Booking):
    contact: str | None = None


class StatusUpdate(Strict):
    status: Status


class WaitlistCreate(DateRange):
    contact: str = Field(pattern=PHONE)


class ChatRequest(Strict):
    message: str = Field(min_length=1, max_length=500)
    # Последние даты, которые предложила Лала: чат без состояния на сервере.
    pending: DateRange | None = None


class ChatResponse(BaseModel):
    reply: str
    intent: str
    offer: Quote | None = None
    parsed_by: str  # "rules" или "llm"
