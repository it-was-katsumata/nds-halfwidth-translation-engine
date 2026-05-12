"""Parse encoding_inferred.tsv, check consistency, scan script RAM for gaps.

Outputs:
  docs/encoding_validation_report.md
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TSV_PATH = ROOT / "translation_data" / "encoding_inferred.tsv"
MRAM_PATH = ROOT / "translation_data" / "paired_dumps" / "main_ram_4mb.bin"
SCRIPT_LO = 0x02074000
SCRIPT_HI = 0x020A0000
# Long form: `0x92.11` or `0x92.7b` (second nybble may omit `0x`)
RE_ROW = re.compile(
    r"^(0x[0-9a-fA-F]{2})(?:\.(?:0x)?([0-9a-fA-F]{2}))?\t([^\t]+)\t",
)


def parse_tsv(path: Path) -> tuple[dict[str, str], list[str]]:
    """Return (code_key -> char_label, list of parse issues)."""
    raw = path.read_text(encoding="utf-8")
    issues: list[str] = []
    mapping: dict[str, str] = {}
    for i, line in enumerate(raw.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = RE_ROW.match(line)
        if not m:
            continue
        b1 = int(m.group(1), 16)
        b2s = m.group(2)
        if b2s:
            b2 = int(b2s, 16)
            key = f"{b1:02X}.{b2:02X}"  # normalised: page.idx
        else:
            key = f"{b1:02X}"
        char_field = m.group(3).strip()
        # Normalise display: take first glyph run (before " / " or " [")
        char = char_field.split(" [")[0].split(" / ")[0].strip()
        if key in mapping and mapping[key] != char:
            issues.append(f"line {i}: duplicate key 0x{key}: was {mapping[key]!r}, now {char!r}")
        mapping[key] = char
    return mapping, issues


def scan_script_region(mram: bytes) -> Counter[int]:
    lo = SCRIPT_LO - 0x02000000
    hi = SCRIPT_HI - 0x02000000
    chunk = mram[lo:hi]
    return Counter(chunk)


def main() -> None:
    mapping, issues = parse_tsv(TSV_PATH)
    mram = MRAM_PATH.read_bytes() if MRAM_PATH.exists() else b""

    # Keys in TSV as byte patterns
    documented_bytes_1 = {int(k, 16) for k in mapping if "." not in k}
    documented_pairs = {tuple(int(x, 16) for x in k.split(".")) for k in mapping if "." in k}

    freq = scan_script_region(mram) if mram else Counter()
    # Candidate "glyph" bytes: common in script, single-byte form range
    interesting = []
    for b, c in freq.most_common(512):
        if 0x10 <= b <= 0x9F and c >= 8:
            interesting.append((b, c))

    lines: list[str] = []
    lines.append("# Encoding validation report")
    lines.append("")
    lines.append(f"- Source: `{TSV_PATH.relative_to(ROOT)}`")
    lines.append(f"- Parsed entries: **{len(mapping)}**")
    lines.append(f"- Parse issues (duplicate keys): **{len(issues)}**")
    lines.append("")
    if issues:
        lines.append("## Issues")
        for x in issues[:20]:
            lines.append(f"- {x}")
        if len(issues) > 20:
            lines.append(f"- … {len(issues) - 20} more")
        lines.append("")

    lines.append("## Script RAM scan (paired dump)")
    lines.append("")
    lines.append(
        f"Range `0x{SCRIPT_LO:08X}..0x{SCRIPT_HI:08X}` — bytes with frequency ≥8 "
        "in 0x10..0x9F not listed as **single-byte** keys in TSV:"
    )
    lines.append("")
    # 0x90..0x9F are almost always long-form *lead* bytes (see TSV); high count is expected.
    page_leads = set(range(0x90, 0xA0))
    missing_single = []
    for b, c in interesting:
        if b in page_leads:
            continue
        key = f"{b:02X}"
        if key not in mapping:
            missing_single.append((b, c))
    if not mram:
        lines.append("*(main_ram_4mb.bin not found — skip)*")
    elif not missing_single:
        lines.append("*(none — all frequent single-byte codes in this range are documented)*")
    else:
        lines.append(
            "These are **not necessarily missing glyphs**. Many are **engine opcodes** "
            "(e.g. `0x41`…`0x66` command bytes, `0x10` / `0x15` glyph prefixes, `0x7F` META, ASCII in debug strings)."
        )
        lines.append("")
        lines.append("| byte | count | note |")
        lines.append("|---|--:|---|")
        cmdish = {0x41, 0x42, 0x43, 0x45, 0x51, 0x53, 0x57, 0x59, 0x5C, 0x61, 0x62, 0x63, 0x66}
        for b, c in sorted(missing_single, key=lambda x: -x[1])[:40]:
            note = ""
            if b in cmdish:
                note = "likely **CMD** (see `encoding_inferred.tsv` header)"
            elif b in (0x10, 0x15):
                note = "glyph / CMD prefix"
            elif b == 0x7F:
                note = "META (after `0x15`)"
            elif b == 0x20:
                note = "ASCII space (script/tooling noise)"
            lines.append(f"| `0x{b:02X}` | {c} | {note} |")
        lines.append("")

    lines.append("## Relation to ROM `encoding_map` (F0xx ↔ FBxx)")
    lines.append("")
    lines.append(
        "The **89-entry** TMGS↔internal table at ROM `0x000630C8` (MRAM `0x0205F0C8`), "
        "plus a duplicate at `0x001379B4`, maps **`F0xx` ↔ `FBxx`**. "
        "It is **not** the same namespace as script bytecode (`0x11` = あ, `0x92`+`0x11`, …). "
        "The game engine translates script tokens → glyph indices / tile IDs; "
        "`encoding_inferred.tsv` documents the **script layer**. "
        "Run `python src/encoding_rom_map.py` to export the ROM table for cross-tools."
    )
    lines.append("")

    lines.append("## LZSS / `chara.R00` (chunk 13)")
    lines.append("")
    lines.append(
        "Dialog glyphs are stored as **LZSS-compressed 4bpp tiles** in `BMP/CHARA.R00` "
        "(see `analysis_findings.md`). Completing *glyph* coverage = decode all 28 chunks "
        "and map tile order to Unicode; that extends the font atlas, not this TSV. "
        "This file validates the **script opcode / character code** table only."
    )
    lines.append("")

    out = ROOT / "translation_data" / "encoding_validation_report.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {out}")
    print(f"Entries: {len(mapping)}, issues: {len(issues)}")
    if missing_single and mram:
        print(f"Undocumented frequent bytes (sample): {missing_single[:10]}")


if __name__ == "__main__":
    main()
