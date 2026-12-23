"""Populate the translation working file from the script map + ROM.

Reads ``translation_data/script_map.tsv`` (metadata skeleton with empty
``decoded`` and ``english`` columns), decodes each entry's JP text from
the ROM using the script decoder, and writes the result.

If ``translated_script.tsv`` already exists, existing ``english``
translations are preserved — only the ``decoded`` column is regenerated
from ROM.  This lets the script be re-run safely after updating the
skeleton (e.g. after adding new entries discovered via the oracle).

Usage::

    python src/populate_script_text.py

Inputs
------
- ``roms/YNAJA4_00.nds`` — original ROM
- ``docs/user_encoding.tsv`` — tile encoding table
- ``translation_data/script_map.tsv`` — metadata skeleton (6,021 entries)

Output
------
``translation_data/translated_script.tsv`` — working file for
translators, with ``decoded`` populated from ROM and ``english`` either
preserved from prior runs or left empty for new entries. The previous file is
kept as ``translated_script.tsv.bak``. If it holds English for an address that is
no longer in the script map, nothing is written and the lines are listed.
"""
from __future__ import annotations

import argparse
import io
import os
import shutil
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
OUTPUT = ROOT / "translation_data" / "translated_script.tsv"
STARTER = ROOT / "translation_data" / "starter_lines.tsv"

ARM9_ROM_OFF = 0x4000
ARM9_RAM_BASE = 0x02000000


def main() -> int:
    ap = argparse.ArgumentParser(description="Fill translated_script.tsv from the ROM.")
    ap.add_argument("--blank", action="store_true",
                    help="leave every line empty instead of filling in starter_lines.tsv")
    args = ap.parse_args()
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

    # ── Read existing translations (if any) ─────────────────────────
    existing_en: dict[str, str] = {}
    if OUTPUT.is_file():
        ex_lines = OUTPUT.read_text(encoding="utf-8").splitlines()
        ex_hdr = ex_lines[0].split("\t")
        exi_va = ex_hdr.index("ram_va")
        exi_en = ex_hdr.index("english") if "english" in ex_hdr else -1
        for ln in ex_lines[1:]:
            if not ln.strip():
                continue
            parts = ln.split("\t")
            if exi_en >= 0 and len(parts) > exi_en and parts[exi_en].strip():
                existing_en[parts[exi_va]] = parts[exi_en]
        print(f"Existing translations found: {len(existing_en):,}")

    # ── Lines that must be right for the game to work ───────────────
    starter_en: dict[str, str] = {}
    if STARTER.is_file() and not args.blank:
        for ln in STARTER.read_text(encoding="utf-8").splitlines()[1:]:
            va_str, _group, english = ln.split("\t")
            starter_en[va_str] = english

    # ── Read skeleton and decode ────────────────────────────────────
    with open(SKELETON, "r", encoding="utf-8") as f:
        lines = f.readlines()

    hdr = lines[0].rstrip("\n").split("\t")
    i_va = hdr.index("ram_va")
    i_nb = hdr.index("n_bytes")
    i_dec = hdr.index("decoded")
    i_en = hdr.index("english")

    known = {ln.split("\t")[i_va] for ln in lines[1:] if ln.strip()}
    orphans = {va: en for va, en in existing_en.items() if va not in known}
    if orphans:
        print(f"ERROR: {len(orphans)} translated lines have an address that is not in "
              f"{SKELETON.name}; they would be lost:")
        for va, en in orphans.items():
            print(f"    {va}  {en[:70]!r}")
        print(f"Correct the address or empty the line in {OUTPUT.name}. Nothing was written.")
        return 1

    n_decoded = 0
    n_skip = 0
    n_en_preserved = 0
    n_starter = 0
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

        # Decode JP text from ROM
        raw = bytes(arm9[off:off + n_bytes])
        result = decode_bytes(raw, 0, len(raw),
                              enc_primary, enc_alternates, enc_states, value_marks=True)
        parts[i_dec] = result.text.replace("\n", "␤")

        # Preserve existing english translation
        if va_str in existing_en:
            parts[i_en] = existing_en[va_str]
            n_en_preserved += 1
        elif va_str in starter_en:
            parts[i_en] = starter_en[va_str]
            n_starter += 1

        out_lines.append("\t".join(parts) + "\n")
        n_decoded += 1

    # Write next to the file, then swap: an interrupted run must not lose the work.
    tmp = OUTPUT.with_name(OUTPUT.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.writelines(out_lines)
    if OUTPUT.is_file():
        shutil.copy2(OUTPUT, OUTPUT.with_name(OUTPUT.name + ".bak"))
    os.replace(tmp, OUTPUT)

    print(f"Wrote {OUTPUT}")
    print(f"  Entries decoded: {n_decoded:,}")
    print(f"  Entries skipped: {n_skip:,}")
    print(f"  Translations preserved: {n_en_preserved:,}")
    print(f"  Starter lines filled in: {n_starter:,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
