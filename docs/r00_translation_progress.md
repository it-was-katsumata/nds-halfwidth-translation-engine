# R00 Graphics Translation Progress

## Pipeline overview

Each R00 file follows this workflow:
1. `tools/translate_r00_file.py <file>` — finds ARM9 chunk table, dumps labels
2. Translation agents read images and produce TSV
3. TSV wired into `src/investigation/translate_r00_graphics.py`
4. Full build: `python src/build_patched_rom.py && python src/investigation/translate_r00_graphics.py`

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
| mg_rslt.R00 | 8+10 | 0 | 10 | 0x020EAB50 (37) | patch_r00_with_table | mg_rslt_96/128_labels.tsv |
| title.R00 | 7 | 0 | 0 | 0x02079648 (4) | patch_title | (hardcoded) |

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
Custom 8-wide tile layout (64x96 px), BG tilemap-based. Text at y=62.
Uses per-pixel background from 4-button comparison.

### scenario_chr.R00 (L/R HUD labels)
Chunk 1 has 208-tile ANCG with L/R labels at tiles 32-63 and 80-111.
These are 8x4 = 64x32 OBJ sprites. Right-aligned text, white fill +
black outline. Loaded to Sub OBJ VRAM offset 0 by FUN_0202ae68.
Combined with 96-tile button rebuild in single pass. Button handler
also deduplicates (29 duplicate chunks across 606 total).

### st2.R00 (name input labels)
Chunk 1 has 202-tile ANCG with 6 embedded button labels at tile offsets
0/32/64/96/128/160 (8x4 = 64x32 OBJ sprites). Tiles 192-201 are small
UI elements (arrows, cursors) left untouched. Chunk 3 is a 540-tile BG
tileset for the name input keyboard screen (decorative elements + kana
grid), assembled via tilemap in compound chunk 0.
Labels: Last Name, First Name, Nickname, Clear All, Back, Confirm

### st3.R00 (character profiles — BG tileset, complex)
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
| st3.R00 | 18 profile BG tilesets (288t/292t) assembled via tilemap |
| schedule.R00 moods | Vertical katakana mood labels (Happy/Normal/Bad, 2x5 tiles) |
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
- [ ] Card game (Sevens): card labels + Round headers (mg1)
- [ ] Minigame 0: Pass/Give Up/Done + 1st-4th rankings (mg0)
- [ ] Minigame topics: Topic cards in English (mg4)
- [ ] End selection: concert banners + selection buttons (endsel)
- [ ] Minigame results: power-up effects + results (mg_rslt)
- [ ] Schedule screen: Back/OK buttons (schedule)
- [ ] Flea market: Back/Open Shop buttons (market)
- [ ] Item list: Back button (item_list)
- [ ] No freezes during screen transitions
