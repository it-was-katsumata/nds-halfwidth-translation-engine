"""Cross-reference DS main-RAM virtual addresses against the raw DeSmuME
save state.

For the NTR-YNAJ-JPN save states in this repo, arm9 main RAM is loaded contiguously
starting at state file offset 0xC6A0. We map each VA in the DS main-RAM
region (0x02000000 - 0x023FFFFF) by:
    file_offset = 0xC6A0 + (va - 0x02000000)

Usage:
    python src/inspect_ram_address.py --dump 0x020EC220 --dump 0x020F17AC
"""

import argparse
import struct
import sys
from pathlib import Path


DS_MAIN_RAM_BASE = 0x02000000
DS_MAIN_RAM_SIZE = 0x00400000

# Determined empirically for ynaj_nobu_raw.bin (arm9.bin loads here):
DEFAULT_RAM_FILE_OFFSET = 0xC6A0


def va_to_file_offset(va: int, ram_file_offset: int) -> int:
    return ram_file_offset + (va - DS_MAIN_RAM_BASE)


def hexdump(data: bytes, start_va: int) -> str:
    lines = []
    for i in range(0, len(data), 16):
        chunk = data[i : i + 16]
        hex_str = " ".join(f"{b:02X}" for b in chunk)
        ascii_str = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"  {start_va + i:08X}  {hex_str:<47}  |{ascii_str}|")
    return "\n".join(lines)


def find_ram_base(data: bytes, arm9_path: Path) -> int | None:
    """Probe multiple offsets in arm9.bin against the state to find the load
    position; verify it is consistent across several probes."""
    arm9 = arm9_path.read_bytes()
    diffs: set[int] = set()
    for off in (0x200, 0x1000, 0x10000, 0x50000):
        if off + 64 > len(arm9):
            continue
        sig = arm9[off : off + 64]
        idx = data.find(sig)
        if idx >= 0:
            diffs.add(idx - off)
    if len(diffs) == 1:
        return diffs.pop()
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="translation_data/ynaj_nobu_raw.bin")
    ap.add_argument("--arm9", default="binaries/arm9.bin",
                    help="arm9.bin used to auto-locate RAM base")
    ap.add_argument("--ram-file-offset", type=lambda s: int(s, 0),
                    help="Override RAM file offset (e.g. 0xC6A0)")
    ap.add_argument(
        "--dump",
        action="append",
        default=[],
        type=lambda s: int(s, 0),
        help="virtual address to hex-dump (repeatable)",
    )
    ap.add_argument("--before", type=int, default=48)
    ap.add_argument("--after", type=int, default=160)
    args = ap.parse_args()

    data = Path(args.file).read_bytes()
    print(f"Loaded {args.file} ({len(data):,} bytes)")

    if args.ram_file_offset is not None:
        ram_off = args.ram_file_offset
        print(f"Using explicit RAM file offset 0x{ram_off:X}")
    else:
        ram_off = find_ram_base(data, Path(args.arm9))
        if ram_off is None:
            print("ERROR: could not locate main RAM in state (arm9 probes inconsistent).")
            return 1
        print(f"Auto-detected main RAM file offset: 0x{ram_off:X}")

    if not args.dump:
        # Default: inspect the top RAM-Search candidates for the game session.
        args.dump = [
            0x020EC220,
            0x020EC230,
            0x020EC280,
            0x020F17AC,
            0x021AE1AE,
            0x021BE014,
            0x021BE35C,
            0x023FFC3C,
            0x027E3A10,
        ]

    for va in args.dump:
        foff = va_to_file_offset(va, ram_off)
        if foff < 0 or foff >= len(data):
            print(f"\n[!] VA 0x{va:08X} -> file offset 0x{foff:X} out of range")
            continue
        start = max(0, foff - args.before)
        end = min(len(data), foff + args.after)
        va_start = va - (foff - start)
        print(f"\n========== VA 0x{va:08X}  (file offset 0x{foff:08X}) ==========")
        print(hexdump(data[start:end], va_start))
        print(f"              ^^ VA 0x{va:08X} lives {args.before} bytes in ^^")

    return 0


if __name__ == "__main__":
    sys.exit(main())
