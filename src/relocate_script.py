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

Usage::

    python src/relocate_script.py
"""
from __future__ import annotations

import argparse
import bisect
import io
import struct
import sys
from collections import deque
from pathlib import Path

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

ARM9_ROM_OFF  = 0x4000
ARM9_RAM_BASE = 0x02000000
EN_TEXT_BANK_BASE = 0x02300000

CMD_2BYTE = {0x01, 0x02, 0x03, 0x04, 0x05, 0x09, 0x0B}
CMD_1BYTE = {0x06, 0x07, 0x08, 0x0C, 0x0E, 0x0F, 0x0A, 0x0D}

ASCII_FALLBACKS = {
    "[": "(", "]": ")", "{": "(", "}": ")", "\\": "/", "`": "'",
    "…": ".",  "—": "-",  "–": "-",
    "‐": "-",  "‑": "-",
    "‘": "'",  "’": "'",  "‚": ",",  "‛": "'",
    "“": '"',  "”": '"',  "„": '"',
    " ": " ",  "·": ".",  "•": "*",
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
        "★": (0x9B, 0x3E),
        "◎": (0x9B, 0x40),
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
        if (raw.startswith("[") or " / " in raw or " or " in raw or
                len(raw) != 1):
            continue
        cell_byte = int(cell.split(".")[1], 16)
        inv.setdefault(raw, cell_byte)

    # Add multi-page characters (these override any page-0x90 fallback)
    for ch, page_cell in MULTI_PAGE_CHARS.items():
        inv[ch] = page_cell

    return inv


def encode_english(text: str, inv: dict[str, int],
                   mid_cmds: list[tuple[int, int]] | None = None,
                   ) -> tuple[bytes, list[str]]:
    """English text -> game bytes. One leading 0x90 + one cell per char.

    If *mid_cmds* is given, placeholders like ``[NAME]``, ``[TIME]`` etc.
    are replaced with the original CMD byte pairs from the JP message.
    """
    import re as _re
    text = text.replace("␤", "\n").replace("\\n", "\n")

    # Build placeholder -> CMD bytes mapping
    PLACEHOLDER_MAP = {
        "[NAME]": 0x01, "[TIME]": 0x02, "[DAYS]": 0x02, "[MONEY]": 0x02,
        "[PRICE]": 0x02, "[INCOME]": 0x02, "[PAYMENT]": 0x02, "[COUNT]": 0x02,
        "[HOUR]": 0x03, "[MIN]": 0x03, "[COST]": 0x03, "[STR]": 0x05,
        "[VAL]": 0x02,
    }
    cmd_queue = list(mid_cmds) if mid_cmds else []
    cmd_idx = 0

    out = bytearray()
    out.append(0x90)
    unmapped: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        # Check for placeholder
        if ch == "[":
            matched = False
            for placeholder in PLACEHOLDER_MAP:
                if text[i:i+len(placeholder)] == placeholder:
                    if cmd_idx < len(cmd_queue):
                        cmd_byte, param = cmd_queue[cmd_idx]
                        # CMD 0x02 formats numbers using page-3 digit
                        # tiles which don't exist in the EN font.
                        # CMD 0x03 uses sprintf("%d") on page 0 (ASCII).
                        # Both read the same value; only output differs.
                        if cmd_byte == 0x02:
                            cmd_byte = 0x03
                        out.append(cmd_byte)
                        out.append(param)
                        cmd_idx += 1
                    matched = True
                    i += len(placeholder)
                    break
            if matched:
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
    pos = 0
    while pos < len(orig):
        b = orig[pos]
        if b in CMD_2BYTE:
            if pos + 1 >= len(orig):
                break
            pos += 2
            continue
        if b in CMD_1BYTE:
            pos += 1
            continue
        break
    return orig[:pos], pos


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

    if sub < 0x40:
        return 2
    if sub == 0x40:
        return 4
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
            if b == 0x10:
                instr_ranges.append((pos, 4))
                pos += 4
                continue
            if b == 0x11:
                ln = op11_length(region_bytes, pos)
                instr_ranges.append((pos, ln))
                pos += ln
                continue
            if b == 0x12:
                p = pos + 1
                while p < end and region_bytes[p] != 0:
                    p += 1
                pos = p + 1
                continue
            if b in (0x13, 0x14):
                pos += 1
                continue
            if b == 0x15:
                # Sub-codes 0x00, 0x7A-0x7F are 2-byte instructions.
                # ALL other sub-codes trigger a 10-byte conditional
                # (same structure as 0x16 sub 0x00: 16-bit skip at [8..9]).
                sub15 = region_bytes[pos + 1] if pos + 1 < end else 0
                if sub15 == 0x00 or 0x7A <= sub15 <= 0x7F:
                    instr_ranges.append((pos, 2))
                    pos += 2
                else:
                    if pos + 9 < end:
                        skip = (region_bytes[pos + 8] << 8) | region_bytes[pos + 9]
                        false_tgt = pos + 10 + skip
                        if 0 <= false_tgt < end and false_tgt not in visited:
                            queue.append(false_tgt)
                    instr_ranges.append((pos, 10))
                    pos += 10
                continue
            if b == 0x16:
                sub = region_bytes[pos + 1] if pos + 1 < end else 0
                if sub == 0x03:
                    if pos + 3 < end:
                        skip = (region_bytes[pos + 2] << 8) | region_bytes[pos + 3]
                        instr_ranges.append((pos, 4))
                        if pos + 4 < end and pos + 4 not in visited:
                            queue.append(pos + 4)
                        pos += skip + 4
                    else:
                        pos += 4
                elif sub == 0x00:
                    if pos + 9 < end:
                        skip = (region_bytes[pos + 8] << 8) | region_bytes[pos + 9]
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
                p += 1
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


def relocate(sample: bool = False) -> int:
    wrapped_tsv = SAMPLE_WRAPPED if sample else WRAPPED_TSV
    clean_tsv   = SAMPLE_CLEAN   if sample else (ROOT / "translation_data" / "translated_script.tsv")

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
    map_decoded   = {int(r["ram_va"], 16): r.get("decoded", "") for r in map_rows}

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
    n_translated = 0
    n_no_en    = 0
    n_shifted  = 0
    unmapped_total: list[tuple[int, list[str]]] = []

    # Identify narration VAs from the pointer table and decoded text
    from wrap_english_lines import wrap_english as _wrap
    NARR_TABLE_VA  = 0x02073680
    NARR_TABLE_LEN = 182
    _narr_tbl_off = NARR_TABLE_VA - ARM9_RAM_BASE
    narr_target_vas: set[int] = set()
    for _i in range(NARR_TABLE_LEN):
        _tva = struct.unpack_from("<I", arm9, _narr_tbl_off + _i * 4)[0]
        for _d in range(10):
            narr_target_vas.add(_tva + _d)
    # Also include messages whose decoded text ends with trailing ␤,
    # but NOT memo/info entries (0x0207Fxxx) which render on the bottom
    # screen with different formatting.
    for va in sorted_vas:
        if 0x0207F000 <= va < 0x02080000:
            continue
        dec = map_decoded.get(va, "")
        if dec.rstrip().endswith("␤"):
            narr_target_vas.add(va)

    for va in sorted_vas:
        msg = msg_by_va[va]
        is_narr = va in narr_target_vas
        if is_narr:
            en_text = clean_by_va.get(va, "")
            if en_text.strip():
                en_text, _ = _wrap(en_text, max_width=34, max_lines=9)
                lines = en_text.split("\n")
                lines = ["   " + ln for ln in lines]
                en_text = "\n" + "\n".join(lines)
        else:
            en_text = msg["english"]
        if not en_text.strip():
            n_no_en += 1
            continue

        n_bytes = msg["n_bytes"]
        offset  = va - region_start
        shift   = bogus.get(offset, 0)

        actual_jp = bytes(region_bytes[offset + shift:offset + n_bytes])
        cmd_prefix, prefix_len = split_leading_cmds(actual_jp)

        # Extract mid-message CMD bytes (after the prefix) for placeholder replacement
        mid_cmds: list[tuple[int, int]] = []
        _pos = prefix_len
        while _pos < len(actual_jp):
            _b = actual_jp[_pos]
            if _b == 0x00:
                _pos += 1; continue
            if 0x90 <= _b <= 0x9F:
                _pos += 1; continue
            if _b in CMD_2BYTE and _pos + 1 < len(actual_jp):
                mid_cmds.append((_b, actual_jp[_pos + 1]))
                _pos += 2; continue
            if _b in CMD_1BYTE:
                _pos += 1; continue
            _pos += 1

        # If the EN text has placeholders, include leading CMDs in the
        # mid_cmds queue instead of prepending as a prefix.  This avoids
        # double name insertion (prefix outputs "A" + [NAME] also outputs "A").
        has_placeholders = any(p in en_text for p in ("[NAME]", "[TIME]", "[DAYS]",
            "[MONEY]", "[PRICE]", "[INCOME]", "[PAYMENT]", "[COUNT]",
            "[HOUR]", "[MIN]", "[COST]", "[STR]", "[VAL]"))
        if has_placeholders and cmd_prefix:
            pfx_cmds = []
            _p = 0
            while _p < len(cmd_prefix):
                if cmd_prefix[_p] in CMD_2BYTE and _p + 1 < len(cmd_prefix):
                    pfx_cmds.append((cmd_prefix[_p], cmd_prefix[_p + 1]))
                    _p += 2
                elif cmd_prefix[_p] in CMD_1BYTE:
                    _p += 1
                else:
                    break
            mid_cmds = pfx_cmds + mid_cmds
            cmd_prefix = b""

        en_bytes, unmapped = encode_english(en_text, inv, mid_cmds if mid_cmds else None)
        if unmapped:
            unmapped_total.append((va, unmapped))

        en_addr = EN_TEXT_BANK_BASE + len(text_bank)
        new_msg = cmd_prefix + en_bytes + b"\x00\x00"
        text_bank.extend(new_msg)

        jp_va = va + shift
        msg_remap.append((jp_va, en_addr))
        if shift > 0:
            msg_remap.append((va, en_addr))
            n_shifted += 1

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

    # ── Add narration/question pointer table entries to remap ──
    # FUN_0202b9d0 reads text pointers from a 182-entry table at 0x02073680.
    # These are passed to Translate but start 2-4 bytes before the
    # static_strings entry (leading 0x0A newlines or CMD bytes). Add them
    # to the remap so the Translate hook can redirect.
    NARR_TABLE_VA  = 0x02073680
    NARR_TABLE_LEN = 182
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
        0x0206A128: "Kyosuke",   0x0206A130: "Reception",
        0x0206A138: "Ginpei",    0x0206A140: "Sachiko",
        0x0206A148: "Misato",    0x0206A150: "Naoki",
        0x0206A158: "Staff",     0x0206A160: "Nobu",
        0x0206A168: "Clerk",     0x0206A170: "Hachi",
        0x0206A178: "Seiji",     0x0206A180: "Uehara",
        0x0206A188: "Yasu",      0x0206A190: "Ando",
        0x0206A198: "Narita",    0x0206A1A0: "Sakagami",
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
        en_bytes_enc, _ = encode_english(en_name, inv)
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
        for delta in range(10):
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

    CATEGORY_B_TABLES = [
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
            if ptr in DAY_NAME_TRANSLATIONS:
                en_text = DAY_NAME_TRANSLATIONS[ptr]
                en_bytes_enc, _ = encode_english(en_text, inv)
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

            en_bytes_enc, _ = encode_english(en_text, inv)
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

    # Write pointer patches for build_patched_rom.py
    OUT_PTR_PATCHES = ROOT / "translation_data" / "ptr_table_patches.bin"
    patches_buf = bytearray()
    patches_buf.extend(struct.pack("<I", len(ptr_patches)))
    for arm9_off, new_addr in ptr_patches:
        patches_buf.extend(struct.pack("<II", arm9_off, new_addr))
    OUT_PTR_PATCHES.write_bytes(bytes(patches_buf))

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

    # Sort and deduplicate remap by jp_va
    msg_remap.sort(key=lambda p: p[0])
    seen: set[int] = set()
    deduped: list[tuple[int, int]] = []
    dups = 0
    for jp_va, en_va in msg_remap:
        if jp_va in seen:
            dups += 1
            continue
        seen.add(jp_va)
        deduped.append((jp_va, en_va))
    msg_remap = deduped
    if dups:
        print(f"WARNING: {dups} duplicate jp_va entries removed from remap")

    # Write text bank
    OUT_BIN.write_bytes(bytes(text_bank))

    # Write sparse remap (same format the Translate hook expects at REMAP_BASE)
    mr_buf = bytearray()
    mr_buf.extend(struct.pack("<I", len(msg_remap)))
    for jp_va, en_va in msg_remap:
        mr_buf.extend(struct.pack("<II", jp_va, en_va))
    OUT_MSG_REMAP_BIN.write_bytes(bytes(mr_buf))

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
    ]
    if unmapped_total:
        report.append("")
        report.append("## Unmappable chars (substituted with '?')")
        for va, chars in unmapped_total[:30]:
            uniq = sorted(set(chars))
            report.append(f"- 0x{va:08x}: {uniq!r}")
        if len(unmapped_total) > 30:
            report.append(f"- ... and {len(unmapped_total)-30} more rows")
    OUT_REPORT_MD.write_text("\n".join(report) + "\n", encoding="utf-8")

    print()
    print(f"Wrote {OUT_BIN}           ({len(text_bank):,} bytes)")
    print(f"Wrote {OUT_MSG_REMAP_BIN} ({len(mr_buf):,} bytes, {len(msg_remap)} entries)")
    print(f"Wrote {OUT_PTR_PATCHES}   ({len(ptr_patches)} pointer patches)")
    print(f"Wrote {OUT_REPORT_MD}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sample", action="store_true",
                    help="Use the sample translation file for a demo build.")
    args = ap.parse_args()
    return relocate(sample=args.sample)


if __name__ == "__main__":
    raise SystemExit(main())
