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
ST2_TABLE = 0x020E8F70
LOC_COM_TABLE = 0x020DE024
OSYARE_TABLE = 0x020E6094
OSYARE_ENTRIES = 1396
SCENARIO_CHR_TABLE = 0x02067224
SCENARIO_CHR_ENTRIES = 614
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


# ── st2.R00: name input labels ─────────────────────────────────────

ST2_LABELS = [
    (0, "Last Name"),
    (32, "First Name"),
    (64, "Nickname"),
    (96, "Clear All"),
    (128, "Back"),
    (160, "Confirm"),
]


def patch_st2(rom, arm9, orig_rom):
    """Patch st2.R00 name input screen labels embedded in the 202-tile ANCG.

    Each label is 32 tiles (8x4 = 64x32 px OBJ sprite) at tile offsets
    0/32/64/96/128/160 within chunk 1.  Remaining tiles 192-201 are
    small UI elements (arrows, cursors) left untouched.
    """
    orig_arm9 = orig_rom.arm9
    orig_st2 = orig_rom.getFileByName("bmp/st2.R00")
    entries = [read_chunk_entry(orig_arm9, ST2_TABLE, i) for i in range(5)]

    c1_o, c1_s = entries[1]
    ancg, _ = decode_lzss_blob(bytes(orig_st2[c1_o : c1_o + c1_s]))
    tile_bytes = bytearray(ancg[8:])
    ancg_header = ancg[:8]

    W_T, H_T = 8, 4  # 64x32 px per label
    W_PX, H_PX = 64, 32

    for start, text in ST2_LABELS:
        # Read original pixels
        pixels = [[0] * W_PX for _ in range(H_PX)]
        for t in range(W_T * H_T):
            ti = start + t
            col = (t % W_T) * 8
            row = (t // W_T) * 8
            tile = tile_bytes[ti * 32 : (ti + 1) * 32]
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    if bi < len(tile):
                        pixels[row + y][col + x] = tile[bi] & 0xF
                        pixels[row + y][col + x + 1] = (tile[bi] >> 4) & 0xF

        # Clear kanji text: keep only frame (palette index 0 = transparent)
        # Detect frame vs text: index 0 = transparent, indices used for
        # frame stay, indices used for kanji get replaced with frame BG.
        # The frame background uses indices like 6, 7, 8 (gradient fill).
        # Text uses indices 1-4 (dark outlines) and 14-15 (white fill).
        for y in range(H_PX):
            for x in range(W_PX):
                if pixels[y][x] == 0:
                    continue
                # Keep only frame/bg pixels, clear text pixels
                # Text indices from st1 pattern: 3 = edge, 14 = fill
                if pixels[y][x] <= 4:
                    pixels[y][x] = 7  # replace dark text with mid-frame

        # Render English text centered
        f = ImageFont.truetype(FONT_PATH, 12)
        bb = ImageDraw.Draw(Image.new("L", (W_PX, H_PX))).textbbox(
            (0, 0), text, font=f)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        tx = (W_PX - tw) // 2 - bb[0]
        ty = (H_PX - th) // 2 - bb[1]

        fill_img = Image.new("L", (W_PX, H_PX), 255)
        ImageDraw.Draw(fill_img).text((tx, ty), text, fill=0, font=f)
        out_img = Image.new("L", (W_PX, H_PX), 255)
        ImageDraw.Draw(out_img).text((tx, ty), text, fill=0, font=f,
                                     stroke_width=1, stroke_fill=0)

        for y in range(H_PX):
            for x in range(W_PX):
                if pixels[y][x] == 0:
                    continue
                if fill_img.getpixel((x, y)) < 128:
                    pixels[y][x] = 14  # white fill
                elif out_img.getpixel((x, y)) < 128:
                    pixels[y][x] = 3   # dark outline

        # Write back to tiles
        for t in range(W_T * H_T):
            ti = start + t
            col = (t % W_T) * 8
            row = (t // W_T) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    lo = pixels[row + y][col + x] & 0xF
                    hi = pixels[row + y][col + x + 1] & 0xF
                    tile_bytes[ti * 32 + bi] = lo | (hi << 4)

        print(f"  st2 t{start}: {text}")

    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)

    new_st2 = bytearray()
    new_offsets = {}
    for i, (o, s) in enumerate(entries):
        while len(new_st2) % 4:
            new_st2.append(0)
        new_offsets[i] = len(new_st2)
        if i == 1:
            new_st2.extend(compressed)
        else:
            new_st2.extend(orig_st2[o : o + s])

    for i, (o, s) in enumerate(entries):
        new_size = len(compressed) if i == 1 else s
        write_chunk_entry(arm9, ST2_TABLE, i, new_offsets[i], new_size)

    rom.setFileByName("bmp/st2.R00", bytes(new_st2))
    print(f"  st2.R00: {len(orig_st2)} -> {len(new_st2)} bytes")


# ── title.R00: title screen menu buttons ──────────────────────────

TITLE_TABLE = 0x02079648
TITLE_LABELS = [
    (0,   "New Game"),
    (96,  "Continue"),
    (192, "Extras"),
    (288, "Options"),
    (384, "Album"),
    (480, "Sound"),
    (576, "Mini Game"),
]


def patch_title(rom, arm9, orig_rom):
    """Patch title.R00 menu buttons embedded in the 768-tile ANCG (chunk 2).

    The 768 tiles contain 8 button blocks of 96 tiles each (192x32 px),
    using the standard 3-sprite OBJ layout. Block 7 is UI icons (B + Back)
    which we skip. Blocks 0-6 are menu buttons.
    """
    from collections import Counter

    orig_arm9 = orig_rom.arm9
    orig_data = orig_rom.getFileByName("bmp/title.R00")
    entries = [read_chunk_entry(orig_arm9, TITLE_TABLE, i) for i in range(4)]

    c2_o, c2_s = entries[2]
    ancg, _ = decode_lzss_blob(bytes(orig_data[c2_o:c2_o + c2_s]))
    tile_bytes = bytearray(ancg[8:])
    ancg_header = ancg[:8]

    # Extract each 96-tile block as pixel arrays for background detection
    blocks = []
    for bi in range(7):
        block_data = tile_bytes[bi * 96 * 32:(bi + 1) * 96 * 32]
        blocks.append(tiles_to_pixels(block_data, 96))

    # Compute shared background (mode across all 7 buttons)
    bg = [[0] * 192 for _ in range(32)]
    for y in range(32):
        for x in range(192):
            vals = [px[y][x] for px in blocks]
            bg[y][x] = Counter(vals).most_common(1)[0][0]

    f = ImageFont.truetype(FONT_PATH, 14)

    for tile_start, text in TITLE_LABELS:
        bi = tile_start // 96
        pixels = blocks[bi]

        # Clear kanji: replace differing pixels with background
        for y in range(32):
            for x in range(192):
                if pixels[y][x] == 0:
                    continue
                if pixels[y][x] != bg[y][x]:
                    pixels[y][x] = bg[y][x]

        # Render English text in center text area (skip left/right decoration)
        bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        tx = (128 - tw) // 2
        ty = (32 - th) // 2 - bb[1]

        edge_img = Image.new("L", (128, 32), 255)
        ImageDraw.Draw(edge_img).text((tx, ty), text, fill=0, font=f,
                                      stroke_width=3, stroke_fill=0)
        outline_img = Image.new("L", (128, 32), 255)
        ImageDraw.Draw(outline_img).text((tx, ty), text, fill=0, font=f,
                                         stroke_width=2, stroke_fill=0)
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
                    pixels[y][bx] = 14
                elif outline_img.getpixel((x, y)) < 128:
                    pixels[y][bx] = 6
                elif edge_img.getpixel((x, y)) < 128:
                    pixels[y][bx] = 3

        # Write pixels back to tile_bytes
        new_block = pixels_to_tiles(pixels, 96)
        tile_bytes[bi * 96 * 32:(bi + 1) * 96 * 32] = new_block
        print(f"  title block[{bi}]: {text}")

    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)

    new_data = bytearray()
    new_offsets = {}
    for i, (o, s) in enumerate(entries):
        while len(new_data) % 4:
            new_data.append(0)
        new_offsets[i] = len(new_data)
        if i == 2:
            new_data.extend(compressed)
        else:
            new_data.extend(orig_data[o:o + s])

    for i, (o, s) in enumerate(entries):
        new_size = len(compressed) if i == 2 else s
        write_chunk_entry(arm9, TITLE_TABLE, i, new_offsets[i], new_size)

    rom.setFileByName("bmp/title.R00", bytes(new_data))
    print(f"  title.R00: {len(orig_data):,} -> {len(new_data):,} bytes")


# ── Shared embedded-label rebuild helper ───────────────────────────

def _patch_embedded(rom, arm9, orig_rom, filepath, table_addr, num_entries,
                    chunk_labels, func_name):
    """Patch embedded labels in one or more ANCG chunks of an R00 file.

    chunk_labels: dict of {chunk_index: [(tile_start, w_tiles, h_tiles, text), ...]}
    Each label is rendered using render_st1_label into that chunk's tile data.
    """
    orig_arm9 = orig_rom.arm9
    orig_data = orig_rom.getFileByName(filepath)
    entries = [read_chunk_entry(orig_arm9, table_addr, i) for i in range(num_entries)]

    modified_chunks = {}
    for ci, labels in chunk_labels.items():
        o, s = entries[ci]
        ancg, _ = decode_lzss_blob(bytes(orig_data[o:o + s]))
        tile_bytes = bytearray(ancg[8:])
        ancg_header = ancg[:8]

        for start, wt, ht, text in labels:
            render_st1_label(text, tile_bytes, start, wt, ht,
                             min(10, ht * 8 - 4))
            print(f"  {func_name} chunk[{ci}] t{start}: {text}")

        modified_chunks[ci] = compress_with_header(ancg_header + bytes(tile_bytes))

    new_data = bytearray()
    new_offsets = {}
    for i, (o, s) in enumerate(entries):
        while len(new_data) % 4:
            new_data.append(0)
        new_offsets[i] = len(new_data)
        if i in modified_chunks:
            new_data.extend(modified_chunks[i])
        else:
            new_data.extend(orig_data[o:o + s])

    for i, (o, s) in enumerate(entries):
        new_size = len(modified_chunks[i]) if i in modified_chunks else s
        write_chunk_entry(arm9, table_addr, i, new_offsets[i], new_size)

    rom.setFileByName(filepath, bytes(new_data))
    print(f"  {filepath}: {len(orig_data):,} -> {len(new_data):,} bytes")


SCHEDULE_TABLE = 0x0207FDC8
MARKET_TABLE = 0x020E9310
ITEM_LIST_TABLE = 0x0208078C


def patch_schedule(rom, arm9, orig_rom):
    _patch_embedded(rom, arm9, orig_rom, "bmp/schedule.R00",
                    SCHEDULE_TABLE, 6, {
        4: [
            (224, 8, 2, "Back"),
            (280, 8, 2, "OK"),
        ],
    }, "schedule")


def patch_market(rom, arm9, orig_rom):
    _patch_embedded(rom, arm9, orig_rom, "bmp/market.R00",
                    MARKET_TABLE, 6, {
        4: [
            (136, 8, 2, "Back"),
            (192, 8, 2, "Open Shop"),
        ],
    }, "market")


def patch_item_list(rom, arm9, orig_rom):
    _patch_embedded(rom, arm9, orig_rom, "bmp/item_list.R00",
                    ITEM_LIST_TABLE, 230, {
        3: [
            (126, 8, 2, "Back"),
        ],
    }, "item_list")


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


def _tile_layout(tile_count):
    if tile_count == 48:
        return 1, 48, 8, 6
    elif tile_count == 64:
        return 1, 64, 8, 8
    elif tile_count == 96:
        return 3, 32, 8, 4
    elif tile_count == 128:
        return 2, 64, 8, 8
    elif tile_count == 256:
        return 4, 64, 8, 8
    else:
        h = tile_count // 8
        return 1, tile_count, 8, h


def tiles_to_pixels(tile_data, tile_count=96):
    n_sprites, tps, sw, sh = _tile_layout(tile_count)
    w_px = n_sprites * sw * 8
    h_px = sh * 8
    pixels = [[0] * w_px for _ in range(h_px)]
    for sprite in range(n_sprites):
        for t in range(tps):
            ti = sprite * tps + t
            tx = sprite * sw * 8 + (t % sw) * 8
            ty = (t // sw) * 8
            tile = tile_data[ti * 32 : (ti + 1) * 32]
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    if bi < len(tile):
                        pixels[ty + y][tx + x] = tile[bi] & 0xF
                        pixels[ty + y][tx + x + 1] = (tile[bi] >> 4) & 0xF
    return pixels


def pixels_to_tiles(pixels, tile_count=96):
    n_sprites, tps, sw, sh = _tile_layout(tile_count)
    tile_data = bytearray(tile_count * 32)
    for sprite in range(n_sprites):
        for t in range(tps):
            ti = sprite * tps + t
            tx = sprite * sw * 8 + (t % sw) * 8
            ty = (t // sw) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    lo = pixels[ty + y][tx + x] & 0xF
                    hi = pixels[ty + y][tx + x + 1] & 0xF
                    tile_data[ti * 32 + bi] = lo | (hi << 4)
    return bytes(tile_data)


def st0_tiles_to_pixels(tile_data):
    return tiles_to_pixels(tile_data, 96)


def st0_pixels_to_tiles(pixels):
    return pixels_to_tiles(pixels, 96)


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


# ── osyare.R00: fashion menu (embedded labels in 806-tile ANCG) ─────

OSYARE_BUTTONS = [
    (128, "Finish"),
    (224, "Clothes"),
    (320, "Makeup"),
    (416, "Hair"),
]


def patch_osyare(rom, arm9, orig_rom):
    """Patch osyare.R00 fashion menu buttons embedded in the 806-tile ANCG.

    Each button is 96 tiles at offsets 128/224/320/416 within chunk 4.
    Tiles are arranged 8-wide (64x96 px). Tiles 0-15 are L/R UI labels;
    tiles 16-95 are the button content with kanji text at y~56.
    Per-pixel background detection across 4 buttons preserves the gradient.
    """
    from collections import Counter

    orig_arm9 = orig_rom.arm9
    orig_data = orig_rom.getFileByName("bmp/osyare.R00")
    entries = [read_chunk_entry(orig_arm9, OSYARE_TABLE, i)
               for i in range(OSYARE_ENTRIES)]

    c4_o, c4_s = entries[4]
    ancg, _ = decode_lzss_blob(bytes(orig_data[c4_o : c4_o + c4_s]))
    tile_bytes = bytearray(ancg[8:])
    ancg_header = ancg[:8]

    W_T, H_T = 8, 12  # tile layout: 8 wide, 12 tall
    W_PX, H_PX = 64, 96
    btn_starts = [s for s, _ in OSYARE_BUTTONS]

    def read_btn_pixels(btn_start):
        pixels = [[0] * W_PX for _ in range(H_PX)]
        for t in range(16, 96):
            ti = btn_start + t
            col = (t % W_T) * 8
            row = (t // W_T) * 8
            tile = tile_bytes[ti * 32 : (ti + 1) * 32]
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    if bi < len(tile):
                        pixels[row + y][col + x] = tile[bi] & 0xF
                        pixels[row + y][col + x + 1] = (tile[bi] >> 4) & 0xF
        return pixels

    # Per-pixel background: mode across all 4 buttons
    all_px = [read_btn_pixels(s) for s in btn_starts]
    bg = [[0] * W_PX for _ in range(H_PX)]
    for y in range(H_PX):
        for x in range(W_PX):
            vals = [px[y][x] for px in all_px]
            bg[y][x] = Counter(vals).most_common(1)[0][0]

    f = ImageFont.truetype(FONT_PATH, 14)

    for btn_start, text in OSYARE_BUTTONS:
        pixels = read_btn_pixels(btn_start)

        # Clear kanji: replace pixels that differ from background
        for y in range(H_PX):
            for x in range(W_PX):
                if pixels[y][x] == 0:
                    continue
                if pixels[y][x] != bg[y][x]:
                    pixels[y][x] = bg[y][x]

        # Render English text centered at y=62 (where kanji sits)
        bb = ImageDraw.Draw(Image.new("L", (W_PX, H_PX))).textbbox(
            (0, 0), text, font=f)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        tx = (W_PX - tw) // 2 - bb[0]
        ty = 62 - th // 2 - bb[1]

        fill_img = Image.new("L", (W_PX, H_PX), 255)
        ImageDraw.Draw(fill_img).text((tx, ty), text, fill=0, font=f)
        out_img = Image.new("L", (W_PX, H_PX), 255)
        ImageDraw.Draw(out_img).text((tx, ty), text, fill=0, font=f,
                                     stroke_width=2, stroke_fill=0)
        edge_img = Image.new("L", (W_PX, H_PX), 255)
        ImageDraw.Draw(edge_img).text((tx, ty), text, fill=0, font=f,
                                      stroke_width=3, stroke_fill=0)

        for y in range(H_PX):
            for x in range(W_PX):
                if pixels[y][x] == 0:
                    continue
                if fill_img.getpixel((x, y)) < 128:
                    pixels[y][x] = 14
                elif out_img.getpixel((x, y)) < 128:
                    pixels[y][x] = 6
                elif edge_img.getpixel((x, y)) < 128:
                    pixels[y][x] = 3

        # Write back to tiles 16-95
        for t in range(16, 96):
            ti = btn_start + t
            col = (t % W_T) * 8
            row = (t // W_T) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    lo = pixels[row + y][col + x] & 0xF
                    hi = pixels[row + y][col + x + 1] & 0xF
                    tile_bytes[ti * 32 + bi] = lo | (hi << 4)

        print(f"  osyare t{btn_start}: {text}")

    # Recompress and rebuild
    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)

    new_data = bytearray()
    new_offsets = {}
    for i in range(OSYARE_ENTRIES):
        while len(new_data) % 4:
            new_data.append(0)
        new_offsets[i] = len(new_data)
        o, s = entries[i]
        if i == 4:
            new_data.extend(compressed)
        else:
            new_data.extend(orig_data[o : o + s])

    for i in range(OSYARE_ENTRIES):
        o, s = entries[i]
        new_size = len(compressed) if i == 4 else s
        write_chunk_entry(arm9, OSYARE_TABLE, i, new_offsets[i], new_size)

    rom.setFileByName("bmp/osyare.R00", bytes(new_data))
    print(f"  osyare.R00: {len(orig_data):,} -> {len(new_data):,} bytes")


# ── Generic: ARM9-table R00 files with 96-tile labels ───────────────

def patch_r00_with_table(rom, arm9, orig_rom, filepath: str,
                         table_addr: int, num_entries: int,
                         labels_tsv: str, tile_count: int = 96,
                         label_start: int = 0,
                         use_patched: bool = False):
    """Patch an R00 file using its ARM9 chunk table.

    Generic version of patch_st0 — works for any R00 with a chunk table
    and repeated same-sized ANCG label chunks.

    label_start: first chunk index that is a label (skip header chunks).
    use_patched: read file/table from rom+arm9 instead of orig_rom (for
                 second pass on files with multiple tile counts).
    """
    import csv

    if use_patched:
        source_arm9 = arm9
        orig_data = rom.getFileByName(filepath)
    else:
        source_arm9 = orig_rom.arm9
        orig_data = orig_rom.getFileByName(filepath)
    entries = [read_chunk_entry(bytearray(source_arm9), table_addr, i) for i in range(num_entries)]

    # Load translations, skipping already-English labels
    translations = {}
    skip_english = set()
    tsv_path = Path("translation_data") / labels_tsv
    with open(tsv_path, encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            idx = int(row["index"])
            jp = row.get("japanese", "")
            en = row["english"]
            if jp and not any(0x3040 <= ord(c) <= 0x30FF or
                              0x4E00 <= ord(c) <= 0x9FFF or
                              0x3400 <= ord(c) <= 0x4DBF for c in jp):
                skip_english.add(idx)
            else:
                translations[idx] = en
    if skip_english:
        print(f"  {filepath}: skipping {len(skip_english)} already-English labels")

    # Find label chunk indices: ANCG with target tile count.
    # Deduplicate to match the dump tool's TSV indexing: identical tile
    # data maps to the same TSV index, duplicates reuse the first's translation.
    label_chunk_indices = []
    all_labels = []
    seen_tiles = {}       # tile_data_bytes -> unique_index
    chunk_to_unique = {}  # label_seq -> unique_index (TSV row)
    unique_count = 0
    for i in range(num_entries):
        o, s = entries[i]
        if o + s > len(orig_data) or s < 4:
            continue
        try:
            dec, info = decode_lzss_blob(bytes(orig_data[o : o + s]))
            if info.get("match") and dec[:4] == b"ANCG":
                n_tiles = (len(dec) - 8) // 32
                if n_tiles == tile_count and i >= label_start:
                    seq = len(label_chunk_indices)
                    label_chunk_indices.append(i)
                    all_labels.append(dec)
                    td = dec[8:]
                    if td in seen_tiles:
                        chunk_to_unique[seq] = seen_tiles[td]
                    else:
                        seen_tiles[td] = unique_count
                        chunk_to_unique[seq] = unique_count
                        unique_count += 1
        except Exception:
            pass

    if not all_labels:
        print(f"  WARNING: no {tile_count}-tile ANCG chunks in {filepath}")
        return

    # Per-pixel background detection, grouped by button shape.
    from collections import Counter
    n_sprites, tps, sw, sh = _tile_layout(tile_count)
    w_px = n_sprites * sw * 8
    h_px = sh * 8

    all_pixels = [tiles_to_pixels(lb[8:], tile_count) for lb in all_labels]

    shape_groups = {}
    for li, px in enumerate(all_pixels):
        n_trans = sum(1 for y in range(h_px) for x in range(w_px) if px[y][x] == 0)
        shape_groups.setdefault(n_trans, []).append(li)

    label_bg = {}
    for shape_key, group_indices in shape_groups.items():
        group_px = [all_pixels[i] for i in group_indices]
        bg = [[0] * w_px for _ in range(h_px)]
        for y in range(h_px):
            for x in range(w_px):
                vals = [px[y][x] for px in group_px]
                bg[y][x] = Counter(vals).most_common(1)[0][0]
        for li in group_indices:
            label_bg[li] = bg

    # Text area: for 96t buttons, skip the left decoration sprite (32px).
    # For other sizes, use the full width.
    if tile_count == 96:
        text_x_start = 32
        text_w = 128
    else:
        text_x_start = 0
        text_w = w_px

    font_size = min(14, h_px - 4)

    def render_button(text, orig_ancg_data, label_index):
        pixels = tiles_to_pixels(orig_ancg_data[8:], tile_count)
        bg = label_bg[label_index]

        for y in range(h_px):
            for x in range(w_px):
                if pixels[y][x] == 0:
                    continue
                if pixels[y][x] != bg[y][x]:
                    pixels[y][x] = bg[y][x]

        f = ImageFont.truetype(FONT_PATH, font_size)
        bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        tx = (text_w - tw) // 2
        ty = (h_px - th) // 2 - bb[1]

        edge_img = Image.new("L", (text_w, h_px), 255)
        ImageDraw.Draw(edge_img).text((tx, ty), text, fill=0, font=f,
                                      stroke_width=3, stroke_fill=0)
        outline_img = Image.new("L", (text_w, h_px), 255)
        ImageDraw.Draw(outline_img).text((tx, ty), text, fill=0, font=f,
                                         stroke_width=2, stroke_fill=0)
        fill_img = Image.new("L", (text_w, h_px), 255)
        ImageDraw.Draw(fill_img).text((tx, ty), text, fill=0, font=f)

        for y in range(h_px):
            for x in range(text_w):
                bx = text_x_start + x
                if bx >= w_px:
                    continue
                if pixels[y][bx] == 0:
                    continue
                if fill_img.getpixel((x, y)) < 128:
                    pixels[y][bx] = 14
                elif outline_img.getpixel((x, y)) < 128:
                    pixels[y][bx] = 6
                elif edge_img.getpixel((x, y)) < 128:
                    pixels[y][bx] = 3
        return pixels

    # Render and compress each label (use unique index for TSV lookup)
    n_dupes = len(label_chunk_indices) - unique_count
    if n_dupes > 0:
        print(f"  {filepath}: {len(label_chunk_indices)} chunks, {unique_count} unique, {n_dupes} duplicates")
    new_chunks = {}
    for label_idx, chunk_idx in enumerate(label_chunk_indices):
        tsv_idx = chunk_to_unique[label_idx]
        text = translations.get(tsv_idx, None)
        if text is None:
            continue
        pixels = render_button(text, all_labels[label_idx], label_idx)
        tile_data = pixels_to_tiles(pixels, tile_count)
        new_ancg = all_labels[label_idx][:8] + tile_data
        new_chunks[chunk_idx] = compress_with_header(new_ancg)
        if label_idx < 5 or label_idx >= len(label_chunk_indices) - 2:
            print(f"  {filepath} [{label_idx:3d}->tsv{tsv_idx}]: {text}")
        elif label_idx == 5:
            print(f"  {filepath}  ... ({len(translations)} labels total)")

    # Rebuild file with ARM9 table update
    new_data = bytearray()
    new_offsets = {}
    for i in range(num_entries):
        while len(new_data) % 4:
            new_data.append(0)
        new_offsets[i] = len(new_data)
        o, s = entries[i]
        if i in new_chunks:
            new_data.extend(new_chunks[i])
        else:
            new_data.extend(orig_data[o : o + s])

    for i in range(num_entries):
        o, s = entries[i]
        new_size = len(new_chunks[i]) if i in new_chunks else s
        write_chunk_entry(arm9, table_addr, i, new_offsets[i], new_size)

    rom.setFileByName(filepath, bytes(new_data))
    print(f"  {filepath}: {len(orig_data):,} -> {len(new_data):,} bytes")


# ── scenario_chr.R00: L/R HUD labels + character labels ─────────────

def patch_scenario_chr(rom, arm9, orig_rom):
    """Patch scenario_chr.R00 L/R HUD labels embedded in chunk 1 (208-tile ANCG).

    L text: tiles 32-63 (8x4 = 64x32 sprite, OAM tile 0x10)
    R text: tiles 80-111 (8x4 = 64x32 sprite, OAM tile 0x28)
    Loaded to Sub OBJ VRAM offset 0 by FUN_0202ae68.
    """
    orig_arm9 = orig_rom.arm9
    orig_data = orig_rom.getFileByName("bmp/scenario_chr.R00")
    tbl_off = SCENARIO_CHR_TABLE - BASE
    entries = [read_chunk_entry(orig_arm9, SCENARIO_CHR_TABLE, i)
               for i in range(SCENARIO_CHR_ENTRIES)]

    c1_o, c1_s = entries[1]
    ancg, _ = decode_lzss_blob(bytes(orig_data[c1_o : c1_o + c1_s]))
    tile_bytes = bytearray(ancg[8:])
    ancg_header = ancg[:8]

    W_T, W_PX, H_PX = 8, 64, 32

    def write_sprite(start, px):
        for t in range(32):
            ti = start + t
            col = (t % W_T) * 8
            row = (t // W_T) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    lo = px[row + y][col + x] & 0xF
                    hi = px[row + y][col + x + 1] & 0xF
                    tile_bytes[ti * 32 + bi] = lo | (hi << 4)

    f = ImageFont.truetype(FONT_PATH, 12)
    labels = [(32, "System"), (80, "Notebook")]

    for start, text in labels:
        # Read original tiles
        px = [[0] * W_PX for _ in range(H_PX)]
        for t in range(32):
            ti = start + t
            col = (t % W_T) * 8
            row = (t // W_T) * 8
            tile = tile_bytes[ti * 32 : (ti + 1) * 32]
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    if bi < len(tile):
                        px[row + y][col + x] = tile[bi] & 0xF
                        px[row + y][col + x + 1] = (tile[bi] >> 4) & 0xF

        # Render text right-aligned, white fill + black outline
        bb = ImageDraw.Draw(Image.new("L", (W_PX, H_PX))).textbbox(
            (0, 0), text, font=f)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        tx = W_PX - tw - 2 - bb[0]
        ty = 21 - th // 2 - bb[1]

        fill_img = Image.new("L", (W_PX, H_PX), 255)
        ImageDraw.Draw(fill_img).text((tx, ty), text, fill=0, font=f)
        out_img = Image.new("L", (W_PX, H_PX), 255)
        ImageDraw.Draw(out_img).text((tx, ty), text, fill=0, font=f,
                                     stroke_width=1, stroke_fill=0)

        for y in range(H_PX):
            for x in range(W_PX):
                if fill_img.getpixel((x, y)) < 128:
                    px[y][x] = 15
                elif out_img.getpixel((x, y)) < 128:
                    px[y][x] = 1

        write_sprite(start, px)
        print(f"  scenario_chr: {text}")

    # ── Also patch 96-tile dialogue choice buttons ──
    import csv

    new_c1 = compress_with_header(ancg_header + bytes(tile_bytes))

    # Load button translations, skipping already-English labels
    translations = {}
    scn_skip_en = set()
    tsv_path = Path("translation_data") / "scenario_chr_labels.tsv"
    if tsv_path.exists():
        with open(tsv_path, encoding="utf-8") as ftsv:
            reader = csv.DictReader(ftsv, delimiter="\t")
            for row in reader:
                idx = int(row["index"])
                jp = row.get("japanese", "")
                en = row["english"]
                if jp and not any(0x3040 <= ord(c) <= 0x30FF or
                                  0x4E00 <= ord(c) <= 0x9FFF or
                                  0x3400 <= ord(c) <= 0x4DBF for c in jp):
                    scn_skip_en.add(idx)
                else:
                    translations[idx] = en
        if scn_skip_en:
            print(f"  scenario_chr buttons: skipping {len(scn_skip_en)} already-English labels")

    # Find all 96-tile ANCG label chunks, deduplicating to match TSV indices
    label_chunks = []
    all_labels = []
    scn_seen_tiles = {}
    scn_chunk_to_unique = {}
    scn_unique_count = 0
    for i in range(SCENARIO_CHR_ENTRIES):
        o, s = entries[i]
        if o + s > len(orig_data) or s < 4:
            continue
        try:
            dec, info = decode_lzss_blob(bytes(orig_data[o : o + s]))
            if info.get("match") and dec[:4] == b"ANCG":
                n_tiles = (len(dec) - 8) // 32
                if n_tiles == 96:
                    seq = len(label_chunks)
                    label_chunks.append(i)
                    all_labels.append(dec)
                    td = dec[8:]
                    if td in scn_seen_tiles:
                        scn_chunk_to_unique[seq] = scn_seen_tiles[td]
                    else:
                        scn_seen_tiles[td] = scn_unique_count
                        scn_chunk_to_unique[seq] = scn_unique_count
                        scn_unique_count += 1
        except Exception:
            pass
    scn_dupes = len(label_chunks) - scn_unique_count
    if scn_dupes > 0:
        print(f"  scenario_chr buttons: {len(label_chunks)} chunks, {scn_unique_count} unique, {scn_dupes} duplicates")

    new_label_compressed = {}
    if all_labels and translations:
        from collections import Counter
        all_pixels = [st0_tiles_to_pixels(lb[8:]) for lb in all_labels]

        shape_groups = {}
        for li, px in enumerate(all_pixels):
            n_trans = sum(1 for y in range(32) for x in range(192)
                         if px[y][x] == 0)
            shape_groups.setdefault(n_trans, []).append(li)

        label_bg = {}
        for shape_key, group_indices in shape_groups.items():
            group_px = [all_pixels[i] for i in group_indices]
            bg = [[0] * 192 for _ in range(32)]
            for y in range(32):
                for x in range(192):
                    vals = [px[y][x] for px in group_px]
                    bg[y][x] = Counter(vals).most_common(1)[0][0]
            for li in group_indices:
                label_bg[li] = bg

        btn_font = ImageFont.truetype(FONT_PATH, 14)

        for label_idx, chunk_idx in enumerate(label_chunks):
            tsv_idx = scn_chunk_to_unique[label_idx]
            text = translations.get(tsv_idx, None)
            if text is None:
                continue
            pixels = st0_tiles_to_pixels(all_labels[label_idx][8:])
            bg = label_bg[label_idx]
            for y in range(32):
                for x in range(192):
                    if pixels[y][x] == 0:
                        continue
                    if pixels[y][x] != bg[y][x]:
                        pixels[y][x] = bg[y][x]

            bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
                (0, 0), text, font=btn_font)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            tx = (128 - tw) // 2
            ty = (32 - th) // 2 - bb[1]

            fill_img = Image.new("L", (128, 32), 255)
            ImageDraw.Draw(fill_img).text((tx, ty), text, fill=0,
                                          font=btn_font)
            outline_img = Image.new("L", (128, 32), 255)
            ImageDraw.Draw(outline_img).text((tx, ty), text, fill=0,
                                             font=btn_font, stroke_width=2,
                                             stroke_fill=0)
            edge_img = Image.new("L", (128, 32), 255)
            ImageDraw.Draw(edge_img).text((tx, ty), text, fill=0,
                                          font=btn_font, stroke_width=3,
                                          stroke_fill=0)

            text_x_start = 32
            for y in range(32):
                for x in range(128):
                    bx = text_x_start + x
                    if bx >= 192:
                        continue
                    if pixels[y][bx] == 0:
                        continue
                    if fill_img.getpixel((x, y)) < 128:
                        pixels[y][bx] = 14
                    elif outline_img.getpixel((x, y)) < 128:
                        pixels[y][bx] = 6
                    elif edge_img.getpixel((x, y)) < 128:
                        pixels[y][bx] = 3

            tile_data = st0_pixels_to_tiles(pixels)
            new_ancg_btn = all_labels[label_idx][:8] + tile_data
            new_label_compressed[chunk_idx] = compress_with_header(new_ancg_btn)

        printed = 0
        for li in range(len(label_chunks)):
            ui = scn_chunk_to_unique[li]
            t = translations.get(ui)
            if t and printed < 5:
                print(f"  scenario_chr [{li}->tsv{ui}]: {t}")
                printed += 1
            elif printed == 5:
                print(f"  scenario_chr  ... ({len(translations)} labels total)")
                printed += 1

    # ── Single rebuild of scenario_chr.R00 ──
    new_data = bytearray()
    new_offsets = {}
    for i in range(SCENARIO_CHR_ENTRIES):
        while len(new_data) % 4:
            new_data.append(0)
        new_offsets[i] = len(new_data)
        o, s = entries[i]
        if i == 1:
            new_data.extend(new_c1)
        elif i in new_label_compressed:
            new_data.extend(new_label_compressed[i])
        else:
            new_data.extend(orig_data[o : o + s])

    for i in range(SCENARIO_CHR_ENTRIES):
        o, s = entries[i]
        if i == 1:
            new_size = len(new_c1)
        elif i in new_label_compressed:
            new_size = len(new_label_compressed[i])
        else:
            new_size = s
        write_chunk_entry(arm9, SCENARIO_CHR_TABLE, i,
                          new_offsets[i], new_size)

    rom.setFileByName("bmp/scenario_chr.R00", bytes(new_data))
    print(f"  scenario_chr.R00: {len(orig_data):,} -> {len(new_data):,} bytes")


# ── Main ────────────────────────────────────────────────────────────

def main() -> int:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--rom-in", default="roms/YNAJA4_00_patched.nds")
    parser.add_argument("--rom-out", default="roms/YNAJA4_00_patched.nds")
    parser.add_argument("--skip", nargs="*", default=[],
                        help="Skip specific patches: st1 st0 osyare loc_com")
    args = parser.parse_args()
    skip = set(args.skip)

    rom = ndspy.rom.NintendoDSRom.fromFile(args.rom_in)
    arm9 = bytearray(rom.arm9)
    orig_rom = ndspy.rom.NintendoDSRom.fromFile("roms/YNAJA4_00.nds")

    if "title" not in skip:
        print("Patching title.R00 (title screen menu)...")
        patch_title(rom, arm9, orig_rom)

    if "st1" not in skip:
        print("\nPatching st1.R00 (character creation)...")
        patch_st1(rom, arm9, orig_rom)

    if "st2" not in skip:
        print("\nPatching st2.R00 (name input labels)...")
        patch_st2(rom, arm9, orig_rom)

    if "schedule" not in skip:
        print("\nPatching schedule.R00 (calendar buttons)...")
        patch_schedule(rom, arm9, orig_rom)

    if "market" not in skip:
        print("\nPatching market.R00 (flea market buttons)...")
        patch_market(rom, arm9, orig_rom)

    if "item_list" not in skip:
        print("\nPatching item_list.R00 (item list Back button)...")
        patch_item_list(rom, arm9, orig_rom)

    if "st0" not in skip:
        print("\nPatching st0.R00 (quiz answers)...")
        patch_st0(rom, arm9, orig_rom)

    if "osyare" not in skip:
        print("\nPatching osyare.R00 (fashion menu)...")
        patch_osyare(rom, arm9, orig_rom)

    if "scenario_chr" not in skip:
        print("\nPatching scenario_chr.R00 (L/R labels + dialogue buttons)...")
        patch_scenario_chr(rom, arm9, orig_rom)

    if "loc_com" not in skip:
        print("\nPatching loc_com.R00 (location buttons)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/loc_com.R00",
                             LOC_COM_TABLE, 111, "loc_com_labels.tsv",
                             tile_count=96, label_start=4)

    if "shop" not in skip:
        print("\nPatching shop.R00 (shop items)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/shop.R00",
                             0x020810DC, 231, "shop_labels.tsv",
                             tile_count=96, label_start=0)

    if "job" not in skip:
        print("\nPatching job.R00 (job listings)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/job.R00",
                             0x02081E40, 123, "job_labels.tsv",
                             tile_count=96, label_start=0)

    if "note" not in skip:
        print("\nPatching note.R00 (notebook tabs)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/note.R00",
                             0x0207E99C, 25, "note_labels.tsv",
                             tile_count=96, label_start=0)

    if "sound" not in skip:
        print("\nPatching sound.R00 (sound menu)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/sound.R00",
                             0x02079F74, 32, "sound_labels.tsv",
                             tile_count=96, label_start=0)

    if "map" not in skip:
        print("\nPatching map.R00 (map locations)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/map.R00",
                             0x02066580, 48, "map_labels.tsv",
                             tile_count=64, label_start=0)

    if "mg0_64" not in skip:
        print("\nPatching mg0.R00 (minigame buttons, 64t)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/mg0.R00",
                             0x02064DA4, 19, "mg0_64_labels.tsv",
                             tile_count=64, label_start=0)

    if "mg0_128" not in skip:
        print("\nPatching mg0.R00 (minigame rankings, 128t)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/mg0.R00",
                             0x02064DA4, 19, "mg0_128_labels.tsv",
                             tile_count=128, label_start=0,
                             use_patched="mg0_64" not in skip)

    if "mg1" not in skip:
        print("\nPatching mg1.R00 (card game labels, 96t)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/mg1.R00",
                             0x020E0434, 606, "mg1_labels.tsv",
                             tile_count=96, label_start=0)

    if "mg1_48" not in skip:
        print("\nPatching mg1.R00 (round headers, 48t)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/mg1.R00",
                             0x020E0434, 606, "mg1_48_labels.tsv",
                             tile_count=48, label_start=0,
                             use_patched="mg1" not in skip)

    if "mg4_256" not in skip:
        print("\nPatching mg4.R00 (minigame topics, 256t)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/mg4.R00",
                             0x020EB244, 110, "mg4_256_labels.tsv",
                             tile_count=256, label_start=0)

    if "endsel_256" not in skip:
        print("\nPatching endsel.R00 (end selection banners, 256t)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/endsel.R00",
                             0x020EBB9C, 69, "endsel_256_labels.tsv",
                             tile_count=256, label_start=0)

    if "endsel_128" not in skip:
        print("\nPatching endsel.R00 (end selection buttons, 128t)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/endsel.R00",
                             0x020EBB9C, 69, "endsel_128_labels.tsv",
                             tile_count=128, label_start=0,
                             use_patched="endsel_256" not in skip)

    if "mg_rslt_96" not in skip:
        print("\nPatching mg_rslt.R00 (minigame effects, 96t)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/mg_rslt.R00",
                             0x020EAB50, 37, "mg_rslt_96_labels.tsv",
                             tile_count=96, label_start=0)

    if "mg_rslt_128" not in skip:
        print("\nPatching mg_rslt.R00 (minigame results, 128t)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/mg_rslt.R00",
                             0x020EAB50, 37, "mg_rslt_128_labels.tsv",
                             tile_count=128, label_start=0,
                             use_patched="mg_rslt_96" not in skip)

    rom.arm9 = bytes(arm9)
    rb = rom.save()
    with open(args.rom_out, "wb") as f:
        f.write(rb)
    print(f"\nROM: {len(rb):,} bytes -> {args.rom_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
