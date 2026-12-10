"""
publisher.py - posts due items from schedule.json to Instagram (Graph API). Standard library only.

Runs in GitHub Actions every 15 minutes (see .github/workflows/publish.yml) or on your PC.

    python publisher.py --check            # test your token: prints the account name
    python publisher.py --status           # list scheduled items
    python publisher.py --dry-run          # show what would be posted, call nothing
    python publisher.py                    # post everything that is approved AND due
    python publisher.py --only 2026-11-30-carousel     # post one approved item now

Environment variables:
    IG_TOKEN, IG_ID        your access token and Instagram account ID   (GitHub Secrets)
    MEDIA_BASE_URL         public folder URL of the images (automatic inside GitHub Actions)
    GRAPH_VERSION          default v25.0
    TG_TOKEN, TG_CHAT_ID   optional: Telegram alerts
Nothing here ever prints your token.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEDULE = os.path.join(HERE, "schedule.json")
GRAPH = os.environ.get("GRAPH_HOST", "https://graph.facebook.com").rstrip("/")
VERSION = os.environ.get("GRAPH_VERSION", "v25.0")
MAX_ATTEMPTS = 3          # then the item is marked "failed" and you are told
MAX_PER_RUN = 2           # never flood the account
MAX_LATE_HOURS = 48       # a horoscope for yesterday is useless: skip instead of posting late


class ApiError(Exception):
    pass


class NotReady(Exception):
    pass


# ---------------------------------------------------------------- helpers
def now_utc():
    return datetime.now(timezone.utc)


def parse_when(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def need(name):
    v = os.environ.get(name)
    if not v:
        sys.exit(f"Missing environment variable {name}.")
    return v


def notify(text):
    t, c = os.environ.get("TG_TOKEN"), os.environ.get("TG_CHAT_ID")
    if not (t and c):
        return
    try:
        data = urllib.parse.urlencode({"chat_id": c, "text": text[:3500]}).encode()
        urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{t}/sendMessage", data=data), timeout=20)
    except Exception:
        pass


def api(method, path, params=None, retries=2):
    """Call the Graph API. Errors never include the token."""
    p = dict(params or {})
    p["access_token"] = need("IG_TOKEN")
    url = f"{GRAPH}/{VERSION}/{path.lstrip('/')}"
    data = None
    if method == "GET":
        url += "?" + urllib.parse.urlencode(p)
    else:
        data = urllib.parse.urlencode(p).encode()
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method), timeout=90) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            try:
                err = json.loads(body).get("error", {})
            except ValueError:
                err = {}
            transient = e.code >= 500 or err.get("is_transient") or err.get("code") in (1, 2, 4, 17, 32, 613)
            if transient and attempt < retries:
                time.sleep(5 * (attempt + 1))
                continue
            raise ApiError(f"HTTP {e.code}: {err.get('message', body[:200])} "
                           f"(code {err.get('code')}, subcode {err.get('error_subcode')})")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if attempt < retries:
                time.sleep(5 * (attempt + 1))
                continue
            raise ApiError(f"network error ({e.__class__.__name__})")


def url_ok(url):
    try:
        req = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status == 200
    except Exception:
        return False


def wait_finished(container_id, timeout=300):
    end = time.time() + timeout
    while time.time() < end:
        s = api("GET", container_id, {"fields": "status_code,status"})
        code = s.get("status_code")
        if code == "FINISHED":
            return
        if code in ("ERROR", "EXPIRED"):
            raise ApiError(f"container {code}: {s.get('status', '')}")
        time.sleep(4)
    raise ApiError("timed out waiting for Instagram to process the media")


def base_url():
    b = os.environ.get("MEDIA_BASE_URL")
    if not b and os.environ.get("GITHUB_REPOSITORY"):
        b = f"https://raw.githubusercontent.com/{os.environ['GITHUB_REPOSITORY']}/{os.environ.get('GITHUB_REF_NAME', 'main')}/"
    if not b:
        sys.exit("Set MEDIA_BASE_URL (the public URL of your repo's raw folder).")
    return b if b.endswith("/") else b + "/"


# ---------------------------------------------------------------- posting
def publish_item(item, ig):
    urls = [base_url() + urllib.parse.quote(p) for p in item["images"]]
    for u in urls:
        if not url_ok(u):
            raise NotReady(f"media not reachable yet: {u}")
            
    if item["type"] == "image":
        c = api("POST", f"{ig}/media", {"image_url": urls[0], "caption": item["caption"]})["id"]
        wait_finished(c)
        
    elif item["type"] == "reels":
        # Reels require a video URL, media_type=REELS, and a longer processing timeout
        c = api("POST", f"{ig}/media", {
            "media_type": "REELS",
            "video_url": urls[0],
            "caption": item["caption"],
            "share_to_feed": "true"
        })["id"]
        wait_finished(c, 300) # 5 minutes for video processing
        
    elif item["type"] == "carousel":
        if not 2 <= len(urls) <= 10:
            raise ApiError("a carousel needs 2 to 10 images")
        kids = [api("POST", f"{ig}/media", {"image_url": u, "is_carousel_item": "true"})["id"] for u in urls]
        for k in kids:
            wait_finished(k, 120)
        c = api("POST", f"{ig}/media", {"media_type": "CAROUSEL", "children": ",".join(kids),
                                         "caption": item["caption"]})["id"]
        wait_finished(c)
        
    else:
        raise ApiError(f"unknown item type {item['type']}")
        
    # publishing is the one step we never retry blindly (a retry could double-post)
    return api("POST", f"{ig}/media_publish", {"creation_id": c}, retries=0)["id"]


def already_posted(item, ig):
    """Guard against double posts (e.g. publish worked but saving the state failed)."""
    r = api("GET", f"{ig}/media", {"fields": "caption,timestamp,permalink", "limit": "10"})
    cutoff = now_utc() - timedelta(hours=20)
    want = item["caption"].strip()[:80]
    for m in r.get("data", []):
        try:
            ts = datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
        except (KeyError, ValueError):
            continue
        if ts >= cutoff and (m.get("caption") or "").strip()[:80] == want:
            return m
    return None


# ---------------------------------------------------------------- schedule file
def load():
    if not os.path.exists(SCHEDULE):
        return []
    with open(SCHEDULE, encoding="utf-8-sig") as f:      # tolerate a BOM added by Windows editors
        return json.load(f)


def save(items):
    tmp = SCHEDULE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=2, ensure_ascii=False)
    os.replace(tmp, SCHEDULE)


def show_status(items):
    if not items:
        print("schedule.json is empty.")
    for i in sorted(items, key=lambda x: x["when_utc"]):
        extra = f"  ({i['last_error'][:70]})" if i.get("last_error") and i["status"] != "published" else ""
        print(f"{i['id']:28} {i['type']:9} {i['when_utc']:21} {i['status']:10} attempts={i.get('attempts', 0)}{extra}")


def run(args):
    items, now = load(), now_utc()
    ig = need("IG_ID")
    if args.only:
        todo = [i for i in items if i["id"] == args.only and i["status"] == "approved"]
        if not todo:
            sys.exit(f"No approved item with id {args.only}. Use --status to see the list.")
    else:
        todo = []
        for i in items:
            if i["status"] != "approved" or parse_when(i["when_utc"]) > now:
                continue
            if now - parse_when(i["when_utc"]) > timedelta(hours=MAX_LATE_HOURS):
                i["status"], i["last_error"] = "expired", f"more than {MAX_LATE_HOURS}h late, not posted"
                notify(f"Zodiac: {i['id']} expired (too late to post).")
                print(f"{i['id']}: expired (too late)")
                continue
            todo.append(i)
        todo.sort(key=lambda x: x["when_utc"])
        todo = todo[:MAX_PER_RUN]
    if not todo:
        print("Nothing due.")
        save(items)
        return
    for item in todo:
        if args.dry_run:
            print(f"[dry run] would post {item['id']}: {len(item['images'])} media item(s), caption {item['caption'][:50]!r}...")
            continue
        print(f"Posting {item['id']} ...")
        item["updated_utc"] = now_utc().isoformat(timespec="seconds")
        try:
            dup = already_posted(item, ig)
            if dup:
                item.update(status="published", published_id=dup.get("id", ""), permalink=dup.get("permalink", ""),
                            last_error="recovered: found on the account already")
                print("  already on the account, marked as published")
            else:
                media_id = publish_item(item, ig)
                item.update(status="published", published_id=media_id, last_error="")
                print(f"  published (media id {media_id})")
                notify(f"Zodiac: published {item['id']}")
                if os.path.exists(os.path.join(HERE, "broadcast.py")):
                    try:
                        subprocess.run([sys.executable, "broadcast.py", item["id"].split("-")[0]], check=False)
                    except Exception as exc:
                        print(f"  Telegram broadcast note: {exc}")
        except NotReady as e:
            item["last_error"] = str(e)
            print(f"  waiting: {e}")
        except ApiError as e:
            item["attempts"] = item.get("attempts", 0) + 1
            item["last_error"] = str(e)[:300]
            print(f"  FAILED (attempt {item['attempts']}/{MAX_ATTEMPTS}): {e}")
            if item["attempts"] >= MAX_ATTEMPTS:
                item["status"] = "failed"
                notify(f"Zodiac: {item['id']} FAILED after {MAX_ATTEMPTS} attempts: {item['last_error']}")
        save(items)
    if args.dry_run:
        return


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only")
    args = ap.parse_args()
    if args.status:
        return show_status(load())
    if args.check:
        try:
            r = api("GET", need("IG_ID"), {"fields": "username"})
            print(f"Token works. Connected as @{r.get('username', '?')}")
        except ApiError as e:
            sys.exit(f"Check failed: {e}")
        return
    run(args)


if __name__ == "__main__":
    main()