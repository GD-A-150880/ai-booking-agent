"""Booking tools. The AI agent calls these functions. Business details come from business.json."""
import json
import os
import re
import threading
from datetime import datetime, timedelta, date as date_type
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from supabase import create_client

import ghl
import google_cal

load_dotenv()

# Where appointments live: "ghl" (GoHighLevel), "google" (Google Calendar) or "supabase" (built-in Postgres).
# Only the chosen calendar's keys are needed in .env.
CALENDAR_PROVIDER = os.getenv("CALENDAR_PROVIDER", "supabase").lower()
# External calendars share the same functions: busy_times, book, find_bookings, cancel, move
CALENDAR = {"ghl": ghl, "google": google_cal}.get(CALENDAR_PROVIDER)

# Business details, hours and services all come from business.json
BUSINESS = json.loads(Path(__file__).with_name("business.json").read_text(encoding="utf-8"))
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
TIMEZONE = ZoneInfo(BUSINESS["timezone"])
OPEN_HOUR, CLOSE_HOUR = BUSINESS["open_hour"], BUSINESS["close_hour"]
OPEN_DAYS = {DAY_NAMES.index(d[:3].title()) for d in BUSINESS["open_days"]}
SERVICES = BUSINESS["services"]
SLOT_STEP_MINUTES = 60                   # offer start times every hour

# GHL sends some times without a timezone; they are in the sub-account's timezone
ghl.LOCATION_TZ = ZoneInfo(os.getenv("GHL_TIMEZONE", BUSINESS["timezone"]))



def normalize_phone(phone: str) -> str:
    """Put every phone number in one format (+15125550147) before any lookup or booking,
    so "(512) 555-0147", "512-555-0147" and "+1 512 555 0147" all match the same customer.
    Numbers typed without a country code get the business's code (business.json "country_code", default 1)."""
    digits = re.sub(r"\D", "", phone)
    if phone.strip().startswith("+"):
        return "+" + digits
    if digits.startswith("00"):
        return "+" + digits[2:]
    code = str(BUSINESS.get("country_code", "1"))
    if code == "1" and len(digits) == 11 and digits.startswith("1"):
        return "+" + digits
    return f"+{code}{digits.lstrip('0')}"


# One booking or reschedule at a time, so two customers can't grab the same slot in the same second.
# ponytail: in-process lock works because the app runs as one server; use a database lock if it ever runs on several
BOOKING_LOCK = threading.Lock()
TAKEN = "{time} on {date} was just booked by someone else."

_db = None


def db():
    """Connect to Supabase the first time it's needed."""
    global _db
    if _db is None:
        _db = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    return _db


# ---------- Pure logic (no database, easy to test) ----------

def compute_free_slots(day, duration_minutes, busy, now):
    """Return free start times ("HH:MM") on `day` for a job of `duration_minutes`.

    busy: list of (start, end) datetimes already booked.
    now: current time, so past slots are never offered.
    """
    if day.weekday() not in OPEN_DAYS:
        return []
    opening = datetime(day.year, day.month, day.day, OPEN_HOUR, tzinfo=TIMEZONE)
    closing = datetime(day.year, day.month, day.day, CLOSE_HOUR, tzinfo=TIMEZONE)
    length = timedelta(minutes=duration_minutes)
    slots = []
    start = opening
    while start + length <= closing:
        end = start + length
        overlaps = any(start < b_end and end > b_start for b_start, b_end in busy)
        if start > now and not overlaps:
            slots.append(start.strftime("%H:%M"))
        start += timedelta(minutes=SLOT_STEP_MINUTES)
    return slots


# ---------- Helpers ----------

def _find_service(service_name):
    wanted = service_name.strip().lower()
    return next((svc for svc in SERVICES if svc["name"].lower() == wanted), None)


def _busy_times(day, exclude_id=None):
    day_start = datetime(day.year, day.month, day.day, tzinfo=TIMEZONE)
    day_end = day_start + timedelta(days=1)
    if CALENDAR:
        return CALENDAR.busy_times(day_start, day_end, exclude_id)
    rows = (db().table("appointments").select("id,start_time,end_time")
            .eq("status", "booked")
            .lt("start_time", day_end.isoformat())
            .gt("end_time", day_start.isoformat())
            .execute().data)
    return [(datetime.fromisoformat(r["start_time"]), datetime.fromisoformat(r["end_time"]))
            for r in rows if str(r["id"]) != str(exclude_id)]


def _parse_day(date_str):
    try:
        return date_type.fromisoformat(date_str)
    except ValueError:
        return None


# ---------- Tools the AI can call ----------

def list_services():
    """All services with duration and price."""
    return {"services": [{k: svc[k] for k in ("name", "duration_minutes", "price")}
                         for svc in sorted(SERVICES, key=lambda x: x["price"])]}


def check_available_slots(date, service_name, exclude_id=None):
    """Free start times on a date (YYYY-MM-DD) for a service.
    exclude_id: an appointment being rescheduled, so its own time counts as free."""
    day = _parse_day(date)
    if not day:
        return {"error": "Date must be in YYYY-MM-DD format."}
    service = _find_service(service_name)
    if not service:
        return {"error": f"Unknown service '{service_name}'. Use list_services to see options."}
    if day.weekday() not in OPEN_DAYS:
        return {"date": date, "weekday": day.strftime("%A"), "available": [], "note": "We are closed on that day."}
    slots = compute_free_slots(day, service["duration_minutes"], _busy_times(day, exclude_id),
                               datetime.now(TIMEZONE))
    return {"date": date, "weekday": day.strftime("%A"), "service": service["name"], "available": slots}


def book_appointment(customer_name, phone, service_name, date, time):
    """Book a service at date (YYYY-MM-DD) and time (HH:MM)."""
    service = _find_service(service_name)
    if not service:
        return {"error": f"Unknown service '{service_name}'."}
    with BOOKING_LOCK:
        return _book_locked(customer_name, phone, service, date, time)


def _book_locked(customer_name, phone, service, date, time):
    # Check again right before booking: the slot may have been taken since the customer saw it
    available = check_available_slots(date, service["name"])
    if "error" in available:
        return available
    if time not in available["available"]:
        return {"error": TAKEN.format(time=time, date=date), "available": available["available"]}
    day = _parse_day(date)
    hour, minute = map(int, time.split(":"))
    start = datetime(day.year, day.month, day.day, hour, minute, tzinfo=TIMEZONE)
    end = start + timedelta(minutes=service["duration_minutes"])
    if CALENDAR:
        appointment_id = CALENDAR.book(customer_name, normalize_phone(phone), service["name"], start, end)
        return {"booked": True, "appointment_id": appointment_id, "service": service["name"],
                "date": date, "time": time, "price": service["price"]}
    row = db().table("appointments").insert({
        "customer_name": customer_name.strip(),
        "phone": normalize_phone(phone),
        "service_id": service["id"],
        "start_time": start.isoformat(),
        "end_time": end.isoformat(),
    }).execute().data[0]
    return {"booked": True, "appointment_id": row["id"], "service": service["name"],
            "date": date, "time": time, "price": service["price"]}


def find_bookings(phone):
    """Upcoming booked appointments for a phone number."""
    if CALENDAR:
        return {"bookings": CALENDAR.find_bookings(normalize_phone(phone), TIMEZONE)}
    rows = (db().table("appointments").select("id,start_time,status,services(name)")
            .eq("phone", normalize_phone(phone)).eq("status", "booked")
            .gte("start_time", datetime.now(TIMEZONE).isoformat())
            .order("start_time").execute().data)
    bookings = []
    for r in rows:
        start = datetime.fromisoformat(r["start_time"]).astimezone(TIMEZONE)
        bookings.append({"appointment_id": r["id"], "service": r["services"]["name"],
                         "date": start.strftime("%Y-%m-%d"), "time": start.strftime("%H:%M")})
    return {"bookings": bookings}


def cancel_appointment(appointment_id, phone):
    """Cancel a booking. The phone must match the booking, so nobody can cancel someone else's."""
    if CALENDAR:
        if not CALENDAR.cancel(str(appointment_id), normalize_phone(phone), TIMEZONE):
            return {"error": "No active booking found with that ID and phone number."}
        return {"cancelled": True, "appointment_id": appointment_id}
    rows = (db().table("appointments").update({"status": "cancelled"})
            .eq("id", appointment_id).eq("phone", normalize_phone(phone)).eq("status", "booked")
            .execute().data)
    if not rows:
        return {"error": "No active booking found with that ID and phone number."}
    return {"cancelled": True, "appointment_id": appointment_id}


def reschedule_appointment(appointment_id, phone, date, time):
    """Move an existing booking to a new date (YYYY-MM-DD) and time (HH:MM).
    The phone must match, and the new time must be free before anything changes."""
    appointment_id = str(appointment_id)
    current = next((b for b in find_bookings(phone)["bookings"] if str(b["appointment_id"]) == appointment_id), None)
    if not current:
        return {"error": "No active booking found with that ID and phone number."}
    service = _find_service(current["service"])
    if not service:
        return {"error": f"Could not find the service '{current['service']}' for this booking."}
    with BOOKING_LOCK:
        available = check_available_slots(date, service["name"], exclude_id=appointment_id)
        if "error" in available:
            return available
        if time not in available["available"]:
            return {"error": TAKEN.format(time=time, date=date), "available": available["available"]}
        day = _parse_day(date)
        hour, minute = map(int, time.split(":"))
        start = datetime(day.year, day.month, day.day, hour, minute, tzinfo=TIMEZONE)
        end = start + timedelta(minutes=service["duration_minutes"])
        if CALENDAR:
            CALENDAR.move(appointment_id, start, end)
        else:
            db().table("appointments").update({"start_time": start.isoformat(), "end_time": end.isoformat()}) \
                .eq("id", appointment_id).eq("phone", normalize_phone(phone)).eq("status", "booked").execute()
    return {"rescheduled": True, "appointment_id": appointment_id, "service": service["name"],
            "old_date": current["date"], "old_time": current["time"],
            "date": date, "time": time, "price": service["price"]}
