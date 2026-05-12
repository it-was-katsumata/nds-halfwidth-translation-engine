"""Scan for VARIED F0xx/F1xx/F5xx-FAxx runs.

Real Konami text looks like: `B3 F0 A1 F0 C5 F0 33 F1 07 F1 ...`
- Every 2 bytes is a character
- Low byte = F0-FA (character set selector)
- High byte = varies per character

Statistical test:
- Find runs where every other byte is in F0-FA range
- The OTHER bytes should vary (uniqueness > 50%)
- Length should be >= 8 characters

This is distinct from tile pixel data where 0xF? bytes repeat.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import ndspy.rom

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def scan_varied_f_runs(
    data: bytes,
    min_chars: int = 8,
    min_unique_ratio: float = 0.4,
    f_range: tuple[int, int] = (0xF0, 0xFA),
) -> list[tuple[int, int, list[int], float]]:
    """Find runs where alternate bytes are in F0-FA range, with varied non-F bytes."""
    n = len(data)
    results = []
    # Try both parities: F-byte at odd position (char_code, F_selector) — little-endian
    # Konami uses: [low_byte:XX][high_byte:F?] in memory, so byte[i]=xx, byte[i+1]=F?
    for parity in [1]:  # byte[i+parity] is F-byte; parity=1 means F is high byte
        i = 0
        while i + 2 <= n - 1:
            if f_range[0] <= data[i + parity] <= f_range[1]:
                # Start of potential run
                start = i
                j = i
                chars: list[int] = []
                while j + 2 <= n:
                    if parity == 1:
                        if f_range[0] <= data[j + 1] <= f_range[1]:
                            chars.append((data[j + 1] << 8) | data[j])
                            j += 2
                        else:
                            break
                    else:
                        if f_range[0] <= data[j] <= f_range[1]:
                            chars.append((data[j] << 8) | data[j + 1])
                            j += 2
                        else:
                            break
                if len(chars) >= min_chars:
                    unique = len(set(chars)) / len(chars)
                    if unique >= min_unique_ratio:
                        results.append((start, j, chars, unique))
                i = j
            else:
                i += 1
    return results


def format_chars(chars: list[int], limit: int = 16) -> str:
    parts = []
    for c in chars[:limit]:
        parts.append(f"{c:04X}")
    return " ".join(parts)


def main() -> int:
    rom = ndspy.rom.NintendoDSRom.fromFile("roms/YNAJA4_00.nds")

    # Walk all files
    filenames = []
    def recurse(fs_obj, prefix=""):
        for f in fs_obj.files:
            filenames.append(prefix + f)
        for f_name, child in fs_obj.folders:
            recurse(child, prefix + f_name + "/")
    recurse(rom.filenames)

    all_results = []
    for path in sorted(filenames):
        data = rom.getFileByName(path)
        runs = scan_varied_f_runs(data, min_chars=8, min_unique_ratio=0.5)
        for start, end, chars, unique in runs:
            all_results.append((path, start, end, chars, unique))

    # Also scan decompressed outputs
    dec_dir = Path("decompressed")
    if dec_dir.exists():
        for path in sorted(dec_dir.glob("*.dec")):
            data = path.read_bytes()
            runs = scan_varied_f_runs(data, min_chars=8, min_unique_ratio=0.5)
            for start, end, chars, unique in runs:
                all_results.append((f"decompressed/{path.name}", start, end, chars, unique))

    # Also ARM9 and ARM7
    for name, data in [("arm9.bin", rom.arm9), ("arm7.bin", rom.arm7)]:
        runs = scan_varied_f_runs(data, min_chars=8, min_unique_ratio=0.5)
        for start, end, chars, unique in runs:
            all_results.append((name, start, end, chars, unique))

    # Sort by run length descending
    all_results.sort(key=lambda r: -len(r[3]))

    print(f"Found {len(all_results)} varied F-byte runs across all files")
    print()
    print(f"{'file':40s}  {'offset':>10s}  {'len':>4s}  {'unique':>6s}  sample")
    for path, start, end, chars, unique in all_results[:60]:
        sample = format_chars(chars)
        print(f"  {path:38s}  0x{start:08X}  {len(chars):4d}  {unique*100:5.1f}%  {sample}")

    # Print summary by file
    from collections import defaultdict
    by_file = defaultdict(lambda: [0, 0])  # [total_runs, longest_run]
    for path, _, _, chars, _ in all_results:
        by_file[path][0] += 1
        by_file[path][1] = max(by_file[path][1], len(chars))
    print()
    print("Top-20 files by longest varied-F run:")
    items = sorted(by_file.items(), key=lambda x: -x[1][1])
    for path, (cnt, longest) in items[:20]:
        print(f"  {path:40s}  runs={cnt:>4}  longest={longest}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
