"""Offline test for Hook 10 (date on the profile page), under unicorn.

Runs the hook from its site for every month, day and weekday and checks the three
sprites: right art, in order, not overlapping, centred; the spare digit hidden; the
registers the caller relies on kept; nothing else written.

Needs: pip install keystone-engine unicorn
Run:   python src/test_profile_date_hook.py   (exit 0 when every case passes)
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_MEM_WRITE, UC_MODE_ARM  # noqa: E402
from unicorn import arm_const as ac  # noqa: E402

import build_boot_hook as bbh  # noqa: E402

MONTH_TILE, DAY_TILE, CX, GAPS = 1562, 1658, 424, (8, 6)
MONTH_W, WEEK_W = (55, 58, 57), (25, 21, 25, 22, 14, 19, 23)
DAY_W = tuple(13 + (d > 9) * 7 + d % 3 for d in range(1, 32))
STACK = 0x02200000
KEEP = {ac.UC_ARM_REG_R5: 5, ac.UC_ARM_REG_R6: 6, ac.UC_ARM_REG_R7: 7, ac.UC_ARM_REG_R8: 8,
        ac.UC_ARM_REG_R9: 9, ac.UC_ARM_REG_R10: 10, ac.UC_ARM_REG_R11: 11,
        ac.UC_ARM_REG_SP: STACK - 0x100}


def obj(n):
    return bbh.SCHED_OBJS + n * 0x84


def main() -> int:
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    for base, size in ((0x02053000, 0x1000), (0x021AF000, 0x10000), (0x023C0000, 0x10000),
                       (STACK - 0x1000, 0x1000)):
        mu.mem_map(base, size)
    mu.mem_write(bbh.PROFILE_DATE_SITE,
                 struct.pack("<I", bbh.arm_branch(bbh.PROFILE_DATE_SITE, bbh.PROFILE_DATE_HOOK_ADDR)))
    mu.mem_write(bbh.PROFILE_DATE_HOOK_ADDR, bbh.assemble_profile_date_hook())
    mu.mem_write(bbh.PROFILE_DATE_DATA, struct.pack("<8s3H2B", bbh.PROFILE_DATE_MAGIC, MONTH_TILE,
                 DAY_TILE, CX, *GAPS) + bytes(MONTH_W) + b"\0" + bytes(WEEK_W) + b"\0\0" + bytes(DAY_W))
    writes = []
    mu.hook_add(UC_HOOK_MEM_WRITE, lambda m, a, addr, size, v, u: writes.append(addr))
    allowed = {obj(59) + 8, obj(56) + 8, obj(58) + 8, obj(57) + 0x10,
               *(obj(n) + 0xE for n in (56, 58, 59)),
               *(bbh.SCHED_FRAMES + f * 16 + o for f in (58, 59) for o in (4, 8, 10))}
    bad = cases = 0
    for m in range(3):
        for d in range(1, 32):
            for wd in range(7):
                cases += 1
                writes.clear()
                mu.mem_write(bbh.DATE_BOX_DATE + 0xFE, bytes((m, d - 1)))
                for n in range(56, 60):
                    mu.mem_write(obj(n), b"\0" * 0x84)
                    mu.mem_write(obj(n) + 0x10, struct.pack("<h", 128 * 16))
                for reg, val in KEEP.items():
                    mu.reg_write(reg, val)
                mu.reg_write(ac.UC_ARM_REG_R0, obj(59) + 8 - 0x74)
                mu.reg_write(ac.UC_ARM_REG_R1, 0x33 + wd)
                mu.emu_start(bbh.PROFILE_DATE_SITE, bbh.PROFILE_DATE_RETURN, count=1000)

                def half(addr):
                    return struct.unpack("<H", mu.mem_read(addr, 2))[0]

                frame = {n: half(obj(n) + 8) for n in (56, 58, 59)}
                # ink left edge: sprite middle - half its width + 3
                left = {n: half(obj(n) + 0xE) / 16 - w / 2 + 3 for n, w in ((56, 64), (59, 32), (58, 32))}
                rec = [struct.unpack("<3H", bytes(mu.mem_read(bbh.SCHED_FRAMES + f * 16 + 4, 2))
                                     + bytes(mu.mem_read(bbh.SCHED_FRAMES + f * 16 + 8, 4))) for f in (58, 59)]
                a, b, c = MONTH_W[m], WEEK_W[wd], DAY_W[d - 1]
                total = a + b + c + sum(GAPS)
                ok = (mu.reg_read(ac.UC_ARM_REG_PC) == bbh.PROFILE_DATE_RETURN
                      and all(mu.reg_read(r) == v for r, v in KEEP.items())
                      and frame == {56: 58, 58: 59, 59: 0x33 + wd}
                      and rec == [(MONTH_TILE + 32 * m, 0x4000, 0xC000), (DAY_TILE + 8 * (d - 1), 0x4000, 0x8000)]
                      and left[56] == CX - total // 2 and left[59] == left[56] + a + GAPS[0]
                      and left[58] == left[59] + b + GAPS[1] and half(obj(57) + 0x10) == 0
                      and {w for w in writes if not STACK - 0x1000 <= w < STACK} == allowed)
                if not ok:
                    bad += 1
                    if bad < 4:
                        print("FAIL", m + 1, d, wd, frame, left, rec)
    print(f"OK: all {cases} dates passed" if not bad else f"FAIL: {bad} of {cases} dates")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
