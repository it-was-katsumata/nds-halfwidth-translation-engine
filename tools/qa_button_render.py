#!/usr/bin/env python3
r"""
qa_button_render.py — deterministic quality gate for translated R00 button
graphics, operating in PALETTE-INDEX space (not RGB).

Why this exists: the auto-loop's old single visual check was too forgiving of
the failure modes this project actually hits — text rendered in the transparent
index (invisible glyphs), un-erased JP residue, flattened pill gradients, and
ink overflowing into adjacent tiles. Those are all *measurable on the index
canvas*, so this tool turns them into pass/fail numbers. The button-critic
subagent runs AFTER this and is told to treat these numbers as authoritative.

It reuses the project's own tiles_to_pixels / _tile_layout / decode_lzss_blob so
the canvas it measures is byte-identical to what the game loads. It compares the
PATCHED chunk against the ORIGINAL chunk in index space.

Two-stage gating (see the translate-button skill):
  Stage 1 (this tool, offline): decode the target chunk from the rebuilt ROM and
          measure it. Cheap, deterministic, runs before the emulator.
  Stage 2 (in-game): screenshot via the BizHawk MCP after close_rom/open_rom.
          REQUIRED for remapped-storage layouts (e.g. osyare 8x12) where a clean
          offline render does NOT prove a clean in-game render (the PITFALL).

Palette-index conventions (defaults; override with flags):
  0            transparent  (text drawn here = INVISIBLE — the classic bug)
  6..12        pill body gradient (must survive)
  1..5, 13..15 text ink (white fill 14/15, dark outline 1, edge halo 3)

Dependencies: numpy, Pillow (+ scipy if available, for stray clustering).
Run with --selftest to validate the measurement math without a ROM.

Example (a loc_com label chunk in the rebuilt ROM; the chunk table is looked up):
  python tools/qa_button_render.py \
      --orig-rom roms/YNAJA4_00.nds \
      --patched-rom roms/YNAJA4_00_patched.nds \
      --file bmp/loc_com.R00 \
      --chunk 8 --tile-count 96 \
      --zone 24 168 6 26 --expected-text "Go Shopping" \
      --out-json qa/loc_com_8.json --out-overlay qa/loc_com_8.png
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

# ---- default index sets -------------------------------------------------
TRANSPARENT = {0}
BODY = set(range(6, 13))                  # 6..12
INK = {1, 2, 3, 4, 5, 13, 14, 15}
JP_INK = {1, 2, 3, 4, 5, 13, 14, 15}      # for the residue heuristic vs original
WHITE_FILL = {14, 15}


def _mask(a, idx_set):
    return np.isin(a, list(idx_set))


def _bbox(mask):
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def measure(canvas_p, canvas_o, zone, *,
            ink=INK, body=BODY, transparent=TRANSPARENT, jp_ink=JP_INK,
            white_fill=WHITE_FILL,
            min_ink=12, center_tol=2.0, margin_tol=3.0, band_frac=0.25,
            body_keep_ratio=0.80, body_hole_tol=12,
            overflow_tol=0, min_cluster=4,
            interior_margin=1):
    """All measurements on integer index canvases (H, W). zone = (x0,x1,y0,y1)."""
    H, W = canvas_p.shape
    x0, x1, y0, y1 = zone
    zp = canvas_p[y0:y1, x0:x1]
    zo = canvas_o[y0:y1, x0:x1]
    checks = {}

    # 1) text present (not transparent / not empty) -----------------------
    ink_p = _mask(zp, ink)
    n_ink = int(ink_p.sum())
    checks["text_present"] = {"pass": n_ink >= min_ink, "ink_px": n_ink,
                              "min_ink": min_ink}
    bb = _bbox(ink_p)

    # 2) centering --------------------------------------------------------
    # Horizontal uses the full ink bbox (reliable). VERTICAL uses a descender/
    # ascender-robust CORE BAND: glyph tails (the 'p'/'y'/'g' descender, the odd
    # ascender) stretch the raw vertical bbox, so a word with a descender measured
    # by bbox looks bottom-heavy and false-fails top/bottom symmetry even when its
    # body is centered — the exact problem OSYARE_BTN_TY_NUDGE works around (the
    # Makeup 'p' case). We isolate the dominant ink band (cap/x-height body) by row
    # density and center THAT, which is how the text actually reads.
    if bb is None:
        checks["centered"] = {"pass": False, "reason": "no ink to center"}
        eng_bbox_full = None
    else:
        bx0, by0, bx1, by1 = bb
        ys, xs = np.where(ink_p)
        zw, zh = (x1 - x0), (y1 - y0)

        # horizontal — full ink extent (works; left/right not baseline-distorted)
        cx = float(xs.mean())
        dx = cx - (zw - 1) / 2.0
        left, right = bx0, zw - bx1

        # vertical — core band = rows whose ink count >= band_frac * peak row
        row_counts = ink_p.sum(axis=1)
        peak = int(row_counts.max())
        thresh = max(2, int(round(band_frac * peak)))
        core_rows = np.where(row_counts >= thresh)[0]
        core_top, core_bot = int(core_rows.min()), int(core_rows.max())
        vcen = (core_top + core_bot) / 2.0
        dy = vcen - (zh - 1) / 2.0
        top, bottom = core_top, (zh - 1) - core_bot
        tail_rows = int((row_counts > 0).sum() - len(core_rows))  # trimmed tails

        checks["centered"] = {
            "pass": (abs(dx) <= center_tol and abs(dy) <= center_tol
                     and abs(left - right) <= margin_tol
                     and abs(top - bottom) <= margin_tol),
            "dx": round(dx, 2), "dy": round(dy, 2),
            "left": left, "right": right, "top": top, "bottom": bottom,
            "v_core_band": [core_top, core_bot], "v_tail_rows": tail_rows,
            "center_tol": center_tol, "margin_tol": margin_tol,
        }
        # english footprint in full-canvas coords (dilated by 1px) for residue
        eng_bbox_full = (x0 + bx0 - 1, y0 + by0 - 1, x0 + bx1 + 1, y0 + by1 + 1)

    # 3) body / gradient preservation -------------------------------------
    body_o = _mask(zo, body)
    n_body_o = int(body_o.sum())
    if n_body_o == 0:
        checks["body_preserved"] = {"pass": True, "note": "no body pixels in original zone"}
    else:
        preserved = int((_mask(zp, body) & body_o).sum())
        holes = int((body_o & (zp == 0)).sum())   # body turned transparent
        ratio = preserved / n_body_o
        checks["body_preserved"] = {
            "pass": ratio >= body_keep_ratio and holes <= body_hole_tol,
            "keep_ratio": round(ratio, 3), "min_keep": body_keep_ratio,
            "holes_px": holes, "hole_tol": body_hole_tol,
            "orig_body_px": n_body_o,
        }

    # 4) overflow / strays OUTSIDE the zone (ink that differs from orig) ---
    interior = np.zeros((H, W), dtype=bool)
    interior[interior_margin:H - interior_margin, interior_margin:W - interior_margin] = True
    interior[y0:y1, x0:x1] = False                      # exclude the text zone
    out_ink = _mask(canvas_p, ink) & interior & (canvas_p != canvas_o)
    n_out = int(out_ink.sum())
    clusters = _count_clusters(out_ink, min_cluster)
    checks["no_overflow"] = {"pass": n_out <= overflow_tol,
                             "out_of_zone_ink_px": n_out,
                             "clusters": clusters, "tol": overflow_tol}

    overall = all(c["pass"] for c in checks.values())

    # ADVISORY signals (NOT gates): the index canvas cannot reliably separate
    # leftover JP ink from English when they share a fill index and overlap, so
    # these are hints for the button-critic (which has the side-by-side overlay
    # and can actually read the glyphs), never automatic pass/fail.
    jp_o = _mask(zo, jp_ink)
    residue_total = int((jp_o & (zp == zo)).sum())   # orig ink surviving unchanged
    third = (x1 - x0) // 3
    margins = np.ones_like(zp, dtype=bool)
    margins[:, third:2 * third] = False              # keep only L/R thirds
    residue_margin = int((jp_o & (zp == zo) & margins).sum())

    # vertical design target: the code centers EN on the JP band (± a small
    # ty_nudge), not necessarily on the geometric zone center. Report the EN
    # core-band center vs the ORIGINAL (JP) core-band center so the critic can
    # judge against intent. Small dy here (≈ ty_nudge range) is fine.
    jp_rows = jp_o.sum(axis=1)
    en_vs_jp_dy = None
    if jp_rows.max() > 0 and bb is not None:
        jt = max(2, int(round(band_frac * int(jp_rows.max()))))
        jcore = np.where(jp_rows >= jt)[0]
        jp_vcen = (int(jcore.min()) + int(jcore.max())) / 2.0
        en_vs_jp_dy = round(vcen - jp_vcen, 2)

    advisory = {
        "jp_residue_unchanged_px": residue_total,
        "jp_residue_in_margins_px": residue_margin,
        "white_fill_px": int(_mask(zp, white_fill).sum()),
        "en_vs_jp_vcenter_dy": en_vs_jp_dy,
        "note": ("residue numbers conflate English/JP overlap; treat as a hint. "
                 "High margin residue strongly suggests un-erased JP. "
                 "en_vs_jp_vcenter_dy near 0 means EN sits where JP sat (the "
                 "design target); a few px is the normal ty_nudge range."),
    }
    return {"overall_pass": overall, "zone": list(zone),
            "checks": checks, "advisory": advisory}


def measure_template(canvas_p, canvas_t, canvas_o, zone, *, halo=4, **kw):
    """Gate for labels drawn on a custom English pill (job, loc_com, shop...).

    Those buttons replace the whole Japanese pill, so comparing the pill with the
    Japanese original fails every one of them. canvas_t is the blank English pill;
    every pixel that differs from it must be the label itself:
      body_preserved  changed pixels are text ink within `halo` px of the white
                      letters, and none turned transparent
      no_overflow     white letters stay in the zone, and nothing outside the
                      zone covers the rim (a template pixel that is not body)
    """
    ink, body = kw.get("ink", INK), kw.get("body", BODY)
    white = kw.get("white_fill", WHITE_FILL)
    changed = canvas_p != canvas_t
    # Text only: the template's own rim uses ink indices and must not be centred.
    text = np.where(changed, canvas_p, canvas_t * 0 + min(body))
    report = measure(text, canvas_o, zone, **kw)
    H, W = canvas_p.shape
    x0, x1, y0, y1 = zone
    inside = np.zeros((H, W), dtype=bool)
    inside[y0:y1, x0:x1] = True

    fill = changed & _mask(canvas_p, white)
    near = np.zeros((H, W), dtype=bool)
    for y, x in zip(*np.where(fill)):
        near[max(0, y - halo):y + halo + 1, max(0, x - halo):x + halo + 1] = True
    stray = int((changed & ~(_mask(canvas_p, ink) & near)).sum())
    holes = int(((canvas_t != 0) & (canvas_p == 0)).sum())
    report["checks"]["body_preserved"] = {
        "pass": stray == 0 and holes == 0, "baseline": "template",
        "stray_px": stray, "holes_px": holes, "label_px": int(changed.sum())}
    fill_out = int((fill & ~inside).sum())
    rim_hit = int((changed & ~inside & ~_mask(canvas_t, body)).sum())
    report["checks"]["no_overflow"] = {
        "pass": fill_out == 0 and rim_hit == 0, "baseline": "template",
        "fill_px_out_of_zone": fill_out, "rim_px_covered": rim_hit,
        "halo_px_out_of_zone": int((changed & ~inside).sum())}
    report["overall_pass"] = all(c["pass"] for c in report["checks"].values())
    return report


def _count_clusters(mask, min_size):
    try:
        from scipy import ndimage
        lab, n = ndimage.label(mask)
        if n == 0:
            return []
        sizes = ndimage.sum(np.ones_like(lab), lab, index=range(1, n + 1))
        out = []
        for i, s in enumerate(sizes):
            if s >= min_size:
                ys, xs = np.where(lab == i + 1)
                out.append({"size": int(s), "x": int(xs.min()), "y": int(ys.min())})
        return out
    except Exception:
        return [{"size": int(mask.sum())}] if mask.any() else []


# ---- ROM extraction (reuses the project's own helpers) ------------------
def extract_canvas(rom_path, file_in_rom, table_addr, entries, chunk_idx, tile_count,
                   project_dir, tile_offset=0):
    """Decode one ANCG chunk to a palette-index canvas, exactly as the game sees it.

    tile_offset skips that many tiles before reading tile_count tiles — used to
    target one sub-button inside a multi-button chunk (e.g. mg_rslt.R00 chunk 6
    holds two stacked 64-tile buttons; offset 0 = Continue, 64 = Quit).
    """
    sys.path.insert(0, str(Path(project_dir)))            # src
    import ndspy.rom
    from lzss import decode_lzss_blob                      # project module
    from translate_r00_graphics import tiles_to_pixels, read_chunk_entry

    if not 0 <= chunk_idx < entries:
        raise SystemExit(f"{file_in_rom} has chunks 0-{entries - 1}, not {chunk_idx}")
    rom = ndspy.rom.NintendoDSRom.fromFile(rom_path)
    arm9 = bytearray(rom.arm9)
    data = rom.getFileByName(file_in_rom)
    off, size = read_chunk_entry(arm9, table_addr, chunk_idx)
    dec, info = decode_lzss_blob(bytes(data[off:off + size]))
    if dec[:4] != b"ANCG":
        raise SystemExit(f"chunk {chunk_idx} of {file_in_rom} is not ANCG (got {dec[:4]!r})")
    td = dec[8 + tile_offset * 32:]
    pixels = tiles_to_pixels(td, tile_count)
    return np.array(pixels, dtype=np.int16)


# ---- overlay ------------------------------------------------------------
def _bgr555_palette(path, pal_index):
    raw = Path(path).read_bytes()[pal_index * 32: pal_index * 32 + 32]
    cols = []
    for i in range(16):
        v = raw[i * 2] | (raw[i * 2 + 1] << 8)
        r, g, b = v & 31, (v >> 5) & 31, (v >> 10) & 31
        cols.append(((r << 3) | (r >> 2), (g << 3) | (g >> 2), (b << 3) | (b >> 2)))
    return cols


def _false_color(idx):
    if idx == 0:
        return (40, 40, 40)
    if 6 <= idx <= 12:
        t = int((idx - 6) / 6 * 180) + 50
        return (30, 60, t)                # body = blue ramp
    if idx in (14, 15):
        return (245, 245, 245)            # white fill
    if idx == 1:
        return (20, 20, 20)               # dark outline
    return (230, 120, 40)                 # other ink = orange


def write_overlay(canvas_p, canvas_o, zone, report, out_path,
                  palette_bin=None, pal_index=0, scale=6):
    from PIL import Image, ImageDraw
    H, W = canvas_p.shape
    pal = _bgr555_palette(palette_bin, pal_index) if palette_bin else None

    def render(cv):
        im = Image.new("RGB", (W, H))
        px = im.load()
        for y in range(H):
            for x in range(W):
                v = int(cv[y, x])
                px[x, y] = pal[v] if pal else _false_color(v)
        return im.resize((W * scale, H * scale), Image.NEAREST)

    top = render(canvas_o)       # original (reference)
    bot = render(canvas_p)       # patched (annotated)
    d = ImageDraw.Draw(bot)
    s = scale
    x0, x1, y0, y1 = zone
    d.rectangle([x0 * s, y0 * s, x1 * s - 1, y1 * s - 1], outline=(0, 220, 220), width=1)
    cen = report["checks"].get("centered", {})
    ok = report["overall_pass"]
    if "left" in cen:
        bb = (x0 + cen["left"], y0 + cen["top"],
              x1 - cen["right"], y1 - cen["bottom"])
        d.rectangle([bb[0] * s, bb[1] * s, bb[2] * s - 1, bb[3] * s - 1],
                    outline=(40, 220, 90) if ok else (240, 60, 60), width=2)
    zcx, zcy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    d.line([zcx * s - 5, zcy * s, zcx * s + 5, zcy * s], fill=(0, 220, 220), width=1)
    d.line([zcx * s, zcy * s - 5, zcx * s, zcy * s + 5], fill=(0, 220, 220), width=1)
    for c in report["checks"].get("no_overflow", {}).get("clusters", []):
        if "x" in c:
            d.ellipse([c["x"] * s - 4, c["y"] * s - 4, c["x"] * s + 10, c["y"] * s + 10],
                      outline=(240, 60, 60), width=2)

    combined = Image.new("RGB", (W * s, H * s * 2 + 6), (15, 15, 15))
    combined.paste(top, (0, 0))
    combined.paste(bot, (0, H * s + 6))
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    combined.save(out_path)


# ---- selftest -----------------------------------------------------------
def _selftest():
    H, W = 32, 192
    zone = (24, 168, 6, 26)

    def fresh():
        c = np.zeros((H, W), dtype=np.int16)
        c[10:24, 30:162] = 8                 # pill body gradient (idx 8)
        return c

    orig = fresh()
    orig[13:21, 60:132] = 14                  # original "JP" ink (white)

    def patched_clean():                      # erase JP -> body, render centered EN
        c = orig.copy()
        c[13:21, 60:132] = 8
        c[14:20, 84:108] = 14
        return c

    def patched_transparent():                # erased, but EN drawn in idx 0 (bug)
        c = orig.copy()
        c[13:21, 60:132] = 8
        return c

    def patched_offcenter():                  # EN erased then drawn far left
        c = orig.copy()
        c[13:21, 60:132] = 8
        c[14:20, 34:58] = 14
        return c

    def patched_destroyed():                  # body nuked to transparent
        c = orig.copy()
        c[10:24, 30:162] = 0
        c[14:20, 84:108] = 14
        return c

    def patched_residue():                    # EN rendered but JP NOT erased
        c = orig.copy()
        c[14:20, 84:108] = 14                 # adds EN; 60..84 and 108..132 JP remain
        return c

    def patched_descender():                  # body centered + a descender tail
        c = orig.copy()                       # (the "Makeup p" case) -> must PASS
        c[13:21, 60:132] = 8                  # erase JP -> body
        c[12:18, 70:120] = 14                 # cap/x-height body, vertically centered
        c[18:23, 92:96] = 14                  # descender tail (sparse rows, few cols)
        return c

    def patched_too_high():                   # body genuinely shifted up -> must FAIL
        c = orig.copy()
        c[13:21, 60:132] = 8
        c[8:13, 70:120] = 14
        return c

    hard_expect = {"clean": True, "transparent": False, "offcenter": False,
                   "destroyed": False, "residue": True,        # passes HARD gates
                   "descender": True, "too_high": False}
    cases = {"clean": patched_clean(), "transparent": patched_transparent(),
             "offcenter": patched_offcenter(), "destroyed": patched_destroyed(),
             "residue": patched_residue(), "descender": patched_descender(),
             "too_high": patched_too_high()}

    ok = True
    resid = {}
    for name, cv in cases.items():
        r = measure(cv, orig, zone)
        got = r["overall_pass"]
        resid[name] = r["advisory"]["jp_residue_in_margins_px"]
        mark = "OK " if got == hard_expect[name] else "XX "
        if got != hard_expect[name]:
            ok = False
        failed = [k for k, v in r["checks"].items() if not v["pass"]]
        print(f"{mark}{name:12} hard_pass={got!s:5} expected={hard_expect[name]!s:5} "
              f"failed={failed} margin_residue={resid[name]}")

    # template baseline: a pill with a rim, and a label drawn on it
    tmpl = np.full_like(orig, 8)
    tmpl[:2, :] = tmpl[-2:, :] = 13
    def labelled(x0, x1, y0=13, y1=19):
        c = tmpl.copy()
        c[y0 - 2:y1 + 2, max(0, x0 - 2):x1 + 2] = 1
        c[y0:y1, x0:x1] = 15
        return c
    hole, stray, rim = labelled(66, 126), labelled(66, 126), labelled(66, 126)
    hole[15, 40:44] = 0
    stray[14:18, 30:34] = 1
    rim[19:31, 90:94] = 1
    rim[19:27, 91:93] = 15
    for name, cv, want in (("t_clean", labelled(66, 126), True), ("t_blank", tmpl, False),
                           ("t_offcenter", labelled(30, 90), False), ("t_hole", hole, False),
                           ("t_stray", stray, False), ("t_rim", rim, False),
                           ("t_too_wide", labelled(10, 182), False)):
        got = measure_template(cv, tmpl, orig, zone)["overall_pass"]
        ok = ok and got == want
        print(f"{'OK ' if got == want else 'XX '}{name:12} hard_pass={got!s:5} expected={want!s:5}")

    # advisory residue signal must separate the un-erased case from the clean one
    sig_ok = resid["residue"] > 20 and resid["clean"] <= 4
    print(f"{'OK ' if sig_ok else 'XX '}advisory: residue margin_px "
          f"clean={resid['clean']} residue_case={resid['residue']} "
          f"(critic catches what hard gates can't)")
    ok = ok and sig_ok
    print("SELFTEST", "PASSED" if ok else "FAILED")
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--orig-rom")
    ap.add_argument("--patched-rom")
    ap.add_argument("--file", help="e.g. bmp/loc_com.R00")
    ap.add_argument("--table", help="ARM9 chunk table address (default: looked up for --file)")
    ap.add_argument("--entries", type=int, help="chunks in that table (default: looked up)")
    ap.add_argument("--chunk", type=int, help="raw ARM9-table chunk index")
    ap.add_argument("--tile-count", type=int, default=96)
    ap.add_argument("--zone", type=int, nargs=4, metavar=("X0", "X1", "Y0", "Y1"),
                    help="text zone; 96t LONG=(24 168 6 26), SHORT=(45 145 6 26)")
    ap.add_argument("--expected-text", default="")
    ap.add_argument("--template", choices=("short", "long"),
                    help="the label is drawn on this custom English pill: compare with the "
                         "blank pill, not the Japanese one (96t files; see measure_template)")
    ap.add_argument("--project-dir", default="src",
                    help="dir holding translate_r00_graphics.py + lzss.py")
    ap.add_argument("--palette-bin", help="optional ANCL/sub-palette .bin for true-color overlay")
    ap.add_argument("--pal-index", type=int, default=0)
    ap.add_argument("--out-json")
    ap.add_argument("--out-overlay")
    # threshold overrides
    ap.add_argument("--center-tol", type=float, default=2.0)
    ap.add_argument("--min-ink", type=int, default=12)
    ap.add_argument("--body-keep-ratio", type=float, default=0.80)
    # sub-button + palette-semantics overrides (for non-standard chunks whose
    # stripe/frame reuse the default text-ink indices, e.g. mg_rslt green/pink)
    ap.add_argument("--tile-offset", type=int, default=0,
                    help="skip N tiles before reading (target a sub-button)")
    ap.add_argument("--ink-indices", help="comma-separated text-ink indices")
    ap.add_argument("--body-indices", help="comma-separated body/stripe indices")
    ap.add_argument("--white-fill-indices", help="comma-separated white-fill indices")
    args = ap.parse_args()

    def _idxset(s, default):
        return set(int(v) for v in s.split(",")) if s else default

    if args.selftest:
        return _selftest()

    for req in ("orig_rom", "patched_rom", "file", "chunk", "zone"):
        if getattr(args, req) in (None, []):
            ap.error(f"--{req.replace('_','-')} is required unless --selftest")

    sys.path.insert(0, args.project_dir)
    from translate_r00_graphics import R00_CHUNK_TABLES
    known = R00_CHUNK_TABLES.get(args.file)
    if not known and not (args.table and args.entries):
        ap.error(f"{args.file} is not a known file: give --table and --entries")
    table = int(args.table, 16) if args.table else known[0]
    args.entries = args.entries or known[1]
    canvas_o = extract_canvas(args.orig_rom, args.file, table, args.entries,
                              args.chunk, args.tile_count, args.project_dir,
                              tile_offset=args.tile_offset)
    canvas_p = extract_canvas(args.patched_rom, args.file, table, args.entries,
                              args.chunk, args.tile_count, args.project_dir,
                              tile_offset=args.tile_offset)

    ink_set = _idxset(args.ink_indices, INK)
    body_set = _idxset(args.body_indices, BODY)
    white_set = _idxset(args.white_fill_indices, WHITE_FILL)
    if args.template:
        from translate_r00_graphics import _load_template
        canvas_t = np.array(_load_template(args.template), dtype=np.int16)
        gate = lambda p, o, z, **kw: measure_template(p, canvas_t, o, z, **kw)  # noqa: E731
    else:
        gate = measure
    report = gate(canvas_p, canvas_o, tuple(args.zone),
                     ink=ink_set, body=body_set, jp_ink=ink_set,
                     white_fill=white_set,
                     min_ink=args.min_ink, center_tol=args.center_tol,
                     body_keep_ratio=args.body_keep_ratio)
    report["meta"] = {"file": args.file, "chunk": args.chunk,
                      "tile_count": args.tile_count,
                      "expected_text": args.expected_text,
                      "patched_rom": args.patched_rom}

    print(json.dumps(report, indent=2))
    if args.out_json:
        Path(args.out_json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_json).write_text(json.dumps(report, indent=2))
    if args.out_overlay:
        write_overlay(canvas_p, canvas_o, tuple(args.zone), report,
                      args.out_overlay, args.palette_bin, args.pal_index)
    return 0 if report["overall_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
