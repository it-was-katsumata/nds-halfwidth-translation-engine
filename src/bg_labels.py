"""Japanese lettering baked into background pictures whose maps share one tile set.

st3.R00 chunk 0 map 3: the field labels of the profile page (System, then L/R); its
weekday is a sprite in chunk 2. title.R00 chunk 0 map 1: the tagline under the logo.

A .R00 background holds {u32 3, word offsets of the tile and map sections}, a palette,
8bpp tiles and several maps. The chunk keeps its size: a redrawn cell takes a tile that
only the old lettering used.
"""
from __future__ import annotations

import struct
from collections import Counter

from PIL import Image, ImageDraw, ImageFont

from fonts import find_font

SCALE = 8


class Picture:
    """One map of a background chunk, as rows of palette indices."""

    def __init__(self, dec, which):
        self.dec = bytearray(dec)
        _, t_w, m_w = struct.unpack_from("<3I", dec)
        self.tiles = t_w * 4 + 8
        self.pal = [tuple((v >> s & 31) * 255 // 31 for s in (0, 5, 10))
                    for v in struct.unpack_from(f"<{(t_w * 4 - 20) // 2}H", dec, 20)]
        n = struct.unpack_from("<I", dec, m_w * 4)[0]
        starts = [1 + n, *struct.unpack_from(f"<{n - 1}I", dec, m_w * 4 + 4)]
        self.uses = Counter()
        for k, s in enumerate(starts):
            o = (m_w + s) * 4
            w, h = struct.unpack_from("<2H", dec, o)
            ents = struct.unpack_from(f"<{w * h}H", dec, o + 4)
            self.uses.update(e & 0x3FF for e in ents)
            if k == which:
                self.at, self.w, self.h, self.ents = o + 4, w, h, list(ents)
        self.px = [[0] * (self.w * 8) for _ in range(self.h * 8)]
        for k, e in enumerate(self.ents):
            self.put_cell(k, self.cell(e))

    def cell(self, e):
        o = self.tiles + (e & 0x3FF) * 64
        rows = [list(self.dec[o + y * 8:o + y * 8 + 8]) for y in range(8)]
        if e & 0x400:
            rows = [r[::-1] for r in rows]
        return rows[::-1] if e & 0x800 else rows

    def put_cell(self, k, rows):
        x, y = k % self.w * 8, k // self.w * 8
        for j, r in enumerate(rows):
            self.px[y + j][x:x + 8] = r

    def nearest(self, rgb):
        return min(range(1, len(self.pal)),
                   key=lambda i: sum((a - b) ** 2 for a, b in zip(self.pal[i], rgb)))

    def encode(self):
        """Write the picture back into the tiles that its changed cells set free."""
        known, changed = {}, []
        for e in self.ents:
            known.setdefault(bytes(sum(self.cell(e), [])), e)
        free = Counter()
        for k, e in enumerate(self.ents):
            x, y = k % self.w * 8, k // self.w * 8
            new = [self.px[y + j][x:x + 8] for j in range(8)]
            if new != self.cell(e):
                changed.append((k, bytes(sum(new, []))))
                free[e & 0x3FF] += 1
        pool = [t for t, n in sorted(free.items()) if n == self.uses[t]]
        known = {b: e for b, e in known.items() if e & 0x3FF not in pool}
        for k, b in changed:
            if b not in known:
                if not pool:
                    raise RuntimeError("background label: no free tile left")
                known[b] = pool.pop(0)
                o = self.tiles + known[b] * 64
                self.dec[o:o + 64] = b
            self.ents[k] = known[b]
        struct.pack_into(f"<{len(self.ents)}H", self.dec, self.at, *self.ents)
        return bytes(self.dec)


def layers(w, h, items, grows):
    """Coverage maps of the text, widened by each of `grows` px.

    items: (text, x, baseline, font file, size, anchor).
    """
    out = []
    for grow in grows:
        big = Image.new("L", (w * SCALE, h * SCALE), 0)
        pen = ImageDraw.Draw(big)
        for text, x, base, name, size, anchor in items:
            pen.text((x * SCALE, base * SCALE), text, fill=255, anchor=anchor,
                     font=ImageFont.truetype(find_font(name), round(size * SCALE)),
                     stroke_width=round(grow * SCALE))
        out.append(big.resize((w, h), Image.BOX).load())
    return out


def _paint(pic, items, coats):
    """Lay the coats (grow, colour) over the picture, widest first."""
    w, h = pic.w * 8, pic.h * 8
    covers = layers(w, h, items, [g for g, _ in coats])
    for y in range(h):
        for x in range(w):
            if covers[0][x, y] < 8:
                continue
            c = pic.pal[pic.px[y][x]]
            for cover, (_, rgb) in zip(covers, coats):
                a = cover[x, y] / 255
                c = tuple(u + (v - u) * a for u, v in zip(c, rgb))
            pic.px[y][x] = pic.nearest(c)


def _box(text, x, base, name, size, anchor, room):
    """Shrink the text until it fits in `room` px."""
    while ImageFont.truetype(find_font(name), round(size * SCALE)).getlength(text) > room * SCALE:
        size -= 0.5
        if size < 8:
            raise RuntimeError(f"background label {text!r} does not fit in {room} px")
    return text, x, base, name, size, anchor


WHITE = (255, 255, 255)
BOLD, NARROW = "arialbd.ttf", "arialnb.ttf"

# ── profile page ───────────────────────────────────────────────────────
# 苗字, 名前, あだな; ヶ月目, 日, ( ); 所持金, 円. The game prints the amount into its gap.
# The date labels are only erased: Hook 10 shows "1st month  Fri 1st" as three sprites.
FIELDS = (("Last name", 0), ("First name", 24), ("Nickname", 48))   # y of each pill
PILL_X, PILL_Y = (84, 122), (16, 33)    # the lettering's part of the first pill
MONEY = (_box("Money", 102, 134, BOLD, 12, "ls", 44), _box("yen", 219.5, 153, NARROW, 10.5, "ms", 14))
LABEL_BOXES = ((90, 90, 139, 114), (170, 90, 229, 114), (96, 116, 148, 139), (208, 136, 229, 161))
TEAL, PINK, BLUE, ORANGE = (0, 106, 98), (180, 49, 90), (82, 90, 197), (255, 148, 90)


def draw_profile(dec):
    pic = Picture(dec, 3)
    for _, dy in FIELDS:
        for y in range(PILL_Y[0] + dy, PILL_Y[1] + dy):
            band = pic.px[y][PILL_X[0] - 1]             # each row of the pill is one colour
            right = PILL_X[1] + 3 * (y - dy > 16)       # below the round corner
            for x in range(PILL_X[0], right):
                pic.px[y][x] = band
    for x0, y0, x1, y1 in LABEL_BOXES:                  # the diamonds repeat every 64 px
        for y in range(y0, y1):
            for x in range(x0, x1):
                pic.px[y][x] = pic.px[y][8 + (x - 8) % 64]
    _paint(pic, [_box(t, 103, 28 + dy, NARROW, 12, "ms", 41) for t, dy in FIELDS],
           ((1.8, WHITE), (0, TEAL)))
    _paint(pic, MONEY, ((3, ORANGE), (2, WHITE), (0.15, BLUE)))
    return pic.encode()


# The date as sprites in st3.R00 chunk 2, worded and sized like the top-screen date box.
# Weekdays: tiles 0-111 (月火水木金土日, 4x4 tiles each). Appended: three 64x32 months, then
# "1st" .. "31st" as 32x16. Every piece starts at column 3 (its outline at 0) and stands on
# a baseline 4 px above the sprite's bottom edge, so Hook 10 only has to set x.
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
DATE_SIZE, DATE_SUP = 12, 8             # px: text, raised ordinal
DATE_MAGIC = b"PROFDATE"
DATE_CX = 256 + 168                     # middle of the Nickname field; the page lies at x 256
DATE_GAPS = (8, 6)                      # px of ink to ink: month to weekday, weekday to day
SHEET_TILES, OBJ_FREE_END = 1562, 1970  # the sheet's own tiles; the names follow at 1970
DAY_INK = (15, 14, 12, 7, 5, 3, 1)      # white halo .. pink letter
DAY_HALO = (6, 8, 10, 11, 13, 15)       # orange outline .. white halo


def ordinal(n):
    return "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


def _date_piece(w, h, parts):
    """(tiles, ink width) of (text, size, px raised, gap after) parts in a w x h sprite."""
    items, x = [], 3.0
    for text, size, up, gap in parts:
        items.append((text, x, h - 4 - up, BOLD, size, "ls"))
        x += ImageFont.truetype(find_font(BOLD), size * SCALE).getlength(text) / SCALE + gap
    edge, halo, ink = layers(w, h, items, (3, 2, 0.15))
    cols = [c for c in range(w) if any(ink[c, y] > 60 for y in range(h))]
    if cols[-1] + 3 >= w:
        raise RuntimeError(f"profile date: {parts[0][0]} .. does not fit {w} px")
    out = bytearray(w * h // 2)
    for y in range(h):
        for x in range(w):
            if ink[x, y] > 18:
                v = DAY_INK[round(ink[x, y] / 255 * 6)]
            elif halo[x, y] > 25:
                v = DAY_HALO[round(halo[x, y] / 255 * 5)]
            else:
                v = 6 if edge[x, y] > 110 else 0
            out[(y // 8 * (w // 8) + x // 8) * 32 + y % 8 * 4 + x % 8 // 2] |= v << 4 * (x & 1)
    return bytes(out), cols[-1] - 3 + 1


def draw_date_sprites(dec):
    """Return the sheet with the date pieces, and Hook 10's data block."""
    if len(dec) != 8 + SHEET_TILES * 32:
        raise RuntimeError("st3.R00 chunk 2 is not the original size")
    up = 3
    week = [_date_piece(32, 32, [(d, DATE_SIZE, 0, 0)]) for d in DAYS]
    months = [_date_piece(64, 32, [(str(m), DATE_SIZE, 0, 0.5), (ordinal(m), DATE_SUP, up, 4),
                                   ("month", DATE_SIZE, 0, 0)]) for m in (1, 2, 3)]
    days = [_date_piece(32, 16, [(str(d), DATE_SIZE, 0, 0.5), (ordinal(d), DATE_SUP, up, 0)])
            for d in range(1, 32)]
    out = bytearray(dec)
    out[8:8 + 112 * 32] = b"".join(t for t, _ in week)
    out += b"".join(t for t, _ in months + days)
    tiles = (len(out) - 8) // 32
    if tiles > OBJ_FREE_END:
        raise RuntimeError(f"st3.R00 chunk 2 needs {tiles} tiles, {OBJ_FREE_END} are free")
    struct.pack_into("<I", out, 4, tiles * 32)
    data = bytearray(64)
    struct.pack_into("<8s3H2B", data, 0, DATE_MAGIC, SHEET_TILES, SHEET_TILES + 96, DATE_CX, *DATE_GAPS)
    data[16:19] = bytes(w for _, w in months)
    data[20:27] = bytes(w for _, w in week)
    data[29:60] = bytes(w for _, w in days)
    return bytes(out), bytes(data)


# ── title screen ───────────────────────────────────────────────────────
TAG_BOX = (40, 107, 216, 144)           # ライブスタッフ大募集！ / ＊初心者歓迎＊
# the wording is the name the game is known by in English
TAGLINE = (_box("Live Staff Mass Recruiting!", 127, 123, "verdanaz.ttf", 15, "ms", 196),
           _box("* Beginners Welcome *", 127, 139, "verdanaz.ttf", 12, "ms", 150))
ROSE, GREY = (213, 106, 139), (213, 213, 213)


def draw_tagline(dec):
    pic = Picture(dec, 1)
    redraw_tagline(pic)
    return pic.encode()


def redraw_tagline(pic, down=0):
    """`pic`: the title picture; `down`: how much lower its lettering stands than on the title."""
    x0, y0, x1, y1 = TAG_BOX
    y0, y1 = y0 + down, y1 + down
    rose = [(x, y) for y in range(y0, y1) for x in range(x0, x1)
            if pic.pal[pic.px[y][x]][0] - pic.pal[pic.px[y][x]][1] > 12]
    hole = {(x + i, y + j) for x, y in rose for i in range(-5, 6) for j in range(-5, 6)}
    tones = {True: pic.nearest(GREY), False: pic.nearest(WHITE)}
    fill = {}
    for x, y in hole:                   # carry the grey shapes on from around the lettering
        grey = total = 0
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            for d in range(1, 40):
                q = x + dx * d, y + dy * d
                if not (0 <= q[0] < pic.w * 8 and 0 <= q[1] < pic.h * 8):
                    break
                if q not in hole:
                    grey += (pic.pal[pic.px[q[1]][q[0]]][1] < 234) / d ** 2
                    total += 1 / d ** 2
                    break
        fill[x, y] = tones[grey * 2 > total]
    for (x, y), v in fill.items():
        pic.px[y][x] = v
    for _ in range(8):                  # smooth the seams between the directions
        new = {(x, y): tones[sum(pic.pal[pic.px[y + j][x + i]][1] < 234
                                 for i in (-1, 0, 1) for j in (-1, 0, 1)) > 4] for x, y in hole}
        for (x, y), v in new.items():
            pic.px[y][x] = v
    lines = [(text, x, base + down, *rest) for text, x, base, *rest in TAGLINE]
    _paint(pic, lines, ((2.2, WHITE), (0, ROSE)))


# ── Sevens placement emblem ────────────────────────────────────────────
RANKS = {11: "st", 13: "nd", 15: "rd", 17: "th"}        # mg0.R00 chunks; 位 becomes a suffix


def draw_rank(dec, suffix):
    """Redraw the second 64x64 sprite, tiles 64-127, in the metal of the first."""
    def get(x, y):
        return dec[8 + (64 + y // 8 * 8 + x // 8) * 32 + y % 8 * 4 + x % 8 // 2] >> 4 * (x & 1) & 15

    # the stem of 位 is wide enough to read the metal off, row by row
    metal = [Counter(get(x, y) for x in range(13, 17)).most_common(1)[0][0] for y in range(17, 53)]
    light = Counter(get(x, 57) for x in range(16, 48)).most_common(1)[0][0]
    outer = get(next(x for x in range(64) if get(x, 30)), 30)
    items = [(suffix, 31, 53, NARROW, 44, "ms")]        # one size, "nd" is the widest
    edge, ring, line, face = layers(64, 64, items, (6.8, 5.2, 2.2, 0.8))
    out = bytearray(dec)
    out[8 + 64 * 32:8 + 128 * 32] = bytes(64 * 32)
    rows = [y for y in range(64) if any(face[x, y] > 127 for x in range(64))]
    top, bottom = rows[0], rows[-1]
    for y in range(64):
        tone = metal[min(35, max(0, round((y - top) / (bottom - top) * 35)))]
        for x in range(64):
            if face[x, y] > 127:
                v = tone
            elif line[x, y] > 127:
                v = 2
            elif ring[x, y] > 127:
                v = light
            else:
                v = outer if edge[x, y] > 127 else 0
            out[8 + (64 + y // 8 * 8 + x // 8) * 32 + y % 8 * 4 + x % 8 // 2] |= v << 4 * (x & 1)
    return bytes(out)
