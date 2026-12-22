"""Offline tests for Hook 7 (Schedule tab), Hook 8 (date box) and Hook 9 (price), under unicorn.

Hook 7: every day and weekday; the two sprites show the right art and are centred.
Hook 8: every month, day and weekday, on both screens; the picture in video memory is
compared with one composed here. A HUD that is not on screen must not be drawn.
Hook 9: " yen" is written behind the digits.
Registers the game still needs must survive, and nothing else may be written.

Needs: pip install keystone-engine unicorn
Run:   python src/test_date_price_hooks.py   (exit 0 when every case passes)
"""
from __future__ import annotations

import random
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_MEM_WRITE, UC_MODE_ARM  # noqa: E402
from unicorn import arm_const as ac  # noqa: E402

import build_boot_hook as bbh  # noqa: E402

STACK = 0x02200000
SP = STACK - 0x100
R = [getattr(ac, f"UC_ARM_REG_R{i}") for i in range(13)]


def machine(*areas) -> tuple[Uc, list[int]]:
    """An emulator with *areas* (address, size) mapped, and the list of written addresses."""
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    for base, size in ((0x023C0000, 0x10000), (STACK - 0x1000, 0x1000), *areas):
        mu.mem_map(base, size)
    writes: list[int] = []

    def on_write(m, access, addr, size, value, user):
        if not STACK - 0x1000 <= addr < STACK:
            writes.extend(range(addr, addr + size))
    mu.hook_add(UC_HOOK_MEM_WRITE, on_write)
    return mu, writes


def plant(mu: Uc, site: int, hook: int, code: bytes) -> None:
    mu.mem_write(site, struct.pack("<I", bbh.arm_branch(site, hook)))
    mu.mem_write(hook, code)


def half(mu: Uc, addr: int) -> int:
    return struct.unpack("<H", mu.mem_read(addr, 2))[0]


def obj(n: int) -> int:
    return bbh.SCHED_OBJS + n * 0x84


def test_sched_tab() -> list[str]:
    day_tile, week_tile, cx, gap = 148, 396, 62, 4
    day_w = [0] + [17 + d % 11 for d in range(1, 32)]
    week_w = [30, 27, 24, 28, 25, 17, 21]
    mu, writes = machine((0x02038000, 0x1000), (0x021AF000, 0x10000))
    plant(mu, bbh.SCHED_TAB_SITE, bbh.SCHED_TAB_HOOK_ADDR, bbh.assemble_sched_tab_hook())
    mu.mem_write(bbh.SCHED_TAB_DATA, struct.pack("<8s4H", bbh.SCHED_TAB_MAGIC, day_tile, week_tile,
                                                 cx, gap) + bytes(day_w) + bytes(week_w))
    frames = bbh.SCHED_FRAMES
    allowed = {a + k for a in (*(frames + f * 16 + o for f in (13, 20) for o in (4, 8, 10)),
                               *(obj(n) + o for n in (5, 6) for o in (8, 0xE, 0x10))) for k in (0, 1)}
    bad = []
    for day in range(1, 32):
        for wd in range(7):
            writes.clear()
            keep = {2: 0x22, 6: 0x66, 7: 0x77, 8: 0x88, 9: 0x99, 10: 0xAA, 11: 0xBB}
            for r, v in keep.items():
                mu.reg_write(R[r], v)
            mu.reg_write(ac.UC_ARM_REG_SP, SP)
            mu.reg_write(R[0], day)
            mu.reg_write(R[5], 100 + wd)        # the replaced instruction: r1 = r5 - r1
            mu.reg_write(R[1], 100)
            mu.emu_start(bbh.SCHED_TAB_SITE, bbh.SCHED_TAB_RETURN, count=1000)
            left = cx - (day_w[day] + week_w[wd] + gap) // 2
            rec = [tuple(half(mu, frames + f * 16 + o) for o in (4, 8, 10)) for f in (13, 20)]
            pos = [tuple(half(mu, obj(n) + o) for o in (8, 0xE, 0x10)) for n in (5, 6)]
            ok = (mu.reg_read(ac.UC_ARM_REG_PC) == bbh.SCHED_TAB_RETURN
                  and mu.reg_read(ac.UC_ARM_REG_SP) == SP
                  and mu.reg_read(R[0]) == bbh.SCHED_TAB_R0_LITERAL + 0xE00
                  and all(mu.reg_read(R[r]) == v for r, v in keep.items())
                  and rec == [(day_tile + 8 * (day - 1), 0x4000, 0x8000),
                              (week_tile + 8 * wd, 0x4000, 0x8000)]
                  and pos == [(13, (left + week_w[wd] + gap + 16) * 16, 320), (20, (left + 16) * 16, 320)]
                  and set(writes) == allowed)
            if not ok:
                bad.append(f"day {day} weekday {wd}: {rec} {pos}")
    return bad


def test_date_box() -> list[str]:
    rng = random.Random(7)
    cx, gaps = 66, (6, 4)
    month_w, week_w, day_w = [51, 54, 56], [24, 21, 25, 25, 14, 19, 22], [0] + [12 + d % 9 for d in range(1, 32)]

    def piece(w, width):
        """rows of palette indices, ink only in the first *width* columns"""
        return [[rng.choice((0, 0, 1, 5, 9)) if x < width else 0 for x in range(w)] for _ in range(16)]

    def pack(rows):
        return b"".join(bytes(r[x] | r[x + 1] << 4 for x in range(0, len(r), 2)) for r in rows)
    months, weeks = [piece(64, w) for w in month_w], [piece(32, w) for w in week_w]
    days = [piece(32, w) for w in day_w]
    strip = bytes(rng.randrange(256) for _ in range(1024))
    data = (struct.pack("<8s4H", bbh.DATE_BOX_MAGIC, cx, *gaps, 0) + bytes(month_w) + b"\0"
            + bytes(week_w) + b"\0" + bytes(day_w)).ljust(64, b"\0") + strip
    data += b"".join(map(pack, months)) + b"".join(map(pack, weeks)) + b"".join(map(pack, days))
    assert len(data) == bbh.DATE_BOX_DATA_SIZE

    mu, writes = machine((0x02034000, 0x1000), (0x021AF000, 0x10000), (0x04000000, 0x1000),
                         (bbh.OBJ_VRAM_MAIN, 0x20000), (bbh.OBJ_VRAM_SUB, 0x20000))
    plant(mu, bbh.DATE_BOX_SITE, bbh.DATE_BOX_HOOK_ADDR, bbh.assemble_date_box_hook())
    mu.mem_write(bbh.DATE_BOX_DATA, data)
    first, frame_base, sheet, weekday_store, back = 40, 30, 74, 0x021B8000, 0x02034800
    mu.mem_write(bbh.DATE_BOX_OBJ_BASE_IDX, struct.pack("<h", first))
    mu.mem_write(bbh.DATE_BOX_FRAME_BASE, struct.pack("<h", frame_base))
    mu.mem_write(bbh.SCHED_FRAMES + (frame_base + 1) * 16 + 4, struct.pack("<H", sheet + 128))
    hidden = [obj(first + k) + 0x10 for k in (0, 1, 2, 8)]
    saved = [0x44, 0x55, 0x66, 0x77, 0x88, 0x99, 0xAA]

    def expected(m, d, wd):
        out = bytearray(strip)
        x0 = cx - (month_w[m] + week_w[wd] + day_w[d] + sum(gaps)) // 2
        for art, x in ((months[m], x0), (weeks[wd], x0 + month_w[m] + gaps[0]),
                       (days[d], x0 + month_w[m] + gaps[0] + week_w[wd] + gaps[1])):
            for y, row in enumerate(art):
                for dx, v in enumerate(row):
                    px = x + dx
                    if v and px < 128:
                        at = ((y >> 3) + (px >> 6) * 2) * 256 + ((px & 63) >> 3) * 32 + (y & 7) * 4 + ((px & 7) >> 1)
                        out[at] = out[at] & 0x0F | v << 4 if px & 1 else out[at] & 0xF0 | v
        return bytes(out)

    bad = []
    cases = [(m, d, wd, True, (m + d + wd) % 2) for m in range(3) for d in range(1, 32) for wd in range(7)]
    cases += [(0, 1, 0, False, 0), (2, 31, 6, False, 1)]
    for m, d, wd, alive, main in cases:
        writes.clear()
        vram = (bbh.OBJ_VRAM_MAIN if main else bbh.OBJ_VRAM_SUB) + sheet * 32
        blocks = [vram + b * 32 for b in (0, 8, 64, 72)]
        for b in blocks:
            mu.mem_write(b, b"\xEE" * 256)
        mu.mem_write(0x04000304, struct.pack("<H", 0x8000 * main))
        mu.mem_write(bbh.DATE_BOX_DATE + 0xFE, bytes((m, d - 1)))
        mu.mem_write(obj(first), struct.pack("<I", 0x100 | alive))
        for a in hidden:
            mu.mem_write(a, b"\x80\x01")
        mu.mem_write(SP, struct.pack("<8I", *saved, back))
        mu.reg_write(ac.UC_ARM_REG_SP, SP)
        mu.reg_write(R[11], 0xBB)
        mu.reg_write(R[4], wd)
        mu.reg_write(R[0], weekday_store)
        mu.reg_write(R[2], 8)
        mu.reg_write(R[1], 51 + wd)
        mu.emu_start(bbh.DATE_BOX_SITE, back, count=400_000)
        want = expected(m, d, wd) if alive else b"\xEE" * 1024
        got = b"".join(bytes(mu.mem_read(b, 256)) for b in blocks)
        touched = {weekday_store + 8, weekday_store + 9}
        if alive:
            touched |= {a + k for a in hidden for k in (0, 1)}
            touched |= set(range(bbh.DATE_BOX_BUF, bbh.DATE_BOX_BUF + 1024))
            touched |= {b + k for b in blocks for k in range(256)}
        ok = (mu.reg_read(ac.UC_ARM_REG_PC) == back and got == want
              and mu.reg_read(ac.UC_ARM_REG_SP) == SP + 32 and mu.reg_read(R[11]) == 0xBB
              and [mu.reg_read(R[r]) for r in range(4, 11)] == saved
              and half(mu, weekday_store + 8) == 51 + wd
              and all(half(mu, a) == (0 if alive else 0x180) for a in hidden)
              and set(writes) == touched)
        if not ok:
            bad.append(f"month {m + 1} day {d} weekday {wd} alive {alive} main {main}")
    return bad


def test_price_yen() -> list[str]:
    mu, writes = machine((0x02035000, 0x1000), (0x02100000, 0x1000))
    plant(mu, bbh.PRICE_YEN_SITE, bbh.PRICE_YEN_HOOK_ADDR, bbh.assemble_price_yen_hook())
    keep = {r: 0x1000 + r for r in range(12) if r != 8}
    for r, v in keep.items():
        mu.reg_write(R[r], v)
    mu.reg_write(R[8], 0x02100010)
    mu.reg_write(ac.UC_ARM_REG_SP, SP)
    mu.emu_start(bbh.PRICE_YEN_SITE, bbh.PRICE_YEN_RETURN, count=100)
    ok = (mu.reg_read(ac.UC_ARM_REG_PC) == bbh.PRICE_YEN_RETURN
          and bytes(mu.mem_read(0x02100010, 5)) == b" yen\0" and mu.reg_read(R[8]) == 0x02100010
          and all(mu.reg_read(R[r]) == v for r, v in keep.items())
          and set(writes) == set(range(0x02100010, 0x02100015)))
    return [] if ok else ["wrong text or registers"]


def main() -> int:
    failed = 0
    for name, test in (("Hook 7, 217 dates", test_sched_tab), ("Hook 8, 653 cases", test_date_box),
                       ("Hook 9", test_price_yen)):
        bad = test()
        failed += bool(bad)
        print(f"  [{'FAIL' if bad else 'PASS'}] {name}" + "".join(f"\n      {b}" for b in bad[:4]))
    print("OK" if not failed else f"FAIL: {failed} of 3 hooks")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
