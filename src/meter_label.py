"""The label of the completion meter in the Hair & Makeup minigame (完成度, "completion").

mg4.R00 chunk 2: the meter's left 64x32 sprite starts at tile 898. The characters sit on
two-tone stripes, so each row is wiped to its own tone before the word is drawn.
"""
from __future__ import annotations

from collections import Counter

from PIL import Image, ImageDraw, ImageFont

from fonts import find_font

FIRST = 898
BOX = (20, 8, 57, 23)                   # x0, y0, x1, y1 of the characters
TONES = (12, 14)
INK = [None, 9, 7, 5, 4, 2]             # soft edge .. dark green


def draw_label(dec, text="Finish"):
    out = bytearray(dec)
    x0, y0, x1, y1 = BOX

    def at(x, y):
        return 8 + (FIRST + y // 8 * 8 + x // 8) * 32 + y % 8 * 4 + x % 8 // 2, 4 * (x & 1)

    for name, size in (("arialbd.ttf", 11), ("arialnb.ttf", 12), ("arialnb.ttf", 11)):
        font = ImageFont.truetype(find_font(name), size)
        if font.getlength(text) <= x1 - x0 - 1:
            break
    else:
        raise RuntimeError(f"meter label {text!r} is too wide")
    img = Image.new("L", (64, 32), 0)
    ImageDraw.Draw(img).text(((x0 + x1) / 2, 19), text, font=font, fill=255, anchor="ms")
    ink = img.load()
    for y in range(y0, y1):
        row = Counter(dec[at(x, y)[0]] >> at(x, y)[1] & 15 for x in range(x0, x1))
        tone = max(TONES, key=lambda v: row[v])
        # the first and last row only just touch the characters; the curve of the cap and
        # the glow of the first heart reach into their corners
        trim = y in (y0, y1 - 1)
        for x in range(x0 + 2 * trim, x1 - trim):
            o, s = at(x, y)
            v = INK[round(ink[x, y] / 255 * 5)] or tone
            out[o] = out[o] & ~(15 << s) & 255 | v << s
    return bytes(out)
