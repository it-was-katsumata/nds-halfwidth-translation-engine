"""Export TMGS F0xx <-> game-internal FBxx table from ROM (ARM9).

Each row: game_fb, tmgs_f0, optional TMGS label if known.
Uses the same extraction as `encoding_rom_map.py` (aligned base 0x630C8).

Legacy `konami_encoding_scan` is optional; without it, the third column is hex only.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from encoding_rom_map import ALT_START, DEFAULT_START, extract_pairs  # noqa: E402

try:
    from konami_encoding_scan import KNOWN_CODES, decode_code  # type: ignore
except ImportError:
    KNOWN_CODES = {}
    decode_code = None


def main() -> int:
    rom = (ROOT / "roms" / "YNAJA4_00.nds").read_bytes()
    out_dir = ROOT / "translation_data"
    out_dir.mkdir(parents=True, exist_ok=True)
    for label, start in [("0x000630C8", DEFAULT_START), ("0x001379B4", ALT_START)]:
        first_off, pairs = extract_pairs(rom, start)
        print(f"\n=== Table {label} (ROM first pair 0x{first_off:08X}) ===")
        print(f"  {len(pairs)} entries")
        path = out_dir / f"encoding_map_{label}.txt"
        lines_out: list[str] = []
        for game_fb, tmgs in pairs:
            ch = ""
            if decode_code:
                ch = decode_code(tmgs)
            elif tmgs in KNOWN_CODES:
                ch = str(KNOWN_CODES[tmgs])
            lines_out.append(f"{tmgs:04X}\t{game_fb:04X}\t{ch}\n")
        path.write_text("".join(lines_out), encoding="utf-8")
        print(f"  wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
