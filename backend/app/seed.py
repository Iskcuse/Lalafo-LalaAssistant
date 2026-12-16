"""Демо-данные. Все даты — относительно сегодняшнего дня по Бишкеку, поэтому демо работает
в любой день. Люди и адреса выдуманы.

Запуск вручную: python -m app.seed --reset
"""
from __future__ import annotations

import argparse
import secrets
from datetime import date, time, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .models import (
    AvailabilityBlock,
    Base,
    Booking,
    BookingPriceItem,
    BookingStatusHistory,
    Conversation,
    Listing,
    Message,
    Payment,
    PriceRule,
    Property,
    Review,
    User,
)
from .security import hash_password
from .services.bookings import new_code
from .services.chat import ensure_default_templates
from .services.payments import recalc_payment_status
from .timeutil import local_at, local_today, parse_hhmm, utcnow

DEMO_PASSWORD = "demo12345"


# Фото — бесплатные стоковые снимки с Pexels (лицензия Pexels разрешает использование без оплаты).
# Это не фото реальных объектов. Если Pexels недоступен, интерфейс покажет иллюстрацию из
# /assets/img/<имя после #>.svg.
STOCK = {
    "p1": [7060811, 6207825, 6508341, 7031718],   # гостиная, спальня, кухня, спальня
    "p2": [5998039, 11018286, 6492390],           # студия, спальня, кровать
    "p3": [6908500, 14101565, 6508341],           # гостиная, спальня, кухня
    "p4": [449460, 7031408, 722497],              # дом у горного озера, коттедж, озеро
}


def _photos(prefix: str, n: int) -> list[str]:
    ids = STOCK.get(prefix, [])
    return [f"https://images.pexels.com/photos/{pid}/pexels-photo-{pid}.jpeg?auto=compress&cs=tinysrgb&w=1200"
            f"#{prefix}-{i}" for i, pid in enumerate(ids[:n], start=1)]


def seed(db: Session) -> None:
    today = local_today()
    now = utcnow()
    pw = hash_password(DEMO_PASSWORD)
    host = User(email="host@demo.kg", name="Бакыт Осмонов", phone="+996 555 123 456", password_hash=pw)
    guest = User(email="guest@demo.kg", name="Айгерим Садыкова", phone="+996 700 111 222", password_hash=pw)
    others = [User(email=f"guest{i}@demo.kg", name=n, phone=f"+996 777 000 00{i}",
                   password_hash=hash_password(secrets.token_urlsafe(12)))
              for i, n in enumerate(["Тимур Абдыкадыров", "Елена Ким", "Нурлан Жумабеков", "Асель Токтогулова"], 1)]
    db.add_all([host, guest, *others])
    db.flush()
    host.created_at = host.created_at.replace(year=host.created_at.year - 3)

    common = dict(owner_id=host.id, city="Бишкек", checkin_time="14:00", checkout_time="12:00", cleaning_minutes=120)
    p1 = Property(**common, name="Уютная квартира в центре", kind="apartment", district="Центр",
                  address="ул. Киевская, 95, кв. 12", lat="42.8746", lng="74.6122", rooms=1, area_m2=42, capacity=3,
                  description="Светлая однокомнатная квартира в пешей доступности от ЦУМа и площади Ала-Тоо. "
                              "Новый ремонт, двуспальная кровать и диван, рабочее место у окна. Подходит для "
                              "командировок: быстрый Wi-Fi и чек для отчёта.",
                  amenities=["wifi", "washer", "kitchen", "ac", "workspace", "tv", "elevator"],
                  rules="Не курить в квартире. Без вечеринок. Тишина после 23:00.",
                  checkin_instructions="Ключи в сейф-боксе у двери, код пришлю в день заезда. Подъезд 2, 4 этаж.",
                  photos=_photos("p1", 4), price_hourly=500, min_hours=2, price_day=1500, price_overnight=2000,
                  price_daily=2500, price_weekend=3000, included_guests=2, extra_guest_fee=300, deposit=1000,
                  weekly_discount_pct=10, longstay_discount_pct=20)
    p2 = Property(**common, name="Современная квартира-студия", kind="studio", district="7-й микрорайон",
                  address="7 мкр, д. 24, кв. 58", rooms=1, area_m2=30, capacity=2, instant_booking=True,
                  description="Студия с панорамным окном рядом с парком. Мгновенное бронирование: подтверждение "
                              "сразу, без ожидания ответа хозяина.",
                  amenities=["wifi", "kitchen", "tv", "heating"], rules="Не курить. Без животных.",
                  checkin_instructions="Встречу лично, позвоните за 30 минут.",
                  photos=_photos("p2", 3), price_daily=2000, price_weekend=2300, deposit=500, weekly_discount_pct=5)
    p3 = Property(**common, name="Просторная двухкомнатная квартира", kind="apartment", district="Асанбай",
                  address="мкр. Асанбай, д. 15, кв. 33", rooms=2, area_m2=64, capacity=4,
                  description="Две изолированные комнаты, большая кухня и балкон с видом на горы. Удобно семье "
                              "или двум коллегам.",
                  amenities=["wifi", "washer", "kitchen", "balcony", "parking", "kids"],
                  rules="Не курить. Можно с детьми.", checkin_instructions="Консьерж выдаст ключи по имени брони.",
                  photos=_photos("p3", 3), price_daily=3500, price_weekend=4000, included_guests=3, extra_guest_fee=400,
                  deposit=1500)
    p3.cancellation_policy = "moderate"
    p4 = Property(**common, name="Уютный коттедж", kind="house", district="Иссык-Куль", rooms=3, area_m2=120,
                  address="с. Чолпон-Ата, ул. Береговая, 7", capacity=8, cleaning_fee=1000,
                  description="Деревянный коттедж в 5 минутах от Иссык-Куля: баня, мангал, большой двор. Зимой "
                              "тихо и снежно, летом — пляж рядом.",
                  amenities=["wifi", "kitchen", "sauna", "bbq", "parking", "kids", "lake", "heating"],
                  rules="Баня — до 23:00. Мангал только во дворе. Можно с животными по договорённости.",
                  checkin_instructions="Ворота откроет сторож Эрлан, телефон пришлю после оплаты.",
                  photos=_photos("p4", 3), price_daily=8000, price_weekend=9500, included_guests=6,
                  extra_guest_fee=700, deposit=3000)
    p4.cancellation_policy = "strict"
    p4.checkin_time, p4.checkout_time, p4.city = "15:00", "11:00", "Чолпон-Ата"
    db.add_all([p1, p2, p3, p4])
    db.flush()

    db.add_all([
        Listing(property_id=p1.id, title="Квартира посуточно в центре, 1 комната", formats=["daily", "overnight"]),
        Listing(property_id=p1.id, title="Квартира почасово в центре", formats=["hourly", "day"]),
        Listing(property_id=p2.id, title="Студия посуточно, 7 мкр, мгновенное бронирование", formats=["daily"]),
        Listing(property_id=p3.id, title="2-комн. квартира посуточно, Асанбай", formats=["daily"]),
        Listing(property_id=p4.id, title="Коттедж на Иссык-Куле, Чолпон-Ата", formats=["daily"]),
    ])
    # Цены: повышенный спрос на одну дату, новогодние праздники, летний сезон у коттеджа.
    ny = date(today.year if today.month < 12 or today.day < 31 else today.year + 1, 12, 31)
    db.add_all([
        PriceRule(property_id=p1.id, kind="date", start_date=today + timedelta(days=6),
                  end_date=today + timedelta(days=6), price=3500, label="Повышенный спрос"),
        PriceRule(property_id=p1.id, kind="holiday", start_date=ny, end_date=ny + timedelta(days=1), price=4500,
                  label="Новый год"),
        PriceRule(property_id=p4.id, kind="holiday", start_date=ny, end_date=ny + timedelta(days=2), price=15000,
                  label="Новый год"),
        PriceRule(property_id=p4.id, kind="season", start_date=date(ny.year + 1, 7, 1),
                  end_date=date(ny.year + 1, 8, 31), price=12000, label="Лето"),
    ])
    db.flush()
    listings = {p.id: [x for x in p.listings] for p in (p1, p2, p3, p4)}

    def add_booking(prop: Property, start_day: int, nights: int, status: str, who: User | None, name: str,
                    phone: str, source: str = "lalafo", paid: int = 0, deposit_paid: bool = False,
                    fmt: str = "daily", start: time | None = None, hours: int = 0, guests: int = 2) -> Booking:
        d = today + timedelta(days=start_day)
        if fmt == "daily":
            s = local_at(d, parse_hhmm(prop.checkin_time))
            e = local_at(d + timedelta(days=nights), parse_hhmm(prop.checkout_time))
        else:
            s = local_at(d, start)
            e = s + timedelta(hours=hours)
        from .services.pricing import quote
        q = quote(prop, prop.price_rules, fmt, s, e, guests)
        b = Booking(code=new_code(db), property_id=prop.id, listing_id=listings[prop.id][0].id if who else None,
                    guest_id=who.id if who else None, format=fmt, start_at=s, end_at=e, guests=guests,
                    guest_name=name, guest_phone=phone, status=status, total=q.total, deposit=q.deposit if who else 0,
                    source=source, created_at=s - timedelta(days=5) if s < now else now - timedelta(hours=3),
                    deposit_status="DUE" if who and q.deposit else "NONE", cleaned=status == "COMPLETED")
        b.items = [BookingPriceItem(label=x.label, amount=x.amount, kind=x.kind) for x in q.lines]
        if status == "PENDING":
            b.expires_at = now + timedelta(minutes=30)
        db.add(b)
        db.flush()
        b.history = [BookingStatusHistory(from_status=None, to_status="PENDING", created_at=b.created_at)]
        if status != "PENDING":
            b.history.append(BookingStatusHistory(from_status="PENDING", to_status=status, created_at=b.created_at))
        if paid:
            b.payments.append(Payment(kind="rental", method="mbank", amount=min(paid, b.total), status="succeeded",
                                      note="SIM", created_at=b.created_at))
        if deposit_paid and b.deposit:
            b.payments.append(Payment(kind="deposit", method="mbank", amount=b.deposit, status="succeeded",
                                      note="SIM", created_at=b.created_at))
        recalc_payment_status(b)
        return b

    t1, t2, t3, t4 = others
    # Объект 1: прошлые проживания с отзывами, текущие брони, почасовая бронь, закрытые даты
    r1 = add_booking(p1, -30, 3, "COMPLETED", t1, t1.name, t1.phone, paid=10**6)
    r2 = add_booking(p1, -20, 2, "COMPLETED", t2, t2.name, t2.phone, paid=10**6)
    add_booking(p1, -12, 2, "COMPLETED", guest, guest.name, guest.phone, paid=10**6)  # отзыв можно оставить в демо
    add_booking(p1, 1, 0, "CONFIRMED", None, "Гость без брони", "+996 550 000 111", source="walk_in", paid=10**6,
                fmt="hourly", start=time(15), hours=3)
    add_booking(p1, 2, 2, "CONFIRMED", None, "Азамат", "+996 555 777 888", source="phone", paid=10**6)
    add_booking(p1, 9, 3, "PENDING", t3, t3.name, t3.phone)
    db.add(AvailabilityBlock(property_id=p1.id, start_at=local_at(today + timedelta(days=20), time(14)),
                             end_at=local_at(today + timedelta(days=22), time(12)), reason="Косметический ремонт"))
    # Объект 2
    r3 = add_booking(p2, -15, 4, "COMPLETED", t4, t4.name, t4.phone, paid=10**6)
    add_booking(p2, 5, 2, "CONFIRMED", t1, t1.name, t1.phone, paid=10**6, deposit_paid=True)
    # Заезд прошёл, а хозяин не отметил итог — система предложит закрыть бронь
    add_booking(p2, -2, 1, "CONFIRMED", t2, t2.name, t2.phone, paid=10**6)
    # Объект 3: гость сейчас живёт, оплачено частично
    r4 = add_booking(p3, -25, 2, "COMPLETED", t2, t2.name, t2.phone, paid=10**6, guests=3)
    add_booking(p3, -1, 3, "CHECKED_IN", t3, t3.name, t3.phone, paid=3500, deposit_paid=True, guests=3)
    # Объект 4: будущая бронь с предоплатой
    r5 = add_booking(p4, -40, 2, "COMPLETED", t4, t4.name, t4.phone, paid=10**6, guests=6)
    add_booking(p4, 14, 3, "CONFIRMED", t2, t2.name, t2.phone, paid=8000, guests=5)

    for b, rating, review_text, reply in [
        (r1, 5, "Чисто, тепло, всё как на фото. Хозяин ответил за пять минут и встретил вовремя.",
         "Спасибо, Тимур! Приезжайте ещё."),
        (r2, 4, "Отличное расположение. Немного шумно с улицы, но окна хорошие.", ""),
        (r3, 5, "Бронь подтвердилась сразу, удобно. Студия маленькая, но уютная.", ""),
        (r4, 5, "Ездили втроём по работе — места хватило всем, рядом магазины.", "Рады, что понравилось!"),
        (r5, 4, "Баня отличная, до озера правда 5 минут. Зимой очень тихо.", ""),
    ]:
        db.add(Review(booking_id=b.id, property_id=b.property_id, author_id=b.guest_id, rating=rating, text=review_text,
                      owner_reply=reply, created_at=b.end_at))

    conv = Conversation(property_id=p1.id, listing_id=listings[p1.id][0].id, guest_id=guest.id, host_id=host.id)
    db.add(conv)
    db.flush()
    db.add_all([
        Message(conversation_id=conv.id, kind="bot", text="Здравствуйте! Я Lala AI, отвечаю за хозяина "
                "«Уютная квартира в центре». Спросите про свободные даты, цену, адрес или заселение. "
                "Чтобы написать хозяину лично, нажмите «Позвать хозяина».", created_at=now - timedelta(days=13)),
        Message(conversation_id=conv.id, sender_id=guest.id, kind="text", text="Можно ли с ребёнком?",
                created_at=now - timedelta(days=13)),
        Message(conversation_id=conv.id, sender_id=host.id, kind="text", text="Да, конечно, есть детская кроватка.",
                created_at=now - timedelta(days=13)),
    ])
    ensure_default_templates(db, host.id)
    db.commit()


def wipe(db: Session) -> None:
    """Удалить все данные (структура таблиц остаётся)."""
    keep = {"learned_phrases", "ai_questions", "alembic_version"}  # знания Lala AI переживают сброс демо
    tables = [t for t in Base.metadata.sorted_tables if t.name not in keep]
    if db.get_bind().dialect.name == "postgresql":
        names = ", ".join(t.name for t in tables)
        db.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    else:
        for table in reversed(tables):
            db.execute(table.delete())
    db.commit()


def seed_if_empty(db: Session) -> bool:
    if db.scalar(select(User.id).limit(1)) is not None:
        return False
    seed(db)
    return True


def main() -> None:
    from .db import SessionLocal, engine
    parser = argparse.ArgumentParser(description="Демо-данные Lala")
    parser.add_argument("--reset", action="store_true", help="удалить все данные и создать заново")
    args = parser.parse_args()
    with SessionLocal() as db:
        if args.reset:
            wipe(db)
        print("Демо-данные созданы" if seed_if_empty(db) else "База уже заполнена (используйте --reset)")
    engine.dispose()


if __name__ == "__main__":
    main()
