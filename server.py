"""Web server: chat page, chat API and a secured webhook for SMS, WhatsApp or voice platforms."""
import os

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from agent import chat

app = FastAPI(title="SparkleClean AI Booking Agent")

# Conversation memory per session (web visitor ID, or phone number for SMS/WhatsApp).
# ponytail: kept in memory, so it resets when the server restarts; move to Redis if that matters.
sessions = {}
MAX_HISTORY = 40  # keep recent messages only, so prompts stay small


class Message(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    session_id: str = Field(min_length=1, max_length=100)


def handle(body: Message):
    history = sessions.setdefault(body.session_id, [])
    reply, events = chat(history, body.message.strip())
    del history[:-MAX_HISTORY]
    booking = next((e["result"] for e in events
                    if e["tool"] == "book_appointment" and e["result"].get("booked")), None)
    return {"reply": reply, "booking": booking, "tools_used": [e["tool"] for e in events]}


@app.get("/")
def home():
    return FileResponse("static/index.html")


@app.post("/api/chat")
def api_chat(body: Message):
    """Used by the chat page."""
    return handle(body)


@app.post("/webhook")
def webhook(body: Message, x_api_key: str = Header(default="")):
    """For Twilio, WhatsApp, GoHighLevel, Make or a voice platform. Use the phone number as session_id."""
    secret = os.getenv("WEBHOOK_SECRET")
    if not secret or x_api_key != secret:
        raise HTTPException(status_code=401, detail="Unauthorized")
    return handle(body)


@app.get("/health")
def health():
    return {"status": "ok"}
