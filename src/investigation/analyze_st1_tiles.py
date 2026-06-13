"""Analyze st1.R00 tiles: decompress, find ANCG, render labels with proper indices."""
from __future__ import annotations

import sys
from pathlib import Path
from collections import Counter

import ndspy.rom
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # src/ (lzss moved here)
from lzss import decode_lzss_blob


def find_st1_chunks(data: bytes):
    """Find LZSS chunks inside st1.R00. Each is BE24-header LZSS blob."""
    chunks = []
    pos = 0
    idx = 0
    while pos + 4 < len(data):
        # Try BE24 dec_size
        dec_size = (data[pos] << 16) | (data[pos + 1] << 8) | data[pos + 2]
        if 0 < dec_size < 200_000:
            # Try decoding
            try:
                dec, info = decode_lzss_blob(bytes(data[pos:]))
                if info.get("match") and 8 <= len(dec) <= 200_000:
                    consumed = info["consumed"]
                    chunks.append((pos, consumed, dec))
                    print(f"  chunk{idx}: offset=0x{pos:04X} consumed={consumed} decoded={len(dec)} ANCG={dec[:4]}")
                    pos += consumed
                    # Align to 4
                    pos = (pos + 3) & ~3
                    idx += 1
                    if idx > 20:
                        break
                    continue
            except Exception as e:
                pass
        pos += 1
    return chunks


def show_tile_histogram(tile_bytes: bytes, tile_idx: int):
    """Count palette indices in a tile."""
    indices = []
    tile = tile_bytes[tile_idx * 32 : (tile_idx + 1) * 32]
    for b in tile:
        indices.append(b & 0xF)
        indices.append((b >> 4) & 0xF)
    cnt = Counter(indices)
    return dict(cnt)


def show_label_histogram(tile_bytes: bytes, start: int, w: int, h: int):
    """Histogram of palette indices across all tiles in label region."""
    cnt = Counter()
    for t in range(w * h):
        for idx, freq in show_tile_histogram(tile_bytes, start + t).items():
            cnt[idx] += freq
    return dict(sorted(cnt.items()))


def render_tile_block(tile_bytes: bytes, start: int, w: int, h: int, palette: list, scale: int = 8) -> Image.Image:
    """Render a tile block (w tiles wide, h tiles tall) using given palette."""
    img = Image.new("RGB", (w * 8, h * 8), (255, 255, 255))
    px = img.load()
    for t in range(w * h):
        ti = start + t
        tx = (t % w) * 8
        ty = (t // w) * 8
        tile = tile_bytes[ti * 32 : (ti + 1) * 32]
        for y in range(8):
            for x in range(0, 8, 2):
                bi = y * 4 + x // 2
                if bi >= len(tile):
                    continue
                lo = tile[bi] & 0xF
                hi = (tile[bi] >> 4) & 0xF
                px[tx + x, ty + y] = palette[lo]
                px[tx + x + 1, ty + y] = palette[hi]
    if scale > 1:
        img = img.resize((img.width * scale, img.height * scale), Image.NEAREST)
    return img


def extract_palette(ancl: bytes, palette_idx: int = 0) -> list:
    """Extract a 16-color palette from ANCL chunk. ANCL data starts after 8-byte chunk header."""
    pal = []
    pal_data_start = 8 + palette_idx * 32  # 16 colors * 2 bytes each
    for i in range(16):
        off = pal_data_start + i * 2
        if off + 2 > len(ancl):
            pal.append((0, 0, 0))
            continue
        val = ancl[off] | (ancl[off + 1] << 8)
        r = (val & 0x1F) * 8
        g = ((val >> 5) & 0x1F) * 8
        b = ((val >> 10) & 0x1F) * 8
        pal.append((r, g, b))
    return pal


def main() -> int:
    rom = ndspy.rom.NintendoDSRom.fromFile("roms/YNAJA4_00.nds")
    data = rom.getFileByName("bmp/st1.R00")
    print(f"st1.R00: {len(data)} bytes")

    chunks = find_st1_chunks(data)
    print(f"Found {len(chunks)} chunks")

    if len(chunks) < 3:
        return 1

    # chunk0 is TOC, chunk1 is ANCG (tile data), chunk2 is ANCL (palette)
    ancg_raw = chunks[1][2]
    ancl_raw = chunks[2][2]

    print(f"\nANCG header: {' '.join(f'{b:02X}' for b in ancg_raw[:16])}")
    if ancl_raw:
        print(f"ANCL header: {' '.join(f'{b:02X}' for b in ancl_raw[:16])}")

    # ANCG is tile graphics. Skip 8-byte chunk header.
    tile_bytes = ancg_raw[8:]
    print(f"\nTile bytes: {len(tile_bytes)} = {len(tile_bytes)//32} tiles")

    # ANCL has multiple palettes. Find one that's blue (low R, high B).
    num_palettes = (len(ancl_raw) - 8) // 32
    print(f"\n{num_palettes} palettes available")
    palettes = []
    for pi in range(num_palettes):
        pal = extract_palette(ancl_raw, pi)
        palettes.append(pal)
        # Check if "blue palette" - colors with R<128 and B>128
        blue_count = sum(1 for r, g, b in pal if r < 128 and b > 128)
        print(f"\nPalette {pi}: blue_pixels={blue_count}")
        for i, (r, g, b) in enumerate(pal):
            print(f"  idx {i:2d}: RGB({r:3d},{g:3d},{b:3d}) #{r:02X}{g:02X}{b:02X}")

    # Use blue palette if found, else palette 0
    palette = palettes[0]
    for pi, pal in enumerate(palettes):
        if sum(1 for r, g, b in pal if r < 100 and b > 150) >= 3:
            palette = pal
            print(f"\nUsing palette {pi} (blue palette)")
            break

    # Show histogram for each label region (8 tiles each, 4x2)
    print("\n=== Label tile histograms (32 px = 8 tiles) ===")
    for name, start in [("Hair", 192), ("HairColor", 200), ("Fit", 208), ("OutfitColor", 216), ("Face", 224), ("Skin", 232)]:
        h = show_label_histogram(tile_bytes, start, 4, 2)
        total = sum(h.values())
        print(f"  {name:12s} @ tiles {start:3d}-{start+7:3d}: {h}  (total {total})")

    # Also look at tiles 240-280 to find Back/OK buttons
    print("\n=== Searching for Back/OK in tiles 240-400 ===")
    out_dir = Path("translation_data/r00_tile_dumps")
    out_dir.mkdir(exist_ok=True)
    for start in range(240, 400, 8):
        h = show_label_histogram(tile_bytes, start, 4, 2)
        total_nonzero = sum(v for k, v in h.items() if k != 0)
        if total_nonzero > 50:
            print(f"  tiles {start:3d}-{start+7:3d}: nonzero={total_nonzero} idxs={h}")

    # Dump v4 originals for verification
    print("\n=== Dumping label tile regions (4x2 = 32x16, scaled 4x) ===")
    for name, start in [("hair", 192), ("hair_color", 200), ("fit", 208), ("outfit_color", 216), ("face", 224), ("skin", 232)]:
        img = render_tile_block(tile_bytes, start, 4, 2, palette, scale=4)
        img.save(out_dir / f"st1_v4_orig_{name}.png")
        print(f"  saved st1_v4_orig_{name}.png from tile {start}")

    # Also dump tiles 240 to 400 in 8-tile chunks
    print("\n=== Dumping potential button regions ===")
    for start in range(240, 400, 8):
        img = render_tile_block(tile_bytes, start, 4, 2, palette, scale=4)
        img.save(out_dir / f"st1_v4_btn_t{start:03d}.png")

    # Full tile sheet dump at 16 tiles per row, 26 rows (412 tiles)
    n_tiles = len(tile_bytes) // 32
    tw, th = 16, (n_tiles + 15) // 16
    sheet = render_tile_block(tile_bytes, 0, tw, th, palette, scale=4)
    # Add tile index labels
    from PIL import ImageDraw
    big_sheet = Image.new("RGB", (sheet.width + 80, sheet.height), (40, 40, 40))
    big_sheet.paste(sheet, (80, 0))
    draw = ImageDraw.Draw(big_sheet)
    for row in range(th):
        draw.text((4, row * 32 + 8), f"{row*16:3d}", fill=(255, 255, 0))
    big_sheet.save(out_dir / "st1_v4_fullsheet.png")
    print(f"  saved st1_v4_fullsheet.png ({tw}x{th} tiles)")

    # Also dump 4x2 ranges (potential button labels) 280-411
    print("\n=== Dumping detail rows 280-411 (4x2 each) ===")
    for start in range(280, 412, 4):
        if start + 4 > n_tiles:
            break
        img = render_tile_block(tile_bytes, start, 4, 1, palette, scale=6)
        img.save(out_dir / f"st1_v4_row4_t{start:03d}.png")

    return 0


if __name__ == "__main__":
    sys.exit(main())
