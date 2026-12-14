"""
designer.py - renders the daily carousel (1080 x 1350 JPEGs) from writer.py's JSON.

Slides: 1 cover (today's sky wheel) + 12 sign slides (ONE sign per slide) + 1 call-to-action = 14 slides.

Run (after writer.py has produced output/readings_YYYY-MM-DD.json):
    python designer.py 2026-11-30
Output:  output/2026-11-30/carousel_00_cover.jpg ... carousel_13_cta.jpg + caption.txt

Install:  python -m pip install pillow numpy

Fonts (put the .ttf files in a folder named "fonts" next to this script):
    Cinzel         headings   https://fonts.google.com/specimen/Cinzel
    Montserrat     body text  https://fonts.google.com/specimen/Montserrat
  Zodiac symbols use Windows' built-in "Segoe UI Symbol" automatically (or Noto Sans Symbols in fonts/).
  Missing fonts fall back to Windows fonts, so the script always runs, but it looks best with the two above.
"""
import glob
import json
import math
import os
import sys
from datetime import date

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from astro import SIGNS, ELEMENT

W, H = 1080, 1350
HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(HERE, "fonts")

HANDLE = "@astroooreadings"
TELEGRAM_LINE = ""            # e.g. "Daily reading on Telegram: t.me/yourbot" (leave empty to hide)

GOLD = (233, 207, 148)
BODY = (244, 240, 255)
MUTED = (178, 170, 214)
ACCENT = {"fire": (255, 140, 96), "earth": (132, 208, 142),
          "air": (130, 196, 255), "water": (196, 150, 255)}
TINT = {"fire": (190, 64, 44), "earth": (38, 120, 76),
        "air": (46, 104, 200), "water": (110, 56, 190)}
DATES = {"Aries": "Mar 21 - Apr 19", "Taurus": "Apr 20 - May 20", "Gemini": "May 21 - Jun 20",
         "Cancer": "Jun 21 - Jul 22", "Leo": "Jul 23 - Aug 22", "Virgo": "Aug 23 - Sep 22",
         "Libra": "Sep 23 - Oct 22", "Scorpio": "Oct 23 - Nov 21", "Sagittarius": "Nov 22 - Dec 21",
         "Capricorn": "Dec 22 - Jan 19", "Aquarius": "Jan 20 - Feb 18", "Pisces": "Feb 19 - Mar 20"}
GLYPH = {s: chr(0x2648 + i) for i, s in enumerate(SIGNS)}


# ======================= fonts =======================
def _first(patterns, folders):
    for folder in folders:
        for pat in patterns:
            hits = sorted(h for h in glob.glob(os.path.join(folder, "**", pat), recursive=True)
                          if "italic" not in os.path.basename(h).lower()
                          and os.sep + "output" + os.sep not in h)
            if hits:
                return hits[0]
    return None


WIN = "C:/Windows/Fonts"
LIN = "/usr/share/fonts/truetype/dejavu"
SEARCH = [FONT_DIR, HERE]          # ./fonts first, then the project folder and its subfolders
_cache = {}


def _sized(path, size, weight=None):
    f = ImageFont.truetype(path, size)
    if weight:
        try:
            axes = f.get_variation_axes()
            lo, hi = axes[0]["minimum"], axes[0]["maximum"]
            f.set_variation_by_axes([max(lo, min(hi, weight))])
        except Exception:
            pass                                    # static font: nothing to set
    return f


def head(size):
    key = ("head", size)
    if key not in _cache:
        p = _first(["Cinzel*.ttf", "Cinzel*.otf"], SEARCH) or \
            _first(["georgiab.ttf", "timesbd.ttf", "DejaVuSerif-Bold.ttf"], [WIN, LIN])
        _cache[key] = _sized(p, size, 700)
    return _cache[key]


def body(size, weight=500):
    key = ("body", size, weight)
    if key not in _cache:
        names = {400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold"}
        p = _first([f"Montserrat-{names.get(weight, 'Medium')}.ttf"], SEARCH) or \
            _first(["Montserrat*.ttf"], SEARCH) or \
            _first(["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"], [WIN, LIN])
        _cache[key] = _sized(p, size, weight)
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
            if p and _glyph_ok(ImageFont.truetype(p, 40)):
                _cache[key] = ImageFont.truetype(p, size)
                break
        else:
            raise SystemExit("No font with zodiac symbols found. Put NotoSansSymbols-Regular.ttf in the fonts folder.")
    return _cache[key]


# ======================= drawing helpers =======================
def tracked(draw, x, y, text, font, fill, tracking=0, align="l"):
    """Letter-spaced text on a baseline (anchor x by left / middle / right)."""
    ws = [font.getlength(c) for c in text]
    total = sum(ws) + tracking * (len(text) - 1)
    x = x - (total / 2 if align == "m" else total if align == "r" else 0)
    for c, w_ in zip(text, ws):
        draw.text((x, y), c, font=font, fill=fill, anchor="ls")
        x += w_ + tracking
    return total


def fit_text(draw, text, font_fn, max_w, start, minimum, step=2):
    """Largest font size whose longest word fits max_w."""
    size = start
    while size > minimum and max(font_fn(size).getlength(w_) for w_ in text.split()) > max_w:
        size -= step
    return font_fn(size)


def wrap(text, font, max_w):
    lines, cur = [], ""
    for w_ in text.split():
        test = (cur + " " + w_).strip()
        if font.getlength(test) <= max_w or not cur:
            cur = test
        else:
            lines.append(cur); cur = w_
    return lines + ([cur] if cur else [])


def glow_text(img, xy, text, font, fill, glow, radius=14, anchor="ms"):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).text(xy, text, font=font, fill=glow + (190,), anchor=anchor)
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(radius)))
    ImageDraw.Draw(img).text(xy, text, font=font, fill=fill, anchor=anchor)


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
    img.alpha_composite(ov.resize((W, H), Image.LANCZOS))


# ======================= background =======================
def background(seed, n_slides, idx, tint_top, tint_bot, margins_only=False):
    rng = np.random.default_rng(seed)
    field = np.zeros((H, W), np.float32)
    amp, total = 1.0, 0.0
    for cols, rows in ((3, 4), (6, 8), (12, 16), (24, 32)):
        pano = rng.random((rows, cols * n_slides)).astype(np.float32)       # one panorama across all slides
        crop = pano[:, idx * cols:(idx + 1) * cols]
        im = Image.fromarray(np.ascontiguousarray(crop), mode="F").resize((W, H), Image.BICUBIC)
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
    tracked(d, W / 2, 1296, HANDLE.upper(), body(22, 600), MUTED, tracking=4, align="m")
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


def text_w(font, text):
    return font.getlength(ar(text)) if "ar" in globals() else font.getlength(text)

def dt(d, xy, text, font, fill, anchor="lt", spacing=4):
    x, y = xy
    d.text((C2(x), C2(y)), text, font=font, fill=fill, anchor=anchor, spacing=C2(spacing))

def pill(img, x, y, label, accent, right=False, size=18):
    d = ImageDraw.Draw(img)
    f = body(size, 700)
    w_ = text_w(f, label) + 36
    if right:
        x = x - w_
    ov = overlay(); od = ImageDraw.Draw(ov)
    y0_val = min((y - size * 1.3), (y + size * 0.55))
    y1_val = max((y - size * 1.3), (y + size * 0.55))
    od.rounded_rectangle((x * 2, y0_val * 2, (x + w_) * 2, y1_val * 2), 32,
                         fill=accent + (40,), outline=accent + (170,), width=2)
    merge(img, ov)
    dt(d, (x + w_ / 2, y - 1), label, f, accent, anchor="mm")
    return w_

def sign_block(img, box, sign, r):
    """One sign fills the whole card: big glyph + name, then the reading, SELF and TIP in large type."""
    x0, y0, x1, y1 = box
    acc = ACCENT[ELEMENT[sign]]
    glass_card(img, box, acc)
    d = ImageDraw.Draw(img)
    pad, gs = 56, 150
    gcy = y0 + 52 + gs // 2                                   # glyph centre line
    sign_glyph(img, x0 + pad + gs // 2, gcy, sign, size=gs)
    tx = x0 + pad + gs + 36
    nf = fit_text(d, sign.upper(), head, x1 - pad - tx, 96, 52)
    d.text((tx, gcy + 20), sign.upper(), font=nf, fill=GOLD, anchor="ls")
    tracked(d, tx, gcy + 66, DATES[sign].upper(), body(25, 600), MUTED, tracking=3)
    pill(img, x1 - pad, gcy + 68, ELEMENT[sign].upper(), acc, right=True, size=22)      # on the dates row, clear of the name

    dy = y0 + 52 + gs + 38                                    # divider
    d.line((x0 + pad, dy, x1 - pad, dy), fill=acc + (110,), width=2)
    inner_w = x1 - x0 - 2 * pad
    top, avail = dy + 34, (y1 - 48) - (dy + 34)
    PILL_H = 48

    for rsize in range(50, 25, -1):                           # biggest type that fits the card
        rf, sf = body(rsize, 500), body(max(27, rsize - 9), 500)
        lr, ls = int(rf.size * 1.45), int(sf.size * 1.45)
        rl, ll, tl = wrap(r["reading"], rf, inner_w), wrap(r["love"], sf, inner_w), wrap(r["tip"], sf, inner_w)
        need = (len(rl) * lr + 44 + PILL_H + 14 + len(ll) * ls + 34 + PILL_H + 14 + len(tl) * ls)
        if need <= avail:
            break
    spare = max(0, avail - need)
    g1, g2 = 44 + min(spare // 4, 36), 34 + min(spare // 4, 28)
    cy = top + min(spare // 4, 30)
    y = cy + int(rf.size * 1.05)
    for ln in rl:
        d.text((x0 + pad, y), ln, font=rf, fill=BODY, anchor="ls"); y += lr
    cy = cy + len(rl) * lr + g1
    for label, lines, gap in (("SELF", ll, g2), ("TIP", tl, 0)):
        pill(img, x0 + pad, cy + 34, label, acc, size=22)
        y = cy + PILL_H + 14 + int(sf.size * 1.0)
        for ln in lines:
            d.text((x0 + pad, y), ln, font=sf, fill=BODY, anchor="ls"); y += ls
        cy += PILL_H + 14 + len(lines) * ls + gap


# ======================= slides =======================
def slide_signs(day, idx, n, pair):
    seed = date.fromisoformat(day["date"]).toordinal()
    img = background(seed, n, idx, TINT[ELEMENT[pair[0]]], TINT[ELEMENT[pair[1]]])
    if len(pair) == 1 or pair[0] == pair[1]:
        sign_block(img, (45, 48, W - 45, 1178), pair[0], day["readings"][pair[0]])
    else:
        sign_block(img, (45, 48, W - 45, 598), pair[0], day["readings"][pair[0]])
        sign_block(img, (45, 628, W - 45, 1178), pair[1], day["readings"][pair[1]])
    footer(img, idx, n)
    return img

def slide_group(day, idx, n, group):
    if len(group) == 1:
        return slide_signs(day, idx, n, (group[0], group[0]))
    else:
        return slide_signs(day, idx, n, (group[0], group[1]))

def wheel(img, cx, cy, facts):
    p = facts["placements"]
    sun_lon = SIGNS.index(p["Sun"]["sign"]) * 30 + p["Sun"]["degree"] + 0.5
    moon_lon = SIGNS.index(p["Moon"]["sign"]) * 30 + p["Moon"]["degree"] + 0.5
    Ro, Ri = 300, 212
    pos = lambda lon, r: (cx + r * math.cos(math.radians(180 + lon)), cy - r * math.sin(math.radians(180 + lon)))
    ov = overlay(); od = ImageDraw.Draw(ov)
    C = lambda v: v * 2
    sun_i = SIGNS.index(p["Sun"]["sign"])
    acc = ACCENT[ELEMENT[SIGNS[sun_i]]]
    mid = (Ro + Ri) / 2
    od.arc((C(cx - Ro), C(cy - Ro), C(cx + Ro), C(cy + Ro)), -(210 + 30 * sun_i) % 360, -(180 + 30 * sun_i) % 360,
           fill=acc + (70,), width=C(Ro - Ri))
    od.ellipse((C(cx - Ro), C(cy - Ro), C(cx + Ro), C(cy + Ro)), outline=GOLD + (230,), width=4)
    od.ellipse((C(cx - Ri), C(cy - Ri), C(cx + Ri), C(cy + Ri)), outline=GOLD + (160,), width=3)
    od.ellipse((C(cx - Ro - 22), C(cy - Ro - 22), C(cx + Ro + 22), C(cy + Ro + 22)), outline=GOLD + (60,), width=2)
    for i in range(12):
        a, b = pos(30 * i, Ri), pos(30 * i, Ro)
        od.line((C(a[0]), C(a[1]), C(b[0]), C(b[1])), fill=GOLD + (120,), width=2)
    for deg in range(0, 360, 5):                          # fine ticks on the outside of the outer ring
        a, b = pos(deg, Ro), pos(deg, Ro + (12 if deg % 10 == 0 else 7))
        od.line((C(a[0]), C(a[1]), C(b[0]), C(b[1])), fill=GOLD + (90,), width=2)
    merge(img, ov)
    for i, s in enumerate(SIGNS):                          # 12 glyphs
        gx, gy = pos(30 * i + 15, mid)
        col = ACCENT[ELEMENT[s]] if i == sun_i else (225, 218, 245)
        ImageDraw.Draw(img).text((gx, gy), GLYPH[s], font=glyph_font(44), fill=col, anchor="mm")
    ov = overlay(); od = ImageDraw.Draw(ov)                # sun + moon markers
    sx, sy = pos(sun_lon, Ro + 40)
    od.ellipse((C(sx - 15), C(sy - 15), C(sx + 15), C(sy + 15)), fill=GOLD + (255,), outline=(255, 245, 210, 255), width=3)
    od.ellipse((C(sx - 24), C(sy - 24), C(sx + 24), C(sy + 24)), outline=GOLD + (110,), width=2)
    mx, my = pos(moon_lon, Ro + 40)
    od.ellipse((C(mx - 14), C(my - 14), C(mx + 14), C(my + 14)), fill=(238, 240, 255, 255))
    od.ellipse((C(mx - 4), C(my - 18), C(mx + 20), C(my + 6)), fill=(0, 0, 0, 0))      # transparent bite = crescent
    merge(img, ov)


def next_sign(s):
    return SIGNS[(SIGNS.index(s) + 1) % 12]


def slide_cover(day, n):
    facts = day["facts"]; d0 = date.fromisoformat(day["date"]); seed = d0.toordinal()
    img = background(seed, n, 0, (96, 60, 190), (40, 70, 170), margins_only=True)
    d = ImageDraw.Draw(img)
    tracked(d, W / 2, 100, "DAILY HOROSCOPE", body(28, 600), GOLD, tracking=9, align="m")
    tracked(d, W / 2, 158, d0.strftime("%A").upper(), body(26, 500), MUTED, tracking=7, align="m")
    glow_text(img, (W / 2, 330), str(d0.day), head(196), BODY, (150, 110, 255), radius=22)
    tracked(d, W / 2, 395, f"{d0.strftime('%B').upper()} {d0.year}", head(44), GOLD, tracking=8, align="m")
    cx, cy = W / 2, 770
    wheel(img, cx, cy, facts)
    d = ImageDraw.Draw(img)
    p = facts["placements"]
    tracked(d, cx, cy - 56, "MOON IN", body(21, 600), MUTED, tracking=6, align="m")
    mf = fit_text(d, p["Moon"]["sign"].upper(), head, 340, 78, 40)
    glow_text(img, (cx, cy + 22), p["Moon"]["sign"].upper(), mf, BODY, (150, 110, 255), radius=14)
    d.text((cx, cy + 66), facts["moon_phase"], font=body(26, 500), fill=GOLD, anchor="mm")
    # legend + sky notes
    ly = 1108
    ov = overlay(); od = ImageDraw.Draw(ov)
    od.ellipse((C2(W / 2 - 300), C2(ly - 9), C2(W / 2 - 282), C2(ly + 9)), fill=GOLD + (255,))
    od.ellipse((C2(W / 2 + 18), C2(ly - 9), C2(W / 2 + 36), C2(ly + 9)), fill=(238, 240, 255, 255))
    merge(img, ov)
    d = ImageDraw.Draw(img)
    d.text((W / 2 - 270, ly), f"Sun in {p['Sun']['sign']}", font=body(25, 500), fill=BODY, anchor="lm")
    d.text((W / 2 + 48, ly), f"Moon in {p['Moon']['sign']}", font=body(25, 500), fill=BODY, anchor="lm")
    notes = []
    if facts["retrograde"]:
        notes.append("RETROGRADE: " + " / ".join(x.upper() for x in facts["retrograde"][:4]))
    if facts["new_moon_today"]:
        notes.append("NEW MOON TODAY")
    if facts["full_moon_today"]:
        notes.append("FULL MOON TODAY")
        
    if facts["moon_sign_changed"]:
        m = p["Moon"]                       # at midday: degree >= 15 means it has not changed yet
        notes.append(f"MOON ENTERS {next_sign(m['sign']).upper()} LATER TODAY" if m["degree"] >= 15
                     else f"MOON ENTERED {m['sign'].upper()} EARLIER TODAY")
                     
    for i, t in enumerate(notes[:2]):
        tracked(d, W / 2, 1170 + i * 40, t, body(21, 600), MUTED, tracking=3, align="m")
    tw = tracked(d, W / 2 - 34, 1272, "SWIPE FOR YOUR SIGN", body(24, 700), GOLD, tracking=7, align="m")
    ov = overlay(); od = ImageDraw.Draw(ov)
    x, y = (W / 2 - 34 + tw / 2 + 62) * 2, 1264 * 2
    od.line((x - 44, y, x + 6, y), fill=GOLD + (230,), width=5)
    od.line((x - 10, y - 14, x + 6, y), fill=GOLD + (230,), width=5)
    od.line((x - 10, y + 14, x + 6, y), fill=GOLD + (230,), width=5)
    merge(img, ov)
    return img


def C2(v):
    return v * 2


def slide_cta(day, idx, n):
    seed = date.fromisoformat(day["date"]).toordinal()
    img = background(seed, n, idx, (120, 70, 200), (190, 130, 60))
    d = ImageDraw.Draw(img)
    ov = overlay(); od = ImageDraw.Draw(ov)
    cx, cy = W // 2, 400
    for rr, a in ((150, 200), (190, 100), (230, 50)):
        od.ellipse((C2(cx - rr), C2(cy - rr), C2(cx + rr), C2(cy + rr)), outline=GOLD + (a,), width=3)
    merge(img, ov)
    glow_text(img, (cx, cy + 40), "?", head(240), GOLD, (190, 130, 255), radius=24, anchor="mm")
    glow_text(img, (W / 2, 720), "WHAT'S YOUR", head(84), BODY, (150, 110, 255), radius=16)
    glow_text(img, (W / 2, 820), "SIGN?", head(120), GOLD, (150, 110, 255), radius=18)
    for i, ln in enumerate(("Comment it below", "and get your personal reading")):
        d.text((W / 2, 905 + i * 52), ln, font=body(36, 500), fill=BODY, anchor="mm")
    # action pills
    labels = ["SAVE", "SHARE", "FOLLOW"]
    f = body(26, 700)
    widths = [sum(f.getlength(c) for c in t) + 5 * (len(t) - 1) + 64 for t in labels]
    gap = 22; x = W / 2 - (sum(widths) + gap * 2) / 2
    ov = overlay(); od = ImageDraw.Draw(ov)
    for t, w_ in zip(labels, widths):
        od.rounded_rectangle((C2(x), C2(1020), C2(x + w_), C2(1080)), 60, fill=GOLD + (36,), outline=GOLD + (200,), width=3)
        x += w_ + gap
    merge(img, ov)
    d = ImageDraw.Draw(img); x = W / 2 - (sum(widths) + gap * 2) / 2
    for t, w_ in zip(labels, widths):
        tracked(d, x + w_ / 2, 1058, t, f, GOLD, tracking=5, align="m"); x += w_ + gap
    if TELEGRAM_LINE:
        d.text((W / 2, 1140), TELEGRAM_LINE, font=body(24, 500), fill=MUTED, anchor="mm")
    tracked(d, W / 2, 1196, "FOR ENTERTAINMENT ONLY", body(18, 600), (140, 132, 180), tracking=4, align="m")
    footer(img, idx, n)
    return img


# ======================= caption + driver =======================
def caption(day):
    d0 = date.fromisoformat(day["date"]); f = day["facts"]
    lines = [f"Your daily horoscope for {d0.strftime('%A, %B')} {d0.day} \u2728",
             f"Moon in {f['moon_sign']} \u00b7 {f['moon_phase']}", "",
             "Swipe to find your sign, then comment it for a personal reading \U0001F4AC",
             "Save this for later and send it to a friend who needs it.", "",
             "For entertainment only.", "",
             "#horoscope #dailyhoroscope #astrology #zodiac #zodiacsigns #horoscopetoday #astrologymemes"]
    return "\n".join(lines)



GROUPS = [
    ["Aries"],
    ["Taurus"],
    ["Gemini"],
    ["Cancer"],
    ["Leo", "Virgo"],
    ["Libra", "Scorpio"],
    ["Sagittarius", "Capricorn"],
    ["Aquarius", "Pisces"]
]

def slide_group(day, idx, n, group):
    if len(group) == 1:
        return slide_signs(day, idx, n, (group[0], group[0]))
    else:
        return slide_signs(day, idx, n, (group[0], group[1]))

def render_day(day, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    n = 1 + len(GROUPS) + 1
    jobs = [("cover", lambda: slide_cover(day, n))]
    for i, group in enumerate(GROUPS):
        def make_slide(g=group, idx_val=i + 1):
            name_str = "_".join(g).lower()
            return (name_str, lambda: slide_group(day, idx_val, n, g))
        name_str, fn = make_slide()
        jobs.append((name_str, fn))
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
    print("Fonts in use:")
    print("  headings :", name(head(40)))
    print("  body     :", name(body(30, 500)))
    print("  symbols  :", name(glyph_font(40)))
    if "cinzel" not in name(head(40)).lower() or "montserrat" not in name(body(30, 500)).lower():
        print("  (Cinzel and/or Montserrat not found: using fallback fonts. "
              "Check the .ttf files are in this folder or in a 'fonts' subfolder.)")


if __name__ == "__main__":
    d0 = sys.argv[1] if len(sys.argv) > 1 else date.today().isoformat()
    src = os.path.join(HERE, "output", f"readings_{d0}.json")
    if not os.path.exists(src):
        sys.exit(f"Missing {src}\nRun first:  python writer.py {d0}")
    with open(src, encoding="utf-8-sig") as f:
        day = json.load(f)
    describe_fonts()
    for p in render_day(day, os.path.join(HERE, "output", d0)):
        print("saved", p)