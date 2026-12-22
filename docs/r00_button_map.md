# R00 button graphics inventory

Complete catalog of pre-rendered button/label graphics across all 32
NitroFS `bmp/*.R00` files.

## How to read this table

Each R00 file contains LZSS-compressed chunks. The two relevant chunk
types are:

- **ANCG** ("Animation Cell Graphics") — raw 4bpp tile pixel data.
  Each tile is 8×8 pixels, stored as 32 bytes. A chunk with 96 tiles
  holds 96 × 32 = 3,072 bytes of pixel data (plus an 8-byte header).
- **ANCL** ("Animation Cell Palette") — BGR555 color palettes (16
  colors × 2 bytes = 32 bytes per palette).

**Tile counts** use the notation `19×96t` meaning "19 separate graphic
chunks, each containing 96 tiles." When a file has many chunks of the
same tile count, each chunk is typically one swappable button label
(e.g., 19 quiz answer buttons) — but this is an assumption based on
the st0.R00 pattern. Some chunks may be non-text graphics (icons,
portraits, decorations). The label counts are only confirmed for files
marked DONE; all others need visual inspection before translating.

The 96-tile pattern (3 sprites × 32 tiles = 192×32 px) is the game's
standard button template, used for quiz answers, shop items, location
labels, notebook tabs, scenario choices, and more.

See [ram_map.md](ram_map.md) for ARM9 chunk table format and LZSS details.

## Translation status

Label counts are verified by two methods:
- **ARM9 table**: chunk table baked into the ARM9 binary (ground truth
  for entry count). Found by pattern-scanning for `(u32 offset, u32 size)`
  pairs whose total matches the file size.
- **Frame detection** (marked †): tiles that differ across same-sized
  chunks must contain unique content. Used when no ARM9 table is found
  (7 files use in-file headers instead).

Single-chunk files embed labels at fixed tile offsets and are marked "?".

| File | Size | ARM9 table | ANCG (labels) | Tile size | Screen | Status |
|------|------|------------|---------------|-----------|--------|--------|
| `st0.R00` | 39K | `0x020E40F0` (26) | 19 of 96t | 96t | Quiz answers | **DONE** |
| `st1.R00` | 9K | `0x020E8CA0` (3) | 1×412t (6 embedded) | 412t | Character creation | **DONE** |
| `title.R00` | 31K | `0x02079648` (4) | 1×768t (? embedded) | 768t | Title screen | TODO |
| `option.R00` | 18K | `0x02079C18` (3) | 0 (non-ANCG) | — | Options menu | TODO |
| `schedule.R00` | 34K | — | 2 singles | 148t, 340t | Schedule | TODO |
| `endsel.R00` | 159K | `0x020EBB9C` (69) | 33×256t + 31×128t | 256t, 128t | End selection | TODO |
| `note.R00` | 61K | `0x0207E99C` (25) | 18 of 96t | 96t | Notebook | TODO |
| `item_list.R00` | 110K | — | 99† of 32t | 32t | Item list UI | TODO |
| `shop.R00` | 424K | `0x020810DC` (231) | 224 of 96t | 96t | Shop | TODO |
| `loc_com.R00` | 190K | — | 99† of 96t | 96t | Location common | TODO |
| `map.R00` | 121K | `0x02066580` (48) | 34 of 64t | 64t | Map labels | TODO |
| `market.R00` | 19K | `0x020E9310` (6) | 2 singles | 232t, 740t | Flea market | TODO |
| `job.R00` | 717K | `0x02081E40` (123) | 58 of 96t | 96t | Job listing | TODO |
| `scenario_chr.R00` | 1.0M | `0x02067224` (614) | 606 of 96t + 208t (L/R) | 96t | Scenario/HUD | **DONE** |
| `mg_rslt.R00` | 74K | `0x020EAB50` (37) | 8×96t + 20×128t | mixed | Minigame results | TODO |
| `mg1.R00` | 832K | — | 88†×96t + 10†×48t | mixed | Card game | TODO |
| `mg0.R00` | 37K | `0x02064DA4` (19) | 3×64t + 4×128t | mixed | Minigame 0 | TODO |
| `mg3.R00` | 127K | `0x020EA17C` (251) | 123 of 64t | 64t | Minigame 3 | TODO |
| `mg4.R00` | 101K | `0x020EB244` (110) | 45×64t + 9×256t | mixed | Minigame 4 | TODO |
| `sound.R00` | 112K | `0x02079F74` (32) | 25 of 96t | 96t | Sound menu | TODO |
| `osyare.R00` | 2.1M | `0x020E6094` (1396) | 4 embedded in 806t | 8×12 layout | Fashion/dressing | **DONE** |
| `st2.R00` | 14K | `0x020E8F70` (5) | 6 embedded in 202t | 8×4 OBJ | Name input | **DONE** |
| `st3.R00` | 122K | `0x020E97E4` (63) | 9×16t+10×288t+8×292t | mixed | Char creation 3 | BG tileset (complex) |
| `note_chr.R00` | 214K | `0x0207EAC8` (12) | 1×182t (single) | 182t | Notebook chars | TODO |
| `item.R00` | 1.1M | — | 100† of 384t | 384t | Item icons | likely images |
| `touch.R00` | 2K | `0x020EB960` (3) | 1×80t (single) | 80t | Button frames | no text |
| `mg_sel.R00` | 3K | `0x02079D94` (3) | 1×136t (single) | 136t | Quiz UI frame | no text |
| `album.R00` | 123K | `0x020799F8` (63) | 0 | — | Photo album | no text |
| `chara.R00` | 1.4M | `0x02073008` (207) | 0 | — | Character sprites | no text |
| `Flash_data.R00` | 1.0M | `0x020EB618` (99) | 0 | — | Flash cutscenes | no text |
| `sn_bg.R00` | 4.2M | `0x0207419C` (126) | 0 | — | Scene backgrounds | no text |
| `logo.R00` | 1K | — | 0 | — | Konami logo | no text |

† = count from frame detection (no ARM9 table found; file uses in-file headers)

## Files with translatable button labels

### High priority

These files contain UI buttons with Japanese text labels that players
interact with regularly.

**`st0.R00`** — Quiz answer buttons (DONE)
- ARM9 chunk table: `0x020E40F0` (26 entries)
- ANCG indices 7–25: 19 answer buttons, 96 tiles each
- Labels: Garden, Indoors, Neither, Western, Ethnic, Sports, Studying,
  Play, Work, Black, White, Beat, Ballad, Skirts, Pants, Rock, Pop,
  Gold, Red

**`st1.R00`** — Character creation labels (DONE)
- ARM9 chunk table: `0x020E8CA0` (3 entries)
- ANCG index 1: 412 tiles, labels at tile offsets 192/200/208/216/224/232
- Labels: Hair, Color, Outfit, Color, Face, Skin
- Back/OK buttons at tiles 320–400 not yet translated (complex
  multi-element sprites with B/A icons)

**`title.R00`** — Title screen menu
- ARM9 chunk table: `0x02079648` (4 entries)
- 1 ANCG chunk, 768 tiles
- Likely contains: New Game, Continue, Options, etc.

**`option.R00`** — Options/settings menu
- ARM9 chunk table: `0x02079C18` (3 entries)
- Non-ANCG format (custom encoding)
- Likely contains: BGM Volume, SE Volume, Text Speed, etc.

**`schedule.R00`** — Schedule screen
- No ARM9 table found (in-file headers)
- 2 ANCG chunks: 148 tiles + 340 tiles
- Likely contains: calendar labels, day-of-week headers

### Medium priority

**`note.R00`** — Notebook UI
- ARM9 chunk table: `0x0207E99C` (25 entries)
- 18 ANCG chunks of 96 tiles each (standard button format)
- Likely contains: notebook tab labels, category names

**`shop.R00`** — Shop interface
- ARM9 chunk table: `0x020810DC` (231 entries)
- 224 ANCG chunks of 96 tiles each
- Likely contains: item category labels, Buy/Sell buttons

**`item_list.R00`** — Item listing UI
- No ARM9 table found (in-file headers)
- 99 ANCG chunks of 32 tiles each (frame detection)
- Small buttons (32 tiles = 4×8 or 8×4 arrangement)

**`loc_com.R00`** — Location common (bottom screen)
- No ARM9 table found (in-file headers)
- 99 ANCG chunks of 96 tiles each (frame detection)
- Likely contains: location name labels for bottom screen

**`map.R00`** — Map location labels
- ARM9 chunk table: `0x02066580` (48 entries)
- 34 ANCG chunks of 64 tiles each
- Likely contains: neighborhood/district names on the map

**`endsel.R00`** — End-of-scene selection
- ARM9 chunk table: `0x020EBB9C` (69 entries)
- 33 ANCG chunks of 256 tiles + 31 chunks of 128 tiles
- Likely contains: post-scene choice buttons

**`job.R00`** — Job listing UI
- ARM9 chunk table: `0x02081E40` (123 entries)
- 58 ANCG chunks of 96 tiles (standard button format)
- Likely contains: job category labels

**`market.R00`** — Flea market
- ARM9 chunk table: `0x020E9310` (6 entries)
- 2 ANCG single chunks: 232t + 740t
- Likely contains: Buy/Sell/Price labels

### Lower priority

**`scenario_chr.R00`** — Scenario dialogue buttons + L/R HUD labels (DONE)
- ARM9 chunk table: `0x02067224` (614 entries)
- 606 ANCG chunks of 96 tiles each (577 unique dialogue choice buttons)
- Chunk 1: 208-tile ANCG with L/R HUD labels (System/Notebook) at
  tiles 32-63 and 80-111 (8x4 = 64x32 OBJ sprites), loaded to Sub OBJ
  VRAM offset 0 by FUN_0202ae68
- Labels: Talk, Quit, Refuse, OK, plus 573 dialogue choices

**`mg1.R00`** — Card game (Sevens)
- No ARM9 table found (in-file headers)
- 88 ANCG chunks of 96 tiles + 10 chunks of 48 tiles (frame detection)
- Likely contains: card suit names, game action labels

**`mg_rslt.R00`** — Minigame results screen
- ARM9 chunk table: `0x020EAB50` (37 entries)
- 8 ANCG chunks of 96 tiles + 20 chunks of 128 tiles
- Likely contains: Win/Lose/Score labels

**`mg0.R00`** / **`mg3.R00`** / **`mg4.R00`** — Other minigames
- mg0: ARM9 table `0x02064DA4` (19 entries), 3×64t + 4×128t ANCG
- mg3: ARM9 table `0x020EA17C` (251 entries), 123×64t ANCG
- mg4: ARM9 table `0x020EB244` (110 entries), 45×64t + 9×256t ANCG
- Each chunk is a single labeled element

**`sound.R00`** — Sound test/music menu
- ARM9 chunk table: `0x02079F74` (32 entries)
- 25 ANCG chunks of 96 tiles (standard button format)
- Likely contains: song/BGM names

**`st2.R00`** — Name input screen (DONE)
- ARM9 table `0x020E8F70` (5 entries)
- Chunk 0: compound resource (palettes + tilemap for keyboard BG)
- Chunk 1: 202-tile ANCG with 6 labels (8×4 = 64×32 OBJ sprites at
  tiles 0/32/64/96/128/160) + 10 UI elements (tiles 192-201)
- Chunk 2: ANCL (6 palettes for labels)
- Chunk 3: 540-tile ANCG (BG tileset for kana keyboard)
- Chunk 4: ANCL (5 palettes for keyboard BG)
- Labels: Last Name, First Name, Nickname, Clear All, Back, Confirm

**`st3.R00`** — System menu (sysmenu DONE) + character profiles (deferred)
- ARM9 table `0x020E97E4` (63 entries)
- Chunks 0,1,6: compound resources (palettes + tilemaps)
- Chunk 2: 1562-tile ANCG (deferred — character profile BG)
- Chunk 4: 448-tile ANCG (deferred)
- **Chunk 7: 404-tile ANCG — system menu buttons (DONE)**. SUB engine OBJ
  sprites (not BG). Each large button = 3 OBJ sprites of 8×4 tiles
  side-by-side (192×32 px). Back button = 8×4 + 4×4 + 1×4 sprites
  (104×32 px). 1D OBJ mapping with boundary multiplier 2 (OAM tile_idx ×
  2 = real chunk-7 tile). Tile ranges: 0-15 L indicator, 16-31 R, 32-63
  duplicate L/R copies (offscreen at Y=252), 64-159 Save (orange,
  palette 4), 160-255 Options (blue, palette 3), 256-351 Quit Game
  (blue, palette 3), 352-403 Back (palette 5). See
  [st3_sysmenu_notes.md](st3_sysmenu_notes.md) for the OAM/VRAMCNT dump,
  derivation, and rendering algorithm.
- Chunks 9-25 (odd): 9 face portraits (16t each, no text)
- Chunks 27-61 (odd): 10×288t + 8×292t character profile BG tilesets
  (all unique, each has its own ANCL palette in the even-numbered chunk
  following it). 292t chunks have 4 extra tiles vs 288t.
- Profile text is baked into BG tilesets and assembled via tilemap —
  requires tilemap-based rendering to translate (still deferred)

**`osyare.R00`** — Fashion/dressing room (DONE)
- ARM9 chunk table: `0x020E6094` (1396 entries)
- Chunk 4: 806-tile ANCG. The whole Fashion bottom screen is drawn by
  **Engine B (sub) OBJ sprites** (POWCNT bit 15 swaps Engine A to the TOP
  screen); chunk 4 loads 1:1 into sub-OBJ VRAM (real tile == chunk tile).
- 4 menu buttons (Clothes/Makeup/Hair/Finish): 96 tiles each = 3 OBJ sprites
  of 8×4 tiles (192×32 px). `patch_osyare`.
- L/R pills: **System at tiles 528**, **Notebook at 576** — each a 96×32
  assembly of a 64×32 main (8×4) + 32×32 decor (4×4) sprite. Round musical-
  note decorations at tiles 0-31. `patch_osyare_fashion_lr` →
  `_render_lr_pill`. See [lr_pills_notes.md](lr_pills_notes.md).
- 199 additional 32-tile ANCG chunks are clothing textures (not text)
- Labels: Clothes, Makeup, Hair, Finish, System (L), Notebook (R)

**`note_chr.R00`** — Notebook character assets
- ARM9 chunk table: `0x0207EAC8` (12 entries)
- 1 ANCG chunk of 182 tiles

## Tile count reference

| Tiles | Pixel size | Typical use |
|-------|-----------|-------------|
| 16 | varies | Small icons |
| 32 | 8×4 (64×32) or 4×8 | Item list compact labels |
| 48 | 6×8 (48×64) | Card game labels |
| 64 | 8×8 (64×64) | Map labels, minigame elements |
| 96 | 3×32 (192×32) | **Standard button** (3 sprites) |
| 128 | 4×32 (256×32) | Large buttons / result labels |
| 256 | 8×32 (512×32) | Full-width selection labels |
| 384 | 12×32 (768×32) | Item icon sheets |
| 412+ | varies | Full-screen tilesets |
