"""Decode JP text from ROM into the script map TSV.

Reads ``translation_data/script_map.tsv`` (metadata-only skeleton) and the
original ROM, decodes the tile-encoded bytes at each ``ram_va`` address using
the script decoder, and writes the result with the ``decoded`` column filled.

The ``english`` column is left empty for translators to fill in.

Usage::

    python src/populate_script_text.py

Output
------
``translation_data/translated_clean_unified.tsv`` — same columns as the
skeleton, with ``decoded`` populated from the ROM.  This is the working
file for the translation pipeline.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_decoder import load_encoding, decode_bytes


def _find_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "roms" / "YNAJA4_00.nds").is_file():
            return p
    return start


ROOT = _find_root(Path(__file__).resolve().parents[1])
ROM_PATH = ROOT / "roms" / "YNAJA4_00.nds"
ENC_TSV = ROOT / "docs" / "user_encoding.tsv"
SKELETON = ROOT / "translation_data" / "script_map.tsv"
OUTPUT = ROOT / "translation_data" / "translated_clean_unified.tsv"

ARM9_ROM_OFF = 0x4000
ARM9_RAM_BASE = 0x02000000


def main() -> int:
    if not ROM_PATH.is_file():
        print(f"ERROR: {ROM_PATH} not found — place your ROM there"); return 1
    if not SKELETON.is_file():
        print(f"ERROR: {SKELETON} not found"); return 1
    if not ENC_TSV.is_file():
        print(f"ERROR: {ENC_TSV} not found"); return 1

    with open(ROM_PATH, "rb") as f:
        f.seek(ARM9_ROM_OFF)
        arm9 = f.read(0x100000)

    enc_primary, enc_alternates, enc_states = load_encoding(ENC_TSV)

    with open(SKELETON, "r", encoding="utf-8") as f:
        lines = f.readlines()

    hdr = lines[0].rstrip("\n").split("\t")
    i_va = hdr.index("ram_va")
    i_nb = hdr.index("n_bytes")
    i_dec = hdr.index("decoded")

    n_decoded = 0
    n_skip = 0
    out_lines = [lines[0]]

    for line in lines[1:]:
        if not line.strip():
            out_lines.append(line)
            continue
        parts = line.rstrip("\n").split("\t")
        while len(parts) < len(hdr):
            parts.append("")

        va_str = parts[i_va]
        nb_str = parts[i_nb]

        if not va_str or not nb_str:
            out_lines.append("\t".join(parts) + "\n")
            n_skip += 1
            continue

        va = int(va_str, 16)
        n_bytes = int(nb_str)
        off = va - ARM9_RAM_BASE

        if off < 0 or off + n_bytes > len(arm9):
            out_lines.append("\t".join(parts) + "\n")
            n_skip += 1
            continue

        raw = bytes(arm9[off:off + n_bytes])
        result = decode_bytes(raw, 0, len(raw),
                              enc_primary, enc_alternates, enc_states)
        parts[i_dec] = result.text
        out_lines.append("\t".join(parts) + "\n")
        n_decoded += 1

    with open(OUTPUT, "w", encoding="utf-8") as f:
        f.writelines(out_lines)

    print(f"Wrote {OUTPUT}")
    print(f"  Entries decoded: {n_decoded:,}")
    print(f"  Entries skipped: {n_skip:,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
