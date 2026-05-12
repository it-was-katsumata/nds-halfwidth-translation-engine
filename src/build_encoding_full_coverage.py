"""Build translation_data/encoding_full_coverage.tsv — complete script codepoint matrix + metadata.

**Scope (100% of engine-addressable script bytes, per `encoding_inferred` header):**

- **256** single-byte codes `0x00`..`0xFF` (inclusive).
- **4096** two-byte codes: first `0x90`..`0x9F`, second `0x00`..`0xFF`.

Fills `char` from (priority, last wins):

1. `translation_data/encoding_reference.tsv` (generated baseline)
2. `translation_data/encoding_inferred.tsv` (curated)
3. `docs/user_encoding.tsv` (user-confirmed; highest priority)
4. default: `?` with `source=unmapped`, `confidence=unmapped`

Adds optional columns:

- `script_digraph_freq` — count of `((page<<8)|idx)` bigrams in script RAM
  `0x02074000..0x020A0000` across all available `sample_*_main_4mb.bin` and
  `paired_dumps/main_ram_4mb.bin`.
- `idx_1bpp_2560` — linear index into the 32×80 (2560 cell) 1BPP sheet
  (page `0x90`..`0x9F`, cell `0x10`..`0x8F` only; empty when second byte
  is outside that range; see `translation_data/1bpp_font_viewer.html`).

**Never writes** to `encoding_inferred.tsv` or `user_encoding.tsv`.

Regenerate: ``python src/build_encoding_full_coverage.py``
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INFERRED = ROOT / "translation_data" / "encoding_inferred.tsv"
USER_ENC = ROOT / "docs" / "user_encoding.tsv"
REFERENCE = ROOT / "translation_data" / "encoding_reference.tsv"
OUT = ROOT / "translation_data" / "encoding_full_coverage.tsv"
SCRIPT_LO = 0x02074000
SCRIPT_HI = 0x020A0000
MRAM_GLOBS = [
    ROOT / "translation_data" / "glyph_search" / "sample_*_main_4mb.bin",
    ROOT / "translation_data" / "paired_dumps" / "main_ram_4mb.bin",
]

RE_ROW = re.compile(
    r"^(0x[0-9a-fA-F]{2})(?:\.(?:0x)?([0-9a-fA-F]{2}))?\t",
)


def key_for(b1: int, b2: int | None) -> str:
    if b2 is None:
        return f"{b1:02x}"
    return f"{b1:02x}.{b2:02x}"


def code_display(b1: int, b2: int | None) -> str:
    if b2 is None:
        return f"0x{b1:02x}"
    return f"0x{b1:02x}.0x{b2:02x}"


def parse_tsv_rows(path: Path) -> list[tuple[str, str, str, str, str]]:
    """Return list of (code, char, confidence, source, evidence)."""
    if not path.exists():
        return []
    rows: list[tuple[str, str, str, str, str]] = []
    has_source = path.resolve() == REFERENCE.resolve()
    is_user = path.resolve() == USER_ENC.resolve()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = RE_ROW.match(line)
        if not m:
            continue
        b1 = int(m.group(1), 16)
        b2 = int(m.group(2), 16) if m.group(2) else None
        rest = line[m.end() :]
        if has_source:
            parts = rest.split("\t", 3)
            char = parts[0] if parts else ""
            conf = parts[1] if len(parts) > 1 else ""
            src = parts[2] if len(parts) > 2 else ""
            ev = (parts[3] if len(parts) > 3 else "").replace("\t", " ")
        else:
            # encoding_inferred / user_encoding: char, confidence, evidence
            parts = rest.split("\t", 2)
            char = parts[0] if parts else ""
            conf = parts[1] if len(parts) > 1 else ""
            src = "user_encoding" if is_user else "inferred"
            ev = (parts[2] if len(parts) > 2 else "").replace("\t", " ")
        rows.append((code_display(b1, b2), char, conf, src, ev))
    return rows


def dict_from_rows(
    rows: list[tuple[str, str, str, str, str]], norm_key: bool = True
) -> dict[str, tuple[str, str, str, str]]:
    out: dict[str, tuple[str, str, str, str]] = {}
    for code, ch, co, so, ev in rows:
        m = re.match(
            r"^(0x[0-9a-fA-F]{2})(?:\.(?:0x)?([0-9a-fA-F]{2}))?$", code
        )
        if not m:
            continue
        b1 = int(m.group(1), 16)
        b2 = int(m.group(2), 16) if m.group(2) else None
        k = key_for(b1, b2) if norm_key else code.lower()
        out[k] = (ch, co, so, ev)
    return out


def collect_mram_digraph_freq() -> Counter[tuple[int, int]]:
    c: Counter[tuple[int, int]] = Counter()
    seen_files: list[Path] = []
    for pat in MRAM_GLOBS:
        if pat.name == "main_ram_4mb.bin" and pat.parent.exists():
            p = pat.parent / "main_ram_4mb.bin"
            if p.is_file():
                files = [p]
            else:
                files = []
        else:
            files = list(pat.parent.glob(pat.name)) if pat.parent.is_dir() else []
        for path in files:
            if not path.is_file() or path in seen_files:
                continue
            seen_files.append(path)
            mram = path.read_bytes()
            lo, hi = SCRIPT_LO - 0x02000000, SCRIPT_HI - 0x02000000
            if lo < 0 or hi > len(mram):
                continue
            blob = mram[lo:hi]
            for i in range(len(blob) - 1):
                a, b = blob[i], blob[i + 1]
                if 0x90 <= a <= 0x9F:
                    c[(a, b)] += 1
    return c


def bpp2560_index(page: int, second: int) -> str:
    if not (0x90 <= page <= 0x9F and 0x10 <= second <= 0x8F):
        return ""
    idx = (page - 0x90) * 128 + (second - 0x10)
    return str(idx)


def main() -> int:
    inf_rows = parse_tsv_rows(INFERRED)
    user_rows = parse_tsv_rows(USER_ENC)
    ref_rows = parse_tsv_rows(REFERENCE) if REFERENCE.exists() else []
    inferred = dict_from_rows(inf_rows)
    user = dict_from_rows(user_rows)
    reference = dict_from_rows(ref_rows)
    # Merge: reference < inferred < user_encoding
    merged: dict[str, tuple[str, str, str, str]] = {**reference}
    for k, v in inferred.items():
        merged[k] = v
    for k, v in user.items():
        merged[k] = v

    dig = collect_mram_digraph_freq()

    lines: list[str] = [
        "# encoding_full_coverage.tsv — generated full matrix. Do not treat unmapped (?) as game truth.",
        "# Regenerate: python src/build_encoding_full_coverage.py",
        "#",
        "code\tchar\tconfidence\tsource\tevidence\tscript_digraph_freq\tidx_1bpp_2560",
    ]

    def emit(b1: int, b2: int | None) -> None:
        k = key_for(b1, b2)
        ev_extra = ""
        freq_val = 0
        if b2 is not None and 0x90 <= b1 <= 0x9F:
            freq_val = dig.get((b1, b2), 0)
            if freq_val:
                ev_extra = f" script_ram_pair_count={freq_val}"
        if k in merged:
            ch, co, so, ev = merged[k]
            if ev_extra and ev:
                ev = f"{ev};{ev_extra}"
            elif ev_extra:
                ev = ev_extra.strip()
        else:
            if b2 is None and 0x90 <= b1 <= 0x9F:
                ch, co, so, ev = (
                    "[2-byte lead; pair with 0x00-0xFF]",
                    "high",
                    "full_matrix",
                    "Not a stand-alone character; use 0x%02x.0x__ rows." % b1,
                )
            else:
                ch, co, so, ev = ("?", "unmapped", "unmapped", "")
            if ev_extra:
                ev = (ev + ";" if ev else "") + ev_extra.strip()
        idx_bpp = bpp2560_index(b1, b2) if b2 is not None else ""
        fr = str(freq_val) if (b2 is not None and 0x90 <= b1 <= 0x9F) else ""
        lines.append(
            f"{code_display(b1, b2)}\t{ch}\t{co}\t{so}\t{ev}\t{fr}\t{idx_bpp}"
        )

    n_single, n_pair = 0, 0
    for s in range(0x100):
        emit(s, None)
        n_single += 1
    for p in range(0x90, 0xA0):
        for t in range(0x100):
            emit(p, t)
            n_pair += 1

    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    data_lines = [ln for ln in lines[4:] if ln.strip()]
    n_q = sum(1 for ln in data_lines if len(ln.split("\t")) > 1 and ln.split("\t")[1] == "?")
    n_filled = len(data_lines) - n_q
    print(f"Wrote {OUT}")
    print(f"  data rows: {n_single} single-byte + {n_pair} digraphs = {n_single + n_pair}")
    print(
        f"  source keys (reference+inferred+user, distinct): "
        f"{len(reference)} + {len(inferred)} + {len(user)} -> {len(merged)} merged rows"
    )
    print(f"  char resolved (not '?'): {n_filled}  |  char still '?' (fill manually / OCR 1BPP): {n_q}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
