"""
telegram_cloud.py - Checks for Telegram messages via GitHub Actions for @AstroooReadings_EN_bot.
"""
import json
import os
import re
import sys
import urllib.request
import urllib.parse

raw_tok = os.environ.get("TG_BOT_TOKEN") or ""
BOT_TOKEN = re.sub(r"\s+", "", raw_tok)
if not BOT_TOKEN:
    sys.exit("Missing TG_BOT_TOKEN environment variable.")

HERE = os.path.dirname(os.path.abspath(__file__))
USERS_FILE = os.path.join(HERE, "users.json")
STATE_FILE = os.path.join(HERE, "telegram_state.json")

SIGNS = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"]

def telegram_api(method, params=None):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    data = urllib.parse.urlencode(params).encode() if params else None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=20) as r:
            return json.loads(r.read())
    except Exception as e:
        print(f"API Error: {e}")
        return {}

def load_json(path, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    return default

def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

def main():
    users = load_json(USERS_FILE, {})
    state = load_json(STATE_FILE, {"offset": 0})
    
    print("Checking for new Telegram messages...")
    updates = telegram_api("getUpdates", {"offset": state["offset"], "timeout": 10}).get("result", [])
    
    if not updates:
        print("No new messages.")
        return

    for u in updates:
        state["offset"] = u["update_id"] + 1
        
        # Handle /start command
        if "message" in u and "text" in u["message"] and u["message"]["text"] == "/start":
            chat_id = u["message"]["chat"]["id"]
            keyboard = []
            for i in range(0, 12, 3):
                row = [{"text": sign, "callback_data": sign} for sign in SIGNS[i:i+3]]
                keyboard.append(row)
            markup = {"inline_keyboard": keyboard}
            
            telegram_api("sendMessage", {
                "chat_id": chat_id,
                "text": "Welcome to Zodiac Daily! ✨\n\nPlease choose your zodiac sign to get your daily reading:",
                "reply_markup": json.dumps(markup)
            })
            print(f"Sent welcome to {chat_id}")
            
        # Handle button click
        elif "callback_query" in u:
            cb = u["callback_query"]
            chat_id = cb["message"]["chat"]["id"]
            sign = cb["data"]
            users[str(chat_id)] = sign
            
            telegram_api("editMessageText", {
                "chat_id": chat_id,
                "message_id": cb["message"]["message_id"],
                "text": f"Perfect! You are now subscribed as a *{sign}*.\n\nYou will receive your daily reading here every morning. 🌙",
                "parse_mode": "Markdown"
            })
            print(f"Subscribed {chat_id} as {sign}")

    save_json(USERS_FILE, users)
    save_json(STATE_FILE, state)
    print("Done.")

if __name__ == "__main__":
    main()
