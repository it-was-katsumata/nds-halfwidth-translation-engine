"""Auto-identify 1BPP glyphs: detect blanks and generate a transcription HTML tool.

Two outputs:
  1. translation_data/encoding_gaps_auto_id_batch.tsv  -- blank glyph auto-IDs
  2. translation_data/transcription_tool.html          -- interactive HTML for all 2048
     with-idx glyphs. Renders each glyph on a <canvas> at 6x scale from embedded
     raw 1BPP bytes (no padding artefacts). Shows script context from
     bp_fn_hits_nogba/script_messages.tsv where available.

Font geometry:
  - 1BPP RAM: 2560 glyphs at 0x0206A276, 12 bytes each (8x12 pixels, row-major,
    bit 7 = leftmost pixel)
  - 20 pages (0x90-0xA3) x 128 cells (0x10-0x8F) = 2560 total
  - Script engine uses pages 0x90-0x9F (16 pages = 2048 addressable glyphs)
  - idx formula: (page - 0x90) * 128 + (cell - 0x10)

Usage:
  python src/auto_identify_glyphs.py
  python src/auto_identify_glyphs.py --mram translation_data/glyph_search/sample_01_main_4mb.bin
  python src/auto_identify_glyphs.py --no-html
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT_SCRIPT = Path(__file__).resolve().parents[1]
COLS = 32
TILE_PX = 28
GLYPH_BYTES = 12
GLYPH_RAM_VA = 0x0206A276
ARM_BASE = 0x02000000
TOTAL_GLYPHS_IN_SHEET = 2560  # 20 pages x 128 cells


def find_project_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "translation_data" / "encoding_inferred.tsv").is_file():
            return p
    return start


PROJECT = find_project_root(ROOT_SCRIPT)
TEXT_DUMPS = PROJECT / "translation_data"
DEFAULT_PNG = TEXT_DUMPS / "ynaj_1bpp_font.png"
DEFAULT_MRAM = TEXT_DUMPS / "paired_dumps" / "main_ram_4mb.bin"
FULL_COVERAGE = TEXT_DUMPS / "encoding_full_coverage.tsv"
SCRIPT_MESSAGES = TEXT_DUMPS / "bp_fn_hits_nogba" / "script_messages.tsv"
OUT_BATCH = TEXT_DUMPS / "encoding_gaps_auto_id_batch.tsv"
OUT_HTML = TEXT_DUMPS / "transcription_tool.html"
NOISE_CHARS = {"[unused]", "[pad/noise]", "[noise]"}


# ---------------------------------------------------------------------------
# TSV loaders
# ---------------------------------------------------------------------------

def load_tsv(path: Path) -> list[dict]:
    rows: list[dict] = []
    with path.open(encoding="utf-8") as fh:
        header = None
        for line in fh:
            line = line.rstrip("\n")
            if not line.strip() or line.startswith("#"):
                continue
            parts = line.split("\t")
            if header is None:
                header = parts
                continue
            rows.append(dict(zip(header, parts)))
    return rows


def load_all_with_idx(path: Path) -> list[dict]:
    """Return all encoding_full_coverage rows that have idx_1bpp_2560, excl. noise."""
    rows = load_tsv(path)
    result: list[dict] = []
    for row in rows:
        idx_str = row.get("idx_1bpp_2560", "").strip()
        if not idx_str:
            continue
        char = row.get("char", "?").strip()
        if char in NOISE_CHARS or char == "[2-byte lead; pair with 0x00-0xFF]":
            continue
        row["_resolved"] = char != "?"
        try:
            row["_freq"] = int(row.get("script_digraph_freq", "0") or "0")
        except ValueError:
            row["_freq"] = 0
        result.append(row)
    # Sort ascending by idx_1bpp_2560 (= cells in script-order: 0x90.0x10 ... 0x9F.0x8F).
    def _idx_key(r: dict) -> int:
        try:
            return int(r.get("idx_1bpp_2560", "0"))
        except ValueError:
            return 0
    result.sort(key=_idx_key)
    return result


def build_enc_dict(rows: list[dict]) -> dict[str, str]:
    """Build token-key -> char dict for context resolution.
    Token keys: 'g:XXYY' for two-byte, 'r:XX' for single-byte.
    """
    enc: dict[str, str] = {}
    for row in rows:
        code = row.get("code", "")
        char = row.get("char", "?")
        if char == "?" or not code.startswith("0x"):
            continue
        parts = code.split(".")
        if len(parts) == 2:
            key = "g:%02x%02x" % (int(parts[0], 16), int(parts[1], 16))
        else:
            key = "r:%02x" % int(parts[0], 16)
        enc[key] = char
    return enc


# ---------------------------------------------------------------------------
# Raw glyph bytes from 4MB dump
# ---------------------------------------------------------------------------

def load_raw_glyph_bytes(mram_path: Path) -> bytes | None:
    """Read 30,720 raw 1BPP bytes (2560 glyphs x 12 bytes) from a 4MB dump."""
    if not mram_path.is_file():
        return None
    data = mram_path.read_bytes()
    off = GLYPH_RAM_VA - ARM_BASE
    need = TOTAL_GLYPHS_IN_SHEET * GLYPH_BYTES
    if off < 0 or off + need > len(data):
        return None
    return data[off: off + need]


# Dialog-font layout derived from Translate_Script_To_TileIndices /
# FUN_02025e34 (Ghidra 0x02029CB4 / 0x02025E34).
# Group A (kana): base 0x0206A276, 6w x 12h, 12 bytes/glyph, 256 glyphs
#   pages 0x90 (offset 0) and 0x91 (offset 1536); single-byte 0x10-0x8F
#   aliases page 0x90 cells 0..127.
# Group B (kanji): base 0x0206A8F4, 12w x 12h, 24 bytes/glyph, 1792 glyphs
#   pages 0x92 (offset 0) through 0x9F (offset 13).
DIALOG_FONT_A_VA   = 0x0206A276
DIALOG_FONT_B_VA   = 0x0206A8F4
DIALOG_FONT_A_LEN  = 2 * 128 * 12     # 3072 bytes
DIALOG_FONT_B_LEN  = 14 * 128 * 24    # 43008 bytes


def load_dialog_font_bytes(mram_path: Path) -> tuple[bytes | None, bytes | None]:
    """Return (group_A_bytes, group_B_bytes) for the dialog renderer fonts."""
    if not mram_path.is_file():
        return None, None
    data = mram_path.read_bytes()
    off_a = DIALOG_FONT_A_VA - ARM_BASE
    off_b = DIALOG_FONT_B_VA - ARM_BASE
    a = data[off_a: off_a + DIALOG_FONT_A_LEN] if off_a + DIALOG_FONT_A_LEN <= len(data) else None
    b = data[off_b: off_b + DIALOG_FONT_B_LEN] if off_b + DIALOG_FONT_B_LEN <= len(data) else None
    return a, b


def extract_raw_from_png(png_path: Path) -> bytes | None:
    """Fall-back: reconstruct raw 1BPP bytes from the sprite sheet PNG.
    Each 28x28 cell -> 16x24 inner pixels -> 8x12 raw bits.
    """
    try:
        from PIL import Image
        img = Image.open(png_path).convert("L")
    except (ImportError, Exception):
        return None
    raw = bytearray(TOTAL_GLYPHS_IN_SHEET * GLYPH_BYTES)
    for idx in range(TOTAL_GLYPHS_IN_SHEET):
        col = idx % COLS
        row = idx // COLS
        # Cell is 28x28; glyph pixels start at (col*28+6, row*28+2) at 2x
        # ie. in the 28x28 cell, glyph occupies cols 6-21 (16px) rows 2-25 (24px)
        cx, cy = col * TILE_PX, row * TILE_PX
        for y in range(12):
            byte = 0
            for x in range(8):
                # pixel at (cx+6+x*2, cy+2+y*2) in the PNG
                px = img.getpixel((cx + 6 + x * 2, cy + 2 + y * 2))
                if px > 128:
                    byte |= (0x80 >> x)
            raw[idx * GLYPH_BYTES + y] = byte
    return bytes(raw)


# ---------------------------------------------------------------------------
# Script context builder
# ---------------------------------------------------------------------------

def build_context_map(
    tsv_path: Path,
    rows: list[dict],
    enc: dict[str, str],
    window: int = 4,
    top_n: int = 5,
) -> dict[str, list[str]]:
    """Return {code: [context_string, ...]} for each glyph from script_messages.tsv.

    Context strings have the target position marked as '◆' so the user can see
    the character in context. Other unknown characters show as '□'.
    """
    if not tsv_path.is_file():
        return {}

    lines = tsv_path.read_text(encoding="utf-8").splitlines()
    header = lines[0].split("\t")
    tok_idx = header.index("tokens_compact")

    # Build code -> token-key lookup
    code_to_key: dict[str, str] = {}
    for row in rows:
        code = row.get("code", "")
        parts = code.split(".")
        if len(parts) == 2:
            key = "g:%02x%02x" % (int(parts[0], 16), int(parts[1], 16))
        else:
            key = "r:%02x" % int(parts[0], 16)
        code_to_key[code] = key

    all_keys = set(code_to_key.values())

    def resolve_tok(tok: str, target_key: str) -> str:
        tl = tok.lower()
        if tl == target_key:
            return "◆"
        v = enc.get(tl)
        if v and v != "?":
            # Trim long state-dependent chars
            v2 = v.split(" [")[0].split(" or ")[0]
            return v2[:2]
        if tl in ("eom", "lf"):
            return ""
        if tl.startswith("cmd_") or tl.startswith("meta_"):
            return ""
        return "□"

    hit_counters: dict[str, Counter] = {key: Counter() for key in all_keys}

    for line in lines[1:]:
        parts = line.split("\t")
        if len(parts) <= tok_idx:
            continue
        tokens = parts[tok_idx].split()
        for i, tok in enumerate(tokens):
            tl = tok.lower()
            if tl not in all_keys:
                continue
            w = tokens[max(0, i - window): i + window + 1]
            ctx = "".join(resolve_tok(t, tl) for t in w)
            ctx = ctx.strip()
            if ctx and ctx != "◆":
                hit_counters[tl][ctx] += 1

    # Invert back to code -> contexts
    result: dict[str, list[str]] = {}
    for code, key in code_to_key.items():
        top = [ctx for ctx, _ in hit_counters[key].most_common(top_n)]
        if top:
            result[code] = top
    return result


# ---------------------------------------------------------------------------
# Blank detection
# ---------------------------------------------------------------------------

def is_blank_idx(raw_bytes: bytes, idx: int) -> bool:
    """LEGACY check on the flat 1BPP region — kept for backwards compat but no
    longer used for blank auto-tagging because it false-positives on group-B
    (kanji) cells which live at a different RAM address with 24-byte stride."""
    off = idx * GLYPH_BYTES
    return all(b == 0 for b in raw_bytes[off: off + GLYPH_BYTES])


def is_blank_dialog_cell(dlg_a: bytes | None, dlg_b: bytes | None,
                          page: int, cell: int) -> bool:
    """Group-aware blank detection that reads from the actual dialog font region.

    Pages 0x90/0x91 + single-byte 0x10-0x8F use group A (12 bytes/glyph at base
    0x0206A276). Pages 0x92-0x9F use group B (24 bytes/glyph at base 0x0206A8F4).
    Returns True only if the cell really is empty in the renderer's source data.
    """
    if 0x90 <= page <= 0x91 and dlg_a:
        off = (page - 0x90) * 1536 + (cell - 0x10) * 12
        return all(b == 0 for b in dlg_a[off: off + 12])
    if 0x92 <= page <= 0x9F and dlg_b:
        off = (page - 0x92) * 3072 + (cell - 0x10) * 24
        return all(b == 0 for b in dlg_b[off: off + 24])
    return False  # don't auto-tag if we can't verify


# ---------------------------------------------------------------------------
# HTML builder
# ---------------------------------------------------------------------------

def build_html(
    glyph_entries: list[dict],
    raw_b64: str | None,
    context_map: dict[str, list[str]],
    atlas_full: dict[str, int] | None = None,
    atlas_hw:   dict[str, int] | None = None,
    atlas_meta: dict | None = None,
    dlg_a_b64:  str | None = None,
    dlg_b_b64:  str | None = None,
    candidates: dict[str, list[tuple[str, int]]] | None = None,
) -> str:
    # Embed context map (JSON)
    context_json = json.dumps(context_map, ensure_ascii=False)

    # Clean glyph entries for embedding (strip internal _ keys)
    clean = [{k: v for k, v in r.items() if not k.startswith("_")} for r in glyph_entries]
    glyphs_json = json.dumps(clean, ensure_ascii=False)

    raw_b64_js = f'"{raw_b64}"' if raw_b64 else "null"
    dlg_a_js   = f'"{dlg_a_b64}"' if dlg_a_b64 else "null"
    dlg_b_js   = f'"{dlg_b_b64}"' if dlg_b_b64 else "null"
    fallback_img = "ynaj_1bpp_font.png"
    cand_json = json.dumps(candidates or {}, ensure_ascii=False)
    atlas_full_json = json.dumps(atlas_full or {}, ensure_ascii=False)
    atlas_hw_json   = json.dumps(atlas_hw   or {}, ensure_ascii=False)
    atlas_meta_json = json.dumps(atlas_meta or {
        "sheet_cols": 32, "cell_w": 16, "cell_h": 16,
        "hw_cell_w": 8, "hw_cell_h": 16,
    }, ensure_ascii=False)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Glyph Transcription Tool</title>
<style>
  :root {{
    --bg:#1a1a1a; --fg:#e0e0e0; --card:#252525; --border:#444;
    --accent:#4ea8de; --done-border:#4a9a4a; --pre-border:#9a7a1a;
    --skip-border:#9a4a4a;
  }}
  * {{ box-sizing:border-box; margin:0; padding:0; }}
  body {{ background:var(--bg); color:var(--fg); font:13px/1.4 system-ui,sans-serif; padding:10px; }}
  h1 {{ font-size:1.05rem; margin-bottom:4px; }}
  .legend {{ font-size:11px; color:#888; margin-bottom:8px; max-width:80em; }}
  .controls {{ display:flex; gap:6px; flex-wrap:wrap; align-items:center; margin-bottom:8px; }}
  button {{ padding:5px 10px; background:#333; border:1px solid var(--border); color:var(--fg); cursor:pointer; border-radius:3px; font-size:12px; }}
  button:hover {{ background:#444; }}
  button.primary {{ background:#1d4e89; border-color:var(--accent); }}
  #stats {{ font-size:11px; color:#aaa; }}
  #search {{ padding:4px 7px; background:#2a2a2a; border:1px solid var(--border); color:var(--fg); border-radius:3px; width:150px; font-size:12px; }}
  .filter-btns {{ display:flex; gap:3px; }}
  .fbtn {{ padding:3px 8px; font-size:11px; background:#333; border:1px solid var(--border); color:var(--fg); cursor:pointer; border-radius:3px; }}
  .fbtn.active {{ background:#1d4e89; border-color:var(--accent); }}
  .progress {{ height:3px; background:#333; border-radius:2px; margin-bottom:8px; }}
  .progress-bar {{ height:100%; background:var(--accent); border-radius:2px; transition:width 0.3s; }}
  .grid {{ display:flex; flex-wrap:wrap; gap:6px; }}
  .card {{
    background:var(--card); border:1px solid var(--border); border-radius:4px;
    padding:7px 7px 6px; width:160px;
    display:flex; flex-direction:column; align-items:center; gap:3px;
  }}
  .card.done    {{ border-color:var(--done-border); }}
  .card.prefilled {{ border-color:var(--pre-border); }}
  .card.skipped {{ border-color:var(--skip-border); opacity:0.7; }}
  canvas.glyph {{
    image-rendering: pixelated;
    display:block;
    border:1px solid #333;
    background:#000;
  }}
  canvas.glyph.kanji {{ width:84px; height:84px; }}
  canvas.glyph.kana  {{ width:42px; height:84px; }}
  canvas.glyph.legacy{{ width:48px; height:72px; }}
  .fallback-glyph {{
    width:56px; height:56px;
    image-rendering:pixelated;
    background-repeat:no-repeat;
    border:1px solid #555;
  }}
  .atlas-glyph {{
    image-rendering:pixelated;
    background-repeat:no-repeat;
    border:1px solid #2e6a2e;
    background-color:#000;
  }}
  .code {{ font:11px/1 ui-monospace,monospace; color:var(--accent); }}
  .meta {{ font-size:10px; color:#777; max-width:134px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
  .context-list {{ width:134px; }}
  .ctx-line {{
    font-size:11px; color:#bbb; font-family:system-ui,sans-serif;
    white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
    line-height:1.3;
  }}
  .ctx-line .tgt {{ color:#ff9; font-weight:bold; }}
  .cand-row {{ display:flex; flex-wrap:wrap; gap:2px; max-width:160px; justify-content:center; }}
  .cand-btn {{
    font-size:14px; padding:1px 4px; min-width:18px; line-height:1.1;
    background:#1a2a3a; border:1px solid #2a4060; color:#cfe; cursor:pointer; border-radius:2px;
    font-family:"Yu Gothic","MS Gothic",sans-serif;
  }}
  .cand-btn:hover {{ filter:brightness(1.4); }}
  .cand-btn.sharp {{ outline:1.5px solid #6a3; }}
  /* Category colours (Unicode block) */
  .cat-hira  {{ background:#3a1a2a; border-color:#7a3a55; color:#ffc8e0; }}
  .cat-kata  {{ background:#3a2a1a; border-color:#8a6a3a; color:#ffe0a8; }}
  .cat-kanji {{ background:#1a2a3a; border-color:#3a5a8a; color:#a8d0ff; }}
  .cat-ascii {{ background:#2a2a2a; border-color:#555;     color:#ddd;    }}
  .cat-punct {{ background:#252035; border-color:#5a4080; color:#d8c8ff; }}
  /* Tiny legend chip in the controls bar */
  .cat-legend {{ display:inline-flex; gap:4px; margin-left:6px; align-items:center; font-size:10px; color:#888; }}
  .cat-legend span {{ padding:1px 5px; border-radius:2px; font-family:"Yu Gothic","MS Gothic",sans-serif; }}
  input.char-in {{
    width:56px; font-size:18px; text-align:center;
    background:#1a1a1a; border:1px solid var(--border); color:var(--fg);
    border-radius:3px; padding:2px;
  }}
  input.char-in:focus {{ outline:2px solid var(--accent); border-color:var(--accent); }}
  .row-btns {{ display:flex; gap:3px; }}
  .btn-ok  {{ padding:2px 8px; font-size:12px; background:#1a5a1a; border:1px solid #3a8a3a; color:#bfb; cursor:pointer; border-radius:3px; }}
  .btn-ok:hover  {{ background:#2a6a2a; }}
  .btn-skip {{ padding:2px 8px; font-size:12px; background:#5a1a1a; border:1px solid #8a3a3a; color:#fbb; cursor:pointer; border-radius:3px; }}
  .btn-skip:hover {{ background:#6a2a2a; }}
  #export-area {{ margin-top:10px; display:none; }}
  textarea#tsv-out {{ width:100%; height:200px; background:#111; color:#0f0; font:11px/1.5 ui-monospace,monospace; border:1px solid var(--border); padding:8px; }}
</style>
</head>
<body>
<h1>Glyph Transcription Tool</h1>
<p class="legend">
  All 2048 glyphs with a 1BPP index rendered from raw bitmap data.
  <span style="color:var(--pre-border)">■</span> Gold = pre-filled from encoding table &nbsp;
  <span style="color:var(--done-border)">■</span> Green = user-confirmed &nbsp;
  <span style="color:#888">■</span> Grey = unknown.
  Context lines show surrounding script characters; <span style="color:#ff9">◆</span> marks the target glyph.
  Press <kbd>Enter</kbd> to confirm and advance to next unknown.
</p>
<div class="controls">
  <button class="primary" onclick="exportTSV()">Export TSV</button>
  <button onclick="clearAll()">Clear Progress</button>
  <input id="search" type="text" placeholder="Search code or char…" oninput="renderGrid()" />
  <div class="filter-btns">
    <button class="fbtn active" id="fb-all"  onclick="setFilter('all')">All</button>
    <button class="fbtn"        id="fb-todo" onclick="setFilter('todo')">Unknown</button>
    <button class="fbtn"        id="fb-pre"  onclick="setFilter('pre')">Pre-filled</button>
    <button class="fbtn"        id="fb-done" onclick="setFilter('done')">Confirmed</button>
    <button class="fbtn"        id="fb-skip" onclick="setFilter('skip')">Skipped</button>
  </div>
  <span id="stats"></span>
  <span class="cat-legend">
    <span class="cat-hira">あ</span>hira
    <span class="cat-kata">ア</span>kata
    <span class="cat-kanji">字</span>kanji
    <span class="cat-ascii">A</span>ascii
    <span class="cat-punct">？</span>other
  </span>
</div>
<div class="progress"><div class="progress-bar" id="prog-bar"></div></div>
<div class="grid" id="grid"></div>
<div id="export-area">
  <h2 style="font-size:.9rem;margin-bottom:4px;">Batch TSV — new user-confirmed entries</h2>
  <textarea id="tsv-out" readonly></textarea>
  <p class="legend" style="margin-top:4px;">
    Run: <code>python src/append_encoding_inferred_batch.py translation_data/encoding_gaps_auto_id_batch.tsv</code>
  </p>
</div>

<script>
const GLYPHS   = {glyphs_json};
const CONTEXT  = {context_json};
const RAW_B64  = {raw_b64_js};
const DLG_A_B64 = {dlg_a_js};   // group A: kana 6x12 (12 bytes/glyph)
const DLG_B_B64 = {dlg_b_js};   // group B: kanji 12x12 (24 bytes/glyph)
const FALLBACK_IMG = "{fallback_img}";
const ATLAS_FULL = {atlas_full_json};   // code -> idx in ynaj_glyph_atlas.png
const ATLAS_HW   = {atlas_hw_json};     // code -> idx in ynaj_glyph_atlas_hw.png
const ATLAS_META = {atlas_meta_json};
const ATLAS_FW_IMG = "ynaj_glyph_atlas.png";
const ATLAS_HW_IMG = "ynaj_glyph_atlas_hw.png";
const ATLAS_DISPLAY = 80;
const COLS = 32, TILE_PX = 28, GLYPH_BYTES = 12;
const CANDIDATES = {cand_json};   // code -> [[char, dist], ...]

// Dialog-font constants (from Ghidra: FUN_02025E34)
const A_W = 6,  A_H = 12, A_STRIDE = 12;     // kana
const B_W = 12, B_H = 12, B_STRIDE = 24;     // kanji
const A_PAGE_STRIDE = 128 * A_STRIDE;        // 1536
const B_PAGE_STRIDE = 128 * B_STRIDE;        // 3072

function _b64ToBytes(s) {{
  if (!s) return null;
  const bin = atob(s);
  const a = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) a[i] = bin.charCodeAt(i);
  return a;
}}
const RAW_BYTES = _b64ToBytes(RAW_B64);     // legacy 8x12 sheet (kept for fallback)
const DLG_A     = _b64ToBytes(DLG_A_B64);   // 3072 bytes
const DLG_B     = _b64ToBytes(DLG_B_B64);   // 43008 bytes

// Parse a code string like "0x92.0x30" or "0x14" into (page, cell). Returns
// {{group:'A'|'B', pageIdx, cellIdx}} or null.
/** Categorise a single character by its Unicode block. */
function categorize(ch) {{
  if (!ch) return '';
  const cp = ch.codePointAt(0);
  if (cp >= 0x3041 && cp <= 0x3096) return 'cat-hira';
  if ((cp >= 0x30A1 && cp <= 0x30FB) || (cp >= 0xFF61 && cp <= 0xFF9F)) return 'cat-kata';
  if (cp >= 0x4E00 && cp <= 0x9FFF) return 'cat-kanji';
  if (cp >= 0x0021 && cp <= 0x007E) return 'cat-ascii';
  if (cp >= 0xFF01 && cp <= 0xFF5E) return 'cat-ascii';
  return 'cat-punct';
}}

function classify(code) {{
  const parts = code.split('.');
  if (parts.length === 1) {{
    const b = parseInt(parts[0], 16);
    if (b >= 0x10 && b <= 0x8F) return {{group:'A', pageIdx:0, cellIdx: b - 0x10}};
    return null;
  }}
  const p = parseInt(parts[0], 16), c = parseInt(parts[1], 16);
  if (c < 0x10 || c > 0x8F) return null;
  if (p === 0x90 || p === 0x91) return {{group:'A', pageIdx: p - 0x90, cellIdx: c - 0x10}};
  if (p >= 0x92 && p <= 0x9F)   return {{group:'B', pageIdx: p - 0x92, cellIdx: c - 0x10}};
  return null;
}}

// ---------------------------------------------------------------------------
// State helpers
// ---------------------------------------------------------------------------
const stateKey = code => 'glyph_' + code;
const getState = code => JSON.parse(localStorage.getItem(stateKey(code)) || 'null');
const setState = (code, obj) => localStorage.setItem(stateKey(code), JSON.stringify(obj));

function effectiveChar(g) {{
  const s = getState(g.code);
  if (s && !s.skip && s.char && s.char !== '?') return s.char;
  return (g.char && g.char !== '?') ? g.char : null;
}}
function isUserConfirmed(g) {{
  const s = getState(g.code);
  return !!(s && !s.skip && s.char && s.char !== '?');
}}
function isPrefilled(g) {{
  return !isUserConfirmed(g) && g.char && g.char !== '?';
}}

// ---------------------------------------------------------------------------
// Glyph rendering
// ---------------------------------------------------------------------------
function renderDialogGlyph(canvas, code) {{
  /* Render a glyph at its real dialog-renderer dimensions. Returns true if
     drawn, false if no data was available (fall back to legacy renderer). */
  const cls = classify(code);
  if (!cls) return false;
  const isB = cls.group === 'B';
  const src = isB ? DLG_B : DLG_A;
  if (!src) return false;
  const w = isB ? B_W : A_W, h = isB ? B_H : A_H;
  const stride = isB ? B_STRIDE : A_STRIDE;
  const pageStride = isB ? B_PAGE_STRIDE : A_PAGE_STRIDE;
  const off = cls.pageIdx * pageStride + cls.cellIdx * stride;
  const SCALE = 7;
  canvas.width  = w * SCALE;
  canvas.height = h * SCALE;
  canvas.className = 'glyph ' + (isB ? 'kanji' : 'kana');
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#000';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = '#fff';
  if (isB) {{
    // 2 bytes per row big-endian, top 12 bits
    for (let y = 0; y < h; y++) {{
      const word = (src[off + y*2] << 8) | src[off + y*2 + 1];
      for (let x = 0; x < w; x++) {{
        if (word & (0x8000 >> x)) ctx.fillRect(x*SCALE, y*SCALE, SCALE, SCALE);
      }}
    }}
  }} else {{
    // 1 byte per row, top 6 bits
    for (let y = 0; y < h; y++) {{
      const b = src[off + y];
      for (let x = 0; x < w; x++) {{
        if (b & (0x80 >> x)) ctx.fillRect(x*SCALE, y*SCALE, SCALE, SCALE);
      }}
    }}
  }}
  return true;
}}

// Legacy 8x12 renderer (used only if dialog font bytes are unavailable)
function renderLegacyCanvas(canvas, idx) {{
  const SCALE = 6;
  canvas.width  = 8 * SCALE;
  canvas.height = 12 * SCALE;
  canvas.className = 'glyph legacy';
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#000';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  if (!RAW_BYTES) return;
  ctx.fillStyle = '#fff';
  const base = idx * GLYPH_BYTES;
  for (let y = 0; y < 12; y++) {{
    const b = RAW_BYTES[base + y];
    if (!b) continue;
    for (let x = 0; x < 8; x++) {{
      if (b & (0x80 >> x)) ctx.fillRect(x * SCALE, y * SCALE, SCALE, SCALE);
    }}
  }}
}}

function makeFallbackDiv(idx) {{
  const d = document.createElement('div');
  d.className = 'fallback-glyph';
  const col = idx % COLS, row = Math.floor(idx / COLS);
  d.style.cssText =
    `background-image:url('${{FALLBACK_IMG}}');` +
    `background-position:-${{col*TILE_PX*2}}px -${{row*TILE_PX*2}}px;` +
    `background-size:${{896*2}}px ${{2240*2}}px;`;
  return d;
}}

/** 4bpp atlas slice — clearer than 1BPP for kanji. Returns null if code not in atlas. */
function makeAtlasDiv(code) {{
  const fwIdx = ATLAS_FULL[code];
  if (fwIdx !== undefined) {{
    const cw = ATLAS_META.cell_w, ch = ATLAS_META.cell_h;
    const cols = ATLAS_META.sheet_cols;
    const col = fwIdx % cols, row = Math.floor(fwIdx / cols);
    const sc = ATLAS_DISPLAY / cw;
    const sheetW = cols * cw * sc;
    // sheet height is unbounded but fixed by total cells (2560/cols rows)
    const sheetH = Math.ceil(2560 / cols) * ch * sc;
    const d = document.createElement('div');
    d.className = 'atlas-glyph';
    d.title = `4bpp atlas idx=${{fwIdx}}`;
    d.style.cssText =
      `width:${{ATLAS_DISPLAY}}px;height:${{ATLAS_DISPLAY}}px;` +
      `background-image:url('${{ATLAS_FW_IMG}}');` +
      `background-size:${{sheetW}}px ${{sheetH}}px;` +
      `background-position:-${{col*ATLAS_DISPLAY}}px -${{row*ATLAS_DISPLAY}}px;`;
    return d;
  }}
  const hwIdx = ATLAS_HW[code];
  if (hwIdx !== undefined) {{
    const cw = ATLAS_META.hw_cell_w, ch = ATLAS_META.hw_cell_h;
    const cols = ATLAS_META.sheet_cols;
    const col = hwIdx % cols, row = Math.floor(hwIdx / cols);
    // half-width: scale so height matches ATLAS_DISPLAY, width is half
    const dispH = ATLAS_DISPLAY, dispW = ATLAS_DISPLAY / 2;
    const sc = dispH / ch;
    const sheetW = cols * cw * sc;
    const sheetH = Math.ceil(128 / cols) * ch * sc;
    const d = document.createElement('div');
    d.className = 'atlas-glyph';
    d.title = `4bpp atlas (half-width) idx=${{hwIdx}}`;
    d.style.cssText =
      `width:${{dispW}}px;height:${{dispH}}px;` +
      `background-image:url('${{ATLAS_HW_IMG}}');` +
      `background-size:${{sheetW}}px ${{sheetH}}px;` +
      `background-position:-${{col*dispW}}px -${{row*dispH}}px;`;
    return d;
  }}
  return null;
}}

// ---------------------------------------------------------------------------
// Context rendering
// ---------------------------------------------------------------------------
function makeContextDiv(code) {{
  const ctxLines = CONTEXT[code];
  if (!ctxLines || !ctxLines.length) return null;
  const div = document.createElement('div');
  div.className = 'context-list';
  const shown = ctxLines.slice(0, 3);
  for (const line of shown) {{
    const p = document.createElement('div');
    p.className = 'ctx-line';
    // Highlight ◆
    const parts = line.split('◆');
    for (let i = 0; i < parts.length; i++) {{
      if (i > 0) {{
        const span = document.createElement('span');
        span.className = 'tgt';
        span.textContent = '◆';
        p.appendChild(span);
      }}
      if (parts[i]) p.appendChild(document.createTextNode(parts[i]));
    }}
    div.appendChild(p);
  }}
  return div;
}}

// ---------------------------------------------------------------------------
// Card building
// ---------------------------------------------------------------------------
let filterMode = 'all';
const cards = {{}};

function cardClass(g) {{
  const s = getState(g.code);
  if (s && s.skip) return 'card skipped';
  if (isUserConfirmed(g)) return 'card done';
  if (isPrefilled(g)) return 'card prefilled';
  return 'card';
}}

function buildCard(g) {{
  const idx = parseInt(g.idx_1bpp_2560);
  const card = document.createElement('div');
  card.className = cardClass(g);
  card.id = 'card_' + g.code.replace(/\\./g,'_').replace(/0x/g,'');

  // Glyph visual:
  //   1) dialog-font renderer at correct dims (kana 6x12 / kanji 12x12) — covers all 2048
  //   2) 4bpp VRAM atlas if we captured this code (97 glyphs, real game pixels)
  //   3) legacy 8x12 1bpp fallback (only if dialog bytes missing)
  const cv = document.createElement('canvas');
  if (renderDialogGlyph(cv, g.code)) {{
    card.appendChild(cv);
  }} else {{
    const atlasDiv = makeAtlasDiv(g.code);
    if (atlasDiv) {{
      card.appendChild(atlasDiv);
    }} else if (RAW_BYTES) {{
      renderLegacyCanvas(cv, idx);
      card.appendChild(cv);
    }} else {{
      card.appendChild(makeFallbackDiv(idx));
    }}
  }}

  // Code
  const codeEl = document.createElement('div');
  codeEl.className = 'code';
  codeEl.textContent = g.code;
  card.appendChild(codeEl);

  // Meta (freq + source)
  const metaEl = document.createElement('div');
  metaEl.className = 'meta';
  const src = (g.source || '').replace('script_region_scan','scan').replace('inferred','inf');
  const conf = (g.confidence || '').replace('unmapped','?');
  metaEl.textContent = `freq:${{g.script_digraph_freq||0}} · ${{conf}} · ${{src}}`;
  metaEl.title = g.evidence || '';
  card.appendChild(metaEl);

  // Context
  const ctxDiv = makeContextDiv(g.code);
  if (ctxDiv) card.appendChild(ctxDiv);

  // Template-match candidates: clickable buttons that fill the input
  const cands = CANDIDATES[g.code];
  if (cands && cands.length && !isUserConfirmed(g)) {{
    const row = document.createElement('div');
    row.className = 'cand-row';
    const sharp = cands.length >= 2 && (cands[1][1] - cands[0][1]) >= 6;
    cands.slice(0, 10).forEach((pair, i) => {{
      const [ch, dist] = pair;
      const b = document.createElement('button');
      const cat = categorize(ch);
      const classes = ['cand-btn'];
      if (cat) classes.push(cat);
      if (i === 0 && sharp) classes.push('sharp');
      b.className = classes.join(' ');
      b.textContent = ch;
      b.title = `dist=${{dist}}  (${{cat ? cat.replace('cat-','') : '?'}})`;
      b.addEventListener('click', () => {{
        const inp = card.querySelector('input.char-in');
        if (inp) {{ inp.value = ch; inp.focus(); }}
      }});
      row.appendChild(b);
    }});
    card.appendChild(row);
  }}

  // Input
  const s = getState(g.code) || {{}};
  const prefillVal = (g.char && g.char !== '?') ? g.char : '';
  const userVal = (s.char && s.char !== '?') ? s.char : '';
  const displayVal = userVal || prefillVal;

  const inp = document.createElement('input');
  inp.className = 'char-in';
  inp.type = 'text';
  inp.maxLength = 2;
  inp.value = displayVal;
  inp.placeholder = '?';
  inp.setAttribute('data-code', g.code);
  if (prefillVal && !userVal) inp.title = `Pre-filled: ${{g.char}} (${{g.confidence}})`;

  inp.addEventListener('keydown', e => {{
    if (e.key !== 'Enter') return;
    e.preventDefault();
    const val = inp.value.trim();
    if (val) confirmChar(g.code, val, card, inp);
    // Advance to next unknown
    const allInps = [...document.querySelectorAll('input.char-in')];
    const myIdx = allInps.indexOf(inp);
    for (let i = myIdx + 1; i < allInps.length; i++) {{
      const nc = allInps[i].closest('.card');
      if (nc && !nc.classList.contains('done') && !nc.classList.contains('prefilled')) {{
        allInps[i].focus(); allInps[i].select(); break;
      }}
    }}
  }});
  card.appendChild(inp);

  // Buttons
  const rowBtns = document.createElement('div');
  rowBtns.className = 'row-btns';

  const btnOk = document.createElement('button');
  btnOk.className = 'btn-ok'; btnOk.textContent = '✓'; btnOk.title = 'Confirm';
  btnOk.addEventListener('click', () => {{ const v = inp.value.trim(); if (v) confirmChar(g.code, v, card, inp); }});

  const btnSkip = document.createElement('button');
  btnSkip.className = 'btn-skip'; btnSkip.textContent = '~'; btnSkip.title = 'Skip / uncertain';
  btnSkip.addEventListener('click', () => {{
    setState(g.code, {{ skip: true, char: inp.value.trim() || '?' }});
    card.className = 'card skipped';
    updateStats();
  }});

  rowBtns.appendChild(btnOk); rowBtns.appendChild(btnSkip);
  card.appendChild(rowBtns);
  return card;
}}

function confirmChar(code, char, card, inp) {{
  setState(code, {{ char, skip: false }});
  card.className = 'card done';
  inp.value = char;
  updateStats();
}}

// ---------------------------------------------------------------------------
// Filter / stats / render
// ---------------------------------------------------------------------------
function updateStats() {{
  let userDone = 0, prefilled = 0, skipped = 0, unknown = 0;
  GLYPHS.forEach(g => {{
    const s = getState(g.code);
    if (s && s.skip)     {{ skipped++;   return; }}
    if (isUserConfirmed(g)) {{ userDone++; return; }}
    if (g.char && g.char !== '?') {{ prefilled++; return; }}
    unknown++;
  }});
  document.getElementById('stats').textContent =
    `${{userDone}} confirmed · ${{prefilled}} pre-filled · ${{unknown}} unknown · ${{skipped}} skipped`;
  document.getElementById('prog-bar').style.width =
    ((userDone + prefilled) / GLYPHS.length * 100) + '%';
}}

function setFilter(mode) {{
  filterMode = mode;
  ['all','todo','pre','done','skip'].forEach(m => {{
    const el = document.getElementById('fb-' + m);
    if (el) el.classList.toggle('active', m === mode);
  }});
  renderGrid();
}}

function cardVisible(g) {{
  const q = document.getElementById('search').value.toLowerCase();
  if (q) {{
    const ch = effectiveChar(g) || '';
    if (!g.code.toLowerCase().includes(q) && !ch.includes(q)) return false;
  }}
  const s = getState(g.code);
  const isSkip   = !!(s && s.skip);
  const isConf   = isUserConfirmed(g);
  const isPre    = !isConf && !!(g.char && g.char !== '?');
  const isUnknown = !isConf && !isPre && !isSkip;
  if (filterMode === 'todo' && !isUnknown) return false;
  if (filterMode === 'pre'  && !isPre)     return false;
  if (filterMode === 'done' && !isConf)    return false;
  if (filterMode === 'skip' && !isSkip)    return false;
  return true;
}}

function renderGrid() {{
  GLYPHS.forEach(g => {{
    if (cards[g.code]) cards[g.code].style.display = cardVisible(g) ? '' : 'none';
  }});
}}

// ---------------------------------------------------------------------------
// Export / init
// ---------------------------------------------------------------------------
function exportTSV() {{
  const lines = ['# auto_id_batch — new user-confirmed entries (transcription_tool.html)'];
  GLYPHS.forEach(g => {{
    const s = getState(g.code);
    if (!s || s.skip) return;
    const ch = s.char;
    if (!ch || ch === '?') return;
    if (g.char && g.char !== '?' && g.char === ch) return; // already in table
    lines.push(`${{g.code}}\\t${{ch}}\\thigh\\ttranscription_tool (idx=${{g.idx_1bpp_2560}}, freq=${{g.script_digraph_freq||0}})`);
  }});
  const tsv = lines.join('\\n') + '\\n';
  document.getElementById('tsv-out').value = tsv;
  document.getElementById('export-area').style.display = 'block';
  navigator.clipboard.writeText(tsv).catch(() => {{}});
}}

function clearAll() {{
  if (!confirm('Clear all user transcription progress? (Pre-filled entries from encoding table are unaffected.)')) return;
  GLYPHS.forEach(g => localStorage.removeItem(stateKey(g.code)));
  document.querySelectorAll('.card').forEach(c => {{
    const code = c.querySelector('input.char-in')?.dataset.code;
    if (code) {{
      const g = GLYPHS.find(x => x.code === code);
      if (g) c.className = cardClass(g);
    }}
  }});
  document.querySelectorAll('input.char-in').forEach(inp => {{
    const g = GLYPHS.find(x => x.code === inp.dataset.code);
    inp.value = (g && g.char && g.char !== '?') ? g.char : '';
  }});
  updateStats();
  renderGrid();
}}

function init() {{
  const grid = document.getElementById('grid');
  GLYPHS.forEach(g => {{
    const card = buildCard(g);
    cards[g.code] = card;
    grid.appendChild(card);
  }});
  updateStats();
  renderGrid();
}}

window.addEventListener('DOMContentLoaded', init);
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mram", type=Path, default=DEFAULT_MRAM,
                    help="4MB main RAM dump for raw glyph bytes (offset 0 = 0x02000000)")
    ap.add_argument("--png", type=Path, default=DEFAULT_PNG,
                    help="Fall-back sprite sheet PNG if no mram dump")
    ap.add_argument("--coverage", type=Path, default=FULL_COVERAGE,
                    help="encoding_full_coverage.tsv")
    ap.add_argument("--script-tsv", type=Path, default=SCRIPT_MESSAGES,
                    help="bp_fn_hits_nogba/script_messages.tsv for context")
    ap.add_argument("--out-batch", type=Path, default=OUT_BATCH)
    ap.add_argument("--out-html", type=Path, default=OUT_HTML)
    ap.add_argument("--no-html", action="store_true")
    args = ap.parse_args()

    if not args.coverage.is_file():
        print(f"ERROR: {args.coverage} not found — run regen_encoding_pipeline.py first",
              file=sys.stderr)
        return 1

    # Load glyph entries
    all_rows = load_all_with_idx(args.coverage)
    n_resolved = sum(1 for r in all_rows if r["_resolved"])
    print(f"Loaded {len(all_rows)} with-idx rows  ({n_resolved} pre-filled, {len(all_rows)-n_resolved} unknown)")

    # Raw glyph bytes
    raw_bytes: bytes | None = None
    raw_source = ""
    if args.mram.is_file():
        raw_bytes = load_raw_glyph_bytes(args.mram)
        if raw_bytes:
            raw_source = args.mram.name
    if raw_bytes is None and args.png.is_file():
        raw_bytes = extract_raw_from_png(args.png)
        if raw_bytes:
            raw_source = f"{args.png.name} (reconstructed)"
    if raw_bytes:
        print(f"Raw glyph bytes: {len(raw_bytes):,} bytes from {raw_source}")
    else:
        print("WARNING: no raw glyph bytes — will use sprite sheet fall-back in HTML")

    # Load the dialog-font groups before blank detection so the (group-aware)
    # is_blank_dialog_cell check can see the right bytes.
    dlg_a, dlg_b = load_dialog_font_bytes(args.mram)
    if dlg_a and dlg_b:
        print(f"Dialog font: group A (kana) {len(dlg_a)} B  +  group B (kanji) {len(dlg_b)} B")
    else:
        print("WARNING: dialog font bytes missing — blank detection disabled")

    # Detect blank unknown glyphs (group-A/B aware so kanji cells don't false-
    # positive against the legacy 12-byte stride at 0x0206A276)
    blank_codes: list[str] = []
    glyph_entries: list[dict] = []
    for row in all_rows:
        idx_str = row.get("idx_1bpp_2560", "").strip()
        if not idx_str:
            continue
        idx = int(idx_str)
        # parse code -> page, cell
        code = row.get("code", "")
        try:
            p_str, c_str = code.split(".")
            page, cell = int(p_str, 16), int(c_str, 16)
        except (ValueError, AttributeError):
            page = cell = 0
        if (not row["_resolved"]
                and (dlg_a or dlg_b)
                and is_blank_dialog_cell(dlg_a, dlg_b, page, cell)):
            blank_codes.append(row["code"])
        else:
            glyph_entries.append(row)

    print(f"  Blank unknown glyphs auto-tagged: {len(blank_codes)}")
    print(f"  Glyphs in HTML: {len(glyph_entries)}")

    if blank_codes:
        batch_lines = ["# auto-detected blank glyphs"]
        for code in blank_codes:
            batch_lines.append(
                f"{code}\t[unused]\tmedium\tauto_identify_glyphs: all-zero 1BPP cell"
            )
        args.out_batch.write_text("\n".join(batch_lines) + "\n", encoding="utf-8")
        print(f"Wrote {args.out_batch} ({len(blank_codes)} blank entries)")

    if args.no_html:
        return 0

    # Script context
    enc_dict = build_enc_dict(load_tsv(args.coverage))
    print(f"Building script context from {args.script_tsv.name if args.script_tsv.is_file() else '(not found)'}...")
    context_map = build_context_map(args.script_tsv, glyph_entries, enc_dict)
    n_with_ctx = sum(1 for r in glyph_entries if r["code"] in context_map)
    print(f"  Glyphs with context: {n_with_ctx} / {len(glyph_entries)}")

    # Template-match candidates (from src/match_glyphs_to_jis.py)
    cand_path = TEXT_DUMPS / "glyph_match_candidates.tsv"
    candidates: dict[str, list[tuple[str, int]]] = {}
    if cand_path.is_file():
        lines = cand_path.read_text(encoding="utf-8").splitlines()
        # Detect header to know whether the second column is cell_category or
        # the first candidate char (older TSV without the category column).
        header = lines[0].split("\t") if lines else []
        first_pair_col = 2 if (len(header) >= 2 and header[1] == "cell_category") else 1
        for ln in lines[1:]:
            parts = ln.split("\t")
            if not parts or not parts[0].startswith("0x"):
                continue
            code = parts[0]
            pairs: list[tuple[str, int]] = []
            for i in range(first_pair_col, len(parts) - 1, 2):
                ch = parts[i]
                try:
                    d = int(parts[i + 1])
                except ValueError:
                    continue
                if ch:
                    pairs.append((ch, d))
            if pairs:
                candidates[code] = pairs
        print(f"Match candidates: {len(candidates)} cells with top-N suggestions")

    # 4bpp glyph atlas (from src/build_glyph_atlas.py) — preferred preview
    atlas_path = TEXT_DUMPS / "ynaj_glyph_atlas.json"
    atlas_full: dict[str, int] = {}
    atlas_hw:   dict[str, int] = {}
    atlas_meta = {"sheet_cols": 32, "cell_w": 16, "cell_h": 16,
                  "hw_cell_w": 8, "hw_cell_h": 16}
    if atlas_path.is_file():
        a = json.loads(atlas_path.read_text(encoding="utf-8"))
        atlas_full = a.get("full_width", {})
        atlas_hw   = a.get("half_width", {})
        for k in ("sheet_cols", "cell_w", "cell_h", "hw_cell_w", "hw_cell_h"):
            if k in a:
                atlas_meta[k] = a[k]
        print(f"Atlas: {len(atlas_full)} full-width + {len(atlas_hw)} half-width 4bpp glyphs")
    else:
        print(f"WARNING: {atlas_path.name} missing — run src/build_glyph_atlas.py")

    # Build HTML
    raw_b64 = base64.b64encode(raw_bytes).decode("ascii") if raw_bytes else None
    dlg_a_b64 = base64.b64encode(dlg_a).decode("ascii") if dlg_a else None
    dlg_b_b64 = base64.b64encode(dlg_b).decode("ascii") if dlg_b else None
    html = build_html(glyph_entries, raw_b64, context_map,
                      atlas_full, atlas_hw, atlas_meta,
                      dlg_a_b64, dlg_b_b64, candidates)
    args.out_html.write_text(html, encoding="utf-8")
    print(f"Wrote {args.out_html}  ({len(html)//1024} KB)")
    print(f"  Open: file:///{args.out_html.as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
