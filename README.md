# AI Booking Agent for GoHighLevel and Google Calendar (Python, Tool Calling)

An AI receptionist that **books, reschedules and cancels appointments directly in a GoHighLevel or Google Calendar**, in real time. It chats with customers, checks live availability in GHL, creates the contact and books the appointment, so the usual GHL workflows (confirmations, reminders, pipelines) run automatically. Built with Python and **OpenAI tool calling**, for a demo cleaning company, "SparkleClean Services" in Austin, Texas.

**Live demo:** https://ai-booking-agent-production-fae69dcc.up.railway.app

## Quick start for GoHighLevel (3 steps)

1. **Edit `business.json`** with your business name, city, phone, timezone, opening hours and services (name, length in minutes, price).
2. **Add your keys to `.env`:** your OpenAI key plus your GHL Private Integration token, location ID and calendar ID (see [Run it locally](#run-it-locally)).
3. **Run or deploy it** locally or on Railway. Your GoHighLevel calendar now has an AI receptionist that books, reschedules and cancels, and creates the contact in GHL.

No database needed. You don't need to touch the Python code.

## Supported calendars

One setting, `CALENDAR_PROVIDER`, switches where appointments are booked. The agent and its tools stay the same.

| Calendar | Setting | Status |
|---|---|---|
| **GoHighLevel** | `ghl` | ✅ Live (v2) |
| **Google Calendar** | `google` | ✅ Live (v3) |
| Built-in Postgres (Supabase) | `supabase` | ✅ v1, good for quick demos |

Each calendar works on its own: a GoHighLevel or Google Calendar setup needs only OpenAI and that calendar's keys, with no database.

## Videos

| Version | What it shows | Watch |
|---|---|---|
| v1 | The agent, tool calling and the built-in calendar | [Loom](https://www.loom.com/share/1aa1e4b51c044b398d0cf9e493f81e76) · [YouTube](https://youtu.be/iUBtTU5F6sQ) |
| v2 | GoHighLevel: booking, contact creation and rescheduling in real time, plus setup with `business.json` | [Loom](https://www.loom.com/share/03afca4e6a5647df9ea3df4d7c7f0fe5) · [YouTube](https://youtu.be/bbg_HPSWsSQ) |
| v3 | Google Calendar: booking and rescheduling in real time, plus the 10-minute setup | [Loom](https://www.loom.com/share/d45c05df662d477ba7a2fe09a5575fb2) · [YouTube](https://youtu.be/4kkZdwfeHes) |

## How the Google Calendar integration works

With `CALENDAR_PROVIDER=google`, the agent uses a Google **service account** (no login screens, no expiring tokens):
- Reads **every event** on the calendar, including ones added by hand, so it never offers a taken time
- **Creates the event** with the customer's name and phone in the description
- Finds a customer's bookings by phone (stored privately on the event), **reschedules** by moving the same event, and **cancels** only with the matching phone number

**Setup (about 10 minutes, once):**
1. In [Google Cloud Console](https://console.cloud.google.com), create a project and enable the **Google Calendar API**.
2. Go to IAM & Admin → Service Accounts, create one, then Keys → Add key → JSON. Save the file as `google-key.json` in the project folder (it's in `.gitignore`).
3. In Google Calendar, open your calendar's settings → **Share with specific people** → add the service account's email with **"Make changes to events"**.
4. Copy the **Calendar ID** from "Integrate calendar" and add to `.env`:
   ```
   CALENDAR_PROVIDER=google
   GOOGLE_CALENDAR_ID=your-calendar-id@group.calendar.google.com
   GOOGLE_KEY_FILE=google-key.json
   ```
   On Railway or another host, put the key file's whole contents in a `GOOGLE_KEY_JSON` variable instead of `GOOGLE_KEY_FILE`.

## How the GoHighLevel integration works

With `CALENDAR_PROVIDER=ghl`, the agent:
- Reads **appointments and blocked time** from the GHL calendar, so it never offers a time that's already taken, including bookings made by hand in GHL
- **Creates or updates the contact** in GHL with the customer's name and phone
- **Books the appointment** on the calendar, so GHL workflows (confirmation SMS, reminders, pipeline moves) fire as usual
- Finds and **cancels** a customer's appointments, only with the matching phone number
- **Reschedules** by moving the same appointment to the new time, after checking the new time is free, so GHL reschedule workflows fire too

It uses a GHL **Private Integration** token with these scopes: `calendars.readonly`, `calendars/events.readonly`, `calendars/events.write`, `contacts.readonly`, `contacts.write`.

## Features

- Natural conversation: "Anything free tomorrow for a deep clean?" → it checks the calendar and offers times
- **Tool calling:** the AI chooses between 6 tools and our Python code runs them
- Confirms every detail with the customer before booking
- No double bookings: the slot is re-checked right before saving
- Reschedules by moving the existing booking, only after the new time is confirmed free
- Customers can only see, move or cancel bookings with the matching phone number
- Web chat page with live "tools used" tags and a booking confirmation card
- Secured webhook so SMS, WhatsApp, GoHighLevel, Make or a voice platform can use the same agent
- Pluggable calendar: GoHighLevel, Google Calendar or built-in Postgres
- Automated tests, Docker, GitHub Actions CI and cloud deployment on Railway

## How it works

```mermaid
flowchart LR
    U[Customer<br/>web chat or webhook] --> S[FastAPI server]
    S --> A[Agent loop<br/>agent.py]
    A -->|messages + tool list| O[OpenAI<br/>gpt-4o-mini]
    O -->|"call check_available_slots(...)"| A
    A --> T[Booking tools<br/>tools.py]
    T --> D[(Supabase Postgres<br/>services + appointments)]
    T -. CALENDAR_PROVIDER=ghl .-> G[GoHighLevel<br/>calendar + contacts]
    T -. CALENDAR_PROVIDER=google .-> GC[Google Calendar]
    T -->|result| A
    A -->|tool result| O
    O -->|final reply| A
    A --> S --> U
```

1. The customer's message and the conversation so far go to OpenAI, along with descriptions of the 6 tools.
2. If the AI needs data or wants to act, it replies with a **tool call** (for example `check_available_slots(date="2026-12-18", service_name="Deep Clean")`) instead of text.
3. The agent runs that Python function against Supabase and sends the result back to the AI.
4. This repeats (up to 5 rounds) until the AI writes a normal reply for the customer.

### The tools

| Tool | What it does |
|---|---|
| `list_services` | Services with duration and price |
| `check_available_slots` | Free start times for a service on a date, based on opening hours (Mon–Sat, 9 AM–5 PM, Austin time) and existing bookings |
| `book_appointment` | Books after the customer confirms, re-checking the slot first |
| `find_bookings` | Upcoming bookings for a phone number |
| `cancel_appointment` | Cancels a booking only if the phone number matches |
| `reschedule_appointment` | Moves a booking to a new time, only if the phone matches and the new time is free |

## Tech stack

| Area | Tools |
|---|---|
| Language | Python 3.12 |
| AI | OpenAI API (gpt-4o-mini) with function/tool calling |
| API server | FastAPI, Uvicorn |
| Database | PostgreSQL on Supabase |
| Calendars | GoHighLevel API (Private Integration), Google Calendar API (service account) |
| Testing | pytest |
| DevOps | Docker, GitHub Actions, Railway |

## Project structure

```
├── tools.py              Booking tools and business rules
├── business.json         Business name, hours, timezone, phone and services
├── ghl.py                GoHighLevel calendar and contacts (v2)
├── google_cal.py         Google Calendar (v3)
├── agent.py              Tool-calling loop, system prompt, conversation memory
├── server.py             FastAPI: chat page, /api/chat, /webhook, /health
├── chat.py               Chat with the agent in the terminal (shows tool calls)
├── try_tools.py          Try the tools without AI
├── static/index.html     Chat page
├── tests/test_slots.py   Tests for the availability logic
├── Dockerfile
└── .github/workflows/ci.yml
```

## Run it locally

**Requirements:** Python 3.12+ and an OpenAI API key, plus the keys for **one** calendar. You only set up the calendar you use.

1. Clone and install:
   ```bash
   git clone https://github.com/GD-A-150880/ai-booking-agent.git
   cd ai-booking-agent
   python -m venv venv
   venv\Scripts\activate        # Windows (macOS/Linux: source venv/bin/activate)
   pip install -r requirements.txt
   ```
2. Edit `business.json` with your business details, hours and services.
3. Create a `.env` file for your calendar:

   **GoHighLevel**
   ```
   OPENAI_API_KEY=your-openai-key
   WEBHOOK_SECRET=a-long-random-string
   CALENDAR_PROVIDER=ghl
   GHL_TOKEN=your-private-integration-token
   GHL_LOCATION_ID=your-location-id
   GHL_CALENDAR_ID=your-calendar-id
   ```
   Set the GHL sub-account's timezone to the business's timezone (America/Chicago in this demo).

   **Google Calendar:** see [How the Google Calendar integration works](#how-the-google-calendar-integration-works) for the `.env` lines and setup.

   **Built-in Postgres (Supabase)**
   ```
   OPENAI_API_KEY=your-openai-key
   WEBHOOK_SECRET=a-long-random-string
   CALENDAR_PROVIDER=supabase
   SUPABASE_URL=https://your-project-id.supabase.co
   SUPABASE_SERVICE_KEY=your-supabase-secret-key
   ```
   For Supabase, create the tables once in the SQL Editor:
   ```sql
   create table services (
     id bigint generated always as identity primary key,
     name text not null unique,
     duration_minutes int not null,
     price numeric not null
   );
   insert into services (name, duration_minutes, price) values
     ('Standard Clean', 120, 120), ('Deep Clean', 180, 295), ('Move-out Clean', 240, 350);

   create table appointments (
     id bigint generated always as identity primary key,
     customer_name text not null,
     phone text not null,
     service_id bigint references services(id),
     start_time timestamptz not null,
     end_time timestamptz not null,
     status text not null default 'booked',
     created_at timestamptz default now()
   );
   alter table services enable row level security;
   alter table appointments enable row level security;
   grant all on table public.services, public.appointments to service_role;
   grant usage, select on all sequences in schema public to service_role;
   ```
4. Run it:
   ```bash
   python chat.py                  # chat in the terminal
   uvicorn server:app --reload     # web app at http://localhost:8000
   ```

### With Docker

```bash
docker build -t ai-booking-agent .
docker run -p 8000:8000 --env-file .env ai-booking-agent
```

## API

| Method | Path | Description |
|---|---|---|
| POST | `/api/chat` | Used by the chat page. Body: `{ "message": "...", "session_id": "..." }` |
| POST | `/webhook` | For SMS, WhatsApp, GoHighLevel, Make or voice platforms. Needs header `x-api-key: <WEBHOOK_SECRET>`. Use the customer's phone number as `session_id` so each person keeps their own conversation. |
| GET | `/health` | Health check |
| GET | `/docs` | Interactive API docs (generated by FastAPI) |

Example response:
```json
{
  "reply": "You're all set! Your Deep Clean is booked for December 18 at 2:00 PM.",
  "booking": { "booked": true, "appointment_id": 7, "service": "Deep Clean", "date": "2026-12-18", "time": "14:00", "price": 295 },
  "tools_used": ["book_appointment"]
}
```

## Connecting SMS, WhatsApp or voice

The agent doesn't care where a message comes from. To use it over SMS, a Twilio (or GoHighLevel) workflow sends each incoming text to `/webhook` with the sender's phone number as `session_id`, then sends the `reply` back as a text. The same pattern works for WhatsApp, and for voice platforms like Retell or Vapi that support custom LLM or webhook tools.

## Tests and CI/CD

- `tests/test_slots.py` checks the availability logic: empty days, overlapping bookings, closed Sundays and past times. These tests need no database or API keys.
- On every push to `main`, GitHub Actions installs the packages, runs the tests and builds the Docker image.
- Railway redeploys automatically from `main`.

## Security

- API keys live in environment variables, never in the code (`.env` is in `.gitignore` and `.dockerignore`)
- The webhook rejects requests without the correct secret key (401)
- Bookings are only shown or cancelled with the matching phone number
- Chat messages are displayed as plain text, so they can't inject HTML or scripts
- Message length is limited and tool-calling rounds are capped, to control cost

## What's next

- ~~**v2:** book directly into GoHighLevel calendars~~ ✅ done
- ~~**v3:** Google Calendar~~ ✅ done
- **v3.1:** a "Connect Google Calendar" admin page (OAuth sign-in instead of a service account)
- Answer company FAQs by connecting my [RAG chatbot](https://github.com/GD-A-150880/ai-knowledge-base-chatbot) as a sixth tool

## Author

**Muhammad Hisham Akram**, AI and automation developer
[GitHub](https://github.com/GD-A-150880) · [YouTube](https://www.youtube.com/@MuhammadHishamAkram)
