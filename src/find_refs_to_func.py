"""Find all 32-bit pointer references to a given function VA in both
arm9.bin and a captured RAM state. Callers via function-pointer tables
show up here.

Usage:
    python src/find_refs_to_func.py 0x0205AF20
"""

import struct
import sys
from pathlib import Path

ARM9_RAM_BASE = 0x02000000


def find_u32_refs_aligned(data: bytes, value: int) -> list[int]:
    out = []
    needle = struct.pack("<I", value)
    start = 0
    while True:
        i = data.find(needle, start)
        if i < 0:
            return out
        if i % 4 == 0:
            out.append(i)
        start = i + 1


def find_u32_refs_any(data: bytes, value: int) -> list[int]:
    out = []
    needle = struct.pack("<I", value)
    start = 0
    while True:
        i = data.find(needle, start)
        if i < 0:
            return out
        out.append(i)
        start = i + 1


def main() -> int:
    arm9 = Path("binaries/arm9.bin").read_bytes()
    state = Path("translation_data/breakpoint_capture/hit1_raw.bin").read_bytes()
    ram_off = 0xC6A0
    main_ram = state[ram_off : ram_off + 0x400000]

    if len(sys.argv) < 2:
        print("Usage: find_refs_to_func.py <VA> [VA2 VA3 ...]")
        return 2

    for arg in sys.argv[1:]:
        target = int(arg, 0)
        # Thumb-aware: also check target|1 (Thumb function pointer has LSB set)
        for variant in [target, target | 1]:
            print(f"\n=== Refs to 0x{variant:08X} ===")

            arm9_hits_aligned = find_u32_refs_aligned(arm9, variant)
            arm9_hits_all = find_u32_refs_any(arm9, variant)
            ram_hits_aligned = find_u32_refs_aligned(main_ram, variant)
            ram_hits_all = find_u32_refs_any(main_ram, variant)

            print(f"  arm9.bin aligned: {len(arm9_hits_aligned)} (any: {len(arm9_hits_all)})")
            for h in arm9_hits_aligned[:15]:
                va = ARM9_RAM_BASE + h
                # Show surrounding 16 bytes
                surround = arm9[max(0, h-8):h+12]
                hx = " ".join(f"{b:02X}" for b in surround)
                print(f"    arm9 off 0x{h:06X} (VA 0x{va:08X})  ctx: {hx}")

            print(f"  hit1 RAM aligned: {len(ram_hits_aligned)} (any: {len(ram_hits_all)})")
            for h in ram_hits_aligned[:15]:
                va = ARM9_RAM_BASE + h
                surround = main_ram[max(0, h-8):h+12]
                hx = " ".join(f"{b:02X}" for b in surround)
                print(f"    RAM VA 0x{va:08X}  ctx: {hx}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
