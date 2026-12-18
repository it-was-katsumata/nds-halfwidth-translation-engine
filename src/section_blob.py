"""Codec for the full-screen 8bpp pictures inside .R00 files.

Layout: u32 section count (3), u32 word offsets of the tile and the map section,
then three sections of {u32 1, u32 size in words, data}: a 128-colour palette,
8x8 tiles at 64 bytes each, and a map {u16 w, u16 h, w*h u16 entries} whose bit
10 mirrors a tile. Used by the job ad cards and the minigame pages.
"""
from __future__ import annotations

import struct


def decode_blob(dec):
    """Return (palette as RGB, width, height, rows of palette indices)."""
    count, t_w, m_w = struct.unpack_from("<3I", dec)
    if count != 3:
        raise ValueError(f"{count} sections, expected 3")
    pal = [tuple((v >> s & 31) * 255 // 31 for s in (0, 5, 10))
           for v in struct.unpack_from(f"<{(t_w * 4 - 0x14) // 2}H", dec, 0x14)]
    tiles = dec[t_w * 4 + 8:m_w * 4]
    cw, ch = struct.unpack_from("<2H", dec, m_w * 4 + 8)
    cv = [bytearray(cw * 8) for _ in range(ch * 8)]
    for k, e in enumerate(struct.unpack_from(f"<{cw * ch}H", dec, m_w * 4 + 12)):
        t = (e & 0x3FF) * 64
        for j in range(64):
            x, y = j % 8, j // 8
            cv[k // cw * 8 + (7 - y if e & 0x800 else y)][
                k % cw * 8 + (7 - x if e & 0x400 else x)] = tiles[t + j]
    return pal, cw * 8, ch * 8, cv


def _merge_closest(tiles, pal, limit, free):
    """Map the most alike tiles in `free` onto each other until at most `limit` remain."""
    sig = [[c for i in t[9::9] for c in pal[i]] for t in tiles]
    rough = sorted((sum((a - b) ** 2 for a, b in zip(sig[i], sig[j])), i, j)
                   for j in free for i in free if 0 < i < j)
    # the rough pass samples 7 pixels; rank its best pairs by their worst pixel,
    # so that a tile holding a bit of lettering never passes for a plain one
    pairs = sorted((max(sum((a - b) ** 2 for a, b in zip(pal[p], pal[q]))
                        for p, q in zip(tiles[i], tiles[j])), i, j)
                   for _, i, j in rough[:6000])
    to = list(range(len(tiles)))
    left, targets = len(tiles), set()
    for _, i, j in pairs:
        if left <= limit:
            break
        if to[i] == i and to[j] == j and j not in targets:
            to[j] = i
            targets.add(i)
            left -= 1
    keep = [i for i in range(len(tiles)) if to[i] == i]
    new = {i: n for n, i in enumerate(keep)}
    return [tiles[i] for i in keep], [new[to[i]] for i in range(len(tiles))]


def encode_blob(dec, cv, max_tiles, merge=None):
    """Encode a canvas with the palette section of `dec`.

    `max_tiles` is the largest tile count the game is known to load for this kind
    of picture. Above it: raise, or fold near-identical tiles that are only used
    inside `merge`, a box of cells (x0, y0, x1, y1), end exclusive.
    """
    t_w = struct.unpack_from("<I", dec, 4)[0]
    cw, ch = len(cv[0]) // 8, len(cv) // 8
    tiles, index, ents = [bytes(64)], {}, []        # tile 0 stays blank, as in the originals
    for k in range(cw * ch):
        x, y = k % cw * 8, k // cw * 8
        t = b"".join(bytes(cv[y + r][x:x + 8]) for r in range(8))
        if t not in index:
            flip = b"".join(t[r:r + 8][::-1] for r in range(0, 64, 8))
            index[flip] = len(tiles) | 0x400        # mirrored copies share a tile
            index[t] = len(tiles)
            tiles.append(t)
        ents.append(index[t])
    if len(tiles) > max_tiles:
        if merge is None:
            raise RuntimeError(f"picture needs {len(tiles)} tiles, max {max_tiles}")
        x0, y0, x1, y1 = merge
        inside, outside = set(), set()
        for k, e in enumerate(ents):
            here = x0 <= k % cw < x1 and y0 <= k // cw < y1
            (inside if here else outside).add(e & 0x3FF)
        tiles, new = _merge_closest(tiles, decode_blob(dec)[0], max_tiles,
                                    sorted(inside - outside))
        ents = [new[e & 0x3FF] | e & 0x400 for e in ents]
        if len(tiles) > max_tiles:
            raise RuntimeError(f"still {len(tiles)} tiles, max {max_tiles}")
    body = b"".join(tiles)
    cells = struct.pack(f"<2H{len(ents)}H", cw, ch, *ents)
    cells += bytes(-len(cells) % 4)
    m_w = t_w + 2 + len(body) // 4
    return (struct.pack("<3I", 3, t_w, m_w) + dec[12:t_w * 4]
            + struct.pack("<2I", 1, 2 + len(body) // 4) + body
            + struct.pack("<2I", 1, 2 + len(cells) // 4) + cells)
