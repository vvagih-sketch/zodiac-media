"""
prepare.py - copies a finished carousel or reel into your GitHub repo folder and schedules it.
"""
import argparse
import re
import glob
import json
import os
import shutil
import sys
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
WORKFLOW = """name: publish
on:
  schedule:
    - cron: "*/15 * * * *"
  workflow_dispatch:
concurrency:
  group: publish
  cancel-in-progress: false
permissions:
  contents: write
jobs:
  publish:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Publish due posts
        env:
          IG_TOKEN: ${{ secrets.IG_TOKEN }}
          IG_ID: ${{ secrets.IG_ID }}
        run: python publisher.py
      - name: Save state
        if: always()
        run: |
          git config user.name "zodiac-bot"
          git config user.email "zodiac-bot@users.noreply.github.com"
          git add schedule.json
          git diff --staged --quiet || (git commit -m "update schedule" && git pull --rebase && git push)
"""

def load(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    return []

def init(repo):
    os.makedirs(os.path.join(repo, ".github", "workflows"), exist_ok=True)
    shutil.copy(os.path.join(HERE, "publisher.py"), os.path.join(repo, "publisher.py"))
    with open(os.path.join(repo, ".github", "workflows", "publish.yml"), "w", encoding="utf-8", newline="\n") as f:
        f.write(WORKFLOW)
    sched = os.path.join(repo, "schedule.json")
    if not os.path.exists(sched):
        with open(sched, "w", encoding="utf-8") as f:
            f.write("[]\n")
    print("Repo prepared: publisher.py, schedule.json and .github/workflows/publish.yml are in place.")

def prepare(day, repo, time_utc
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(day)):
        sys.exit(f"Error: Invalid date format '{day}'. Expected YYYY-MM-DD (e.g. 2026-12-11).")
="00:00", approve=True, prune_days=14):
    src = os.path.join(HERE, "output", day)
    video = os.path.join(src, "reel.mp4")
    slides = sorted(glob.glob(os.path.join(src, "carousel_*.jpg")))
    
    is_reel = os.path.exists(video)
    
    if not is_reel and not slides:
        sys.exit(f"No slides or video in {src}.")

    sched = os.path.join(repo, "schedule.json")
    items = load(sched)
    
    # Use 00:00:00Z of that date so it is immediately due all day
    when_utc = f"{day}T00:00:00Z"
    
    # --- 1. SCHEDULE CAROUSEL ---
    if slides:
        dest = os.path.join(repo, "media", day, "carousel")
        os.makedirs(dest, exist_ok=True)
        rel = []
        for s in slides:
            shutil.copy(s, dest)
            rel.append(f"media/{day}/carousel/{os.path.basename(s)}")
        
        cap_path = os.path.join(src, "caption.txt")
        caption = open(cap_path, encoding="utf-8-sig").read().strip() if os.path.exists(cap_path) else ""
        
        item_id = f"{day}-carousel"
        old = next((i for i in items if i["id"] == item_id), None)
        if not (old and old["status"] == "published"):
            item = {
                "id": item_id, 
                "type": "carousel", 
                "when_utc": when_utc, 
                "images": rel,
                "caption": caption, 
                "status": "approved" if approve else "pending", 
                "attempts": 0,
                "last_error": ""
            }
            items = [i for i in items if i["id"] != item_id] + [item]
            print(f"Scheduled {item_id} for {when_utc} as {item['status'].upper()}.")

    # --- 2. SCHEDULE REEL ---
    if is_reel:
        dest = os.path.join(repo, "media", day, "reel")
        os.makedirs(dest, exist_ok=True)
        shutil.copy(video, dest)
        rel = [f"media/{day}/reel/reel.mp4"]
        
        cap_path = os.path.join(src, "reel_caption.txt")
        caption = open(cap_path, encoding="utf-8-sig").read().strip() if os.path.exists(cap_path) else ""
        
        item_id = f"{day}-reels"
        old = next((i for i in items if i["id"] == item_id), None)
        if not (old and old["status"] == "published"):
            item = {
                "id": item_id, 
                "type": "reels", 
                "when_utc": when_utc, 
                "images": rel,
                "caption": caption, 
                "status": "approved" if approve else "pending", 
                "attempts": 0,
                "last_error": ""
            }
            items = [i for i in items if i["id"] != item_id] + [item]
            print(f"Scheduled {item_id} for {when_utc} as {item['status'].upper()}.")

    # --- 3. COPY READINGS DATA ---
    dest_data = os.path.join(repo, "data")
    os.makedirs(dest_data, exist_ok=True)
    shutil.copy(os.path.join(HERE, "output", f"readings_{day}.json"), os.path.join(dest_data, f"readings_{day}.json"))

    # --- 4. SAVE SCHEDULE ---
    with open(sched, "w", encoding="utf-8") as f:
        json.dump(sorted(items, key=lambda x: (x["when_utc"], x["type"])), f, indent=2, ensure_ascii=False)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("day", nargs="?")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--time", default="16:00")
    ap.add_argument("--approve", action="store_true")
    ap.add_argument("--init", action="store_true")
    a = ap.parse_args()
    if a.init:
        init(a.repo)
    elif a.day:
        prepare(a.day, a.repo, a.time, a.approve)
    else:
        ap.error("give a date like 2026-11-30, or --init")