"""Google Calendar: read busy times, book, find, move and cancel appointments with a service account."""
import json
import os
import re
from datetime import datetime, timedelta, timezone

from google.oauth2 import service_account
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/calendar"]
_service = None


def _api():
    """Connect with the service account key: GOOGLE_KEY_JSON (the file's contents, for Railway)
    or GOOGLE_KEY_FILE (a path, for local use)."""
    global _service
    if _service is None:
        if os.getenv("GOOGLE_KEY_JSON"):
            creds = service_account.Credentials.from_service_account_info(
                json.loads(os.environ["GOOGLE_KEY_JSON"]), scopes=SCOPES)
        else:
            creds = service_account.Credentials.from_service_account_file(
                os.getenv("GOOGLE_KEY_FILE", "google-key.json"), scopes=SCOPES)
        _service = build("calendar", "v3", credentials=creds, cache_discovery=False)
    return _service


def _calendar():
    return os.environ["GOOGLE_CALENDAR_ID"]


def _phone(phone):
    """Keep only digits and +, so '+1 (512) 555-0100' and '+15125550100' match."""
    return re.sub(r"[^\d+]", "", phone)


def _when(value, tz):
    """Event start/end: timed events have dateTime, all-day events have date."""
    if "dateTime" in value:
        return datetime.fromisoformat(value["dateTime"].replace("Z", "+00:00"))
    d = datetime.fromisoformat(value["date"])
    return d.replace(tzinfo=tz)


def busy_times(start, end, exclude_id=None):
    """Every event on the calendar between two datetimes, including ones added by hand."""
    items = _api().events().list(
        calendarId=_calendar(), timeMin=start.isoformat(), timeMax=end.isoformat(),
        singleEvents=True, orderBy="startTime").execute().get("items", [])
    return [(_when(e["start"], start.tzinfo), _when(e["end"], start.tzinfo)) for e in items
            if e.get("status") != "cancelled" and e.get("transparency") != "transparent"
            and (exclude_id is None or e["id"] != exclude_id)]


def book(customer_name, phone, service_name, start, end):
    """Create the event. The phone is stored privately on it so we can find the booking later."""
    event = _api().events().insert(calendarId=_calendar(), body={
        "summary": f"{service_name} - {customer_name.strip()}",
        "description": f"Customer: {customer_name.strip()}\nPhone: {phone}\nBooked by the AI booking agent",
        "start": {"dateTime": start.isoformat()},
        "end": {"dateTime": end.isoformat()},
        "extendedProperties": {"private": {"phone": _phone(phone), "service": service_name}},
    }).execute()
    return event["id"]


def _phone_variants(phone):
    """The same number as it may have been saved: +15125550147, 15125550147 or 5125550147.
    Older bookings were saved without the country code, so we look for every form."""
    p = _phone(phone)
    digits = p.lstrip("+")
    return list(dict.fromkeys([p, digits, digits[-10:]]))
    # ponytail: last-10-digits fallback assumes US-style numbers; fine for this demo business


def find_bookings(phone, tz):
    """Upcoming bookings made for this phone number."""
    items = {}
    for variant in _phone_variants(phone):
        for e in _api().events().list(
            calendarId=_calendar(), privateExtendedProperty=f"phone={variant}",
            timeMin=datetime.now(timezone.utc).isoformat(), singleEvents=True, orderBy="startTime",
        ).execute().get("items", []):
            items[e["id"]] = e
    bookings = []
    for e in sorted(items.values(), key=lambda e: e["start"].get("dateTime", e["start"].get("date", ""))):
        if e.get("status") == "cancelled":
            continue
        start = _when(e["start"], tz).astimezone(tz)
        service = e.get("extendedProperties", {}).get("private", {}).get("service") \
            or (e.get("summary") or "").split(" - ")[0]
        bookings.append({"appointment_id": e["id"], "service": service,
                         "date": start.strftime("%Y-%m-%d"), "time": start.strftime("%H:%M")})
    return bookings


def cancel(appointment_id, phone, tz):
    """Cancel only if the event belongs to this phone number."""
    if appointment_id not in [b["appointment_id"] for b in find_bookings(phone, tz)]:
        return False
    _api().events().delete(calendarId=_calendar(), eventId=appointment_id).execute()
    return True


def move(appointment_id, start, end):
    """Move the same event to a new time."""
    _api().events().patch(calendarId=_calendar(), eventId=appointment_id, body={
        "start": {"dateTime": start.isoformat()}, "end": {"dateTime": end.isoformat()},
    }).execute()
