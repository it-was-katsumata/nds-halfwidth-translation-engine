# NTR-YNAJ-JPN — translation research & patch pipeline

Vibe coded research project for translating *NTR-YNAJ-JPN* (Nintendo DS, 2007) from Japanese to English.

## Disclaimer

This repository contains reverse-engineering tools and translation scripts. It does not contain any ROMs, game assets, or copyrighted material.

To use these tools, you must provide your own legally dumped copy of the game. We do not support or condone piracy.

## Demo

Gameplay footage from the patched ROM running on DeSmuME, playing at
1x (real-time) speed and including the translated tile graphics. Covers
the intro sequence, dining, work shifts, calendar, job hunting,
shopping, meeting characters, side jobs, sevens card game, interviews,
and location info screens.

[Watch the demo on Vimeo](https://vimeo.com/1205638168)

(Also included in-repo: [docs/demo_gameplay.mp4](docs/demo_gameplay.mp4).)

## Overview

The game uses custom script bytecode with a tile-based text encoding system.
English text is rendered using the game's built-in halfwidth font (Group A,
pages 0x90/0x91) — no VWF injection or font modification is needed.

The patch uses a **"JP control flow, EN text bank"** architecture: four
runtime ARM9 hooks redirect text rendering to a packed English text bank
via binary-search remap, while the original Japanese bytecode handles all
control flow unchanged; a fifth hook prints the player's name in half-width
letters. Category B pointer patches cover compositor-rendered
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
- Step 7 draws with Arial, Arial Bold, Arial Narrow Bold, Verdana Bold and
  Verdana Bold Italic. They are found in the usual system font folders; set
  `NANA_FONT_DIR` to point at your own copies
- Your own legally dumped ROM at `roms/YNAJA4_00.nds`

## Generating a patched ROM

### Step 1: Populate the game script from ROM

```bash
python src/populate_script_text.py
```

**Input:** `roms/YNAJA4_00.nds` + `translation_data/script_map.tsv` (6,037 text entries)
**Output:** `translation_data/translated_script.tsv` with the `decoded` column filled from ROM

If `translated_script.tsv` already exists, existing `english`
translations are preserved — only the `decoded` column is regenerated.

**Starter lines.** Most of the script is yours to translate freely, but 1,354 of the 6,037 lines
break something when they are off, so the step fills in our English for them
(`translation_data/starter_lines.tsv`):

| Group | Lines | Why they are fixed |
|-------|-------|--------------------|
| `name` | 130 | Characters, places, jobs, weekdays: the game reuses them all over |
| `layout` | 274 | Map info, Schedule, shop prices, pop-up warnings: small boxes with fixed line breaks |
| `item` | 137 | Gift hints, "Sold ...", "Got ...", "New job added": must match the English buttons |
| `value` | 689 | The game inserts a name or number while it runs |
| `email` | 91 | `FROM:` / `SUBJ:` layout, checked by the build |
| `intro` | 33 | The opening scenes, so there is something to play from the start |

You can reword any of them; keep the placeholders, the line breaks and the names. Their accepted
lint findings are in `starter_allowlist.tsv`. Use `--blank` to start from an empty script.
Every other line starts empty and stays Japanese in the game until you translate it.

### Step 2: Translate

Fill in the `english` column of `translation_data/translated_script.tsv`.

**Important — dynamic placeholders:** Some entries contain placeholders that
the game engine replaces with dynamic values at runtime. These MUST be
preserved exactly in the English translation:

| Placeholder | Inserts | Example |
|-------------|---------|---------|
| `[NAME]` | Character or job name | `Ah! It's time for my [NAME]shift!` |
| `[MONEY]` | Yen amount | `Income: [MONEY] yen.` |
| `[PRICE]` | Price amount | `Fee: [PRICE] yen.` |
| `[TIME]` | Time value | `Let's practice guitar for [TIME] hours.` |
| `[DAYS]` | Day count | `In [DAYS] days at [TIME]...` |
| `[COST]` | Cost amount | `Rent....[COST] yen` |
| `[VAL]` | General number | `I placed [VAL], but it was fun!` |

The `decoded` column shows where they go: `[NAME]` for a name or job, `[VAL]` for any number. In
your English, use the number placeholder from the table that fits; they differ only in the width
the line wrapper reserves.

If a placeholder is removed, the dynamic value will not appear in-game.

**Mind the space after a placeholder.** Character names have none, so `[NAME]'s` and `[NAME]-chan`
are fine (the lint asks you to accept them). Job names bring their own trailing space, so write
`my [NAME]shift` for those. Numbers need one: `[MONEY] yen`.

**Account for dynamic value length.** Placeholders expand to
variable-length text at runtime. Job names inserted by `[NAME]` can be
long. Keep surrounding text short enough that the longest possible
expansion still fits within the screen width.

Line breaks are written as `␤`. A `/` is ordinary text (`pass/fail`).

### Step 2b: Lint translations

```bash
python src/lint_translations.py
```

Fails on unknown `[TOKENS]` (they encode as literal text), placeholders
glued to a word (`[NAME]'s`, `[NAME]-chan`), and English that looks cut off
(`is closed to`, `do y`). Rows that are fine as written go in
`translation_data/lint_allowlist.tsv`, one `ram_va<TAB>check<TAB>note` per
line (`*` as the check accepts every check for that VA). The same file
accepts the placeholder/CMD binding problems reported by Step 4.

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

Each placeholder is bound to a JP CMD of its type (`[NAME]` → name/job
CMD, number placeholders → number CMD). If a placeholder has no matching
CMD, or the JP has a name/number the English never uses, the step stops
and writes the rows to `translation_data/relocate_cmd_report.tsv`. Fix the
translation or allowlist the row (see Step 2b); `--warn-only` builds anyway.
`--out-dir DIR` writes every output somewhere else (handy for diffing).

**Input:** `roms/YNAJA4_00.nds`, `docs/user_encoding.tsv`, `translation_data/translated_wrapped.tsv`, `translation_data/script_map.tsv`
**Output:** `translation_data/script_en.bin`, `script_msg_remap.bin`, `ptr_table_patches.bin`

### Step 4b: Check text coverage

```bash
python src/audit_text_coverage.py
```

Lists Japanese text the game can ask for that the data files do not cover, and exits 1 if there
is any. The hooks match a line by its exact address, so such a line would show in Japanese even
in a finished translation. Rows you have not translated yet are only counted.

### Step 5: Assemble ARM hook stubs

```bash
python src/build_boot_hook.py
```

**Input:** `translation_data/script_en.bin`, `script_msg_remap.bin`
**Output:** `translation_data/boot_hook.bin`, plus the 4-byte `B hook` words
(`*_replacement.bin`) that step 6 plants

Rerun this step whenever step 4 ran: the hook holds the two file sizes, and
steps 6 and 8 refuse a hook built for other files. Hooks 1-4 share one loader
and lookup routine; test it offline with `python src/test_text_hooks.py`.
`--trace` makes a debug build that logs every `Script_Launch` call.

**Hook 5: half-width player name** (`0x023C0E00`). The player types their
name in full-width letters (page `0x93`), which would print double-width in
English text ("K a n a"). Hook 5 replaces the name copy loop in
`Translate_Script_To_TileIndices`' CMD 01 handler (`B` planted at
`0x02029DC8`) and writes full-width `A`-`Z` / `a`-`z` as the half-width
page `0x90` cells; everything else is copied as before (NUL / 16-byte limit,
pairs never split). Test offline with `python src/test_name_hook.py`
(needs `keystone-engine` and `unicorn`).

**Hook 6: half-width player name in the speaker tag** (`0x023C0F00`). The
name tag above the dialog box is drawn by `FUN_02029B38`, which hands the
name to the text renderer with a `BL` at `0x02029B64`. Hook 6 takes that
call: when the string is one of the player's name buffers it copies it
half-width into a scratch buffer (`0x023C1000`) and passes that; any other
name goes through unchanged. Test offline with
`python src/test_name_tag_hook.py`.

### Step 6: Patch ROM

```bash
python src/build_patched_rom.py
```

**Input:** `roms/YNAJA4_00.nds`, `translation_data/boot_hook.bin`, `script_en.bin`, `script_msg_remap.bin`, `ptr_table_patches.bin`
**Output:** `roms/YNAJA4_00_patched.nds`

This step also ends the game's heap at the text bank (`0x02300000`), so the
game can never allocate over the patch. The RAM layout is in
`src/patch_layout.py`.

### Step 7: Bake in translated graphics (buttons + top-screen tiles)

```bash
python src/translate_r00_graphics.py
```

**Input:** `roms/YNAJA4_00_patched.nds` (the text-engine ROM from step 6) + `roms/YNAJA4_00.nds` (original, used as the clean source for the Japanese tiles)
**Output:** `roms/YNAJA4_00_patched.nds` (updated in place)

Steps 1–6 only translate text that flows through the game's text engine.
A large amount of on-screen text is instead **pre-rendered into tile
graphics** inside NitroFS `.R00` files and never touches the text hook:
menu buttons, minigame UI, the name-entry keyboard, dialogue choices, and
full-screen top-screen art such as the Character-Info bio pages. This step
takes the text-engine ROM from step 6 and rewrites those tiles in place so
the graphics match the translated script — it is what turns a
text-only patch into the complete English build.

Each `.R00` holds LZSS-compressed tile chunks indexed by an ARM9 chunk
table. For every element the script decompresses the original Japanese
tiles, erases the JP text (palette-matched fill, or cross-page background
reconstruction for full-screen art), redraws the English in the game's own
palette indices, recompresses, and rewrites the ARM9 chunk-table offsets so
the game can find the new data. It also applies a few fixed-width ARM9
string replacements (Wage, Money, …).

Coverage spans ~30 R00 files. Highlights:

| Area | Examples |
|------|----------|
| Title / system menus | New Game, Continue, Extras, Options, Save, Quit Game, Back |
| Character creation & name entry | Hair/Color/Face/Skin, 19 quiz answers, keyboard tabs (Kana/Kata/A-Z/Kanji), name-entry prompts |
| Notebook | tab labels, PAGE, Back, and the 9 full-screen **Character-Info bio pages** (top screen) |
| World & menus | location buttons, shop items, job listings, map names, fashion menu, schedule + calendar buttons |
| Dialogue | 577 choice buttons + L/R HUD labels |
| Minigames | Sevens (Pass/OK/Continue/Quit, Left/Pass counter plate, 12 opponent name plates), interview, card game, result cards (SUCCESS / GAME OVER / TIME'S UP), topic & ending banners |
| Minigame intros | the 20 rules pages and 20 title cards |
| Job ads | the 58 ad cards on the Find Work screen |

The full per-file ledger is in [docs/r00_audit_ledger.md](docs/r00_audit_ledger.md).

### Step 8: Verify

```bash
python src/verify_patched_rom.py
```

Runs the static checks (48 at the time of writing). Exit 0 on success.

For live in-game introspection (reading VRAM/OAM/IO during a specific
scene, sampling tile layouts, screenshotting a patched render), use
[py-desmume](https://github.com/SkyTemple/py-desmume) — see
[docs/py_desmume_workflow.md](docs/py_desmume_workflow.md). PyNDS was
the previous tool here but only reaches main RAM, so it can't see GPU
state; do not use it for new work.

### Quick build (steps 2b-8 in one go)

```bash
python src/lint_translations.py && python src/wrap_english_lines.py && python src/relocate_script.py && python src/audit_text_coverage.py && python src/build_boot_hook.py && python src/build_patched_rom.py && python src/translate_r00_graphics.py && python src/verify_patched_rom.py
```

### Sample build (no translation work needed)

To try the patch with a small set of pre-translated early game screens:

```bash
python src/lint_translations.py --sample && python src/wrap_english_lines.py --sample && python src/relocate_script.py --sample && python src/build_boot_hook.py && python src/build_patched_rom.py && python src/translate_r00_graphics.py && python src/verify_patched_rom.py
```

This uses `translation_data/sample_translated_script.tsv` (49 entries
covering the intro scene, character names, location info, questions,
job listings, and job help text) to produce a playable patched ROM
without requiring a full translation file. The sample is included in
the repository for reference and to validate the pipeline works
end-to-end with a fresh ROM.

## How the graphics patch fits in

Steps 1–6 produce a **text-engine-only** ROM (`YNAJA4_00_patched.nds`):
everything the engine draws from the script bank (dialogue, menus,
narration) is English, but anything **pre-rendered into tile graphics** is
still Japanese. Step 7 (`src/translate_r00_graphics.py`) runs on that ROM in
place and bakes in the graphics translations — it is the bridge from a
text-only patch to the full English build. It covers two kinds of asset:

- **OBJ sprite labels** — buttons and HUD text assembled from sprite tiles
  (title/system menus, dialogue choices, minigame UI, the name-entry
  keyboard, location/shop/job/map lists).
- **Full-screen BG tiles** — top-screen art with baked-in text, rebuilt
  background-and-all: the 9 Character-Info bio pages and the photo-shoot
  backdrop.

So the full build is steps 1–6 (text engine) followed by step 7 (graphics).
See Step 7 above for the coverage table and
[docs/r00_audit_ledger.md](docs/r00_audit_ledger.md) for the per-file ledger.

## Coverage and known gaps

Coverage is broad but not exhaustive, and was verified by playing the main
game paths rather than every branch. Expect some Japanese to remain:

- **Text-engine lines:** the script translation covers the bulk of in-game
  text, but occasional lines are still Japanese — most noticeably in the
  Sevens card game and the interview minigame.
- **Buttons and labels:** every on-screen button seen during testing is
  English, but some may still be Japanese on untested game paths.
- **Top-screen tile art:** any top-screen graphic not covered by step 7 is
  still Japanese.

Specific baked-in elements known to remain Japanese:

- **Calendar / clock HUD** ("1ヶ月目 01日(金) PM 08:00") — drawn by a runtime
  formatter rather than stored as static tiles.
- **Flea-market money bar and month counter** (`所持金` / `ヶ月目` baked tiles).
  The ARM9 runtime label strings are translated (Money, Wage, …), but the
  on-screen tile version is left Japanese.
- **Character profile / stats panel** on the System menu (st3 profile BG
  tilesets).
- A few minor baked strings (notebook vertical column labels, a minigame
  bonus strip).

Left Japanese by choice: the Sevens ranking emblems (1位–4位) and the
interview round headers (第N回).

See [docs/ram_map.md](docs/ram_map.md) for the R00 format and ARM9 chunk
tables, and [docs/r00_audit_ledger.md](docs/r00_audit_ledger.md) for the
status of every graphics group.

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

With the translated tile graphics baked in (step 7), an extended play
session in TWiLight Menu++ under the DS (NTR) configuration ran cleanly —
roughly 15 minutes of play across multiple screens with no crashes or
rendering issues.

## License

MIT — see [`LICENSE`](LICENSE). The license covers the tooling and analysis
in this repository only; it does not grant any rights to the game's ROM,
assets, or other copyrighted material, which remain the property of their
respective owners.
