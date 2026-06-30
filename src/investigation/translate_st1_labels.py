"""Translate st1.R00 character creation labels: replace JP kanji with English text.

CRITICAL: st1.R00's chunk layout is indexed by an ARM9 table at 0x020e8ca0.
Each entry is (u32 offset, u32 size) for the 3 LZSS chunks. When recompressing
a chunk, the table MUST be updated or the game will read wrong data and crash.
"""
from __future__ import annotations

import struct
import sys
import io
from pathlib import Path

import ndspy.rom
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # src/ (lzss moved here)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
from lzss import decode_lzss_blob
from lzss_compress import compress_with_header

BASE = 0x02000000
CHUNK_TABLE_ADDR = 0x020e8ca0


def read_chunk_table(arm9: bytes, table_offset: int, count: int = 3):
    """Read the chunk table from ARM9: list of (offset, size) pairs."""
    entries = []
    for i in range(count):
        off = struct.unpack_from("<I", arm9, table_offset + i * 8)[0]
        sz = struct.unpack_from("<I", arm9, table_offset + i * 8 + 4)[0]
        entries.append((off, sz))
    return entries


def render_label(text, tiles, start, w_tiles, h_tiles, font_size, expand=False):
    """Render English text onto a tile region. Clears kanji, draws English."""
    w_px, h_px = w_tiles * 8, h_tiles * 8
    pixels = [[0] * w_px for _ in range(h_px)]

    for t in range(w_tiles * h_tiles):
        ti = start + t
        tx = (t % w_tiles) * 8
        ty = (t // w_tiles) * 8
        tile = tiles[ti * 32 : (ti + 1) * 32]
        for y in range(8):
            for x in range(0, 8, 2):
                bi = y * 4 + x // 2
                if bi < len(tile):
                    pixels[ty + y][tx + x] = tile[bi] & 0xF
                    pixels[ty + y][tx + x + 1] = (tile[bi] >> 4) & 0xF

    # Find opaque area bounding box (non-zero pixels)
    min_x, max_x = w_px, 0
    for y in range(h_px):
        for x in range(w_px):
            if pixels[y][x] != 0:
                min_x = min(min_x, x)
                max_x = max(max_x, x)
    opaque_w = max_x - min_x + 1 if max_x >= min_x else w_px

    # For narrow labels (single-kanji), expand the opaque area to fill sprite
    if expand and opaque_w < w_px - 4:
        for y in range(1, h_px):
            for x in range(2, w_px - 2):
                if pixels[y][x] == 0:
                    pixels[y][x] = 14

    # Clear kanji stroke indices (1-10) to white fill (14)
    for y in range(h_px):
        for x in range(w_px):
            if pixels[y][x] == 0:
                continue
            if pixels[y][x] <= 10:
                pixels[y][x] = 14

    # Render English text
    text_img = Image.new("L", (w_px, h_px), 255)
    fill_img = Image.new("L", (w_px, h_px), 255)
    f = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", font_size)
    bb = ImageDraw.Draw(text_img).textbbox((0, 0), text, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    tx = (w_px - tw) // 2
    ty = (h_px - th) // 2 - bb[1]

    ImageDraw.Draw(text_img).text((tx, ty), text, fill=0, font=f, stroke_width=1, stroke_fill=0)
    ImageDraw.Draw(fill_img).text((tx, ty), text, fill=0, font=f)

    for y in range(h_px):
        for x in range(w_px):
            if pixels[y][x] == 0:
                continue
            if fill_img.getpixel((x, y)) < 128:
                pixels[y][x] = 14  # white fill
            elif text_img.getpixel((x, y)) < 128:
                pixels[y][x] = 3   # outline

    # Write back
    for t in range(w_tiles * h_tiles):
        ti = start + t
        tx = (t % w_tiles) * 8
        ty = (t // w_tiles) * 8
        for y in range(8):
            for x in range(0, 8, 2):
                bi = y * 4 + x // 2
                lo = pixels[ty + y][tx + x] & 0xF
                hi = pixels[ty + y][tx + x + 1] & 0xF
                tiles[ti * 32 + bi] = lo | (hi << 4)


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--rom-in", default="roms/YNAJA4_00_patched.nds")
    parser.add_argument("--rom-out", default="roms/YNAJA4_00_patched.nds")
    parser.add_argument("--preview-only", action="store_true")
    args = parser.parse_args()

    # Load BOTH patched ROM (for text translations) and original (for clean st1.R00)
    rom = ndspy.rom.NintendoDSRom.fromFile(args.rom_in)
    arm9 = bytearray(rom.arm9)
    orig_rom = ndspy.rom.NintendoDSRom.fromFile("roms/YNAJA4_00.nds")
    orig_arm9 = orig_rom.arm9
    orig_st1 = orig_rom.getFileByName("bmp/st1.R00")

    tbl_off = CHUNK_TABLE_ADDR - BASE
    chunk_entries = read_chunk_table(orig_arm9, tbl_off)
    print("ARM9 chunk table at 0x020e8ca0:")
    for i, (off, sz) in enumerate(chunk_entries):
        print(f"  chunk{i}: offset=0x{off:04X} size={sz}")

    # Decompress ANCG (chunk1) using table offsets
    c1_o, c1_s = chunk_entries[1]
    ancg, _ = decode_lzss_blob(bytes(orig_st1[c1_o : c1_o + c1_s]))
    tile_bytes = bytearray(ancg[8:])
    ancg_header = ancg[:8]
    print(f"\nANCG: {len(ancg)} bytes = {len(tile_bytes) // 32} tiles")

    # Render labels — single-kanji labels get expand=True for readability
    labels = [
        (192, "Hair",  False),
        (200, "Color", False),
        (208, "Fit",   True),   # single-kanji: expand white area
        (216, "Color", False),
        (224, "Face",  True),   # single-kanji: expand white area
        (232, "Skin",  True),   # single-kanji: expand white area
    ]
    for start, text, expand in labels:
        render_label(text, tile_bytes, start, 4, 2, 10, expand=expand)
        print(f"  t{start}: {text}")

    if args.preview_only:
        print("\nPreview-only mode")
        return 0

    # Rebuild: recompress chunk1, reconstruct st1.R00, update ARM9 table
    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)

    new_st1 = bytearray()
    new_offsets = {}
    for i, (o, s) in enumerate(chunk_entries):
        while len(new_st1) % 4:
            new_st1.append(0)
        new_offsets[i] = len(new_st1)
        if i == 1:
            new_st1.extend(compressed)
        else:
            new_st1.extend(orig_st1[o : o + s])

    # Update ARM9 chunk table with new offsets and sizes
    for i, (o, s) in enumerate(chunk_entries):
        new_size = len(compressed) if i == 1 else s
        struct.pack_into("<I", arm9, tbl_off + i * 8, new_offsets[i])
        struct.pack_into("<I", arm9, tbl_off + i * 8 + 4, new_size)
        print(f"  chunk{i}: 0x{o:04X}/{s} -> 0x{new_offsets[i]:04X}/{new_size}")

    rom.arm9 = bytes(arm9)
    rom.setFileByName("bmp/st1.R00", bytes(new_st1))
    rb = rom.save()
    with open(args.rom_out, "wb") as f:
        f.write(rb)
    print(f"\nst1.R00: {len(orig_st1)} -> {len(new_st1)} bytes")
    print(f"ROM: {len(rb):,} bytes -> {args.rom_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
