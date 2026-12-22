"""Bake the English graphics translations into the text-engine ROM.

Run after the text pipeline (README steps 1-6) on roms/YNAJA4_00_patched.nds,
with roms/YNAJA4_00.nds as the clean source for the original Japanese tiles.
Rewrites pre-rendered text in ~30 NitroFS .R00 files in place: title/system
menus, the name-entry keyboard, character creation, dialogue choices, the
location/shop/job/map lists, every minigame's UI, and full-screen top-screen
art (the nine Character-Info bio pages and the photo-shoot backdrop). Also
applies a few fixed-width ARM9 label replacements.

Each .R00 holds LZSS-compressed tile chunks indexed by an ARM9 chunk table;
that table MUST be rewritten whenever a chunk's size changes or the game will
crash. See docs/r00_audit_ledger.md for the per-file ledger.
"""
from __future__ import annotations

import struct
import sys
import io
from pathlib import Path

import ndspy.rom
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).parent))
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
from lzss import decode_lzss_blob
from lzss_compress import compress_with_header
from fonts import find_font
from mg_guides import GUIDE_CHUNKS, SCENES, item_chunks, render_guides
from rom_io import is_writable, write_rom_atomic
from section_blob import decode_blob, encode_blob

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "translation_data"


def _tsv_english(name, first_chunk, rows):
    """{chunk: English} for TSV rows *rows*, row r being chunk first_chunk + r - rows.start.
    For pictures drawn by their own code, so the TSV stays the one place for the text."""
    import csv
    with open(DATA_DIR / name, encoding="utf-8") as fh:
        got = {int(r["index"]): r["english"] for r in csv.DictReader(fh, delimiter="\t")}
    return {first_chunk + r - rows.start: got[r] for r in rows}

BASE = 0x02000000
ST0_TABLE = 0x020E40F0
ST1_TABLE = 0x020E8CA0
ST2_TABLE = 0x020E8F70
LOC_COM_TABLE = 0x020DE024
OSYARE_TABLE = 0x020E6094
OSYARE_ENTRIES = 1396
SCENARIO_CHR_TABLE = 0x02067224
SCENARIO_CHR_ENTRIES = 614
FONT_PATH = find_font("arial.ttf")


def read_chunk_entry(arm9, table_addr, idx):
    off = table_addr - BASE + idx * 8
    return struct.unpack_from("<II", arm9, off)


def write_chunk_entry(arm9, table_addr, idx, offset, size):
    off = table_addr - BASE + idx * 8
    struct.pack_into("<I", arm9, off, offset)
    struct.pack_into("<I", arm9, off + 4, size)


# (file, chunk) whose earlier patch a later step put back to its source art
DISCARDED = []


def rebuild_r00(rom, arm9, fname, table_addr, entries, src, replace):
    """Repack an R00 file and rewrite its ARM9 chunk table.

    Chunk i becomes replace[i] when present, else src[o:o + s] for
    entries[i] = (o, s).  Chunks are laid out in table order, each 4-byte
    aligned, and every table entry is rewritten with the new offset/size.
    Returns the new file bytes.
    """
    cur = rom.getFileByName(fname)
    for i, (o, s) in enumerate(entries):
        c_o, c_s = read_chunk_entry(arm9, table_addr, i)
        if i not in replace and cur[c_o:c_o + c_s] != src[o:o + s]:
            DISCARDED.append((fname, i))
    new_data = bytearray()
    for i, (o, s) in enumerate(entries):
        while len(new_data) % 4:
            new_data.append(0)
        if i in replace:
            chunk = replace[i]
            s = len(chunk)
        else:
            chunk = src[o:o + s]
        write_chunk_entry(arm9, table_addr, i, len(new_data), s)
        new_data.extend(chunk)
    new_data = bytes(new_data)
    rom.setFileByName(fname, new_data)
    return new_data


# ── st1.R00: character creation labels ──────────────────────────────

def _level(bb, font, stroke=0):
    """*bb* with the top and bottom of a capital letter instead of the word's own.

    Centring a word by its own ink moves it up for the tail of a y or p, and down for a t
    (one pixel taller than a capital), so buttons next to each other did not line up.
    Centred by this box, every label of one font size has the same baseline, and the
    dots of "........." sit on it like full stops.
    """
    cap = font.getbbox("H", stroke_width=stroke)
    return bb[0], cap[1], bb[2], cap[3]


def render_st1_label(text, tiles, start, w_tiles, h_tiles, font_size,
                     expand=False, stride=0, fill_idx=14, outline_idx=3,
                     bg_idx=14):
    """Render English text over a rectangular tile region.

    stride: tile index step between rows. 0 = contiguous (stride=w_tiles).
            For BG tilesets where each row is 32 tiles wide, use stride=32.
    fill_idx / outline_idx: palette indices for the glyph body and its outline.
    bg_idx: palette index the kanji area is wiped to before drawing text.
    """
    if stride == 0:
        stride = w_tiles
    w_px, h_px = w_tiles * 8, h_tiles * 8
    pixels = [[0] * w_px for _ in range(h_px)]

    for row in range(h_tiles):
        for col in range(w_tiles):
            ti = start + row * stride + col
            px_x, px_y = col * 8, row * 8
            tile = tiles[ti * 32 : (ti + 1) * 32]
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    if bi < len(tile):
                        pixels[px_y + y][px_x + x] = tile[bi] & 0xF
                        pixels[px_y + y][px_x + x + 1] = (tile[bi] >> 4) & 0xF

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
                pixels[y][x] = bg_idx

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
                pixels[y][x] = fill_idx
            elif text_img.getpixel((x, y)) < 128:
                pixels[y][x] = outline_idx

    for row in range(h_tiles):
        for col in range(w_tiles):
            ti = start + row * stride + col
            px_x, px_y = col * 8, row * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    lo = pixels[px_y + y][px_x + x] & 0xF
                    hi = pixels[px_y + y][px_x + x + 1] & 0xF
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

    new_st1 = rebuild_r00(rom, arm9, "bmp/st1.R00", ST1_TABLE, entries,
                          orig_st1, {1: compressed})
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
ST2_STRIPED = {128, 160}    # Back / Confirm: dark letters on light stripes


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

    # Body colour of each row and its span, by style, from all buttons of that
    # style (one button's glow can hide its own body in a row; the rims match).
    from collections import Counter

    def _label_px(start):
        px = [[0] * W_PX for _ in range(H_PX)]
        for t in range(W_T * H_T):
            for y in range(8):
                for x in range(8):
                    b = tile_bytes[(start + t) * 32 + y * 4 + x // 2]
                    px[(t // W_T) * 8 + y][(t % W_T) * 8 + x] = b >> 4 * (x & 1) & 15
        return px

    ST2_ROW_BODY = {}
    for striped in (False, True):
        labels = [_label_px(st) for st, _ in ST2_LABELS if (st in ST2_STRIPED) == striped]
        rows = {}
        for y in range(H_PX):
            cnt = Counter(v for px in labels for v in px[y] if v in ((11, 14) if striped else (5, 7, 9)))
            if cnt and cnt.most_common(1)[0][1] >= 3 * len(labels):
                body = cnt.most_common(1)[0][0]
                xs = [x for px in labels for x in range(W_PX) if px[y][x] == body]
                rows[y] = (body, min(xs), max(xs))
        ST2_ROW_BODY[striped] = rows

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

        # Wipe the kanji ROW BY ROW (part 3 review: wiping indices 1-5 and
        # 13-15 everywhere also took the white rim and the dark border).  In
        # each row the body is one colour (the name buttons: bands 5/7/9; Back
        # and Confirm: stripes b/e); everything between the row's first and
        # last body pixel becomes that colour, so the rim gradient outside
        # them is never touched.  Rows with little body (rim rows) are kept.
        body_rows = []
        striped = start in ST2_STRIPED
        for y in range(H_PX):
            if y not in ST2_ROW_BODY[striped]:
                continue
            body, x0, x1 = ST2_ROW_BODY[striped][y]
            for x in range(x0, x1 + 1):
                pixels[y][x] = body
            body_rows.append((y, body))
        cy = (body_rows[0][0] + body_rows[-1][0] + 1) / 2

        # Lettering in the button's own style: the name buttons have white
        # letters with a dark outline, Back / Confirm dark letters on the
        # stripes.  Arial Narrow Bold, the largest size that fits the body.
        for size in (12, 11, 10):
            f = ImageFont.truetype(find_font("arialnb.ttf"), size)
            if f.getlength(text) <= 42:
                break
        d0 = ImageDraw.Draw(Image.new("L", (1, 1)))
        bb = _level(d0.textbbox((0, 0), text, font=f), f)
        tx = round(W_PX / 2 - (bb[2] - bb[0]) / 2) - bb[0]
        ty = round(cy - (bb[3] - bb[1]) / 2) - bb[1]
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
                    pixels[y][x] = 1 if striped else 15
                elif out_img.getpixel((x, y)) < 128 and not striped:
                    pixels[y][x] = 2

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

    new_st2 = rebuild_r00(rom, arm9, "bmp/st2.R00", ST2_TABLE, entries,
                          orig_st2, {1: compressed})
    print(f"  st2.R00: {len(orig_st2)} -> {len(new_st2)} bytes")


# ── st2.R00 ch0: keyboard mode tabs (cell-map section blob) ────────────
# Chunk 0 is a self-contained blob (Ghidra FUN_0201d3ec): header u32[0..2] =
# WORD offsets of the palette / tile / cell-map sections, each section opening
# {u32 a, u32 size_words} with data at +(a+1)*4.  Tiles are 8bpp (222 x 64B).
# The cell directory (FUN_0201d88c) holds 17 cells {u16 w,h; w*h BG entries}
# (entry 0 sits +4).  Cells 3-6 = bright tabs かな/カナ/英数/漢字, 8-11 = dim,
# 12-15 = pressed.  Tab cells SHARE tiles with each other and with the panel
# cells, so edited tabs are re-encoded into reallocated slots: slots used ONLY
# by tab cells are recycled, identical tiles dedup (against kept originals
# too), growth is capped at 256 tiles = the 16KB char block the game loads
# this blob into.
ST2_TAB_TEXTS = {3: "Kana", 4: "Kata", 5: "A-Z", 6: "Kanji"}
# Per-state index conventions probed from the JP art (_st2_tabs_probe2):
#   state, preserved values (transparent/edges/body), body-fill values, ink.
# Pressed reuses 26-28 as glyph anti-alias INSIDE the pill while the backdrop
# strip below uses them as body, so edits stay inside rows 4..19.
ST2_TAB_STATES = [
    # (preserve, body, ink).  Edge-zone rules live in kept(): the border value
    # 11 and the shading values 15/18 ALSO appear inside the JP glyphs as
    # strokes/anti-alias, so they are preserved only in detected border
    # COLUMNS (>=60% of band rows are 11/15/18 — pill geometry varies per
    # cell: cell 3's pill starts at x8, cells 4-6 at x0) and treated as glyph
    # ink elsewhere (otherwise: leftover dots + holes punched in the EN fill).
    (frozenset({0, 1}), frozenset({26, 27, 28, 29, 30}), 2),   # bright 3-6
    (frozenset({0, 1}), frozenset({5}), 20),                   # dim 8-11
    (frozenset({0, 1}), frozenset({11}), 28),                  # pressed 12-15
]
ST2_TAB_BAND = (7, 20)   # rows holding the JP glyphs (border bands excluded)


def _st2_blob_cells(blob):
    """Parse the cell directory: list of (w, h, entries_offset_in_blob)."""
    base = struct.unpack("<I", blob[8:12])[0] * 4
    out, i = [], 0
    while True:
        off = struct.unpack("<I", blob[base + i * 4: base + i * 4 + 4])[0]
        cell = base + off * 4
        if i == 0:
            cell += 4
        if cell + 4 > len(blob) or (i > 0 and off == 0):
            break
        w, h = struct.unpack("<HH", blob[cell:cell + 4])
        if not (0 < w <= 64 and 0 < h <= 48) or cell + 4 + w * h * 2 > len(blob):
            break
        out.append((w, h, cell + 4))
        i += 1
    return out


def patch_st2_tabs(rom, arm9, orig_rom):
    """Translate the st2 keyboard mode tabs (chunk 0 cell blob) in place,
    composing on the current ROM (runs after patch_st2's chunk-1 repack)."""
    fname = "bmp/st2.R00"
    cur = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, ST2_TABLE, i) for i in range(5)]
    o0, s0 = entries[0]
    blob, _ = decode_lzss_blob(cur[o0:o0 + s0])
    blob = bytearray(blob)

    sec_t = struct.unpack("<I", blob[4:8])[0] * 4
    sec_m = struct.unpack("<I", blob[8:12])[0] * 4
    t_a, t_sw = struct.unpack("<II", blob[sec_t:sec_t + 8])
    tdata = sec_t + (t_a + 1) * 4
    tiles = [bytes(blob[tdata + i * 64: tdata + (i + 1) * 64])
             for i in range((sec_t + t_sw * 4 - tdata) // 64)]
    cells = _st2_blob_cells(blob)
    # The English tab glyphs cannot all fit the 256-tile keyboard char block
    # once the argyle backdrop is protected (see the protect set below).  So we
    # re-encode only the two ALWAYS-VISIBLE states -- bright (selected, cells
    # 3-6) and dim (unselected, cells 8-11) -- and afterwards alias the
    # transient PRESSED cells (12-15) onto the freshly-built bright tiles, so a
    # pressed tab still shows English without costing extra tiles.  tab_ids lists
    # every tab cell so all the old JP tab tiles become recyclable; the panels
    # stay protected in `keep`.
    tab_ids = [3 + k for k in range(4)] + [8 + k for k in range(8)]

    keep = set()
    for ci, (w, h, eo) in enumerate(cells):
        if ci in tab_ids:
            continue
        for k in range(w * h):
            e = struct.unpack("<H", blob[eo + k * 2: eo + k * 2 + 2])[0]
            keep.add(e & 0x3FF)

    def decode_cell(ci):
        w, h, eo = cells[ci]
        cv = [[0] * (w * 8) for _ in range(h * 8)]
        for k in range(w * h):
            e = struct.unpack("<H", blob[eo + k * 2: eo + k * 2 + 2])[0]
            tn, hf, vf = e & 0x3FF, e >> 10 & 1, e >> 11 & 1
            td = tiles[tn]
            tx, ty = k % w, k // w
            for y in range(8):
                for x in range(8):
                    dx = (7 - x) if hf else x
                    dy = (7 - y) if vf else y
                    cv[ty * 8 + dy][tx * 8 + dx] = td[y * 8 + x]
        return cv

    y0b, y1b = ST2_TAB_BAND
    new_tiles = list(tiles)
    # The argyle backdrop is drawn by a RUNTIME BG tilemap (engine-B BG3, the
    # 256-colour layer), NOT by any chunk-0 cell, so its tiles never enter
    # `keep`.  A live bg.read on the name screen shows that backdrop reads
    # chunk-0 tiles 1..183, and each tab cell's rectangle overlaps it (the cells
    # include the argyle behind the pill).  The old pool recycled EVERY non-kept
    # slot, so it overwrote backdrop tiles 1..183 with tab-glyph pixels and
    # punched black holes in the argyle (most visible at the screen edges).
    # Protect the whole backdrop range (and the blank tile 0); only the
    # tab-exclusive high tiles (184..) are safe to reuse.  `seen` spans the
    # protected set so an unchanged argyle/edge block re-encodes back to its
    # ORIGINAL index, keeping the shared backdrop reference intact instead of
    # consuming a slot.
    protect = keep | set(range(0, 184))
    seen = {t: i for i, t in enumerate(tiles) if i in protect}
    free = sorted(set(range(len(tiles))) - protect)

    def alloc(tb):
        if tb in seen:
            return seen[tb]
        if free:
            slot = free.pop(0)
            new_tiles[slot] = tb
        else:
            slot = len(new_tiles)
            new_tiles.append(tb)
        seen[tb] = slot
        return slot

    from collections import deque
    f = ImageFont.truetype(FONT_PATH, 11)
    # Only the bright + dim states (the two visible at rest); the pressed cells
    # are aliased onto the bright tiles after this loop.
    for si, (preserve, body, ink) in enumerate(ST2_TAB_STATES[:2]):
        for slot4 in range(4):
            ci = (3 if si == 0 else 8 + (si - 1) * 4) + slot4
            text = ST2_TAB_TEXTS[3 + slot4]
            w, h, eo = cells[ci]
            cv = decode_cell(ci)
            W, H = w * 8, h * 8

            yb1 = min(y1b, H)
            band_h = yb1 - y0b
            shading_cols = {
                x for x in range(W)
                if sum(1 for y in range(y0b, yb1)
                       if cv[y][x] in (11, 15, 18)) >= max(3, band_h * 6 // 10)}

            def kept(v, x):
                if v in preserve or v in body:
                    return True
                return v in (11, 15, 18) and x in shading_cols

            glyph = {(y, x) for y in range(y0b, yb1) for x in range(W)
                     if not kept(cv[y][x], x)}
            gcx = ((min(x for _, x in glyph) + max(x for _, x in glyph) + 1)
                   // 2 if glyph else W // 2)
            gcy = ((min(y for y, _ in glyph) + max(y for y, _ in glyph) + 1)
                   // 2 if glyph else H // 2)
            # multi-source BFS inpaint from the surrounding body pixels
            val = [[None] * W for _ in range(H)]
            dq = deque()
            for y in range(y0b, yb1):
                for x in range(W):
                    if cv[y][x] in body:
                        val[y][x] = cv[y][x]
                        dq.append((y, x))
            while dq:
                y, x = dq.popleft()
                for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                    if (ny, nx) in glyph and val[ny][nx] is None:
                        val[ny][nx] = val[y][x]
                        dq.append((ny, nx))
            fallback = next(iter(body))
            for y, x in glyph:
                cv[y][x] = val[y][x] if val[y][x] is not None else fallback
            bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
                (0, 0), text, font=f)
            bb = _level(bb, f)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            tx = gcx - tw // 2 - bb[0]
            ty = gcy - th // 2 - bb[1]
            fimg = Image.new("L", (W, H), 255)
            ImageDraw.Draw(fimg).text((tx, ty), text, fill=0, font=f)
            for y in range(y0b, min(y1b, H)):
                for x in range(W):
                    if fimg.getpixel((x, y)) < 128 and cv[y][x] in body:
                        cv[y][x] = ink
            # re-encode the cell into reallocated tiles (no flips; keep
            # each entry's palette bits)
            for k in range(w * h):
                tx8, ty8 = k % w, k // w
                tb = bytes(cv[ty8 * 8 + y][tx8 * 8 + x]
                           for y in range(8) for x in range(8))
                e_old = struct.unpack("<H", blob[eo + k * 2: eo + k * 2 + 2])[0]
                e_new = alloc(tb) | (e_old & 0xF000)
                blob[eo + k * 2: eo + k * 2 + 2] = struct.pack("<H", e_new)
            print(f"  st2 tab cell {ci}: {text}")

    # Alias the transient PRESSED tabs (cells 12-15) onto the freshly-encoded
    # bright tabs (cells 3-6): copy the bright cell's tilemap entries so a
    # pressed tab shows the English/selected glyph rather than the JP tiles we
    # just recycled out from under it.  Same cell dimensions per text.
    for k in range(4):
        bw, bh, beo = cells[3 + k]
        pw, ph, peo = cells[12 + k]
        if (bw, bh) == (pw, ph):
            blob[peo:peo + bw * bh * 2] = blob[beo:beo + bw * bh * 2]

    if len(new_tiles) > 256:
        raise RuntimeError(f"st2 ch0 tile budget exceeded: {len(new_tiles)}")

    # Rebuild the blob: palette section unchanged, tile section regrown,
    # cell-map section (with the patched entries) shifted behind it.
    new_t_sw = (tdata - sec_t + len(new_tiles) * 64) // 4
    out = bytearray(blob[:sec_t])
    out += struct.pack("<II", t_a, new_t_sw)
    out += blob[sec_t + 8:tdata]          # any extra tile sub-header words
    out += b"".join(new_tiles)
    new_sec_m = len(out)
    out += blob[sec_m:]
    out[8:12] = struct.pack("<I", new_sec_m // 4)
    print(f"  st2 tabs: tiles {len(tiles)} -> {len(new_tiles)}, "
          f"blob {len(blob)} -> {len(out)} bytes")

    compressed = compress_with_header(bytes(out))
    new_st2 = rebuild_r00(rom, arm9, fname, ST2_TABLE, entries, cur,
                          {0: compressed})
    print(f"  st2.R00: {len(cur)} -> {len(new_st2)} bytes")


# ── st2.R00 ch3: name-entry prompt strips (P4, 2026-06-11 audit) ───────
# Three 192x32 OBJ strips, each three 8x4 sprites side by side (ARM9 spec
# list 0x33 @0x020E907E, specs 55-57): 苗字/名前/あだな を入力してください.
# Floating glyphs on transparency: cream fill (15), pink outline (2), and a
# 1px dark-blue drop shadow (1) — the JP's two-tone bevel.  Full wipe +
# redraw, centered on the JP bbox.
ST2_PROMPTS = [
    ((252, 284, 316), "Enter your last name"),
    ((348, 380, 412), "Enter your first name"),
    ((444, 476, 508), "Enter your nickname"),
]


def patch_st2_prompts(rom, arm9, orig_rom):
    fname = "bmp/st2.R00"
    cur = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, ST2_TABLE, i) for i in range(5)]
    c_o, c_s = entries[3]
    ancg, _ = decode_lzss_blob(cur[c_o:c_o + c_s])
    tile_bytes = bytearray(ancg[8:])
    ancg_header = ancg[:8]

    W, H = 192, 32
    f = ImageFont.truetype(FONT_PATH, 14)
    for bases, text in ST2_PROMPTS:
        # decode the strip, find the JP bbox for centering
        cv = [[0] * W for _ in range(H)]
        for si, t0 in enumerate(bases):
            for t in range(32):
                for y in range(8):
                    for x in range(0, 8, 2):
                        b = tile_bytes[(t0 + t) * 32 + y * 4 + x // 2]
                        cx0 = si * 64 + (t % 8) * 8 + x
                        cv[(t // 8) * 8 + y][cx0] = b & 0xF
                        cv[(t // 8) * 8 + y][cx0 + 1] = (b >> 4) & 0xF
        ink = [(x, y) for y in range(H) for x in range(W) if cv[y][x]]
        gcx = (min(x for x, _ in ink) + max(x for x, _ in ink) + 1) // 2 \
            if ink else W // 2
        gcy = (min(y for _, y in ink) + max(y for _, y in ink) + 1) // 2 \
            if ink else H // 2
        bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
            (0, 0), text, font=f)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        tx = gcx - tw // 2 - bb[0]
        ty = gcy - th // 2 - bb[1]
        fimg = Image.new("L", (W, H), 255)
        ImageDraw.Draw(fimg).text((tx, ty), text, fill=0, font=f)
        himg = Image.new("L", (W, H), 255)
        ImageDraw.Draw(himg).text((tx, ty), text, fill=0, font=f,
                                  stroke_width=1, stroke_fill=0)
        simg = Image.new("L", (W, H), 255)
        ImageDraw.Draw(simg).text((tx + 1, ty + 1), text, fill=0, font=f,
                                  stroke_width=1, stroke_fill=0)
        for y in range(H):
            for x in range(W):
                if fimg.getpixel((x, y)) < 128:
                    cv[y][x] = 15
                elif himg.getpixel((x, y)) < 128:
                    cv[y][x] = 2
                elif simg.getpixel((x, y)) < 128:
                    cv[y][x] = 1
                else:
                    cv[y][x] = 0
        for si, t0 in enumerate(bases):
            for t in range(32):
                for y in range(8):
                    for x in range(0, 8, 2):
                        cx0 = si * 64 + (t % 8) * 8 + x
                        lo = cv[(t // 8) * 8 + y][cx0] & 0xF
                        hi = cv[(t // 8) * 8 + y][cx0 + 1] & 0xF
                        tile_bytes[(t0 + t) * 32 + y * 4 + x // 2] = \
                            lo | (hi << 4)
        print(f"  st2 prompt t{bases[0]}: {text}")

    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)
    new_st2 = rebuild_r00(rom, arm9, fname, ST2_TABLE, entries, cur,
                          {3: compressed})
    print(f"  st2.R00: {len(cur)} -> {len(new_st2)} bytes")


# ── mg3.R00 ch3: minigame banners (P5, 2026-06-11 audit) ───────────────
# Spec list @0x020EA02A: spec 5 = スタート! (160x64: t500 64x64 + t564 64x64 +
# t628 32x64) — white letters with light-blue interior stripes and dark-blue
# outline over a row-banded comet tail; spec 17 = 上の通りに置いているか
# チェック！ (256x32: t748/780/812/844, four 64x32) — blue ink on a 13/15
# dither pill body inside a red/bevel frame.  Everything else on the sheet is
# already EN or neutral (digits, miss!, Hit?, medallions).
MG3_TABLE = 0x020EA17C


START_PARTS = [(500, 8, 8, 0, 0), (564, 8, 8, 64, 0), (628, 4, 8, 128, 0)]


def draw_start_banner(tile_bytes, parts):
    """Redraw the orange スタート! sprite (160x64) as "START!".

    mg3 chunk 3 and mg4 chunk 2 hold the same sprite at the same tiles.
    Style transfer like the mg_rslt title cards: the whole canvas is wiped and
    "START!" drawn with the JP letters' cream->orange->red ramp, the original
    dark outline and the cream rim.  The comet-tail decoration is the accepted
    tradeoff.
    """
    W, H = 160, 64
    cv = [[0] * W for _ in range(H)]
    for t0, tw, th, dx, dy in parts:
        for i in range(tw * th):
            tx, ty = i % tw, i // tw
            for y in range(8):
                for x in range(0, 8, 2):
                    b = tile_bytes[(t0 + i) * 32 + y * 4 + x // 2]
                    cv[dy + ty * 8 + y][dx + tx * 8 + x] = b & 0xF
                    cv[dy + ty * 8 + y][dx + tx * 8 + x + 1] = (b >> 4) & 0xF
    pts = [(x, y) for y in range(H) for x in range(W) if cv[y][x] in (1, 15)]
    gcx = (min(x for x, _ in pts) + max(x for x, _ in pts) + 1) // 2 if pts else W // 2
    gcy = (min(y for _, y in pts) + max(y for _, y in pts) + 1) // 2 if pts else H // 2
    text = "START!"
    f = ImageFont.truetype(SCHED_OVAL_FONT_PATH, 30)
    bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
    tx = gcx - (bb[2] - bb[0]) // 2 - bb[0]
    ty = gcy - (bb[3] - bb[1]) // 2 - bb[1]
    fimg = Image.new("L", (W, H), 255)
    ImageDraw.Draw(fimg).text((tx, ty), text, fill=0, font=f)
    himg = Image.new("L", (W, H), 255)
    ImageDraw.Draw(himg).text((tx, ty), text, fill=0, font=f,
                              stroke_width=3, stroke_fill=0)
    rimg = Image.new("L", (W, H), 255)
    ImageDraw.Draw(rimg).text((tx, ty), text, fill=0, font=f,
                              stroke_width=5, stroke_fill=0)
    # cream->orange->red vertical ramp over the glyph rows (the JP letters'
    # look, palette: 15/14 creams, 11 peach, 8 salmon, 6 orange-red, 2 red)
    frows = [y for y in range(H)
             if any(fimg.getpixel((x, y)) < 128 for x in range(W))]
    fy0, fy1 = (min(frows), max(frows)) if frows else (0, H - 1)
    RAMP = [(0.40, 15), (0.55, 14), (0.70, 11), (0.82, 8), (0.92, 6), (1.01, 2)]
    for y in range(H):
        t = (y - fy0) / max(1, fy1 - fy0)
        fv = next((v for stop, v in RAMP if t < stop), 2)
        for x in range(W):
            if fimg.getpixel((x, y)) < 128:
                cv[y][x] = fv
            elif himg.getpixel((x, y)) < 128:
                cv[y][x] = 1            # thick dark outline
            elif rimg.getpixel((x, y)) < 128:
                cv[y][x] = 15           # outer cream rim (the JP halo)
            else:
                cv[y][x] = 0
    for t0, tw, th, dx, dy in parts:
        for i in range(tw * th):
            tx, ty = i % tw, i // tw
            for y in range(8):
                for x in range(0, 8, 2):
                    lo = cv[dy + ty * 8 + y][dx + tx * 8 + x] & 0xF
                    hi = cv[dy + ty * 8 + y][dx + tx * 8 + x + 1] & 0xF
                    tile_bytes[(t0 + i) * 32 + y * 4 + x // 2] = lo | (hi << 4)


def patch_mg3_banners(rom, arm9, orig_rom):
    fname = "bmp/mg3.R00"
    cur = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, MG3_TABLE, i) for i in range(251)]
    c_o, c_s = entries[3]
    ancg, _ = decode_lzss_blob(cur[c_o:c_o + c_s])
    tile_bytes = bytearray(ancg[8:])
    ancg_header = ancg[:8]

    def decode(parts):
        W = max(dx + tw * 8 for t0, tw, th, dx, dy in parts)
        H = max(dy + th * 8 for t0, tw, th, dx, dy in parts)
        cv = [[0] * W for _ in range(H)]
        for t0, tw, th, dx, dy in parts:
            for i in range(tw * th):
                tx, ty = i % tw, i // tw
                for y in range(8):
                    for x in range(0, 8, 2):
                        b = tile_bytes[(t0 + i) * 32 + y * 4 + x // 2]
                        cv[dy + ty * 8 + y][dx + tx * 8 + x] = b & 0xF
                        cv[dy + ty * 8 + y][dx + tx * 8 + x + 1] = (b >> 4) & 0xF
        return cv

    def encode(parts, cv):
        for t0, tw, th, dx, dy in parts:
            for i in range(tw * th):
                tx, ty = i % tw, i // tw
                for y in range(8):
                    for x in range(0, 8, 2):
                        lo = cv[dy + ty * 8 + y][dx + tx * 8 + x] & 0xF
                        hi = cv[dy + ty * 8 + y][dx + tx * 8 + x + 1] & 0xF
                        tile_bytes[(t0 + i) * 32 + y * 4 + x // 2] = \
                            lo | (hi << 4)

    def bbox_center(cv, cls):
        pts = [(x, y) for y, row in enumerate(cv)
               for x, v in enumerate(row) if v in cls]
        if not pts:
            return len(cv[0]) // 2, len(cv) // 2
        return ((min(x for x, _ in pts) + max(x for x, _ in pts) + 1) // 2,
                (min(y for _, y in pts) + max(y for _, y in pts) + 1) // 2)

    # ---- spec 17: instruction banner ----
    parts = [(748, 8, 4, 0, 0), (780, 8, 4, 64, 0),
             (812, 8, 4, 128, 0), (844, 8, 4, 192, 0)]
    cv = decode(parts)
    INK = {1, 2, 4, 5, 7, 8, 9, 11, 12}
    gcx, gcy = bbox_center(cv, INK)
    # dither parity from a clean interior patch (x24,y9)
    par = (24 + 9) % 2 if cv[9][24] == 13 else (24 + 9 + 1) % 2
    for y in range(9, 23):
        for x in range(24, 252):
            if cv[y][x] in INK:
                cv[y][x] = 13 if (x + y) % 2 == par else 15
    # centred on the window it is drawn in (x 24-251), not on the Japanese: a
    # longer line drawn from x 128 lost the C of "Check" (part 3 quick review)
    text = "Does it match the layout above?"
    f = ImageFont.truetype(FONT_PATH, 13)
    bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
    tx = (24 + 252) // 2 - (bb[2] - bb[0]) // 2 - bb[0]
    if tx + bb[0] < 26 or tx + bb[2] > 250:
        raise RuntimeError(f"mg3 banner: {text!r} does not fit x 24-251")
    ty = gcy - (bb[3] - bb[1]) // 2 - bb[1]
    fimg = Image.new("L", (256, 32), 255)
    ImageDraw.Draw(fimg).text((tx, ty), text, fill=0, font=f)
    for y in range(9, 23):
        for x in range(24, 252):
            if fimg.getpixel((x, y)) < 128:
                cv[y][x] = 1
    encode(parts, cv)
    print(f"  mg3 instruction banner: {text}")

    # ---- spec 5: START! banner ----
    draw_start_banner(tile_bytes, START_PARTS)
    print("  mg3 start banner: START!")

    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)
    new_data = rebuild_r00(rom, arm9, fname, MG3_TABLE, entries, cur,
                           {3: compressed})
    print(f"  mg3.R00: {len(cur):,} -> {len(new_data):,} bytes")


# ── mg1.R00 ch1/ch3: interview minigame text (P6, 2026-06-11 audit) ────
# OBJ clusters located by the ARM9 spec lists @0x020DF548 (ch1) and
# @0x020DF920 (ch3).  All are floating text on transparency:
#   ch1 (magenta pal): light-pink fill (12) + dark outline (1) + pink halo
#       (14) — three 128x64 "starting soon" banners + three 128x32 status
#       plates;
#   ch3 (blue pal): dark-blue ink (1) + white halo (15) — four 128x64
#       instruction cards + the (残り…問) questions-left frame (live counter renders
#       in the middle gap) + the スタート! banner (white->blue gradient
#       letters, dark outline, white rim — same treatment as mg3's START!).
MG1_TABLE = 0x020E0434
MG1_CH1_TEXT = [
    # (sprite parts, [(lines, center y)...])  parts: (t0, tw, th, dx, dy)
    ([(270, 8, 8, 0, 0), (334, 8, 8, 64, 0)],
     [("Interview", 16), ("starting soon", 44)]),
    ([(398, 8, 8, 0, 0), (462, 8, 8, 64, 0)],
     [("Memorizing", 16), ("starting soon", 44)]),
    ([(526, 8, 8, 0, 0), (590, 8, 8, 64, 0)],
     [("Sales pitch", 16), ("starting soon", 44)]),
    ([(654, 8, 4, 0, 0), (686, 8, 4, 64, 0)], [("Interviewing", 15)]),
    ([(718, 8, 4, 0, 0), (750, 8, 4, 64, 0)], [("Memorizing", 15)]),
    ([(782, 8, 4, 0, 0), (814, 8, 4, 64, 0)], [("Pitch lesson", 15)]),
]
MG1_CH3_TEXT = [
    ([(0, 8, 8, 0, 0), (64, 8, 8, 64, 0)],
     [("Prepare what the", 20), ("customer asks for.", 42)]),
    ([(128, 8, 8, 0, 0), (192, 8, 8, 64, 0)],
     [("Prepare what the", 20), ("customer wants.", 42)]),
    ([(256, 8, 8, 0, 0), (320, 8, 8, 64, 0)],
     [("Answer the makeup", 20), ("artist correctly.", 42)]),
    ([(384, 8, 8, 0, 0), (448, 8, 8, 64, 0)],
     [("Answer the", 12), ("cameraman", 31), ("correctly.", 50)]),
]


def patch_mg1_text(rom, arm9, orig_rom):
    fname = "bmp/mg1.R00"
    cur = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, MG1_TABLE, i) for i in range(606)]
    tiles = {}
    headers = {}
    for ci in (1, 3):
        o, s = entries[ci]
        dec, _ = decode_lzss_blob(cur[o:o + s])
        headers[ci] = dec[:8]
        tiles[ci] = bytearray(dec[8:])

    def encode(tb, parts, cv):
        for t0, tw, th, dx, dy in parts:
            for i in range(tw * th):
                tx, ty = i % tw, i // tw
                for y in range(8):
                    for x in range(0, 8, 2):
                        lo = cv[dy + ty * 8 + y][dx + tx * 8 + x] & 0xF
                        hi = cv[dy + ty * 8 + y][dx + tx * 8 + x + 1] & 0xF
                        tb[(t0 + i) * 32 + y * 4 + x // 2] = lo | (hi << 4)

    def render_lines(W, H, lines, size, fill, outline, halo, ow, hw):
        """Full-wipe canvas: per line draw fill/outline/halo, centered x."""
        cv = [[0] * W for _ in range(H)]
        f = ImageFont.truetype(SCHED_OVAL_FONT_PATH, size)
        fimg = Image.new("L", (W, H), 255)
        himg = Image.new("L", (W, H), 255)
        rimg = Image.new("L", (W, H), 255)
        for text, cy in lines:
            bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
                (0, 0), text, font=f)
            bb = _level(bb, f)
            tx = (W - (bb[2] - bb[0])) // 2 - bb[0]
            ty = cy - (bb[3] - bb[1]) // 2 - bb[1]
            ImageDraw.Draw(fimg).text((tx, ty), text, fill=0, font=f)
            ImageDraw.Draw(himg).text((tx, ty), text, fill=0, font=f,
                                      stroke_width=ow, stroke_fill=0)
            ImageDraw.Draw(rimg).text((tx, ty), text, fill=0, font=f,
                                      stroke_width=hw, stroke_fill=0)
        for y in range(H):
            for x in range(W):
                if fimg.getpixel((x, y)) < 128:
                    cv[y][x] = fill
                elif himg.getpixel((x, y)) < 128:
                    cv[y][x] = outline
                elif rimg.getpixel((x, y)) < 128:
                    cv[y][x] = halo
        return cv

    for parts, lines in MG1_CH1_TEXT:
        H = max(dy + th * 8 for _, tw, th, dx, dy in parts)
        size = 15 if H == 64 else 13
        cv = render_lines(128, H, lines, size, 12, 1, 14, 1, 3)
        encode(tiles[1], parts, cv)
        print(f"  mg1 ch1: {' / '.join(t for t, _ in lines)}")
    for parts, lines in MG1_CH3_TEXT:
        # no same-color stroke ring (ow=0): at size 12 it closed the letter
        # counters and the words melded into blobs
        cv = render_lines(128, 64, lines, 12, 1, 1, 15, 0, 2)
        encode(tiles[3], parts, cv)
        print(f"  mg1 ch3: {' / '.join(t for t, _ in lines)}")
    # (残り…問) "questions left": the live counter fills the gap at x 48-81, so
    # the word goes before it and reads "Left: 10" (part 3 review: "Questions
    # 10 left" read oddly and counted down to "Questions 0 left")
    cv = [[0] * 128 for _ in range(32)]
    f = ImageFont.truetype(find_font("arialnb.ttf"), 12)
    for text, x1 in [("Left:", 45)]:
        pen = ImageDraw.Draw(Image.new("L", (1, 1)))
        bb = pen.textbbox((0, 0), "Q", font=f)
        tb = pen.textbbox((0, 0), text, font=f)
        tx = x1 - tb[2]
        ty = 15 - (bb[3] - bb[1]) // 2 - bb[1]
        fimg = Image.new("L", (128, 32), 255)
        ImageDraw.Draw(fimg).text((tx, ty), text, fill=0, font=f)
        himg = Image.new("L", (128, 32), 255)
        ImageDraw.Draw(himg).text((tx, ty), text, fill=0, font=f,
                                  stroke_width=2, stroke_fill=0)
        for y in range(32):
            for x in range(128):
                if fimg.getpixel((x, y)) < 128:
                    cv[y][x] = 1
                elif himg.getpixel((x, y)) < 128 and cv[y][x] == 0:
                    cv[y][x] = 15
    encode(tiles[3], [(512, 8, 4, 0, 0), (544, 8, 4, 64, 0)], cv)
    print("  mg1 ch3: Left: ...")
    # スタート! banner: blue gradient ramp
    parts = [(1156, 8, 8, 0, 0), (1220, 8, 8, 64, 0), (1284, 4, 8, 128, 0)]
    W, H = 160, 64
    cvd = [[0] * W for _ in range(H)]
    for t0, tw, th, dx, dy in parts:
        for i in range(tw * th):
            tx, ty = i % tw, i // tw
            for y in range(8):
                for x in range(0, 8, 2):
                    b = tiles[3][(t0 + i) * 32 + y * 4 + x // 2]
                    cvd[dy + ty * 8 + y][dx + tx * 8 + x] = b & 0xF
                    cvd[dy + ty * 8 + y][dx + tx * 8 + x + 1] = (b >> 4) & 0xF
    pts = [(x, y) for y in range(H) for x in range(W) if cvd[y][x] in (1, 15)]
    gcx = (min(x for x, _ in pts) + max(x for x, _ in pts) + 1) // 2 \
        if pts else W // 2
    gcy = (min(y for _, y in pts) + max(y for _, y in pts) + 1) // 2 \
        if pts else H // 2
    text = "START!"
    f = ImageFont.truetype(SCHED_OVAL_FONT_PATH, 30)
    bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
    tx = gcx - (bb[2] - bb[0]) // 2 - bb[0]
    ty = gcy - (bb[3] - bb[1]) // 2 - bb[1]
    fimg = Image.new("L", (W, H), 255)
    ImageDraw.Draw(fimg).text((tx, ty), text, fill=0, font=f)
    himg = Image.new("L", (W, H), 255)
    ImageDraw.Draw(himg).text((tx, ty), text, fill=0, font=f,
                              stroke_width=3, stroke_fill=0)
    rimg = Image.new("L", (W, H), 255)
    ImageDraw.Draw(rimg).text((tx, ty), text, fill=0, font=f,
                              stroke_width=5, stroke_fill=0)
    frows = [y for y in range(H)
             if any(fimg.getpixel((x, y)) < 128 for x in range(W))]
    fy0, fy1 = (min(frows), max(frows)) if frows else (0, H - 1)
    RAMP = [(0.45, 15), (0.65, 14), (0.80, 12), (0.92, 10), (1.01, 8)]
    cv = [[0] * W for _ in range(H)]
    for y in range(H):
        t = (y - fy0) / max(1, fy1 - fy0)
        fv = next(v for stop, v in RAMP if t < stop) if t < 1.01 else 8
        for x in range(W):
            if fimg.getpixel((x, y)) < 128:
                cv[y][x] = fv
            elif himg.getpixel((x, y)) < 128:
                cv[y][x] = 1
            elif rimg.getpixel((x, y)) < 128:
                cv[y][x] = 15
    encode(tiles[3], parts, cv)
    print("  mg1 ch3: START!")

    comp = {ci: compress_with_header(bytes(headers[ci]) + bytes(tiles[ci]))
            for ci in (1, 3)}
    new_data = rebuild_r00(rom, arm9, fname, MG1_TABLE, entries, cur, comp)
    print(f"  mg1.R00: {len(cur):,} -> {len(new_data):,} bytes")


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
    # Block 7 (tiles 672-767) is NOT a button — it's a shared UI sprite
    # sheet (heart/music-note decorations + B/A button-prompt icons +
    # the two horizontal selection-indicator bars that move to show the
    # currently-hovered menu item). It contains NO kanji.  DO NOT add
    # an entry for block 7 here — patching it destroys the selection
    # indicator and the decorations (verified 2026-05-24).
]


def patch_title(rom, arm9, orig_rom):
    """Patch title.R00 menu buttons embedded in the 768-tile ANCG (chunk 2).

    Tiles 0-671 hold 7 button blocks of 96 tiles each (192x32 px), one
    per menu entry, using the 3-sprite OBJ layout.  Block 7 (tiles
    672-767) is a shared UI sprite sheet (decorations + B/A icons +
    selection-indicator bars) and is intentionally untouched.

    Surgical per-button approach (2026-05-24 upgrade): each button's
    kanji is removed using PER-ROW MODAL preservation within a tight
    central bbox.  The old shared-background-across-7-buttons approach
    incorrectly absorbed kanji strokes into the "background mode" (when
    multiple buttons had kanji at the same x,y), leaving visible ghosts.
    """
    from collections import Counter

    orig_arm9 = orig_rom.arm9
    orig_data = orig_rom.getFileByName("bmp/title.R00")
    entries = [read_chunk_entry(orig_arm9, TITLE_TABLE, i) for i in range(4)]

    c2_o, c2_s = entries[2]
    ancg, _ = decode_lzss_blob(bytes(orig_data[c2_o:c2_o + c2_s]))
    tile_bytes = bytearray(ancg[8:])
    ancg_header = ancg[:8]

    # Central kanji bbox: between the left arrow decoration (~x=0-30)
    # and right arrow decoration (~x=160-192).  All 7 buttons have JP
    # text within this band.
    KANJI_X0, KANJI_X1 = 32, 160
    KANJI_Y0, KANJI_Y1 = 4, 28

    f = ImageFont.truetype(FONT_PATH, 14)

    for tile_start, text in TITLE_LABELS:
        bi = tile_start // 96
        block_data = tile_bytes[bi * 96 * 32:(bi + 1) * 96 * 32]
        pixels = tiles_to_pixels(block_data, 96)

        # ── Per-row modal background, computed from STRIPE-ONLY zones ──
        # x=20-30 turns out to include arrow-shadow transition pixels
        # (values 8/9/10) on some rows, which break the stripe pattern
        # when used as modal.  Sample from x=34-46 and x=146-158 instead:
        # these are safely INSIDE the alternating-stripe band and PAST
        # the arrow decoration, so the modal value reliably equals the
        # stripe palette for that row (11 or 15 in block 0, varies per
        # block).
        bg_row = [0] * 32
        for y in range(32):
            side_vals = [pixels[y][x] for x in range(34, 46)]
            side_vals += [pixels[y][x] for x in range(146, 158)]
            if side_vals:
                bg_row[y] = Counter(side_vals).most_common(1)[0][0]

        # Clear kanji pixels: any pixel in the central bbox that differs
        # from the row's modal value gets replaced by the modal value.
        # This catches ALL palette indices (not just 1-10), so kanji
        # strokes in palettes 11-15 are no longer left behind.
        for y in range(KANJI_Y0, KANJI_Y1):
            bg = bg_row[y]
            for x in range(KANJI_X0, KANJI_X1):
                if pixels[y][x] == 0:
                    continue
                if pixels[y][x] != bg:
                    pixels[y][x] = bg

        # Render English text centered in the central bbox
        bw = KANJI_X1 - KANJI_X0
        bh = KANJI_Y1 - KANJI_Y0
        bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
            (0, 0), text, font=f)
        bb = _level(bb, f)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        tx = KANJI_X0 + (bw - tw) // 2 - bb[0]
        ty = KANJI_Y0 + (bh - th) // 2 - bb[1]

        edge_img = Image.new("L", (192, 32), 255)
        ImageDraw.Draw(edge_img).text((tx, ty), text, fill=0, font=f,
                                      stroke_width=3, stroke_fill=0)
        outline_img = Image.new("L", (192, 32), 255)
        ImageDraw.Draw(outline_img).text((tx, ty), text, fill=0, font=f,
                                         stroke_width=2, stroke_fill=0)
        fill_img = Image.new("L", (192, 32), 255)
        ImageDraw.Draw(fill_img).text((tx, ty), text, fill=0, font=f)

        for y in range(max(0, KANJI_Y0 - 2), min(32, KANJI_Y1 + 2)):
            for x in range(max(0, KANJI_X0 - 2), min(192, KANJI_X1 + 2)):
                if pixels[y][x] == 0:
                    continue
                if fill_img.getpixel((x, y)) < 128:
                    pixels[y][x] = 14
                elif outline_img.getpixel((x, y)) < 128:
                    pixels[y][x] = 6
                elif edge_img.getpixel((x, y)) < 128:
                    pixels[y][x] = 3

        new_block = pixels_to_tiles(pixels, 96)
        tile_bytes[bi * 96 * 32:(bi + 1) * 96 * 32] = new_block
        print(f"  title block[{bi}]: {text}")

    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)

    new_data = rebuild_r00(rom, arm9, "bmp/title.R00", TITLE_TABLE, entries,
                           orig_data, {2: compressed})
    print(f"  title.R00: {len(orig_data):,} -> {len(new_data):,} bytes")


# ── Shared embedded-label rebuild helper ───────────────────────────

# ── st3.R00 chunk 7: system menu buttons ──────────────────────────
# Layout verified via py-desmume + save state dump on 2026-05-23:
#   - Buttons are OBJ sprites on the SUB engine (system menu = bottom screen)
#   - Each large button = 3 sprites of 8x4 tiles, side-by-side (192x32 px)
#   - Back button = 8x4 + 4x4 + 1x4 sprites (104x32 px)
#   - 1D OBJ mapping with boundary multiplier 2: chunk-7 real-tile = OAM_tile*2
#   - Each sprite stores its tiles row-major (sprite_w tiles per row, 4 rows)
#
# Real tile ranges in chunk 7 (404 tiles total):
#   tiles 0-63    : L/R indicators and other non-button graphics
#   tiles 64-159  : Save     (sprites at tile starts 64, 96, 128)
#   tiles 160-255 : Options  (sprites at tile starts 160, 192, 224)
#   tiles 256-351 : Quit Game (sprites at tile starts 256, 288, 320)
#   tiles 352-403 : Back     (sprites at tile starts 352, 384, 400; widths 8/4/1)

ST3_TABLE = 0x020E97E4
ST3_ENTRIES = 63

# (label, sprite_starts, sprite_widths, font_size, text_x_range, text_y_range)
# text_x_range / text_y_range = tight (x, y) bounding box of the original
# Japanese text on each button, in canvas pixels.  Measured per-column
# from baseline chunk-7 tiles (see tools/detect_jp_bbox.py and
# tools/visualize_palette_indices.py).  Clearing + rendering happen only
# inside this rectangle so icons, decorative end caps, AND the button's
# horizontal outline strokes (top/middle/bottom white lines) stay intact.
# Canvas widths: 192 px (24 tiles) for Save/Options/Quit Game, 104 px
# (13 tiles) for Back; canvas height 32 px (4 tiles).
ST3_SYSMENU_BUTTONS = [
    # bbox (text_x_range × text_y_range) hand-marked by the user
    # 2026-05-25 — fills the kanji area between the per-button icon
    # (notebook / tool / door) and the right-side end-cap candy
    # decorations.  The horizontal extent comes straight from the user's
    # marked frame; the vertical extent is y ∈ [5, 25] — the maximum
    # band that sits strictly INSIDE the two white horizontal pill
    # outlines (white at y=3-4 and y=25-26).  Empirically tested in
    # game — narrower bbox left kanji peeking around the new English
    # glyphs.
    ("Save",      [64,  96,  128], [8, 8, 8], 14, (67, 124), (5, 25)),
    ("Options",   [160, 192, 224], [8, 8, 8], 14, (54, 137), (5, 25)),
    ("Quit Game", [256, 288, 320], [8, 8, 8], 14, (38, 141), (5, 25)),
    ("Back",      [352, 384, 400], [8, 4, 1], 14, (38, 76),  (11, 29)),
]


def _clear_and_render_sysmenu_button(tile_bytes, sprite_starts, sprite_widths,
                                     text, font_size, text_x_range,
                                     text_y_range, height_of=None):
    """Render text across a multi-sprite system menu button, preserving icons.

    Each sprite is `sprite_width x 4` tiles, stored row-major.  The sprites
    are concatenated horizontally to form one button canvas.  Only pixels
    inside the rectangle `text_x_range × text_y_range` are touched:
        - existing text-colored pixels (palette 1-5 / 13-15) get replaced
          by the per-row gradient mode
        - English text is rendered centered within the rectangle
    `height_of`: centre vertically as if this were the text, so that a word
    with a descender (Play) sits on the same line as one without (Back).
    Pixels outside the rectangle — icon, decorative end caps, and the
    horizontal outline/highlight strokes that run across the full width
    near the top and bottom of the button — are written back unchanged.
    """
    from collections import Counter

    h_tiles = 4
    h_px = h_tiles * 8
    total_w_tiles = sum(sprite_widths)
    w_px = total_w_tiles * 8
    tx_start, tx_end = text_x_range
    ty_start, ty_end = text_y_range

    # ── Read all sprites into one canvas ──────────────────────────
    pixels = [[0] * w_px for _ in range(h_px)]

    def tile_index_at(canvas_col, canvas_row):
        col_remaining = canvas_col
        for sprite_idx, sw in enumerate(sprite_widths):
            if col_remaining < sw:
                return sprite_starts[sprite_idx] + canvas_row * sw + col_remaining
            col_remaining -= sw
        return None

    for crow in range(h_tiles):
        for ccol in range(total_w_tiles):
            ti = tile_index_at(ccol, crow)
            if ti is None or ti * 32 + 32 > len(tile_bytes):
                continue
            for y in range(8):
                for x in range(0, 8, 2):
                    b = tile_bytes[ti * 32 + y * 4 + x // 2]
                    pixels[crow * 8 + y][ccol * 8 + x] = b & 0xF
                    pixels[crow * 8 + y][ccol * 8 + x + 1] = (b >> 4) & 0xF

    # ── Clear text pixels inside text_x_range × text_y_range only ──
    # SURGICAL UPGRADE 2026-05-24: sample per-row modal from a NARROW
    # BAND just OUTSIDE text_x_range (where the original kanji used to
    # be).  The previous "palette 6-12 anywhere on the row" approach
    # leaked kanji ghosts whenever the kanji ink happened to land in
    # that palette range.  The spatial restriction here is the same
    # idea as patch_r00_with_table's edge-column sampling, scaled down
    # for the tighter sysmenu canvas where the left/right edges hold
    # icon graphics that shouldn't be sampled as background.  We sample
    # up to 12 px on each side of the text rectangle, which lands
    # squarely inside the gradient stripe band for every sysmenu button
    # variant (Save / Options / Quit Game / Back / OK / shared Back).
    sample_left_start = max(0, tx_start - 12)
    sample_right_end = min(w_px, tx_end + 12)
    for y in range(ty_start, ty_end):
        vals = [pixels[y][x] for x in range(sample_left_start, tx_start)
                if pixels[y][x] != 0]
        vals += [pixels[y][x] for x in range(tx_end, sample_right_end)
                 if pixels[y][x] != 0]
        if vals:
            fill = Counter(vals).most_common(1)[0][0]
        else:
            grad_vals = [pixels[y][x] for x in range(w_px)
                         if 6 <= pixels[y][x] <= 12]
            fill = Counter(grad_vals).most_common(1)[0][0] if grad_vals else 7
        for x in range(tx_start, tx_end):
            v = pixels[y][x]
            if v != 0 and v != fill:
                pixels[y][x] = fill

    # ── Render English text centered in the rectangle ─────────────
    f = ImageFont.truetype(FONT_PATH, font_size)
    bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
    tw = bb[2] - bb[0]
    vb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), height_of or text, font=f)
    th = vb[3] - vb[1]
    region_w = tx_end - tx_start
    region_h = ty_end - ty_start
    tx = tx_start + (region_w - tw) // 2
    ty = ty_start + (region_h - th) // 2 - vb[1]

    fill_img = Image.new("L", (w_px, h_px), 255)
    ImageDraw.Draw(fill_img).text((tx, ty), text, fill=0, font=f)
    out_img = Image.new("L", (w_px, h_px), 255)
    ImageDraw.Draw(out_img).text((tx, ty), text, fill=0, font=f,
                                 stroke_width=1, stroke_fill=0)

    for y in range(ty_start, ty_end):
        for x in range(tx_start, tx_end):
            if pixels[y][x] == 0:
                continue
            if fill_img.getpixel((x, y)) < 128:
                pixels[y][x] = 14
            elif out_img.getpixel((x, y)) < 128:
                pixels[y][x] = 3

    # ── Write canvas back to per-sprite tile bytes ──────────────
    for crow in range(h_tiles):
        for ccol in range(total_w_tiles):
            ti = tile_index_at(ccol, crow)
            if ti is None or ti * 32 + 32 > len(tile_bytes):
                continue
            for y in range(8):
                for x in range(0, 8, 2):
                    lo = pixels[crow * 8 + y][ccol * 8 + x] & 0xF
                    hi = pixels[crow * 8 + y][ccol * 8 + x + 1] & 0xF
                    tile_bytes[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)


# ── Shared 戻る Back button across multiple R00 chunks ─────────────
# This 8+4+1 sprite Back graphic is loaded into sub OBJ VRAM by many
# sub-screens (Side Job, Job Manager sub-screens, item list, schedule,
# market, shop, note, st1, etc).  Verified 2026-05-23 by extracting
# its distinctive tile signature from live sub OBJ VRAM (Side Job
# screen) and searching every R00 chunk for matching bytes.
#
# Each entry: (file, ARM9 table addr, table count, chunk index, sprite_starts)
# sprite_starts are chunk-local tile indices for the 3 sprites that
# compose the Back button (sizes 8x4, 4x4, 1x4).  Computed by:
#   chunk_tile_of_distinctive_match = (match_offset - 8) / 32
#   sprite6_start = chunk_tile - 9   (distinctive tile is at sprite6 row1 col1)
SHARED_BACK_CHUNKS = [
    # loc_com.R00[1] is the confirmed source loaded into sub OBJ VRAM for
    # location-common sub-screens (Side Job verified 2026-05-23).
    # The other 7 chunks contain duplicate copies of the same Back graphic
    # for scenes that load them — they should all be patched too once we
    # confirm the loc_com fix actually works in-game.
    ("bmp/loc_com.R00",   0x020DE024, 111, 1, [192, 224, 240]),
    ("bmp/job.R00",       0x02081E40, 123, 2, [96,  128, 144]),
    ("bmp/st1.R00",       0x020E8CA0, 3,   1, [308, 340, 356]),
    ("bmp/note.R00",      0x0207E99C, 25,  4, [96,  128, 144]),
    ("bmp/shop.R00",      0x020810DC, 231, 4, [96,  128, 144]),
    ("bmp/note_chr.R00",  0x0207EAC8, 12,  1, [130, 162, 178]),
    ("bmp/item_list.R00", 0x0208078C, 230, 3, [128, 160, 176]),
    # Skipped: schedule.R00[4] has its own explicit Back patch (patch_schedule).
    # market.R00[4] IS the 8+4+1 layout (live sub-OAM 2026-06-09: Back at
    # [128,160,176] + 出店 Open Shop at [180,212,228]) but its pinstripe pill
    # art differs from the shared graphic, so patch_market renders it with
    # scene-measured geometry instead of this shared pass.
]


def patch_shared_back_button(rom, arm9, orig_rom):
    """Translate the shared 戻る Back button across SHARED_BACK_CHUNKS.

    Each chunk has the Back button at the same 8+4+1 sprite layout used
    by st3 sysmenu's Back, just at different chunk-local tile offsets.
    Reuses _clear_and_render_sysmenu_button for consistency with
    sysmenu Back rendering.
    """
    orig_arm9 = orig_rom.arm9
    for fname, table_addr, n_entries, chunk_idx, sprite_starts in SHARED_BACK_CHUNKS:
        # Read from rom (already patched by earlier steps) so we don't
        # clobber prior modifications to the same file.
        cur_data = bytes(rom.getFileByName(fname))
        entries = [read_chunk_entry(arm9, table_addr, i)
                   for i in range(n_entries)]
        c_o, c_s = entries[chunk_idx]
        ancg, _ = decode_lzss_blob(cur_data[c_o:c_o + c_s])
        tile_bytes = bytearray(ancg[8:])
        ancg_header = ancg[:8]

        # Match the st3 system-menu Back exactly: font 14 and y-range
        # (11, 29) (centre y=20, two px higher than the old (14, 30)),
        # so the shared in-game Back (Sleep, Hobby, etc.) reads the same
        # size and height as the System-menu Back.
        _clear_and_render_sysmenu_button(
            tile_bytes, sprite_starts, [8, 4, 1], "Back", 14,
            (38, 76), (11, 29))

        new_ancg = ancg_header + bytes(tile_bytes)
        compressed = compress_with_header(new_ancg)

        # Repack the R00 file.
        new_data = rebuild_r00(rom, arm9, fname, table_addr, entries,
                               cur_data, {chunk_idx: compressed})
        print(f"  shared back: {fname}[{chunk_idx}]: "
              f"{len(cur_data):,} -> {len(new_data):,} bytes")


# ── note_chr.R00 ch1: ページ page label (P2, 2026-06-11 audit) ─────────
# The notebook's page indicator, an OBJ cluster of two sprites (ARM9 spec
# list @0x0207EB28, spec 11): t88 4x2 (32x16) @(0,0) + t96 1x2 (8x16)
# @(32,0) = one 40x16 canvas.  The JP ページ is ink-1 strokes (+AA) inside
# a ~2px white (15) halo on transparency; "PAGE" is drawn the same way.
def _draw_page_label(tile_bytes, first):
    """ページ -> PAGE: a 32x16 and an 8x16 sprite from tile `first` on."""
    W, H = 40, 16
    text = "PAGE"
    f = ImageFont.truetype(SCHED_OVAL_FONT_PATH, 12)
    bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    tx = (W - tw) // 2 - bb[0]
    ty = (H - th) // 2 - bb[1]
    fimg = Image.new("L", (W, H), 255)
    ImageDraw.Draw(fimg).text((tx, ty), text, fill=0, font=f)
    himg = Image.new("L", (W, H), 255)
    ImageDraw.Draw(himg).text((tx, ty), text, fill=0, font=f,
                              stroke_width=2, stroke_fill=0)
    cv = [[0] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            if fimg.getpixel((x, y)) < 128:
                cv[y][x] = 1
            elif himg.getpixel((x, y)) < 128:
                cv[y][x] = 15
    for t0, tw_t, th_t, dx, dy in [(first, 4, 2, 0, 0), (first + 8, 1, 2, 32, 0)]:
        for i in range(tw_t * th_t):
            ti = t0 + i
            tcx, tcy = i % tw_t, i // tw_t
            for y in range(8):
                for x in range(0, 8, 2):
                    lo = cv[dy + tcy * 8 + y][dx + tcx * 8 + x] & 0xF
                    hi = cv[dy + tcy * 8 + y][dx + tcx * 8 + x + 1] & 0xF
                    tile_bytes[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)


def patch_notechr_page(rom, arm9, orig_rom):
    fname = "bmp/note_chr.R00"
    cur = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, 0x0207EAC8, i) for i in range(12)]
    c_o, c_s = entries[1]
    ancg, _ = decode_lzss_blob(cur[c_o:c_o + c_s])
    tile_bytes = bytearray(ancg[8:])
    ancg_header = ancg[:8]

    _draw_page_label(tile_bytes, 88)

    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)
    new_data = rebuild_r00(rom, arm9, fname, 0x0207EAC8, entries, cur,
                           {1: compressed})
    print(f"  note_chr PAGE label (t88-97): {len(cur):,} -> "
          f"{len(new_data):,} bytes")


# ── note_chr.R00 ch3-11: Character-Info bio pages (P8, 2026-06-11) ─────
# Nine section-blobs (pal/tiles/cell-dir, Ghidra FUN_0201d3ec), each ONE
# 32x24 cell = a full 256x192 8bpp screen: character art left, text panel
# right.  The JP text (name header + kanji full name + bio paragraph) is
# wiped by palette-LUMINANCE classes inside the fixed panel zone and
# BFS-inpainted from the surrounding page art, then the EN text is drawn
# with the page's own darkest/lightest indices.  Tile sections are rebuilt
# from scratch with dedup (each blob's tiles serve only its own cell).
# Writing-area zone. Measured across the 9 originals: per-page character
# art overlaps the panel up to x~132 (dark-count VARIES per page there),
# columns 134-138 are empty on EVERY page (the gap), and the JP kanji
# begin at x~140.  Everything left of 134 is per-page art and must never
# be touched by the template paste.
NOTECHR_BIO_ZONE = (134, 239, 10, 189)
NOTECHR_TEXT_X = 140          # JP kanji left margin — EN aligns here
NOTECHR_HEAD_CX = 178         # name header center = the underline's center
NOTECHR_BIOS = {
    # lines wrapped for the x140 kanji margin (max ~95px at 11pt; the
    # patcher refuses any line whose right edge passes x236)
    3: ("Nana", "(Nana Osaki)",
        ["Vocalist of the punk", "band BLAST. Came",
         "to Tokyo to make it", "big. Debuts after",
         "her romance with", "Ren of TRAPNEST",
         "comes out."]),
    4: ("Nobu", "(Nobuo Terashima)",
        ["BLAST's guitarist", "and songwriter.",
         "Heir to an old inn,", "he came to Tokyo",
         "for music. Honest", "to a fault and", "pure-hearted."]),
    5: ("Yasu", "(Yasushi Takagi)",
        ["BLAST's drummer", "and leader. Shaved",
         "head and shades,", "yet sensible and",
         "deeply trusted by", "everyone."]),
    6: ("Shin", "(Shinichi Okazaki)",
        ["BLAST's bassist, a", "boy wrapped in",
         "mystery. He looks", "up to Ren of", "TRAPNEST. His",
         "private life is", "troubled."]),
    7: ("Takumi", "(Takumi Ichinose)",
        ["TRAPNEST's", "bassist and leader.",
         "Cool on the", "surface, he",
         "believes only he", "can make Reira's", "voice shine."]),
    8: ("Ren", "(Ren Honjo)",
        ["TRAPNEST's", "guitarist and", "songwriter. Once",
         "BLAST's bassist,", "he was poached by",
         "TRAPNEST and", "moved to Tokyo.", "Nana's lover."]),
    9: ("Reira", "(Reira Serizawa)",
        ["TRAPNEST's", "vocalist and lyricist.",
         "A beauty with an", "angelic voice, and a",
         "childlike side she", "never outgrew."]),
    10: ("Naoki", "(Naoki Fujieda)",
         ["TRAPNEST's", "drummer. Met",
          "Takumi back in", "junior high.",
          "Cheerful and", "endlessly chatty.",
          "Hates anything", "dull."]),
    11: ("Hachi", "(Nana Komatsu)",
         ["Came to Tokyo", "after a boyfriend,",
          "and met Nana.", "Room 707 made",
          "them best friends.", "A bright,",
          "love-prone,", "ordinary girl."]),
}


def patch_notechr_bios(rom, arm9, orig_rom):
    from collections import Counter, deque
    fname = "bmp/note_chr.R00"
    cur = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, 0x0207EAC8, i) for i in range(12)]
    new_chunks = {}

    # ---- panel background TEMPLATE: per-pixel vote across the 9 ORIGINAL
    # pages.  The panel art (cream paper + sakura watermark + dashed rules)
    # is identical on every page while the JP text differs, so the mode of
    # PAPER-LIKE candidates reconstructs the background.  Paper-like =
    # light (luma>=120) AND warm (r-b>=16): JP ink is dark, its anti-alias
    # neutral gray — both get dropped from the vote.
    orig_data = bytes(orig_rom.getFileByName(fname))
    orig_a9 = bytearray(orig_rom.arm9)

    def _page_rgb(ci):
        o, s = read_chunk_entry(orig_a9, 0x0207EAC8, ci)
        blob = decode_lzss_blob(orig_data[o:o + s])[0]
        sec_p = struct.unpack("<I", blob[0:4])[0] * 4
        sec_t = struct.unpack("<I", blob[4:8])[0] * 4
        sec_m = struct.unpack("<I", blob[8:12])[0] * 4
        p_a, p_sw = struct.unpack("<II", blob[sec_p:sec_p + 8])
        praw = blob[sec_p + (p_a + 1) * 4: sec_p + p_sw * 4]
        pp = []
        for c in range(len(praw) // 2):
            v = struct.unpack("<H", praw[c * 2:c * 2 + 2])[0]
            pp.append(((v & 31) << 3, ((v >> 5) & 31) << 3,
                       ((v >> 10) & 31) << 3))
        t_a, t_sw = struct.unpack("<II", blob[sec_t:sec_t + 8])
        tr = blob[sec_t + (t_a + 1) * 4: sec_t + t_sw * 4]
        cell = sec_m + struct.unpack("<I", blob[sec_m:sec_m + 4])[0] * 4 + 4
        cw, chh = struct.unpack("<HH", blob[cell:cell + 4])
        es = struct.unpack(f"<{cw*chh}H",
                           blob[cell + 4:cell + 4 + cw * chh * 2])
        rgb = [[(0, 0, 0)] * (cw * 8) for _ in range(chh * 8)]
        for k, e in enumerate(es):
            tn, hf, vf = e & 0x3FF, e >> 10 & 1, e >> 11 & 1
            td = tr[tn * 64:(tn + 1) * 64]
            tx, ty = k % cw, k // cw
            for y in range(8):
                for x in range(8):
                    dx = (7 - x) if hf else x
                    dy = (7 - y) if vf else y
                    rgb[ty * 8 + dy][tx * 8 + dx] = pp[td[y * 8 + x]]
        return rgb

    TX0, TX1, TY0, TY1 = 134, 242, 8, 190
    _pages = [_page_rgb(ci) for ci in sorted(NOTECHR_BIOS)]
    tpl = {}
    for y in range(TY0, TY1):
        for x in range(TX0, TX1):
            cands = [p[y][x] for p in _pages]
            pool = [c for c in cands
                    if 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2] >= 120
                    and c[0] - c[2] >= 16]
            if pool:
                tpl[(y, x)] = Counter(pool).most_common(1)[0][0]
    # the few pixels inked on ALL pages resolve from their nearest neighbor
    dq = deque(tpl)
    while dq:
        y, x = dq.popleft()
        for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if TY0 <= ny < TY1 and TX0 <= nx < TX1 and (ny, nx) not in tpl:
                tpl[(ny, nx)] = tpl[(y, x)]
                dq.append((ny, nx))

    # SECOND PASS: the vote still leaks ink anti-alias where several pages
    # inked the same spot — those ghosts are WARM-GRAY (green > blue, the
    # ink picked up the paper's warmth) while every legit panel color is
    # pink (blue >= green: flowers, rules, bands) or bright cream.  The
    # page is vertically periodic every 16px (the rule pitch), so ghost
    # pixels are resampled from the same rule-phase above/below.
    def _ghosty(c):
        return (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2] < 228
                and c[1] > c[2] + 4)

    # only right of the kanji margin: the panel's left-edge drop shadow
    # (x134-137) is warm-gray too and must NOT be eaten (it tore into
    # dashes when the pass covered it)
    for (y, x) in [k for k, c in tpl.items()
                   if _ghosty(c) and k[1] >= NOTECHR_TEXT_X]:
        cands = [tpl[(y + dy, x)] for dy in (-16, 16, -32, 32, -48, 48,
                                             -64, 64)
                 if (y + dy, x) in tpl and not _ghosty(tpl[(y + dy, x)])]
        if cands:
            paper = [c for c in cands
                     if 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2] >= 228]
            tpl[(y, x)] = paper[0] if paper else cands[0]

    for ci, (name, fullname, lines) in sorted(NOTECHR_BIOS.items()):
        o, s = entries[ci]
        blob = bytearray(decode_lzss_blob(cur[o:o + s])[0])
        sec_t = struct.unpack("<I", blob[4:8])[0] * 4
        sec_m = struct.unpack("<I", blob[8:12])[0] * 4
        sec_p = struct.unpack("<I", blob[0:4])[0] * 4
        p_a, p_sw = struct.unpack("<II", blob[sec_p:sec_p + 8])
        praw = blob[sec_p + (p_a + 1) * 4: sec_p + p_sw * 4]
        pal = []
        for c in range(len(praw) // 2):
            v = struct.unpack("<H", praw[c * 2:c * 2 + 2])[0]
            pal.append(((v & 31) << 3, ((v >> 5) & 31) << 3,
                        ((v >> 10) & 31) << 3))
        t_a, t_sw = struct.unpack("<II", blob[sec_t:sec_t + 8])
        tdata = sec_t + (t_a + 1) * 4
        traw = blob[tdata:sec_t + t_sw * 4]
        cell = sec_m + struct.unpack("<I", blob[sec_m:sec_m + 4])[0] * 4 + 4
        w, h = struct.unpack("<HH", blob[cell:cell + 4])
        eoff = cell + 4
        ents = list(struct.unpack(f"<{w*h}H", blob[eoff:eoff + w * h * 2]))
        cv = [[0] * (w * 8) for _ in range(h * 8)]
        for k, e in enumerate(ents):
            tn, hf, vf = e & 0x3FF, e >> 10 & 1, e >> 11 & 1
            td = traw[tn * 64:(tn + 1) * 64]
            tx, ty = k % w, k // w
            for y in range(8):
                for x in range(8):
                    dx = (7 - x) if hf else x
                    dy = (7 - y) if vf else y
                    cv[ty * 8 + dy][tx * 8 + dx] = td[y * 8 + x]

        def luma(i):
            r, g, b = pal[i]
            return 0.299 * r + 0.587 * g + 0.114 * b

        x0, x1, y0, y1 = NOTECHR_BIO_ZONE
        zone_hist = Counter(cv[y][x] for y in range(y0, y1)
                            for x in range(x0, x1))
        ink_i = min((i for i in zone_hist if zone_hist[i] > 40), key=luma)
        # paste the reconstructed panel template (restores the flower
        # watermark and the dashed ruled lines); template RGB -> this
        # page's palette index (exact match first, else nearest)
        rgb2idx = {}
        for i, c in enumerate(pal):
            rgb2idx.setdefault(c, i)

        def to_idx(c):
            if c not in rgb2idx:
                rgb2idx[c] = min(range(len(pal)), key=lambda k: sum(
                    (a - b) ** 2 for a, b in zip(pal[k], c)))
            return rgb2idx[c]

        for (y, x), c in tpl.items():
            cv[y][x] = to_idx(c)
        # draw EN: header centered in the top band, full name and bio lines
        # centered with their BASELINES on the dashed rules (template
        # measurement: heavy rule y31, dashed rules y47 then every 16px)
        W, H = w * 8, h * 8
        dimg = Image.new("L", (W, H), 255)
        fh = ImageFont.truetype(SCHED_OVAL_FONT_PATH, 16)
        bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
            (0, 0), name, font=fh)
        ImageDraw.Draw(dimg).text(
            (NOTECHR_HEAD_CX - (bb[2] - bb[0]) // 2 - bb[0],
             18 - (bb[3] - bb[1]) // 2 - bb[1]), name, fill=0, font=fh)
        fs = ImageFont.truetype(FONT_PATH, 11)
        ascent, _descent = fs.getmetrics()
        RULES = (47, 63, 79, 95, 111, 127, 143, 159, 175)
        # body text LEFT-aligned exactly at the JP kanji margin
        for li, line in enumerate([fullname] + lines):
            bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
                (0, 0), line, font=fs)
            if NOTECHR_TEXT_X + (bb[2] - bb[0]) > 236:
                raise RuntimeError(
                    f"note_chr ch{ci}: line too wide for margin: {line!r}")
            ImageDraw.Draw(dimg).text(
                (NOTECHR_TEXT_X - bb[0], RULES[li] - ascent),
                line, fill=0, font=fs)
        # threshold 160 (not 128): at 10px the anti-aliased bowls of 'a'/'e'
        # lose pixels at 128 and misread (the critic caught 'and'->'end')
        for y in range(y0, y1):
            for x in range(x0, x1):
                if dimg.getpixel((x, y)) < 160:
                    cv[y][x] = ink_i
        # re-encode: fresh tile section with dedup (this cell owns all tiles)
        new_tiles = []
        seen = {}
        for k in range(w * h):
            tx, ty = k % w, k // w
            tb = bytes(cv[ty * 8 + y][tx * 8 + x]
                       for y in range(8) for x in range(8))
            if tb not in seen:
                seen[tb] = len(new_tiles)
                new_tiles.append(tb)
            ents[k] = seen[tb] | (ents[k] & 0xF000)
        if len(new_tiles) > 1023:
            raise RuntimeError(f"note_chr ch{ci}: {len(new_tiles)} tiles")
        new_t_sw = (tdata - sec_t + len(new_tiles) * 64) // 4
        out = bytearray(blob[:sec_t])
        out += struct.pack("<II", t_a, new_t_sw)
        out += blob[sec_t + 8:tdata]
        out += b"".join(new_tiles)
        new_sec_m = len(out)
        tail = bytearray(blob[sec_m:])
        rel = eoff - sec_m
        tail[rel:rel + w * h * 2] = struct.pack(f"<{w*h}H", *ents)
        out += tail
        out[8:12] = struct.pack("<I", new_sec_m // 4)
        new_chunks[ci] = compress_with_header(bytes(out))
        print(f"  note_chr ch{ci}: {name} ({len(traw)//64} -> "
              f"{len(new_tiles)} tiles)")

    new_data = rebuild_r00(rom, arm9, fname, 0x0207EAC8, entries, cur,
                           new_chunks)
    print(f"  note_chr.R00: {len(cur):,} -> {len(new_data):,} bytes")


# ── sn_bg.R00 ch31-70: minigame rules pages and title cards ───────────
SNBG_TABLE = 0x0207419C
SNBG_ENTRIES = 126
MG4_TABLE = 0x020EB244


def patch_mg_guides(rom, arm9, orig_rom):
    """Draw mg_guide_labels.tsv onto the 20 rules pages and 20 title cards."""
    import csv
    fname = "bmp/sn_bg.R00"
    cur = bytes(rom.getFileByName(fname))
    orig = orig_rom.getFileByName(fname)
    entries = [read_chunk_entry(arm9, SNBG_TABLE, i) for i in range(SNBG_ENTRIES)]
    decs = {}
    for ci in (*GUIDE_CHUNKS, *SCENES.values()):
        o, sz = read_chunk_entry(orig_rom.arm9, SNBG_TABLE, ci)
        decs[ci] = decode_lzss_blob(bytes(orig[o:o + sz]))[0]
    o, sz = read_chunk_entry(orig_rom.arm9, MG1_TABLE, 0)
    plaid = decode_lzss_blob(bytes(orig_rom.getFileByName("bmp/mg1.R00")[o:o + sz]))[0]
    items = {}
    for name, ci in item_chunks():
        data = orig_rom.getFileByName(f"bmp/{name}.R00")
        table = {"mg3": MG3_TABLE, "mg4": MG4_TABLE}[name]
        spans = [read_chunk_entry(orig_rom.arm9, table, ci + i) for i in (0, 1)]
        items[name, ci] = tuple(decode_lzss_blob(bytes(data[o:o + n]))[0] for o, n in spans)
    with open(DATA_DIR / "mg_guide_labels.tsv", encoding="utf-8") as fh:
        rows = {int(r["chunk"]): r
                for r in csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE)}
    pages = {ci: decs.pop(ci) for ci in GUIDE_CHUNKS}
    blobs = render_guides(pages, plaid, decs, items, rows)
    new = rebuild_r00(rom, arm9, fname, SNBG_TABLE, entries, cur,
                      {ci: compress_with_header(b) for ci, b in blobs.items()})
    print(f"  {len(blobs)} minigame pages: {len(cur):,} -> {len(new):,} bytes")


def patch_word_cards(rom, arm9, orig_rom):
    """The word cards of the Proofreading minigame (see word_cards.py)."""
    from word_cards import FIRST_CHUNK, draw_word, load_words
    fname = "bmp/mg3.R00"
    cur = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, MG3_TABLE, i) for i in range(251)]

    def chunk(i):
        o, s = entries[i]
        return decode_lzss_blob(cur[o:o + s])[0]

    new = {}
    for n, text in load_words().items():
        i = FIRST_CHUNK + 2 * n
        new[i] = compress_with_header(draw_word(chunk(i), chunk(i + 1), text))
    data = rebuild_r00(rom, arm9, fname, MG3_TABLE, entries, cur, new)
    print(f"  {len(new)} word cards: {len(cur):,} -> {len(data):,} bytes")


# endsel.R00 chunk 0: the ending choice's 決定 button.  Frame list at ARM9
# 0x020EBB50: a 104x24 button of 32x16 sprites (tiles 0, 8, 16) and an 8x16
# (24) on top, 32x8 sprites (26, 30, 34) and an 8x8 (38) below; tiles 40-55
# are the 32x32 cursor (the next frame).  Part 3 review: still 決定.
ENDSEL_OK_PARTS = [(0, 4, 2, 0, 0), (8, 4, 2, 32, 0), (16, 4, 2, 64, 0), (24, 1, 2, 96, 0),
                   (26, 4, 1, 0, 16), (30, 4, 1, 32, 16), (34, 4, 1, 64, 16), (38, 1, 1, 96, 16)]
ENDSEL_OK_TEXT_BOX = (24, 61, 4, 20)    # x0, x1, y0, y1 of 決定 (and its halo)


def _draw_endsel_ok(tiles):
    """決定 -> "OK": the kanji become their row's stripe (9 / d), then dark
    letters like the Japanese ones, centred where they were."""
    px = [[0] * 104 for _ in range(24)]

    def each():
        for t0, tw, th, dx, dy in ENDSEL_OK_PARTS:
            for i in range(tw * th):
                for y in range(8):
                    for x in range(8):
                        yield t0 + i, x, y, dx + i % tw * 8 + x, dy + i // tw * 8 + y

    for t, x, y, cx, cy in each():
        px[cy][cx] = tiles[t * 32 + y * 4 + x // 2] >> 4 * (x & 1) & 15
    x0, x1, y0, y1 = ENDSEL_OK_TEXT_BOX
    for y in range(y0, y1):
        stripe = px[y][10]                  # clear of the lettering on every row
        for x in range(x0, x1):
            px[y][x] = stripe
    f = ImageFont.truetype(SCHED_OVAL_FONT_PATH, 13)
    bb = _level(ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), "OK", font=f), f)
    tx = round((x0 + x1) / 2 - (bb[2] - bb[0]) / 2) - bb[0]
    ty = round((y0 + y1) / 2 - (bb[3] - bb[1]) / 2) - bb[1]
    img = Image.new("L", (104, 24), 0)
    ImageDraw.Draw(img).text((tx, ty), "OK", font=f, fill=255)
    for y in range(24):
        for x in range(104):
            if img.getpixel((x, y)) >= 128:
                px[y][x] = 1
    for t, x, y, cx, cy in each():
        o, sh = t * 32 + y * 4 + x // 2, 4 * (x & 1)
        tiles[o] = tiles[o] & ~(15 << sh) & 255 | px[cy][cx] << sh


def patch_leftover_labels(rom, arm9, orig_rom):
    """Item name cards and the few labels no table reaches (see leftover_labels.py)."""
    import leftover_labels as ll

    def edit(fname, changes):
        table, count = R00_CHUNK_TABLES[fname]
        cur = bytes(rom.getFileByName(fname))
        entries = [read_chunk_entry(arm9, table, i) for i in range(count)]
        new = {}
        for i, fn in changes.items():
            o, s = entries[i]
            new[i] = compress_with_header(fn(decode_lzss_blob(cur[o:o + s])[0]))
        rebuild_r00(rom, arm9, fname, table, entries, cur, new)
        print(f"  {fname}: {len(new)} chunks")

    def on_tiles(draw):
        def fn(dec):
            tiles = bytearray(dec[8:])
            draw(tiles)
            return dec[:8] + bytes(tiles)
        return fn

    def pills(system, quit_starts=None):
        def draw(tiles):
            _render_lr_pill(tiles, system, "System", 27, 92, 14, 2, 31, 90)
            _render_lr_pill(tiles, system + 48, "Notebook", 4, 66, 13, 1, 4, 64)
            if quit_starts:
                # 辞める runs to x 79: the wipe must reach past it (part 3 review)
                _clear_and_render_sysmenu_button(tiles, quit_starts, [8, 4, 1], "Quit", 14,
                                                 (38, 82), (11, 29))
        return on_tiles(draw)

    shop = bytes(orig_rom.getFileByName("bmp/shop.R00"))
    spans = [read_chunk_entry(orig_rom.arm9, R00_CHUNK_TABLES["bmp/shop.R00"][0], i)
             for i in range(7, 7 + ll.ITEM_COUNT)]
    names = ll.load_item_names([decode_lzss_blob(shop[o:o + s])[0] for o, s in spans])
    edit("bmp/item.R00", {ll.ITEM_FIRST + i: (lambda dec, text=text: ll.draw_item_card(dec, text))
                          for i, text in names.items()})
    edit("bmp/loc_com.R00", {1: pills(96, [244, 276, 292])})
    edit("bmp/shop.R00", {4: pills(200)})
    edit("bmp/map.R00", {5: on_tiles(ll.draw_badge)})
    edit("bmp/endsel.R00", {0: on_tiles(_draw_endsel_ok)})
    edit("bmp/mg_rslt.R00", {0: on_tiles(ll.draw_result_times)})
    edit("bmp/item_list.R00", {i: (lambda dec, text=text: ll.draw_list_header(dec, text))
                               for i, text in ll.HEADERS.items()})
    import print_labels as pl
    edit("bmp/Flash_data.R00", {pl.LOGO_CHUNK: pl.draw_animation_logo})
    edit("bmp/mg1.R00", {i: on_tiles(lambda tiles, n=n: pl.draw_question(tiles, n))
                         for i, n in pl.QUESTION_CHUNKS.items()})
    edit("bmp/sn_bg.R00", {
        **{k: (lambda dec, v=v: pl.redraw(dec, v)) for k, v in pl.PICTURES.items()},
        **{k: (lambda dec, v=v: pl.redraw(dec, v, pl.CARD_MAX_TILES))
           for k, v in pl.CARD_ITEMS.items()}})


def patch_album_bubble(rom, arm9, orig_rom):
    """The speech bubble on the Album screen (see word_cards.py)."""
    from word_cards import ALBUM_CHUNK, draw_album_bubble
    fname = "bmp/sn_bg.R00"
    cur = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, SNBG_TABLE, i) for i in range(SNBG_ENTRIES)]
    o, s = entries[ALBUM_CHUNK]
    new = compress_with_header(draw_album_bubble(decode_lzss_blob(cur[o:o + s])[0]))
    data = rebuild_r00(rom, arm9, fname, SNBG_TABLE, entries, cur, {ALBUM_CHUNK: new})
    print(f"  album bubble: {len(cur):,} -> {len(data):,} bytes")


def _redraw_chunks(rom, arm9, fname, table, n, redraw):
    """Rebuild a file with redraw[chunk](decoded chunk) in place of those chunks."""
    cur = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, table, i) for i in range(n)]
    new = {}
    for ci, draw in redraw.items():
        o, s = entries[ci]
        dec = decode_lzss_blob(cur[o:o + s])[0]
        out = draw(dec)
        new[ci] = compress_with_header(out)
    data = rebuild_r00(rom, arm9, fname, table, entries, cur, new)
    print(f"  {fname} chunks {sorted(new)}: {len(cur):,} -> {len(data):,} bytes")


def patch_profile_labels(rom, arm9, orig_rom):
    """Profile page of the System menu: field labels and date (see bg_labels.py)."""
    from bg_labels import DATE_MAGIC, draw_date_sprites, draw_profile
    data = []

    def sheet(dec):
        out, block = draw_date_sprites(dec)
        data.append(block)
        return out

    _redraw_chunks(rom, arm9, "bmp/st3.R00", ST3_TABLE, ST3_ENTRIES, {0: draw_profile, 2: sheet})
    pos = bytes(arm9).find(DATE_MAGIC)
    if pos < 0 or bytes(arm9).find(DATE_MAGIC, pos + 1) >= 0:
        raise RuntimeError("profile date: Hook 10 data block not found once in ARM9 "
                           "(rerun build_boot_hook.py and build_patched_rom.py)")
    arm9[pos:pos + len(data[0])] = data[0]


def patch_title_tagline(rom, arm9, orig_rom):
    from bg_labels import draw_tagline
    _redraw_chunks(rom, arm9, "bmp/title.R00", TITLE_TABLE, 4, {0: draw_tagline})


def patch_sevens_rank(rom, arm9, orig_rom):
    """The player's placement at the end of Sevens: 1位 -> 1st, and so on."""
    from bg_labels import RANKS, draw_rank
    _redraw_chunks(rom, arm9, "bmp/mg0.R00", MG0_TABLE, 19,
                   {ci: (lambda dec, s=s: draw_rank(dec, s)) for ci, s in RANKS.items()})


# ── Shared 決定 OK / Confirm button across multiple R00 chunks ────────
# Same 8+4+1 sprite layout as the shared Back button, used as the
# confirm/OK button paired with Back on scenes like character creation,
# job acceptance, etc.  Verified 2026-05-23 by extracting its
# distinctive tile signature from live sub OBJ VRAM on the character
# creation screen (slot 2) and searching every R00 chunk for matches.
# In the chunks where both Back and 決定 exist, 決定 lives 52 tiles
# (one button's worth) AFTER Back.
SHARED_OK_CHUNKS = [
    ("bmp/st1.R00", 0x020E8CA0, 3,   1, [360, 392, 408]),
    ("bmp/job.R00", 0x02081E40, 123, 2, [200, 232, 248]),
    # schedule.R00[4] also matches the signature but is already covered by
    # patch_schedule, which renders Back/OK with _render_calendar_button on
    # the OAM-derived 8+4+1 sprite starts (SCHEDULE_BUTTONS).
]

# ── Scene-specific A-button labels ──────────────────────────────────
# Unlike the shared Back/OK (same text everywhere), the A button has
# different text per scene: 連絡する (Apply) on job listings, 購入
# (Buy) in shops.  Each entry follows the same 8+4+1 sprite layout.
# Discovered via MAIN OAM on S1 (2026-05-24): sprites at Y=159 X=144+
# with tiles 74/90/98, same chunk as the shared Back (job.R00[2]).
SCENE_A_BUTTONS = [
    # (file, table, n_entries, chunk_idx, sprite_starts, text,
    #  clear tx0,tx1,ty0,ty1, sample_xs, cx, cy) — same 8+4+1 x 4h pill as the
    #  calendar OK: [A] icon on the RIGHT (x78-100), JP on the LEFT. sample_xs
    #  are the pure pill gap between the JP and the icon (per-row stripe colour).
    ("bmp/job.R00", 0x02081E40, 123, 2, [148, 180, 196], "Apply",
     6, 74, 4, 28, [74, 75, 76], 42, 20),
    ("bmp/shop.R00", 0x020810DC, 231, 4, [148, 180, 196], "Buy",
     6, 74, 4, 28, [74, 75, 76], 42, 20),
]

# Schedule tall vertical "oval" buttons (4w×8h = 32×64 px each, single
# sprite) on the Change Shift screen.  PITFALL: a LIVE main-OAM trace
# (x=228, y=11/71/131, boundary 1 -> real tile = OAM_tile*2) shows the
# DISPLAYED ovals are at chunk-4 tiles 252/284/316, NOT the 260/292/324
# an earlier signature search assumed.  Rendering into 260/292/324 left
# the visible ovals' kanji intact AND bled EN text into them (the
# "butchered" look).  The oval is a blue ramp (sub-OBJ pal 5): idx 12 is
# the light-lavender outer RING (keep), idx 1 navy is the darkest, idx 15
# white.  We keep the ring, flat-fill the interior with idx 1 (navy, the
# oval's own dark centre) to erase the vertical kanji, and render plain
# white(15) horizontal EN centred in the oval body (no outline).  The dark
# fill gives the white text high contrast so it stays legible at this small
# size — a lighter interior fill washed the words out.
SCHEDULE_TALL_BUTTONS = [
    # (chunk_tile_start, text)
    (252, "Back"),    # 戻る
    (284, "Quit"),    # 辞める
    (316, "OK"),      # 決定
]
SCHED_OVAL_RING = 12      # light-lavender outer ring (preserve)
SCHED_OVAL_FILL = 1       # navy (#4038e0): the letters' outline
SCHED_OVAL_WHITE = 15     # text fill (plain white, no outline)
SCHED_OVAL_FONT = 9       # bigger than before's font-8 try: white text reads
                          # clearly on the navy fill and still fits the oval
# Arial REGULAR disintegrates at 9px — the lowercase "i" of "Quit" rendered as
# 0 px (invisible) and "u"/"k" were too thin, so words looked half-missing.
# Arial BOLD has enough stroke mass that every glyph survives at this size.
SCHED_OVAL_FONT_PATH = find_font("arialbd.ttf")


def patch_shared_ok_button(rom, arm9, orig_rom):
    """Translate the shared 決定 OK button across SHARED_OK_CHUNKS.

    Same algorithm as patch_shared_back_button — see that function's
    docstring for details.  Uses "OK" (short, fits any button width).
    """
    for fname, table_addr, n_entries, chunk_idx, sprite_starts in SHARED_OK_CHUNKS:
        cur_data = bytes(rom.getFileByName(fname))
        entries = [read_chunk_entry(arm9, table_addr, i)
                   for i in range(n_entries)]
        c_o, c_s = entries[chunk_idx]
        ancg, _ = decode_lzss_blob(cur_data[c_o:c_o + c_s])
        tile_bytes = bytearray(ancg[8:])
        ancg_header = ancg[:8]

        # The OK button has the [A] icon on the RIGHT (x82-102), so the
        # text lives in the LEFT pill (interior x4-80).  Use the calendar
        # renderer (explicit pure-stripe sample columns) instead of the
        # sysmenu band-sampler: the latter sampled x80-92 to the right of
        # the text and pulled the [A] icon's border colour into the modal,
        # destroying the stripes and clipping the blue accent.  Clear span
        # x18-70 erases 決定; cx=42 centres "OK" with equal ~29px margins
        # in the pill (the same balance value as the Apply/Buy A-buttons),
        # fill=14/outline=3 to match the Back button on this screen.
        _render_calendar_button(
            tile_bytes, sprite_starts, "OK", 14,
            18, 70, 4, 28, [8, 12, 16, 68, 72], cx=42, cy=20,
            white_idx=14, outline_idx=3)

        new_ancg = ancg_header + bytes(tile_bytes)
        compressed = compress_with_header(new_ancg)

        new_data = rebuild_r00(rom, arm9, fname, table_addr, entries,
                               cur_data, {chunk_idx: compressed})
        print(f"  shared OK: {fname}[{chunk_idx}]: "
              f"{len(cur_data):,} -> {len(new_data):,} bytes")


def patch_schedule_tall_buttons(rom, arm9, orig_rom):
    """Patch the 3 tall vertical buttons (Back/Quit/OK) on the schedule screen.

    These live in job.R00[2] tiles 260/292/324, each 4w×8h (32×64 px).
    Original JP text is vertical (stacked chars); we render horizontal EN
    centered in the button area.
    """
    from collections import Counter
    fname = "bmp/job.R00"
    table_addr = 0x02081E40
    chunk_idx = 2

    cur_data = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, table_addr, i) for i in range(123)]
    c_o, c_s = entries[chunk_idx]
    ancg, _ = decode_lzss_blob(cur_data[c_o:c_o + c_s])
    tile_bytes = bytearray(ancg[8:])
    ancg_header = ancg[:8]

    W_T, H_T = 4, 8   # 32×64 px sprite
    canvas_w, canvas_h = W_T * 8, H_T * 8

    for tile_start, en_text in SCHEDULE_TALL_BUTTONS:
        canvas = [[0] * canvas_w for _ in range(canvas_h)]
        for T in range(W_T * H_T):
            ti = tile_start + T
            tc, tr = T % W_T, T // W_T
            cx, cy = tc * 8, tr * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    b = tile_bytes[ti * 32 + y * 4 + x // 2]
                    canvas[cy + y][cx + x] = b & 0xF
                    canvas[cy + y][cx + x + 1] = (b >> 4) & 0xF

        # Rebuild the interior with the oval's own shading (part 3 review:
        # it used to be flat navy).  Per row, inside the lavender ring the
        # original steps in from the ring to a medium-blue centre (5): after
        # a 2-pixel ring b-8-6, after a 3-pixel ring 9-7-6 (the clean ends of
        # every oval show both).
        for y in range(canvas_h):
            ring_cols = [x for x in range(canvas_w)
                         if canvas[y][x] == SCHED_OVAL_RING]
            if not ring_cols:
                continue
            lo, hi = min(ring_cols), max(ring_cols)
            li = lo
            while li <= hi and canvas[y][li] == SCHED_OVAL_RING:
                li += 1
            ri = hi
            while ri >= li and canvas[y][ri] == SCHED_OVAL_RING:
                ri -= 1
            if li > ri:
                continue
            steps = {False: (11, 8, 6), True: (9, 7, 6)}
            left = steps[li - lo >= 3]
            right = steps[hi - ri >= 3]
            for x in range(li, ri + 1):
                d_l, d_r = x - li, ri - x
                if d_l < 3 and d_l <= d_r:
                    canvas[y][x] = left[d_l]
                elif d_r < 3:
                    canvas[y][x] = right[d_r]
                else:
                    canvas[y][x] = 5

        # White letters with the navy outline of the Japanese ones, Arial
        # Bold (regular lost thin strokes at 9 px); the ring is never drawn on.
        # the widest font whose letters and outline keep a pixel clear of the
        # ring (part 3 quick review: "Back" and "Quit" touched it in Arial Bold 9)
        def clear_of_ring(img):
            return not any(img.getpixel((x, y)) < 128
                           and any(canvas[y + dy][x + dx] == SCHED_OVAL_RING
                                   for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                                   if 0 <= y + dy < canvas_h and 0 <= x + dx < canvas_w)
                           for y in range(canvas_h) for x in range(canvas_w))

        for font_path, size in ((SCHED_OVAL_FONT_PATH, SCHED_OVAL_FONT),
                                (find_font("arialnb.ttf"), 10), (find_font("arialnb.ttf"), 9)):
            f = ImageFont.truetype(font_path, size)
            bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), en_text, font=f)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            tx = (canvas_w - tw) // 2 - bb[0]
            ty = (canvas_h - th) // 2 - bb[1]
            fill_img = Image.new("L", (canvas_w, canvas_h), 255)
            ImageDraw.Draw(fill_img).text((tx, ty), en_text, fill=0, font=f)
            out_img = Image.new("L", (canvas_w, canvas_h), 255)
            ImageDraw.Draw(out_img).text((tx, ty), en_text, fill=0, font=f,
                                         stroke_width=1, stroke_fill=0)
            if clear_of_ring(out_img):
                break
        else:
            raise RuntimeError(f"schedule oval {en_text!r} touches the ring in every font")
        for y in range(canvas_h):
            for x in range(canvas_w):
                if canvas[y][x] in (0, SCHED_OVAL_RING):
                    continue
                if fill_img.getpixel((x, y)) < 128:
                    canvas[y][x] = SCHED_OVAL_WHITE
                elif out_img.getpixel((x, y)) < 128:
                    canvas[y][x] = SCHED_OVAL_FILL

        for T in range(W_T * H_T):
            ti = tile_start + T
            tc, tr = T % W_T, T // W_T
            cx, cy = tc * 8, tr * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    lo = canvas[cy + y][cx + x] & 0xF
                    hi = canvas[cy + y][cx + x + 1] & 0xF
                    tile_bytes[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)

    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)
    new_data = rebuild_r00(rom, arm9, fname, table_addr, entries, cur_data,
                           {chunk_idx: compressed})
    print(f"  schedule tall buttons: Back/Quit/OK in {fname}[{chunk_idx}]: "
          f"{len(cur_data):,} -> {len(new_data):,} bytes")


def patch_scene_a_buttons(rom, arm9, orig_rom):
    """Translate scene-specific A-button labels (Apply, Buy) in the clean
    white-fill + dark-outline calendar-button style."""
    for (fname, table_addr, n_entries, chunk_idx, sprite_starts, text,
         tx0, tx1, ty0, ty1, sample_xs, cx, cy) in SCENE_A_BUTTONS:
        cur_data = bytes(rom.getFileByName(fname))
        entries = [read_chunk_entry(arm9, table_addr, i)
                   for i in range(n_entries)]
        c_o, c_s = entries[chunk_idx]
        ancg, _ = decode_lzss_blob(cur_data[c_o:c_o + c_s])
        tile_bytes = bytearray(ancg[8:])
        ancg_header = ancg[:8]

        _render_calendar_button(tile_bytes, sprite_starts, text, 14,
                                tx0, tx1, ty0, ty1, sample_xs, cx=cx, cy=cy)

        new_ancg = ancg_header + bytes(tile_bytes)
        compressed = compress_with_header(new_ancg)

        new_data = rebuild_r00(rom, arm9, fname, table_addr, entries,
                               cur_data, {chunk_idx: compressed})
        print(f"  A-button '{text}': {fname}[{chunk_idx}]: "
              f"{len(cur_data):,} -> {len(new_data):,} bytes")


# ── Map screen L "システム" overlay (map.R00 chunk 29) ──────────────
# This is the highlight/text-overlay layer of the map-screen L button
# label. Underlying button frame lives in map.R00[3]; chunk 29 holds
# ONLY the JP-glyph stencil (palette 3 in-game).  Discovered via
# BizHawk MCP live-VRAM analysis 2026-05-23 on save state slot 6.
#
# Layout: chunk 29 = 64 tiles = two 8x4 sprites side-by-side, 128x32 px.
# Sprite at chunk tile 0 and chunk tile 32, each 8x4 row-major.
# JP text "システム" occupies tight bbox (24, 103) × (11, 30) measured
# directly from the chunk's tile data.

MAP_TABLE = 0x02066580
MAP_L_OVERLAY_CHUNK = 29


def patch_map_L_overlay(rom, arm9, orig_rom):
    """Patch L "システム" → "System" overlay in map.R00[29].

    Different from patch_shared_back_button: chunk 29 is an OVERLAY
    layer (palette 3) where the non-text pixels are transparent (index
    0), NOT a button gradient.  So the clear is a simple zero-fill of
    the JP text bbox; the new English text is drawn as palette-3
    strokes (fill index 14, outline index 3).
    """
    cur_data = bytes(rom.getFileByName("bmp/map.R00"))
    entries = [read_chunk_entry(arm9, MAP_TABLE, i) for i in range(48)]
    c_o, c_s = entries[MAP_L_OVERLAY_CHUNK]
    ancg, _ = decode_lzss_blob(cur_data[c_o:c_o + c_s])
    tile_bytes = bytearray(ancg[8:])
    ancg_header = ancg[:8]

    # Build 128x32 canvas: two 8x4 sprites side-by-side, row-major.
    W_PX, H_PX = 128, 32
    pixels = [[0] * W_PX for _ in range(H_PX)]
    sprite_starts = [0, 32]  # chunk-tile starts for the 2 sprites
    for sprite_idx, start_tile in enumerate(sprite_starts):
        for row in range(4):
            for col in range(8):
                ti = start_tile + row * 8 + col
                for y in range(8):
                    for x in range(0, 8, 2):
                        b = tile_bytes[ti * 32 + y * 4 + x // 2]
                        cx = sprite_idx * 64 + col * 8 + x
                        cy = row * 8 + y
                        pixels[cy][cx] = b & 0xF
                        pixels[cy][cx + 1] = (b >> 4) & 0xF

    # SURGICAL clear: only the measured JP text bbox.
    TX_START, TX_END = 24, 103
    TY_START, TY_END = 11, 30
    for y in range(TY_START, TY_END):
        for x in range(TX_START, TX_END):
            pixels[y][x] = 0

    # Render "System" centered in the clear rect.
    text = "System"
    fsize = 12
    f = ImageFont.truetype(FONT_PATH, fsize)
    bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    region_w = TX_END - TX_START
    region_h = TY_END - TY_START
    tx = TX_START + (region_w - tw) // 2
    ty = TY_START + (region_h - th) // 2 - bb[1]

    fill_img = Image.new("L", (W_PX, H_PX), 255)
    ImageDraw.Draw(fill_img).text((tx, ty), text, fill=0, font=f)
    out_img = Image.new("L", (W_PX, H_PX), 255)
    ImageDraw.Draw(out_img).text((tx, ty), text, fill=0, font=f,
                                 stroke_width=1, stroke_fill=0)

    for y in range(TY_START, TY_END):
        for x in range(TX_START, TX_END):
            if fill_img.getpixel((x, y)) < 128:
                pixels[y][x] = 14  # white fill
            elif out_img.getpixel((x, y)) < 128:
                pixels[y][x] = 3   # dark outline

    # Write canvas back to tile bytes.
    for sprite_idx, start_tile in enumerate(sprite_starts):
        for row in range(4):
            for col in range(8):
                ti = start_tile + row * 8 + col
                for y in range(8):
                    for x in range(0, 8, 2):
                        cx = sprite_idx * 64 + col * 8 + x
                        cy = row * 8 + y
                        lo = pixels[cy][cx] & 0xF
                        hi = pixels[cy][cx + 1] & 0xF
                        tile_bytes[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)

    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)

    new_data = rebuild_r00(rom, arm9, "bmp/map.R00", MAP_TABLE, entries,
                           cur_data, {MAP_L_OVERLAY_CHUNK: compressed})
    print(f"  map L overlay: {text}  ({len(cur_data):,} -> {len(new_data):,} bytes)")


# ── Map screen UI buttons in map.R00[5] ────────────────────────────────
# Discovered 2026-05-24 via offline tile inspection.  Chunk 5 holds
# multiple map-screen UI buttons including Back (B + 部屋に戻る) and
# Move (A + 移動).  Each button is an 8w × 4h sprite (64×32 px = 32
# tiles, stored row-major).
#
# Within each 64×32 px button:
#   - X ~0-17: B/A button-prompt icon (PRESERVE)
#   - X ~18-63, Y ~3-28: JP text area (replace with English)
#   - Outer button frame (top + bottom strips, side ribbons): PRESERVE
MAP_UI_CHUNK = 5
# Tile ranges confirmed via live OAM on slot 3 (2026-05-24):
#   Move: SUB OAM sprites 5/6/7, tiles 48/64/72, real 96/128/144
#   Back: SUB OAM sprites 8/9/10, tiles 76/92/100, real 152/184/200
# Each sprite group has varying widths (8w+4w+Nw tiles, h=4).
MAP_UI_BUTTONS = [
    # (en_text, chunk_tile_start, sprite_specs, font_size, keep_left, keep_right,
    #  tight, style, ty_range, icon_side, residue_x, ty_offset, outline)
    # keep_left/right are pixel ranges left untouched so the L/R/A/B icons
    # and pill end decorations stay intact.
    # style="legacy" preserves the gradient stripes via palette 6-12.
    # style="option" matches the Cancel/Save look: clears every non-fill
    # pixel in the text bbox using a per-row modal sampled from just
    # outside the bbox, then draws white English text.  ty_range is the
    # vertical clear extent and text-centering range.
    # icon_side: "left" → skip the left side of the modal sample window
    # (the per-button [L]/[B] glyph would otherwise hijack the modal
    # with its white+dark pixels).  "right" → skip the right side, for
    # buttons with [R]/[A] on the right.  "none" → sample both sides.
    # System and Notebook are each composed of TWO sprites side by side
    # (8×4 left + 4×4 right = 96×32) so the option-style cleanup can
    # wipe the full katakana label across both halves.
    # residue_x: how many px past the bbox to scan for stray kanji ink.
    # System/Notebook need 14 because the JP katakana bleeds past keep_R/L.
    # Move/Back residue zones are pill-cap decoration (no kanji bleed),
    # so 0 disables the scan and avoids clearing the vertical border line.
    # ty_offset: signed px nudge applied after vertical centering.
    # All four buttons use -4 to compensate for the ~4 px bottom-crop on
    # the map screen display (the dominant use case for these tiles).
    # outline: True = white fill (idx 15) + dark-navy outline (idx 1).
    # System/Notebook get an outline so the label reads on both screens
    # (the "What to do" screen and the map screen share the same tiles but
    # can load different sub-palettes, so explicit outline ensures legibility).
    # System / Notebook are handled by MAP_LR_PILLS below (shared renderer).
    ("Move",     96,  [(8, 4), (4, 4), (2, 4)],       14,  8, 80, False, "option", (5, 27), "right",  0, -4, True),
    ("Back",     152, [(8, 4), (4, 4), (1, 4)],       14, 26, 96, False, "option", (5, 27), "left",   0, -4, True),
]

# Map L/R System/Notebook pills — the SAME 96x32 pill as the osyare/scenario_chr
# labels but stored 8 px higher (kanji band y5-18, dashed line y19), so they
# go through the shared `_render_lr_pill` with ink_y0/ink_y1 offset.
#   (text, main_start, keep_L, keep_R, font, ty_nudge, sample_x0, sample_x1,
#    ink_y0, ink_y1)
MAP_LR_PILLS = [
    # ty_nudge pushes the label down level with the other screens (System 2,
    # Notebook 1; the map pill's dashed line at y19 caps how far it can go).
    ("System",   0,  24, 86, 14, 2, 24, 86, 1, 19),  # keep_L>18 clears the L badge
    ("Notebook", 48,  4, 74, 13, 1,  4, 74, 1, 19),  # keep_R<77 excludes the R badge
]


def patch_map_ui_buttons(rom, arm9, orig_rom):
    """Patch map.R00 chunk 5 — L (System), R (Notebook), Move, Back.

    Each button is rendered into a per-row-modal canvas that preserves
    the pill gradient.  Read the chunk tile data from the ORIGINAL ROM
    (not the cumulative patched input) so that re-running this patcher
    can't accumulate stale text fragments in tile regions outside the
    new English text bbox.
    """
    orig_arm9 = orig_rom.arm9
    orig_data = bytes(orig_rom.getFileByName("bmp/map.R00"))
    orig_entries = [read_chunk_entry(orig_arm9, MAP_TABLE, i)
                    for i in range(48)]
    oc_o, oc_s = orig_entries[MAP_UI_CHUNK]
    orig_ancg, _ = decode_lzss_blob(orig_data[oc_o:oc_o + oc_s])
    ancg_header = orig_ancg[:8]
    tile_bytes = bytearray(orig_ancg[8:])

    cur_data = bytes(rom.getFileByName("bmp/map.R00"))
    entries = [read_chunk_entry(arm9, MAP_TABLE, i) for i in range(48)]

    from collections import Counter

    # System / Notebook L/R pills via the shared renderer (clean kanji-bbox
    # erase, same look as the Fashion/HUD pills, offset 8 px up for the map
    # pill geometry).
    for text, ms, kL, kR, fs, tyn, sx0, sx1, iy0, iy1 in MAP_LR_PILLS:
        _render_lr_pill(tile_bytes, ms, text, kL, kR, fs, tyn, sx0, sx1,
                        ink_y0=iy0, ink_y1=iy1)
        print(f"  map L/R: {text}")

    for en_text, tile_start, sprite_specs, font_size, keep_L, keep_R, tight, style, ty_range, icon_side, residue_x, ty_offset, outline in MAP_UI_BUTTONS:
        canvas_w = sum(w * 8 for w, _ in sprite_specs)
        canvas_h = sprite_specs[0][1] * 8
        canvas = [[0] * canvas_w for _ in range(canvas_h)]

        # Build canvas from multi-sprite row-major tiles.
        cur_tile = tile_start
        cur_x = 0
        for w_t, h_t in sprite_specs:
            n_tiles = w_t * h_t
            for T in range(n_tiles):
                ti = cur_tile + T
                tc, tr = T % w_t, T // w_t
                cx, cy = cur_x + tc * 8, tr * 8
                for y in range(8):
                    for x in range(0, 8, 2):
                        b = tile_bytes[ti * 32 + y * 4 + x // 2]
                        canvas[cy + y][cx + x] = b & 0xF
                        canvas[cy + y][cx + x + 1] = (b >> 4) & 0xF
            cur_tile += n_tiles
            cur_x += w_t * 8

        if style == "option":
            # Cancel/Save-style cleanup: per-row modal sampled from a
            # narrow band JUST OUTSIDE text_x_range, then every pixel
            # inside the bbox that doesn't already match the fill gets
            # replaced.  Renders the English label as a single dark
            # colour (palette 1) centred inside the bbox.
            TX_START, TX_END = keep_L, keep_R
            TY_START, TY_END = ty_range
            sample_left_start = max(0, TX_START - 12)
            sample_right_end = min(canvas_w, TX_END + 12)
            # Sample modal per-row from the band just outside the bbox.
            # icon_side suppresses the half adjacent to the [L]/[R]/[A]/[B]
            # icon — that side would otherwise contribute the icon's
            # white outline + glyph pixels to the modal, leaving a
            # visible light band under the English label.  Palette 15
            # (pure white) is also skipped on the surviving side as a
            # belt-and-braces filter.
            sample_l = icon_side != "left"
            sample_r = icon_side != "right"
            row_fills = {}  # y -> chosen fill index (None if skipped)
            for y in range(TY_START, TY_END):
                vals = []
                if sample_l:
                    vals += [canvas[y][x] for x in range(sample_left_start, TX_START)
                             if canvas[y][x] != 0 and canvas[y][x] != 15]
                if sample_r:
                    vals += [canvas[y][x] for x in range(TX_END, sample_right_end)
                             if canvas[y][x] != 0 and canvas[y][x] != 15]
                if not vals:
                    # No usable samples — typically a row dominated by
                    # the white pill outline (palette 15) or transparent
                    # space.  Skip clearing this row so the existing
                    # outline / decoration survives unchanged.
                    row_fills[y] = None
                    continue
                fill = Counter(vals).most_common(1)[0][0]
                row_fills[y] = fill
                for x in range(TX_START, TX_END):
                    v = canvas[y][x]
                    # Fill ALL pixels that don't already match (including
                    # transparent idx-0 gaps between original kanji strokes).
                    # This makes the pill body fully opaque so the underlying
                    # BG layer can't bleed through on either screen.
                    if v != fill:
                        canvas[y][x] = fill

            # Second pass: clear residual kanji ink that lives just past
            # the bbox (e.g., the right end of the original katakana
            # extending into the cap-adjacent area).  Only touches dark
            # palette indices 1-3 in rows where actual text glyphs sat,
            # so the bottom rim (palettes 1, 2, 4 at y=20-22) and the
            # cap outline (palette 15) stay intact.
            RESIDUE_X = residue_x  # per-button: 14 for System/Notebook, 0 for Move/Back
            KANJI_Y0, KANJI_Y1 = 8, 20  # rows where text glyph appears
            for y in range(max(TY_START, KANJI_Y0), min(TY_END, KANJI_Y1)):
                fill = row_fills.get(y)
                if fill is None:
                    continue
                # Right residue zone: clear any pixel that is not
                # transparent (0), white outline (15), or the fill
                # colour.  Using a broad condition rather than a hard-
                # coded ink-index set so residue at any palette index
                # (anti-aliasing, secondary strokes, etc.) is caught.
                if sample_r:
                    for x in range(TX_END, min(canvas_w, TX_END + RESIDUE_X)):
                        v = canvas[y][x]
                        if v != 0 and v != 15 and v != fill:
                            canvas[y][x] = fill
                # Left residue zone (mirror case for buttons with icon
                # on the right)
                if sample_l:
                    for x in range(max(0, TX_START - RESIDUE_X), TX_START):
                        v = canvas[y][x]
                        if v != 0 and v != 15 and v != fill:
                            canvas[y][x] = fill

            f = ImageFont.truetype(FONT_PATH, font_size)
            bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
                (0, 0), en_text, font=f)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            tx = TX_START + ((TX_END - TX_START) - tw) // 2 - bb[0]
            # The in-game map UI button display crops the bottom of the
            # 32-px canvas slightly, so the label needs a few px upward
            # offset to look vertically centred on screen.
            ty = TY_START + ((TY_END - TY_START) - th) // 2 - bb[1] + ty_offset

            img = Image.new("L", (canvas_w, canvas_h), 255)
            ImageDraw.Draw(img).text((tx, ty), en_text, fill=0, font=f)
            if outline:
                out_img = Image.new("L", (canvas_w, canvas_h), 255)
                ImageDraw.Draw(out_img).text(
                    (tx, ty), en_text, fill=0, font=f,
                    stroke_width=1, stroke_fill=0)
            for y in range(TY_START, TY_END):
                for x in range(TX_START, TX_END):
                    if img.getpixel((x, y)) < 128:
                        canvas[y][x] = 15  # white fill
                    elif outline and out_img.getpixel((x, y)) < 128:
                        canvas[y][x] = 1   # dark-navy outline
        else:
            # Legacy style for System / Notebook tabs.
            # Per-row modal sampled from palette 6-12 (pink-pill
            # gradient).  Rows with no gradient pixels (top/bottom
            # yellow borders, blank rows above and below the pill) are
            # left untouched so the pill frame is preserved.
            bg_row = [0] * canvas_h
            for y in range(canvas_h):
                grad = [canvas[y][x] for x in range(canvas_w)
                        if 6 <= canvas[y][x] <= 12]
                if grad:
                    bg_row[y] = Counter(grad).most_common(1)[0][0]
                else:
                    bg_row[y] = 0

            text_w = keep_R - keep_L
            f = ImageFont.truetype(FONT_PATH, font_size)
            bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
                (0, 0), en_text, font=f)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            tx = keep_L + (text_w - tw) // 2 - bb[0]
            ty = canvas_h // 2 - th // 2 - bb[1] - 3

            if tight:
                text_left = max(keep_L, tx + bb[0] - 2)
                text_right = min(keep_R, tx + bb[0] + tw + 2)
                text_top = max(0, ty + bb[1] - 1)
                text_bot = min(canvas_h, ty + bb[1] + th + 1)
            else:
                text_left, text_right = keep_L, keep_R
                text_top, text_bot = 0, canvas_h

            for y in range(text_top, text_bot):
                if bg_row[y] == 0:
                    continue
                for x in range(text_left, text_right):
                    v = canvas[y][x]
                    if v == 0:
                        continue
                    if 6 <= v <= 12:
                        continue
                    canvas[y][x] = bg_row[y]

            fill_img = Image.new("L", (canvas_w, canvas_h), 255)
            ImageDraw.Draw(fill_img).text((tx, ty), en_text, fill=0, font=f)
            out_img = Image.new("L", (canvas_w, canvas_h), 255)
            ImageDraw.Draw(out_img).text((tx, ty), en_text, fill=0, font=f,
                                         stroke_width=1, stroke_fill=0)
            edge_img = Image.new("L", (canvas_w, canvas_h), 255)
            ImageDraw.Draw(edge_img).text((tx, ty), en_text, fill=0, font=f,
                                          stroke_width=2, stroke_fill=0)

            for y in range(text_top, text_bot):
                if bg_row[y] == 0:
                    continue
                for x in range(text_left, text_right):
                    if canvas[y][x] == 0:
                        continue
                    if fill_img.getpixel((x, y)) < 128:
                        canvas[y][x] = 14
                    elif out_img.getpixel((x, y)) < 128:
                        canvas[y][x] = 6
                    elif edge_img.getpixel((x, y)) < 128:
                        canvas[y][x] = 3

        # Write canvas back to chunk tile bytes.
        cur_tile = tile_start
        cur_x = 0
        for w_t, h_t in sprite_specs:
            n_tiles = w_t * h_t
            for T in range(n_tiles):
                ti = cur_tile + T
                tc, tr = T % w_t, T // w_t
                cx, cy = cur_x + tc * 8, tr * 8
                for y in range(8):
                    for x in range(0, 8, 2):
                        lo = canvas[cy + y][cx + x] & 0xF
                        hi = canvas[cy + y][cx + x + 1] & 0xF
                        tile_bytes[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)
            cur_tile += n_tiles
            cur_x += w_t * 8

    # Repack chunk + rewrite file (chunk 5 size may change after re-compress).
    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)

    new_data = rebuild_r00(rom, arm9, "bmp/map.R00", MAP_TABLE, entries,
                           cur_data, {MAP_UI_CHUNK: compressed})
    print(f"  map UI buttons: Back + Move  ({len(cur_data):,} -> {len(new_data):,} bytes)")


# ── st3.R00 yes/no dialogs (multiple chunks, same structure) ─────────
YESNO_DIALOG_CHUNKS = {
    59: {  # Save-overwrite confirmation
        "upper": [
            ("Continue save data exists.", 24, 36),
            ("Saving in System menu",      38, 50),
            ("will overwrite. Proceed?",   52, 63),
        ],
    },
    57: {  # "Quit game and return to the main menu?"
        "upper": [
            ("Quit game and",            28, 42),
            # extend the clear to y58 — the original kanji's bottom serifs
            # reach y58 and showed as faint yellow dots under this line.
            ("return to the main menu?",  44, 59),
        ],
    },
    27: {  # Saving in progress (288-tile, no buttons)
        "upper": [
            ("Saving...",               24, 38),
            ("Don't remove the",        40, 52),
            ("DS card.",                 54, 63),
        ],
        "no_buttons": True,
    },
    29: {  # Loading in progress (288-tile, no buttons)
        "upper": [
            ("Loading...",              24, 38),
            ("Don't remove the",        40, 52),
            ("DS card.",                 54, 63),
        ],
        "no_buttons": True,
    },
    31: {  # Loaded data corrupted (288-tile, no buttons)
        "upper": [
            ("Loaded data is",          28, 42),
            ("corrupted.",              44, 58),
        ],
        "no_buttons": True,
    },
    35: {  # Cannot read data
        "upper": [
            ("Cannot read data.",        24, 38),
            ("Power off and",            40, 52),
            ("reinsert card.",           54, 63),
        ],
        "no_buttons": True,
    },
    37: {  # Cannot read options
        "upper": [
            ("Cannot read options.",     24, 38),
            ("Power off and",            40, 52),
            ("reinsert card.",           54, 63),
        ],
        "no_buttons": True,
    },
    39: {  # No save data
        "upper": [
            ("No save data found.",      32, 52),
        ],
        "no_buttons": True,
    },
    41: {  # Save failed (power off variant)
        "upper": [
            ("Save failed.",             24, 38),
            ("Power off and",            40, 52),
            ("reinsert card.",           54, 63),
        ],
        "no_buttons": True,
    },
    45: {  # Options not saved
        "upper": [
            ("Options data",             28, 42),
            ("not saved.",               44, 58),
        ],
        "no_buttons": True,
    },
    51: {  # Save complete
        "upper": [
            ("Save complete.",           32, 52),
        ],
        "no_buttons": True,
    },
    55: {  # Load complete
        "upper": [
            ("Load complete.",           32, 52),
        ],
        "no_buttons": True,
    },
    33: {  # Save failed
        "upper": [
            ("Save failed.",      28, 42),
            ("Try again?",        44, 58),
        ],
    },
    43: {  # Load failed
        "upper": [
            ("Load failed.",      28, 42),
            ("Try again?",        44, 58),
        ],
    },
    47: {  # Save this data?
        "upper": [
            ("Save this data?",   24, 58),
        ],
    },
    49: {  # Overwrite save data
        "upper": [
            ("Overwrite save data.", 28, 42),
            ("Save?",                44, 58),
        ],
    },
    53: {  # Load this data?
        "upper": [
            ("Load this data?",   24, 58),
        ],
    },
    61: {  # Different game save exists
        "upper": [
            ("Save from a different", 24, 36),
            ("game exists.",           38, 50),
            ("Overwrite?",             52, 63),
        ],
    },
}
YESNO_DIALOG_CHUNK = 59  # kept for backward compat
YESNO_BG_PALETTE_IDX = 14   # mint interior fill of the dialog box
YESNO_TEXT_PALETTE_IDX = 1  # dark-brown glyph color — the game's own text
                            # ink in this palette (idx 0 is OBJ-transparent
                            # and rendered the English text invisible, idx 1
                            # is the darkest opaque colour, lum 60)


def patch_yesno_dialog(rom, arm9, orig_rom):
    """Patch st3.R00 chunk 59 — yes/no save-overwrite dialog.

    Chunk layout (9352 B = 8-byte ANCG header + 292 tiles):
      tiles   0- 63: sprite idx 1 (upper-left  64x64) — left  of dialog
      tiles  64-127: sprite idx 2 (upper-mid   64x64) — middle, has "!" icon
      tiles 128-191: sprite idx 3 (upper-right 64x64) — right of dialog
      tiles 192-223: sprite idx 4 (lower-left  64x32) — 'は' + box corner
      tiles 224-255: sprite idx 5 (lower-mid   64x32) — 'い ... い'
      tiles 256-287: sprite idx 6 (lower-right 64x32) — 'いえ' + corner
      tiles 288-291: sprite idx 0 (arrow       16x16) — selection cursor

    Upper 3 sprites form a 192x64 canvas with 3 lines of JP question text
    + an "!" alert icon. Lower 3 sprites form a 192x32 canvas with the
    はい / いいえ buttons. Patch translates all 5 text elements to
    English while leaving the "!" icon and dialog box frame intact.
    """
    cur_data = bytes(rom.getFileByName("bmp/st3.R00"))
    entries = [read_chunk_entry(arm9, ST3_TABLE, i) for i in range(63)]
    compressed_chunks = {}  # chunk_idx -> compressed bytes

    for dialog_chunk, dialog_info in YESNO_DIALOG_CHUNKS.items():
        c_o, c_s = entries[dialog_chunk]
        ancg, _ = decode_lzss_blob(cur_data[c_o:c_o + c_s])
        ancg_header = ancg[:8]
        tile_bytes = bytearray(ancg[8:])

        def _build(sprite_starts, w_t, h_t, n, tb=tile_bytes):
            cw, ch = n * w_t * 8, h_t * 8
            canvas = [[0] * cw for _ in range(ch)]
            tps = w_t * h_t
            for k, ts in enumerate(sprite_starts):
                for T in range(tps):
                    ti = ts + T
                    tc, tr = T % w_t, T // w_t
                    cx, cy = k * w_t * 8 + tc * 8, tr * 8
                    for y in range(8):
                        for x in range(0, 8, 2):
                            b = tb[ti * 32 + y * 4 + x // 2]
                            canvas[cy + y][cx + x] = b & 0xF
                            canvas[cy + y][cx + x + 1] = (b >> 4) & 0xF
            return canvas, cw, ch

        def _write(canvas, sprite_starts, w_t, h_t, tb=tile_bytes):
            tps = w_t * h_t
            for k, ts in enumerate(sprite_starts):
                for T in range(tps):
                    ti = ts + T
                    tc, tr = T % w_t, T // w_t
                    cx, cy = k * w_t * 8 + tc * 8, tr * 8
                    for y in range(8):
                        for x in range(0, 8, 2):
                            lo = canvas[cy + y][cx + x] & 0xF
                            hi = canvas[cy + y][cx + x + 1] & 0xF
                            tb[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)

        def _interior_edges(y, lower):
            # Structural interior span [left, right] for a row, measured from
            # the box graphic (identical for every dialog chunk). It is wide
            # (x17..174) through the straight middle where the text lives and
            # steps inward at the rounded corners, so clearing within it wipes
            # even full-width JP yet never overwrites the yellow accent frame.
            # Derived from the canvas, not scanned at runtime, because a wide
            # JP line fills the margins and hides the interior colour there.
            if lower:                       # lower canvas: corner is at bottom
                if y <= 11:
                    return (17, 174)
                if y <= 15:
                    return (18, 173)
                return (19, 172)
            if y >= 26:                     # upper canvas: corner is at top
                return (17, 174)
            if y >= 22:
                return (18, 173)
            return (19, 172)                # y20-21 (pre-clear never goes higher)

        def _render(canvas, text, x0, x1, y0, y1, fsize,
                    fill=YESNO_TEXT_PALETTE_IDX, bg=YESNO_BG_PALETTE_IDX,
                    cx=None, cy=None, clear=True):
            # The whole x0..x1 band is wiped to bg (unless clear=False, when the
            # caller already obfuscated the row and we only overlay text); the
            # glyphs are centred on the box centre unless cx/cy are given.
            if clear:
                for ry in range(y0, y1):
                    for rx in range(x0, x1):
                        canvas[ry][rx] = bg
            f = ImageFont.truetype(FONT_PATH, fsize)
            bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
            bb = _level(bb, f)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            if cx is None:
                tx = x0 + ((x1 - x0) - tw) // 2
            else:
                tx = cx - tw // 2 - bb[0]
            if cy is None:
                ty = y0 + ((y1 - y0) - th) // 2 - bb[1]
            else:
                ty = cy - th // 2 - bb[1]
            cw, ch = len(canvas[0]), len(canvas)
            img = Image.new("L", (cw, ch), 255)
            ImageDraw.Draw(img).text((tx, ty), text, fill=0, font=f)
            for ry in range(y0, y1):
                for rx in range(x0, x1):
                    if img.getpixel((rx, ry)) < 128:
                        canvas[ry][rx] = fill

        upper_starts = [0, 64, 128]
        upper, _, _ = _build(upper_starts, 8, 8, 3)
        # Detect this box's interior fill colour and obfuscate with the SAME
        # colour, so the cleared and untouched areas blend and each box keeps
        # its native look. The buttoned confirmation boxes have a mint (idx
        # 14) interior; the plain info boxes have a white (idx 15) interior.
        # The two indices never both occur in quantity, so the larger count
        # wins decisively.
        bg_idx = (14 if sum(r.count(14) for r in upper)
                  >= sum(r.count(15) for r in upper) else 15)
        # Pre-clear the whole text span (from the first line down to the
        # canvas bottom) across the interior x17..174. The per-line English
        # fill alone leaves the original kanji in the inter-line gaps and the
        # rows below the last line (some chunks' last JP line reaches y63).
        # Pre-clearing wipes all of it; the "!" icon (above the first line)
        # and the yellow accent lines at x15-16 / x175-176 are left untouched,
        # and the per-line render below draws the English at its existing
        # centre so text position is kept.
        span_top = min(y0 for _, y0, _ in dialog_info["upper"])
        # Per-row clear that follows the interior edge each row, so the fill is
        # WIDE in the straight middle (x17..174, where the text lives) and
        # narrows only at the rounded corners, never overwriting the yellow
        # accent frame. Reach 4 rows above the first line to catch JP that
        # pokes up, but on those above-line rows skip the "!" icon circle's
        # columns (x83-107, tip reaches ~y22).
        ICON_X0, ICON_X1 = 83, 108
        for ry in range(span_top - 4, 64):
            xl, xr = _interior_edges(ry, lower=False)
            for rx in range(xl, xr + 1):
                if ry < span_top and ICON_X0 <= rx < ICON_X1:
                    continue
                upper[ry][rx] = bg_idx
        # The interior is already obfuscated, so the per-line render only
        # overlays the English, centred on the interior centre (x96).
        for text, y0, y1 in dialog_info["upper"]:
            _render(upper, text, 17, 175, y0, y1, 10, bg=bg_idx, clear=False)
        _write(upper, upper_starts, 8, 8)

        # Lower canvas: per-row interior clear over y0..17 (above the bottom
        # border ramp at y18-21). This removes the はい/いいえ on the buttoned
        # boxes AND the extra message line that the info boxes spill into this
        # canvas. Buttoned boxes then overlay Yes/No.
        lower_starts = [192, 224, 256]
        lower, _, _ = _build(lower_starts, 8, 4, 3)
        for ry in range(0, 18):
            xl, xr = _interior_edges(ry, lower=True)
            for rx in range(xl, xr + 1):
                lower[ry][rx] = bg_idx
        if not dialog_info.get("no_buttons"):
            # Selection cursor sits at canvas x34-50 (Yes slot) and x90-106
            # (No slot); labels centre at x65 / x122 (clear of the cursor,
            # which bobs left-right) and at y9 so they sit a touch lower.
            _render(lower, "Yes", 20, 96,  1, 18, 14, cx=65,  cy=9, bg=bg_idx, clear=False)
            _render(lower, "No",  96, 172, 1, 18, 14, cx=122, cy=9, bg=bg_idx, clear=False)
        _write(lower, lower_starts, 8, 4)

        new_ancg = ancg_header + bytes(tile_bytes)
        compressed_chunks[dialog_chunk] = compress_with_header(new_ancg)

    # ── Rebuild st3.R00 with ALL patched dialog chunks ──
    new_data = rebuild_r00(rom, arm9, "bmp/st3.R00", ST3_TABLE, entries,
                           cur_data, compressed_chunks)
    patched = ", ".join(str(c) for c in sorted(compressed_chunks))
    print(f"  yes/no dialogs: chunks {patched} patched ({len(cur_data):,} -> {len(new_data):,} bytes)")


# ── st3.R00[4] character-confirm screen buttons (slot 8 scene) ─────────
CHAR_CONFIRM_CHUNK = 4
CHAR_CONFIRM_BUTTONS = [
    # (en_text, sprite_starts in chunk tiles)
    ("Begin",            [64, 96, 128]),
    ("Start Over",       [160, 192, 224]),
    ("Rename",           [256, 288, 320]),
    ("Return to Title",  [352, 384, 416]),
]


def patch_char_confirm_buttons(rom, arm9, orig_rom):
    """Patch st3.R00 chunk 4 — character-confirm screen's 4 buttons.

    Chunk layout (14,344 B = 8-byte ANCG header + 448 tiles):
      tiles   0- 63: off-screen decoration sprites (idx 0-3 at Y=250+)
      tiles  64-159: Begin button (3 sprites × 32 tiles = 192x32 px)
      tiles 160-255: Start Over button
      tiles 256-351: Rename button
      tiles 352-447: Return to Title button

    Each button = 3 sprites side-by-side (192×32 canvas). Layout per
    button: left decorative cap (X 0-24) + JP text (X 25-159) + right
    decorative cap (X 160-191). Patch surgically replaces the JP text
    area with English, preserving the decorative caps.
    """
    cur_data = bytes(rom.getFileByName("bmp/st3.R00"))
    entries = [read_chunk_entry(arm9, ST3_TABLE, i) for i in range(63)]
    c_o, c_s = entries[CHAR_CONFIRM_CHUNK]
    ancg, _ = decode_lzss_blob(cur_data[c_o:c_o + c_s])
    ancg_header = ancg[:8]
    tile_bytes = bytearray(ancg[8:])

    # Reuse the same canvas helpers as patch_yesno_dialog (inlined here
    # to avoid module-level coupling).
    def build_canvas(sprite_starts, w_t, h_t, n):
        cw, ch = n * w_t * 8, h_t * 8
        canvas = [[0] * cw for _ in range(ch)]
        tps = w_t * h_t
        for k, ts in enumerate(sprite_starts):
            for T in range(tps):
                ti = ts + T
                tc, tr = T % w_t, T // w_t
                cx, cy = k * w_t * 8 + tc * 8, tr * 8
                for y in range(8):
                    for x in range(0, 8, 2):
                        b = tile_bytes[ti * 32 + y * 4 + x // 2]
                        canvas[cy + y][cx + x] = b & 0xF
                        canvas[cy + y][cx + x + 1] = (b >> 4) & 0xF
        return canvas, cw, ch

    def write_canvas(canvas, sprite_starts, w_t, h_t):
        tps = w_t * h_t
        for k, ts in enumerate(sprite_starts):
            for T in range(tps):
                ti = ts + T
                tc, tr = T % w_t, T // w_t
                cx, cy = k * w_t * 8 + tc * 8, tr * 8
                for y in range(8):
                    for x in range(0, 8, 2):
                        lo = canvas[cy + y][cx + x] & 0xF
                        hi = canvas[cy + y][cx + x + 1] & 0xF
                        tile_bytes[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)

    def render_into(canvas, text, x0, x1, y0, y1, fsize,
                    fill=YESNO_TEXT_PALETTE_IDX, bg=YESNO_BG_PALETTE_IDX):
        for y in range(y0, y1):
            for x in range(x0, x1):
                canvas[y][x] = bg
        f = ImageFont.truetype(FONT_PATH, fsize)
        bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        tx = x0 + ((x1 - x0) - tw) // 2
        ty = y0 + ((y1 - y0) - th) // 2 - bb[1]
        cw, ch = len(canvas[0]), len(canvas)
        img = Image.new("L", (cw, ch), 255)
        ImageDraw.Draw(img).text((tx, ty), text, fill=0, font=f)
        for y in range(y0, y1):
            for x in range(x0, x1):
                if img.getpixel((x, y)) < 128:
                    canvas[y][x] = fill

    # Each button is an orange rounded pill with a WHITE text band in the
    # middle (idx 15).  The original JP text sat on that band framed by a
    # pink SCALLOPED decorative wave at the top and bottom of the band.
    # The old sysmenu per-row modal only cleared a narrow strip (y10-22)
    # and, because the kanji+scallop span nearly the full width, its modal
    # sampled kanji colour instead of white — so the scallop and kanji
    # ghosts survived above/below the English text.
    #
    # Fix: flat-fill the whole white band (y6-24) with white (15), scanning
    # per row from the orange frame edge inward so the orange pill border
    # and the decorative end-cap blobs are preserved, then render the
    # English centred in white(14)+pink-outline(3) — the same colours the
    # game uses for these labels.
    CFG_X0, CFG_X1, CFG_Y0, CFG_Y1 = 18, 174, 6, 25

    def confirm_render(starts, text):
        canvas, cw, ch = build_canvas(starts, 8, 4, 3)
        # The band area comes from the four buttons' clean frame (see below).
        for (x, y), v in band.items():
            canvas[y][x] = v
        f = ImageFont.truetype(FONT_PATH, 14)
        bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
        bb = _level(bb, f)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        tx = CFG_X0 + ((CFG_X1 - CFG_X0) - tw) // 2 - bb[0]
        ty = CFG_Y0 + ((CFG_Y1 - CFG_Y0) - th) // 2 - bb[1]
        fimg = Image.new("L", (cw, ch), 255)
        ImageDraw.Draw(fimg).text((tx, ty), text, fill=0, font=f)
        oimg = Image.new("L", (cw, ch), 255)
        ImageDraw.Draw(oimg).text((tx, ty), text, fill=0, font=f,
                                  stroke_width=1, stroke_fill=0)
        for y in range(CFG_Y0, CFG_Y1):
            for x in range(CFG_X0, CFG_X1):
                if fimg.getpixel((x, y)) < 128:
                    canvas[y][x] = 14
                elif oimg.getpixel((x, y)) < 128:
                    canvas[y][x] = 3
        write_canvas(canvas, starts, 8, 4)

    # The four buttons share one frame: a white band (rows 6-24) with curved
    # ends, between orange rows 5 and 25.  Their lettering sits in different
    # places, タイトル画面に戻る even runs over the band's curved ends, and every
    # one leaves a drop shadow in row 25 (part 3 review: ragged edges and
    # scraps).  So the band area is rebuilt: white in the middle, the curved
    # ends from the per-pixel majority of the four buttons (only one of them
    # letters there), rows 5 and 25 plain orange between their end caps.
    from collections import Counter
    canv = [build_canvas(st, 8, 4, 3)[0] for _, st in CHAR_CONFIRM_BUTTONS]
    MID0, MID1 = 31, 164
    band = {}
    for y in range(CFG_Y0, CFG_Y1):
        for x in range(CFG_X0, CFG_X1):
            if MID0 <= x <= MID1:
                band[x, y] = 15
            else:
                band[x, y] = Counter(c[y][x] for c in canv).most_common(1)[0][0]
    for y in (CFG_Y0 - 1, CFG_Y1):
        ref = [Counter(c[y][x] for c in canv).most_common(1)[0][0] for x in range(len(canv[0][y]))]
        # the run of orange (with the shadows' 8/9) through the middle, its
        # ends trimmed back to orange so the caps' curves stay
        x0 = x1 = len(ref) // 2
        while x0 > 0 and ref[x0 - 1] in (8, 9, 12):
            x0 -= 1
        while x1 < len(ref) - 1 and ref[x1 + 1] in (8, 9, 12):
            x1 += 1
        while ref[x0] != 12:
            x0 += 1
        while ref[x1] != 12:
            x1 -= 1
        for x in range(x0, x1 + 1):
            band[x, y] = 12

    for en_text, starts in CHAR_CONFIRM_BUTTONS:
        confirm_render(starts, en_text)

    # Repack chunk + rewrite file with updated chunk-table entry.
    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)

    new_data = rebuild_r00(rom, arm9, "bmp/st3.R00", ST3_TABLE, entries,
                           cur_data, {CHAR_CONFIRM_CHUNK: compressed})
    print(f"  char confirm buttons: chunk 4 patched ({len(cur_data):,} -> {len(new_data):,} bytes)")


# ── option.R00 やめる/セーブ buttons (slot 8/9 Options screen) ────────────
# Found via Ghidra RE: FUN_020313d4 orchestrator + chunk table at
# 0x02079c18 (3 entries). Chunk 1 (raw 15560 B) is a standard ANCG
# tile block — no decompression. やめる + セーブ button tile data
# lives in chunk-1 tiles 382-485 (last 104 tiles).
OPTION_TABLE = 0x02079c18
OPTION_BUTTON_CHUNK = 1
OPTION_R00_N_ENTRIES = 3
OPTION_BUTTON_TEXT_IDX = 1   # dark text glyph color
OPTION_BUTTONS = [
    # (en_text, chunk_tile_start, sprite_specs, text_x_range, text_y_range)
    # Cancel has the [B] icon on the LEFT, so text_x_range starts past it.
    # Save has the [A] icon on the RIGHT, so text_x_range ends before it.
    # Both text_y_ranges are shifted down from the previous (10, 22) so the
    # English label sits vertically centered between the white pill lines.
    ("Cancel", 382, [(8, 4), (4, 4), (1, 4)], (28, 94), (13, 27)),
    ("Save",   434, [(8, 4), (4, 4), (1, 4)], (10, 76), (13, 27)),
]


def patch_option_buttons(rom, arm9, orig_rom):
    """Patch option.R00 chunk 1 — Cancel/Save buttons on Options screen.

    Each button = 3 sprites side-by-side (104×32 px total).  Sprites
    have varying widths (8w+4w+1w tiles).  Surgical clear of JP text
    bbox, render English centered, write back to raw chunk-1 tile bytes.
    Chunk 1 is uncompressed (per Ghidra trace), so no LZSS work needed.
    """
    cur_data = bytes(rom.getFileByName("bmp/option.R00"))
    entries = [read_chunk_entry(arm9, OPTION_TABLE, i)
               for i in range(OPTION_R00_N_ENTRIES)]
    c_o, c_s = entries[OPTION_BUTTON_CHUNK]
    chunk_raw = cur_data[c_o:c_o + c_s]
    header = chunk_raw[:8]                 # "ANCG" + size
    tile_bytes = bytearray(chunk_raw[8:])  # 15552 B = 486 tiles

    from collections import Counter

    for en_text, tile_start, sprite_specs, tx_range, ty_range in OPTION_BUTTONS:
        canvas_w = sum(w * 8 for w, _ in sprite_specs)
        canvas_h = sprite_specs[0][1] * 8
        canvas = [[0] * canvas_w for _ in range(canvas_h)]

        # Build canvas from sprite tile data (row-major per sprite).
        cur_tile = tile_start
        cur_x = 0
        for w_t, h_t in sprite_specs:
            n_tiles = w_t * h_t
            for T in range(n_tiles):
                ti = cur_tile + T
                tc, tr = T % w_t, T // w_t
                cx, cy = cur_x + tc * 8, tr * 8
                for y in range(8):
                    for x in range(0, 8, 2):
                        b = tile_bytes[ti * 32 + y * 4 + x // 2]
                        canvas[cy + y][cx + x] = b & 0xF
                        canvas[cy + y][cx + x + 1] = (b >> 4) & 0xF
            cur_tile += n_tiles
            cur_x += w_t * 8

        # Surgical clear: per-button text bbox keeps the side icon
        # ([B] for Cancel, [A] for Save) intact while wiping the kanji
        # underneath the new English label.  Per-row modal sampled from
        # a narrow band just OUTSIDE text_x_range preserves the
        # horizontal stripe gradient row-by-row.
        TX_START, TX_END = tx_range
        TY_START, TY_END = ty_range
        sample_left_start = max(0, TX_START - 12)
        sample_right_end = min(canvas_w, TX_END + 12)
        for y in range(TY_START, TY_END):
            vals = [canvas[y][x] for x in range(sample_left_start, TX_START)
                    if canvas[y][x] != 0]
            vals += [canvas[y][x] for x in range(TX_END, sample_right_end)
                     if canvas[y][x] != 0]
            fill = Counter(vals).most_common(1)[0][0] if vals else 7
            for x in range(TX_START, TX_END):
                v = canvas[y][x]
                if v != 0 and v != fill:
                    canvas[y][x] = fill

        # Render English with white fill (15) + dark outline (1), matching the
        # sysmenu Back button style instead of the old flat single-colour text.
        f = ImageFont.truetype(FONT_PATH, 14)
        bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), en_text, font=f)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        tx = TX_START + ((TX_END - TX_START) - tw) // 2
        ty = TY_START + ((TY_END - TY_START) - th) // 2 - bb[1]
        fill_img = Image.new("L", (canvas_w, canvas_h), 255)
        ImageDraw.Draw(fill_img).text((tx, ty), en_text, fill=0, font=f)
        out_img = Image.new("L", (canvas_w, canvas_h), 255)
        ImageDraw.Draw(out_img).text((tx, ty), en_text, fill=0, font=f,
                                     stroke_width=1, stroke_fill=0)
        for y in range(TY_START, TY_END):
            for x in range(TX_START, TX_END):
                if canvas[y][x] == 0:
                    continue
                if fill_img.getpixel((x, y)) < 128:
                    canvas[y][x] = 15
                elif out_img.getpixel((x, y)) < 128:
                    canvas[y][x] = 1

        # Write canvas back to tile bytes.
        cur_tile = tile_start
        cur_x = 0
        for w_t, h_t in sprite_specs:
            n_tiles = w_t * h_t
            for T in range(n_tiles):
                ti = cur_tile + T
                tc, tr = T % w_t, T // w_t
                cx, cy = cur_x + tc * 8, tr * 8
                for y in range(8):
                    for x in range(0, 8, 2):
                        lo = canvas[cy + y][cx + x] & 0xF
                        hi = canvas[cy + y][cx + x + 1] & 0xF
                        tile_bytes[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)
            cur_tile += n_tiles
            cur_x += w_t * 8

    # Reassemble chunk + repack file (chunk 1 size unchanged → table edits trivial).
    new_chunk = header + bytes(tile_bytes)
    new_data = rebuild_r00(rom, arm9, "bmp/option.R00", OPTION_TABLE, entries,
                           cur_data, {OPTION_BUTTON_CHUNK: new_chunk})
    print(f"  option buttons: Cancel + Save  ({len(cur_data):,} -> {len(new_data):,} bytes)")


def _sysmenu_read_button(tile_bytes, sprite_starts, sprite_widths=(8, 8, 8)):
    """Read a 24w×4h tile button (3 OBJ sprites of 8x4 stacked horizontally)
    into a 192×32 px palette-index canvas."""
    h_tiles = 4
    total_w_tiles = sum(sprite_widths)
    pixels = [[0] * (total_w_tiles * 8) for _ in range(h_tiles * 8)]
    for sprite_idx, (start, sw) in enumerate(zip(sprite_starts, sprite_widths)):
        x_offset = sum(sprite_widths[:sprite_idx]) * 8
        for tile_row in range(h_tiles):
            for tile_col in range(sw):
                ti = start + tile_row * sw + tile_col
                if ti * 32 + 32 > len(tile_bytes):
                    continue
                tile = tile_bytes[ti * 32 : (ti + 1) * 32]
                for y in range(8):
                    for x in range(0, 8, 2):
                        bi = y * 4 + x // 2
                        pixels[tile_row * 8 + y][x_offset + tile_col * 8 + x] = (
                            tile[bi] & 0xF)
                        pixels[tile_row * 8 + y][x_offset + tile_col * 8 + x + 1] = (
                            (tile[bi] >> 4) & 0xF)
    return pixels


def _sysmenu_write_button(tile_bytes, sprite_starts, pixels,
                          sprite_widths=(8, 8, 8)):
    """Inverse of _sysmenu_read_button — push the 192×32 palette canvas
    back into the per-sprite tile bytes."""
    h_tiles = 4
    for sprite_idx, (start, sw) in enumerate(zip(sprite_starts, sprite_widths)):
        x_offset = sum(sprite_widths[:sprite_idx]) * 8
        for tile_row in range(h_tiles):
            for tile_col in range(sw):
                ti = start + tile_row * sw + tile_col
                if ti * 32 + 32 > len(tile_bytes):
                    continue
                for y in range(8):
                    for x in range(0, 8, 2):
                        bi = y * 4 + x // 2
                        lo = pixels[tile_row * 8 + y][x_offset + tile_col * 8 + x] & 0xF
                        hi = pixels[tile_row * 8 + y][x_offset + tile_col * 8 + x + 1] & 0xF
                        tile_bytes[ti * 32 + bi] = lo | (hi << 4)


# Save / Options / Quit Game: where each button's lettering may be wiped.  The
# left ends stop at each icon; the right end stops at x 141, before the oval
# (part 3 review: the old box ran to x 154 and flattened the oval's curve).
ST3_SYSMENU_CLEAN = {
    "Save":      ([64, 96, 128], 57),
    "Options":   ([160, 192, 224], 55),
    "Quit Game": ([256, 288, 320], 38),
}
ST3_SYSMENU_RIGHT = 141
ST3_SYSMENU_ROWS = (5, 25)                      # rows 5-24
ST3_SYSMENU_BODY = (7, 8, 9, 11, 12)            # the stripes' ramp, dark to light


def _consensus_clean_st3_sysmenu(tile_bytes):
    """Wipe the kanji of Save / Options / Quit Game, keeping the stripes.

    The three buttons share their body bit for bit: rows of 7 with light
    stripes that brighten towards the middle (7-8-9-b-c and back).  The
    clean body is the per-pixel vote of the three buttons, leaving out any
    pixel at or next to lettering (anything off the stripe ramp).  Pixels no
    button shows clean are filled along their row on the ramp, with the
    same 2-phase dither the art uses.  Only lettering pixels (and their
    1-px fringe) are replaced, so icons, rims and the oval stay as drawn.
    (Part 3 review: a flat fill used to erase the stripes.)
    """
    from collections import Counter
    y0, y1 = ST3_SYSMENU_ROWS
    body = set(ST3_SYSMENU_BODY)
    canv = {k: _sysmenu_read_button(tile_bytes, st, [8, 8, 8])
            for k, (st, _) in ST3_SYSMENU_CLEAN.items()}

    def fringe(px, x_lo):
        m = set()
        for y in range(y0, y1):
            for x in range(x_lo, ST3_SYSMENU_RIGHT + 1):
                if px[y][x] not in body:
                    for dy in (-1, 0, 1):
                        for dx in (-1, 0, 1):
                            m.add((x + dx, y + dy))
        return m

    marks = {k: fringe(canv[k], x_lo) for k, (_, x_lo) in ST3_SYSMENU_CLEAN.items()}
    x_min = min(x_lo for _, x_lo in ST3_SYSMENU_CLEAN.values())
    rank = {v: i for i, v in enumerate(ST3_SYSMENU_BODY)}
    tpl = {}
    for y in range(y0, y1):
        known = {}
        for x in range(x_min, ST3_SYSMENU_RIGHT + 1):
            votes = [canv[k][y][x] for k, (_, x_lo) in ST3_SYSMENU_CLEAN.items()
                     if x >= x_lo and (x, y) not in marks[k] and canv[k][y][x] in body]
            if votes:
                known[x] = Counter(votes).most_common(1)[0][0]
        xs = sorted(known)
        for x in range(x_min, ST3_SYSMENU_RIGHT + 1):
            if x in known:
                tpl[x, y] = known[x]
                continue
            left = max((k for k in xs if k < x), default=None)
            right = min((k for k in xs if k > x), default=None)
            if left is None or right is None:
                tpl[x, y] = known[left if right is None else right]
                continue
            r0, r1 = rank[known[left]], rank[known[right]]
            v = r0 + (r1 - r0) * (x - left) / (right - left)
            base = int(v)
            step = 1 if v - base > (0.25 if (x + y) % 2 == 0 else 0.75) else 0
            tpl[x, y] = ST3_SYSMENU_BODY[min(base + step, len(ST3_SYSMENU_BODY) - 1)]
    orig = {k: [row[:] for row in px] for k, px in canv.items()}
    for k, (starts, x_lo) in ST3_SYSMENU_CLEAN.items():
        px = canv[k]
        for (x, y) in marks[k]:
            if x_lo <= x <= ST3_SYSMENU_RIGHT and y0 <= y < y1:
                px[y][x] = tpl[x, y]
        # past x 141 is the oval, the same in all three buttons; the end of
        # やめる overlaps it in Quit Game, so take the oval from the other two
        others = [orig[o] for o in ST3_SYSMENU_CLEAN if o != k]
        for y in range(y0, y1):
            for x in range(ST3_SYSMENU_RIGHT + 1, 176):
                if others[0][y][x] == others[1][y][x]:
                    px[y][x] = others[0][y][x]
        _sysmenu_write_button(tile_bytes, starts, px, [8, 8, 8])


def _render_text_on_sysmenu_button(tile_bytes, sprite_starts, sprite_widths,
                                   text, font_size, text_x_range, text_y_range):
    """Draw English text into an already-cleaned 24w×4h sysmenu button.

    Assumes the pill body inside text_x_range × text_y_range has already
    been wiped by _consensus_clean_st3_sysmenu.  Renders the label
    centered within text_x_range using the same white-fill (palette 14)
    + dark-edge (palette 3) treatment as the legacy single-button
    cleanup, so all sysmenu buttons match each other on screen.
    """
    tx_start, tx_end = text_x_range
    ty_start, ty_end = text_y_range

    pixels = _sysmenu_read_button(tile_bytes, sprite_starts, sprite_widths)
    w_px = sum(sprite_widths) * 8
    h_px = 32

    f = ImageFont.truetype(FONT_PATH, font_size)
    bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
    bb = _level(bb, f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    region_w = tx_end - tx_start
    region_h = ty_end - ty_start
    tx = tx_start + (region_w - tw) // 2 - bb[0]
    ty = ty_start + (region_h - th) // 2 - bb[1]

    fill_img = Image.new("L", (w_px, h_px), 255)
    ImageDraw.Draw(fill_img).text((tx, ty), text, fill=0, font=f)
    out_img = Image.new("L", (w_px, h_px), 255)
    ImageDraw.Draw(out_img).text((tx, ty), text, fill=0, font=f,
                                 stroke_width=1, stroke_fill=0)

    for y in range(ty_start, ty_end):
        for x in range(tx_start, tx_end):
            if pixels[y][x] == 0:
                continue
            if fill_img.getpixel((x, y)) < 128:
                pixels[y][x] = 14
            elif out_img.getpixel((x, y)) < 128:
                pixels[y][x] = 1

    _sysmenu_write_button(tile_bytes, sprite_starts, pixels, sprite_widths)


def patch_st3_sysmenu(rom, arm9, orig_rom):
    """Patch st3.R00 system menu buttons (Save/Options/Quit Game/Back).

    Operates on chunk 7 (404-tile ANCG). See ST3_SYSMENU_BUTTONS for the
    OAM-verified sprite layout each button occupies.

    Save/Options/Quit Game share 65% of their palette-index data (the
    pill outline + gradient stripes are bitwise identical; only the
    palette TABLE varies via OAM palette selector, producing the red /
    blue colour difference).  We exploit this: a cross-button consensus
    over the 3 large buttons reliably identifies kanji ink (the only
    pixels that DIFFER between siblings inside the body), while leaving
    the per-button icons untouched because they live outside the text
    column range (38, 165).  Back uses a different sprite layout so it
    still routes through the single-button cleanup helper.
    """
    orig_arm9 = orig_rom.arm9
    orig_data = orig_rom.getFileByName("bmp/st3.R00")
    entries = [read_chunk_entry(orig_arm9, ST3_TABLE, i) for i in range(ST3_ENTRIES)]

    c7_o, c7_s = entries[7]
    ancg, _ = decode_lzss_blob(bytes(orig_data[c7_o:c7_o + c7_s]))
    tile_bytes = bytearray(ancg[8:])
    ancg_header = ancg[:8]

    _consensus_clean_st3_sysmenu(tile_bytes)

    for text, sprite_starts, sprite_widths, fsize, text_x, text_y in ST3_SYSMENU_BUTTONS:
        if sprite_widths == [8, 8, 8]:
            # Save/Options/Quit Game already had their pill bodies
            # cleared by the consensus pass — just render the English
            # text on top.
            _render_text_on_sysmenu_button(tile_bytes, sprite_starts,
                                           sprite_widths, text, fsize,
                                           text_x, text_y)
        else:
            # Back button (8+4+1 sprite layout) — keep the legacy
            # per-button cleanup.
            _clear_and_render_sysmenu_button(tile_bytes, sprite_starts,
                                             sprite_widths, text, fsize,
                                             text_x, text_y)
        print(f"  st3 sysmenu: {text}")

    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)

    new_data = rebuild_r00(rom, arm9, "bmp/st3.R00", ST3_TABLE, entries,
                           orig_data, {7: compressed})
    print(f"  st3.R00: {len(orig_data):,} -> {len(new_data):,} bytes")


SCHEDULE_TABLE = 0x0207FDC8
MARKET_TABLE = 0x020E9310
ITEM_LIST_TABLE = 0x0208078C


# Calendar Back / OK are sub-OBJ palette-5 (blue striped) pills, each a
# 3-sprite 8+4+1 x 4h (104x32) layout — the same shape as the st3 sysmenu
# Back. Verified from a live sub-OAM dump on the Schedule scene (y=159 row):
#   Back = chunk-4 tiles 216 / 248 / 264, "[B]" icon on the LEFT, 戻る in the pill
#   OK   = chunk-4 tiles 268 / 300 / 316, 決定 in the pill, "[A]" icon on the RIGHT
# (label, sprite_starts, tx0, tx1, ty0, ty1, sample_xs) — sample_xs are pure
# pill-stripe columns used to recover each row's horizontal stripe colour.
# (label, sprite_starts, clear tx0, tx1, ty0, ty1, sample_xs, centre_x)
# The icons occupy [B] x4-22 / [A] x78-100, so the true pill text region is
# x22-94 (Back) and x8-78 (OK); cx is each region's midpoint (58 / 43) so the
# label has equal margins, while tx0..tx1 only needs to span the JP to erase.
SCHEDULE_BUTTONS = [
    # ... cx, cy: the label centres on (cx, cy). cy=20 places the text in the
    # lower-middle of the 32px sprite (the visible stripe band sits low), which
    # reads as vertically centred in-game.
    ("Back", [216, 248, 264], 26, 94,  4, 28, [30, 36, 42, 48], 58, 20),
    ("OK",   [268, 300, 316], 18, 70,  4, 28, [10, 14, 22, 26], 43, 20),
]


def _render_calendar_button(tile_bytes, sprite_starts, text, font_size,
                            tx0, tx1, ty0, ty1, sample_xs, cx=None, cy=None,
                            widths=(8, 4, 1), white_idx=15, outline_idx=1):
    """Clear the JP text zone of a striped calendar pill (preserving the icon
    and the horizontal stripes) and render white + dark-outline English, like
    the Map / sysmenu Back buttons."""
    from collections import Counter
    ht = 4
    total_w = sum(widths)
    w_px, h_px = total_w * 8, ht * 8

    def tindex(ccol, crow):
        rem = ccol
        for si, wt in enumerate(widths):
            if rem < wt:
                return sprite_starts[si] + crow * wt + rem
            rem -= wt
        return None

    pix = [[0] * w_px for _ in range(h_px)]
    for cr in range(ht):
        for cc in range(total_w):
            ti = tindex(cc, cr)
            for y in range(8):
                for x in range(0, 8, 2):
                    b = tile_bytes[ti * 32 + y * 4 + x // 2]
                    pix[cr * 8 + y][cc * 8 + x] = b & 0xF
                    pix[cr * 8 + y][cc * 8 + x + 1] = (b >> 4) & 0xF

    # Wipe the text zone to each row's stripe colour (kept the icon outside it).
    for y in range(ty0, ty1):
        vals = [pix[y][sx] for sx in sample_xs if pix[y][sx] != 0]
        fill = Counter(vals).most_common(1)[0][0] if vals else 13
        for x in range(tx0, tx1):
            if pix[y][x] != 0:
                pix[y][x] = fill

    f = ImageFont.truetype(FONT_PATH, font_size)
    bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
    bb = _level(bb, f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    if cx is None:
        tx = tx0 + ((tx1 - tx0) - tw) // 2 - bb[0]
    else:
        tx = cx - tw // 2 - bb[0]
    if cy is None:
        ty = ty0 + ((ty1 - ty0) - th) // 2 - bb[1]
    else:
        ty = cy - th // 2 - bb[1]
    fillimg = Image.new("L", (w_px, h_px), 255)
    ImageDraw.Draw(fillimg).text((tx, ty), text, fill=0, font=f)
    outimg = Image.new("L", (w_px, h_px), 255)
    ImageDraw.Draw(outimg).text((tx, ty), text, fill=0, font=f,
                                stroke_width=1, stroke_fill=0)
    for y in range(ty0, ty1):
        for x in range(tx0, tx1):
            if fillimg.getpixel((x, y)) < 128:
                pix[y][x] = white_idx
            elif outimg.getpixel((x, y)) < 128:
                pix[y][x] = outline_idx

    for cr in range(ht):
        for cc in range(total_w):
            ti = tindex(cc, cr)
            for y in range(8):
                for x in range(0, 8, 2):
                    lo = pix[cr * 8 + y][cc * 8 + x] & 0xF
                    hi = pix[cr * 8 + y][cc * 8 + x + 1] & 0xF
                    tile_bytes[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)


def patch_schedule(rom, arm9, orig_rom):
    orig_arm9 = orig_rom.arm9
    cur_data = bytes(orig_rom.getFileByName("bmp/schedule.R00"))
    entries = [read_chunk_entry(orig_arm9, SCHEDULE_TABLE, i) for i in range(6)]
    c_o, c_s = entries[4]
    ancg, _ = decode_lzss_blob(cur_data[c_o:c_o + c_s])
    tile_bytes = bytearray(ancg[8:])
    for text, starts, tx0, tx1, ty0, ty1, sample_xs, cx, cy in SCHEDULE_BUTTONS:
        _render_calendar_button(tile_bytes, starts, text, 14,
                                tx0, tx1, ty0, ty1, sample_xs, cx=cx, cy=cy)
        print(f"  schedule calendar button: {text} (tiles {starts})")
    compressed = compress_with_header(ancg[:8] + bytes(tile_bytes))
    new_data = rebuild_r00(rom, arm9, "bmp/schedule.R00", SCHEDULE_TABLE,
                           entries, cur_data, {4: compressed})
    print(f"  bmp/schedule.R00: {len(cur_data):,} -> {len(new_data):,} bytes")


def patch_market(rom, arm9, orig_rom):
    """market.R00[4] stall-screen bottom-bar buttons: Ⓑ戻る (Back) + 出店Ⓐ (Open Shop).

    LIVE sub-OAM (flea-market stall screen, 2026-06-09) proves each button is the
    standard 8+4+1-sprite 104x32 pill (boundary x2; VRAM tiles 128-231 map 1:1 to
    chunk-4 tiles): Back = sprites [128,160,176] with the Ⓑ icon on the LEFT,
    Open Shop = [180,212,228] with the Ⓐ icon on the RIGHT.  The old 8x2 blocks at
    t136/t192 landed MID-SPRITE (text split across sprite rows + un-erased 戻る
    residue) — the in-game "Shop ... Open" garble.  Pill body = horizontal
    pinstripes (rows alternate idx 10/13, border lines 3/15), so we reuse
    _render_calendar_button: per-row sample fill reconstructs the stripes, then
    white(14) + blue(3) outline English — same look as the shared/sysmenu Back.

    (Phase 4B: market ch2 所持金 -> "Money" stays DEFERRED to in-game OAM mapping:
    the t280 10x2 block also holds the coin symbol; needs sub-targeting.)
    """
    orig_arm9 = orig_rom.arm9
    orig_data = orig_rom.getFileByName("bmp/market.R00")
    entries = [read_chunk_entry(orig_arm9, MARKET_TABLE, i) for i in range(6)]
    c_o, c_s = entries[4]
    ancg, _ = decode_lzss_blob(bytes(orig_data[c_o:c_o + c_s]))
    tile_bytes = bytearray(ancg[8:])

    # Back: JP 戻る ink x47-72 (centre 60); icon x1-22; clear icon→right border.
    _render_calendar_button(tile_bytes, [128, 160, 176], "Back", 14,
                            36, 90, 9, 30, [26, 28, 34], cx=60, cy=20,
                            white_idx=14, outline_idx=3)
    # Open Shop: JP 出店 ink x30-55; icon x81+; font 13 (65px) fits the 6-78 zone.
    _render_calendar_button(tile_bytes, [180, 212, 228], "Open Shop", 13,
                            8, 78, 9, 30, [8, 12, 70], cx=42, cy=20,
                            white_idx=14, outline_idx=3)
    print("  market chunk[4]: Back + Open Shop (8+4+1 pills, OAM-verified)")
    compressed = compress_with_header(ancg[:8] + bytes(tile_bytes))

    new_data = rebuild_r00(rom, arm9, "bmp/market.R00", MARKET_TABLE,
                           entries, orig_data, {4: compressed})
    print(f"  bmp/market.R00: {len(orig_data):,} -> {len(new_data):,} bytes")


# ── mg0.R00 announcement CARDS (64t): パス/ギブアップ/あがり ──────────
# CRITICAL: these 64 tiles are ONE 8x8 (64x64) framed CARD, NOT the (2,32,8,4)
# 128x32 split that _tile_layout(64) assumes (that split is for map.R00 names).
# Card = decorative double-frame border + interior (light-gray idx 11 / white
# checker) holding the stacked katakana. We KEEP the frame, wipe ONLY the
# interior to its background, and overlay English (white 15 + red 2 outline +
# gray 4 shadow) — i.e. rebuild the card cleanly and replace the kanji.
# ALL-CAPS: blocky uppercase stays legible at the small width-limited size a
# tall narrow card forces (lowercase "ass" fused into a smear), and reads as a
# punchy minigame announcement.
MG0_CARD = {5: "PASS", 7: "GIVE UP", 9: "DONE"}

# Border-design mask for the announce cards. '#' = card border (red frame, white bevel
# bands, the two diagonal corner folds) -> PRESERVE byte-for-byte; '.' = checker+kanji
# interior -> regenerate checker (wipes the kanji) + overlay English. Traced from the
# user's painted reference (qa/phase4b/mg0_64/_layout_8x8_painted.png). All three cards
# (PASS/GIVE UP/DONE) share the same border, so one mask serves all.
MG0_BORDER_MASK = (
    "################################################################"
    "################################################################"
    "################################################################"
    "################################################################"
    "################################################################"
    "################################################################"
    "################################################################"
    "###############............................#####################"
    "###############.............................####################"
    "###############..............................###################"
    "###############..............................###################"
    "###############..............................###################"
    "###############..............................###################"
    "###############...............................##################"
    "###############................................#################"
    "###############.................................################"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "###############..................................###############"
    "################.................................###############"
    "#################................................###############"
    "###################..............................###############"
    "####################.............................###############"
    "####################.............................###############"
    "#####################............................###############"
    "################################################################"
    "################################################################"
    "################################################################"
    "################################################################"
    "################################################################"
    "################################################################"
    "################################################################"
)
_MG0_PRESERVE = [[MG0_BORDER_MASK[y * 64 + x] == '#' for x in range(64)] for y in range(64)]
_mg0_int = [(x, y) for y in range(64) for x in range(64) if not _MG0_PRESERVE[y][x]]
MG0_IBOX = (min(x for x, _ in _mg0_int), max(x for x, _ in _mg0_int) + 1,
            min(y for _, y in _mg0_int), max(y for _, y in _mg0_int) + 1)
del _mg0_int


def _mg0_checker(x, y):
    """The interior's 4x4-px gray(11)/white(15) checker, phase-matched to the
    original card (origin x=14, y=2). Regenerating it lets us erase the kanji
    while leaving the checkerboard texture visually identical."""
    return 11 if (((x - 14) // 4) + ((y - 2) // 4)) % 2 == 1 else 15


def _mg0_decode_8x8(tile_bytes):
    P = [[0] * 64 for _ in range(64)]
    for t in range(64):
        c, r = t % 8, t // 8
        for y in range(8):
            for x in range(0, 8, 2):
                b = tile_bytes[t * 32 + y * 4 + x // 2]
                P[r * 8 + y][c * 8 + x] = b & 0xF
                P[r * 8 + y][c * 8 + x + 1] = (b >> 4) & 0xF
    return P


def _mg0_encode_8x8(P):
    tb = bytearray(64 * 32)
    for t in range(64):
        c, r = t % 8, t // 8
        for y in range(8):
            for x in range(0, 8, 2):
                lo = P[r * 8 + y][c * 8 + x] & 0xF
                hi = P[r * 8 + y][c * 8 + x + 1] & 0xF
                tb[t * 32 + y * 4 + x // 2] = lo | (hi << 4)
    return bytes(tb)


def _render_mg0_card(tile_bytes, text, fill_idx=15, outline_idx=2, shadow_idx=4):
    P = _mg0_decode_8x8(tile_bytes)
    pres = _MG0_PRESERVE
    # regenerate the checker on every interior (non-border) pixel -> wipes the kanji
    # while leaving the border design (frame + bevel bands + diagonal folds) untouched.
    for y in range(64):
        for x in range(64):
            if not pres[y][x]:
                P[y][x] = _mg0_checker(x, y)
    ix0, ix1, iy0, iy1 = MG0_IBOX
    bw, bh = ix1 - ix0, iy1 - iy0

    def fit(lines):
        for size in range(48, 6, -1):               # biggest that fits = punchy
            f = ImageFont.truetype(SCHED_OVAL_FONT_PATH, size)
            d = ImageDraw.Draw(Image.new("L", (1, 1)))
            dims = [d.textbbox((0, 0), ln, font=f, stroke_width=2) for ln in lines]
            wmax = max(b[2] - b[0] for b in dims)
            htot = sum(b[3] - b[1] for b in dims) + (len(lines) - 1) * 3
            if wmax <= bw and htot <= bh:
                return f, dims, size
        return None

    # multi-word labels stack vertically (fills the tall card like the katakana
    # did and allows a bigger font); single words go on one line.
    words = text.split()
    layouts = [[text]] if len(words) == 1 else [[words[0], " ".join(words[1:])], [text]]
    best = None
    for lines in layouts:
        r = fit(lines)
        if r and (best is None or r[2] > best[0][2]):
            best = (r, lines)
    if best is None:                                # last-resort tiny single line
        lines = [text]
        f = ImageFont.truetype(SCHED_OVAL_FONT_PATH, 7)
        d = ImageDraw.Draw(Image.new("L", (1, 1)))
        dims = [d.textbbox((0, 0), text, font=f, stroke_width=2)]
        best = ((f, dims, 7), lines)
    (f, dims, _sz), lines = best
    # small fonts (width-limited single words like "Pass") fuse if the red
    # outline is 2px — adjacent letters' rings merge. Use a 1px outline (bare
    # white fill) when small; keep the 2px outline + fattened fill when big.
    sw_out = 1 if _sz <= 15 else 2
    sw_fill = max(0, sw_out - 1)
    LGAP = 3
    lhs = [b[3] - b[1] for b in dims]
    htot = sum(lhs) + (len(lines) - 1) * LGAP
    cy = iy0 + (bh - htot) // 2                      # vertical-center on the interior
    cx = (ix0 + ix1) // 2
    SHX, SHY = 1, 2
    for li, ln in enumerate(lines):
        b = dims[li]
        lx = cx - (b[2] - b[0]) // 2 - b[0]
        ly = cy - b[1]
        out_img = Image.new("L", (64, 64), 0)
        ImageDraw.Draw(out_img).text((lx, ly), ln, fill=255, font=f,
                                     stroke_width=sw_out, stroke_fill=255)
        fill_img = Image.new("L", (64, 64), 0)
        if sw_fill:
            ImageDraw.Draw(fill_img).text((lx, ly), ln, fill=255, font=f,
                                          stroke_width=sw_fill, stroke_fill=255)
        else:
            ImageDraw.Draw(fill_img).text((lx, ly), ln, fill=255, font=f)
        # draw only on interior pixels -> the border design is never overwritten.
        for y in range(64):
            for x in range(64):
                if pres[y][x]:
                    continue
                if fill_img.getpixel((x, y)) > 128:
                    P[y][x] = fill_idx
                elif out_img.getpixel((x, y)) > 128:
                    P[y][x] = outline_idx
                else:
                    sx, sy = x - SHX, y - SHY
                    if 0 <= sy < 64 and 0 <= sx < 64 and not pres[sy][sx] and \
                            out_img.getpixel((sx, sy)) > 128:
                        P[y][x] = shadow_idx
        cy += lhs[li] + LGAP
    return _mg0_encode_8x8(P)


def patch_mg0_announce(rom, arm9, orig_rom):
    """mg0.R00 cards 5/7/9 (Pass/Give Up/Done): keep the framed 8x8 card,
    replace only the interior katakana with English."""
    orig_arm9 = orig_rom.arm9
    orig_data = orig_rom.getFileByName("bmp/mg0.R00")
    entries = [read_chunk_entry(orig_arm9, 0x02064DA4, i) for i in range(19)]
    modified = {}
    for ci, text in MG0_CARD.items():
        o, s = entries[ci]
        dec, _ = decode_lzss_blob(bytes(orig_data[o:o + s]))
        new_tiles = _render_mg0_card(bytearray(dec[8:]), text)
        modified[ci] = compress_with_header(dec[:8] + bytes(new_tiles))
        print(f"  mg0 card chunk[{ci}]: {text}")
    rebuild_r00(rom, arm9, "bmp/mg0.R00", 0x02064DA4, entries, orig_data,
                modified)


MG_SEL_TABLE = 0x02079d94
ALBUM_TABLE = 0x020799f8


# ── Shared OBJ Back-button (the same [B] 戻る design appears across
#    album.R00, title.R00 chunk 2 block 7, sound.R00 chunk 4, etc.) ──
#
# Layout: 3 OBJ sprites side-by-side (8w×4h + 4w×4h + 1w×4h = 13w×4h
# total = 104×32 px). 52 source tiles arranged row-major within each
# sprite — NOT contiguous across the combined canvas.

def _back_sprite_src_tile(disp_row, disp_col):
    """Combined-grid (row 0-3, col 0-12) → source-tile index 0-51."""
    if disp_col < 8:
        return disp_row * 8 + disp_col
    elif disp_col < 12:
        return 32 + disp_row * 4 + (disp_col - 8)
    else:
        return 48 + disp_row


def _back_sprite_extract(tile_bytes, start_tile):
    """Build the 104×32 px pixel canvas from 52 source tiles starting
    at `start_tile`."""
    pixels = [[0] * 104 for _ in range(32)]
    for dr in range(4):
        for dc in range(13):
            st = _back_sprite_src_tile(dr, dc)
            ti = start_tile + st
            tile = tile_bytes[ti * 32:(ti + 1) * 32]
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    if bi >= len(tile):
                        continue
                    pixels[dr * 8 + y][dc * 8 + x] = tile[bi] & 0xF
                    pixels[dr * 8 + y][dc * 8 + x + 1] = (tile[bi] >> 4) & 0xF
    return pixels


def _back_sprite_write_back(tile_bytes, start_tile, pixels):
    """Write 104×32 px canvas back into 52 source tiles."""
    for dr in range(4):
        for dc in range(13):
            st = _back_sprite_src_tile(dr, dc)
            ti = start_tile + st
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    lo = pixels[dr * 8 + y][dc * 8 + x] & 0xF
                    hi = pixels[dr * 8 + y][dc * 8 + x + 1] & 0xF
                    tile_bytes[ti * 32 + bi] = lo | (hi << 4)


def _patch_back_sprite_at(tile_bytes, start_tile, label_text="Back"):
    """Replace 戻る kanji with English text inside the back-button
    sprite that starts at `start_tile`.

    Bbox tightly covers ONLY the kanji area (cols 6-10, rows 0-3 of
    the 13×4 sprite = x=48-88, y=0-32 in pixel coords).  The [B] icon
    (cols 0-3) and the musical-note decoration (cols 11-12) are left
    untouched.

    Background detection: for each row, take the modal pixel value
    across the kanji bbox — that's the row's gradient-stripe colour.
    Clear pixels different from background, render text on top.
    """
    from collections import Counter

    pixels = _back_sprite_extract(tile_bytes, start_tile)

    # Kanji-only bbox (very tight) — empirically measured from the
    # original album.R00 chunk 0 sprite: 戻る strokes occupy exactly
    # cols 46-72 and rows 13-26 (pixel-by-pixel mode-deviation scan).
    # Stretch by ±1 px to catch sub-pixel anti-alias residue.
    bx0, bx1 = 45, 73
    by0, by1 = 12, 27

    # Per-row modal background within the bbox
    bg_row = [0] * 32
    for y in range(by0, by1):
        vals = [pixels[y][x] for x in range(bx0, bx1)]
        bg_row[y] = Counter(vals).most_common(1)[0][0]

    # Clear kanji pixels (anything that differs from the row mode)
    for y in range(by0, by1):
        bg = bg_row[y]
        for x in range(bx0, bx1):
            if pixels[y][x] != bg:
                pixels[y][x] = bg

    # Render English text fitted to the cleared bbox.
    # Use font_size 12 (fits comfortably in the 28×15 px clear area).
    # Horizontal: center within the bbox.  Vertical: position so the
    # text baseline matches the original kanji baseline (y≈25 in the
    # 32px sprite, where the bottom of 戻る strokes was).
    f = ImageFont.truetype(FONT_PATH, 12)
    bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
        (0, 0), label_text, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    bw = bx1 - bx0
    bh = by1 - by0
    tx = bx0 + (bw - tw) // 2 - bb[0]
    ty = by0 + (bh - th) // 2 - bb[1]

    edge_img = Image.new("L", (104, 32), 255)
    ImageDraw.Draw(edge_img).text((tx, ty), label_text, fill=0, font=f,
                                  stroke_width=2, stroke_fill=0)
    fill_img = Image.new("L", (104, 32), 255)
    ImageDraw.Draw(fill_img).text((tx, ty), label_text, fill=0, font=f)

    # Allow text rendering to draw a few pixels OUTSIDE the kanji bbox
    # (font_size 12 sometimes overshoots by 1-2 px above or sides).
    # Iterate over a slightly larger area to apply text pixels.
    for y in range(max(0, by0 - 2), min(32, by1 + 2)):
        for x in range(max(0, bx0 - 2), min(104, bx1 + 2)):
            if fill_img.getpixel((x, y)) < 128:
                pixels[y][x] = 14  # text fill (light)
            elif edge_img.getpixel((x, y)) < 128:
                pixels[y][x] = 3   # text edge (dark)

    _back_sprite_write_back(tile_bytes, start_tile, pixels)


def patch_album(rom, arm9, orig_rom):
    """Patch album.R00 chunk 0 — Back button at tile 322.

    Chunk 0 is raw ANCG (366 tiles, NOT LZSS-compressed).  The Back
    button is 3 sprites starting at chunk-tile 322 (sprite layout
    8w + 4w + 1w = 13w × 4h = 104×32 px).
    """
    cur_data = bytearray(rom.getFileByName("bmp/album.R00"))
    entries = [read_chunk_entry(arm9, ALBUM_TABLE, i) for i in range(63)]
    c_o, c_s = entries[0]

    # Chunk 0 is raw ANCG: 8-byte header + tile data (no LZSS)
    tile_bytes = bytearray(cur_data[c_o + 8:c_o + c_s])
    # Match the shared in-game Back exactly (font 14, white fill + thin
    # outline, bbox x(38,76) y(11,29)).  The album Back is the same
    # [B] 戻る design, and the 8+4+1 sprite at tile 314 maps onto the
    # sysmenu renderer with sprite_starts 314/346/362.  Replaces the old
    # _patch_back_sprite_at (font 12, stroke_width 2) whose tight clear +
    # 2-px stroke overshoot left a dark artifact above the label.
    _clear_and_render_sysmenu_button(
        tile_bytes, [314, 346, 362], [8, 4, 1], "Back", 14,
        (38, 76), (11, 29))
    print(f"  album chunk 0: Back at tile 314 (8+4+1 sprite, shared style)")

    _draw_page_label(tile_bytes, 208)
    print("  album chunk 0: PAGE at tile 208")

    cur_data[c_o + 8:c_o + c_s] = tile_bytes
    rom.setFileByName("bmp/album.R00", bytes(cur_data))


def _patch_back_sprite_16w_at(tile_bytes, start_tile, label_text="Back"):
    """Variant of _patch_back_sprite_at for the S1 Extras sub-menu layout.

    Sprite is 16w × 4h (= 128×32 px) composed of two 8w × 4h OBJ sprites
    side-by-side (NOT the 8+4+1 = 13w layout of album/sound). Each 8w
    sub-sprite is row-major within itself.

    Empirically measured kanji bbox: x=46-72, y=5-18 (much higher than
    album's y=13-26 — the same byte pattern shows in a different Y
    position because the OBJ tiles are read as a different sprite shape).
    """
    from collections import Counter

    # Source tile mapping (display row, display col) → chunk tile index.
    def src_tile_16w(dr, dc):
        if dc < 8:
            return start_tile + dr * 8 + dc
        else:
            return start_tile + 32 + dr * 8 + (dc - 8)

    # Build 128×32 canvas
    pixels = [[0] * 128 for _ in range(32)]
    for dr in range(4):
        for dc in range(16):
            ti = src_tile_16w(dr, dc)
            tile = tile_bytes[ti * 32:(ti + 1) * 32]
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    if bi >= len(tile):
                        continue
                    pixels[dr * 8 + y][dc * 8 + x] = tile[bi] & 0xF
                    pixels[dr * 8 + y][dc * 8 + x + 1] = (tile[bi] >> 4) & 0xF

    # Tight kanji bbox for S1 (Extras sub-menu)
    bx0, bx1 = 45, 73
    by0, by1 = 4, 19

    # Per-row mode background within bbox
    bg_row = [0] * 32
    for y in range(by0, by1):
        vals = [pixels[y][x] for x in range(bx0, bx1)]
        bg_row[y] = Counter(vals).most_common(1)[0][0]

    for y in range(by0, by1):
        bg = bg_row[y]
        for x in range(bx0, bx1):
            if pixels[y][x] != bg:
                pixels[y][x] = bg

    f = ImageFont.truetype(FONT_PATH, 12)
    bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
        (0, 0), label_text, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    bw, bh = bx1 - bx0, by1 - by0
    tx = bx0 + (bw - tw) // 2 - bb[0]
    ty = by0 + (bh - th) // 2 - bb[1]

    edge_img = Image.new("L", (128, 32), 255)
    ImageDraw.Draw(edge_img).text((tx, ty), label_text, fill=0, font=f,
                                  stroke_width=2, stroke_fill=0)
    fill_img = Image.new("L", (128, 32), 255)
    ImageDraw.Draw(fill_img).text((tx, ty), label_text, fill=0, font=f)

    for y in range(max(0, by0 - 2), min(32, by1 + 2)):
        for x in range(max(0, bx0 - 2), min(128, bx1 + 2)):
            if fill_img.getpixel((x, y)) < 128:
                pixels[y][x] = 14
            elif edge_img.getpixel((x, y)) < 128:
                pixels[y][x] = 3

    # Write canvas back into tile bytes
    for dr in range(4):
        for dc in range(16):
            ti = src_tile_16w(dr, dc)
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    lo = pixels[dr * 8 + y][dc * 8 + x] & 0xF
                    hi = pixels[dr * 8 + y][dc * 8 + x + 1] & 0xF
                    tile_bytes[ti * 32 + bi] = lo | (hi << 4)


def patch_title_back_button(rom, arm9, orig_rom):
    """Patch title.R00 chunk 2 — Back button at tile 704 (block 7).

    S1's Extras sub-menu uses a DIFFERENT OAM sprite layout than S2/S3:
    two 8w × 4h sprites side-by-side (idx 8 + idx 9 in S1's SUB OAM),
    making a 16w × 4h = 128×32 px combined display.

    The shared signature search matched chunk 2 offset 22536 = tile 704,
    which is where OAM sprite idx 8 reads from. Patching at tile 696
    (album-style layout) caused the "ck elevated" misalignment.
    """
    cur_data = bytes(rom.getFileByName("bmp/title.R00"))
    entries = [read_chunk_entry(arm9, TITLE_TABLE, i) for i in range(4)]
    c_o, c_s = entries[2]
    ancg, _ = decode_lzss_blob(cur_data[c_o:c_o + c_s])
    ancg_header = ancg[:8]
    tile_bytes = bytearray(ancg[8:])

    # Match the shared in-game Back style (font 14, white fill 14 + thin
    # outline 3).  This is the 16w (two 8x4 sprites) layout, so the text
    # band sits HIGHER than the 104px buttons: original 戻る is at x47-72
    # y5-18 (vertical centre ~11.5), so we clear/centre on bbox x(40,78)
    # y(5,20) -> "Back" lands at centre y11.5 where 戻る sat (user-tuned
    # 1px down from y(4,19), verified in-game on the Extras screen).
    # Replaces _patch_back_sprite_16w_at (font 12, stroke_width 2) that
    # left a halo + small font.
    _clear_and_render_sysmenu_button(
        tile_bytes, [704, 736], [8, 8], "Back", 14,
        (40, 78), (5, 20))
    print(f"  title.R00 chunk 2: Back at tile 704 (16w×4h, shared style)")

    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)

    rebuild_r00(rom, arm9, "bmp/title.R00", TITLE_TABLE, entries, cur_data,
                {2: compressed})


SOUND_TABLE = 0x02079F74


def patch_sound_back_button(rom, arm9, orig_rom):
    """Patch sound.R00 chunk 4 — Back button at tile 8.

    Same 13×4 sprite layout as album/title. Chunk 4 is LZSS-compressed.
    Runs AFTER patch_r00_with_table for sound (which rewrites whole
    sound.R00 from orig_rom) — so we read the current `rom` state.
    """
    cur_data = bytes(rom.getFileByName("bmp/sound.R00"))
    # sound.R00 has 32 chunk-table entries
    entries = [read_chunk_entry(arm9, SOUND_TABLE, i) for i in range(32)]
    c_o, c_s = entries[4]
    ancg, _ = decode_lzss_blob(cur_data[c_o:c_o + c_s])
    ancg_header = ancg[:8]
    tile_bytes = bytearray(ancg[8:])

    # Match the shared in-game Back (font 14, white fill 14 + thin outline
    # 3, bbox x(38,76) y(11,29)).  Same [B] 戻る design / 8+4+1 sprite as
    # album, here at tile 0 -> sprite_starts 0/32/48.  Replaces the old
    # _patch_back_sprite_at (font 12, stroke_width 2) that left a halo.
    _clear_and_render_sysmenu_button(
        tile_bytes, [0, 32, 48], [8, 4, 1], "Back", 14,
        (38, 76), (11, 29))
    print(f"  sound.R00 chunk 4: Back at tile 0 (8+4+1 sprite, shared style)")

    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)

    rebuild_r00(rom, arm9, "bmp/sound.R00", SOUND_TABLE, entries, cur_data,
                {4: compressed})


def patch_mg_sel(rom, arm9, orig_rom):
    """Patch mg_sel.R00 chunk 1: Back and Play on the Extras > Mini Game screen.

    Both are 104x32 buttons made of 8+4+1 tile wide sprites, like the Back
    button in album/sound: Back at tiles 0/32/48, Play at 52/84/100.
    """
    fname = "bmp/mg_sel.R00"
    cur = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, MG_SEL_TABLE, i) for i in range(3)]
    o, s = read_chunk_entry(orig_rom.arm9, MG_SEL_TABLE, 1)
    dec, _ = decode_lzss_blob(bytes(orig_rom.getFileByName(fname)[o:o + s]))
    tiles = bytearray(dec[8:])
    for starts, text, xs in (([0, 32, 48], "Back", (38, 76)),
                             ([52, 84, 100], "Play", (25, 63))):
        _clear_and_render_sysmenu_button(tiles, starts, [8, 4, 1], text, 14, xs, (11, 29),
                                         height_of="Back")
    print("  mg_sel.R00 chunk 1: Back, Play")
    rebuild_r00(rom, arm9, fname, MG_SEL_TABLE, entries, cur,
                {1: compress_with_header(bytes(dec[:8]) + bytes(tiles))})


# ── Sevens (mg0.R00[3]) Pass / OK buttons ─────────────────────────────
# The card-game Sevens screen's bottom action buttons are sub-OBJ sprites
# sourced from mg0.R00 chunk 3 (688 tiles).  Located + tile-mapped via a
# live sub-OBJ VRAM dump (debug/sevens_subobj_*.bin) signature-matched back
# to this chunk.  Each button is an 8x4 (64x32) sprite read from a contiguous
# 32-tile base:
#   Pass : base tile 328  ([B] icon box on the LEFT x0-32, パス text x34-62)
#   OK-L : base tile 392  (frame box + 決 + 定-left, text x14-62)
#   OK-R : base tile 424  (定-right x0-28, then the [A] icon box x29-50)
# PALETTE TRUTH (corrected): these sprites use the SUB-OBJ standard palette at
# 0x05000600, row 4 — a GREEN ramp (earlier work used a wrong palette dump that
# showed blue).  In pal 4: idx1=dark-green ("black"), idx10/13 = the button's
# horizontal STRIPE field (bright-green / yellow-green alternating per row),
# idx4 = the bright-green FRAME band + the vertical divider line, idx15 = white
# frame edge.  The kanji are darker strokes (idx 1,2,3,5,6,7,8,9,11,12) drawn ON
# the idx-10/13 stripe field.
#
# So to obfuscate WITHOUT destroying the design: per row, replace the kanji-ink
# pixels in the text span with THAT ROW'S stripe colour (the modal of idx 10/13
# sampled from a clean part of the row), preserving the horizontal stripes, the
# idx-4 vertical divider line, the frame bands, and the [B]/[A] icon boxes.
# Then render the EN label in idx 1 (dark green = "black") so it reads like text.
MG0_TABLE = 0x02064DA4
MG0_SEVENS_CHUNK = 3
MG0_STRIPE = {10, 13}            # the horizontal stripe-field colours (per row)
MG0_PRESERVE = {0, 4, 15}        # transparent, vertical line / frame band, white edge
MG0_TEXT_FILL = 15               # white glyph fill (matches the other [A]/[B] buttons)
MG0_TEXT_EDGE = 1                # dark-green 1px outline, reads as black
# bases, text, clear_x0, clear_x1, draw_text, draw_cx, align.  Each pill is a
# 128x32 two-sprite cluster rendered on a joined canvas.  Every pill has two
# idx-4 red vertical lines bounding its text field (measured on the originals,
# tools/_mg0_lines_probe.py): [B]-left pills at x33-34 / x113-114, [A]-right
# pills at x13-14 / x93-94.  draw_cx = the midpoint of those lines; most labels
# center between the red lines (user feedback 2026-06-11).  Pass is the one
# exception: it is LEFT-aligned to its left red line, because the live pass-
# count markers render to the right of the label in-game (so it must sit by the
# [B] box like the original パス did — user feedback 2026-06-13).
MG0_SEVENS_BUTTONS = [
    ((328, 360), "Pass",     36, 113, True, 74, "left"),    # パス   ([B] left)
    ((392, 424), "OK",       16,  93, True, 54, "center"),  # 決定   ([A] right)
    # Post-game pair missed by the original live-dump survey (the dump captured
    # the PLAYING state only; FIND-007, 2026-06-11 audit — located by the ARM9
    # OAM-spec carve, specs 38/39 @0x02064E36).
    ((456, 488), "Continue", 36, 113, True, 74, "center"),  # 続ける ([B] left)
    ((520, 552), "Quit",     16,  93, True, 54, "center"),  # 終了   ([A] right)
]


def patch_mg0_sevens_buttons(rom, arm9, orig_rom):
    """Translate the Sevens Pass/決定/続ける/終了 buttons in mg0.R00 chunk 3,
    preserving the [B]/[A] icon boxes, rounded frames, and PPP pellet sprites."""
    fname = "bmp/mg0.R00"
    cur_data = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, MG0_TABLE, i) for i in range(19)]
    c_o, c_s = entries[MG0_SEVENS_CHUNK]
    ancg, _ = decode_lzss_blob(cur_data[c_o:c_o + c_s])
    ancg_header = ancg[:8]
    tile_bytes = bytearray(ancg[8:])

    W_T, H_T = 8, 4
    cw, ch = W_T * 8, H_T * 8

    def build(bases):
        cv = [[0] * (cw * len(bases)) for _ in range(ch)]
        for bi, base in enumerate(bases):
            for t in range(W_T * H_T):
                ct = base + t
                tc, tr = t % W_T, t // W_T
                for y in range(8):
                    for x in range(0, 8, 2):
                        b = tile_bytes[ct * 32 + y * 4 + x // 2]
                        cv[tr * 8 + y][bi * cw + tc * 8 + x] = b & 0xF
                        cv[tr * 8 + y][bi * cw + tc * 8 + x + 1] = (b >> 4) & 0xF
        return cv

    def write_back(bases, cv):
        for bi, base in enumerate(bases):
            for t in range(W_T * H_T):
                ct = base + t
                tc, tr = t % W_T, t // W_T
                for y in range(8):
                    for x in range(0, 8, 2):
                        lo = cv[tr * 8 + y][bi * cw + tc * 8 + x] & 0xF
                        hi = cv[tr * 8 + y][bi * cw + tc * 8 + x + 1] & 0xF
                        tile_bytes[ct * 32 + y * 4 + x // 2] = lo | (hi << 4)

    from collections import Counter

    # P3 (2026-06-11 audit, FIND-008 counter plate): the のこり/パス opponent
    # plate = spec 1, tiles 0-31, ONE 64x32 sprite.  Labels are LEFT-aligned
    # (the live counts render to their right); JP style = ink 3 strokes inside
    # a white (15) halo on the d/b (13/11) stripe field; corner rivets and
    # edge columns stay untouched (wipe zone x4-30 inside each label band).
    plate = build((0,))
    f_pl = ImageFont.truetype(SCHED_OVAL_FONT_PATH, 9)
    for pl_text, py0, py1 in [("Left", 5, 16), ("Pass", 16, 28)]:
        for y in range(py0, py1):
            stripe_vals = [plate[y][x] for x in range(31, 59)
                           if plate[y][x] in (11, 13)]
            stripe = (Counter(stripe_vals).most_common(1)[0][0]
                      if stripe_vals else 13)
            for x in range(4, 31):
                if plate[y][x] not in (11, 13):
                    plate[y][x] = stripe
        bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
            (0, 0), pl_text, font=f_pl)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        tx = 4 - bb[0]
        ty = (py0 + py1 - th) // 2 - bb[1]
        fimg = Image.new("L", (64, 32), 255)
        ImageDraw.Draw(fimg).text((tx, ty), pl_text, fill=0, font=f_pl)
        himg = Image.new("L", (64, 32), 255)
        ImageDraw.Draw(himg).text((tx, ty), pl_text, fill=0, font=f_pl,
                                  stroke_width=1, stroke_fill=0)
        for y in range(py0, py1):
            for x in range(4, 31):
                if fimg.getpixel((x, y)) < 128:
                    plate[y][x] = 3
                elif himg.getpixel((x, y)) < 128:
                    plate[y][x] = 15
    write_back((0,), plate)
    print("  mg0 sevens plate: Left/Pass (t0-31)")

    # P7 (2026-06-11 audit): the twelve opponent NAME plates (specs 2-13,
    # tiles 32-223): each = two 32x16 sprites (4x2 tiles).  Same style as
    # the counter plate — ink 3 + white halo 15, centered on the stripe
    # field between the riveted frame columns (wipe zone x7-56, rows 3-15).
    names = ["Nana", "Hachi", "Yasu", "Nobu", "Shin", "Ren",
             "Takumi", "Reira", "Naoki", "Misato", "Junko", "Kyosuke"]
    f_nm = ImageFont.truetype(SCHED_OVAL_FONT_PATH, 10)
    for pi, name in enumerate(names):
        nbase = 32 + pi * 16
        cv = [[0] * 64 for _ in range(16)]
        for si, t0 in enumerate((nbase, nbase + 8)):
            for i in range(8):
                tx8, ty8 = i % 4, i // 4
                for y in range(8):
                    for x in range(0, 8, 2):
                        b = tile_bytes[(t0 + i) * 32 + y * 4 + x // 2]
                        cv[ty8 * 8 + y][si * 32 + tx8 * 8 + x] = b & 0xF
                        cv[ty8 * 8 + y][si * 32 + tx8 * 8 + x + 1] = \
                            (b >> 4) & 0xF
        for y in range(3, 16):
            sv = [cv[y][x] for x in range(7, 14) if cv[y][x] in (11, 13)]
            stripe = Counter(sv).most_common(1)[0][0] if sv else 13
            for x in range(7, 57):
                if cv[y][x] not in (11, 13):
                    cv[y][x] = stripe
        bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
            (0, 0), name, font=f_nm)
        bb = _level(bb, f_nm)
        ntx = 32 - (bb[2] - bb[0]) // 2 - bb[0]
        nty = 9 - (bb[3] - bb[1]) // 2 - bb[1]
        fimg = Image.new("L", (64, 16), 255)
        ImageDraw.Draw(fimg).text((ntx, nty), name, fill=0, font=f_nm)
        himg = Image.new("L", (64, 16), 255)
        ImageDraw.Draw(himg).text((ntx, nty), name, fill=0, font=f_nm,
                                  stroke_width=1, stroke_fill=0)
        for y in range(3, 16):
            for x in range(7, 57):
                if fimg.getpixel((x, y)) < 128:
                    cv[y][x] = 3
                elif himg.getpixel((x, y)) < 128:
                    cv[y][x] = 15
        for si, t0 in enumerate((nbase, nbase + 8)):
            for i in range(8):
                tx8, ty8 = i % 4, i // 4
                for y in range(8):
                    for x in range(0, 8, 2):
                        lo = cv[ty8 * 8 + y][si * 32 + tx8 * 8 + x] & 0xF
                        hi = cv[ty8 * 8 + y][si * 32 + tx8 * 8 + x + 1] & 0xF
                        tile_bytes[(t0 + i) * 32 + y * 4 + x // 2] = \
                            lo | (hi << 4)
    print("  mg0 sevens name plates: " + ", ".join(names))

    ITY0, ITY1 = 3, 20   # interior rows (keep top/bottom frame bands at y0-2,21-23)
    for bases, text, tx0, tx1, draw, draw_cx, align in MG0_SEVENS_BUTTONS:
        bw = cw * len(bases)
        cv = build(bases)
        # Per row, find the stripe colour (the modal idx-10/13 in the text span)
        # and replace the kanji ink with it, preserving the horizontal stripes,
        # the idx-4 vertical line, and the white frame edges (MG0_PRESERVE).
        for y in range(ITY0, ITY1):
            stripe_vals = [cv[y][x] for x in range(tx0, tx1)
                           if cv[y][x] in MG0_STRIPE]
            stripe = (Counter(stripe_vals).most_common(1)[0][0]
                      if stripe_vals else 13)
            for x in range(tx0, tx1):
                if cv[y][x] not in MG0_PRESERVE and cv[y][x] not in MG0_STRIPE:
                    cv[y][x] = stripe
        if draw:
            # Render the EN label as white fill + 1px dark edge (the style of
            # the game's other [A]/[B] buttons — user feedback 2026-06-11),
            # centred on draw_cx and raised ~4px like the approved originals.
            f = ImageFont.truetype(FONT_PATH, 11)
            bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
                (0, 0), text, font=f)
            bb = _level(bb, f)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            if align == "left":     # sit by the left red line (pass markers
                tx = tx0 + 1 - bb[0]  # render to the right of the label)
            else:
                tx = draw_cx - tw // 2 - bb[0]
            ty = (ch - th) // 2 - bb[1] - 4   # raised per user feedback
            fimg = Image.new("L", (bw, ch), 255)
            ImageDraw.Draw(fimg).text((tx, ty), text, fill=0, font=f)
            mask = [[fimg.getpixel((x, y)) < 128 for x in range(bw)]
                    for y in range(ch)]
            for y in range(ch):
                for x in range(tx0, tx1):
                    if cv[y][x] in MG0_PRESERVE and not mask[y][x]:
                        continue
                    if mask[y][x]:
                        cv[y][x] = MG0_TEXT_FILL
                    elif any(mask[ny][nx]
                             for ny in (y - 1, y, y + 1)
                             for nx in (x - 1, x, x + 1)
                             if 0 <= ny < ch and 0 <= nx < bw):
                        cv[y][x] = MG0_TEXT_EDGE
        write_back(bases, cv)

    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)
    new_data = rebuild_r00(rom, arm9, fname, MG0_TABLE, entries, cur_data,
                           {MG0_SEVENS_CHUNK: compressed})
    print(f"  mg0 sevens buttons: Pass/OK/Continue/Quit in "
          f"{fname}[{MG0_SEVENS_CHUNK}]: "
          f"{len(cur_data):,} -> {len(new_data):,} bytes")


# ── Top-screen date/time box: 1ヶ月目 01日 (金) -> 1 mo 01 d Fr ─────────
# The box is OBJ art from a "HUD sheet" that each scene's R00 carries its own
# copy of (same layout, different base tile). Two 64x64 sprites at x=128/192,
# y=-1 form the frame with the baked-in labels; 16x16 glyph sprites after it
# give digits 0-9, AM/PM, then the weekdays 月火水木金土日 (Mon..Sun).
# The frame fill is a dithered horizontal gradient: label ink (indices 1-9)
# is erased by copying the same-parity template row (frame rows 0/1), which
# leaves the border alone. "mo" / "d" are drawn in Verdana Bold, the closest
# system match to the game's digits, on the digits' baseline; the weekdays
# (two letters do not fit the 16px glyph at digit size) use Arial Bold 11 and
# the brackets are removed to give them the whole glyph. Font coverage maps
# onto the palette ramp 1 (ink) .. 9 (palest edge), like the game's own AA.
# Wording and look decided with the user 2026-12-15.
DATE_HUD_CHUNKS = [
    ("bmp/scenario_chr.R00", 0x02067224, 614, 5),
    ("bmp/note.R00",         0x0207E99C, 25,  1),
    ("bmp/shop.R00",         0x020810DC, 231, 1),
    ("bmp/map.R00",          0x02066580, 48,  3),
    ("bmp/market.R00",       0x020E9310, 6,   2),
    ("bmp/job.R00",          0x02081E40, 123, 0),
]
DATE_HUD_REF = ("bmp/scenario_chr.R00", 0x02067224, 5, 74)   # file, table, chunk, base tile
DATE_HUD_WEEKDAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]   # glyph slots 14..20
DATE_HUD_WEEKDAY_FONT = (find_font("arialbd.ttf"), 11)
DATE_HUD_WEEKDAY_BASELINE = 12          # glyph row
DATE_HUD_ERASE = ((28, 61), (82, 96), (96, 126))   # ヶ月目, 日, ( 金 ) incl. AA


def _hud_get(tiles, t0, wt, ht):
    """Read a wt x ht-tile 1D-mapped 4bpp sprite starting at tile t0 into rows of indices."""
    out = [[0] * (wt * 8) for _ in range(ht * 8)]
    for ty in range(ht):
        for tx in range(wt):
            base = (t0 + ty * wt + tx) * 32
            for y in range(8):
                for x in range(8):
                    b = tiles[base + y * 4 + x // 2]
                    out[ty * 8 + y][tx * 8 + x] = (b >> 4) if x & 1 else (b & 15)
    return out


def _hud_put(tiles, t0, wt, ht, px):
    for ty in range(ht):
        for tx in range(wt):
            base = (t0 + ty * wt + tx) * 32
            for y in range(8):
                for x in range(0, 8, 2):
                    lo = px[ty * 8 + y][tx * 8 + x]; hi = px[ty * 8 + y][tx * 8 + x + 1]
                    tiles[base + y * 4 + x // 2] = (lo & 15) | ((hi & 15) << 4)


def _hud_text(canvas, text, font_spec, x0, baseline, centre_width=None,
              ramp=tuple(range(1, 10))):
    """Draw text with a TrueType font, coverage mapped onto `ramp` (ink first,
    palest edge last; default palette 1..9).

    The bottom of the font's digits lands on `baseline`. With centre_width, the
    text is centred in columns [x0, x0 + centre_width).
    """
    f = ImageFont.truetype(*font_spec)
    bb = f.getbbox(text)
    w = bb[2] - bb[0]
    im = Image.new("L", (w + 2, 32), 0)
    ImageDraw.Draw(im).text((1 - bb[0], 0), text, font=f, fill=255)
    top = baseline - (f.getbbox("0")[3] - 1)
    if centre_width is not None:
        x0 += (centre_width - im.width) // 2
    for y in range(im.height):
        for x in range(im.width):
            c = im.getpixel((x, y)) / 255
            Y, X = top + y, x0 + x
            if c > 0.15 and 0 <= Y < len(canvas) and 0 <= X < len(canvas[0]):
                canvas[Y][X] = ramp[round((1 - c) * (len(ramp) - 1))]


def date_hud_edit(tiles, base):
    """Apply the date-box edits to a HUD sheet whose frame starts at tile `base`."""
    # Frame: two 64x64 sprites side by side -> one 128x64 canvas.
    left = _hud_get(tiles, base, 8, 8); right = _hud_get(tiles, base + 64, 8, 8)
    canvas = [left[y] + right[y] for y in range(64)]
    for (x0, x1) in DATE_HUD_ERASE:
        for y in range(4, 16):
            for x in range(x0, x1):
                if 1 <= canvas[y][x] <= 9:              # ink / AA only, keep the border
                    canvas[y][x] = canvas[y % 2][x]
    # Line 1 itself ("1st month  Fri 1st") is drawn at run time by Hook 8 into
    # these frame tiles (see patch_date_box_data); the frame ships blank.
    _hud_put(tiles, base, 8, 8, [row[:64] for row in canvas])
    _hud_put(tiles, base + 64, 8, 8, [row[64:] for row in canvas])
    # Weekday glyphs (16x16, 2x2 tiles) at glyph slots 14..20.
    for i, label in enumerate(DATE_HUD_WEEKDAYS):
        g = [[0] * 16 for _ in range(16)]
        _hud_text(g, label, DATE_HUD_WEEKDAY_FONT, 0, DATE_HUD_WEEKDAY_BASELINE, centre_width=16)
        _hud_put(tiles, base + 128 + 4 * (14 + i), 2, 2, g)


def patch_date_hud(rom, arm9, orig_rom):
    """Translate the date/time box labels in every scene's HUD sheet."""
    ref_file, ref_table, ref_chunk, ref_base = DATE_HUD_REF
    oa = orig_rom.arm9
    o, s = read_chunk_entry(oa, ref_table, ref_chunk)
    ref_tiles = decode_lzss_blob(bytes(orig_rom.getFileByName(ref_file))[o:o + s])[0][8:]
    key = ref_tiles[ref_base * 32:(ref_base + 4) * 32]        # first 4 frame tiles
    for fname, table_addr, n_entries, chunk_idx in DATE_HUD_CHUNKS:
        cur_data = bytes(rom.getFileByName(fname))
        entries = [read_chunk_entry(arm9, table_addr, i) for i in range(n_entries)]
        c_o, c_s = entries[chunk_idx]
        ancg, _ = decode_lzss_blob(cur_data[c_o:c_o + c_s])
        tiles = bytearray(ancg[8:])
        pos = bytes(tiles).find(key)
        if pos < 0 or pos % 32:
            raise RuntimeError(f"date HUD: frame not found in {fname}[{chunk_idx}]")
        base = pos // 32
        date_hud_edit(tiles, base)
        new_data = rebuild_r00(rom, arm9, fname, table_addr, entries, cur_data,
                               {chunk_idx: compress_with_header(ancg[:8] + bytes(tiles))})
        print(f"  date HUD: {fname}[{chunk_idx}] base tile {base}: "
              f"{len(cur_data):,} -> {len(new_data):,} bytes")


# ── Schedule screen: 4日(月) tab, 今日 button, 1ヶ月目 header, weekday row ─
# Same wording and fonts as the date box ("d", "mo", two-letter weekdays).
# Found live on the Schedule screen (main room -> R -> A), 2026-12-16:
# * Chunk 1 = main OBJ sheet, palette 0 (pink tab) / 1 (yellow Today pill).
#   The tab is two sprites at y=-8: tiles 0 (64x32, x=16, holds 日( ) and
#   32 (32x32, x=80, holds ")"). The day digits are 16x16 sprites at x=41
#   (and x=31 for the tens); the weekday is a 16x16 sprite at x=73 from the
#   glyphs at tile 88 + 4*i, Mon-first (月火水木金土日). 今日 = tiles 116
#   (64x32, palette 1, x=113, y=-8).
# * Chunk 4 = sub OBJ sheet, palette 0: the header is three sprites at y=-5:
#   tile 0 the month digit (x=96), 24 = ヶ月 (32x32, x=113), 40 = 目 (16x32,
#   x=145). "mo" is drawn across the last two as one 48x32 canvas.
# * Chunk 3 = sub BG2, 8bpp; tile data starts at byte 220 and is a straight
#   copy of VRAM 0x06210000. The weekday row is map rows 4-5, cols 4-27
#   (tiles 0x27-0x3E and 0x3F-0x56, each used once in the map); the kanji ink
#   lies only in those rows except the tip of 月, which reaches into row 3
#   (tile 0x19, also used once). Neither the 8bpp palette nor the tilemap is
#   stored raw in the chunk, so the ink ramps below are palette indices read
#   off the live palette (RGB in the comments).
SCHED_TABLE_ENTRIES = 6
SCHED_TAB_RAMP = (1, 2, 3, 4, 6, 7, 8, 9, 10, 11)     # main OBJ pal 0, dark->pale (5 is the grey shadow)
SCHED_TAB_BODY = (12, 13, 14)                          # pink body shades
SCHED_TAB_SPRITES = ((0, 8, 36, 60), (32, 4, 6, 16))   # (tile, width in tiles, erase x0, x1)
SCHED_TAB_ROWS = (13, 26)                              # rows between the two white stripes
SCHED_TAB_DIGIT = 52            # game digit "1" glyph (16x16), used to set the text rows
SCHED_TAB_DARK = (1, 2, 3, 4)   # ink indices that count as the glyph body when aligning
# Tab "Fri 1st" (user pick 2026-12-16): drawn by Hook 7 (build_boot_hook.py) from
# 32x16 sprites appended to chunk 1: "1st".."31st", then "Sun".."Sat". Each
# label's ink starts at column 0; Hook 7 centres weekday + GAP + day on CX
# using the widths step 7 writes into its data block.
SCHED_TAB_FONT = (find_font("verdanab.ttf"), 12)
SCHED_TAB_SUP_FONT = (find_font("verdanab.ttf"), 8)
SCHED_TAB_WEEKDAYS = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")   # 0 = Sun, as the game counts
SCHED_TAB_CX = 62               # tab body centre (tab sprite spans x 16-111)
SCHED_TAB_GAP = 4
SCHED_TAB_DATA_MAGIC = b"SCHEDTAB"
SCHED_TODAY = (116, ("Today", find_font("arialnb.ttf"), 11), 22, 52, 22)  # 1px fill to the rim each side
SCHED_TODAY_RAMP = (1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13)   # main OBJ pal 1 (3 = grey shadow)
SCHED_TODAY_KEEP = (0, 3, 14, 15)                      # transparent, shadow, body, rim
SCHED_HEADER_INK = (3, 15, 1)                          # sub OBJ pal 0: blue core, white rim, dark outline
# Header "1st month" / "2nd month" / "3rd month", drawn with our own numbers
# and centred (user pick, 2026-12-16: big number, small raised ordinal).
# The bottom screen's sprites come from ARM9 data, no code involved:
# * object table (8-byte records: 4, frame, centre x, centre y): object 70
#   shows the month number (frames 22-24, one per month), object 71 = frame 25.
# * frame list: kind 0 = one sprite (0, tile, shape<<4 | size); kind 1 = an
#   inline part list of (tile, shape<<4 | size, x, y) ended by -1. Frames
#   22-24 were 16x32 digits, frame 25 was ヶ月 (32x32) + 目 (16x32).
# Each month frame becomes one 64x32 sprite with "Nst" right-aligned in it, and
# frame 25 "month" as a 64x32 + a 32x32 part (record sizes unchanged). Every tile
# of chunk 4 is in use, so the 144 new tiles are appended to the chunk (VRAM bank
# D is 128 KB; no frame of this screen uses tiles past 339).
SCHED_HDR_OBJS = (0x0207FE60, 0x0207FE68)      # object records for frames 22 and 25
SCHED_HDR_OBJ_ORIG = (bytes.fromhex("0400160068001b00"), bytes.fromhex("0400190089001b00"))
SCHED_HDR_FRAMES = 0x0208002C                  # frames 22, 23, 24 (6 bytes each), then 25
SCHED_HDR_FRAMES_ORIG = bytes.fromhex(
    "000000002200" "000008002200" "000010002200"                 # kind 0: tile, 16x32
    "0100" "1800020000000000" "2800220020000000" "ffff")       # kind 1: ヶ月, 目, end
SCHED_HDR_NUM_FONT = (find_font("verdanaz.ttf"), 22)
SCHED_HDR_SUP = ((find_font("verdanaz.ttf"), 13), 7, 2)   # font, raise, advance gap
SCHED_HDR_WORD = ("month", (find_font("verdanaz.ttf"), 19))
SCHED_HDR_BASELINE = 24                        # sprite row (sprites sit at y=-5, like the JP)
SCHED_HDR_GAP = 2                              # px between the ordinal's outline and "month"'s
SCHED_HDR_Y = 27                               # object centre y (unchanged)
SCHED_BG_TILE_OFS = 220
SCHED_ROW_TILES = (                                    # map rows 3-5, cols 4-27 (entry & 0x3FF, hflip bit 0x400)
    [0x16, 0x17, 0x17, 0x18, 0x17, 0x19, 0x1A, 0x1B, 0x1C, 0x1D, 0x1E, 0x17,
     0x17, 0x1F, 0x41D, 0x20, 0x21, 0x22, 0x23, 0x23, 0x24, 0x17, 0x25, 0x26],
    list(range(0x27, 0x3F)),
    list(range(0x3F, 0x57)),
)
SCHED_ROW_BG = 39                                      # (136,176,72) cell fill
SCHED_ROW_CELLS = [                                    # label, ink ramp (dark -> pale)
    ("Su", (9, 14, 18, 21, 29, 36)),                   # red   (128,64,48) .. (128,168,72)
    ("Mo", (7, 11, 13, 16, 19, 24, 28, 36)),           # green (64,96,16)  .. (128,168,72)
    ("Tu", (7, 11, 13, 16, 19, 24, 28, 36)),
    ("We", (7, 11, 13, 16, 19, 24, 28, 36)),
    ("Th", (7, 11, 13, 16, 19, 24, 28, 36)),
    ("Fr", (7, 11, 13, 16, 19, 24, 28, 36)),
    ("Sa", (10, 15, 20, 27, 36)),                      # blue  (80,72,128) .. (128,168,72)
]
SCHED_ROW_BASELINE = 18                                # canvas row (map row 3 = rows 0-7)


def _sched_weekday_row(c3):
    """Erase 日月火水木金土 from the sub BG2 cells and draw Su..Sa (in place)."""
    def tile_px(t):
        b = SCHED_BG_TILE_OFS + t * 64
        return [list(c3[b + y * 8:b + y * 8 + 8]) for y in range(8)]

    canvas = [[0] * 192 for _ in range(24)]
    for r, row in enumerate(SCHED_ROW_TILES):
        for c, e in enumerate(row):
            px = tile_px(e & 0x3FF)
            for y in range(8):
                for x in range(8):
                    canvas[r * 8 + y][c * 8 + x] = px[y][7 - x if e & 0x400 else x]
    # Cell interiors = runs of the fill colour on a clean row (canvas row 21).
    runs, x = [], 0
    while x < 192:
        if canvas[21][x] == SCHED_ROW_BG:
            x0 = x
            while x < 192 and canvas[21][x] == SCHED_ROW_BG:
                x += 1
            runs.append((x0, x))
        x += 1
    if len(runs) != 7 or any(b - a != 22 for a, b in runs):
        raise RuntimeError(f"schedule weekday row: unexpected cells {runs}")
    for (x0, x1), (label, ramp) in zip(runs, SCHED_ROW_CELLS):
        for y in range(6, 22):              # rows 5 and 22 hold the corner pixels
            for x in range(x0, x1):
                canvas[y][x] = SCHED_ROW_BG
        _hud_text(canvas, label, DATE_HUD_WEEKDAY_FONT, x0, SCHED_ROW_BASELINE,
                  centre_width=x1 - x0, ramp=ramp)
    # Write back. No tile of rows 3-5 is used anywhere else in the map; the
    # ones used twice here (0x17, 0x23, 0x1D and its mirror) must come out the
    # same at every use (0x23 carries faint AA of 金's top in both copies).
    done = {}
    for r, row in enumerate(SCHED_ROW_TILES):
        for c, e in enumerate(row):
            t, flip = e & 0x3FF, e & 0x400
            px = [[canvas[r * 8 + y][c * 8 + (7 - x if flip else x)] for x in range(8)]
                  for y in range(8)]
            if t in done:
                if done[t] != px:
                    raise RuntimeError(f"schedule weekday row: tile 0x{t:X} differs between its uses")
                continue
            done[t] = px
            b = SCHED_BG_TILE_OFS + t * 64
            for y in range(8):
                c3[b + y * 8:b + y * 8 + 8] = bytes(px[y])


def _sched_outlined_text(canvas, text, font_spec, x0, baseline, ink):
    """Header style: solid blue glyph, 1px white rim and 1px dark outline
    around it (the month digit's look; a rim inside the glyph left the thin
    strokes hollow)."""
    core, rim, outline = ink
    f = ImageFont.truetype(*font_spec)
    bb = f.getbbox(text)
    im = Image.new("L", (bb[2] - bb[0] + 8, 40), 0)
    ImageDraw.Draw(im).text((4 - bb[0], 4), text, font=f, fill=255)
    H, W = len(canvas), len(canvas[0])
    top = baseline - (4 + f.getbbox("0")[3] - 1)
    glyph = {(x0 - 4 + x, top + y) for y in range(im.height) for x in range(im.width)
             if im.getpixel((x, y)) >= 128}

    def grow(s):
        return s | {(x + dx, y + dy) for x, y in s for dx in (-1, 0, 1) for dy in (-1, 0, 1)}

    rimmed = grow(glyph)
    for layer, idx in ((grow(rimmed), outline), (rimmed, rim), (glyph, core)):
        for x, y in layer:
            if 0 <= x < W and 0 <= y < H:
                canvas[y][x] = idx


def _ink_cols(cv):
    cols = [x for x in range(len(cv[0])) if any(row[x] for row in cv)]
    return cols[0], cols[-1]


def _sched_header(arm9, orig_arm9, c4):
    """Draw "1st/2nd/3rd" + "month" into new chunk-4 tiles and re-point the
    header's frames and objects at them. Returns the new chunk 4."""
    A = lambda addr: addr - 0x02000000
    f0 = A(SCHED_HDR_FRAMES)
    # Step 7 runs on its own output: start these ARM9 records from the original
    # ROM (they sit below the step-6 insertion point, at the same addresses).
    n = len(SCHED_HDR_FRAMES_ORIG)
    arm9[f0:f0 + n] = orig_arm9[f0:f0 + n]
    for addr in SCHED_HDR_OBJS:
        arm9[A(addr):A(addr) + 8] = orig_arm9[A(addr):A(addr) + 8]
    if bytes(arm9[f0:f0 + len(SCHED_HDR_FRAMES_ORIG)]) != SCHED_HDR_FRAMES_ORIG:
        raise RuntimeError("schedule header: frame list is not the original")
    for addr, orig in zip(SCHED_HDR_OBJS, SCHED_HDR_OBJ_ORIG):
        if bytes(arm9[A(addr):A(addr) + 8]) != orig:
            raise RuntimeError(f"schedule header: object record 0x{addr:08X} is not the original")
    tiles = bytearray(c4[8:])
    if struct.unpack_from("<I", c4, 4)[0] != len(tiles) or len(tiles) % 32:
        raise RuntimeError("schedule header: unexpected ANCG header")
    base = len(tiles) // 32                       # 340: first new tile
    ink = SCHED_HEADER_INK

    def blank():
        return [[0] * 64 for _ in range(32)]

    # "month": left-aligned in a 96x32 canvas (frame 25 = 64x32 + 32x32 parts).
    word, wfont = SCHED_HDR_WORD
    mcv = [[0] * 96 for _ in range(32)]
    _sched_outlined_text(mcv, word, wfont, 4, SCHED_HDR_BASELINE, ink)
    ma, mb = _ink_cols(mcv)
    if ma == 0 or mb >= 95:
        raise RuntimeError("schedule header: 'month' does not fit its canvas")
    mcv = [row[ma:] + [0] * ma for row in mcv]
    m_w = mb - ma + 1
    # "1st" / "2nd" / "3rd": number then raised ordinal, right-aligned.
    sfont, rise, gap = SCHED_HDR_SUP
    nums = []
    def ink_after(text, font, x, base):
        probe = [[0] * 96 for _ in range(32)]
        _sched_outlined_text(probe, text, font, x, base, ink)
        return _ink_cols(probe)

    # Ordinal spacing is set by ink, not by font advance (the italic "1" carries
    # extra side bearing, so advance-based spacing left "1 st" 1 px wider). The
    # ink gap is the one "2nd" gets from the font: number advance + `gap`.
    f = ImageFont.truetype(*SCHED_HDR_NUM_FONT)
    bb = f.getbbox("2")
    ink_gap = (ink_after("nd", sfont, 4 + bb[2] - bb[0] + gap, SCHED_HDR_BASELINE - rise)[0]
               - ink_after("2", SCHED_HDR_NUM_FONT, 4, SCHED_HDR_BASELINE)[1])
    for n, suf in ((1, "st"), (2, "nd"), (3, "rd")):
        cv = [[0] * 96 for _ in range(32)]
        _sched_outlined_text(cv, str(n), SCHED_HDR_NUM_FONT, 4, SCHED_HDR_BASELINE, ink)
        num_right = _ink_cols(cv)[1]
        suf_left = ink_after(suf, sfont, 0, SCHED_HDR_BASELINE - rise)[0]
        _sched_outlined_text(cv, suf, sfont, num_right + ink_gap - suf_left,
                             SCHED_HDR_BASELINE - rise, ink)
        a, b = _ink_cols(cv)
        if a == 0 or b >= 95 or b - a + 1 > 64:
            raise RuntimeError(f"schedule header: {n}{suf} is wider than 64 px")
        nums.append(([([0] * 64 + row)[b + 1:b + 65] for row in cv], b - a + 1))
    # Layout: number sprite at [L, L+64), "month" sprite at L+64+GAP; choose L
    # so the label's centre averages x=128 over the three months.
    avg_nw = sum(w for _, w in nums) / len(nums)
    # label spans [left+64-w, left+64+GAP+m_w-1] -> centre left+64+(GAP+m_w-1-w)/2
    left = round(128 - 64 - (SCHED_HDR_GAP + m_w - 1 - avg_nw) / 2)
    mleft = left + 64 + SCHED_HDR_GAP
    for i, (cv, _) in enumerate(nums):
        tiles.extend(bytes(32 * 32))
        _hud_put(tiles, base + 32 * i, 8, 4, cv)
    tiles.extend(bytes(48 * 32))
    mtile = base + 96
    _hud_put(tiles, mtile, 8, 4, [row[:64] for row in mcv])
    _hud_put(tiles, mtile + 32, 4, 4, [row[64:] for row in mcv])
    # ARM9: frames 22-24 -> one 64x32 sprite each (shape 1, size 3), frame 25 ->
    # a 64x32 part at x 0 and a 32x32 part at x 64; objects re-centred.
    fl = b"".join(struct.pack("<HHH", 0, base + 32 * i, 0x13) for i in range(3))
    fl += struct.pack("<H", 1) + struct.pack("<hhhh", mtile, 0x13, 0, 0) \
        + struct.pack("<hhhh", mtile + 32, 0x02, 64, 0) + struct.pack("<h", -1)
    assert len(fl) == len(SCHED_HDR_FRAMES_ORIG)
    arm9[f0:f0 + len(fl)] = fl
    for addr, frame, cx in ((SCHED_HDR_OBJS[0], 22, left + 32),
                            (SCHED_HDR_OBJS[1], 25, mleft + 48)):
        arm9[A(addr):A(addr) + 8] = struct.pack("<hhhh", 4, frame, cx, SCHED_HDR_Y)
    for (cv, w), n in zip(nums, (1, 2, 3)):
        print(f"  schedule header: month {n} label x {left + 64 - w}-{mleft + m_w - 1} "
              f"(centre {(left + 64 - w + mleft + m_w - 1) / 2})")
    return c4[:4] + struct.pack("<I", len(tiles)) + bytes(tiles)


def _dark_rows(cv, dark):
    rows = [y for y in range(len(cv)) if any(v in dark for v in cv[y])]
    return rows[0], rows[-1]


def _sched_tab_labels(arm9, header, tiles):
    """Append the 32x16 "1st".."31st" and "Sun".."Sat" sprites to chunk 1 and
    fill Hook 7's data block (tile bases, centre, gap, ink widths)."""
    if struct.unpack_from("<I", header, 4)[0] != len(tiles) or len(tiles) % 32:
        raise RuntimeError("schedule tab: unexpected ANCG header")
    # Text rows from the game's own digit (sprite top y=4 for both): numbers and
    # weekdays stand on its bottom row, ordinals hang from its top row.
    top, bottom = _dark_rows(_hud_get(tiles, SCHED_TAB_DIGIT, 2, 2), SCHED_TAB_DARK)

    def piece(cv, text, font, x, edge, at_top):
        probe = [[0] * 64 for _ in range(16)]
        _hud_text(probe, text, font, 8, 12, ramp=SCHED_TAB_RAMP)
        t, b = _dark_rows(probe, SCHED_TAB_DARK)
        cols = [c for c in range(64) if any(row[c] for row in probe)]
        dy = (edge - t) if at_top else (edge - b)
        _hud_text(cv, text, font, x - (cols[0] - 8), 12 + dy, ramp=SCHED_TAB_RAMP)
        return x + cols[-1] - cols[0] + 1

    labels = []
    for n in range(1, 32):
        suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
        cv = [[0] * 32 for _ in range(16)]
        x = piece(cv, str(n), SCHED_TAB_FONT, 0, bottom, False)
        piece(cv, suf, SCHED_TAB_SUP_FONT, x + 1, top, True)
        labels.append(cv)
    for wd in SCHED_TAB_WEEKDAYS:
        cv = [[0] * 32 for _ in range(16)]
        piece(cv, wd, SCHED_TAB_FONT, 0, bottom, False)
        labels.append(cv)
    widths = []
    base = len(tiles) // 32
    for cv in labels:
        cols = [c for c in range(32) if any(row[c] for row in cv)]
        if cols[0] != 0 or cols[-1] >= 31:
            raise RuntimeError("schedule tab: a label does not fit its 32x16 sprite")
        widths.append(cols[-1] + 1)
        start = len(tiles) // 32
        tiles.extend(bytes(8 * 32))
        _hud_put(tiles, start, 4, 2, cv)
    pos = bytes(arm9).find(SCHED_TAB_DATA_MAGIC)
    if pos < 0 or bytes(arm9).find(SCHED_TAB_DATA_MAGIC, pos + 1) >= 0:
        raise RuntimeError("schedule tab: Hook 7 data block not found once in ARM9 "
                           "(rerun build_boot_hook.py and build_patched_rom.py)")
    data = struct.pack("<4H", base, base + 31 * 8, SCHED_TAB_CX, SCHED_TAB_GAP)
    data += bytes([0] + widths[:31]) + bytes(widths[31:] + [0])
    arm9[pos + 8:pos + 8 + len(data)] = data
    print(f"  schedule tab: {len(labels)} labels at tiles {base}-{len(tiles) // 32 - 1}, "
          f"day widths {min(widths[:31])}-{max(widths[:31])}, weekday {min(widths[31:])}-{max(widths[31:])}")
    return header[:4] + struct.pack("<I", len(tiles)) + bytes(tiles)


def patch_schedule_labels(rom, arm9, orig_rom):
    """Translate the Schedule screen's tab, Today button, header and weekday row."""
    fname = "bmp/schedule.R00"
    cur_data = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, SCHEDULE_TABLE, i) for i in range(SCHED_TABLE_ENTRIES)]

    def load(i):
        o, s = entries[i]
        dec, _ = decode_lzss_blob(cur_data[o:o + s])
        return dec

    # Chunk 1: tab, weekday glyphs, Today.
    c1 = load(1)
    tiles = bytearray(c1[8:])
    y0, y1 = SCHED_TAB_ROWS
    for t0, wt, ex0, ex1 in SCHED_TAB_SPRITES:
        px = _hud_get(tiles, t0, wt, 4)
        for x in range(ex0, ex1):
            body = [px[y][x] for y in range(y0, y1) if px[y][x] in SCHED_TAB_BODY]
            fill = max(set(body), key=body.count)
            for y in range(y0, y1):
                if px[y][x] not in SCHED_TAB_BODY:
                    px[y][x] = fill
        _hud_put(tiles, t0, wt, 4, px)
    t0, (text, font, size), tx0, tx1, base = SCHED_TODAY
    px = _hud_get(tiles, t0, 8, 4)
    for y in range(y0, y1):
        for x in range(tx0, tx1):
            if px[y][x] not in SCHED_TODAY_KEEP:
                px[y][x] = 14
    _hud_text(px, text, (font, size), tx0, base, centre_width=tx1 - tx0,
              ramp=SCHED_TODAY_RAMP)
    _hud_put(tiles, t0, 8, 4, px)
    new_c1 = _sched_tab_labels(arm9, c1[:8], tiles)

    # Chunk 4 + ARM9 layout: header "1st month" etc.
    new_c4 = _sched_header(arm9, orig_rom.arm9, load(4))

    # Chunk 3: weekday row.
    c3 = bytearray(load(3))
    _sched_weekday_row(c3)

    new_data = rebuild_r00(rom, arm9, fname, SCHEDULE_TABLE, entries, cur_data, {
        1: compress_with_header(new_c1),
        3: compress_with_header(bytes(c3)),
        4: compress_with_header(new_c4),
    })
    print(f"  schedule labels: tab, Today, header, weekday row: "
          f"{len(cur_data):,} -> {len(new_data):,} bytes")


# ── Date box line 1: "1st month  Fri 1st" (Hook 8, build_boot_hook.py) ──
# The game shows month, day and weekday as separate glyph sprites; Hook 8 hides
# them and draws the whole line into the box frame's tiles, centred. Step 7
# fills the hook's data block (found by its magic in ARM9): the clean top strip
# of the frame and the pieces below. Layout (must match build_boot_hook.py):
DATE_BOX_MAGIC = b"DATEHUD1"
DATE_BOX_SIZE = 12608
DATE_BOX_STRIP, DATE_BOX_MONTHS, DATE_BOX_WDAYS, DATE_BOX_DAYS = 64, 1088, 2624, 4416
DATE_BOX_FONT = (find_font("arialbd.ttf"), 12)       # Verdana does not fit (136 px)
DATE_BOX_SUP_FONT = (find_font("arialbd.ttf"), 8)
DATE_BOX_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")   # the HUD counts Mon = 0
DATE_BOX_CX = 66            # line 1 centre in the 128-px frame (screen x 194)
DATE_BOX_GAPS = (6, 4)      # px: month -> weekday, weekday -> day
DATE_BOX_DARK = (1, 2, 3)   # HUD ink body indices (ramp 1 = ink .. 9 = palest)


def _ordinal(n):
    return "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


def _date_box_piece(width, parts, top, bottom):
    """Render (text, font, kind, gap) parts into a width x 16 canvas, ink from
    column 0: 'main' parts stand on `bottom`, 'sup' parts hang from `top`."""
    cv = [[0] * width for _ in range(16)]
    x = 0
    for text, font, kind, gap in parts:
        probe = [[0] * 96 for _ in range(16)]
        _hud_text(probe, text, font, 8, 12)
        t, b = _dark_rows(probe, DATE_BOX_DARK)
        cols = [c for c in range(96) if any(row[c] for row in probe)]
        dy = (top - t) if kind == "sup" else (bottom - b)
        _hud_text(cv, text, font, x - (cols[0] - 8), 12 + dy)
        x += cols[-1] - cols[0] + 1 + gap
    cols = [c for c in range(width) if any(row[c] for row in cv)]
    if cols[0] != 0 or cols[-1] >= width - 1:
        raise RuntimeError(f"date box: {''.join(p[0] for p in parts)} does not fit {width} px")
    return cv, cols[-1] + 1


def _raster4(cv):
    out = bytearray()
    for row in cv:
        for x in range(0, len(row), 2):
            out.append((row[x] & 15) | ((row[x + 1] & 15) << 4))
    return bytes(out)


def patch_date_box_data(rom, arm9, orig_rom):
    """Fill Hook 8's data block: clean frame strip, pieces and their widths."""
    ref_file, ref_table, ref_chunk, ref_base = DATE_HUD_REF
    o, s = read_chunk_entry(orig_rom.arm9, ref_table, ref_chunk)
    tiles = bytearray(decode_lzss_blob(bytes(orig_rom.getFileByName(ref_file))[o:o + s])[0][8:])
    date_hud_edit(tiles, ref_base)                      # the frame as every scene ships it
    strip = b"".join(bytes(tiles[(ref_base + h * 64 + tr * 8) * 32:
                                 (ref_base + h * 64 + tr * 8 + 8) * 32])
                     for h in (0, 1) for tr in (0, 1))
    # Text rows from the HUD's own digit "1" (sprite y=0, frame y=-1: +1 row).
    top, bottom = (r + 1 for r in _dark_rows(_hud_get(tiles, ref_base + 128 + 4, 2, 2),
                                             DATE_BOX_DARK))
    F, SUP = DATE_BOX_FONT, DATE_BOX_SUP_FONT
    months = [_date_box_piece(64, [(str(m), F, "main", 1), (_ordinal(m), SUP, "sup", 3),
                                   ("month", F, "main", 0)], top, bottom) for m in (1, 2, 3)]
    wdays = [_date_box_piece(32, [(w, F, "main", 0)], top, bottom) for w in DATE_BOX_WEEKDAYS]
    days = [_date_box_piece(32, [(str(d), F, "main", 1), (_ordinal(d), SUP, "sup", 0)], top, bottom)
            for d in range(1, 32)]
    data = bytearray(DATE_BOX_SIZE)
    data[:8] = DATE_BOX_MAGIC
    struct.pack_into("<3H", data, 8, DATE_BOX_CX, *DATE_BOX_GAPS)
    data[16:19] = bytes(w for _, w in months)
    data[20:27] = bytes(w for _, w in wdays)
    data[29:60] = bytes(w for _, w in days)
    data[DATE_BOX_STRIP:DATE_BOX_STRIP + 1024] = strip
    for i, (cv, _) in enumerate(months):
        data[DATE_BOX_MONTHS + 512 * i:DATE_BOX_MONTHS + 512 * (i + 1)] = _raster4(cv)
    for i, (cv, _) in enumerate(wdays):
        data[DATE_BOX_WDAYS + 256 * i:DATE_BOX_WDAYS + 256 * (i + 1)] = _raster4(cv)
    for d, (cv, _) in enumerate(days, start=1):
        data[DATE_BOX_DAYS + 256 * d:DATE_BOX_DAYS + 256 * (d + 1)] = _raster4(cv)
    pos = bytes(arm9).find(DATE_BOX_MAGIC)
    if pos < 0 or bytes(arm9).find(DATE_BOX_MAGIC, pos + 1) >= 0:
        raise RuntimeError("date box: Hook 8 data block not found once in ARM9 "
                           "(rerun build_boot_hook.py and build_patched_rom.py)")
    arm9[pos:pos + DATE_BOX_SIZE] = data
    worst = max(m for _, m in months) + max(w for _, w in wdays) + max(w for _, w in days) + sum(DATE_BOX_GAPS)
    print(f"  date box: line-1 pieces filled; widest line {worst} px "
          f"(frame x {DATE_BOX_CX - worst // 2}-{DATE_BOX_CX + (worst + 1) // 2 - 1})")


# ── Money box: 所持金 -> "Money", 円 -> "yen" (shops and AKINDO's flea market) ──
# A 128x64 OBJ frame (two 64x64 sprites at x=128/192, y=-1, palette 2) with the
# label baked in; the amount is separate 16x16 digit sprites right-aligned
# before 円 (their ink ends at frame x 103, rows 19-27). The same frame is in
# both files below at tiles 212-339; it is found by content. Wording: "Money"
# like the ARM9 label replacement, "yen" like "Cash: 99000 yen" (user,
# 2026-12-16).
MONEY_BOX_CHUNKS = [
    ("bmp/market.R00", MARKET_TABLE, 6, 2),
    ("bmp/shop.R00",   0x020810DC, 231, 1),
]
MONEY_BOX_BASE = 212                          # left half; right half = +64
MONEY_LABEL = ("Money", (find_font("arialbd.ttf"), 11), "Mone",
               (80, 122), 2, 16, 5, 12,       # erase x0..x1, rows y0..y1, background, baseline row
               (14, 13, 12, 10, 9, 7, 6))     # white ink -> green (index 5)
MONEY_YEN = ("yen", (find_font("arialnb.ttf"), 10), "en",
             (107, 122), 17, 30, 11, 27,      # 円's box, panel colour b, digits' bottom row
             (2, 4, 6, 7))                    # dark teal ink -> panel green
MONEY_YEN_LEFT = 107                          # 3 px after the last digit's ink (frame x 103); 2 px read as one word
MONEY_KEEP = (0, 3)                           # transparent, shadow


def _money_box_edit(canvas):
    for text, font, ref, (x0, x1), y0, y1, bg, base, ramp in (MONEY_LABEL, MONEY_YEN):
        for y in range(y0, y1):
            for x in range(x0, x1):
                if canvas[y][x] not in MONEY_KEEP:
                    canvas[y][x] = bg
        # Stand the letters without descenders (ref) on `base`, measured by ink.
        probe = [[0] * 128 for _ in range(64)]
        _hud_text(probe, ref, font, 8, 40, ramp=ramp)
        bottom = max(y for y in range(64) if any(v == ramp[0] for v in probe[y]))
        probe = [[0] * 128 for _ in range(64)]
        _hud_text(probe, text, font, 8, 40, ramp=ramp)
        cols = [c for c in range(128) if any(row[c] for row in probe)]
        w = cols[-1] - cols[0] + 1
        if text == MONEY_LABEL[0]:
            left = (x0 + x1 - w) // 2
        else:
            left = MONEY_YEN_LEFT
            if left + w > x1:
                raise RuntimeError(f"money box: '{text}' is {w} px, ends past x {x1}")
        _hud_text(canvas, text, font, left - (cols[0] - 8), 40 + base - bottom, ramp=ramp)


def patch_money_box(rom, arm9, orig_rom):
    """Translate the money box label in every file that carries it."""
    for fname, table_addr, n_entries, chunk_idx in MONEY_BOX_CHUNKS:
        cur_data = bytes(rom.getFileByName(fname))
        entries = [read_chunk_entry(arm9, table_addr, i) for i in range(n_entries)]
        c_o, c_s = entries[chunk_idx]
        ancg, _ = decode_lzss_blob(cur_data[c_o:c_o + c_s])
        tiles = bytearray(ancg[8:])
        o, s = read_chunk_entry(orig_rom.arm9, MONEY_BOX_CHUNKS[0][1], MONEY_BOX_CHUNKS[0][3])
        ref = decode_lzss_blob(bytes(orig_rom.getFileByName(MONEY_BOX_CHUNKS[0][0]))[o:o + s])[0][8:]
        key = ref[(MONEY_BOX_BASE + 64) * 32:(MONEY_BOX_BASE + 80) * 32]
        b = MONEY_BOX_BASE
        if bytes(tiles[(b + 64) * 32:(b + 80) * 32]) != key:
            raise RuntimeError(f"money box: frame not at tile {b} in {fname}[{chunk_idx}]")
        left = _hud_get(tiles, b, 8, 8); right = _hud_get(tiles, b + 64, 8, 8)
        canvas = [left[y] + right[y] for y in range(64)]
        _money_box_edit(canvas)
        _hud_put(tiles, b, 8, 8, [row[:64] for row in canvas])
        _hud_put(tiles, b + 64, 8, 8, [row[64:] for row in canvas])
        new_data = rebuild_r00(rom, arm9, fname, table_addr, entries, cur_data,
                               {chunk_idx: compress_with_header(ancg[:8] + bytes(tiles))})
        print(f"  money box: {fname}[{chunk_idx}] tiles {b}-{b + 127}: "
              f"{len(cur_data):,} -> {len(new_data):,} bytes")


def patch_item_list(rom, arm9, orig_rom):
    # The item_list.R00[3] Back button is fully rendered by the shared
    # 戻る → Back patch (SHARED_BACK_CHUNKS, tiles 128/160/176, the live
    # sub-OAM y=159 button on the Belongings / Collection List screens).
    # The old embedded "Back" at tile 126 (8x2) was redundant AND wrong:
    # tile 126 has no JP text in the original — it is button/icon body
    # art — so the embedded render painted a spurious small "Back" that
    # bled into the rows above the [B] icon (the stray label artifact).
    # Removing it leaves the clean original art there; the shared Back
    # supplies the only label.  No-op kept so the call site stays valid.
    return


# ── st0.R00: quiz answer buttons ───────────────────────────────────

ST0_LABELS = {
    7: "Garden",    8: "Indoors",   9: "Neither",
    10: "Western",  11: "Ethnic",   12: "Sports",
    13: "Studying", 14: "Play",     15: "Work",
    16: "Black",    17: "White",    18: "Upbeat",
    19: "Ballad",   20: "Skirts",   21: "Pants",
    22: "Rock",     23: "Pop",      24: "Gold",
    25: "Red",
}


def _tile_layout(tile_count):
    if tile_count == 48:
        return 1, 48, 8, 6
    elif tile_count == 64:
        # Was (1, 64, 8, 8) = 64x64 px assuming 1 sprite of 8x8. But the
        # actual on-screen sprite for map.R00 location-name chunks
        # (chunks 14-47) is two adjacent 8w×4h OBJ sprites = 128x32 px.
        # Treating as 2 sprites of 8w×4h means text rendering targets
        # the right area. (2026-05-24 Q2 fix.)
        return 2, 32, 8, 4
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

    # Clear the lettering: every row between the caps is one colour (border, shadow
    # or cream), so carry it across from the column beside the tiles that differ.
    cols = [t // 32 * 8 + t % 8 for t in range(96) if not frame_mask[t]]
    x0, x1 = min(cols) * 8, (max(cols) + 1) * 8
    for row in frame_pixels:
        row[x0:x1] = [row[x0 - 1]] * (x1 - x0)

    def render_quiz_button(text):
        pixels = [row[:] for row in frame_pixels]
        f = ImageFont.truetype(FONT_PATH, 18)
        bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
        bb = _level(bb, f)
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

    # The header over the questions (see quiz_header.py)
    from quiz_header import draw_header
    o, s = entries[4]
    dec, _ = decode_lzss_blob(bytes(orig_st0[o : o + s]))
    new_chunks[4] = compress_with_header(draw_header(dec))
    print("  st0 [ 4]: question header")

    # Rebuild st0.R00 with all chunks + update the ARM9 chunk table
    new_st0 = rebuild_r00(rom, arm9, "bmp/st0.R00", ST0_TABLE, entries,
                          orig_st0, new_chunks)
    print(f"  st0.R00: {len(orig_st0)} -> {len(new_st0)} bytes")


# ── osyare.R00: fashion menu (embedded labels in 806-tile ANCG) ─────

OSYARE_BUTTONS = [
    (128, "Finish"),
    (224, "Clothes"),
    (320, "Makeup"),
    (416, "Hair"),
]
# Per-label vertical nudge (px, negative = up) for the long-template buttons, to
# align each word's main letter body to Makeup's visually-centered position.
OSYARE_BTN_TY_NUDGE = {"Clothes": -2, "Hair": -1, "Finish": -1, "Makeup": 0}

# Maps each 24x4 on-screen display tile (dcol,drow) of an osyare button to the
# chunk-4 storage tile (relative to the button start) the game shows there.
# The 96 tiles are stored as an 8x12 (64x96) grid the game re-tiles into the
# 192x32 pill, LINEAR within each horizontal third -- a clean BIJECTION (every
# storage tile shown exactly once, no repeats): left third (dcol 0-7) <- storage
# rows 2-5, middle (8-15) <- rows 6-9, right (16-23) <- rows 10/11/0/1, with
# scol = dcol % 8 in every third.  (An earlier byte-match derivation reported
# false duplicates 21/31/44 because the consensus fill had flattened distinct
# body tiles to identical bytes; this linear map is the true one, verified tile
# by tile against every uniquely-matched position -- see tools/analyze_btn_body.py.)
OSYARE_BTN_TILEMAP = [
    [(([drow + 2, drow + 6, [10, 11, 0, 1][drow]][dcol // 8]) * 8 + dcol % 8)
     for dcol in range(24)]
    for drow in range(4)
]


def patch_fashion_lr_clear(rom, arm9, orig_rom):
    """Clear katakana from Fashion top-screen L/R labels in osyare.R00 chunk 0.

    Chunk 0 (28-byte header + ~186 tiles) provides BG tiles for the Fashion
    top screen. Some tiles contain katakana strokes (palette indices 1-4)
    for "システム" and "手帳". This function zeroes out those text-palette
    pixels, removing the JP text while preserving the room background
    (which uses palette indices 6-14 on the same tiles).
    """
    orig_data = orig_rom.getFileByName("bmp/osyare.R00")
    orig_arm9 = orig_rom.arm9
    entries = [read_chunk_entry(orig_arm9, OSYARE_TABLE, i)
               for i in range(OSYARE_ENTRIES)]

    c0_o, c0_s = entries[0]
    dec, _ = decode_lzss_blob(bytes(orig_data[c0_o:c0_o + c0_s]))
    header = dec[:28]
    tile_bytes = bytearray(dec[28:])
    n_tiles = len(tile_bytes) // 32

    cleared = 0
    for ti in range(n_tiles):
        tile = tile_bytes[ti * 32:(ti + 1) * 32]
        text_px = sum(1 for b in tile for v in [b & 0xF, (b >> 4) & 0xF]
                      if 1 <= v <= 4)
        room_px = sum(1 for b in tile for v in [b & 0xF, (b >> 4) & 0xF]
                      if 6 <= v <= 14)
        total = text_px + room_px
        if total > 0 and text_px > total * 0.5:
            for bi in range(32):
                b = tile_bytes[ti * 32 + bi]
                lo, hi = b & 0xF, (b >> 4) & 0xF
                if 1 <= lo <= 4:
                    lo = 0
                if 1 <= hi <= 4:
                    hi = 0
                tile_bytes[ti * 32 + bi] = lo | (hi << 4)
            cleared += 1

    new_dec = header + bytes(tile_bytes)
    compressed = compress_with_header(new_dec)

    rebuild_r00(rom, arm9, "bmp/osyare.R00", OSYARE_TABLE, entries,
                orig_data, {0: compressed})
    print(f"  fashion L/R clear: {cleared} text tiles cleared in chunk 0")


# ── osyare.R00 chunk 4: Fashion screen L/R System+Notebook pills ─────
# The Fashion bottom screen is Engine B (sub) — POWCNT bit15 swaps Engine A
# to the TOP screen — and every pill/button is a sub-OBJ sprite (BG layers
# off, all drawn from chunk 4 which loads 1:1 into sub-OBJ VRAM, real_tile ==
# chunk-4 tile).  Confirmed live via sub-OAM + VRAM dump (tools/
# render_sub_obj_live.py): the L "システム" and R "手帳" pills are each a
# 96x32 assembly of a 64x32 MAIN sprite (8x4 tiles) + a 32x32 DECORATION
# sprite (4x4 tiles), at chunk-4 tiles 528 (System) and 576 (Notebook).
#
# The pill body is a smooth vertical gradient (rows 9-30) with white edges
# (y8/y31) and a dashed decorative line at y27; the round L/R badge sits at
# one end.  We erase only the katakana bounding box (preserving body stripes,
# dashed line and badge) and render English in the map-screen style (white
# fill index 15 + dark outline index 1).  See tools/test_osyare_pill_render.py
# for the standalone tuning harness this mirrors.
#   (en_text, main_start, keep_L, keep_R, font_size, ty_nudge, sample_x0, sample_x1)
OSYARE_FASHION_LR_CHUNK = 4
OSYARE_FASHION_LR_PILLS = [
    ("System",   528, 27, 92, 14, 2, 31, 90),  # L badge ends x26; sample body x31+
    ("Notebook", 576,  4, 66, 13, 1,  4, 64),  # R badge x>66; sample body left of it
]


def _render_pill_canvas_option(tile_bytes, tile_start, sprite_specs,
                               en_text, font_size, keep_L, keep_R,
                               ty_range, icon_side, residue_x, ty_offset,
                               outline):
    """Render one System/Notebook pill into tile_bytes using the same
    per-row-modal option-style logic that patch_map_ui_buttons uses for
    the map screen.  Mutates tile_bytes in place.
    """
    from collections import Counter
    canvas_w = sum(w * 8 for w, _ in sprite_specs)
    canvas_h = sprite_specs[0][1] * 8
    canvas = [[0] * canvas_w for _ in range(canvas_h)]

    # Read multi-sprite row-major canvas.
    cur_tile = tile_start
    cur_x = 0
    for w_t, h_t in sprite_specs:
        n_tiles = w_t * h_t
        for T in range(n_tiles):
            ti = cur_tile + T
            tc, tr = T % w_t, T // w_t
            cx, cy = cur_x + tc * 8, tr * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    b = tile_bytes[ti * 32 + y * 4 + x // 2]
                    canvas[cy + y][cx + x] = b & 0xF
                    canvas[cy + y][cx + x + 1] = (b >> 4) & 0xF
        cur_tile += n_tiles
        cur_x += w_t * 8

    TX_START, TX_END = keep_L, keep_R
    TY_START, TY_END = ty_range
    sample_left_start = max(0, TX_START - 12)
    sample_right_end = min(canvas_w, TX_END + 12)
    sample_l = icon_side != "left"
    sample_r = icon_side != "right"
    row_fills = {}
    for y in range(TY_START, TY_END):
        vals = []
        if sample_l:
            vals += [canvas[y][x] for x in range(sample_left_start, TX_START)
                     if canvas[y][x] != 0 and canvas[y][x] != 15]
        if sample_r:
            vals += [canvas[y][x] for x in range(TX_END, sample_right_end)
                     if canvas[y][x] != 0 and canvas[y][x] != 15]
        if not vals:
            row_fills[y] = None
            continue
        fill = Counter(vals).most_common(1)[0][0]
        row_fills[y] = fill
        for x in range(TX_START, TX_END):
            if canvas[y][x] != fill:
                canvas[y][x] = fill

    RESIDUE_X = residue_x
    KANJI_Y0, KANJI_Y1 = 8, 20
    for y in range(max(TY_START, KANJI_Y0), min(TY_END, KANJI_Y1)):
        fill = row_fills.get(y)
        if fill is None:
            continue
        if sample_r:
            for x in range(TX_END, min(canvas_w, TX_END + RESIDUE_X)):
                v = canvas[y][x]
                if v != 0 and v != 15 and v != fill:
                    canvas[y][x] = fill
        if sample_l:
            for x in range(max(0, TX_START - RESIDUE_X), TX_START):
                v = canvas[y][x]
                if v != 0 and v != 15 and v != fill:
                    canvas[y][x] = fill

    f = ImageFont.truetype(FONT_PATH, font_size)
    bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
        (0, 0), en_text, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    tx = TX_START + ((TX_END - TX_START) - tw) // 2 - bb[0]
    ty = TY_START + ((TY_END - TY_START) - th) // 2 - bb[1] + ty_offset

    img = Image.new("L", (canvas_w, canvas_h), 255)
    ImageDraw.Draw(img).text((tx, ty), en_text, fill=0, font=f)
    if outline:
        out_img = Image.new("L", (canvas_w, canvas_h), 255)
        ImageDraw.Draw(out_img).text(
            (tx, ty), en_text, fill=0, font=f,
            stroke_width=1, stroke_fill=0)
    for y in range(TY_START, TY_END):
        for x in range(TX_START, TX_END):
            if img.getpixel((x, y)) < 128:
                canvas[y][x] = 15
            elif outline and out_img.getpixel((x, y)) < 128:
                canvas[y][x] = 1

    # Write canvas back to chunk tile bytes.
    cur_tile = tile_start
    cur_x = 0
    for w_t, h_t in sprite_specs:
        n_tiles = w_t * h_t
        for T in range(n_tiles):
            ti = cur_tile + T
            tc, tr = T % w_t, T // w_t
            cx, cy = cur_x + tc * 8, tr * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    lo = canvas[cy + y][cx + x] & 0xF
                    hi = canvas[cy + y][cx + x + 1] & 0xF
                    tile_bytes[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)
        cur_tile += n_tiles
        cur_x += w_t * 8


def _render_lr_pill(tile_bytes, main_start, text, keep_L, keep_R,
                         font_size, ty_nudge, sx0, sx1, ink_y0=9, ink_y1=27):
    """Erase the katakana from one 96x32 L/R pill and render English.

    Shared by the Fashion (osyare), HUD (scenario_chr) and map (map.R00)
    System/Notebook pills, which all use an identical 96x32 layout: a 64x32
    main sprite (8x4 tiles at main_start) + a 32x32 decoration sprite (4x4
    tiles at main_start+32, drawn at x=64), with the body a vertical gradient,
    a dashed line, white top/bottom edges and the round L/R badge at one end.
    The SAME pill sits at different vertical offsets per file: osyare/scenario
    occupy canvas rows y8-31 (kanji band y13-26, dashed line y27); map.R00 is
    that pill shifted 8 px up, rows y0-23 (kanji band y5-18, dashed line y19).
    `ink_y0/ink_y1` bound the kanji search + erase band so the caller can pick
    the right offset. Erase is limited to the detected kanji bbox so the body
    stripes, dashed line and badge survive. Mutates tile_bytes in place.
    """
    from collections import Counter
    W_PX, H_PX = 96, 32
    STRIPE_LO, STRIPE_HI = 1, 12
    INK_Y0, INK_Y1 = ink_y0, ink_y1

    px = [[0] * W_PX for _ in range(H_PX)]
    for t in range(32):                       # main 64x32, 8 wide
        ti = main_start + t
        col, row = (t % 8) * 8, (t // 8) * 8
        for y in range(8):
            for x in range(0, 8, 2):
                b = tile_bytes[ti * 32 + y * 4 + x // 2]
                px[row + y][col + x] = b & 0xF
                px[row + y][col + x + 1] = (b >> 4) & 0xF
    for t in range(16):                       # decoration 32x32, 4 wide, x=64
        ti = main_start + 32 + t
        col, row = 64 + (t % 4) * 8, (t // 4) * 8
        for y in range(8):
            for x in range(0, 8, 2):
                b = tile_bytes[ti * 32 + y * 4 + x // 2]
                px[row + y][col + x] = b & 0xF
                px[row + y][col + x + 1] = (b >> 4) & 0xF

    # Kanji ink bbox (white 13-15) in the interior band + keep zone only.
    ink = [(x, y) for y in range(INK_Y0, INK_Y1) for x in range(keep_L, keep_R)
           if 13 <= px[y][x] <= 15]
    if ink:
        xs = [p[0] for p in ink]
        ys = [p[1] for p in ink]
        kx0, kx1, ky0, ky1 = min(xs), max(xs), min(ys), max(ys)
    else:
        kx0, kx1, ky0, ky1 = keep_L, keep_R - 1, 14, 25

    # Per-row body modal from CLEAN stripe only (exclude badge via sx0/sx1 and
    # the kanji's own x-range), then median-of-3 to drop AA-polluted outliers.
    bg = [0] * H_PX
    for y in range(H_PX):
        g = [px[y][x] for x in range(sx0, sx1)
             if (x < kx0 - 1 or x > kx1 + 1) and STRIPE_LO <= px[y][x] <= STRIPE_HI]
        bg[y] = Counter(g).most_common(1)[0][0] if g else 0
    sm = bg[:]
    for y in range(H_PX):
        if bg[y] == 0:
            continue
        n = [bg[k] for k in (y - 1, y, y + 1) if 0 <= k < H_PX and bg[k]]
        sm[y] = sorted(n)[len(n) // 2]
    bg = sm

    # Erase the kanji bbox (+AA margin), keeping the y8 edge and y27 dash.
    ex0, ex1 = max(keep_L, kx0 - 3), min(keep_R, kx1 + 3)
    ey0, ey1 = max(INK_Y0, ky0 - 1), min(INK_Y1, ky1 + 2)
    for y in range(ey0, ey1):
        if bg[y] == 0:
            continue
        for x in range(ex0, ex1):
            px[y][x] = bg[y]

    # Render English centred on the kanji bbox (auto-aligns to the JP text).
    f = ImageFont.truetype(FONT_PATH, font_size)
    bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    cx, cy = (kx0 + kx1) / 2.0, (ky0 + ky1) / 2.0
    tx = int(round(cx - tw / 2)) - bb[0]
    ty = int(round(cy - th / 2)) - bb[1] + ty_nudge
    fill_img = Image.new("L", (W_PX, H_PX), 255)
    ImageDraw.Draw(fill_img).text((tx, ty), text, fill=0, font=f)
    out_img = Image.new("L", (W_PX, H_PX), 255)
    ImageDraw.Draw(out_img).text((tx, ty), text, fill=0, font=f,
                                 stroke_width=1, stroke_fill=0)
    for y in range(H_PX):
        for x in range(keep_L, keep_R):
            if px[y][x] == 0:
                continue
            if fill_img.getpixel((x, y)) < 128:
                px[y][x] = 15
            elif out_img.getpixel((x, y)) < 128:
                px[y][x] = 1

    # Write the canvas back to the same tiles.
    for t in range(32):
        ti = main_start + t
        col, row = (t % 8) * 8, (t // 8) * 8
        for y in range(8):
            for x in range(0, 8, 2):
                lo = px[row + y][col + x] & 0xF
                hi = px[row + y][col + x + 1] & 0xF
                tile_bytes[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)
    for t in range(16):
        ti = main_start + 32 + t
        col, row = 64 + (t % 4) * 8, (t // 4) * 8
        for y in range(8):
            for x in range(0, 8, 2):
                lo = px[row + y][col + x] & 0xF
                hi = px[row + y][col + x + 1] & 0xF
                tile_bytes[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)


def _render_mg128_button(tile_bytes, base_tile, text, zone_l, zone_r,
                         sx0, sx1, font_size, ink_y0=3, ink_y1=29):
    """Erase the JP text from one 128x32 mg_rslt button and render English.

    The button is two adjacent 8w x4h OBJ sprites stored at chunk tiles
    base_tile..base_tile+63 (128x32 px assembled).  Operates on palette
    INDICES (fill 15, outline 1, stripe 6-15) so it reads correctly under
    either the pink (pal3) or green (pal2) display palette.  zone_l/zone_r
    bound the text area (kept clear of the [A]/[B] icon); sx0/sx1 bound the
    clean pill-stripe sampling band.  Mutates tile_bytes in place.
    """
    from collections import Counter
    px = [[0] * 128 for _ in range(32)]
    for spr in range(2):
        for t in range(32):
            ti = base_tile + spr * 32 + t
            tx = spr * 64 + (t % 8) * 8
            ty = (t // 8) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    b = tile_bytes[ti * 32 + y * 4 + x // 2]
                    px[ty + y][tx + x] = b & 0xF
                    px[ty + y][tx + x + 1] = (b >> 4) & 0xF

    # Glyph bounding box (dark idx 1,2,3,5) — used to centre vertically on the
    # original kanji band (the game's design height, which reads as centred in
    # the visible pill) AND to keep the kanji's own columns out of the
    # stripe-colour sampling below.
    gpts = [(x, y) for y in range(32) for x in range(zone_l, zone_r)
            if px[y][x] in (1, 2, 3, 5)]
    if gpts:
        gx0 = min(p[0] for p in gpts); gx1 = max(p[0] for p in gpts)
        gy0 = min(p[1] for p in gpts); gy1 = max(p[1] for p in gpts)
    else:
        gx0, gx1, gy0, gy1 = zone_r, zone_l, 8, 17

    # Per-row stripe colour sampled ONLY from clean columns OUTSIDE the glyph
    # (so the kanji's own anti-alias pixels can't pollute the modal) — the same
    # technique as the Map / calendar Back-and-Move buttons.
    bg = [0] * 32
    for y in range(32):
        g = [px[y][x] for x in range(sx0, sx1)
             if (x < gx0 or x > gx1) and px[y][x] >= 6]
        bg[y] = Counter(g).most_common(1)[0][0] if g else 0

    # Wipe the WHOLE text zone — EVERY non-transparent pixel — to that row's
    # stripe colour.  Unlike erasing only the dark core, this also removes the
    # kanji's anti-alias halo (mid-tone idx 6-12 pixels) that was distorting the
    # stripe lines.  The [A]/[B] icon sits outside [zone_l, zone_r], untouched.
    for y in range(32):
        if bg[y] == 0:
            continue
        for x in range(zone_l, zone_r):
            if px[y][x] != 0:
                px[y][x] = bg[y]

    # Render English: white fill (15) + dark outline (1) = the project's
    # standard pill style.  Auto-shrink to leave comfortable margins, centred
    # horizontally on the interior midpoint and vertically on the kanji band.
    zone_w = zone_r - zone_l
    f = ImageFont.truetype(FONT_PATH, font_size)
    while font_size > 8:
        bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
        if bb[2] - bb[0] <= zone_w - 12:
            break
        font_size -= 1
        f = ImageFont.truetype(FONT_PATH, font_size)
    bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    cx, cy = (zone_l + zone_r - 1) / 2.0, (gy0 + gy1) / 2.0
    tx = int(round(cx - tw / 2)) - bb[0]
    ty = int(round(cy - th / 2)) - bb[1]
    fill_img = Image.new("L", (128, 32), 255)
    ImageDraw.Draw(fill_img).text((tx, ty), text, fill=0, font=f)
    out_img = Image.new("L", (128, 32), 255)
    ImageDraw.Draw(out_img).text((tx, ty), text, fill=0, font=f,
                                 stroke_width=1, stroke_fill=0)
    for y in range(32):
        for x in range(zone_l, zone_r):
            if px[y][x] == 0:
                continue
            if fill_img.getpixel((x, y)) < 128:
                px[y][x] = 15
            elif out_img.getpixel((x, y)) < 128:
                px[y][x] = 1

    for spr in range(2):
        for t in range(32):
            ti = base_tile + spr * 32 + t
            tx = spr * 64 + (t % 8) * 8
            ty = (t // 8) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    lo = px[ty + y][tx + x] & 0xF
                    hi = px[ty + y][tx + x + 1] & 0xF
                    tile_bytes[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)


# mg_rslt arrival banners (chunks 9-18): 128t = 2 sprites of 8x8 = 128x64 OVAL.
# Green oval frame + yellow rayed interior + big katakana "Xが来た!" (+ お手伝い終了).
# NAME + "!" (not "X IS HERE!"): the oval interior is too small to render the
# long phrase cleanly (white fill erodes, glyphs fuse, longest touches the
# frame). A big bold ALL-CAPS name reads as the arrival call "X's here!" in
# context and renders crisply. お手伝い終了 (chunk 18) -> "HELP OVER!".
MG_RSLT_BANNER = _tsv_english("mg_rslt_128_labels.tsv", 9, range(2, 12))
MG_RSLT_BAN_SIZE = 16    # fixed letter size: TAKUMI! (longest single name) = ideal; all banners match

# JP glyph indices on the arrival banners (probed, tools/_idx_probe.py): fill 15
# (white in EVERY ch7/ch8 theme palette), outline ramp 5 (theme mid) -> 3 (theme
# dark), 1 = darkest rim, 7/9 = anti-alias between outline and interior. The
# interior sunburst/lobes use 6/8/10..14; the oval ring uses 2/4/6. These chunks
# are PALETTE-SWAPPED art (ch7 holds six theme palettes: red/green/yellow/pink/
# blue/orange, ch8 a pale one) so the render must stay strictly index-faithful —
# never bake colors picked under one palette (the old RGB-quantized bg bin did,
# under the WRONG palette, and its idx-0 "black" outline was actually the
# transparency key: see-through halos in-game).
MG_RSLT_GLYPH_IDXS = {1, 3, 5, 7, 9, 15}

# mg_rslt result TITLE CARDS (full-audit FIND-005, 2026-06-10): ch0 成功 (208t:
# two 8x8 kanji sprites + an 80t gold bonus strip that stays untouched), ch2
# 失敗 (128t = 2x(8x8); was reverted-JP while its layout was unconfirmed — the
# layout is now verified by render coherence, tools/_mgrslt_titlecard_probe.py),
# ch4 時間切れ (256t = 4x(8x8)). Full-bleed stylized kanji on transparent idx0:
# vertical-gradient fill + outline ring. The EN render probes the ORIGINAL's
# per-row fill-index profile and outline index and reuses them (index-faithful,
# so the cards' palettes/fades keep working).
# In game every 64x64 sprite bounces on its own with a gap beside it, so each one has
# to hold a whole word ("GAME OVER" across two of them read "GA ME / OV ER").
MG_RSLT_TITLECARD = {0: ("WELL", "DONE"), 2: ("GAME", "OVER"),
                     4: ("YOUR", "TIME", "IS", "UP!")}
MG_RSLT_TITLE_SIZE = {0: 27, 2: 27, 4: 21}     # 4: its sprites stand 53 px apart, so leave a gap


def _render_mg_rslt_titlecard(tile_bytes, text, n_spr, max_size=52):
    """Replace the kanji area (first n_spr 8x8 sprites) of a result title card
    with EN text styled from the original: per-row gradient fill profile
    (stretched onto each rendered line) + the original outline index."""
    from collections import Counter
    W, H = n_spr * 64, 64
    px = [[0] * W for _ in range(H)]
    for s in range(n_spr):
        for t in range(64):
            ti = s * 64 + t
            tx = s * 64 + (t % 8) * 8; ty = (t // 8) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    b = tile_bytes[ti * 32 + y * 4 + x // 2]
                    px[ty + y][tx + x] = b & 0xF
                    px[ty + y][tx + x + 1] = (b >> 4) & 0xF
    # style probe: outline = dominant index adjacent to transparent; fill
    # profile = per-row dominant interior index over the glyph's y-extent
    edge = Counter()
    inner = [Counter() for _ in range(H)]
    glob = Counter()
    for y in range(H):
        for x in range(W):
            v = px[y][x]
            if v == 0:
                continue
            glob[v] += 1
            near0 = any(px[ny][nx] == 0
                        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
                        if 0 <= nx < W and 0 <= ny < H)
            if near0:
                edge[v] += 1
            else:
                inner[y][v] += 1
    outline = edge.most_common(1)[0][0] if edge else 1
    ys = [y for y in range(H) if inner[y]]
    oy0, oy1 = (min(ys), max(ys)) if ys else (0, H - 1)
    fill = []
    last = glob.most_common(1)[0][0]
    for y in range(oy0, oy1 + 1):
        cands = [(v, c) for v, c in inner[y].items() if v != outline]
        if cands:
            last = max(cands, key=lambda t: t[1])[0]
        fill.append(last)
    np_ = len(fill)
    # erase the kanji area and render EN
    px = [[0] * W for _ in range(H)]
    d0 = ImageDraw.Draw(Image.new("L", (1, 1)))
    lines = text.split() if (W <= 128 and " " in text) else [text]
    best = None
    for size in range(max_size, 9, -1):
        f = ImageFont.truetype(find_font("arialnb.ttf"), size)
        dims = [d0.textbbox((0, 0), ln, font=f, stroke_width=2) for ln in lines]
        wmax = max(b[2] - b[0] for b in dims)
        htot = sum(b[3] - b[1] for b in dims) + (len(lines) - 1) * 2
        if wmax <= W - 6 and htot <= H - 4:
            best = (f, dims, htot)
            break
    f, dims, htot = best
    cy = (H - htot) // 2
    for li, ln in enumerate(lines):
        b = dims[li]
        lx = (W - (b[2] - b[0])) // 2 - b[0]
        ly = cy - b[1]
        om = Image.new("L", (W, H), 0)
        ImageDraw.Draw(om).text((lx, ly), ln, fill=255, font=f,
                                stroke_width=2, stroke_fill=255)
        fm = Image.new("L", (W, H), 0)
        ImageDraw.Draw(fm).text((lx, ly), ln, fill=255, font=f)
        ly0 = cy
        span = max(b[3] - b[1], 1)
        for y in range(H):
            for x in range(W):
                if om.getpixel((x, y)) > 128:
                    px[y][x] = outline
                if fm.getpixel((x, y)) > 128:
                    t = min(max((y - ly0) / span, 0.0), 1.0)
                    px[y][x] = fill[min(int(t * (np_ - 1)), np_ - 1)]
        cy += (b[3] - b[1]) + 2
    out = bytearray(tile_bytes)
    for s in range(n_spr):
        for t in range(64):
            ti = s * 64 + t
            tx = s * 64 + (t % 8) * 8; ty = (t // 8) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    lo = px[ty + y][tx + x] & 0xF
                    hi = px[ty + y][tx + x + 1] & 0xF
                    out[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)
    return bytes(out)


def _mg_rslt_banner_background(decs):
    """The clean background of the ten arrival banners, for the pixels their
    lettering covers: {(x, y): index}.

    The banners are drawn the same apart from the lettering, so every pixel on
    which all ten agree is background (the rim included, exactly).  The rest
    (the middle, lettered on every banner) is filled smoothly from around it
    on the interior's ramp a-b-c-d-e (harmonic fill, as in bonus_cards.py) and
    put back with an ordered dither like the original rays.
    """
    import bonus_cards
    cards = [bonus_cards.to_canvas(d[8:]) for d in decs]
    W, H = 128, 64
    known, holes = {}, []
    for y in range(H):
        for x in range(W):
            vals = {c[y][x] for c in cards}
            inside = 14 <= x <= 114 and 12 <= y <= 52
            if len(vals) == 1 and not (inside and vals & {1, 3, 5, 15}):
                known[x, y] = vals.pop()
            else:                   # lettering (some pixels of it all ten share)
                holes.append((x, y))
    ramp = (10, 11, 12, 13, 14)
    rank = {v: i for i, v in enumerate(ramp)}
    est = {p: 2.0 for p in holes}
    for _ in range(3000):
        delta = 0.0
        for x, y in holes:
            nb = []
            for p in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if p in est:
                    nb.append(est[p])
                elif p in known and known[p] in rank:
                    nb.append(rank[known[p]])
            if nb:
                new = sum(nb) / len(nb)
                delta = max(delta, abs(new - est[x, y]))
                est[x, y] = new
        if delta < 1e-3:
            break
    bayer = ((0.125, 0.625), (0.875, 0.375))
    out = {}
    for (x, y), v in est.items():
        base = int(v)
        step = 1 if v - base > bayer[y % 2][x % 2] else 0
        out[x, y] = ramp[min(base + step, len(ramp) - 1)]
    return out


def _render_mg_rslt_banner(tile_bytes, text, background):
    """Render one 128x64 mg_rslt arrival banner index-faithfully: decode the
    ORIGINAL tiles, put the shared clean background (_mg_rslt_banner_background)
    over the old lettering, then overlay the EN name with the
    ORIGINAL glyph indices (fill 15, outline 5 inner / 3 outer) at the FIXED
    letter size MG_RSLT_BAN_SIZE so every banner matches and the game's
    palette swapping recolors text and background together."""
    from collections import deque
    W, H = 128, 64
    px = [[0] * W for _ in range(H)]
    for spr in range(2):
        for t in range(64):
            ti = spr * 64 + t; tx = spr * 64 + (t % 8) * 8; ty = (t // 8) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    b = tile_bytes[ti * 32 + y * 4 + x // 2]
                    px[ty + y][tx + x] = b & 0xF
                    px[ty + y][tx + x + 1] = (b >> 4) & 0xF
    # The lettering area comes from the banners' shared clean background
    # (part 3 review: copying the nearest pixel outward dragged the rim's
    # colours in as streaks, and wiping 7/9 notched the rim).
    for (x, y), v in background.items():
        px[y][x] = v
    f = ImageFont.truetype(SCHED_OVAL_FONT_PATH, MG_RSLT_BAN_SIZE)
    d0 = ImageDraw.Draw(Image.new("L", (1, 1)))
    lines = text.split() if " " in text else [text]
    dims = [d0.textbbox((0, 0), ln, font=f, stroke_width=2) for ln in lines]
    htot = sum(b[3] - b[1] for b in dims) + (len(lines) - 1) * 2
    cx, cy = 64, 32 - htot // 2
    for li, ln in enumerate(lines):
        b = dims[li]
        lx = cx - (b[2] - b[0]) // 2 - b[0]
        ly = cy - b[1]
        outer = Image.new("L", (W, H), 0)
        ImageDraw.Draw(outer).text((lx, ly), ln, fill=255, font=f, stroke_width=2, stroke_fill=255)
        inner = Image.new("L", (W, H), 0)
        ImageDraw.Draw(inner).text((lx, ly), ln, fill=255, font=f, stroke_width=1, stroke_fill=255)
        fill = Image.new("L", (W, H), 0)
        ImageDraw.Draw(fill).text((lx, ly), ln, fill=255, font=f)
        for y in range(H):
            for x in range(W):
                if outer.getpixel((x, y)) > 128:
                    px[y][x] = 3          # theme-dark outer outline
                if inner.getpixel((x, y)) > 128:
                    px[y][x] = 5          # theme-mid inner outline
                if fill.getpixel((x, y)) > 128:
                    px[y][x] = 15         # white fill (white in every theme)
        cy += (b[3] - b[1]) + 2
    out = bytearray(len(tile_bytes))
    for spr in range(2):
        for t in range(64):
            ti = spr * 64 + t; tx = spr * 64 + (t % 8) * 8; ty = (t // 8) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    lo = px[ty + y][tx + x] & 0xF
                    hi = px[ty + y][tx + x + 1] & 0xF
                    out[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)
    return bytes(out)


# mg_rslt effect banners (chunks 20-27): 96t = 3 sprites of 8x4 = 192x32 gold
# pill with a horizontal gradient + shine bands and white JP text with an
# orange outline. ch19 is their ANCL: pal0 = live gold, pal1 = darker variant,
# pals 2-15 = near-black ramps (the popup's fade animation), so the render
# must stay index-faithful or the fade flashes garbage. Probed indices
# (tools/_idx_probe96.py): glyph outline core 2/3 (text-exclusive), AA 5/6,
# fill 15 (shared with the gradient's brightest band — wiped pixels heal by
# BFS because the bands run horizontally past the text on both sides).
# idx 0 = transparency key, 1 = outer rim, 4 = pill border, 7-15 = gradient.
MG_RSLT_EFFECT_GLYPH_IDXS = {2, 3, 5, 6, 15}
MG_RSLT_EFFECT_SIZE = 15
# The pill interior gradient indices ordered by luminance under ch19 pal0
# (tools/_idx_probe96.py). Inpainted row gaps interpolate along this ramp so
# bands fade into each other like the original instead of running flat.
MG_RSLT_EFFECT_RAMP = (7, 9, 8, 10, 11, 12, 13, 14, 15)


def _render_mg_rslt_effect(tile_bytes, text):
    """Render one 192x32 mg_rslt effect banner index-faithfully: decode the
    ORIGINAL tiles, wipe the JP glyph indices (dilated 2px for anti-alias
    bleed) inside the text zone, BFS-inpaint the hole from the surrounding
    gradient, then overlay the EN label with the ORIGINAL glyph indices
    (fill 15, outline 5 inner / 2 outer) centered on one line."""
    from collections import deque
    W, H = 192, 32
    px = [[0] * W for _ in range(H)]
    for s in range(3):
        for t in range(32):
            ti = s * 32 + t; tx = s * 64 + (t % 8) * 8; ty = (t // 8) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    b = tile_bytes[ti * 32 + y * 4 + x // 2]
                    px[ty + y][tx + x] = b & 0xF
                    px[ty + y][tx + x + 1] = (b >> 4) & 0xF
    # text zone = bbox of the text-exclusive outline core (idx 2/3) padded 4px,
    # clamped inside the pill so the rim/border are untouched
    core = [(x, y) for y in range(H) for x in range(W) if px[y][x] in (2, 3)]
    if core:
        zx0 = max(6, min(p[0] for p in core) - 4)
        zx1 = min(185, max(p[0] for p in core) + 4)
        zy0 = max(4, min(p[1] for p in core) - 4)
        zy1 = min(27, max(p[1] for p in core) + 4)
    else:
        zx0, zx1, zy0, zy1 = 28, 168, 6, 26
    wiped = [[False] * W for _ in range(H)]
    for y in range(zy0, zy1 + 1):
        for x in range(zx0, zx1 + 1):
            if px[y][x] in MG_RSLT_EFFECT_GLYPH_IDXS:
                wiped[y][x] = True
    for _ in range(2):
        grow = []
        for y in range(zy0, zy1 + 1):
            for x in range(zx0, zx1 + 1):
                if wiped[y][x]:
                    continue
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        ny, nx = y + dy, x + dx
                        if 0 <= ny < H and 0 <= nx < W and wiped[ny][nx]:
                            grow.append((y, x))
                            break
                    else:
                        continue
                    break
        for y, x in grow:
            wiped[y][x] = True
    # ROW-WISE inpaint: the background is horizontal gradient bands that run
    # the full pill width, so each wiped run is rebuilt from its own row's
    # endpoints. Copying the nearest seed left flat over-long lines with a
    # hard seam mid-gap; instead, when both endpoints sit on the gradient
    # ramp, INTERPOLATE between their ramp positions across the gap with a
    # 2-phase ordered dither — the same banding-with-dithered-fade structure
    # the original art uses. (Isotropic BFS was worse still: it pulled from
    # vertically-adjacent bands and made lines visibly fade out in place.)
    rank = {v: i for i, v in enumerate(MG_RSLT_EFFECT_RAMP)}
    for y in range(zy0, zy1 + 1):
        x = 0
        while x < W:
            if not wiped[y][x]:
                x += 1
                continue
            x0 = x
            while x < W and wiped[y][x]:
                x += 1
            x1 = x - 1                          # maximal wiped run [x0, x1]
            lv = px[y][x0 - 1] if x0 > 0 else None
            rv = px[y][x1 + 1] if x1 + 1 < W else None
            if lv is None and rv is None:
                continue                        # full-row wipe: BFS net below
            if lv is None:
                lv = rv
            if rv is None:
                rv = lv
            n = x1 - x0 + 1
            if lv in rank and rv in rank:
                r0, r1 = rank[lv], rank[rv]
                for i in range(n):
                    t = (i + 1) / (n + 1)
                    v = r0 + (r1 - r0) * t
                    base = int(v)
                    thr = 0.25 if ((x0 + i + y) % 2 == 0) else 0.75
                    step = 1 if (v - base) > thr else 0
                    px[y][x0 + i] = MG_RSLT_EFFECT_RAMP[
                        min(base + step, len(MG_RSLT_EFFECT_RAMP) - 1)]
                    wiped[y][x0 + i] = False
            else:                               # endpoint off-ramp (rim/border)
                for i in range(n):
                    px[y][x0 + i] = lv if i < n / 2 else rv
                    wiped[y][x0 + i] = False
    # safety net for any row with no seeds (never expected inside the pill)
    q = deque()
    for y in range(H):
        for x in range(W):
            if wiped[y][x]:
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < W and 0 <= ny < H and wiped[ny][nx]:
                    q.append((x, y))
                    break
    while q:
        x, y = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < W and 0 <= ny < H and wiped[ny][nx]:
                px[ny][nx] = px[y][x]
                wiped[ny][nx] = False
                q.append((nx, ny))
    f = ImageFont.truetype(SCHED_OVAL_FONT_PATH, MG_RSLT_EFFECT_SIZE)
    d0 = ImageDraw.Draw(Image.new("L", (1, 1)))
    b = d0.textbbox((0, 0), text, font=f, stroke_width=2)
    b = _level(b, f, stroke=2)
    lx = 96 - (b[2] - b[0]) // 2 - b[0]
    ly = 16 - (b[3] - b[1]) // 2 - b[1]
    outer = Image.new("L", (W, H), 0)
    ImageDraw.Draw(outer).text((lx, ly), text, fill=255, font=f, stroke_width=2, stroke_fill=255)
    inner = Image.new("L", (W, H), 0)
    ImageDraw.Draw(inner).text((lx, ly), text, fill=255, font=f, stroke_width=1, stroke_fill=255)
    fill = Image.new("L", (W, H), 0)
    ImageDraw.Draw(fill).text((lx, ly), text, fill=255, font=f)
    for y in range(H):
        for x in range(W):
            if outer.getpixel((x, y)) > 128:
                px[y][x] = 2          # orange outline core
            if inner.getpixel((x, y)) > 128:
                px[y][x] = 5          # lighter orange inner ring
            if fill.getpixel((x, y)) > 128:
                px[y][x] = 15         # white fill
    out = bytearray(len(tile_bytes))
    for s in range(3):
        for t in range(32):
            ti = s * 32 + t; tx = s * 64 + (t % 8) * 8; ty = (t // 8) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    lo = px[ty + y][tx + x] & 0xF
                    hi = px[ty + y][tx + x + 1] & 0xF
                    out[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)
    return bytes(out)


def patch_mg_rslt_buttons(rom, arm9, orig_rom):
    """Custom-render every mg_rslt.R00 chunk the generic passes mishandle:
    chunks 0/2/4 (result title cards), chunk 6 (Continue/Quit), chunks 9-18
    (arrival banners) and chunks 20-27 (effect banners).

    Chunk 6 is NOT a single label: it is two stacked 128x32 buttons,
    Ⓑ続ける (Continue, tiles 0-63) and 終了Ⓐ (Quit, tiles 64-127).  The
    generic renderer centres one label across a 128x64 canvas and destroys
    both.  Here we re-render English onto the ORIGINAL clean tiles, keeping
    the [A]/[B] icons.  Chunk 2 was once reverted-JP because its sprite
    layout was unconfirmed; the 2026-06-10 audit verified all three title
    cards' layouts by render coherence, so 成功/失敗/時間切れ now become
    WELL DONE / GAME OVER / YOUR TIME IS UP!  Must run AFTER the mg_rslt_128 pass so
    it overwrites that pass's output.
    """
    MG_RSLT_TABLE = 0x020EAB50
    MG_RSLT_ENTRIES = 37
    cur_data = bytes(rom.getFileByName("bmp/mg_rslt.R00"))
    entries = [read_chunk_entry(arm9, MG_RSLT_TABLE, i)
               for i in range(MG_RSLT_ENTRIES)]
    orig_arm9 = bytearray(orig_rom.arm9)
    orig_data = bytes(orig_rom.getFileByName("bmp/mg_rslt.R00"))

    # Chunk 6 — render English onto the ORIGINAL clean button tiles.
    o6, s6 = read_chunk_entry(orig_arm9, MG_RSLT_TABLE, 6)
    dec6, _ = decode_lzss_blob(orig_data[o6:o6 + s6])
    tb6 = bytearray(dec6[8:])
    _render_mg128_button(tb6, 0, "Continue", 35, 110, 37, 108, 14)
    _render_mg128_button(tb6, 64, "Quit", 16, 91, 18, 89, 14)
    new6 = compress_with_header(dec6[:8] + bytes(tb6))

    # Chunks 0/2/4 — result title cards 成功/失敗/時間切れ -> EN (FIND-005;
    # layouts verified by render coherence, which retired ch2's old revert).
    replace = {6: new6}
    for ci, tc_words in MG_RSLT_TITLECARD.items():
        oc, sc = read_chunk_entry(orig_arm9, MG_RSLT_TABLE, ci)
        decc, _ = decode_lzss_blob(orig_data[oc:oc + sc])
        art, size = decc[8:], 64 * 32
        new_tiles = b"".join(
            _render_mg_rslt_titlecard(bytearray(art[k * size:(k + 1) * size]), word, 1,
                                      MG_RSLT_TITLE_SIZE[ci])
            for k, word in enumerate(tc_words)) + art[len(tc_words) * size:]
        replace[ci] = compress_with_header(decc[:8] + bytes(new_tiles))

    # Chunks 9-18 — arrival banners ("Xが来た!" + お手伝い終了): keep the green
    # oval + yellow interior, wipe the katakana, overlay English. Rendered from
    # the ORIGINAL clean banner tiles (the generic 128t pass garbled them).
    banners = {}
    for ci in MG_RSLT_BANNER:
        oc, sc = read_chunk_entry(orig_arm9, MG_RSLT_TABLE, ci)
        banners[ci] = decode_lzss_blob(orig_data[oc:oc + sc])[0]
    background = _mg_rslt_banner_background(list(banners.values()))
    for ci, text in MG_RSLT_BANNER.items():
        decc = banners[ci]
        new_tiles = _render_mg_rslt_banner(bytearray(decc[8:]), text, background)
        replace[ci] = compress_with_header(decc[:8] + bytes(new_tiles))

    # Chunks 20-27 — effect banners (96t gold pills): the generic 96t template
    # pass replaces the gradient art with roulette-frame junk, so re-render
    # them index-faithfully from the clean ORIG (overwrites that pass's output).
    import csv
    with open(DATA_DIR / "mg_rslt_96_labels.tsv", encoding="utf-8") as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            ci = 20 + int(row["index"])
            oc, sc = read_chunk_entry(orig_arm9, MG_RSLT_TABLE, ci)
            decc, _ = decode_lzss_blob(orig_data[oc:oc + sc])
            new_tiles = _render_mg_rslt_effect(bytearray(decc[8:]), row["english"])
            replace[ci] = compress_with_header(decc[:8] + bytes(new_tiles))

    # Chunks 29-36 — gold bonus cards (128t, two lines). The generic 128t pass
    # put the arrival banner's oval under them (part 3 review), so they are
    # drawn from the original cards by bonus_cards.py.
    from bonus_cards import draw_cards
    with open(DATA_DIR / "mg_rslt_128_labels.tsv", encoding="utf-8") as fh:
        texts = {17 + int(r["index"]): r["english"]
                 for r in csv.DictReader(fh, delimiter="\t") if 12 <= int(r["index"]) <= 19}
    orig_cards = {}
    for ci in range(29, 37):
        oc, sc = read_chunk_entry(orig_arm9, MG_RSLT_TABLE, ci)
        orig_cards[ci] = decode_lzss_blob(orig_data[oc:oc + sc])[0]
    for ci, dec in draw_cards(orig_cards, texts).items():
        replace[ci] = compress_with_header(dec)

    rebuild_r00(rom, arm9, "bmp/mg_rslt.R00", MG_RSLT_TABLE, entries,
                cur_data, replace)
    print("  mg_rslt: chunks0/2/4 title cards (WELL DONE/GAME OVER/YOUR TIME IS UP!) "
          "+ chunk6 Continue/Quit + chunks9-18 arrival banners "
          "+ chunks20-27 effect banners + chunks29-36 bonus cards custom-rendered")


# mg4.R00 topic/instruction banners (chunks 101-109): 256t = 4 sprites of 8x8 =
# 256x64. A wide pink pill (body magenta 3 / pink 13, transparent cyan-key 0
# outside) holding white(15)+dark(1) JP text. The generic 256t pass ghosted +
# squashed it; this keeps the pill, wipes the text per-row, overlays English
# (white 15 + dark 1 outline), word-wrapped to fit the wide pill.
MG4_BANNER = _tsv_english("mg4_256_labels.tsv", 101, range(0, 9))
MG4_GLYPH = {1, 15}                 # dark outline + white fill = the JP text
MG4_BAN_SIZE = 15                   # uniform letter size for EVERY banner (was _fit_wrap 7-26)
MG4_FILL_IDX = 15                   # white fill
MG4_OUTLINE_IDX = 1                 # dark-pink (140,8,115) outline
MG4_MAXW = 200                      # usable text width inside the 250px pill (end-caps eat the rest)

# Two clean pink-pill backgrounds (kanji removed, Gemini-rendered), one per layout:
#   short = 1-line "Topic: X" pill (ch101/102/106-109);  tall = 2-line instruction pill (ch103-105)
_MG4_BG_BINS = {
    "short": Path(__file__).resolve().parents[1] / "translation_data" / "mg4_256_bg_short.bin",
    "tall":  Path(__file__).resolve().parents[1] / "translation_data" / "mg4_256_bg_tall.bin",
}
_mg4_bg_cache = {}


def _mg4_bg(layout):
    if layout not in _mg4_bg_cache:
        raw = _MG4_BG_BINS[layout].read_bytes()
        _mg4_bg_cache[layout] = [[raw[y * 256 + x] for x in range(256)] for y in range(64)]
    return _mg4_bg_cache[layout]


def _fit_wrap(text, maxw, maxh, draw, font_path, max_lines=3, smin=7, smax=26):
    """Biggest font where `text` greedy-wraps into <=max_lines fitting (maxw,maxh)."""
    words = text.split()
    for size in range(smax, smin - 1, -1):
        f = ImageFont.truetype(font_path, size)
        lines, cur = [], ""
        for w in words:
            t = (cur + " " + w).strip()
            if cur and draw.textbbox((0, 0), t, font=f, stroke_width=2)[2] > maxw:
                lines.append(cur); cur = w
            else:
                cur = t
        if cur:
            lines.append(cur)
        if len(lines) > max_lines:
            continue
        dims = [draw.textbbox((0, 0), ln, font=f, stroke_width=2) for ln in lines]
        wmax = max(d[2] - d[0] for d in dims)
        htot = sum(d[3] - d[1] for d in dims) + (len(lines) - 1) * 2
        if wmax <= maxw and htot <= maxh:
            return f, lines, dims
    return None


def _render_mg4_banner(tile_bytes, text):
    """Render one 256x64 mg4 banner. Paint the shared clean pink-pill background for the
    matching layout (kanji removed, Gemini-rendered — _mg4_bg()), then overlay English at the
    UNIFORM size MG4_BAN_SIZE: white fill (15) + dark-pink (1) outline, greedy-wrapped to the
    pill. Layout (short 1-line / tall 2-line pill) is detected from the original pill height."""
    W, H = 256, 64
    # decode the ORIGINAL to detect layout by pill height (short ~32px / tall ~50px)
    opx = [[0] * W for _ in range(H)]
    for spr in range(4):
        for t in range(64):
            ti = spr * 64 + t; tx = spr * 64 + (t % 8) * 8; ty = (t // 8) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    b = tile_bytes[ti * 32 + y * 4 + x // 2]
                    opx[ty + y][tx + x] = b & 0xF
                    opx[ty + y][tx + x + 1] = (b >> 4) & 0xF
    oys = [y for y in range(H) for x in range(W) if opx[y][x]]
    layout = "tall" if (oys and (max(oys) - min(oys) + 1) >= 40) else "short"
    # start from the clean baked background for this layout
    px = [row[:] for row in _mg4_bg(layout)]
    pys = [y for y in range(H) for x in range(W) if px[y][x]]
    cy_pill = (min(pys) + max(pys)) // 2 if pys else H // 2
    cx = W // 2
    # greedy word-wrap at the fixed uniform size
    f = ImageFont.truetype(SCHED_OVAL_FONT_PATH, MG4_BAN_SIZE)
    draw = ImageDraw.Draw(Image.new("L", (1, 1)))
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if cur and draw.textbbox((0, 0), t, font=f, stroke_width=1)[2] > MG4_MAXW:
            lines.append(cur); cur = w
        else:
            cur = t
    if cur:
        lines.append(cur)
    dims = [draw.textbbox((0, 0), ln, font=f, stroke_width=1) for ln in lines]
    htot = sum(d[3] - d[1] for d in dims) + (len(lines) - 1) * 2
    cy = cy_pill - htot // 2
    for li, ln in enumerate(lines):
        b = dims[li]; lw, lh = b[2] - b[0], b[3] - b[1]
        lx = cx - lw // 2 - b[0]; ly = cy - b[1]
        out_img = Image.new("L", (W, H), 0)
        ImageDraw.Draw(out_img).text((lx, ly), ln, fill=255, font=f,
                                     stroke_width=1, stroke_fill=255)
        fill_img = Image.new("L", (W, H), 0)
        ImageDraw.Draw(fill_img).text((lx, ly), ln, fill=255, font=f)  # exact glyph, NO dilation
        for y in range(H):
            for x in range(W):
                if fill_img.getpixel((x, y)) > 128:
                    px[y][x] = MG4_FILL_IDX            # thin white fill (exact glyph)
                elif out_img.getpixel((x, y)) > 128:
                    px[y][x] = MG4_OUTLINE_IDX         # 1px dark-pink outline
        cy += lh + 2
    out = bytearray(tile_bytes)
    for spr in range(4):
        for t in range(64):
            ti = spr * 64 + t; tx = spr * 64 + (t % 8) * 8; ty = (t // 8) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    lo = px[ty + y][tx + x] & 0xF
                    hi = px[ty + y][tx + x + 1] & 0xF
                    out[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)
    return bytes(out)


def patch_mg4_banners(rom, arm9, orig_rom):
    """mg4.R00 topic/instruction banners (chunks 101-109): keep the pink pill,
    wipe the JP, overlay word-wrapped English."""
    TBL = 0x020EB244
    orig_arm9 = orig_rom.arm9
    orig_data = orig_rom.getFileByName("bmp/mg4.R00")
    n = 110
    entries = [read_chunk_entry(orig_arm9, TBL, i) for i in range(n)]
    modified = {}
    for ci, text in MG4_BANNER.items():
        o, s = entries[ci]
        dec, _ = decode_lzss_blob(bytes(orig_data[o:o + s]))
        modified[ci] = compress_with_header(dec[:8] + _render_mg4_banner(bytearray(dec[8:]), text))
        print(f"  mg4 banner chunk[{ci}]: {text}")
    rebuild_r00(rom, arm9, "bmp/mg4.R00", TBL, entries, orig_data, modified)


# endsel.R00 ending-choice cards (128t): 8x16 = 64x128 TALL card. Purple frame +
# transparent(0) interior with a red-dot(11) grid + speech-bubble icon + the
# choice label in VERTICAL 2-column Japanese. Keep the frame + dots + bubble,
# wipe the vertical JP, overlay wrapped horizontal English (light fill + dark
# outline). The generic 128t pass used a wide layout and garbled it.
# Card text-zone masks (user-painted: card interior filled black = where the kanji is wiped
# and English is drawn; frame + inner border + speech bubble preserved). 64x128, 1 byte/pixel,
# 1 = text zone. The ROM has TWO card designs: A = full-width (x0-63), shorter; B = inset
# (x2-61), taller/leaner. Each has its own mask. Built by tools/_endsel_bake_mask.py from
# qa/phase4b/endsel_128/_lay_8x16_clean.png (A) and _lay_8x16_B_clean.png (B).
_ENDSEL_MASK_BINS = {
    "A": Path(__file__).resolve().parents[1] / "translation_data" / "endsel_128_textmask_A.bin",
    "B": Path(__file__).resolve().parents[1] / "translation_data" / "endsel_128_textmask_B.bin",
}
_endsel_mask_cache = {}


def _endsel_mask(design):
    if design not in _endsel_mask_cache:
        raw = _ENDSEL_MASK_BINS[design].read_bytes()
        m = [[raw[y * 64 + x] == 1 for x in range(64)] for y in range(128)]
        xs = [x for y in range(128) for x in range(64) if m[y][x]]
        ys = [y for y in range(128) for x in range(64) if m[y][x]]
        _endsel_mask_cache[design] = (m, (min(xs), max(xs), min(ys), max(ys)))
    return _endsel_mask_cache[design]


# Standardized card text sizes. The longest single word caps the size on the narrow card, so
# labels with long words are abbreviated in endsel_128_labels.tsv (American->USA, Japanese->JP,
# European->EU, Trapnest->band, etc.). The largest size whose greedy word-wrap fits the card's
# text mask wins; 8 is the last-resort fallback (only "Pompadour"-class single words hit it).
ENDSEL_SIZES = (13, 11, 9)


def _endsel_wrap(text, size, maxw, maxh, draw):
    f = ImageFont.truetype(SCHED_OVAL_FONT_PATH, size)
    words = text.split() or [text]
    lines, cur = [], ""

    def w(s):
        b = draw.textbbox((0, 0), s, font=f)
        return b[2] - b[0]

    for word in words:
        t = (cur + " " + word).strip()
        if w(t) <= maxw:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = word
            if w(word) > maxw:               # single word too wide at this size
                return None
    if cur:
        lines.append(cur)
    dims = [draw.textbbox((0, 0), ln, font=f) for ln in lines]
    if sum(d[3] - d[1] for d in dims) + (len(lines) - 1) * 2 > maxh:
        return None
    return f, lines, dims


def _render_endsel_card(tile_bytes, text):
    P = [[0] * 64 for _ in range(128)]
    for t in range(128):
        c, r = t % 8, t // 8
        for y in range(8):
            for x in range(0, 8, 2):
                b = tile_bytes[t * 32 + y * 4 + x // 2]
                P[r * 8 + y][c * 8 + x] = b & 0xF
                P[r * 8 + y][c * 8 + x + 1] = (b >> 4) & 0xF
    # detect card design by its drawn extent: A is full-width (left edge at x0-1), B is inset.
    nzx = [x for y in range(128) for x in range(64) if P[y][x] != 0]
    design = "A" if (nzx and min(nzx) <= 1) else "B"
    mask, (mx0, mx1, my0, my1) = _endsel_mask(design)
    # clear the text zone to the card's DOMINANT interior index (the diamond-
    # texture base, themed by the live palettes ch36/ch44). A hardcoded index
    # only looked right under the wrong preview palette: idx1 is a fixed brown
    # in every theme. Excluding 0 (transparent key) and 15 (JP glyph fill),
    # the mode of the original mask pixels is the texture base. Flattening the
    # diamond texture here is an accepted tradeoff. Frame, inner border, dots
    # and the speech bubble (all outside the mask) are preserved untouched.
    in_cnt, tot_cnt = {}, {}
    for y in range(128):
        for x in range(64):
            v = P[y][x]
            tot_cnt[v] = tot_cnt.get(v, 0) + 1
            if mask[y][x]:
                in_cnt[v] = in_cnt.get(v, 0) + 1
    # glyph indices (fill AND outline — outline differs per design: 2 on A,
    # 3 on B) live almost exclusively inside the mask, while the texture base
    # also covers the interior margins outside it. On text-dense cards the
    # outline can outnumber the base (ch57), so an in-mask-only mode is wrong.
    cands = {v: c for v, c in in_cnt.items()
             if v not in (0, 15) and c < 0.9 * tot_cnt.get(v, 1)}
    body = max(cands, key=cands.get) if cands else (
        max((v for v in in_cnt if v != 0), key=in_cnt.get, default=1))
    for y in range(128):
        for x in range(64):
            if mask[y][x]:
                P[y][x] = body
    draw = ImageDraw.Draw(Image.new("L", (1, 1)))
    mw, mh = (mx1 - mx0) - 2, (my1 - my0) - 6
    res = None
    for sz in ENDSEL_SIZES:                  # largest standardized size that fits wins
        res = _endsel_wrap(text, sz, mw, mh, draw)
        if res:
            break
    if res is None:                          # last resort: size 8
        f8 = ImageFont.truetype(SCHED_OVAL_FONT_PATH, 8)
        res = _endsel_wrap(text, 8, mw, mh, draw) or (
            f8, [text], [draw.textbbox((0, 0), text, font=f8)])
    f, lines, dims = res
    htot = sum(d[3] - d[1] for d in dims) + (len(lines) - 1) * 2
    cy = my0 + ((my1 - my0) - htot) // 2
    cx = (mx0 + mx1) // 2
    for li, ln in enumerate(lines):
        b = dims[li]
        lx = cx - (b[2] - b[0]) // 2 - b[0]; ly = cy - b[1]
        # crisp WHITE glyph (idx15), NO outline — sharpest legibility at small sizes (per user)
        glyph = Image.new("L", (64, 128), 0)
        ImageDraw.Draw(glyph).text((lx, ly), ln, fill=255, font=f)
        for y in range(128):
            for x in range(64):
                if mask[y][x] and glyph.getpixel((x, y)) > 128:
                    P[y][x] = 15
        cy += b[3] - b[1] + 2
    out = bytearray(tile_bytes)
    for t in range(128):
        c, r = t % 8, t // 8
        for y in range(8):
            for x in range(0, 8, 2):
                lo = P[r * 8 + y][c * 8 + x] & 0xF
                hi = P[r * 8 + y][c * 8 + x + 1] & 0xF
                out[t * 32 + y * 4 + x // 2] = lo | (hi << 4)
    return bytes(out)


def patch_endsel_cards(rom, arm9, orig_rom):
    """endsel.R00 ending-choice cards (128t, 8x16): keep the framed card, wipe
    the vertical JP, overlay wrapped English. TSV order == 128t-chunk order."""
    import csv
    from pathlib import Path
    TBL = 0x020EBB9C; N = 69
    orig_arm9 = orig_rom.arm9
    orig_data = orig_rom.getFileByName("bmp/endsel.R00")
    cur_data = bytes(rom.getFileByName("bmp/endsel.R00"))     # compose on current
    cur_entries = [read_chunk_entry(arm9, TBL, i) for i in range(N)]
    orig_entries = [read_chunk_entry(orig_arm9, TBL, i) for i in range(N)]
    labels = {}
    with open(DATA_DIR / "endsel_128_labels.tsv", encoding="utf-8") as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            labels[int(row["index"])] = row["english"]
    # collect 128t ANCG chunks (clean ORIG) in order -> u-index
    order = []
    for i in range(N):
        o, s = orig_entries[i]
        if o + s > len(orig_data):      # a bad entry would shift every later label
            raise RuntimeError(f"endsel chunk {i}: entry runs past the file")
        if s < 4:
            raise RuntimeError(f"endsel chunk {i}: expected at least 4 bytes, got {s}")
        # a chunk that does not decode would shift every later label (part 3 review)
        dec, info = decode_lzss_blob(bytes(orig_data[o:o + s]))
        if not info.get("match"):
            raise RuntimeError(f"endsel chunk {i} decodes to the wrong size")
        if dec[:4] == b"ANCG" and (len(dec) - 8) // 32 == 128:
            order.append(i)
    modified = {}
    for u, ci in enumerate(order):
        if u not in labels:
            continue
        o, s = orig_entries[ci]
        dec, _ = decode_lzss_blob(bytes(orig_data[o:o + s]))   # render from clean orig
        modified[ci] = compress_with_header(dec[:8] + _render_endsel_card(bytearray(dec[8:]), labels[u]))
        print(f"  endsel card chunk[{ci}] (u{u}): {labels[u]}")
    # unmodified chunks are preserved from the current file
    rebuild_r00(rom, arm9, "bmp/endsel.R00", TBL, cur_entries, cur_data,
                modified)


# endsel.R00 ending NARRATION banners (256t = 256x64, 4 sprites side-by-side): a purple
# THOUGHT-BUBBLE (frame 14, dark-purple 12 upper band, maroon 11 stripe, black lower band,
# tail bubbles) holding a 1-2 line JP narration. The JP glyphs share shades with the bubble
# structure, so instead of in-place removal we paint a BAKED CLEAN BUBBLE — user-cleaned,
# glyph-free: translation_data/endsel_256_bubble_bg.bin, baked by tools/_endsel256_bake_bg.py
# from qa/phase4b/endsel_256/_spr_side_clean.png — and overlay English at the UNIFORM size
# ENDSEL_NARR_SIZE (largest where every label greedy-wraps to <=2 lines at ENDSEL_NARR_MAXW):
# lavender-white 15 exact-glyph fill + 1px black 1 outline, centred on the bubble BODY and
# clipped to it (text can never spill past the frame or into the tail).
ENDSEL_NARR_SIZE = 11
ENDSEL_NARR_MAXW = 216
ENDSEL_NARR_FT = 3                  # frame-ring thickness excluded from the text zone
_ENDSEL_NARR_BG_BIN = Path(__file__).resolve().parents[1] / "translation_data" / "endsel_256_bubble_bg.bin"
_endsel_narr_cache = None


def _endsel_narr_bg():
    """(bg idx grid, body text-mask, (cx, cy) text centre) — computed once from the bake."""
    global _endsel_narr_cache
    if _endsel_narr_cache is not None:
        return _endsel_narr_cache
    from collections import deque
    W, H = 256, 64
    raw = _ENDSEL_NARR_BG_BIN.read_bytes()
    bg = [[raw[y * W + x] for x in range(W)] for y in range(H)]
    # exterior = transparent pixels reachable from the image border
    ext = [[False] * W for _ in range(H)]
    dq = deque()
    for x in range(W):
        for y in (0, H - 1):
            if bg[y][x] == 0 and not ext[y][x]:
                ext[y][x] = True; dq.append((x, y))
    for y in range(H):
        for x in (0, W - 1):
            if bg[y][x] == 0 and not ext[y][x]:
                ext[y][x] = True; dq.append((x, y))
    while dq:
        x, y = dq.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < W and 0 <= ny < H and not ext[ny][nx] and bg[ny][nx] == 0:
                ext[ny][nx] = True; dq.append((nx, ny))
    # BFS depth into the bubble; deep = past the frame ring
    INF = 1 << 30
    dist = [[INF] * W for _ in range(H)]
    dq = deque()
    for y in range(H):
        for x in range(W):
            if ext[y][x]:
                dist[y][x] = 0; dq.append((x, y))
    while dq:
        x, y = dq.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < W and 0 <= ny < H and dist[ny][nx] == INF:
                dist[ny][nx] = dist[y][x] + 1; dq.append((nx, ny))
    # text zone = deep rows wide enough to be the bubble BODY (excludes frame + tail)
    mask = [[False] * W for _ in range(H)]
    rows = []
    for y in range(H):
        deep = [dist[y][x] > ENDSEL_NARR_FT for x in range(W)]
        if sum(deep) >= 180:
            rows.append(y); mask[y] = deep
    xs = [x for y in rows for x in range(W) if mask[y][x]]
    cx = (min(xs) + max(xs)) // 2
    cy = (rows[0] + rows[-1] + 1) // 2
    _endsel_narr_cache = (bg, mask, (cx, cy))
    return _endsel_narr_cache


def _render_endsel_narration(tile_bytes, text):
    W, H = 256, 64
    bg, mask, (cx, cyc) = _endsel_narr_bg()
    px = [row[:] for row in bg]                     # start from the clean bubble
    f = ImageFont.truetype(SCHED_OVAL_FONT_PATH, ENDSEL_NARR_SIZE)
    draw = ImageDraw.Draw(Image.new("L", (1, 1)))
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if cur and draw.textbbox((0, 0), t, font=f, stroke_width=1)[2] > ENDSEL_NARR_MAXW:
            lines.append(cur); cur = w
        else:
            cur = t
    if cur:
        lines.append(cur)
    dims = [draw.textbbox((0, 0), ln, font=f, stroke_width=1) for ln in lines]
    htot = sum(d[3] - d[1] for d in dims) + (len(lines) - 1) * 2
    cy = cyc - htot // 2
    for li, ln in enumerate(lines):
        b = dims[li]; lx = cx - (b[2] - b[0]) // 2 - b[0]; ly = cy - b[1]
        oi = Image.new("L", (W, H), 0)
        ImageDraw.Draw(oi).text((lx, ly), ln, fill=255, font=f, stroke_width=1, stroke_fill=255)
        fi = Image.new("L", (W, H), 0)
        ImageDraw.Draw(fi).text((lx, ly), ln, fill=255, font=f)   # exact glyph, NO dilation
        for y in range(H):
            for x in range(W):
                if not mask[y][x]:
                    continue
                if fi.getpixel((x, y)) > 128:
                    px[y][x] = 15
                elif oi.getpixel((x, y)) > 128:
                    px[y][x] = 1
        cy += b[3] - b[1] + 2
    out = bytearray(tile_bytes)
    for spr in range(4):
        for t in range(64):
            ti = spr * 64 + t; tx = spr * 64 + (t % 8) * 8; ty = (t // 8) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    lo = px[ty + y][tx + x] & 0xF
                    hi = px[ty + y][tx + x + 1] & 0xF
                    out[ti * 32 + y * 4 + x // 2] = lo | (hi << 4)
    return bytes(out)


def patch_endsel_narration(rom, arm9, orig_rom):
    """endsel.R00 narration banners (256t): flat-fill body, overlay wrapped EN.
    Composes on current ROM (so it doesn't clobber the 128t cards)."""
    import csv
    from pathlib import Path
    TBL = 0x020EBB9C; N = 69
    orig_arm9 = orig_rom.arm9
    orig_data = orig_rom.getFileByName("bmp/endsel.R00")
    cur_data = bytes(rom.getFileByName("bmp/endsel.R00"))
    cur_entries = [read_chunk_entry(arm9, TBL, i) for i in range(N)]
    orig_entries = [read_chunk_entry(orig_arm9, TBL, i) for i in range(N)]
    labels = {}
    with open(DATA_DIR / "endsel_256_labels.tsv", encoding="utf-8") as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            labels[int(row["index"])] = row["english"]
    modified = {}
    seen = {}; u = 0
    for i in range(N):
        o, s = orig_entries[i]
        if o + s > len(orig_data):      # a bad entry would shift every later label
            raise RuntimeError(f"endsel chunk {i}: entry runs past the file")
        if s < 4:
            raise RuntimeError(f"endsel chunk {i}: expected at least 4 bytes, got {s}")
        dec, info = decode_lzss_blob(bytes(orig_data[o:o + s]))   # fails loudly, see above
        if not info.get("match"):
            raise RuntimeError(f"endsel chunk {i} decodes to the wrong size")
        if not (dec[:4] == b"ANCG" and (len(dec) - 8) // 32 == 256):
            continue
        td = dec[8:]
        if td in seen:
            uidx = seen[td]
        else:
            seen[td] = u; uidx = u; u += 1
        if uidx in labels:
            modified[i] = compress_with_header(dec[:8] + _render_endsel_narration(bytearray(td), labels[uidx]))
            print(f"  endsel narration chunk[{i}] (u{uidx}): {labels[uidx][:40]}")
    rebuild_r00(rom, arm9, "bmp/endsel.R00", TBL, cur_entries, cur_data,
                modified)


def patch_osyare_fashion_lr(rom, arm9, orig_rom):
    """Patch osyare.R00 chunk 4 — Fashion bottom-screen L (System) / R
    (Notebook) sub-OBJ pills (tiles 528 / 576).

    Reads chunk 4 from the CURRENT (already-patched-by-patch_osyare) rom so the
    Finish/Clothes/Makeup/Hair button edits at tiles 128/224/320/416 are
    preserved.  Must run AFTER patch_osyare.
    """
    cur_data = bytes(rom.getFileByName("bmp/osyare.R00"))
    entries = [read_chunk_entry(arm9, OSYARE_TABLE, i)
               for i in range(OSYARE_ENTRIES)]
    c4_o, c4_s = entries[OSYARE_FASHION_LR_CHUNK]
    cur_dec, _ = decode_lzss_blob(cur_data[c4_o:c4_o + c4_s])
    ancg_header = cur_dec[:8]
    tile_bytes = bytearray(cur_dec[8:])

    for (text, main_start, keep_L, keep_R, font_size, ty_nudge,
         sx0, sx1) in OSYARE_FASHION_LR_PILLS:
        _render_lr_pill(tile_bytes, main_start, text, keep_L, keep_R,
                             font_size, ty_nudge, sx0, sx1)
        print(f"  osyare fashion L/R: {text} @ tile {main_start}")

    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)

    rebuild_r00(rom, arm9, "bmp/osyare.R00", OSYARE_TABLE, entries, cur_data,
                {OSYARE_FASHION_LR_CHUNK: compressed})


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

    # Consensus-based template treatment.  The BG tilemap recombines
    # the 96 stored tiles into the horizontal pill via flips and
    # repetition (see tools/decode_osyare_tilemap.py), so we can't paste
    # a 192x32 horizontal template directly into the 64x96 stored grid.
    # Instead, we use the 4 sibling buttons as their own "template":
    #   * A pixel that is IDENTICAL across all 4 buttons is by
    #     definition decoration/outline (kanji glyph shapes differ from
    #     button to button, so any consensus value cannot be kanji).
    #   * A pixel inside the pill body that DIFFERS across the 4 buttons
    #     can only be kanji ink — flatten it to the solid fill colour.
    # Result: clean solid-pink pill with all original decorations
    # preserved and zero kanji bleed-through, matching the loc_com LONG
    # template look without needing to reverse-engineer the tilemap.
    SOLID_FILL = 11  # bright solid pink (palette 11 of osyare bg pal)

    all_px = [read_btn_pixels(s) for s in btn_starts]

    # consensus[y][x] is the shared value across all 4 buttons (None
    # if they disagree); body_mask[y][x] is True if at least one
    # button has a non-zero pixel here (i.e., the position is inside
    # the union pill silhouette and must be filled).
    consensus = [[None] * W_PX for _ in range(H_PX)]
    body_mask = [[False] * W_PX for _ in range(H_PX)]
    for y in range(H_PX):
        for x in range(W_PX):
            v0 = all_px[0][y][x]
            if any(px[y][x] != 0 for px in all_px):
                body_mask[y][x] = True
            if v0 != 0 and all(px[y][x] == v0 for px in all_px):
                consensus[y][x] = v0

    f = ImageFont.truetype(FONT_PATH, 14)

    for btn_start, text in OSYARE_BUTTONS:
        pixels = [[0] * W_PX for _ in range(H_PX)]
        for y in range(H_PX):
            for x in range(W_PX):
                if not body_mask[y][x]:
                    continue
                # Inside the pill body: keep the cross-button consensus
                # (decoration / outline / shared gradient) if any, else
                # fall back to the solid fill colour.  This wipes every
                # per-button-unique pixel (kanji ink) in one pass.
                if consensus[y][x] is not None:
                    pixels[y][x] = consensus[y][x]
                else:
                    pixels[y][x] = SOLID_FILL

        # Now flatten any remaining gradient stripes that survived as
        # consensus pixels (all 4 buttons share the stripe at that
        # position) so the body reads as a single clean pink block.
        for y in range(H_PX):
            for x in range(W_PX):
                if 6 <= pixels[y][x] <= 12:
                    pixels[y][x] = SOLID_FILL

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

        # Text colors match the loc_com LONG template treatment:
        # white fill (palette 15) + dark outline (palette 1) for max
        # contrast against the flattened pink fill.
        for y in range(H_PX):
            for x in range(W_PX):
                if pixels[y][x] == 0:
                    continue
                if fill_img.getpixel((x, y)) < 128:
                    pixels[y][x] = 15
                elif out_img.getpixel((x, y)) < 128:
                    pixels[y][x] = 1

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

    # ── Repaint with the shared LONG pill template ──────────────────
    # Override the consensus fill above with the same long_button_template.png
    # that loc_com/shop use. The 192x32 template is routed into each button's
    # 8x12 storage through OSYARE_BTN_TILEMAP (the game re-tiles 8x12->192x32);
    # caps/hearts/text land on unique tiles, repeated body tiles get uniform
    # body content. Each button's own sub-OBJ palette colours the one template
    # (pal 4 -> pink, pal 5 -> orange). Falls back to the consensus fill if the
    # template PNG is absent.
    long_template = _game_pill(orig_rom, "loc_com", "long")      # the same colour numbers
    if long_template is not None:
        for btn_start, text in OSYARE_BUTTONS:
            canvas = [row[:] for row in long_template]   # 32x192 index grid
            bb = ImageDraw.Draw(Image.new("L", (192, 32))).textbbox(
                (0, 0), text, font=f)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            tx = (192 - tw) // 2 - bb[0]
            # Per-button vertical nudge: ink-bbox centering varies with each
            # word's ascenders/descenders, so the main letter body sits at a
            # slightly different height per label. Makeup's 'p' descender raises
            # its caps to the visually-centered spot; nudge the others up to
            # match (negative = up).
            ty = 16 - th // 2 - bb[1] + OSYARE_BTN_TY_NUDGE.get(text, 0)
            fill_img = Image.new("L", (192, 32), 255)
            ImageDraw.Draw(fill_img).text((tx, ty), text, fill=0, font=f)
            out_img = Image.new("L", (192, 32), 255)
            ImageDraw.Draw(out_img).text((tx, ty), text, fill=0, font=f,
                                         stroke_width=2, stroke_fill=0)
            for y in range(32):
                for x in range(192):
                    if canvas[y][x] == 0:
                        continue
                    if fill_img.getpixel((x, y)) < 128:
                        canvas[y][x] = 15
                    elif out_img.getpixel((x, y)) < 128:
                        canvas[y][x] = 1
            # Route the 192x32 canvas into the 8x12 storage tiles.
            # Relative tiles 0-15 are NEVER displayed by the button: the game
            # reads each button from start+16 (OAM real == oam*2 == start+16),
            # so the shown content is relative 16-111. The 24x4 -> 8x12 bijection
            # happens to route the pill's lower-right display blocks onto relative
            # 0-15, but those tiles fall outside the button and belong to the
            # makeup/eyelash selection cursor -- a separate 64x64 sub-OBJ sprite
            # at real tiles 80-143 whose bottom row is Finish's start+0..15
            # (tiles 128-143). The overflow pass below already writes the same
            # lower-right blocks to relative 96-111 where the button actually
            # reads them, so skipping relative 0-15 is loss-free and stops the
            # cursor from being overwritten by pill-body pixels.
            for drow in range(4):
                for dcol in range(24):
                    rel = OSYARE_BTN_TILEMAP[drow][dcol]
                    if rel < 16:
                        continue
                    stile = btn_start + rel
                    for y in range(8):
                        for x in range(0, 8, 2):
                            bi = y * 4 + x // 2
                            lo = canvas[drow * 8 + y][dcol * 8 + x] & 0xF
                            hi = canvas[drow * 8 + y][dcol * 8 + x + 1] & 0xF
                            tile_bytes[stile * 32 + bi] = lo | (hi << 4)
            # The game reads each button's tiles via OAM real == oam*2 ==
            # start+16, so the low-right (right third, drow 2-3) actually lands
            # on chunk-4 tiles start+96..start+111. For the first three buttons
            # that overflow falls in the next (also patched) button; the LAST
            # button (Hair) overflows into otherwise-unpatched tiles (512-527)
            # and would show the original background there, so write those
            # low-right blocks too. (Earlier buttons' copies get overwritten by
            # the next button's main pass, so only Hair's persists.)
            for drow in (2, 3):
                for col in range(8):
                    stile = btn_start + 96 + (drow - 2) * 8 + col
                    dcol = 16 + col
                    for y in range(8):
                        for x in range(0, 8, 2):
                            bi = y * 4 + x // 2
                            lo = canvas[drow * 8 + y][dcol * 8 + x] & 0xF
                            hi = canvas[drow * 8 + y][dcol * 8 + x + 1] & 0xF
                            tile_bytes[stile * 32 + bi] = lo | (hi << 4)
            print(f"  osyare t{btn_start}: {text} (long template)")

    # Recompress and rebuild
    new_ancg = ancg_header + bytes(tile_bytes)
    compressed = compress_with_header(new_ancg)

    new_data = rebuild_r00(rom, arm9, "bmp/osyare.R00", OSYARE_TABLE, entries,
                           orig_data, {4: compressed})
    print(f"  osyare.R00: {len(orig_data):,} -> {len(new_data):,} bytes")


# ── Custom 96-tile button templates ────────────────────────────────
# Two user-supplied pill designs, quantized once against the reference
# loc_com palette (palette 0 of bmp/loc_com.R00 chunk 3, the standard
# pink-pill palette).
#   short: the compact 2-per-row pill used in menus like "What to do"
#   long:  the wide 1-per-row pill used in menus like Sleep sub-menu
# The game picks short vs long per-button based on its layout in the
# OAM bytecode (paired-in-row → short, solo-in-row → long).
_BUTTON_TEMPLATE_CACHE = {}
_BUTTON_TEMPLATE_REF_PAL = [
    (0, 248, 248), (80, 24, 40), (72, 56, 64), (216, 24, 80),
    (224, 48, 104), (192, 72, 104), (248, 48, 112), (240, 64, 120),
    (240, 88, 136), (248, 120, 152), (216, 144, 168), (248, 152, 176),
    (248, 168, 184), (240, 192, 200), (248, 216, 224), (248, 248, 248),
]


_GAME_PILLS = {}


def _game_pill(orig_rom, stem, kind):
    """The game's own blank pill for bmp/<stem>.R00 (see game_pills), else our template.

    The user's templates (short/long_button_template.png) stay as the fallback.
    """
    if not _GAME_PILLS:
        import game_pills

        def lettered(name, table, count):
            data = orig_rom.getFileByName(f"bmp/{name}.R00")
            shapes = {}
            for i in range(count):
                o, s = read_chunk_entry(orig_rom.arm9, table, i)
                try:
                    dec, info = decode_lzss_blob(bytes(data[o:o + s]))
                except Exception:
                    continue
                if info.get("match") and dec[:4] == b"ANCG" and len(dec) - 8 == 96 * 32:
                    px = tiles_to_pixels(dec[8:], 96)
                    shapes.setdefault(_pill_frame(px), {}).setdefault(bytes(dec[8:]), px)
            return sorted((list(v.values()) for v in shapes.values()), key=len, reverse=True)

        guide = game_pills.blank_pill(
            lettered("scenario_chr", SCENARIO_CHR_TABLE, SCENARIO_CHR_ENTRIES)[0])
        _GAME_PILLS["scenario_chr", "long"] = guide
        for name, table, count in (("shop", 0x020810DC, 231), ("loc_com", LOC_COM_TABLE, 111),
                                   ("job", 0x02081E40, 123), ("note", 0x0207E99C, 25)):
            shapes = lettered(name, table, count)
            _GAME_PILLS[name, "long"] = game_pills.blank_pill(
                shapes[0], game_pills.recolour(guide, shapes[0]))
            if name == "loc_com":
                _GAME_PILLS[name, "short"] = game_pills.blank_pill(
                    shapes[1], _GAME_PILLS[name, "long"], middle=(77, 115))
    return _GAME_PILLS.get((stem, kind)) or _load_template(kind)


def _load_template(kind):
    """Load and quantize a button template PNG into a 32×192 palette
    index canvas.  kind is "short" or "long".  Pixels that are pure
    black or pure white in the source are treated as transparent.  The
    button is scaled to height 32 keeping its native aspect ratio and
    centered in the 192-wide canvas (no horizontal stretching)."""
    if kind in _BUTTON_TEMPLATE_CACHE:
        return _BUTTON_TEMPLATE_CACHE[kind]
    import numpy as np
    filename = "short_button_template.png" if kind == "short" \
        else "long_button_template.png"
    path = DATA_DIR / filename
    if not path.exists():
        _BUTTON_TEMPLATE_CACHE[kind] = None
        return None
    src = Image.open(path).convert("RGBA")
    arr = np.array(src, dtype=np.int32)
    is_black = (arr[..., 0] < 20) & (arr[..., 1] < 20) & (arr[..., 2] < 20)
    is_white = (arr[..., 0] > 250) & (arr[..., 1] > 250) & (arr[..., 2] > 250)
    content = (arr[..., 3] > 0) & ~is_black & ~is_white
    ys, xs = np.where(content)
    if len(ys) == 0:
        _BUTTON_TEMPLATE_CACHE[kind] = None
        return None
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    cropped = src.crop((x0, y0, x1, y1))
    scale = 32 / cropped.size[1]
    new_w = max(1, int(cropped.size[0] * scale))
    # Cap the long template at 192 wide (the canvas width).  Short
    # template is naturally narrower so this cap is a no-op for it.
    if new_w > 192:
        new_w = 192
    resized = cropped.resize((new_w, 32), Image.LANCZOS)
    canvas = Image.new("RGBA", (192, 32), (0, 0, 0, 0))
    canvas.paste(resized, ((192 - new_w) // 2, 0), resized)
    arr = np.array(canvas, dtype=np.int32)
    pal_arr = np.array(_BUTTON_TEMPLATE_REF_PAL, dtype=np.int32)
    pal_idx = [[0] * 192 for _ in range(32)]
    for y in range(32):
        for x in range(192):
            r, g, b, a = arr[y, x]
            if a < 100:
                pal_idx[y][x] = 0
                continue
            if r < 20 and g < 20 and b < 20:
                pal_idx[y][x] = 0
                continue
            if r > 250 and g > 250 and b > 250:
                pal_idx[y][x] = 0
                continue
            diffs = pal_arr[1:] - np.array([r, g, b])
            dists = (diffs ** 2).sum(axis=1)
            pal_idx[y][x] = int(dists.argmin()) + 1
    if kind == "long":
        # Erase the two stray dark dots at the very top edge of the long pill
        # (anti-aliased outline pixels that quantize to the darkest index and
        # show as black dots above the button); all other dark pixels are kept.
        pal_idx[0][10] = 0
        pal_idx[0][180] = 0
    _BUTTON_TEMPLATE_CACHE[kind] = pal_idx
    return pal_idx


# ── Generic: ARM9-table R00 files with 96-tile labels ───────────────

# mg1 answer pills: the JP lettering starts right after the speech bubble.
BUBBLE_TEXT_ZONE = (25, 183)
_PILL_INK = {3, 13, 15}                 # outline and fill of the JP lettering


def _pill_frame(px):
    """What tells the pill variants apart: the rows above and below the lettering."""
    return tuple(tuple(px[y]) for y in (0, 1, 2, 28, 29, 30, 31))


def _blank_bubble_pills(all_pixels):
    """{frame: 192x32 pill without lettering}, from the game's own pixels.

    The bubble and the end caps are the commonest pixel over every button of the variant,
    lettering colours aside; in between, each row is one flat colour.
    """
    from collections import Counter, defaultdict
    groups = defaultdict(list)
    for px in all_pixels:
        groups[_pill_frame(px)].append(px)
    blanks = {}
    odd = [f for f, pxs in groups.items() if len(pxs) < 5]
    for frame, pxs in groups.items():
        if frame in odd:
            continue

        def common(x, y):
            seen = Counter(px[y][x] for px in pxs)
            clean = Counter({v: n for v, n in seen.items() if v not in _PILL_INK})
            return (clean or seen).most_common(1)[0][0]
        blanks[frame] = [[common(150 if 25 <= x < 150 else x, y) for x in range(192)]
                         for y in range(32)]
    # chunk 592 is drawn 8 px too far left in the original: give it the nearest normal pill
    for frame in odd:
        blanks[frame] = blanks[min(blanks, key=lambda f: sum(
            a != b for ra, rb in zip(f, frame) for a, b in zip(ra, rb)))]
    return blanks


def _star_font(size):
    """A ★ a little taller than a capital of the label font at *size*, like the Japanese one.
    Segoe UI Symbol (the label fonts have no ★) is looked up only here, so a build that
    skips the job buttons does not need it."""
    return ImageFont.truetype(find_font("seguisym.ttf"), size + 3)


def patch_r00_with_table(rom, arm9, orig_rom, filepath: str,
                         table_addr: int, num_entries: int,
                         labels_tsv: str, tile_count: int = 96,
                         label_start: int = 0,
                         use_patched: bool = False,
                         own_pill: bool = False,
                         star_rows: frozenset = frozenset()):
    """Patch an R00 file using its ARM9 chunk table.

    Generic version of patch_st0 — works for any R00 with a chunk table
    and repeated same-sized ANCG label chunks.

    label_start: first chunk index that is a label (skip header chunks).
    use_patched: read file/table from rom+arm9 instead of orig_rom (for
                 second pass on files with multiple tile counts).
    own_pill: keep the game's own pill instead of our template, and start the text
              where the JP does (mg1: a speech bubble on the left, plain stripes).
    star_rows: TSV rows whose Japanese starts with a star (★): the English gets one too,
              drawn from Segoe UI Symbol in the label's own fill and outline (the six
              career jobs).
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
    tsv_path = DATA_DIR / labels_tsv
    jp_char_counts = {}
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
            jp_char_counts[idx] = sum(
                1 for c in jp
                if (0x3040 <= ord(c) <= 0x30FF) or (0x4E00 <= ord(c) <= 0x9FFF)
                or (0x3400 <= ord(c) <= 0x4DBF)
            )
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
        if o + s > len(orig_data) and i >= label_start:
            raise RuntimeError(f"{filepath} chunk {i}: entry runs past the file")
        if o + s > len(orig_data) or s < 4:
            continue
        try:
            dec, info = decode_lzss_blob(bytes(orig_data[o : o + s]))
            if not info.get("match") and i >= label_start:
                raise RuntimeError(f"{filepath} chunk {i} decodes to the wrong size")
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
        except Exception as e:
            # The TSV rows are numbered by the order of the distinct labels, so a
            # label chunk skipped here would shift every later translation
            # (part 3 review): a chunk in the label range must decode.
            if i >= label_start:
                raise RuntimeError(f"{filepath} chunk {i} does not decode: {e}") from e

    if not all_labels:
        print(f"  WARNING: no {tile_count}-tile ANCG chunks in {filepath}")
        return
    extra = sorted(k for k in translations if k >= unique_count)
    if extra:
        raise RuntimeError(f"{labels_tsv}: rows {extra} have no label in {filepath} "
                           f"({unique_count} distinct labels)")

    # Per-pixel background detection, grouped by button shape.
    from collections import Counter
    n_sprites, tps, sw, sh = _tile_layout(tile_count)
    w_px = n_sprites * sw * 8
    h_px = sh * 8

    all_pixels = [tiles_to_pixels(lb[8:], tile_count) for lb in all_labels]

    # PER-PIXEL SHARED BACKGROUND 2026-05-25:
    # Compute the modal pixel value at each (x, y) across ALL chunks.
    # Filter to palette 6-12 (the pill gradient range) so kanji ink doesn't
    # corrupt the modal at positions where letters overlap.  Fall back to
    # any-non-zero only if no gradient pixel exists at that position.
    shared_bg = [[0] * w_px for _ in range(h_px)]
    for y in range(h_px):
        for x in range(w_px):
            grad = [px[y][x] for px in all_pixels if 6 <= px[y][x] <= 12]
            if grad:
                shared_bg[y][x] = Counter(grad).most_common(1)[0][0]
                continue
            vals = [px[y][x] for px in all_pixels if px[y][x] != 0]
            if vals:
                shared_bg[y][x] = Counter(vals).most_common(1)[0][0]

    # No per-label classification needed — shared_bg handles both
    # button and overlay cases automatically (see comment above).

    # Text area: for 96t buttons, the decoration extends inside the
    # left/right sprites (lavender cap circles at x<24 and x>168, then
    # red dots roughly at x=28-50 and x=142-164).  text_x_start / text_w
    # below are the DEFAULT for non-template chunks.  Per-template text
    # zones (short vs long) override these inside render_button when the
    # bg is replaced by a template.
    if tile_count == 96:
        text_x_start = 50
        text_w = 66
    elif tile_count == 64:
        # map location names: the card window shows x 7-120 of the sprite (the
        # widest Japanese name, outline included); text plus outline stays
        # inside it (part 3 review: "Yazawa Art Academy" ran over the frame)
        text_x_start = 9
        text_w = 110
    else:
        text_x_start = 0
        text_w = w_px

    # Per-template text zones (inside the pill interior, between caps).
    # Both zones are symmetric around the pill's visual center so text
    # ends up perfectly centered after the tx = (zone_w - tw)//2 - bb[0]
    # calculation.  Short template is 117 px wide pasted at x=37 in the
    # 192 canvas (pill spans x=37..153, center=95).  Long template fills
    # the 192 canvas (pill center=95.5).
    SHORT_TEXT_ZONE = (45, 145)   # 100 px wide, center=95
    LONG_TEXT_ZONE = (24, 168)    # 144 px wide, center=96

    # font_size 14 was clipping at the tight text_w; 12 reads cleanly
    # for all "What to do" labels and still auto-shrinks for outliers.
    font_size = min(12, h_px - 4)

    # 96-tile pill buttons are either SHORT (paired-in-row, narrow) or
    # LONG (solo-in-row, wide).  The game decides per-button via the
    # OAM bytecode that builds each menu — paired buttons get the short
    # pill graphic, solo buttons get the long pill graphic.  We replace
    # the original stripe-and-dot pill with the matching custom template.
    stem = filepath.split("/")[-1].split(".")[0]
    short_template = _game_pill(orig_rom, stem, "short") if tile_count == 96 else None
    long_template = _game_pill(orig_rom, stem, "long") if tile_count == 96 else None
    blank_pills = _blank_bubble_pills(all_pixels) if own_pill else {}

    # Auto-classify each unique chunk as SHORT vs LONG by measuring its
    # ORIGINAL pill body width — short pills span ~99 px (x=46..144),
    # long pills span ~174 px (x=9..182).  This is the same measurement
    # the game makes at OAM layout time: a chunk's pill geometry is its
    # role.  No hardcoded lists, no Ghidra traces needed; validated
    # against the loc_com "What to do" 3x2 grid (6 known shorts).
    chunk_kind = {}   # tsv_idx -> "short" or "long"
    if tile_count == 96:
        from collections import Counter as _Ctr
        for seq, _ci in enumerate(label_chunk_indices):
            tsv_idx_s = chunk_to_unique[seq]
            if tsv_idx_s in chunk_kind:
                continue
            opx = all_pixels[seq]
            body = []
            for x in range(w_px):
                opaque = 0
                grad = 0
                for y in range(6, 26):
                    v = opx[y][x]
                    if v != 0:
                        opaque += 1
                        if 6 <= v <= 12:
                            grad += 1
                if opaque >= 16 and grad >= 8:
                    body.append(x)
            if body:
                pill_w = body[-1] - body[0] + 1
                chunk_kind[tsv_idx_s] = "short" if pill_w <= 130 else "long"
            else:
                chunk_kind[tsv_idx_s] = "long"  # fallback for atypical chunks

    def _short_or_long(tsv_idx):
        """Return 'short', 'long', or None based on the measured pill
        width of the original chunk."""
        if tile_count != 96:
            return None
        return chunk_kind.get(tsv_idx, "long")

    def render_button(text, orig_ancg_data, tsv_idx):
        orig_pixels = tiles_to_pixels(orig_ancg_data[8:], tile_count)
        kind = _short_or_long(tsv_idx)
        chosen = None
        if own_pill:
            chosen = blank_pills[_pill_frame(orig_pixels)]
            local_text_x_start, local_text_end = BUBBLE_TEXT_ZONE
        elif kind == "short" and short_template is not None:
            chosen = short_template
            local_text_x_start, local_text_end = SHORT_TEXT_ZONE
        elif kind == "long" and long_template is not None:
            chosen = long_template
            local_text_x_start, local_text_end = LONG_TEXT_ZONE
        else:
            local_text_x_start = text_x_start
            local_text_end = text_x_start + text_w
        local_text_w = local_text_end - local_text_x_start
        use_template = chosen is not None
        if use_template:
            pixels = [row[:] for row in chosen]
        else:
            pixels = orig_pixels

        # UNIFIED CLEAR: replace any pixel that differs from
        # shared_bg with the shared_bg value.  This handles BOTH
        # pill buttons and transparent overlays:
        # - Buttons: decoration matches shared_bg → kept.  Kanji
        #   varies → replaced with decoration.
        # - Overlays: shared_bg is 0 everywhere → kanji replaced
        #   with 0 (transparent).
        # Only modify inside the text zone for 96-tile buttons
        # (text_x_start=32) to protect decoration sprites at edges.
        # For 64-tile overlays (text_x_start=0), the full width
        # is the text zone.
        # Detect pill vs overlay by checking shared_bg at canvas center.
        # Pills have non-zero gradient at center; overlays are transparent.
        # 64-tile chunks (map location-name labels) are ALWAYS overlays:
        # different location chunks have kanji at overlapping pixels which
        # makes shared_bg pick up kanji-ink modes and falsely flag them as
        # buttons.  Force the overlay path for tile_count == 64.
        center_bg = shared_bg[h_px // 2][w_px // 2]
        clear_end = min(text_x_start + text_w, w_px)
        force_overlay = (tile_count == 64)
        if use_template:
            # Template fully replaces the bg, nothing to clear.
            pass
        elif force_overlay or (center_bg == 0 and text_x_start == 0):
            # OVERLAY (transparent bg): clear ALL non-zero to 0.
            for y in range(h_px):
                for x in range(w_px):
                    if pixels[y][x] != 0:
                        pixels[y][x] = 0
        else:
            # BUTTON (pill bg): per-pixel shared_bg in text zone.
            # For 96-tile: text zone is x=32..160 (edges untouched).
            # For 128/256-tile: text zone is full width but
            # shared_bg preserves the pill frame naturally.
            for y in range(h_px):
                for x in range(text_x_start, clear_end):
                    v = pixels[y][x]
                    if v == 0:
                        continue
                    if v != shared_bg[y][x]:
                        pixels[y][x] = shared_bg[y][x]

        # Auto-reduce font size if text overflows the available width.
        fs = font_size
        while fs > 6:
            f = ImageFont.truetype(FONT_PATH, fs)
            bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
            bb = _level(bb, f)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            extra = 0
            if tsv_idx in star_rows:    # the ★ in front takes room too
                sb = _star_font(fs).getbbox("★")
                extra = sb[2] - sb[0] + 3
            if tw + extra <= local_text_w - 4:
                break
            fs -= 1
        else:
            f = ImageFont.truetype(FONT_PATH, 6)
            bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), text, font=f)
            bb = _level(bb, f)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
        # PIL's text() draws the bbox with its left edge at tx+bb[0]
        # (and top edge at ty+bb[1]).  To center the glyph rectangle
        # we have to subtract bb[0] / bb[1] explicitly, otherwise
        # fonts with non-zero left-bearing render shifted right.
        tx = (2 if own_pill else (local_text_w - tw) // 2) - bb[0]
        ty = (h_px - th) // 2 - bb[1]
        star = None
        if tsv_idx in star_rows:        # ★ + word, centred together
            sf = _star_font(f.size)
            sb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), "★", font=sf)
            sw = sb[2] - sb[0] + 3      # the star and a gap the outlines just meet in
            tx += sw if own_pill else sw // 2   # own_pill text starts at the left edge
            sx = tx + bb[0] - sw - sb[0]
            sy = ty + (bb[1] + bb[3]) // 2 - (sb[1] + sb[3]) // 2
            star = (sf, sx, sy)
        # 64-tile location-name overlays (map.R00 chunks 14+) render at
        # the top of the card image area in-game; the OBJ sprite covers
        # the title bar but our centered y is biased high.  Drop the
        # baseline by ~5 px so the text sits where the original katakana
        # did instead of clipping against the card frame's top edge.
        if tile_count == 64:
            ty += 5

        edge_img = Image.new("L", (local_text_w, h_px), 255)
        ImageDraw.Draw(edge_img).text((tx, ty), text, fill=0, font=f,
                                      stroke_width=3, stroke_fill=0)
        outline_img = Image.new("L", (local_text_w, h_px), 255)
        ImageDraw.Draw(outline_img).text((tx, ty), text, fill=0, font=f,
                                         stroke_width=2, stroke_fill=0)
        fill_img = Image.new("L", (local_text_w, h_px), 255)
        ImageDraw.Draw(fill_img).text((tx, ty), text, fill=0, font=f)
        if star:
            sf, sx, sy = star
            for img, w in ((edge_img, 3), (outline_img, 2), (fill_img, 0)):
                ImageDraw.Draw(img).text((sx, sy), "★", fill=0, font=sf,
                                         stroke_width=w, stroke_fill=0)

        is_overlay_chunk = force_overlay or (center_bg == 0 and text_x_start == 0)
        # On the custom template the bg is clean pink, so the text uses
        # white fill (palette 15) + dark outline (palette 1) for max
        # contrast.  Chunks without the template keep the previous
        # yellow / red palette mapping.
        for y in range(h_px):
            for x in range(local_text_w):
                bx = local_text_x_start + x
                if bx >= w_px:
                    continue
                # On BUTTON chunks (pill bg): skip transparent pixels
                # to preserve the rounded pill shape.
                # On OVERLAY chunks (transparent bg): always render.
                if not is_overlay_chunk and pixels[y][bx] == 0:
                    continue
                if use_template:
                    if fill_img.getpixel((x, y)) < 128:
                        pixels[y][bx] = 15
                    elif outline_img.getpixel((x, y)) < 128:
                        pixels[y][bx] = 1
                    elif edge_img.getpixel((x, y)) < 128:
                        pixels[y][bx] = 1
                else:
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
        pixels = render_button(text, all_labels[label_idx], tsv_idx)
        tile_data = pixels_to_tiles(pixels, tile_count)
        new_ancg = all_labels[label_idx][:8] + tile_data
        new_chunks[chunk_idx] = compress_with_header(new_ancg)
        if label_idx < 5 or label_idx >= len(label_chunk_indices) - 2:
            print(f"  {filepath} [{label_idx:3d}->tsv{tsv_idx}]: {text}")
        elif label_idx == 5:
            print(f"  {filepath}  ... ({len(translations)} labels total)")

    # Rebuild file with ARM9 table update
    new_data = rebuild_r00(rom, arm9, filepath, table_addr, entries,
                           orig_data, new_chunks)
    print(f"  {filepath}: {len(orig_data):,} -> {len(new_data):,} bytes")


# ── scenario_chr.R00: L/R HUD labels + character labels ─────────────

def patch_scenario_chr(rom, arm9, orig_rom):
    """Patch scenario_chr.R00 L/R HUD labels embedded in chunk 1 (208-tile ANCG).

    Each L/R label is composed of TWO adjacent OAM sprites:
      L: tiles 32-63 (64x32 main) + tiles 64-79 (32x32 decoration)
      R: tiles 80-111 (64x32 main) + tiles 112-127 (32x32 decoration)

    Forming a 96x32 px assembled canvas. Original layout:
      L: [L badge x=0-22][シ ス テ ム kanji x=22-80][pill end x=80-96]
      R: [pill start x=0-8][手 帳 kanji x=8-72][R badge x=72-96]

    Strategy: read the original 96x32 canvas. Per-row modal of palette
    6-12 (pink-pill gradient) determines the row's bg color.  Replace
    palette-1-5 + palette-13-15 INK pixels inside the kanji text zone
    with the row-modal so the horizontal stripe gradient is preserved
    end-to-end. Render English text on top using the same ink palette.
    """
    from collections import Counter

    orig_arm9 = orig_rom.arm9
    orig_data = orig_rom.getFileByName("bmp/scenario_chr.R00")
    entries = [read_chunk_entry(orig_arm9, SCENARIO_CHR_TABLE, i)
               for i in range(SCENARIO_CHR_ENTRIES)]

    c1_o, c1_s = entries[1]
    ancg, _ = decode_lzss_blob(bytes(orig_data[c1_o : c1_o + c1_s]))
    tile_bytes = bytearray(ancg[8:])
    ancg_header = ancg[:8]

    W_T, W_PX, H_PX = 8, 96, 32  # Assembled canvas size (main + decoration)

    def read_canvas(main_start):
        """Read 96x32 canvas: main 64x32 (tiles main_start..+31) +
        decoration 32x32 (tiles main_start+32..+47)."""
        px = [[0] * W_PX for _ in range(H_PX)]
        for t in range(32):
            ti = main_start + t
            col = (t % 8) * 8
            row = (t // 8) * 8
            tile = tile_bytes[ti * 32 : (ti + 1) * 32]
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    px[row + y][col + x] = tile[bi] & 0xF
                    px[row + y][col + x + 1] = (tile[bi] >> 4) & 0xF
        for t in range(16):
            ti = main_start + 32 + t
            col = 64 + (t % 4) * 8
            row = (t // 4) * 8
            tile = tile_bytes[ti * 32 : (ti + 1) * 32]
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    px[row + y][col + x] = tile[bi] & 0xF
                    px[row + y][col + x + 1] = (tile[bi] >> 4) & 0xF
        return px

    def write_canvas(main_start, px):
        for t in range(32):
            ti = main_start + t
            col = (t % 8) * 8
            row = (t // 8) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    lo = px[row + y][col + x] & 0xF
                    hi = px[row + y][col + x + 1] & 0xF
                    tile_bytes[ti * 32 + bi] = lo | (hi << 4)
        for t in range(16):
            ti = main_start + 32 + t
            col = 64 + (t % 4) * 8
            row = (t // 4) * 8
            for y in range(8):
                for x in range(0, 8, 2):
                    bi = y * 4 + x // 2
                    lo = px[row + y][col + x] & 0xF
                    hi = px[row + y][col + x + 1] & 0xF
                    tile_bytes[ti * 32 + bi] = lo | (hi << 4)

    # L/R HUD pills — same proven renderer as the Fashion (osyare) pills
    # (96x32: 64x32 main 8x4 from main_start + 32x32 decor 4x4, badge at one
    # end).  read_canvas/write_canvas above are retained for reference but the
    # render now goes through the shared _render_lr_pill helper.
    # (main_start, text, keep_L, keep_R, font_size, ty_nudge, sample_x0, sample_x1)
    for ms, text, keep_L, keep_R, font_size, ty_nudge, sx0, sx1 in [
            (32, "System",   27, 92, 14, 2, 31, 90),
            (80, "Notebook",  4, 66, 13, 1,  4, 64)]:
        _render_lr_pill(tile_bytes, ms, text, keep_L, keep_R,
                        font_size, ty_nudge, sx0, sx1)
        print(f"  scenario_chr L/R: {text}")

    # ── Also patch 96-tile dialogue choice buttons ──
    import csv

    new_c1 = compress_with_header(ancg_header + bytes(tile_bytes))

    # Load button translations, skipping already-English labels
    translations = {}
    scn_skip_en = set()
    tsv_path = DATA_DIR / "scenario_chr_labels.tsv"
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
        if o + s > len(orig_data):
            raise RuntimeError(f"scenario_chr chunk {i}: entry runs past the file")
        if s < 4:
            continue
        try:
            dec, info = decode_lzss_blob(bytes(orig_data[o : o + s]))
            if not info.get("match"):
                raise RuntimeError(f"scenario_chr chunk {i} decodes to the wrong size")
            if dec[:4] == b"ANCG":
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
        except Exception as e:
            # a skipped chunk would shift every later TSV row (see above)
            raise RuntimeError(f"scenario_chr chunk {i} does not decode: {e}") from e
    extra = sorted(k for k in translations if k >= scn_unique_count)
    if extra:
        raise RuntimeError(f"scenario_chr_labels.tsv: rows {extra} have no label "
                           f"({scn_unique_count} distinct labels)")
    scn_dupes = len(label_chunks) - scn_unique_count
    if scn_dupes > 0:
        print(f"  scenario_chr buttons: {len(label_chunks)} chunks, {scn_unique_count} unique, {scn_dupes} duplicates")

    new_label_compressed = {}
    if all_labels and translations:
        # Use the same SHORT/LONG pill auto-classification and template
        # rendering as patch_r00_with_table.  Scenario_chr dialogue
        # choice buttons are 96-tile pill labels and all measure as
        # LONG (174 px pill body) in the source data, but we run the
        # classifier per-chunk anyway in case any short variants exist.
        from collections import Counter as _Ctr2
        all_pixels = [st0_tiles_to_pixels(lb[8:]) for lb in all_labels]

        short_template = _game_pill(orig_rom, "scenario_chr", "short")
        long_template = _game_pill(orig_rom, "scenario_chr", "long")
        SHORT_ZONE = (45, 145)
        LONG_ZONE = (24, 168)

        scn_chunk_kind = {}
        for seq, _ci in enumerate(label_chunks):
            tsv_idx_s = scn_chunk_to_unique[seq]
            if tsv_idx_s in scn_chunk_kind:
                continue
            opx = all_pixels[seq]
            body = []
            for x in range(192):
                opaque = 0
                grad = 0
                for y in range(6, 26):
                    v = opx[y][x]
                    if v != 0:
                        opaque += 1
                        if 6 <= v <= 12:
                            grad += 1
                if opaque >= 16 and grad >= 8:
                    body.append(x)
            if body:
                w_pill = body[-1] - body[0] + 1
                scn_chunk_kind[tsv_idx_s] = "short" if w_pill <= 130 else "long"
            else:
                scn_chunk_kind[tsv_idx_s] = "long"

        btn_font_size = 12

        for label_idx, chunk_idx in enumerate(label_chunks):
            tsv_idx = scn_chunk_to_unique[label_idx]
            text = translations.get(tsv_idx, None)
            if text is None:
                continue
            kind = scn_chunk_kind.get(tsv_idx, "long")
            if kind == "short" and short_template is not None:
                pixels = [row[:] for row in short_template]
                zone_l, zone_r = SHORT_ZONE
            elif long_template is not None:
                pixels = [row[:] for row in long_template]
                zone_l, zone_r = LONG_ZONE
            else:
                pixels = st0_tiles_to_pixels(all_labels[label_idx][8:])
                zone_l, zone_r = (32, 160)
            zone_w = zone_r - zone_l

            fs = btn_font_size
            while fs > 6:
                f = ImageFont.truetype(FONT_PATH, fs)
                bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
                    (0, 0), text, font=f)
                bb = _level(bb, f)
                tw, th = bb[2] - bb[0], bb[3] - bb[1]
                if tw <= zone_w - 4:
                    break
                fs -= 1
            else:
                f = ImageFont.truetype(FONT_PATH, 6)
                bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox(
                    (0, 0), text, font=f)
                bb = _level(bb, f)
                tw, th = bb[2] - bb[0], bb[3] - bb[1]

            tx = (zone_w - tw) // 2 - bb[0]
            ty = (32 - th) // 2 - bb[1]

            fill_img = Image.new("L", (zone_w, 32), 255)
            ImageDraw.Draw(fill_img).text((tx, ty), text, fill=0, font=f)
            outline_img = Image.new("L", (zone_w, 32), 255)
            ImageDraw.Draw(outline_img).text((tx, ty), text, fill=0,
                                             font=f, stroke_width=2,
                                             stroke_fill=0)
            edge_img = Image.new("L", (zone_w, 32), 255)
            ImageDraw.Draw(edge_img).text((tx, ty), text, fill=0,
                                          font=f, stroke_width=3,
                                          stroke_fill=0)

            for y in range(32):
                for x in range(zone_w):
                    bx = zone_l + x
                    if bx >= 192:
                        continue
                    if pixels[y][bx] == 0:
                        continue
                    if fill_img.getpixel((x, y)) < 128:
                        pixels[y][bx] = 15
                    elif outline_img.getpixel((x, y)) < 128:
                        pixels[y][bx] = 1
                    elif edge_img.getpixel((x, y)) < 128:
                        pixels[y][bx] = 1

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
    new_data = rebuild_r00(rom, arm9, "bmp/scenario_chr.R00",
                           SCENARIO_CHR_TABLE, entries, orig_data,
                           {**new_label_compressed, 1: new_c1})
    print(f"  scenario_chr.R00: {len(orig_data):,} -> {len(new_data):,} bytes")


# ── Idempotency: start every patched file from the original ROM ─────

# Every R00 file step 7 rewrites -> its ARM9 chunk table (address, entries).
R00_CHUNK_TABLES = {
    "bmp/title.R00":        (TITLE_TABLE, 4),
    "bmp/st0.R00":          (ST0_TABLE, 26),
    "bmp/st1.R00":          (ST1_TABLE, 3),
    "bmp/st2.R00":          (ST2_TABLE, 5),
    "bmp/st3.R00":          (ST3_TABLE, ST3_ENTRIES),
    "bmp/schedule.R00":     (SCHEDULE_TABLE, 6),
    "bmp/market.R00":       (MARKET_TABLE, 6),
    "bmp/mg_sel.R00":       (MG_SEL_TABLE, 3),
    "bmp/item_list.R00":    (ITEM_LIST_TABLE, 230),
    "bmp/osyare.R00":       (OSYARE_TABLE, OSYARE_ENTRIES),
    "bmp/scenario_chr.R00": (SCENARIO_CHR_TABLE, SCENARIO_CHR_ENTRIES),
    "bmp/loc_com.R00":      (LOC_COM_TABLE, 111),
    "bmp/shop.R00":         (0x020810DC, 231),
    "bmp/job.R00":          (0x02081E40, 123),
    "bmp/note.R00":         (0x0207E99C, 25),
    "bmp/note_chr.R00":     (0x0207EAC8, 12),
    "bmp/sound.R00":        (SOUND_TABLE, 32),
    "bmp/map.R00":          (MAP_TABLE, 48),
    "bmp/mg0.R00":          (MG0_TABLE, 19),
    "bmp/mg1.R00":          (MG1_TABLE, 606),
    "bmp/mg3.R00":          (MG3_TABLE, 251),
    "bmp/mg4.R00":          (0x020EB244, 110),
    "bmp/endsel.R00":       (0x020EBB9C, 69),
    "bmp/mg_rslt.R00":      (0x020EAB50, 37),
    "bmp/option.R00":       (OPTION_TABLE, OPTION_R00_N_ENTRIES),
    "bmp/album.R00":        (ALBUM_TABLE, 63),
    "bmp/sn_bg.R00":        (SNBG_TABLE, 126),
    "bmp/item.R00":         (0x0207A358, 673),
    "bmp/Flash_data.R00":   (0x020EB618, 99),
}

# main() op name (the --skip key) -> the R00 files that op rewrites.
PATCH_OP_FILES = {
    "title": ["bmp/title.R00"],
    "st1": ["bmp/st1.R00"],
    "st2": ["bmp/st2.R00"],
    "st2_tabs": ["bmp/st2.R00"],
    "st2_prompts": ["bmp/st2.R00"],
    "mg3_banners": ["bmp/mg3.R00"],
    "mg3_words": ["bmp/mg3.R00"],
    "mg1_text": ["bmp/mg1.R00"],
    "st3_sysmenu": ["bmp/st3.R00"],
    "schedule": ["bmp/schedule.R00"],
    "market": ["bmp/market.R00"],
    "mg_sel": ["bmp/mg_sel.R00"],
    "item_list": [],                  # no-op; shared_back owns item_list.R00
    "st0": ["bmp/st0.R00"],
    "osyare": ["bmp/osyare.R00"],
    "scenario_chr": ["bmp/scenario_chr.R00"],
    "loc_com": ["bmp/loc_com.R00"],
    "shop": ["bmp/shop.R00"],
    "job": ["bmp/job.R00"],
    "job_cards": ["bmp/job.R00"],
    "note": ["bmp/note.R00"],
    "sound": ["bmp/sound.R00"],
    "map": ["bmp/map.R00"],
    "mg0_64": ["bmp/mg0.R00"],
    "mg0_128": ["bmp/mg0.R00"],
    "mg0_sevens": ["bmp/mg0.R00"],
    "mg1": ["bmp/mg1.R00"],
    "mg1_48": ["bmp/mg1.R00"],
    "mg4_256": ["bmp/mg4.R00"],
    "endsel_256": ["bmp/endsel.R00"],
    "endsel_128": ["bmp/endsel.R00"],
    "mg_rslt_96": ["bmp/mg_rslt.R00"],
    "mg_rslt_128": ["bmp/mg_rslt.R00"],
    "mg_rslt_buttons": ["bmp/mg_rslt.R00"],
    "shared_back": [c[0] for c in SHARED_BACK_CHUNKS],
    "notechr_page": ["bmp/note_chr.R00"],
    "notechr_bios": ["bmp/note_chr.R00"],
    "mg_guides": ["bmp/sn_bg.R00"],
    "album_bubble": ["bmp/sn_bg.R00"],
    "leftover_labels": ["bmp/item.R00", "bmp/loc_com.R00", "bmp/shop.R00", "bmp/map.R00",
                        "bmp/mg_rslt.R00", "bmp/mg1.R00", "bmp/sn_bg.R00", "bmp/item_list.R00",
                        "bmp/Flash_data.R00", "bmp/endsel.R00"],
    "profile_labels": ["bmp/st3.R00"],
    "title_tagline": ["bmp/title.R00"],
    "sevens_rank": ["bmp/mg0.R00"],
    "shared_ok": [c[0] for c in SHARED_OK_CHUNKS],
    "scene_a_buttons": [c[0] for c in SCENE_A_BUTTONS],
    "schedule_tall": ["bmp/job.R00"],
    "shift_screen": ["bmp/job.R00"],
    "skill_ratings": ["bmp/st3.R00"],
    "meter_label": ["bmp/mg4.R00"],
    "makeup_headings": ["bmp/osyare.R00"],
    "map_ui_buttons": ["bmp/map.R00"],
    "yesno_dialog": ["bmp/st3.R00"],
    "char_confirm": ["bmp/st3.R00"],
    "option_buttons": ["bmp/option.R00"],
    "album": ["bmp/album.R00"],
    "title_back": ["bmp/title.R00"],
    "sound_back": ["bmp/sound.R00"],
    "date_hud": [c[0] for c in DATE_HUD_CHUNKS],
    "schedule_labels": ["bmp/schedule.R00"],
    "money_box": [c[0] for c in MONEY_BOX_CHUNKS],
}


def reset_r00_from_orig(rom, arm9, orig_rom, fname):
    """Restore an R00 file and its ARM9 chunk-table entries from the
    original ROM (the tables sit below the step-6 ARM9 insertion point, so
    their addresses are the same in both)."""
    table_addr, n = R00_CHUNK_TABLES[fname]
    off = table_addr - BASE
    rom.setFileByName(fname, bytes(orig_rom.getFileByName(fname)))
    arm9[off:off + n * 8] = orig_rom.arm9[off:off + n * 8]


# ── Main ────────────────────────────────────────────────────────────

# ── job.R00 ch6-63: job ad cards (top screen of Jobs > Find Work) ──────
# One 208x152 8bpp section-blob per job: u32 count (3) and the word offsets of
# the tile and map sections; a 128-colour palette; tiles; a 26x19 tile map.
# Text comes from job_card_labels.tsv. The hours, the phone number, the divider
# and shop names already in Latin letters stay as original art (empty `place`).
# Every background is a flat colour, so each text band is filled and redrawn in
# the card's own palette; the palette itself is not touched.
JOB_TABLE = 0x02081E40
JOB_ENTRIES = 123
JOB_CARD_MAX_TILES = 391        # the largest original card
JOB_ORANGE, JOB_HEAD, JOB_BAR = (238, 98, 0), (246, 139, 32), (238, 156, 74)


def render_job_card(dec, row):
    """Draw the English text of one job_card_labels.tsv row onto a card."""
    pal, w, h, cv = decode_blob(dec)
    img = Image.new("RGB", (w, h))
    img.putdata([pal[i] for line in cv for i in line])
    d = ImageDraw.Draw(img)
    touched = []

    def wipe(x0, y0, x1, y1, color):                # inclusive
        d.rectangle((x0, y0, x1, y1), fill=color)
        touched.append((x0, y0, x1, y1))

    def fit(text, fonts, max_w, stroke=0):
        for name, size in fonts:
            f = ImageFont.truetype(find_font(name), size)
            if f.getlength(text) + 2 * stroke <= max_w:
                return f
        raise RuntimeError(f"job card {row['chunk']}: {text!r} is wider than {max_w} px")

    bold = [("arialbd.ttf", n) for n in (15, 14, 13, 12)]
    for y in range(2, 23):                          # up to the dark corner's diagonal edge
        wipe(max(3, 24 - y), y, 201, y, JOB_HEAD)
    d.text((23, 18), row["title"], font=fit(row["title"], bold, 178, 2), anchor="ls",
           fill=(255, 255, 255), stroke_width=2, stroke_fill=JOB_ORANGE)

    wipe(17, 27, 200, 37, JOB_BAR)
    d.text((18, 36), f"From {row['wage']} yen/hour", anchor="ls", fill=(0, 0, 0),
           font=ImageFont.truetype(find_font("arial.ttf"), 11))

    wipe(5, 41, 201, 84, (255, 255, 255))
    lines = row["blurb"].split("␤")
    assert len(lines) <= 3, row
    size = min(fit(t, [("arialbd.ttf", n) for n in (12, 11)], 194).size for t in lines)
    f = ImageFont.truetype(find_font("arialbd.ttf"), size)
    top = 63 - 14 * len(lines) // 2
    for i, t in enumerate(lines):
        d.text((104, top + 14 * i + 11), t, font=f, anchor="ms", fill=JOB_ORANGE)

    wipe(5, 105, 204, 116, (255, 255, 255))
    days = "Every day" if row["days"] == "every" else f"{row['days']} days/week"
    hrs = "hour" if row["hours"] in ("1", "1+") else "hours"
    d.text((9, 115), f"* {days}, {row['hours']} {hrs}/day", anchor="ls", fill=(0, 0, 0),
           font=ImageFont.truetype(find_font("arial.ttf"), 11))

    if row["place"]:
        wipe(9, 122, 204, 136, (255, 255, 255))
        d.text((11, 134), row["place"], anchor="ls", fill=(0, 0, 0),
               font=fit(row["place"], bold[1:], 190))

    # contact name: right of the phone number, after the widest blank gap there
    ink = [any(min(pal[cv[y][x]]) < 200 for y in range(138, 149)) for x in range(w)]
    gaps, run = [], 0
    for x in range(122, 162):
        run = 0 if ink[x] else run + 1
        gaps.append((run, x))
    x0 = max(gaps, key=lambda g: g[0])[1]
    wipe(x0, 138, 204, 149, (255, 255, 255))
    name = f"({row['contact']})"
    d.text((204, 147), name, anchor="rs", fill=(0, 0, 0),
           font=fit(name, [("arial.ttf", 11), ("arial.ttf", 10), ("arialnb.ttf", 10),
                           ("arialnb.ttf", 9)], 204 - x0))

    # back to the card's palette (index 0 is transparent: never use it for ink)
    cache, px = {}, img.load()
    for x0, y0, x1, y1 in touched:
        for y in range(y0 - 2, y1 + 3):
            for x in range(max(0, x0 - 2), min(w, x1 + 3)):
                c = px[x, y]
                if c == pal[cv[y][x]]:
                    continue
                if c not in cache:
                    cache[c] = min(range(1, len(pal)), key=lambda i: sum(
                        (a - b) ** 2 for a, b in zip(pal[i], c)))
                cv[y][x] = cache[c]
    return encode_blob(dec, cv, JOB_CARD_MAX_TILES)


def patch_job_cards(rom, arm9, orig_rom):
    import csv
    fname = "bmp/job.R00"
    cur = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, JOB_TABLE, i) for i in range(JOB_ENTRIES)]
    orig = orig_rom.getFileByName(fname)
    replace = {}
    with open(DATA_DIR / "job_card_labels.tsv", encoding="utf-8") as fh:
        for row in csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE):
            ci = int(row["chunk"])
            o, s = read_chunk_entry(orig_rom.arm9, JOB_TABLE, ci)
            dec, _ = decode_lzss_blob(bytes(orig[o:o + s]))
            replace[ci] = compress_with_header(render_job_card(dec, row))
    new = rebuild_r00(rom, arm9, fname, JOB_TABLE, entries, cur, replace)
    print(f"  {len(replace)} job cards: {len(cur):,} -> {len(new):,} bytes")


def patch_shift_screen(rom, arm9, orig_rom):
    """Labels, units and weekdays of the work shift screen (see shift_screen.py)."""
    import shift_screen
    fname = "bmp/job.R00"
    cur = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, JOB_TABLE, i) for i in range(JOB_ENTRIES)]
    replace = {}
    for ci, draw in ((0, shift_screen.draw_labels), (5, shift_screen.draw_weekdays)):
        o, s = entries[ci]
        dec, _ = decode_lzss_blob(cur[o:o + s])
        new = draw(dec)
        assert len(new) == len(dec)
        replace[ci] = compress_with_header(new)
    new = rebuild_r00(rom, arm9, fname, JOB_TABLE, entries, cur, replace)
    print(f"  shift screen: {len(cur):,} -> {len(new):,} bytes")


def patch_makeup_headings(rom, arm9, orig_rom):
    """Lipstick / Blush / Eye Shadow / Mascara on the Makeup panel (makeup_headings.py)."""
    from makeup_headings import draw_headings
    fname, table, ci = "bmp/osyare.R00", 0x020E6094, 3
    cur = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, table, i) for i in range(1396)]
    o, s = entries[ci]
    dec, _ = decode_lzss_blob(cur[o:o + s])
    new = draw_headings(dec)
    assert len(new) == len(dec)
    new = rebuild_r00(rom, arm9, fname, table, entries, cur, {ci: compress_with_header(new)})
    print(f"  makeup headings: {len(cur):,} -> {len(new):,} bytes")


def patch_meter_label(rom, arm9, orig_rom):
    """The completion meter's label in Hair & Makeup (see meter_label.py)."""
    from meter_label import draw_label
    fname, table, ci = "bmp/mg4.R00", 0x020EB244, 2
    cur = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, table, i) for i in range(110)]
    o, s = entries[ci]
    dec, _ = decode_lzss_blob(cur[o:o + s])
    new = bytearray(draw_label(dec))
    assert len(new) == len(dec)
    # the same chunk holds the Cooking / Photo Shoot / Ticket Check スタート!
    # sprite, identical to mg3's (part 3 review: it was never translated)
    tiles = new[8:]
    draw_start_banner(tiles, START_PARTS)
    new[8:] = tiles
    new = rebuild_r00(rom, arm9, fname, table, entries, cur, {ci: compress_with_header(bytes(new))})
    print(f"  meter label + START!: {len(cur):,} -> {len(new):,} bytes")


def patch_skill_ratings(rom, arm9, orig_rom):
    """The ten skill ratings on the status screen (see skill_ratings.py)."""
    from skill_ratings import draw_ratings
    fname, ci = "bmp/st3.R00", 2
    cur = bytes(rom.getFileByName(fname))
    entries = [read_chunk_entry(arm9, ST3_TABLE, i) for i in range(ST3_ENTRIES)]
    o, s = entries[ci]
    dec, _ = decode_lzss_blob(cur[o:o + s])
    new = draw_ratings(dec)
    assert len(new) == len(dec)
    new = rebuild_r00(rom, arm9, fname, ST3_TABLE, entries, cur, {ci: compress_with_header(new)})
    print(f"  skill ratings: {len(cur):,} -> {len(new):,} bytes")


# Fixed-width labels inside ARM9 messages (same byte count, so they are edited
# in place). Every one of these messages is also in the text remap, which is
# what the player normally sees. Pinned by address: searching ARM9 for the JP
# bytes also hit 37 shop order prompts.
ARM9_LABELS = [
    (b"\x94\x40\x96\x89", b"Wage", (0x02083ACF, 0x020BF568, 0x020BF598)),            # 時給
    (b"\x95\x48\x94\x60\x58\x97\x47", b"Min Day", (0x020833D3,)),                    # 最低日数
    (b"\x95\x48\x94\x60\x40\x53", b"MinHrs", (0x020835CE,)),                         # 最低時間
    (b"\x95\x81\x96\x8b\x8a", b"Money", (0x020B6D69, 0x020BF957, 0x020BFA16, 0x020BFB9D)),  # 所持金
]


def patch_arm9_labels(arm9: bytearray, orig_arm9: bytes) -> int:
    """Write ARM9_LABELS, checking the original bytes; returns how many."""
    n = 0
    for jp, en, addrs in ARM9_LABELS:
        assert len(jp) == len(en), en
        for addr in addrs:
            off = addr - BASE
            if bytes(orig_arm9[off:off + len(jp)]) != jp:
                raise RuntimeError(f"0x{addr:08x} does not hold the JP label for {en!r}")
            if bytes(arm9[off:off + len(jp)]) not in (jp, en):
                raise RuntimeError(f"0x{addr:08x} was changed by something else")
            arm9[off:off + len(jp)] = en
            n += 1
    return n


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser()
    # --rom-in reads the text-engine ROM from README step 6; --rom-out
    # overwrites it in place, so the finished patch is simply
    # roms/YNAJA4_00_patched.nds with no version suffix.  Re-running on that
    # output is a no-op: every file a run patches is first reset to the
    # original ROM's copy (see the reset below).
    parser.add_argument("--rom-in", default=str(ROOT / "roms/YNAJA4_00_patched.nds"))
    parser.add_argument("--rom-out", default=str(ROOT / "roms/YNAJA4_00_patched.nds"))
    parser.add_argument("--skip", nargs="*", default=[],
                        help="Skip specific patches: st1 st0 osyare loc_com")
    args = parser.parse_args()
    skip = set(args.skip)

    # Phase 4B reverts (user decision 2026-06-07): leave these as original JP.
    # mg1_48 = Sevens round headers (第N回 emblem; OLD-shared left junk residue).
    # mg0_128 = ranking emblems (1位-4位; restore the stylized original art).
    # (endsel_256 narration is now TRANSLATED via patch_endsel_narration — the
    #  full-text-region maroon flat-fill removes the index-sharing text cleanly.)
    # Forcing these into skip makes their `if "<name>" not in skip` guards no-op,
    # so the chunks stay byte-identical to the original ROM. See r00_audit_ledger.
    skip |= {"mg1_48", "mg0_128"}

    # Find out now, not after the whole run, that the output is locked
    # (typically BizHawk holding the ROM open).
    if not is_writable(args.rom_out):
        print(f"ERROR: cannot write {args.rom_out!r}: close it in BizHawk first, "
              f"or pass --rom-out another_file.nds")
        return 1

    rom = ndspy.rom.NintendoDSRom.fromFile(args.rom_in)
    arm9 = bytearray(rom.arm9)
    orig_rom = ndspy.rom.NintendoDSRom.fromFile(str(ROOT / "roms/YNAJA4_00.nds"))

    # Every R00 file an enabled op rewrites starts from the original ROM's
    # copy + chunk table, so compose-on-current patchers (mg3_banners, the
    # shared Back/OK passes, notechr/snbg/option/album, ...) never stack on a
    # previous run's output and running step 7 on its own output is
    # byte-identical.  Files whose ops are all skipped pass through from
    # --rom-in untouched.
    fresh = sorted({f for op, files in PATCH_OP_FILES.items()
                    if op not in skip for f in files})
    input_files = list(rom.files)
    for fname in fresh:
        reset_r00_from_orig(rom, arm9, orig_rom, fname)

    if "title" not in skip:
        print("Patching title.R00 (title screen menu)...")
        patch_title(rom, arm9, orig_rom)

    if "st1" not in skip:
        print("\nPatching st1.R00 (character creation)...")
        patch_st1(rom, arm9, orig_rom)

    if "st2" not in skip:
        print("\nPatching st2.R00 (name input labels)...")
        patch_st2(rom, arm9, orig_rom)

    if "st2_tabs" not in skip:
        print("\nPatching st2.R00 (keyboard mode tabs, chunk 0)...")
        patch_st2_tabs(rom, arm9, orig_rom)

    if "st2_prompts" not in skip:
        print("\nPatching st2.R00 (name-entry prompts, chunk 3)...")
        patch_st2_prompts(rom, arm9, orig_rom)

    if "mg3_banners" not in skip:
        print("\nPatching mg3.R00 (START! + instruction banners)...")
        patch_mg3_banners(rom, arm9, orig_rom)

    if "mg3_words" not in skip:
        print("\nPatching mg3.R00 (proofreading word cards)...")
        patch_word_cards(rom, arm9, orig_rom)

    if "mg1_text" not in skip:
        print("\nPatching mg1.R00 (interview minigame text)...")
        patch_mg1_text(rom, arm9, orig_rom)

    if "st3_sysmenu" not in skip:
        print("\nPatching st3.R00 (system menu buttons)...")
        patch_st3_sysmenu(rom, arm9, orig_rom)

    if "schedule" not in skip:
        print("\nPatching schedule.R00 (calendar buttons)...")
        patch_schedule(rom, arm9, orig_rom)

    if "schedule_labels" not in skip:
        print("\nPatching schedule.R00 (tab, Today, header, weekday row)...")
        patch_schedule_labels(rom, arm9, orig_rom)

    if "market" not in skip:
        print("\nPatching market.R00 (flea market buttons)...")
        patch_market(rom, arm9, orig_rom)

    if "mg_sel" not in skip:
        print("\nPatching mg_sel.R00 (extras sub-menu buttons)...")
        patch_mg_sel(rom, arm9, orig_rom)

    # The 3 shared-Back-button patches (album / title block 7 / sound)
    # are deferred to the END of main() so they aren't clobbered by
    # patch_r00_with_table for sound which rewrites the whole sound.R00
    # from orig_rom.  See "Shared OBJ Back button" block below.

    if "item_list" not in skip:
        print("\nPatching item_list.R00 (item list Back button)...")
        patch_item_list(rom, arm9, orig_rom)

    if "st0" not in skip:
        print("\nPatching st0.R00 (quiz answers)...")
        patch_st0(rom, arm9, orig_rom)

    if "osyare" not in skip:
        # patch_fashion_lr_clear disabled — chunk 0 text tiles are NOT
        # the Fashion L/R katakana. The katakana is runtime-font-rendered
        # into BG VRAM at tile positions 186+ AFTER chunk 0 loads.
        # Clearing chunk 0 text tiles only damages room background.
        # R4 fix requires ARM9 font-engine modification (see R4_INVESTIGATION.md).
        # patch_fashion_lr_clear(rom, arm9, orig_rom)
        print("\nPatching osyare.R00 (fashion menu)...")
        patch_osyare(rom, arm9, orig_rom)
        # Fashion bottom-screen L/R pills (sub-OBJ, chunk-4 tiles 528/576).
        # Runs after patch_osyare so the button edits in chunk 4 are preserved.
        patch_osyare_fashion_lr(rom, arm9, orig_rom)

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
        # ★ on the six career jobs (Musician, Hair & Makeup, Pro Stylist,
        # Music Writer, Photographer, Stage Design), as in the Japanese
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/job.R00",
                             0x02081E40, 123, "job_labels.tsv",
                             tile_count=96, label_start=0,
                             star_rows=frozenset({10, 12, 14, 17, 19, 23}))

    if "job_cards" not in skip:
        print("\nPatching job.R00 (job ad cards)...")
        patch_job_cards(rom, arm9, orig_rom)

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
                             tile_count=64, label_start=14)

    if "mg0_64" not in skip:
        print("\nPatching mg0.R00 (announcement graphics 5/7/9, flashy restyle)...")
        patch_mg0_announce(rom, arm9, orig_rom)

    if "mg0_128" not in skip:
        print("\nPatching mg0.R00 (minigame rankings, 128t)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/mg0.R00",
                             0x02064DA4, 19, "mg0_128_labels.tsv",
                             tile_count=128, label_start=0,
                             use_patched="mg0_64" not in skip)

    if "mg0_sevens" not in skip:
        print("\nPatching mg0.R00 (Sevens Pass/OK buttons, chunk 3)...")
        patch_mg0_sevens_buttons(rom, arm9, orig_rom)

    if "mg1" not in skip:
        print("\nPatching mg1.R00 (card game labels, 96t)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/mg1.R00",
                             0x020E0434, 606, "mg1_labels.tsv",
                             tile_count=96, label_start=0,
                             use_patched="mg1_text" not in skip, own_pill=True)

    if "mg1_48" not in skip:
        print("\nPatching mg1.R00 (round headers, 48t)...")
        patch_r00_with_table(rom, arm9, orig_rom, "bmp/mg1.R00",
                             0x020E0434, 606, "mg1_48_labels.tsv",
                             tile_count=48, label_start=0,
                             use_patched="mg1" not in skip)

    if "mg4_256" not in skip:
        print("\nPatching mg4.R00 (topic/instruction banners, 256t)...")
        patch_mg4_banners(rom, arm9, orig_rom)

    if "endsel_256" not in skip:
        print("\nPatching endsel.R00 (narration banners, 256t)...")
        patch_endsel_narration(rom, arm9, orig_rom)

    if "endsel_128" not in skip:
        print("\nPatching endsel.R00 (ending-choice cards, 128t = 8x16)...")
        patch_endsel_cards(rom, arm9, orig_rom)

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

    if "mg_rslt_buttons" not in skip:
        print("\nFixing mg_rslt.R00 Continue/Quit buttons (custom render)...")
        patch_mg_rslt_buttons(rom, arm9, orig_rom)

    # Shared 戻る Back button runs LAST so it isn't overwritten by other
    # patches that touch the same R00 files (e.g. patch_r00_with_table
    # reads from orig_rom and rewrites the whole file).
    if "shared_back" not in skip:
        print("\nPatching shared 戻る Back button across multiple R00s...")
        patch_shared_back_button(rom, arm9, orig_rom)

    if "notechr_page" not in skip:
        print("\nPatching note_chr.R00 (PAGE label)...")
        patch_notechr_page(rom, arm9, orig_rom)

    if "notechr_bios" not in skip:
        print("\nPatching note_chr.R00 (character bio pages)...")
        patch_notechr_bios(rom, arm9, orig_rom)

    if "mg_guides" not in skip:
        print("\nPatching sn_bg.R00 (minigame rules pages and title cards)...")
        patch_mg_guides(rom, arm9, orig_rom)

    if "album_bubble" not in skip:
        print("\nPatching sn_bg.R00 (Album speech bubble)...")
        patch_album_bubble(rom, arm9, orig_rom)

    if "profile_labels" not in skip:
        print("\nPatching st3.R00 (profile page labels)...")
        patch_profile_labels(rom, arm9, orig_rom)

    if "title_tagline" not in skip:
        print("\nPatching title.R00 (tagline under the logo)...")
        patch_title_tagline(rom, arm9, orig_rom)

    if "sevens_rank" not in skip:
        print("\nPatching mg0.R00 (Sevens placement emblem)...")
        patch_sevens_rank(rom, arm9, orig_rom)

    if "shared_ok" not in skip:
        print("\nPatching shared 決定 OK button across multiple R00s...")
        patch_shared_ok_button(rom, arm9, orig_rom)

    if "scene_a_buttons" not in skip:
        print("\nPatching scene-specific A buttons (Apply, Buy)...")
        patch_scene_a_buttons(rom, arm9, orig_rom)

    if "schedule_tall" not in skip:
        print("\nPatching schedule tall buttons (Back/Quit/OK)...")
        patch_schedule_tall_buttons(rom, arm9, orig_rom)

    if "makeup_headings" not in skip:
        print("\nPatching osyare.R00 (makeup panel headings)...")
        patch_makeup_headings(rom, arm9, orig_rom)

    if "meter_label" not in skip:
        print("\nPatching mg4.R00 (completion meter label, START!)...")
        patch_meter_label(rom, arm9, orig_rom)

    if "skill_ratings" not in skip:
        print("\nPatching st3.R00 (skill ratings)...")
        patch_skill_ratings(rom, arm9, orig_rom)

    if "shift_screen" not in skip:
        print("\nPatching job.R00 (work shift screen)...")
        patch_shift_screen(rom, arm9, orig_rom)

    # DISABLED: patch_map_L_overlay was patching chunk 29 of map.R00 as
    # the L button label, but chunk 29 is actually the ファミレス
    # (Family Diner) location-name overlay.  Patching it to "System"
    # clobbered the location name — root cause of S3 "System" bug.
    # The L button label on the bottom screen comes from chunk 5 (SUB
    # OBJ), not chunk 29 (MAIN OBJ location name display).
    # if "map_L_overlay" not in skip:
    #     print("\nPatching map.R00[29] L 'システム' overlay -> 'System'...")
    #     patch_map_L_overlay(rom, arm9, orig_rom)

    if "map_ui_buttons" not in skip:
        print("\nPatching map.R00[5] Back + Move buttons...")
        patch_map_ui_buttons(rom, arm9, orig_rom)

    if "yesno_dialog" not in skip:
        print("\nPatching st3.R00[59] yes/no save-overwrite dialog...")
        patch_yesno_dialog(rom, arm9, orig_rom)

    if "char_confirm" not in skip:
        print("\nPatching st3.R00[4] character-confirm buttons...")
        patch_char_confirm_buttons(rom, arm9, orig_rom)

    if "option_buttons" not in skip:
        print("\nPatching option.R00[1] やめる/セーブ buttons...")
        patch_option_buttons(rom, arm9, orig_rom)

    # ── Shared OBJ Back button (album / title block 7 / sound) ──────
    # Same [B] 戻る → "Back" sprite design appears in 3 R00 chunks.
    # BizHawk OAM trace on slot 2 (album) confirmed the sprite is
    # 13w×4h, starting at chunk-tile 314 / 696 / 0 respectively.
    # MUST run LAST — patch_r00_with_table for sound rewrites the
    # whole sound.R00 from orig_rom and would clobber an earlier patch.
    if "album" not in skip:
        print("\nPatching album.R00 chunk 0 Back button (tile 314)...")
        patch_album(rom, arm9, orig_rom)

    if "title_back" not in skip:
        print("\nPatching title.R00 chunk 2 Back button (tile 704, S1 layout)...")
        patch_title_back_button(rom, arm9, orig_rom)

    if "sound_back" not in skip:
        print("\nPatching sound.R00 chunk 4 Back button (tile 0)...")
        patch_sound_back_button(rom, arm9, orig_rom)

    # ── ARM9 runtime-font label replacements ────────────────────────
    # The game draws some labels using a runtime font system where JP
    # strings are stored in the ARM9 binary using the game's custom
    # 2-byte encoding (docs/user_encoding.tsv).  ASCII chars are 1 byte
    # (0x20-0x7E).  When JP byte count == EN byte count, direct
    # replacement works.  Found via Ghidra byte-pattern search 2026-05-24.
    # Date/time box labels: after every R00 op that rewrites these files.
    if "date_hud" not in skip:
        print("\nPatching date/time box frame (line 1 drawn by Hook 8)...")
        patch_date_hud(rom, arm9, orig_rom)
        patch_date_box_data(rom, arm9, orig_rom)

    if "money_box" not in skip:
        print("\nPatching the money box label (Money / yen)...")
        patch_money_box(rom, arm9, orig_rom)

    if "leftover_labels" not in skip:
        print("\nPatching the labels no table reaches (item cards, pills, Album pages)...")
        patch_leftover_labels(rom, arm9, orig_rom)

    if "arm9_labels" not in skip:
        n_replaced = patch_arm9_labels(arm9, orig_rom.arm9)
        print(f"\nARM9 label replacements: {n_replaced} pinned addresses patched")

    # Guard the reset above: a file patched without being reset would compose
    # on --rom-in again and break idempotency.
    unreset = sorted(rom.filenames.filenameOf(i)
                     for i, (a, b) in enumerate(zip(input_files, rom.files))
                     if a is not b and a != b
                     and rom.filenames.filenameOf(i) not in fresh)
    if unreset:
        raise RuntimeError(f"patched without a from-orig reset: {unreset}; "
                           "add the op to PATCH_OP_FILES")

    if DISCARDED:
        raise RuntimeError(f"a later step undid the art of an earlier one: {DISCARDED}; "
                           "it must rebuild from the current file, not the original")

    rom.arm9 = bytes(arm9)
    rb = rom.save()
    write_rom_atomic(args.rom_out, rb)
    print(f"\nROM: {len(rb):,} bytes -> {args.rom_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
