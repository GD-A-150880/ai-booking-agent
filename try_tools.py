"""Try the booking tools by hand, without AI."""
from datetime import date, timedelta
from tools import (list_services, check_available_slots, book_appointment, find_bookings,
                   cancel_appointment, reschedule_appointment)

# Next weekday that isn't Sunday
day = date.today() + timedelta(days=1)
if day.weekday() == 6:
    day += timedelta(days=1)
d = day.isoformat()

print("1. Services:", list_services())
slots = check_available_slots(d, "Deep Clean")
print("2. Free Deep Clean slots on", d, ":", slots)

booking = book_appointment("Test Customer", "+15125550100", "Deep Clean", d, slots["available"][0])
print("3. Booked:", booking)
print("4. Slots after booking:", check_available_slots(d, "Deep Clean")["available"])
print("5. Find by phone:", find_bookings("+15125550100"))
new_time = check_available_slots(d, "Deep Clean", exclude_id=booking["appointment_id"])["available"][-1]
print("5b. Reschedule to", new_time, ":", reschedule_appointment(booking["appointment_id"], "+15125550100", d, new_time))
print("5c. Find after reschedule:", find_bookings("+15125550100"))
print("6. Wrong phone can't cancel:", cancel_appointment(booking["appointment_id"], "+10000000000"))
print("7. Cancel:", cancel_appointment(booking["appointment_id"], "+15125550100"))
