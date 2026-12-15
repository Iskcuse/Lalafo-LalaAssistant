"""SQLite: подключение, схема и демо-данные."""
from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
    id                   INTEGER PRIMARY KEY,
    title                TEXT    NOT NULL,
    city                 TEXT    NOT NULL,
    district             TEXT    NOT NULL,
    description          TEXT    NOT NULL DEFAULT '',
    price_weekday        INTEGER NOT NULL CHECK (price_weekday > 0),
    price_weekend        INTEGER NOT NULL CHECK (price_weekend > 0),
    checkin_time         TEXT    NOT NULL DEFAULT '14:00',
    checkout_time        TEXT    NOT NULL DEFAULT '12:00',
    gives_receipt        INTEGER NOT NULL DEFAULT 0,
    calendar_updated_at  TEXT
);

CREATE TABLE IF NOT EXISTS bookings (
    id               INTEGER PRIMARY KEY,
    listing_id       INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
    check_in         TEXT    NOT NULL,
    check_out        TEXT    NOT NULL,
    guest_name       TEXT    NOT NULL,
    contact          TEXT,
    source           TEXT    NOT NULL CHECK (source IN ('lalafo','call','whatsapp','assistant')),
    status           TEXT    NOT NULL CHECK (status IN ('hold','pending_prepayment','prepaid','paid','cancelled')),
    hold_expires_at  TEXT,
    created_at       TEXT    NOT NULL DEFAULT (datetime('now')),
    CHECK (check_out > check_in),
    CHECK (status != 'hold' OR hold_expires_at IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS ix_bookings_listing_dates ON bookings(listing_id, check_in, check_out);

CREATE TABLE IF NOT EXISTS waitlist (
    id          INTEGER PRIMARY KEY,
    listing_id  INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
    check_in    TEXT    NOT NULL,
    check_out   TEXT    NOT NULL,
    contact     TEXT    NOT NULL,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);
"""


def connect(path: str | None = None) -> sqlite3.Connection:
    # check_same_thread=False: FastAPI создаёт зависимость и вызывает обработчик в разных
    # потоках пула. Соединение при этом не общее — на каждый запрос своё (см. main.get_conn).
    conn = sqlite3.connect(path or settings.db_path, isolation_level=None, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """BEGIN IMMEDIATE берёт блокировку записи сразу, поэтому проверка
    пересечения и вставка брони идут атомарно даже при параллельных запросах."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except Exception:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def init_db(conn: sqlite3.Connection, seed: bool = True, today: date | None = None) -> None:
    conn.executescript(SCHEMA)
    if seed and conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0:
        seed_demo(conn, today or datetime.now(ZoneInfo(settings.timezone)).date())


def seed_demo(conn: sqlite3.Connection, today: date) -> None:
    """Выдуманные демо-данные: одна квартира и несколько броней от сегодняшней даты."""
    conn.execute(
        """INSERT INTO listings (id, title, city, district, description, price_weekday,
               price_weekend, checkin_time, checkout_time, gives_receipt, calendar_updated_at)
           VALUES (1, '1-комн. квартира у ЦУМа, для командировок', 'Бишкек', 'Центр',
               'Wi-Fi, рабочий стол, стиральная машина', 2500, 3000, '14:00', '12:00', 1, datetime('now'))"""
    )
    demo = [
        (2, 2, "Азамат", "call", "paid"),
        (9, 3, "Елена", "lalafo", "paid"),
        (16, 1, "Тимур", "whatsapp", "prepaid"),
        (23, 4, "Марат, 2 чел.", "lalafo", "pending_prepayment"),
    ]
    for offset, nights, name, source, status in demo:
        ci = today + timedelta(days=offset)
        conn.execute(
            """INSERT INTO bookings (listing_id, check_in, check_out, guest_name, source, status)
               VALUES (1, ?, ?, ?, ?, ?)""",
            (ci.isoformat(), (ci + timedelta(days=nights)).isoformat(), name, source, status),
        )
