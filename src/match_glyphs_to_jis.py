"""Template-match unknown 12x12 game glyphs to JIS X 0208 reference renders.

For each unmapped cell in pages 0x92..0x9F (kanji), render every JIS X 0208
character with a Japanese system font, compute pixel-level Hamming distance
between the game glyph and each reference, and write the top-N candidates
per cell to translation_data/glyph_match_candidates.tsv.

Usage:
  python src/match_glyphs_to_jis.py
  python src/match_glyphs_to_jis.py --top 10 --font "C:/Windows/Fonts/msgothic.ttc"

Output TSV columns:
  code  rank1_char  rank1_dist  rank2_char  rank2_dist  ...  rank{N}_char  rank{N}_dist
"""
from __future__ import annotations

import argparse
import codecs
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _find_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "translation_data" / "glyph_search").is_dir():
            return p
    return start


ROOT = _find_root(Path(__file__).resolve().parents[1])
DEFAULT_MRAM = ROOT / "translation_data" / "glyph_search" / "sample_01_main_4mb.bin"
DEFAULT_KNOWN = ROOT / "docs" / "user_encoding.tsv"
DEFAULT_CATMAP = ROOT / "translation_data" / "encoding_category_map.tsv"
OUT_TSV = ROOT / "translation_data" / "glyph_match_candidates.tsv"

# Markers in user_encoding.tsv that mean "leave this cell alone — do not match".
SKIP_MARKERS = {"[noise]", "[unused]", "[pad/noise]", "[empty space]"}

RAM_BASE = 0x02000000
BASE_A   = 0x0206A276 - RAM_BASE
BASE_B   = 0x0206A8F4 - RAM_BASE
A_PAGE_STRIDE = 1536
A_CELL_STRIDE = 12
B_PAGE_STRIDE = 3072
B_CELL_STRIDE = 24
W_B, H_B = 12, 12   # group B (kanji + full-width kana)
W_A, H_A = 6, 12    # group A (half-width kana + ASCII)

FONT_FALLBACKS = [
    "C:/Windows/Fonts/msgothic.ttc",
    "C:/Windows/Fonts/meiryo.ttc",
    "C:/Windows/Fonts/YuGothM.ttc",
    "C:/Windows/Fonts/BIZ-UDGothicR.ttc",
]
# Default ensemble: multiple fonts, multiple sub-pixel offsets per font.
# BIZ-UDGothic is designed for legibility at small sizes — closer to a hand-tuned
# pixel font, so it often beats msgothic/meiryo for the game's 12×12 glyphs.
DEFAULT_FONT_ENSEMBLE = [
    "C:/Windows/Fonts/msgothic.ttc",
    "C:/Windows/Fonts/meiryo.ttc",
    "C:/Windows/Fonts/BIZ-UDGothicR.ttc",
]
DEFAULT_OFFSETS = [(0, 0), (-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1)]


def game_glyph_bits_B(ram: bytes, page: int, cell: int) -> np.ndarray:
    """Return (144,) uint8 array for a 12×12 group-B glyph (page 0x92-0x9F)."""
    addr = BASE_B + (page - 0x92) * B_PAGE_STRIDE + (cell - 0x10) * B_CELL_STRIDE
    blob = ram[addr:addr + B_CELL_STRIDE]
    out = np.zeros(W_B * H_B, dtype=np.uint8)
    for r in range(H_B):
        word = (blob[r * 2] << 8) | blob[r * 2 + 1]
        for x in range(W_B):
            out[r * W_B + x] = (word >> (15 - x)) & 1
    return out


def game_glyph_bits_A(ram: bytes, page: int, cell: int) -> np.ndarray:
    """Return (72,) uint8 array for a 6×12 group-A glyph (page 0x90-0x91)."""
    addr = BASE_A + (page - 0x90) * A_PAGE_STRIDE + (cell - 0x10) * A_CELL_STRIDE
    blob = ram[addr:addr + A_CELL_STRIDE]
    out = np.zeros(W_A * H_A, dtype=np.uint8)
    for r in range(H_A):
        b = blob[r]
        for x in range(W_A):
            out[r * W_A + x] = (b >> (7 - x)) & 1
    return out


# Backwards-compat shim: legacy callers want the 144-px function.
game_glyph_bits = game_glyph_bits_B
W, H = W_B, H_B


def is_blank(bits: np.ndarray) -> bool:
    return int(bits.sum()) < 4


def jis_x_0208_chars() -> list[str]:
    """Enumerate every Unicode char encodable as Shift-JIS (covers JIS X 0208)."""
    enc = codecs.getencoder("shift_jis")
    chars: list[str] = []
    for codepoint in (
        list(range(0x3041, 0x3097))   # hiragana
        + list(range(0x30A1, 0x30FB)) # katakana
        + list(range(0xFF01, 0xFFEE)) # fullwidth forms
        + list(range(0x4E00, 0xA000)) # CJK Unified Ideographs
        + list(range(0x2010, 0x2200)) # punctuation/arrows/symbols subset
    ):
        ch = chr(codepoint)
        try:
            enc(ch)
        except UnicodeEncodeError:
            continue
        chars.append(ch)
    return chars


def half_width_chars() -> list[str]:
    """Char set used to match group-A (half-width / 6×12) cells.

    Includes ASCII printable, half-width katakana (U+FF61-U+FF9F) and a few
    common half-width punctuation / dakuten marks. We also throw in the
    full-width katakana range because the user-confirmed 0x90 cells include
    chars like ヨ ラ リ ル — game uses normal katakana code points but
    renders them in a 6-px-wide cell.
    """
    chars: list[str] = []
    chars += [chr(c) for c in range(0x21, 0x7F)]          # ASCII printable
    chars += [chr(c) for c in range(0xFF61, 0xFFA0)]      # half-width katakana
    chars += [chr(c) for c in range(0x30A1, 0x30FB)]      # full-width katakana
    chars += ["・", "「", "」", "、", "。", "゛", "゜", "ー"]
    # dedupe preserving order
    seen: set[str] = set()
    out: list[str] = []
    for ch in chars:
        if ch not in seen:
            seen.add(ch)
            out.append(ch)
    return out


def render_reference_at(char: str, font: ImageFont.ImageFont,
                        cell_w: int, cell_h: int,
                        dy: int = 0, dx: int = 0) -> np.ndarray:
    """Render `char` into a `cell_w`×`cell_h` binary bitmap, optional offset."""
    img = Image.new("L", (cell_w, cell_h), 0)
    draw = ImageDraw.Draw(img)
    try:
        bbox = draw.textbbox((0, 0), char, font=font)
    except Exception:
        return np.zeros(cell_w * cell_h, dtype=np.uint8)
    bw = bbox[2] - bbox[0]
    bh = bbox[3] - bbox[1]
    x = (cell_w - bw) // 2 - bbox[0] + dx
    y = (cell_h - bh) // 2 - bbox[1] + dy
    draw.text((x, y), char, fill=255, font=font)
    arr = np.array(img, dtype=np.uint8).reshape(-1)
    return (arr > 96).astype(np.uint8)


def build_reference_bank(chars: list[str], font_paths: list[str],
                         cell_w: int, cell_h: int,
                         font_size: int = 12,
                         offsets: list[tuple[int, int]] = DEFAULT_OFFSETS,
                         ) -> tuple[np.ndarray, list[str]]:
    """Render each char with every (font, offset) combo whose ink density is
    plausible. Returns (refs (V, cell_w*cell_h) uint8, parallel chars list).

    The same char may appear multiple times in the output (once per kept
    variant); callers should dedupe by char when picking top-N candidates.
    """
    fonts = [ImageFont.truetype(p, font_size) for p in font_paths]
    n_pix = cell_w * cell_h
    # Density window scales with cell area
    lo = max(4, n_pix // 18)
    hi = max(lo + 1, int(n_pix * 0.78))
    variants: list[np.ndarray] = []
    keep_chars: list[str] = []
    for ch in chars:
        any_kept = False
        for font in fonts:
            for dy, dx in offsets:
                r = render_reference_at(ch, font, cell_w, cell_h, dy=dy, dx=dx)
                d = int(r.sum())
                if lo <= d <= hi:
                    variants.append(r)
                    keep_chars.append(ch)
                    any_kept = True
        if not any_kept:
            r = render_reference_at(ch, fonts[0], cell_w, cell_h)
            if int(r.sum()) >= max(2, n_pix // 30):
                variants.append(r)
                keep_chars.append(ch)
    refs = (np.stack(variants, axis=0).astype(np.uint8)
            if variants else np.zeros((0, n_pix), dtype=np.uint8))
    return refs, keep_chars


def load_known_codes(path: Path) -> tuple[set[str], set[str]]:
    """Return (identified_codes, skip_marker_codes).

    `identified_codes`     — cells the user has assigned a real char to.
    `skip_marker_codes`    — cells the user marked [noise]/[unused]/[empty space]
                              etc.; we must not propose candidates for these.
    """
    identified: set[str] = set()
    skip: set[str] = set()
    if not path.is_file():
        return identified, skip
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t", 2)
        if len(parts) < 2:
            continue
        code, char = parts[0].strip(), parts[1].strip()
        if not code.startswith("0x") or "." not in code:
            continue
        c = code.lower()
        if char in SKIP_MARKERS:
            skip.add(c)
        elif char and char != "?":
            identified.add(c)
    return identified, skip


def _parse_code(s: str) -> tuple[int, int] | None:
    s = s.strip().lower()
    if not s.startswith("0x") or "." not in s:
        return None
    a, b = s.split(".", 1)
    try:
        return int(a, 16), int(b.removeprefix("0x"), 16)
    except ValueError:
        return None


def _code_lt(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return (a[0], a[1]) < (b[0], b[1])


def load_category_map(path: Path) -> list[tuple[tuple[int, int], tuple[int, int], str]]:
    """Return [((p,c), (p,c), category), ...] sorted by start."""
    out: list[tuple[tuple[int, int], tuple[int, int], str]] = []
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#") or line.startswith("start\t"):
            continue
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        s = _parse_code(parts[0]); e = _parse_code(parts[1])
        if not s or not e:
            continue
        out.append((s, e, parts[2].strip()))
    out.sort(key=lambda r: r[0])
    return out


def category_for_cell(page: int, cell: int,
                      cmap: list[tuple[tuple[int, int], tuple[int, int], str]]) -> str:
    pc = (page, cell)
    for s, e, cat in cmap:
        if not _code_lt(pc, s) and not _code_lt(e, pc):
            return cat
    return "ascii"  # outside listed ranges → mostly ASCII (per user note)


def candidate_category(ch: str) -> str:
    """Map a Unicode char to one of the categories used in encoding_category_map.tsv."""
    if not ch:
        return "other"
    cp = ord(ch[0])
    if 0x3041 <= cp <= 0x3096:
        return "hiragana"
    if 0x30A1 <= cp <= 0x30FB:
        return "kata-full"
    if 0xFF61 <= cp <= 0xFF9F:
        return "kata-half"
    if 0x4E00 <= cp <= 0x9FFF:
        return "kanji"
    if 0x0021 <= cp <= 0x007E or 0xFF01 <= cp <= 0xFF5E:
        return "ascii"
    return "punct"


def cell_allows(cat_cell: str, cat_cand: str) -> bool:
    """Filter rule: a candidate is allowed in a cell if its category matches
    the cell's expected category, OR if it's punctuation/ASCII (which the user
    said may appear anywhere)."""
    if cat_cand in ("punct", "ascii"):
        return True
    if cat_cell == "deprecated":
        return True   # don't filter deprecated cells; user may still see them
    if cat_cell == "ascii":
        # outside known ranges: don't filter — let everything compete
        return True
    return cat_cand == cat_cell


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mram", type=Path, default=DEFAULT_MRAM)
    ap.add_argument("--known", type=Path, default=DEFAULT_KNOWN,
                    help="TSV of already-identified codes to skip")
    ap.add_argument("--font", type=str, default=None,
                    help="Comma-separated font paths (default: msgothic + meiryo ensemble)")
    ap.add_argument("--font-size", type=int, default=12)
    ap.add_argument("--top", type=int, default=10,
                    help="N candidates per cell (default 10)")
    ap.add_argument("--catmap", type=Path, default=DEFAULT_CATMAP,
                    help="Category-range TSV (encoding_category_map.tsv)")
    ap.add_argument("--no-filter", action="store_true",
                    help="Disable category filtering; emit raw top-N")
    ap.add_argument("--out", type=Path, default=OUT_TSV)
    args = ap.parse_args()

    if not args.mram.is_file():
        print(f"ERROR: {args.mram} not found")
        return 1

    if args.font:
        font_paths = [p.strip() for p in args.font.split(",") if p.strip()]
    else:
        font_paths = [p for p in DEFAULT_FONT_ENSEMBLE if Path(p).is_file()]
    font_paths = [p for p in font_paths if Path(p).is_file()]
    if not font_paths:
        print("ERROR: no Japanese font found")
        return 1
    print(f"Reference fonts ({len(font_paths)}): "
          + ", ".join(Path(p).name for p in font_paths)
          + f"  size={args.font_size}  offsets={len(DEFAULT_OFFSETS)}")

    ram = args.mram.read_bytes()
    print(f"Loaded {len(ram):,} bytes from {args.mram.name}")

    identified, skip_marked = load_known_codes(args.known)
    print(f"Skipping {len(identified)} identified + {len(skip_marked)} "
          f"[noise]/[unused]/[empty space] cells from {args.known.name}")

    cmap = [] if args.no_filter else load_category_map(args.catmap)
    if cmap:
        print(f"Category map: {len(cmap)} ranges from {args.catmap.name}")

    # ----- two reference banks: full-width 12×12 (group B) and half-width 6×12 (group A)
    chars_B = jis_x_0208_chars()
    print(f"Building group-B reference bank: 12×12 over {len(chars_B)} chars...")
    refs_B, ref_chars_B = build_reference_bank(
        chars_B, font_paths, W_B, H_B, args.font_size)
    print(f"  group B: {len(ref_chars_B)} ref variants")
    chars_A = half_width_chars()
    print(f"Building group-A reference bank: 6×12 over {len(chars_A)} chars...")
    refs_A, ref_chars_A = build_reference_bank(
        chars_A, font_paths, W_A, H_A, args.font_size)
    print(f"  group A: {len(ref_chars_A)} ref variants")
    ref_cats_B = [candidate_category(c) for c in ref_chars_B]
    ref_cats_A = [candidate_category(c) for c in ref_chars_A]

    # ----- collect targets from BOTH groups
    targets_A: list[tuple[str, int, int, np.ndarray]] = []
    targets_B: list[tuple[str, int, int, np.ndarray]] = []
    blank = skipped_marked = 0
    for page in range(0x90, 0xA0):
        for cell in range(0x10, 0x90):
            code = f"0x{page:02x}.0x{cell:02x}"
            if code in identified:
                continue
            if code in skip_marked:
                skipped_marked += 1
                continue
            if 0x90 <= page <= 0x91:
                bits = game_glyph_bits_A(ram, page, cell)
                # 6x12 = 72 px, "blank" threshold lower
                if int(bits.sum()) < 3:
                    blank += 1
                    continue
                targets_A.append((code, page, cell, bits))
            else:
                bits = game_glyph_bits_B(ram, page, cell)
                if is_blank(bits):
                    blank += 1
                    continue
                targets_B.append((code, page, cell, bits))
    print(f"Targets: {len(targets_A)} group-A (6×12) + {len(targets_B)} group-B (12×12) "
          f"= {len(targets_A) + len(targets_B)} total"
          f"  ({blank} blank, {skipped_marked} marker-tagged skipped)")

    # ----- emit one combined TSV (header + group-B rows + group-A rows)
    out_lines: list[str] = []
    header = ["code", "cell_category"]
    for i in range(args.top):
        header.append(f"top{i+1}_char")
        header.append(f"top{i+1}_dist")
    out_lines.append("\t".join(header))

    def match_pass(targets, refs, ref_chars, ref_cats):
        nonlocal_filtered = [0]
        refs64 = refs.astype(np.int16)
        rows: list[str] = []
        for code, page, cell, bits in targets:
            diff = (refs64 != bits).sum(axis=1)
            order = np.argsort(diff)
            cell_cat = category_for_cell(page, cell, cmap) if cmap else "ascii"
            row_cells = [code, cell_cat]
            kept = 0
            seen_chars: set[str] = set()
            for idx in order:
                if kept >= args.top:
                    break
                ch = ref_chars[idx]
                if ch in seen_chars:
                    continue
                if cmap and not cell_allows(cell_cat, ref_cats[idx]):
                    nonlocal_filtered[0] += 1
                    seen_chars.add(ch)
                    continue
                seen_chars.add(ch)
                row_cells.append(ch)
                row_cells.append(str(int(diff[idx])))
                kept += 1
            while kept < args.top:
                row_cells.extend(["", ""])
                kept += 1
            rows.append("\t".join(row_cells))
        return rows, nonlocal_filtered[0]

    rows_B, dropped_B = match_pass(targets_B, refs_B, ref_chars_B, ref_cats_B)
    rows_A, dropped_A = match_pass(targets_A, refs_A, ref_chars_A, ref_cats_A)
    out_lines.extend(rows_B)
    out_lines.extend(rows_A)
    n_filtered = dropped_A + dropped_B

    args.out.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    n_total = len(targets_A) + len(targets_B)
    print(f"Wrote {args.out}  ({n_total} candidate rows, top-{args.top})")
    if cmap:
        print(f"  candidates dropped by category filter: {n_filtered}"
              f"  (group A: {dropped_A}, group B: {dropped_B})")
    # Quick stats: how many have a clear winner (top1 dist much less than top2)?
    sharp = 0
    for line in out_lines[1:]:
        parts = line.split("\t")
        if len(parts) >= 6 and parts[3] and parts[5]:
            try:
                d1 = int(parts[3]); d2 = int(parts[5])
            except ValueError:
                continue
            if d2 - d1 >= 6:
                sharp += 1
    print(f"  'sharp' top-1 (top1 beats top2 by >=6 px): {sharp}/{n_total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
