"""Measure the original pill body width of every 96-tile chunk in an
R00 file and classify each as SHORT (paired-in-row) vs LONG
(solo-in-row).

Detection heuristic (purely visual, no emulator/OAM needed):
  - For each chunk, count the number of opaque rows (palette != 0) per
    column inside the central vertical band y=[6, 26].
  - "Body" columns are those with >= 16 opaque rows out of 20.
  - leftmost_body, rightmost_body → pill_width
  - SHORT: pill_width <= 130 px
  - LONG : pill_width >  130 px

Outputs a TSV: index, pill_width, classification.

Validated against the 6 known SHORT chunks in loc_com.R00 (TSV indices
36/37/42/43/44/45 = the "What to do" 3x2 grid).
"""
import argparse
import csv
import struct
import sys
from pathlib import Path

import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "investigation"))

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))  # lzss lives in src/
from lzss import decode_lzss_blob

BASE = 0x02000000


def read_chunk_entry(arm9, table_addr, idx):
    off = table_addr - BASE + idx * 8
    return struct.unpack_from("<II", arm9, off)


def tiles_to_pixels_96(tile_data):
    """96 tiles = 3 sprites of 8w x 4h = 192x32 px."""
    pixels = [[0] * 192 for _ in range(32)]
    for sprite in range(3):
        for t in range(32):
            ti = sprite * 32 + t
            tx = sprite * 64 + (t % 8) * 8
            ty = (t // 8) * 8
            tile = tile_data[ti * 32: (ti + 1) * 32]
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    if bi < len(tile):
                        pixels[ty + y][tx + x] = tile[bi] & 0xF
                        pixels[ty + y][tx + x + 1] = (tile[bi] >> 4) & 0xF
    return pixels


def measure_pill_width(pixels):
    """Return (left, right, width) of the pill body, or (None, None, 0)
    if no pill detected.

    A column belongs to the pill body if it has >=16 of 20 opaque rows
    in y=[6, 26] AND the opacity is mostly gradient palette (6..12) —
    this excludes columns whose only opaque pixels are kanji ink (1-5).
    """
    body_cols = []
    for x in range(192):
        opaque = 0
        gradient = 0
        for y in range(6, 26):
            v = pixels[y][x]
            if v != 0:
                opaque += 1
                if 6 <= v <= 12:
                    gradient += 1
        if opaque >= 16 and gradient >= 8:
            body_cols.append(x)
    if not body_cols:
        return None, None, 0
    return body_cols[0], body_cols[-1], body_cols[-1] - body_cols[0] + 1


def classify(width):
    if width == 0:
        return "EMPTY"
    if width <= 130:
        return "short"
    return "long"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rom", help="path to the unmodified NDS ROM")
    ap.add_argument("file", help="NitroFS path, e.g. bmp/loc_com.R00")
    ap.add_argument("table", help="ARM9 chunk table address (hex)")
    ap.add_argument("entries", type=int, help="number of entries in the table")
    ap.add_argument("--out", default=None, help="output TSV path (optional)")
    ap.add_argument("--known-short", default="",
                    help="comma-separated TSV indices known to be short, "
                         "for validation")
    args = ap.parse_args()

    table_addr = int(args.table, 16)
    known = set(int(x) for x in args.known_short.split(",") if x.strip()) \
        if args.known_short else set()

    rom = ndspy.rom.NintendoDSRom.fromFile(args.rom)
    arm9 = bytearray(rom.arm9)
    data = rom.getFileByName(args.file)

    entries = [read_chunk_entry(arm9, table_addr, i) for i in range(args.entries)]

    print(f"file: {args.file}  table: 0x{table_addr:08X}  entries: {args.entries}")
    print(f"{'idx':>3} {'tsv':>3} {'left':>4} {'right':>4} {'width':>5}  class    expected")
    print("-" * 60)

    rows = []
    seen_tiles = {}
    tsv = 0
    confirmed_correct = 0
    confirmed_total = 0

    for i, (o, s) in enumerate(entries):
        if o + s > len(data) or s < 4:
            continue
        try:
            dec, info = decode_lzss_blob(bytes(data[o: o + s]))
        except Exception:
            continue
        if not info.get("match") or dec[:4] != b"ANCG":
            continue
        n_tiles = (len(dec) - 8) // 32
        if n_tiles != 96:
            continue
        td = dec[8:]
        if td in seen_tiles:
            this_tsv = seen_tiles[td]
        else:
            this_tsv = tsv
            seen_tiles[td] = tsv
            tsv += 1
            pixels = tiles_to_pixels_96(td)
            left, right, width = measure_pill_width(pixels)
            kind = classify(width)
            expected = "?"
            if known:
                expected_kind = "short" if this_tsv in known else "long"
                expected = expected_kind
                if kind == expected_kind:
                    confirmed_correct += 1
                confirmed_total += 1
            print(f"{i:>3} {this_tsv:>3} {left if left is not None else '-':>4} "
                  f"{right if right is not None else '-':>4} {width:>5}  "
                  f"{kind:8} {expected}")
            rows.append((this_tsv, left, right, width, kind))

    if known:
        print()
        print(f"Validation against known short list: "
              f"{confirmed_correct}/{confirmed_total} match")

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write("tsv_index\tleft\tright\tpill_width\tkind\n")
            for r in rows:
                f.write("\t".join(str(x if x is not None else "") for x in r) + "\n")
        print(f"\nWrote {args.out}")


if __name__ == "__main__":
    main()
