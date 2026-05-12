# NTR-YNAJ-JPN — translation research & patch pipeline

Vibe coded research project for translating *NTR-YNAJ-JPN* (Nintendo DS, 2007) from Japanese to English.

## Disclaimer

This repository contains reverse-engineering tools and translation scripts. It does not contain any ROMs, game assets, or copyrighted material.

To use these tools, you must provide your own legally dumped copy of the game. We do not support or condone piracy.

## Overview

The game uses **custom script bytecode** (not ROM plaintext Shift-JIS) that is
interpreted at runtime and passed through **Translate_Script_To_TileIndices** to
**F0xx-style** VRAM tile indices. Font data in `**BMP/CHARA.R00`** is
**LZSS-compressed** 4bpp tile payload (see `analysis_findings.md`). Dialog and
**89×** TMGS↔internal pairs also tie into ROM tables and RAM-resident
structures documented in this repo.

**Setup:** Python 3 with `ndspy` and `Pillow` (1BPP/PNG, some glyph tools). Place
the ROM at `roms/YNAJA4_00.nds` if you use extraction scripts. Run tools from
the project root:

```bash
python src/<script>.py
```

**Primary references**


| Document                                                                 | Contents                                                                                                                                                 |
| ------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [docs/legacy/analysis_findings.md](docs/legacy/analysis_findings.md)     | Legacy: LZSS proof, call chain, encoding vs ROM, dialog font layout, decoder rules (unmaintained — see `ram_map.md` for current reference) |
| [docs/ram_map.md](docs/ram_map.md)                                       | Main-RAM regions, script-engine `script_state` struct, hook-region map, code addresses (`Script_Launch`, `Dialogue_Script_Parser`, `OP11_Dispatch`, ...) |
| [docs/encoding_second_byte_model.md](docs/encoding_second_byte_model.md) | Two-byte script model, 1BPP vs 4096 digraphs, runtime table                                                                                              |
| [docs/encoding_coverage_stats.md](docs/encoding_coverage_stats.md)       | 4352-key matrix fill stats, regen one-liner                                                                                                              |
| [docs/encoding_category_map.tsv](docs/encoding_category_map.tsv)         | Category ranges (kana / hira / kanji / kata-half) — used for matcher filtering                                                                           |
| [docs/encoding_validation_report.md](docs/encoding_validation_report.md) | Cross-checks: page-byte freq scan, ROM `encoding_map`, CHARA chunk relation                                                                              |


---

## Current status


| Area                       | Status                                                                                                                                                                                                                                                                                      |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| ROM file inventory         | **Done** — NitroFS catalogued (see `extract_nds` / `extract_binaries`)                                                                                                                                                                                                                      |
| ARM9 image                 | **Available** in `binaries/arm9.bin` (loads at `0x02000000` per header)                                                                                                                                                                                                                     |
| `CHARA.R00` / LZSS         | **Verified** — ROM loader, LZSS wrapper/inner, decode to `0x021C96C0` (see `analysis_findings.md`)                                                                                                                                                                                          |
| Script → F0xx path         | **Mapped** (Ghidra) — `Dialogue_Script_Parser` → `Draw_Translated_String` → `Translate_Script_To_TileIndices` @ `0x02029CB4` — dynamic **RAM** table; pointer slot `0x0202A150`, u16s at `ptr+0x3C` (see `ram_map.md`, `inspect_tile_table_ptr.py`)                                         |
| 1BPP staff font in RAM     | **Located** @ `0x0206A276` — `extract_1bpp_font_sheet.py` → `ynaj_1bpp_font.png` + `1bpp_font_viewer.html`                                                                                                                                                                                  |
| Dialog-font layout (RAM)   | **Solved** — Group A (6×12 kana) @ `0x0206A276`, Group B (12×12 kanji) @ `0x0206A8F4`. Extract via `dump_dialog_font.py`. See *Dialog font groups* in `analysis_findings.md`                                                                                                                |
| **Script encoding matrix** | **Done** — `docs/user_encoding.tsv` (1696 mappings, user-confirmed `0x90.0x10..0x9F.0x8F`). 662 cells explicitly marked `[noise]`/`[unused]`. Category ranges in `docs/encoding_category_map.tsv`                                                                                           |
| Main RAM / VRAM dumps      | **Present** under `translation_data/paired_dumps/`, `translation_data/glyph_search/` (4MB linear `0x02000000` main RAM, 13 paired sample/VRAM captures for ground-truth validation)                                                                                                                     |
| **Script decoder**         | **Done** — `src/script_decoder.py` (sticky-page-state model, all rules ghidra-validated). 100.0% glyph-token coverage on the 12,220-frame corpus; 6,320 dialog messages fully decoded; 13/13 paired samples match on-screen rendering. See `decode_script.py` / `compare_paired_samples.py` |
| Translation / patch        | **Working end-to-end** (autoload-extension hook + runtime translation; see *Patch architecture* below)                                                                                                                                                                                      |


### Translation pipeline (when units exist)

`extract_translation_units.py` → `translation_sheet` → preflight / apply / verify
(see [Script reference — Translation](#translation-pipeline-1)) once a **script
source map** compatible with recovered bytecode is in place. The old
Shift-JIS-only scrapers are not the story for this game.

### Patch architecture (current — "JP control flow, EN text bank")

The parser walks **original JP bytecode** for all control flow (JUMP
distances, conditionals, scene-control opcodes). Only text rendering
is redirected to English via two complementary paths:

**Path 1 — Dialog text (Translate hook):**
When the parser hits a text message (default case), it calls
`Translate_Script_To_TileIndices` (`0x02029CB4`), which is **hooked**
to redirect the text pointer from the JP address to a packed EN text
bank via binary search of a sparse remap table. This avoids the 16-bit
JUMP/3 skip-distance overflow that occurs when EN text (~22% longer)
is substituted into a monolithic bytecode blob.

**Path 2 — Narration / questions / UI / menus (Hook 3):**
Full-screen narration, multiple-choice questions, location info,
item descriptions, job listings, and notification popups are
rendered by `FUN_0202603c` (universal text renderer). **Hook 3**
intercepts this function and redirects script-region pointers to
the EN text bank via the same binary-search remap.

**Path 3 — Category B pointer patches (compositor text):**
Six compositor functions build text into temporary buffers, bypassing
all hooks. For these, the **source pointer tables** in the ARM9 are
patched at build time to point to EN text in the text bank. Covers:
day names, job names, job descriptions, character/band events,
schedule fixed text (expenses, rent, payday), and menu options
(230 pointer patches total).

**Hook mechanism:**

1. ARM9 is extended with hook init-data + a third autoload-list entry.
   The BIOS autoload walker copies the hook stubs to `0x023C0000` at boot.
2. **Hook 1** (`Script_Launch`, 632 B at `0x023C0000`):
   - Phase 1 (first call): loads `/sou/script_en.bin` to `0x02300000`
     (EN text bank) and `/sou/script_remap.bin` to `0x0234C000` (remap)
   - Phase 2: binary-search remap for r0; translates narration entries
   - Trace + chain to `Script_Launch + 4`
3. **Hook 2** (`Translate_Script_To_TileIndices`, 156 B at `0x023C0400`):
   - Bounds-check r0, binary-search remap, redirect to EN text bank
   - Catches all dialog rendering from the parser's default case
4. **Hook 3** (`FUN_0202603c`, 424 B at `0x023C0800`):
   - Self-initializing (loads NitroFS files on first call)
   - Bounds-check r0, binary-search remap, redirect to EN text bank
   - Catches narration, questions, location info, menus, notifications

Real-hardware compatible: zero secure-area patches, no Blowfish work,
NDS header CRC recomputed by ndspy on save.


| Build step                        | Tool                        | Output                                                                                                  |
| --------------------------------- | --------------------------- | ------------------------------------------------------------------------------------------------------- |
| 1. VA-aware wrap EN text          | `src/wrap_english_lines.py` | `translation_data/translated_wrapped.tsv`                                         |
| 2. Build EN text bank + remap     | `src/relocate_script.py`    | `script_en.bin` (~306 KB), `script_msg_remap.bin` (7,493 entries), `ptr_table_patches.bin` (230 Cat-B patches) |
| 3. Assemble ARM hook stubs        | `src/build_boot_hook.py`    | `boot_hook.bin` (2,472 B: 3 hooks)                                         |
| 4. Patch ROM + Category B ptrs    | `src/build_patched_rom.py`  | `roms/YNAJA4_00_patched.nds`                                                |
| 5. Static-check 21 invariants     | `src/verify_patched_rom.py` | exit 0 on success                                                           |


---

## Reproducing the full pipeline from your own ROM

Everything in `translation_data/` is gitignored. To recreate it from scratch, dump
your own copy of YNAJA4 to `roms/YNAJA4_00.nds` and run the scripts in this
order. The two source-of-truth inputs that ship with the repo are
`docs/user_encoding.tsv` (1696 hand-curated cell→character mappings) and
the `docs/encoding_*.md` reference docs; everything else is regenerable.

### Phase 1 — ROM extraction (one-time)


| #   | Script                    | Input                | Output                                           |
| --- | ------------------------- | -------------------- | ------------------------------------------------ |
| 1.1 | `extract_nds.py`          | `roms/YNAJA4_00.nds` | `extracted_files/` (NitroFS tree)                |
| 1.2 | `extract_binaries.py`     | `roms/YNAJA4_00.nds` | `binaries/arm9.bin`, `arm7.bin`, overlay `*.bin` |
| 1.3 | `check_post_arm9_data.py` | `binaries/arm9.bin`  | stdout report (post-ARM9 trailer scan)           |


### Phase 2 — R00 / LZSS decompression


| #   | Script                        | Input                           | Output                          |
| --- | ----------------------------- | ------------------------------- | ------------------------------- |
| 2.1 | `decode_chara_font_chunks.py` | `extracted_files/BMP/CHARA.R00` | `translation_data/chara_lzss_chunks/` |
| 2.2 | `decompress_all_and_scan.py`  | every `extracted_files/*.R00`   | `decompressed/`                 |
| 2.3 | `catalog_r00_headers.py`      | `extracted_files/*.R00`         | `translation_data/r00_*.json/csv`     |


`lzss.py` and `lzss_compress.py` are libraries (decoder/encoder), used by the others.

### Phase 3 — Encoding matrix (depends on `docs/user_encoding.tsv`)


| #   | Script                              | Input                                                                        | Output                                                 |
| --- | ----------------------------------- | ---------------------------------------------------------------------------- | ------------------------------------------------------ |
| 3.0 | `regen_encoding_pipeline.py`        | `docs/user_encoding.tsv`, `translation_data/encoding_inferred.tsv`*                | runs 3.1–3.5 in order                                  |
| 3.1 | `build_encoding_reference.py`       | `translation_data/encoding_inferred.tsv`*                                          | `translation_data/encoding_reference.tsv`                    |
| 3.2 | `build_encoding_full_coverage.py`   | `encoding_reference.tsv`, `encoding_inferred.tsv`*, `docs/user_encoding.tsv` | `translation_data/encoding_full_coverage.tsv`                |
| 3.3 | `list_encoding_gaps.py`             | `encoding_full_coverage.tsv`                                                 | `translation_data/encoding_gaps_*.tsv`                       |
| 3.4 | `build_transcription_tool_html.py`  | gap TSVs + `docs/user_encoding.tsv`                                          | `translation_data/transcription_tool.html`                   |
| 3.5 | `validate_encoding_inferred.py`     | `encoding_inferred.tsv`* + 4 MB RAM dump                                     | `docs/encoding_validation_report.md`                   |
| —   | `encoding_rom_map.py`               | `roms/YNAJA4_00.nds`                                                         | `translation_data/encoding_map_*.tsv` (ROM F0/FB pair table) |
| —   | `extract_encoding_table.py`         | `roms/YNAJA4_00.nds`                                                         | `translation_data/encoding_map_`*                            |
| —   | `append_encoding_inferred_batch.py` | `<batch.tsv>` arg                                                            | appends to `translation_data/encoding_inferred.tsv`*         |


`*` = `encoding_inferred.tsv` is a curated, hand-edited pre-fill set. Build it
incrementally with `append_encoding_inferred_batch.py` from your own glyph IDs;
its history is the bulk of the encoding research effort.

### Phase 4 — Glyph / font extraction (depends on a 4 MB main-RAM dump)

Capture `translation_data/paired_dumps/main_ram_4mb.bin` from no$gba/melonDS while
the in-game staff/dialog font is loaded (linear, 4,194,304 bytes, file
offset 0 = `0x02000000`).


| #   | Script                       | Input                                    | Output                                                                  |
| --- | ---------------------------- | ---------------------------------------- | ----------------------------------------------------------------------- |
| 4.1 | `extract_1bpp_font_sheet.py` | 4 MB RAM dump                            | `translation_data/ynaj_1bpp_font.png`                                         |
| 4.2 | `dump_dialog_font.py`        | 4 MB RAM dump                            | `translation_data/dialog_font_kana.png`, `dialog_font_kanji.png`              |
| 4.3 | `build_glyph_atlas.py`       | 4 MB RAM dump                            | `translation_data/ynaj_glyph_atlas.png` + `.json`                             |
| 4.4 | `auto_identify_glyphs.py`    | 4 MB RAM dump                            | `translation_data/encoding_gaps_auto_id_batch.tsv`, `transcription_tool.html` |
| 4.5 | `match_glyphs_to_jis.py`     | 1BPP PNG + `docs/user_encoding.tsv`      | `translation_data/glyph_match_candidates.tsv`                                 |
| 4.6 | `render_unknown_glyphs.py`   | 4 MB RAM dump + `docs/user_encoding.tsv` | `translation_data/unknown_glyphs/*.png`                                       |
| 4.7 | `find_wrong_mappings.py`     | `docs/user_encoding.tsv`                 | `translation_data/suspect_mappings.tsv`                                       |
| —   | `inspect_tile_table_ptr.py`  | 4 MB RAM dump                            | stdout (u32 @ 0x0202A150 + u16 list at +0x3C)                           |
| —   | `inspect_ram_address.py`     | DeSmuME state blob OR 4 MB dump + VA arg | stdout                                                                  |


### Phase 5 — Script decode (Japanese bytecode → readable text)


| #   | Script                       | Input                                                                          | Output                                                                       |
| --- | ---------------------------- | ------------------------------------------------------------------------------ | ---------------------------------------------------------------------------- |
| 5.1 | `decode_script.py`           | breakpoint capture (`translation_data/bp_fn_hits_nogba/`) + `docs/user_encoding.tsv` | `translation_data/decoded_script.tsv` (12,220 frames)                              |
| 5.2 | `extract_static_strings.py`† | `binaries/arm9.bin` + `docs/user_encoding.tsv`                                 | `translation_data/static_strings_all.tsv`, `static_strings_clean.tsv` (5,704 rows) |
| 5.3 | `compare_paired_samples.py`  | 13 paired RAM+VRAM dumps + `docs/user_encoding.tsv`                            | `translation_data/paired_comparison/sample_*.png` + `index.html`                   |
| —   | `script_decoder.py`          | (library)                                                                      | sticky-page-state decoder used by 5.1 / 5.3                                  |
| —   | `export_tile_id_bitmaps.py`  | VRAM tilemap                                                                   | `translation_data/tile_id_export/`                                                 |


`†` `extract_static_strings.py` is referenced in the next phase but currently
absent from the repo; the static-strings TSV ships as a research artifact in
`translation_data/` (regen path TBD).

### Phase 6 — Translation


| #   | Script                                            | Input                                               | Output                                       |
| --- | ------------------------------------------------- | --------------------------------------------------- | -------------------------------------------- |
| 6.1 | `extract_translation_units.py`                    | `translation_data/static_strings_clean.tsv`               | `translation_data/translation_units.csv` + `.json` |
| 6.2 | `export_translation_sheet.py`                     | `translation_units.csv`                             | `translation_data/translation_sheet.csv`           |
| 6.3 | `auto_translate_sheet_ollama.py`                  | `translation_sheet.csv` + Ollama LLM                | `translation_data/translation_sheet_mt.csv`        |
| 6.4 | `preflight_inplace_patch.py`                      | `translation_sheet.csv` + `roms/YNAJA4_00.nds`      | `translation_data/inplace_preflight_report.csv`    |
| 6.5 | `apply_inplace_patch.py` *(legacy in-place mode)* | `translation_sheet.csv` + `roms/YNAJA4_00.nds`      | `roms/YNAJA4_00_patched.nds`                 |
| 6.6 | `verify_patched_files.py`                         | `roms/YNAJA4_00_patched.nds` (in-place mode output) | stdout                                       |


### Phase 7 — Build the runtime translation patch (current shipping path)


| #   | Script                  | Input                                                                                                           | Output                                                                                          |
| --- | ----------------------- | --------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| 7.1 | `wrap_english_lines.py` | `translation_data/translated_clean.tsv`                                                                               | `translation_data/translated_wrapped.tsv`                                                             |
| 7.2 | `relocate_script.py`    | `roms/YNAJA4_00.nds`, `docs/user_encoding.tsv`, `translation_data/translated_wrapped.tsv`, `static_strings_clean.tsv` | `translation_data/script_en.bin`, `script_msg_remap.bin`, `script_en_remap.bin`, `relocate_report.md` |
| 7.3 | `build_boot_hook.py`    | `translation_data/script_en.bin`, `script_msg_remap.bin`                                                              | `translation_data/boot_hook.bin`, `script_launch_replacement.bin`                                     |
| 7.4 | `build_patched_rom.py`  | `roms/YNAJA4_00.nds`, `translation_data/boot_hook.bin`, `script_en.bin`, `script_msg_remap.bin`                       | `roms/YNAJA4_00_patched.nds`                                                                    |
| 7.5 | `verify_patched_rom.py` | `roms/YNAJA4_00_patched.nds`                                                                                    | stdout (19 static checks)                                                                       |
| —   | `_diag_decode_trace.py` | 4 MB RAM dump from a running patched ROM                                                                        | stdout (decodes the hook's `(r0_in, r0_out, r1_mode)` trace ring at `0x023D0000`)               |


### Diagnostic & inspection tools (interactive, no fixed pipeline position)


| Script                              | Input                        | Notes                                                    |
| ----------------------------------- | ---------------------------- | -------------------------------------------------------- |
| `disasm_arm.py <va> [<n>]`          | `binaries/arm9.bin` + VA arg | minimal ARM disassembler                                 |
| `find_function_bounds.py <va>`      | `binaries/arm9.bin` + VA     | probable function span around VA                         |
| `find_branches_to.py <va>`          | `binaries/arm9.bin` + VA     | every B / BL targeting VA                                |
| `find_refs_to_func.py <va>`         | `binaries/arm9.bin` + VA     | LDR-pool entries pointing at VA                          |
| `scan_all_files_f0xx.py`            | every `extracted_files/`*    | F0xx-token sweep across all files                        |
| `scan_varied_fxx.py`                | every file                   | broader tile-id token sweep                              |
| `scan_sjis.py` / `scan_for_text.py` | every file                   | legacy text scrapers (kept for negative-result evidence) |


`r00_decompressor.py` and `r00_multiblock.py` are libraries used by the R00 phase.

---

## Directory layout

```
roms/                  Nintendo DS ROM (.nds) — input
extracted_files/       NitroFS tree (from extract_nds.py)
binaries/              arm9.bin, arm7.bin, overlays
decompressed/          R00 / scan outputs (various tools)
translation_data/            Analysis, encoding TSVs, RAM/VRAM samples, reports
src/                   Python tools
```

---

## Pipelines (by task)

### ROM extraction (one-time)

```bash
python src/extract_nds.py
python src/extract_binaries.py
python src/check_post_arm9_data.py
```

### R00 / chara (LZSS + chunks)

```bash
python src/decode_chara_font_chunks.py   # BMP/CHARA.R00 chunk table @ 0x02072FF8; offline decode
# Broader R00 tooling: catalog_r00_headers.py, r00_decompressor.py, decompress_all_and_scan.py, …
```

### Script encoding (character matrix, gaps, validation)

```bash
python src/regen_encoding_pipeline.py
```

Steps inside: `build_encoding_reference.py` → `build_encoding_full_coverage.py` →
`list_encoding_gaps.py` → `validate_encoding_inferred.py`, and updates
`encoding_coverage_stats.md`. Curated edits go in `**translation_data/encoding_inferred.tsv**`
(never clobbered by generators). Optional batch append:
`python src/append_encoding_inferred_batch.py <batch.tsv>`.

Related:

```bash
python src/encoding_rom_map.py              # ROM 0x630C8 F0/FB 89-pair table
python src/extract_1bpp_font_sheet.py        # 1BPP PNG from 4MB main RAM dump
python src/inspect_tile_table_ptr.py         # u32 @ 0x0202A150; u16 table @ ptr+0x3C
python src/list_encoding_gaps.py --top 100   # optional small priority slice
```

### Dialog font extraction (Group A / Group B)

The dialog renderer reads from **two** font regions, not the one big 1BPP sheet:


| Group | Base VA      | Cell size | Stride | Codepoints                                  |
| ----- | ------------ | --------- | ------ | ------------------------------------------- |
| A     | `0x0206A276` | 6×12      | 12 B   | half-width kana + ASCII; pages `0x90/0x91`  |
| B     | `0x0206A8F4` | 12×12     | 24 B   | full-width kana + kanji; pages `0x92..0x9F` |


```bash
python src/dump_dialog_font.py            # → dialog_font_kana.png + dialog_font_kanji.png
python src/build_glyph_atlas.py           # 4bpp atlas from VRAM tile data
python src/match_glyphs_to_jis.py         # template match unknown glyphs
python src/render_unknown_glyphs.py       # neighbour-context rendering
python src/find_wrong_mappings.py         # surfaces likely-wrong user_encoding entries
python src/auto_identify_glyphs.py        # interactive transcription HTML tool
```

Layout, packing, and renderer disassembly notes: see *Dialog font groups* in
[analysis_findings.md](analysis_findings.md). The category ranges (where in
`0x90.NN..0x9F.NN` each script class lives) are in
[docs/encoding_category_map.tsv](docs/encoding_category_map.tsv).

### Script decoding (bytes → readable Japanese)

```bash
python src/decode_script.py               # 12220 captured frames → translation_data/decoded_script.tsv
python src/extract_static_strings.py      # full ARM9 walk (~860KB) → translation_data/static_strings_*.tsv
python src/compare_paired_samples.py      # 13 paired RAM+VRAM captures → side-by-side PNGs
```

**The full game script lives inside ARM9** at ROM `0x000C4000+` and the
broader text region spans `~0x00078000 .. 0x000F0000` (loads to RAM
`0x02078000..0x020F0000`). The runtime breakpoint capture
(`translation_data/bp_fn_hits_nogba/script_messages.tsv`) only covers the 64KB
window that was active during the capture session — for menus, item names,
character names, system prompts, and unsampled dialog you need
`extract_static_strings.py`, which walks ARM9 using a parser-aware
render-chunk scanner (mirrors `Dialogue_Script_Parser`'s logic: only emits
chunks starting at `0x01` speaker-lookup or `0x90..0x9F` documented page
leads), slices to next `0x00` correctly skipping CMD param bytes, and
runs the validated decoder. After structural filter (≥2 documented page
leads, has hiragana or sentence-terminator, dialog region >= `0x02060000`,
zero OOR markers): **5,704 real-dialog rows** ready for translation.

Coverage spans speech-bubble dialog, narration screens (Hachi's opening
monologue verified at `0x02076ac4` matches in-game text exactly),
magazine articles, letters/emails, save-confirmation prompts, item-want
hints, and ranking/score messages.

#### Known untranslatable: stylized UI button text

A subset of on-screen text is **NOT in the script byte stream at all** —
the stylized red-ribbon menu buttons (e.g. `このままはじめる` /
`最初からつくりなおす` on the title screen), date-display labels
(`1ヶ月目 01日(金)`), field labels (`苗字`, `あだな`), and quiz answer
buttons (黒/白/`どちらでもない`) are pre-rendered into the menu tile
graphics inside R00 files. Verified absent from all 64 MB of ROM in both
our 2-byte encoding and Shift-JIS, and absent from all R00 files after
LZSS decompression. Tracked as future-work item; see
*[Untranslatable UI text](analysis_findings.md#untranslatable-ui-text--pre-rendered-tile-graphics)*
in `analysis_findings.md` for details and the localization plan
(redraw button graphics → recompress with `lzss_compress.py`).

Both consumers share `**src/script_decoder.py`**, which encodes every rule
verified against ghidra disassembly (`Translate_Script_To_TileIndices` @
`0x02029CB4` + `FUN_0202603C` @ `0x0202603C`) and on-screen captures:

- **Sticky page state.** A lead byte `0x90..0xFF` only updates the renderer's
`iStack_30` (page base); subsequent glyph bytes `0x10..0x8F` render through
that page until the next lead. State persists across line feeds and CMD
bytes; resets at message entry to **Group A page 0** (= the page lead `0x90`
would set). There is **no** single-byte fallback — every byte renders through
whatever page is current.
- LF bytes are exactly `0x0A` and `0x0D`; `0x16` is a glyph byte.
- CMD bytes `0x01..0x05`, `0x09`, `0x0B` consume one parameter byte each
(per the **translator** `Translate_Script_To_TileIndices`, which pre-processes
the script before it reaches the renderer). `0x01 NN` is the **speaker name
lookup** — the translator copies the name from a runtime buffer
(`DAT_0202a140/144/148`); the in-stream bytes don't carry the name itself.
- Bytes `0x90/0x91` select Group A pages `(b + 0x70) & 0xFF` (= 0x00/0x01).
Bytes `0x92..0xFF` select Group B pages `(b + 0x6E) & 0xFF` (= 0x00..0x6D).
- Pages `0xA0..0xFF` (Group B 0x0E..0x6D) are valid but `user_encoding.tsv`
doesn't map them — tracked as `n_oor` rather than `n_missing`.
- Cells explicitly tagged `[noise]`/`[unused]` in `user_encoding.tsv` are
classified as `n_oor`, not `n_missing` (662 such cells).
- `[empty space]` markers render as a literal space.
- Hira/kata alternates (`き or ァ`, `に or ン`) pick the variant whose
Unicode block matches the previous decoded character.
- State-dependent codes `0x1D / 0x1A / 0x1E` switch to state-0 (renders
`（`/`…`/`）`) when `0x1D` opens at line-start.

**Lesson learned (rolled back):** the capture tool annotates some byte
sequences as `CMD_11(...)` / `CMD_57(...)` / `META_15(...)`. Those are
heuristic groupings, **not** real preprocessor commands — `0x11/0x15/0x57/0x66`
are glyph bytes that the renderer renders. Stripping those tokens dropped
characters the player actually sees and broke real dialog (msg #6:
`あテ映…` instead of `ああ？映…`). Faithful byte-by-byte decoding wins.

Outputs:


| File                                        | Rows         | Meaning                                                                                                                                    |
| ------------------------------------------- | ------------ | ------------------------------------------------------------------------------------------------------------------------------------------ |
| `translation_data/decoded_script.tsv`             | 12,220       | Captured frames from runtime breakpoint (64KB RAM window only)                                                                             |
| `translation_data/decoded_script_clean.tsv`       | ~500         | Captured frames after structural-start filter (real dialog only)                                                                           |
| `translation_data/static_strings_all.tsv`         | ~18,000      | Static walk of ARM9 — every render-chunk that decodes to >=1 glyph                                                                         |
| `translation_data/static_strings_clean.tsv`       | **5,704**    | Final translation working file: real text only after parser-aware structural filter + 4 glyph-misclassification fixes (曰→日, は→ほ, ば→ぱ, ば→ぽ) |
| `translation_data/translated_clean.tsv`           | (Ollama out) | English translations from `translate_with_ollama.py` (per row, with 18% dedup cache hit rate via `dup_of_va`)                              |
| `translation_data/paired_comparison/sample_*.png` | 13           | Reconstructed dialog screen + decoded bytes side-by-side                                                                                   |
| `translation_data/paired_comparison/index.html`   | 1            | Browseable index of all 13 paired comparisons                                                                                              |


### Text / F-byte scanners (diagnostic / legacy)

```bash
python src/scan_all_files_f0xx.py
python src/scan_varied_fxx.py
python src/scan_sjis.py
python src/scan_for_text.py
```

### Static ARM / inspection

```bash
python src/disasm_arm.py <va> [<n>]
python src/find_function_bounds.py <va>
python src/find_branches_to.py <va>
python src/find_refs_to_func.py <va>
```

### DeSmuME save states / odd RAM layouts

DeSmuME `.dst` is zlib-wrapped. For **linear 4MB** ARM9 RAM (`0x02000000..0x023FFFFF`,
file offset 0 = `0x02000000`), use No$GBA / melonDS exports into
`translation_data/paired_dumps/main_ram_4mb.bin` or `glyph_search/sample_*_main_4mb.bin`.

For **arbitrary VAs in a state blob** (with ARM9-signature autodetect):

```bash
python src/inspect_ram_address.py --file <decompressed_state.bin> --dump 0x0202A150
```

### Translation injection (English back into ROM)

```bash
# 1. Plan injection — see overflow rate per message
python src/inject_translations.py --tsv translation_data/translated_clean.tsv

# 2. Build shortening worklist for OVERFLOW rows (with byte budget)
python src/build_overflow_worklist.py

# 3. Re-translate OVERFLOW rows with strict budget + name preservation +
#    3-retry loop, falling back to shortest attempt on failure
python src/shorten_overflows_ollama.py --model qwen36-35b-iq2xl

# 4. Apply with shortened versions overlaid
python src/inject_translations.py --apply --shortened translation_data/translated_shortened.tsv
```

Encodes English text via Group A page 0 ASCII cells (90 / 95 printables
mappable directly), preserves leading translator CMD bytes (speaker
name lookup `0x01 NN`, value substitutions, string-table lookups), and
writes the patched ARM9 back into `roms/YNAJA4_00_patched.nds`. The
original ROM is never modified. See *English-translation injection
pipeline* in [analysis_findings.md](analysis_findings.md) for the
length-budget constraint and OVERFLOW-handling strategies.

```bash
python src/extract_translation_units.py
python src/export_translation_sheet.py
# optional: python src/auto_translate_sheet_ollama.py
python src/preflight_inplace_patch.py --sheet translation_data/translation_sheet.csv
python src/apply_inplace_patch.py     --sheet translation_data/translation_sheet.csv
python src/verify_patched_files.py
```

Each script supports `--help` where applicable.

---

## Script reference (condensed)

### ROM / file inspection

`extract_nds.py`, `extract_binaries.py`, `check_post_arm9_data.py`

### R00 / compression

`catalog_r00_headers.py`, `r00_decompressor.py`, `r00_multiblock.py`, `decompress_all_and_scan.py` — plus game-specific `decode_chara_font_chunks.py`, `lzss.py`, `lzss_compress.py`

### Encoding / font coverage


| Script                                                            | Purpose                                                         |
| ----------------------------------------------------------------- | --------------------------------------------------------------- |
| `regen_encoding_pipeline.py`                                      | Full regen: reference + full_coverage + gaps + validate + stats |
| `build_encoding_reference.py` / `build_encoding_full_coverage.py` | Individual matrix steps                                         |
| `list_encoding_gaps.py`                                           | Gap TSVs; `--top N` for a small batch queue                     |
| `validate_encoding_inferred.py`                                   | Consistency + script-RAM report                                 |
| `encoding_rom_map.py`                                             | Export F0/FB table from `.nds`                                  |
| `append_encoding_inferred_batch.py`                               | Append vetted TSV lines to `encoding_inferred.tsv`              |
| `extract_1bpp_font_sheet.py`                                      | Build `ynaj_1bpp_font.png` from 4MB RAM                         |
| `inspect_tile_table_ptr.py`                                       | Read tile lookup struct pointer from 4MB dump                   |


### Scanners, ARM tools, translation

As in the earlier sections; `extract_encoding_table.py` dumps the ROM F0/FB
style table. The current dialog-rendering reconstruction lives in
`compare_paired_samples.py` (paired RAM+VRAM → side-by-side output PNGs);
tilemap export for paired-sample analysis lives in `export_tile_id_bitmaps.py`.

---

## Output files (selected)


| Path                                                                | Notes                                                                        |
| ------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| `docs/user_encoding.tsv`                                            | **Source of truth**: user-confirmed script encoding (1696 mappings)          |
| `translation_data/encoding_inferred.tsv`                                  | **Curated** script mapping — do not replace with generated data              |
| `translation_data/encoding_full_coverage.tsv`                             | 4352-row generated matrix + freq metadata                                    |
| `docs/encoding_category_map.tsv`                                    | Category ranges (kana/hira/kanji) per page+cell — used by glyph matcher      |
| `translation_data/encoding_gaps_*.tsv`                                    | Gap queues from `list_encoding_gaps.py`                                      |
| `docs/encoding_coverage_stats.md` / `encoding_validation_report.md` | Regen metrics / validation                                                   |
| `translation_data/ynaj_1bpp_font.png`                                     | From `extract_1bpp_font_sheet.py` (legacy 8×12)                              |
| `translation_data/dialog_font_kana.png` / `dialog_font_kanji.png`         | Group-A 6×12 + Group-B 12×12 from `dump_dialog_font.py`                      |
| `translation_data/decoded_script.tsv`                                     | Full corpus decode (12,220 frames; 100% glyph coverage)                      |
| `translation_data/decoded_script_clean.tsv`                               | Noise-filtered Japanese dialog only (~500 messages, structural-start filter) |
| `translation_data/paired_comparison/`                                     | Side-by-side rendered-vs-decoded composites (13 captures + HTML index)       |
| `translation_data/transcription_tool.html`                                | Interactive glyph identification tool (from `auto_identify_glyphs.py`)       |
| `extracted_files/`, `binaries/`, `decompressed/`                    | As produced by extract / decompress tools                                    |
| `translation_data/paired_dumps/main_ram_4mb.bin`                          | Canonical 4MB main RAM (optional)                                            |
| `translation_data/glyph_search/sample_*_main_4mb.bin` + `_vram_4mb.bin`   | 13 paired RAM+VRAM captures for ground-truth font/script validation          |
| `translation_data/translation_units.`*, `translation_sheet.csv`           | Translation pipeline (when used)                                             |


---

## Known results & constraints

Static and runtime work have **ruled out** (among other things): ROM-resident
dialog as raw Shift-JIS or a single contiguous raw F0xx plaintext blob;
standard LZ10/11 for `chara` chunks; a large post-ARM9 gap full of text.
**Superseding detail** (R00 as LZSS, call chain, bytecode, RAM table) lives in
`analysis_findings.md` and `ram_map.md`.

**Debuggers:** DeSmuME memory breakpoints are awkward for register capture; **No$GBA**
synchronous BPs and **full 4MB main-RAM** dumps are the practical path (see
`ram_map.md` / `encoding_second_byte_model.md`).

---

## Dependencies

```bash
pip install -r requirements.txt
```

- Python 3.10+
- `ndspy` — ROM / NitroFS / overlay handling (every script that touches the `.nds` image)
- `Pillow` — image I/O (glyph sheets, paired-sample renders, transcription tool)
- `keystone-engine` — ARM assembler used by `build_boot_hook.py` only
- `numpy` — template-matching glyphs against the 1BPP sheet (`match_glyphs_to_jis.py` only)
- Optional: a running Ollama daemon (and any model) for `auto_translate_sheet_ollama.py` — the script itself uses only stdlib HTTP, no extra Python package needed

---

## License

MIT — see [`LICENSE`](LICENSE). The license covers the tooling and analysis in this repository only; it does not grant any rights to the game's ROM, assets, or other copyrighted material, which remain the property of their respective owners.

