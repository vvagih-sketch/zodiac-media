"""
broadcast.py - Sends the daily reading to everyone in users.json for @AstroooReadings_bot.
"""
import json
import os
import re
import sys
import urllib.request
import urllib.parse
import asyncio

raw_tok = os.environ.get("TG_BOT_TOKEN") or ""
BOT_TOKEN = re.sub(r"\s+", "", raw_tok)

HERE = os.path.dirname(os.path.abspath(__file__))
USERS_FILE = os.path.join(HERE, "users.json")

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
            msg = f"✨ *Your {sign} reading for today:*\n\n{reading['reading']}\n\n💖 *Love:* {reading['love']}\n💡 *Tip:* {reading['tip']}"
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
                
    print(f"Broadcast complete. Sent to {sent} users.")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Usage: python broadcast.py YYYY-MM-DD")
    asyncio.run(send_daily_readings(sys.argv[1]))
