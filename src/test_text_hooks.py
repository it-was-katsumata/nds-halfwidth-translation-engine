"""Offline test for Hooks 1-4 and their shared loader/lookup, under unicorn.

Runs each hook as the FIRST one to fire, checks that the two files load once,
that pointers are remapped, and that every register the game relies on
survives. Needs: pip install keystone-engine unicorn
Run: python src/test_text_hooks.py   (exit 0 when every case passes)
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_ARM  # noqa: E402
from unicorn import arm_const as ac  # noqa: E402

import build_boot_hook as bbh  # noqa: E402
import patch_layout as pl  # noqa: E402

LO, HI = bbh.REGION_START, bbh.REGION_END
KEYS = [LO, LO + 1, 0x02074A00, 0x020DE71C, HI - 1]
PAIRS = [(k, pl.SCRIPT_REGION_BASE + 0x10 * (i + 1)) for i, k in enumerate(KEYS)]
BANK = bytes(range(256)) * 5
REMAP = struct.pack("<I", len(PAIRS)) + b"".join(struct.pack("<II", *p) for p in PAIRS)
FILES = {b"/sou/script_en.bin": BANK, b"/sou/script_remap.bin": REMAP}
HEAP, STRUCT, SP = 0x02200000, 0x02210000, 0x0227F000
REGS = [getattr(ac, f"UC_ARM_REG_R{i}") for i in range(13)]
# hook address -> (return address, registers its replayed push stores, args kept)
HOOKS = {
    bbh.HOOK_ADDR: (bbh.SCRIPT_LAUNCH_NEXT, [4, 5, 6, 14], [1]),
    bbh.TRANSLATE_HOOK_ADDR: (bbh.TRANSLATE_SCRIPT_NEXT, [*range(3, 12), 14], []),
    bbh.TEXT_RENDER_HOOK_ADDR: (bbh.TEXT_RENDER_NEXT, [*range(4, 12), 14], [1, 2, 3]),
    bbh.CARD_GAME_HOOK_ADDR: (bbh.CARD_GAME_NEXT, [3, 14], []),
}


class Machine:
    def __init__(self, missing: tuple[bytes, ...] = (), trace: bool = False):
        self.mu = mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        mu.mem_map(0x02000000, 0x400000)
        mu.mem_write(0x02300000, b"\xA5" * 0x100000)          # RAM is not zeroed at boot
        parts = bbh.assemble_text_hooks(trace)
        parts[pl.XLAT_ADDR] = bbh.assemble_xlat(len(BANK), len(REMAP), trace)
        for a, b in parts.items():
            mu.mem_write(a, b)
        self.opened, self.freed, self.missing = [], [], missing
        for a in (bbh.NITROFS_OPEN_READ_ALLOC, bbh.MEM_FREE):
            mu.mem_write(a, struct.pack("<I", 0xE12FFF1E))       # bx lr
            mu.hook_add(UC_HOOK_CODE, self._stub, begin=a, end=a)

    def _stub(self, mu, addr, _size, _data):
        r0 = mu.reg_read(REGS[0])
        assert mu.reg_read(ac.UC_ARM_REG_SP) % 8 == 0, "stack not 8-byte aligned at a call"
        if addr == bbh.MEM_FREE:
            self.freed.append(r0)
        else:
            name = bytes(mu.mem_read(r0, 32)).split(b"\0")[0]
            size = mu.reg_read(REGS[2])
            assert (mu.reg_read(REGS[1]), mu.reg_read(REGS[3])) == (0, 0)
            assert size == len(FILES[name]), (name, size)
            self.opened.append(name)
        for r in (1, 2, 3, 12):                                 # a real call clobbers these
            mu.reg_write(REGS[r], 0xDEAD0000 + r)
        if addr != bbh.MEM_FREE:
            if name in self.missing:
                mu.reg_write(REGS[0], 0)
            else:
                mu.mem_write(HEAP, FILES[name])
                mu.reg_write(REGS[0], HEAP)

    def call(self, hook: int, ptr: int) -> int:
        """Enter `hook` as the game does; returns the text pointer it passes on."""
        mu = self.mu
        ret, pushed, kept = HOOKS[hook]
        before = {i: 0x11110000 + i for i in range(13)}
        card = hook == bbh.CARD_GAME_HOOK_ADDR
        if card:
            mu.mem_write(STRUCT, struct.pack("<III", 0x77, ptr, 0x88))
        before[0] = STRUCT if card else ptr
        for i, v in before.items():
            mu.reg_write(REGS[i], v)
        before[14] = 0x0202ABC0
        mu.reg_write(ac.UC_ARM_REG_LR, before[14])
        mu.reg_write(ac.UC_ARM_REG_SP, SP)
        mu.emu_start(hook, ret, count=200000)
        assert mu.reg_read(ac.UC_ARM_REG_PC) == ret, "did not return to the game"
        sp = mu.reg_read(ac.UC_ARM_REG_SP)
        assert sp == SP - 4 * len(pushed), "wrong stack depth"
        got = struct.unpack(f"<{len(pushed)}I", mu.mem_read(sp, 4 * len(pushed)))
        assert list(got) == [before[i] for i in pushed], "replayed push stored wrong values"
        for i in [*range(4, 12), *kept]:
            assert mu.reg_read(REGS[i]) == before[i], f"r{i} changed"
        if not card:
            return mu.reg_read(REGS[0])
        assert mu.reg_read(REGS[0]) == STRUCT, "struct pointer changed"
        a, out, b = struct.unpack("<III", mu.mem_read(STRUCT, 12))
        assert (a, b) == (0x77, 0x88), "struct neighbours changed"
        return out


def main() -> int:
    n = 0
    want = dict(PAIRS)
    probes = KEYS + [LO - 1, LO + 2, 0x020DE71D, HI, HI + 1, 0, 0x02200010,
                     pl.SCRIPT_REGION_BASE + 0x20]
    for trace in (False, True):
        for first in HOOKS:
            m = Machine(trace=trace)
            for hook in [first, *HOOKS]:
                for p in probes:
                    assert m.call(hook, p) == want.get(p, p), (hex(hook), hex(p)); n += 1
            assert m.opened == list(FILES), ("load count", m.opened)
            assert m.freed == [HEAP, HEAP], m.freed
            assert bytes(m.mu.mem_read(pl.SCRIPT_REGION_BASE, len(BANK))) == BANK
            assert bytes(m.mu.mem_read(pl.REMAP_BASE, len(REMAP))) == REMAP
            head = struct.unpack("<4I", m.mu.mem_read(pl.TRACE_BASE, 16))
            if trace:
                calls = len(probes) * (1 + (first == bbh.HOOK_ADDR))
                assert head == (16 * calls, bbh.TRACE_CAPACITY_BYTES, 0, bbh.TRACE_MAGIC), head
                e = struct.unpack("<4I", m.mu.mem_read(pl.TRACE_BASE + 16, 16))
                assert e == (probes[0], want[probes[0]], 0x11110001, 0), e
            else:
                assert head == (0xA5A5A5A5,) * 4, "release build wrote to the trace buffer"
    for missing in [(f,) for f in FILES] + [tuple(FILES)]:      # a load failure shows JP
        for first in HOOKS:
            m = Machine(missing)
            for p in probes * 2:
                assert m.call(first, p) == p; n += 1
            assert len(m.opened) <= 2, "kept retrying a missing file"
    print(f"OK: {n} hook calls")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
