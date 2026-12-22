"""Build translation_data/ynaj_glyph_atlas.png from paired VRAM+MRAM samples.

For each sample_NN, aligns the script glyph token sequence with the
dialog tile layout in VRAM to map code -> 16x16 (full-width) or
8x16 (half-width) pixel bitmaps.

Dialog tile layout (visual col x output row):
  Name area  : rows 14+15, tile bases top=1 bot=30
  Text line 1: rows 16+17, tile bases top=59 bot=88
  Text line 2: rows 18+19, tile bases top=117 bot=146

Full-width (2-byte 0x90xx..0x9Fxx): 2 visual cols -> 4 tiles -> 16x16 px
Half-width (1-byte 0x10..0x8F)     : 1 visual col -> 2 tiles ->  8x16 px

Outputs:
  translation_data/ynaj_glyph_atlas.png  -- grayscale sprite sheet, 32 cells/row,
                                       each cell 16x16 px, ordered by idx_1bpp_2560
  translation_data/ynaj_glyph_atlas.json -- {code: idx, ...} mapping for the HTML tool

Usage:
  python src/build_glyph_atlas.py [--debug]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path
from typing import NamedTuple

def _find_project_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "translation_data" / "encoding_inferred.tsv").is_file():
            return p
    return start


ROOT = _find_project_root(Path(__file__).resolve().parents[2])
DUMP_DIR = ROOT / "translation_data" / "glyph_search"
JSON_DIR = ROOT / "translation_data" / "tile_id_export"
OUT_DIR = ROOT / "translation_data"

MRAM_BASE = 0x02000000
VRAM_BASE = 0x06000000
TILE_DATA_OFF = 0x0601C000 - VRAM_BASE   # 0x1C000
SCRIPT_PTR_OFF = 0x021BE35C - MRAM_BASE   # current-script-position pointer

# Fixed tile bases for each dialog display area
BASE_NAME_TOP  = 1
BASE_NAME_BOT  = 30
BASE_TEXT1_TOP = 59
BASE_TEXT1_BOT = 88
BASE_TEXT2_TOP = 117
BASE_TEXT2_BOT = 146

# Grayscale palette: 4bpp index -> 0..255 brightness (index 0 = background/transparent)
PAL = [0, 255, 220, 180, 140, 110, 90, 70, 55, 44, 36, 28, 20, 14, 8, 4]


# ---------------------------------------------------------------------------
# Tile / glyph bitmap helpers
# ---------------------------------------------------------------------------

def get_tile(vram: bytes, tid: int) -> bytes:
    off = TILE_DATA_OFF + tid * 32
    if off + 32 > len(vram):
        return bytes(32)
    return vram[off : off + 32]


def is_blank_tile(vram: bytes, tid: int) -> bool:
    return all(b == 0 for b in get_tile(vram, tid))


def assemble_full_width(vram: bytes, tl: int, tr: int, bl: int, br: int) -> bytes:
    """Build 16x16 grayscale (1 byte per pixel) from 4 8x8 4bpp tiles."""
    out = bytearray(16 * 16)
    for tiles, ox, oy in ((tl, 0, 0), (tr, 8, 0), (bl, 0, 8), (br, 8, 8)):
        raw = get_tile(vram, tiles)
        for y in range(8):
            for bx in range(4):
                b = raw[y * 4 + bx]
                out[(oy + y) * 16 + ox + bx * 2]     = PAL[b & 0xF]
                out[(oy + y) * 16 + ox + bx * 2 + 1] = PAL[(b >> 4) & 0xF]
    return bytes(out)


def assemble_half_width(vram: bytes, top: int, bot: int) -> bytes:
    """Build 8x16 grayscale (1 byte per pixel) from 2 8x8 4bpp tiles."""
    out = bytearray(8 * 16)
    for tile, oy in ((top, 0), (bot, 8)):
        raw = get_tile(vram, tile)
        for y in range(8):
            for bx in range(4):
                b = raw[y * 4 + bx]
                out[(oy + y) * 8 + bx * 2]     = PAL[b & 0xF]
                out[(oy + y) * 8 + bx * 2 + 1] = PAL[(b >> 4) & 0xF]
    return bytes(out)


def bitmap_is_blank(bmp: bytes) -> bool:
    return all(b == 0 for b in bmp)


# ---------------------------------------------------------------------------
# Script parsing
# ---------------------------------------------------------------------------

class Token(NamedTuple):
    kind: str    # 'g2' (2-byte glyph) | 'g1' (1-byte glyph) | 'lf' | 'ctrl' | 'unk'
    code: str    # e.g. '0x90.0x10' or '0x12' or ''
    width: int   # visual cols (2 for g2, 1 for g1, 0 otherwise)


def parse_msg_tokens(ram: bytes, start_off: int, end_off: int) -> list[Token]:
    """Parse script bytes into Token list."""
    tokens: list[Token] = []
    pos = start_off
    while pos < end_off:
        b = ram[pos]
        if b == 0x00:   # EOM
            break
        elif b in (0x0A, 0x16):  # LF / page break
            tokens.append(Token('lf', '', 0))
            pos += 1
        elif b <= 0x0F:  # other control codes
            tokens.append(Token('ctrl', '0x%02x' % b, 0))
            pos += 1
        elif 0x10 <= b <= 0x8F:  # single-byte glyph (half-width)
            tokens.append(Token('g1', '0x%02x' % b, 1))
            pos += 1
        elif 0x90 <= b <= 0x9F:  # two-byte glyph (full-width)
            if pos + 1 < end_off:
                b2 = ram[pos + 1]
                tokens.append(Token('g2', '0x%02x.0x%02x' % (b, b2), 2))
                pos += 2
            else:
                pos += 1
        else:  # 0xC0-0xFF unknown / commands
            # skip known command prefixes
            if b in (0x11, 0x15, 0x17, 0x41, 0x42, 0x45, 0x57, 0x61, 0x66):
                tokens.append(Token('ctrl', '0x%02x' % b, 0))
            else:
                tokens.append(Token('unk', '0x%02x' % b, 0))
            pos += 1
    return tokens


def split_lines(tokens: list[Token]) -> list[list[Token]]:
    """Split token list by LF markers into display lines."""
    lines: list[list[Token]] = [[]]
    for t in tokens:
        if t.kind == 'lf':
            lines.append([])
        elif t.width > 0:  # only visible tokens
            lines[-1].append(t)
    return [ln for ln in lines if ln]


def find_prev_msg_bounds(ram: bytes, ptr_va: int) -> tuple[int, int]:
    """Return (start_off, end_off) of the message displayed just before ptr_va.

    Skips over any empty (0-byte) messages caused by consecutive EOM bytes.
    """
    ptr_off = ptr_va - MRAM_BASE
    end_off = ptr_off - 1   # EOM of the currently-displayed message
    for _ in range(8):      # at most skip 8 empty messages
        if end_off <= 0:
            break
        pos = end_off - 1
        while pos > 0 and ram[pos] != 0x00:
            pos -= 1
        start_off = pos + 1
        if start_off < end_off:  # non-empty message found
            return start_off, end_off
        # Empty message: step back past the preceding EOM and retry
        end_off = pos - 1 if pos > 0 else 0
    return 0, 0


# ---------------------------------------------------------------------------
# Alignment: tokens -> (tile_tl, tile_tr, tile_bl, tile_br) or (tile_t, tile_b)
# ---------------------------------------------------------------------------

class GlyphHit(NamedTuple):
    code: str
    is_hw: bool   # half-width
    bitmap: bytes
    raw_4bpp: bytes  # raw VRAM tile bytes: 128B (TL+TR+BL+BR) for full, 64B (T+B) for half


def align_line(
    tokens: list[Token],
    vram: bytes,
    base_top: int,
    base_bot: int,
    max_cols: int,
    debug: bool = False,
) -> list[GlyphHit]:
    """Align token sequence with VRAM tile layout for one text row.

    Returns GlyphHit for every token that has a non-blank bitmap.
    """
    hits: list[GlyphHit] = []
    col = 0
    for tok in tokens:
        if col >= max_cols:
            break
        if tok.kind == 'g2':
            tl = base_top + col
            tr = base_top + col + 1
            bl = base_bot + col
            br = base_bot + col + 1
            bmp = assemble_full_width(vram, tl, tr, bl, br)
            raw = get_tile(vram, tl) + get_tile(vram, tr) + get_tile(vram, bl) + get_tile(vram, br)
            if not bitmap_is_blank(bmp):
                hits.append(GlyphHit(tok.code, False, bmp, raw))
                if debug:
                    print(f'    g2 {tok.code} col={col} tiles=({tl},{tr},{bl},{br})')
            col += 2
        elif tok.kind == 'g1':
            tt = base_top + col
            tb = base_bot + col
            bmp = assemble_half_width(vram, tt, tb)
            raw = get_tile(vram, tt) + get_tile(vram, tb)
            if not bitmap_is_blank(bmp):
                hits.append(GlyphHit(tok.code, True, bmp, raw))
                if debug:
                    print(f'    g1 {tok.code} col={col} tiles=({tt},{tb})')
            col += 1
    return hits


def align_sample(
    sample_n: int,
    debug: bool = False,
) -> list[GlyphHit]:
    """Process one sample and return all code->bitmap mappings found."""
    ram_path  = DUMP_DIR / f'sample_{sample_n:02d}_main_4mb.bin'
    vram_path = DUMP_DIR / f'sample_{sample_n:02d}_vram_4mb.bin'
    json_path = JSON_DIR / f'sample_{sample_n:02d}.json'

    if not ram_path.exists() or not vram_path.exists():
        return []

    ram  = ram_path.read_bytes()
    vram = vram_path.read_bytes()
    data = json.loads(json_path.read_text())

    # Determine actual col extents for text rows from dialog_sequence
    # We need both start_col and span so we can handle left-margin blank cols.
    row_min: dict[int, int] = {}  # output_row -> min visible col
    row_max: dict[int, int] = {}  # output_row -> max visible col
    for cell in data['dialog_sequence']:
        r = cell['screen_row']
        c = cell['screen_col']
        row_min[r] = min(row_min.get(r, 999), c)
        row_max[r] = max(row_max.get(r, 0), c)

    def area_info(r_top: int, r_bot: int) -> tuple[int, int]:
        """(col_start, target_span) for a display-row pair.

        col_start: from top row only (bot row may have a border tile at col 0).
        target_span: max(top_max, bot_max) - col_start + 1  (bot row catches the
        last tile when the last glyph has a blank top half, e.g. 。punctuation).
        """
        if r_top not in row_max and r_bot not in row_max:
            return 0, 0
        # col_start from top row only
        sc = row_min.get(r_top, row_min.get(r_bot, 0))
        mc = max(row_max.get(r_top, 0), row_max.get(r_bot, 0))
        return sc, mc - sc + 1

    name_start,  name_cols  = area_info(14, 15)
    text1_start, text1_cols = area_info(16, 17)
    text2_start, text2_cols = area_info(18, 19)

    if debug:
        print(f'sample_{sample_n:02d}: name=[{name_start}..{name_start+name_cols-1}]({name_cols})'
              f'  text1=[{text1_start}..{text1_start+text1_cols-1}]({text1_cols})'
              f'  text2=[{text2_start}..{text2_start+text2_cols-1}]({text2_cols})')

    # Find current script ptr -> prev message bounds
    ptr_val = struct.unpack_from('<I', ram, SCRIPT_PTR_OFF)[0]
    start_off, end_off = find_prev_msg_bounds(ram, ptr_val)

    if debug:
        print(f'  prev msg: {MRAM_BASE+start_off:08X}..{MRAM_BASE+end_off:08X}')

    tokens = parse_msg_tokens(ram, start_off, end_off)
    lines  = split_lines(tokens)

    if debug:
        print(f'  lines: {len(lines)}')
        for i, ln in enumerate(lines):
            tot = sum(t.width for t in ln)
            print(f'    line {i}: {len(ln)} tokens, {tot} cols: '
                  + ' '.join(f'{t.kind}:{t.code}' for t in ln[:12]))

    hits: list[GlyphHit] = []
    used_lines: set[int] = set()

    _TOLERANCE = 3  # VRAM extent can be up to 3 wider than script (stale tiles from prior frame)

    def try_align(
        target_cols: int,
        base_top: int,
        base_bot: int,
        col_start: int,
        label: str,
    ) -> None:
        if target_cols <= 0:
            return
        # Accept any line within ±_TOLERANCE of target; sort by closest first
        candidates = [
            (i, ln, abs(sum(t.width for t in ln) - target_cols))
            for i, ln in enumerate(lines)
            if abs(sum(t.width for t in ln) - target_cols) <= _TOLERANCE
            and i not in used_lines
        ]
        if not candidates:
            if debug:
                widths = [sum(t.width for t in ln) for ln in lines]
                print(f'  SKIP {label}: no line within ±{_TOLERANCE} of {target_cols} '
                      f'(available: {widths})')
            return
        # Prefer closest match; break ties by preferring later script line
        candidates.sort(key=lambda x: (x[2], -x[0]))
        idx, line, diff = candidates[0]
        used_lines.add(idx)
        line_cols = sum(t.width for t in line)
        if debug:
            print(f'  aligning line {idx} ({line_cols} cols, col_start={col_start}, '
                  f'diff={diff}) -> {label}')
        nonlocal hits
        # Use actual line width as max_cols — do NOT read stale tiles beyond script content
        hits += align_line(
            line, vram,
            base_top + col_start, base_bot + col_start,
            line_cols, debug,
        )

    # text areas first (longer lines, more valuable), then name area
    try_align(text1_cols, BASE_TEXT1_TOP, BASE_TEXT1_BOT, text1_start, 'text1')
    try_align(text2_cols, BASE_TEXT2_TOP, BASE_TEXT2_BOT, text2_start, 'text2')
    try_align(name_cols,  BASE_NAME_TOP,  BASE_NAME_BOT,  name_start,  'name')

    return hits


# ---------------------------------------------------------------------------
# Glyph index (idx_1bpp_2560) from code
# ---------------------------------------------------------------------------

def code_to_idx(code: str) -> int | None:
    """Return idx_1bpp_2560 for a two-byte glyph code like '0x92.0x11'."""
    parts = code.split('.')
    if len(parts) != 2:
        return None
    try:
        b1 = int(parts[0], 16)
        b2 = int(parts[1], 16)
    except ValueError:
        return None
    if not (0x90 <= b1 <= 0x9F and 0x10 <= b2 <= 0x8F):
        return None
    return (b1 - 0x90) * 128 + (b2 - 0x10)


def code_to_hw_idx(code: str) -> int | None:
    """Return index (0-127) for a single-byte half-width glyph '0x12' etc."""
    try:
        b = int(code, 16)
    except ValueError:
        return None
    if 0x10 <= b <= 0x8F:
        return b - 0x10
    return None


# ---------------------------------------------------------------------------
# PNG sprite-sheet writer (no dependency on PIL)
# ---------------------------------------------------------------------------

def _write_png(path: Path, data: bytes, width: int, height: int) -> None:
    """Write a grayscale 8-bit PNG without PIL."""
    import zlib, struct as st

    def chunk(tag: bytes, payload: bytes) -> bytes:
        length = st.pack('>I', len(payload))
        crc = st.pack('>I', zlib.crc32(tag + payload) & 0xFFFFFFFF)
        return length + tag + payload + crc

    # PNG signature
    sig = b'\x89PNG\r\n\x1a\n'
    ihdr = chunk(b'IHDR', st.pack('>IIBBBBB', width, height, 8, 0, 0, 0, 0))

    # Build scanlines: filter byte 0x00 + row data
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        rows.extend(data[y * width : (y + 1) * width])

    idat = chunk(b'IDAT', zlib.compress(bytes(rows), 9))
    iend = chunk(b'IEND', b'')
    path.write_bytes(sig + ihdr + idat + iend)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--debug', action='store_true')
    args = ap.parse_args()

    # Collect all hits across all samples; use first non-blank bitmap per code
    full_map: dict[str, bytes] = {}   # code -> 16x16 bitmap (PAL-mapped grayscale)
    hw_map:   dict[str, bytes] = {}   # code -> 8x16 bitmap
    full_raw: dict[str, bytes] = {}   # code -> 128B raw 4bpp (TL+TR+BL+BR)
    hw_raw:   dict[str, bytes] = {}   # code -> 64B  raw 4bpp (T+B)

    for n in range(1, 14):
        hits = align_sample(n, debug=args.debug)
        for h in hits:
            if h.is_hw:
                if h.code not in hw_map:
                    hw_map[h.code] = h.bitmap
                    hw_raw[h.code] = h.raw_4bpp
            else:
                if h.code not in full_map:
                    full_map[h.code] = h.bitmap
                    full_raw[h.code] = h.raw_4bpp

    print(f'Full-width glyphs mapped: {len(full_map)}')
    print(f'Half-width glyphs mapped: {len(hw_map)}')

    # -----------------------------------------------------------------------
    # Build sprite sheet: 2560 cells (full-width), 32 per row, each 16x16
    # -----------------------------------------------------------------------
    SHEET_COLS = 32
    CELL_W, CELL_H = 16, 16
    N_CELLS = 2560
    sheet_rows = (N_CELLS + SHEET_COLS - 1) // SHEET_COLS
    sheet_w = SHEET_COLS * CELL_W
    sheet_h = sheet_rows * CELL_H
    sheet = bytearray(sheet_w * sheet_h)  # grayscale

    idx_map: dict[str, int] = {}   # code -> idx_1bpp_2560 for found glyphs

    for code, bmp in full_map.items():
        idx = code_to_idx(code)
        if idx is None or idx >= N_CELLS:
            continue
        idx_map[code] = idx
        row, col = divmod(idx, SHEET_COLS)
        ox = col * CELL_W
        oy = row * CELL_H
        for y in range(CELL_H):
            for x in range(CELL_W):
                sheet[(oy + y) * sheet_w + ox + x] = bmp[y * 16 + x]

    png_path = OUT_DIR / 'ynaj_glyph_atlas.png'
    _write_png(png_path, bytes(sheet), sheet_w, sheet_h)
    print(f'Wrote {png_path}  ({sheet_w}x{sheet_h} px, {len(idx_map)} cells filled)')

    # -----------------------------------------------------------------------
    # Build half-width sprite sheet (optional): 128 cells, 32 per row, 8x16
    # -----------------------------------------------------------------------
    HW_CELLS = 128
    HW_W, HW_H = 8, 16
    hw_sheet_rows = (HW_CELLS + SHEET_COLS - 1) // SHEET_COLS
    hw_sheet = bytearray(SHEET_COLS * HW_W * hw_sheet_rows * HW_H)
    hw_sw = SHEET_COLS * HW_W

    hw_idx_map: dict[str, int] = {}
    for code, bmp in hw_map.items():
        idx = code_to_hw_idx(code)
        if idx is None or idx >= HW_CELLS:
            continue
        hw_idx_map[code] = idx
        row, col = divmod(idx, SHEET_COLS)
        ox = col * HW_W
        oy = row * HW_H
        for y in range(HW_H):
            for x in range(HW_W):
                hw_sheet[(oy + y) * hw_sw + ox + x] = bmp[y * 8 + x]

    hw_png = OUT_DIR / 'ynaj_glyph_atlas_hw.png'
    _write_png(hw_png, bytes(hw_sheet), hw_sw, hw_sheet_rows * HW_H)
    print(f'Wrote {hw_png}  ({len(hw_idx_map)} half-width cells filled)')

    # -----------------------------------------------------------------------
    # Write JSON index
    # -----------------------------------------------------------------------
    atlas_json = {
        'full_width': {code: idx for code, idx in idx_map.items()},
        'half_width': {code: idx for code, idx in hw_idx_map.items()},
        'cell_w': CELL_W, 'cell_h': CELL_H,
        'hw_cell_w': HW_W, 'hw_cell_h': HW_H,
        'sheet_cols': SHEET_COLS,
    }
    json_path = OUT_DIR / 'ynaj_glyph_atlas.json'
    json_path.write_text(json.dumps(atlas_json, indent=2), encoding='utf-8')
    print(f'Wrote {json_path}')

    # Raw 4bpp tile bytes for byte-signature search against CHARA.R00 chunks
    import base64
    raw_json = {
        'note': 'TL+TR+BL+BR concatenated raw 4bpp tile bytes (32B each); base64',
        'full_width': {c: base64.b64encode(b).decode('ascii') for c, b in full_raw.items()},
        'half_width': {c: base64.b64encode(b).decode('ascii') for c, b in hw_raw.items()},
    }
    raw_path = OUT_DIR / 'ynaj_glyph_atlas_raw.json'
    raw_path.write_text(json.dumps(raw_json, indent=2), encoding='utf-8')
    print(f'Wrote {raw_path}  ({len(full_raw)} fw + {len(hw_raw)} hw raw 4bpp signatures)')

    # Summary
    known_pct = 100.0 * len(idx_map) / N_CELLS
    print(f'\nCoverage: {len(idx_map)}/{N_CELLS} full-width glyphs ({known_pct:.1f}%)')

    return 0


if __name__ == '__main__':
    raise SystemExit(main())
