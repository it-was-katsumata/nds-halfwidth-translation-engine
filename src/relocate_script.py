"""Produce a packed English text bank and sparse remap for the runtime hook.

Architecture: "JP control flow, EN text bank"
  - The dialog parser (Dialogue_Script_Parser @ 0x020409D0) walks the ORIGINAL
    JP bytecode for all control flow (opcodes 0x10-0x16, JUMP distances, etc.)
  - When it hits a text message (default case), it calls
    Translate_Script_To_TileIndices, which is hooked to redirect the pointer
    from the JP message address to the EN text bank address via binary search.
  - JP bytecode is unchanged: JUMP distances stay valid, no 16-bit overflow.

Outputs:
  translation_data/script_en.bin        -- packed EN text bank
                                     (CMD prefix + EN glyphs + null per message)
  translation_data/script_msg_remap.bin -- sorted (jp_va, en_va) pairs for the
                                     Translate hook's binary search
  translation_data/relocate_report.md   -- summary
  translation_data/relocate_cmd_report.tsv -- placeholder/CMD binding
                                     problems (header only when clean)

A character the game's font does not have stops the build too.

Every placeholder must bind to a JP value CMD of its type and every JP value
CMD in the message body must be used; otherwise the build stops with a
report.  Accepted exceptions go in translation_data/lint_allowlist.tsv
(see text_rules.load_allowlist); ``--warn-only`` builds anyway.

Usage::

    python src/relocate_script.py
    python src/relocate_script.py --out-dir scratch/ --warn-only
"""
from __future__ import annotations

import argparse
import bisect
import io
import re
import struct
import sys
from collections import Counter, deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from patch_layout import SCRIPT_REGION_BASE, check_sizes
from text_rules import (  # noqa: E402
    ALLOWLIST_TSV_NAME, NUMBER_CMDS, PARTNER_CMDS, PLACEHOLDER_CMDS, SHOP_MONEY_LINE,
    SCREEN_LAYOUT, SHOP_ORDER_RANGE, VALUE_CMDS,
    columns, is_allowed, load_allowlist, screen_kind,
)

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def _find_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "roms" / "YNAJA4_00.nds").is_file():
            return p
    return start


ROOT = _find_root(Path(__file__).resolve().parents[1])
ROM_PATH      = ROOT / "roms" / "YNAJA4_00.nds"
ENC_TSV       = ROOT / "docs" / "user_encoding.tsv"
WRAPPED_TSV   = ROOT / "translation_data" / "translated_wrapped.tsv"
SCRIPT_MAP    = ROOT / "translation_data" / "script_map.tsv"

OUT_BIN           = ROOT / "translation_data" / "script_en.bin"
OUT_MSG_REMAP_BIN = ROOT / "translation_data" / "script_msg_remap.bin"
OUT_REPORT_MD     = ROOT / "translation_data" / "relocate_report.md"
OUT_PTR_PATCHES   = ROOT / "translation_data" / "ptr_table_patches.bin"
OUT_CMD_REPORT    = ROOT / "translation_data" / "relocate_cmd_report.tsv"
ALLOWLIST_TSV     = ROOT / "translation_data" / ALLOWLIST_TSV_NAME

ARM9_ROM_OFF  = 0x4000
ARM9_RAM_BASE = 0x02000000
EN_TEXT_BANK_BASE = SCRIPT_REGION_BASE

# Narration/question pointer table read by FUN_0202b9d0.  Its pointers sit
# up to a few bytes before the message they render (leading 0x0A / CMDs).
NARR_TABLE_VA        = 0x02073680
FMT_CMDS             = frozenset({0x04, 0x09, 0x0B})  # layout CMDs, 2 bytes each
NARR_TABLE_LEN       = 182
NARR_TABLE_MAX_DELTA = 10

CMD_2BYTE = {0x01, 0x02, 0x03, 0x04, 0x05, 0x09, 0x0B}
CMD_1BYTE = {0x06, 0x07, 0x08, 0x0C, 0x0E, 0x0F, 0x0A, 0x0D}

# Status line of the work shift screen. FUN_0203da94 fills in 01 = weekday and
# 02 = "AM 00"; everything else is copied. The line goes through a 52-byte stack
# buffer and a 200 px strip (6 px a letter).
STATUS_TEMPLATES = {
    0x02082934: (b"\x01\x90 \x02:00  ", "Available"),      # 変更OK
    0x02082A70: (b"\x01\x90 \x02:00  ", "Off hours"),      # 時間外です
    0x02082944: (b"\x01\x90", " is a day off"),           # は、定休日です
}

PLACEHOLDER_RE = re.compile("|".join(re.escape(p) for p in PLACEHOLDER_CMDS))

ASCII_FALLBACKS = {
    "[": "(", "]": ")", "{": "(", "}": ")", "\\": "/", "`": "'",
    "…": ".",  "—": "-",  "–": "-",
    "‐": "-",  "‑": "-",
    "‘": "'",  "’": "'",  "‚": ",",  "‛": "'",
    "“": '"',  "”": '"',  "„": '"',
    " ": " ",  "·": ".",
    "á": "a", "à": "a", "â": "a", "ä": "a", "ã": "a",
    "é": "e", "è": "e", "ê": "e", "ë": "e",
    "í": "i", "ì": "i", "î": "i", "ï": "i",
    "ó": "o", "ò": "o", "ô": "o", "ö": "o", "õ": "o",
    "ú": "u", "ù": "u", "û": "u", "ü": "u",
    "ñ": "n", "ç": "c",
    "ā": "a", "ē": "e", "ī": "i", "ō": "o", "ū": "u",
    "Á": "A", "É": "E", "Í": "I", "Ó": "O", "Ú": "U",
    "□": "?",
    "♫": "~", "♡": "~",
    "♀": "F", "♂": "M",
    "\U0001F322": "'",
    "　": " ",
}


def load_ascii_inv() -> dict[str, int | tuple[int, int]]:
    """char -> cell byte (page 0x90) or (page, cell) tuple for other pages.

    Page 0x90 characters encode as a single cell byte (the leading 0x90
    page select is emitted once at the start of encode_english).  Characters
    on other pages encode as a two-byte (page_select, cell) pair.
    """
    # Special symbols on non-0x90 pages (Ghidra-verified from encoding table)
    MULTI_PAGE_CHARS: dict[str, tuple[int, int]] = {
        "♥": (0x97, 0x3B),
        "♪": (0x93, 0x84),
        "☆": (0x94, 0x10),
        "◇": (0x94, 0x11),
        "•": (0x95, 0x1D),        # the JP list bullet, at mid-height
        "★": (0x9B, 0x3E),
        "◎": (0x9B, 0x40),
        "\u3000": (0x92, 0x10),   # full-width space: the JP mail indent glyph
    }

    inv: dict[str, int | tuple[int, int]] = {}
    for ln in ENC_TSV.read_text(encoding="utf-8").splitlines():
        parts = ln.split("\t")
        if len(parts) < 2 or not parts[0].startswith("0x9"):
            continue
        cell = parts[0].strip().lower()
        if not cell.startswith("0x90."):
            continue
        raw = parts[1].rstrip("\r\n")
        if ((raw.startswith("[") and len(raw) > 1) or " / " in raw or " or " in raw or
                len(raw) != 1):
            continue
        cell_byte = int(cell.split(".")[1], 16)
        # A character's own ASCII cell wins over look-alikes listed earlier:
        # '.' is also at 0x15 (a raised JP-style dot), '"' at 0x1E (dakuten)
        # and '-' at 0x10. Those rendered as "hello·" in game.
        if cell_byte == ord(raw):
            inv[raw] = cell_byte
        else:
            inv.setdefault(raw, cell_byte)

    # Add multi-page characters (these override any page-0x90 fallback)
    for ch, page_cell in MULTI_PAGE_CHARS.items():
        inv[ch] = page_cell

    return inv


def fmt_cmds(cmds) -> str:
    return " ".join(bytes(c).hex(" ") for c in cmds) or "-"


def bind_placeholders(text: str, prefix_cmds: list[bytes],
                      body_cmds: list[tuple[int, int]],
                      ) -> tuple[bytes, list[tuple[int, int] | None],
                                 list[tuple[str, str]]]:
    """Bind each placeholder in *text*, in order, to a JP value CMD of its type.

    *prefix_cmds* are the message's leading CMDs (any kind, JP order, one
    ``bytes`` per CMD); *body_cmds* are the value CMDs (0x01/0x02/0x03/0x05)
    after them.  A placeholder takes the earliest unbound value CMD its type
    allows (``text_rules.PLACEHOLDER_CMDS``), prefix first — so a leading
    name CMD feeds the [NAME] instead of printing the name a second time.
    Non-value prefix CMDs (0x04/0x09/0x0B, 0x0A, ...) stay in the emitted
    prefix. An unbound value CMD is a problem in both places: in the prefix it
    prints its value in front of the text, in the body it is lost.

    Returns ``(prefix_bytes, one CMD or None per placeholder, problems)``,
    problems being ``(check_code, detail)`` pairs.
    """
    # (in_prefix, index, (cmd, param)) in JP order
    pool = [(True, i, tuple(c)) for i, c in enumerate(prefix_cmds) if c[0] in VALUE_CMDS]
    pool += [(False, i, c) for i, c in enumerate(body_cmds)]
    used: set[int] = set()
    bound: list[tuple[int, int] | None] = []
    problems: list[tuple[str, str]] = []
    for m in PLACEHOLDER_RE.finditer(text):
        ph = m.group(0)
        want = PLACEHOLDER_CMDS[ph]
        k = next((k for k, (_, _, c) in enumerate(pool)
                  if k not in used and c[0] in want), None)
        if k is None:
            left = [c for k2, (_, _, c) in enumerate(pool) if k2 not in used]
            if left:
                problems.append(("cmd_type_mismatch",
                                 f"{ph} needs CMD {'/'.join(f'{b:02x}' for b in sorted(want))}, "
                                 f"only {fmt_cmds(left)} left"))
            else:
                problems.append(("cmd_missing", f"{ph} has no JP value CMD left"))
            bound.append(None)
            continue
        used.add(k)
        bound.append(pool[k][2])

    used_prefix = {pool[k][1] for k in used if pool[k][0]}
    prefix = b"".join(c for i, c in enumerate(prefix_cmds) if i not in used_prefix)
    dropped = [c for k, (in_pfx, _, c) in enumerate(pool)
               if k not in used and not in_pfx]
    stray = [c for k, (in_pfx, _, c) in enumerate(pool) if k not in used and in_pfx]
    if stray:
        problems.append(("cmd_stray",
                         f"JP value CMD(s) {fmt_cmds(stray)} at the start would print a bare "
                         f"value in front of the English; use a placeholder for it"))
    if dropped:
        problems.append(("cmd_dropped",
                         f"JP value CMD(s) {fmt_cmds(dropped)} not used by any placeholder"))
    return prefix, bound, problems


def encode_english(text: str, inv: dict[str, int],
                   bound_cmds: list[tuple[int, int] | None] | None = None,
                   ) -> tuple[bytes, list[str]]:
    """English text -> game bytes. One leading 0x90 + one cell per char.

    Placeholders like ``[NAME]``, ``[TIME]`` emit the CMD pairs in
    *bound_cmds* (one entry per placeholder, in order — see
    ``bind_placeholders``); a placeholder without a CMD emits nothing.
    """
    text = text.replace("␤", "\n").replace("\\n", "\n")
    bound = list(bound_cmds) if bound_cmds else []
    n_placeholders = 0

    out = bytearray()
    out.append(0x90)
    unmapped: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        # Check for placeholder
        if ch == "[":
            m = PLACEHOLDER_RE.match(text, i)
            if m:
                cmd = bound[n_placeholders] if n_placeholders < len(bound) else None
                n_placeholders += 1
                if cmd is not None:
                    cmd_byte, *param = cmd
                    # CMD 0x02 formats numbers using page-3 digit
                    # tiles which don't exist in the EN font.
                    # CMD 0x03 uses sprintf("%d") on page 0 (ASCII).
                    # Both read the same value; only output differs.
                    if cmd_byte == 0x02:
                        cmd_byte = 0x03
                    out.append(cmd_byte)
                    out.extend(param)
                i = m.end()
                continue
        if ch == "\n":
            out.append(0x0A)
            out.append(0x90)
            i += 1
            continue
        if ch in inv:
            val = inv[ch]
            if isinstance(val, tuple):
                out.append(val[0])   # page select
                out.append(val[1])   # cell byte
                out.append(0x90)     # restore page 0x90 for following ASCII
            else:
                out.append(val)
            i += 1
            continue
        sub = ASCII_FALLBACKS.get(ch)
        if sub and sub in inv:
            val = inv[sub]
            if isinstance(val, tuple):
                out.append(val[0])
                out.append(val[1])
                out.append(0x90)
            else:
                out.append(val)
            i += 1
            continue
        unmapped.append(ch)
        if "?" in inv:
            out.append(inv["?"])
        else:
            out.append(0x3F)
        i += 1
    return bytes(out), unmapped


def split_leading_cmds(orig: bytes) -> tuple[bytes, int]:
    """Walk leading CMD bytes (speaker name etc.) preserved verbatim."""
    n = sum(map(len, leading_cmd_list(orig)))
    return orig[:n], n


def script_op_length(region: bytes, pos: int) -> int:
    """Length of the script opcode (0x10-0x16) at *pos* ."""
    op = region[pos]
    end = len(region)
    if op == 0x10:
        return 4
    if op == 0x11:
        return op11_length(region, pos)
    if op == 0x12:
        p = pos + 1
        while p < end and region[p] != 0:
            p += 1
        return p + 1 - pos
    if op in (0x13, 0x14):
        return 1
    sub = region[pos + 1] if pos + 1 < end else 0
    if op == 0x15:
        return 2                    # waits; every sub-code moves on by 2
    return 4 if sub == 0x03 else 10 if sub == 0x00 else 2  # 0x16


def text_cmds(msg: bytes, start: int, stream_start: bool = True,
              ) -> list[tuple[int, int]]:
    """The 2-byte CMDs in a JP message from *start*, in order.

    Where a text stream begins — at *start* when *stream_start*, and after
    every 0x00 (the parser splits the message there) — script opcodes
    0x10-0x16 are skipped whole: a message boundary that overlaps the
    instruction before the text (``11 57 80 01 92 ...``) would otherwise
    make its payload bytes read as CMDs (``01 92``).
    """
    cmds: list[tuple[int, int]] = []
    pos = start
    while pos < len(msg):
        b = msg[pos]
        if stream_start and 0x10 <= b <= 0x16:
            pos += script_op_length(msg, pos)
            continue
        stream_start = False
        if b == 0x00:
            stream_start = True
            pos += 1
            continue
        if 0x90 <= b <= 0x9F:
            pos += 1
            continue
        if b in PARTNER_CMDS:
            cmds.append((b,))
            pos += 1
            continue
        if b in CMD_2BYTE and pos + 1 < len(msg):
            cmds.append((b, msg[pos + 1]))
            stream_start = msg[pos + 1] == 0x00
            pos += 2
            continue
        pos += 1
    return cmds


def leading_cmd_list(orig: bytes) -> list[bytes]:
    """The leading CMDs of a message, one ``bytes`` (1 or 2 long) per CMD."""
    cmds: list[bytes] = []
    pos = 0
    while pos < len(orig):
        b = orig[pos]
        if b in CMD_2BYTE:
            if pos + 1 >= len(orig):
                break
            cmds.append(orig[pos:pos + 2])
            pos += 2
            continue
        if b in CMD_1BYTE:
            cmds.append(orig[pos:pos + 1])
            pos += 1
            continue
        break
    return cmds


def parse_tsv(path: Path) -> tuple[list[str], list[dict]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    hdr = lines[0].split("\t")
    rows = [dict(zip(hdr, ln.split("\t"))) for ln in lines[1:] if ln.strip()]
    return hdr, rows


# ---------------------------------------------------------------------------
# Control-flow walker and bogus-start detection (needed to compute shifts)
# ---------------------------------------------------------------------------

def op11_length(region: bytes, pos: int) -> int:
    """Return the length in bytes of a 0x11 instruction at `pos`."""
    end = len(region)
    if pos + 1 >= end:
        return 2
    sub = region[pos + 1]

    if sub <= 0x40:
        return 4                    # two operand bytes (FUN_0204143C, default case)
    if 0x41 <= sub <= 0x48:
        return 5
    if 0x49 <= sub <= 0x4D:
        return 4
    if sub in (0x4E, 0x4F):
        return 2
    if 0x50 <= sub <= 0x52:
        return 4
    if sub in (0x53, 0x54):
        return 6

    if sub == 0x55:
        if pos + 2 >= end:
            return 2
        b2 = region[pos + 2]
        if b2 < 0x13:
            if b2 in (4, 5, 6, 0x0D, 0x0E, 0x0F):
                return 11
            return 7
        if b2 < 0x15:
            return 7
        if b2 == 0x15:
            return 9
        if b2 < 0x18:
            return 7
        if b2 < 0x19:
            return 8
        if b2 < 0x1E:
            offset_u8 = (b2 - 0x1A) & 0xFF
            return 11 if offset_u8 > 2 else 15
        if b2 < 0x20:
            if pos + 3 >= end:
                return 10
            return 10 + region[pos + 3]
        if b2 == 0x20:
            return 11
        if b2 < 0x22:
            return 11
        if b2 < 0x23:
            return 7
        if b2 < 0x24:
            return 9
        if b2 == 0x24:
            return 7
        return 3

    if sub in (0x56, 0x57):
        if pos + 2 >= end:
            return 2
        top = region[pos + 2] & 0xE0
        if top == 0x00:
            return 10 if sub == 0x57 else 5
        if top == 0x20:
            return 6
        if top == 0x40:
            if pos + 3 >= end:
                return 12
            b3 = region[pos + 3]
            return 16 if b3 in (0x0A, 0x0C, 0x0E, 0x0F) else 12
        if top in (0x60, 0x80, 0xA0):
            return 4
        return 5

    if sub == 0x58:
        return 4
    if sub == 0x5A:
        return 2
    if 0x59 <= sub <= 0x5C:
        return 6
    if sub == 0x5D:
        return 4
    if sub == 0x5E:
        return 7
    if sub == 0x5F:
        return 5
    if sub == 0x60:
        return 4
    if sub == 0x61:
        return 18
    if sub in (0x62, 0x63):
        return 4
    if sub in (0x64, 0x65):
        return 5
    return 4


def cf_walk_collect(region_bytes: bytes, msg_n_by_offset: dict[int, int],
                    entry_points: set[int]) -> tuple[set[int], list[tuple[int, int]]]:
    """Control-flow-aware walk. Returns (visited_positions, instr_ranges)."""
    visited: set[int] = set()
    instr_ranges: list[tuple[int, int]] = []
    queue: deque[int] = deque(entry_points)
    end = len(region_bytes)
    while queue:
        pos = queue.popleft()
        while 0 <= pos < end and pos not in visited:
            visited.add(pos)
            if pos in msg_n_by_offset:
                pos += msg_n_by_offset[pos]
                continue
            b = region_bytes[pos]
            if b == 0x00:
                pos += 1
                continue
            if 0x10 <= b <= 0x15:
                ln = script_op_length(region_bytes, pos)
                if b not in (0x12, 0x13, 0x14):
                    instr_ranges.append((pos, ln))
                pos += ln
                continue
            if b == 0x16:
                sub = region_bytes[pos + 1] if pos + 1 < end else 0
                if sub == 0x03:
                    if pos + 3 < end:
                        skip = struct.unpack_from(">h", region_bytes, pos + 2)[0]   # loops jump back
                        instr_ranges.append((pos, 4))
                        if pos + 4 < end and pos + 4 not in visited:
                            queue.append(pos + 4)
                        pos += skip + 4
                        if pos < 0:
                            break
                    else:
                        pos += 4
                elif sub == 0x00:
                    if pos + 9 < end:
                        skip = struct.unpack_from(">h", region_bytes, pos + 8)[0]
                        false_tgt = pos + 10 + skip
                        if 0 <= false_tgt < end and false_tgt not in visited:
                            queue.append(false_tgt)
                    instr_ranges.append((pos, 10))
                    pos += 10
                else:
                    pos += 2
                continue
            p = pos
            while p < end and region_bytes[p] != 0:
                p += 2 if region_bytes[p] in CMD_2BYTE else 1   # a parameter can be 00
            pos = p + 1
    return visited, instr_ranges


def find_bogus_msg_starts(region_bytes: bytes, msg_n_by_offset: dict[int, int],
                          arm9: bytes, arm9_size: int,
                          region_start_arm9_off: int,
                          region_end_arm9_off: int,
                          region_start_va: int,
                          region_end_va: int) -> dict[int, int]:
    """Return {msg_start_offset: shift} for messages inside a control instruction.

    ``shift`` = number of bytes at the start of the message that overlap with
    the instruction payload. The actual message content starts at offset+shift.
    """
    entries: set[int] = {0}
    for off in range(0, arm9_size - 3, 4):
        if region_start_arm9_off <= off < region_end_arm9_off:
            continue
        val = struct.unpack_from("<I", arm9, off)[0]
        if region_start_va <= val < region_end_va:
            entries.add(val - region_start_va)

    _, instr_ranges = cf_walk_collect(region_bytes, msg_n_by_offset, entries)
    sane = sorted([(s, l) for s, l in instr_ranges if l <= 256])
    sane_starts = [s for s, _ in sane]

    bogus: dict[int, int] = {}
    for off in msg_n_by_offset:
        i = bisect.bisect_right(sane_starts, off) - 1
        if i < 0:
            continue
        s, l = sane[i]
        if s < off < s + l:
            bogus[off] = (s + l) - off
    return bogus


# ---------------------------------------------------------------------------
# Main entry
# ---------------------------------------------------------------------------

SAMPLE_WRAPPED = ROOT / "translation_data" / "sample_wrapped.tsv"
SAMPLE_CLEAN   = ROOT / "translation_data" / "sample_translated_script.tsv"


def relocate(sample: bool = False, out_dir: Path | None = None,
             wrapped_tsv: Path | None = None, strict: bool = True,
             allowlist_tsv: Path | None = None) -> int:
    """Build the EN text bank, remap and pointer patches.

    *out_dir* redirects every output file (default ``translation_data/``);
    *wrapped_tsv* overrides the wrapped-translation input.  With *strict*,
    placeholder/CMD binding problems not in the allowlist abort the build
    before any output is written.
    """
    if wrapped_tsv is None:
        wrapped_tsv = SAMPLE_WRAPPED if sample else WRAPPED_TSV
    clean_tsv   = SAMPLE_CLEAN   if sample else (ROOT / "translation_data" / "translated_script.tsv")
    allowlist_tsv = allowlist_tsv or ALLOWLIST_TSV

    def _out(default: Path) -> Path:
        return Path(out_dir) / default.name if out_dir else default
    out_bin, out_msg_remap_bin = _out(OUT_BIN), _out(OUT_MSG_REMAP_BIN)
    out_report_md, out_ptr_patches = _out(OUT_REPORT_MD), _out(OUT_PTR_PATCHES)
    out_cmd_report = _out(OUT_CMD_REPORT)
    if out_dir:
        Path(out_dir).mkdir(parents=True, exist_ok=True)

    if not ROM_PATH.is_file():
        print(f"ERROR: {ROM_PATH} not found"); return 1
    if not wrapped_tsv.is_file():
        print(f"ERROR: {wrapped_tsv} not found -- run wrap_english_lines.py first"); return 1
    if not SCRIPT_MAP.is_file():
        print(f"ERROR: {SCRIPT_MAP} not found"); return 1

    nds = ROM_PATH.read_bytes()
    arm9_size = struct.unpack_from("<I", nds, 0x2C)[0]
    arm9      = nds[ARM9_ROM_OFF:ARM9_ROM_OFF + arm9_size]
    print(f"ARM9: {arm9_size} bytes at ROM 0x{ARM9_ROM_OFF:x}, RAM 0x{ARM9_RAM_BASE:08x}")

    # Build msg_by_va: ram_va -> {n_bytes, english}
    _, map_rows     = parse_tsv(SCRIPT_MAP)
    _, wrapped_rows = parse_tsv(wrapped_tsv)
    _, clean_rows   = parse_tsv(clean_tsv)
    map_by_va     = {int(r["ram_va"], 16): int(r["n_bytes"]) for r in map_rows
                     if r.get("n_bytes", "").strip()}
    wrapped_by_va = {int(r["ram_va"], 16): r.get("english", "") for r in wrapped_rows}
    clean_by_va   = {int(r["ram_va"], 16): r.get("english", "") for r in clean_rows}

    msg_by_va: dict[int, dict] = {}
    for va, n in map_by_va.items():
        msg_by_va[va] = {"n_bytes": n, "english": wrapped_by_va.get(va, "")}
    print(f"Message boundary map: {len(msg_by_va):,} rows")

    # Region bounds
    sorted_vas = sorted(msg_by_va.keys())
    region_start = sorted_vas[0]
    last_va = sorted_vas[-1]
    region_end = last_va + msg_by_va[last_va]["n_bytes"]
    region_size = region_end - region_start
    region_off = region_start - ARM9_RAM_BASE
    region_bytes = arm9[region_off:region_off + region_size]
    print(f"Script region: RAM 0x{region_start:08x}..0x{region_end:08x}  ({region_size:,} bytes)")

    # Detect bogus message starts (msg VA inside a control instruction's payload)
    msg_n_by_offset = {(va - region_start): n for va, n in map_by_va.items()
                       if region_start <= va < region_end}
    bogus = find_bogus_msg_starts(
        bytes(region_bytes), msg_n_by_offset, arm9, arm9_size,
        region_off, region_end - ARM9_RAM_BASE,
        region_start, region_end,
    )
    if bogus:
        print(f"Shifted msg-starts (inside control-instr payload): {len(bogus)}")

    inv = load_ascii_inv()
    print(f"ASCII map size: {len(inv)} chars")

    # Build packed EN text bank + sparse remap
    text_bank  = bytearray()
    msg_remap: list[tuple[int, int]] = []
    own: dict[int, int] = {}            # row address -> its English
    n_translated = 0
    n_no_en    = 0
    n_shifted  = 0
    unmapped_total: list[tuple[int, list[str]]] = []

    def enc(text: str, va: int, bound=None) -> bytes:
        """encode_english, remembering characters the font does not have."""
        data, missing = encode_english(text, inv, bound)
        if missing:
            unmapped_total.append((va, missing))
        return data

    # (va, check, detail, en_text, jp_cmds) for placeholder/CMD binding
    cmd_problems: list[tuple[int, str, str, str, str]] = []

    def _jp_msg(va: int) -> bytes:
        """The message's JP bytes, past any control-instruction overlap."""
        off = va - region_start
        return bytes(region_bytes[off + bogus.get(off, 0):off + msg_by_va[va]["n_bytes"]])

    # Narration formatting (leading newline, 3-space indent, 34-col rewrap)
    # goes to exactly two kinds of message:
    #   1. what each narration-table pointer renders: the nearest message
    #      start at or after the pointer (the same search the remap pass
    #      below uses to resolve the pointer);
    #   2. script-embedded narration / email bodies: JP ends with a newline
    #      AND the VA is on the narration screen (text_rules.NARRATION_RANGE).
    # Memo, schedule, dialog etc. never get it, whatever their JP ends with.
    from wrap_english_lines import wrap_english as _wrap
    from wrap_english_lines import format_email as _format_email, is_email as _is_email
    _narr_tbl_off = NARR_TABLE_VA - ARM9_RAM_BASE
    narr_target_vas: set[int] = set()
    for _i in range(NARR_TABLE_LEN):
        _tva = struct.unpack_from("<I", arm9, _narr_tbl_off + _i * 4)[0]
        for _d in range(NARR_TABLE_MAX_DELTA):
            if _tva + _d in msg_by_va:
                narr_target_vas.add(_tva + _d)
                break
    for va in sorted_vas:
        if (screen_kind(va) == "narration"
                and _jp_msg(va).rstrip(b"\x00").endswith(b"\x0a")):
            narr_target_vas.add(va)

    for va in sorted_vas:
        msg = msg_by_va[va]
        is_narr = va in narr_target_vas
        centred = False
        if _is_email(clean_by_va.get(va, "")):
            # Mails get the JP mail layout (header indent, blank line, body
            # indent). The JP message's own leading newlines are in prefix_cmds.
            en_text = _format_email(clean_by_va[va])
        elif screen_kind(va) == "credits":
            # Laid out by hand like the JP: the breaks stay, every row is centred, and
            # the JP message brings its own blank rows at the top.
            en_text = clean_by_va.get(va, "").replace("␤", "\n")
            lead = leading_cmd_list(_jp_msg(va))
            centred = b"\x09\x00" in lead
            rows, (wide, most, _) = en_text.count("\n") + 1, SCREEN_LAYOUT["credits"]
            if en_text.strip() and (rows + lead.count(b"\x0a") > most
                                    or max(map(columns, en_text.split("\n"))) > wide):
                print(f"ERROR: the credits page at 0x{va:08x} is larger than {wide} x {most}")
                return 1
        elif is_narr:
            en_text = clean_by_va.get(va, "")
            if en_text.strip():
                en_text, cut = _wrap(en_text, max_width=34, max_lines=9)
                if cut:
                    print(f"ERROR: 0x{va:08x} needs more than 9 rows; shorten it")
                    return 1
                lead = leading_cmd_list(_jp_msg(va))
                centred = bool(lead) and lead[-1] == b"\x09\x00"
                if not centred:
                    en_text = "\n".join("   " + ln for ln in en_text.split("\n"))
                # one blank row at the top, unless the JP brings its own: the screen
                # edge cuts into the first row
                if b"\x0a" not in lead:
                    en_text = "\n" + en_text
        else:
            en_text = msg["english"]
        if not en_text.strip():
            n_no_en += 1
            continue

        n_bytes = msg["n_bytes"]
        offset  = va - region_start
        shift   = bogus.get(offset, 0)

        actual_jp = _jp_msg(va)
        prefix_cmds = leading_cmd_list(actual_jp)
        prefix_len = sum(map(len, prefix_cmds))

        # 2-byte CMDs after the prefix.  Only value CMDs can fill a
        # placeholder; 0x04/0x09/0x0B here sit between JP glyphs and have
        # no counterpart position in the EN text.
        body_cmds = text_cmds(actual_jp, prefix_len,
                              stream_start=not prefix_cmds or prefix_cmds[-1][-1] == 0x00)

        # A layout CMD that places a two-row question hides the third row of ours.
        if screen_kind(va) == "question" and en_text.replace("␤", "\n").count("\n") > 1:
            prefix_cmds = [c for c in prefix_cmds if c[0] != 0x0B]

        cmd_prefix, bound, problems = bind_placeholders(
            en_text, prefix_cmds, [c for c in body_cmds if c[0] in VALUE_CMDS])
        for check, detail in problems:
            if check == "cmd_stray" and va in STATUS_TEMPLATES:
                continue        # composed below, with the weekday the CMD prints
            cmd_problems.append((va, check, detail, en_text,
                                 f"prefix: {fmt_cmds(prefix_cmds)}; "
                                 f"body: {fmt_cmds(body_cmds)}"))

        en_bytes = enc(en_text, va, bound)

        # 09 00 centres one row of narration; like the JP, put it before every row.
        if centred:
            en_bytes = en_bytes.replace(b"\x0a\x90", b"\x0a\x09\x00\x90")

        # Job help: the heading colour (04 04) ends after the first sentence (04 10),
        # and a blank row sets the heading apart, as in the JP.
        if (screen_kind(va) == "job_help" and b"\x04\x04" in prefix_cmds
                and (0x04, 0x10) in body_cmds and ". " in clean_by_va.get(va, "")):
            parts = clean_by_va[va].split(". ", 1)
            (head, cut1), (rest, cut2) = (_wrap(parts[0] + ".", 28, 2), _wrap(parts[1], 28, 8))
            rows, most = head.count("\n") + rest.count("\n") + 3, SCREEN_LAYOUT["job_help"][1]
            if cut1 or cut2 or rows > most:     # the 9th row is at the screen's edge
                print(f"ERROR: the job help at 0x{va:08x} takes {rows} rows with its heading, "
                      f"the page has {most}; shorten it")
                return 1
            en_bytes = (enc(head, va) + b"\x04\x10\x0a\x0a"
                        + enc(rest, va))

        en_addr = EN_TEXT_BANK_BASE + len(text_bank)
        new_msg = cmd_prefix + en_bytes + b"\x00\x00"
        text_bank.extend(new_msg)

        jp_va = va + shift
        msg_remap.append((jp_va, en_addr))
        if shift > 0:
            msg_remap.append((va, en_addr))
            n_shifted += 1
        else:
            own[va] = en_addr

        # The parser's walk-to-null can hit embedded 0x00 bytes within a
        # message (e.g. the 2nd byte of a 09 00 CMD).  When that happens
        # the parser splits the message into multiple Translate calls.
        # Add remap entries for every glyph-segment start after each 0x00
        # so the later Translate calls also redirect to EN.
        full_jp = bytes(region_bytes[offset:offset + n_bytes])
        for k in range(len(full_jp) - 1):
            if full_jp[k] == 0x00 and full_jp[k + 1] != 0x00:
                seg_va = va + k + 1
                msg_remap.append((seg_va, en_addr))

        # The parser calls Translate at the CMD prefix start, which is
        # BEFORE the static_strings VA. Add remap entries for the prefix
        # start so the hook catches those calls too.
        pre_off = offset - 1
        while pre_off >= 0:
            b = region_bytes[pre_off]
            if b in CMD_2BYTE and pre_off + 1 < offset:
                pre_off -= 2
            elif b in CMD_1BYTE:
                pre_off -= 1
            else:
                break
        pre_off += 1  # back to first CMD byte
        # Secondary check: the backward walker can't see past a CMD_2BYTE
        # parameter byte that isn't itself a CMD.  E.g. for "05 11 92 ..."
        # the walker stops at 0x11 (not a CMD) and never reaches 0x05.
        # Check one CMD_2BYTE width further back.
        if pre_off == offset and pre_off >= 2:
            b2 = region_bytes[pre_off - 2]
            if b2 in CMD_2BYTE:
                pre_off -= 2
        if pre_off < offset:
            prefix_va = region_start + pre_off
            msg_remap.append((prefix_va, en_addr))

        n_translated += 1

    # A row that starts exactly at an address beats whatever a neighbour derived for it.
    msg_remap = [(va, own.get(va, en)) for va, en in msg_remap]

    # ── Placeholder / CMD binding gate ──
    allow = load_allowlist(allowlist_tsv)
    blocking = [p for p in cmd_problems if not is_allowed(allow, p[0], p[1])]
    rep = ["ram_va\tcheck\tallowlisted\tdetail\tjp_cmds\tenglish"]
    for va, check, detail, en, jp_cmds in cmd_problems:
        ok = "yes" if is_allowed(allow, va, check) else "no"
        rep.append(f"0x{va:08x}\t{check}\t{ok}\t{detail}\t{jp_cmds}\t"
                   + en.replace("\n", "␤"))
    out_cmd_report.write_text("\n".join(rep) + "\n", encoding="utf-8")
    if cmd_problems:
        counts = Counter(p[1] for p in blocking)
        print(f"Placeholder/CMD binding: {len(cmd_problems)} problems, "
              f"{len(blocking)} not allowlisted "
              f"({', '.join(f'{k} {v}' for k, v in sorted(counts.items())) or 'none'})")
        for check in sorted(counts):
            rows = [p for p in blocking if p[1] == check]
            print(f"  {check}:")
            for va, _, detail, en, jp_cmds in rows[:8]:
                print(f"    0x{va:08x}  {en.strip()[:60]!r}")
                print(f"                {detail}  [{jp_cmds}]")
            if len(rows) > 8:
                print(f"    ... and {len(rows) - 8} more")
        print(f"  Full report: {out_cmd_report}")
    if blocking and strict:
        print(f"ERROR: {len(blocking)} placeholder/CMD binding problems. Fix the "
              f"translations, or accept rows in {allowlist_tsv} "
              f"(ram_va<TAB>check<TAB>note), or rerun with --warn-only. "
              f"Nothing was written.")
        return 1

    # ── Add narration/question pointer table entries to remap ──
    # FUN_0202b9d0 reads text pointers from a 182-entry table at 0x02073680.
    # These are passed to Translate but start 2-4 bytes before the
    # static_strings entry (leading 0x0A newlines or CMD bytes). Add them
    # to the remap so the Translate hook can redirect.
    narr_table_off = NARR_TABLE_VA - ARM9_RAM_BASE
    en_addr_by_va: dict[int, int] = {}
    for jp, en in msg_remap:
        en_addr_by_va[jp] = en

    # ── Character name exact remap entries (MUST run first) ───────
    # The character display names (Nana / Hachi / Naoki / ...) sit only
    # 4-8 bytes apart in the name pointer table (0x02066F1C.., 0x0206A0F8..),
    # which is INSIDE the delta-search windows of the narration (range 10),
    # missing-VA (range 10) and Category A (range 16) passes below.  If those
    # passes run first they can claim a name's VA with a NEIGHBOUR name's
    # English text, and the dedicated loop here then skips it via the
    # `va in en_addr_by_va` guard — producing an intermittent wrong/JP name
    # (e.g. Nana rendering as JP some builds).  Reserving the exact name
    # mappings BEFORE the delta passes makes their own `ptr in en_addr_by_va`
    # guards skip these VAs, so each name keeps its correct exact string.
    # Fuzzy matching must NOT be used here — adjacent names would match the
    # wrong translation.
    CHAR_NAME_TRANSLATIONS = {
        0x02066F1C: "Kasai",     0x02066F20: "Ren",
        0x02066F24: "Nana",      0x02066F28: "Nana",
        0x0206A0F8: "Kudo",      0x0206A0FC: "Mika",
        0x0206A100: "Kurata",    0x0206A104: "Ren",
        0x0206A108: "Shoji",     0x0206A110: "Shin",
        0x0206A118: "Senpai",    0x0206A120: "Hachi",
        0x0206A128: "Kyosuke",   0x0206A130: "Receptionist",
        0x0206A138: "Ginpei",    0x0206A140: "Sachiko",
        0x0206A148: "Misato",    0x0206A150: "Naoki",
        0x0206A158: "Staff",     0x0206A160: "Nobu",
        0x0206A168: "Clerk",     0x0206A170: "Hachi",
        0x0206A178: "Seiji",     0x0206A180: "Uehara",
        0x0206A188: "Yasu",      0x0206A190: "Ando",
        0x0206A198: "Narita",    0x0206A1A0: "Sakagami",
        0x0206A0F4: "",          # "さん" (-san suffix, omit in EN)
        0x0206A1A8: "",          # "ちゃん" (-chan suffix, omit in EN)
        0x0206A1B0: "Shion",     0x0206A1B8: "Nobu",
        0x0206A1C0: "Naoki",     0x0206A1C8: "Yasu",
        0x0206A1D0: "Junko",     0x0206A1D8: "Miu",
        0x0206A1E0: "Yuri",      0x0206A1E8: "Tsutomu",
        0x0206A1F0: "Yazawa Ai", 0x0206A1F8: "Takumi",
        0x0206A200: "Staff",
        0x0206A208: "Takumi",    0x0206A210: "Mikako",
        0x0206A218: "Reira",
    }
    n_char_names = 0
    for va, en_name in CHAR_NAME_TRANSLATIONS.items():
        if va in en_addr_by_va:
            continue
        en_bytes_enc = enc(en_name, va)
        en_addr = EN_TEXT_BANK_BASE + len(text_bank)
        text_bank.extend(en_bytes_enc + b"\x00\x00")
        msg_remap.append((va, en_addr))
        en_addr_by_va[va] = en_addr
        n_char_names += 1
    if n_char_names:
        print(f"Character names: {n_char_names} exact remap entries added")

    n_narr_added = 0
    for i in range(NARR_TABLE_LEN):
        tbl_entry_va = struct.unpack_from("<I", arm9, narr_table_off + i * 4)[0]
        if tbl_entry_va in en_addr_by_va:
            continue
        for delta in range(NARR_TABLE_MAX_DELTA):
            if (tbl_entry_va + delta) in en_addr_by_va:
                msg_remap.append((tbl_entry_va, en_addr_by_va[tbl_entry_va + delta]))
                n_narr_added += 1
                break
    if n_narr_added:
        print(f"Narration/question table: {n_narr_added} entries added to remap "
              f"(of {NARR_TABLE_LEN} total)")

    # ── Missing-VA remap propagation ──────────────────────────────
    # The translated_script.tsv may have entries that aren't in the
    # oracle (and thus not in the remap).  Two cases:
    #   1. Entries with dup_of_va — identical JP bytes at another location.
    #   2. Entries that are CMD-prefix variants of an oracle entry (the
    #      oracle captured the glyph-start VA, but not the prefix VA).
    # The game can pass any of these VAs to the renderer, so every
    # translated occurrence needs a remap entry.  For each missing VA,
    # search from the primary (dup_of_va) or the entry's own VA + small
    # deltas to find an existing remap hit.
    n_dup_added = 0
    for row in clean_rows:
        entry_va = int(row["ram_va"], 16)
        if entry_va in en_addr_by_va:
            continue  # already in remap
        en_text = row.get("english", "").strip()
        if not en_text:
            continue  # no translation
        dup_of = row.get("dup_of_va", "").strip()
        search_va = int(dup_of, 16) if dup_of else entry_va
        # Try search_va and small deltas (CMD prefix offset, up to 10 bytes)
        for delta in range(10):
            if (search_va + delta) in en_addr_by_va:
                en_addr = en_addr_by_va[search_va + delta]
                msg_remap.append((entry_va, en_addr))
                en_addr_by_va[entry_va] = en_addr
                n_dup_added += 1
                break
    if n_dup_added:
        print(f"Missing-VA remap propagation: {n_dup_added} remap entries added")

    # ── Part 1: Category A pointer table remap gap closure ──────────
    # Some Category A callers of FUN_0202603c read text pointers from
    # fixed tables in the ARM9.  The pointers may point to CMD prefix
    # starts that don't match any existing remap entry (off-by-one in
    # the backward CMD walker).  Scan these tables and add any missing
    # entries so the binary-search hook can catch them.
    CATEGORY_A_TABLES = [
        # (table_va, max_entries, entry_size, ptr_offset, description)
        (0x020E41C0, 54, 0x18, 0, "FUN_02048714 questions"),
        (0x0207EBAC, 50, 0x68, 0, "FUN_02036fe4 shop/location"),
        (0x02081870,  6,    4, 0, "FUN_0203d624 evaluation"),
        (0x02081838, 20,    4, 0, "FUN_0203e04c status text"),
        (0x020E8F30, 10,    4, 0, "FUN_02050af8 screen text"),
        (0x020E8F3C, 10,    4, 0, "FUN_02050cd4 screen text"),
        (0x02066158, 80,    4, 0, "FUN_02027120 name ptrs"),
        (0x02066700, 80, 0x14, 0x0C, "FUN_02027120 desc field 1"),
        (0x02066700, 80, 0x14, 0x10, "FUN_02027120 desc field 2"),
        (0x0207B8AC, 50, 0x14, 0, "FUN_020355a4 char stats"),
    ]
    n_cat_a_total = 0
    for tbl_va, max_ent, e_size, p_off, desc in CATEGORY_A_TABLES:
        n_added = 0
        for i in range(max_ent):
            off = (tbl_va - ARM9_RAM_BASE) + i * e_size + p_off
            if off + 4 > len(arm9):
                break
            ptr = struct.unpack_from("<I", arm9, off)[0]
            if ptr < region_start or ptr >= region_end:
                continue
            if ptr in en_addr_by_va:
                continue
            for delta in range(16):
                if (ptr + delta) in en_addr_by_va:
                    msg_remap.append((ptr, en_addr_by_va[ptr + delta]))
                    en_addr_by_va[ptr] = en_addr_by_va[ptr + delta]
                    n_added += 1
                    break
        if n_added:
            print(f"  Cat-A [{desc}]: {n_added} remap entries added")
            n_cat_a_total += n_added
    if n_cat_a_total:
        print(f"Category A total: {n_cat_a_total} remap gap entries added")

    # NOTE: CHAR_NAME_TRANSLATIONS is now applied earlier (right after
    # en_addr_by_va is built, before the narration / missing-VA / Category A
    # delta-search passes) so those passes cannot claim a character name's VA
    # with a neighbour name's text.  See the "MUST run first" block above.

    # ── Part 2: Category B pointer table patching ─────────────────
    # Callers that compose text into buffers read source text from
    # pointer tables.  We encode EN text, append to the text bank,
    # and record (arm9_offset, new_en_addr) patches for the ROM builder.
    #
    # Hardcoded translations for strings not in our TSV files:
    DAY_NAME_TRANSLATIONS = {
        0x02082758: "Monday",    0x02082750: "Tuesday",
        0x02082728: "Wednesday", 0x02082738: "Thursday",
        0x02082740: "Friday",    0x02082730: "Saturday",
        0x02082748: "Sunday",
    }

    # What FUN_0203cc98 returns instead of a job's text when the job number is invalid.
    INVALID_JOB_TEXT = {0x02082768: "Interview N/A", 0x020827B4: "Work N/A"}

    CATEGORY_B_TABLES = [
        (0x02081830,  2,    4, 0, "invalid job"),
        # (table_va, max_entries, entry_size, ptr_offset, description)
        # Day names (FUN_0203da94 control code 01)
        (0x020818A4,  7,    4, 0, "day names"),
        # Status templates (FUN_0203da94)
        (0x02081860,  4,    4, 0, "status templates"),
        # Menu options (FUN_0203da94)
        (0x02081854,  3,    4, 0, "menu options"),
        # Job data: event templates (+0x00), descriptions (+0x10, +0x14)
        (0x02082218, 54, 0x18, 0x00, "job event templates"),
        (0x02082218, 54, 0x18, 0x10, "job descriptions v2"),
        (0x02082218, 54, 0x18, 0x14, "job descriptions v1"),
        # Character events (FUN_02037d24 case 3)
        (0x0207FF64, 50,    4, 0, "character events"),
        # Band events (FUN_02037d24 case 4)
        (0x0207FD58,  5,    4, 0, "band/music events"),
        # Fixed schedule texts
        # Fixed schedule text DATs — these are the DAT addresses that
        # hold pointers to the text, NOT the text addresses themselves.
        (0x02038114,  1,    4, 0, "fixed: moving day"),
        (0x02038118,  1,    4, 0, "fixed: payday"),
        (0x0203811C,  1,    4, 0, "fixed: side job pay"),
        # The names CMD 06 copies into the endings, and the name given to a blank entry
        (0x02066FDC,  9,    4, 0, "ending partner names"),
        (0x0203FE10,  1,    4, 0, "default player name"),
        (0x02051E34,  1,    4, 0, "default player name"),
        (0x02038120,  1,    4, 0, "fixed: month expenses"),
    ]
    # For fixed-pointer DATs, the address IS the pointer (not a table of
    # pointers).  We treat them as 1-entry tables where the "entry" is
    # the 4 bytes at that address containing a pointer to the text.

    ptr_patches: list[tuple[int, int]] = []  # (arm9_offset, new_en_addr)
    n_cat_b_total = 0
    n_cat_b_skip = 0

    for tbl_va, max_ent, e_size, p_off, desc in CATEGORY_B_TABLES:
        n_patched = 0
        for i in range(max_ent):
            arm9_off = (tbl_va - ARM9_RAM_BASE) + i * e_size + p_off
            if arm9_off + 4 > len(arm9):
                break
            ptr = struct.unpack_from("<I", arm9, arm9_off)[0]
            if ptr < 0x02060000 or ptr > 0x020F0000:
                continue

            # Check hardcoded translations first (day names etc.)
            fixed = {**DAY_NAME_TRANSLATIONS, **INVALID_JOB_TEXT}
            if desc == "ending partner names":
                fixed = {**CHAR_NAME_TRANSLATIONS, 0x0206A220: "Shin-chan", 0x0206A22C: "Reira-san"}
            if desc == "default player name":
                # full-width letters, as the name screen stores them
                name = b"".join(bytes((0x93, ord(c) - (6 if c.isupper() else 12))) for c in "Player")
                ptr_patches.append((arm9_off, EN_TEXT_BANK_BASE + len(text_bank)))
                text_bank.extend(name + b"\x00\x00")
                n_patched += 1
                continue
            if ptr in fixed:
                en_text = fixed[ptr]
                en_bytes_enc = enc(en_text, ptr)
                en_addr = EN_TEXT_BANK_BASE + len(text_bank)
                text_bank.extend(en_bytes_enc + b"\x00\x00")
                ptr_patches.append((arm9_off, en_addr))
                n_patched += 1
                continue

            if ptr in STATUS_TEMPLATES:
                head, en_text = STATUS_TEMPLATES[ptr]
                en_bytes_enc = head + enc(en_text, ptr)
                # weekday 1+9 bytes, time 1+5, a page byte after each
                if len(en_bytes_enc) + 18 >= 52:
                    raise RuntimeError(f"shift screen status {en_text!r} is too long")
                en_addr = EN_TEXT_BANK_BASE + len(text_bank)
                text_bank.extend(en_bytes_enc + b"\x00\x00")
                ptr_patches.append((arm9_off, en_addr))
                n_patched += 1
                continue

            # Look up VA in translation data
            found_va = None
            for delta in range(16):
                if (ptr + delta) in msg_by_va:
                    found_va = ptr + delta
                    break
            if found_va is None:
                n_cat_b_skip += 1
                continue

            msg = msg_by_va[found_va]
            en_text = msg.get("english", "")
            if not en_text.strip():
                n_cat_b_skip += 1
                continue

            # For template texts with control codes, check if the raw
            # bytes start with 0x01/0x02/0x04 — if so, skip for now
            # (templates need special handling in a later pass).
            raw_off = ptr - ARM9_RAM_BASE
            if raw_off < len(arm9) and arm9[raw_off] in (0x01, 0x02, 0x04):
                n_cat_b_skip += 1
                continue

            en_bytes_enc = enc(en_text, found_va)
            # Job names (offset 0x00) need trailing space so that
            # script dialog reads "[Job Name] [template]" with a gap.
            # Calendar_Event_Compositor adds \n after null, so the
            # trailing space is invisible there (end-of-line whitespace).
            if desc == "job event templates":
                en_bytes_enc += b"\x90\x20"
            en_addr = EN_TEXT_BANK_BASE + len(text_bank)
            text_bank.extend(en_bytes_enc + b"\x00\x00")
            ptr_patches.append((arm9_off, en_addr))
            n_patched += 1

        if n_patched:
            print(f"  Cat-B [{desc}]: {n_patched} pointer patches")
            n_cat_b_total += n_patched

    if n_cat_b_total:
        print(f"Category B total: {n_cat_b_total} pointer patches "
              f"({n_cat_b_skip} skipped — no translation or template)")

    # ── Shop order lines (Family Diner, cafes, bars...) ────────────
    # The order prompt is one message per item:
    #     0b 02 09 00 所持金 [02 01] 円 0a 0b fe 09 00 < item....price円 > 00
    # The game passes the address of the FIRST format CMD, which no
    # script_map row starts at (rows start after the CMDs, and for about
    # half the items only the item line has a row at all).  Build an entry
    # for each such start that mirrors the JP layout: the same CMD runs,
    # the money line bound to the message's own value CMD, and the item
    # line's own translation.
    remap_vas = {jp for jp, _ in msg_remap}
    n_shop = 0
    lo, hi = SHOP_ORDER_RANGE
    for p_va in range(max(lo, region_start + 1), min(hi, region_end)):
        p = p_va - region_start
        if region_bytes[p - 1] != 0x00 or region_bytes[p] not in FMT_CMDS:
            continue
        if p_va in remap_vas:
            continue
        run1_end = p
        while region_bytes[run1_end] in FMT_CMDS:
            run1_end += 2
        run1 = bytes(region_bytes[p:run1_end])
        nl = bytes(region_bytes).find(b"\x0a", run1_end, run1_end + 48)
        if nl < 0:
            continue
        run2_end = nl + 1
        while region_bytes[run2_end] in FMT_CMDS:
            run2_end += 2
        run2 = bytes(region_bytes[nl + 1:run2_end])
        item_va = region_start + run2_end
        item_en = clean_by_va.get(item_va, "").strip()
        money = [c for c in text_cmds(bytes(region_bytes[run1_end:nl]), 0)
                 if c[0] in NUMBER_CMDS]
        if not run2 or not item_en or len(money) != 1:
            continue
        line1 = enc(SHOP_MONEY_LINE, p_va, money)
        line2 = enc(item_en, item_va)
        en_addr = EN_TEXT_BANK_BASE + len(text_bank)
        text_bank.extend(run1 + line1 + b"\x0a" + run2 + line2 + b"\x00\x00")
        msg_remap.append((p_va, en_addr))
        remap_vas.add(p_va)
        n_shop += 1
    if n_shop:
        print(f"Shop order lines: {n_shop} remap entries added")

    # ── Pointers to a message's layout bytes ──────────────────────
    # Minigame reactions (0x020E9D50, 0x020EAA84) are asked for at their leading
    # newline, one byte before the first known address. Any stored pointer to a run
    # of newlines / layout CMDs that ends at a known address gets an entry that keeps
    # the bytes in between.
    entry_at = dict(reversed(msg_remap))
    n_layout = 0
    for off in range(0, len(arm9) - 3, 4):
        ptr = struct.unpack_from("<I", arm9, off)[0]
        if not region_start <= ptr < region_end or ptr in entry_at:
            continue
        # to the end of the run: an address inside it can be known too, but the text
        # there does not repeat the layout bytes (09 00 places the line)
        p = ptr - region_start
        while p < region_size - 2 and (region_bytes[p] == 0x0A or region_bytes[p] in FMT_CMDS):
            p += 1 if region_bytes[p] == 0x0A else 2
        if p > ptr - region_start and region_start + p in entry_at:
            src = entry_at[region_start + p] - EN_TEXT_BANK_BASE
            en_addr = EN_TEXT_BANK_BASE + len(text_bank)
            text_bank.extend(bytes(region_bytes[ptr - region_start:p])
                             + text_bank[src:text_bank.index(b"\0\0", src) + 2])
            msg_remap.append((ptr, en_addr))
            entry_at[ptr] = en_addr
            n_layout += 1
    if n_layout:
        print(f"Pointers to layout bytes: {n_layout} remap entries added")

    # ── Post-processing: 01 00 XX prefix entries ──────────────────
    # Entries starting with CMD 0x01 + null (01 00): the parser treats
    # this as a 1-byte text stream, then starts a NEW text stream at
    # VA+2.  DeSmuME tracing shows the game passes VA+3 in some cases.
    # Add +2 and +3 remap entries pointing to the EN text (after prefix).
    remap_by_va: dict[int, int] = {}
    for jp_va, en_va in msg_remap:
        if jp_va not in remap_by_va:
            remap_by_va[jp_va] = en_va
    n_01_fix = 0
    for jp_va, en_va in list(msg_remap):
        off = jp_va - region_start
        if off < 0 or off + 2 >= len(region_bytes):
            continue
        if (region_bytes[off] == 0x01 and
                region_bytes[off + 1] == 0x00 and
                region_bytes[off + 2] != 0x00):
            # Find the EN text addr: the text bank entry at en_va may
            # start with the cmd_prefix bytes (01 00).  Skip past them.
            tb_off = en_va - EN_TEXT_BANK_BASE
            if 0 <= tb_off < len(text_bank) and text_bank[tb_off] == 0x01:
                en_text_addr = en_va + 2
            else:
                en_text_addr = en_va
            for delta in (2, 3):
                seg_va = jp_va + delta
                if seg_va not in remap_by_va:
                    msg_remap.append((seg_va, en_text_addr))
                    remap_by_va[seg_va] = en_text_addr
                    n_01_fix += 1
    if n_01_fix:
        print(f"  01-00-XX prefix fix: {n_01_fix} remap entries added")

    # A pointer to a NUL is an empty string and must stay empty: Ando Shipping's
    # and Gatten Ginpei's blank map descriptions showed the next text ("Park").
    pointed = {w for (w,) in struct.iter_unpack("<I", bytes(arm9[:len(arm9) & ~3]))}
    empty = {va for va, _ in msg_remap
             if region_bytes[va - region_start] == 0x00 and va in pointed}
    msg_remap = [(va, en) for va, en in msg_remap if va not in empty]
    print(f"Empty strings left untranslated: {len(empty)}")

    # Sort and deduplicate remap by jp_va
    msg_remap.sort(key=lambda p: p[0])
    first: dict[int, int] = {}
    clashes = []
    for jp_va, en_va in msg_remap:
        if first.setdefault(jp_va, en_va) != en_va:
            clashes.append((jp_va, first[jp_va], en_va))
    msg_remap = list(first.items())

    def bank_text(en_va: int) -> bytes:
        at = en_va - EN_TEXT_BANK_BASE
        return bytes(text_bank[at:text_bank.index(b"\0\0", at)])
    clashes = [c for c in clashes if bank_text(c[1]) != bank_text(c[2])]
    for jp_va, kept, other in clashes:
        print(f"WARNING: 0x{jp_va:08x} has two different English texts; the first is used: "
              f"{bank_text(kept)!r} / {bank_text(other)!r}")

    err = check_sizes(len(text_bank), 4 + 8 * len(msg_remap))
    if err:
        print(f"ERROR: {err}")
        return 1

    if unmapped_total:
        print(f"{'ERROR' if strict else 'WARNING'}: characters the game's font does not have:")
        for va, chars in unmapped_total:
            print(f"    0x{va:08x}  {' '.join(sorted(set(chars)))}")
        if strict:
            print("Replace them, or rerun with --warn-only to print '?' instead. "
                  "Nothing was written.")
            return 1

    # Write pointer patches for build_patched_rom.py
    patches_buf = bytearray(struct.pack("<I", len(ptr_patches)))
    for arm9_off, new_addr in ptr_patches:
        patches_buf.extend(struct.pack("<II", arm9_off, new_addr))
    out_ptr_patches.write_bytes(bytes(patches_buf))

    # Write text bank
    out_bin.write_bytes(bytes(text_bank))

    # Write sparse remap (same format the Translate hook expects at REMAP_BASE)
    mr_buf = bytearray()
    mr_buf.extend(struct.pack("<I", len(msg_remap)))
    for jp_va, en_va in msg_remap:
        mr_buf.extend(struct.pack("<II", jp_va, en_va))
    out_msg_remap_bin.write_bytes(bytes(mr_buf))

    # Report
    report = [
        "# Relocate report",
        "",
        f"- Script region: {region_size:,} bytes  "
        f"(RAM 0x{region_start:08x}..0x{region_end:08x})",
        f"- Messages in oracle: {len(msg_by_va):,}",
        f"- Messages with English: {n_translated:,}",
        f"- Messages without English (JP fallback at runtime): {n_no_en:,}",
        f"- Shifted msg-starts (bogus boundary): {n_shifted}",
        f"- EN text bank size: {len(text_bank):,} bytes",
        f"- Remap entries: {len(msg_remap):,}",
        f"- Unmappable-char warnings: {len(unmapped_total)}",
        f"- Placeholder/CMD binding problems: {len(cmd_problems)} "
        f"({len(blocking)} not allowlisted)",
    ]
    if unmapped_total:
        report.append("")
        report.append("## Unmappable chars (substituted with '?')")
        for va, chars in unmapped_total[:30]:
            uniq = sorted(set(chars))
            report.append(f"- 0x{va:08x}: {uniq!r}")
        if len(unmapped_total) > 30:
            report.append(f"- ... and {len(unmapped_total)-30} more rows")
    out_report_md.write_text("\n".join(report) + "\n", encoding="utf-8")

    print()
    print(f"Wrote {out_bin}           ({len(text_bank):,} bytes)")
    print(f"Wrote {out_msg_remap_bin} ({len(mr_buf):,} bytes, {len(msg_remap)} entries)")
    print(f"Wrote {out_ptr_patches}   ({len(ptr_patches)} pointer patches)")
    print(f"Wrote {out_report_md}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sample", action="store_true",
                    help="Use the sample translation file for a demo build.")
    ap.add_argument("--out-dir", type=Path,
                    help="Write all outputs here instead of translation_data/.")
    ap.add_argument("--wrapped", type=Path,
                    help="Wrapped translations to read (default: "
                         "translated_wrapped.tsv, or sample_wrapped.tsv with --sample).")
    ap.add_argument("--allowlist", type=Path, default=ALLOWLIST_TSV,
                    help=f"Accepted lint/CMD problems (default: {ALLOWLIST_TSV}).")
    ap.add_argument("--warn-only", action="store_true",
                    help="Report placeholder/CMD binding problems but build anyway.")
    args = ap.parse_args()
    return relocate(sample=args.sample, out_dir=args.out_dir,
                    wrapped_tsv=args.wrapped, strict=not args.warn_only,
                    allowlist_tsv=args.allowlist)


if __name__ == "__main__":
    raise SystemExit(main())
