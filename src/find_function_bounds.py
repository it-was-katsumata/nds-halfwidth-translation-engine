"""Find function bounds around a given VA by searching backward for a prologue
STMDB SP!, {...LR} and forward for an epilogue LDMIA SP!, {...PC}.

Also finds all BL instructions that target a given VA (list of callers).
"""

import struct
import sys
from pathlib import Path

ARM9_RAM_BASE = 0x02000000


def find_callers(arm9: bytes, target_va: int) -> list[int]:
    """Find all BL instructions targeting target_va."""
    callers: list[int] = []
    for off in range(0, len(arm9) - 4, 4):
        w = struct.unpack_from("<I", arm9, off)[0]
        cond = (w >> 28) & 0xF
        if (w >> 25) & 0x7 != 0x5:
            continue
        link = (w >> 24) & 0x1
        if not link:
            continue  # only BL (branch-with-link) has callers
        off24 = w & 0xFFFFFF
        if off24 & 0x800000:
            off24 |= 0xFF000000
        signed = struct.unpack("<i", struct.pack("<I", off24))[0]
        insn_va = ARM9_RAM_BASE + off
        target = (insn_va + 8 + signed * 4) & 0xFFFFFFFF
        if target == target_va:
            callers.append(insn_va)
    return callers


def find_backward_prologue(arm9: bytes, va: int, max_dist: int = 0x400) -> int | None:
    """Scan backward for a function prologue pattern:
        STMDB SP!, {...LR}  — word where ((w & 0x0FFF0000) == 0x092D0000) and bit 14 set (LR).
        Equivalent: (w & 0xFFFFC000) == 0xE92D4000 if register list includes LR (bit 14).
    We check: high 20 bits == 0xE92D4 (unconditional STMDB SP! with LR in list).
    """
    off = va - ARM9_RAM_BASE
    for i in range(off, max(0, off - max_dist), -4):
        w = struct.unpack_from("<I", arm9, i)[0]
        # STMDB SP!, {regs, LR}: cond=E, block-transfer, P=1, U=0, W=1, L=0, Rn=13
        # Bits [27:20] = 1001_0010, Rn = 1101, so top 16 bits = 1110_1001_0010_1101 = 0xE92D
        if (w & 0xFFFF0000) == 0xE92D0000:
            # check LR in register list (bit 14)
            if w & (1 << 14):
                return ARM9_RAM_BASE + i
    return None


def find_forward_epilogue(arm9: bytes, va: int, max_dist: int = 0x400) -> int | None:
    """Scan forward for LDMIA SP!, {...PC} (function return).
    cond=E, block-transfer, P=0, U=1, W=1, L=1, Rn=13. Bits[27:20]=1000_1011. Rn=1101.
    Top 16 bits = 1110_1000_1011_1101 = 0xE8BD, plus PC bit 15 set.
    """
    off = va - ARM9_RAM_BASE
    for i in range(off, min(len(arm9) - 4, off + max_dist), 4):
        w = struct.unpack_from("<I", arm9, i)[0]
        if (w & 0xFFFF0000) == 0xE8BD0000:
            if w & (1 << 15):
                return ARM9_RAM_BASE + i
    return None


def main() -> int:
    arm9 = Path("binaries/arm9.bin").read_bytes()
    if len(sys.argv) < 2:
        print("Usage: find_function_bounds.py <VA> [--callers-only]")
        return 2
    va = int(sys.argv[1], 0)
    callers_only = "--callers-only" in sys.argv

    if not callers_only:
        prologue = find_backward_prologue(arm9, va)
        epilogue = find_forward_epilogue(arm9, va)
        print(f"=== Function containing 0x{va:08X} ===")
        if prologue is not None:
            print(f"  prologue:  0x{prologue:08X}  (STMDB SP!, {{...LR}})")
        else:
            print(f"  prologue: not found within 0x400 bytes backward")
        if epilogue is not None:
            print(f"  epilogue:  0x{epilogue:08X}  (LDMIA SP!, {{...PC}})")
        else:
            print(f"  epilogue: not found within 0x400 bytes forward")
        print()

    target = va
    print(f"=== BL callers of 0x{target:08X} ===")
    callers = find_callers(arm9, target)
    for c in callers:
        print(f"  0x{c:08X}")
    print(f"  Total callers: {len(callers)}")

    # Also try callers of nearby addresses (common for internal jumps/renderer tail calls)
    print()
    print("=== BL callers of nearby VAs (for comparison) ===")
    for d in [-0x10, -0x8, -0x4, 0x4, 0x8, 0x10, 0x20, 0x40, 0x80, 0x100]:
        nva = target + d
        c = find_callers(arm9, nva)
        if c:
            print(f"  target VA=0x{nva:08X}: {len(c)} callers")
            for x in c[:5]:
                print(f"    0x{x:08X}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
