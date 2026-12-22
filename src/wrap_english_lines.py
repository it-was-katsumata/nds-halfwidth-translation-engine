"""Wrap the English column to the width of the screen each line appears on.

The game does not wrap text: the Japanese script has a ``␤`` at every line end,
and the English needs the same.

Input: ``translation_data/translated_script.tsv``. ``␤`` marks a line break (a
literal ``\\n`` is accepted too); ``/`` is ordinary text (``pass/fail``).
Output: ``translation_data/translated_wrapped.tsv``, same columns, ``english``
rewritten with ``␤`` at the line ends.

Rules
-----
1. Width and number of lines come from the screen the address belongs to
   (``text_rules.SCREEN_LAYOUT``).
2. Most screens are reflowed: the breaks in the input are joined and the text is
   wrapped again. Screens whose breaks carry meaning (map bubbles, schedule, shift
   warnings) keep them, and only longer lines are wrapped further.
3. A line breaks at its last space that fits. Placeholders count as the width of
   the value they show.
4. The build stops when a text needs more lines than its screen has, or when a
   single word is wider than the screen.

Usage::

    python src/wrap_english_lines.py
    python src/wrap_english_lines.py --max-width 36   # tighter dialogue
"""
from __future__ import annotations

import argparse
import io
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from text_rules import PLACEHOLDER_WIDTH, SCREEN_LAYOUT, columns, screen_kind  # noqa: E402
from text_rules import JOB_NAME_WIDTH, WIDE_CHARS  # noqa: E402

_PH_RE = re.compile("|".join(re.escape(p) for p in PLACEHOLDER_WIDTH))

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def _find_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "translation_data" / "script_map.tsv").is_file():
            return p
    return start


ROOT       = _find_root(Path(__file__).resolve().parents[1])
DEFAULT_IN  = ROOT / "translation_data" / "translated_script.tsv"
DEFAULT_OUT = ROOT / "translation_data" / "translated_wrapped.tsv"


def normalise_newlines(text: str) -> str:
    """Collapse the ``␤`` / literal ``\\n`` / CR break encodings to ``\\n``.

    ``/`` is literal text and is left alone.
    """
    text = text.replace("␤", "\n")
    text = text.replace("\\n", "\n")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text


_PAD = "\uF8FF"


def wrap_line(line: str, max_width: int) -> list[str]:
    """Greedy wrap a single line; return list of wrapped sub-lines.

    Preserves leading whitespace (counted toward width). Never re-flows
    across an existing break. Splits a word only as a last resort when no
    space exists in the [0, max_width] window.

    A placeholder counts as the width its value renders at
    (``text_rules.PLACEHOLDER_WIDTH``), not as its own text: the player's
    name prints in half-width letters (Hook 5), so ``[NAME]`` takes up to 8
    columns.
    """
    tokens: list[str] = []

    widths: list[int] = []

    def _stand_in(m: re.Match) -> str:
        tokens.append(m.group(0))
        job = m.group(0) == "[NAME]" and line[m.end():m.end() + 1].isalpha()
        widths.append(JOB_NAME_WIDTH if job else PLACEHOLDER_WIDTH[m.group(0)])
        return chr(0xE000 + len(tokens) - 1) * widths[-1]

    measured = _PH_RE.sub(_stand_in, line)
    # full-width symbols take two columns: pad each one while measuring
    measured = "".join(c + _PAD if c in WIDE_CHARS else c for c in measured)
    pieces = [p.replace(_PAD, "") for p in _wrap_plain(measured, max_width)]
    if not tokens:
        return pieces
    out = []
    for piece in pieces:
        for k, tok in enumerate(tokens):
            piece = piece.replace(chr(0xE000 + k) * widths[k], tok)
        out.append(piece)
    if any(0xE000 <= ord(c) < 0xE000 + len(tokens) for p in out for c in p):
        return _wrap_plain(line, max_width)   # a placeholder was hard-split; fall back
    return out


def _wrap_plain(line: str, max_width: int) -> list[str]:
    if len(line) <= max_width:
        return [line]
    out: list[str] = []
    i = 0
    n = len(line)
    while n - i > max_width:
        # Find the rightmost space in line[i .. i+max_width]
        end = i + max_width
        if line[end] == _PAD:       # never between a wide symbol and its second column
            end -= 1
        k = line.rfind(" ", i, end + 1)
        if k <= i:
            # No space in window: split the word (main() reports it as an error)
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
    # A leading space is a separator: the game prints a value (place or job
    # name) right before these strings (' is closed today', ' 00 Change OK').
    lead = " " if text[:1] == " " and text.strip() else ""
    single = " ".join(ln.strip() for ln in text.split("\n") if ln.strip())
    pieces = wrap_line(single, max_width - len(lead))
    if lead and pieces:
        pieces[0] = lead + pieces[0]
    truncated = len(pieces) > max_lines
    if truncated:
        pieces = pieces[:max_lines]
    return "\n".join(pieces), truncated


EMAIL_WIDTH = 34          # mail screen columns
EMAIL_HEADER_INDENT = 6   # clears the mail/antenna icons, as the JP does
EMAIL_BODY_INDENT = 2
EMAIL_MAX_ROWS = 8        # rows the mail box shows; leading newlines aren't drawn


def format_email(text: str, leading_newlines: int = 0) -> str:
    """Lay out ``FROM: x␤SUBJ: y␤body`` (or ``TO: x...`` for sent mail) the way the JP mails are laid out.

    JP: ``\\n``*k, ``      F:<sender>``, ``      S:<subject>``, a blank line,
    then the body indented two spaces.  *leading_newlines* is k, taken from
    the JP message.  Returns text with ``\\n`` newlines.
    """
    parts = normalise_newlines(text).split("\n", 2)
    if len(parts) < 3:
        raise ValueError(f"email without FROM/SUBJ/body breaks: {text[:60]!r}")
    sender, subject, body = (p.strip() for p in parts)
    body = " ".join(ln.strip() for ln in body.split("\n") if ln.strip())
    # Indents use the full-width space (U+3000, encoded 92 10) like the JP:
    # the mail renderer drops leading ASCII spaces on body lines. Each one is
    # two columns wide.
    pad = "　" * EMAIL_HEADER_INDENT
    lines = [pad + sender, pad + subject, ""]
    for head in lines[:2]:
        if len(wrap_line(head, EMAIL_WIDTH)) > 1:
            raise ValueError(f"email header is wider than {EMAIL_WIDTH} columns: {head.strip()!r}")
    lines += ["　" * EMAIL_BODY_INDENT + ln
              for ln in wrap_line(body, EMAIL_WIDTH - 2 * EMAIL_BODY_INDENT)]
    if len(lines) > EMAIL_MAX_ROWS:
        raise ValueError(f"email needs {len(lines)} rows, the mail box shows "
                         f"{EMAIL_MAX_ROWS} (header 2 + blank + body); shorten: {text[:60]!r}")
    return "\n" * leading_newlines + "\n".join(lines)


def is_email(text: str) -> bool:
    return normalise_newlines(text).lstrip("\n ").startswith(("FROM:", "TO:"))


def wrap_preserve_breaks(text: str, max_width: int,
                         max_lines: int = 6) -> tuple[str, bool]:
    """Wrap each hard-break line independently at *max_width*.

    Used for pre-formatted text like location-info bubbles where existing
    ``␤`` marks semantic line breaks (e.g. ``Closed on Wed␤.Clothing``).
    Those breaks are preserved; only individual segments that exceed
    *max_width* are word-wrapped further.

    Unlike ``wrap_english``, this splits on ``␤`` only and does not reflow;
    everything else (e.g. ``Closed Sat/Sun``) is kept as written.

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
    args = ap.parse_args()

    if args.sample:
        args.input = SAMPLE_IN
        if args.output == DEFAULT_OUT:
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
    too_wide: list[tuple[str, int, str]] = []      # (va, screen width, word)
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
        # Width / line budget come from the screen the VA renders on
        # (text_rules.SCREEN_LAYOUT; ranges shared with relocate_script).
        va_str = parts[i_va] if i_va >= 0 else ""
        kind = screen_kind(int(va_str, 16)) if va_str else "dialog"
        if kind == "location":
            # Location names + other location data: preserve formatting
            # exactly as written (these render in wider labels, not bubbles).
            out_lines.append("\t".join(parts))
            continue
        width, max_lines, preserve_breaks = SCREEN_LAYOUT[kind]
        if kind == "dialog":
            width = args.max_width
        if preserve_breaks:
            # Location info bubbles, the schedule grid (FUN_02037d24) and
            # the shift warnings: existing ␤ are semantic separators
            # ("Closed on Wed␤.Clothing", rent trailing ␤) — wrap each
            # segment, never reflow across them.
            wrapped, truncated = wrap_preserve_breaks(old_en, width, max_lines=max_lines)
            if truncated:
                n_truncated += 1
                total_lines = sum(len(wrap_line(seg, width))
                                  for seg in old_en.split("␤") if seg.strip())
                truncated_examples.append((va_str, max_lines, total_lines, old_en[:60]))
        else:
            wrapped, truncated = wrap_english(old_en, width, max_lines,
                                               va=va_str)
            if truncated:
                n_truncated += 1
                text_norm = normalise_newlines(old_en)
                single = " ".join(ln.strip() for ln in text_norm.split("\n") if ln.strip())
                total_lines = len(wrap_line(single, width))
                truncated_examples.append((va_str, max_lines, total_lines, old_en[:60]))

        # A word wider than its screen is cut in two (or runs off the edge).
        for word in _PH_RE.sub("", normalise_newlines(old_en)).split():
            if columns(word) > width:
                too_wide.append((va_str, width, word))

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
    if n_truncated:
        print(f"  WARNING: {n_truncated} entries TRUNCATED (text exceeded max lines):")
        for va, ml, total, txt in truncated_examples:
            print(f"    {va}  ({total} lines, max {ml})  {txt!r}")
        print("ERROR: shorten these lines; their last words would be lost.")
        return 1
    if too_wide:
        print(f"ERROR: {len(too_wide)} words are wider than their screen:")
        for va, width, word in too_wide:
            print(f"    {va}  ({columns(word)} columns, the screen has {width})  {word!r}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
