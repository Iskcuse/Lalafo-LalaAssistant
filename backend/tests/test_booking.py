"""Бронирование, доступность, цены, оплата и права доступа."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from conftest import D, booking_body, new_user, stay

from app import timeutil


def nightly(day, weekend_price, base):
    return weekend_price if day.weekday() in (4, 5) else base


# ---------- аккаунты и права ----------

def test_register_login_logout(anon, _app):
    api = new_user(_app, "new@demo.kg")
    assert api.get("/api/auth/me").json()["email"] == "new@demo.kg"
    assert anon.post("/api/auth/login", {"email": "guest@demo.kg", "password": "wrong"}).status_code == 401
    api.post("/api/auth/logout")
    assert api.get("/api/auth/me").json() is None


def test_duplicate_email_and_weak_password(anon):
    body = {"name": "Двойник", "email": "guest@demo.kg", "phone": "+996 700 123 456", "password": "password123"}
    assert anon.post("/api/auth/register", body).status_code == 409
    assert anon.post("/api/auth/register", body | {"email": "x@demo.kg", "password": "123"}).status_code == 422


def test_csrf_header_required(guest):
    r = guest.c.post("/api/listings/1/favorite")  # без X-Requested-With
    assert r.status_code == 403


def test_protected_endpoints_need_login(anon):
    assert anon.get("/api/me/bookings").status_code == 401
    assert anon.get("/api/host/overview").status_code == 401
    assert anon.post("/api/listings/1/bookings", booking_body(timeutil.local_today() + D(13))).status_code == 401


def test_owner_isolation(_app, host, today):
    other_host = new_user(_app, "host2@demo.kg")
    assert other_host.get("/api/host/bookings").json() == []
    some = host.get("/api/host/bookings").json()[0]["id"]
    assert other_host.get(f"/api/host/bookings/{some}").status_code == 404
    assert other_host.post(f"/api/host/bookings/{some}/confirm").status_code == 404
    assert other_host.patch("/api/host/properties/1", {"price_daily": 1}).status_code == 404


def test_guest_privacy(_app, guest, host, today, anon):
    b = guest.post("/api/listings/1/bookings", booking_body(today + D(13))).json()
    stranger = new_user(_app, "stranger@demo.kg")
    assert stranger.get(f"/api/bookings/{b['id']}").status_code == 404
    cal = anon.get("/api/listings/1/calendar?days=40").text
    assert "Азамат" not in cal and "+996" not in cal
    assert "internal_note" not in guest.get(f"/api/bookings/{b['id']}").json()


def test_client_cannot_set_price_or_status(guest, today):
    body = booking_body(today + D(13)) | {"status": "CONFIRMED"}
    assert guest.post("/api/listings/1/bookings", body).status_code == 422
    body = booking_body(today + D(13)) | {"total": 1}
    assert guest.post("/api/listings/1/bookings", body).status_code == 422


# ---------- поиск ----------

def test_search_filters(anon, today):
    items = anon.get("/api/listings", params={"guests": 5}).json()["items"]
    assert [x["name"] for x in items] == ["Уютный коттедж"]
    items = anon.get("/api/listings", params={"district": "Асанбай"}).json()["items"]
    assert len(items) == 1 and items[0]["district"] == "Асанбай"
    items = anon.get("/api/listings", params={"format": "hourly"}).json()["items"]
    assert [x["id"] for x in items] == [2]


def test_search_with_dates_shows_total_and_availability(anon, today):
    params = {"check_in": (today + D(2)).isoformat(), "check_out": (today + D(4)).isoformat()}
    items = {x["id"]: x for x in anon.get("/api/listings", params=params).json()["items"]}
    assert items[1]["available"] is False  # бронь Азамата
    assert items[3]["available"] is True and items[3]["quote"]["total"] > 0
    only = anon.get("/api/listings", params=params | {"available_only": True}).json()["items"]
    assert 1 not in {x["id"] for x in only}


# ---------- доступность ----------

def test_daily_conflict_and_alternatives(guest, today):
    r = guest.post("/api/listings/1/bookings", booking_body(today + D(2), nights=1))
    assert r.status_code == 409
    data = r.json()
    assert data["alternatives"] and data["alternative_properties"]


def test_hourly_and_daily_share_one_calendar(guest, today):
    # Почасовая бронь d+1 15:00–18:00 занимает ночь d+1 для посуточной брони
    r = guest.post("/api/listings/1/bookings", booking_body(today + D(1), nights=1))
    assert r.status_code == 409
    # Посуточная бронь в объявлении «посуточно» закрывает часы в объявлении «почасово»
    body = {"format": "hourly", "date": (today + D(3)).isoformat(), "start_time": "10:00", "hours": 2, "guests": 1,
            "name": "Айгерим", "phone": "+996 700 111 222"}
    assert guest.post("/api/listings/2/bookings", body).status_code == 409


def test_cleaning_buffer(guest, host, today):
    # Бронь Азамата: выезд d+4 в 12:00, уборка 2 часа → почасово можно с 14:00, не раньше
    day = (today + D(4)).isoformat()
    base = {"format": "hourly", "date": day, "hours": 2, "guests": 1, "name": "Айгерим", "phone": "+996 700 111 222"}
    assert guest.post("/api/listings/2/bookings", base | {"start_time": "13:00"}).status_code == 409
    assert guest.post("/api/listings/2/bookings", base | {"start_time": "14:00"}).status_code == 201


def test_ready_ends_cleaning_buffer_early(guest, host, today):
    # Хозяин отметил объект готовым после выезда — буфер больше не мешает
    with_buffer = host.get("/api/host/bookings", params={"q": "Азамат"}).json()[0]
    host.post(f"/api/host/bookings/{with_buffer['id']}/ready")
    body = {"format": "hourly", "date": (today + D(4)).isoformat(), "start_time": "12:00", "hours": 2,
            "guests": 1, "name": "Айгерим", "phone": "+996 700 111 222"}
    assert guest.post("/api/listings/2/bookings", body).status_code == 201


def test_invalid_dates_and_capacity(guest, today):
    assert guest.post("/api/listings/1/bookings", booking_body(today - D(3))).status_code == 422
    assert guest.post("/api/listings/1/bookings", booking_body(today + D(13), guests=4)).status_code == 422
    assert guest.post("/api/listings/1/bookings", booking_body(today + D(500))).status_code == 422
    body = {"format": "hourly", "date": (today + D(13)).isoformat(), "start_time": "10:00", "hours": 1,
            "guests": 1, "name": "Айгерим", "phone": "+996 700 111 222"}
    assert guest.post("/api/listings/2/bookings", body).status_code == 422  # минимум 2 часа


def test_block_prevents_booking_and_cannot_cover_booking(guest, host, today):
    assert guest.post("/api/listings/1/bookings", booking_body(today + D(20), nights=1)).status_code == 409
    r = host.post("/api/host/blocks", {"property_id": 1, "start_date": (today + D(2)).isoformat(),
                                       "end_date": (today + D(3)).isoformat(), "reason": "test"})
    assert r.status_code == 409


# ---------- цены ----------

def test_weekend_and_individual_date_prices(guest, today):
    day = today + D(6)  # индивидуальная цена 3500
    q = guest.post("/api/listings/1/quote", stay(day, nights=1)).json()
    assert q["lines"][0]["amount"] == 3500
    for offset in range(12, 19):
        d = today + D(offset)
        if (d.month, d.day) in ((12, 31), (1, 1)):
            continue  # новогодняя цена в демо-данных
        q = guest.post("/api/listings/1/quote", stay(d, nights=1)).json()
        assert q["lines"][0]["amount"] == nightly(d, 3000, 2500)


def test_price_priority_date_over_holiday_over_season(host, guest, today):
    d = today + D(15)
    host.post("/api/host/properties/1/prices", {"start_date": d.isoformat(), "end_date": d.isoformat(),
                                                "price": 4100, "kind": "season"})
    host.post("/api/host/properties/1/prices", {"start_date": d.isoformat(), "end_date": d.isoformat(),
                                                "price": 4200, "kind": "holiday"})
    assert guest.post("/api/listings/1/quote", stay(d, 1)).json()["lines"][0]["amount"] == 4200
    host.post("/api/host/properties/1/prices", {"start_date": d.isoformat(), "end_date": d.isoformat(),
                                                "price": 4300, "kind": "date"})
    assert guest.post("/api/listings/1/quote", stay(d, 1)).json()["lines"][0]["amount"] == 4300


def test_extra_guests_discount_and_deposit_separate(guest, today):
    q = guest.post("/api/listings/1/quote", stay(today + D(23), nights=7, guests=3)).json()
    kinds = {line["kind"] for line in q["lines"]}
    assert {"night", "guests", "discount"} <= kinds
    nights = sum(x["amount"] for x in q["lines"] if x["kind"] == "night")
    assert any(x["amount"] == -(nights * 10 // 100) for x in q["lines"] if x["kind"] == "discount")
    assert q["deposit"] == 1000 and q["grand_total"] == q["total"] + 1000


def _plain_day(today, days=13):
    """День без праздничной цены: новогодняя цена (31.12–01.01) важнее базовой и выходной."""
    d = today + D(days)
    while (d.month, d.day) in ((12, 31), (1, 1), (1, 2)):
        d += D(3)
    return d


def test_price_change_affects_new_quotes_only(host, guest, today):
    day = _plain_day(today)
    b = guest.post("/api/listings/1/bookings", booking_body(day, nights=1)).json()
    host.patch("/api/host/properties/1", {"price_daily": 2700, "price_weekend": 3300})
    q = guest.post("/api/listings/1/quote", stay(day, nights=1)).json()
    assert q["total"] in (2700, 3300)
    assert guest.get(f"/api/bookings/{b['id']}").json()["total"] == b["total"]  # цена брони зафиксирована


def test_price_changed_during_checkout(host, guest, today):
    day = _plain_day(today)
    q = guest.post("/api/listings/1/quote", stay(day, nights=1)).json()
    host.patch("/api/host/properties/1", {"price_daily": 9999, "price_weekend": 9999})
    r = guest.post("/api/listings/1/bookings", booking_body(day, nights=1, expected_total=q["total"]))
    assert r.status_code == 409 and r.json()["code"] == "price_changed" and r.json()["new_total"] == 9999


# ---------- жизненный цикл брони ----------

def test_request_confirm_flow_and_sync(guest, host, anon, today):
    b = guest.post("/api/listings/1/bookings", booking_body(today + D(13))).json()
    assert b["status"] == "PENDING" and b["expires_at"]
    cal = {d["date"]: d["state"] for d in anon.get("/api/listings/1/calendar?days=60").json()["days"]}
    assert cal[(today + D(13)).isoformat()] == "pending"
    overview = host.get("/api/host/overview").json()
    assert any(x["id"] == b["id"] for x in overview["requests"])
    host.post(f"/api/host/bookings/{b['id']}/confirm")
    assert guest.get(f"/api/bookings/{b['id']}").json()["status"] == "CONFIRMED"
    cal = {d["date"]: d["state"] for d in anon.get("/api/listings/1/calendar?days=60").json()["days"]}
    assert cal[(today + D(13)).isoformat()] == "booked"
    kinds = [n["kind"] for n in guest.get("/api/notifications").json()["items"]]
    assert "confirmed" in kinds


def test_reject_releases_dates(guest, host, today):
    b = guest.post("/api/listings/1/bookings", booking_body(today + D(13))).json()
    host.post(f"/api/host/bookings/{b['id']}/reject", {"reason": "ремонт"})
    assert guest.get(f"/api/bookings/{b['id']}").json()["status"] == "REJECTED"
    assert guest.post("/api/listings/1/quote", stay(today + D(13))).json()["available"]


def test_pending_expires_and_releases(guest, host, today):
    b = guest.post("/api/listings/1/bookings", booking_body(today + D(13))).json()
    timeutil.set_now_override(timeutil.utcnow() + timedelta(minutes=31))
    assert guest.get(f"/api/bookings/{b['id']}").json()["status"] == "EXPIRED"
    assert host.post(f"/api/host/bookings/{b['id']}/confirm").status_code == 409
    assert guest.post("/api/listings/1/quote", stay(today + D(13))).json()["available"]


def test_instant_booking_confirms_immediately(guest, today):
    b = guest.post("/api/listings/3/bookings", booking_body(today + D(10), nights=1)).json()
    assert b["status"] == "CONFIRMED"


def test_invalid_transitions(guest, host, today):
    b = guest.post("/api/listings/1/bookings", booking_body(today + D(13))).json()
    assert host.post(f"/api/host/bookings/{b['id']}/check_out").status_code == 409  # без заселения
    host.post(f"/api/host/bookings/{b['id']}/confirm")
    assert host.post(f"/api/host/bookings/{b['id']}/confirm").status_code == 409


def test_duplicate_submission_returns_same_booking(guest, today):
    body = booking_body(today + D(13), request_key="key-12345678")
    first = guest.post("/api/listings/1/bookings", body).json()
    second = guest.post("/api/listings/1/bookings", body).json()
    assert first["id"] == second["id"]


def test_simultaneous_bookings_only_one_wins(_app, today):
    users = [new_user(_app, f"race{i}@demo.kg") for i in range(6)]
    body = booking_body(today + D(14), nights=2)
    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(lambda u: u.post("/api/listings/1/bookings", body).status_code, users))
    assert sorted(codes) == [201, 409, 409, 409, 409, 409]


def test_cancel_with_refund(guest, host, today):
    b = guest.post("/api/listings/1/bookings", booking_body(today + D(13), nights=1)).json()
    host.post(f"/api/host/bookings/{b['id']}/confirm")
    host.post(f"/api/host/bookings/{b['id']}/payment-request", {"method": "mbank", "include_deposit": True})
    for p in guest.get(f"/api/bookings/{b['id']}").json()["payments"]:
        guest.post(f"/api/payments/{p['id']}/pay", {"success": True})
    r = guest.post(f"/api/bookings/{b['id']}/cancel", {"reason": "планы изменились"}).json()
    assert r["status"] == "CANCELLED" and r["terms"]["free"]
    assert r["payment_status"] == "REFUNDED" and r["deposit_status"] == "RETURNED"
    assert guest.post("/api/listings/1/quote", stay(today + D(13), 1)).json()["available"]


def test_manual_reservation_updates_guest_calendar(host, anon, today):
    d = today + D(16)
    r = host.post("/api/host/manual-bookings", {
        "property_id": 1, "start_date": d.isoformat(), "start_time": "14:00",
        "end_date": (d + D(1)).isoformat(), "end_time": "12:00", "total": 2000, "guest_name": "Звонок",
        "source": "phone"})
    assert r.status_code == 201 and r.json()["status"] == "CONFIRMED"
    cal = {x["date"]: x["state"] for x in anon.get("/api/listings/1/calendar?days=60").json()["days"]}
    assert cal[d.isoformat()] == "booked"
    again = host.post("/api/host/manual-bookings", {
        "property_id": 1, "start_date": d.isoformat(), "start_time": "16:00",
        "end_date": d.isoformat(), "end_time": "18:00", "total": 500, "format": "hourly"})
    assert again.status_code == 409


# ---------- оплата ----------

def test_payment_simulation_fail_then_success(guest, host, today):
    b = guest.post("/api/listings/1/bookings", booking_body(today + D(13), nights=1)).json()
    assert host.post(f"/api/host/bookings/{b['id']}/payment-request", {"method": "qr"}).status_code == 409
    host.post(f"/api/host/bookings/{b['id']}/confirm")
    host.post(f"/api/host/bookings/{b['id']}/payment-request", {"method": "odengi", "include_deposit": True})
    data = guest.get(f"/api/bookings/{b['id']}").json()
    rental = next(p for p in data["payments"] if p["kind"] == "rental" and p["status"] == "requested")
    after_fail = guest.post(f"/api/payments/{rental['id']}/pay", {"success": False}).json()
    assert after_fail["payment_status"] == "UNPAID"
    for p in after_fail["payments"]:
        if p["status"] == "requested":
            guest.post(f"/api/payments/{p['id']}/pay", {"success": True})
    final = guest.get(f"/api/bookings/{b['id']}").json()
    assert final["payment_status"] == "PAID" and final["deposit_status"] == "HELD"
    assert final["payment_summary"]["remaining"] == 0


def test_host_records_cash_and_deposit_return(guest, host, today):
    b = guest.post("/api/listings/1/bookings", booking_body(today + D(13), nights=1)).json()
    host.post(f"/api/host/bookings/{b['id']}/confirm")
    host.post(f"/api/host/bookings/{b['id']}/payments", {"kind": "rental", "method": "cash", "amount": 1000})
    data = host.get(f"/api/host/bookings/{b['id']}").json()
    assert data["payment_status"] == "PARTIALLY_PAID"
    assert host.post(f"/api/host/bookings/{b['id']}/payments",
                     {"kind": "deposit_return", "amount": 1000}).status_code == 409


# ---------- изменения брони ----------

def test_extension_requires_host_approval(guest, host, today):
    b = guest.post("/api/listings/1/bookings", booking_body(today + D(13), nights=1)).json()
    host.post(f"/api/host/bookings/{b['id']}/confirm")
    r = guest.post(f"/api/bookings/{b['id']}/changes", {"kind": "extend", "date": (today + D(13)).isoformat(),
                                                        "nights": 2})
    mod = r.json()["modifications"][0]
    assert mod["status"] == "pending" and r.json()["end"] == b["end"]  # пока не изменилось
    assert guest.post(f"/api/modifications/{mod['id']}/answer", {"accept": True}).status_code == 409
    done = host.post(f"/api/modifications/{mod['id']}/answer", {"accept": True}).json()
    assert done["end"] != b["end"] and done["total"] > b["total"]


def test_host_alternative_property_needs_guest_ok(guest, host, today):
    b = guest.post("/api/listings/1/bookings", booking_body(today + D(13), nights=1)).json()
    r = host.post(f"/api/host/bookings/{b['id']}/alternative", {"property_id": 3, "date": (today + D(13)).isoformat(),
                                                                "nights": 1})
    mod = r.json()["modifications"][0]
    moved = guest.post(f"/api/modifications/{mod['id']}/answer", {"accept": True}).json()
    assert moved["property"]["name"] == "Просторная двухкомнатная квартира"


# ---------- отзывы, календарь, чат ----------

def test_review_only_after_completed_stay(guest, host, today):
    mine = guest.get("/api/me/bookings").json()
    completed = next(b for b in mine if b["status"] == "COMPLETED")
    assert completed["can_review"]
    assert guest.post(f"/api/bookings/{completed['id']}/review", {"rating": 5, "text": "Супер"}).status_code == 201
    assert guest.post(f"/api/bookings/{completed['id']}/review", {"rating": 4}).status_code == 409
    fresh = guest.post("/api/listings/1/bookings", booking_body(today + D(13), nights=1)).json()
    assert guest.post(f"/api/bookings/{fresh['id']}/review", {"rating": 5}).status_code == 409
    review = host.get("/api/host/reviews").json()[0]
    assert host.post(f"/api/host/reviews/{review['id']}/reply", {"text": "Спасибо!"}).status_code == 200


def test_ics_export(guest, host, today):
    b = guest.post("/api/listings/1/bookings", booking_body(today + D(13), nights=1)).json()
    assert guest.get(f"/api/bookings/{b['id']}/calendar.ics").status_code == 409
    host.post(f"/api/host/bookings/{b['id']}/confirm")
    r = guest.get(f"/api/bookings/{b['id']}/calendar.ics")
    assert r.status_code == 200 and "BEGIN:VEVENT" in r.text
    start = datetime.fromisoformat(b["start"])
    assert start.hour == 14  # заезд по Бишкеку
    assert f"DTSTART:{start.astimezone(UTC):%Y%m%dT%H%M%S}Z" in r.text  # в файле — UTC


def test_chat_bot_and_call_host(guest, host, today):
    conv = guest.post("/api/listings/1/conversation").json()["id"]
    d = today + D(13)
    r = guest.post(f"/api/conversations/{conv}/messages", {"text": f"свободно с {d.day}.{d.month} на 2 ночи?"}).json()
    assert r["messages"][-1]["sender"] == "bot" and "свободно" in r["messages"][-1]["text"].lower()
    r = guest.post(f"/api/conversations/{conv}/call-host").json()
    assert not r["bot_enabled"]
    assert any(n["kind"] == "call_host" for n in host.get("/api/notifications").json()["items"])
    r = guest.post(f"/api/conversations/{conv}/messages", {"text": "Есть парковка?"}).json()
    assert r["messages"][-1]["sender"] == "me"  # бот молчит, отвечает хозяин
    hv = host.get(f"/api/conversations/{conv}").json()
    assert hv["templates"] and "{" not in hv["templates"][0]["text"]


def test_favorites(guest):
    assert guest.post("/api/listings/3/favorite").json()["favorite"] is True
    assert [x["id"] for x in guest.get("/api/me/favorites").json()] == [3]
    assert guest.post("/api/listings/3/favorite").json()["favorite"] is False
