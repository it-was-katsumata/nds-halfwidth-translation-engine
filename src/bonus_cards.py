"""The eight gold bonus cards of the minigame results (mg_rslt.R00 chunks 29-36).

Each card is 128x64 (two 64x64 sprites side by side, tiles row-major per sprite) and
says what a bonus does, in two lines ("3回分の回答がわかるよ！"). All eight share one
background: a diagonal gold gradient inside an orange rim. The lettering is the only
part that uses the dark oranges 1 and 3.

The generic 128-tile pass pasted the arrival banner's oval under the English, so these
cards are drawn here instead, from the original art:
1. the background is the per-pixel majority of the eight cards, leaving out the pixels
   near any card's lettering (at least three cards must be clean there);
2. the block every card letters over is filled smoothly from its edges (harmonic fill of
   the position on the gold ramp), then put back on the palette with an ordered dither,
   which is how the original draws its gradient;
3. the English is drawn in two lines with the card's own colours: outline 1, inner ring
   3, cream fill.
"""
from __future__ import annotations

from collections import Counter

from PIL import Image, ImageDraw, ImageFont

from fonts import find_font

W, H = 128, 64
INK = (1, 3)                    # used by the lettering only
RAMP = (15, 14, 13, 12, 10, 9, 7, 6, 4)    # the gradient, light to dark
LINE_Y = (22, 42)               # centres of the two Japanese lines
MAX_W = 112
SIZES = (15, 14, 13, 12)


def to_canvas(tiles: bytes) -> list[list[int]]:
    px = [[0] * W for _ in range(H)]
    for s in range(2):
        for t in range(64):
            tx, ty, ti = s * 64 + t % 8 * 8, t // 8 * 8, s * 64 + t
            for y in range(8):
                for x in range(8):
                    px[ty + y][tx + x] = tiles[ti * 32 + y * 4 + x // 2] >> 4 * (x & 1) & 15
    return px


def to_tiles(px: list[list[int]]) -> bytes:
    out = bytearray(128 * 32)
    for s in range(2):
        for t in range(64):
            tx, ty, ti = s * 64 + t % 8 * 8, t // 8 * 8, s * 64 + t
            for y in range(8):
                for x in range(0, 8, 2):
                    out[ti * 32 + y * 4 + x // 2] = px[ty + y][tx + x] | px[ty + y][tx + x + 1] << 4
    return bytes(out)


def _near_ink(px, r=3):
    m = [[False] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            if px[y][x] in INK:
                for yy in range(max(0, y - r), min(H, y + r + 1)):
                    for xx in range(max(0, x - r), min(W, x + r + 1)):
                        m[yy][xx] = True
    return m


def background(cards: list[list[list[int]]]) -> list[list[int]]:
    """The shared card background with the lettering removed."""
    masks = [_near_ink(c) for c in cards]
    bg = [[None] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            vals = [c[y][x] for c, m in zip(cards, masks) if not m[y][x]]
            if len(vals) >= 3:          # fewer: a lone card's halo, not background
                bg[y][x] = Counter(vals).most_common(1)[0][0]
    holes = [(x, y) for y in range(H) for x in range(W) if bg[y][x] is None]
    if not holes:
        return bg
    # harmonic fill of the ramp position: every hole pixel becomes the mean of its four
    # neighbours, iterated until it settles; known pixels off the ramp do not pull
    rank = {v: i for i, v in enumerate(RAMP)}
    val = [[rank.get(bg[y][x]) if bg[y][x] is not None else None for x in range(W)]
           for y in range(H)]
    est = {p: (len(RAMP) - 1) / 2 for p in holes}
    for _ in range(3000):
        delta = 0.0
        for x, y in holes:
            nb = []
            for xx, yy in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if 0 <= xx < W and 0 <= yy < H:
                    v = est.get((xx, yy), val[yy][xx])
                    if v is not None:
                        nb.append(v)
            if nb:
                new = sum(nb) / len(nb)
                delta = max(delta, abs(new - est[x, y]))
                est[x, y] = new
        if delta < 1e-3:
            break
    bayer = ((0.125, 0.625), (0.875, 0.375))
    for (x, y), v in est.items():
        base = int(v)
        step = 1 if v - base > bayer[y % 2][x % 2] else 0
        bg[y][x] = RAMP[min(base + step, len(RAMP) - 1)]
    return bg


def _wrap(text, font):
    words = text.split()
    best = None
    for cut in range(1, len(words)):
        a, b = " ".join(words[:cut]), " ".join(words[cut:])
        w = max(font.getlength(a), font.getlength(b))
        if best is None or w < best[0]:
            best = (w, [a, b])
    if best is None:
        return font.getlength(text), [text]
    return best


def draw_card(bg, text):
    """One card: the shared background with *text* in two lines."""
    for size in SIZES:
        font = ImageFont.truetype(find_font("arialbd.ttf"), size)
        width, lines = _wrap(text, font)
        if width + 4 <= MAX_W:
            break
    else:
        raise RuntimeError(f"bonus card {text!r} does not fit")
    px = [row[:] for row in bg]
    ys = LINE_Y if len(lines) == 2 else (32,)
    cap = font.getbbox("H", stroke_width=2)
    layers = {k: Image.new("L", (W, H), 0) for k in ("outer", "inner", "fill")}
    for line, cy in zip(lines, ys):
        tw = font.getlength(line)
        x = round(W / 2 - tw / 2)
        y = cy - (cap[3] - cap[1]) // 2 - cap[1]
        ImageDraw.Draw(layers["outer"]).text((x, y), line, font=font, fill=255,
                                             stroke_width=2, stroke_fill=255)
        ImageDraw.Draw(layers["inner"]).text((x, y), line, font=font, fill=255,
                                             stroke_width=1, stroke_fill=255)
        ImageDraw.Draw(layers["fill"]).text((x, y), line, font=font, fill=255)
    o, i, f = (layers[k].load() for k in ("outer", "inner", "fill"))
    for y in range(H):
        for x in range(W):
            if f[x, y] > 128:
                px[y][x] = 15
            elif i[x, y] > 128:
                px[y][x] = 3
            elif o[x, y] > 128:
                px[y][x] = 1
    return px


def draw_cards(orig: dict[int, bytes], texts: dict[int, str]) -> dict[int, bytes]:
    """*orig*: chunk -> decoded original ANCG (header + tiles). Returns chunk -> new ANCG."""
    cards = {ci: to_canvas(dec[8:]) for ci, dec in orig.items()}
    bg = background(list(cards.values()))
    return {ci: orig[ci][:8] + to_tiles(draw_card(bg, texts[ci])) for ci in texts}
