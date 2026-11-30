#!/usr/bin/env python3
"""Render the news-image-20261129 front page: THE WORLD, Sunday 29 November 2026.

Build-time tool only (needs Pillow; the entry program, main.py, is
standard-library only and just copies the PNG this script writes).
Deterministic: no randomness, no clock, no network. Run:

    python3 build_page.py            # writes entry.png beside this file
    python3 build_page.py out.png    # writes to the given path

Layout (1024x1024, 14 px margins): navy top bar, masthead with the
giant date, six-number stat strip, region bar, lead hero (Spain),
two secondary heroes (Taiwan, Hormuz), a 4x3 grid (stories 4-15),
a numbered world map, an ALSO list of 15 more stories, a DATE CHECK
box, and a navy footer. Text floors are enforced in `typeface`:
nothing is ever set below 9 px, grid headlines never below 12 px,
grid dek and ALSO never below 11 px. When the vertical budget is
tight the solver shrinks scene heights first — never the type.
"""

import hashlib
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFont

PAGE_W = PAGE_H = 1024
EDGE = 14
INNER_W = PAGE_W - 2 * EDGE          # 996 px of content width
LEFT, RIGHT = EDGE, PAGE_W - EDGE
BOTTOM_LIMIT = 1014                  # leave a >=10 px paper frame at the foot
MAP_H, ALSO_H, GAP = 80, 86, 3

# Front-page palette: warm paper, ink navy, signal red/gold/teal.
PAPER = (246, 241, 229)
INK = (20, 30, 52)
NAVY = (22, 41, 77)
RED = (178, 34, 34)
GOLD = (201, 162, 39)
GREY = (110, 116, 128)
RULE = (180, 172, 150)
TEAL = (34, 118, 110)
# Scene accents for the flat illustrations.
WHITE = (255, 255, 255)
LEAF = (42, 128, 74)
FLAME = (216, 98, 32)
SUNNY = (232, 198, 44)
PALE = (236, 212, 142)
DUST = (172, 162, 144)
SKYBLUE = (28, 82, 168)

# TrueType fallback chains, most preferred first. Noto ships with the
# build VM; DejaVu is the fallback if a Noto file ever goes missing.
TYPE_CHAINS = {
    "serif_b": [
        "/usr/share/fonts/truetype/noto/NotoSerif-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ],
    "serif": [
        "/usr/share/fonts/truetype/noto/NotoSerif-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ],
    "serif_i": [
        "/usr/share/fonts/truetype/noto/NotoSerif-Italic.ttf",
        "/usr/share/fonts/truetype/noto/NotoSerif-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ],
    "sans_b": [
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ],
    "sans": [
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ],
    "sans_x": [
        "/usr/share/fonts/truetype/noto/NotoSans-Black.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ],
}

_TYPE_CACHE = {}
_CAP_CACHE = {}


def typeface(kind, size):
    """Load a TrueType face at `size` px; refuse anything below the 9 px floor."""
    if size < 9:
        raise ValueError("type size %d breaks the 9 px floor" % size)
    key = (kind, int(size))
    face = _TYPE_CACHE.get(key)
    if face is not None:
        return face
    for path in TYPE_CHAINS[kind]:
        if not os.path.isfile(path):
            continue
        try:
            face = ImageFont.truetype(path, int(size))
        except OSError:
            continue
        _TYPE_CACHE[key] = face
        return face
    raise RuntimeError("no usable font for %s at %d px" % (kind, size))


def cap_box(face):
    """(cap-top offset, cap height, ink height) for aligning text by its cap top."""
    ident = id(face)
    found = _CAP_CACHE.get(ident)
    if found is None:
        cap = face.getbbox("Hg")
        full = face.getbbox("Hgpqy")
        top = cap[1]
        height = max(1, cap[3] - cap[1])
        found = (top, height, max(height, full[3] - top))
        _CAP_CACHE[ident] = found
    return found


def measure(draw, text, face):
    """Pixel width of one line of text (newlines count as spaces)."""
    if not text:
        return 0.0
    return float(draw.textlength(text.replace("\n", " "), font=face))


def put_line(draw, x, y, text, face, fill):
    """Draw text with its visual cap top at y."""
    top, _, _ = cap_box(face)
    draw.text((int(round(x)), int(round(y - top))), text, font=face, fill=fill)


def put_centred(draw, bx0, by0, bx1, by1, text, face, fill):
    """Draw one line centred horizontally and vertically inside a box."""
    box = draw.textbbox((0, 0), text, font=face)
    tw, th = box[2] - box[0], box[3] - box[1]
    tx = bx0 + ((bx1 - bx0) - tw) / 2.0 - box[0]
    ty = by0 + ((by1 - by0) - th) / 2.0 - box[1]
    draw.text((int(round(tx)), int(round(ty))), text, font=face, fill=fill)


def fit_lines(draw, text, face, max_w):
    """Greedy word wrap by pixel width; never hyphenates."""
    words = text.split(" ")
    if not words:
        return [""]
    lines = []
    current = words[0]
    for word in words[1:]:
        trial = current + " " + word
        if measure(draw, trial, face) <= max_w:
            current = trial
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def shorten(draw, text, face, max_w, keep=""):
    """Clip one line with an ellipsis so it fits max_w, keeping `keep` if present."""
    if measure(draw, text, face) <= max_w:
        return text
    tail = keep if (keep and keep in text) else ""
    base = text.replace(tail, "") if tail else text
    dots = "…" + tail
    if measure(draw, dots, face) > max_w:
        dots = "…"
        base = text
    cut = base.rstrip()
    while cut and measure(draw, cut + dots, face) > max_w:
        cut = cut[:-1].rstrip()
    if cut:
        return cut + dots
    return dots if measure(draw, dots, face) <= max_w else ""


def paint_wrapped(draw, x, y, text, face, fill, max_w, step, limit=None,
                  keep="", ink=False):
    """Wrap and paint text; return how many lines were painted.

    With `limit`, later lines collapse into the last allowed line (with
    ellipsis, keeping `keep`). With `ink=True` nothing is painted: the
    call only measures and returns the line count.
    """
    lines = fit_lines(draw, text, face, max_w)
    if limit is not None and len(lines) > limit:
        if limit <= 0:
            return 0
        rest = " ".join(lines[limit - 1:])
        tail = keep if (keep and keep in rest) else ""
        lines = lines[:limit - 1] + [shorten(draw, rest, face, max_w, tail)]
    elif lines:
        lines[-1] = shorten(draw, lines[-1], face, max_w)
    if not ink:
        for i, line in enumerate(lines):
            put_line(draw, x, y + i * step, line, face, fill)
    return len(lines)


def tag_size(draw, status):
    """(width, height) of a status tag."""
    face = typeface("sans_b", 9)
    return int(math.ceil(measure(draw, status, face))) + 8, 13


def tag(draw, x, y, status):
    """Paint a small filled status tag: REPORTED / CLAIM / OFFICIALS SAY."""
    paint = {"REPORTED": NAVY, "OFFICIALS SAY": TEAL, "CLAIM": RED}.get(status, INK)
    face = typeface("sans_b", 9)
    wide, tall = tag_size(draw, status)
    x0, y0 = int(round(x)), int(round(y))
    draw.rectangle([x0, y0, x0 + wide, y0 + tall], fill=paint)
    put_centred(draw, x0, y0, x0 + wide, y0 + tall, status, face, PAPER)
    return wide, tall


def rect(x0, y0, x1, y1):
    """Integer bounding box [x0, y0, x1, y1] with ordered corners (Pillow 10+)."""
    return [int(round(min(x0, x1))), int(round(min(y0, y1))),
            int(round(max(x0, x1))), int(round(max(y0, y1)))]

# ---------------------------------------------------------------- data
# Every story: (num, region, kicker, headline, dek, source, status, lon, lat, city).
# All 15 were reported on, or first reported on, Sunday 29 November 2026;
# the five marked SAT 28 NOV are late-Saturday reports first read on Sunday
# morning — the DATE CHECK box says so in plain words.
STORIES = [
    (1, "EUROPE", "SPAIN · ELECTION",
     "Spain's right wins 186 of 350 seats; Sánchez concedes",
     "PP 132 + Vox 52 + ally UPN 2 = 186 of 350, past the 176 majority; PSOE 116. Turnout above 79%, highest since 1982.",
     "Interior Ministry · EFE", "OFFICIAL", -3.7, 40.4, "Madrid"),
    (2, "EUROPE", "UKRAINE · WAR",
     "Zelensky offers a front-line ceasefire",
     "\"A very big compromise\": Kyiv would halt fire on the contact line, he says",
     "Al Jazeera · Kyiv Post", "CONFIRMED", 30.5, 50.4, "Kyiv"),
    (3, "MIDDLE EAST", "HORMUZ · SECURITY",
     "Iran says 3 tankers hit Hormuz mines",
     "Iran's Guards: a third tanker mined off Ghanam Island; US: lanes clear",
     "Tasnim · CENTCOM", "CLAIM", 56.5, 26.5, "Hormuz"),
    (4, "AMERICAS", "ECUADOR · VOTE",
     "Ecuador votes early for mayors",
     "Quito mayor Muñoz leads with 39.9%; 79% of tallies counted, polls shut 22:00 UTC",
     "Primicias · Vistazo", "CONFIRMED", -78.5, -0.2, "Quito"),
    (5, "ASIA-PACIFIC", "PAKISTAN · ATTACK",
     "Gunmen kill 11 coal miners in Balochistan",
     "Taken from two trucks in Kohlu district; 11 dead, police say",
     "Reuters · Dawn", "CONFIRMED", 69.5, 29.9, "Kohlu"),
    (6, "ASIA-PACIFIC", "MYANMAR · STRIKES",
     "Strike on Myanmar wedding venue kills 21",
     "Witnesses: five children among the dead in Moe Bye, Shan State",
     "Witness reports", "REPORTED", 97.1, 19.7, "Moe Bye"),
    (7, "ASIA-PACIFIC", "SPACE · LANDING",
     "Pakistan's first astronaut returns on Shenzhou-23",
     "Capsule lands in Inner Mongolia at 21:21 UTC; two of the crew end 189 days in orbit",
     "Xinhua · CMSA", "OFFICIAL", 100.9, 41.6, "Inner Mongolia"),
    (8, "AFRICA", "SUDAN · WAR",
     "Drone strikes kill 14 civilians in Sudan",
     "West Kordofan: 14 dead, 8 in a car and 6 in a restaurant; army denies targeting them",
     "AFP · Sudan Tribune", "CONFIRMED", 28.3, 12.0, "W. Kordofan"),
    (9, "ASIA-PACIFIC", "BANGLADESH · CLASHES",
     "Lockdown clashes kill 2 in Bangladesh",
     "Two dead in Shariatpur as the Awami League lockdown begins",
     "Dhaka Tribune · TBS", "CONFIRMED", 90.4, 23.2, "Shariatpur"),
    (10, "EUROPE", "SPORT · DAVIS CUP",
     "Italy beat Spain 2–1 in Davis Cup final",
     "Bologna final decided Sunday; Italy's 4th title in a row",
     "ITF", "OFFICIAL", 11.3, 44.5, "Bologna"),
    (11, "AMERICAS", "TECH · SECURITY",
     "Hackers breach USAF Cloud One",
     "Air Force cloud hosted by Microsoft, Amazon, Oracle and Alphabet is breached",
     "Reuters", "REPORTED", -77.0, 38.9, "Washington"),
    (12, "AMERICAS", "SPACE · LAUNCH",
     "SpaceX launches Cygnus XL cargo ship",
     "Lifts off from Cape Canaveral at 15:47 UTC with 11,000 lb of cargo for the ISS",
     "NASA · SpaceX", "OFFICIAL", -80.6, 28.4, "Cape Canaveral"),
    (13, "EUROPE", "SWITZERLAND · VOTE",
     "Swiss voters ease limits on arms exports",
     "54.3% yes in the national referendum; turnout 48%; exports to 36 partner states",
     "swissinfo · AFP", "OFFICIAL", 7.4, 46.9, "Bern"),
    (14, "AMERICAS", "ECONOMY · ENERGY",
     "Tribunal rejects Argentina oil-pause bid",
     "International tribunal rejects bid to pause the Sea Lion oil project off the Falklands",
     "Reuters", "REPORTED", -59.5, -51.7, "Falklands"),
    (15, "EUROPE", "CRETE · MIGRATION",
     "Crete sees 2,027 migrant arrivals in a day",
     "Most arrivals in a day this year; about 2,500 people are now on the island",
     "Kathimerini · AA", "CONFIRMED", 24.8, 35.3, "Crete"),
]
# ALSO items: (num, region, one-line brief). Kept short on purpose — each
# must fit one 11 px line in a ~325 px column.
ALSO_ITEMS = [
    (16, "AMERICAS", "Arsenal draw 2–2 with Man City at the Emirates."),
    (17, "EUROPE", "UK pensions cyber attack deliberate; payments continued."),
    (18, "MIDDLE EAST", "Yemen ship hijack in the Gulf of Aden ends; crew safe."),
    (19, "MIDDLE EAST", "Hamas: Israel tried to kill al-Hayya; he survived. (CLAIM)"),
    (20, "EUROPE", "Ukrainian drones strike Moscow; airports shut overnight."),
    (21, "EUROPE", "Drones kill 10+ in Ukraine; Moscow: 1,246 downed. (CLAIM)"),
    (22, "ASIA-PACIFIC", "Cricket: India 206–8 vs NZ 356, day 3."),
    (23, "EUROPE", "Brentford beat Man Utd 4–0."),
    (24, "MIDDLE EAST", "Israel: Netanyahu–Eisenkot rotation talks fail."),
    (25, "ASIA-PACIFIC", "Karachi building-collapse toll rises to 16."),
    (26, "EUROPE", "Trump: urged Putin to halt action in Europe. (CLAIM)"),
    (27, "AMERICAS", "FCC clears SpaceX orbital AI network 'Starmind'."),
    (28, "AMERICAS", "Honduras bus crash kills at least 9; 28 injured."),
    (29, "AMERICAS", "UN's Albanese reaches Mexico after entry ban."),
    (30, "MIDDLE EAST", "Israel backs pilot Gaza stabilisation force."),
    (31, "AFRICA", "DR Congo: Ebola deaths pass 6,000."),
    (32, "AFRICA", "Libya recalls its ambassador to Ukraine."),
]
# Six numbers that anchor the day.
STATS = [
    ("186 of 350", "seats for Spain's right bloc"),
    ("3 tankers", "Iran says hit Hormuz mines (claim)"),
    ("21:21 UTC", "Shenzhou-23 lands, Inner Mongolia"),
    ("54.3% YES", "Swiss arms-export referendum"),
    ("2,027", "migrant arrivals in Crete in a day"),
    ("2–1", "Italy beat Spain, Davis Cup final"),
]
REGION_CHIPS = {
    "AMERICAS": (NAVY, PAPER),
    "EUROPE": (RED, PAPER),
    "ASIA-PACIFIC": (TEAL, PAPER),
    "MIDDLE EAST": (GOLD, INK),
    "WORLD": (INK, PAPER),
    "AFRICA": (GREY, PAPER),
}

# Where a pin would collide with a neighbour, nudge it (dx, dy) in pixels
# and draw a thin red leader from its true position.
PIN_NUDGES = {
    2: (0, -5), 6: (0, -4), 8: (-10, 8), 9: (8, -6), 10: (8, 6), 11: (-9, -5),
    12: (9, -7), 13: (-8, -8), 14: (0, -4), 15: (-8, 7),
}

# Rough continent outlines in (lon, lat) for the dot-matrix world map.
LAND = [
    [(-168, 66), (-140, 70), (-108, 73), (-78, 70), (-60, 58), (-55, 47),
     (-70, 42), (-76, 35), (-81, 25), (-90, 29), (-97, 25), (-99, 19),
     (-91, 15), (-83, 10), (-78, 8), (-90, 14), (-105, 20), (-117, 32),
     (-124, 44), (-136, 57), (-164, 60)],
    [(-55, 60), (-40, 61), (-20, 72), (-26, 82), (-56, 81), (-64, 74)],
    [(-78, 10), (-62, 10), (-50, 1), (-35, -6), (-39, -18), (-48, -28),
     (-58, -38), (-67, -54), (-74, -52), (-72, -35), (-70, -18), (-78, -10),
     (-81, -4)],
    [(-9, 37), (-9, 43), (-4, 48), (4, 52), (9, 56), (6, 62), (16, 69),
     (30, 71), (56, 68), (60, 52), (44, 45), (29, 45), (27, 38), (16, 38),
     (12, 44), (3, 43), (-5, 36)],
    [(-10, 51), (-6, 58), (2, 58), (2, 51)],
    [(-17, 15), (-13, 28), (-5, 35), (11, 37), (25, 32), (33, 31), (43, 12),
     (51, 12), (41, -4), (39, -17), (32, -28), (24, -34), (17, -34),
     (13, -20), (11, -5), (8, 4), (-8, 5), (-16, 11)],
    [(27, 41), (36, 37), (35, 31), (44, 13), (56, 18), (58, 25), (67, 25),
     (73, 18), (77, 8), (83, 16), (89, 22), (96, 18), (102, 2), (106, 10),
     (109, 20), (118, 24), (122, 31), (127, 37), (133, 43), (142, 53),
     (162, 60), (178, 66), (142, 73), (102, 76), (72, 72), (58, 67),
     (58, 52), (46, 45)],
    [(130, 32), (137, 35), (142, 43), (145, 44), (141, 35), (133, 32)],
    [(120.2, 25.2), (121.9, 25.2), (122.0, 23.4), (120.6, 22.6), (120.0, 23.8)],
    [(96, 5), (105, -5), (116, -8), (116, -5), (104, -1), (96, 3)],
    [(109, 1), (116, 6), (118, 2), (115, -3), (110, -3)],
    [(114, -22), (123, -16), (133, -12), (142, -11), (150, -21), (153, -29),
     (149, -37), (139, -37), (129, -32), (116, -34), (113, -26)],
    [(167, -46), (175, -39), (178, -37), (175, -43), (169, -47)],
]

DATE_CHECK_TEXT = (
    "Every story above is from Sunday 29 November 2026. Left out as 28 November "
    "news: the Taiwan vote, the Kunar blast, the MSF funerals, the Black Friday tally "
    "and the Los Angeles quake. Tags: OFFICIAL = an authority's word; CONFIRMED = 2+ "
    "outlets; REPORTED = witnesses or one outlet; CLAIM = one side, unverified."
)

FOOTER_TEXT = (
    "Sources: EFE, Al Jazeera, Kyiv Post, Tasnim, CENTCOM, Reuters, AFP, Xinhua, CMSA, "
    "Primicias, Vistazo, Dawn, Sudan Tribune, Dhaka Tribune, TBS, ITF, swissinfo, "
    "Kathimerini, AA, NASA, SpaceX · %d stories · Illustrations, not photographs."
)


def region_counts():
    """Count stories per region across all stories (never hardcoded)."""
    totals = {}
    for item in STORIES:
        totals[item[1]] = totals.get(item[1], 0) + 1
    for item in ALSO_ITEMS:
        totals[item[1]] = totals.get(item[1], 0) + 1
    assert sum(totals.values()) == len(STORIES) + len(ALSO_ITEMS)
    present = [(name, n) for name, n in totals.items() if n > 0]
    return sorted(present, key=lambda kv: (-kv[1], kv[0]))

# ------------------------------------------------------------- scenes
# Fifteen flat editorial illustrations, one per numbered story. Each
# painter receives (draw, x, y, w, h) and works in a 0..100 grid mapped
# onto that box, so the same scene reads at hero size and at grid size.
# A handful of bold flat shapes per scene; no fine detail.

SCENES = {}


def scene(num):
    """Register a scene painter under its story number."""
    def wrap_painter(fn):
        SCENES[num] = fn
        return fn
    return wrap_painter


def _map(x, y, w, h):
    """Return (pt, box) mapping a 0..100 grid onto (x, y, w, h)."""
    def pt(u, v):
        return (x + int(round(u * w / 100.0)), y + int(round(v * h / 100.0)))

    def box(u0, v0, u1, v1):
        ax, ay = pt(u0, v0)
        bx, by = pt(u1, v1)
        return rect(ax, ay, bx, by)

    return pt, box


def paint_scene(d, num, box):
    """Paint scene `num` inside the pixel box [x0, y0, x1, y1]."""
    SCENES[num](d, box[0], box[1], box[2] - box[0], box[3] - box[1])


@scene(1)
def paint_spain(d, x, y, w, h):
    """Spain votes: gold booth curtain, red VOTA banner, ballot box, queue."""
    pt, box = _map(x, y, w, h)
    d.polygon([pt(4, 8), pt(24, 8), pt(21, 92), pt(4, 92)], fill=GOLD, outline=INK)
    d.rectangle(box(28, 10, 96, 34), fill=RED)
    put_centred(d, *box(28, 10, 96, 34), "VOTA", typeface("sans_b", 20), WHITE)
    d.polygon([pt(38, 40), pt(56, 36), pt(60, 52), pt(42, 56)], fill=WHITE, outline=INK)
    d.rectangle(box(30, 54, 72, 92), fill=NAVY, outline=INK)
    d.line([pt(38, 60), pt(64, 60)], fill=PAPER, width=3)
    for i, qx in enumerate((78, 86, 94)):
        cx, cy = pt(qx, 68)
        d.ellipse(rect(cx - 5, cy - 5, cx + 5, cy + 5), fill=INK)


@scene(2)
def paint_taiwan(d, x, y, w, h):
    """Taiwan: teal island, one bold green check, big 62%."""
    pt, box = _map(x, y, w, h)
    d.polygon([pt(4, 8), pt(18, 22), pt(24, 52), pt(18, 94), pt(6, 68), pt(2, 30)],
              fill=TEAL)
    d.line([pt(32, 62), pt(42, 80), pt(66, 28)], fill=LEAF, width=9)
    put_centred(d, *box(70, 6, 98, 94), "62%", typeface("sans_x", 24), NAVY)


@scene(3)
def paint_hormuz(d, x, y, w, h):
    """Hormuz: pale sun, dark sea, tall tanker, big orange smoke, two mines."""
    pt, box = _map(x, y, w, h)
    sx, sy = pt(14, 14)
    d.ellipse(rect(sx - 10, sy - 10, sx + 10, sy + 10), fill=PALE)
    d.rectangle(box(0, 56, 100, 100), fill=NAVY)
    tx, ty = pt(48, 52)
    d.polygon([pt(46, 52), pt(56, 8), pt(84, 6), pt(74, 24), pt(56, 52)], fill=FLAME)
    d.polygon([pt(12, 44), pt(74, 44), pt(74, 34), pt(82, 34), pt(88, 56), pt(16, 56)],
              fill=INK)
    d.rectangle(box(30, 30, 52, 44), fill=INK)
    for mx, my in ((78, 76), (88, 78)):
        cx, cy = pt(mx, my)
        d.ellipse(rect(cx - 4, cy - 4, cx + 4, cy + 4), fill=RED, outline=PAPER)


@scene(4)
def paint_kunar(d, x, y, w, h):
    """Kunar: school with navy roof, cracked wall, red cross, dust."""
    pt, box = _map(x, y, w, h)
    d.rectangle(box(28, 38, 64, 96), fill=PAPER, outline=INK)
    d.polygon([pt(24, 38), pt(46, 6), pt(68, 38)], fill=NAVY)
    d.line([pt(58, 40), pt(54, 48), pt(60, 54), pt(56, 94)], fill=INK, width=2)
    cx, cy = pt(13, 50)
    d.rectangle(rect(cx - 2, cy - 6, cx + 2, cy + 6), fill=RED)
    d.rectangle(rect(cx - 6, cy - 2, cx + 6, cy + 2), fill=RED)
    d.polygon([pt(62, 96), pt(68, 10), pt(94, 6), pt(96, 54), pt(90, 96)], fill=DUST)


@scene(5)
def paint_myanmar(d, x, y, w, h):
    """Myanmar: green hills, gold pagoda, two smoke columns."""
    pt, box = _map(x, y, w, h)
    d.polygon([pt(0, 96), pt(0, 64), pt(30, 44), pt(64, 58), pt(100, 42), pt(100, 96)],
              fill=LEAF)
    for fx in (24, 76):
        sx, _ = pt(fx, 0)
        d.polygon([pt(fx - 4, 94), pt(fx - 10, 6), pt(fx + 8, 6), pt(fx + 4, 94)],
                  fill=GREY)
    px, _ = pt(50, 0)
    d.polygon([pt(32, 96), pt(40, 58), pt(46, 36), pt(50, 6), pt(54, 36), pt(60, 58),
               pt(68, 96)], fill=GOLD, outline=INK)


@scene(6)
def paint_trump_putin(d, x, y, w, h):
    """Trump–Putin: US stripes flag, Russian tricolour, table, two chairs."""
    pt, box = _map(x, y, w, h)
    fx, _ = pt(16, 0)
    d.line([pt(16, 4), pt(16, 96)], fill=INK, width=2)
    d.rectangle(box(18, 6, 38, 20), fill=RED, outline=INK)
    d.rectangle(box(18, 10, 38, 14), fill=WHITE)
    d.rectangle(box(18, 6, 27, 13), fill=NAVY)
    d.line([pt(84, 4), pt(84, 96)], fill=INK, width=2)
    d.rectangle(box(64, 6, 82, 11), fill=WHITE, outline=INK)
    d.rectangle(box(64, 11, 82, 16), fill=SKYBLUE)
    d.rectangle(box(64, 16, 82, 21), fill=RED)
    d.rectangle(box(38, 62, 62, 66), fill=NAVY)
    d.polygon([pt(30, 8), pt(34, 8), pt(34, 66), pt(40, 66), pt(40, 96), pt(30, 96)],
              fill=INK)
    d.polygon([pt(70, 8), pt(66, 8), pt(66, 66), pt(60, 66), pt(60, 96), pt(70, 96)],
              fill=INK)


@scene(7)
def paint_rotation(d, x, y, w, h):
    """Netanyahu–Eisenkot: two facing chairs, big rotation arcs above them."""
    pt, box = _map(x, y, w, h)
    ax, ay = pt(50, 38)
    r = max(8, h // 3)
    d.arc(rect(ax - r, ay - r, ax + r, ay + r), 20, 160, fill=RED, width=4)
    d.arc(rect(ax - r, ay - r, ax + r, ay + r), 200, 340, fill=NAVY, width=4)
    d.rectangle(box(14, 58, 18, 92), fill=INK)
    d.rectangle(box(14, 82, 30, 88), fill=INK)
    d.rectangle(box(82, 58, 86, 92), fill=TEAL)
    d.rectangle(box(70, 82, 86, 88), fill=TEAL)


@scene(8)
def paint_msf(d, x, y, w, h):
    """Gaza MSF: dark ground, white tent, red cross, two candles."""
    pt, box = _map(x, y, w, h)
    d.rectangle(box(0, 90, 100, 100), fill=INK)
    d.polygon([pt(14, 90), pt(36, 6), pt(58, 90)], fill=WHITE, outline=INK)
    cx, cy = pt(36, 56)
    d.rectangle(rect(cx - 2, cy - 6, cx + 2, cy + 6), fill=RED)
    d.rectangle(rect(cx - 6, cy - 2, cx + 6, cy + 2), fill=RED)
    for fx in (72, 82):
        d.rectangle(box(fx - 3, 48, fx + 3, 90), fill=WHITE, outline=INK)
        d.polygon([pt(fx, 6), pt(fx + 4, 44), pt(fx - 4, 44)], fill=GOLD)


@scene(9)
def paint_davis(d, x, y, w, h):
    """Davis Cup: green court, white lines, yellow ball, trophy, 2–0 board."""
    pt, box = _map(x, y, w, h)
    d.rectangle(box(0, 0, 100, 100), fill=LEAF)
    d.line([pt(10, 92), pt(62, 92)], fill=WHITE, width=2)
    d.line([pt(26, 4), pt(26, 96)], fill=WHITE, width=2)
    bx, by = pt(15, 46)
    d.ellipse(rect(bx - 4, by - 4, bx + 4, by + 4), fill=SUNNY, outline=INK)
    d.polygon([pt(40, 6), pt(58, 6), pt(54, 58), pt(52, 58), pt(56, 94), pt(44, 94),
               pt(48, 58), pt(46, 58)], fill=GOLD, outline=INK)
    d.rectangle(box(68, 6, 96, 94), fill=NAVY, outline=WHITE)
    put_centred(d, *box(68, 6, 96, 94), "2–0", typeface("sans_b", 11), PAPER)


@scene(10)
def paint_cloud(d, x, y, w, h):
    """Cloud One: grey cloud, three server bars, red warning triangle."""
    pt, box = _map(x, y, w, h)
    d.ellipse(box(10, 18, 40, 96), fill=GREY)
    d.ellipse(box(28, 6, 72, 96), fill=GREY)
    d.ellipse(box(56, 20, 86, 96), fill=GREY)
    for i in range(3):
        sy = 14 + i * 26
        d.rectangle(box(30, sy, 66, sy + 8), fill=PAPER)
    wx, _ = pt(84, 0)
    d.polygon([pt(84, 6), pt(96, 94), pt(72, 94)], fill=RED)
    d.line([pt(84, 18), pt(84, 82)], fill=WHITE, width=2)


@scene(11)
def paint_blackfriday(d, x, y, w, h):
    """Black Friday: red bag, gold $13.1BN tag, rising bars."""
    pt, box = _map(x, y, w, h)
    d.arc(box(6, 4, 20, 18), 180, 360, fill=INK, width=2)
    d.rectangle(box(2, 10, 22, 94), fill=RED)
    d.rectangle(box(28, 8, 64, 92), fill=GOLD, outline=INK)
    put_centred(d, *box(28, 8, 64, 92), "$13.1BN", typeface("sans_b", 10), INK)
    for i, bh in enumerate((30, 50, 72)):
        bx0 = 70 + i * 10
        d.rectangle(box(bx0, 96 - bh, bx0 + 7, 96), fill=NAVY)
    d.line([pt(70, 88), pt(96, 8)], fill=RED, width=2)


@scene(12)
def paint_starmind(d, x, y, w, h):
    """Starmind: dark sky, Earth arc, orbit ring, satellite."""
    pt, box = _map(x, y, w, h)
    d.rectangle(box(0, 0, 100, 100), fill=INK)
    d.chord(box(20, 70, 80, 100), 180, 360, fill=TEAL)
    d.ellipse(box(26, 6, 74, 94), outline=GOLD, width=1)
    sx, sy = pt(50, 42)
    d.rectangle(rect(sx - 26, sy - 3, sx - 8, sy + 3), fill=SKYBLUE, outline=PAPER)
    d.rectangle(rect(sx + 8, sy - 3, sx + 26, sy + 3), fill=SKYBLUE, outline=PAPER)
    d.rectangle(rect(sx - 5, sy - 5, sx + 5, sy + 5), fill=PAPER)


@scene(13)
def paint_sealion(d, x, y, w, h):
    """Sea Lion: gold sun, oil rig, waves."""
    pt, box = _map(x, y, w, h)
    sx, sy = pt(78, 12)
    d.ellipse(rect(sx - 6, sy - 6, sx + 6, sy + 6), fill=GOLD)
    d.line([pt(28, 86), pt(34, 48), pt(50, 48), pt(56, 86)], fill=INK, width=3)
    d.rectangle(box(20, 44, 64, 48), fill=INK)
    d.polygon([pt(38, 44), pt(42, 6), pt(46, 44)], fill=INK)
    pts = [pt(0, 100), pt(0, 86)]
    for k in range(1, 9):
        pts.append(pt(k * 12, 86 - (3 if k % 2 else 0)))
    pts.append(pt(100, 100))
    d.polygon(pts, fill=TEAL)


@scene(14)
def paint_albanese(d, x, y, w, h):
    """Albanese: side-view jet flying to Mexico (tricolour stripes)."""
    pt, box = _map(x, y, w, h)
    d.polygon([pt(2, 52), pt(30, 46), pt(62, 48), pt(70, 52), pt(62, 56),
               pt(30, 58)], fill=INK)
    d.polygon([pt(30, 52), pt(44, 78), pt(50, 78), pt(40, 52)], fill=INK)
    d.polygon([pt(6, 52), pt(12, 36), pt(18, 52)], fill=INK)
    d.rectangle(box(70, 8, 78, 92), fill=LEAF)
    d.rectangle(box(78, 8, 86, 92), fill=WHITE, outline=RULE)
    d.rectangle(box(86, 8, 94, 92), fill=RED)


@scene(15)
def paint_honduras(d, x, y, w, h):
    """Honduras: mountain, dark ravine, switchback, tilted bus, dust."""
    pt, box = _map(x, y, w, h)
    d.rectangle(box(56, 8, 76, 96), fill=INK)
    d.polygon([pt(0, 96), pt(0, 8), pt(52, 10), pt(56, 96)], fill=GREY)
    d.polygon([pt(76, 96), pt(80, 10), pt(100, 6), pt(100, 96)], fill=GREY)
    d.line([pt(12, 96), pt(34, 64), pt(18, 40), pt(54, 10)], fill=PAPER, width=2)
    d.polygon([pt(38, 8), pt(58, 12), pt(56, 20), pt(36, 16)], fill=SUNNY, outline=INK)
    cx, cy = pt(62, 16)
    d.ellipse(rect(cx - 6, cy - 4, cx + 8, cy + 6), fill=DUST)


# ------------------------------------------------- v2 photo scenes
# Real generated editorial illustrations (watercolour, assets2/) pasted
# cover-cropped into the hero boxes, replacing the flat polygon scenes
# for stories 1, 2, 3 and the grid strip of story 12.
import os as _os
_ASSETS = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "assets2")
PHOTO_FILES = {
    1: (_os.path.join(_ASSETS, "media-generation-hero-spain-0-be8e8e6c-7251-483a-9a59-86c4d9796c6c.webp"), 0.5, 0.5),
    2: (_os.path.join(_ASSETS, "kyiv_frontline.webp"), 0.5, 0.10),
    3: (_os.path.join(_ASSETS, "media-generation-hero-hormuz-0-0ed06616-dda8-4244-871d-acc828b897d1.webp"), 0.5, 0.42),
}
_CANVAS = {}


def _cover(img, w, h, fx=0.5, fy=0.5):
    """Crop `img` to cover (w, h) around anchor (fx, fy), resize to (w, h)."""
    iw, ih = img.size
    scale = max(w / iw, h / ih)
    nw, nh = int(round(iw * scale)), int(round(ih * scale))
    img = img.resize((nw, nh), Image.LANCZOS)
    x0 = int(round((nw - w) * fx))
    y0 = int(round((nh - h) * fy))
    return img.crop((x0, y0, x0 + w, y0 + h))


def _photo_painter(spec):
    path, fx, fy = spec
    def painter(d, x, y, w, h):
        art = Image.open(path).convert("RGB")
        _CANVAS["img"].paste(_cover(art, w, h, fx, fy), (x, y))
    return painter


for _num, _spec in PHOTO_FILES.items():
    SCENES[_num] = _photo_painter(_spec)

# Flat two-tone pictograms pasted into the grid cards' art strips.
PICTO_FILES = {
    4: _os.path.join(_ASSETS, "media-generation-picto-ecuador-0-03c8d44a-5970-4e0a-afe9-5208cbcd4286.webp"),
    5: _os.path.join(_ASSETS, "media-generation-picto-balochistan-0-c23c5ec9-b69f-4e9a-a709-ca3be56a3a95.webp"),
    6: _os.path.join(_ASSETS, "media-generation-picto-myanmar-0-f24bc3ac-be0a-4eac-b667-357f6cac3f09.webp"),
    7: _os.path.join(_ASSETS, "media-generation-picto-shenzhou-0-01016b58-5fbc-4098-9a8d-1d12c978684c.webp"),
    8: _os.path.join(_ASSETS, "media-generation-picto-sudan-0-2da66469-6ab1-4410-808f-095014749dd3.webp"),
    9: _os.path.join(_ASSETS, "media-generation-picto-bangladesh-0-9e97255a-cfbd-423c-9912-3e8e7d761a6b.webp"),
    10: _os.path.join(_ASSETS, "media-generation-picto-daviscup-0-feaad656-6d3d-4c23-991d-408dcd324cf4.webp"),
    11: _os.path.join(_ASSETS, "media-generation-picto-cloudone-0-8423cb5f-e281-4404-863e-09a90113416c.webp"),
    12: _os.path.join(_ASSETS, "media-generation-picto-cygnus-0-faaed41d-c604-46c3-867c-29bae5ed345c.webp"),
    13: _os.path.join(_ASSETS, "media-generation-picto-swiss-0-c2a63b44-4982-48d6-95bb-f1798fe71ab4.webp"),
    14: _os.path.join(_ASSETS, "media-generation-picto-sealion-0-2e3efd87-ff9d-4a32-b33c-db9c8104e130.webp"),
    15: _os.path.join(_ASSETS, "media-generation-picto-crete-0-22358d60-48aa-4d87-b49d-07334a37c71d.webp"),
}

# ------------------------------------------------------- measurement
# Heights are measured, never guessed: every text block is wrapped
# with a dry run first, and the layout solver only ever shrinks scene
# heights — never type — to fit the 1014 px budget.

def _ink_h(face):
    return cap_box(face)[2]


def _step(face, minimum):
    return max(minimum, _ink_h(face) - 1)


def measure_lead(draw, art_w, text_w):
    """Exact height the lead hero needs (art height drives it, floor 140)."""
    num, region, kicker, headline, dek, source, status, _, _, _ = STORIES[0]
    f_kick = typeface("sans_b", 10)
    f_hl = typeface("serif_b", 30)
    f_dek = typeface("serif", 13)
    hl_step, dek_step = _step(f_hl, 33), _step(f_dek, 17)
    hl_lines = paint_wrapped(draw, 0, 0, headline, f_hl, INK, text_w, hl_step,
                             limit=2, ink=True)
    dek_lines = paint_wrapped(draw, 0, 0, dek, f_dek, INK, text_w, dek_step,
                              limit=3, ink=True)
    need = 2 + 16 + hl_lines * hl_step + 5 + dek_lines * dek_step + 8 + 17 + 30
    return max(136, need), hl_lines, dek_lines


def measure_secondary(draw, art_w):
    """Exact height the #2-3 hero row needs for a given art height."""
    inner = art_w - 4
    f_kick = typeface("sans_b", 9)
    f_hl = typeface("serif_b", 19)
    f_dek = typeface("serif", 11)
    hl_step, dek_step = _step(f_hl, 19), _step(f_dek, 13)
    worst = 0
    for story in STORIES[1:3]:
        _, _, _, headline, dek, _, _, _, _, _ = story
        hl_lines = paint_wrapped(draw, 0, 0, headline, f_hl, INK, inner,
                                 hl_step, limit=2, ink=True)
        dek_lines = paint_wrapped(draw, 0, 0, dek, f_dek, INK, inner,
                                  dek_step, limit=2, ink=True)
        need = 3 + 13 + hl_lines * hl_step + 2 + dek_lines * dek_step + 2 + 16
        worst = max(worst, need)
    return worst


def measure_card(draw, story, card_w, art_h, min_dek):
    """Exact height one grid card needs for a given art height."""
    _, _, _, headline, dek, _, _, _, _, _ = story
    pad = 5
    tw = card_w - 2 * pad
    f_kick = typeface("sans_b", 9)
    f_hl = typeface("serif_b", 12)
    f_dek = typeface("sans", 11)
    hl_step, dek_step = _step(f_hl, 13), _step(f_dek, 12)
    hl_lines = max(1, paint_wrapped(draw, 0, 0, headline, f_hl, INK, tw, hl_step,
                                     limit=2, ink=True))
    dek_lines = paint_wrapped(draw, 0, 0, dek, f_dek, INK, tw, dek_step,
                              limit=2, ink=True)
    dek_lines = max(min_dek, dek_lines) if dek_lines > 0 else min_dek
    dek_lines = min(2, dek_lines)
    need = (art_h + 2 + _ink_h(f_kick) + 2
            + (hl_lines - 1) * hl_step + _ink_h(f_hl) + 2
            + (dek_lines - 1) * dek_step + _ink_h(f_dek) + 2
            + 13 + 3)
    return need


def solve(draw):
    """Find the largest scene heights that fit the page (scenes shrink first)."""
    f_dc = typeface("sans", 10)
    dc_lines = len(fit_lines(draw, DATE_CHECK_TEXT, f_dc, INNER_W - 16))
    dc_h = 4 + 12 + 2 + dc_lines * 12 + 5
    col_gap = 8
    card_w = (INNER_W - 3 * col_gap) // 4
    lead_text_w = RIGHT - (LEFT + 434)
    lead_need, _, _ = measure_lead(draw, 420, lead_text_w)

    # Fixed sections (top bar, masthead, stats, regions, map, ALSO, DC, footer).
    fixed = (26 + 3) + (64 + 2) + (36 + 3) + (19 + 3) + (ALSO_H + GAP) \
        + (dc_h + GAP) + 24
    half_w = (INNER_W - 12) // 2
    for min_dek in (2, 1):
        for grid_art in range(46, 45, -1):
            worst_card = max(
                measure_card(draw, s, card_w, grid_art, min_dek)
                for s in STORIES[3:])
            card_h = max(92, worst_card)
            for h23_art in range(118, 40, -2):
                h23_need = h23_art + measure_secondary(draw, half_w)
                h23_h = max(110, h23_need)
                # The lead hero's height is set by its measured text need
                # (floor 136); its art box is simply h1_h - 3, so there is
                # no separate lead-art loop to iterate.
                h1_h = max(136, lead_need)
                total = fixed + (h1_h + GAP) + (h23_h + GAP) + (3 * card_h + 11)
                if total <= BOTTOM_LIMIT:
                    return {
                        "lead_h": h1_h, "lead_art": h1_h - 3,
                        "h23_h": h23_h, "h23_art": h23_art,
                        "card_h": card_h, "grid_art": grid_art,
                        "dc_h": dc_h, "min_dek": min_dek,
                        "total": total,
                    }
    raise AssertionError("no layout fits within %d px" % BOTTOM_LIMIT)


# ------------------------------------------------------------- map strip
def draw_map(d, y, map_h):
    """640 px dot-matrix world map, numbered pins 1-15, two-column legend."""
    map_w = 640
    mx0, my0, mx1, my1 = LEFT, y, LEFT + map_w, y + map_h
    d.rectangle(rect(mx0, my0, mx1, my1), fill=PAPER, outline=NAVY)

    def proj(lon, lat):
        return ((lon + 180.0) / 360.0 * map_w, (85.0 - lat) / 145.0 * map_h)

    eq_x, eq_y = proj(0.0, 0.0)
    d.line([(mx0 + 1, int(round(my0 + eq_y))), (mx1 - 1, int(round(my0 + eq_y)))],
           fill=RULE, width=1)
    d.line([(int(round(mx0 + eq_x)), my0 + 1), (int(round(mx0 + eq_x)), my1 - 1)],
           fill=RULE, width=1)

    mask = Image.new("L", (map_w, map_h), 0)
    md = ImageDraw.Draw(mask)
    for poly in LAND:
        pts = [(int(round(proj(lon, lat)[0])), int(round(proj(lon, lat)[1])))
               for lon, lat in poly]
        md.polygon(pts, fill=255)
        d.polygon([(mx0 + px, my0 + py) for px, py in pts], outline=RULE)
    for gy in range(4, map_h - 3, 6):
        for gx in range(4, map_w - 3, 6):
            if mask.getpixel((gx, gy)) > 0:
                d.ellipse(rect(mx0 + gx - 1, my0 + gy - 1, mx0 + gx + 1, my0 + gy + 1),
                          fill=TEAL)

    f_pin = typeface("sans_b", 9)
    for story in STORIES:
        num, _, _, _, _, _, _, lon, lat, _ = story
        tx, ty = proj(lon, lat)
        ox, oy = PIN_NUDGES.get(num, (0, 0))
        gx, gy = tx + ox, ty + oy
        if mask.getpixel((int(min(max(gx, 0), map_w - 1)),
                          int(min(max(gy, 0), map_h - 1)))) == 0:
            best = None
            for r in range(2, 20, 2):
                for ang in range(0, 360, 15):
                    cx = gx + r * math.cos(math.radians(ang))
                    cy = gy + r * math.sin(math.radians(ang))
                    if 8 <= cx < map_w - 8 and 8 <= cy < map_h - 8 \
                            and mask.getpixel((int(cx), int(cy))) > 0:
                        best = (cx, cy)
                        break
                if best:
                    break
            if best:
                gx, gy = best
        px = max(mx0 + 8, min(mx1 - 8, mx0 + gx))
        py = max(my0 + 8, min(my1 - 8, my0 + gy))
        if (px, py) != (int(round(mx0 + tx)), int(round(my0 + ty))):
            d.line([(int(round(mx0 + tx)), int(round(my0 + ty))),
                    (int(round(px)), int(round(py)))],
                   fill=RED, width=1)
        d.ellipse(rect(px - 8, py - 8, px + 8, py + 8), fill=NAVY)
        d.ellipse(rect(px - 6, py - 6, px + 6, py + 6), fill=PAPER)
        put_centred(d, px - 6, py - 6, px + 6, py + 6, str(num), f_pin, NAVY)

    lx0 = mx1 + 12
    d.rectangle(rect(lx0, my0, RIGHT, my1), fill=PAPER, outline=RULE)
    f_hd = typeface("sans_b", 9)
    f_leg = typeface("sans", 9)
    put_line(d, lx0 + 6, my0 + 3, "MAP PINS 1–15 · STORY LOCATIONS", f_hd, NAVY)
    d.line([(lx0 + 6, my0 + 14), (RIGHT - 6, my0 + 14)], fill=RULE, width=1)
    col_w = (RIGHT - lx0 - 14) // 2
    for idx, story in enumerate(STORIES):
        col, row = (0, idx) if idx < 8 else (1, idx - 8)
        cx = lx0 + 7 + col * col_w
        cy = my0 + 16 + int(round(row * 7.8))
        put_line(d, cx, cy, "%d %s" % (story[0], story[9]), f_leg, INK)


# ------------------------------------------------------------- assembly
def render(out_path):
    """Draw the whole front page and write the PNG; print size + sha256."""
    img = Image.new("RGB", (PAGE_W, PAGE_H), PAPER)
    d = ImageDraw.Draw(img)
    _CANVAS["img"] = img
    cfg = solve(d)
    assert cfg["lead_h"] >= 136 and cfg["h23_h"] >= 110

    # 1. Top bar (navy, 26 px).
    y = 0
    d.rectangle(rect(0, 0, PAGE_W - 1, 25), fill=NAVY)
    f_top = typeface("sans_b", 11)
    regions_n = len(region_counts())
    top_left = ("%d STORIES · %d REGIONS · ALL STORIES FROM SUNDAY 29 NOV 2026"
                % (len(STORIES) + len(ALSO_ITEMS), regions_n))
    top_right = "ONE DAY · ONE IMAGE"
    _, _, top_ink = cap_box(f_top)
    ty = (26 - top_ink) // 2
    put_line(d, LEFT, ty, top_left, f_top, PAPER)
    put_line(d, RIGHT - measure(d, top_right, f_top), ty, top_right, f_top, GOLD)
    y = 26 + 3

    # 2. Masthead: THE WORLD (46 px) + the giant date (31 px).
    f_mast = typeface("serif_b", 46)
    f_date = typeface("serif_b", 31)
    f_mdek = typeface("serif_i", 13)
    _, mast_cap, _ = cap_box(f_mast)
    _, date_cap, _ = cap_box(f_date)
    put_line(d, LEFT, y, "THE WORLD", f_mast, INK)
    date_str = "Sunday 29 November 2026"
    put_line(d, RIGHT - measure(d, date_str, f_date),
             y + (mast_cap - date_cap), date_str, f_date, NAVY)
    put_line(d, LEFT, y + mast_cap + 4,
             "Spain swings right · Kyiv offers a ceasefire · Hormuz claims — the day in one image",
             f_mdek, INK)
    rule_y = y + 62
    d.rectangle(rect(LEFT, rule_y, RIGHT, rule_y + 1), fill=NAVY)
    y = rule_y + 2 + 2

    # 3. Stat strip (36 px): six big numbers with small labels.
    stat_h = 36
    f_num = typeface("serif_b", 20)
    f_lbl = typeface("sans", 9)
    raw = [max(measure(d, n, f_num), measure(d, lb, f_lbl)) + 20.0 for n, lb in STATS]
    tot = sum(raw)
    sx = LEFT
    for i, (num_txt, lbl_txt) in enumerate(STATS):
        cw = (RIGHT - sx) if i == len(STATS) - 1 else int(round(raw[i] / tot * INNER_W))
        put_centred(d, sx, y + 1, sx + cw, y + 22, num_txt, f_num, NAVY)
        put_centred(d, sx, y + 22, sx + cw, y + stat_h - 2, lbl_txt, f_lbl, GREY)
        if i < len(STATS) - 1:
            d.line([(sx + cw, y + 3), (sx + cw, y + stat_h - 4)], fill=RULE, width=1)
        sx += cw
    d.line([(LEFT, y + stat_h - 1), (RIGHT, y + stat_h - 1)], fill=RULE, width=1)
    y += stat_h + 3

    # 4. Region bar (19 px): counts computed from the story list itself.
    reg_h = 19
    counts = region_counts()
    f_reg = typeface("sans_b", 10)
    label = "REGIONS (%d):" % (len(STORIES) + len(ALSO_ITEMS))
    lw = int(math.ceil(measure(d, label, f_reg))) + 10
    put_centred(d, LEFT, y, LEFT + lw - 6, y + reg_h, label, f_reg, NAVY)
    counts_txt = "   ".join("%s %d" % (name, n) for name, n in counts)
    put_centred(d, LEFT + lw, y, RIGHT, y + reg_h, counts_txt, f_reg, INK)
    y += reg_h + 3

    # 5. Lead hero #1 (art left 420 px, text right).
    h1_h = cfg["lead_h"]
    s1 = STORIES[0]
    art = rect(LEFT, y, LEFT + 420, y + h1_h - 3)
    d.rectangle(art, fill=PAPER, outline=NAVY)
    paint_scene(d, 1, art)
    tx0 = LEFT + 434
    tw1 = RIGHT - tx0
    f_k1 = typeface("sans_b", 10)
    f_h1 = typeface("serif_b", 30)
    f_d1 = typeface("serif", 13)
    f_s1 = typeface("sans_b", 10)
    hy = y + 2
    put_line(d, tx0, hy, "#1 · EUROPE · SPAIN — ELECTION", f_k1, RED)
    hy += 16
    used = paint_wrapped(d, tx0, hy, s1[3], f_h1, INK, tw1, _step(f_h1, 33), limit=2)
    hy += used * _step(f_h1, 33) + 5
    used = paint_wrapped(d, tx0, hy, s1[4], f_d1, INK, tw1, _step(f_d1, 17), limit=3)
    hy += used * _step(f_d1, 17) + 8
    # Seat bar: PP 132 + UPN 2 + Vox 52 = 186; PSOE 116; others 48.
    f_cap = typeface("sans_b", 9)
    f_seg = typeface("sans_b", 9)
    put_line(d, tx0, hy + 1, "SEATS IN CONGRESS · PP 132 + VOX 52 + UPN 2 · MAJORITY IS 176 · 99.7% COUNTED",
             f_cap, GREY)
    bar_y = hy + 14
    seats = [("RIGHT BLOC 186", 186, NAVY), ("PSOE 116", 116, RED),
             ("OTHERS 48", 48, GOLD)]
    bx = tx0
    for lbl, n, colr in seats:
        wseg = int(round(tw1 * n / 350.0))
        d.rectangle(rect(bx, bar_y, bx + wseg - 1, bar_y + 13), fill=colr)
        if lbl:
            put_centred(d, bx, bar_y, bx + wseg - 1, bar_y + 13, lbl, f_seg, PAPER)
        bx += wseg
    src_y = y + h1_h - 17
    assert hy + 30 <= src_y + 2, "lead seat bar collides with the source row"
    put_line(d, tx0, src_y + 2, "Source: %s" % s1[5], f_s1, GREY)
    bw, _ = tag_size(d, s1[6])
    tag(d, RIGHT - bw, src_y, s1[6])
    d.line([(LEFT, y + h1_h - 1), (RIGHT, y + h1_h - 1)], fill=RULE, width=1)
    y += h1_h + GAP

    # 6. Secondary heroes #2-3 side by side.
    h23_h = cfg["h23_h"]
    h23_art = cfg["h23_art"]
    half = (INNER_W - 12) // 2
    f_k2 = typeface("sans_b", 9)
    f_h2 = typeface("serif_b", 19)
    f_d2 = typeface("serif", 11)
    f_s2 = typeface("sans", 9)
    for idx, s in enumerate(STORIES[1:3]):
        cx0 = LEFT + idx * (half + 12)
        cx1 = cx0 + half
        sbox = rect(cx0, y, cx1, y + h23_art)
        d.rectangle(sbox, fill=PAPER, outline=NAVY)
        paint_scene(d, s[0], sbox)
        cy = y + h23_art + 3
        inner = half - 4
        put_line(d, cx0 + 2, cy, "#%d · %s · %s" % (s[0], s[1], s[2]), f_k2, RED)
        cy += 13
        used = paint_wrapped(d, cx0 + 2, cy, s[3], f_h2, INK, inner,
                             _step(f_h2, 19), limit=2)
        cy += used * _step(f_h2, 19) + 2
        used = paint_wrapped(d, cx0 + 2, cy, s[4], f_d2, INK, inner,
                             _step(f_d2, 13), limit=2)
        cy += used * _step(f_d2, 13) + 2
        fy = y + h23_h - 16
        assert cy <= fy + 2, "hero #%d text collides with its footer" % s[0]
        put_line(d, cx0 + 2, fy + 2, s[5], f_s2, GREY)
        bw, _ = tag_size(d, s[6])
        tag(d, cx1 - bw - 2, fy, s[6])
    d.line([(LEFT + half + 6, y), (LEFT + half + 6, y + h23_h - 2)], fill=RULE, width=1)
    d.line([(LEFT, y + h23_h - 1), (RIGHT, y + h23_h - 1)], fill=RULE, width=1)
    y += h23_h + GAP

    # 7. Grid 4x3 (stories #4-15).
    col_gap, row_gap = 8, 4
    card_w = (INNER_W - 3 * col_gap) // 4
    card_h = cfg["card_h"]
    g_art = cfg["grid_art"]
    min_dek = cfg["min_dek"]
    f_gk = typeface("sans_b", 9)
    f_gh = typeface("serif_b", 12)
    f_gd = typeface("sans", 11)
    ghl_step, gdek_step = _step(f_gh, 13), _step(f_gd, 12)
    for idx, s in enumerate(STORIES[3:]):
        r, c = divmod(idx, 4)
        cx0 = LEFT + c * (card_w + col_gap)
        cy0 = y + r * (card_h + row_gap)
        cx1, cy1 = cx0 + card_w, cy0 + card_h
        d.rectangle(rect(cx0, cy0, cx1, cy1), fill=PAPER, outline=RULE)
        sbox = rect(cx0 + 1, cy0 + 1, cx1 - 1, cy0 + g_art)
        d.rectangle(sbox, fill=REGION_CHIPS.get(s[1], (GREY, PAPER))[0])
        if s[0] in PICTO_FILES:
            _art = Image.open(PICTO_FILES[s[0]]).convert("RGB")
            _CANVAS["img"].paste(
                _cover(_art, sbox[2] - sbox[0] - 2, sbox[3] - sbox[1] - 2, 0.5, 0.45),
                (sbox[0] + 1, sbox[1] + 1))
        tx, tw = cx0 + 5, card_w - 10
        ty_cur = cy0 + g_art + 2
        kick = shorten(d, "#%d · %s · %s" % (s[0], s[1], s[2]), f_gk, tw)
        put_line(d, tx, ty_cur, kick, f_gk, RED)
        ty_cur += _ink_h(f_gk) + 2
        used = paint_wrapped(d, tx, ty_cur, s[3], f_gh, INK, tw, ghl_step, limit=2)
        ty_cur += (used - 1) * ghl_step + _ink_h(f_gh) + 2
        foot_y = cy1 - 15
        avail = foot_y - 2 - ty_cur
        lines_ok = 2 if avail >= _ink_h(f_gd) + gdek_step else 1
        assert lines_ok >= 1, "card #%d has no room for its dek" % s[0]
        keep = " — SAT 28 NOV" if "SAT 28 NOV" in s[4] else ""
        used = paint_wrapped(d, tx, ty_cur, s[4], f_gd, INK, tw, gdek_step,
                             limit=min(lines_ok, 2), keep=keep)
        bottom = ty_cur + (used - 1) * gdek_step + _ink_h(f_gd)
        assert bottom <= foot_y, "card #%d dek overflows" % s[0]
        src_lbl = ("%s · SAT 28 NOV" % s[5]) if keep else s[5]
        bw, bh = tag_size(d, s[6])
        src_lbl = shorten(d, src_lbl, f_s2, tw - bw - 4)
        put_line(d, tx, foot_y + 2, src_lbl, f_s2, GREY)
        tag(d, cx1 - 4 - bw, foot_y, s[6])
        assert foot_y + bh <= cy1, "card #%d footer overflows" % s[0]
    y += 3 * card_h + 2 * row_gap + GAP

    # 9. ALSO section (70 px): 15 items, 3 columns x 5 rows.
    also_h = ALSO_H
    d.line([(LEFT, y), (RIGHT, y)], fill=NAVY, width=1)
    f_ah = typeface("sans_x", 11)
    f_al = typeface("sans", 11)
    put_line(d, LEFT, y + 2, "ALSO ON 29 NOVEMBER 2026 — %d MORE STORIES" % len(ALSO_ITEMS), f_ah, NAVY)
    acol_gap = 10
    acol_w = (INNER_W - 2 * acol_gap) // 3
    for idx, item in enumerate(sorted(ALSO_ITEMS, key=lambda a: a[0])):
        col, row = divmod(idx, -(-len(ALSO_ITEMS) // 3))
        ax = LEFT + col * (acol_w + acol_gap)
        ay = y + 16 + row * 11
        keep = " (CLAIM)" if "(CLAIM)" in item[2] else ""
        line = shorten(d, "%d. %s" % (item[0], item[2]), f_al, acol_w, keep)
        put_line(d, ax, ay, line, f_al, INK)
    for col in (1, 2):
        div_x = LEFT + col * acol_w + (col - 1) * acol_gap + acol_gap // 2
        d.line([(div_x, y + 16), (div_x, y + also_h - 2)], fill=RULE, width=1)
    y += also_h + GAP

    # 10. DATE CHECK box (red outline).
    dc_h = cfg["dc_h"]
    d.rectangle(rect(LEFT, y, RIGHT, y + dc_h), fill=PAPER, outline=RED)
    f_dh = typeface("sans_x", 10)
    f_db = typeface("sans", 10)
    _, _, dc_ink = cap_box(f_db)
    dc_step = max(12, dc_ink - 1)
    put_line(d, LEFT + 8, y + 4, "DATE CHECK", f_dh, RED)
    paint_wrapped(d, LEFT + 8, y + 18, DATE_CHECK_TEXT, f_db, INK,
                  INNER_W - 16, dc_step)
    y += dc_h + GAP

    # 11. Footer (24 px navy; >=10 px paper frame stays below it).
    foot_h = 24
    d.rectangle(rect(LEFT, y, RIGHT, y + foot_h - 1), fill=NAVY)
    f_ft = typeface("sans", 9)
    put_centred(d, LEFT, y, RIGHT, y + foot_h - 1, FOOTER_TEXT % (len(STORIES) + len(ALSO_ITEMS)), f_ft, PAPER)
    y += foot_h

    assert y <= BOTTOM_LIMIT, "final y=%d exceeds budget %d" % (y, BOTTOM_LIMIT)
    assert img.size == (1024, 1024) and img.mode == "RGB"
    img.save(out_path, format="PNG")
    nbytes = os.path.getsize(out_path)
    with open(out_path, "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()
    print("1024x1024 %d bytes sha256=%s" % (nbytes, digest))


if __name__ == "__main__":
    target = (sys.argv[1] if len(sys.argv) > 1
              else os.path.join(os.path.dirname(os.path.abspath(__file__)), "entry.png"))
    render(target)
