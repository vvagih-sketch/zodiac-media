"""
designer.py (ARABIC) - renders the daily Arabic carousel (1080 x 1350 JPEGs) from the ENGLISH
readings JSON that writer.py produced.

The English readings are translated to Modern Standard Arabic with the same local Ollama model
writer.py uses. Every translation is cached in output/translations_ar.json, so each sentence is
translated only once (the carousel and the reel share the same cache).

Run:
    python designer.py 2026-11-30
    python designer.py 2026-11-30 --src ../english_project/output/readings_2026-11-30.json

Install:  python -m pip install pillow numpy arabic-reshaper python-bidi

Fonts (put the .ttf files in a folder named "fonts" next to this script):
    Harmattan   Arabic headings + body   https://fonts.google.com/specimen/Harmattan
    (Cairo / Tajawal / Amiri / Noto Naskh Arabic also work; Windows falls back to Segoe UI / Arial)
    NotoSansSymbols-Regular.ttf  (zodiac symbols; Windows "Segoe UI Symbol" is used automatically)

RULE USED EVERYWHERE IN THIS FILE: functions take LOGICAL (normal typed) Arabic text and shape it
exactly once, right before drawing. wrap() therefore returns logical lines.
"""
import atexit
import copy
import fnmatch
import functools
import json
import math
import os
import re
import sys
import time
import traceback
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

import arabic_reshaper
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

try:
    from bidi.algorithm import get_display
except ImportError:                                   # newer python-bidi
    from bidi import get_display

from astro import SIGNS, ELEMENT

W, H = 1080, 1350
HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(HERE, "fonts")

HANDLE = "@astroooreadings_arabic"
HANDLE_AR = ""        # optional Arabic display name for the footer, e.g. "توقعات الأبراج"; empty = show the @handle
HANDLE_TEXT = HANDLE_AR or HANDLE
TELEGRAM_LINE = ""
LOVE_LABEL = "في الحب"      # pill label for the "love" line (was "لنفسك" = "for yourself")
TIP_LABEL = "نصيحة"

GOLD = (233, 207, 148)
BODY = (244, 240, 255)
MUTED = (178, 170, 214)
ACCENT = {"fire": (255, 140, 96), "earth": (132, 208, 142),
          "air": (130, 196, 255), "water": (196, 150, 255)}
TINT = {"fire": (190, 64, 44), "earth": (38, 120, 76),
        "air": (46, 104, 200), "water": (110, 56, 190)}

# ======================= Arabic vocabulary =======================
AR_SIGNS = {"Aries": "الحمل", "Taurus": "الثور", "Gemini": "الجوزاء", "Cancer": "السرطان",
            "Leo": "الأسد", "Virgo": "العذراء", "Libra": "الميزان", "Scorpio": "العقرب",
            "Sagittarius": "القوس", "Capricorn": "الجدي", "Aquarius": "الدلو", "Pisces": "الحوت"}
DATES = {"Aries": "Mar 21 - Apr 19", "Taurus": "Apr 20 - May 20", "Gemini": "May 21 - Jun 20",
         "Cancer": "Jun 21 - Jul 22", "Leo": "Jul 23 - Aug 22", "Virgo": "Aug 23 - Sep 22",
         "Libra": "Sep 23 - Oct 22", "Scorpio": "Oct 23 - Nov 21", "Sagittarius": "Nov 22 - Dec 21",
         "Capricorn": "Dec 22 - Jan 19", "Aquarius": "Jan 20 - Feb 18", "Pisces": "Feb 19 - Mar 20"}
AR_DATES = {"Aries": "21 مارس - 19 أبريل", "Taurus": "20 أبريل - 20 مايو", "Gemini": "21 مايو - 20 يونيو",
            "Cancer": "21 يونيو - 22 يوليو", "Leo": "23 يوليو - 22 أغسطس", "Virgo": "23 أغسطس - 22 سبتمبر",
            "Libra": "23 سبتمبر - 22 أكتوبر", "Scorpio": "23 أكتوبر - 21 نوفمبر",
            "Sagittarius": "22 نوفمبر - 21 ديسمبر", "Capricorn": "22 ديسمبر - 19 يناير",
            "Aquarius": "20 يناير - 18 فبراير", "Pisces": "19 فبراير - 20 مارس"}
AR_ELEMENTS = {"fire": "ناري", "earth": "ترابي", "air": "هوائي", "water": "مائي"}
AR_ELEMENTS_PL = {"fire": "النارية", "earth": "الترابية", "air": "الهوائية", "water": "المائية"}
AR_PLANETS = {"Sun": "الشمس", "Moon": "القمر", "Mercury": "عطارد", "Venus": "الزهرة", "Mars": "المريخ",
              "Jupiter": "المشتري", "Saturn": "زحل", "Uranus": "أورانوس", "Neptune": "نبتون", "Pluto": "بلوتو"}
_PHASES = {"new moon": "المحاق", "waxing crescent": "هلال متزايد", "first quarter": "التربيع الأول",
           "waxing gibbous": "أحدب متزايد", "full moon": "البدر", "waning gibbous": "أحدب متناقص",
           "last quarter": "التربيع الأخير", "third quarter": "التربيع الأخير",
           "waning crescent": "هلال متناقص"}
AR_MOON_PHASES = _PHASES
AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
             "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
AR_WEEKDAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]   # Monday = 0

GLYPH = {s: chr(0x2648 + i) for i, s in enumerate(SIGNS)}
PAIRS = [SIGNS[i:i + 2] for i in range(0, 12, 2)]


def moon_phase_ar(phase):
    return _PHASES.get(str(phase).strip().lower(), phase)


def weekday_ar(d0):          # independent of the computer's locale
    return AR_WEEKDAYS[d0.weekday()]


def month_ar(d0):
    return AR_MONTHS[d0.month - 1]


def planet_ar(name):
    return AR_PLANETS.get(name, name)


# ======================= Arabic text engine =======================
_AR_LETTERS = re.compile(r"[\u0600-\u06FF\u0750-\u077F]")
_SHAPED = re.compile(r"[\uFB50-\uFDFF\uFE70-\uFEFF]")
_reshaper = arabic_reshaper.ArabicReshaper({"delete_harakat": False, "support_ligatures": True})


def has_ar(text):
    t = str(text)
    return bool(_AR_LETTERS.search(t) or _SHAPED.search(t))


@functools.lru_cache(maxsize=16384)
def _ar_cached(text):
    if not text or _SHAPED.search(text) or not _AR_LETTERS.search(text):
        return text
    return get_display(_reshaper.reshape(text), base_dir="R")


def ar(text):
    """Logical text -> display text (joined letters, right-to-left). Safe on Latin/digits and
    never shapes the same string twice (results are cached: wrap() measures the same words many times)."""
    return _ar_cached("" if text is None else str(text))


def text_w(font, text):
    return font.getlength(ar(text))


def dt(draw, xy, text, font, fill, anchor="ms"):
    """draw.text for logical text (shapes once)."""
    draw.text(xy, ar(text), font=font, fill=fill, anchor=anchor)


# ======================= fonts =======================
_SKIP_DIRS = {".git", ".venv", "venv", "env", "node_modules", "__pycache__", "site-packages", "output"}
_index_cache = {}


def _font_files(folder):
    """Every .ttf/.otf under folder, found with ONE directory walk (virtualenvs / output are skipped)."""
    if folder not in _index_cache:
        found = []
        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if d.lower() not in _SKIP_DIRS]
            found += [os.path.join(root, f) for f in files if f.lower().endswith((".ttf", ".otf"))]
        _index_cache[folder] = sorted(found)
    return _index_cache[folder]


def _matches(pat, folder):
    p = pat.lower()
    return [h for h in _font_files(folder)
            if fnmatch.fnmatchcase(os.path.basename(h).lower(), p) and "italic" not in os.path.basename(h).lower()]


def _first(patterns, folders):
    for folder in folders:
        for pat in patterns:
            hits = _matches(pat, folder)
            if hits:
                return hits[0]
    return None


WIN = "C:/Windows/Fonts"
LIN = "/usr/share/fonts/truetype/dejavu"
SEARCH = [FONT_DIR, HERE]
_cache = {}
AR_SCALE = 1.2          # Harmattan is drawn small for its point size; this evens it out with Latin fonts


# BASIC layout on purpose: ar() already shapes + reorders the text. If Pillow used its Raqm engine
# (present in some builds, absent in others) it would shape/reverse a second time and flip the Arabic.
BASIC = getattr(getattr(ImageFont, "Layout", ImageFont), "BASIC", getattr(ImageFont, "LAYOUT_BASIC", 0))


def _set_weight(f, weight):
    """Set the weight axis of a variable font (finds the axis by name, so wdth/wght order does not matter)."""
    if not weight:
        return
    try:
        axes = f.get_variation_axes()
        vals = [a.get("default", a["minimum"]) for a in axes]
        for i, a in enumerate(axes):
            if str(a.get("name", "")).lower().strip("b'\"") == "weight":
                vals[i] = max(a["minimum"], min(a["maximum"], weight))
        f.set_variation_by_axes(vals)
    except Exception:
        pass                                          # static font: nothing to set


def _sized(path, size, weight=None):
    scale = AR_SCALE if "harmattan" in os.path.basename(path).lower() else 1.0
    f = ImageFont.truetype(path, int(round(size * scale)), layout_engine=BASIC)
    _set_weight(f, weight)
    return f


# --- font coverage -------------------------------------------------------------------------
# ar() turns letters into their positional forms (isolated / initial / medial / final), which sit in the
# Unicode block "Arabic Presentation Forms-B" (U+FE70-U+FEFC). Many modern fonts (Harmattan, some Cairo /
# Tajawal builds) do NOT contain that block because they rely on OpenType shaping, and the letters that are
# missing show up as empty boxes. So every font is tested before it is used.
_PF_RANGE = [c for c in range(0xFE70, 0xFEFD) if c != 0xFE75]
_cov_cache = {}


def _missing_forms(path):
    """List of presentation-form code points the font lacks (empty list = font is safe to use)."""
    if path in _cov_cache:
        return _cov_cache[path]
    f = ImageFont.truetype(path, 40, layout_engine=BASIC)

    def sig(ch):
        im = Image.new("L", (80, 80)); ImageDraw.Draw(im).text((10, 10), ch, font=f, fill=255)
        return im.tobytes()
    notdef = sig("\U0010FFFF")
    blank = Image.new("L", (80, 80)).tobytes()
    miss = [c for c in _PF_RANGE if sig(chr(c)) in (notdef, blank)]
    if len(miss) <= 3:
        miss = []
    _cov_cache[path] = miss
    return miss


def _candidates(patterns, folders):
    seen = set()
    for folder in folders:
        for pat in patterns:
            for h in _matches(pat, folder):
                if h not in seen:
                    seen.add(h)
                    yield h


_skipped = {}
_selected_fonts = {}


def _pick(user_patterns, system_names):
    """Find a font with full Arabic presentation-form coverage; cache the selected path."""
    key = (tuple(user_patterns), tuple(system_names))
    if key in _selected_fonts:
        return _selected_fonts[key]
    for p in _candidates(user_patterns, SEARCH):
        print(f"    checking Arabic font: {os.path.basename(p)}", flush=True)
        miss = _missing_forms(p)
        if not miss:
            _selected_fonts[key] = p
            return p
        _skipped[p] = len(miss)
    for p in _candidates(system_names, [WIN, LIN]):
        print(f"    checking system font: {os.path.basename(p)}", flush=True)
        if not _missing_forms(p):
            _selected_fonts[key] = p
            return p
    _selected_fonts[key] = None
    return None


ARABIC_FAMILIES = ["NotoSansArabic", "NotoNaskhArabic", "Amiri", "Cairo", "Tajawal", "IBMPlexSansArabic",
                   "Almarai", "ReemKufi", "Lateef", "Scheherazade", "Harmattan"]


def _user_patterns(weight):
    """Search patterns, best match first (weight-specific files, then any file of the family)."""
    names = {400: ["Regular"], 500: ["Medium", "Regular"], 600: ["SemiBold", "Bold"], 700: ["Bold", "SemiBold"]}[weight]
    out = []
    for fam in ARABIC_FAMILIES:
        for n in names:
            out += [f"{fam}-{n}.ttf", f"{fam}_*-{n}.ttf", f"{fam}-{n}.otf"]
        out += [f"{fam}*.ttf", f"{fam}*.otf"]
    return out


def _need(path):
    if not path:
        raise SystemExit("No usable Arabic font found. Put Noto Sans Arabic (or Amiri / Noto Naskh Arabic) .ttf files in the "
                         "'fonts' folder next to designer.py, then run:  python designer.py --check-fonts")
    return path


def head(size):
    key = ("head", size)
    if key not in _cache:
        _cache[key] = _sized(_need(_pick(_user_patterns(700), ["segoeuib.ttf", "arialbd.ttf", "tahomabd.ttf", "DejaVuSans-Bold.ttf"])), size, 700)
    return _cache[key]


def body(size, weight=500):
    key = ("body", size, weight)
    if key not in _cache:
        w_ = min((400, 500, 600, 700), key=lambda x: abs(x - weight))
        win = ["segoeuib.ttf", "arialbd.ttf", "tahomabd.ttf"] if w_ >= 600 else ["segoeui.ttf", "arial.ttf", "tahoma.ttf"]
        _cache[key] = _sized(_need(_pick(_user_patterns(w_), win + ["DejaVuSans.ttf"])), size, w_)
    return _cache[key]


def _glyph_ok(font):
    def sig(ch):
        im = Image.new("L", (160, 160)); ImageDraw.Draw(im).text((10, 10), ch, font=font, fill=255)
        return im.tobytes()
    return sig("\u2648") != sig("\U0010FFFF") and sig("\u2653") != sig("\U0010FFFF")


def glyph_font(size):
    key = ("glyph", size)
    if key not in _cache:
        for patterns, folders in ((["NotoSansSymbols*.ttf"], SEARCH), (["seguisym.ttf"], [WIN]),
                                  (["DejaVuSans.ttf"], [LIN])):
            p = _first(patterns, folders)
            if p and _glyph_ok(ImageFont.truetype(p, 40, layout_engine=BASIC)):
                _cache[key] = ImageFont.truetype(p, size, layout_engine=BASIC)
                break
        else:
            raise SystemExit("No font with zodiac symbols found. Put NotoSansSymbols-Regular.ttf in the fonts folder.")
    return _cache[key]


# ======================= drawing helpers =======================
def tracked(draw, x, y, text, font, fill, tracking=0, align="l"):
    """Text on a baseline (anchor x by left / middle / right). Latin text gets letter-spacing;
    Arabic is drawn as one joined string (spacing would break the letter joins)."""
    text = str(text)
    if has_ar(text):
        s = ar(text)
        draw.text((x, y), s, font=font, fill=fill, anchor={"m": "ms", "r": "rs"}.get(align, "ls"))
        return font.getlength(s)
    ws = [font.getlength(c) for c in text]
    total = sum(ws) + tracking * (len(text) - 1)
    x = x - (total / 2 if align == "m" else total if align == "r" else 0)
    for c, w_ in zip(text, ws):
        draw.text((x, y), c, font=font, fill=fill, anchor="ls")
        x += w_ + tracking
    return total


def longest_word(text, font):
    return max((text_w(font, w_) for w_ in str(text).split()), default=0)


def fit_text(draw, text, font_fn, max_w, start, minimum, step=2):
    """Largest font whose longest word fits max_w."""
    size = start
    while size > minimum and longest_word(text, font_fn(size)) > max_w:
        size -= step
    return font_fn(size)


def wrap(text, font, max_w):
    """Greedy word wrap measured on the SHAPED width. Returns LOGICAL lines (shape each when drawing)."""
    lines, cur = [], ""
    for w_ in str(text).split():
        test = (cur + " " + w_).strip()
        if text_w(font, test) <= max_w or not cur:
            cur = test
        else:
            lines.append(cur); cur = w_
    return lines + ([cur] if cur else [])


def glow_text(img, xy, text, font, fill, glow, radius=14, anchor="ms"):
    s = ar(text)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).text(xy, s, font=font, fill=glow + (190,), anchor=anchor)
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(radius)))
    ImageDraw.Draw(img).text(xy, s, font=font, fill=fill, anchor=anchor)


def sparkle(draw, cx, cy, r, fill):
    pts = []
    for i in range(8):
        ang = math.pi / 4 * i
        rad = r if i % 2 == 0 else r * 0.22
        pts.append((cx + rad * math.cos(ang), cy - rad * math.sin(ang)))
    draw.polygon(pts, fill=fill)


def overlay():
    return Image.new("RGBA", (W * 2, H * 2), (0, 0, 0, 0))     # drawn at 2x, downscaled = smooth edges


def merge(img, ov):
    """Downscale + composite only the drawn region of a 2x overlay (a full-frame LANCZOS resize per
    small pill/ring was ~70% of the render time)."""
    bb = ov.getbbox()
    if not bb:
        return
    x0, y0 = max(0, bb[0] // 2 - 1), max(0, bb[1] // 2 - 1)
    x1, y1 = min(W, math.ceil(bb[2] / 2) + 1), min(H, math.ceil(bb[3] / 2) + 1)
    piece = ov.crop((x0 * 2, y0 * 2, x1 * 2, y1 * 2)).resize((x1 - x0, y1 - y0), Image.LANCZOS)
    img.alpha_composite(piece, (x0, y0))


def C2(v):
    return v * 2


# ======================= background =======================
def background(seed, n_slides, idx, tint_top, tint_bot, margins_only=False):
    rng = np.random.default_rng(seed)
    field = np.zeros((H, W), np.float32)
    amp, total = 1.0, 0.0
    for cols, rows in ((3, 4), (6, 8), (12, 16), (24, 32)):
        pano = rng.random((rows, cols * n_slides)).astype(np.float32)       # one panorama across all slides
        crop = pano[:, idx * cols:(idx + 1) * cols]
        im = Image.fromarray(np.ascontiguousarray(crop, dtype=np.float32)).resize((W, H), Image.BICUBIC)
        field += np.asarray(im, np.float32) * amp
        total += amp; amp *= 0.5
    field /= total
    neb = np.clip((field - 0.40) * 2.7, 0, 1) ** 1.4
    t = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    base = np.array((7, 7, 24), np.float32) * (1 - t) + np.array((22, 12, 46), np.float32) * t
    tint = np.array(tint_top, np.float32) * (1 - t) + np.array(tint_bot, np.float32) * t
    img = base + neb[..., None] * tint * 1.15
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)                          # vignette
    d = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
    img *= (1 - 0.30 * np.clip(d, 0, 1.2) ** 2)[..., None]
    img += np.random.default_rng(seed + 99).normal(0, 1.0, (H, W, 1)).astype(np.float32)   # fine grain
    out = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")

    srng = np.random.default_rng(seed * 31 + idx)                            # stars
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0)); sd = ImageDraw.Draw(layer)
    for _ in range(420):
        x, y = srng.integers(0, W), srng.integers(0, H)
        b = srng.random() ** 3
        a = int(60 + 195 * b)
        r = 1.6 if b > 0.5 else 1.0
        sd.ellipse((x - r, y - r, x + r, y + r), fill=(255, 250, 240, a))
    glow = layer.filter(ImageFilter.GaussianBlur(5))
    out.alpha_composite(glow); out.alpha_composite(layer)
    ov = overlay(); od = ImageDraw.Draw(ov)
    for _ in range(7):
        sx = srng.integers(40, W - 40)
        if margins_only:                                   # stay in the side margins, clear of the text
            sx = srng.integers(30, 150) if srng.random() < 0.5 else srng.integers(W - 150, W - 30)
        sparkle(od, sx * 2, srng.integers(40, H - 40) * 2,
                srng.integers(14, 30), (255, 244, 220, int(srng.integers(120, 220))))
    merge(out, ov)
    return out


# ======================= slide parts =======================
def footer(img, idx, n):
    d = ImageDraw.Draw(img)
    r, gap = 6, 26
    x0 = W / 2 - gap * (n - 1) / 2
    for i in range(n):
        cx = x0 + i * gap
        fill = GOLD if i == idx else (90, 84, 130)
        d.ellipse((cx - r, 1240 - r, cx + r, 1240 + r), fill=fill)
    tracked(d, W / 2, 1296, HANDLE_TEXT, body(30, 600), MUTED, tracking=1, align="m")
    if idx < n - 1:                                                           # swipe arrow
        ov = overlay(); od = ImageDraw.Draw(ov)
        x, y = (W - 70) * 2, 1290 * 2
        od.line((x - 36, y, x + 8, y), fill=GOLD + (230,), width=5)
        od.line((x - 8, y - 14, x + 8, y, ), fill=GOLD + (230,), width=5)
        od.line((x - 8, y + 14, x + 8, y), fill=GOLD + (230,), width=5)
        merge(img, ov)


def glass_card(img, box, accent):
    x0, y0, x1, y1 = box
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((x0, y0 + 14, x1, y1 + 14), 36, fill=(0, 0, 0, 120))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(22)))
    region = img.crop(box).filter(ImageFilter.GaussianBlur(16))          # stars melt into soft light
    dark = Image.new("RGBA", region.size, (12, 8, 34, 168))
    region.alpha_composite(dark)
    mask = Image.new("L", (region.width * 2, region.height * 2), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), 72, fill=255)
    img.paste(region, (x0, y0), mask.resize(region.size, Image.LANCZOS))
    ov = overlay(); od = ImageDraw.Draw(ov)
    od.rounded_rectangle([v * 2 for v in box], 72, outline=accent + (130,), width=3)
    od.rounded_rectangle([(x0 + 2) * 2, (y0 + 2) * 2, (x1 - 2) * 2, (y1 - 2) * 2], 70,
                         outline=(255, 255, 255, 36), width=2)
    merge(img, ov)


def sign_glyph(img, cx, cy, sign, size=112):
    acc = ACCENT[ELEMENT[sign]]
    ov = overlay(); od = ImageDraw.Draw(ov)
    R = size // 2
    od.ellipse(((cx - R) * 2, (cy - R) * 2, (cx + R) * 2, (cy + R) * 2),
               fill=(255, 255, 255, 14), outline=acc + (230,), width=4)
    od.ellipse(((cx - R + 9) * 2, (cy - R + 9) * 2, (cx + R - 9) * 2, (cy + R - 9) * 2),
               outline=acc + (80,), width=2)
    merge(img, ov)
    glow_text(img, (cx, cy + 2), GLYPH[sign], glyph_font(int(size * 0.5)), acc, acc, radius=10, anchor="mm")


def pill(img, x, y, label, accent, right=False):
    """Small rounded label. x is the LEFT edge, or the RIGHT edge when right=True."""
    d = ImageDraw.Draw(img)
    f = body(19, 700)
    if has_ar(label):
        w_ = text_w(f, label) + 34
    else:
        w_ = sum(f.getlength(c) for c in label) + 3 * (len(label) - 1) + 30
    if right:
        x = x - w_
    ov = overlay(); od = ImageDraw.Draw(ov)
    od.rounded_rectangle((x * 2, (y - 26) * 2, (x + w_) * 2, (y + 12) * 2), 34,
                         fill=accent + (40,), outline=accent + (170,), width=2)
    merge(img, ov)
    tracked(d, x + w_ / 2, y - 1, label, f, accent, tracking=3, align="m")
    return w_


def sign_block(img, box, sign, r):
    """One sign card, mirrored for right-to-left reading."""
    x0, y0, x1, y1 = box
    acc = ACCENT[ELEMENT[sign]]
    glass_card(img, box, acc)
    d = ImageDraw.Draw(img)
    pad = 46
    gcx = x1 - pad - 56                                       # glyph sits on the RIGHT
    sign_glyph(img, gcx, y0 + 40 + 56, sign)
    tr = gcx - 56 - 28                                        # right edge of the name block
    name = AR_SIGNS[sign]
    nf = fit_text(d, name, head, tr - (x0 + pad + 190), 64, 36)
    dt(d, (tr, y0 + 40 + 62), name, nf, GOLD, "rs")
    dt(d, (tr, y0 + 40 + 100), AR_DATES[sign], body(21, 600), MUTED, "rs")
    pill(img, x0 + pad, y0 + 40 + 36, AR_ELEMENTS[ELEMENT[sign]], acc)          # element pill on the LEFT

    dy = y0 + 40 + 112 + 24                                   # divider
    d.line((x0 + pad, dy, x1 - pad, dy), fill=acc + (110,), width=2)
    inner_w = x1 - x0 - 2 * pad
    avail = y1 - 34 - (dy + 28)

    for rsize in range(31, 17, -1):                           # shrink until everything fits the card
        rf, sf = body(rsize, 500), body(max(18, rsize - 4), 500)
        lr, ls = int(rf.size * 1.5), int(sf.size * 1.5)
        rl = wrap(r["reading"], rf, inner_w)
        ll = wrap(r["love"], sf, inner_w - 120)
        tl = wrap(r["tip"], sf, inner_w - 120)
        need = len(rl) * lr + 22 + len(ll) * ls + 14 + len(tl) * ls + 8
        if need <= avail:
            break
    else:
        print(f"  WARNING: {sign} text does not fit its card (over by {need - avail}px at the minimum size)", flush=True)
    used = need - 8
    y = dy + 28 + max(0, min(34, (avail - used) // 2)) + int(rf.size * 0.95)
    for ln in rl:
        dt(d, (x1 - pad, y), ln, rf, BODY, "rs"); y += lr
    y += 22
    for label, lines in ((LOVE_LABEL, ll), (TIP_LABEL, tl)):
        pill(img, x1 - pad, y, label, acc, right=True)
        for i, ln in enumerate(lines):
            dt(d, (x1 - pad - 118, y + i * ls), ln, sf, BODY, "rs")
        y += len(lines) * ls + 14



def sign_block_large(img, box, sign, r):
    """Single sign card filling the page for maximum readability."""
    x0, y0, x1, y1 = box
    acc = ACCENT[ELEMENT[sign]]
    glass_card(img, box, acc)
    d = ImageDraw.Draw(img)
    pad = 50
    gcx = x1 - pad - 70
    sign_glyph(img, gcx, y0 + 50 + 70, sign)
    tr = gcx - 70 - 36
    name = AR_SIGNS[sign] if "AR_SIGNS" in globals() else sign
    nf = fit_text(d, name, head, tr - (x0 + pad + 220), 86, 48)
    dt(d, (tr, y0 + 50 + 75), name, nf, GOLD, "rs")
    dt(d, (tr, y0 + 50 + 125), AR_DATES[sign] if "AR_DATES" in globals() else "", body(30, 600), MUTED, "rs")
    pill(img, x0 + pad, y0 + 50 + 45, AR_ELEMENTS[ELEMENT[sign]] if "AR_ELEMENTS" in globals() else ELEMENT[sign], acc)

    dy = y0 + 50 + 150 + 30
    d.line((x0 + pad, dy, x1 - pad, dy), fill=acc + (110,), width=2)
    inner_w = x1 - x0 - 2 * pad
    avail = y1 - 40 - (dy + 36)

    for rsize in range(52, 28, -1):
        rf, sf = body(rsize, 500), body(max(20, rsize - 6), 500)
        lr, ls = int(rf.size * 1.5), int(sf.size * 1.5)
        rl = wrap(r["reading"], rf, inner_w)
        ll = wrap(r["love"], sf, inner_w - 120)
        tl = wrap(r["tip"], sf, inner_w - 120)
        need = len(rl) * lr + 22 + len(ll) * ls + 14 + len(tl) * ls + 8
        if need <= avail:
            break
    else:
        print(f"  WARNING: {sign} text does not fit its card (over by {need - avail}px at the minimum size)", flush=True)
    used = need - 8
    y = dy + 28 + max(0, min(34, (avail - used) // 2)) + int(rf.size * 0.95)
    for ln in rl:
        dt(d, (x1 - pad, y), ln, rf, BODY, "rs"); y += lr
    y += 22
    for label, lines in ((LOVE_LABEL, ll), (TIP_LABEL, tl)):
        pill(img, x1 - pad, y, label, acc, right=True)
        for i, ln in enumerate(lines):
            dt(d, (x1 - pad - 118, y + i * ls), ln, sf, BODY, "rs")
        y += len(lines) * ls + 14


def slide_sign(day, idx, n, sign):
    seed = date.fromisoformat(day["date"]).toordinal()
    tint = TINT[ELEMENT[sign]]
    img = background(seed, n, idx, tint, tint)
    sign_block_large(img, (45, 80, W - 45, H - 120), sign, day["readings"][sign])
    footer(img, idx, n)
    return img


# ======================= slides =======================
def slide_sign(day, idx, n, sign):
    seed = date.fromisoformat(day["date"]).toordinal()
    tint = TINT[ELEMENT[sign]]
    img = background(seed, n, idx, tint, tint)
    sign_block_large(img, (45, 80, W - 45, H - 120), sign, day["readings"][sign])
    footer(img, idx, n)
    return img


def wheel(img, cx, cy, facts):
    p = facts["placements"]
    sun_lon = SIGNS.index(p["Sun"]["sign"]) * 30 + p["Sun"]["degree"] + 0.5
    moon_lon = SIGNS.index(p["Moon"]["sign"]) * 30 + p["Moon"]["degree"] + 0.5
    Ro, Ri = 280, 198
    pos = lambda lon, r: (cx + r * math.cos(math.radians(180 + lon)), cy - r * math.sin(math.radians(180 + lon)))
    ov = overlay(); od = ImageDraw.Draw(ov)
    sun_i = SIGNS.index(p["Sun"]["sign"])
    acc = ACCENT[ELEMENT[SIGNS[sun_i]]]
    mid = (Ro + Ri) / 2
    od.arc((C2(cx - Ro), C2(cy - Ro), C2(cx + Ro), C2(cy + Ro)), -(210 + 30 * sun_i) % 360, -(180 + 30 * sun_i) % 360,
           fill=acc + (70,), width=C2(Ro - Ri))
    od.ellipse((C2(cx - Ro), C2(cy - Ro), C2(cx + Ro), C2(cy + Ro)), outline=GOLD + (230,), width=4)
    od.ellipse((C2(cx - Ri), C2(cy - Ri), C2(cx + Ri), C2(cy + Ri)), outline=GOLD + (160,), width=3)
    od.ellipse((C2(cx - Ro - 22), C2(cy - Ro - 22), C2(cx + Ro + 22), C2(cy + Ro + 22)), outline=GOLD + (60,), width=2)
    for i in range(12):
        a, b = pos(30 * i, Ri), pos(30 * i, Ro)
        od.line((C2(a[0]), C2(a[1]), C2(b[0]), C2(b[1])), fill=GOLD + (120,), width=2)
    for deg in range(0, 360, 5):                          # fine ticks on the outside of the outer ring
        a, b = pos(deg, Ro), pos(deg, Ro + (12 if deg % 10 == 0 else 7))
        od.line((C2(a[0]), C2(a[1]), C2(b[0]), C2(b[1])), fill=GOLD + (90,), width=2)
    merge(img, ov)
    for i, s in enumerate(SIGNS):                          # 12 glyphs
        gx, gy = pos(30 * i + 15, mid)
        col = ACCENT[ELEMENT[s]] if i == sun_i else (225, 218, 245)
        ImageDraw.Draw(img).text((gx, gy), GLYPH[s], font=glyph_font(44), fill=col, anchor="mm")
    ov = overlay(); od = ImageDraw.Draw(ov)                # sun + moon markers
    sx, sy = pos(sun_lon, Ro + 34)
    od.ellipse((C2(sx - 15), C2(sy - 15), C2(sx + 15), C2(sy + 15)), fill=GOLD + (255,), outline=(255, 245, 210, 255), width=3)
    od.ellipse((C2(sx - 24), C2(sy - 24), C2(sx + 24), C2(sy + 24)), outline=GOLD + (110,), width=2)
    mx, my = pos(moon_lon, Ro + 34)
    od.ellipse((C2(mx - 14), C2(my - 14), C2(mx + 14), C2(my + 14)), fill=(238, 240, 255, 255))
    od.ellipse((C2(mx - 4), C2(my - 18), C2(mx + 20), C2(my + 6)), fill=(0, 0, 0, 0))      # transparent bite = crescent
    merge(img, ov)


def next_sign(s):
    return SIGNS[(SIGNS.index(s) + 1) % 12]


def sky_notes(facts):
    """Up to two short Arabic notes for the cover / sky scene."""
    p = facts["placements"]
    notes = []
    if facts.get("retrograde"):
        notes.append("تراجع: " + "، ".join(planet_ar(x) for x in facts["retrograde"][:4]))
    if facts.get("new_moon_today"):
        notes.append("المحاق (قمر جديد) اليوم")
    if facts.get("full_moon_today"):
        notes.append("البدر (قمر كامل) اليوم")
    if facts.get("moon_sign_changed"):
        m = p["Moon"]                       # at midday: degree >= 15 means it has not changed yet
        notes.append(f"ينتقل القمر إلى برج {AR_SIGNS[next_sign(m['sign'])]} لاحقاً اليوم" if m["degree"] >= 15
                     else f"دخل القمر برج {AR_SIGNS[m['sign']]} في وقت سابق اليوم")
    return notes


def slide_cover(day, n):
    facts = day["facts"]; d0 = date.fromisoformat(day["date"]); seed = d0.toordinal()
    img = background(seed, n, 0, (96, 60, 190), (40, 70, 170), margins_only=True)
    d = ImageDraw.Draw(img)
    tracked(d, W / 2, 100, "توقعات الأبراج اليومية", body(30, 600), GOLD, align="m")
    tracked(d, W / 2, 158, weekday_ar(d0), body(28, 500), MUTED, align="m")
    glow_text(img, (W / 2, 330), str(d0.day), head(170), BODY, (150, 110, 255), radius=22)
    tracked(d, W / 2, 395, f"{month_ar(d0)} {d0.year}", head(40), GOLD, align="m")
    cx, cy = W / 2, 762
    wheel(img, cx, cy, facts)
    d = ImageDraw.Draw(img)
    p = facts["placements"]
    tracked(d, cx, cy - 56, "القمر في برج", body(23, 600), MUTED, align="m")
    moon_name = AR_SIGNS[p["Moon"]["sign"]]
    mf = fit_text(d, moon_name, head, 340, 70, 36)
    glow_text(img, (cx, cy + 22), moon_name, mf, BODY, (150, 110, 255), radius=14)
    dt(d, (cx, cy + 66), moon_phase_ar(facts["moon_phase"]), body(27, 500), GOLD, "mm")

    ly = 1130                                              # legend (mirrored: Sun on the right)
    ov = overlay(); od = ImageDraw.Draw(ov)
    od.ellipse((C2(W / 2 + 282), C2(ly - 9), C2(W / 2 + 300), C2(ly + 9)), fill=GOLD + (255,))
    od.ellipse((C2(W / 2 - 36), C2(ly - 9), C2(W / 2 - 18), C2(ly + 9)), fill=(238, 240, 255, 255))
    merge(img, ov)
    d = ImageDraw.Draw(img)
    dt(d, (W / 2 + 270, ly), f"الشمس في برج {AR_SIGNS[p['Sun']['sign']]}", body(26, 500), BODY, "rm")
    dt(d, (W / 2 - 48, ly), f"القمر في برج {AR_SIGNS[p['Moon']['sign']]}", body(26, 500), BODY, "rm")

    for i, t in enumerate(sky_notes(facts)[:2]):
        tracked(d, W / 2, 1184 + i * 38, t, body(23, 600), MUTED, align="m")
    tw = tracked(d, W / 2 - 34, 1272, "اسحب لتعرف برجك", body(27, 700), GOLD, align="m")
    ov = overlay(); od = ImageDraw.Draw(ov)
    x, y = (W / 2 - 34 + tw / 2 + 62) * 2, 1264 * 2
    od.line((x - 44, y, x + 6, y), fill=GOLD + (230,), width=5)
    od.line((x - 10, y - 14, x + 6, y), fill=GOLD + (230,), width=5)
    od.line((x - 10, y + 14, x + 6, y), fill=GOLD + (230,), width=5)
    merge(img, ov)
    return img


def slide_cta(day, idx, n):
    seed = date.fromisoformat(day["date"]).toordinal()
    img = background(seed, n, idx, (120, 70, 200), (190, 130, 60))
    d = ImageDraw.Draw(img)
    ov = overlay(); od = ImageDraw.Draw(ov)
    cx, cy = W // 2, 400
    for rr, a in ((150, 200), (190, 100), (230, 50)):
        od.ellipse((C2(cx - rr), C2(cy - rr), C2(cx + rr), C2(cy + rr)), outline=GOLD + (a,), width=3)
    merge(img, ov)
    glow_text(img, (cx, cy + 40), "؟", head(220), GOLD, (190, 130, 255), radius=24, anchor="mm")
    glow_text(img, (W / 2, 720), "ما هو", head(78), BODY, (150, 110, 255), radius=16)
    glow_text(img, (W / 2, 830), "برجك؟", head(112), GOLD, (150, 110, 255), radius=18)
    for i, ln in enumerate(("اكتبه في التعليقات", "لتحصل على قراءتك الشخصية")):
        dt(d, (W / 2, 905 + i * 56), ln, body(38, 500), BODY, "mm")
    labels = ["احفظ", "شارك", "تابع"]                         # first label ends up on the right
    f = body(28, 700)
    widths = [text_w(f, t) + 64 for t in labels]
    gap = 22
    xs, x = [], W / 2 + (sum(widths) + gap * 2) / 2
    for w_ in widths:                                         # lay out right-to-left
        xs.append(x - w_); x -= w_ + gap
    ov = overlay(); od = ImageDraw.Draw(ov)
    for xx, w_ in zip(xs, widths):
        od.rounded_rectangle((C2(xx), C2(1020), C2(xx + w_), C2(1080)), 60, fill=GOLD + (36,), outline=GOLD + (200,), width=3)
    merge(img, ov)
    d = ImageDraw.Draw(img)
    for t, xx, w_ in zip(labels, xs, widths):
        tracked(d, xx + w_ / 2, 1060, t, f, GOLD, align="m")
    if TELEGRAM_LINE:
        d.text((W / 2, 1140), ar(TELEGRAM_LINE), font=body(24, 500), fill=MUTED, anchor="mm")
    tracked(d, W / 2, 1196, "للترفيه فقط", body(21, 600), (140, 132, 180), align="m")
    footer(img, idx, n)
    return img


# ======================= English -> Arabic translation =======================
CACHE_PATH = os.path.join(HERE, "output", "translations_ar.json")
_tcache = None
_GLOSSARY = ", ".join(f"{k} = {v}" for k, v in AR_SIGNS.items())
_SCHEMA = {"type": "object", "properties": {"arabic": {"type": "string"}}, "required": ["arabic"]}
_HARAKAT = re.compile(r"[\u064B-\u065F\u0670]")
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\u2728]")

# Carefully reviewed Arabic translations supplied with this version. These override
# older cache entries that contained mistranslations or mixed scripts.
_CURATED_TRANSLATIONS = json.loads(r"""{
    "Today, the Moon and Sun's journey through your 9th house invites you to explore new horizons with a blend of enthusiasm and wisdom.": "اليوم، يدعوك عبور القمر والشمس في بيتك التاسع إلى استكشاف آفاق جديدة بحماس وحكمة.",
    "Be open to new connections that expand your worldview.": "كن منفتحًا على تكوين علاقات جديدة توسّع نظرتك إلى العالم.",
    "Plan a short trip to a nearby park or nature reserve.": "خطّط لرحلة قصيرة إلى حديقة قريبة أو محمية طبيعية.",
    "With Mercury and Venus moving through your 8th and 7th houses, today invites you to deepen your connections and explore shared mysteries.": "مع انتقال عطارد والزهرة عبر بيتيك الثامن والسابع، يدعوك اليوم إلى تعميق روابطك واستكشاف الأمور الغامضة التي تجمعك بالآخرين.",
    "Be open to new partnerships that challenge and inspire you.": "كن منفتحًا على شراكات جديدة تتحدّى أفكارك وتلهمك.",
    "Taste a new flavor to broaden your culinary horizons.": "جرّب نكهة جديدة لتوسيع آفاقك في عالم الطهي.",
    "Mercury's movement through your 7th house invites you to engage in deep and meaningful conversations. Use this opportunity to express your thoughts clearly and connect with others on a profound level.": "يدعوك عبور عطارد في بيتك السابع إلى خوض أحاديث عميقة وذات معنى. اغتنم هذه الفرصة للتعبير عن أفكارك بوضوح والتواصل مع الآخرين بعمق.",
    "Be patient and understanding in your interactions. Your insights may surprise those around you.": "تحلَّ بالصبر والتفهّم في تعاملك مع الآخرين. فقد تفاجئ ملاحظاتك ورؤيتك من حولك.",
    "Write down your most intriguing ideas for the day.": "دوّن أكثر الأفكار التي تثير فضولك اليوم.",
    "Today, Venus in your 5th house of creativity sparks a playful energy, inviting you to express yourself through fun and enjoyable activities.": "اليوم، يضفي وجود الزهرة في بيتك الخامس، بيت الإبداع، أجواءً مرحة تشجّعك على التعبير عن نفسك من خلال أنشطة ممتعة ومسلية.",
    "Nurture your relationships with small, thoughtful gestures.": "عزّز علاقاتك بلفتات بسيطة تنمّ عن الاهتمام.",
    "Create a cozy reading nook for quiet contemplation.": "أنشئ ركنًا مريحًا للقراءة والتأمل بهدوء.",
    "Today, Mars moves through your 2nd house of resources, urging you to assert your worth confidently. Channel this drive into a personal project that enhances your sense of value.": "اليوم، يعبر المريخ بيتك الثاني، المرتبط بالموارد، ويحثّك على تأكيد قيمتك بثقة. وجّه هذه الطاقة نحو مشروع شخصي يعزّز إحساسك بقيمتك.",
    "Be generous with your time and attention to loved ones.": "كن كريمًا بوقتك واهتمامك مع أحبائك.",
    "Spend twenty minutes decluttering your workspace for clarity.": "خصّص عشرين دقيقة لترتيب مساحة عملك، فذلك يساعدك على صفاء الذهن.",
    "Today's alignment of Mercury and logic invites you to communicate with precision, honing your words to hit their mark.": "يدعوك التوافق بين عطارد والمنطق اليوم إلى التواصل بدقة وصياغة كلماتك بعناية لتصل رسالتك بوضوح.",
    "Show your affection through thoughtful, quiet gestures today.": "عبّر عن محبتك اليوم بلفتات هادئة تنمّ عن الاهتمام.",
    "Read an insightful book to sharpen your analytical skills.": "اقرأ كتابًا ثريًا بالأفكار لتنمية مهاراتك التحليلية.",
    "Today, Venus and the Sun form a dynamic duo, enhancing your ability to express and value your connections. Use this clarity to refine your interactions.": "اليوم، تشكّل الزهرة والشمس معًا طاقة متناغمة تعزّز قدرتك على التعبير عن علاقاتك وتقديرها. استثمر هذا الوضوح لتحسين طريقة تواصلك مع الآخرين.",
    "Be generous with your time, offering support where it's needed.": "كن كريمًا بوقتك، وقدّم الدعم لمن يحتاج إليه.",
    "Plant a small garden to nurture your growing relationships.": "ازرع حديقة صغيرة واعتنِ بها، كرمز لتنمية علاقاتك.",
    "Today, the Moon and Sun together in your 2nd house of resources enhance your natural value system, urging you to reassess your priorities.": "اليوم، يعزّز اجتماع القمر والشمس في بيتك الثاني، بيت الموارد، إحساسك بقيمتك ويحثّك على إعادة تقييم أولوياتك.",
    "Express your feelings through small, meaningful gestures.": "عبّر عن مشاعرك بلفتات صغيرة تحمل معنى عميقًا.",
    "Listen to a new album to discover fresh perspectives.": "استمع إلى ألبوم جديد لاكتشاف أفكار ووجهات نظر مختلفة.",
    "Jupiter's expansive influence may blur the lines between your personal views and those of others, prompting a broader perspective. Consider sharing your insights with a diverse group.": "قد يجعل تأثير المشتري الواسع الحدود بين آرائك الشخصية وآراء الآخرين أقل وضوحًا، ويدفعك إلى تبنّي منظور أشمل. فكّر في مشاركة أفكارك مع مجموعة متنوعة من الأشخاص.",
    "Today, the Sun and Mercury journey through your 12th house, inviting introspection and clarity. Use this reflective time to refine your ambitions.": "اليوم، يمرّ كلٌّ من الشمس وعطارد عبر بيتك الثاني عشر، ما يتيح لك التأمل واكتساب الوضوح. استثمر هذا الوقت الهادئ لمراجعة طموحاتك وصقلها.",
    "Balance your desire for discipline with a touch of self-compassion.": "وازن بين رغبتك في الانضباط والتعامل مع نفسك برفق.",
    "Create a quiet corner for your personal projects.": "أنشئ ركنًا هادئًا لمشروعاتك الشخصية.",
    "Today, Uranus' retrograde phase prompts a deep review of your commitments. Reflect on what truly matters in your relationships.": "اليوم، تدفعك حركة أورانوس التراجعية إلى مراجعة عميقة لالتزاماتك. تأمّل فيما يهمك حقًا في علاقاتك.",
    "Be patient and attentive in your interactions to avoid misunderstandings.": "تحلَّ بالصبر وأحسن الإصغاء في تعاملك مع الآخرين لتجنّب سوء الفهم.",
    "Organize a small, meaningful ritual to honor your personal values.": "نظّم طقسًا بسيطًا ذا معنى للاحتفاء بقيمك الشخصية.",
    "Neptune's retrograde phase asks you to delve into your inner world. Today, may you explore your dreams and creative endeavors with renewed clarity.": "تدعوك حركة نبتون التراجعية إلى التعمّق في عالمك الداخلي. وقد يكون اليوم مناسبًا لاستكشاف أحلامك ومشروعاتك الإبداعية برؤية متجددة.",
    "Create a serene space for your most vivid ideas to flourish.": "هيّئ مساحة هادئة تزدهر فيها أكثر أفكارك وضوحًا وإلهامًا."
}""")

_PLANET_WORDS = {k.lower(): v for k, v in AR_PLANETS.items()}
_SIGN_WORDS = {k.lower(): v for k, v in AR_SIGNS.items()}
_REFRESH_TRANSLATIONS = "--refresh-translations" in sys.argv or bool(os.environ.get("REFRESH_TRANSLATIONS"))
OLLAMA_TIMEOUT = int(os.environ.get("OLLAMA_TIMEOUT", "300"))
_new_entries = {}                                 # translations produced in this run, not yet written to disk


@functools.lru_cache(maxsize=1)
def _llm_settings():
    try:
        import writer as Wr                      # same model + server the English pipeline uses
        return Wr.OLLAMA_URL, Wr.MODEL
    except Exception:
        return (os.environ.get("OLLAMA_URL", "http://localhost:11434"),
                os.environ.get("OLLAMA_MODEL", "qwen2.5:7b"))


def _ollama_generate(prompt, seed, temp, field="arabic", schema=None, num_predict=800):
    """Returns (text, truncated). truncated=True means the model hit num_predict before finishing."""
    url, model = _llm_settings()
    body_ = json.dumps({"model": model, "prompt": prompt, "format": schema or _SCHEMA, "stream": False,
                        "options": {"temperature": temp, "seed": seed, "num_predict": num_predict}}).encode()
    req = urllib.request.Request(f"{url}/api/generate", data=body_, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=OLLAMA_TIMEOUT) as r:
        res = json.loads(r.read())
    raw_res = res.get("response", "")
    truncated = res.get("done_reason") == "length"
    try:
        return json.loads(raw_res).get(field, ""), truncated
    except Exception:
        return raw_res, truncated


def ask_ollama(prompt, seed, temp, field="arabic", schema=None, num_predict=800):
    return _ollama_generate(prompt, seed, temp, field, schema, num_predict)[0]


# ---- cache: loaded once, new entries written once (merged with whatever is on disk) ----
def _read_cache_file():
    if not os.path.exists(CACHE_PATH):
        return {}
    try:
        with open(CACHE_PATH, encoding="utf-8-sig") as f:
            loaded = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"  Warning: could not read translation cache ({exc}); rebuilding it.", flush=True)
        return {}
    if not isinstance(loaded, dict):
        print("  Warning: translation cache is not a JSON object; rebuilding it.", flush=True)
        return {}
    return loaded


def _load_cache():
    global _tcache
    if _tcache is None:
        _tcache = _read_cache_file()
        _tcache.update(_CURATED_TRANSLATIONS)     # reviewed translations win over old model output
        atexit.register(flush_cache)              # also covers Ctrl+C and crashes
    return _tcache


def _remember(src, out):
    _load_cache()[src] = out
    _new_entries[src] = out


def flush_cache():
    """Write new translations. Re-reads the file first so entries added by another process
    (e.g. the reel script) are kept, and replaces it atomically."""
    if not _new_entries:
        return
    merged = _read_cache_file()
    merged.update(_new_entries)
    os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
    temp_path = f"{CACHE_PATH}.{os.getpid()}.tmp"
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)
    os.replace(temp_path, CACHE_PATH)
    _new_entries.clear()


_save_cache = flush_cache                         # old name, kept for other scripts


def _clean_ar(s):
    s = str(s or "").replace("\ufeff", "").replace("\ufffd", " ")
    s = _HARAKAT.sub("", s).replace("*", "").replace('"', "").replace("«", "").replace("»", "")
    s = re.sub(r"\b[A-Za-z]\b", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    # Strip common model wrappers without altering Arabic wording.
    s = re.sub(r"^(?:الترجمة|النص المترجم)\s*[:：-]\s*", "", s)
    return s


def _foreign_letters(text):
    """Return letters that are not Arabic; catches Chinese, Cyrillic, Latin, etc."""
    bad = []
    for ch in str(text):
        if unicodedata.category(ch).startswith("L"):
            if "ARABIC" not in unicodedata.name(ch, ""):
                bad.append(ch)
    return bad


def _translation_requirements(src):
    required = []
    low = src.lower()
    for en, ar_name in _PLANET_WORDS.items():
        if re.search(rf"\b{re.escape(en)}\b", low):
            required.append((en, ar_name))
    for en, ar_name in _SIGN_WORDS.items():
        if re.search(rf"\b{re.escape(en)}\b", low):
            required.append((en, ar_name))
    return required


# ---- name / house-number validation (tolerant of Arabic prefixes: لل / بال / وال ...) ----
_AR_LET = "\u0621-\u063A\u0641-\u064A\u0671-\u06D3"      # letters only (NOT the Arabic comma / punctuation)
_ALT_STEMS = {"moon": ["بدر", "محاق", "هلال"]}                 # "full Moon" may be written البدر etc.
_AMBIGUOUS_PLANETS = {"venus", "sun", "moon"}                  # also common nouns (flower, sunlight...)
_EN_ORD_WORDS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7,
                 "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12}
_AR_ORD_STEMS = {1: "اول", 2: "ثاني", 3: "ثالث", 4: "رابع", 5: "خامس", 6: "سادس", 7: "سابع",
                 8: "ثامن", 9: "تاسع", 10: "عاشر"}
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def _norm(s):
    """Normalise hamza / alef-maqsura / ta-marbuta so spelling variants compare equal."""
    return re.sub(r"[أإآٱ]", "ا", str(s)).replace("ى", "ي").replace("ة", "ه")


def _stem(ar_name):
    n = _norm(ar_name)
    return n[2:] if n.startswith("ال") else n


def _name_regex(stem, strict=False):
    prefix = r"(?:و|ف|ب|ك)?" + (r"(?:ال|لل)" if strict else r"(?:ال|لل|ل)?")
    return rf"(?<![{_AR_LET}]){prefix}{re.escape(stem)}"


def _source_houses(src):
    low = src.lower()
    nums = {int(n) for n in re.findall(r"\b(\d{1,2})(?:st|nd|rd|th)\b", low)}
    for word, n in _EN_ORD_WORDS.items():
        if re.search(rf"\b{word}\s+house", low):
            nums.add(n)
    return {n for n in nums if 1 <= n <= 12}


def _arabic_ordinals(out):
    t = _norm(out).translate(_AR_DIGITS)
    found = {int(n) for n in re.findall(r"\d+", t)}
    pre = rf"(?<![{_AR_LET}])(?:و|ف|ب|ك|ل)?(?:ال)?"
    for n, pat in ((11, r"حادي\s+عشر"), (12, r"ثاني\s+عشر")):
        if re.search(pre + pat, t):
            found.add(n)
            t = re.sub(pre + pat, " ", t)                     # so "ثاني عشر" does not also count as 2
    for n, stem in _AR_ORD_STEMS.items():
        if re.search(pre + stem + rf"[هي]?(?![{_AR_LET}])", t):
            found.add(n)
    return found


def _translation_problem(src, out):
    if not out or not _AR_LETTERS.search(out):
        return "no Arabic text"
    if _EMOJI.search(out):
        return "contains emoji"
    foreign = _foreign_letters(out)
    if foreign:
        chars = "".join(dict.fromkeys(foreign))[:8]
        return f"contains non-Arabic letters ({chars})"
    if re.search(r"[�□■]{1,}", out):
        return "contains replacement or missing-glyph characters"
    ratio = len(out) / max(1, len(src))
    if not 0.3 <= ratio <= 2.2:
        return "translation length is implausible"
    nout, low = _norm(out), src.lower()
    for en, ar_name in _translation_requirements(src):
        stems = [_stem(ar_name)] + [_norm(s) for s in _ALT_STEMS.get(en, [])]
        if not any(re.search(_name_regex(s), nout) for s in stems):
            return f"planet/sign name {en} was not preserved as {ar_name}"
    for en, ar_name in _PLANET_WORDS.items():                 # a planet that is NOT in the source
        if en in _AMBIGUOUS_PLANETS or en in low:
            continue
        if re.search(_name_regex(_stem(ar_name), strict=ar_name.startswith("ال")), nout):
            return f"unexpected planet {ar_name} (not in the English source)"
    houses = _source_houses(src)
    if houses:
        missing = sorted(houses - _arabic_ordinals(out))
        if missing:
            return f"house number {missing[0]} was not preserved"
    return ""


def _valid_ar(src, out):
    return not _translation_problem(src, out)


def _chunks(text, limit=450):
    parts, cur = [], ""
    for sent in re.split(r"(?<=[.!?])\s+", text):
        if cur and len(cur) + 1 + len(sent) > limit:
            parts.append(cur); cur = sent
        else:
            cur = (cur + " " + sent).strip()
    return parts + ([cur] if cur else [])


def translate_mymemory(text):
    """Last-resort fallback. Returns Arabic text, or None on ANY failure (never the English input)."""
    parts = []
    for chunk in _chunks(text):
        try:
            url = f"https://api.mymemory.translated.net/get?q={urllib.parse.quote(chunk)}&langpair=en|ar"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=12) as r:
                translated = json.loads(r.read()).get("responseData", {}).get("translatedText", "")
        except Exception:
            return None
        if not translated or "MYMEMORY WARNING" in translated.upper():
            return None
        parts.append(_clean_ar(translated))
    return " ".join(parts) or None


def translate(text):
    """Translate to natural Modern Standard Arabic; validate and cache each sentence."""
    text = " ".join(str(text or "").split()).strip()
    if not text or has_ar(text):
        return text
    cache = _load_cache()
    # Manually corrected entries must never be replaced by a new model guess.
    if text in _CURATED_TRANSLATIONS:
        return _CURATED_TRANSLATIONS[text]
    cached = cache.get(text)
    if cached and not _REFRESH_TRANSLATIONS:
        cached = _clean_ar(cached)
        problem = _translation_problem(text, cached)
        if not problem:
            print("      (translation cache hit)", flush=True)
            return cached

    # PRIMARY TRANSLATOR: Cloud API (MyMemory / Google Translate)
    cloud_out = translate_mymemory(text)
    if cloud_out:
        problem = _translation_problem(text, cloud_out)
        if not problem or ("planet/sign" not in problem and "house number" not in problem):
            _remember(text, cloud_out)
            return cloud_out

    requirements = _translation_requirements(text)
    names = "; ".join(f"{en} must be written exactly as {ar_name}" for en, ar_name in requirements)
    prompt = f"""You are a professional Arabic-language editor and translator.
Translate the English horoscope sentence below into fluent, grammatically correct Modern Standard Arabic.

MANDATORY RULES:
- Write natural Arabic that sounds as if an experienced native Arabic editor wrote it.
- Preserve the exact meaning, astrological facts, point of view, and level of certainty. Do not invent details.
- Preserve every planet, zodiac sign, and house number correctly. Never substitute one planet for another.
- Use direct, consistent address to the reader. Avoid awkward literal translations and unnatural word choices.
- Do not use dialect, Chinese, Cyrillic, Latin words, transliteration, or any non-Arabic alphabet.
- Do not include an introduction, explanation, quotation marks, emoji, or diacritics.
- Return one complete Arabic sentence or paragraph only.

OFFICIAL ASTROLOGY GLOSSARY:
Planets: {', '.join(f'{k} = {v}' for k, v in AR_PLANETS.items())}
Zodiac signs: {_GLOSSARY}
Required names in this sentence: {names or 'none'}

ENGLISH SOURCE:
{text}

Return JSON only, in this exact structure: {{"arabic": "النص العربي هنا"}}"""

    last_problem, num_predict, net_failures = "unknown validation error", 800, 0
    for attempt in range(1, 5):
        print(f"      Ollama translation attempt {attempt}/4...", flush=True)
        try:
            raw, truncated = _ollama_generate(prompt, 4100 + attempt, 0.15, num_predict=num_predict)
        except urllib.error.HTTPError as exc:                  # e.g. 404 = model not pulled: retrying cannot help
            raise RuntimeError(f"Ollama returned HTTP {exc.code} ({exc.reason}). Check the model name and that "
                               "it has been pulled. Previously completed translations remain cached.") from exc
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as exc:
            net_failures += 1
            last_problem = f"Ollama unreachable ({type(exc).__name__}: {exc})"
            print(f"      {last_problem}", flush=True)
            if net_failures >= 3:
                raise RuntimeError(f"Ollama connection failed {net_failures} times ({type(exc).__name__}: {exc}). "
                                   "Check that Ollama is running and the model is available. "
                                   "Previously completed translations remain cached.") from exc
            time.sleep(2 * net_failures)
            continue
        if truncated:                                          # cut off mid-sentence: give it more room
            last_problem = "model output was truncated"
            num_predict = min(num_predict * 2, 3200)
            print(f"      Rejected translation: {last_problem} (retrying with num_predict={num_predict})", flush=True)
            continue
        out = _clean_ar(raw)
        last_problem = _translation_problem(text, out)
        if not last_problem:
            _remember(text, out)
            return out
        print(f"      Rejected translation: {last_problem}", flush=True)
        prompt += f"\n\nYour previous answer failed validation: {last_problem}. Translate again, correcting this issue."

    print("      Falling back to MyMemory...", flush=True)
    out = translate_mymemory(text)
    if out:
        problem = _translation_problem(text, out)
        if not problem:
            _remember(text, out)
            return out
        last_problem = f"MyMemory output rejected: {problem}"
    raise RuntimeError(f"Translation failed after 4 attempts and fallback ({last_problem}). Source: {text[:120]}")


def end_sentence(s):
    s = s.strip()
    return s if s[-1:] in ".!?؟" else s + "."


def arabic_day(day):
    """Copy of writer.py's JSON with reading / love / tip of all 12 signs translated to Arabic."""
    out = copy.deepcopy(day)
    total = len(SIGNS)
    for index, s in enumerate(SIGNS, 1):
        r = day["readings"][s]
        print(f"  [{index}/{total}] {s}: translating reading...", flush=True)
        reading = translate(r["reading"])
        print(f"  [{index}/{total}] {s}: translating love...", flush=True)
        love = translate(r["love"])
        print(f"  [{index}/{total}] {s}: translating tip...", flush=True)
        tip = translate(r["tip"])
        out["readings"][s] = {**r, "reading": reading, "love": love, "tip": tip}
        print(f"  [{index}/{total}] {s}: complete", flush=True)
    flush_cache()
    return out


# ======================= caption + driver =======================
def caption(day):
    d0 = date.fromisoformat(day["date"]); f = day["facts"]
    lines = [f"توقعات الأبراج ليوم {weekday_ar(d0)} {d0.day} {month_ar(d0)} \u2728",
             f"القمر في برج {AR_SIGNS[f.get('moon_sign') or f['placements']['Moon']['sign']]} \u00b7 {moon_phase_ar(f['moon_phase'])}", "",
             "اسحب لتجد برجك، ثم اكتبه في التعليقات لقراءة شخصية \U0001F4AC",
             "احفظ المنشور وأرسله إلى صديق يحتاجه.", "",
             "للترفيه فقط.", "",
             "#توقعات_الأبراج #الأبراج #برجك_اليوم #حظك_اليوم #فلك #أبراج #علم_الفلك"]
    return "\n".join(lines)


def render_day(day, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    n = 1 + len(SIGNS) + 1
    jobs = [("cover", lambda: slide_cover(day, n))]
    for i, sign in enumerate(SIGNS):
        def make_sign_slide(s=sign, idx_val=i + 1):
            return lambda: slide_sign(day, idx_val, n, s)
        jobs.append((sign.lower(), make_sign_slide()))
    jobs.append(("cta", lambda: slide_cta(day, n - 1, n)))
    paths = []
    for i, (name, make) in enumerate(jobs, 1):
        print(f"  Rendering slide {i}/{n}: {name}...", flush=True)
        im = make()
        p = os.path.join(out_dir, f"carousel_{i - 1:02d}_{name}.jpg")
        im.convert("RGB").save(p, "JPEG", quality=93, subsampling=0, optimize=True)
        print(f"  Saved slide {i}/{n}: {os.path.basename(p)}", flush=True)
        paths.append(p)
        del im
    caption_path = os.path.join(out_dir, "caption.txt")
    with open(caption_path, "w", encoding="utf-8") as f:
        f.write(caption(day))
    print("  Saved caption.txt", flush=True)
    return paths


def describe_fonts():
    def name(f):
        return os.path.basename(f.path)
    print("[2/5] Checking Arabic fonts (first run may take a little time)...", flush=True)
    print("  Selecting heading font...", flush=True)
    heading_font = head(40)
    print("  Selecting body font...", flush=True)
    body_font = body(30, 500)
    print("  Selecting zodiac-symbol font...", flush=True)
    symbol_font = glyph_font(40)
    print("Fonts in use:", flush=True)
    print("  headings :", name(heading_font), flush=True)
    print("  body     :", name(body_font), flush=True)
    print("  symbols  :", name(symbol_font), flush=True)
    for p, n in _skipped.items():
        print(f"  skipped {os.path.basename(p)}: missing {n} Arabic letter forms (would show empty boxes)", flush=True)


def check_fonts():
    """python designer.py --check-fonts : tells you which fonts in ./fonts can be used."""
    found = False
    for p in _candidates(["*.ttf", "*.otf"], [FONT_DIR]):
        found = True
        m = _missing_forms(p)
        print(("OK       " if not m else f"BROKEN   ({len(m)} letter forms missing) "), os.path.basename(p))
    if not found:
        print("No .ttf/.otf files in", FONT_DIR)


def validate_day(day, src):
    """Fail early with a readable message instead of a KeyError in the middle of rendering."""
    bad = []
    try:
        date.fromisoformat(str(day.get("date")))
    except (ValueError, AttributeError):
        bad.append("'date' must be YYYY-MM-DD")
    facts = day.get("facts") if isinstance(day, dict) else None
    if not isinstance(facts, dict):
        bad.append("'facts' is missing")
    else:
        pl = facts.get("placements") or {}
        for body_name in ("Sun", "Moon"):
            p = pl.get(body_name) or {}
            if p.get("sign") not in SIGNS or not isinstance(p.get("degree"), (int, float)):
                bad.append(f"facts.placements.{body_name} needs a valid 'sign' and numeric 'degree'")
        if not facts.get("moon_phase"):
            bad.append("facts.moon_phase is missing")
    readings = day.get("readings") if isinstance(day, dict) else None
    if not isinstance(readings, dict):
        bad.append("'readings' is missing")
    else:
        for sg in SIGNS:
            r = readings.get(sg)
            if not isinstance(r, dict):
                bad.append(f"readings.{sg} is missing")
                continue
            for k in ("reading", "love", "tip"):
                if not isinstance(r.get(k), str) or not r[k].strip():
                    bad.append(f"readings.{sg}.{k} is missing or empty")
    if bad:
        sys.exit(f"Invalid readings file {src}:\n  - " + "\n  - ".join(bad[:12]))


def load_day(d0, argv):
    src = argv[argv.index("--src") + 1] if "--src" in argv else os.path.join(HERE, "output", f"readings_{d0}.json")
    if not os.path.exists(src):
        sys.exit(f"Missing {src}\nCopy the English output/readings_{d0}.json here, or pass --src <path>.")
    with open(src, encoding="utf-8-sig") as f:
        day = json.load(f)
    validate_day(day, src)
    return day


if __name__ == "__main__":
    started = time.time()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    try:
        a = sys.argv[1:]
        if "--check-fonts" in a:
            check_fonts()
            sys.exit(0)

        d0 = next((x for x in a if re.fullmatch(r"\d{4}-\d{2}-\d{2}", x)), date.today().isoformat())
        print(f"[1/5] Loading English readings for {d0}...", flush=True)
        day = load_day(d0, a)
        describe_fonts()
        if _REFRESH_TRANSLATIONS:
            print("  Translation refresh enabled: old model cache entries will be regenerated (reviewed translations are retained).", flush=True)
        print("[3/5] Preparing Arabic translations...", flush=True)
        day = arabic_day(day)
        print("[4/5] Rendering Arabic carousel...", flush=True)
        out_dir = os.path.join(HERE, "output", d0)
        paths = render_day(day, out_dir)
        print("[5/5] Finished successfully.", flush=True)
        for path in paths:
            print("  saved:", path, flush=True)
        print(f"Output folder: {out_dir}", flush=True)
        print(f"Total time: {time.time() - started:.1f} seconds", flush=True)
    except KeyboardInterrupt:
        print("\nStopped by user. Completed translations remain cached.", flush=True)
        sys.exit(130)
    except SystemExit:
        raise
    except Exception as exc:
        print(f"\nERROR: {type(exc).__name__}: {exc}", flush=True)
        traceback.print_exc()
        sys.exit(1)
