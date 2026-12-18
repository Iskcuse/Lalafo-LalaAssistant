"""Оплата брони. В прототипе провайдер — симуляция: деньги не двигаются.

Как это работает с настоящими деньгами (агентская модель, как у маркетплейсов вроде FunPay):
- гость платит через интернет-эквайринг / платёжный шлюз КР (Элкарт QR, MBank, Freedom Pay / PayBox)
  на номинальный (транзитный) счёт платформы — как оплату бронирования;
- «заморозка» (HELD) — состояние брони в базе и виртуальный баланс хозяина, а не банковская операция
  (см. bookings.payout); для броней до 7 дней — двухстадийная оплата: Auth (холд на карте) →
  Capture при заселении или Void при отмене;
- выплата хозяину за вычетом комиссии — через Payout API шлюза, когда гость подтвердил заселение или
  истёк таймер автоподтверждения; спор (FROZEN) останавливает выплату, возврат — Refund / Void;
- платформа — платёжный агент арендодателя по оферте: принимает оплату по его поручению за агентское
  вознаграждение, банковскую деятельность не ведёт и вклады не принимает.

Провайдер выбирается по способу оплаты через PROVIDERS; шлюз подключается своим классом с тем же
интерфейсом (create_request / charge, для реального шлюза — ещё capture / void / refund / payout).
Статус оплаты брони не зависит от статуса брони: UNPAID → PARTIALLY_PAID → PAID → REFUNDED.
Залог учитывается отдельно от выручки за аренду.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..db import tx
from ..models import Booking, Payment, User
from ..timeutil import fmt_money
from . import chat
from .bookings import BookingError
from .notify import notify


class SimulatedProvider:
    """Ничего не отправляет наружу. charge(success) возвращает результат, который выбрал пользователь."""
    name = "simulation"

    def create_request(self, payment: Payment) -> str:
        return f"SIM-{payment.id:06d}"

    def charge(self, payment: Payment, success: bool) -> bool:
        return success


PROVIDERS = {method: SimulatedProvider() for method in ("qr", "mbank", "odengi", "visa", "cash", "other")}


def paid_amount(booking: Booking, kind: str = "rental") -> int:
    return sum(p.amount for p in booking.payments if p.kind == kind and p.status == "succeeded")


def recalc_payment_status(booking: Booking) -> None:
    rental = paid_amount(booking, "rental")
    refunded = paid_amount(booking, "refund")
    if refunded and refunded >= rental:
        booking.payment_status = "REFUNDED"
    elif rental - refunded >= booking.total:
        booking.payment_status = "PAID"
    elif rental - refunded > 0:
        booking.payment_status = "PARTIALLY_PAID"
    else:
        booking.payment_status = "UNPAID"
    if booking.deposit:
        if paid_amount(booking, "deposit_return"):
            booking.deposit_status = "RETURNED"
        elif paid_amount(booking, "deposit"):
            booking.deposit_status = "HELD"
        else:
            booking.deposit_status = "DUE"


def summary(booking: Booking) -> dict:
    rental = paid_amount(booking, "rental") - paid_amount(booking, "refund")
    return {"total": booking.total, "paid": rental, "remaining": max(0, booking.total - rental),
            "deposit": booking.deposit, "deposit_status": booking.deposit_status,
            "payment_status": booking.payment_status}


def request_payment(db: Session, booking: Booking, host: User, method: str, include_deposit: bool) -> list[Payment]:
    """Хозяин отправляет в чат запрос на оплату: остаток аренды и, отдельно, залог."""
    if booking.status not in ("CONFIRMED", "CHECKED_IN"):
        raise BookingError(409, "Запросить оплату можно после подтверждения брони")
    if method not in PROVIDERS or method == "cash":
        raise BookingError(422, "Для запроса выберите QR, MBANK или О!Деньги")
    created = []
    waiting = {p.kind for p in booking.payments if p.status == "requested"}
    with tx(db):
        remaining = summary(booking)["remaining"]
        if remaining > 0 and "rental" not in waiting:
            created.append(Payment(booking_id=booking.id, kind="rental", method=method, amount=remaining,
                                   status="requested", created_by=host.id))
        if include_deposit and booking.deposit and booking.deposit_status == "DUE" and "deposit" not in waiting:
            created.append(Payment(booking_id=booking.id, kind="deposit", method=method, amount=booking.deposit,
                                   status="requested", created_by=host.id))
        if not created:
            raise BookingError(409, "Запрос уже ждёт оплаты гостя" if waiting else "Бронь уже оплачена")
        for p in created:
            booking.payments.append(p)
            db.flush()
            p.note = PROVIDERS[method].create_request(p)
            chat.payment_message(db, booking, p, host.id)
        amount = fmt_money(sum(p.amount for p in created))
        notify(db, booking.guest_id, "payment", f"Запрос на оплату брони {booking.code}: {amount}",
               f"#/booking/{booking.id}")
    return created


def pay(db: Session, booking: Booking, payment: Payment, guest: User, success: bool) -> Payment:
    if payment.booking_id != booking.id or payment.status != "requested":
        raise BookingError(409, "Этот запрос на оплату уже обработан")
    if booking.status not in ("CONFIRMED", "CHECKED_IN"):
        raise BookingError(409, "Бронь не активна, оплата невозможна")
    with tx(db):
        if PROVIDERS[payment.method].charge(payment, success):
            payment.status = "succeeded"
            text = f"Оплата {fmt_money(payment.amount)} прошла ({'залог' if payment.kind == 'deposit' else 'аренда'})"
        else:
            payment.status = "failed"
            text = f"Оплата {fmt_money(payment.amount)} не прошла. Попробуйте снова или выберите другой способ"
            booking.payments.append(Payment(booking_id=booking.id, kind=payment.kind, method=payment.method,
                                            amount=payment.amount, status="requested",
                                            created_by=payment.created_by, note="Повторный запрос"))
        recalc_payment_status(booking)
        chat.system_message(db, booking, text + ".")
        notify(db, booking.property.owner_id, "payment", f"{booking.code}: {text}", f"#/host/bookings/{booking.id}")
    return payment


def record_manual(db: Session, booking: Booking, host: User, kind: str, method: str, amount: int,
                  note: str) -> Payment:
    """Хозяин отмечает деньги, полученные вне платформы, и возврат залога."""
    if kind not in ("rental", "deposit", "deposit_return", "refund") or amount <= 0:
        raise BookingError(422, "Проверьте тип и сумму платежа")
    if kind == "deposit_return" and booking.deposit_status != "HELD":
        raise BookingError(409, "Залог ещё не получен")
    with tx(db):
        p = Payment(booking_id=booking.id, kind=kind, method=method, amount=amount, status="succeeded",
                    created_by=host.id, note=note or "Отмечено хозяином")
        booking.payments.append(p)
        db.flush()
        recalc_payment_status(booking)
    return p


def refund_on_cancel(db: Session, booking: Booking, penalty: int, actor: User) -> None:
    """При отмене возвращаем оплаченное сверх удержания. Вызывается внутри транзакции отмены."""
    for p in booking.payments:
        if p.status == "requested":
            p.status = "failed"
            p.note = "Отменено вместе с бронью"
    paid = paid_amount(booking, "rental") - paid_amount(booking, "refund")
    refund = max(0, paid - penalty)
    if refund:
        booking.payments.append(Payment(booking_id=booking.id, kind="refund", method="other", amount=refund,
                                        status="succeeded", created_by=actor.id, note="Возврат при отмене"))
    if booking.deposit_status == "HELD":
        booking.payments.append(Payment(booking_id=booking.id, kind="deposit_return", method="other",
                                        amount=booking.deposit, status="succeeded", created_by=actor.id,
                                        note="Возврат залога при отмене"))
    recalc_payment_status(booking)
