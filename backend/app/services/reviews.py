"""Отзывы: только после завершённого проживания, один на бронь. Хозяин отвечает, но не
меняет оценку и не удаляет отзыв; пожаловаться можно на неуместный отзыв."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import tx
from ..models import Booking, Review, ReviewReaction, User
from .bookings import BookingError
from .notify import notify


def create(db: Session, booking: Booking, guest: User, rating: int, text: str) -> Review:
    if booking.guest_id != guest.id:
        raise BookingError(404, "Бронь не найдена")
    if booking.status != "COMPLETED":
        raise BookingError(409, "Оставить отзыв можно после завершения проживания")
    if not 1 <= rating <= 5:
        raise BookingError(422, "Оценка — от 1 до 5")
    try:
        with tx(db):
            review = Review(booking_id=booking.id, property_id=booking.property_id, author_id=guest.id,
                            rating=rating, text=text.strip())
            db.add(review)
            db.flush()
            notify(db, booking.property.owner_id, "review", f"Новый отзыв о «{booking.property.name}»: {rating}★",
                   "#/host/properties")
    except IntegrityError as e:
        raise BookingError(409, "Отзыв об этом проживании уже есть") from e
    return review


def stats(db: Session, property_id: int) -> tuple[float | None, int]:
    avg, count = db.execute(select(func.avg(Review.rating), func.count(Review.id))
                            .where(Review.property_id == property_id)).one()
    return (round(float(avg), 1) if avg is not None else None), count


def helpful(db: Session, review: Review, user: User) -> int:
    with tx(db):
        found = db.scalar(select(ReviewReaction).where(ReviewReaction.review_id == review.id,
                                                       ReviewReaction.user_id == user.id))
        if found:
            db.delete(found)
        else:
            db.add(ReviewReaction(review_id=review.id, user_id=user.id))
    return db.scalar(select(func.count()).where(ReviewReaction.review_id == review.id))
