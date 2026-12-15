"""Сквозной сценарий демо из ТЗ (21 шаг) в настоящем браузере.

Запуск: сервер на http://localhost:8000 с чистой базой (SEED_DEMO=1), затем
    pip install playwright && playwright install chromium
    python tests_e2e/demo_scenario.py
Скриншоты сохраняются в tests_e2e/out/.
"""
import datetime
import os
import re

from playwright.sync_api import sync_playwright

BASE=os.environ.get("BASE_URL", "http://localhost:8000/")
OUT=os.path.join(os.path.dirname(__file__), "out")
os.makedirs(OUT, exist_ok=True)
errs=[]
def watch(pg,name):
    pg.on("pageerror", lambda e: errs.append(f"{name} pageerror: {e}"))
    # Внешние фото (Pexels) могут не грузиться без интернета — интерфейс подменяет их иллюстрациями.
    pg.on("console", lambda m: m.type=="error" and "Failed to load resource: net::" not in m.text and errs.append(f"{name} console: {m.text}"))
def shot(pg,n): pg.screenshot(path=os.path.join(OUT, f"{n}.png"), full_page=False)
with sync_playwright() as p:
    b=p.chromium.launch()
    g=b.new_context(viewport={"width":1366,"height":900}).new_page(); watch(g,"guest")
    h=b.new_context(viewport={"width":1366,"height":900}).new_page(); watch(h,"host")
    # 1-2 каталог
    g.goto(BASE); g.wait_for_selector(".lcard"); shot(g,"01-search"); print("1 cards:", g.locator(".lcard").count())
    # логин гостя
    g.goto(BASE+"#/login"); g.click("text=Войти как гость"); g.wait_for_selector(".lcard"); print("2 logged guest")
    # 3 открыть объект
    g.click(".lcard >> nth=0"); g.wait_for_selector("#cal .day[data-date]"); shot(g,"03-listing")
    # 4 выбрать даты: первые две подряд свободные ночи после 12-го дня
    days=g.eval_on_selector_all("#cal .day.available","e=>e.map(x=>x.dataset.date)")
    today=datetime.date.today()
    target=[d for d in days if d>=str(today+datetime.timedelta(days=12))]
    d1=target[0]; g.click(f'#cal .day[data-date="{d1}"]'); g.click(f'#cal .day[data-date="{d1}"] >> xpath=following::button[1]')
    g.wait_for_selector("#panel .lines"); shot(g,"05-quote"); total=g.inner_text("#panel .lines tr.total"); print("5 quote:", total.replace("\n"," "))
    # 6 заявка
    g.click("#book"); g.wait_for_selector("#form"); shot(g,"06-checkout"); g.click("#submit")
    g.wait_for_url(re.compile(r".*#/booking/\d+.*")); g.wait_for_selector(".protect"); shot(g,"06b-pending")
    bid=re.search(r"#/booking/(\d+)",g.url).group(1); print("6 booking", bid, g.inner_text(".protect")[:60])
    # 7-9 хозяин
    h.goto(BASE+"#/login"); h.click("text=Войти как хозяин"); h.wait_for_selector(".lcard")
    h.goto(BASE+"#/host"); h.wait_for_selector(".tiles"); shot(h,"08-host-overview"); print("8 requests tile:", h.inner_text(".tile >> nth=0")[:80].replace("\n"," "))
    h.goto(BASE+f"#/host/bookings/{bid}"); h.wait_for_selector("[data-act=confirm]"); h.click("[data-act=confirm]"); h.wait_for_selector("#payreq"); print("9 confirmed")
    # 10 запрос оплаты
    h.click("#payreq"); h.click(".sheet #send"); h.wait_for_selector("text=Запрос отправлен гостю"); shot(h,"10-host-booking"); print("10 payment requested")
    # 11-12 гость оплачивает (синхронизация через опрос/перезагрузку)
    g.goto(BASE+f"#/booking/{bid}"); g.wait_for_selector("[data-pay]")
    g.click('[data-pay][data-ok="0"] >> nth=0'); g.wait_for_timeout(600); print("12a failed payment ->", g.inner_text(".row >> nth=1")[:40].replace("\n"," "))
    while g.locator('[data-pay][data-ok="1"]').count():
        g.click('[data-pay][data-ok="1"] >> nth=0'); g.wait_for_timeout(700)
    shot(g,"13-confirmed"); print("13 status:", g.inner_text(".protect")[:60].replace("\n"," "))
    # 14 ics
    with g.expect_download() as dl: g.click("text=Добавить в календарь")
    ics=open(dl.value.path()).read(); print("14 ics ok:", "BEGIN:VEVENT" in ics)
    # 15 календарь хозяина
    h.goto(BASE+"#/host/calendar"); h.wait_for_selector(".mcal"); shot(h,"15-host-calendar"); print("15 booked cells:", h.locator(".mcal td.booked").count())
    # 16-17 повторная бронь того же периода другим гостем
    o=b.new_context(viewport={"width":1366,"height":900}).new_page(); watch(o,"other")
    o.goto(BASE+"#/login"); o.click("summary:has-text('Регистрация')"); o.fill("#reg [name=name]","Тест Двойник"); o.fill("#reg [name=phone]","+996 700 999 888"); o.fill("#reg [name=email]","double@demo.kg"); o.fill("#reg [name=password]","password123"); o.click("#reg button"); o.wait_for_selector(".lcard")
    o.goto(BASE+f"#/l/1?check_in={d1}&check_out={(datetime.date.fromisoformat(d1)+datetime.timedelta(days=2)).isoformat()}&guests=1&format=daily"); o.wait_for_selector("#panel .alert.warn"); shot(o,"17-double"); print("17 double:", o.inner_text("#panel .alert.warn"))
    # 18 ручная бронь из календаря хозяина
    h.goto(BASE+"#/host/calendar"); h.wait_for_selector(".mcal")
    free=h.eval_on_selector_all('.mcal td.available button[data-p="1"]',"e=>e.map(x=>x.dataset.date)")
    m=free[-3]; h.click(f'.mcal button[data-p="1"][data-date="{m}"]'); h.click(f'.mcal button[data-p="1"][data-date="{m}"]'); h.click(".sheet #a1"); h.fill(".sheet [name=total]","2200"); h.click(".sheet .btn:has-text('Сохранить бронь')"); h.wait_for_selector("text=Бронь добавлена"); print("18 manual on", m)
    # 19 гость видит
    o.goto(BASE+"#/l/1"); o.wait_for_selector("#cal .day[data-date]")
    st=o.eval_on_selector(f'#cal .day[data-date="{m}"]',"e=>e ? e.className : 'n/a'") if o.locator(f'#cal .day[data-date="{m}"]').count() else "другой месяц"
    print("19 guest sees:", st)
    # 20-21 цена выходных
    h.goto(BASE+"#/host/properties/1"); h.wait_for_selector("#pf"); h.fill("[name=price_weekend]","3400"); h.click("#pf button.btn:has-text('Сохранить')"); h.wait_for_selector("text=Сохранено")
    fri=today+datetime.timedelta(days=(4-today.weekday())%7+7)
    q=o.evaluate("""async (d)=>{const r=await fetch('/api/listings/1/quote',{method:'POST',headers:{'Content-Type':'application/json','X-Requested-With':'lala'},body:JSON.stringify({format:'daily',date:d,nights:1,guests:1})});return r.json()}""", fri.isoformat())
    print("21 friday price:", q.get("lines",[{}])[0], q.get("available"))
    # мобильная версия
    mob=b.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True).new_page(); watch(mob,"mobile")
    mob.goto(BASE); mob.wait_for_selector(".lcard"); shot(mob,"m1-search")
    mob.goto(BASE+"#/l/1"); mob.wait_for_selector("#cal .day[data-date]"); shot(mob,"m2-listing")
    print("ERRORS:", errs)
    assert not errs, errs
