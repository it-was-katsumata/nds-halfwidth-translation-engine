"""The headings of the Makeup panel (Fashion > Makeup, paged with L / R).

osyare.R00 chunk 3 holds the panels as 8bpp tiles with one map per piece; maps 1, 3, 4
and 5 start with a heading. The plaid behind the headings repeats every 64 px, so the
Japanese is covered with the same pattern from further right, and the new word is drawn
in the original style: purple letters, white outline, dark shadow. The tiles that only
the old headings used make room for the new ones; the tile count stays the same.
"""
from __future__ import annotations

import struct

from PIL import Image, ImageDraw, ImageFont

from fonts import find_font

HEADINGS = {1: "Lipstick",      # ルージュ
            3: "Blush",         # チーク
            4: "Eye Shadow",    # アイシャドウ
            5: "Mascara"}       # マスカラ
PERIOD = 64
CLEAN_MAP = 1                   # its heading ends at x = 70, so x + 64 is plain plaid
X0, X1, Y0, Y1 = 11, 102, 8, 27  # the old headings, with their shadow
FILL, OUTLINE, SHADOW = 0x12, 0x7F, 0x04


def _entries(dec, word):
    """Byte offsets (start, end) of every entry of the section at `word`."""
    n = struct.unpack_from("<I", dec, word * 4)[0]
    ends = struct.unpack_from(f"<{n}I", dec, word * 4 + 4)
    return [((word + a) * 4, (word + b) * 4) for a, b in zip((n + 1, *ends[:-1]), ends)]


def _flip(tile, bits):
    rows = [tile[i:i + 8] for i in range(0, 64, 8)]
    if bits & 0x800:
        rows.reverse()
    return b"".join(r[::-1] if bits & 0x400 else r for r in rows)


def _word(text):
    """Coverage masks (letters, outline, shadow) the size of the heading strip."""
    w, h = X1 - X0, Y1 - Y0
    for size in (14, 13):
        font = ImageFont.truetype(find_font("arialbd.ttf"), size)
        if font.getlength(text) <= w - 6:
            break
    else:
        raise RuntimeError(f"makeup heading {text!r} is too wide")
    masks = []
    for dx, stroke in ((0, 0), (0, 2), (2, 2)):
        img = Image.new("L", (w, h), 0)
        # baseline on row 20: one row lower needs more tiles than the old words free
        ImageDraw.Draw(img).text((2 + dx, 12 + dx), text, font=font, fill=255, anchor="ls",
                                 stroke_width=stroke)
        masks.append(img.load())
    return masks


def draw_headings(dec):
    out = bytearray(dec)
    _, t_w, m_w = struct.unpack_from("<3I", dec)
    (p0, p1), (t0, t1) = _entries(dec, 3)[0], _entries(dec, t_w)[0]
    pal = [tuple((v >> s & 31) * 255 // 31 for s in (0, 5, 10))
           for v in struct.unpack_from(f"<{(p1 - p0) // 2}H", dec, p0)]
    tiles = [bytes(dec[o:o + 64]) for o in range(t0, t1, 64)]
    maps = []
    for a, _ in _entries(dec, m_w):
        w, h = struct.unpack_from("<2H", dec, a)
        maps.append((a + 4, w, list(struct.unpack_from(f"<{w * h}H", dec, a + 4))))

    def cell(m, cx, cy):
        e = maps[m][2][cy * maps[m][1] + cx]
        return _flip(tiles[e & 0x3FF], e)

    def pixel(m, x, y):
        return cell(m, x // 8, y // 8)[y % 8 * 8 + x % 8]

    for y in range(Y0, Y1):             # the plaid really repeats
        for x in range(72, 121):        # 72: past the word; 184: before the corner
            if pixel(CLEAN_MAP, x, y) != pixel(CLEAN_MAP, x + PERIOD, y):
                raise RuntimeError("makeup panel: the plaid does not repeat as expected")

    cells = [(cx, cy) for cy in range(Y0 // 8, (Y1 - 1) // 8 + 1)
             for cx in range(X0 // 8, (X1 - 1) // 8 + 1)]
    new = {}
    for m, text in HEADINGS.items():
        ink, line, shade = _word(text)
        cv = {c: bytearray(cell(m, *c)) for c in cells}
        for y in range(Y0, Y1):
            for x in range(X0, X1):
                v = pixel(CLEAN_MAP, x + PERIOD, y)
                c = pal[v]
                for mask, i in ((shade, SHADOW), (line, OUTLINE), (ink, FILL)):
                    k = mask[x - X0, y - Y0] / 255
                    if k:
                        c = tuple(a + (b - a) * k for a, b in zip(c, pal[i]))
                        v = None
                if v is None:           # index 0 is transparent
                    v = min(range(1, len(pal)), key=lambda i: sum(
                        (a - b) ** 2 for a, b in zip(pal[i], c)))
                cv[x // 8, y // 8][y % 8 * 8 + x % 8] = v
        for c in cells:
            new[m, c] = bytes(cv[c])

    kept = set()
    for m, (_, w, ents) in enumerate(maps):
        for k, e in enumerate(ents):
            if (m, (k % w, k // w)) not in new:
                kept.add(e & 0x3FF)
    free = [i for i in range(1, len(tiles)) if i not in kept]
    known = {}
    for i in sorted(kept):
        for bits in (0xC00, 0x800, 0x400, 0):
            known[_flip(tiles[i], bits)] = i | bits
    for (m, (cx, cy)), t in new.items():
        if t not in known:
            if not free:
                raise RuntimeError("makeup panel: no free tile left")
            i = free.pop(0)
            out[t0 + i * 64:t0 + i * 64 + 64] = t
            for bits in (0xC00, 0x800, 0x400, 0):
                known.setdefault(_flip(t, bits), i | bits)
            known[t] = i
        at, w, ents = maps[m]
        struct.pack_into("<H", out, at + 2 * (cy * w + cx), known[t])
    return bytes(out)
