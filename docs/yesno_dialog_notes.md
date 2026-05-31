# st3.R00 yes/no confirmation dialogs

Reference for the shared confirmation-dialog renderer `patch_yesno_dialog`
(`src/investigation/translate_r00_graphics.py`). It translates every
st3.R00 message/confirmation box (the "!" alert dialogs and the plain info
dialogs) in one pass. All values below were measured from the original tile
data, never guessed.

## Where they show in game

- **Quit dialog (chunk 57)** "Quit game and / return to the main menu?":
  in-game press **L** (System menu) -> **Quit Game**.
- **Save-overwrite (chunk 59)** "Continue save data exists. / Saving in
  System menu / will overwrite. Proceed?": **New Game** from the title (when
  a save exists), or System menu -> **Save**.
- The other chunks (33/43/47/49/53/61 with Yes/No, and the `no_buttons` info
  dialogs 27/29/31/35/37/39/41/45/51/55) use the same graphic and renderer.

## Engine / tile structure

Bottom screen = **Engine B sub-OBJ** (POWCNT bit15 swaps Engine A to the top).
Each dialog chunk is **292 tiles**:
- tiles 0-63 / 64-127 / 128-191: three **8x8** upper sprites -> a 192x64 canvas
  holding the question text + the "!" alert icon (top-centre).
- tiles 192-223 / 224-255 / 256-287: three **8x4** lower sprites -> a 192x32
  canvas holding the はい / いいえ buttons.
- tiles 288-291: the 16x16 selection-cursor sprite (OAM sprite idx 0).

## Palette (sub-OBJ palette 14) — the key finding

| idx | colour | role |
|-----|--------|------|
| 0   | white  | **OBJ-transparent** — text drawn here renders INVISIBLE |
| 1   | dark brown (88,56,8), lum 60 | the game's text ink = our text colour |
| 9   | orange (240,144,24) | the yellow inner accent line |
| 14  | light mint (184,224,200) | dialog interior fill (`YESNO_BG_PALETTE_IDX`) |

The original bug was text rendered with idx 0 (transparent), so every English
glyph was a see-through hole. Fixed: `YESNO_TEXT_PALETTE_IDX = 1`.

## Box geometry (canvas coords; lower canvas x = screen x - 32)

- Left teal border ends at **x14**; **yellow accent line at x15-16**; mint
  interior **x17-174**; **yellow accent at x175-176**; right border x177+.
  => all clears use **x17..175** so the yellow accent lines stay visible and
  the green fill never covers the border.
- Lower box bottom: faint border ramp **y18-21**, bright highlight **y22-23**.
  Clears must stop before y22.
- The "!" icon occupies columns **x86-105**, tip reaching down to ~**y22**.

## Upper (question) rendering

- Each line's clear/centre band comes from `YESNO_DIALOG_CHUNKS[chunk]["upper"]`
  (the per-line `(text, y0, y1)`); text centres on the interior centre x96.
- **Pre-clear** the whole text span before drawing the lines: from
  `span_top - 4` to y63 across x17..174. This wipes the inter-line gaps, the
  rows below the last line (some chunks' last JP line reaches y63), and the
  few rows above the first line where the JP pokes up (seen as "yellow over"
  the first line). On the rows ABOVE the first line the pre-clear **skips the
  icon columns x83-107** so the "!" circle is never clipped.
- Chunk 57 line2 clear is `(44, 59)` (extended one row — its JP bottom serifs
  reach y58).

## Lower (Yes/No) rendering

- The original はい/いいえ sit at **different heights per chunk** (chunk 57:
  y2-13; chunk 59: y6-17), so the clear band is **y1..17** (range `1,18`) to
  cover both without touching the y18-21 border ramp.
- The **selection cursor** has two slots (from OAM sprite idx 0, 16px wide):
  **Yes slot canvas x34-50**, **No slot canvas x90-106**. It bobs left-right a
  few px. Labels are centred clear of it: **Yes cx=65**, **No cx=122**, both at
  **cy=9** (a touch below the vertical centre).
- `_render` takes optional `cx` / `cy` so the label position is decoupled from
  the clear box: the box still wipes the full interior half (x17-96 / x96-175)
  while the glyph centres on cx/cy.

## Status

- **Chunk 57 (Quit)** and **chunk 59 (save-overwrite)**: fully fixed and
  **verified on hardware** (text dark/centred, yellow accent lines visible,
  no kanji residue, icon intact, Yes/No clear of the cursor).
- The fixes live in the **shared** renderer, so all 18 dialogs get the same
  treatment, but only 57 and 59 were visually verified. If a different dialog
  shows residue, re-measure that chunk's rows (some have 1 vs 2 vs 3 lines and
  different button heights) and adjust its `upper` bands.

## Debug tool

`python tools/dbg_quit_dialog.py <orig|v4> [chunk]` renders a chunk's upper and
lower canvases to `tmp_quit_upper_*.png` / `tmp_quit_lower_*.png` using a live
sub-OBJ palette-14 dump (`debug`/BizHawk `quit_pal14.bin`) and prints per-band
modal palette indices. Use it to measure residue offline before rebuilding.
