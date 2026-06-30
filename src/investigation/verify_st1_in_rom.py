"""Verify st1.R00 in patched ROM has the modified English labels."""
from __future__ import annotations

import sys
from pathlib import Path

import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))
from analyze_st1_tiles import find_st1_chunks, extract_palette, render_tile_block


def main() -> int:
    rom_path = sys.argv[1] if len(sys.argv) > 1 else "roms/YNAJA4_00_patched.nds"
    rom = ndspy.rom.NintendoDSRom.fromFile(rom_path)
    data = rom.getFileByName("bmp/st1.R00")
    print(f"{rom_path}: bmp/st1.R00 = {len(data)} bytes")

    chunks = find_st1_chunks(data)
    print(f"  {len(chunks)} chunks: " + ", ".join(f"{c[1]}b" for c in chunks))

    if len(chunks) < 3:
        return 1
    ancg_raw = chunks[1][2]
    ancl_raw = chunks[2][2]
    tile_bytes = ancg_raw[8:]
    palette = extract_palette(ancl_raw, 3)

    out_dir = Path("translation_data/r00_tile_dumps")
    out_dir.mkdir(exist_ok=True)
    for name, start in [("hair", 192), ("color1", 200), ("fit", 208),
                         ("color2", 216), ("face", 224), ("skin", 232)]:
        img = render_tile_block(tile_bytes, start, 4, 2, palette, scale=8)
        img.save(out_dir / f"st1_in_rom_{name}.png")
        print(f"  saved st1_in_rom_{name}.png")

    return 0


if __name__ == "__main__":
    sys.exit(main())
