"""Общие фикстуры. База — временный SQLite; чтобы прогнать на PostgreSQL, задайте
TEST_DATABASE_URL=postgresql://… перед запуском pytest."""
import os
import tempfile

_tmp = tempfile.mkdtemp()
# В CI для SQLite переменная задана, но пустая — тогда тоже берём временный SQLite.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_tmp}/test.db"
os.environ.setdefault("WRITE_RATE_PER_MINUTE", "100000")
os.environ.setdefault("EXPIRE_EVERY_SECONDS", "3600")

from datetime import date, timedelta  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import timeutil  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402
from app.security import write_limiter  # noqa: E402
from app.seed import seed  # noqa: E402

H = {"X-Requested-With": "lala"}


class Api:
    """TestClient со своей cookie-сессией и обязательным заголовком."""

    def __init__(self, client: TestClient):
        self.c = client

    def get(self, url, **kw):
        return self.c.get(url, **kw)

    def post(self, url, json=None, **kw):
        return self.c.post(url, json=json, headers=H, **kw)

    def patch(self, url, json=None, **kw):
        return self.c.patch(url, json=json, headers=H, **kw)

    def delete(self, url, **kw):
        return self.c.delete(url, headers=H, **kw)

    def login(self, email, password="demo12345"):
        r = self.post("/api/auth/login", {"email": email, "password": password})
        assert r.status_code == 200, r.text
        return self


@pytest.fixture(scope="session")
def _app():
    with TestClient(app):  # lifespan: миграции и сид
        yield app


@pytest.fixture(autouse=True)
def fresh_db(_app):
    timeutil.set_now_override(None)
    write_limiter.reset()
    from app.routers.assistant import _ask_limit
    _ask_limit.reset()  # лимит вопросов Lala AI — на каждый тест заново
    with SessionLocal() as db:
        if db.get_bind().dialect.name == "postgresql":
            names = ", ".join(t.name for t in Base.metadata.sorted_tables)
            db.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
        else:
            for table in reversed(Base.metadata.sorted_tables):
                db.execute(table.delete())
        db.commit()
        seed(db)
    yield
    timeutil.set_now_override(None)


@pytest.fixture
def anon(_app):
    return Api(TestClient(_app))


@pytest.fixture
def guest(_app):
    return Api(TestClient(_app)).login("guest@demo.kg")


@pytest.fixture
def host(_app):
    return Api(TestClient(_app)).login("host@demo.kg")


@pytest.fixture
def today(anon) -> date:
    return date.fromisoformat(anon.get("/api/listings/1/calendar?days=1").json()["today"])


def new_user(app_, email, name="Тест Тестов"):
    api = Api(TestClient(app_))
    r = api.post("/api/auth/register", {"name": name, "email": email, "phone": "+996 700 123 456",
                                        "password": "password123"})
    assert r.status_code == 201, r.text
    return api


def stay(day, nights=2, guests=2, **kw):
    return {"format": "daily", "date": day.isoformat(), "nights": nights, "guests": guests, **kw}


def booking_body(day, nights=2, guests=2, **kw):
    return stay(day, nights, guests) | {"name": "Айгерим", "phone": "+996 700 111 222"} | kw


D = timedelta
