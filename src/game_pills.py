"""The game's own blank pill buttons, recovered from the lettered ones.

Every 96-tile button (dialogue choices, shop, locations, jobs, notebook) is a pill with centred
lettering on top, so no blank copy exists. But the lettering differs: a pixel that one button
covers is clear in others, and 577 dialogue choices leave only a small gap in the middle. The
other files have their own colour numbers and slightly different stripes, so each recovers its
own pill with the dialogue one as a guide. The short pill exists only in loc_com (15 buttons).
"""
from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

W, H = 192, 32
OUTLINE, WHITE = 3, 15                  # the lettering: white with a dark outline
AGREE = 0.8                             # share of the clear buttons that must show one colour
REACH = 2                               # px around the outline that its soft edge may touch


def _clear_votes(buttons):
    """Per pixel, the colours seen in the buttons whose lettering is not close to it."""
    votes = [[Counter() for _ in range(W)] for _ in range(H)]
    cols = np.where(np.array(buttons[0])[H // 2] != 0)[0]
    # inside the pill white is lettering; at its edge it is the rim
    inside = np.zeros((H, W), bool)
    inside[7:24, cols[0] + 22:cols[-1] - 21] = True
    for px in buttons:
        a = np.array(px)
        ink = a == OUTLINE
        near = ink.copy()
        for dy in range(-REACH, REACH + 1):
            for dx in range(-REACH, REACH + 1):
                near |= np.roll(np.roll(ink, dy, 0), dx, 1)
        near |= inside & (a == WHITE)
        for y, x in zip(*np.where(~near)):
            votes[y][x][int(a[y, x])] += 1
    return votes, int(cols[0] + cols[-1])


def blank_pill(buttons, guide=None, middle=(50, 142)):
    """32 rows of 192 colour numbers: the pill without its lettering.

    A clear pixel has one colour on nearly every button; the soft inside of a thick stroke
    does not, which tells the two apart. With hundreds of buttons that is enough, and the
    stripe is continued over the small gap left. A file with few buttons needs *guide*, a
    finished pill in its colour numbers: between the ovals (columns *middle*) a pixel must be
    within one shade of it, and it fills the gaps.
    """
    votes, ends = _clear_votes(buttons)

    def clear(x, y, share):
        seen = votes[y][x] if 0 <= x < W else None
        if not seen:
            return None
        colour, n = seen.most_common(1)[0]
        return colour if n >= share * sum(seen.values()) else None

    pill = []
    for y in range(H):
        row = []
        for x in range(W):
            if 7 <= y < 24 and middle[0] <= x < middle[1]:
                v = clear(x, y, AGREE)
                if guide and (v is None or abs(v - guide[y][x]) > 1):
                    v = guide[y][x]
            else:
                v = clear(x, y, 0)
                if v is None:
                    v = clear(ends - x, y, 0)       # the other, mirrored half
            row.append(v)
        known = [x for x, v in enumerate(row) if v is not None]
        pill.append([v if v is not None else row[min(known, key=lambda k: abs(k - x))]
                     for x, v in enumerate(row)])
    return pill


def recolour(pill, buttons):
    """*pill* in the colour numbers of another file that draws the same shape."""
    votes, _ = _clear_votes(buttons)
    table = defaultdict(Counter)
    for y in range(H):
        for x in range(W):
            if votes[y][x]:
                table[pill[y][x]][votes[y][x].most_common(1)[0][0]] += 1
    to = {a: seen.most_common(1)[0][0] for a, seen in table.items()}
    return [[to.get(v, v) for v in row] for row in pill]
