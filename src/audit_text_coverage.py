"""Find Japanese text the game can ask for that the patch does not translate.

The hooks look a text pointer up by its exact address, so a line stays Japanese when the
game asks for it at an address the remap lacks. This checks, on the original ARM9:
  1. every stored pointer to Japanese text;
  2. every message reached by walking the dialogue scripts down both sides of each branch.

A line whose row in translated_script.tsv has no English yet is only counted, so an
unfinished translation still builds. Run after relocate_script.py. Exit 1 when a line has
no row at all, or has English that the game would not find:
    python src/audit_text_coverage.py
"""
from __future__ import annotations

import bisect
import io
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from relocate_script import (  # noqa: E402
    ARM9_RAM_BASE as BASE, ARM9_ROM_OFF, CMD_2BYTE, ENC_TSV, OUT_MSG_REMAP_BIN,
    OUT_PTR_PATCHES, ROM_PATH, ROOT, parse_tsv, script_op_length,
)
from script_decoder import decode_bytes, load_encoding  # noqa: E402

TEXT_START, TEXT_END = 0x02065880, 0x020EADF9
SCRIPT_START = 0x02084380           # dialogue scripts; tables and font data lie below
# Pointers to Japanese that is meant to stay, or that is not text.
KEEP = {
    0x0207798C: "copyright line",
    0x020E9168: "hiragana keyboard", 0x020E9258: "katakana keyboard",
    # lines of the developers' effects test script
    0x020BB909: "test", 0x020BB9B0: "test", 0x020BBE4E: "test", 0x020BBEA0: "test",
    0x020BC01E: "test",
}


class Audit:
    def __init__(self):
        rom = ROM_PATH.read_bytes()
        size = struct.unpack_from("<I", rom, 0x2C)[0]
        self.arm = rom[ARM9_ROM_OFF:ARM9_ROM_OFF + size]
        self.enc = load_encoding(ENC_TSV)
        raw = OUT_MSG_REMAP_BIN.read_bytes()
        self.remap = {struct.unpack_from("<I", raw, 4 + 8 * i)[0]
                      for i in range(struct.unpack_from("<I", raw)[0])}
        raw = OUT_PTR_PATCHES.read_bytes()
        self.patched = {BASE + struct.unpack_from("<I", raw, 4 + 8 * i)[0]
                        for i in range(struct.unpack_from("<I", raw)[0])}

        _, rows = parse_tsv(ROOT / "translation_data" / "translated_script.tsv")
        self.english = {int(r["ram_va"], 16): r.get("english", "").strip() for r in rows}
        self.rows = sorted(self.english)

    def untranslated(self, va):
        """True when the line has a row and that row has no English yet."""
        i = bisect.bisect_left(self.rows, va)
        j = bisect.bisect_left(self.rows, va + max(1, len(self.message(va))))
        return i < j and not any(self.english[r] for r in self.rows[i:j])

    def message(self, va):
        """The bytes of a message; a 0x00 that is a command's parameter does not end it."""
        a = p = va - BASE
        while p < len(self.arm) and self.arm[p] and p - a < 600:
            p += 2 if self.arm[p] in CMD_2BYTE else 1
        return self.arm[a:p]

    def japanese(self, va):
        """The decoded text when it is clean and holds Japanese, else None."""
        b = self.message(va)
        d = decode_bytes(b, 0, len(b), *self.enc)
        # text selects a glyph page before its first glyph
        i = 0
        while i < len(b) and b[i] < 0x10:
            i += 2 if b[i] in CMD_2BYTE else 1
        if i >= len(b) or not 0x90 <= b[i] <= 0x9F:
            return None
        if d.n_out_of_range or d.n_missing > 0.1 * d.n_resolved:
            return None
        n = sum(0x3040 <= ord(c) <= 0x30FF or 0x4E00 <= ord(c) <= 0x9FFF for c in d.text)
        return d.text.replace("\n", "/") if n >= 2 else None

    def pointers(self):
        for o in range(0, len(self.arm) - 3, 4):
            v = struct.unpack_from("<I", self.arm, o)[0]
            if TEXT_START <= v < TEXT_END and v % 4 == 0:
                yield BASE + o, v

    def stored_pointers(self):
        return [(v, f"pointer at 0x{slot:08x}", t) for slot, v in self.pointers()
                if v not in self.remap and slot not in self.patched and v not in KEEP
                and (t := self.japanese(v))]

    def is_text(self, va):
        b = self.arm[va - BASE:self.arm.index(0, va - BASE)]
        i = 0
        while i < len(b):
            if b[i] in CMD_2BYTE:
                i += 1
            elif b[i] >= 0xA0:
                return False
            i += 1
        return True

    def scripts(self):
        """Yield (message address, script address) for every message a script can show."""
        arm, seen = self.arm, set()
        starts = sorted({v for _, v in self.pointers()
                         if v >= SCRIPT_START and 0x10 <= arm[v - BASE] <= 0x16})
        for start in starts:
            todo = [start]
            while todo:
                va = todo.pop()
                while SCRIPT_START <= va < TEXT_END and va not in seen:
                    seen.add(va)
                    p = va - BASE
                    op = arm[p]
                    if op == 0:
                        va += 1
                    elif 0x10 <= op <= 0x16:
                        n = script_op_length(arm, p)
                        if op == 0x16 and n == 10:              # conditional: both sides
                            todo.append(va + 10 + (arm[p + 8] << 8 | arm[p + 9]))
                        elif op == 0x16 and n == 4:             # jump
                            n += arm[p + 2] << 8 | arm[p + 3]
                        va += n
                    elif not self.is_text(va):
                        break                                   # not a script after all
                    else:
                        yield va, start
                        va = BASE + arm.index(0, p) + 1

    def messages(self):
        self.n_messages = 0
        missing = []
        for va, start in self.scripts():
            self.n_messages += 1
            if va not in self.remap and va not in KEEP and (t := self.japanese(va)):
                missing.append((va, f"script 0x{start:08x}", t))
        return missing


def main() -> int:
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    a = Audit()
    found = {va: (va, source, text) for va, source, text in a.stored_pointers() + a.messages()}
    missing = [m for va, m in sorted(found.items()) if not a.untranslated(va)]
    print(f"Text coverage: {len(a.remap):,} addresses translated, "
          f"{a.n_messages:,} script messages walked")
    if len(found) > len(missing):
        print(f"  {len(found) - len(missing):,} lines have no English yet and stay Japanese")
    for va, source, text in missing:
        print(f"  NOT COVERED 0x{va:08x} ({source}): {text[:70]}")
    print(f"{'ERROR: ' + str(len(missing)) if missing else 'OK: no'} lines the data files miss")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
