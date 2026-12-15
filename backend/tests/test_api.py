from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import main
from app.db import connect, init_db
from app.security import RateLimiter, write_limiter
from app.services.date_parser import detect_intent, parse_dates
from app.services.pricing import total_price

TODAY = date(2026, 12, 14)  # понедельник
NOW = datetime(2026, 12, 14, 6, 0, tzinfo=UTC)
HOST = {"X-Host-Token": "test-host-token"}
PHONE = "+996 555 123 456"


class Clock:
    def __init__(self):
        self.now = NOW


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def client(tmp_path, clock):
    path = str(tmp_path / "test.db")
    init_conn = connect(path)
    init_db(init_conn, seed=True, today=TODAY)
    init_conn.close()

    def test_conn():
        conn = connect(path)
        try:
            yield conn
        finally:
            conn.close()

    main.app.dependency_overrides[main.get_conn] = test_conn
    main.app.dependency_overrides[main.today] = lambda: TODAY
    main.app.dependency_overrides[main.now_utc] = lambda: clock.now
    write_limiter.reset()
    with TestClient(main.app) as c:
        c.db_path = path
        yield c
    main.app.dependency_overrides.clear()


def d(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


def guest(ci: int, co: int, contact: str = PHONE, **extra) -> dict:
    return {"check_in": d(ci), "check_out": d(co), "guest_name": "Айжан", "contact": contact, **extra}


# --- разбор дат ------------------------------------------------------------

@pytest.mark.parametrize("text, check_in, nights", [
    ("свободно с 20 по 22?", date(2026, 12, 20), 2),
    ("20-22 декабря", date(2026, 12, 20), 2),
    ("с 30 по 2", date(2026, 12, 30), 3),
    ("20.01-25.01", date(2027, 1, 20), 5),
    ("с 25 на 3 ночи", date(2026, 12, 25), 3),
    ("на выходные", date(2026, 12, 18), 2),
    ("завтра на неделю", date(2026, 12, 15), 7),
])
def test_parse_dates(text, check_in, nights):
    p = parse_dates(text, TODAY)
    assert (p.check_in, p.nights) == (check_in, nights)


def test_parse_dates_nothing():
    assert not parse_dates("здравствуйте", TODAY).found


@pytest.mark.parametrize("text, intent", [
    ("бронирую", "book"), ("где находится?", "where"), ("во сколько заезд", "times"),
    ("нужен чек для отчёта", "receipt"), ("будет скидка?", "discount"), ("свободно?", "availability"),
])
def test_intent(text, intent):
    assert detect_intent(text) == intent


def test_weekend_nights_cost_more(client):
    conn = connect(client.db_path)
    listing = main.svc.get_listing(conn, 1)
    conn.close()
    assert total_price(listing, date(2026, 12, 17), date(2026, 12, 20)) == 2500 + 3000 + 3000


# --- доступ и приватность --------------------------------------------------

def test_public_calendar_hides_guests(client):
    days = client.get("/listings/1/calendar").json()
    assert len(days) == 35 and days[2]["available"] is False
    assert all(day["guest"] is None and day["source"] is None for day in days)


@pytest.mark.parametrize("method, path, body", [
    ("get", "/host/listings/1/calendar", None),
    ("get", "/host/listings/1/bookings", None),
    ("post", "/host/listings/1/bookings", {"check_in": d(30), "check_out": d(31), "guest_name": "X"}),
    ("patch", "/host/bookings/1", {"status": "cancelled"}),
])
def test_host_endpoints_need_token(client, method, path, body):
    kwargs = {"json": body} if body else {}
    assert getattr(client, method)(path, **kwargs).status_code == 401
    assert getattr(client, method)(path, headers={"X-Host-Token": "wrong"}, **kwargs).status_code == 401


def test_host_sees_guests_and_contacts(client):
    client.post("/listings/1/bookings", json=guest(30, 32))
    host = client.get("/host/listings/1/calendar", headers=HOST).json()
    assert host[2]["guest"] == "Азамат" and host[2]["source"] == "call"
    bookings = client.get("/host/listings/1/bookings", headers=HOST).json()
    assert any(b["contact"] == PHONE for b in bookings)


def test_guest_cannot_set_status_or_source(client):
    r = client.post("/listings/1/bookings", json=guest(30, 32, status="paid"))
    assert r.status_code == 422
    r = client.post("/listings/1/bookings", json=guest(30, 32, source="call"))
    assert r.status_code == 422


def test_conflict_does_not_leak_other_guest(client):
    r = client.post("/listings/1/bookings", json=guest(2, 3))
    assert r.status_code == 409
    assert "Азамат" not in r.text and set(r.json()["conflict"]) == {"check_in", "check_out"}


# --- заявки гостя (hold) ---------------------------------------------------

def test_guest_booking_is_hold_and_blocks_dates(client):
    r = client.post("/listings/1/bookings", json=guest(30, 32))
    assert r.status_code == 201
    b = r.json()
    assert b["status"] == "hold" and b["source"] == "lalafo" and b["hold_expires_at"]
    assert "contact" not in b
    r2 = client.post("/listings/1/bookings", json=guest(31, 33, contact="+996 700 000 001"))
    assert r2.status_code == 409


def test_one_active_hold_per_contact(client):
    assert client.post("/listings/1/bookings", json=guest(30, 31)).status_code == 201
    assert client.post("/listings/1/bookings", json=guest(32, 33)).status_code == 429


def test_expired_hold_frees_dates(client, clock):
    client.post("/listings/1/bookings", json=guest(30, 32))
    clock.now = NOW + timedelta(minutes=121)
    q = client.get("/listings/1/quote", params={"check_in": d(30), "check_out": d(32)}).json()
    assert q["available"]
    assert client.post("/listings/1/bookings", json=guest(30, 32, contact="+996 700 000 002")).status_code == 201


def test_host_confirms_hold(client):
    bid = client.post("/listings/1/bookings", json=guest(30, 32)).json()["id"]
    r = client.patch(f"/host/bookings/{bid}", json={"status": "pending_prepayment"}, headers=HOST)
    assert r.status_code == 200 and r.json()["hold_expires_at"] is None
    assert client.get("/listings/1").json()["calendar_updated_at"]


def test_expired_hold_cannot_be_confirmed_over_new_booking(client, clock):
    bid = client.post("/listings/1/bookings", json=guest(30, 32)).json()["id"]
    clock.now = NOW + timedelta(minutes=121)
    client.post("/listings/1/bookings", json=guest(30, 32, contact="+996 700 000 003"))
    r = client.patch(f"/host/bookings/{bid}", json={"status": "pending_prepayment"}, headers=HOST)
    assert r.status_code == 409


def test_invalid_status_transition(client):
    bid = client.get("/host/listings/1/bookings", headers=HOST).json()[0]["id"]
    client.patch(f"/host/bookings/{bid}", json={"status": "cancelled"}, headers=HOST)
    r = client.patch(f"/host/bookings/{bid}", json={"status": "paid"}, headers=HOST)
    assert r.status_code == 409


def test_cancelled_booking_frees_dates(client):
    bid = client.get("/host/listings/1/bookings", headers=HOST).json()[0]["id"]
    assert client.patch(f"/host/bookings/{bid}", json={"status": "cancelled"}, headers=HOST).status_code == 200
    assert client.get("/listings/1/quote", params={"check_in": d(2), "check_out": d(4)}).json()["available"]


# --- брони хозяина ---------------------------------------------------------

def test_host_double_booking_rejected(client):
    body = {"check_in": d(2), "check_out": d(3), "guest_name": "Дубль", "source": "call"}
    assert client.post("/host/listings/1/bookings", json=body, headers=HOST).status_code == 409


def test_checkout_day_can_be_next_checkin(client):
    body = {"check_in": d(4), "check_out": d(5), "guest_name": "Б"}
    assert client.post("/host/listings/1/bookings", json=body, headers=HOST).status_code == 201


# --- валидация и лимиты ----------------------------------------------------

@pytest.mark.parametrize("body", [
    guest(5, 5),                            # ноль ночей
    guest(-1, 1),                           # прошлое
    guest(10, 50),                          # больше 30 ночей
    guest(400, 402),                        # дальше горизонта
    guest(30, 31, contact="позвоните мне"),  # не телефон
    guest(30, 31, guest_name="x" * 81),
])
def test_validation(client, body):
    assert client.post("/listings/1/bookings", json=body).status_code == 422


def test_not_found(client):
    assert client.get("/listings/99").status_code == 404


def test_rate_limiter_blocks_after_limit():
    limiter = RateLimiter(limit=3, window=60)
    assert [limiter.check("ip") for _ in range(4)] == [True, True, True, False]
    assert limiter.check("other-ip")


def test_write_endpoints_rate_limited(client, monkeypatch):
    monkeypatch.setattr(write_limiter, "limit", 2)
    codes = [client.post("/listings/1/chat", json={"message": "привет"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_security_headers(client):
    r = client.get("/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"


def test_parallel_requests(client):
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda _: client.get("/host/listings/1/calendar", headers=HOST).status_code,
                              range(40)))
    assert set(codes) == {200}


# --- чат -------------------------------------------------------------------

def test_chat_offers_but_never_books(client):
    r = client.post("/listings/1/chat", json={"message": "свободно с 20 по 22?"}).json()
    assert r["offer"]["available"] and "Забронировать?" in r["reply"]
    pending = {"check_in": r["offer"]["check_in"], "check_out": r["offer"]["check_out"]}
    b = client.post("/listings/1/chat", json={"message": "да, бронирую", "pending": pending}).json()
    assert "телефон" in b["reply"] and "предоплату" in b["reply"]
    assert client.get("/listings/1/quote", params=pending).json()["available"]  # даты не заняты чатом


def test_chat_busy_suggests_nearest(client):
    r = client.post("/listings/1/chat", json={"message": f"а с {TODAY.day + 9} по {TODAY.day + 11}?"}).json()
    assert "занято" in r["reply"] and r["offer"]["available"]


def test_chat_static_answers(client):
    assert "14:00" in client.post("/listings/1/chat", json={"message": "во сколько заезд?"}).json()["reply"]
    assert "чек" in client.post("/listings/1/chat", json={"message": "нужен чек"}).json()["reply"].lower()


def test_chat_rejects_extra_fields(client):
    assert client.post("/listings/1/chat", json={"message": "hi", "admin": True}).status_code == 422
