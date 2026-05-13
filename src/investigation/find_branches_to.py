"""Find all B or BL branches targeting a given VA in arm9.bin."""

import struct
import sys
from pathlib import Path

ARM9_RAM_BASE = 0x02000000


def main() -> int:
    arm9 = Path("binaries/arm9.bin").read_bytes()
    if len(sys.argv) < 2:
        print("Usage: find_branches_to.py <VA> [VA2 VA3 ...]")
        return 2

    for arg in sys.argv[1:]:
        target = int(arg, 0)
        print(f"\n=== B/BL branches targeting 0x{target:08X} ===")
        hits_b = []
        hits_bl = []
        for off in range(0, len(arm9) - 4, 4):
            w = struct.unpack_from("<I", arm9, off)[0]
            if ((w >> 25) & 0x7) != 0x5:
                continue
            link = (w >> 24) & 0x1
            cond = (w >> 28) & 0xF
            off24 = w & 0xFFFFFF
            if off24 & 0x800000:
                off24 |= 0xFF000000
            signed = struct.unpack("<i", struct.pack("<I", off24))[0]
            insn_va = ARM9_RAM_BASE + off
            br_target = (insn_va + 8 + signed * 4) & 0xFFFFFFFF
            if br_target == target:
                if link:
                    hits_bl.append((insn_va, w, cond))
                else:
                    hits_b.append((insn_va, w, cond))

        COND_NAMES = ["EQ","NE","CS","CC","MI","PL","VS","VC","HI","LS","GE","LT","GT","LE","","NV"]
        print(f"  BL hits: {len(hits_bl)}")
        for va, w, cond in hits_bl:
            print(f"    0x{va:08X}  {w:08X}  BL{COND_NAMES[cond]} 0x{target:08X}")
        print(f"  B hits: {len(hits_b)}")
        for va, w, cond in hits_b[:30]:
            print(f"    0x{va:08X}  {w:08X}  B{COND_NAMES[cond]} 0x{target:08X}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
