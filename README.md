# NTR-YNAJ-JPN — translation research & patch pipeline

Vibe coded research project for translating *Nana: Live Staff Mass Recruiting! Beginners Welcome* (Nintendo DS, 2007, game code NTR-YNAJ-JPN) from Japanese to English.

## Disclaimer

This repository contains reverse-engineering tools, translation scripts, and an English translation of part of the game's text. It does not contain the ROM, the game's files, or its full Japanese script. A few notes and label lists quote short Japanese strings, and the docs include gameplay footage and map screenshots. All of that belongs to its owners.

To use these tools, you must provide your own legally dumped copy of the game. We do not support or condone piracy.

## Demo

Gameplay footage from the patched ROM running in BizHawk, playing at
1x (real-time) speed and including the translated tile graphics. Covers
the title menus, character creation, the intro, meeting the characters,
sleeping, shopping, saving, makeup, the Notebook (schedule, jobs,
character info, items), dining, the Sevens card game and a side job.

This footage is from June 2026 and is older than the Schedule, job, minigame and status
screens listed under step 7.

[Watch the demo on Vimeo](https://vimeo.com/1205638168)

(Also included in-repo: [docs/demo_gameplay.mp4](docs/demo_gameplay.mp4).)

**New (December 2026):** [V1 and V2 side by side](docs/videos/comparison_v1_v2.mp4) and
[V2 on its own](docs/videos/demo_v2_2026-12-22.mp4). The [video page](docs/videos/README.md) lists
good moments to look at.

## Overview

The game uses custom script bytecode with a tile-based text encoding system.
English text is rendered using the game's built-in halfwidth font (Group A,
pages 0x90/0x91) — no VWF injection or font modification is needed.

The patch uses a **"JP control flow, EN text bank"** architecture. The
original Japanese bytecode handles all control flow unchanged, and ten small
ARM9 hooks change what is drawn:

| Hooks | What they do |
|-------|--------------|
| 1-4 | Redirect text rendering to a packed English text bank, by exact address (binary-search remap) |
| 5-6 | Print the player's name in half-width letters, in text and in the speaker tag |
| 7-8 | Draw the dates as "Fri 1st" (Schedule tab) and "1st month  Fri 1st" (top-screen box) |
| 9 | Writes " yen" after item prices |
| 10 | Draws the date on the profile page as "1st month  Fri 1st" |

Category B pointer patches cover compositor-rendered text (schedule grid,
calendar events, job data, shift status line).

For technical details see:

| Document | Contents |
|----------|----------|
| [docs/ram_map.md](docs/ram_map.md) | Memory map, code addresses, hook architecture, text rendering call graph, script region data ranges, Category B tables |
| [docs/text_extraction_findings.md](docs/text_extraction_findings.md) | v6 text extraction pipeline, confidence scoring, coverage results |
| [docs/opcode_table_complete.md](docs/opcode_table_complete.md) | Full parser dispatch table (opcodes 0x00, 0x10-0x16) |
| [docs/SCREEN_RECIPES.md](docs/SCREEN_RECIPES.md) | **How to get around the game**: map screenshots, where to tap for each location, what each one contains, and routes to harder screens (job interview, shift screen, emails) |
| [docs/NAVIGATION_GUIDE.md](docs/NAVIGATION_GUIDE.md) | Menus and boot sequence, written for driving BizHawk from scripts |

## Requirements

- Python 3.11
- `pip install -r requirements.txt` (`ndspy`, `Pillow`, `numpy`, `keystone-engine`; `unicorn` for the hook tests)
- Step 7 draws with Arial, Arial Bold, Arial Narrow Bold, Verdana Bold and
  Verdana Bold Italic, and Segoe UI Symbol for the ★ on six job buttons. They are found in the usual system font folders; set
  `NANA_FONT_DIR` to point at your own copies
- Your own legally dumped ROM at `roms/YNAJA4_00.nds`

## Generating a patched ROM

### Step 1: Populate the game script from ROM

```bash
python src/populate_script_text.py
```

**Input:** `roms/YNAJA4_00.nds` + `translation_data/script_map.tsv` (6,021 text entries)
**Output:** `translation_data/translated_script.tsv` with the `decoded` column filled from ROM

If `translated_script.tsv` already exists, existing `english`
translations are preserved — only the `decoded` column is regenerated. The previous
file is kept as `translated_script.tsv.bak`. If a translated line has an address that is
not in the script map, the step stops and lists it instead of dropping it.

**Starter lines.** Most of the script is yours to translate freely, but 1,384 of the 6,021 lines
break something when they are off, so the step fills in our English for them
(`translation_data/starter_lines.tsv`):

| Group | Lines | Why they are fixed |
|-------|-------|--------------------|
| `name` | 130 | Characters, places, jobs, weekdays: the game reuses them all over |
| `layout` | 274 | Map info, Schedule, shop prices, pop-up warnings: small boxes with fixed line breaks |
| `item` | 137 | Gift hints, "Sold ...", "Got ...", "New job added": must match the English buttons |
| `value` | 719 | The game inserts a name or number while it runs |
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
| `[PARTNER]` | The character who likes the player most (endings) | see the `decoded` column |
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
`translation_data/lint_allowlist.tsv` (create it when you need it), one
`ram_va<TAB>check<TAB>note` per line (`*` as the check accepts every check for
that VA). The same file accepts the placeholder/CMD binding problems reported
by Step 4. The starter lines bring their own, in `starter_allowlist.tsv`.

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
| Staff credits | 40 chars, line breaks kept | 12 |
| Location info (bubble) | 16 chars | 6 |
| Shift screen warnings | 20 chars | 2 |
| Name entry prompts | 18 chars | 1 |
| Location names | preserved | — |

The step stops when an entry needs more lines than its screen has, or when a single
word is wider than its screen.

### Step 4: Build text bank and remap

```bash
python src/relocate_script.py
```

Each placeholder is bound to a JP CMD of its type (`[NAME]` → name/job
CMD, number placeholders → number CMD). If a placeholder has no matching
CMD, or the JP has a name/number the English never uses, the step stops
and writes the rows to `translation_data/relocate_cmd_report.tsv`. Fix the
translation or allowlist the row (see Step 2b); `--warn-only` builds anyway. It also
stops when a name or number would be printed in front of an English sentence that
does not use it, and when a character is missing from the game's font.
`--out-dir DIR` writes every output somewhere else (handy for diffing).

**Input:** `roms/YNAJA4_00.nds`, `docs/user_encoding.tsv`, `translation_data/translated_wrapped.tsv`, `translation_data/script_map.tsv`
**Output:** `translation_data/script_en.bin`, `script_msg_remap.bin`, `ptr_table_patches.bin`

### Step 4b: Check text coverage

```bash
python src/audit_text_coverage.py
```

Lists Japanese text the game can ask for that the data files do not cover, and exits 1 if there
is any. The hooks match a line by its exact address, so such a line would show in Japanese even
in a finished translation. Rows you have not translated yet are only counted. It also fails on a
row that starts before the real line: such a row shows the line twice, once with garbage in front.

### Step 5: Assemble ARM hook stubs

```bash
python src/build_boot_hook.py
```

**Input:** `translation_data/script_en.bin`, `script_msg_remap.bin`
**Output:** `translation_data/boot_hook.bin`. Step 6 plants the branches to the hooks; all
hook addresses are in `src/patch_layout.py`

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

**Hooks 7-10: dates and prices.** Hook 7 (`0x023C1100`) draws the Schedule tab
and Hook 8 (`0x023C1300`) the first line of the top-screen date box; step 7
fills in their artwork. Hook 9 (`0x023C15A0`) writes " yen" in the item price
bubble. Hook 10 (`0x023C4C00`) places the profile page's date. Test them offline with
`python src/test_date_price_hooks.py` and `python src/test_profile_date_hook.py`. Details are in [docs/ram_map.md](docs/ram_map.md).

### Step 6: Patch ROM

```bash
python src/build_patched_rom.py
```

**Input:** `roms/YNAJA4_00.nds`, `translation_data/boot_hook.bin`, `script_en.bin`, `script_msg_remap.bin`, `ptr_table_patches.bin`
**Output:** `roms/YNAJA4_00_patched.nds`

This step also ends the game's heap at the text bank (`0x02300000`), so the
game can never allocate over the patch. The RAM layout is in
`src/patch_layout.py`.

It also fixes one bug of the original game: in the Sales Pitch minigame, two of
the three speeches were followed by questions about another speech. Each now
gets its own questions (two pointers, `SALES_PITCH_LISTS`). The Japanese game
behaves the same way, so this is a fix, not a translation.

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
the game can find the new data.

Running this step again on its own output gives the same ROM. It stops when a label is
missing, empty or too long for its button. `--skip NAME ...` leaves groups of pictures
out; `--help` lists the names.

Coverage spans ~30 R00 files. Highlights:

| Area | Examples |
|------|----------|
| Title / system menus | New Game, Continue, Extras, Options, Save, Quit Game, Back |
| Character creation & name entry | Hair/Color/Face/Skin, 19 quiz answers, keyboard tabs (Kana/Kata/A-Z/Kanji), name-entry prompts |
| Notebook | tab labels, PAGE, Back, and the 9 full-screen **Character-Info bio pages** (top screen) |
| World & menus | location buttons, shop items, job listings, map names, fashion menu, schedule + calendar buttons |
| Dialogue | 577 choice buttons + L/R HUD labels |
| Minigames | Sevens (Pass/OK/Continue/Quit, Left/Pass counter plate, 12 opponent name plates), interview, card game, result cards (WELL DONE / GAME OVER / YOUR TIME IS UP!), topic & ending banners |
| Minigame intros | the 20 rules pages and 20 title cards |
| Dates and money | top-screen date box, Schedule header, tab, weekdays and Today button, shop and flea-market money bar |
| Jobs | the 58 ad cards on the Find Work screen, and the work shift screen (labels, units, weekdays) |
| Status & makeup | the ten skill ratings, the Makeup panel headings, the Hair & Makeup meter |

The English is in `translation_data/*_labels.tsv`. How the files were worked through is
recorded in [docs/r00_audit_ledger.md](docs/r00_audit_ledger.md) (May and June 2026).

### Step 8: Verify

```bash
python src/verify_patched_rom.py
```

Runs the static checks: the hooks and their branches, the text files, every patched
pointer, every redrawn picture (it must unpack and lie inside its file), and that no
other file changed. Exit 0 on success. `--graphics` also runs step 7 again and requires
the same ROM (about a minute and a half).

For live in-game introspection (reading VRAM/OAM/IO during a specific
scene, sampling tile layouts, screenshotting a patched render), use BizHawk
with its Lua scripting, as the recent work did, or
[py-desmume](https://github.com/SkyTemple/py-desmume) — see
[docs/py_desmume_workflow.md](docs/py_desmume_workflow.md). PyNDS only
reaches main RAM, so it can't see GPU state.

After a rebuild, start the game fresh: emulator save states keep the old text
and graphics in memory, and loading one from another build can crash the game.

### Quick build (steps 2b-8 in one go)

```bash
python src/lint_translations.py && python src/wrap_english_lines.py && python src/relocate_script.py && python src/audit_text_coverage.py && python src/build_boot_hook.py && python src/build_patched_rom.py && python src/translate_r00_graphics.py && python src/verify_patched_rom.py
```

### Sample build (no translation work needed)

To try the patch with a small set of pre-translated early game screens:

```bash
python src/lint_translations.py --sample && python src/wrap_english_lines.py --sample && python src/relocate_script.py --sample && python src/build_boot_hook.py && python src/build_patched_rom.py && python src/translate_r00_graphics.py && python src/verify_patched_rom.py
```

This uses `translation_data/sample_translated_script.tsv` (46 entries
covering the intro scene, a character name, location info, questions,
the name prompts, and job help text) to produce a playable patched ROM
without a translation of your own. All menus and buttons are English
(step 7); other text stays Japanese. It also validates that the pipeline
works end-to-end with a fresh ROM.

### For maintainers: updating the starter lines

```bash
python src/export_starter_lines.py
```

Rewrites `starter_lines.tsv`, `starter_allowlist.tsv` and the sample from a
finished `translated_script.tsv`. Run it after rewording one of those lines.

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
See Step 7 above for the coverage table.

## Coverage and known gaps

This section describes a finished translation. The repository ships all of the
English artwork and 1,384 of the 6,021 text lines; the rest is up to you.

- **Text:** the data files cover every line the game can ask for, as far as a
  walk through all stored pointers and dialogue scripts can tell (step 4b). Text
  that the game assembles in some other way would not show up there.
- **Artwork:** all the Japanese found so far is translated, apart from the list below. The
  main paths were played, not every branch.

Left Japanese by choice:

- the copyright line and the kana keyboards
- the staff names in the ending credits (the band line-up after them is in English)
- print that is part of a drawing: shop signs and posters in the backgrounds, the covers
  of a few items (a manga, a sake bottle, two tickets), and the body text of the Album's
  magazine pages, which is too small to be real letters
- two faint lines at the top of Album picture 13, which cannot be read
- the small vertical headline of Album picture 12, the あ of the MESSAGE icon in Options,
  and ナナ under the title logo, which is part of the logo

Changed from the original game: the Sales Pitch quiz asks about the speech you just heard
(see step 6).

See [docs/ram_map.md](docs/ram_map.md) for the R00 format and ARM9 chunk
tables.

## Where it was tested

| Build | Emulators | Nintendo 3DS (TWiLight Menu++) |
|-------|-----------|--------------------------------|
| V1, up to June 2026 | BizHawk, DeSmuME | Yes, with the settings below |
| V2, December 2026 | BizHawk (melonDS core), DeSmuME | **Not yet** |

V2 adds the heap limit, hooks 5-10 and the newer artwork, so the hardware results below
do not cover it. It also passes the checks of step 8 and the offline hook tests. If you try
it on a real console, please open an issue with what you find.

### Hardware results for V1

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
