"""Draw the English minigame rules pages and title cards (sn_bg.R00 31-70).

Pages 31-50 are the rules, 51-70 the matching title cards: 216x160 pictures of
the minigame, dimmed, with Japanese lettering on top. The lettering covers much
of each picture, so the clean picture is rebuilt first:
  * rules pages share three backdrops (answer buttons, 3x3 grid, shelves). Each
    is put together from the parts of its pages that no text covers;
    The small pictures (dishes, tickets, notes...) are the minigames' own item
    sprites, put back where the uncovered pixels show they were;
  * title cards share one blue band, recovered as the median of all 20 cards.
Text comes from mg_guide_labels.tsv and is drawn in each picture's own palette.
"""
from __future__ import annotations

import struct

from PIL import Image, ImageDraw, ImageFont

from fonts import find_font
from section_blob import decode_blob, encode_blob

W, H = 216, 160
RULES, TITLES = range(31, 51), range(51, 71)
GUIDE_CHUNKS = range(31, 71)
MAX_TILES = 468                     # the largest original page
INSIDE = (2, 2, 24, 18)             # cells inside the gold frame
PILL, SHELF = range(32, 39), range(44, 49)
GRID = (39, 40, 41, 42, 43, 49, 50)
CELLS = [(cx, cy) for cx in (25, 79, 133) for cy in (15, 51, 87)]
PLAID_OFFSET = (57, 31)             # best fit of the 64x64 plaid on these pages
SCENES = {52: 89, 53: 85, 54: 99, 55: 105}          # card -> the shop background it shows
SCENE_BOX = (13, 12, 182, 136)                      # where and how large, inside the card
# Items on the rules pages: (sprite chunk, x, y). Found by matching every sprite of
# that minigame against the pixels the Japanese lettering leaves visible.
SHELF_ITEMS = {                     # sprites of mg4.R00; the palette is the next chunk
    44: [(11, 24, 26), (15, 103, 21), (17, 59, 67), (19, 136, 65)],
    45: [(31, 91, 21), (37, 40, 65), (35, 108, 63), (35, 165, 63)],
    46: [(65, 25, 23), (81, 78, 23), (73, 109, 67), (71, 172, 65), (67, 39, 108),
         (79, 113, 108)],           # 73 is a best guess: only a few pixels show
    47: [(83, 21, 24), (85, 77, 24), (89, 148, 24), (91, 41, 66), (93, 126, 66),
         (89, 27, 109), (99, 167, 109)],
    48: [(51, 55, 26), (47, 107, 24), (51, 31, 65), (59, 127, 64), (61, 31, 106),
         (59, 93, 107), (57, 167, 111)],    # (51, 31, 65): best guess, under a hit ring
}
GRID_ITEMS = {                      # sprites of mg3.R00
    39: [(21, 38, 17), (19, 143, 22), (7, 96, 55), (13, 144, 90)],
    40: [(23, 139, 19), (35, 30, 60), (33, 84, 95)],
    41: [(57, 31, 18), (63, 149, 18), (73, 43, 90)],
    42: [(89, 31, 19), (95, 135, 57), (103, 142, 91)],
    49: [(183, 143, 18), (185, 145, 92)],
    50: [(197, 34, 19), (213, 88, 55), (205, 142, 55), (209, 34, 91)],
}
# Timing frames on the shelves: (warm colour?, shift from page 44's, shelf 0-2)
FRAMES = {44: [(True, -11, 0)], 45: [(False, -11, 0)], 46: [(False, -11, 0), (True, -11, 2)],
          47: [(False, -11, 0), (True, -11, 2)], 48: [(False, -11, 0), (False, -11, 2)]}
# The cell with the red "selected" border on each grid page
SELECTED = {39: (79, 51), 40: (79, 87), 41: (25, 15), 42: (133, 51), 43: (25, 51),
            49: (133, 87), 50: (25, 87)}
WORDS = {(133, 51): "belief."}      # page 43; its other words are behind the rules
DIM = ((.71, -3.7), (.69, -.9), (.69, 1.5))         # how the pages darken an item, per channel
PROMPT_LEFT = {52: 10, 53: 8, 54: 5, 55: 2}         # "N questions left" in the picture


def _grow(mask, n):
    for _ in range(n):
        mask = {(x + a, y + b) for x, y in mask for a in (-1, 0, 1) for b in (-1, 0, 1)}
    return mask


def _tall_shapes(mask, height):
    """Keep only the connected shapes of `mask` that are at least `height` rows tall."""
    mask, keep = set(mask), set()
    while mask:
        shape, todo = set(), [mask.pop()]
        while todo:
            x, y = todo.pop()
            shape.add((x, y))
            for q in [(x + a, y + b) for a in (-1, 0, 1) for b in (-1, 0, 1)]:
                if q in mask:
                    mask.remove(q)
                    todo.append(q)
        rows = [y for _, y in shape]
        if max(rows) - min(rows) + 1 >= height:
            keep |= shape
    return keep


def _median(colors):
    return tuple(sorted(c)[len(c) // 2] for c in zip(*colors))


def _luma(c):
    return .299 * c[0] + .587 * c[1] + .114 * c[2]


def _heal(px, mask, avoid=None):
    """Fill `mask` from its edge inwards with the mean of its known neighbours.

    Neighbours for which avoid(x, y, color) is true are not used as a source.
    """
    mask = {(x, y) for x, y in mask if 0 <= x < W and 0 <= y < H}
    bad = set()
    if avoid:
        bad = {(x, y) for x, y in _grow(mask, 1) - mask
               if 0 <= x < W and 0 <= y < H and avoid(x, y, px[y][x])}
    while mask:
        ring = {}
        for x, y in mask:
            near = [px[y + b][x + a] for a in (-1, 0, 1) for b in (-1, 0, 1)
                    if 0 <= x + a < W and 0 <= y + b < H
                    and (x + a, y + b) not in mask and (x + a, y + b) not in bad]
            if len(near) >= 2:
                ring[x, y] = tuple(sum(c) // len(near) for c in zip(*near))
        if not ring:
            break
        for (x, y), c in ring.items():
            px[y][x] = c
        mask -= ring.keys()


def _wipe(px, box, test, grow=1, avoid=None):
    """Remove the pixels in `box` (inclusive) whose colour passes `test`."""
    x0, y0, x1, y1 = box
    hit = _grow({(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)
                 if test(px[y][x])}, grow)
    _heal(px, {(x, y) for x, y in hit if x0 <= x <= x1 and y0 <= y <= y1},
          avoid or (lambda x, y, c: test(c)))


def _image(px):
    img = Image.new("RGB", (W, H))
    img.putdata([c for row in px for c in row])
    return img


def _font(name, size):
    return ImageFont.truetype(find_font(name), size)


def _rules_ink(c):                  # white letters with a blue halo
    return c[2] > 185 and c[2] > c[0] + 45 or min(c) > 205


def _title_ink(c):                  # gold letters with a cream rim
    return c[0] > c[2] + 45 or min(c) > 185


def _label_ink(c):                  # red letters with a white rim
    return c[0] > c[1] + 60 and c[0] > c[2] + 60 or min(c) > 200


class _Guides:
    def __init__(self, decs, plaid, scenes, items):
        self.dec, self.scenes, self.items = decs, scenes, items
        self.pal, self.idx, self.src = {}, {}, {}
        for k, d in decs.items():
            pal, w, h, cv = decode_blob(d)
            if (w, h) != (W, H):
                raise RuntimeError(f"sn_bg.R00 {k} is {w}x{h}, expected {W}x{H}")
            self.pal[k], self.idx[k] = pal, cv
            self.src[k] = [[pal[v] for v in row] for row in cv]
        self.text = {k: _grow({(x, y) for y in range(13, 147) for x in range(14, 195)
                               if _rules_ink(self.src[k][y][x])}, 1) for k in RULES}
        # the title letters are tall; the miss / Hit counters behind the band are not.
        # Every title lies within x 25-183; the band's own ends (x 16-19, 188-192)
        # passed the test too, and their median from the other cards left scraps
        # there (part 3 review), so the search stops short of them.
        self.gold = {k: _grow(_tall_shapes(
            {(x, y) for y in range(21, 58) for x in range(22, 186)
             if _title_ink(self.src[k][y][x])}, 14), 3) for k in TITLES}
        self.plaid = self._plaid(plaid)
        self.base = {"pill": self._pills(), "grid": self._grid(), "shelf": self._shelf()}

    # ── clean backdrops ──
    def _plaid(self, dec):
        """The minigame plaid, dimmed as on these pages (linear fit per channel)."""
        pal, _, _, cv = decode_blob(dec)
        ox, oy = PLAID_OFFSET
        at = lambda x, y: pal[cv[(y + oy) % 64][(x + ox) % 64]]
        pts = [(at(x, y), self.src[k][y][x]) for k in (32, 34, 35) for y in range(90, 121)
               for x in (*range(16, 33), *range(176, 193)) if (x, y) not in self.text[k]]
        fit = []
        for c in range(3):
            a, b = [p[c] for p, _ in pts], [q[c] for _, q in pts]
            ma, mb = sum(a) / len(a), sum(b) / len(b)
            m = (sum((p - ma) * (q - mb) for p, q in zip(a, b))
                 / sum((p - ma) ** 2 for p in a))
            fit.append((m, mb - m * ma))
        return [[tuple(max(0, min(255, round(m * v + n)))
                       for v, (m, n) in zip(at(x, y), fit)) for x in range(W)]
                for y in range(H)]

    def _pills(self):
        """Three empty answer buttons: the third one of page 35, without its label."""
        px, src = [list(r) for r in self.plaid], self.src[35]
        for y in range(91, 115):
            row = _median([src[y][x] for x in range(120, 155)])
            for x in range(35, 173):
                c = row if 48 <= x <= 158 else src[y][x if x > 158 else 207 - x]
                for dy in (0, 34, 68):
                    px[y - dy][x] = c
        return px

    def _grid(self):
        """Nine empty cells, each the median of all cells on all grid pages."""
        px, hole, cell = [list(r) for r in self.plaid], set(), {}
        for a in range(-1, 52):
            for b in range(-1, 35):
                seen = [self.src[k][cy + b][cx + a] for k in GRID for cx, cy in CELLS
                        if (cx + a, cy + b) not in self.text[k]]
                if seen:
                    cell[a, b] = _median(seen)
        flat = _median([c for (a, b), c in cell.items() if 24 <= a <= 45 and 6 <= b <= 27])
        for cx, cy in CELLS:
            for a in range(-1, 52):
                for b in range(-1, 35):
                    c = flat if 21 <= a <= 46 and 4 <= b <= 29 else cell.get((a, b))
                    if c:
                        px[cy + b][cx + a] = c
                    else:
                        hole.add((cx + a, cy + b))
        _heal(px, hole)
        return px

    def _shelf(self):
        """Horizontal stripes: one colour per row."""
        px = [[(0, 0, 0)] * W for _ in range(H)]
        for y in range(13, 147):
            seen = [self.src[k][y][x] for k in SHELF for x in range(16, 193)
                    if (x, y) not in self.text[k]]
            m = _median(seen)
            px[y] = [_median([c for c in seen
                              if sum(abs(p - q) for p, q in zip(c, m)) < 40] or [m])] * W
        return px

    def _backdrop(self, k):
        px = [list(r) for r in self.src[k]]
        text = self.text[k]
        if k == 31:                                 # Sevens board: patch and soften
            _heal(px, text)
            q = [list(r) for r in px]
            for x, y in text:
                near = [q[j][i] for j in range(max(14, y - 4), min(146, y + 5))
                        for i in range(max(20, x - 4), min(189, x + 5))]
                if near:
                    px[y][x] = tuple(sum(c) // len(near) for c in zip(*near))
            for y in range(92, 127):                # the card row: empty fields from the right
                for x in range(20, 120):
                    sx = x + 67 if x > 52 else x + 134
                    px[y][x] = self.src[k][y][sx] if (sx, y) not in text else q[y][sx]
            for x0, x1 in ((24, 67), (79, 129), (136, 185)):        # blank the name plates
                for y in range(13, 31):
                    row = [c for c in q[y][x0:x1] if c[0] > c[1] + 35 and c[0] > c[2] + 35]
                    if len(row) > 5:
                        px[y][x0 + 2:x1 - 2] = [_median(row)] * (x1 - x0 - 4)
                for y in range(31, 38):             # the counters under the names
                    px[y][x0 + 2:x1 - 2] = px[28][x0 + 2:x1 - 2]
            return px
        fam = "pill" if k in PILL else "grid" if k in GRID else "shelf"
        base = [list(r) for r in self.base[fam]]
        if fam == "grid":
            self._select(base, *SELECTED[k])
        low = {"pill": 122, "grid": 123, "shelf": 103}[fam]
        for y in range(13, 147):
            for x in range(14, 195):
                if y >= low:
                    if k in (42, 43, 49, 50):       # text ran over the timer: use page 40's
                        px[y][x] = self.src[40][y][x]
                        continue
                    if fam != "shelf":
                        continue
                    if k in (44, 45) and (x, y) not in text:
                        continue
                if x in (14, 193, 194) and (x, y) not in text:
                    continue                        # edge of the frame
                px[y][x] = base[y][x]
        if fam == "grid":
            px = self._put_items(px, "mg3", GRID_ITEMS.get(k, ()))
        elif fam == "shelf":
            px = self._put_items(px, "mg4", SHELF_ITEMS[k])
            for warm, dx, shelf in FRAMES[k]:
                for y in range(103, 142):
                    for x in range(36, 79):
                        c, b = self.src[44][y][x], self.base["shelf"][y][x]
                        if ((x, y) not in self.text[44]
                                and sum(abs(p - q) for p, q in zip(c, b)) > 30):
                            px[y + 42 * (shelf - 2)][x + dx] = c[::-1] if warm else c
        return px

    @staticmethod
    def _select(px, cx, cy):
        """Turn a cell's blue border red."""
        for b in range(-1, 35):
            for a in range(-1, 52):
                if 3 <= a <= 47 and 3 <= b <= 30:
                    continue
                r, g, bl = px[cy + b][cx + a]
                if bl > r + 12:
                    px[cy + b][cx + a] = (min(255, bl + 20), g * 2 // 3, r * 2 // 3)

    def _put_items(self, px, name, places):
        img = _image(px)
        for k, x, y in places:
            tiles, pal = self.items[name, k]
            col = [tuple((v >> s & 31) * 255 // 31 for s in (0, 5, 10))
                   for v in struct.unpack_from("<16H", pal, 8)]
            art = Image.new("RGBA", (64, 64))
            q = art.load()
            for i in range(64 * 64):
                v = tiles[8 + i // 2] >> 4 * (i & 1) & 15
                if v:
                    t, r = divmod(i, 64)
                    q[t % 8 * 8 + r % 8, t // 8 * 8 + r // 8] = (*(
                        max(0, min(255, round(m * c + n)))
                        for c, (m, n) in zip(col[v], DIM)), 255)
            art = art.crop(art.getbbox())
            size = [max(1, round(v * 182 / 256)) for v in art.size]
            art = art.convert("RGBa").resize(size, Image.BILINEAR).convert("RGBA")
            art = art.crop((0, 0, min(size[0], 193 - x), size[1]))      # ends at the frame
            img.paste(art, (x, y), art)
        data = list(img.getdata())
        return [data[y * W:(y + 1) * W] for y in range(H)]

    def _scene(self, k, px, region):
        """Restore `region` of a title card from the full-size background it shows.

        The card's dimming is a linear change per channel, fitted on the region
        itself; the worst half of the samples (old lettering) is dropped each round.
        """
        pal, w, h, cv = decode_blob(self.scenes[SCENES[k]])
        bg = Image.new("RGB", (w, h))
        bg.putdata([pal[v] for row in cv for v in row])
        ox, oy, sw, sh = SCENE_BOX
        q = bg.resize((sw, sh), Image.BILINEAR).load()
        pts = [(q[x - ox, y - oy], self.src[k][y][x]) for x, y in region]
        use = pts
        for _ in range(5):
            fit = []
            for c in range(3):
                a, b = [p[c] for p, _ in use], [t[c] for _, t in use]
                ma, mb = sum(a) / len(a), sum(b) / len(b)
                m = (sum((u - ma) * (v - mb) for u, v in zip(a, b))
                     / (sum((u - ma) ** 2 for u in a) or 1))
                fit.append((m, mb - m * ma))
            use = sorted(pts, key=lambda p: sum(
                (m * u + n - v) ** 2 for u, v, (m, n) in zip(p[0], p[1], fit)))[:len(pts) // 2]
        for x, y in region:
            px[y][x] = tuple(max(0, min(255, round(m * u + n)))
                             for u, (m, n) in zip(q[x - ox, y - oy], fit))

    # ── drawing ──
    def _finish(self, k, img):
        """Back to the page's palette (index 0 is transparent: never ink)."""
        pal, cache, q = self.pal[k], {}, img.load()
        cv = [bytearray(r) for r in self.idx[k]]
        for y in range(H):
            for x in range(W):
                c = q[x, y]
                if c == self.src[k][y][x]:
                    continue
                if c not in cache:
                    cache[c] = min(range(1, len(pal)), key=lambda i: sum(
                        (a - b) ** 2 for a, b in zip(pal[i], c)))
                cv[y][x] = cache[c]
        return encode_blob(self.dec[k], cv, MAX_TILES, merge=INSIDE)

    def rules(self, k, row):
        img = _image(self._backdrop(k))
        d = ImageDraw.Draw(img)
        if k == 31:                                 # the board's Pass / OK buttons
            for x0, x1, t, size in ((41, 63, "Pass", 9), (126, 152, "OK", 10)):
                for y in range(127, 142):
                    d.line((x0, y, x1, y),
                           fill=_median([img.getpixel((x, y)) for x in range(112, 124)]))
                d.text(((x0 + x1) // 2, 138), t, font=_font("arialbd.ttf", size),
                       anchor="ms", fill=(24, 56, 8))
        if k == 43:
            for (cx, cy), t in WORDS.items():
                d.text((cx + 25, cy + 17), t, font=_font("arialbd.ttf", 10), anchor="mm",
                       fill=(16, 16, 16))
        halo = min(self.pal[k][1:], key=lambda c: sum(
            (a - b) ** 2 for a, b in zip(c, (88, 112, 248))))
        for size in (12, 11, 10):
            f, lines = _font("arialbd.ttf", size), []
            for para in row["text"].split("␤"):
                cur = ""
                for word in para.split():
                    if f.getlength(f"{cur} {word}".strip()) <= 174:
                        cur = f"{cur} {word}".strip()
                    else:
                        lines.append(cur)
                        cur = word
                lines.append(cur)
            pitch = min(16, 130 // len(lines))
            if pitch >= size + 2:
                break
        else:
            raise RuntimeError(f"minigame page {k}: text does not fit")
        for i, t in enumerate(lines):
            d.text((18, 28 + pitch * i), t, font=f, anchor="ls", fill=(255, 255, 255),
                   stroke_width=2, stroke_fill=halo)
        return self._finish(k, img)

    def title(self, k, row):
        px = [list(r) for r in self.src[k]]
        gone, left = set(self.gold[k]), set()
        prompt = k in PROMPT_LEFT
        if prompt:                                  # prompt showing through the band
            gone |= {(x, y) for x in range(16, 66) for y in range(38, 62)}
            gone |= {(x, y) for x in range(16, 113) for y in range(56, 62)}
        if k == 63:                                 # phrases showing through
            gone |= {(x, y) for x in range(22, 188) for y in range(40, 60)}
        for x, y in gone:
            seen = [self.src[j][y][x] for j in TITLES if (x, y) not in self.gold[j]
                    and not (j in PROMPT_LEFT and x < 113 and y >= 38)
                    and not (j == 63 and y >= 40)]
            if len(seen) >= 3:
                px[y][x] = _median(seen)
            else:
                left.add((x, y))
        _heal(px, left)

        low = 109 if k in (66, 67, 68) else 126     # top of the red label, when there is one
        if prompt:
            self._scene(k, px, [(x, y) for x in range(14, 113) for y in range(61, 98)])
            _wipe(px, (160, 85, 193, 102), _label_ink)
            _wipe(px, (22, 107, 141, 132), lambda c: _luma(c) < 165)
        elif row["label"]:
            _wipe(px, (141, low, 193, low + 15), _label_ink)
            # the first letter's outline reaches left, above the leader line
            _wipe(px, (134, low, 146, low + 13), _label_ink)
        if k in (56, 57, 58):
            _wipe(px, (25, 106, 160, 136), lambda c: _luma(c) < 118)
        if k in (59, 60, 61):
            _wipe(px, (58, 114, 140, 133), lambda c: _luma(c) < 120)
        if k == 63:
            for cx in (25, 79, 133):
                for cy in (75, 111):
                    _wipe(px, (cx + 3, cy + 3, cx + 46, cy + 28), lambda c: _luma(c) < 140, 2)
                    # strokes that ran up to the tile's border, judged by the tile's own grey
                    grey = _luma(_median([px[y][x] for y in range(cy + 6, cy + 26)
                                          for x in range(cx + 8, cx + 42)]))
                    for x0, x1 in ((cx + 2, cx + 6), (cx + 43, cx + 46)):
                        _wipe(px, (x0, cy + 5, x1, cy + 26), lambda c: _luma(c) < grey - 14)

        img = _image(px)
        d = ImageDraw.Draw(img)
        red = dict(fill=(248, 0, 0), stroke_width=2, stroke_fill=(255, 255, 255))
        if prompt:
            d.text((20, 91), f"({PROMPT_LEFT[k]} left)", font=_font("arialbd.ttf", 11),
                   anchor="ls", fill=(40, 96, 176), stroke_width=1, stroke_fill=(224, 232, 240))
            d.text((192, 101), row["label"], font=_font("arialbd.ttf", 11), anchor="rs", **red)
        elif row["label"]:
            d.text((167, low + 15), row["label"], font=_font("arialbd.ttf", 12),
                   anchor="ms", **red)
        speech = row["speech"].split("␤") if row["speech"] else []
        if k == 63:
            spots = [(x, y) for y in (90, 126) for x in (50, 104, 158)]
            for t, spot in zip(speech, spots, strict=True):
                d.text(spot, t, font=_font("arialbd.ttf", 10), anchor="mm", fill=(16, 16, 16))
        elif k in (59, 60, 61):
            d.text((98, 127), speech[0], font=_font("arial.ttf", 11), anchor="ms",
                   fill=(24, 24, 24))
        else:
            for i, t in enumerate(speech):
                d.text((25 if prompt else 28, 118 + 12 * i), t, anchor="ls", fill=(24, 24, 24),
                       font=_font("arial.ttf", 10 if prompt else 11))

        # gold lettering: yellow-to-orange fill, brown outline, cream rim
        f = next((f for f in (_font("arialbd.ttf", z) for z in range(21, 8, -1))
                  if f.getlength(row["text"]) + 6 <= 162), None)
        if f is None:
            raise RuntimeError(f"mg_guide_labels.tsv: title {row['text']!r} is too long")
        masks = []
        for stroke in (3, 2, 0):
            m = Image.new("L", (W, H))
            ImageDraw.Draw(m).text((104, 39), row["text"], font=f, anchor="mm", fill=255,
                                   stroke_width=stroke)
            masks.append(m)
        _, top, _, bottom = masks[2].getbbox()
        ramp = Image.new("RGB", (W, H))
        rd = ImageDraw.Draw(ramp)
        for y in range(top, bottom):
            rd.line((0, y, W, y), fill=(255, round(232 - 104 * (y - top) / (bottom - top)), 0))
        img.paste((255, 248, 208), mask=masks[0])
        img.paste((120, 48, 0), mask=masks[1])
        img.paste(ramp, mask=masks[2])
        return self._finish(k, img)


def item_chunks():
    """(file, chunk) of every item sprite; its palette is the next chunk."""
    return sorted({("mg4", i[0]) for v in SHELF_ITEMS.values() for i in v}
                  | {("mg3", i[0]) for v in GRID_ITEMS.values() for i in v})


def render_guides(decs, plaid, scenes, items, rows):
    """Original blobs of the pages, the plaid and SCENES, the item sprites as
    {(file, chunk): (tiles, palette)}, and the TSV rows by chunk -> {chunk: new blob}."""
    g = _Guides(decs, plaid, scenes, items)
    return {k: (g.rules if k in RULES else g.title)(k, rows[k]) for k in GUIDE_CHUNKS}
