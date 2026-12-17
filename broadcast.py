"""
broadcast.py (English) - Sends the daily reading once per day to subscribers in users.json for @AstroooReadings_EN_bot.
"""
import json
import os
import re
import sys
import urllib.request
import urllib.parse
import asyncio
from datetime import datetime, timezone

raw_tok = os.environ.get("TG_BOT_TOKEN") or ""
BOT_TOKEN = re.sub(r"\s+", "", raw_tok)

HERE = os.path.dirname(os.path.abspath(__file__))
USERS_FILE = os.path.join(HERE, "users.json")
HISTORY_FILE = os.path.join(HERE, "telegram_history.json")

def load_json(path, default):
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8-sig") as f:
                return json.load(f)
        except Exception:
            return default
    return default

def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

def get_target_date():
    if len(sys.argv) > 1 and re.match(r"^\d{4}-\d{2}-\d{2}$", sys.argv[1]):
        return sys.argv[1]
    sched_path = os.path.join(HERE, "schedule.json")
    if os.path.exists(sched_path):
        try:
            with open(sched_path, encoding="utf-8") as f:
                sched = json.load(f)
            for item in reversed(sched):
                if item.get("status") in ("published", "approved"):
                    m = re.match(r"^(\d{4}-\d{2}-\d{2})", item.get("id", ""))
                    if m:
                        return m.group(1)
        except Exception:
            pass
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")

async def send_daily_readings(day_str):
    json_path = os.path.join(HERE, "data", f"readings_{day_str}.json")
    if not os.path.exists(json_path):
        json_path = os.path.join(HERE, "output", f"readings_{day_str}.json")
    if not os.path.exists(json_path):
        print(f"Missing readings for {day_str}.")
        return

    with open(json_path, encoding="utf-8-sig") as f:
        day_data = json.load(f)

    users = load_json(USERS_FILE, {})
    if not users:
        print("No users.json found or nobody is subscribed yet.")
        return

    history = load_json(HISTORY_FILE, {})
    day_history = history.setdefault(day_str, {})

    sent = 0
    for chat_id, sign in users.items():
        if day_history.get(str(chat_id)):
            print(f"Already sent {day_str} reading to {chat_id}, skipping.")
            continue

        reading = day_data["readings"].get(sign)
        if reading:
            msg = f"✨ *Your {sign} reading for today ({day_str}):*\n\n{reading['reading']}\n\n💖 *Love:* {reading['love']}\n💡 *Tip:* {reading['tip']}"
            data = urllib.parse.urlencode({
                "chat_id": chat_id,
                "text": msg,
                "parse_mode": "Markdown"
            }).encode()

            try:
                req = urllib.request.Request(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage", data=data)
                urllib.request.urlopen(req)
                day_history[str(chat_id)] = True
                sent += 1
            except Exception as e:
                print(f"Failed to send to {chat_id}: {e}")

    save_json(HISTORY_FILE, history)
    print(f"Broadcast complete for {day_str}. Sent to {sent} new users.")

if __name__ == "__main__":
    d0 = get_target_date()
    asyncio.run(send_daily_readings(d0))
