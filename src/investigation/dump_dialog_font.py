"""Render the dialog font from RAM dump using the correct format derived
from `Translate_Script_To_TileIndices` / `FUN_02025e34` (Ghidra).

Layout (per `DAT_02026610` runtime struct):
  Group A (kana, half-width):
    base = 0x0206A276
    char_w = 6, cell_stride = 12 bytes, page_stride = 1536 bytes
    pages: 0x90 (offset 0), 0x91 (offset 1536); single-byte 0x10-0x8F aliases
           page 0x90 cells 0..127.
    format: 1 byte per row, MSB-first, top 6 bits = pixels  (12 rows tall)

  Group B (kanji, full-width):
    base = 0x0206A8F4
    char_w = 12, cell_stride = 24 bytes, page_stride = 3072 bytes
    pages: 0x92 (offset 0) .. 0x9F (offset 13).
    format: 2 bytes per row big-endian, MSB-first, top 12 bits = pixels
            (12 rows tall; the bit cursor resets each row, discarding the
            trailing 4 bits of the last byte)

Outputs:
  translation_data/dialog_font_kana.png   — group A sprite sheet (32 cols x 8 rows of 6x12 cells)
  translation_data/dialog_font_kanji.png  — group B sprite sheet (32 cols x 56 rows of 12x12 cells)
"""
from __future__ import annotations

import argparse
import zlib
import struct
from pathlib import Path

def _find_project_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "translation_data" / "glyph_search").is_dir():
            return p
    return start

ROOT = _find_project_root(Path(__file__).resolve().parents[2])
DEFAULT_MRAM = ROOT / "translation_data" / "glyph_search" / "sample_01_main_4mb.bin"
OUT_DIR = ROOT / "translation_data"

RAM_BASE = 0x02000000
BASE_A   = 0x0206A276 - RAM_BASE
BASE_B   = 0x0206A8F4 - RAM_BASE
A_PAGE_STRIDE = 1536   # 128 cells * 12
A_CELL_STRIDE = 12
A_W, A_H = 6, 12
B_PAGE_STRIDE = 3072   # 128 cells * 24
B_CELL_STRIDE = 24
B_W, B_H = 12, 12


def render_a(ram: bytes, page_idx: int, cell_idx: int) -> list[list[int]]:
    """Return 12 rows x 6 cols of 0/1 pixels (kana)."""
    addr = BASE_A + page_idx * A_PAGE_STRIDE + cell_idx * A_CELL_STRIDE
    blob = ram[addr:addr + A_CELL_STRIDE]
    rows = []
    for r in range(A_H):
        b = blob[r]
        rows.append([(b >> (7 - x)) & 1 for x in range(A_W)])
    return rows


def render_b(ram: bytes, page_idx: int, cell_idx: int) -> list[list[int]]:
    """Return 12 rows x 12 cols of 0/1 pixels (kanji)."""
    addr = BASE_B + page_idx * B_PAGE_STRIDE + cell_idx * B_CELL_STRIDE
    blob = ram[addr:addr + B_CELL_STRIDE]
    rows = []
    for r in range(B_H):
        word = (blob[r * 2] << 8) | blob[r * 2 + 1]
        rows.append([(word >> (15 - x)) & 1 for x in range(B_W)])
    return rows


def write_png_gray(path: Path, pixels: list[list[int]]) -> None:
    """8-bit grayscale PNG, no PIL."""
    h = len(pixels)
    w = len(pixels[0]) if h else 0
    rows = bytearray()
    for row in pixels:
        rows.append(0)
        rows.extend(255 if p else 0 for p in row)

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
    idat = chunk(b"IDAT", zlib.compress(bytes(rows), 9))
    iend = chunk(b"IEND", b"")
    path.write_bytes(sig + ihdr + idat + iend)


def make_sheet(get_glyph, n_pages: int, sheet_cols: int,
               cell_w: int, cell_h: int, gap: int = 1) -> list[list[int]]:
    """Tile glyphs into a sheet. n_pages * 128 glyphs total."""
    n = n_pages * 128
    rows = (n + sheet_cols - 1) // sheet_cols
    cw, ch = cell_w + gap, cell_h + gap
    W = sheet_cols * cw + gap
    H = rows * ch + gap
    img = [[64 for _ in range(W)] for _ in range(H)]  # gray background grid
    for i in range(n):
        page_idx = i // 128
        cell_idx = i % 128
        glyph = get_glyph(page_idx, cell_idx)
        ox = (i % sheet_cols) * cw + gap
        oy = (i // sheet_cols) * ch + gap
        for y in range(cell_h):
            for x in range(cell_w):
                img[oy + y][ox + x] = 255 if glyph[y][x] else 0
    return img


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mram", type=Path, default=DEFAULT_MRAM)
    ap.add_argument("--scale", type=int, default=4)
    ap.add_argument("--page", type=str, default="",
                    help="Render single page only: 90,91 (kana) or 92..9f (kanji)")
    args = ap.parse_args()

    if not args.mram.is_file():
        print(f"ERROR: {args.mram} not found")
        return 1
    ram = args.mram.read_bytes()
    print(f"Loaded {len(ram):,} bytes from {args.mram.name}")

    # Group A: 2 pages (0x90, 0x91) = 256 glyphs
    sheet_a = make_sheet(lambda p, c: render_a(ram, p, c),
                         n_pages=2, sheet_cols=32, cell_w=A_W, cell_h=A_H)
    if args.scale > 1:
        sheet_a = upscale(sheet_a, args.scale)
    a_path = OUT_DIR / "dialog_font_kana.png"
    write_png_gray(a_path, sheet_a)
    print(f"Wrote {a_path}  ({len(sheet_a[0])}x{len(sheet_a)} px)")

    # Group B: 14 pages (0x92..0x9F) = 1792 glyphs
    sheet_b = make_sheet(lambda p, c: render_b(ram, p, c),
                         n_pages=14, sheet_cols=32, cell_w=B_W, cell_h=B_H)
    if args.scale > 1:
        sheet_b = upscale(sheet_b, args.scale)
    b_path = OUT_DIR / "dialog_font_kanji.png"
    write_png_gray(b_path, sheet_b)
    print(f"Wrote {b_path}  ({len(sheet_b[0])}x{len(sheet_b)} px)")
    return 0


def upscale(img: list[list[int]], k: int) -> list[list[int]]:
    H = len(img) * k
    W = len(img[0]) * k
    out = [[0] * W for _ in range(H)]
    for y, row in enumerate(img):
        for x, v in enumerate(row):
            for dy in range(k):
                for dx in range(k):
                    out[y * k + dy][x * k + dx] = v
    return out


if __name__ == "__main__":
    raise SystemExit(main())
