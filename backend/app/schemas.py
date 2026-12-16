"""Входные данные API. Лишние поля запрещены: клиент не может прислать статус, цену брони
или чужой id владельца."""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, EmailStr, Field

PHONE = r"^\+996 ?\(?\d{3}\)? ?\d{3}[ -]?\d{3}$"
HHMM = r"^([01]\d|2[0-3]):[0-5]\d$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Register(Strict):
    name: str = Field(min_length=2, max_length=80)
    email: EmailStr
    phone: str = Field(pattern=PHONE)
    password: str = Field(min_length=8, max_length=72)


class Login(Strict):
    email: EmailStr
    password: str = Field(min_length=1, max_length=72)


class ProfileUpdate(Strict):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    phone: str | None = Field(default=None, pattern=PHONE)
    work_from: str | None = Field(default=None, pattern=HHMM)
    work_to: str | None = Field(default=None, pattern=HHMM)


class Stay(Strict):
    """Что гость выбрал: формат, день и длительность. Время посуточно задаёт хозяин."""
    format: str = Field(pattern=r"^(hourly|day|overnight|daily)$")
    date: date
    nights: int = Field(default=1, ge=1, le=60)
    start_time: str | None = Field(default=None, pattern=HHMM)
    hours: int | None = Field(default=None, ge=1, le=12)
    guests: int = Field(default=1, ge=1, le=30)
    early_checkin: bool = False
    late_checkout: bool = False


class BookingCreate(Stay):
    name: str = Field(min_length=2, max_length=80)
    phone: str = Field(pattern=PHONE)
    comment: str = Field(default="", max_length=500)
    arrival_time: str | None = Field(default=None, pattern=HHMM)
    expected_total: int | None = Field(default=None, ge=0)  # сверяем с ценой сервера, не используем как цену
    request_key: str | None = Field(default=None, min_length=8, max_length=64)


class Cancel(Strict):
    reason: str = Field(default="", max_length=200)


class Dispute(Strict):
    text: str = Field(min_length=5, max_length=500)


class ChangeRequest(Strict):
    kind: str = Field(pattern=r"^(change_dates|extend)$")
    date: date
    nights: int = Field(ge=1, le=60)
    note: str = Field(default="", max_length=200)


class Alternative(Strict):
    property_id: int
    date: date
    nights: int = Field(default=1, ge=1, le=60)
    start_time: str | None = Field(default=None, pattern=HHMM)
    hours: int | None = Field(default=None, ge=1, le=12)
    note: str = Field(default="", max_length=200)


class Answer(Strict):
    accept: bool


class Pay(Strict):
    success: bool = True


class PaymentRequest(Strict):
    method: str = Field(pattern=r"^(qr|mbank|odengi|visa)$")
    include_deposit: bool = True


class ManualPayment(Strict):
    kind: str = Field(pattern=r"^(rental|deposit|deposit_return|refund)$")
    method: str = Field(default="cash", pattern=r"^(qr|mbank|odengi|visa|cash|other)$")
    amount: int = Field(gt=0, le=10_000_000)
    note: str = Field(default="", max_length=160)


class ReviewCreate(Strict):
    rating: int = Field(ge=1, le=5)
    text: str = Field(default="", max_length=2000)


class ReviewReply(Strict):
    text: str = Field(min_length=1, max_length=1000)


class MessageCreate(Strict):
    text: str = Field(min_length=1, max_length=1000)


class ConversationUpdate(Strict):
    bot_enabled: bool


class Template(Strict):
    title: str = Field(min_length=1, max_length=60)
    body: str = Field(min_length=1, max_length=1000)


class ManualBooking(Strict):
    property_id: int
    format: str = Field(default="daily", pattern=r"^(hourly|day|overnight|daily)$")
    start_date: date
    start_time: str = Field(pattern=HHMM)
    end_date: date
    end_time: str = Field(pattern=HHMM)
    total: int = Field(ge=0, le=10_000_000)
    guest_name: str = Field(default="", max_length=80)
    guest_phone: str = Field(default="", max_length=20)
    guests: int = Field(default=1, ge=1, le=30)
    source: str = Field(default="phone", pattern=r"^(lalafo|phone|whatsapp|other|walk_in)$")
    payment_status: str = Field(default="UNPAID", pattern=r"^(UNPAID|PARTIALLY_PAID|PAID)$")
    note: str = Field(default="", max_length=500)


class Block(Strict):
    property_id: int
    start_date: date
    end_date: date  # включительно: закрываются ночи с start_date по end_date
    reason: str = Field(default="", max_length=120)


class BulkPrice(Strict):
    start_date: date
    end_date: date
    price: int = Field(gt=0, le=1_000_000)
    kind: str = Field(default="date", pattern=r"^(date|holiday|season)$")
    label: str = Field(default="", max_length=80)


class WeekendPrice(Strict):
    price_weekend: int = Field(ge=0, le=1_000_000)


class PropertyCreate(Strict):
    """Новое объявление посуточно: только то, без чего гость не забронирует."""
    name: str = Field(min_length=3, max_length=120)
    kind: str = Field(pattern=r"^(apartment|studio|house)$")
    city: str = Field(pattern=r"^(Бишкек|Ош|Чолпон-Ата|Каракол)$")
    district: str = Field(min_length=2, max_length=60)
    address: str = Field(min_length=3, max_length=160)
    rooms: int = Field(ge=1, le=10)
    capacity: int = Field(ge=1, le=20)
    price_daily: int = Field(ge=300, le=200_000)
    price_weekend: int = Field(default=0, ge=0, le=200_000)
    deposit: int = Field(default=0, ge=0, le=100_000)
    description: str = Field(default="", max_length=2000)
    rules: str = Field(default="", max_length=1000)
    checkin_time: str = Field(default="14:00", pattern=HHMM)
    checkout_time: str = Field(default="12:00", pattern=HHMM)


class PropertyUpdate(Strict):
    name: str | None = Field(default=None, min_length=3, max_length=120)
    description: str | None = Field(default=None, max_length=4000)
    rules: str | None = Field(default=None, max_length=2000)
    checkin_instructions: str | None = Field(default=None, max_length=2000)
    capacity: int | None = Field(default=None, ge=1, le=30)
    booking_enabled: bool | None = None
    instant_booking: bool | None = None
    checkin_time: str | None = Field(default=None, pattern=HHMM)
    checkout_time: str | None = Field(default=None, pattern=HHMM)
    cleaning_minutes: int | None = Field(default=None, ge=0, le=720)
    cancellation_policy: str | None = Field(default=None, pattern=r"^(flexible|moderate|strict)$")
    closed_until: date | None = None
    price_hourly: int | None = Field(default=None, ge=0, le=1_000_000)
    min_hours: int | None = Field(default=None, ge=1, le=12)
    price_day: int | None = Field(default=None, ge=0, le=1_000_000)
    price_overnight: int | None = Field(default=None, ge=0, le=1_000_000)
    price_daily: int | None = Field(default=None, gt=0, le=1_000_000)
    price_weekend: int | None = Field(default=None, ge=0, le=1_000_000)
    included_guests: int | None = Field(default=None, ge=1, le=30)
    extra_guest_fee: int | None = Field(default=None, ge=0, le=1_000_000)
    cleaning_fee: int | None = Field(default=None, ge=0, le=1_000_000)
    deposit: int | None = Field(default=None, ge=0, le=1_000_000)
    weekly_discount_pct: int | None = Field(default=None, ge=0, le=90)
    longstay_discount_pct: int | None = Field(default=None, ge=0, le=90)
    lastminute_discount_pct: int | None = Field(default=None, ge=0, le=90)
    early_checkin_fee: int | None = Field(default=None, ge=0, le=1_000_000)
    late_checkout_fee: int | None = Field(default=None, ge=0, le=1_000_000)


class Note(Strict):
    text: str = Field(default="", max_length=1000)
