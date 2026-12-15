"""Лала — ИИ-администратор посуточной аренды. API.

Запуск: uvicorn app.main:app --reload
Документация: http://localhost:8000/docs

Публичные эндпоинты (гость): объявление, календарь без имён, цена, заявка на бронь, лист ожидания, чат.
Эндпоинты /host/* (хозяин): требуют заголовок X-Host-Token.
"""
from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import settings
from .db import connect, init_db
from .schemas import (
    Booking,
    CalendarDay,
    ChatRequest,
    ChatResponse,
    GuestBookingCreate,
    HostBooking,
    HostBookingCreate,
    Listing,
    Quote,
    StatusUpdate,
    WaitlistCreate,
)
from .security import limit_writes, require_host
from .services import assistant
from .services import bookings as svc

log = logging.getLogger("lala")
TZ = ZoneInfo(settings.timezone)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not settings.host_token:
        log.warning("HOST_TOKEN не задан: кабинет хозяина выключен")
    if "*" in settings.allowed_origins:
        log.warning("ALLOWED_ORIGINS='*': любой сайт может обращаться к API")
    conn = connect()
    try:
        init_db(conn, seed=settings.seed_demo)
    finally:
        conn.close()
    yield


app = FastAPI(title="Лала — ИИ-администратор посуточной аренды", version="1.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type", "X-Host-Token"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/host"):
        response.headers["Cache-Control"] = "no-store"
    return response


def get_conn() -> Iterator[sqlite3.Connection]:
    """Своё соединение на каждый запрос: соединение SQLite не делим между запросами."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def now_utc() -> datetime:
    return datetime.now(UTC)


def today() -> date:
    return datetime.now(TZ).date()


Conn = Annotated[sqlite3.Connection, Depends(get_conn)]
Now = Annotated[datetime, Depends(now_utc)]
Today = Annotated[date, Depends(today)]
Host = Depends(require_host)
Limited = Depends(limit_writes)


def check_window(check_in: date, check_out: date, today_: date) -> None:
    if check_in < today_:
        raise HTTPException(422, "Нельзя забронировать прошедшую дату")
    if check_out > today_ + timedelta(days=settings.booking_horizon_days):
        raise HTTPException(422, "Слишком далёкая дата")


@app.exception_handler(svc.NotFound)
async def _not_found(_: Request, exc: svc.NotFound) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(svc.DatesTaken)
async def _dates_taken(_: Request, exc: svc.DatesTaken) -> JSONResponse:
    # Гостю отдаём только даты конфликта, без имени и телефона другого гостя.
    c = exc.conflict
    return JSONResponse(status_code=409, content={
        "detail": "Эти даты уже заняты",
        "conflict": {"check_in": c.check_in.isoformat(), "check_out": c.check_out.isoformat()},
    })


@app.exception_handler(svc.HoldLimit)
async def _hold_limit(_: Request, exc: svc.HoldLimit) -> JSONResponse:
    return JSONResponse(status_code=429, content={"detail": str(exc)})


@app.exception_handler(svc.BadTransition)
async def _bad_transition(_: Request, exc: svc.BadTransition) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


# ---------- гость ----------

@app.get("/listings/{listing_id}", response_model=Listing)
def read_listing(listing_id: int, conn: Conn):
    return svc.get_listing(conn, listing_id)


@app.get("/listings/{listing_id}/calendar", response_model=list[CalendarDay])
def read_calendar(listing_id: int, conn: Conn, now: Now, today_: Today,
                  days: Annotated[int | None, Query(ge=1, le=120)] = None):
    """Цена и занятость по ночам, без имён гостей."""
    return svc.calendar(conn, listing_id, today_, days or settings.calendar_days, now)


@app.get("/listings/{listing_id}/quote", response_model=Quote)
def read_quote(listing_id: int, check_in: date, check_out: date, conn: Conn, now: Now):
    if check_out <= check_in or (check_out - check_in).days > settings.max_nights:
        raise HTTPException(422, "Неверный период")
    return svc.quote(conn, listing_id, check_in, check_out, now)


@app.post("/listings/{listing_id}/bookings", response_model=Booking, status_code=201, dependencies=[Limited])
def create_guest_booking(listing_id: int, body: GuestBookingCreate, conn: Conn, now: Now, today_: Today):
    """Заявка гостя. Держит даты, пока хозяин не подтвердит (HOLD_MINUTES)."""
    check_window(body.check_in, body.check_out, today_)
    return svc.create_guest_hold(conn, listing_id, body, now)


@app.post("/listings/{listing_id}/waitlist", status_code=201, dependencies=[Limited])
def join_waitlist(listing_id: int, body: WaitlistCreate, conn: Conn, today_: Today):
    svc.get_listing(conn, listing_id)
    check_window(body.check_in, body.check_out, today_)
    conn.execute(
        "INSERT INTO waitlist (listing_id, check_in, check_out, contact) VALUES (?, ?, ?, ?)",
        (listing_id, body.check_in.isoformat(), body.check_out.isoformat(), body.contact),
    )
    return {"ok": True}


@app.post("/listings/{listing_id}/chat", response_model=ChatResponse, dependencies=[Limited])
def chat(listing_id: int, body: ChatRequest, conn: Conn, now: Now, today_: Today):
    return assistant.reply(conn, listing_id, body, today_, now)


# ---------- хозяин ----------

@app.get("/host/listings/{listing_id}/calendar", response_model=list[CalendarDay], dependencies=[Host])
def host_calendar(listing_id: int, conn: Conn, now: Now, today_: Today,
                  days: Annotated[int | None, Query(ge=1, le=120)] = None):
    return svc.calendar(conn, listing_id, today_, days or settings.calendar_days, now, for_host=True)


@app.get("/host/listings/{listing_id}/bookings", response_model=list[HostBooking], dependencies=[Host])
def host_bookings(listing_id: int, conn: Conn, now: Now):
    return svc.list_bookings(conn, listing_id, now)


@app.post("/host/listings/{listing_id}/bookings", response_model=HostBooking, status_code=201,
          dependencies=[Host])
def host_create_booking(listing_id: int, body: HostBookingCreate, conn: Conn, now: Now, today_: Today):
    check_window(body.check_in, body.check_out, today_)
    return svc.create_host_booking(conn, listing_id, body, now)


@app.patch("/host/bookings/{booking_id}", response_model=HostBooking, dependencies=[Host])
def host_update_booking(booking_id: int, body: StatusUpdate, conn: Conn, now: Now):
    return svc.set_status(conn, booking_id, body.status, now)
