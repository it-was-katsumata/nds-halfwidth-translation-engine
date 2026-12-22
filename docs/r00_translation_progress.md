# R00 Graphics Translation Progress

> **Working notes of May and June 2026.** The pipeline below is still right; the per-file
> tables are not kept up to date. See the note at the top of `r00_audit_ledger.md`.

> **QA audit in progress (offline-first).** The live per-chunk status now lives in
> [`docs/r00_audit_ledger.md`](r00_audit_ledger.md) (one code-verified row per patch op,
> old/new render method, junk + misread risk). This prose doc is the narrative tracker;
> the ledger is the working artifact. Plan: `~/.claude/plans/abstract-doodling-token.md`.
>
> **Recent fixes (post-2026-05-24, not yet folded into the tables below):**
> - `loc_com.R00` idx 16 was mistranscribed `＋＋` (no kana → skipped), leaving the phone
>   contact ナナ untranslated. Corrected to `Nana` (commit `c98ecd4`).
> - `mg_rslt.R00` chunk 6 is two stacked buttons (続ける/終了); the generic 128-tile pass
>   garbled it. Added `patch_mg_rslt_buttons` → custom Continue/Quit (`_render_mg128_button`);
>   chunk 2 (ゲーム敗北 title) reverted to JP pending a layout capture (commit `cb5a6d2`).

## Pipeline overview

Each R00 file follows this workflow:
1. `tools/translate_r00_file.py <file>` — finds ARM9 chunk table, dumps labels
   (`--new-tsv` also writes an empty label file; it never overwrites one)
2. Translation agents read images and produce TSV
3. TSV wired into `src/translate_r00_graphics.py`
4. Full build: `python src/build_patched_rom.py && python src/translate_r00_graphics.py`

### Deduplication

The dump tool deduplicates chunks with identical tile data, so the TSV
has one row per unique graphic. The runtime pipeline matches this: it
maps each chunk's tile data to a unique index and looks up the TSV by
that index. Duplicate chunks (same graphic used for multiple items)
automatically reuse the correct translation.

### Already-English labels

Labels where the Japanese source contains no CJK/hiragana/katakana
characters are skipped entirely. This preserves the original hand-drawn
tile art, which looks better than our PIL-rendered approximation. The
skip counts per file: shop 18 (CD labels), sound 25 (all melody names),
map 5 (studio NOIZE, AKINDO, etc.), scenario_chr 2 (OK, S), loc_com 1.

### Short vs long pill auto-classification (96-tile only)

The game uses two pill-button graphics for its 96-tile menu chunks:
- **SHORT** (~99 px wide): used when two buttons share a row in the
  menu layout (e.g., the "What to do" 3x2 grid, the cell phone sub-menu)
- **LONG**  (~174 px wide): used when a button is the only one in its
  row (e.g., shop items, job listings, "Practice", "Watch Live")

We auto-detect this per chunk by measuring the **opaque pill body
width** in the original tile data. Inside the vertical band y=[6, 26],
columns with >=16 opaque rows where >=8 are gradient palette indices
(6-12) are "pill body" pixels. Width <=130 px → short; else long.

Validated against the 6 Ghidra-confirmed loc_com shorts (TSV
36/37/42/43/44/45 = the "What to do" grid). The classifier also
detected 9 additional shorts we hadn't traced manually: TSV indices
38, 39, 40, 41 (restaurant sub-menu), 54, 55, 56, 57 (cell phone
sub-menu), 106 (paired Makeup). Full catalogue in
[button_short_long_catalog.tsv](../translation_data/button_short_long_catalog.tsv).

Other 96-tile R00 files (note, shop, job, sound) measure entirely as
long — they are list screens with one button per row.

### Required asset PNGs

`patch_r00_with_table` loads two user-supplied button templates at
runtime to repaint each pill cleanly (the original stripe-and-dot
gradient does not survive English text overlay well):

- `translation_data/short_button_template.png` — 117×32, used for
  paired-row buttons (SHORT classification)
- `translation_data/long_button_template.png` — 384×63 source, scaled
  to ~192×32, used for solo-row buttons (LONG classification)

If either PNG is missing the patcher falls back to per-pixel
background reconstruction over the original pill — usable, but visibly
noisier than the template path. Standalone classifier:
`tools/classify_pill_widths.py <rom> <bmp/file.R00> <table_addr> <entries>`
prints each chunk's pill width and short/long verdict, optionally
validating against a known-short list.

## Completed files

| File | Labels | Dupes | Skipped | ARM9 table | Pipeline function | TSV file |
|------|--------|-------|---------|-----------|-------------------|----------|
| st0.R00 | 19 | 0 | 0 | 0x020E40F0 (26) | patch_st0 | (hardcoded) |
| st1.R00 | 6 | 0 | 0 | 0x020E8CA0 (3) | patch_st1 | (hardcoded) |
| loc_com.R00 | 107 | 0 | 1 | 0x020DE024 (111) | patch_r00_with_table | loc_com_labels.tsv |
| osyare.R00 | 4 | 0 | 0 | 0x020E6094 (1396) | patch_osyare | (hardcoded) |
| scenario_chr.R00 | 577+2 | 29 | 2 | 0x02067224 (614) | patch_scenario_chr | scenario_chr_labels.tsv |
| shop.R00 | 218 | 6 | 18 | 0x020810DC (231) | patch_r00_with_table | shop_labels.tsv |
| job.R00 | 56 | 2 | 0 | 0x02081E40 (123) | patch_r00_with_table | job_labels.tsv |
| note.R00 | 18 | 0 | 0 | 0x0207E99C (25) | patch_r00_with_table | note_labels.tsv |
| sound.R00 | 25 | 0 | 25 | 0x02079F74 (32) | patch_r00_with_table | sound_labels.tsv |
| map.R00 | 34 (64t) | 0 | 5 | 0x02066580 (48) | patch_r00_with_table | map_labels.tsv |
| st2.R00 | 6 | 0 | 0 | 0x020E8F70 (5) | patch_st2 | (hardcoded) |
| schedule.R00 | 2 | 0 | 0 | 0x0207FDC8 (6) | patch_schedule | (hardcoded) |
| market.R00 | 2 | 0 | 0 | 0x020E9310 (6) | patch_market | (hardcoded) |
| item_list.R00 | 1 | 0 | 0 | 0x0208078C (230) | patch_item_list | (hardcoded) |
| mg0.R00 | 3+4 | 0 | 0 | 0x02064DA4 (19) | patch_r00_with_table | mg0_64/128_labels.tsv |
| mg1.R00 | 455+10 | 133 | 0 | 0x020E0434 (606) | patch_r00_with_table | mg1_labels/48_labels.tsv |
| mg4.R00 | 9 (256t) | 0 | 0 | 0x020EB244 (110) | patch_r00_with_table | mg4_256_labels.tsv |
| endsel.R00 | 31+31 | 2 | 0 | 0x020EBB9C (69) | patch_r00_with_table | endsel_256/128_labels.tsv |
| mg_rslt.R00 | 8+10 | 0 | 10 | 0x020EAB50 (37) | patch_mg_rslt_buttons (custom, overwrites the generic passes for ch6/9-18/20-27) | mg_rslt_96/128_labels.tsv |
| title.R00 | 7 | 0 | 0 | 0x02079648 (4) | patch_title | (hardcoded) |
| st3.R00 sysmenu | 4 | 0 | 0 | 0x020E97E4 (63) | patch_st3_sysmenu | (hardcoded) |

## Summary

**1,655 total labels** across 21 R00 files (24 patch operations).
51 already-English labels preserved, 170 duplicate chunks handled via
dedup. Generalized tile layout supports 48t, 64t, 96t, 128t, and 256t
formats. 5 files deferred (complex BG tileset reconstruction needed),
2 files skipped (no translatable UI text).

## Integration notes

### Standard 96-tile files (loc_com, shop, job, note, sound, scenario_chr)
Use `patch_r00_with_table()` with the file's ARM9 table address and TSV.
These are OBJ sprites: 3 sprites x 32 tiles = 192x32 px. The function
deduplicates chunks by tile data to match the dump tool's TSV indexing.

### map.R00 (64-tile labels)
Uses `patch_r00_with_table()` with `tile_count=64`. Same dedup logic.

### osyare.R00 (embedded in 806-tile ANCG)
Fashion bottom screen is all **Engine B sub-OBJ** (POWCNT bit 15 swaps
Engine A to the top screen); chunk 4 loads 1:1 into sub-OBJ VRAM. Buttons
(Clothes/Makeup/Hair/Finish) = 3 sprites of 8×4 tiles, `patch_osyare`.
L/R **System (tile 528) / Notebook (tile 576)** pills = 64×32 main + 32×32
decor, `patch_osyare_fashion_lr` → shared `_render_lr_pill`. Full writeup:
[lr_pills_notes.md](lr_pills_notes.md).

### scenario_chr.R00 (L/R HUD labels)
**Update:** the System/Notebook L/R render now goes through the shared
`_render_lr_pill` helper (same as the Fashion pills, tiles 32/80) for a clean
kanji-bbox erase. Details in [lr_pills_notes.md](lr_pills_notes.md). The
description below documents the original per-row-modal approach.

Chunk 1 has 208-tile ANCG. Each L/R badge is composed of TWO adjacent
OAM sprites forming a 96×32 assembled canvas:
  - L: tiles 32-63 (64×32 main) + tiles 64-79 (32×32 decoration end)
  - R: tiles 80-111 (64×32 main) + tiles 112-127 (32×32 R badge end)

Original Japanese layout:
  - L: [L badge x=0-22] [シ ス テ ム kanji x=22-80] [pill end x=80-96]
  - R: [pill start x=0-8] [手 帳 kanji x=8-72] [R badge x=72-96]

`patch_scenario_chr()` reads both sprites into one 96×32 canvas and
samples a per-row modal from palette 6-12 (the pink-pill stripe
gradient).  Ink pixels (palette 1-5, 13-15) inside the badge-bounded
text zone are replaced with the row modal so the horizontal stripe
gradient is preserved end-to-end — the prior aggressive zero-fill that
destroyed the pill background is gone, and the leftover ム at the right
edge of the L decoration sprite is cleared. English text is rendered
centered in the text zone (palette 14 fill, 6 outline, 3 edge halo).
Loaded to Sub OBJ VRAM offset 0 by FUN_0202ae68. Combined with 96-tile
button rebuild in single pass. Button handler also deduplicates (29
duplicate chunks across 606 total).

### st2.R00 (name input labels)
Chunk 1 has 202-tile ANCG with 6 embedded button labels at tile offsets
0/32/64/96/128/160 (8x4 = 64x32 OBJ sprites). Tiles 192-201 are small
UI elements (arrows, cursors) left untouched. Chunk 3 is a 540-tile BG
tileset for the name input keyboard screen (decorative elements + kana
grid), assembled via tilemap in compound chunk 0.
Labels: Last Name, First Name, Nickname, Clear All, Back, Confirm

### st3.R00 chunk 7 (system menu — DONE)
SUB engine OBJ sprites (Save / Options / Quit Game / Back). Each large
button = 3 OBJ sprites of 8×4 tiles side-by-side (192×32 px), Back =
8×4 + 4×4 + 1×4 (104×32 px). OBJ 1D mapping with boundary multiplier 2:
OAM tile_idx × 2 = real chunk-7 tile. Tile ranges in the 404-tile chunk:
  - 0-15: L button indicator (4×4 sprite, palette 2)
  - 16-31: R button indicator (palette 2)
  - 32-63: duplicate L/R copies positioned offscreen (Y=252)
  - 64-159: Save button (palette 4, orange)
  - 160-255: Options (palette 3, blue)
  - 256-351: Quit Game (palette 3, blue)
  - 352-403: Back (palette 5, blue)

`_clear_and_render_sysmenu_button()` reads all sprites into one canvas,
clears only the text-color pixels (palette 1-5 and 13-15) inside the
`text_x_range` for that button — leaving the icon and decorative end
caps untouched — fills them with the per-row gradient mode, and renders
English text centered in the range. Full derivation, OAM/VRAMCNT dump,
and verification workflow in [st3_sysmenu_notes.md](st3_sysmenu_notes.md).

### Front-end Back buttons: Album / Sound / Extras (DONE)
The Title sub-menu (Extras), Album, and Sound screens each have a front-end
`[B] 戻る` Back that originally used the old flat `_patch_back_sprite_at`
(font 12, `stroke_width=2`) — a smaller label than the in-game shared Back and
a 2-px stroke that overshot the tight clear box, leaving a dark halo just above
"Back". All three now route through the same `_clear_and_render_sysmenu_button`
as the in-game shared Back (font 14, white fill 14 + thin outline 3):
  - **Album** — `patch_album`, album.R00[0] (raw ANCG, 366t), Back at tile 314,
    8+4+1 (104×32), bbox x(38,76) y(11,29). Verified in-game.
  - **Sound** — `patch_sound_back_button`, sound.R00[4] (LZSS), Back at tile 0,
    same 8+4+1 layout/bbox; byte-identical to Album. Verified in-game.
  - **Extras** — `patch_title_back_button`, title.R00[2] (LZSS), Back at tile
    704, **16w (two 8×4 sprites, 128×32)** — a different OAM shape whose text
    band sits higher (original 戻る at x47-72 y5-18), so bbox x(40,78) y(5,20)
    centres "Back" at y11.5 where the kanji sat.

PITFALL recorded: album.R00[0] is a 366-tile raw-ANCG chunk with the Back
embedded as a remapped 8+4+1 sprite at tile 314, so `tiles_to_pixels(366)` (the
canvas `qa_button_render.py` builds) scatters the button and the deterministic
offline gate's zone math does NOT apply — same class as the osyare 8×12 remap.
For these the offline artifact is a custom 104×32 / 128×32 reconstruction
(`tools/_album_back.py`, `tools/_extras_sound_back.py`) judged by eye + the
button-critic; the in-game screenshot is the authoritative gate.
The 16w Extras vs 8+4+1 Album/Sound split is a reminder that the same chunk
bytes read as a different sprite shape land the text at a different height —
measure the original kanji band in the real OAM shape before choosing a y-range.

### st3.R00 yes/no confirmation dialogs (DONE for chunk 57 / 59)
The "!" alert confirmation boxes and plain info dialogs (chunks 27-61) are
translated by `patch_yesno_dialog` in one pass. The Quit dialog (chunk 57,
"Quit game and return to the main menu?") and the save-overwrite dialog (chunk
59) are fixed and verified on hardware: dark text (palette 1, not the
transparent palette 0), interior cleared without covering the yellow accent
lines or the "!" circle, and Yes/No positioned clear of the selection cursor.
Full geometry, palette and per-chunk row measurements in
[yesno_dialog_notes.md](yesno_dialog_notes.md).

### st3.R00 character profiles (BG tileset, complex — deferred)
63 chunks total. Structure:
- Chunks 0,1,6: compound resources (palettes + tilemaps)
- Chunks 2,4,7: large BG tilesets (1562t, 448t, 404t)
- Chunks 3,5,8: ANCL palettes for the large tilesets
- Chunks 9-25 (odd): 9 face portrait icons (16t each, no text)
- Chunks 10-26 (even): ANCL palettes for faces
- Chunks 27-56 (odd): 10x288t + 8x292t character profile BG tilesets
- Chunks 28-62 (even): ANCL palettes for profiles

The 288t/292t chunks are BG tilesets, NOT OBJ sprites. Text tiles are
scattered across each tileset and assembled into screens via a tilemap
in compound chunk 6. The 292t chunks have 4 extra tiles compared to
288t (likely Yes/No confirmation button tiles at the bottom). All 18
chunks have unique tile data (no duplicates).

Translating these requires a BG tileset approach: reconstruct the full
screen from tilemap + tileset, locate text regions in the assembled
image, render English text, and write modified tiles back. This is
significantly more complex than OBJ sprite label translation and may
require a dedicated function similar to osyare but with per-chunk
tilemap assembly.

## Skipped files

| File | Reason |
|------|--------|
| mg3.R00 | 123 64t chunks: narrative text fragments + icons, not UI buttons |
| mg4.R00 (64t) | 45 64t chunks: all graphical item icons, no text |

## Deferred files (complex BG tileset reconstruction)

| File | Challenge |
|------|-----------|
| ~~title.R00~~ | ~~DONE~~ — 7 buttons in 768t ANCG, standard 96t layout |
| option.R00 | Non-ANCG format (custom encoding) |
| st3.R00 profiles | 18 profile BG tilesets (288t/292t) assembled via tilemap (sysmenu in chunk 7 is DONE) |
| schedule.R00 moods | Do not exist (checked 2026-12-18): chunk 4 tiles 72-151 are the digits, L/R and arrow buttons, misread when sliced 2x5 |
| market.R00 extras | Money/Month labels in 740t BG tileset, needs tilemap |

## Testing checklist

When testing the patched ROM:
- [ ] Title screen: New Game/Continue/Extras/Options/Album/Sound/Mini Game (title)
- [ ] Location screens: action buttons in English (loc_com)
- [ ] Quiz screen: answer buttons in English (st0)
- [ ] Character creation: labels in English (st1)
- [ ] Name input: Last/First/Nickname/Clear/Back/Confirm (st2)
- [ ] Fashion screen: Clothes/Makeup/Hair/Finish (osyare)
- [ ] Dialogue choices: Talk/Quit/Refuse etc. (scenario_chr)
- [ ] L/R HUD: System/Notebook labels (scenario_chr)
- [ ] Shop screens: item buttons in English, CD labels untouched (shop)
- [ ] Job listings: job buttons in English (job)
- [ ] Notebook: tab buttons in English (note)
- [ ] Sound menu: melody names preserved as-is (sound)
- [ ] Map: location names in English, venue names preserved (map)
- [ ] Card game (Sevens): card labels in English; Round headers kept JP (mg1_48 reverted, Phase 4B)
- [ ] Minigame 0: PASS/GIVE UP/DONE card in English (mg0_64); 1st-4th rankings kept JP (mg0_128 reverted, Phase 4B)
- [ ] Minigame results: NANA!…HELP'S OVER! arrival banners in English (mg_rslt_128 ch9-18, Phase 4B; reworked index-faithful 2026-06-10 — outline now theme-colors)
- [ ] Minigame topics: Topic cards in English (mg4_256, Phase 4B)
- [ ] End selection: narration banners (endsel_256) + choice cards (endsel_128) in English (Phase 4B; cards re-themed 2026-06-10 — body color follows the live palette)
- [ ] Minigame results: Continue/Quit + power-up effect banners (mg_rslt ch6 / mg_rslt_96; effects reworked from template junk to original gold art 2026-06-10)
- [ ] Schedule screen: Back/OK buttons (schedule)
- [x] Flea market: Back/Open Shop buttons (market) — reworked on the OAM-proven 8+4+1 pills, user confirmed in-game 2026-06-09; 所持金→Money still DEFERRED, needs save-state-1 (Phase 4B T1)
- [ ] Item list: Back button (item_list)
- [ ] No freezes during screen transitions

Full-audit campaign additions (2026-06-10, see docs/r00_full_audit.md findings register —
ratify translate/leave for each):
- [ ] FIND-001 sn_bg in-world JP signage (recommend leave)
- [ ] FIND-002 mg3 ch3 minigame UI sheet JP strings
- [ ] FIND-003 note_chr Character-Info page JP labels
- [ ] FIND-004 st2 ch3 name-entry JP prompts (verify on name-input screen)
- [ ] FIND-005 result title cards now ENGLISH: verify SUCCESS / GAME OVER / TIME'S UP on the minigame result screens (translated 2026-06-10, critic-passed offline, in v4)
- [ ] FIND-006 mg1 Sevens board JP plates (レイラ/シン/淳子, のこり/パス) — capture a BG-layer dump on the Sevens board during the boot
- [ ] During the boot, also capture BG dumps on the name-input screen (FIND-004) and a Character-Info profile page (FIND-003) — these unlock the parked screen-furniture fixes

### QA gate for labels on the custom pills (2026-12-18)
- Symptom: `qa_button_render.py` failed every approved job.R00 button (no_overflow 415 px,
  body keep ratio 0.58-0.83). Cause: it compared our English pill with the Japanese one.
- Fix: `--template long` (or `short`) compares with the blank English pill instead: every
  changed pixel must be the label, nothing may cover the rim. All 58 job buttons pass;
  the self-test has six broken cases. Use it for files drawn by `patch_r00_with_table`
  at 96 tiles; the default mode is unchanged. `tools/*` is git-ignored, so the
  change exists only in the local copy.
- job.R00 chunks 73 "Photographer's Assistant" (the widest label, 2 px to spare each side)
  and 93 "Stylist Assistant": seen in game under Notebook > Job Manager > Find Jobs.
