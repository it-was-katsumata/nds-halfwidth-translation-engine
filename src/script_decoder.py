"""Shared script-decoder logic for NTR-YNAJ-JPN.

Walks raw script bytes and produces decoded Japanese text. All rules below are
validated by paired sample comparison and ghidra disassembly of
``Translate_Script_To_TileIndices`` (0x02029CB4) and the renderer
``FUN_0202603C`` (0x0202603C):

  - Bytes 0x0A and 0x0D are line feeds (renderer cases 10 and 0xD jump to
    LAB_02026214). 0x16 is **not** a line break — it's a glyph byte.
  - CMD bytes 0x01..0x05, 0x09, 0x0B consume exactly one parameter byte.
    All other 0x00..0x0F bytes pass through with no parameter.
  - Bytes 0x10..0x8F resolve via the **single-byte** mapping (the inferred
    one) first, falling back to the 2-byte ``0x90.0xCC`` mapping. The
    single-byte mappings have been validated against on-screen text in 12/13
    paired captures.
  - Bytes 0x90..0x9F are 2-byte glyph leads; the next byte is the cell.
  - For codes with a ``"X or Y"`` annotation (e.g. ``き or ァ``), pick the
    variant whose script category matches the previous decoded character.
  - For codes with ``[state=N]`` annotations, ``0x1D`` at line start opens a
    state-0 paren region (rendering its state-0 form, e.g. ``（``); ``0x1E``
    inside that region renders state-0 form (``）``) and exits. Any other
    state-dependent code inside the region also renders its state-0 form.
  - Hard-coded overrides for codes whose on-screen rendering disagrees with
    every entry in user_encoding: ``0x10 -> ネ``, ``0x16 -> が``.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

# Markers that should be treated as ABSENT mappings (no real glyph data).
SKIP_MARKERS = {"[noise]", "[unused]", "[pad/noise]"}
# Markers that DO render but as a literal space (intentionally-blank cells).
SPACE_MARKERS = {"[empty space]", "[empty]"}

# Single-byte codes whose on-screen rendering disagrees with user_encoding.
# Confirmed via paired sample comparisons.
OVERRIDE: dict[str, str] = {
    "0x10": "ネ",   # samples 06/07/09: トラネス
    "0x16": "が",   # sample 09: バンドが
}

# CMD bytes that consume exactly one parameter byte after themselves.
CMD_PARAM_1 = {0x01, 0x02, 0x03, 0x04, 0x05, 0x09, 0x0B}
VALUE_MARKS = {0x01: "[NAME]", 0x05: "[NAME]", 0x02: "[VAL]", 0x03: "[VAL]"}

OPEN_PAREN_CODE  = "0x1d"  # paren-mode opener (state-0 form)
CLOSE_PAREN_CODE = "0x1e"  # paren-mode closer (state-0 form)

_STATE_RE = re.compile(r"\s*\[state=([01])\]")


class Decoded(NamedTuple):
    text: str
    tokens: list[str]
    n_resolved: int
    n_missing: int            # truly missing: 2-byte codes in pages 0x90..0x9F
                              # (the documented range) that lack a mapping
    n_out_of_range: int = 0   # 2-byte codes in pages 0xA0..0xFF; non-text per
                              # ghidra (point to font region 14+, junk RAM)


# ---------------------------------------------------------------------------
# Encoding loading
# ---------------------------------------------------------------------------

def _normalise(char: str) -> str:
    """Strip state/alternate annotations — earliest cut wins.

    Preserves a literal single space (used as the half-width-space mapping for
    0x20); a fully-stripped empty result becomes "" which the loader drops.
    """
    if char == " ":
        return " "
    char = char.strip()
    if not char or (char.startswith("[") and char.endswith("]")):
        return char
    cut = len(char)
    for sep in (" / ", " [", " or "):
        i = char.find(sep)
        if 0 < i < cut:
            cut = i
    return char[:cut].strip()


def _parse_state_forms(raw: str) -> tuple[str, str] | None:
    """Parse 'く [state=1] / （ [state=0]' -> ('く','（')."""
    if "[state=" not in raw or " / " not in raw:
        return None
    parts = [p.strip() for p in raw.split(" / ", 1)]
    forms: dict[str, str] = {}
    for p in parts:
        m = _STATE_RE.search(p)
        if not m:
            continue
        token = _STATE_RE.sub("", p).strip()
        forms[m.group(1)] = token
    if "0" in forms and "1" in forms:
        return forms["1"], forms["0"]
    return None


def load_encoding(path: Path) -> tuple[
        dict[str, str],
        dict[str, tuple[str, str]],
        dict[str, tuple[str, str]]]:
    """Load user_encoding.tsv.

    Returns:
        primary:    {code: primary_char}                — after _normalise
        alternates: {code: (kana_form, kata_form)}      — entries with " or "
        states:     {code: (state1_form, state0_form)}  — entries with [state=N]
    """
    primary: dict[str, str] = {}
    alternates: dict[str, tuple[str, str]] = {}
    states: dict[str, tuple[str, str]] = {}
    if not path.is_file():
        return primary, alternates, states
    for ln in path.read_text(encoding="utf-8").splitlines():
        if not ln.strip() or ln.startswith("#"):
            continue
        parts = ln.split("\t")
        if len(parts) < 2 or not parts[0].startswith("0x"):
            continue
        code = parts[0].strip().lower()
        # Don't pre-strip parts[1] because a deliberate single-space value
        # (e.g. half-width space for 0x20) would be erased.
        raw = parts[1].rstrip("\r\n")
        char = _normalise(raw)
        # Note: don't blanket-filter "?" — user_encoding has at least one
        # deliberate literal question-mark entry (0x90.0x3f). Filtering it would
        # break the single-byte 0x3f fallback which uses 0x90.0x3f as alias.
        if not char or char in SKIP_MARKERS:
            continue
        if char in SPACE_MARKERS:
            char = " "      # render `[empty space]`-marked cells as a space
        primary[code] = char
        if " or " in raw and " [" not in raw:
            a, _, b = raw.partition(" or ")
            primary_alt = a.strip()
            secondary = b.strip().split()[0]
            if primary_alt and secondary:
                alternates[code] = (primary_alt, secondary)
        sf = _parse_state_forms(raw)
        if sf:
            states[code] = sf
    return primary, alternates, states


# ---------------------------------------------------------------------------
# Decoder
# ---------------------------------------------------------------------------

def _is_katakana(ch: str) -> bool:
    if not ch:
        return False
    cp = ord(ch[0])
    return (0x30A1 <= cp <= 0x30FB) or (0xFF61 <= cp <= 0xFF9F)


def _is_hiragana(ch: str) -> bool:
    if not ch:
        return False
    return 0x3041 <= ord(ch[0]) <= 0x3096


def decode_bytes(buf: bytes, start: int, end: int,
                 primary: dict[str, str],
                 alternates: dict[str, tuple[str, str]],
                 states: dict[str, tuple[str, str]],
                 value_marks: bool = False) -> Decoded:
    """Walk the byte slice ``buf[start:end]`` and produce decoded text.

    With *value_marks*, the places where the game inserts a value show as ``[NAME]``
    (CMD 01 / 05: a character, the player or a job) and ``[VAL]`` (CMD 02 / 03: a number).
    """
    parts: list[str] = []
    tokens: list[str] = []
    last_visible = ""
    at_line_start = True
    paren_state = False
    n_resolved = n_missing = n_out_of_range = 0
    pos = start

    def lookup(code: str) -> str | None:
        return OVERRIDE.get(code) or primary.get(code)

    def pick_variant(code: str, default: str | None) -> str | None:
        if code not in alternates:
            return default
        a, b = alternates[code]
        if _is_katakana(last_visible):
            return b if _is_katakana(b) else a
        if _is_hiragana(last_visible):
            return a if _is_hiragana(a) else b
        return default

    current_page = 0x90  # sticky page state (reset at message entry)
    while pos < end:
        b = buf[pos]
        if b == 0x00:
            break
        if b in (0x0A, 0x0D):
            parts.append("␤")
            tokens.append("LF")
            last_visible = ""
            at_line_start = True
            pos += 1
            continue
        if b < 0x10:
            tokens.append(f"CMD_{b:02x}")
            if value_marks and b in VALUE_MARKS:
                parts.append(VALUE_MARKS[b])
            extra = 1 if b in CMD_PARAM_1 else 0
            pos += 1 + extra
            continue
        if 0x10 <= b <= 0x8F:
            tokens.append(f"r:{b:02x}")
            single_code = f"0x{b:02x}"
            page_code   = f"0x{current_page:02x}.0x{b:02x}"
            two_code    = f"0x90.0x{b:02x}"
            if (single_code == OPEN_PAREN_CODE and at_line_start
                    and single_code in states):
                paren_state = True
                ch = states[single_code][1]
            elif (single_code == CLOSE_PAREN_CODE and paren_state
                    and single_code in states):
                ch = states[single_code][1]
                paren_state = False
            elif paren_state and single_code in states:
                ch = states[single_code][1]
            else:
                ch = lookup(page_code) or lookup(single_code) or lookup(two_code)
                ch = pick_variant(page_code, ch) or pick_variant(single_code, ch) or ch
            if ch:
                parts.append(ch)
                last_visible = ch
                n_resolved += 1
            else:
                parts.append(f"[?{b:02x}]")
                n_missing += 1
            at_line_start = False
            pos += 1
            continue
        if 0x90 <= b <= 0xFF:
            current_page = b  # update sticky page state
            # Per FUN_0202603C disassembly: bytes >= 0x90 are 2-byte glyph leads
            # — they configure iStack_30 for the NEXT byte's render and emit
            # nothing themselves. The next byte is the cell only if it's in
            # 0x10..0x8F. If the next byte is 0x00 (EOM), 0x01..0x0F (control),
            # or another 0x90+ lead, the previous lead was just a page-setup
            # whose cell was never rendered — we consume only the lead byte and
            # let the main loop handle the next byte.
            if pos + 1 >= end:
                tokens.append(f"g_lead:{b:02x}")
                pos += 1
                continue
            b2 = buf[pos + 1]
            if not (0x10 <= b2 <= 0x8F):
                # Lead-only: page setup with no following cell. Emit silently;
                # subsequent loop iteration will process b2 as EOM/control/lead.
                tokens.append(f"g_lead:{b:02x}")
                pos += 1
                continue
            tokens.append(f"g:{b:02x}{b2:02x}")
            code = f"0x{b:02x}.0x{b2:02x}"
            ch = lookup(code)
            ch = pick_variant(code, ch) or ch
            if ch:
                parts.append(ch)
                last_visible = ch
                n_resolved += 1
            elif b > 0x9F:
                # Outside the documented 0x90..0x9F page range — these bytes
                # point at font region 14+ (junk RAM) per ghidra. Not real
                # text; tag as out-of-range rather than missing.
                parts.append(f"[oor:{b:02x}{b2:02x}]")
                n_out_of_range += 1
            else:
                parts.append(f"[?{b:02x}{b2:02x}]")
                n_missing += 1
            at_line_start = False
            pos += 2
            continue
    return Decoded("".join(parts), tokens, n_resolved, n_missing, n_out_of_range)


# ---------------------------------------------------------------------------
# Token-stream -> bytes (for messages already tokenised in script_messages.tsv)
# ---------------------------------------------------------------------------

_GLYPH_RE  = re.compile(r"^g:([0-9a-fA-F]{4})$")
_RAW_RE    = re.compile(r"^r:([0-9a-fA-F]{2})$")
_HEX_PAREN = re.compile(r"^(?:META|CMD)_[0-9a-fA-F]+\??\(([0-9a-fA-F]+)\)$")


def tokens_to_bytes(tokens: list[str]) -> bytes:
    """Reconstruct the original byte stream from tokenised form."""
    out = bytearray()
    for tok in tokens:
        if tok == "LF":
            out.append(0x0A)
            continue
        if tok == "EOM":
            out.append(0x00)
            continue
        m = _GLYPH_RE.match(tok)
        if m:
            out.extend(bytes.fromhex(m.group(1)))
            continue
        m = _RAW_RE.match(tok)
        if m:
            out.append(int(m.group(1), 16))
            continue
        m = _HEX_PAREN.match(tok)
        if m:
            out.extend(bytes.fromhex(m.group(1)))
            continue
        # Unknown token — skip
    return bytes(out)
