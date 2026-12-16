"""Offline test for Hook 5 (half-width player name) under unicorn.

Assembles Hook 5 exactly as build_boot_hook.py does (same function), maps it
at NAME_COPY_HOOK_ADDR and runs it in ARM mode with r1 -> a name buffer,
r7 -> an output buffer and r5 = 0x90, stopping when execution reaches the
return address 0x02029DF0.

Needs: pip install keystone-engine unicorn
Run:   python src/test_name_hook.py   (exit 0 when every case passes)
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM  # noqa: E402
from unicorn.arm_const import (  # noqa: E402
    UC_ARM_REG_PC, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_CPSR,
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
    UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
    UC_ARM_REG_R12,
)

import build_boot_hook as bbh  # noqa: E402

HOOK = bbh.assemble_name_copy_hook()

# Memory layout for the emulated run.
CODE_PAGE = 0x02029000            # holds the original site + return address
HOOK_PAGE = bbh.NAME_COPY_HOOK_ADDR & ~0xFFF
SRC_BUF   = 0x02100000
DST_BUF   = 0x02101000
STACK_TOP = 0x02200000
GUARD     = 0xEE                  # pre-fill of the output buffer

PRESERVED = {
    "r4": (UC_ARM_REG_R4, 0x44444444), "r5": (UC_ARM_REG_R5, 0x00000090),
    "r6": (UC_ARM_REG_R6, 0x66666666), "r8": (UC_ARM_REG_R8, 0x88888888),
    "r9": (UC_ARM_REG_R9, 0x99999999), "r10": (UC_ARM_REG_R10, 0xAAAAAAAA),
    "r11": (UC_ARM_REG_R11, 0xBBBBBBBB), "sp": (UC_ARM_REG_SP, STACK_TOP - 0x100),
    "lr": (UC_ARM_REG_LR, 0x0202ABCD & ~1),
}


def run_hook(name: bytes) -> tuple[bytes, list[str]]:
    """Run Hook 5 on `name` (NUL appended); return (bytes written, problems)."""
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    for base in (CODE_PAGE, HOOK_PAGE, SRC_BUF, DST_BUF):
        mu.mem_map(base, 0x1000)
    mu.mem_map(STACK_TOP - 0x10000, 0x10000)

    # The patched site: `B hook` at 0x02029DC8, as build_patched_rom plants it.
    site_word = bbh.arm_branch(bbh.NAME_COPY_SITE, bbh.NAME_COPY_HOOK_ADDR)
    mu.mem_write(bbh.NAME_COPY_SITE, struct.pack("<I", site_word))
    mu.mem_write(bbh.NAME_COPY_HOOK_ADDR, HOOK)
    mu.mem_write(SRC_BUF, name + b"\x00" + b"\x55" * 32)   # junk after the NUL
    mu.mem_write(DST_BUF, bytes([GUARD]) * 0x100)

    for reg, val in PRESERVED.values():
        mu.reg_write(reg, val)
    for reg in (UC_ARM_REG_R0, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R12):
        mu.reg_write(reg, 0xDEADBEEF)
    mu.reg_write(UC_ARM_REG_R1, SRC_BUF)
    mu.reg_write(UC_ARM_REG_R7, DST_BUF)

    # Start at the patched site so the planted B is exercised too.
    mu.emu_start(bbh.NAME_COPY_SITE, bbh.NAME_COPY_RETURN, count=10_000)

    problems: list[str] = []
    pc = mu.reg_read(UC_ARM_REG_PC)
    if pc != bbh.NAME_COPY_RETURN:
        problems.append(f"stopped at pc=0x{pc:08x}, expected 0x{bbh.NAME_COPY_RETURN:08x}")
    if mu.reg_read(UC_ARM_REG_CPSR) & 0x20:
        problems.append("ended in Thumb state")
    for label, (reg, val) in PRESERVED.items():
        got = mu.reg_read(reg)
        if got != val:
            problems.append(f"{label} changed: 0x{val:08x} -> 0x{got:08x}")

    written = mu.reg_read(UC_ARM_REG_R7) - DST_BUF
    out = bytes(mu.mem_read(DST_BUF, 0x40))
    if not 0 <= written <= 16:
        problems.append(f"r7 advanced by {written}")
        written = max(0, min(written, 16))
    if out[written] != GUARD:
        problems.append(f"byte written past r7 (offset {written} = 0x{out[written]:02x})")
    return out[:written], problems


def fw(text: str) -> bytes:
    """Encode ASCII letters as the game's full-width name bytes (page 0x93)."""
    out = bytearray()
    for ch in text:
        if "A" <= ch <= "Z":
            out += bytes([0x93, 0x3B + ord(ch) - ord("A")])
        elif "a" <= ch <= "z":
            out += bytes([0x93, 0x55 + ord(ch) - ord("a")])
        else:
            raise ValueError(ch)
    return bytes(out)


def hw(text: str) -> bytes:
    """Expected half-width output (page 0x90, cell = ASCII)."""
    return b"".join(bytes([0x90, ord(ch)]) for ch in text)


CASES: list[tuple[str, bytes, bytes]] = [
    ("Kana", bytes.fromhex("93 45 93 55 93 62 93 55"),
     bytes.fromhex("90 4B 90 61 90 6E 90 61")),
    ("empty name writes nothing", b"", b""),
    ("8 letters, no NUL before the limit", fw("Abcdefgh"), hw("Abcdefgh")),
    ("limit: 9th letter is dropped", fw("ABCDEFGHI"), hw("ABCDEFGH")),
    ("non-letter 0x93 cell passes through", bytes.fromhex("9320933A936F") + fw("K"),
     bytes.fromhex("9320933A936F") + hw("K")),
    ("other pages pass through (kana etc.)", bytes.fromhex("9110922B9055") + fw("a"),
     bytes.fromhex("9110922B9055") + hw("a")),
    ("0x93 as a cell of another page is not a page byte",
     bytes.fromhex("9193") + fw("Z"), bytes.fromhex("9193") + hw("Z")),
    ("single non-page byte passes through", b"\x41" + fw("B"), b"\x41" + hw("B")),
    ("pair never split at the limit", b"\x01" + fw("ABCDEFGH"), b"\x01" + hw("ABCDEFG")),
    ("page byte right before NUL copied alone", fw("Ab") + b"\x93", hw("Ab") + b"\x93"),
    ("kana-only 16-byte name unchanged", bytes.fromhex("91109111911291139114911591169117"),
     bytes.fromhex("91109111911291139114911591169117")),
]

# Every letter, in names of at most 8 letters.
UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
LOWER = UPPER.lower()
for alphabet in (UPPER, LOWER):
    for i in range(0, 26, 8):
        chunk = alphabet[i:i + 8]
        CASES.append((f"letters {chunk}", fw(chunk), hw(chunk)))


def main() -> int:
    print(f"Hook 5 at 0x{bbh.NAME_COPY_HOOK_ADDR:08x}: {len(HOOK)} bytes; "
          f"site word 0x{bbh.arm_branch(bbh.NAME_COPY_SITE, bbh.NAME_COPY_HOOK_ADDR):08x}")
    failed = 0
    for label, name, expected in CASES:
        got, problems = run_hook(name)
        if got != expected:
            problems.insert(0, f"wrote {got.hex(' ')} expected {expected.hex(' ')}")
        mark = "PASS" if not problems else "FAIL"
        print(f"  [{mark}] {label}: {got.hex(' ') or '(nothing)'}")
        for p in problems:
            print(f"         {p}")
        failed += bool(problems)
    print()
    if failed:
        print(f"FAILED: {failed} of {len(CASES)} cases")
        return 1
    print(f"OK: all {len(CASES)} cases passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
