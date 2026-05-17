"""Greedy 30-char word-wrap pass on the English column.

The dialogue renderer doesn't auto-wrap; the original Japanese script has
explicit ``␤`` line breaks at every dialog-box-friendly point. We need the
same for English.

Input
-----
``translation_data/translated_clean.tsv`` — the LLM output (post fix_problem_rows).
The ``english`` column may contain newlines as any of:
  - `` / ``  (translate_with_ollama.py's TSV-safe encoding)
  - ``␤``    (the same convention used in the ``decoded`` column)
  - ``\\n``  (literal backslash-n, occasionally)

Output
------
``translation_data/translated_wrapped.tsv`` — same columns, ``english`` rewritten
so that no rendered line exceeds 30 ASCII chars (the visible dialog-box
width is ~32 halfwidth glyphs at 8px each on a 256-px screen, leaving a
2-glyph safety margin). Newlines in the output column are encoded as ``␤``
so the TSV parser is unambiguous; ``relocate_script.py`` will re-normalise.

Wrapping rules
--------------
1. Existing line breaks are HARD breaks — never merged. The original Japanese
   line breaks were placed at semantic boundaries; we honour them.
2. Within each line, greedy-wrap at the rightmost space at or before column
   ``--max-width`` (default 30). If no space exists in that span, hard-wrap
   at the column (this can split a word — happens rarely on game text and is
   a sign the line should be hand-edited).
3. Leading whitespace is preserved (the staff-credits rows depend on this).
4. Empty lines are preserved.

Usage
-----
::

    python src/wrap_english_lines.py
    python src/wrap_english_lines.py --max-width 28   # tighter
    python src/wrap_english_lines.py --report-over 32 # warn lines >32 chars
"""
from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path


if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def _find_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "translation_data" / "translated_clean.tsv").is_file():
            return p
    return start


ROOT       = _find_root(Path(__file__).resolve().parents[1])
DEFAULT_IN  = ROOT / "translation_data" / "translated_script.tsv"
DEFAULT_OUT = ROOT / "translation_data" / "translated_wrapped.tsv"

# Location-info bubble VAs — Ghidra-verified from ROM pointer tables.
# These entries render inside the narrow location-info bubble (FUN_02027120)
# and must be wrapped at 15 halfwidth chars.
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


def normalise_newlines(text: str) -> str:
    """Collapse all newline/break encodings down to ``\\n``."""
    text = text.replace(" / ", "\n")
    text = text.replace("/ ", "\n")
    text = text.replace(" /", "\n")
    text = text.replace("␤", "\n")
    text = text.replace("\\n", "\n")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("/", "")
    return text


def wrap_line(line: str, max_width: int) -> list[str]:
    """Greedy wrap a single line; return list of wrapped sub-lines.

    Preserves leading whitespace (counted toward width). Never re-flows
    across an existing break. Splits a word only as a last resort when no
    space exists in the [0, max_width] window.
    """
    if len(line) <= max_width:
        return [line]
    out: list[str] = []
    i = 0
    n = len(line)
    while n - i > max_width:
        # Find the rightmost space in line[i .. i+max_width]
        end = i + max_width
        k = line.rfind(" ", i, end + 1)
        if k <= i:
            # No space in window — hard wrap (rare; flag-worthy)
            out.append(line[i:end])
            i = end
        else:
            out.append(line[i:k])
            i = k + 1   # consume the space we wrapped on
    out.append(line[i:])
    return out


def wrap_english(text: str, max_width: int, max_lines: int = 3,
                 va: str = "") -> tuple[str, bool]:
    """Wrap with ``\\n`` as the internal newline. Caller serialises to ``␤``.

    Reflows text: joins all translator-provided line breaks into a single
    paragraph, then wraps greedily to fill each row.  This maximises the
    amount of EN text visible in the 3-line dialog box.

    Returns (wrapped_text, was_truncated).
    """
    text = normalise_newlines(text)
    single = " ".join(ln.strip() for ln in text.split("\n") if ln.strip())
    pieces = wrap_line(single, max_width)
    truncated = len(pieces) > max_lines
    if truncated:
        pieces = pieces[:max_lines]
    return "\n".join(pieces), truncated


def wrap_preserve_breaks(text: str, max_width: int,
                         max_lines: int = 6) -> tuple[str, bool]:
    """Wrap each hard-break line independently at *max_width*.

    Used for pre-formatted text like location-info bubbles where existing
    ``␤`` marks semantic line breaks (e.g. ``Closed on Wed␤.Clothing``).
    Those breaks are preserved; only individual segments that exceed
    *max_width* are word-wrapped further.

    Unlike ``wrap_english``, this does NOT call ``normalise_newlines``
    (which strips ``/`` characters used as line-break markers).  Location
    info entries use ``␤`` exclusively; a bare ``/`` is literal text
    (e.g. ``Closed Sat/Sun``).

    Returns (wrapped_text, was_truncated).
    """
    # Only convert ␤ to \n — preserve all other characters as-is.
    text = text.replace("␤", "\n")
    result: list[str] = []
    for line in text.split("\n"):
        if not line.strip():
            result.append(line)
            continue
        result.extend(wrap_line(line, max_width))
    truncated = len(result) > max_lines
    if truncated:
        result = result[:max_lines]
    return "\n".join(result), truncated


SAMPLE_IN  = ROOT / "translation_data" / "sample_translated_script.tsv"
SAMPLE_OUT = ROOT / "translation_data" / "sample_wrapped.tsv"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input",  type=Path, default=DEFAULT_IN)
    ap.add_argument("--output", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--sample", action="store_true",
                    help="Use the sample translation file instead of the full one.")
    ap.add_argument("--max-width", type=int, default=38,
                    help="Max chars per rendered line (default 38).")
    ap.add_argument("--report-over", type=int, default=32,
                    help="Warn if any output line exceeds this many chars.")
    args = ap.parse_args()

    if args.sample:
        args.input = SAMPLE_IN
        args.output = SAMPLE_OUT

    if not args.input.is_file():
        print(f"ERROR: {args.input} not found"); return 1

    lines = args.input.read_text(encoding="utf-8").splitlines()
    if not lines:
        print(f"ERROR: {args.input} is empty"); return 1

    hdr = lines[0].split("\t")
    if "english" not in hdr:
        print(f"ERROR: missing 'english' column"); return 1
    i_va = hdr.index("ram_va") if "ram_va" in hdr else -1
    i_en = hdr.index("english")

    out_lines = [lines[0]]
    n_rows = 0
    n_changed = 0
    n_long = 0
    long_examples: list[tuple[str, int, str]] = []
    n_truncated = 0
    truncated_examples: list[tuple[str, int, str, int]] = []

    for ln in lines[1:]:
        if not ln.strip():
            continue
        n_rows += 1
        parts = ln.split("\t")
        # Pad to header length so we can index safely
        while len(parts) < len(hdr):
            parts.append("")
        old_en = parts[i_en]
        # Width varies by text type, determined by VA range:
        #   Question bubbles (0x020E4xxx): 16 chars (8 full-width JP chars)
        #   Location info bubbles (0x02066xxx): 16 chars (same bubble style)
        #   Notebook/schedule text (0x02080xxx-0x0208Axxx): 28 chars
        #   Dialog (everything else): 38 chars (default)
        #
        # Schedule system entries (0x02080xxx) are Category B pointer-patched
        # text with precise formatting (leading spaces, "/" prefixes, CMD
        # placeholders). DO NOT reflow — preserve exactly as written.
        width = args.max_width
        va_str = parts[i_va] if i_va >= 0 else ""
        if va_str.startswith("0x020e4"):
            width = 16
        elif va_str in LOCATION_BUBBLE_VAS:
            # Location info bubbles (Ghidra-verified): wrap at 15 chars
            # preserving existing ␤ hard breaks (semantic line separators
            # like "Closed on Wed␤.Clothing").
            wrapped, truncated = wrap_preserve_breaks(old_en, 15, max_lines=6)
            if truncated:
                n_truncated += 1
                text_norm = normalise_newlines(old_en)
                total_lines = sum(len(wrap_line(seg, 15))
                                  for seg in text_norm.split("\n") if seg.strip())
                truncated_examples.append((va_str, 6, total_lines, old_en[:60]))
            wrapped_tsv = wrapped.replace("\n", "␤")
            if wrapped_tsv != old_en:
                n_changed += 1
            parts[i_en] = wrapped_tsv
            out_lines.append("\t".join(parts))
            continue
        elif va_str.startswith("0x02066"):
            # Location names + other location data: preserve formatting
            # exactly as written (these render in wider labels, not bubbles).
            wrapped = old_en
            parts[i_en] = wrapped
            out_lines.append("\t".join(parts))
            continue
        elif va_str.startswith("0x02080") or va_str in JOB_SCHEDULE_VAS:
            # Schedule grid entries: 26-char grid via FUN_02037d24.
            # Includes 0x02080xxx (character/band/fixed events) and
            # job descriptions from table +0x10/+0x14 (JOB_SCHEDULE_VAS).
            # Word-wrap preserving existing ␤ (rent trailing ␤, etc.).
            wrapped, truncated = wrap_preserve_breaks(old_en, 26, max_lines=3)
            if truncated:
                n_truncated += 1
                text_norm = old_en.replace("␤", "\n")
                total_lines = sum(len(wrap_line(seg, 26))
                                  for seg in text_norm.split("\n") if seg.strip())
                truncated_examples.append((va_str, 3, total_lines, old_en[:60]))
            wrapped_tsv = wrapped.replace("\n", "␤")
            if wrapped_tsv != old_en:
                n_changed += 1
            parts[i_en] = wrapped_tsv
            out_lines.append("\t".join(parts))
            continue
        elif va_str >= "0x02074a" and va_str < "0x020795":
            # Narration + emails: re-wrapped by relocate_script at width 34
            width = 34
        elif va_str.startswith("0x02083"):
            # Job help text, constraints, menu options (not in JOB_SCHEDULE_VAS)
            width = 28
        elif va_str >= "0x0207ca" and va_str < "0x0207ef":
            # Item descriptions: narrow text area (14 on shop, 15 on inventory)
            width = 14
        elif va_str >= "0x0207ef" and va_str < "0x02080":
            # Memo/character info: bottom screen memo view
            width = 32
        if va_str >= "0x02074a" and va_str < "0x020795":
            max_lines = 9  # narration/emails
        elif va_str >= "0x0207ca" and va_str < "0x0207ef":
            max_lines = 6  # item descriptions
        elif va_str.startswith("0x02083") or (va_str >= "0x0207ef" and va_str < "0x02080"):
            max_lines = 8  # job help/constraints/menu / memo
        else:
            max_lines = 3  # dialog
        wrapped, truncated = wrap_english(old_en, width, max_lines,
                                           va=va_str)
        if truncated:
            n_truncated += 1
            text_norm = normalise_newlines(old_en)
            single = " ".join(ln.strip() for ln in text_norm.split("\n") if ln.strip())
            total_lines = len(wrap_line(single, width))
            truncated_examples.append((va_str, max_lines, total_lines, old_en[:60]))

        # Sanity: any line over the hard limit?
        # Only report for default dialog — other ranges have their own widths.
        if width == args.max_width:
            for sub in wrapped.split("\n"):
                if len(sub) > args.report_over:
                    n_long += 1
                    if len(long_examples) < 10:
                        va = parts[i_va] if i_va >= 0 else "?"
                        long_examples.append((va, len(sub), sub))

        # Serialise to TSV: real \n must NOT appear in the column. Use ␤.
        wrapped_tsv = wrapped.replace("\n", "␤")
        if wrapped_tsv != old_en:
            n_changed += 1
        parts[i_en] = wrapped_tsv
        out_lines.append("\t".join(parts))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(out_lines) + "\n", encoding="utf-8")

    print(f"Wrote {args.output}")
    print(f"  Rows processed:     {n_rows:,}")
    print(f"  Rows reflowed:      {n_changed:,}")
    print(f"  Lines >{args.report_over} chars: {n_long:,}")
    if long_examples:
        print(f"  First over-budget examples (manual review suggested):")
        for va, ln, txt in long_examples:
            print(f"    {va}  ({ln} chars)  {txt[:80]!r}")
    if n_truncated:
        print(f"  WARNING: {n_truncated} entries TRUNCATED (text exceeded max lines):")
        for va, ml, total, txt in truncated_examples:
            print(f"    {va}  ({total} lines, max {ml})  {txt!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
