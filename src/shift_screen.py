"""English art for the work shift screen (after being hired, and Jobs > Change Shift).

Top screen: five 96x16 labels and three units, sprites in job.R00 chunk 0 (palette 1).
Bottom screen: the weekday circles, 8bpp background tiles in chunk 5, map 13. Every tile
a weekday character touches is used once, so the tiles are edited in place.
"""
from __future__ import annotations

import struct
from collections import Counter

from PIL import Image, ImageDraw, ImageFont

from fonts import find_font

LABELS = [(212, "Hourly Pay"), (236, "Min. Days/Week"), (260, "Min. Hours/Day"),
          (284, "Total Hours"), (308, "Weekly Pay")]
# 日 is blank: its label already says days
UNITS = [(372, 16, "yen"), (376, 16, ""), (380, 32, "hrs")]
# brown ink .. yellow pill, darkest first (palette 1, indices 1-14), by lightness
INK, PILL, EDGE = 1, 14, 15
PILL_LUMA = [41, 57, 65, 84, 91, 110, 129, 145, 160, 177, 191, 199, 214, 223]

# "yen" has to fit 16 px with its halo: no font stays readable, so it is drawn by hand
# with the letter height of "hrs" (rows 7-12, descender below).
YEN = ["#..#..##..###.",
       "#..#.#..#.#..#",
       "#..#.####.#..#",
       "#..#.#....#..#",
       "#..#.#..#.#..#",
       ".###..##..#..#",
       "...#..........",
       "###..........."]

DAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
DAY_MAP = 13
PAPER = 125                                     # inside of a circle
# text coverage 0..1 -> palette index, from the colours of the original characters
GREEN = [PAPER, 122, 95, 70, 59, 43, 30, 24, 12, 7]
VIOLET = [PAPER, 115, 96, 68, 48, 11]
RED = [PAPER, 118, 109, 79, 42, 21, 8]
RAMPS = [GREEN] * 5 + [VIOLET, RED]


def _mask(text, font, w, h, anchor_xy, anchor, stroke=0):
    img = Image.new("L", (w, h), 0)
    ImageDraw.Draw(img).text(anchor_xy, text, font=font, fill=255, anchor=anchor,
                             stroke_width=stroke)
    return img.load()


def _fit(text, options, width):
    for name, size in options:
        font = ImageFont.truetype(find_font(name), size)
        if font.getlength(text) <= width:
            return font
    raise RuntimeError(f"shift screen: {text!r} is wider than {width} px")


def _brown(cover):
    """Palette 1 index for `cover` (0..1) of ink on the yellow pill."""
    want = PILL_LUMA[-1] + (PILL_LUMA[0] - PILL_LUMA[-1]) * cover
    return 1 + min(range(14), key=lambda i: abs(PILL_LUMA[i] - want))


def _put(tiles, first, cv):
    """Write a canvas into 1D-mapped 32x16 (or 16x16) sprites starting at tile `first`."""
    w, part = len(cv[0]), min(32, len(cv[0]))
    for y, row in enumerate(cv):
        for x, v in enumerate(row):
            t = first + x // part * (part // 4) + y // 8 * (part // 8) + x % part // 8
            o = 8 + t * 32 + y % 8 * 4 + x % 8 // 2
            tiles[o] = tiles[o] & (0x0F if x & 1 else 0xF0) | v << (4 if x & 1 else 0)
    if w % part:
        raise ValueError(f"canvas width {w} is not a whole number of sprites")


def draw_labels(dec):
    """Return chunk 0 with the English labels and units."""
    out = bytearray(dec)
    for first, text in LABELS:
        font = _fit(text, [("arialbd.ttf", 11), ("arialnb.ttf", 12), ("arialnb.ttf", 11)], 78)
        tw = round(font.getlength(text))
        x1, x0 = 94, 94 - tw - 14               # pill ends where the Japanese one does
        shape = Image.new("L", (96 * 4, 64), 0)
        ImageDraw.Draw(shape).rounded_rectangle((x0 * 4, 0, x1 * 4 - 1, 63), 32, fill=255)
        shape = shape.resize((96, 16), Image.BOX).load()
        ink = _mask(text, font, 96, 16, (x0 + 7, 12), "ls")
        cv = [[0 if shape[x, y] < 100 else EDGE if shape[x, y] < 230 else
               _brown(ink[x, y] / 255) for x in range(96)] for y in range(16)]
        _put(out, first, cv)
    for first, w, text in UNITS:
        cv = [[0] * w for _ in range(16)]
        if text == "yen":
            dots = {(x + 1, y + 7) for y, row in enumerate(YEN)
                    for x, ch in enumerate(row) if ch == "#"}
            for x, y in dots:
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        cv[y + dy][x + dx] = PILL
            for x, y in dots:
                cv[y][x] = INK
        elif text:
            font = ImageFont.truetype(find_font("arialbd.ttf"), 12)
            halo = _mask(text, font, w, 16, (1, 13), "ls", 1)
            ink = _mask(text, font, w, 16, (1, 13), "ls")
            cv = [[_brown(ink[x, y] / 255) if halo[x, y] > 90 else 0 for x in range(w)]
                  for y in range(16)]
        _put(out, first, cv)
    return bytes(out)


def _section(dec, word):
    """Byte offsets (start, end) of every entry of the section at `word`."""
    n, *ends = struct.unpack_from(f"<{struct.unpack_from('<I', dec, word * 4)[0] + 1}I",
                                  dec, word * 4)
    starts = [n + 1, *ends[:-1]]
    return [((word + a) * 4, (word + b) * 4) for a, b in zip(starts, ends)]


def draw_weekdays(dec):
    """Return chunk 5 with Mo..Su in the circles."""
    out = bytearray(dec)
    _, t_w, m_w = struct.unpack_from("<3I", dec)
    base = _section(dec, t_w)[0][0]
    used = {}
    maps = []
    for a, _ in _section(dec, m_w):
        w, h = struct.unpack_from("<2H", dec, a)
        maps.append((w, struct.unpack_from(f"<{w * h}H", dec, a + 4)))
        for e in maps[-1][1]:
            used[e & 0x3FF] = used.get(e & 0x3FF, 0) + 1
    w, ents = maps[DAY_MAP]

    def at(x, y):
        e = ents[y // 8 * w + x // 8]
        return e, base + (e & 0x3FF) * 64 + (7 - y % 8 if e & 0x800 else y % 8) * 8 + (
            7 - x % 8 if e & 0x400 else x % 8)

    font = ImageFont.truetype(find_font("arialnb.ttf"), 11)

    def mirrored(cv, x, y):
        """The commonest value among the eight mirror images of a pixel."""
        u, v = 17 - x, 17 - y
        return Counter(cv[b][a] for a, b in ((x, y), (u, y), (x, v), (u, v), (y, x), (v, x),
                                             (y, u), (v, u))).most_common(1)[0][0]

    def circle(k):
        return [[dec[at(4 + x, 21 + 24 * k + y)[1]] for x in range(18)] for y in range(18)]

    # 水 is the one character that stays clear of the rim: its circle tells which
    # pixels are paper in all seven.
    wed = circle(2)
    for k, (text, ramp) in enumerate(zip(DAYS, RAMPS)):
        top = 21 + 24 * k                       # circle: x 4-21, 18 rows from `top`
        old = circle(k)
        box = font.getbbox(text, anchor="ls")
        ink = _mask(text, font, 18, 18, (9 - (box[0] + box[2]) / 2, 13), "ls")
        for y in range(18):
            for x in range(18):
                r2 = (x - 8.5) ** 2 + (y - 8.5) ** 2
                if r2 > 90:                     # the bar around the circle
                    continue
                rim = PAPER if r2 < 50 else mirrored(wed, x, y)
                clean = rim if k < 5 or rim == PAPER else mirrored(old, x, y)
                step = round(min(1, ink[x, y] / 255 * 1.25) * (len(ramp) - 1))
                new = ramp[step] if step and clean == PAPER else clean
                if new == old[y][x]:
                    continue
                e, o = at(4 + x, top + y)
                if used[e & 0x3FF] > 1:
                    raise RuntimeError(f"shift screen: {text} needs a shared tile")
                out[o] = new
    return bytes(out)
