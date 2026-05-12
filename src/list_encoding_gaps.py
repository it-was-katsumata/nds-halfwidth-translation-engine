"""List unmapped (`?`) rows from encoding_full_coverage.tsv for transcribing.

Rows where `char` is `?` but `source` is `user_encoding` (e.g. literal U+003F
for 0x90.0x3f) are treated as filled, not gaps.

Writes:
  - translation_data/encoding_gaps_priority.tsv — all `?` rows, by script_digraph_freq desc
  - translation_data/encoding_gaps_two_byte_no_idx.tsv — two-byte, no idx_1bpp_2560
  - translation_data/encoding_gaps_two_byte_with_idx.tsv — two-byte, has idx (1BPP path)
  - translation_data/encoding_gaps_single_byte.tsv — single-byte `?` only
  - translation_data/encoding_gaps_top{N}.tsv — (optional) first N rows of the filtered
    priority list, for small batch TSVs → append to encoding_inferred

Options:
  --top N          also write encoding_gaps_top{N}.tsv (N priority rows, same filters)
  --stats-only     print counts only
  --single-byte    only 0xNN (no dot) keys
  --with-idx       only rows with non-empty idx_1bpp_2560 (1BPP hover path)
  --no-idx         only two-byte rows with empty idx (need other evidence)

Regenerate full matrix first: python src/build_encoding_full_coverage.py
"""
from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FULL = ROOT / "translation_data" / "encoding_full_coverage.tsv"
OUT_PRI = ROOT / "translation_data" / "encoding_gaps_priority.tsv"
OUT_NOIDX = ROOT / "translation_data" / "encoding_gaps_two_byte_no_idx.tsv"
OUT_SB = ROOT / "translation_data" / "encoding_gaps_single_byte.tsv"
OUT_IDX = ROOT / "translation_data" / "encoding_gaps_two_byte_with_idx.tsv"


def is_q(char: str) -> bool:
    return char.strip() == "?"


def is_gap_row(r: dict[str, str]) -> bool:
    """True if this row is still an open mapping gap for transcribing.

    `char` is `?` from the merge, but user_encoding wins with a literal question
    mark U+003F for some codes (e.g. 0x90.0x3f) — those are not unmapped gaps.
    """
    if not is_q(r.get("char", "")):
        return False
    if r.get("source", "").strip() == "user_encoding":
        return False
    return True


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--top",
        type=int,
        default=0,
        metavar="N",
        help="also write encoding_gaps_top{N}.tsv with first N priority rows (same filters as main output)",
    )
    p.add_argument("--stats-only", action="store_true")
    p.add_argument("--single-byte", action="store_true")
    p.add_argument("--with-idx", action="store_true")
    p.add_argument("--no-idx", action="store_true")
    args = p.parse_args()

    if not FULL.is_file():
        print(f"Missing {FULL}; run build_encoding_full_coverage.py first")
        return 1

    lines = FULL.read_text(encoding="utf-8").splitlines()
    header = None
    rows: list[dict[str, str]] = []
    for line in lines:
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if parts[0] == "code":
            header = parts
            continue
        if not header or len(parts) < 2:
            continue
        d = {header[i]: (parts[i] if i < len(parts) else "") for i in range(len(header))}
        rows.append(d)

    n_total = len(rows)
    n_q = sum(1 for r in rows if is_gap_row(r))
    n_filled = n_total - n_q
    n_sb = sum(1 for r in rows if "." not in r.get("code", ""))
    n_tb = n_total - n_sb

    if args.stats_only:
        print(f"encoding_full_coverage: total={n_total} filled={n_filled} unmapped_?={n_q}")
        print(f"  single-byte keys: {n_sb}  two-byte keys: {n_tb}")
        return 0

    def freq_key(r: dict[str, str]) -> int:
        f = r.get("script_digraph_freq", "").strip()
        if not f or not f.isdigit():
            return -1
        return int(f)

    gaps = [r for r in rows if is_gap_row(r)]
    if args.single_byte:
        gaps = [r for r in gaps if "." not in r.get("code", "")]
    else:
        if args.with_idx:
            gaps = [r for r in gaps if r.get("idx_1bpp_2560", "").strip()]
        if args.no_idx:
            gaps = [
                r
                for r in gaps
                if "." in r.get("code", "")
                and not r.get("idx_1bpp_2560", "").strip()
            ]

    gaps.sort(key=freq_key, reverse=True)

    out_lines = ["\t".join(header or [])]
    for r in gaps:
        out_lines.append("\t".join(r.get(h, "") for h in (header or [])))
    OUT_PRI.parent.mkdir(parents=True, exist_ok=True)
    OUT_PRI.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_PRI} ({len(gaps)} rows)")

    if args.top > 0:
        top = gaps[: args.top]
        out_top = ROOT / "translation_data" / f"encoding_gaps_top{args.top}.tsv"
        top_lines: list[str] = ["\t".join(header or [])]
        for r in top:
            top_lines.append("\t".join(r.get(h, "") for h in (header or [])))
        out_top.write_text("\n".join(top_lines) + "\n", encoding="utf-8")
        print(f"Wrote {out_top} ({len(top)} rows, cap {args.top})")

    # two-byte, no 1BPP index, still ?
    g2 = [
        r
        for r in rows
        if is_gap_row(r)
        and "." in r.get("code", "")
        and not r.get("idx_1bpp_2560", "").strip()
    ]
    g2.sort(key=freq_key, reverse=True)
    h2 = header or []
    lines2 = ["\t".join(h2)]
    for r in g2:
        lines2.append("\t".join(r.get(x, "") for x in h2))
    OUT_NOIDX.write_text("\n".join(lines2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_NOIDX} ({len(g2)} two-byte ? rows with no idx_1bpp_2560)")

    gsb = [
        r
        for r in rows
        if is_gap_row(r) and "." not in r.get("code", "")
    ]
    gsb.sort(key=lambda r: int(r.get("code", "0x00").replace("0x", ""), 16))
    lines3 = ["\t".join(h2)]
    for r in gsb:
        lines3.append("\t".join(r.get(x, "") for x in h2))
    OUT_SB.write_text("\n".join(lines3) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_SB} ({len(gsb)} single-byte ? rows)")

    gidx = [
        r
        for r in rows
        if is_gap_row(r)
        and "." in r.get("code", "")
        and r.get("idx_1bpp_2560", "").strip()
    ]
    gidx.sort(key=freq_key, reverse=True)
    lines4 = ["\t".join(h2)]
    for r in gidx:
        lines4.append("\t".join(r.get(x, "") for x in h2))
    OUT_IDX.write_text("\n".join(lines4) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_IDX} ({len(gidx)} two-byte ? rows with idx_1bpp_2560; use 1BPP viewer)")

    print(f"stats: total={n_total} filled={n_filled} ?= {n_q}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
