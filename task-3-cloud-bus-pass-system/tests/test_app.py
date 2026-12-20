"""Automated tests: run with  python -m pytest tests/ -v
(or simply: python tests/test_app.py)"""
import os
import re
import sys
import tempfile
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["DATABASE_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")

import app as bus_app  # noqa: E402

client = bus_app.app.test_client()
TOMORROW = (date.today() + timedelta(days=1)).isoformat()


def book(route_id=1, seats=2, phone="9876543210", extra=None):
    data = {"passenger_name": "Test Passenger", "phone": phone,
            "date": TOMORROW, "seats": seats}
    if extra:
        data.update(extra)
    return client.post(f"/book/{route_id}", data=data)


def extract(html):
    ticket = re.search(r"BP-[0-9A-F]{8}", html).group(0)
    code = re.search(r"Verification code: <span class=\"big\">(\d{6})</span>", html).group(1)
    return ticket, code


def test_health():
    r = client.get("/health")
    assert r.status_code == 200 and r.get_json()["status"] == "healthy"


def test_booking_server_side_fare_ignores_tampered_price():
    # Route 1 fare is Rs.120; client tries to pay Rs.1 -> must be ignored.
    r = book(seats=2, extra={"fare": 1, "total_fare": 1})
    html = r.get_data(as_text=True)
    assert "Booking Confirmed" in html
    assert "₹240" in html  # 120 x 2, computed on server


def test_overbooking_prevented():
    # Route 6 has 36 seats. Fill it in chunks of 10, then one more must fail.
    for _ in range(3):
        assert "Booking Confirmed" in book(route_id=6, seats=10).get_data(as_text=True)
    assert "Booking Confirmed" in book(route_id=6, seats=6).get_data(as_text=True)
    r = book(route_id=6, seats=1)
    html = r.get_data(as_text=True)
    assert "Booking Confirmed" not in html and "Only 0 seat(s) left" in html


def test_retrieve_and_verify_and_wrong_code_rejected():
    html = book(seats=1).get_data(as_text=True)
    ticket, code = extract(html)

    r = client.post("/retrieve", data={"ticket_id": ticket, "phone": "9876543210"})
    assert ticket in r.get_data(as_text=True)

    r = client.post("/retrieve", data={"ticket_id": ticket, "phone": "1111111111"})
    assert "No booking found" in r.get_data(as_text=True)

    r = client.post("/verify", data={"ticket_id": ticket, "verification_code": code})
    assert "VALID TICKET" in r.get_data(as_text=True)

    wrong = "000000" if code != "000000" else "111111"
    r = client.post("/verify", data={"ticket_id": ticket, "verification_code": wrong})
    assert "INVALID" in r.get_data(as_text=True)


def test_cancel_restores_seats():
    before = next(r for r in client.get(f"/api/routes?date={TOMORROW}").get_json() if r["id"] == 1)["seats_available"]
    html = book(seats=3).get_data(as_text=True)
    ticket, code = extract(html)
    mid = next(r for r in client.get(f"/api/routes?date={TOMORROW}").get_json() if r["id"] == 1)["seats_available"]
    assert mid == before - 3
    r = client.post("/cancel", data={"ticket_id": ticket, "verification_code": code})
    assert "Booking cancelled" in r.get_data(as_text=True)
    after = next(r for r in client.get(f"/api/routes?date={TOMORROW}").get_json() if r["id"] == 1)["seats_available"]
    assert after == before
    r = client.post("/verify", data={"ticket_id": ticket, "verification_code": code})
    assert "CANCELLED" in r.get_data(as_text=True)


if __name__ == "__main__":
    for name, fn in sorted(dict(globals()).items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("All tests passed.")
