"""Build `translation_data/ynaj_1bpp_font.png` for `1bpp_font_viewer.html`.

Reads **2560** fixed-width 1BPP glyphs (8×12 pixels, 12 bytes each) from main RAM
at ARM9 address `0x0206A276` (file offset in a 4MB dump: `0x6A276`).

Layout (from on-disk reverse notes):
  offset(glyph) = (page - 0x90) * 1536 + (cell - 0x10) * 12
  20 pages × 128 cells = 2560 → 30,720 bytes total.

Display per cell: 8×12 nearest-neighbor scaled (default 2× → 16×24 in a 28×28
square), 32×80 grid. Use ``--upscale 4`` for 32×48-in-56 (1792×4480) for
``transcription_tool.html`` (see ``SHEET`` in that file).

Usage:
  python src/extract_1bpp_font_sheet.py
  python src/extract_1bpp_font_sheet.py --mram translation_data/glyph_search/sample_01_main_4mb.bin
  python src/extract_1bpp_font_sheet.py --base-ram 0x0206A200   # if pointer shifts
"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "translation_data" / "ynaj_1bpp_font.png"
ARM_BASE = 0x02000000
DEFAULT_GLYPH_RAM = 0x0206A276
CELLS = 32 * 80  # 2560
GLYPH_BYTES = 12
def render_glyph_8x12(raw: bytes, *, upscale: int = 2) -> "Image":
    from PIL import Image

    if upscale < 1:
        raise ValueError("upscale must be >= 1")
    if len(raw) < GLYPH_BYTES:
        raw = raw + b"\x00" * (GLYPH_BYTES - len(raw))
    im = Image.new("L", (8, 12), 0)
    for y in range(12):
        b = raw[y] & 0xFF
        for x in range(8):
            # bit7 = left pixel (common 1BPP)
            on = 255 if (b & (0x80 >> x)) else 0
            im.putpixel((x, y), on)
    w, h = im.size
    im2 = im.resize(
        (w * upscale, h * upscale), Image.Resampling.NEAREST
    )
    tw, th = im2.size
    # Square cell: large enough to hold the scaled glyph, padded
    cell = max(tw, th)
    out = Image.new("L", (cell, cell), 0)
    ox = (cell - tw) // 2
    oy = (cell - th) // 2
    out.paste(im2, (ox, oy))
    return out


def build_sheet(
    mram: bytes, glyph_base_arm: int, n_cells: int = CELLS, *, upscale: int = 2
) -> "Image":
    from PIL import Image

    off = glyph_base_arm - ARM_BASE
    need = n_cells * GLYPH_BYTES
    if off < 0 or off + need > len(mram):
        raise SystemExit(
            f"ROM slice out of range: need [{off:#x}..{off + need:#x}) in {len(mram)} byte file"
        )
    block = mram[off : off + need]
    cols, rows = 32, 80
    probe = render_glyph_8x12(block[:GLYPH_BYTES], upscale=upscale)
    tile_px = probe.size[0]
    W, H = cols * tile_px, rows * tile_px
    sheet = Image.new("L", (W, H), 0)
    for i in range(n_cells):
        raw = block[i * GLYPH_BYTES : (i + 1) * GLYPH_BYTES]
        g = render_glyph_8x12(raw, upscale=upscale)
        c, r = i % cols, i // cols
        sheet.paste(g, (c * tile_px, r * tile_px))
    return sheet


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--mram",
        type=Path,
        default=ROOT / "translation_data" / "glyph_search" / "sample_01_main_4mb.bin",
        help="4MB main RAM dump (0x02000000..0x023fffff)",
    )
    p.add_argument(
        "--base-ram",
        type=lambda x: int(x, 0),
        default=DEFAULT_GLYPH_RAM,
        help="ARM9 address of first glyph (default 0x0206A276)",
    )
    p.add_argument(
        "-o", "--out", type=Path, default=OUT, help="Output PNG"
    )
    p.add_argument(
        "--upscale",
        type=int,
        default=2,
        metavar="N",
        help="Integer scale 8x12 (2=28px cells default, 4=56px for transcription tool)",
    )
    args = p.parse_args()
    if not args.mram.is_file():
        print(f"ERROR: mram not found: {args.mram}")
        return 1
    data = args.mram.read_bytes()
    if args.upscale < 1:
        print("ERROR: --upscale must be >= 1")
        return 1
    img = build_sheet(data, args.base_ram, upscale=args.upscale)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    img.save(args.out)
    print(f"Wrote {args.out} ({img.size[0]}×{img.size[1]}) from {args.mram.name} @ 0x{args.base_ram:08X}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
