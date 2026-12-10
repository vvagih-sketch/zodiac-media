"""
music.py - picks a licensed track + start time for each Reel and builds the credit line.
"""
import json
import os
import random
import sys
import zlib
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
TRACKS = os.path.join(HERE, "tracks.json")
HISTORY = os.path.join(HERE, "output", "music_history.json")
REQUIRED = ["id", "file", "title", "artist", "source_url", "license", "license_url", "segments"]

FORMAT_MOOD = {"cosmic_weather": "calm", "moon_mood": "calm", "theme_forecast": "tender",
               "top3": "uplifting", "spotlight": "uplifting", "send_friend": "uplifting",
               "event_alert": "dramatic"}


def load_tracks():
    with open(TRACKS, encoding="utf-8-sig") as f:
        tracks = json.load(f)["tracks"]
    for t in tracks:
        missing = [k for k in REQUIRED if not t.get(k)]
        if missing:
            raise ValueError(f"track {t.get('id', '?')}: missing {', '.join(missing)} in tracks.json")
        t["path"] = os.path.join(HERE, *t["file"].split("/"))
    return tracks


def credit_line(t, edited=True):
    s = (f'Music: "{t["title"]}" by {t["artist"]} - {t["source_url"]} - '
         f'licensed under {t["license"]} ({t["license_url"]}).')
    return s + (" Edited: trimmed and faded." if edited else "")


def _history():
    if os.path.exists(HISTORY):
        with open(HISTORY, encoding="utf-8-sig") as f:
            return json.load(f)
    return []


def pick(day, mood=None, avoid_days=10, record=True):
    """Choose (track, segment) with deterministic daily rotation + dynamic offset."""
    tracks = [t for t in load_tracks() if os.path.exists(t["path"])]
    if not tracks:
        raise FileNotFoundError("No audio files found. Put mp3 files in audio folder.")

    # Sort tracks deterministically by id
    tracks = sorted(tracks, key=lambda x: x["id"])

    # Rotate track index by day ordinal
    day_no = day.toordinal()
    track_idx = day_no % len(tracks)
    t = tracks[track_idx]

    # Pick segment by day rotation
    segments = t.get("segments", [])
    if segments:
        segment_idx = (day_no // len(tracks)) % len(segments)
        s = segments[segment_idx]
    else:
        s = {"start": 0, "mood": "calm"}

    # Dynamic offset (0 to 14s shift)
    day_hash = zlib.crc32(f"{day.isoformat()}{t['id']}{s['start']}".encode())
    dynamic_offset = day_hash % 15
    start_time = max(0, s["start"] + dynamic_offset)

    if record:
        os.makedirs(os.path.dirname(HISTORY), exist_ok=True)
        hist = _history()
        hist = [h for h in hist if h["day"] != day.isoformat()] + [{"day": day.isoformat(), "id": t["id"], "start": s["start"]}]
        with open(HISTORY, "w", encoding="utf-8") as f:
            json.dump(hist[-200:], f, indent=1)

    return {"path": t["path"], "start": start_time, "mood": s.get("mood", "calm"), "title": t["title"],
            "artist": t["artist"], "credit": credit_line(t)}


def list_tracks():
    try:
        tracks = load_tracks()
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f"Problem with tracks.json: {e}")
    ok = 0
    for t in tracks:
        found = os.path.exists(t["path"])
        ok += found
        moods = ", ".join(f"{s['mood']}@{s['start']}s" for s in t.get("segments", []))
        print(f"{'OK     ' if found else 'MISSING'} {t['title']} - {t['artist']} [{t['license']}]  {moods}")
        if not found:
            print(f"        file not found: {t['file']}")
    print(f"\n{ok} of {len(tracks)} track file(s) found.")


if __name__ == "__main__":
    a = sys.argv[1:]
    if "--pick" in a:
        d = date.fromisoformat(a[a.index("--pick") + 1])
        m = a[a.index("--mood") + 1] if "--mood" in a else None
        print(json.dumps(pick(d, m, record=False), indent=2))
    else:
        list_tracks()
