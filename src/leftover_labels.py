"""Small Japanese labels the per-file label tables do not reach.

* item.R00 449-672: the name card of each of the 224 items, 128x32. The names are the
  shop buttons' (shop_labels.tsv, same order), so card and button always agree.
* loc_com.R00 chunk 1 and shop.R00 chunk 4: the System / Notebook pills, and Quit.
* map.R00 chunk 5: the round badge over a closed shop, 閉まっているみたい.
* item_list.R00 chunks 1 and 2: the page headers もちもの and 収集リスト.
* mg_rslt.R00 chunk 0: クリア時間 / 残り時間 on the minigame results.
"""
from __future__ import annotations

import csv
import struct
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from fonts import find_font

SHOP = Path(__file__).resolve().parents[1] / "translation_data" / "shop_labels.tsv"
ITEM_FIRST, ITEM_COUNT = 449, 224
SCALE = 8


def is_japanese(text):
    return any("\u3040" <= c <= "\u30ff" or "\u3400" <= c <= "\u9fff" for c in text)


def load_item_names(shop_chunks):
    """Item number -> English name. `shop_chunks`: the original bytes of the 224 shop
    buttons; shop_labels.tsv numbers them with repeated pictures left out."""
    with open(SHOP, encoding="utf-8") as f:
        rows = {int(r["index"]): r for r in csv.DictReader(f, delimiter="\t")}
    number = {}
    ids = [number.setdefault(c, len(number)) for c in shop_chunks]
    if len(ids) != ITEM_COUNT or sorted(rows) != list(range(len(number))):
        raise RuntimeError("shop_labels.tsv does not match the shop buttons")
    return {i: rows[n]["english"] for i, n in enumerate(ids) if is_japanese(rows[n]["japanese"])}


class Canvas:
    """A sprite group as one canvas; parts are (first tile, w, h in tiles, x, y)."""

    def __init__(self, tiles, parts):
        self.tiles, self.parts = tiles, parts
        self.w = max(x + w * 8 for _, w, _, x, _ in parts)
        self.h = max(y + h * 8 for _, _, h, _, y in parts)
        self.px = [[0] * self.w for _ in range(self.h)]
        for o, shift, x, y in self._cells():
            self.px[y][x] = tiles[o] >> shift & 15

    def _cells(self):
        for first, w, h, x0, y0 in self.parts:
            for y in range(h * 8):
                for x in range(w * 8):
                    t = first + y // 8 * w + x // 8
                    yield t * 32 + y % 8 * 4 + x % 8 // 2, 4 * (x & 1), x0 + x, y0 + y

    def save(self):
        for o, shift, x, y in self._cells():
            self.tiles[o] = self.tiles[o] & ~(15 << shift) & 255 | self.px[y][x] << shift


def coverage(size, items, grow):
    """Antialiased mask, 0-255, of (text, x, baseline, font name, size, anchor) items."""
    big = Image.new("L", (size[0] * SCALE, size[1] * SCALE), 0)
    pen = ImageDraw.Draw(big)
    for text, x, base, name, pt, anchor in items:
        pen.text((x * SCALE, base * SCALE), text, fill=255, anchor=anchor, stroke_fill=255,
                 font=ImageFont.truetype(find_font(name), pt * SCALE),
                 stroke_width=round(grow * SCALE))
    return big.resize(size, Image.BOX).load()


def fit(text, room, fonts):
    for name, pt in fonts:
        if ImageFont.truetype(find_font(name), pt * SCALE).getlength(text) <= room * SCALE:
            return name, pt
    raise RuntimeError(f"{text!r} is wider than {room} px")


def draw_item_card(dec, text):
    """Index 1 is the pink letter, 2-14 its blend into 15, the white outline."""
    if len(dec) != 8 + 64 * 32:
        raise RuntimeError(f"item card {text!r}: unexpected size {len(dec)}")
    tiles = bytearray(dec[8:])
    cv = Canvas(tiles, ((0, 8, 4, 0, 0), (32, 8, 4, 64, 0)))
    # 98 px: the frame the card sits in is narrower than the sprite
    name, pt = fit(text, 98, (("arialbd.ttf", 13), ("arialbd.ttf", 12), ("arialnb.ttf", 13),
                              ("arialnb.ttf", 12), ("arialnb.ttf", 11), ("arialnb.ttf", 10)))
    items = [(text, 64, 25, name, pt, "ms")]
    ink, halo = coverage((128, 32), items, 0), coverage((128, 32), items, 2)
    for y in range(32):
        for x in range(128):
            cv.px[y][x] = (15 - round(ink[x, y] / 255 * 14) if ink[x, y] > 12
                           else 15 if halo[x, y] > 110 else 0)
    cv.save()
    return dec[:8] + bytes(tiles)


def draw_badge(tiles):
    """map.R00 chunk 5, tiles 332-395: a "no entry" ring with the text across it."""
    cv = Canvas(tiles, ((332, 8, 8, 0, 0),))
    s, n = SCALE, 64 * SCALE
    big = Image.new("L", (n, n), 0)                     # 1 white, 2 ring, 3 inner edge
    pen = ImageDraw.Draw(big)
    c = 32 * s
    for r, v in ((26, 60), (24, 120), (16.5, 180), (15.5, 60)):
        pen.ellipse((c - r * s, c - r * s, c + r * s, c + r * s), fill=v)
    bar = Image.new("L", (n, n), 0)
    ImageDraw.Draw(bar).line((c + 13 * s, c - 13 * s, c - 13 * s, c + 13 * s), fill=255, width=7 * s)
    big.paste(120, mask=bar)
    small = big.resize((64, 64), Image.NEAREST).load()
    kind = {0: 0, 60: 15, 120: 6, 180: 1}
    items = [("Looks", 32, 29, "arialbd.ttf", 15, "ms"), ("closed", 32, 43, "arialbd.ttf", 15, "ms")]
    ink, edge, halo = (coverage((64, 64), items, g) for g in (0.1, 1.5, 2.6))
    for y in range(64):
        for x in range(64):
            if 17 <= y < 49:                            # the rows the Japanese text covered
                cv.px[y][x] = kind[small[x, y]]
            if ink[x, y] > 127:
                cv.px[y][x] = 15
            elif edge[x, y] > 127:
                cv.px[y][x] = 1
            elif halo[x, y] > 127:
                cv.px[y][x] = 10
    cv.save()


def draw_result_times(tiles):
    """mg_rslt.R00 chunk 0, tiles 176-207: two 64x16 labels, right-aligned to the digits."""
    for first, text in ((176, "Clear Time"), (192, "Time Left")):
        cv = Canvas(tiles, ((first, 4, 2, 0, 0), (first + 8, 4, 2, 32, 0)))
        rows = [Counter(v for v in row if v >= 8).most_common(1) for row in cv.px]
        known = [(y, r[0][0]) for y, r in enumerate(rows) if r]
        fill = [min(known, key=lambda k: abs(k[0] - y))[1] for y in range(16)]
        shade = Counter(v for row in cv.px for v in row if 0 < v < 5).most_common(1)[0][0]
        name, pt = fit(text, 57, (("arialbd.ttf", 12), ("arialbd.ttf", 11), ("arialnb.ttf", 12)))
        items = [(text, 60, 12, name, pt, "rs")]
        ink, halo = coverage((64, 16), items, 0.1), coverage((64, 16), items, 1.6)
        for y in range(16):
            for x in range(64):
                cv.px[y][x] = fill[y] if ink[x, y] > 110 else shade if halo[x, y] > 90 else 0
        cv.save()


HEADERS = {1: "Belongings", 2: "Collection List"}       # as on the two notebook buttons
WAVE = 64                                               # the pattern behind them repeats


def draw_list_header(dec, text):
    """item_list.R00: redraw the header in map 1 (32x3 cells, 4bpp) of a background chunk.

    The new tiles take the places of those only the old word used; the count stays.
    """
    out = bytearray(dec)
    words = struct.unpack_from("<3I", dec)

    def entries(word):
        n = struct.unpack_from("<I", dec, word * 4)[0]
        ends = struct.unpack_from(f"<{n}I", dec, word * 4 + 4)
        return [((word + a) * 4, (word + b) * 4) for a, b in zip((n + 1, *ends[:-1]), ends)]

    (p0, p1), (t0, t1) = entries(words[0])[0], entries(words[1])[0]
    pal = [tuple((v >> s & 31) * 255 // 31 for s in (0, 5, 10))
           for v in struct.unpack_from(f"<{(p1 - p0) // 2}H", dec, p0)]
    tiles = [[dec[o + i // 2] >> 4 * (i & 1) & 15 for i in range(64)] for o in range(t0, t1, 32)]
    maps = []
    for a, _ in entries(words[2]):
        w, h = struct.unpack_from("<2H", dec, a)
        maps.append((a + 4, w, h, struct.unpack_from(f"<{w * h}H", dec, a + 4)))
    at, w, h, ents = maps[1]
    if (w, h) != (32, 3) or len({e >> 12 for e in ents}) != 1:
        raise RuntimeError("item list header: unexpected map")
    bank = ents[0] >> 12
    colour = pal[bank * 16:bank * 16 + 16]

    def flip(t, e):
        return tuple(t[(7 - y if e & 0x800 else y) * 8 + (7 - x if e & 0x400 else x)]
                     for y in range(8) for x in range(8))

    cell = {(k % w, k // w): flip(tiles[e & 0x3FF], e) for k, e in enumerate(ents)}
    px = {(cx * 8 + i % 8, cy * 8 + i // 8): v for (cx, cy), t in cell.items() for i, v in enumerate(t)}
    off = [x for x in range(256 - WAVE) if any(px[x, y] != px[x + WAVE, y] for y in range(24))]
    old = [x for x in off if x >= 88]                   # where the word breaks the pattern
    x0, x1 = min(old), max(x for x in off if x < 176) + 1
    if not 88 <= x0 < x1 <= 176 or any(px[x, y] != px[x + WAVE, y]
                                       for x in range(1, 24) for y in range(24)):  # 0: a stray pixel
        raise RuntimeError("item list header: the waves do not repeat as expected")
    used = Counter(px[x, y] for x in range(x0, x1) for y in range(24))
    white = max(used, key=lambda v: sum(colour[v]))
    plain = {px[x, y] for x in range(0, 24) for y in range(20)}
    ink = max((v for v in used if v not in plain and v != white and min(colour[white]) - min(colour[v]) > 60),
              key=used.get)
    clean = {p: v if not x0 <= p[0] < x1 else px[(p[0] - x0) % WAVE + x0 - WAVE, p[1]]
             for p, v in px.items()}
    kept = {e & 0x3FF for i, m in enumerate(maps) if i != 1 for e in m[3]}

    for name, pt in (("arialbd.ttf", 14), ("arialbd.ttf", 13), ("arialnb.ttf", 15),
                     ("arialnb.ttf", 14), ("arialnb.ttf", 13), ("arialnb.ttf", 12)):
        items = [(text, 128, 15, name, pt, "ms")]
        line, letter = coverage((256, 24), items, 2), coverage((256, 24), items, 0.1)
        new = {p: ink if letter[p] > 120 else white if line[p] > 120 else v for p, v in clean.items()}
        known, fresh, cells = {}, [], []
        for i in sorted(kept):
            for e in (0xC00, 0x800, 0x400, 0):
                known[flip(tiles[i], e)] = i | e
        free = [i for i in range(1, len(tiles)) if i not in kept]
        for k in range(w * h):
            t = tuple(new[k % w * 8 + i % 8, k // w * 8 + i // 8] for i in range(64))
            if t not in known:
                if not free:
                    break
                i = free.pop(0)
                fresh.append((i, t))
                for e in (0xC00, 0x800, 0x400, 0):
                    known.setdefault(flip(t, e), i | e)
                known[t] = i
            cells.append(known[t] | bank << 12)
        if len(cells) == w * h:
            break
    else:
        raise RuntimeError(f"item list header {text!r}: not enough free tiles")
    for i, t in fresh:
        out[t0 + i * 32:t0 + i * 32 + 32] = bytes(t[j] | t[j + 1] << 4 for j in range(0, 64, 2))
    struct.pack_into(f"<{w * h}H", out, at, *cells)
    return bytes(out)
