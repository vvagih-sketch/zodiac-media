"""
engager.py - replies to Instagram comments containing zodiac signs.

Processes recent posts including Reels, images, videos and carousels.
"""

import difflib
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPLIED_FILE = os.path.join(HERE, "replied_comments.json")
GRAPH = os.environ.get("GRAPH_HOST", "https://graph.facebook.com").rstrip("/")
VERSION = os.environ.get("GRAPH_VERSION", "v25.0")

MAX_MEDIA_PER_RUN = 30
MAX_REPLIES_PER_RUN = 10
COMMENTS_PER_MEDIA = 50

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
    "pisces": "Pisces", "♓": "Pisces",
}

# Common spelling variants mapped directly to the correct sign.
SIGN_ALIASES = {
    "ari": "aries",
    "aries": "aries",
    "arius": "aries",
    "ariese": "aries",
    "taurus": "taurus",
    "torus": "taurus",
    "taurus": "taurus",
    "tauris": "taurus",
    "taurus": "taurus",
    "taurus": "taurus",
    "taurus": "taurus",
    "gemini": "gemini",
    "gemine": "gemini",
    "gemeni": "gemini",
    "cancer": "cancer",
    "cancer": "cancer",
    "leo": "leo",
    "lio": "leo",
    "leos": "leo",
    "virgo": "virgo",
    "virgo": "virgo",
    "libra": "libra",
    "libra": "libra",
    "scorpio": "scorpio",
    "scorpio": "scorpio",
    "scorpio": "scorpio",
    "sagittarius": "sagittarius",
    "sagitarious": "sagittarius",
    "sagittarius": "sagittarius",
    "saggitarius": "sagittarius",
    "capricorn": "capricorn",
    "capricorn": "capricorn",
    "aquarius": "aquarius",
    "aquarious": "aquarius",
    "aquarius": "aquarius",
    "pisces": "pisces",
    "pices": "pisces",
    "piscies": "pisces",
    "pisces": "pisces",
}

REPLY_TEMPLATES = [
    "Here is your reading for {sign} today: {reading} ✨\n\nIf you would like a free daily reading for your sign, you can find the link in our bio. 🔮",
    "The stars have a message for {sign}: {reading} 🔮\n\nIf you would like a free daily reading for your sign, you can find the link in our bio. ✨",
    "For all the {sign}s out there: {reading} 🌙\n\nIf you would like a free daily reading for your sign, you can find the link in our bio. 💫",
    "{sign}, the sky is saying this to you today: {reading} 💫\n\nIf you would like a free daily reading for your sign, you can find the link in our bio. ✨"
]


def need(name):
    value = os.environ.get(name)
    if not value:
        sys.exit(f"Missing environment variable {name}.")
    return value


def api(method, path, params=None):
    request_params = dict(params or {})
    request_params["access_token"] = need("IG_TOKEN")
    url = f"{GRAPH}/{VERSION}/{path.lstrip('/')}"

    data = None
    if method == "GET":
        url += "?" + urllib.parse.urlencode(request_params)
    else:
        data = urllib.parse.urlencode(request_params).encode()

    try:
        request = urllib.request.Request(url, data=data, method=method)
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        print(f"❌ API Error ({error.code}): {error.read().decode('utf-8', 'replace')}")
        return {}
    except Exception as error:
        print(f"❌ Network Error: {error}")
        return {}


def load_replied():
    if os.path.exists(REPLIED_FILE):
        with open(REPLIED_FILE, encoding="utf-8-sig") as file:
            return json.load(file)
    return {}


def save_replied(replied):
    with open(REPLIED_FILE, "w", encoding="utf-8") as file:
        json.dump(replied, file, indent=2)


def get_recent_media(ig_id):
    media = []
    url_path = f"{ig_id}/media"
    params = {
        "fields": "id,timestamp,media_type",
        "limit": "25",
    }

    for _ in range(2):
        response = api("GET", url_path, params)
        media.extend(response.get("data", []))

        paging = response.get("paging", {})
        next_url = paging.get("next")
        if not next_url or len(media) >= MAX_MEDIA_PER_RUN:
            break

        parsed = urllib.parse.urlparse(next_url)
        query = urllib.parse.parse_qs(parsed.query)
        params = {key: values[0] for key, values in query.items() if key != "access_token"}
        url_path = parsed.path

    return media[:MAX_MEDIA_PER_RUN]


def normalize_word(word):
    return re.sub(r"[^a-z]", "", word.lower())


def detect_sign(text):
    words = re.findall(r"[A-Za-z]+", text)

    for word in words:
        cleaned = normalize_word(word)

        if cleaned in SIGN_ALIASES:
            return SIGNS[SIGN_ALIASES[cleaned]]

        if cleaned in SIGNS:
            return SIGNS[cleaned]

    # Fuzzy matching for likely misspellings.
    known_words = list(SIGN_ALIASES.keys())
    for word in words:
        cleaned = normalize_word(word)
        if len(cleaned) < 3:
            continue

        matches = difflib.get_close_matches(
            cleaned,
            known_words,
            n=1,
            cutoff=0.82,
        )

        if matches:
            return SIGNS[SIGN_ALIASES[matches[0]]]

    # Emoji-only detection.
    for character in text:
        if character in SIGNS:
            return SIGNS[character]

    return None


def get_reading_for_sign(sign, media_date):
    paths_to_try = [
        os.path.join(HERE, "data", f"readings_{media_date}.json"),
        os.path.join(HERE, "output", f"readings_{media_date}.json"),
    ]

    json_path = next((path for path in paths_to_try if os.path.exists(path)), None)

    if not json_path:
        print(f"❌ Missing readings data for {media_date}. Looked in: {paths_to_try}")
        return None

    with open(json_path, encoding="utf-8-sig") as file:
        day_data = json.load(file)

    reading = day_data.get("readings", {}).get(sign)
    if not reading:
        return None

    return reading.get("reading")


def fetch_all_comments(media_id):
    comments = []
    url_path = f"{media_id}/comments"
    params = {
        "fields": "id,text,username,timestamp",
        "limit": str(COMMENTS_PER_MEDIA),
    }

    for _ in range(5):
        response = api("GET", url_path, params)
        comments.extend(response.get("data", []))

        paging = response.get("paging", {})
        next_url = paging.get("next")
        if not next_url:
            break

        parsed = urllib.parse.urlparse(next_url)
        query = urllib.parse.parse_qs(parsed.query)
        params = {key: values[0] for key, values in query.items() if key != "access_token"}
        url_path = parsed.path

    return comments


def main():
    ig_id = need("IG_ID")
    replied = load_replied()

    media_items = get_recent_media(ig_id)

    if not media_items:
        print("❌ No media found.")
        return

    print(f"📸 Found {len(media_items)} recent media item(s).")
    print(f"💾 Already in replied cache: {len(replied)}")

    replies_sent = 0

    for media in media_items:
        if replies_sent >= MAX_REPLIES_PER_RUN:
            print("⏸️  Reached max replies for this run.")
            break

        media_id = media["id"]
        media_type = media.get("media_type", "?")
        media_timestamp = media.get("timestamp", "")
        media_date = media_timestamp.split("T")[0] if media_timestamp else ""

        print(f"\n📸 Media ID: {media_id}")
        print(f"📸 Media type: {media_type}")
        print(f"📸 Media timestamp: {media_timestamp}")
        print(f"📅 Media date: {media_date}")

        comments = fetch_all_comments(media_id)
        print(f"📝 Found {len(comments)} comment(s).")

        if not comments:
            continue

        # Process oldest comments first.
        for comment in reversed(comments):
            if replies_sent >= MAX_REPLIES_PER_RUN:
                print("⏸️  Reached max replies for this run.")
                break

            comment_id = comment["id"]
            text = comment.get("text", "")
            username = comment.get("username", "")

            if comment_id in replied:
                print(f"⏭️  Skipping (already replied): {replied[comment_id]}")
                continue

            found_sign = detect_sign(text)

            if not found_sign:
                print(f"⚪ No sign in comment from @{username}: {text[:50]!r}")
                replied[comment_id] = "no-sign"
                continue

            print(f"✅ Found sign '{found_sign}' in comment from @{username}")

            reading = get_reading_for_sign(found_sign, media_date)

            if not reading:
                print(f"❌ Could not find reading for {found_sign} on {media_date}")
                continue

            template = REPLY_TEMPLATES[len(text) % len(REPLY_TEMPLATES)]
            reply_text = template.format(sign=found_sign, reading=reading)

            print(f"💬 Replying to @{username}...")

            response = api(
                "POST",
                f"{comment_id}/replies",
                {"message": reply_text},
            )

            if response.get("id"):
                replied[comment_id] = "replied"
                replies_sent += 1
                print(f"   ✓ Replied (id: {response['id']})")
            else:
                print("   ❌ Failed to reply")

    save_replied(replied)
    print(f"\n✅ Done. Sent {replies_sent} replies.")


if __name__ == "__main__":
    main()
