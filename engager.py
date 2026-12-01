"""
engager.py - replies to Instagram comments containing zodiac signs.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
REPLIED_FILE = os.path.join(HERE, "replied_comments.json")
GRAPH = os.environ.get("GRAPH_HOST", "https://graph.facebook.com").rstrip("/")
VERSION = os.environ.get("GRAPH_VERSION", "v25.0")
MAX_REPLIES_PER_RUN = 10

SIGNS = {
    "aries": "Aries", "♈": "Aries",
    "taurus": "Taurus", "♉": "Taurus",
    "gemini": "Gemini", "♊": "Gemini",
    "cancer": "Cancer", "♋": "Cancer",
    "leo": "Leo", "♌": "Leo",
    "virgo": "Virgo", "♍": "Virgo",
    "libra": "Libra", "♎": "Libra",
    "scorpio": "Scorpio", "♏": "Scorpio",
    "sagittarius": "Sagittarius", "♐": "Sagittarius",
    "capricorn": "Capricorn", "♑": "Capricorn",
    "aquarius": "Aquarius", "♒": "Aquarius",
    "pisces": "Pisces", "♓": "Pisces"
}

REPLY_TEMPLATES = [
    "Here is your reading for {sign} today: {reading} ✨",
    "The stars have a message for {sign}: {reading} 🔮",
    "For all the {sign}s out there: {reading} 🌙",
    "{sign}, the sky is saying this to you today: {reading} 💫"
]

def need(name):
    v = os.environ.get(name)
    if not v:
        sys.exit(f"Missing environment variable {name}.")
    return v

def api(method, path, params=None):
    p = dict(params or {})
    p["access_token"] = need("IG_TOKEN")
    url = f"{GRAPH}/{VERSION}/{path.lstrip('/')}"
    data = None
    if method == "GET":
        url += "?" + urllib.parse.urlencode(p)
    else:
        data = urllib.parse.urlencode(p).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method), timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        print(f"❌ API Error ({e.code}): {e.read().decode('utf-8', 'replace')}")
        return {}
    except Exception as e:
        print(f"❌ Network Error: {e}")
        return {}

def load_replied():
    if os.path.exists(REPLIED_FILE):
        with open(REPLIED_FILE, encoding="utf-8-sig") as f:
            return json.load(f)
    return {}

def save_replied(replied):
    with open(REPLIED_FILE, "w", encoding="utf-8") as f:
        json.dump(replied, f, indent=2)

def get_latest_media(ig_id):
    r = api("GET", f"{ig_id}/media", {"fields": "id,timestamp,media_type", "limit": "1"})
    if r.get("data"):
        return r["data"][0]
    return None

def get_reading_for_sign(sign, media_date):
    paths_to_try = [
        os.path.join(HERE, "data", f"readings_{media_date}.json"),
        os.path.join(HERE, "output", f"readings_{media_date}.json"),
    ]
    json_path = next((p for p in paths_to_try if os.path.exists(p)), None)
    if not json_path:
        print(f"❌ Missing readings data for {media_date}. Looked in: {paths_to_try}")
        return None
    
    with open(json_path, encoding="utf-8-sig") as f:
        day_data = json.load(f)
    
    r = day_data["readings"].get(sign)
    if not r:
        return None
    return r["reading"]

def main():
    ig_id = need("IG_ID")
    replied = load_replied()
    media = get_latest_media(ig_id)
    
    if not media:
        print("❌ No media found.")
        return

    print(f"📸 Latest media ID: {media['id']}")
    print(f"📸 Media type: {media.get('media_type', '?')}")
    print(f"📸 Media timestamp: {media['timestamp']}")
    
    media_date = media["timestamp"].split("T")[0]
    print(f"📅 Media date: {media_date}")
    print(f"💾 Already in replied cache: {len(replied)}")

    print("🔍 Fetching comments...")
    r = api("GET", f"{media['id']}/comments", {"fields": "id,text,username,timestamp", "limit": "50"})
    comments = r.get("data", [])
    
    print(f"📝 Found {len(comments)} comment(s).")
    if comments:
        print("   Sample comments:")
        for c in comments[:5]:
            print(f"     - @{c.get('username')}: {c.get('text')!r}")
    else:
        print("   (No comments returned by the API)")
    
    replies_sent = 0
    for c in reversed(comments):
        if replies_sent >= MAX_REPLIES_PER_RUN:
            print("⏸️  Reached max replies for this run.")
            break
            
        cid = c["id"]
        if cid in replied:
            print(f"⏭️  Skipping (already replied): {replied[cid]}")
            continue
            
        text = c.get("text", "").lower()
        username = c.get("username", "")
        
        found_sign = None
        for word in re.findall(r"\b[a-z]+\b", text):
            if word in SIGNS:
                found_sign = SIGNS[word]
                break
        if not found_sign:
            for char in text:
                if char in SIGNS:
                    found_sign = SIGNS[char]
                    break
                    
        if found_sign:
            print(f"✅ Found sign '{found_sign}' in comment from @{username}")
            reading = get_reading_for_sign(found_sign, media_date)
            if reading:
                template = REPLY_TEMPLATES[len(text) % len(REPLY_TEMPLATES)]
                reply_text = template.format(sign=found_sign, reading=reading)
                
                print(f"💬 Replying to @{username}...")
                res = api("POST", f"{cid}/replies", {"message": reply_text})
                if res.get("id"):
                    replied[cid] = "replied"
                    replies_sent += 1
                    print(f"   ✓ Replied (id: {res['id']})")
                else:
                    print(f"   ❌ Failed to reply")
            else:
                print(f"   ❌ Could not find reading for {found_sign} on {media_date}")
        else:
            print(f"⚪ No sign in comment from @{username}: {text[:50]!r}")
            replied[cid] = "no-sign"

    save_replied(replied)
    print(f"\n✅ Done. Sent {replies_sent} replies.")

if __name__ == "__main__":
    main()