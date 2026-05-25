# NTR-YNAJ-JPN — translation research & patch pipeline

Vibe coded research project for translating *NTR-YNAJ-JPN* (Nintendo DS, 2007) from Japanese to English.

## Disclaimer

This repository contains reverse-engineering tools and translation scripts. It does not contain any ROMs, game assets, or copyrighted material.

To use these tools, you must provide your own legally dumped copy of the game. We do not support or condone piracy.

## Demo

Gameplay footage from the patched ROM running on DeSmuME. Covers the
intro sequence, dining, work shifts, calendar, job hunting, shopping,
meeting characters, side jobs, sevens card game, interviews, and
location info screens.

[Watch demo gameplay (docs/demo_gameplay.mp4)](docs/demo_gameplay.mp4)

## Overview

The game uses custom script bytecode with a tile-based text encoding system.
English text is rendered using the game's built-in halfwidth font (Group A,
pages 0x90/0x91) — no VWF injection or font modification is needed.

The patch uses a **"JP control flow, EN text bank"** architecture: four
runtime ARM9 hooks redirect text rendering to a packed English text bank
via binary-search remap, while the original Japanese bytecode handles all
control flow unchanged. Category B pointer patches cover compositor-rendered
text (schedule grid, calendar events, job data). Real-hardware compatible.

For technical details see:

| Document | Contents |
|----------|----------|
| [docs/ram_map.md](docs/ram_map.md) | Memory map, code addresses, hook architecture, text rendering call graph, script region data ranges, Category B tables |
| [docs/text_extraction_findings.md](docs/text_extraction_findings.md) | v6 text extraction pipeline, confidence scoring, coverage results |
| [docs/opcode_table_complete.md](docs/opcode_table_complete.md) | Full parser dispatch table (opcodes 0x00, 0x10-0x16) |

## Requirements

- Python 3.10+
- `ndspy`, `Pillow`, `keystone-engine` (`pip install -r requirements.txt`)
- Your own legally dumped ROM at `roms/YNAJA4_00.nds`

## Generating a patched ROM

### Step 1: Populate the game script from ROM

```bash
python src/populate_script_text.py
```

**Input:** `roms/YNAJA4_00.nds` + `translation_data/script_map.tsv` (6,850 text entries)
**Output:** `translation_data/translated_script.tsv` with the `decoded` column filled from ROM

If `translated_script.tsv` already exists, existing `english`
translations are preserved — only the `decoded` column is regenerated.

### Step 2: Translate

Fill in the `english` column of `translation_data/translated_script.tsv`.

**Important — dynamic placeholders:** Some entries contain placeholders that
the game engine replaces with dynamic values at runtime. These MUST be
preserved exactly in the English translation:

| Placeholder | Inserts | Example |
|-------------|---------|---------|
| `[NAME]` | Character or job name | `Ah! It's time for my [NAME] shift!` |
| `[MONEY]` | Yen amount | `Income: [MONEY] yen.` |
| `[PRICE]` | Price amount | `Fee: [PRICE] yen.` |
| `[TIME]` | Time value | `Let's practice guitar for [TIME] hours.` |
| `[DAYS]` | Day count | `In [DAYS] days at [TIME]...` |
| `[COST]` | Cost amount | `Rent....[COST] yen` |
| `[VAL]` | General number | `I placed [VAL], but it was fun!` |

If a placeholder is removed, the dynamic value will not appear in-game.

**Never place text directly after a placeholder without a space.** Some
dynamic values include trailing spaces at runtime. Writing `[NAME]'s` or
`[MONEY]yen` will produce visible gaps or broken wrapping. Always ensure
a space or line break follows every placeholder.

**Account for dynamic value length.** Placeholders expand to
variable-length text at runtime. Job names inserted by `[NAME]` can be
long. Keep surrounding text short enough that the longest possible
expansion still fits within the screen width.

### Step 3: Wrap English text

```bash
python src/wrap_english_lines.py
```

**Input:** `translation_data/translated_script.tsv`
**Output:** `translation_data/translated_wrapped.tsv`

Applies VA-aware line wrapping — each text range gets the correct width
for its game screen:

| Screen | Width | Max lines |
|--------|-------|-----------|
| Dialog (default) | 38 chars | 3 |
| Question bubbles | 16 chars | 3 |
| Item descriptions | 14 chars | 6 |
| Schedule grid | 26 chars | 3 |
| Job listings / help | 28 chars | 8 |
| Memo (bottom screen) | 32 chars | 8 |
| Narration / emails | 34 chars | 9 |
| Location info (bubble) | 15 chars | 6 |
| Location names | preserved | — |

Truncation warnings are printed for any entry that exceeds its max lines.

### Step 4: Build text bank and remap

```bash
python src/relocate_script.py
```

**Input:** `roms/YNAJA4_00.nds`, `docs/user_encoding.tsv`, `translation_data/translated_wrapped.tsv`, `translation_data/script_map.tsv`
**Output:** `translation_data/script_en.bin`, `script_msg_remap.bin`, `ptr_table_patches.bin`

### Step 5: Assemble ARM hook stubs

```bash
python src/build_boot_hook.py
```

**Input:** `translation_data/script_en.bin`, `script_msg_remap.bin`
**Output:** `translation_data/boot_hook.bin`

### Step 6: Patch ROM

```bash
python src/build_patched_rom.py
```

**Input:** `roms/YNAJA4_00.nds`, `translation_data/boot_hook.bin`, `script_en.bin`, `script_msg_remap.bin`, `ptr_table_patches.bin`
**Output:** `roms/YNAJA4_00_patched.nds`

### Step 7: Translate R00 graphics

```bash
python src/investigation/translate_r00_graphics.py
```

**Input:** `roms/YNAJA4_00_patched.nds` (from step 6), `roms/YNAJA4_00.nds` (original)
**Output:** `roms/YNAJA4_00_patched.nds` (updated in place)

Replaces pre-rendered Japanese button graphics with English equivalents
in two NitroFS R00 files:

| File | Elements | Labels |
|------|----------|--------|
| `bmp/st1.R00` | Character creation | Hair, Color, Fit, Color, Face, Skin |
| `bmp/st0.R00` | Quiz answer buttons | Work, Play, Neither, Study, Sports, etc. (19 labels) |

Each R00 file contains LZSS-compressed ANCG tile chunks indexed by an ARM9
chunk table. The script decompresses the original tiles, renders English
text using palette-matched 4bpp indices, recompresses, and updates the ARM9
chunk table offsets so the game can locate the new data.

### Step 8: Verify

```bash
python src/verify_patched_rom.py
```

Runs 22 static checks. Exit 0 on success.

For live in-game introspection (reading VRAM/OAM/IO during a specific
scene, sampling tile layouts, screenshotting a patched render), use
[py-desmume](https://github.com/SkyTemple/py-desmume) — see
[docs/py_desmume_workflow.md](docs/py_desmume_workflow.md). PyNDS was
the previous tool here but only reaches main RAM, so it can't see GPU
state; do not use it for new work.

### Quick build (steps 3-8 in one go)

```bash
python src/wrap_english_lines.py && python src/relocate_script.py && python src/build_boot_hook.py && python src/build_patched_rom.py && python src/investigation/translate_r00_graphics.py && python src/verify_patched_rom.py
```

### Sample build (no translation work needed)

To try the patch with a small set of pre-translated early game screens:

```bash
python src/wrap_english_lines.py --sample && python src/relocate_script.py --sample && python src/build_boot_hook.py && python src/build_patched_rom.py && python src/investigation/translate_r00_graphics.py && python src/verify_patched_rom.py
```

This uses `translation_data/sample_translated_script.tsv` (49 entries
covering the intro scene, character names, location info, questions,
job listings, and job help text) to produce a playable patched ROM
without requiring a full translation file. The sample is included in
the repository for reference and to validate the pipeline works
end-to-end with a fresh ROM.

## Translated graphics

Some on-screen text is pre-rendered into 4bpp tile graphics inside
NitroFS R00 files and bypasses the text hook system. Step 7 replaces
these with English equivalents by editing the tile data directly:

| Screen | File | Labels translated |
|--------|------|-------------------|
| Character creation | `bmp/st1.R00` | Hair, Color, Fit, Color, Face, Skin |
| Quiz answers | `bmp/st0.R00` | 19 answer buttons (Work, Play, Neither, etc.) |
| Location buttons | `bmp/loc_com.R00` | 107 action/menu buttons (Go Shopping, etc.) |
| Fashion menu | `bmp/osyare.R00` | Clothes, Makeup, Hair, Finish |
| Dialogue choices | `bmp/scenario_chr.R00` | 577 dialogue choice buttons + L/R HUD labels |
| System menu | `bmp/st3.R00` (chunk 7) | Save, Options, Quit Game, Back |

## Known untranslatable elements

The following on-screen text is pre-rendered into graphics and is not
yet translated:

- Calendar HUD ("1ヶ月目 01日(金) PM 08:00")
- Title screen menu buttons
- Character creation Back/OK buttons (complex multi-element sprites)
- Price/balance displays ("所持金", "利用料金")

See [docs/ram_map.md](docs/ram_map.md) for details on the R00 format and
ARM9 chunk tables.

## Hardware testing

The patched ROM has been tested on a Nintendo 3DS using TWiLight Menu++
with the following settings:

**Maximum constraint** (proves logic under hardware bottleneck):
VRAM Mode: Original, CPU Speed: NTR (67 MHz), Card Read DMA: Off.

**Timing verification** (realistic play conditions):
VRAM Mode: Original, CPU Speed: NTR, Card Read DMA: On,
Async Card Read: On.

Initial scene, location visits, schedule grid, dialog, narration,
location info bubbles, and card game text all render correctly.

## License

MIT — see [`LICENSE`](LICENSE). The license covers the tooling and analysis
in this repository only; it does not grant any rights to the game's ROM,
assets, or other copyrighted material, which remain the property of their
respective owners.
