"""
broadcast.py (English) - Sends the daily reading to everyone in users.json for @AstroooReadings_bot.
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

    if not os.path.exists(USERS_FILE):
        print("No users.json found. Nobody is subscribed yet.")
        return

    with open(USERS_FILE, encoding="utf-8-sig") as f:
        users = json.load(f)

    sent = 0
    for chat_id, sign in users.items():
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
                sent += 1
            except Exception as e:
                print(f"Failed to send to {chat_id}: {e}")

    print(f"Broadcast complete for {day_str}. Sent to {sent} users.")

if __name__ == "__main__":
    d0 = get_target_date()
    asyncio.run(send_daily_readings(d0))
