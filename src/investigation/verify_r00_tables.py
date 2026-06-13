"""Verify R00 ARM9 chunk table integrity in the patched ROM.

Checks for:
1. Table entry overlaps (entries pointing past file boundaries)
2. Table-to-table overlaps (one table's writes clobbering another)
3. Chunk roundtrip (decompress each referenced chunk, verify LZSS validity)
"""
from __future__ import annotations

import struct
import sys
import io
from pathlib import Path

import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # src/ (lzss moved here)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
from lzss import decode_lzss_blob

BASE = 0x02000000

TABLES = {
    "st0.R00":     (0x020E40F0, 26,   "bmp/st0.R00"),
    "st1.R00":     (0x020E8CA0, 3,    "bmp/st1.R00"),
    "loc_com.R00": (0x020DE024, 111,  "bmp/loc_com.R00"),
    "osyare.R00":  (0x020E6094, 1396, "bmp/osyare.R00"),
}


def main():
    rom_path = sys.argv[1] if len(sys.argv) > 1 else "roms/YNAJA4_00_patched.nds"
    rom = ndspy.rom.NintendoDSRom.fromFile(rom_path)
    arm9 = rom.arm9
    errors = 0

    # Check 1: table-to-table overlap
    print("=== Check 1: ARM9 table memory ranges ===")
    ranges = []
    for name, (addr, count, _) in TABLES.items():
        start = addr - BASE
        end = start + count * 8
        ranges.append((start, end, name))
        print(f"  {name:15s}: ARM9[0x{start:06X}..0x{end:06X}] ({count * 8} bytes)")

    ranges.sort()
    for i in range(len(ranges) - 1):
        s1, e1, n1 = ranges[i]
        s2, e2, n2 = ranges[i + 1]
        if e1 > s2:
            print(f"  OVERLAP: {n1} ends at 0x{e1:06X} but {n2} starts at 0x{s2:06X}")
            errors += 1
        else:
            gap = s2 - e1
            if gap < 16:
                print(f"  TIGHT: {n1} -> {n2} gap = {gap} bytes")

    # Check 2: each table's entries are valid for their file
    print("\n=== Check 2: chunk table vs file integrity ===")
    for name, (addr, count, filepath) in TABLES.items():
        data = rom.getFileByName(filepath)
        tbl_off = addr - BASE
        file_ok = True

        last_end = 0
        for i in range(count):
            o = struct.unpack_from("<I", arm9, tbl_off + i * 8)[0]
            s = struct.unpack_from("<I", arm9, tbl_off + i * 8 + 4)[0]
            if o + s > len(data):
                print(f"  {name} entry [{i}]: offset 0x{o:X} + size {s} = {o+s} > file size {len(data)}")
                errors += 1
                file_ok = False
            if i > 0 and o < last_end - 4:
                print(f"  {name} entry [{i}]: offset 0x{o:X} < previous end 0x{last_end:X}")
                errors += 1
                file_ok = False
            last_end = o + s

        # Verify last entry ends at or near file size
        if abs(last_end - len(data)) > 8:
            print(f"  {name}: last entry ends at {last_end}, file is {len(data)} ({last_end - len(data):+d})")
            errors += 1
            file_ok = False

        if file_ok:
            print(f"  {name}: OK ({count} entries, file={len(data):,} bytes)")

    # Check 3: decompress a sample of chunks
    print("\n=== Check 3: LZSS roundtrip spot-check ===")
    for name, (addr, count, filepath) in TABLES.items():
        data = rom.getFileByName(filepath)
        tbl_off = addr - BASE
        ok_count = 0
        fail_count = 0

        for i in range(min(count, 50)):
            o = struct.unpack_from("<I", arm9, tbl_off + i * 8)[0]
            s = struct.unpack_from("<I", arm9, tbl_off + i * 8 + 4)[0]
            if o + s > len(data) or s < 4:
                continue
            try:
                dec, info = decode_lzss_blob(bytes(data[o : o + s]))
                if info.get("match"):
                    ok_count += 1
                else:
                    fail_count += 1
                    print(f"  {name} [{i}]: LZSS size mismatch (declared={info.get('declared_size')} decoded={info.get('decoded_len')})")
                    errors += 1
            except Exception as e:
                fail_count += 1
                print(f"  {name} [{i}]: LZSS decode error: {e}")
                errors += 1

        status = "OK" if fail_count == 0 else f"FAIL ({fail_count} errors)"
        print(f"  {name}: {ok_count}/{ok_count + fail_count} chunks {status}")

    print(f"\n{'PASS' if errors == 0 else 'FAIL'}: {errors} errors found")
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
