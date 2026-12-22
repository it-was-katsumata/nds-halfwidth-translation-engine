"""Pixels of 4-bit DS tiles.

A tile is 8x8 pixels, 32 bytes, two pixels a byte with the left one in the low
half. A sprite is w x h tiles, stored row by row; a button is usually several
sprites side by side, each with its own run of tiles.
"""
from __future__ import annotations


def get_tile(tiles, t: int, px, x0: int, y0: int) -> None:
    """Copy tile *t* into the rows *px*, its top left corner at (x0, y0)."""
    for y in range(8):
        row = px[y0 + y]
        for x in range(0, 8, 2):
            b = tiles[t * 32 + y * 4 + x // 2]
            row[x0 + x] = b & 15
            row[x0 + x + 1] = b >> 4


def put_tile(tiles, t: int, px, x0: int, y0: int) -> None:
    """The way back: write the 8x8 pixels at (x0, y0) of *px* to tile *t*."""
    for y in range(8):
        row = px[y0 + y]
        for x in range(0, 8, 2):
            tiles[t * 32 + y * 4 + x // 2] = row[x0 + x] & 15 | (row[x0 + x + 1] & 15) << 4


class Canvas:
    """A sprite group as one picture; parts are (first tile, w, h in tiles, x, y)."""

    def __init__(self, tiles, parts):
        self.tiles, self.parts = tiles, parts
        self.w = max(x + w * 8 for _, w, _, x, _ in parts)
        self.h = max(y + h * 8 for _, _, h, _, y in parts)
        self.px = [[0] * self.w for _ in range(self.h)]
        for t, x, y in self._tiles():
            get_tile(tiles, t, self.px, x, y)

    def _tiles(self):
        for first, w, h, x0, y0 in self.parts:
            for k in range(w * h):
                yield first + k, x0 + k % w * 8, y0 + k // w * 8

    def save(self):
        for t, x, y in self._tiles():
            put_tile(self.tiles, t, self.px, x, y)
