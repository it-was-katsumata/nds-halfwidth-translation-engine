# L/R "System / Notebook" pill labels — implementation notes

The bottom-screen HUD shows two rounded pill labels in several scenes:
**`Ⓛ システム` (System)** on the left and **`手帳 Ⓡ` (Notebook)** on the
right. Each game scene draws its OWN copy of these pills from a different
`bmp/*.R00` file, so the translation has to be applied per source file.

This note records where every copy lives, how they're rendered, and the
shared renderer that gives them the clean map-screen look.

---

## CRITICAL: which engine drives the bottom screen

`POWCNT1` bit 15 (`0x8000`) is the LCD display-swap bit. Per GBATEK:

> bit 15: 0 = send Engine A to the LOWER (bottom) screen, 1 = send Engine A
> to the UPPER (top) screen.

On the Fashion / home / map scenes `POWCNT1 = 0x820F` → **bit 15 set →
Engine A renders the TOP screen, Engine B (sub) renders the BOTTOM screen.**

The BizHawk MCP `powcnt.read` helper reports `engine_a_screen: "bottom"`
here, which is the **opposite** of the real hardware mapping — do not trust
that label, trust the GBATEK bit. Everything on the bottom screen (the L/R
pills AND the menu buttons) is therefore drawn by **Engine B sub-OBJ
sprites**, NOT background layers. All BG layers we need are on Engine B; the
Engine A BG layers belong to the top-screen artwork (room/character frame).

Verified live with `tools/render_sub_obj_live.py`: the bottom screen is
reconstructed pixel-perfectly from the sub-OAM sprites alone.

---

## Pill geometry (shared by osyare + scenario_chr)

Each pill is a **96×32 px assembly of two sub-OBJ sprites**, mapped 1:1 from
the source ANCG chunk (`real sub-OBJ tile == chunk tile`):

```
[ 64×32 MAIN sprite ]  +  [ 32×32 DECORATION sprite ]   = 96×32
  8×4 tiles, x 0..63       4×4 tiles, x 64..95
  main_start..+31          main_start+32..+47
```

Within the 96×32 canvas:

| Rows  | Content                                            |
|-------|----------------------------------------------------|
| y8    | white top edge (highlight)                         |
| y9–12 | upper body (vertical gradient, palette indices 1–12)|
| y13–26| **katakana band** (white text = indices 13–15) over body |
| y27   | decorative dashed line (preserve!)                 |
| y28–30| lower body                                         |
| y31   | white bottom edge                                  |

The L pill has the round `Ⓛ` badge at the left end, the R pill has `Ⓡ` at
the right end. Text colours: **white fill = index 15, dark outline = index 1**
(matches the map screen). The body is a smooth vertical gradient with a
fine light/dark horizontal stripe.

Note: on screen the sub-OBJ sprite sits at `y=247`, which wraps so the top
~8 px are clipped above the screen — the visible pill is canvas rows ~9–31.
The katakana band (y13–26) is fully visible, so no special handling needed.

---

## The shared renderer: `_render_lr_pill`

`src/investigation/translate_r00_graphics.py` →
`_render_lr_pill(tile_bytes, main_start, text, keep_L, keep_R, font_size,
ty_nudge, sx0, sx1)`.

Algorithm (tuned in `tools/test_osyare_pill_render.py`):

1. Detect the **kanji bounding box** = pixels with index 13–15 inside the
   interior band (y9–26) and `[keep_L, keep_R)` (so pill edges / rounded ends
   / badge are excluded).
2. Compute a **per-row body modal** from indices 1–12, sampling only CLEAN
   stripe: inside `[sx0, sx1)` AND outside the kanji x-range. Excluding the
   kanji is what lets the wide System pill recover its stripes instead of
   collapsing to the flat dark base behind the katakana. Median-of-3 smooth
   removes single-row outliers from text anti-alias.
3. **Erase only the kanji bbox** (+ a small AA margin, left margin = 3 px to
   kill the `シ` halo next to the badge), filling each row with its body
   modal — so the dashed line (y27), body gradient and badge all survive.
4. Render English **centred on the kanji bbox** (auto-aligns to where the JP
   text sat), white fill 15 + 1 px dark outline 1.

`keep_L/keep_R` bound the editable zone (exclude the badge); `sx0/sx1` bound
the body-modal sample window (exclude the badge AND the rounded end).

---

## Per-file status

| Scene(s)                     | File / chunk         | Tiles (System / Notebook) | Patch fn | Status |
|------------------------------|----------------------|---------------------------|----------|--------|
| **Fashion** (dressing room)  | `osyare.R00` chunk 4 | 528 / 576                 | `patch_osyare_fashion_lr` → `_render_lr_pill` | **DONE, verified in-game (v4)** |
| **"What to do"** home menu + dialogue HUD | `scenario_chr.R00` chunk 1 | 32 / 80 | `patch_scenario_chr` → `_render_lr_pill` | **DONE** (already English; now routed through the shared renderer) |
| **Map** (Go Out)             | `map.R00` chunk 5 | 0 / 48 | `patch_map_ui_buttons` → `_render_lr_pill` (`MAP_LR_PILLS`) | **DONE** (v4; in-game verify pending) |

`_render_lr_pill` params in use:
- System  : `keep_L=27, keep_R=92, font=14, ty_nudge=2, sx0=31, sx1=90`
- Notebook : `keep_L=4,  keep_R=66, font=13, ty_nudge=1, sx0=4,  sx1=64`

(osyare uses the same two rows via `OSYARE_FASHION_LR_PILLS`; scenario_chr
calls `_render_lr_pill` directly with main_start 32 / 80.)

---

## map.R00 chunk 5 — DONE (same pill, shifted 8 px up)

The map System/Notebook pills are the **identical 96x32 pill** as the
osyare/scenario_chr labels, just stored **8 px higher** in the tile canvas:

| Feature           | osyare / scenario | map.R00 |
|-------------------|-------------------|---------|
| white top edge    | y8                | y0      |
| upper body        | y9-12             | y1-4    |
| kanji band        | y13-26            | y5-18   |
| dashed line       | y27               | y19     |
| white bottom edge | y31               | y23     |

So `_render_lr_pill` is reused as-is; only the vertical band changes, passed
as `ink_y0=1, ink_y1=19` (vs the default 9/27). Horizontal tuning for the map
geometry (the L badge's white reaches x18; the R badge's white starts ~x77):

- System   : `keep_L=24` (clears the L badge), `keep_R=86`, sample x24..86
- Notebook  : `keep_L=4`, `keep_R=74` (excludes the R badge), sample x4..74
- `ty_nudge` pushes the label down level with the other screens (System 2,
  Notebook 1; the dashed line at y19 caps how far down it can go).

Wired via `MAP_LR_PILLS`; `patch_map_ui_buttons` renders these through
`_render_lr_pill` and keeps its own logic for the Move/Back buttons. Built
into v4; in-game verify pending (the BizHawk bridge was down). Standalone
preview: `tools/test_map_pills.py`. Grid dump: `tools/dbg_map_grid.py`.

Note: `patch_map_ui_buttons`' own comment claims the "What to do" home menu
shares these map.R00 chunk-5 tiles. That is wrong: the home menu L/R was
already done independently (clean osyare-style design, i.e. `scenario_chr.R00`)
while the map screen used the old render until now. They are different
sources, and both are now done.

---

## Tooling

| Script | Purpose |
|--------|---------|
| `tools/render_sub_obj_live.py` | Reconstruct the bottom screen from a live sub-OBJ VRAM dump; cross-map each sprite tile to its chunk-4 source (how the osyare source was confirmed). |
| `tools/test_osyare_pill_render.py` | Standalone before/after tuning harness for the pill renderer (no ROM rebuild). Canonical reference for the algorithm. |
| `tools/render_osyare_pills.py` | Assemble + render the osyare pills in true colour with per-index histogram. |
| `tools/dbg_pill_grid.py` / `tools/dbg_map_grid.py` | Raw index-grid dumps to read pill vertical structure. |
| `tools/dbg_map_scn_pills.py` | Before/after preview of map.R00 + scenario_chr pills through `_render_lr_pill`. |

Live dumps used during investigation (regenerate as needed, not committed):
`debug/vram_sub_obj.bin` (0x06600000, sub-OBJ tiles), `debug/pal_sub.bin`
(0x05000400, sub BG+OBJ palettes).
