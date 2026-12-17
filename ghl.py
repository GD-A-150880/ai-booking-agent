"""GoHighLevel calendar: read busy times, book, find and cancel appointments through the GHL API."""
import os
from datetime import datetime, timezone

from zoneinfo import ZoneInfo

import httpx

BASE = "https://services.leadconnectorhq.com"
CAL_VERSION = "2021-04-15"
CONTACT_VERSION = "2021-07-28"
# Some GHL endpoints return times without a timezone; those are in the sub-account's timezone
LOCATION_TZ = ZoneInfo(os.getenv("GHL_TIMEZONE", "America/Chicago"))


def _location():
    return os.environ["GHL_LOCATION_ID"]


def _calendar():
    return os.environ["GHL_CALENDAR_ID"]


def _request(method, path, version, **kwargs):
    headers = {"Authorization": f"Bearer {os.environ['GHL_TOKEN']}", "Version": version, "Accept": "application/json"}
    response = httpx.request(method, BASE + path, headers=headers, timeout=20, **kwargs)
    if response.status_code >= 400:
        # Show GHL's own error message, so problems are easy to fix
        raise RuntimeError(f"GoHighLevel API error {response.status_code}: {response.text[:300]}")
    return response.json()


def _ms(dt):
    return str(int(dt.timestamp() * 1000))


def _parse(value):
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=LOCATION_TZ)


def _is_active(event):
    status = (event.get("appointmentStatus") or event.get("status") or "").lower()
    return status not in ("cancelled", "invalid", "noshow")


def busy_times(start, end, exclude_id=None):
    """Appointments and blocked time on the GHL calendar between two datetimes."""
    params = {"locationId": _location(), "calendarId": _calendar(), "startTime": _ms(start), "endTime": _ms(end)}
    events = _request("GET", "/calendars/events", CAL_VERSION, params=params).get("events", [])
    try:
        events += _request("GET", "/calendars/blocked-slots", CAL_VERSION, params=params).get("events", [])
    except RuntimeError as err:
        print("Could not read blocked slots:", err)  # appointments still protect against double booking
    return [(_parse(e["startTime"]), _parse(e["endTime"])) for e in events
            if _is_active(e) and (exclude_id is None or e.get("id") != exclude_id)]


def _contact_by_phone(phone):
    data = _request("GET", "/contacts/search/duplicate", CONTACT_VERSION,
                    params={"locationId": _location(), "number": phone})
    return data.get("contact")


def book(customer_name, phone, service_name, start, end):
    """Create or update the contact, then create the appointment. Returns the GHL appointment ID."""
    first, _, last = customer_name.strip().partition(" ")
    contact = _request("POST", "/contacts/upsert", CONTACT_VERSION, json={
        "locationId": _location(), "firstName": first, "lastName": last,
        "phone": phone, "source": "AI Booking Agent",
    })["contact"]
    appointment = _request("POST", "/calendars/events/appointments", CAL_VERSION, json={
        "calendarId": _calendar(),
        "locationId": _location(),
        "contactId": contact["id"],
        "startTime": start.isoformat(),
        "endTime": end.isoformat(),
        "title": f"{service_name} - {customer_name.strip()}",
        "appointmentStatus": "confirmed",
        # We already checked availability ourselves (service lengths differ from the calendar's slot length)
        "ignoreFreeSlotValidation": True,
    })
    return appointment.get("id") or appointment.get("appointment", {}).get("id")


def find_bookings(phone, tz):
    """Upcoming active appointments on our calendar for a phone number."""
    contact = _contact_by_phone(phone)
    if not contact:
        return []
    events = _request("GET", f"/contacts/{contact['id']}/appointments", CONTACT_VERSION).get("events", [])
    now = datetime.now(timezone.utc)
    bookings = []
    for e in events:
        start = _parse(e["startTime"])
        if e.get("calendarId") == _calendar() and _is_active(e) and start > now:
            local = start.astimezone(tz)
            bookings.append({"appointment_id": e["id"], "service": (e.get("title") or "").split(" - ")[0],
                             "date": local.strftime("%Y-%m-%d"), "time": local.strftime("%H:%M")})
    return sorted(bookings, key=lambda b: (b["date"], b["time"]))


def cancel(appointment_id, phone, tz):
    """Cancel only if the appointment belongs to this phone number."""
    if appointment_id not in [b["appointment_id"] for b in find_bookings(phone, tz)]:
        return False
    _request("PUT", f"/calendars/events/appointments/{appointment_id}", CAL_VERSION,
             json={"appointmentStatus": "cancelled"})
    return True


def move(appointment_id, start, end):
    """Move an appointment to a new time. It stays the same GHL appointment, so reschedule workflows fire."""
    _request("PUT", f"/calendars/events/appointments/{appointment_id}", CAL_VERSION, json={
        "startTime": start.isoformat(), "endTime": end.isoformat(), "ignoreFreeSlotValidation": True,
    })
