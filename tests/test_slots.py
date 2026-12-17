from datetime import date, datetime
from tools import compute_free_slots, TIMEZONE


def t(day, hour):
    return datetime(day.year, day.month, day.day, hour, tzinfo=TIMEZONE)


MONDAY = date(2030, 1, 7)
LONG_AGO = datetime(2000, 1, 1, tzinfo=TIMEZONE)


def test_empty_day_offers_every_slot_that_fits():
    # 2-hour job, open 9-17: last start is 15:00
    assert compute_free_slots(MONDAY, 120, [], LONG_AGO) == [
        "09:00", "10:00", "11:00", "12:00", "13:00", "14:00", "15:00"]


def test_booked_time_is_blocked():
    busy = [(t(MONDAY, 10), t(MONDAY, 12))]
    slots = compute_free_slots(MONDAY, 120, busy, LONG_AGO)
    assert "09:00" not in slots   # 9-11 overlaps 10-12
    assert "10:00" not in slots and "11:00" not in slots
    assert "12:00" in slots       # starts exactly when the booking ends


def test_closed_on_sunday():
    assert compute_free_slots(date(2030, 1, 6), 120, [], LONG_AGO) == []


def test_past_slots_not_offered():
    assert compute_free_slots(MONDAY, 60, [], t(MONDAY, 14)) == ["15:00", "16:00"]
