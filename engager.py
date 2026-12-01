"""
engager.py - replies to Instagram comments containing zodiac signs.

Processes recent posts including Reels, images, videos and carousels.
"""

import difflib
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPLIED_FILE = os.path.join(HERE, "replied_comments.json")
GRAPH = os.environ.get("GRAPH_HOST", "https://graph.facebook.com").rstrip("/")
VERSION = os.environ.get("GRAPH_VERSION", "v25.0")

# Conservative limits help avoid repetitive, bulk-like activity.
MAX_MEDIA_PER_RUN = 10
MAX_REPLIES_PER_RUN = 3
COMMENTS_PER_MEDIA = 50

# Random pause between replies, in seconds.
MIN_REPLY_DELAY_SECONDS = 45
MAX_REPLY_DELAY_SECONDS = 120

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
    "tauris": "taurus",
    "gemini": "gemini",
    "gemine": "gemini",
    "gemeni": "gemini",
    "cancer": "cancer",
    "leo": "leo",
    "lio": "leo",
    "leos": "leo",
    "virgo": "virgo",
    "libra": "libra",
    "scorpio": "scorpio",
    "sagittarius": "sagittarius",
    "sagitarious": "sagittarius",
    "saggitarius": "sagittarius",
    "capricorn": "capricorn",
    "aquarius": "aquarius",
    "aquarious": "aquarius",
    "pisces": "pisces",
    "pices": "pisces",
    "piscies": "pisces",
}

READING_INTROS = [
    "Here’s today’s {sign} reading:",
    "A message for {sign} today:",
    "{sign}, today’s energy points to:",
    "For {sign}, the focus today is:",
    "Today’s guidance for {sign}:",
    "The theme for {sign} right now:",
    "{sign}, here’s something to consider today:",
    "Today’s reading for {sign}:",
]

READING_CLOSERS = [
    "",
    "Hope this resonates.",
    "Take what feels useful.",
    "Wishing you a grounded day.",
    "Something to reflect on today.",
    "Keep this in mind as the day unfolds.",
    "Trust your own judgment too.",
    "Hope your day treats you well.",
]

# Mention the bio sparingly. Do not add it to every reply.
BIO_MENTIONS = [
    "You can find the daily reading link in our bio.",
    "The link for daily readings is in our bio.",
    "Daily readings are linked in our bio.",
]


def build_reply(sign, reading):
    """Build a varied, useful reply without repeating the same promotion."""
    intro = random.choice(READING_INTROS).format(sign=sign)
    closer = random.choice(READING_CLOSERS)

    reply = f"{intro}\n\n{reading}"

    if closer:
        reply += f"\n\n{closer}"

    # Add a bio mention to only around 1 in 4 replies.
    if random.random() < 0.25:
        reply += f"\n\n{random.choice(BIO_MENTIONS)}"

    return reply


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

            reply_text = build_reply(found_sign, reading)

            print(f"💬 Replying to @{username}...")

            # Pause before replying to avoid a burst of automated activity.
            delay = random.uniform(
                MIN_REPLY_DELAY_SECONDS,
                MAX_REPLY_DELAY_SECONDS,
            )
            print(f"⏳ Waiting {delay:.0f} seconds before replying...")
            time.sleep(delay)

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
