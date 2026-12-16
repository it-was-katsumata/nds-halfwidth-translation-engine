"""Offline test for Hook 6 (half-width player name in the speaker name tag).

Assembles Hook 6 exactly as build_boot_hook.py does, plants the `BL hook 6`
at 0x02029B64 like build_patched_rom.py, and runs from that site under
unicorn until execution reaches the text renderer at 0x0202603C.

Needs: pip install keystone-engine unicorn
Run:   python src/test_name_tag_hook.py   (exit 0 when every case passes)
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
    UC_ARM_REG_R8,
)

import build_boot_hook as bbh  # noqa: E402

HOOK = bbh.assemble_name_tag_hook()
STACK_TOP = 0x02200000
OTHER_BUF = 0x02100000            # a non-player string (must pass through)

PRESERVED = {
    "r1": (UC_ARM_REG_R1, 0x021C2880), "r2": (UC_ARM_REG_R2, 0x00000000),
    "r3": (UC_ARM_REG_R3, 0x00002D02), "r4": (UC_ARM_REG_R4, 0x44444444),
    "r5": (UC_ARM_REG_R5, 0x55555555), "r6": (UC_ARM_REG_R6, 0x66666666),
    "r7": (UC_ARM_REG_R7, 0x77777777), "r8": (UC_ARM_REG_R8, 0x88888888),
    "sp": (UC_ARM_REG_SP, STACK_TOP - 0x100),
}


def fw(text: str) -> bytes:
    """Full-width encoding the game stores the player's name in."""
    out = b""
    for c in text:
        out += bytes([0x93, 0x3B + ord(c) - 65 if c.isupper() else 0x55 + ord(c) - 97])
    return out


def hw(text: str) -> bytes:
    return b"".join(bytes([0x90, ord(c)]) for c in text)


def run(ptr: int, name: bytes) -> tuple[int, bytes, list[str]]:
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    for base in (0x02026000, 0x02029000, 0x0206A000, 0x021BC000, OTHER_BUF):
        mu.mem_map(base, 0x1000)
    mu.mem_map(0x023C0000, 0x2000)
    mu.mem_map(STACK_TOP - 0x10000, 0x10000)
    site = bbh.arm_bl(bbh.NAME_TAG_SITE, bbh.NAME_TAG_HOOK_ADDR)
    mu.mem_write(bbh.NAME_TAG_SITE, struct.pack("<I", site))
    mu.mem_write(bbh.NAME_TAG_HOOK_ADDR, HOOK)
    mu.mem_write(bbh.NAME_TAG_SCRATCH, b"\xEE" * 32)
    mu.mem_write(ptr, name + b"\x00" + b"\x55" * 16)
    for reg, val in PRESERVED.values():
        mu.reg_write(reg, val)
    mu.reg_write(UC_ARM_REG_R0, ptr)
    mu.emu_start(bbh.NAME_TAG_SITE, bbh.NAME_TAG_TARGET, count=10_000)
    problems = []
    if mu.reg_read(UC_ARM_REG_PC) != bbh.NAME_TAG_TARGET:
        problems.append(f"stopped at 0x{mu.reg_read(UC_ARM_REG_PC):08x}")
    if mu.reg_read(UC_ARM_REG_CPSR) & 0x20:
        problems.append("ended in Thumb state")
    if mu.reg_read(UC_ARM_REG_LR) != bbh.NAME_TAG_SITE + 4:
        problems.append(f"lr = 0x{mu.reg_read(UC_ARM_REG_LR):08x}, expected 0x{bbh.NAME_TAG_SITE + 4:08x}")
    for label, (reg, val) in PRESERVED.items():
        if mu.reg_read(reg) != val:
            problems.append(f"{label} changed: 0x{mu.reg_read(reg):08x}")
    r0 = mu.reg_read(UC_ARM_REG_R0)
    scratch = bytes(mu.mem_read(bbh.NAME_TAG_SCRATCH, 32))
    return r0, scratch, problems


def main() -> int:
    failures = 0
    def check(label, ok, detail=""):
        nonlocal failures
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f": {detail}" if detail and not ok else ""))
        failures += not ok

    for buf in bbh.NAME_TAG_BUFFERS:
        for name in ("Kana", "Christie", "AZaz"):
            r0, scratch, probs = run(buf, fw(name))
            want = hw(name) + b"\x00"
            check(f"0x{buf:08x} {name!r} -> scratch half-width",
                  not probs and r0 == bbh.NAME_TAG_SCRATCH and scratch[:len(want)] == want,
                  f"r0=0x{r0:08x} scratch={scratch[:len(want)].hex(' ')} {probs}")
    # Kana (single byte) and a non-letter 0x93 cell pass through unchanged.
    mixed = b"\x45\x46" + b"\x93\x20" + fw("Ab")
    r0, scratch, probs = run(bbh.NAME_TAG_BUFFERS[0], mixed)
    want = b"\x45\x46\x93\x20" + hw("Ab") + b"\x00"
    check("non-letters pass through", not probs and scratch[:len(want)] == want, scratch.hex(" "))
    # Other speakers' names: pointer and memory untouched.
    r0, scratch, probs = run(OTHER_BUF, fw("Ren"))
    check("other pointer passes through untouched",
          not probs and r0 == OTHER_BUF and scratch == b"\xEE" * 32, f"r0=0x{r0:08x} {probs}")
    # Empty name.
    r0, scratch, probs = run(bbh.NAME_TAG_BUFFERS[1], b"")
    check("empty name -> empty string", not probs and scratch[0] == 0, scratch.hex(" "))
    print("OK: all cases passed" if not failures else f"FAIL: {failures} case(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
