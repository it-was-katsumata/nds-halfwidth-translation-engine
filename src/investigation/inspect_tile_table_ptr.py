"""Read g_TileIndex_LookupTable_Ptr from a 4MB ARM9 main-RAM dump.

The game stores the pointer at ARM9 VA **0x0202A150** (used by
`Translate_Script_To_TileIndices` per Ghidra notes). In a dump where **file
offset 0 == 0x02000000** (e.g. No$GBA / melonDS 4MB export), that word lives at
file offset **0x2A150**.

Decompilation uses a lookup of the form
``base + iVar10 * 2 + 0x3C`` (script byte in ``iVar10``) — the pointer is a
**struct** base, not necessarily the first halfword of the tile array. The
**u16 table** in RAM starts at **ptr + 0x3C** unless your Ghidra type says
otherwise. Compare `ptr` with the **word at 0x0202A150** in Ghidra / emulator.

Usage:
  python src/inspect_tile_table_ptr.py
  python src/inspect_tile_table_ptr.py --mram translation_data/glyph_search/sample_01_main_4mb.bin
  python src/inspect_tile_table_ptr.py --dump-bytes 64
  python src/inspect_tile_table_ptr.py --dump-entries 32
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DS_MAIN = 0x02000000
DS_MAIN_END = 0x02000000 + 0x00400000  # 4MB
PTR_VA = 0x0202A150  # g_TileIndex_LookupTable_Ptr
DEFAULT_MRAM = ROOT / "translation_data" / "paired_dumps" / "main_ram_4mb.bin"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--mram",
        type=Path,
        default=DEFAULT_MRAM,
        help="4MB main RAM (offset 0 = 0x02000000)",
    )
    ap.add_argument(
        "--struct-offset",
        type=lambda s: int(s, 0),
        default=0x3C,
        help="byte offset from ptr to first u16 tile entry (Ghidra: +0x3C default)",
    )
    ap.add_argument(
        "--dump-bytes",
        type=int,
        default=0,
        metavar="N",
        help="hex-dump first N bytes at (ptr+struct_offset) if inside dump",
    )
    ap.add_argument(
        "--dump-entries",
        type=int,
        default=0,
        metavar="N",
        help="print first N u16 values at (ptr+struct_offset) (little-endian)",
    )
    args = ap.parse_args()

    if not args.mram.is_file():
        print(f"Not found: {args.mram}", file=sys.stderr)
        return 1

    data = args.mram.read_bytes()
    if len(data) != 0x00400000:
        print(
            f"Warning: expected 4,194,304 bytes, got {len(data):,} — offsets may be wrong.",
            file=sys.stderr,
        )

    off = PTR_VA - DS_MAIN
    if off < 0 or off + 4 > len(data):
        print(f"Pointer slot 0x{PTR_VA:08X} out of dump range.", file=sys.stderr)
        return 1

    raw = struct.unpack_from("<I", data, off)[0]
    print(f"file: {args.mram}")
    print(f"slot: VA 0x{PTR_VA:08X}  (file offset 0x{off:X})")
    print(f"g_TileIndex_LookupTable_Ptr = 0x{raw:08X}")

    if raw == 0:
        print("(null pointer)")
    elif not (DS_MAIN <= raw < DS_MAIN_END):
        print(
            f"Note: pointer is outside main RAM window 0x{DS_MAIN:08X}..0x{DS_MAIN_END:08X} "
            "(still show in Ghidra / other capture)."
        )
    else:
        tb_off = raw - DS_MAIN
        print(f"struct base file offset (if linear 4MB map): 0x{tb_off:X}")
        tbytes = args.struct_offset
        tva = raw + tbytes
        tfoff = tva - DS_MAIN
        if tfoff < 0 or tfoff >= len(data):
            print(
                f"First u16 at VA 0x{tva:08X} (ptr+0x{tbytes:X}) is outside this dump."
            )
            return 0
        print(
            f"first u16 table slot: VA 0x{tva:08X}  (file offset 0x{tfoff:X}, ptr+0x{tbytes:X})"
        )

        if args.dump_entries > 0:
            need = args.dump_entries * 2
            if tfoff + need > len(data):
                n_avail = (len(data) - tfoff) // 2
                n = min(args.dump_entries, n_avail)
                if n < args.dump_entries:
                    print(f"(only {n} u16s fit in file)")
            else:
                n = args.dump_entries
            if n <= 0:
                print("Not enough data for u16 dump.")
            else:
                chunk = data[tfoff : tfoff + n * 2]
                words = [struct.unpack_from("<H", chunk, i)[0] for i in range(0, len(chunk), 2)]
                for i, w in enumerate(words):
                    print(f"  [{i:3d}]  0x{w:04X}")
        elif args.dump_bytes > 0:
            end = tfoff + args.dump_bytes
            if tfoff < 0 or end > len(data):
                print(
                    f"Cannot dump {args.dump_bytes} bytes at 0x{tva:08X}: not fully inside this file."
                )
            else:
                chunk = data[tfoff : tfoff + args.dump_bytes]
                print(f"\nFirst {args.dump_bytes} bytes at VA 0x{tva:08X} (lookup region):")
                for i in range(0, len(chunk), 16):
                    row = chunk[i : i + 16]
                    hx = " ".join(f"{b:02X}" for b in row)
                    va = tva + i
                    print(f"  0x{va:08X}  {hx}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
