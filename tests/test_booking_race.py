"""Two customers try to book the same slot at the same moment: only one may get it."""
import threading
import time as time_module
from types import SimpleNamespace

import tools


def fake_calendar():
    booked = []

    def busy_times(start, end, exclude_id=None):
        return [(s, e) for i, s, e in booked if i != exclude_id]

    def book(customer_name, phone, service_name, start, end):
        time_module.sleep(0.2)  # a slow calendar API makes the race easy to hit without the lock
        booked.append((f"id{len(booked)}", start, end))
        return f"id{len(booked) - 1}"

    return SimpleNamespace(busy_times=busy_times, book=book), booked


def test_only_one_of_two_simultaneous_bookings_succeeds(monkeypatch):
    calendar, booked = fake_calendar()
    monkeypatch.setattr(tools, "CALENDAR", calendar)
    service = tools.SERVICES[0]["name"]
    results = []

    def customer(name, phone):
        results.append(tools.book_appointment(name, phone, service, "2030-01-07", "10:00"))

    threads = [threading.Thread(target=customer, args=("Ann", "5125550101")),
               threading.Thread(target=customer, args=("Bob", "5125550102"))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(booked) == 1
    assert sum(1 for r in results if r.get("booked")) == 1
    loser = next(r for r in results if not r.get("booked"))
    assert "just booked by someone else" in loser["error"]
    assert "10:00" not in loser["available"]


def test_calendar_failure_is_never_confirmed(monkeypatch):
    def broken_book(*args):
        raise RuntimeError("401 token expired")
    monkeypatch.setattr(tools, "CALENDAR", SimpleNamespace(busy_times=lambda *a: [], book=broken_book))
    try:
        result = tools.book_appointment("Ann", "5125550101", tools.SERVICES[0]["name"], "2030-01-07", "10:00")
    except RuntimeError:
        result = None  # the agent catches this and tells the customer; it never returns booked=True
    assert not (result or {}).get("booked")
