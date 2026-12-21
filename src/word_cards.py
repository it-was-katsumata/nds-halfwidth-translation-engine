"""The 54 word cards of the Proofreading minigame, and the Album screen's speech bubble.

Word cards: mg3.R00, one 64x64 sprite per chunk with its palette in the chunk after it.
Six passages are cut into nine cards each. The top screen shows a whole passage, so the
cards have to read as one sentence in order, and no two cards may say the same thing.

Album bubble: sn_bg.R00 chunk 30, 見たい絵を / えらんでね ("pick a picture you want to see").
"""
from __future__ import annotations

import csv
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from fonts import find_font
from section_blob import decode_blob, encode_blob

LABELS = Path(__file__).resolve().parents[1] / "translation_data" / "mg3_labels.tsv"
FIRST_CHUNK = 5                         # label n is chunk 5 + 2n, its palette chunk 6 + 2n
WORDS = [*range(51, 87), *range(105, 123)]
ROOM, BASE = 59, 36                     # px for the letters, baseline (the original's)
SCALE = 8

ALBUM_CHUNK = 30
ALBUM_BOX = (116, 50, 242, 102)
ALBUM_TEXT = (("Pick a picture", 73), ("you want to see!", 92))
ALBUM_X = 180
ALBUM_MAX_TILES = 768                  # the largest full-screen picture in sn_bg.R00


def load_words():
    with open(LABELS, encoding="utf-8") as f:
        rows = {int(r["index"]): r["english"] for r in csv.DictReader(f, delimiter="\t")}
    words = {n: rows[n] for n in WORDS}
    if len(set(words.values())) != len(words):
        raise RuntimeError("mg3_labels.tsv: two word cards say the same thing")
    return words


def _rgb(v):
    return tuple((v >> s & 31) * 255 // 31 for s in (0, 5, 10))


def _ramp(pal_dec):
    """Palette indices from the light halo to the dark letter, nearest to a straight blend."""
    pal = [_rgb(v) for v in struct.unpack_from("<16H", pal_dec, 8)]
    order = sorted(range(1, 16), key=lambda i: sum(pal[i]))
    dark, light = pal[order[0]], pal[order[-1]]
    ramp = []
    for k in range(9):
        want = [a + (b - a) * k / 8 for a, b in zip(light, dark)]
        ramp.append(min(range(1, 16), key=lambda i: sum((c - w) ** 2 for c, w in zip(pal[i], want))))
    return ramp


def draw_word(dec, pal_dec, text):
    if len(dec) != 8 + 64 * 32:
        raise RuntimeError(f"word card {text!r}: unexpected size {len(dec)}")
    for name, size in (("arialbd.ttf", 13), ("arialbd.ttf", 12), ("arialnb.ttf", 13),
                       ("arialnb.ttf", 12)):
        font = ImageFont.truetype(find_font(name), size * SCALE)
        if font.getlength(text) <= ROOM * SCALE:
            break
    else:
        raise RuntimeError(f"word card {text!r} is too wide")

    def layer(grow):
        big = Image.new("L", (64 * SCALE, 64 * SCALE), 0)
        ImageDraw.Draw(big).text((32 * SCALE, BASE * SCALE), text, font=font, fill=255,
                                 anchor="ms", stroke_width=round(grow * SCALE))
        return big.resize((64, 64), Image.BOX).load()

    ink, halo, ramp = layer(0.15), layer(2), _ramp(pal_dec)
    out = bytearray(8 + 64 * 32)
    out[:8] = dec[:8]
    for y in range(64):
        for x in range(64):
            if ink[x, y] > 15:
                v = ramp[round(ink[x, y] / 255 * 8)]
            else:
                v = ramp[0] if halo[x, y] > 100 else 0
            out[8 + (y // 8 * 8 + x // 8) * 32 + y % 8 * 4 + x % 8 // 2] |= v << 4 * (x & 1)
    return bytes(out)


def draw_album_bubble(dec):
    pal, w, h, cv = decode_blob(dec)
    x0, y0, x1, y1 = ALBUM_BOX
    img = [[pal[v] for v in row] for row in cv]
    white = {(x, y) for y in range(y0, y1) for x in range(x0, x1) if min(img[y][x]) > 200}
    hole = {(x + i, y + j) for x, y in white for i in range(-2, 3) for j in range(-2, 3)}
    # fill the holes from their surroundings: the bubble is a smooth blue gradient
    fill = {p: None for p in hole}
    for p in hole:
        near = []
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            for d in range(1, 60):
                q = p[0] + dx * d, p[1] + dy * d
                if not (0 <= q[0] < w and 0 <= q[1] < h):
                    break
                if q not in hole:
                    near.append((d, img[q[1]][q[0]]))
                    break
        total = sum(1 / d ** 2 for d, _ in near)
        fill[p] = tuple(sum(c[k] / d ** 2 for d, c in near) / total for k in range(3))

    big = Image.new("L", (w * 4, h * 4), 0)
    pen = ImageDraw.Draw(big)
    font = ImageFont.truetype(find_font("arialbd.ttf"), 14 * 4)
    for text, base in ALBUM_TEXT:
        pen.text((ALBUM_X * 4, base * 4), text, font=font, fill=255, anchor="ms", stroke_width=1)
    ink = big.resize((w, h), Image.BOX).load()
    new = [bytearray(r) for r in cv]
    for y in range(h):
        for x in range(w):
            a = ink[x, y] / 255
            if not a and (x, y) not in fill:
                continue
            under = fill.get((x, y), img[y][x])
            want = [u + (255 - u) * a for u in under]
            # colour 0 is transparent on these screens: never pick it
            new[y][x] = min(range(1, len(pal)),
                            key=lambda i: sum((c - v) ** 2 for c, v in zip(pal[i], want)))
    return encode_blob(dec, new, ALBUM_MAX_TILES)
