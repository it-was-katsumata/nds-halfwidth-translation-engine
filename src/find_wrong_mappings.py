"""Surface user_encoding entries that are probably wrong.

Heuristic: classify every mapped character by Unicode block (hiragana, katakana,
kanji, ASCII, punctuation/other). For each script message, look at every
glyph token and count its neighbours' categories. A code whose own character
category clashes with its typical neighbour context is suspicious — e.g. a
char mapped to ASCII letter "W" that consistently appears between two
hiragana/kanji is almost certainly a mis-identification of a small kana.

Inputs
------
- docs/user_encoding.tsv
- translation_data/bp_fn_hits_nogba/script_messages.tsv

Output
------
- translation_data/suspect_mappings.tsv  ranked by suspicion score, with the
  current mapping, dominant neighbour category, and the worst sample contexts.
"""
from __future__ import annotations

import argparse
import io
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def _find_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "docs" / "user_encoding.tsv").is_file():
            return p
    return start


ROOT = _find_root(Path(__file__).resolve().parents[1])
DEFAULT_ENC  = ROOT / "docs" / "user_encoding.tsv"
DEFAULT_MSGS = ROOT / "translation_data" / "bp_fn_hits_nogba" / "script_messages.tsv"
DEFAULT_OUT  = ROOT / "translation_data" / "suspect_mappings.tsv"

SKIP_MARKERS = {"[noise]", "[unused]", "[pad/noise]", "[empty space]"}

_GLYPH_RE = re.compile(r"^g:([0-9a-fA-F]{4})$")
_RAW_RE   = re.compile(r"^r:([0-9a-fA-F]{2})$")


def _normalise(char: str) -> str:
    char = char.strip()
    if not char or char.startswith("["):
        return char
    for sep in (" / ", " ["):
        i = char.find(sep)
        if i > 0:
            char = char[:i]
            break
    return char.strip()


def categorize(ch: str) -> str:
    """Map a single character to a coarse category."""
    if not ch:
        return "empty"
    cp = ord(ch[0])
    if 0x3041 <= cp <= 0x3096:
        return "hiragana"
    if (0x30A1 <= cp <= 0x30FB) or (0xFF61 <= cp <= 0xFF9F):
        return "katakana"
    if 0x4E00 <= cp <= 0x9FFF:
        return "kanji"
    if 0x0021 <= cp <= 0x007E:
        return "ascii"
    if 0xFF01 <= cp <= 0xFF5E:
        return "ascii"
    if cp == 0x30FC or cp == 0xFF65:  # ー prolonged sound mark / middle dot
        return "katakana"
    return "punct"


def load_encoding(path: Path) -> dict[str, str]:
    enc: dict[str, str] = {}
    if not path.is_file():
        return enc
    for ln in path.read_text(encoding="utf-8").splitlines():
        if not ln.strip() or ln.startswith("#"):
            continue
        parts = ln.split("\t")
        if len(parts) < 2 or not parts[0].startswith("0x"):
            continue
        char = _normalise(parts[1])
        if not char or char in SKIP_MARKERS or char == "?":
            continue
        enc[parts[0].lower()] = char
    return enc


def code_for_token(tok: str) -> str | None:
    """Return canonical encoding key for a token, with single->2byte fallback."""
    m = _GLYPH_RE.match(tok)
    if m:
        s = m.group(1).lower()
        return f"0x{s[:2]}.0x{s[2:]}"
    m = _RAW_RE.match(tok)
    if m:
        return f"0x{m.group(1).lower()}"
    return None


def resolve_token(tok: str, enc: dict[str, str]) -> tuple[str | None, str | None]:
    """(canonical_code, mapped_char). Honours the single->0x90.xx fallback."""
    code = code_for_token(tok)
    if code is None:
        return None, None
    if code in enc:
        return code, enc[code]
    if code.startswith("0x") and "." not in code:
        # try 0x90.0xCC fallback
        cc = code[2:]
        alt = f"0x90.0x{cc}"
        if alt in enc:
            return code, enc[alt]
    return code, None


def neighbour_categories(tokens: list[str], enc: dict[str, str], pos: int,
                          radius: int = 2) -> Counter:
    """Count categories of resolvable neighbours within +/- radius (skipping the
    target token at `pos` and any unresolved tokens)."""
    counts: Counter = Counter()
    for off in range(-radius, radius + 1):
        if off == 0:
            continue
        j = pos + off
        if not (0 <= j < len(tokens)):
            continue
        _, ch = resolve_token(tokens[j], enc)
        if ch:
            counts[categorize(ch)] += 1
    return counts


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--encoding", type=Path, default=DEFAULT_ENC)
    ap.add_argument("--messages", type=Path, default=DEFAULT_MSGS)
    ap.add_argument("--out",      type=Path, default=DEFAULT_OUT)
    ap.add_argument("--radius",   type=int, default=2,
                    help="Neighbours to consider on each side (default 2)")
    ap.add_argument("--min-occurrences", type=int, default=3,
                    help="Skip codes with fewer than this many occurrences")
    ap.add_argument("--top", type=int, default=80,
                    help="Number of suspect rows to print at the end")
    args = ap.parse_args()

    enc = load_encoding(args.encoding)
    print(f"Encoding: {len(enc)} mappings from {args.encoding.name}")

    if not args.messages.is_file():
        print(f"ERROR: {args.messages} not found")
        return 1

    lines = args.messages.read_text(encoding="utf-8").splitlines()
    if not lines:
        return 1
    header = lines[0].split("\t")
    try:
        idx_tok = header.index("tokens_compact")
    except ValueError:
        print("ERROR: tokens_compact column missing")
        return 1

    # For each code, accumulate neighbour-category counts and example contexts
    occurrences: Counter = Counter()                       # canonical_code -> count
    neighbour_counts: dict[str, Counter] = defaultdict(Counter)
    examples: dict[str, list[str]] = defaultdict(list)

    msg_count = 0
    for ln in lines[1:]:
        if not ln.strip():
            continue
        parts = ln.split("\t")
        if len(parts) <= idx_tok:
            continue
        tokens = parts[idx_tok].split()
        msg_count += 1
        for i, tok in enumerate(tokens):
            code, ch = resolve_token(tok, enc)
            if not code or not ch:
                continue
            occurrences[code] += 1
            neigh = neighbour_categories(tokens, enc, i, radius=args.radius)
            neighbour_counts[code].update(neigh)
            # Save up to 3 example contexts (window of 4 chars around)
            if len(examples[code]) < 3:
                lo = max(0, i - 3)
                hi = min(len(tokens), i + 4)
                window: list[str] = []
                for j in range(lo, hi):
                    _, c = resolve_token(tokens[j], enc)
                    if j == i:
                        window.append(f"《{ch}》")
                    elif c:
                        window.append(c)
                    else:
                        window.append("·")
                examples[code].append("".join(window))

    print(f"Scanned {msg_count} messages, {sum(occurrences.values())} resolved tokens")

    # Score: how often the code's own category disagrees with its typical neighbours.
    rows: list[tuple[float, str, str, str, str, int, str]] = []
    # (score, code, char, char_cat, dominant_neigh_cat, n, examples)
    for code, n in occurrences.items():
        if n < args.min_occurrences:
            continue
        ch = enc.get(code)
        # for single-byte codes, fall back to 0x90.xx mapping
        if not ch and code.startswith("0x") and "." not in code:
            ch = enc.get(f"0x90.0x{code[2:]}")
        if not ch:
            continue
        own_cat = categorize(ch)
        if own_cat in ("punct", "empty"):
            continue   # punctuation legitimately appears anywhere; don't flag
        nc = neighbour_counts[code]
        if not nc:
            continue
        total_n = sum(nc.values())
        # mismatch fraction = neighbours NOT in own category, weighted toward
        # neighbours that are clearly in a SPECIFIC other category (so a code
        # surrounded by punct doesn't get flagged).
        japanese_neigh = nc["hiragana"] + nc["katakana"] + nc["kanji"]
        ascii_neigh    = nc["ascii"]
        if own_cat == "ascii":
            mismatch = japanese_neigh
        else:  # hira / kata / kanji
            mismatch = ascii_neigh
        if mismatch == 0:
            continue
        mismatch_frac = mismatch / total_n
        # Score combines mismatch fraction and how often the code is used
        score = mismatch_frac * (n ** 0.5)
        # Most-common non-own category (for human label)
        sorted_neigh = nc.most_common()
        dominant = next((cat for cat, _ in sorted_neigh if cat != own_cat), "—")
        rows.append((score, code, ch, own_cat, dominant, n,
                     " | ".join(examples[code])))

    rows.sort(key=lambda r: -r[0])

    out_lines = [
        "# Suspect user_encoding mappings ranked by category mismatch score.",
        "# score = (mismatch_neighbours / total_neighbours) * sqrt(n_occurrences)",
        "# Inspect the example contexts: a char wrapped in 《》 that doesn't fit the surrounding",
        "# kana/kanji is a strong candidate for re-identification in the transcription tool.",
        "score\tcode\tchar\tchar_category\tdominant_neighbour\tn_occurrences\texample_contexts",
    ]
    for sc, code, ch, oc, dom, n, ex in rows:
        out_lines.append(f"{sc:.3f}\t{code}\t{ch}\t{oc}\t{dom}\t{n}\t{ex}")
    args.out.write_text("\n".join(out_lines) + "\n", encoding="utf-8")

    print(f"Wrote {args.out}  ({len(rows)} suspect codes)")
    if args.top:
        print(f"\n--- top {min(args.top, len(rows))} suspects (highest mismatch + use) ---")
        print(f"{'score':>6}  {'code':14}  {'char':>4}  {'cat':9}  {'dom':9}  {'n':>4}  examples")
        for sc, code, ch, oc, dom, n, ex in rows[:args.top]:
            print(f"{sc:6.2f}  {code:14}  {ch:>4}  {oc:9}  {dom:9}  {n:>4}  {ex}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
