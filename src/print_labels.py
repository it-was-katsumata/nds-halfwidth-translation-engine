"""Lettering inside pictures: the Album's magazine pages and posters, and 第N問.

sn_bg.R00 10-21 are the magazine pages and posters the Album shows. Their headlines and
the 会場入口 sign are redrawn; the body text is too small to be letters and stays.
Flash_data.R00 71 is the title logo as the opening animation (script 94) shows it.
sn_bg.R00 56-58 (three minigame title cards) and mg1.R00 6-15 carry 第N問, "Question N".
"""
from __future__ import annotations

import struct

from PIL import Image, ImageDraw, ImageFont

from bg_labels import Picture, redraw_tagline
from fonts import find_font
from leftover_labels import coverage, fit
from section_blob import decode_blob, encode_blob
from tile_canvas import Canvas

SCALE = 8
PICTURE_MAX_TILES = 768                 # the largest full-screen picture in sn_bg.R00
CREAM, INK = (255, 247, 238), (41, 49, 41)
QUESTION_CHUNKS = {6 + n: n + 1 for n in range(10)}         # mg1.R00
CARD_QUESTIONS = {56: 1, 57: 5, 58: 10}                     # sn_bg.R00

# picture -> [(outline of the old lettering, [(text, centre x, y, angle, room, sizes)],
#              letter colour, rim colour, rim width
#              [, which pixels are old lettering[, which pixels the fill may come from]])]
# The last, optional test limits the repainted area to the old lettering inside the
# outline (and a pixel round it), so the picture under it is kept: the sign's dark
# lower edge, Naoki's hair, the photo behind a headline (part 3 review: smears).


def _lum(c):
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


def _dark(c):
    return _lum(c) < 200


def _bluish(c):
    return c[2] > c[0] + 20


def _ink_or_rim(c):
    return _lum(c) < 70 or _lum(c) > 215


def _sky(c):
    """Picture 15's light-blue page: the only colour its headline area is refilled
    from, so the yellow and brown of Naoki's hair never smear into it."""
    return c[2] > c[0] + 20 and _lum(c) > 120


SIGN = ([(162, 131), (205, 122), (207, 138), (165, 147)],
        [("Entrance", 185, 134.5, 13, 42, (13, 12, 11))], (66, 66, 66), None, 0, _dark)
PICTURES = {k: [SIGN] for k in range(16, 22)}
PICTURES[11] = [
    ([(3, 107), (45, 107), (118, 98), (180, 98), (206, 111), (254, 111), (254, 133), (180, 138),
      (119, 138), (117, 125), (40, 132), (3, 132)],
     [("\u201cI want to at least remember", 88, 115, 4, 168, (19, 18, 17, 16, 15)),
      ("the fans at the stage door.\u201d", 166, 126, 4, 168, (19, 18, 17, 16, 15))],
     CREAM, (66, 74, 66), 1.6),
    ([(45, 19), (59, 19), (67, 85), (53, 85)],
     [("Huge with teens!", 56, 52, -84, 66, (13, 12, 11, 10))], INK, CREAM, 1.5)]
PICTURES[14] = [
    ([(51, 57), (62, 55), (86, 116), (75, 122)],
     [("At their peak!", 68, 89, -68, 66, (14, 13, 12, 11))], INK, CREAM, 1.5),
    ([(222, 7), (251, 7), (251, 183), (221, 183)],      # y 0-6 is the black bar
     [("It's all about hooking", 243, 92, -90, 178, (19, 18, 17, 16)),
      ("the listener!", 229, 92, -90, 178, (19, 18, 17, 16))], INK, CREAM, 1.8, _ink_or_rim)]
PICTURES[15] = [
    ([(4, 10), (107, 10), (107, 16), (88, 16), (60, 17), (45, 24), (4, 24)],
     [("Hook them with the full album,", 64, 11.5, 0, 120, (11, 10, 9)),
      ("or it ends here.", 24, 20.5, 0, 42, (10, 9, 8, 7))], (16, 49, 115), None, 0, _bluish, _sky)]

# ボーカルのナナには、まばゆいほどの華と、人を酔わせる毒がある (script 0x02077328), in the words of the
# Proofreading cards
PICTURES[10] = [
    ([(134, 120), (190, 120), (190, 136), (222, 136), (222, 147), (134, 147)],
     [("A dazzling charm and an", 172, 130, 0, 122, (13, 12, 11)),
      ("alluring touch of poison.", 172, 141, 0, 122, (13, 12, 11))], (255, 255, 255), (66, 66, 74), 1.4)]
CARD_MAX_TILES = 468                    # as for the other minigame pages (mg_guides.py)
# the whole old 第N問 badge, top included (part 3 review: its top showed above the text)
CARD_ITEMS = {k: [([(64, 57), (143, 57), (143, 78), (64, 78)],
                   [(f"Question {n}", 103, 68, 0, 66, (14, 13, 12))],
                   (148, 213, 246), (33, 99, 181), 1.5)] for k, n in CARD_QUESTIONS.items()}


def _fill_from_edges(img, hole, w, h, source=None):
    """Colour for every hole pixel, blended from the nearest picture pixel each way
    (only from pixels *source* accepts, when given)."""
    out = {}
    for x0, y0 in hole:
        near = []
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            x, y, d = x0 + dx, y0 + dy, 1
            while 0 <= x < w and 0 <= y < h:
                if (x, y) not in hole and (source is None or source(img[y][x])):
                    near.append((1 / (d * (dx * dx + dy * dy) ** .5) ** 2, img[y][x]))
                    break
                x, y, d = x + dx, y + dy, d + 1
        if not near:                    # nothing allowed in any direction: keep it
            out[x0, y0] = img[y0][x0]
            continue
        total = sum(k for k, _ in near)
        out[x0, y0] = tuple(sum(k * c[i] for k, c in near) / total for i in range(3))
    return out


def _mask(size, lines, grow):
    big = Image.new("L", (size[0] * SCALE, size[1] * SCALE), 0)
    for text, cx, cy, angle, room, sizes in lines:
        name, pt = fit(text, room, [("arialnb.ttf", s) for s in sizes])
        font = ImageFont.truetype(find_font(name), pt * SCALE)
        n = (room + 12) * SCALE                 # square, so a turned line is never clipped
        one = Image.new("L", (n, n), 0)
        ImageDraw.Draw(one).text((n / 2, n / 2), text, font=font, fill=255, anchor="mm",
                                 stroke_width=round(grow * SCALE), stroke_fill=255)
        one = one.rotate(angle, resample=Image.BILINEAR)
        big.paste(255, (round(cx * SCALE - n / 2), round(cy * SCALE - n / 2)), mask=one)
    return big.resize(size, Image.BOX).load()


def redraw(dec, items, max_tiles=PICTURE_MAX_TILES, strength=1.0):
    pal, w, h, cv = decode_blob(dec)
    img = [[pal[v] for v in row] for row in cv]
    new = [bytearray(r) for r in cv]
    for outline, lines, colour, rim, rim_w, *test in items:
        area = Image.new("L", (w, h), 0)
        ImageDraw.Draw(area).polygon(outline, fill=255)
        area = area.load()
        hole = {(x, y) for y in range(h) for x in range(w) if area[x, y]}
        source = test[1] if len(test) > 1 else None
        if test:
            old = {(x, y) for x, y in hole if test[0](img[y][x])}
            # the 1-px grow covers the lettering's soft edge; with a *source*, it only
            # grows into pixels the fill could also come from (not into the hair)
            hole = {(x + dx, y + dy) for x, y in old for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                    if (x + dx, y + dy) in hole
                    and (source is None or (x + dx, y + dy) in old
                         or source(img[y + dy][x + dx]))}
        under = _fill_from_edges(img, hole, w, h, source)
        ink = _mask((w, h), lines, 0)
        edge = _mask((w, h), lines, rim_w) if rim else None
        for y in range(h):
            for x in range(w):
                e = edge[x, y] / 255 if rim else 0
                i = ink[x, y] / 255 * strength
                if (x, y) not in hole and not e and not i:
                    continue
                c = under.get((x, y), img[y][x])
                if rim:
                    c = [a + (b - a) * e for a, b in zip(c, rim)]
                c = [a + (b - a) * i for a, b in zip(c, colour)]
                img[y][x] = tuple(c)
                # colour 0 is transparent on these screens: never pick it
                new[y][x] = min(range(1, len(pal)),
                                key=lambda k: sum((a - b) ** 2 for a, b in zip(pal[k], c)))
    return encode_blob(dec, new, max_tiles)


def draw_question(tiles, number):
    """mg1.R00 6-15: 96x32, blue letters with a white and a dark outline."""
    cv = Canvas(tiles, ((0, 8, 4, 0, 0), (32, 4, 4, 64, 0)))
    text = f"Question {number}"
    name, pt = fit(text, 84, [("arialbd.ttf", s) for s in (17, 16, 15, 14)])
    items = [(text, 48, 21.5, name, pt, "ms")]
    ink, rim, white, dark = (coverage((96, 32), items, g) for g in (0.2, 1.1, 2.6, 3.9))
    ramp = (4, 5, 6, 7, 8, 12)                          # blue at the top, pale at the foot
    for y in range(32):
        for x in range(96):
            if ink[x, y] > 127:
                v = ramp[min(5, max(0, (y - 9) * 6 // 13))]
            elif rim[x, y] > 127:
                v = 3
            else:
                v = 15 if white[x, y] > 127 else 1 if dark[x, y] > 127 else 0
            cv.px[y][x] = v
    cv.save()


LOGO_CHUNK, LOGO_DY = 71, 13            # Flash_data.R00; its lettering stands 13 px lower


class Texture:
    """A DS texture with 8-bit indices, with what bg_labels needs of a Picture."""

    nearest = Picture.nearest           # never index 0, which is transparent

    def __init__(self, dec):
        fmt, pal_size, size, _, _, w, h = struct.unpack_from("<2HI4H", dec)
        if fmt != 4 or size != w * h:
            raise RuntimeError("expected a DS texture with 8-bit indices")
        self.dec, self.at, self.w, self.h = dec, 20 + pal_size, w // 8, h // 8
        self.pal = [tuple((v >> s & 31) * 255 // 31 for s in (0, 5, 10))
                    for v in struct.unpack_from(f"<{pal_size // 2}H", dec, 20)]
        self.px = [list(dec[self.at + y * w:self.at + y * w + w]) for y in range(h)]

    def encode(self):
        end = self.at + self.w * self.h * 64
        return self.dec[:self.at] + b"".join(map(bytes, self.px)) + self.dec[end:]


def draw_animation_logo(dec):
    pic = Texture(dec)
    redraw_tagline(pic, LOGO_DY)
    return pic.encode()
