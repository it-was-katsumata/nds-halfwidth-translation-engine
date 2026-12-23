"""Decode every LZSS font chunk in BMP/CHARA.R00 using the ARM9 directory.

Reads chunk table from ARM9 ROM (filename at 0x00076FF8, entries at +0x1C).
Each entry: u32 compressed_size, u32 byte_offset_within_chara_file.

Writes per-chunk decoded bytes and an 8×8 4bpp tile preview PNG under
`translation_data/chara_lzss_chunks/`.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lzss import decode_lzss_blob  # noqa: E402

ROM_PATH = ROOT / "roms" / "YNAJA4_00.nds"
ARM9_FILE_OFF = 0x00004000
CHARA_STRUCT_ROM = 0x00076FF8  # "BMP/CHARA.R00" + chunk table
FAT_OFF = 0x00116E00
CHARA_FILE_ID = 1


def chara_span(rom: bytes) -> tuple[int, int]:
    """ROM start (inclusive), end (exclusive) for /bmp/chara.R00."""
    off = FAT_OFF + CHARA_FILE_ID * 8
    start = struct.unpack_from("<I", rom, off)[0]
    end = struct.unpack_from("<I", rom, off + 4)[0]
    return start, end


def load_chunk_table(rom: bytes) -> list[tuple[int, int]]:
    """List of (compressed_size, offset_in_chara_file)."""
    tbl = CHARA_STRUCT_ROM + 0x1C
    out: list[tuple[int, int]] = []
    i = 0
    while True:
        o = tbl + i * 8
        if o + 8 > len(rom):
            break
        sz, file_off = struct.unpack_from("<II", rom, o)
        if sz == 0 and file_off == 0:
            break
        out.append((sz, file_off))
        i += 1
        if i > 64:
            break
    return out


def render_tiles_png(data: bytes, path: Path, cols: int = 32, scale: int = 2) -> None:
    try:
        from PIL import Image
    except ImportError:
        return
    tile_b = 32
    n = len(data) // tile_b
    rows = (n + cols - 1) // cols
    img = Image.new("RGBA", (cols * 8, rows * 8), (0, 0, 0, 0))
    px = img.load()
    pal = [
        (0, 0, 0, 0),
        (255, 255, 255, 255),
        (180, 180, 180, 255),
        (120, 120, 120, 255),
        (60, 60, 60, 255),
        (40, 40, 200, 255),
        (200, 40, 40, 255),
        (40, 200, 40, 255),
        (220, 180, 60, 255),
        (180, 60, 220, 255),
        (60, 180, 220, 255),
        (240, 200, 120, 255),
        (120, 240, 200, 255),
        (200, 120, 240, 255),
        (240, 120, 120, 255),
        (20, 20, 20, 255),
    ]
    for t in range(n):
        tx, ty = (t % cols) * 8, (t // cols) * 8
        for by in range(8):
            for bx in range(4):
                b = data[t * 32 + by * 4 + bx]
                px[tx + bx * 2, ty + by] = pal[b & 0xF]
                px[tx + bx * 2 + 1, ty + by] = pal[(b >> 4) & 0xF]
    img = img.resize((cols * 8 * scale, rows * 8 * scale), Image.NEAREST)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)


def main() -> int:
    rom = ROM_PATH.read_bytes()
    c0, c1 = chara_span(rom)
    chara = rom[c0:c1]
    table = load_chunk_table(rom)
    out_dir = ROOT / "translation_data" / "chara_lzss_chunks"
    out_dir.mkdir(parents=True, exist_ok=True)

    lines = [
        "# CHARA.R00 LZSS chunk decode summary",
        f"# chara file ROM 0x{c0:08X}..0x{c1:08X} ({len(chara)} bytes)",
        f"# chunks in ARM9 table: {len(table)}",
        "",
        "idx | offset | comp | dec_sz | ok | tiles_8x8",
        "---|-----:|-----:|-----:|:--:|---:",
    ]
    ok_lzss = 0
    for idx, (csz, off) in enumerate(table):
        if off + csz > len(chara):
            lines.append(f"{idx} | 0x{off:06X} | {csz} | — | **OOB** | —")
            continue
        blob = chara[off : off + csz]
        dec, info = decode_lzss_blob(blob)
        m = info.get("match", False)
        if m:
            ok_lzss += 1
        tiles = len(dec) // 32
        lines.append(
            f"{idx} | 0x{off:06X} | {csz} | {info.get('decoded_len', 0)} | "
            f"{'Y' if m else 'N'} | {tiles}"
        )
        bin_path = out_dir / f"chunk_{idx:02d}_off_{off:06X}.bin"
        bin_path.write_bytes(dec)
        render_tiles_png(dec, out_dir / f"chunk_{idx:02d}_off_{off:06X}.png")

    lines.append("")
    lines.append(f"_LZSS size match: **{ok_lzss}** / {len(table)} (others may be different compression or padding)._")
    (out_dir / "_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(table)} chunks under {out_dir} ({ok_lzss} LZSS-perfect)")
    print(f"Summary: {out_dir / '_summary.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
