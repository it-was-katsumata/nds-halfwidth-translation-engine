"""Translate pre-rendered R00 graphics: st0.R00 (quiz answers) + st1.R00 (char creation).

Both files use an ARM9 chunk table for locating LZSS chunks. This table MUST be
updated when chunk sizes change or the game will crash.

ARM9 chunk tables:
  st0.R00: 0x020E40F0 (26 entries, quiz ANCG at indices 7-25)
  st1.R00: 0x020E8CA0 (3 entries, ANCG at index 1)
"""
from __future__ import annotations

import struct
import sys
import io
from pathlib import Path

import ndspy.rom
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).parent))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
from lzss import decode_lzss_blob
from lzss_compress import compress_with_header

BASE = 0x02000000
ST0_TABLE = 0x020E40F0
ST1_TABLE = 0x020E8CA0
FONT_PATH = "C:/Windows/Fonts/arial.ttf"


def read_chunk_entry(arm9, table_addr, idx):
    off = table_addr - BASE + idx * 8
    return struct.unpack_from("<II", arm9, off)


def write_chunk_entry(arm9, table_addr, idx, offset, size):
    off = table_addr - BASE + idx * 8
    struct.pack_into("<I", arm9, off, offset)
    struct.pack_into("<I", arm9, off + 4, size)


# ── st1.R00: character creation labels ──────────────────────────────

def render_st1_label(text, tiles, start, w_tiles, h_tiles, font_size, expand=False):
    w_px, h_px = w_tiles * 8, h_tiles * 8
    pixels = [[0] * w_px for _ in range(h_px)]

    for t in range(w_tiles * h_tiles):
        ti = start + t
        tx, ty = (t % w_tiles) * 8, (t // w_tiles) * 8
        tile = tiles[ti * 32 : (ti + 1) * 32]
        for y in range(8):
            for x in range(0, 8, 2):
                bi = y * 4 + x // 2
                if bi < len(tile):
                    pixels[ty + y][tx + x] = tile[bi] & 0xF
                    pixels[ty + y][tx + x + 1] = (tile[bi] >> 4) & 0xF

    # Expand transparent border for narrow labels
    if expand:
        min_x, max_x = w_px, 0
        for y in range(h_px):
            for x in range(w_px):
                if pixels[y][x] != 0:
                    min_x = min(min_x, x)
                    max_x = max(max_x, x)
        if max_x - min_x + 1 < w_px - 4:
            for y in range(1, h_px):
                for x in range(2, w_px - 2):
                    if pixels[y][x] == 0:
                        pixels[y][x] = 14

    # Clear kanji indices
    for y in range(h_px):
        for x in range(w_px):
            if pixels[y][x] != 0 and pixels[y][x] <= 10:
                pixels[y][x] = 14

    # Render English
    text_img = Image.new("L", (w_px, h_px), 255)
    fill_img = Image.new("L", (w_px, h_px), 255)
    f = ImageFont.truetype(FONT_PATH, font_size)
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
                pixels[y][x] = 14
            elif text_img.getpixel((x, y)) < 128:
                pixels[y][x] = 3

    for t in range(w_tiles * h_tiles):
        ti = start + t
        tx, ty = (t % w_tiles) * 8, (t // w_tiles) * 8
        for y in range(8):
            for x in range(0, 8, 2):
                bi = y * 4 + x // 2
                lo = pixels[ty + y][tx + x] & 0xF
                hi = pixels[ty + y][tx + x + 1] & 0xF
                tiles[ti * 32 + bi] = lo | (hi << 4)


def patch_st1(rom, arm9, orig_rom):
    orig_arm9 = orig_rom.arm9
    orig_st1 = orig_rom.getFileByName("bmp/st1.R00")
    tbl_off = ST1_TABLE - BASE

    entries = [read_chunk_entry(orig_arm9, ST1_TABLE, i) for i in range(3)]
    c1_o, c1_s = entries[1]
    ancg, _ = decode_lzss_blob(bytes(orig_st1[c1_o : c1_o + c1_s]))
    tile_bytes = bytearray(ancg[8:])
    ancg_header = ancg[:8]

    labels = [
        (192, "Hair",  False),
        (200, "Color", False),
        (208, "Fit",   True),
        (216, "Color", False),
        (224, "Face",  True),
        (232, "Skin",  True),
    ]
    for start, text, expand in labels:
        render_st1_label(text, tile_bytes, start, 4, 2, 10, expand=expand)
        print(f"  st1 t{start}: {text}")

    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)

    new_st1 = bytearray()
    new_offsets = {}
    for i, (o, s) in enumerate(entries):
        while len(new_st1) % 4:
            new_st1.append(0)
        new_offsets[i] = len(new_st1)
        if i == 1:
            new_st1.extend(compressed)
        else:
            new_st1.extend(orig_st1[o : o + s])

    for i, (o, s) in enumerate(entries):
        new_size = len(compressed) if i == 1 else s
        write_chunk_entry(arm9, ST1_TABLE, i, new_offsets[i], new_size)

    rom.setFileByName("bmp/st1.R00", bytes(new_st1))
    print(f"  st1.R00: {len(orig_st1)} -> {len(new_st1)} bytes")


# ── st0.R00: quiz answer buttons ───────────────────────────────────

ST0_LABELS = {
    7: "Garden",    8: "Indoors",   9: "Neither",
    10: "Western",  11: "Ethnic",   12: "Sports",
    13: "Studying", 14: "Play",     15: "Work",
    16: "Black",    17: "White",    18: "Beat",
    19: "Ballad",   20: "Skirts",   21: "Pants",
    22: "Rock",     23: "Pop",      24: "Gold",
    25: "Red",
}


def st0_tiles_to_pixels(tile_data):
    pixels = [[0] * 192 for _ in range(32)]
    for sprite in range(3):
        for t in range(32):
            ti = sprite * 32 + t
            tx = sprite * 64 + (t % 8) * 8
            ty = (t // 8) * 8
            tile = tile_data[ti * 32 : (ti + 1) * 32]
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    if bi < len(tile):
                        pixels[ty + y][tx + x] = tile[bi] & 0xF
                        pixels[ty + y][tx + x + 1] = (tile[bi] >> 4) & 0xF
    return pixels


def st0_pixels_to_tiles(pixels):
    tile_data = bytearray(96 * 32)
    for sprite in range(3):
        for t in range(32):
            ti = sprite * 32 + t
            tx = sprite * 64 + (t % 8) * 8
            ty = (t // 8) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    lo = pixels[ty + y][tx + x] & 0xF
                    hi = pixels[ty + y][tx + x + 1] & 0xF
                    tile_data[ti * 32 + bi] = lo | (hi << 4)
    return bytes(tile_data)


def patch_st0(rom, arm9, orig_rom):
    orig_arm9 = orig_rom.arm9
    orig_st0 = orig_rom.getFileByName("bmp/st0.R00")

    # Read all 26 chunk entries
    entries = [read_chunk_entry(orig_arm9, ST0_TABLE, i) for i in range(26)]

    # Load all 19 answer ANCG chunks
    all_labels = []
    for idx in range(7, 26):
        o, s = entries[idx]
        dec, _ = decode_lzss_blob(bytes(orig_st0[o : o + s]))
        all_labels.append(dec)

    # Find frame tiles (identical across ALL labels)
    frame_mask = [True] * 96
    for t in range(96):
        ref = all_labels[0][8 + t * 32 : 8 + (t + 1) * 32]
        for label in all_labels[1:]:
            if label[8 + t * 32 : 8 + (t + 1) * 32] != ref:
                frame_mask[t] = False
                break

    # Build frame template from one label
    frame_template = bytearray(all_labels[9])
    frame_pixels = st0_tiles_to_pixels(frame_template[8:])

    # Clear non-frame tiles to white
    for t in range(96):
        if not frame_mask[t]:
            sprite = t // 32
            local_t = t % 32
            tx = sprite * 64 + (local_t % 8) * 8
            ty = (local_t // 8) * 8
            for y in range(8):
                for x in range(8):
                    frame_pixels[ty + y][tx + x] = 15

    def render_quiz_button(text):
        pixels = [row[:] for row in frame_pixels]
        f = ImageFont.truetype(FONT_PATH, 18)
        bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        tx = (128 - tw) // 2
        ty = (32 - th) // 2 - bb[1]

        # Layer 1: edge (widest, stroke=4) → index 3
        edge_img = Image.new("L", (128, 32), 255)
        ImageDraw.Draw(edge_img).text((tx, ty), text, fill=0, font=f,
                                      stroke_width=4, stroke_fill=0)
        # Layer 2: outline (stroke=3) → index 6
        outline_img = Image.new("L", (128, 32), 255)
        ImageDraw.Draw(outline_img).text((tx, ty), text, fill=0, font=f,
                                         stroke_width=3, stroke_fill=0)
        # Layer 3: fill (thin, no stroke expansion) → index 14
        fill_img = Image.new("L", (128, 32), 255)
        ImageDraw.Draw(fill_img).text((tx, ty), text, fill=0, font=f)

        text_x_start = 32
        for y in range(32):
            for x in range(128):
                bx = text_x_start + x
                if bx >= 192:
                    continue
                if pixels[y][bx] == 0:
                    continue
                if fill_img.getpixel((x, y)) < 128:
                    pixels[y][bx] = 14  # white fill (thin letters)
                elif outline_img.getpixel((x, y)) < 128:
                    pixels[y][bx] = 6   # darker outline
                elif edge_img.getpixel((x, y)) < 128:
                    pixels[y][bx] = 3   # darkest edge
        return pixels

    # Compress each new answer button
    new_chunks = {}
    for idx in range(7, 26):
        text = ST0_LABELS.get(idx, "???")
        pixels = render_quiz_button(text)
        tile_data = st0_pixels_to_tiles(pixels)
        new_ancg = all_labels[idx - 7][:8] + tile_data
        new_chunks[idx] = compress_with_header(new_ancg)
        print(f"  st0 [{idx:2d}]: {text}")

    # Rebuild st0.R00 with all chunks
    new_st0 = bytearray()
    new_offsets = {}
    for i in range(26):
        while len(new_st0) % 4:
            new_st0.append(0)
        new_offsets[i] = len(new_st0)
        o, s = entries[i]
        if i in new_chunks:
            new_st0.extend(new_chunks[i])
        else:
            new_st0.extend(orig_st0[o : o + s])

    # Update ARM9 chunk table
    for i in range(26):
        o, s = entries[i]
        new_size = len(new_chunks[i]) if i in new_chunks else s
        write_chunk_entry(arm9, ST0_TABLE, i, new_offsets[i], new_size)

    rom.setFileByName("bmp/st0.R00", bytes(new_st0))
    print(f"  st0.R00: {len(orig_st0)} -> {len(new_st0)} bytes")


# ── Main ────────────────────────────────────────────────────────────

def main() -> int:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--rom-in", default="roms/YNAJA4_00_patched.nds")
    parser.add_argument("--rom-out", default="roms/YNAJA4_00_patched.nds")
    args = parser.parse_args()

    rom = ndspy.rom.NintendoDSRom.fromFile(args.rom_in)
    arm9 = bytearray(rom.arm9)
    orig_rom = ndspy.rom.NintendoDSRom.fromFile("roms/YNAJA4_00.nds")

    print("Patching st1.R00 (character creation)...")
    patch_st1(rom, arm9, orig_rom)

    print("\nPatching st0.R00 (quiz answers)...")
    patch_st0(rom, arm9, orig_rom)

    rom.arm9 = bytes(arm9)
    rb = rom.save()
    with open(args.rom_out, "wb") as f:
        f.write(rb)
    print(f"\nROM: {len(rb):,} bytes -> {args.rom_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
