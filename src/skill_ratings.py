"""The ten skill ratings on the status screen (System menu, and after sleeping).

st3.R00 chunk 2, tiles 1360-1539: one 72x16 label per level, as 32x16 + 32x16 + 8x16
sprites. The game picks a palette per level, so each label is redrawn with the fill and
outline indices of its own Japanese original.
"""
from __future__ import annotations

from collections import Counter

from PIL import Image, ImageDraw, ImageFont

from fonts import find_font

FIRST, STEP, WIDTH = 1360, 18, 72
EDGE = 2                        # outline
RATINGS = ["Hopeless",      # だめだめ
           "Not Great",     # いまいち
           "Iffy",          # びみょー
           "Average",       # ふつう
           "Not Bad",       # まあまあ
           "Pretty Good",   # なかなか
           "Nice!",         # やるね！
           "Amazing!",      # すごい！
           "Perfect!",      # カンペキ！
           "Unreal!"]       # スゴすぎ！
# (outline, fill) -> index between the two, for soft edges
MIDDLE = {(1, 12): 8, (2, 15): 9, (1, 11): 8, (2, 13): 9}


def _offset(first, x, y):
    """Byte offset in the chunk and nibble shift of a label's pixel."""
    part, px, w = (x // 32, x % 32, 4) if x < 64 else (2, x - 64, 1)
    t = first + part * 8 + y // 8 * w + px // 8
    return 8 + t * 32 + y % 8 * 4 + px % 8 // 2, 4 * (px & 1)


def _letters(text):
    """The words in white on black, with a gap that the outlines do not close."""
    for size in (12, 11):
        font = ImageFont.truetype(find_font("arialbd.ttf"), size)
        img = Image.new("L", (WIDTH + 40, 16), 0)
        draw, x = ImageDraw.Draw(img), 10
        for word in text.split():
            draw.text((x, 12), word, font=font, fill=255, anchor="ls")
            x += round(font.getlength(word)) + 6
        if x - 6 - 10 <= WIDTH - 2 * EDGE:
            break
    return img


def draw_ratings(dec):
    out = bytearray(dec)
    for k, text in enumerate(RATINGS):
        first = FIRST + k * STEP
        seen = Counter()
        for y in range(16):
            for x in range(WIDTH):
                o, s = _offset(first, x, y)
                seen[dec[o] >> s & 15] += 1
        edge = max((1, 2), key=lambda v: seen[v])
        fill = max((11, 12, 13, 15), key=lambda v: seen[v])
        mid = MIDDLE[edge, fill]
        ink_img = _letters(text)
        left, _, right, _ = ink_img.point(lambda v: 255 * (v > 85)).getbbox()
        if right - left > WIDTH - 2 * EDGE:
            raise RuntimeError(f"skill rating {text!r} is too wide")
        # the outline starts at the left edge of the label, like the Japanese one
        ink_img = ink_img.crop((left - EDGE, 0, left - EDGE + WIDTH, 16))
        # 2 px outline without the corners, so it stays round
        solid = ink_img.point(lambda v: 255 * (v > 85))
        halo_img = Image.new("L", solid.size, 0)
        for dy in range(-EDGE, EDGE + 1):
            for dx in range(-EDGE, EDGE + 1):
                if dx * dx + dy * dy <= 5:
                    halo_img.paste(255, (dx, dy), solid)
        big = ink_img, halo_img
        ink, halo = (img.load() for img in big)
        for y in range(16):
            for x in range(WIDTH):
                v = (fill if ink[x, y] > 170 else mid if ink[x, y] > 85 else
                     edge if halo[x, y] > 110 else 0)
                o, s = _offset(first, x, y)
                out[o] = out[o] & ~(15 << s) & 255 | v << s
    return bytes(out)
