"""Lint the English column before it is wrapped and encoded.

Fails (exit 1) on rows that would encode silently wrong:

``unknown_token``
    A ``[TOKEN]`` that is not a known placeholder (``text_rules.PLACEHOLDER_CMDS``).
    It encodes as literal text — ``[BLAST]`` renders as ``(BLAST)`` — and
    inserts no dynamic value.
``placeholder_adjacent``
    A placeholder immediately followed by a word character, apostrophe or
    hyphen (``[NAME]'s``, ``[NAME]-chan``).  Some runtime values carry a
    trailing space, so the suffix renders detached.
``truncated``
    The English looks cut off: it ends on a dangling article/preposition
    (``is closed to``) or a stray single letter (``do y``), or ends
    mid-word while the Japanese ends a sentence (``mini casse``).

Rows that are fine as they are go in ``translation_data/lint_allowlist.tsv``
(``ram_va<TAB>check<TAB>note``; ``*`` accepts every check for that VA).  The
same file accepts relocate_script.py's placeholder/CMD binding problems.

Usage::

    python src/lint_translations.py
    python src/lint_translations.py --sample
    python src/lint_translations.py --report lint_report.tsv
"""
from __future__ import annotations

import argparse
import io
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from text_rules import (  # noqa: E402
    ALLOWLIST_TSV_NAME, PLACEHOLDER_CMDS, is_allowed, load_allowlist,
)

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

ROOT       = Path(__file__).resolve().parents[1]
DEFAULT_IN = ROOT / "translation_data" / "translated_script.tsv"
SAMPLE_IN  = ROOT / "translation_data" / "sample_translated_script.tsv"
ALLOWLIST  = ROOT / "translation_data" / ALLOWLIST_TSV_NAME

TOKEN_RE = re.compile(r"\[[A-Za-z][A-Za-z0-9_]*\]")
ADJACENT_RE = re.compile(
    "(" + "|".join(re.escape(p) for p in PLACEHOLDER_CMDS) + r")(?=['’\-]?[A-Za-z0-9])")

# Words an English line can't end on.
DANGLING_WORDS = frozenset({
    "a", "an", "the", "to", "of", "and", "or", "but", "with", "from", "into",
    "than", "my", "your", "our", "their", "its",
})
JP_SENTENCE_END = ("。", "！", "？", "!", "?")


def truncation_reason(english: str, decoded: str) -> str | None:
    text = english.replace("␤", " ").strip()
    if not text or not text[-1].isalpha():
        return None
    words = text.split()
    last = re.sub(r"[^A-Za-z]", "", words[-1]).lower()
    if len(words) >= 2 and last in DANGLING_WORDS:
        return f"ends on dangling {words[-1]!r}"
    if len(words) >= 2 and len(last) == 1 and last != "i":
        return f"ends on stray letter {words[-1]!r}"
    if text[-1].islower() and decoded.replace("␤", " ").rstrip().endswith(JP_SENTENCE_END):
        return f"ends mid-word; JP ends {decoded.rstrip()[-6:]!r}"
    return None


def lint_rows(rows: list[dict]) -> list[tuple[int, str, str, str, str]]:
    """Return (va, check, detail, english, decoded) for every finding."""
    found: list[tuple[int, str, str, str, str]] = []
    for r in rows:
        en = r.get("english", "")
        if not en.strip():
            continue
        va = int(r["ram_va"], 16)
        dec = r.get("decoded", "")
        unknown = sorted({t for t in TOKEN_RE.findall(en) if t not in PLACEHOLDER_CMDS})
        if unknown:
            found.append((va, "unknown_token", " ".join(unknown), en, dec))
        adjacent = sorted({en[m.start():m.end() + 3] for m in ADJACENT_RE.finditer(en)})
        if adjacent:
            found.append((va, "placeholder_adjacent", " ".join(adjacent), en, dec))
        reason = truncation_reason(en, dec)
        if reason:
            found.append((va, "truncated", reason, en, dec))
    return found


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", type=Path, default=DEFAULT_IN)
    ap.add_argument("--sample", action="store_true",
                    help="Lint the sample translation file instead of the full one.")
    ap.add_argument("--allowlist", type=Path, default=ALLOWLIST)
    ap.add_argument("--report", type=Path,
                    help="Also write every finding to this TSV.")
    args = ap.parse_args()
    if args.sample:
        args.input = SAMPLE_IN

    if not args.input.is_file():
        print(f"ERROR: {args.input} not found"); return 1
    lines = args.input.read_text(encoding="utf-8").splitlines()
    hdr = lines[0].split("\t")
    rows = [dict(zip(hdr, ln.split("\t"))) for ln in lines[1:] if ln.strip()]

    allow = load_allowlist(args.allowlist)
    found = lint_rows(rows)
    blocking = [f for f in found if not is_allowed(allow, f[0], f[1])]

    if args.report:
        rep = ["ram_va\tcheck\tallowlisted\tdetail\tdecoded\tenglish"]
        for va, check, detail, en, dec in found:
            ok = "yes" if is_allowed(allow, va, check) else "no"
            rep.append(f"0x{va:08x}\t{check}\t{ok}\t{detail}\t{dec}\t{en}")
        args.report.write_text("\n".join(rep) + "\n", encoding="utf-8")

    by_check: dict[str, list] = defaultdict(list)
    for f in blocking:
        by_check[f[1]].append(f)
    print(f"Linted {len(rows):,} rows of {args.input.name}: {len(found)} findings, "
          f"{len(found) - len(blocking)} allowlisted, {len(blocking)} blocking")
    for check in sorted(by_check):
        hits = by_check[check]
        print(f"\n{check} ({len(hits)} rows):")
        for va, _, detail, en, dec in hits:
            print(f"  0x{va:08x}  {detail}")
            print(f"              EN {en[:70]!r}")
            if check == "truncated":
                print(f"              JP {dec[:40]!r}")
    if blocking:
        print(f"\nFAIL: fix the rows above in {args.input.name}, or accept them in "
              f"{args.allowlist} as 'ram_va<TAB>check<TAB>note'.")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
