"""The header over the nine new-game questions.

st0.R00 chunk 4, tiles 0-191, a 128x96 sheet: ナナたちの質問に / 答えてください。 /
（残り　問）("Please answer Nana and friends' questions. (n questions left)"). The digit
is a sprite of its own that the game puts at x 74-87 of the last line; it is not moved.
"""
from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

from fonts import find_font

W, H = 128, 96
SPRITES = ((0, 0, 64, 64, 0), (64, 0, 64, 64, 64), (0, 64, 64, 32, 128), (64, 64, 64, 32, 160))
DIGIT_X = 74                            # left edge of the widest digit's outline
LINES = (("Answer Nana and", 38), ("friends' questions.", 58))     # text, baseline
LEFT = ("Remaining", 84)               # the digits stand on the same baseline
FONT = "arialbd.ttf"
INK = (15, 14, 13, 11, 9, 7, 5, 3, 2, 1)        # white halo .. purple letter
HALO = (4, 6, 8, 10, 12, 14, 15)                # blue outline .. white halo
SCALE = 8
BOLD, HALO_W, EDGE_W = 0.35, 2.3, 4     # px added around the letter for ink, halo, outline


def _font(text, room, size):
    while size > 9:
        font = ImageFont.truetype(find_font(FONT), size * SCALE)
        if font.getlength(text) <= room * SCALE:
            return font
        size -= 1
    raise RuntimeError(f"quiz header: {text!r} does not fit in {room} px")


def draw_header(dec):
    font = min((_font(t, W - 8, 15) for t, _ in LINES), key=lambda f: f.size)
    items = [(t, W / 2, base, font, "ms") for t, base in LINES]
    text, base = LEFT
    items.append((text, DIGIT_X - 6, base, _font(text, DIGIT_X - 10, font.size // SCALE), "rs"))

    def layer(grow):
        big = Image.new("L", (W * SCALE, H * SCALE), 0)
        pen = ImageDraw.Draw(big)
        for text, x, base, font, anchor in items:
            pen.text((x * SCALE, base * SCALE), text, font=font, fill=255, anchor=anchor,
                     stroke_width=round(grow * SCALE), stroke_fill=255)
        return big.resize((W, H), Image.BOX).load()

    ink, halo, edge = layer(BOLD), layer(HALO_W), layer(EDGE_W)
    out = bytearray(dec)
    out[8:8 + 192 * 32] = bytes(192 * 32)
    for x0, y0, w, h, first in SPRITES:
        for y in range(h):
            for x in range(w):
                p = x0 + x, y0 + y
                if ink[p] > 12:
                    v = INK[round(ink[p] / 255 * (len(INK) - 1))]
                elif halo[p] > 12:
                    v = HALO[round(halo[p] / 255 * (len(HALO) - 1))]
                else:
                    v = 4 if edge[p] > 127 else 0
                o = 8 + (first + y // 8 * (w // 8) + x // 8) * 32 + y % 8 * 4 + x % 8 // 2
                out[o] |= v << 4 * (x & 1)
    return bytes(out)
