"""Extract TMGS <-> game-internal (F0xx <-> FBxx) table from ARM9 / ROM.

Layout in ROM at 0x000630CA (mirrored in MRAM at 0x0205F0CA): each entry is
two little-endian u16s in order (game_fb, tmgs_f0) — i.e. FB first, then F0.

See analysis_findings.md / docs/ram_map.md.
"""
from __future__ import annotations

import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROM_PATH = ROOT / "roms" / "YNAJA4_00.nds"
# Legacy docs cite 0x630CA; entries are 4-byte aligned — table begins at 0x630C8.
DEFAULT_START = 0x000630C8
ALT_START = 0x001379B4
ARM9_FILE_OFF = 0x00004000


def rom_to_mram_addr(rom_off: int) -> int:
    return 0x02000000 + (rom_off - ARM9_FILE_OFF)


def extract_pairs(rom: bytes, start: int = DEFAULT_START) -> tuple[int, list[tuple[int, int]]]:
    """Return (rom_offset_of_first_pair, list of (game_fb, tmgs_f0)).

    Each record is two little-endian u16s: FBxx internal code, then F0xx TMGS code.
    Scan **forward only** from `start` (4-byte aligned): a backward scan would absorb
    unrelated earlier ROM that also happens to match the heuristic.
    """
    first_off = start & ~3
    pairs: list[tuple[int, int]] = []
    off = first_off
    while off + 4 <= len(rom):
        game_fb, tmgs = struct.unpack_from("<HH", rom, off)
        if (0xF900 <= game_fb < 0xFC00) and (0xF000 <= tmgs < 0xF200):
            pairs.append((game_fb, tmgs))
            off += 4
        else:
            break
    return first_off, pairs


def main() -> None:
    rom = ROM_PATH.read_bytes()
    out_dir = ROOT / "translation_data"
    out_dir.mkdir(parents=True, exist_ok=True)
    for label, start in [("0x000630C8", DEFAULT_START), ("0x001379B4", ALT_START)]:
        first_off, pairs = extract_pairs(rom, start)
        path = out_dir / f"encoding_map_{label}.tsv"
        lines = ["game_fb\ttmgs_f0\tmram_addr"]
        for i, (game_fb, tmgs) in enumerate(pairs):
            mram = rom_to_mram_addr(first_off + i * 4)
            lines.append(f"0x{game_fb:04X}\t0x{tmgs:04X}\t0x{mram:08X}")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"{label}: {len(pairs)} pairs -> {path}")


if __name__ == "__main__":
    main()
