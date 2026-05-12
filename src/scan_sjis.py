"""Scan ROM files and decompressed outputs for Shift-JIS text.

Shift-JIS first bytes for Japanese:
- Hiragana/Katakana/Kanji lead: 0x81-0x9F, 0xE0-0xFC
- Second byte: 0x40-0x7E, 0x80-0xFC

Strategy: find runs of N consecutive valid Shift-JIS character pairs.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import ndspy.rom

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def is_sjis_lead(b: int) -> bool:
    return (0x81 <= b <= 0x9F) or (0xE0 <= b <= 0xFC)


def is_sjis_trail(b: int) -> bool:
    return (0x40 <= b <= 0x7E) or (0x80 <= b <= 0xFC)


def is_ascii_printable(b: int) -> bool:
    return 0x20 <= b <= 0x7E


def try_decode_sjis_run(data: bytes, start: int, min_chars: int = 8) -> tuple[int, str] | None:
    """Try to decode a Shift-JIS run starting at `start`. Returns (end_offset, text)
    if a run of >= min_chars valid SJIS characters is found.
    """
    chars = []
    i = start
    n = len(data)
    while i < n:
        b = data[i]
        if is_sjis_lead(b) and i + 1 < n and is_sjis_trail(data[i + 1]):
            try:
                ch = data[i : i + 2].decode("cp932")
                chars.append(ch)
                i += 2
                continue
            except Exception:
                break
        elif is_ascii_printable(b):
            chars.append(chr(b))
            i += 1
            continue
        elif b in (0x0A, 0x0D, 0x09):
            chars.append(chr(b))
            i += 1
            continue
        else:
            break
    if len(chars) >= min_chars:
        text = "".join(chars)
        # Only return if it contains some Japanese chars (not just ASCII)
        has_japanese = any(ord(c) > 0x7F for c in text)
        if has_japanese:
            return (i, text)
    return None


def scan_file(name: str, data: bytes, min_chars: int = 6, max_runs: int = 20) -> int:
    runs = []
    i = 0
    n = len(data)
    while i < n:
        if is_sjis_lead(data[i]) and i + 1 < n and is_sjis_trail(data[i + 1]):
            res = try_decode_sjis_run(data, i, min_chars=min_chars)
            if res is not None:
                end, text = res
                runs.append((i, end, text))
                i = end
                if len(runs) >= max_runs * 3:
                    break
            else:
                i += 2
        else:
            i += 1

    if runs:
        print(f"  {name}: {len(runs)} SJIS runs found")
        for off, end, text in runs[:max_runs]:
            # Truncate long texts
            disp = text[:80] + ("..." if len(text) > 80 else "")
            print(f"    @0x{off:08X} ({end - off:3}B): {disp!r}")
        return len(runs)
    return 0


def main() -> int:
    # Scan both raw ROM files and decompressed blocks
    total = 0

    # 1. Scan every ROM file (raw)
    rom = ndspy.rom.NintendoDSRom.fromFile("roms/YNAJA4_00.nds")
    filenames = []
    def recurse(fs_obj, prefix=""):
        for f in fs_obj.files:
            filenames.append(prefix + f)
        for f_name, child in fs_obj.folders:
            recurse(child, prefix + f_name + "/")
    recurse(rom.filenames)

    print("=== Scanning raw ROM files ===")
    for path in sorted(filenames):
        data = rom.getFileByName(path)
        n = scan_file(path, data, min_chars=6, max_runs=10)
        total += n

    # Also scan arm9.bin and arm7.bin
    print("\n  arm9.bin:")
    scan_file("arm9.bin", rom.arm9, min_chars=6, max_runs=10)
    print("  arm7.bin:")
    scan_file("arm7.bin", rom.arm7, min_chars=6, max_runs=10)

    # 2. Scan decompressed method-3 blocks
    print("\n=== Scanning decompressed method-3 outputs ===")
    decompressed_dir = Path("decompressed")
    if decompressed_dir.exists():
        for path in sorted(decompressed_dir.glob("*.dec")):
            data = path.read_bytes()
            n = scan_file(str(path), data, min_chars=6, max_runs=10)
            total += n

    print(f"\n=== Grand total: {total} runs ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
