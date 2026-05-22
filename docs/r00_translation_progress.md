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

## In progress

None currently — all standard 96-tile and 64-tile files are done.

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

## Remaining files (not started)

| File | Est. labels | Notes |
|------|------------|-------|
| endsel.R00 | 33+31 | 256t and 128t chunks (wider than standard) |
| mg1.R00 | 88+10 | Card game, 96t + 48t chunks |
| mg_rslt.R00 | 8+20 | Minigame results, mixed sizes |
| mg0.R00 | 3+4 | Minigame, 64t + 128t |
| mg3.R00 | 123 | 64t chunks |
| mg4.R00 | 45+9 | 64t + 256t chunks |
| title.R00 | ? | Single 768t tileset (embedded labels) |
| schedule.R00 | ? | 2 single chunks |
| st2/st3.R00 | ? | Additional char creation |
| item_list.R00 | 99 | 32t chunks (small buttons) |
| market.R00 | ? | 2 single chunks |
| option.R00 | ? | Non-ANCG format |

## Testing checklist

When testing the patched ROM:
- [ ] Location screens: action buttons in English (loc_com)
- [ ] Quiz screen: answer buttons in English (st0)
- [ ] Character creation: labels in English (st1)
- [ ] Fashion screen: Clothes/Makeup/Hair/Finish (osyare)
- [ ] Dialogue choices: Talk/Quit/Refuse etc. (scenario_chr)
- [ ] L/R HUD: System/Notebook labels (scenario_chr)
- [ ] Shop screens: item buttons in English, CD labels untouched (shop)
- [ ] Job listings: job buttons in English (job)
- [ ] Notebook: tab buttons in English (note)
- [ ] Sound menu: melody names preserved as-is (sound)
- [ ] Map: location names in English, venue names preserved (map)
- [ ] No freezes during screen transitions
