"""Модели данных.

Деньги — целые сомы (Integer), без float. Время — UTC без tzinfo, показывается по Бишкеку.
Property — физический объект с одним календарём; Listing — объявление на lalafo. У одного
объекта может быть несколько объявлений (например, «посуточно» и «почасово»), и все они
делят одну доступность.
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base
from .timeutil import utcnow


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


# ---------- пользователи ----------

class User(TimestampMixin, Base):
    """Один аккаунт может быть и гостем, и хозяином. Профиль (имя, телефон) — здесь же."""
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(120), nullable=False)
    # Автоответы бота вне рабочих часов хозяина.
    work_from: Mapped[str] = mapped_column(String(5), default="09:00", nullable=False)
    work_to: Mapped[str] = mapped_column(String(5), default="22:00", nullable=False)
    # Можно ли использовать вопросы этого человека к Lala AI для обучения (без имени, только текст).
    ai_training: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class AuthSession(TimestampMixin, Base):
    __tablename__ = "auth_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


# ---------- объекты и объявления ----------

class Property(TimestampMixin, Base):
    __tablename__ = "properties"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), default="apartment", nullable=False)  # apartment/studio/house
    city: Mapped[str] = mapped_column(String(60), nullable=False)
    district: Mapped[str] = mapped_column(String(60), nullable=False)
    address: Mapped[str] = mapped_column(String(160), nullable=False)
    lat: Mapped[str | None] = mapped_column(String(20))
    lng: Mapped[str | None] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    rooms: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    area_m2: Mapped[int | None] = mapped_column(Integer)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    amenities: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    rules: Mapped[str] = mapped_column(Text, default="", nullable=False)
    checkin_instructions: Mapped[str] = mapped_column(Text, default="", nullable=False)
    photos: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    booking_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    instant_booking: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    checkin_time: Mapped[str] = mapped_column(String(5), default="14:00", nullable=False)
    checkout_time: Mapped[str] = mapped_column(String(5), default="12:00", nullable=False)
    cleaning_minutes: Mapped[int] = mapped_column(Integer, default=120, nullable=False)
    cancellation_policy: Mapped[str] = mapped_column(String(20), default="flexible", nullable=False)
    closed_until: Mapped[date | None] = mapped_column(Date)  # временно закрыт

    # Цены в сомах. 0 — формат не сдаётся.
    price_hourly: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    min_hours: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    price_day: Mapped[int] = mapped_column(Integer, default=0, nullable=False)        # днём 10:00–20:00
    price_overnight: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # ночь 22:00–10:00
    price_daily: Mapped[int] = mapped_column(Integer, nullable=False)                 # сутки
    price_weekend: Mapped[int] = mapped_column(Integer, default=0, nullable=False)    # ночь пт и сб
    included_guests: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    extra_guest_fee: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # за ночь
    cleaning_fee: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    deposit: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    weekly_discount_pct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)    # от 7 ночей
    longstay_discount_pct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # от 28 ночей
    lastminute_discount_pct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # заезд в ближайшие 2 дня
    early_checkin_fee: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    late_checkout_fee: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    owner: Mapped[User] = relationship()
    listings: Mapped[list[Listing]] = relationship(back_populates="property", cascade="all, delete-orphan")
    price_rules: Mapped[list[PriceRule]] = relationship(back_populates="property", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("capacity > 0", name="ck_property_capacity"),
        CheckConstraint("price_daily > 0", name="ck_property_price_daily"),
        CheckConstraint("cleaning_minutes >= 0", name="ck_property_cleaning"),
    )


class Listing(TimestampMixin, Base):
    """Объявление lalafo. Форматы аренды — подмножество hourly/day/overnight/daily."""
    __tablename__ = "listings"
    id: Mapped[int] = mapped_column(primary_key=True)
    property_id: Mapped[int] = mapped_column(ForeignKey("properties.id", ondelete="CASCADE"), nullable=False,
                                             index=True)
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    formats: Mapped[list] = mapped_column(JSON, default=lambda: ["daily"], nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    property: Mapped[Property] = relationship(back_populates="listings")


class PriceRule(TimestampMixin, Base):
    """Цена суток на период. Приоритет: date → holiday → season → выходные → базовая."""
    __tablename__ = "price_rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    property_id: Mapped[int] = mapped_column(ForeignKey("properties.id", ondelete="CASCADE"), nullable=False,
                                             index=True)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)  # date / holiday / season
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)  # включительно
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    property: Mapped[Property] = relationship(back_populates="price_rules")
    __table_args__ = (
        CheckConstraint("kind IN ('date','holiday','season')", name="ck_price_rule_kind"),
        CheckConstraint("end_date >= start_date", name="ck_price_rule_range"),
        CheckConstraint("price > 0", name="ck_price_rule_price"),
    )


class AvailabilityBlock(TimestampMixin, Base):
    """Хозяин закрыл даты вручную (ремонт, личное использование)."""
    __tablename__ = "availability_blocks"
    id: Mapped[int] = mapped_column(primary_key=True)
    property_id: Mapped[int] = mapped_column(ForeignKey("properties.id", ondelete="CASCADE"), nullable=False)
    start_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    reason: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    __table_args__ = (
        CheckConstraint("end_at > start_at", name="ck_block_range"),
        Index("ix_blocks_property_time", "property_id", "start_at", "end_at"),
    )


# ---------- брони ----------

BOOKING_STATUSES = ("DRAFT", "PENDING", "CONFIRMED", "CHECKED_IN", "COMPLETED", "REJECTED", "EXPIRED",
                    "CANCELLED", "NO_SHOW")
PAYMENT_STATUSES = ("UNPAID", "PARTIALLY_PAID", "PAID", "REFUNDED")
DEPOSIT_STATUSES = ("NONE", "DUE", "HELD", "RETURNED")
SOURCES = ("lalafo", "phone", "whatsapp", "other", "walk_in")
FORMATS = ("hourly", "day", "overnight", "daily")


class Booking(TimestampMixin, Base):
    __tablename__ = "bookings"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(12), unique=True, nullable=False)
    property_id: Mapped[int] = mapped_column(ForeignKey("properties.id"), nullable=False)
    listing_id: Mapped[int | None] = mapped_column(ForeignKey("listings.id"))
    guest_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)  # пусто у ручных броней
    format: Mapped[str] = mapped_column(String(10), nullable=False)
    start_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    guests: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    guest_name: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    guest_phone: Mapped[str] = mapped_column(String(20), default="", nullable=False)
    comment: Mapped[str] = mapped_column(Text, default="", nullable=False)
    arrival_time: Mapped[str | None] = mapped_column(String(5))
    early_checkin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    late_checkout: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    internal_note: Mapped[str] = mapped_column(Text, default="", nullable=False)  # видит только хозяин
    cleaned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # хозяин отметил «объект готов»

    status: Mapped[str] = mapped_column(String(12), nullable=False)
    payment_status: Mapped[str] = mapped_column(String(16), default="UNPAID", nullable=False)
    deposit_status: Mapped[str] = mapped_column(String(10), default="NONE", nullable=False)
    source: Mapped[str] = mapped_column(String(10), default="lalafo", nullable=False)
    total: Mapped[int] = mapped_column(Integer, nullable=False)    # аренда и сборы, без залога
    deposit: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)  # для PENDING
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    request_key: Mapped[str | None] = mapped_column(String(64), unique=True)  # защита от двойной отправки
    cancelled_by: Mapped[str] = mapped_column(String(5), default="", nullable=False)  # guest / host
    dispute: Mapped[str] = mapped_column(Text, default="", nullable=False)  # спор гостя (например, «не приехал»)
    dispute_at: Mapped[datetime | None] = mapped_column(DateTime)
    payout_released_at: Mapped[datetime | None] = mapped_column(DateTime)  # гость подтвердил: всё в порядке
    # Решение спора поддержкой lalafo: "host" — выплата хозяину, "guest" — возврат гостю, "" — ещё не решён.
    dispute_result: Mapped[str] = mapped_column(String(8), default="", server_default="", nullable=False)
    dispute_resolved_at: Mapped[datetime | None] = mapped_column(DateTime)

    property: Mapped[Property] = relationship()
    listing: Mapped[Listing | None] = relationship()
    guest: Mapped[User | None] = relationship()
    items: Mapped[list[BookingPriceItem]] = relationship(cascade="all, delete-orphan", order_by="BookingPriceItem.id")
    history: Mapped[list[BookingStatusHistory]] = relationship(cascade="all, delete-orphan",
                                                               order_by="BookingStatusHistory.id")
    payments: Mapped[list[Payment]] = relationship(cascade="all, delete-orphan", order_by="Payment.id")

    __table_args__ = (
        CheckConstraint("end_at > start_at", name="ck_booking_range"),
        CheckConstraint("guests > 0", name="ck_booking_guests"),
        CheckConstraint("total >= 0 AND deposit >= 0", name="ck_booking_money"),
        CheckConstraint(f"status IN {BOOKING_STATUSES}", name="ck_booking_status"),
        CheckConstraint(f"payment_status IN {PAYMENT_STATUSES}", name="ck_booking_payment_status"),
        CheckConstraint(f"deposit_status IN {DEPOSIT_STATUSES}", name="ck_booking_deposit_status"),
        CheckConstraint(f"source IN {SOURCES}", name="ck_booking_source"),
        CheckConstraint(f"format IN {FORMATS}", name="ck_booking_format"),
        Index("ix_bookings_property_time", "property_id", "start_at", "end_at"),
    )


class BookingPriceItem(Base):
    """Строки расчёта, зафиксированные в момент брони. Новые цены их не меняют."""
    __tablename__ = "booking_price_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False, index=True)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)  # скидки отрицательные
    kind: Mapped[str] = mapped_column(String(12), nullable=False)  # night/hours/fee/discount/guests


class BookingStatusHistory(Base):
    __tablename__ = "booking_status_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False, index=True)
    from_status: Mapped[str | None] = mapped_column(String(12))
    to_status: Mapped[str] = mapped_column(String(12), nullable=False)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class BookingModification(TimestampMixin, Base):
    """Запрос на изменение: гость просит другие даты или продление, хозяин предлагает альтернативу.
    Применяется только после согласия второй стороны."""
    __tablename__ = "booking_modifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # change_dates/extend/alternative
    proposed_by: Mapped[str] = mapped_column(String(6), nullable=False)  # guest/host
    new_property_id: Mapped[int] = mapped_column(ForeignKey("properties.id"), nullable=False)
    new_start_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    new_end_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    new_total: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(10), default="pending", nullable=False)
    note: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    __table_args__ = (
        CheckConstraint("kind IN ('change_dates','extend','alternative')", name="ck_mod_kind"),
        CheckConstraint("status IN ('pending','accepted','declined','cancelled')", name="ck_mod_status"),
    )


class Payment(TimestampMixin, Base):
    """Платёж-симуляция. kind: rental (аренда), deposit (залог), refund, deposit_return.
    Провайдеры (QR, MBANK, О!Деньги) не подключены: всё проходит через services.payments."""
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    method: Mapped[str] = mapped_column(String(10), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False)  # requested/succeeded/failed
    note: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_payment_amount"),
        CheckConstraint("kind IN ('rental','deposit','refund','deposit_return')", name="ck_payment_kind"),
        CheckConstraint("method IN ('qr','mbank','odengi','visa','cash','other')", name="ck_payment_method"),
        CheckConstraint("status IN ('requested','succeeded','failed')", name="ck_payment_status"),
    )


# ---------- чат ----------

class Conversation(TimestampMixin, Base):
    """Чат гостя с хозяином по объекту. Пока bot_enabled, на типовые вопросы отвечает бот."""
    __tablename__ = "conversations"
    id: Mapped[int] = mapped_column(primary_key=True)
    property_id: Mapped[int] = mapped_column(ForeignKey("properties.id"), nullable=False)
    listing_id: Mapped[int | None] = mapped_column(ForeignKey("listings.id"))
    guest_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    host_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    bot_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    host_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    property: Mapped[Property] = relationship()
    __table_args__ = (UniqueConstraint("property_id", "guest_id", name="uq_conversation_property_guest"),)


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False,
                                                 index=True)
    sender_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))  # пусто — бот или система
    kind: Mapped[str] = mapped_column(String(10), nullable=False)  # text/bot/system/booking/payment
    text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    booking_id: Mapped[int | None] = mapped_column(ForeignKey("bookings.id", ondelete="SET NULL"))
    payment_id: Mapped[int | None] = mapped_column(ForeignKey("payments.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class QuickReplyTemplate(TimestampMixin, Base):
    __tablename__ = "quick_reply_templates"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(60), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)


# ---------- отзывы, избранное, уведомления ----------

class Review(TimestampMixin, Base):
    """Отзыв только после завершённого проживания, один на бронь. Хозяин может ответить,
    но не может менять оценку или удалить отзыв."""
    __tablename__ = "reviews"
    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id"), unique=True, nullable=False)
    property_id: Mapped[int] = mapped_column(ForeignKey("properties.id"), nullable=False, index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    owner_reply: Mapped[str] = mapped_column(Text, default="", nullable=False)
    reported: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    author: Mapped[User] = relationship()
    __table_args__ = (CheckConstraint("rating BETWEEN 1 AND 5", name="ck_review_rating"),)


class ReviewReaction(Base):
    __tablename__ = "review_reactions"
    id: Mapped[int] = mapped_column(primary_key=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("reviews.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    __table_args__ = (UniqueConstraint("review_id", "user_id", name="uq_review_reaction"),)


class Favorite(TimestampMixin, Base):
    __tablename__ = "favorites"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), nullable=False)
    __table_args__ = (UniqueConstraint("user_id", "listing_id", name="uq_favorite"),)


class Notification(TimestampMixin, Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    text: Mapped[str] = mapped_column(String(240), nullable=False)
    link: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class AssistantMessage(TimestampMixin, Base):
    """Лента помощника Lala AI: вопросы пользователя, ответы и события («даты освободились»)."""
    __tablename__ = "assistant_messages"
    __table_args__ = (CheckConstraint("role IN ('user','assistant','event')", name="ck_assistant_role"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(10), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    links: Mapped[list] = mapped_column(JSON, default=list, nullable=False)  # [{"label": ..., "href": ...}]
    meta: Mapped[dict | None] = mapped_column(JSON)  # как модель поняла вопрос: намерение и уверенность
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class DateWatch(TimestampMixin, Base):
    """Даты, за которыми следит помощник: свои (попросил гость) и «смотрел» (гость считал цену)."""
    __tablename__ = "date_watches"
    __table_args__ = (CheckConstraint("state IN ('free','busy')", name="ck_watch_state"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), nullable=False)
    property_id: Mapped[int] = mapped_column(ForeignKey("properties.id", ondelete="CASCADE"), nullable=False,
                                             index=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    nights: Mapped[int] = mapped_column(Integer, nullable=False)
    guests: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    auto: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # True — гость только смотрел
    state: Mapped[str] = mapped_column(String(5), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class LearnedPhrase(TimestampMixin, Base):
    """Фраза, которую команда разметила в пульте: модель дообучается на ней сразу, без деплоя.

    Сброс демо эти фразы не стирает — это знания модели, а не данные посетителей.
    """
    __tablename__ = "learned_phrases"
    id: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str] = mapped_column(String(600), nullable=False)
    intent: Mapped[str] = mapped_column(String(40), nullable=False)


class AiQuestion(TimestampMixin, Base):
    """Вопрос к Lala AI для обучения: только текст, без пользователя; переживает сброс демо.

    Сохраняется, только если человек не выключил «Помогать обучать Lala AI» в настройках помощника.
    """
    __tablename__ = "ai_questions"
    id: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str] = mapped_column(String(600), nullable=False)
    guess: Mapped[str] = mapped_column(String(60), default="", nullable=False)
    intent: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    unknown: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
