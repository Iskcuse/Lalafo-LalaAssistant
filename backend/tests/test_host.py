

def test_anyone_can_list_property_and_see_money(guest):
    body = {"name": "Квартира у парка", "kind": "apartment", "city": "Бишкек", "district": "Центр",
            "address": "ул. Токтогула, 100", "rooms": 2, "capacity": 4, "price_daily": 3000, "price_weekend": 0,
            "deposit": 0, "description": "", "rules": "", "checkin_time": "14:00", "checkout_time": "12:00"}
    p = guest.post("/api/host/properties", body).json()
    assert p["name"] == "Квартира у парка" and p["photos"]
    found = guest.get("/api/listings?q=парка").json()
    assert "парка" in str(found)
    m = guest.get("/api/host/money").json()
    assert m["balance"] == 0 and m["items"]["held"] == []
    for i in range(2):
        guest.post("/api/host/properties", {**body, "name": f"Ещё {i}"})
    assert guest.post("/api/host/properties", {**body, "name": "Лишняя"}).status_code == 409
