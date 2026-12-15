"""Пульт демо-стенда и отдельные аккаунты посетителей."""
from dataclasses import replace
from datetime import timedelta

from conftest import Api, D, H, booking_body
from fastapi.testclient import TestClient

from app import timeutil
from app.config import settings
from app.routers import admin as admin_router

TOKEN = "test-token-not-secret"


def _admin(app_, token=TOKEN):
    api = Api(TestClient(app_))
    api.hdr = H | {"X-Admin-Token": token}
    return api


def _get(api, url):
    return api.c.get(url, headers=api.hdr)


def _post(api, url):
    return api.c.post(url, headers=api.hdr)


def test_panel_disabled_without_token(_app, monkeypatch):
    monkeypatch.setattr(admin_router, "settings", replace(settings, admin_token=""))
    assert _get(_admin(_app), "/api/admin/status").status_code == 404


def test_panel_rejects_wrong_token_and_limits_attempts(_app, monkeypatch):
    monkeypatch.setattr(admin_router, "settings", replace(settings, admin_token=TOKEN))
    admin_router._failures.reset()
    bad = _admin(_app, "wrong")
    codes = [_get(bad, "/api/admin/status").status_code for _ in range(12)]
    assert codes[0] == 403 and codes[-1] == 429
    admin_router._failures.reset()


def test_visitor_accounts_are_separate(_app):
    a, b = Api(TestClient(_app)), Api(TestClient(_app))
    ra, rb = a.post("/api/auth/demo-guest"), b.post("/api/auth/demo-guest")
    assert ra.status_code == rb.status_code == 201
    assert ra.json()["email"] != rb.json()["email"]
    assert a.get("/api/me/bookings").status_code == 200


def test_free_dates_cancels_only_visitor_bookings(_app, guest, host, today, monkeypatch):
    monkeypatch.setattr(admin_router, "settings", replace(settings, admin_token=TOKEN))
    adm = _admin(_app)
    before = _get(adm, "/api/admin/status").json()
    timeutil.set_now_override(timeutil.utcnow() + timedelta(minutes=5))  # посетитель пришёл позже сида
    visitor = Api(TestClient(_app))
    visitor.post("/api/auth/demo-guest")
    b = visitor.post("/api/listings/1/bookings", booking_body(today + D(30))).json()
    host.post("/api/host/blocks", {"property_id": 2, "start_date": (today + D(40)).isoformat(),
                                   "end_date": (today + D(41)).isoformat(), "reason": "проба"})
    st = _get(adm, "/api/admin/status").json()
    assert st["visitors"] == 1 and st["visitor_bookings_active"] == 1
    r = _post(adm, "/api/admin/free-dates").json()
    assert r["bookings"] == 1
    assert visitor.get(f"/api/bookings/{b['id']}").json()["status"] == "CANCELLED"
    after = _get(adm, "/api/admin/status").json()
    assert after["bookings_active"] == before["bookings_active"]  # демо-брони на месте
    assert after["visitor_blocks"] == 0


def test_full_reset_recreates_demo(_app, today, monkeypatch):
    monkeypatch.setattr(admin_router, "settings", replace(settings, admin_token=TOKEN))
    adm = _admin(_app)
    visitor = Api(TestClient(_app))
    visitor.post("/api/auth/demo-guest")
    visitor.post("/api/listings/1/bookings", booking_body(today + D(30)))
    assert _post(adm, "/api/admin/reset").status_code == 200
    st = _get(adm, "/api/admin/status").json()
    assert st["visitors"] == 0 and st["visitor_bookings_active"] == 0
    assert Api(TestClient(_app)).login("guest@demo.kg").get("/api/me/bookings").status_code == 200
