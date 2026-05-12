"""Render every unaccounted-for dialog cell along with its identified neighbors.

For each page in the dialog range, builds a labeled grid image so an inference
pass can use sequence context (gojuuon order, JIS X 0208 row layout) to guess
the unknown cell from the chars around it.

Output: translation_data/unknown_glyphs/<page>.png  (one PNG per page)
        translation_data/unknown_glyphs/index.txt   (text listing of unknowns + neighbors)
"""
from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def _find_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "translation_data" / "glyph_search").is_dir():
            return p
    return start


ROOT = _find_root(Path(__file__).resolve().parents[1])
DEFAULT_MRAM = ROOT / "translation_data" / "glyph_search" / "sample_01_main_4mb.bin"
DEFAULT_USER = ROOT / "docs" / "user_encoding.tsv"
DEFAULT_CAND = ROOT / "translation_data" / "glyph_match_candidates.tsv"
OUT_DIR = ROOT / "translation_data" / "unknown_glyphs"

RAM_BASE = 0x02000000
BASE_A = 0x0206A276 - RAM_BASE
BASE_B = 0x0206A8F4 - RAM_BASE


def render_glyph_pixels(ram: bytes, page: int, cell: int) -> tuple[list[list[int]], int, int]:
    """Return (pixels rows, w, h). Group A (0x90/0x91) is 6x12; group B (0x92+) is 12x12."""
    if page in (0x90, 0x91):
        addr = BASE_A + (page - 0x90) * 1536 + (cell - 0x10) * 12
        blob = ram[addr:addr + 12]
        rows = [[(blob[r] >> (7 - x)) & 1 for x in range(6)] for r in range(12)]
        return rows, 6, 12
    addr = BASE_B + (page - 0x92) * 3072 + (cell - 0x10) * 24
    blob = ram[addr:addr + 24]
    rows = [
        [((blob[r * 2] << 8 | blob[r * 2 + 1]) >> (15 - x)) & 1 for x in range(12)]
        for r in range(12)
    ]
    return rows, 12, 12


def load_known(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for ln in path.read_text(encoding="utf-8").splitlines():
        if not ln.strip() or ln.startswith("#"):
            continue
        parts = ln.split("\t")
        if len(parts) < 2 or not parts[0].startswith("0x"):
            continue
        out[parts[0].lower()] = parts[1]
    return out


def load_candidates(path: Path) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    if not path.is_file():
        return out
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines:
        return out
    header = lines[0].split("\t")
    pair_start = 2 if (len(header) >= 2 and header[1] == "cell_category") else 1
    for ln in lines[1:]:
        parts = ln.split("\t")
        if not parts[0].startswith("0x"):
            continue
        cands: list[str] = []
        for i in range(pair_start, len(parts) - 1, 2):
            ch = parts[i]
            if ch:
                cands.append(ch)
            if len(cands) >= 5:
                break
        if cands:
            out[parts[0]] = cands
    return out


SCALE = 6
LABEL_H = 22
NEIGHBOR_RANGE = 4
COLS = 12  # group columns in output grid


def draw_cell(draw: ImageDraw.ImageDraw, x0: int, y0: int, pixels: list[list[int]],
              w: int, h: int, scale: int = SCALE) -> None:
    for ry, row in enumerate(pixels):
        for rx, v in enumerate(row):
            if v:
                draw.rectangle(
                    (x0 + rx * scale, y0 + ry * scale,
                     x0 + (rx + 1) * scale - 1, y0 + (ry + 1) * scale - 1),
                    fill=255,
                )


def find_font() -> ImageFont.ImageFont:
    for p in ["C:/Windows/Fonts/msgothic.ttc",
              "C:/Windows/Fonts/meiryo.ttc",
              "C:/Windows/Fonts/Arial.ttf"]:
        if Path(p).is_file():
            try:
                return ImageFont.truetype(p, 11)
            except Exception:
                continue
    return ImageFont.load_default()


def render_page(page: int, ram: bytes, known: dict[str, str], cands: dict[str, list[str]],
                font: ImageFont.ImageFont) -> tuple[Image.Image, list[str]]:
    """Render unknowns from a page with their identified +/-N neighbors as context."""
    unknowns = [cell for cell in range(0x10, 0x90)
                if f"0x{page:02x}.0x{cell:02x}" not in known]
    if not unknowns:
        return None, []

    cell_w = 12 * SCALE + 12  # glyph + padding
    cell_h = 12 * SCALE + LABEL_H + LABEL_H  # glyph + code + char/cands

    # Each unknown gets a row: [N before] [unknown] [N after]
    span = 2 * NEIGHBOR_RANGE + 1
    rows = len(unknowns)
    img_w = span * cell_w + 8
    img_h = rows * (cell_h + 6) + 32

    img = Image.new("RGB", (img_w, img_h), (24, 24, 28))
    draw = ImageDraw.Draw(img)
    draw.text((4, 6), f"page 0x{page:02x}  ({len(unknowns)} unknowns)",
              fill=(220, 220, 240), font=font)

    text_lines: list[str] = [f"=== page 0x{page:02x} — {len(unknowns)} unknowns ==="]
    for ri, ucell in enumerate(unknowns):
        y0 = 28 + ri * (cell_h + 6)
        for col, off in enumerate(range(-NEIGHBOR_RANGE, NEIGHBOR_RANGE + 1)):
            cell = ucell + off
            if cell < 0x10 or cell > 0x8F:
                continue
            code = f"0x{page:02x}.0x{cell:02x}"
            x0 = 4 + col * cell_w
            is_target = (off == 0)
            # background tint
            bg = (45, 30, 30) if is_target else (30, 30, 38)
            draw.rectangle((x0 - 2, y0 - 2,
                            x0 + 12 * SCALE + 8, y0 + cell_h + 2), fill=bg)
            # glyph
            pixels, gw, gh = render_glyph_pixels(ram, page, cell)
            # center 6-wide kana inside 12-wide box
            x_glyph = x0 + (12 - gw) * SCALE // 2
            draw_cell(draw, x_glyph, y0, pixels, gw, gh)
            # code label
            draw.text((x0, y0 + 12 * SCALE + 1),
                      code[5:],  # show .0xCC
                      fill=(180, 200, 220) if is_target else (140, 140, 160), font=font)
            # known char or candidate suggestions
            ch = known.get(code, "")
            if not ch and code in cands:
                ch = "?" + "".join(cands[code][:3])
            if ch:
                col_text = (255, 200, 100) if is_target else (180, 230, 180)
                draw.text((x0, y0 + 12 * SCALE + LABEL_H),
                          ch[:6], fill=col_text, font=font)
        # text-line summary for this unknown
        ctx_chars = []
        for off in range(-NEIGHBOR_RANGE, NEIGHBOR_RANGE + 1):
            c = ucell + off
            if c < 0x10 or c > 0x8F:
                ctx_chars.append("--")
                continue
            cd = f"0x{page:02x}.0x{c:02x}"
            ch = known.get(cd, "?")
            ctx_chars.append(ch if ch else "?")
        cands_str = " / ".join(cands.get(f"0x{page:02x}.0x{ucell:02x}", []))
        text_lines.append(
            f"  0x{page:02x}.0x{ucell:02x}  ctx={'|'.join(ctx_chars)}   cands=[{cands_str}]"
        )

    return img, text_lines


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mram", type=Path, default=DEFAULT_MRAM)
    ap.add_argument("--known", type=Path, default=DEFAULT_USER)
    ap.add_argument("--cands", type=Path, default=DEFAULT_CAND)
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)

    ram = args.mram.read_bytes()
    known = load_known(args.known)
    cands = load_candidates(args.cands)
    print(f"Loaded {len(known)} known cells, {len(cands)} candidate sets")

    font = find_font()

    all_text: list[str] = []
    for page in range(0x90, 0xA0):
        img, lines = render_page(page, ram, known, cands, font)
        if not img:
            continue
        out = args.out_dir / f"page_{page:02x}.png"
        img.save(out)
        print(f"  page 0x{page:02x}: {out.name} ({img.width}x{img.height})  {len(lines)-1} unknowns")
        all_text.extend(lines + [""])

    (args.out_dir / "index.txt").write_text("\n".join(all_text), encoding="utf-8")
    print(f"Wrote {args.out_dir}/index.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
