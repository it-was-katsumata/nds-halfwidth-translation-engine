"""Render side-by-side comparison for each paired RAM+VRAM sample.

For every ``sample_NN_main_4mb.bin`` + ``sample_NN_vram_4mb.bin`` pair under
``translation_data/glyph_search/``:
  - Reconstruct the on-screen dialog box from the BG tilemap + VRAM tile data
    (so we can SEE what the game actually drew at the moment of capture).
  - Read the script pointer at ``0x021BE35C`` and walk back to the previous
    message bounds (the message currently displayed).
  - Decode that message using ``user_encoding.tsv`` (2-byte mappings only).
  - Emit one composite image per sample with rendered dialog at top and the
    decoded script text below.

Output:
  translation_data/paired_comparison/sample_NN.png  — per-sample composite
  translation_data/paired_comparison/index.html      — clickable index of all 13
"""
from __future__ import annotations

import argparse
import io
import re
import struct
import sys
from html import escape
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# Import shared decoder
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # src/
from script_decoder import decode_bytes, load_encoding   # noqa: E402

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def _find_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "translation_data" / "glyph_search").is_dir():
            return p
    return start


ROOT = _find_root(Path(__file__).resolve().parents[2])
DUMP_DIR = ROOT / "translation_data" / "glyph_search"
OUT_DIR  = ROOT / "translation_data" / "paired_comparison"
ENC_PATH = ROOT / "docs" / "user_encoding.tsv"

RAM_BASE = 0x02000000
VRAM_BASE = 0x06000000
TILE_DATA_BASE = 0x0601C000
TILEMAP_BASE = 0x021BA000
SCRIPT_PTR_OFF = 0x021BE35C - RAM_BASE
TILES_W = 32
SCAN_H = 32
OUT_ROWS = 24

SKIP_MARKERS = {"[noise]", "[unused]", "[pad/noise]", "[empty space]"}

# Grayscale palette for 4bpp tiles
PAL = [0, 48, 80, 112, 144, 160, 180, 200, 220, 232, 240, 248, 252, 253, 254, 255]


# ---------------------------------------------------------------------------
# VRAM dialog rendering: tilemap @ 0x021BA000 + tile data @ 0x0601C000
# ---------------------------------------------------------------------------

def _read_tilemap(ram: bytes) -> list[int]:
    off = TILEMAP_BASE - RAM_BASE
    raw = ram[off : off + TILES_W * SCAN_H * 2]
    return [raw[i * 2] | (raw[i * 2 + 1] << 8) for i in range(TILES_W * SCAN_H)]


def _col_has_visible(entries: list[int], vram: bytes, cx: int) -> bool:
    td_off = TILE_DATA_BASE - VRAM_BASE
    for cy in range(SCAN_H):
        e = entries[cy * TILES_W + cx]
        tid = e & 0x3FF
        if e == 0 or tid == 0:
            continue
        if any(b != 0 for b in vram[td_off + tid * 32 : td_off + (tid + 1) * 32]):
            return True
    return False


def _detect_wrap_shift(entries: list[int], vram: bytes) -> int:
    col_has = [_col_has_visible(entries, vram, cx) for cx in range(TILES_W)]
    best_gap_len = best_gap_end = 0
    extended = col_has + col_has
    i = 0
    while i < TILES_W * 2:
        if not extended[i]:
            j = i
            while j < TILES_W * 2 and not extended[j]:
                j += 1
            if (j - i) > best_gap_len:
                best_gap_len, best_gap_end = j - i, j % TILES_W
            i = j
        else:
            i += 1
    return best_gap_end if best_gap_len >= 2 else 0


def _layout_v_shift(entries: list[int], vram: bytes,
                     shift: int, half_w: int) -> int:
    td_off = TILE_DATA_BASE - VRAM_BASE
    row_visible = [0] * SCAN_H
    for vy in range(SCAN_H):
        for vx in range(TILES_W):
            cx = (vx + shift) % TILES_W
            sy = vy - 1 if vx < half_w else vy
            if sy < 0 or sy >= SCAN_H:
                continue
            e = entries[sy * TILES_W + cx]
            tid = e & 0x3FF
            if e == 0 or tid == 0:
                continue
            if any(b != 0 for b in vram[td_off + tid * 32 : td_off + (tid + 1) * 32]):
                row_visible[vy] += 1
    min_row = SCAN_H
    for r in range(SCAN_H):
        if row_visible[r] >= 2 and r < min_row:
            min_row = r
    target = max(0, OUT_ROWS - 10)
    return min_row - target if min_row < SCAN_H else 0


def _blit_tile(px, tile_bytes: bytes, dx: int, dy: int,
                hflip: bool = False, vflip: bool = False):
    for y in range(8):
        row = tile_bytes[y * 4 : (y + 1) * 4]
        yy = (7 - y) if vflip else y
        for i, b in enumerate(row):
            lo, hi = b & 0xF, (b >> 4) & 0xF
            if hflip:
                px[dx + 7 - (i * 2),     dy + yy] = PAL[lo]
                px[dx + 7 - (i * 2 + 1), dy + yy] = PAL[hi]
            else:
                px[dx + i * 2,     dy + yy] = PAL[lo]
                px[dx + i * 2 + 1, dy + yy] = PAL[hi]


def render_dialog_image(ram: bytes, vram: bytes) -> Image.Image:
    """Reconstruct the 256x192 dialog screen at capture time."""
    entries = _read_tilemap(ram)
    td_off = TILE_DATA_BASE - VRAM_BASE
    shift = _detect_wrap_shift(entries, vram)
    half_w = (TILES_W - shift) % TILES_W
    v_shift = _layout_v_shift(entries, vram, shift, half_w)

    W, H = TILES_W * 8, OUT_ROWS * 8
    img = Image.new("L", (W, H), 0)
    px = img.load()
    for ocy in range(OUT_ROWS):
        vy = ocy + v_shift
        if vy < 0 or vy >= SCAN_H:
            continue
        for vx in range(TILES_W):
            cx = (vx + shift) % TILES_W
            sy = vy - 1 if vx < half_w else vy
            if sy < 0 or sy >= SCAN_H:
                continue
            e = entries[sy * TILES_W + cx]
            tid = e & 0x3FF
            if e == 0:
                continue
            hflip = bool((e >> 10) & 1)
            vflip = bool((e >> 11) & 1)
            tile = vram[td_off + tid * 32 : td_off + (tid + 1) * 32]
            _blit_tile(px, tile, vx * 8, ocy * 8, hflip, vflip)
    return img


# ---------------------------------------------------------------------------
# Script-byte extraction (decoder logic itself lives in src/script_decoder.py)
# ---------------------------------------------------------------------------

def find_prev_msg_bounds(ram: bytes, ptr_va: int) -> tuple[int, int]:
    """Return (start_off, end_off) of the displayed message just before ptr_va."""
    ptr_off = ptr_va - RAM_BASE
    end_off = ptr_off - 1
    for _ in range(8):
        if end_off <= 0:
            break
        pos = end_off - 1
        while pos > 0 and ram[pos] != 0x00:
            pos -= 1
        start = pos + 1
        if start < end_off:
            return start, end_off
        end_off = pos - 1 if pos > 0 else 0
    return 0, 0




# ---------------------------------------------------------------------------
# Composite output
# ---------------------------------------------------------------------------

def find_font(size: int = 14) -> ImageFont.ImageFont:
    for p in ["C:/Windows/Fonts/YuGothM.ttc",
              "C:/Windows/Fonts/meiryo.ttc",
              "C:/Windows/Fonts/msgothic.ttc"]:
        if Path(p).is_file():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def make_composite(dialog: Image.Image, decoded: str,
                    raw_summary: str, sample_n: int,
                    ptr_va: int, msg_va_lo: int, msg_va_hi: int) -> Image.Image:
    SCALE = 3
    DW, DH = dialog.width * SCALE, dialog.height * SCALE
    PAD = 14
    TEXT_AREA_H = 240
    W = max(DW, 720) + 2 * PAD
    H = DH + TEXT_AREA_H + 4 * PAD

    out = Image.new("RGB", (W, H), (24, 24, 28))
    draw = ImageDraw.Draw(out)
    font = find_font(15)
    font_small = find_font(11)
    font_large = find_font(20)

    # Header
    draw.text((PAD, 4),
              f"sample_{sample_n:02d}    script ptr=0x{ptr_va:08X}    "
              f"prev msg @ 0x{0x02000000+msg_va_lo:08X}..0x{0x02000000+msg_va_hi:08X}"
              f"  ({msg_va_hi - msg_va_lo} bytes)",
              fill=(220, 220, 240), font=font_small)

    # Dialog image upscaled (grayscale -> RGB)
    dlg_rgb = dialog.convert("RGB").resize((DW, DH), Image.NEAREST)
    out.paste(dlg_rgb, (PAD, PAD + 16))

    # Divider + label for decoded
    y = DH + 2 * PAD + 16
    draw.text((PAD, y), "Decoded script bytes (using verified 2-byte mappings):",
              fill=(160, 200, 240), font=font_small)
    y += 18

    # Decoded text (possibly multi-line)
    for line in decoded.split("\n"):
        if not line:
            y += 18
            continue
        draw.text((PAD, y), line, fill=(255, 255, 255), font=font_large)
        y += 26

    # Raw token summary at bottom in small font
    y_sum = H - 22
    draw.text((PAD, y_sum), raw_summary[:200], fill=(120, 130, 150), font=font_small)

    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--samples", type=int, nargs="*", default=None,
                    help="Specific sample numbers (default: all that exist)")
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    ap.add_argument("--encoding", type=Path, default=ENC_PATH)
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    enc, alternates, states = load_encoding(args.encoding)
    n_one = sum(1 for k in enc if "." not in k)
    n_two = len(enc) - n_one
    print(f"Loaded {len(enc)} mappings ({n_one} single-byte + {n_two} two-byte); "
          f"{len(alternates)} hira/kata alternates; {len(states)} state-dependent")

    if args.samples:
        nums = args.samples
    else:
        pat = re.compile(r"sample_(\d+)_main_4mb\.bin")
        nums = sorted({int(m.group(1)) for p in DUMP_DIR.glob("sample_*_main_4mb.bin")
                        if (m := pat.match(p.name))})

    index_rows: list[tuple[int, str, str]] = []
    for n in nums:
        ram_p = DUMP_DIR / f"sample_{n:02d}_main_4mb.bin"
        vram_p = DUMP_DIR / f"sample_{n:02d}_vram_4mb.bin"
        if not (ram_p.is_file() and vram_p.is_file()):
            print(f"sample_{n:02d}: missing")
            continue
        ram  = ram_p.read_bytes()
        vram = vram_p.read_bytes()

        ptr_val = struct.unpack_from("<I", ram, SCRIPT_PTR_OFF)[0]
        start, end = find_prev_msg_bounds(ram, ptr_val)
        result = decode_bytes(ram, start, end, enc, alternates, states)
        decoded, tokens = result.text, result.tokens
        raw_summary = " ".join(tokens)

        dialog = render_dialog_image(ram, vram)
        composite = make_composite(dialog, decoded, raw_summary, n,
                                    ptr_val, start, end)
        out_p = args.out_dir / f"sample_{n:02d}.png"
        composite.save(out_p)
        print(f"sample_{n:02d}: msg {start:#x}..{end:#x}  decoded: {decoded[:60].replace(chr(10),' ')!r}")
        index_rows.append((n, out_p.name, decoded))

    # Build index.html
    html_parts = [
        "<!DOCTYPE html>",
        "<html lang='ja'><head><meta charset='utf-8'>",
        "<title>Paired sample comparison</title>",
        "<style>",
        "  body { background:#1a1a1a; color:#e0e0e0; font:14px/1.4 system-ui,sans-serif; padding:14px; }",
        "  h1 { font-size:1.1rem; margin:0 0 14px; }",
        "  .legend { color:#888; font-size:12px; margin-bottom:14px; }",
        "  .sample { margin-bottom:24px; padding-bottom:16px; border-bottom:1px solid #333; }",
        "  .sample h2 { font-size:1rem; color:#9cf; margin:0 0 8px; }",
        "  .sample img { display:block; max-width:100%; border:1px solid #444; }",
        "  pre { background:#0e0e10; color:#cfe; padding:10px; border-radius:4px; font:13px/1.4 'Yu Gothic','MS Gothic',sans-serif; white-space:pre-wrap; margin:8px 0; }",
        "</style>",
        "</head><body>",
        "<h1>Paired sample comparison: on-screen dialog vs decoded script bytes</h1>",
        "<p class='legend'>For each capture, the upper image is what the game actually drew at that moment "
        "(reconstructed from VRAM tilemap + tile data). The text below is the script bytes immediately "
        "before the script pointer, decoded with your verified 2-byte mappings only. Compare visually: "
        "where the rendered text and decoded text disagree, the 2-byte mapping for the disagreeing "
        "characters is what needs revisiting.</p>",
    ]
    for n, png_name, decoded in index_rows:
        html_parts.append(
            f"<div class='sample'><h2>sample_{n:02d}</h2>"
            f"<img src='{escape(png_name)}' alt='sample {n:02d}'>"
            f"<pre>{escape(decoded) or '(empty)'}</pre></div>"
        )
    html_parts.append("</body></html>")
    (args.out_dir / "index.html").write_text("\n".join(html_parts), encoding="utf-8")
    print(f"\nWrote {len(index_rows)} composites + index.html in {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
