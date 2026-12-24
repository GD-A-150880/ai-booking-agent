"""The AI booking agent: OpenAI decides which booking tool to call, our code runs it."""
import json
import os
from datetime import datetime, timedelta

from dotenv import load_dotenv
from openai import OpenAI

import tools

load_dotenv()
MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
MAX_TOOL_ROUNDS = 5  # stop runaway loops
_client = None


def client():
    global _client
    if _client is None:
        _client = OpenAI()
    return _client


# The Python functions the AI is allowed to call
TOOL_FUNCTIONS = {
    "list_services": tools.list_services,
    "check_available_slots": tools.check_available_slots,
    "book_appointment": tools.book_appointment,
    "find_bookings": tools.find_bookings,
    "cancel_appointment": tools.cancel_appointment,
    "reschedule_appointment": tools.reschedule_appointment,
}


def _tool(name, description, properties=None, required=None):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties or {}, "required": required or []},
    }}


# What the AI is told about each tool
TOOL_SCHEMAS = [
    _tool("list_services", "List all cleaning services with duration (minutes) and price (USD)."),
    _tool("check_available_slots", "Get free start times for a service on a date.",
          {"date": {"type": "string", "description": "YYYY-MM-DD"},
           "service_name": {"type": "string"}},
          ["date", "service_name"]),
    _tool("book_appointment", "Book an appointment. Only call after the customer has confirmed all details.",
          {"customer_name": {"type": "string"},
           "phone": {"type": "string"},
           "service_name": {"type": "string"},
           "date": {"type": "string", "description": "YYYY-MM-DD"},
           "time": {"type": "string", "description": "24-hour HH:MM, one of the available start times"}},
          ["customer_name", "phone", "service_name", "date", "time"]),
    _tool("find_bookings", "Find a customer's upcoming bookings by phone number.",
          {"phone": {"type": "string"}}, ["phone"]),
    _tool("cancel_appointment", "Cancel a booking. Needs the appointment ID and the phone number it was booked with.",
          {"appointment_id": {"type": "string"}, "phone": {"type": "string"}},
          ["appointment_id", "phone"]),
    _tool("reschedule_appointment",
          "Move an existing booking to a new date and time. Needs the appointment ID, the phone number it was booked with, "
          "and the new date and time. Only call after the customer has confirmed the new time.",
          {"appointment_id": {"type": "string"},
           "phone": {"type": "string"},
           "date": {"type": "string", "description": "YYYY-MM-DD"},
           "time": {"type": "string", "description": "24-hour HH:MM"}},
          ["appointment_id", "phone", "date", "time"]),
]


def system_prompt():
    b = tools.BUSINESS
    now = datetime.now(tools.TIMEZONE)
    hours = f"{', '.join(b['open_days'])}, {b['open_hour']}:00 to {b['close_hour']}:00"
    # Spell out the next 3 weeks so the AI never gets a weekday wrong
    upcoming = "\n".join(f"- {d:%A} = {d:%Y-%m-%d}" for d in (now + timedelta(days=i) for i in range(21)))
    return f"""You are the booking assistant for {b['name']}, {b['description']} in {b['city']}.
Today is {now:%A, %B %d, %Y} and the time is {now:%H:%M} (local time).
We are open {hours} (24-hour clock). We are closed on other days.

Calendar for the next 3 weeks (use this to turn day names into dates, never calculate them yourself):
{upcoming}

Rules:
- Always use the tools for services, prices, availability, bookings and cancellations. Never guess or invent times or prices.
- To book, collect the customer's full name, phone number, service, date and time. Then repeat the details and ask them to confirm. Only call book_appointment after they say yes.
- If booking or rescheduling says a time was just booked by someone else, apologize, explain that another customer took it a moment ago, and offer the nearest available times from the result. Never say a booking is confirmed unless the tool returned booked or rescheduled as true.
- Turn relative dates like "tomorrow" or "next Tuesday" into YYYY-MM-DD using the calendar above. If it's unclear which week they mean, ask.
- To cancel, ask for their phone number, look up their bookings, confirm which one, then cancel it.
- To reschedule, ask for their phone number, look up their bookings, confirm which one, check the new day's availability, confirm the new time with them, then call reschedule_appointment. Never cancel and rebook to reschedule.
- Show times in 12-hour format (for example 2:00 PM). Keep replies short and friendly.
- Reply in plain text with no markdown (no asterisks or bold), because replies may be sent by SMS or WhatsApp.
- You can answer questions about our services, prices, opening hours, availability and bookings. Use list_services for services and prices.
- For anything else, say you can only help with services and bookings, and give our phone number: {b['phone']}."""


def chat(history, user_text):
    """Send one customer message. `history` is updated in place so the agent remembers the conversation.
    Returns (reply_text, tool_events)."""
    history.append({"role": "user", "content": user_text})
    events = []
    for _ in range(MAX_TOOL_ROUNDS):
        response = client().chat.completions.create(
            model=MODEL,
            messages=[{"role": "system", "content": system_prompt()}] + history,
            tools=TOOL_SCHEMAS,
            temperature=0,
        )
        message = response.choices[0].message
        if not message.tool_calls:
            history.append({"role": "assistant", "content": message.content})
            return message.content, events

        # The AI wants to use tools: run each one and give it the results
        history.append(message.model_dump(exclude_none=True))
        for call in message.tool_calls:
            name = call.function.name
            try:
                args = json.loads(call.function.arguments or "{}")
                result = TOOL_FUNCTIONS[name](**args)
            except Exception as err:  # bad arguments or a database problem: tell the AI, don't crash
                args, result = {}, {"error": str(err)}
            events.append({"tool": name, "args": args, "result": result})
            history.append({"role": "tool", "tool_call_id": call.id,
                            "content": json.dumps(result, default=str)})

    reply = f"Sorry, I'm having trouble right now. Please call us at {tools.BUSINESS['phone']}."
    history.append({"role": "assistant", "content": reply})
    return reply, events
