"""Shared text rules for the wrap / lint / relocate steps.

One place for the facts those scripts must agree on:

* which on-screen text area a script VA renders in (wrap width, line
  budget, and whether relocate may give it narration formatting);
* the dynamic placeholders and which CMD bytes each one may bind to;
* the lint / CMD-binding allowlist.
"""
from __future__ import annotations

from pathlib import Path

# ---------------------------------------------------------------------------
# Screen areas by VA
# ---------------------------------------------------------------------------

# Location-info bubble VAs — Ghidra-verified from ROM pointer tables.
# These entries render inside the narrow location-info bubble (FUN_02027120)
# and must be wrapped at 16 halfwidth chars.
#
# Source: struct at 0x02066700 (34 entries x 0x14, pointer at +0x0C)
#         + status label table at 0x02066158 (8 entries x 4B pointer)
#
# The SAME struct has location NAMES at +0x00 — those render in a wider
# label and must NOT be wrapped.  Zero overlap between the two sets.
LOCATION_BUBBLE_VAS: frozenset[str] = frozenset({
    # Info struct +0x0C (34 category / desc / combined entries)
    "0x020660e8", "0x020660ec", "0x020660f0", "0x020660f4",
    "0x020660f8", "0x020660fc", "0x020669b8", "0x020669bc",
    "0x020669f0", "0x02066a08", "0x02066a50", "0x02066ac0",
    "0x02066ad0", "0x02066b00", "0x02066b20", "0x02066bf0",
    "0x02066c70", "0x02066cac", "0x02066cc4", "0x02066cdc",
    "0x02066cf8", "0x02066d30", "0x02066d4c", "0x02066d68",
    "0x02066da0", "0x02066dbc", "0x02066ddc", "0x02066dfc",
    "0x02066e1c", "0x02066e3c", "0x02066e5c", "0x02066e80",
    "0x02066ea4", "0x02066ed0",
    # Status label table at 0x02066158 (8 open/closed/event labels)
    "0x02066af0", "0x02066b30", "0x02066b40", "0x02066b50",
    "0x02066b60", "0x02066b70", "0x02066b80", "0x02066ba0",
})

# Schedule grid description VAs — Ghidra-verified from job table pointers.
# These entries render in the 26-char schedule grid (FUN_02037d24) and must
# be word-wrapped at 26 halfwidth chars.
#
# Source: job table at 0x02082218 (54 entries x 0x18)
#         Field +0x14 (param_1=0): schedule descriptions v1 (54 ptrs)
#         Field +0x10 (param_1=1): schedule descriptions v2 (54 ptrs)
#
# Verified via Job_Text_Lookup (FUN_0203cc98) decompilation in Ghidra.
# The SAME table has job NAMES at +0x00 — those are inserted into dialog
# via CMD 0x05 at 38-char width and must NOT be wrapped at 26.
# Zero overlap between the two sets.
JOB_SCHEDULE_VAS: frozenset[str] = frozenset({
    # Field +0x14: schedule descriptions v1 (54 entries)
    "0x02082a48", "0x02082a84", "0x02082a98", "0x02082aac",
    "0x02082b6c", "0x02082b84", "0x02082bb4", "0x02082bcc",
    "0x02082be4", "0x02082bfc", "0x02082c14", "0x02082c2c",
    "0x02082c44", "0x02082c5c", "0x02082c74", "0x02082c90",
    "0x02082cac", "0x02082cc8", "0x02082d1c", "0x02082d38",
    "0x02082d54", "0x02082d70", "0x02082d8c", "0x02082da8",
    "0x02082dc4", "0x02082de0", "0x02082dfc", "0x02082e18",
    "0x02082e34", "0x02082e50", "0x02082e6c", "0x02082e88",
    "0x02082ea4", "0x02082ec0", "0x02082edc", "0x02082ef8",
    "0x02082f14", "0x02082f30", "0x02082f4c", "0x02082f6c",
    "0x02082f8c", "0x02082fac", "0x02082fcc", "0x02082fec",
    # Field +0x10: schedule descriptions v2 (54 entries)
    "0x0208300c", "0x0208302c", "0x0208304c", "0x0208306c",
    "0x0208308c", "0x020830ac", "0x020830cc", "0x020830ec",
    "0x0208310c", "0x0208312c", "0x0208314c", "0x0208316c",
    "0x0208318c", "0x020831ac", "0x020831cc", "0x020831ec",
    "0x0208320c", "0x0208322c", "0x0208324c", "0x0208326c",
    "0x0208328c", "0x020832ac", "0x020832cc", "0x020832ec",
    "0x0208330c", "0x0208332c", "0x0208334c", "0x0208336c",
    "0x0208338c", "0x020833ac", "0x020833f0", "0x02083414",
    "0x0208345c", "0x02083480", "0x020834a4", "0x020834c8",
    "0x020834ec", "0x02083510", "0x02083534", "0x02083558",
    "0x0208357c", "0x020835a0", "0x02083630", "0x02083654",
    "0x02083678", "0x0208369c", "0x020836c0", "0x020836e4",
    "0x02083730", "0x02083758", "0x02083780", "0x020837a8",
    "0x020837d0", "0x020837f8", "0x02083820", "0x02083848",
    "0x02083870", "0x02083898", "0x020838c0", "0x020838e8",
    "0x02083910", "0x02083938", "0x02083960", "0x02083988",
})

# Half-open [start, end) RAM VA ranges.
QUESTION_RANGE  = (0x020E4000, 0x020E5000)  # multiple-choice bubbles
LOCATION_RANGE  = (0x02066000, 0x02067000)  # location names / data
NARRATION_RANGE = (0x02074A00, 0x02079500)  # narration + emails
# Staff credits and the band line-up at the end. Every message is one page of 12 rows
# that scrolls by; the line breaks are the layout (one name per row).
CREDITS_RANGE   = (0x020774A8, 0x02077C20)
STAFF_NAMES_RANGE = (0x020774A8, 0x02077A1C)  # its staff pages: left Japanese by choice
ITEM_DESC_RANGE = (0x0207CA00, 0x0207EF00)  # shop / inventory descriptions
MEMO_RANGE      = (0x0207EF00, 0x02080000)  # bottom-screen memo / character info
SCHEDULE_RANGE  = (0x02080000, 0x02081000)  # character / band / fixed events
# Warnings in the small pop-up of the work shift screen (pointer table 0x02081870,
# drawn by FUN_0203d624): two lines of 20 letters. Each has a second row 2 bytes on.
SHIFT_WARNING_VAS: frozenset[int] = frozenset(
    va + d for d in (0, 2)
    for va in (0x020833CC, 0x020835C4, 0x02083438, 0x0208360C, 0x020835E8, 0x02083708))
# The speech bubble of the name-entry screen (pointer table 0x020E8F3C, drawn by
# FUN_02050cd4): one line of 18 letters, seen in game; the 19th is cut off.
NAME_PROMPT_VAS: frozenset[int] = frozenset({0x020E913C, 0x020E9148, 0x020E9158})
JOB_HELP_RANGE  = (0x02083000, 0x02084000)  # job help, constraints, menu options
SHOP_ORDER_RANGE = (0x020DE480, 0x020DEC40)  # '所持金 円 / < item...price円 >' order prompts
# First line of every shop order prompt (所持金 [value] 円); relocate_script builds the
# whole two-line entry from it and the item line's own row.
SHOP_MONEY_LINE = "Cash: [MONEY] yen"

# kind -> (wrap width, max lines, preserve existing ␤ breaks).
# "dialog" width is the wrapper's --max-width; "location" is never rewrapped.
SCREEN_LAYOUT: dict[str, tuple[int, int, bool]] = {
    "dialog":          (38,  3, False),
    "question":        (16,  3, False),
    "location_bubble": (16,  6, True),
    "schedule":        (26,  3, True),
    "narration":       (34,  9, False),
    "credits":         (40, 12, True),
    "shift_warning":   (20,  2, True),
    "name_prompt":     (18,  1, False),
    "job_help":        (28,  8, False),
    "item_desc":       (14,  6, False),
    "memo":            (32,  8, False),
}


def _in(va: int, rng: tuple[int, int]) -> bool:
    return rng[0] <= va < rng[1]


def screen_kind(va: int) -> str:
    """Return the screen area the message at *va* renders in."""
    va_str = f"0x{va:08x}"
    if _in(va, QUESTION_RANGE):
        return "question"
    if va_str in LOCATION_BUBBLE_VAS:
        return "location_bubble"
    if _in(va, LOCATION_RANGE):
        return "location"
    if _in(va, SCHEDULE_RANGE) or va_str in JOB_SCHEDULE_VAS:
        return "schedule"
    if _in(va, CREDITS_RANGE):
        return "credits"
    if _in(va, NARRATION_RANGE):
        return "narration"
    if va in SHIFT_WARNING_VAS:
        return "shift_warning"
    if va in NAME_PROMPT_VAS:
        return "name_prompt"
    if _in(va, JOB_HELP_RANGE):
        return "job_help"
    if _in(va, ITEM_DESC_RANGE):
        return "item_desc"
    if _in(va, MEMO_RANGE):
        return "memo"
    return "dialog"


# ---------------------------------------------------------------------------
# Dynamic placeholders
# ---------------------------------------------------------------------------

# Value CMDs, per Translate_Script_To_TileIndices (0x02029CB4):
#   0x01 XX  character / player name     0x05 XX  job name (Job_Text_Lookup)
#   0x02 XX  number, JP digit tiles      0x03 XX  number, sprintf on page 0x90
#   0x06     the character who likes the player most (one byte; endings only)
# 0x04 / 0x09 / 0x0B XX are copied through verbatim (layout / formatting) and
# never stand in for a placeholder.
TEXT_CMDS   = frozenset({0x01, 0x05})
NUMBER_CMDS = frozenset({0x02, 0x03})
PARTNER_CMDS = frozenset({0x06})
VALUE_CMDS  = TEXT_CMDS | NUMBER_CMDS | PARTNER_CMDS

# Placeholder -> the CMD bytes it may bind to.
PLACEHOLDER_CMDS: dict[str, frozenset[int]] = {
    "[NAME]": TEXT_CMDS, "[STR]": TEXT_CMDS, "[PARTNER]": PARTNER_CMDS,
    "[TIME]": NUMBER_CMDS, "[DAYS]": NUMBER_CMDS, "[MONEY]": NUMBER_CMDS,
    "[PRICE]": NUMBER_CMDS, "[INCOME]": NUMBER_CMDS, "[PAYMENT]": NUMBER_CMDS,
    "[COUNT]": NUMBER_CMDS, "[HOUR]": NUMBER_CMDS, "[MIN]": NUMBER_CMDS,
    "[COST]": NUMBER_CMDS, "[VAL]": NUMBER_CMDS,
}

# Columns a placeholder's value takes when rendered, for line wrapping.
# [NAME] is usually the player's name. It is typed in full-width letters, but
# Hook 5 (build_boot_hook.py) prints it with the half-width cells, so it takes
# at most 8 columns (the game copies at most 16 bytes = 8 letters); character
# names are shorter. A [NAME] with a letter right after it ("[NAME]shift") is a job
# name, which brings its own space and takes up to JOB_NAME_WIDTH columns.
JOB_NAME_WIDTH = 26
PLACEHOLDER_WIDTH: dict[str, int] = {
    "[NAME]": 8, "[STR]": 8, "[PARTNER]": 9,
    "[MONEY]": 6, "[PRICE]": 6, "[INCOME]": 6, "[PAYMENT]": 6, "[COST]": 6,
    "[TIME]": 3, "[DAYS]": 3, "[COUNT]": 3, "[HOUR]": 3, "[MIN]": 3, "[VAL]": 3,
}
assert set(PLACEHOLDER_WIDTH) == set(PLACEHOLDER_CMDS)

# Symbols drawn from the full-width font: two columns each.
WIDE_CHARS = frozenset("♥♪☆★◎◇•\u3000")


def columns(text: str) -> int:
    """Columns a line without placeholders takes on screen."""
    return len(text) + sum(c in WIDE_CHARS for c in text)


# ---------------------------------------------------------------------------
# Allowlist
# ---------------------------------------------------------------------------

ALLOWLIST_TSV_NAME = "lint_allowlist.tsv"
# The accepted findings of starter_lines.tsv; in the repo, always read with the allowlist.
STARTER_ALLOWLIST_NAME = "starter_allowlist.tsv"

# Check codes an allowlist row may name ("*" accepts every check for the VA).
CHECK_CODES = (
    # lint_translations.py
    "unknown_token", "truncated", "placeholder_adjacent",
    # relocate_script.py CMD binding
    "cmd_type_mismatch", "cmd_missing", "cmd_dropped", "cmd_stray",
)


def load_allowlist(path: Path) -> dict[int, set[str]]:
    """Read ``ram_va<TAB>check[<TAB>note]`` rows into {va: {check, ...}}.

    A missing file is an empty allowlist.  Blank lines, ``#`` comments and a
    ``ram_va`` header row are skipped.
    """
    allow: dict[int, set[str]] = {}
    starter = path.with_name(STARTER_ALLOWLIST_NAME)
    if starter != path and starter.is_file():
        allow = load_allowlist(starter)
    if not path.is_file():
        return allow
    for n, ln in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not ln.strip() or ln.lstrip().startswith("#"):
            continue
        parts = [p.strip() for p in ln.split("\t")]
        if parts[0] == "ram_va":
            continue
        if len(parts) < 2 or (parts[1] != "*" and parts[1] not in CHECK_CODES):
            raise ValueError(f"{path}:{n}: expected 'ram_va<TAB>check', "
                             f"check one of {CHECK_CODES} or '*': {ln!r}")
        allow.setdefault(int(parts[0], 16), set()).add(parts[1])
    return allow


def is_allowed(allow: dict[int, set[str]], va: int, check: str) -> bool:
    codes = allow.get(va, ())
    return "*" in codes or check in codes
