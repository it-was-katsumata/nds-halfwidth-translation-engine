"""Export tile_id → 8×8 4bpp bitmap (32 bytes) from paired MRAM + VRAM samples.

Uses BG tilemap at `0x021BA000` (32×32 u16 LE) and VRAM tile data at `0x0601C000`
(tilemap @ 0x021BA000, tile data @ 0x0601C000).

Writes under `translation_data/tile_id_export/`:
  - `sample_NN.json` — unique tiles (md5), dialog-order sequence (palette F, tid 1..0xAE)
  - `sample_NN_atlas.png` — unique tiles sorted by id (8×8 upscaled)

Dialog filter matches `ram_map.md` (palette nibble F, glyph indices in 1..0xAE).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DUMP_DIR = ROOT / "translation_data" / "glyph_search"
OUT_DIR = ROOT / "translation_data" / "tile_id_export"
OUT_DIR.mkdir(parents=True, exist_ok=True)

RAM_BASE = 0x02000000
VRAM_BASE = 0x06000000
TILE_DATA_BASE = 0x0601C000
TILEMAP_BASE = 0x021BA000
TILES_W = 32
SCAN_H = 32
OUTPUT_ROWS = 24

PAL = [0, 48, 80, 112, 144, 160, 180, 200, 220, 232, 240, 248, 252, 253, 254, 255]


def read_tilemap(ram: bytes, base_addr: int, tiles_w: int, scan_h: int) -> list[int]:
    off = base_addr - RAM_BASE
    raw = ram[off : off + tiles_w * scan_h * 2]
    return [raw[i * 2] | (raw[i * 2 + 1] << 8) for i in range(tiles_w * scan_h)]


def get_tile(vram: bytes, tile_id: int) -> bytes:
    td_off = TILE_DATA_BASE - VRAM_BASE
    o = td_off + tile_id * 32
    return vram[o : o + 32]


def _col_has_visible(
    entries: list[int], vram: bytes, tiles_w: int, scan_h: int, cx: int
) -> bool:
    td_off = TILE_DATA_BASE - VRAM_BASE
    for cy in range(scan_h):
        e = entries[cy * tiles_w + cx]
        tid = e & 0x3FF
        if e == 0 or tid == 0:
            continue
        if any(b != 0 for b in vram[td_off + tid * 32 : td_off + (tid + 1) * 32]):
            return True
    return False


def detect_wrap_shift_vram(
    entries: list[int], vram: bytes, tiles_w: int, scan_h: int
) -> int:
    col_has = [_col_has_visible(entries, vram, tiles_w, scan_h, cx) for cx in range(tiles_w)]
    best_gap_len, best_gap_end = 0, 0
    extended = col_has + col_has
    i = 0
    while i < tiles_w * 2:
        if not extended[i]:
            j = i
            while j < tiles_w * 2 and not extended[j]:
                j += 1
            if (j - i) > best_gap_len:
                best_gap_len = j - i
                best_gap_end = j % tiles_w
            i = j
        else:
            i += 1
    return best_gap_end if best_gap_len >= 2 else 0


def layout_params(entries: list[int], vram: bytes, tiles_w: int, scan_h: int, out_rows: int):
    shift = detect_wrap_shift_vram(entries, vram, tiles_w, scan_h)
    half_w = (tiles_w - shift) % tiles_w
    MIN_CELLS = 2
    row_visible = [0] * scan_h
    td_off = TILE_DATA_BASE - VRAM_BASE
    for visual_cy in range(scan_h):
        for visual_cx in range(tiles_w):
            cx = (visual_cx + shift) % tiles_w
            src_cy = visual_cy - 1 if visual_cx < half_w else visual_cy
            if src_cy < 0 or src_cy >= scan_h:
                continue
            e = entries[src_cy * tiles_w + cx]
            tid = e & 0x3FF
            if e == 0 or tid == 0:
                continue
            if any(b != 0 for b in vram[td_off + tid * 32 : td_off + (tid + 1) * 32]):
                row_visible[visual_cy] += 1
    min_row = scan_h
    for r in range(scan_h):
        if row_visible[r] >= MIN_CELLS:
            if r < min_row:
                min_row = r
    target_top = max(0, out_rows - 10)
    v_shift = min_row - target_top if min_row < scan_h else 0
    return shift, half_w, v_shift


def md32(b: bytes) -> str:
    return hashlib.md5(b).hexdigest()


def export_sample(n: int, ram: bytes, vram: bytes) -> dict:
    entries = read_tilemap(ram, TILEMAP_BASE, TILES_W, SCAN_H)
    shift, half_w, v_shift = layout_params(entries, vram, TILES_W, SCAN_H, OUTPUT_ROWS)
    td_off = TILE_DATA_BASE - VRAM_BASE

    used: dict[int, bytes] = {}
    conflicts: list[dict] = []

    for cy in range(SCAN_H):
        for cx in range(TILES_W):
            e = entries[cy * TILES_W + cx]
            tid = e & 0x3FF
            if e == 0 or tid == 0:
                continue
            raw = vram[td_off + tid * 32 : td_off + (tid + 1) * 32]
            if tid in used and used[tid] != raw:
                conflicts.append({"tile_id": tid})
            elif tid not in used:
                used[tid] = raw

    dialog_order: list[dict] = []
    for output_cy in range(OUTPUT_ROWS):
        visual_cy = output_cy + v_shift
        if visual_cy < 0 or visual_cy >= SCAN_H:
            continue
        for visual_cx in range(TILES_W):
            cx = (visual_cx + shift) % TILES_W
            src_cy = visual_cy - 1 if visual_cx < half_w else visual_cy
            if src_cy < 0 or src_cy >= SCAN_H:
                continue
            e = entries[src_cy * TILES_W + cx]
            tid = e & 0x3FF
            pal = (e >> 12) & 0xF
            if pal != 0xF or not (1 <= tid <= 0xAE):
                continue
            raw = vram[td_off + tid * 32 : td_off + (tid + 1) * 32]
            if not any(b != 0 for b in raw):
                continue
            dialog_order.append(
                {
                    "screen_col": visual_cx,
                    "screen_row": output_cy,
                    "tile_id": tid,
                    "entry_hex": f"0x{e:04X}",
                }
            )

    tiles_meta = {
        str(tid): {"md5": md32(blob), "nonzero_bytes": sum(1 for b in blob if b != 0)}
        for tid, blob in sorted(used.items())
    }

    return {
        "sample": n,
        "tilemap_base": f"0x{TILEMAP_BASE:08X}",
        "wrap_shift": shift,
        "half_w": half_w,
        "v_shift": v_shift,
        "unique_tile_count": len(used),
        "id_conflicts": len(conflicts),
        "tiles": tiles_meta,
        "dialog_sequence": dialog_order,
    }


def save_atlas(used: dict[int, bytes], path: Path, scale: int = 3, cols: int = 16) -> None:
    try:
        from PIL import Image
    except ImportError:
        return
    ids = sorted(used.keys())
    rows = (len(ids) + cols - 1) // cols
    img = Image.new("L", (cols * 8 * scale, rows * 8 * scale), 0)
    px = img.load()
    for i, tid in enumerate(ids):
        tbytes = used[tid]
        r, c = i // cols, i % cols
        for y in range(8):
            row = tbytes[y * 4 : (y + 1) * 4]
            for j, b in enumerate(row):
                lo, hi = b & 0xF, (b >> 4) & 0xF
                for sy in range(scale):
                    for sx in range(scale):
                        x0 = (c * 8 + j * 2) * scale + sx
                        x1 = (c * 8 + j * 2 + 1) * scale + sx
                        yy = (r * 8 + y) * scale + sy
                        px[x0, yy] = PAL[lo]
                        px[x1, yy] = PAL[hi]
    img.save(path)


def rebuild_used_from_ram_vram(ram: bytes, vram: bytes) -> dict[int, bytes]:
    entries = read_tilemap(ram, TILEMAP_BASE, TILES_W, SCAN_H)
    td_off = TILE_DATA_BASE - VRAM_BASE
    used: dict[int, bytes] = {}
    for cy in range(SCAN_H):
        for cx in range(TILES_W):
            e = entries[cy * TILES_W + cx]
            tid = e & 0x3FF
            if e == 0 or tid == 0:
                continue
            raw = vram[td_off + tid * 32 : td_off + (tid + 1) * 32]
            if tid not in used:
                used[tid] = raw
            elif used[tid] != raw:
                pass
    return used


def main() -> int:
    summary_lines = ["| sample | unique_ids | dialog_cells | conflicts |", "|--------|-----------:|-------------:|----------:|"]

    for n in range(1, 14):
        ram_path = DUMP_DIR / f"sample_{n:02d}_main_4mb.bin"
        vram_path = DUMP_DIR / f"sample_{n:02d}_vram_4mb.bin"
        if not ram_path.exists() or not vram_path.exists():
            print(f"sample_{n:02d}: skip (missing ram/vram)")
            continue
        ram = ram_path.read_bytes()
        vram = vram_path.read_bytes()
        data = export_sample(n, ram, vram)
        used = rebuild_used_from_ram_vram(ram, vram)

        out_json = OUT_DIR / f"sample_{n:02d}.json"
        out_json.write_text(json.dumps(data, indent=2), encoding="utf-8")
        save_atlas(used, OUT_DIR / f"sample_{n:02d}_atlas.png")

        summary_lines.append(
            f"| {n:02d} | {data['unique_tile_count']} | {len(data['dialog_sequence'])} | {data['id_conflicts']} |"
        )
        print(
            f"sample_{n:02d}: unique={data['unique_tile_count']} dialog_cells={len(data['dialog_sequence'])}"
        )

    (OUT_DIR / "_export_summary.md").write_text("\n".join(summary_lines) + "\n", encoding="utf-8")

    # Merged dialog tile order for cross-reference with script bytecode (t9).
    merge_lines = ["sample\tindex\ttile_id\tentry_hex\tscreen_row\tscreen_col"]
    for n in range(1, 14):
        js = OUT_DIR / f"sample_{n:02d}.json"
        if not js.exists():
            continue
        data = json.loads(js.read_text(encoding="utf-8"))
        for i, cell in enumerate(data.get("dialog_sequence", [])):
            merge_lines.append(
                f"{n:02d}\t{i}\t{cell['tile_id']}\t{cell['entry_hex']}\t"
                f"{cell['screen_row']}\t{cell['screen_col']}"
            )
    (OUT_DIR / "dialog_tile_streams.tsv").write_text("\n".join(merge_lines) + "\n", encoding="utf-8")

    md5_map: dict[str, list[str]] = {}
    for n in range(1, 14):
        js = OUT_DIR / f"sample_{n:02d}.json"
        if not js.exists():
            continue
        data = json.loads(js.read_text(encoding="utf-8"))
        for tid_s, meta in data.get("tiles", {}).items():
            m = meta["md5"]
            md5_map.setdefault(m, []).append(f"s{n:02d}:id{tid_s}")
    cl_lines = ["md5\tsample_tile_ids"]
    for m, refs in sorted(md5_map.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        cl_lines.append(f"{m}\t{','.join(sorted(refs))}")
    (OUT_DIR / "tile_bitmap_clusters.tsv").write_text("\n".join(cl_lines) + "\n", encoding="utf-8")

    print(f"Wrote {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
