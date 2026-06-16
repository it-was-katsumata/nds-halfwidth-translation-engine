# Task: use `long_button_template.png` for the 4 Fashion buttons (osyare.R00)

**Goal.** Repaint the Fashion-screen buttons **Clothes / Makeup / Hair / Finish**
(osyare.R00 chunk 4) with `translation_data/long_button_template.png` — the same
clean LONG pink pill the loc_com/shop buttons use via `patch_r00_with_table`.
The colors already match: one template, drawn with each button's own sub-OBJ
palette (pal **5 → orange** for Clothes, pal **4 → pink** for the other three).
A prior model (4.6/4.7) declined this as "not attempted."

## STATUS: SOLVED (verified in-game on v4)

All four buttons (Clothes/Makeup/Hair/Finish) now show the long_button_template,
colored by each button's own sub-OBJ palette (Clothes orange/pal5, others
pink/pal4), with clean bodies, heart decorations and centered English labels.
Two distinct bugs were fixed:

1. **Shared pale "block" artifacts (all 4 buttons).** Root cause: the original
   `OSYARE_BTN_TILEMAP` was derived by byte-matching live VRAM to chunk-4, but
   the consensus fill had flattened many *distinct* body tiles to *identical*
   bytes, so the matcher reported FALSE duplicates (21/31/44) and the template
   got written to the wrong tiles, leaving the real ones (22,23,48...) with
   consensus content. Fix: the true map is a clean **linear bijection** within
   each horizontal third (left dcol0-7 <- storage rows 2-5, middle 8-15 <- 6-9,
   right 16-23 <- 10/11/0/1, scol = dcol%8). `OSYARE_BTN_TILEMAP` now computes
   this; the `OSYARE_BTN_SHARED_BODY` hack was removed. (Diagnosed offline with
   `tools/analyze_btn_body.py`: the original button has almost no real duplicate
   tiles.)
2. **Hair only: low-right showed the original background.** Root cause: the game
   references each button's tiles via OAM `real = oam_tile*2 = start+16`, so the
   on-screen button actually reads chunk-4 `[start+16 .. start+111]` (a +16
   shift). For the first three buttons that overflow lands in the next (also
   patched) button, but the LAST button (Hair) overflows into unpatched tiles
   **512-527**. Confirmed by matching the live VRAM dump (`debug/vram_v4.bin`,
   `tools/dbg_hair_vram.py`): Hair display(16-23, drow2-3) -> VRAM real 512-527
   -> chunk-4 512-527 == original. Fix: the template pass now also writes the
   low-right (right third, drow 2-3) blocks to `[start+96 .. start+111]`; only
   Hair's copy survives (earlier buttons' copies are overwritten by the next
   button's main pass).
3. **Label vertical alignment.** Ink-bbox centering put each word's main letter
   body at a slightly different height (Makeup's `p` descender raised its caps
   to the visually-centered spot). Added per-label nudges
   `OSYARE_BTN_TY_NUDGE = {Clothes -2, Hair -1, Finish -1, Makeup 0}` so all four
   read at a uniform height.

## Bugfix 2026-06-15: makeup/eyelash selection cursor clobbered

**Symptom.** On the Makeup sub-screens (マスカラ eyelash, ルージュ rouge, etc.)
the selection cursor around the chosen swatch/thumbnail had its bottom edge
replaced by a black bar + pink pill-body smear sticking out to the left.

**Cause.** The cursor is a SEPARATE 64x64 sub-OBJ sprite (real tiles 80-143,
palette 3), NOT a button. `OSYARE_BTN_TILEMAP` is a bijection over the 96 storage
tiles, and its drow 2-3 / dcol 16-23 entries (the pill's lower-right display
blocks) map onto **relative storage tiles 0-15**. The long-template main loop
wrote all of relative 0-95, so Finish (btn_start 128) wrote tiles **128-143** —
which are the cursor sprite's bottom row. The game reads each button from
`start+16` (OAM real == oam*2 == start+16), so relative 0-15 is NEVER displayed
by the button; the write was pure collateral damage onto the shared cursor.

**Fix.** Skip the relative-0-15 targets in the main TILEMAP loop
(`if rel < 16: continue`). The overflow pass already writes the same lower-right
blocks to relative 96-111, where the button actually reads them, so the skip is
loss-free. Verified: chunk-4 tiles 80-143 are byte-identical to the original
(cursor fully restored), all four Fashion buttons stay 96/96 patched, and the
in-game マスカラ screen shows a clean cursor (before/after crop). The cursor
sprite is shared across all makeup categories, so the one fix covers them all.

**Lesson.** A button's storage tiles can alias a different on-screen element via
the storage<->display tilemap + the +16 read shift. Only write the tiles the
button actually displays (relative 16-111); never the never-shown relative 0-15.

## Key findings (confirmed)

- The Fashion bottom screen is **Engine B (sub) OBJ** (POWCNT bit15 swaps Engine A
  to the top screen). Each button = **192×32 = 3 sub-OBJ sprites of 8×4 tiles**.
  chunk-4 button tile starts: **128 Finish / 224 Clothes / 320 Makeup / 416 Hair**
  (96 tiles each). Each button's 96 tiles are **stored as an 8×12 (64×96) grid**
  that the game **re-tiles into the 192×32 pill** (with body-tile repetition and
  row reordering).
  - Proof: rendering chunk-4 button tiles in **8×12 reads "Clothes" correctly**;
    in 24×4 (consecutive 3×8×4) it is **scrambled** → `tools/dbg_btn_layout.py`.
- Derived a storage↔display tilemap `OSYARE_BTN_TILEMAP` (in the patcher; also
  `GRID` in `tools/derive_btn_map.py` / `tools/test_osyare_template.py`):
  left third (display cols 0–7) ← storage rows 2–5; middle (8–15) ← rows 6–9;
  right (16–23) ← rows 10/11/0/1. (Consistent with `patch_osyare`'s text at
  storage y≈62/rows 7–8 landing center-screen.) Body tiles **21/31/44** repeat.
- Palettes (live, `tools/osyare_btn_bg_probe.py`): pal4 = pinks, pal5 = oranges,
  pal6 = teals (the L/R pills). No recolor needed.

## THE PITFALL (why PoC ≠ in-game) — read this first

`tools/test_osyare_template.py` writes the template into storage **via GRID** and
renders it back **via the same GRID** (`disp_from_storage`). That round-trip is
**self-consistent** — it reproduces the template no matter whether GRID matches
the game's real tilemap. So "PoC looks clean" proves nothing about in-game.

`OSYARE_BTN_TILEMAP` was derived by **byte-matching** live VRAM button tiles to
chunk-4 tiles (`tools/derive_btn_map.py`). **Body tiles are duplicated**, so the
matcher returned the first/lowest match — the **body/shared-tile assignments
(21/31/44, and the `?` at drow2,dcol17) are unreliable.** The "shared-body fix"
(`OSYARE_BTN_SHARED_BODY = {21:(11,0),31:(8,1),44:(11,3)}`) cleaned the PoC's
round-trip but **did not change the in-game pale tiles** (they live at storage
positions GRID mis-assigned). Before/after the fix the in-game artifacts are
nearly identical.

## How it was actually solved (marker injection was NOT needed)

The recommended marker-injection plan turned out to be unnecessary.
`tools/analyze_btn_body.py` showed offline that the original button has almost
no real duplicate tiles, so the true map is the linear bijection now computed in
`OSYARE_BTN_TILEMAP`. Hair's low-right was then traced with a fresh VRAM dump
(`debug/vram_v4.bin` + `tools/dbg_hair_vram.py`): the display reads each button
at `real = oam*2 = start+16`, i.e. chunk-4 `[start+16 .. start+111]`, so the last
button overflowed into unpatched tiles 512-527. See STATUS above for both fixes.

## Files of interest

- `src/investigation/translate_r00_graphics.py`
  - `patch_osyare` — button render. Has the consensus fill (fallback, artifact-free)
    **plus** a "long template" pass that routes the template via
    `OSYARE_BTN_TILEMAP` and applies `OSYARE_BTN_SHARED_BODY`. The template pass
    is what's broken in-game.
  - constants near `OSYARE_BUTTONS`: `OSYARE_BTN_TILEMAP`, `OSYARE_BTN_SHARED_BODY`.
  - `_load_template` + `_BUTTON_TEMPLATE_REF_PAL` (loc_com pink ref pal): quantizes
    the PNG to a 32×192 index canvas (index 0 = transparent).
  - `patch_r00_with_table` / `render_button`: how loc_com/shop use the template —
    those buttons are stored **24×4 (template pasted directly)**, NOT 8×12, which
    is exactly why this never "just worked" for osyare.
- `translation_data/long_button_template.png` — the template.
- `tools/derive_btn_map.py` — VRAM↔chunk-4 match (ambiguous for body tiles).
- `tools/test_osyare_template.py` — PoC (self-consistent; misleading). Holds GRID.
- `tools/dbg_btn_layout.py` — proves 8×12 storage vs scrambled 24×4.
- `tools/osyare_btn_bg_probe.py`, `tools/verify_v4_template_btns.py` — renders/palettes.
- `debug/vram_sub_obj.bin` (0x06600000), `debug/pal_sub.bin` (0x05000400) — live
  dumps used in derivation; regenerate via BizHawk `memory.dump_to_file` on the
  Fashion screen if stale.
- Renders (uncommitted): `tmp_template_poc.png` (clean — misleading),
  `tmp_fashion_fixed.png` / `_zoom.png` (in-game — still pale).

## Build / verify loop

`close_rom` → run patcher (writes `roms/YNAJA4_00_patched_v4.nds`) → `open_rom`
v4 → navigate: reset, tap (128,96)×2, A (Continue), Right, Down, A (Fashion) →
screenshot. See `docs/NAVIGATION_GUIDE.md`. (BizHawk bridge has intermittently
hung on action commands while state reads still work; needs a Lua reload.)

## Repo context

Main checkout `C:/ds_translation_patch` on branch `attempting-to-translate-tiles`
(session runs in a linked worktree). The L/R-pill work is already committed as
`814c2f2`. **This button-template work is UNCOMMITTED.** When staging, exclude
`.claude/` and `*.jsonl`.
