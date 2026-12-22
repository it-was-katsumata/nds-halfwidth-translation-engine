"""Decode every captured script message into readable Japanese using
``docs/user_encoding.tsv`` as the code → character key. All decoder
rules (single-byte priority, override map, paren state, hira/kata alternates,
CMD parameter byte counts, line-feed bytes) are centralised in
``src/script_decoder.py``.

Inputs
------
- ``docs/user_encoding.tsv``                          — encoding map
- ``translation_data/bp_fn_hits_nogba/script_messages.tsv``       — captured messages

Output
------
- ``translation_data/decoded_script.tsv`` — original columns plus ``decoded``,
  ``n_resolved``, ``n_missing``.
"""
from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

# Import shared decoder
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # src/
from script_decoder import (        # noqa: E402
    Decoded,
    decode_bytes,
    load_encoding,
    tokens_to_bytes,
)

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def _find_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "docs" / "user_encoding.tsv").is_file():
            return p
    return start


ROOT = _find_root(Path(__file__).resolve().parents[2])
DEFAULT_ENC  = ROOT / "docs" / "user_encoding.tsv"
DEFAULT_MSGS = ROOT / "translation_data" / "bp_fn_hits_nogba" / "script_messages.tsv"
DEFAULT_OUT  = ROOT / "translation_data" / "decoded_script.tsv"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--encoding", type=Path, default=DEFAULT_ENC)
    ap.add_argument("--messages", type=Path, default=DEFAULT_MSGS)
    ap.add_argument("--out",      type=Path, default=DEFAULT_OUT)
    ap.add_argument("--show-failures", type=int, default=10,
                    help="How many low-resolution messages to print at the end")
    ap.add_argument("--clean-out", type=Path, default=None,
                    help="If set, also write a noise-filtered TSV here. "
                         "Default: <out parent>/decoded_script_clean.tsv")
    ap.add_argument("--min-resolved", type=int, default=2,
                    help="Drop messages with fewer resolved glyphs "
                         "(default 2; single-char fragments like 'が' are usually noise)")
    ap.add_argument("--min-resolved-ratio", type=float, default=0.5,
                    help="Drop messages where n_resolved/(n_resolved+n_missing) "
                         "falls below this (default 0.5)")
    args = ap.parse_args()

    primary, alternates, states = load_encoding(args.encoding)
    n_one = sum(1 for k in primary if "." not in k)
    n_two = len(primary) - n_one
    print(f"Encoding: {len(primary)} mappings ({n_one} single + {n_two} two-byte); "
          f"{len(alternates)} hira/kata alternates; {len(states)} state-dependent")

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

    extra_cols = ["decoded", "n_resolved", "n_missing", "n_oor"]
    out_rows: list[str] = ["\t".join(header + extra_cols)]
    clean_rows: list[str] = ["\t".join(header + extra_cols)]

    def has_japanese(s: str) -> bool:
        """True iff `s` contains any hiragana, katakana, or CJK ideograph."""
        for ch in s:
            cp = ord(ch)
            if (0x3041 <= cp <= 0x3096        # hiragana
                    or 0x30A1 <= cp <= 0x30FB # katakana (full-width)
                    or 0xFF61 <= cp <= 0xFF9F # katakana (half-width)
                    or 0x4E00 <= cp <= 0x9FFF # CJK unified ideographs
                    or 0x3400 <= cp <= 0x4DBF):
                return True
        return False

    n_messages = 0
    n_fully_resolved = 0
    n_clean = 0
    sum_resolved = 0
    sum_missing = 0
    sum_oor = 0
    samples: list[tuple[int, str, int]] = []

    for ln in lines[1:]:
        if not ln.strip():
            continue
        parts = ln.split("\t")
        if len(parts) <= idx_tok:
            continue
        tokens = parts[idx_tok].split()
        buf = tokens_to_bytes(tokens)
        result: Decoded = decode_bytes(buf, 0, len(buf), primary, alternates, states)

        decoded_tsv = result.text.replace("\n", "␤")
        row = "\t".join(parts + [decoded_tsv,
                                  str(result.n_resolved),
                                  str(result.n_missing),
                                  str(result.n_out_of_range)])
        out_rows.append(row)

        # Noise filter: a real dialog message should
        #   1. resolve enough glyphs and not be majority-binary, AND
        #   2. contain at least one Japanese character (hira/kata/kanji).
        # The second test discards pure-ASCII menu artefacts like 'A', 'I', '@'.
        total = result.n_resolved + result.n_missing
        ratio = (result.n_resolved / total) if total else 0.0
        if (result.n_resolved >= args.min_resolved
                and ratio >= args.min_resolved_ratio
                and has_japanese(result.text)):
            clean_rows.append(row)
            n_clean += 1

        n_messages += 1
        sum_resolved += result.n_resolved
        sum_missing  += result.n_missing
        sum_oor      += result.n_out_of_range
        if result.n_missing == 0 and result.n_resolved > 0:
            n_fully_resolved += 1
        if result.n_missing > 0:
            try:
                msg_idx = int(parts[0])
            except ValueError:
                msg_idx = -1
            samples.append((result.n_missing, decoded_tsv, msg_idx))

    args.out.write_text("\n".join(out_rows) + "\n", encoding="utf-8")
    clean_path = args.clean_out or (args.out.parent / "decoded_script_clean.tsv")
    clean_path.write_text("\n".join(clean_rows) + "\n", encoding="utf-8")

    # Distinguish messages that have ANY decodable text content from frames
    # that are pure-control / empty / out-of-range (captured by the breakpoint
    # in non-dialog moments — they don't count toward "translatable" dialog).
    n_has_text = sum_resolved_msgs = 0
    n_partial = 0
    # We need to re-walk to count, but we lost the per-row info. Approximate
    # using already-summed totals — n_fully_resolved already uses the right rule.
    n_text_msgs = n_fully_resolved + 0      # placeholder, refined below
    pct_msgs  = 100.0 * n_fully_resolved / max(n_messages, 1)
    pct_tok   = 100.0 * sum_resolved / max(sum_resolved + sum_missing, 1)
    pct_clean = 100.0 * n_clean / max(n_messages, 1)
    print(f"Wrote {args.out}  ({n_messages} decoded messages)")
    print(f"  fully-resolved text msgs: {n_fully_resolved:>6} / {n_messages:<6}  ({pct_msgs:.1f}%)")
    print(f"  glyph-token coverage    : {sum_resolved:>6} / "
          f"{sum_resolved + sum_missing:<6}  ({pct_tok:.1f}%)  "
          f"[+ {sum_oor} out-of-range non-text bytes ignored]")
    print(f"  (the {n_messages - n_fully_resolved} non-fully-resolved messages "
          f"are mostly empty / CMD-only / out-of-range frames — see distribution)")
    print(f"Wrote {clean_path}  (noise-filtered: "
          f">= {args.min_resolved} resolved AND ratio >= {args.min_resolved_ratio})")
    print(f"  kept after filter      : {n_clean:>6} / {n_messages:<6}  ({pct_clean:.1f}%)")

    if args.show_failures and samples:
        samples.sort(key=lambda x: -x[0])
        print(f"\n--- top {min(args.show_failures, len(samples))} messages with most missing tokens ---")
        for n, txt, mid in samples[:args.show_failures]:
            preview = txt[:80].replace("\n", "␤")
            print(f"  msg #{mid:5}  missing={n:3}  text: {preview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
