"""Chat with the booking agent in the terminal. Type 'quit' to exit."""
from agent import chat
from tools import BUSINESS

history = []
print(f"{BUSINESS['name']} booking assistant. Type 'quit' to exit.\n")
while True:
    text = input("You: ").strip()
    if text.lower() in ("quit", "exit"):
        break
    if not text:
        continue
    reply, events = chat(history, text)
    for e in events:
        print(f"   [tool] {e['tool']}({e['args']}) -> {e['result']}")
    print(f"Agent: {reply}\n")
