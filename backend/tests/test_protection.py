"""Защита брони: свои даты у гостя, отмена хозяином, итог прошедших броней, спор гостя."""
from datetime import time

from conftest import D, booking_body

from app import timeutil


def _cal(api, days=60):
    return {d["date"]: d for d in api.get(f"/api/listings/1/calendar?days={days}").json()["days"]}


def _paid_booking(guest, host, day, nights=2):
    b = guest.post("/api/listings/1/bookings", booking_body(day, nights)).json()
    host.post(f"/api/host/bookings/{b['id']}/confirm")
    host.post(f"/api/host/bookings/{b['id']}/payment-request", {"method": "qr", "include_deposit": True})
    for p in guest.get(f"/api/bookings/{b['id']}").json()["payments"]:
        guest.post(f"/api/payments/{p['id']}/pay", {"success": True})
    return b


def _at(today, days, hour):
    """Перематываем часы на конкретный день и час по Бишкеку (заезд в 14:00, выезд в 12:00)."""
    timeutil.set_now_override(timeutil.local_at(today + D(days), time(hour)))


def test_guest_sees_own_dates_others_see_busy(guest, host, anon, today):
    b = guest.post("/api/listings/1/bookings", booking_body(today + D(13))).json()
    day = (today + D(13)).isoformat()
    mine = _cal(guest)[day]
    assert mine["state"] == "mine_pending" and mine["mine"]["id"] == b["id"]
    assert _cal(anon)[day]["state"] == "pending" and "mine" not in _cal(anon)[day]
    host.post(f"/api/host/bookings/{b['id']}/confirm")
    assert _cal(guest)[day]["state"] == "mine"
    assert _cal(anon)[day]["state"] == "booked"


def test_host_cancel_needs_reason_and_refunds_everything(guest, host, anon, today):
    b = _paid_booking(guest, host, today + D(13))
    assert host.post(f"/api/host/bookings/{b['id']}/cancel", {"reason": ""}).status_code == 422
    r = host.post(f"/api/host/bookings/{b['id']}/cancel", {"reason": "Срочно нужен ремонт"})
    assert r.status_code == 200, r.text
    g = guest.get(f"/api/bookings/{b['id']}").json()
    assert g["status"] == "CANCELLED" and g["cancelled_by"] == "host"
    assert g["payment_status"] == "REFUNDED" and g["refunded"] == g["total"]
    assert g["deposit_status"] == "RETURNED" and g["deposit_returned"] == g["deposit"]
    # гости видят, что хозяин отменял брони
    listing = anon.get("/api/listings/1").json()
    assert listing["owner"]["cancellations_year"] == 1
    assert host.get("/api/host/overview").json()["host_cancellations"] == 1


def test_host_cannot_cancel_started_booking_but_can_close_it(guest, host, today):
    b = _paid_booking(guest, host, today + D(13))
    _at(today, 13, 20)  # заезд прошёл, хозяин ничего не отметил
    assert host.post(f"/api/host/bookings/{b['id']}/cancel", {"reason": "передумал"}).status_code == 409
    overview = host.get("/api/host/overview").json()
    assert any(x["id"] == b["id"] for x in overview["outcome"])
    assert host.get(f"/api/host/bookings/{b['id']}").json()["needs_outcome"]
    r = host.post(f"/api/host/bookings/{b['id']}/complete")
    assert r.status_code == 200 and r.json()["status"] == "COMPLETED"
    assert not any(x["id"] == b["id"] for x in host.get("/api/host/overview").json()["outcome"])


def test_no_show_only_after_checkin_and_guest_can_dispute(guest, host, today):
    b = _paid_booking(guest, host, today + D(13))
    assert host.post(f"/api/host/bookings/{b['id']}/no_show").status_code == 409  # заезд ещё не наступил
    _at(today, 13, 20)
    assert host.post(f"/api/host/bookings/{b['id']}/no_show").status_code == 200
    g = guest.get(f"/api/bookings/{b['id']}").json()
    assert g["status"] == "NO_SHOW" and g["can_dispute"]
    assert guest.post(f"/api/bookings/{b['id']}/dispute", {"text": "кор"}).status_code == 422
    r = guest.post(f"/api/bookings/{b['id']}/dispute", {"text": "Я приехал, хозяин не открыл дверь"})
    assert r.status_code == 200 and r.json()["dispute"]
    assert guest.post(f"/api/bookings/{b['id']}/dispute", {"text": "ещё раз пробую"}).status_code == 409
    assert any(x["id"] == b["id"] for x in host.get("/api/host/overview").json()["disputes"])
    kinds = [n["kind"] for n in host.get("/api/notifications").json()["items"]]
    assert "dispute" in kinds


def test_dispute_window_closes(guest, host, today):
    b = _paid_booking(guest, host, today + D(13))
    _at(today, 13, 20)
    host.post(f"/api/host/bookings/{b['id']}/no_show")
    _at(today, 17, 21)
    guest.login("guest@demo.kg")  # сессия живёт ограниченное время — входим заново
    assert guest.post(f"/api/bookings/{b['id']}/dispute", {"text": "Слишком поздно пишу"}).status_code == 409


def test_other_guest_cannot_dispute(_app, guest, host, today):
    from conftest import new_user
    b = _paid_booking(guest, host, today + D(13))
    _at(today, 13, 20)
    host.post(f"/api/host/bookings/{b['id']}/no_show")
    stranger = new_user(_app, "stranger@demo.kg")
    assert stranger.post(f"/api/bookings/{b['id']}/dispute", {"text": "чужая бронь тут"}).status_code == 404


def test_early_checkout_frees_remaining_nights(guest, host, today):
    b = _paid_booking(guest, host, today + D(13), nights=4)
    _at(today, 13, 16)  # гость уже заехал
    assert host.post(f"/api/host/bookings/{b['id']}/check_in").status_code == 200
    _at(today, 14, 10)  # выехал на следующий день вместо трёх
    host.login("host@demo.kg")  # часы перемотаны на 2 недели — сессия могла истечь
    assert host.post(f"/api/host/bookings/{b['id']}/check_out").status_code == 200
    cal = _cal(host, 40)
    assert cal[(today + D(16)).isoformat()]["state"] == "available"


def test_checked_in_closes_automatically_after_checkout(guest, host, today):
    b = _paid_booking(guest, host, today + D(13), nights=1)
    _at(today, 13, 16)
    host.post(f"/api/host/bookings/{b['id']}/check_in")
    _at(today, 15, 9)  # выезд был вчера, хозяин не отметил
    host.login("host@demo.kg")
    guest.login("guest@demo.kg")
    host.get("/api/host/overview")
    assert guest.get(f"/api/bookings/{b['id']}").json()["status"] == "COMPLETED"


def test_late_checkin_today_until_23(guest, today):
    from app.timeutil import local_at
    timeutil.set_now_override(local_at(today, time(21, 4)))
    guest.login("guest@demo.kg")
    day = today.isoformat()
    cal = {d["date"]: d for d in guest.get(f"/api/listings/3/calendar?start={day}&days=3").json()["days"]}
    assert cal[day]["state"] == "available" and cal[day].get("late_checkin")
    q = guest.post("/api/listings/3/quote", {"format": "daily", "date": day, "nights": 1, "guests": 1})
    assert q.status_code == 200 and q.json()["available"], q.text
    b = guest.post("/api/listings/3/bookings", booking_body(today, nights=1, guests=1))
    assert b.status_code == 201, b.text
    assert "21:15" in b.json()["when"]
    timeutil.set_now_override(local_at(today, time(23, 10)))
    r = guest.post("/api/listings/3/quote", {"format": "daily", "date": day, "nights": 1, "guests": 1})
    assert r.status_code == 422 and "23:00" in r.json()["detail"]


def test_visa_payment_and_disabled_listing_last(guest, host, anon, today):
    b = guest.post("/api/listings/1/bookings", booking_body(today + D(13))).json()
    host.post(f"/api/host/bookings/{b['id']}/confirm")
    r = host.post(f"/api/host/bookings/{b['id']}/payment-request", {"method": "visa", "include_deposit": False})
    assert r.status_code == 201, r.text
    p = [x for x in guest.get(f"/api/bookings/{b['id']}").json()["payments"] if x["status"] == "requested"][0]
    assert p["method_label"] == "Карта VISA"
    assert guest.post(f"/api/payments/{p['id']}/pay", {"success": True}).status_code == 200
    # выключенное бронирование: объявление остаётся в ленте, но в конце
    host.patch("/api/host/properties/1", {"booking_enabled": False})
    items = anon.get("/api/listings").json()["items"]
    assert items[-1]["booking_enabled"] is False and items[0]["booking_enabled"] is True


def test_safe_deal_money_held_until_checkin_then_released(guest, host, today):
    b = _paid_booking(guest, host, today + D(13))
    g = guest.get(f"/api/bookings/{b['id']}").json()
    assert g["payout"]["state"] == "HELD" and g["payout"]["amount"] > 0 and not g["payout"]["can_release"]
    assert guest.post(f"/api/bookings/{b['id']}/release").status_code == 409  # до заезда нельзя
    _at(today, 13, 15)
    host.post(f"/api/host/bookings/{b['id']}/check_in")
    g = guest.get(f"/api/bookings/{b['id']}").json()
    assert g["payout"]["can_release"] and g["can_dispute"]
    r = guest.post(f"/api/bookings/{b['id']}/release")
    assert r.status_code == 200 and r.json()["payout"]["state"] == "RELEASED"
    assert host.get(f"/api/host/bookings/{b['id']}").json()["payout"]["state"] == "RELEASED"
    assert not guest.get(f"/api/bookings/{b['id']}").json()["can_dispute"]


def test_safe_deal_problem_freezes_and_auto_release(guest, host, today):
    b1 = _paid_booking(guest, host, today + D(13))
    b2 = _paid_booking(guest, host, today + D(40))
    _at(today, 13, 15)
    host.post(f"/api/host/bookings/{b1['id']}/check_in")
    r = guest.post(f"/api/bookings/{b1['id']}/dispute", {"text": "Квартира не как на фото, грязно"})
    assert r.status_code == 200 and r.json()["payout"]["state"] == "FROZEN"
    _at(today, 40, 15)
    guest.login("guest@demo.kg")
    host.login("host@demo.kg")
    host.post(f"/api/host/bookings/{b2['id']}/check_in")
    assert guest.get(f"/api/bookings/{b2['id']}").json()["payout"]["state"] == "HELD"
    _at(today, 41, 16)  # прошло 24 часа после заезда, жалоб нет — деньги у хозяина
    guest.login("guest@demo.kg")
    assert guest.get(f"/api/bookings/{b2['id']}").json()["payout"]["state"] == "RELEASED"


def test_host_can_undo_mark_within_15_minutes(guest, host, today):
    b = _paid_booking(guest, host, today + D(13), nights=2)
    _at(today, 13, 16)
    r = host.post(f"/api/host/bookings/{b['id']}/check_in").json()
    assert r["status"] == "CHECKED_IN" and r["undo"]["label"] == "Гость заселился"
    r = host.post(f"/api/host/bookings/{b['id']}/undo").json()
    assert r["status"] == "CONFIRMED" and r["undo"] is None
    assert any("отменил отметку" in h["note"] for h in r["history"])  # всё видно в истории
    host.post(f"/api/host/bookings/{b['id']}/check_in")
    _at(today, 13, 17)  # прошёл час — отменять поздно
    assert host.post(f"/api/host/bookings/{b['id']}/undo").status_code == 409
    g = guest.get(f"/api/bookings/{b['id']}").json()
    assert [h["to"] for h in g["history"]][-1] == "CHECKED_IN"  # гость тоже видит историю брони


def test_support_resolves_dispute_from_admin(guest, host, today):
    """Спор замораживает выплату; поддержка lalafo видит историю, оплаты и чат и решает: хозяину или гостю."""
    from dataclasses import replace

    from app import config
    from app.routers import admin
    b = _paid_booking(guest, host, today + D(13), nights=2)
    _at(today, 13, 16)
    assert guest.post(f"/api/bookings/{b['id']}/dispute", {"text": "квартира не как на фото"}).status_code == 200
    assert guest.get(f"/api/bookings/{b['id']}").json()["payout"]["state"] == "FROZEN"
    admin.settings = replace(config.settings, admin_token="t")
    h = {"X-Admin-Token": "t"}
    try:
        d = guest.get("/api/admin/disputes", headers=h).json()
        item = next(x for x in d["open"] if x["id"] == b["id"])
        assert item["dispute"] == "квартира не как на фото" and item["paid"] > 0 and item["history"]
        body = {"result": "guest", "comment": "фото не совпали"}
        r = guest.c.post(f"/api/admin/disputes/{b['id']}/resolve", json=body,
                         headers=h | {"X-Requested-With": "lala"})
        assert r.status_code == 200 and r.json()["result"] == "guest"
        g = guest.get(f"/api/bookings/{b['id']}").json()
        assert g["payout"]["state"] == "REFUNDED" and g["dispute_result"] == "guest"
        assert guest.c.post(f"/api/admin/disputes/{b['id']}/resolve", json={"result": "host"},
                            headers=h | {"X-Requested-With": "lala"}).status_code == 409  # дважды не решить
    finally:
        admin.settings = config.settings
