# Handoff: code review fixes (branch `review-fixes`)

## Context
- Project: NTR-YNAJ-JPN (Nintendo DS) JP to EN patch. Pipeline order:
  `populate_script_text` -> `wrap_english_lines` -> `relocate_script` ->
  `build_boot_hook` -> `build_patched_rom` (steps 1-6, text) ->
  `translate_r00_graphics` (step 7, graphics). See README.
- Use `venv/Scripts/python.exe`. Commit as `it-was-katsumata` (repo-local config).
  Never stage `.claude/`, `*.jsonl`, `debug/`, `tmp_*`, `tools/_*`.
- In-game testing: BizHawk + Lua MCP bridge (`C:\BizHawk-mcp`). BizHawk locks the
  ROM it has open: `system.close_rom` before rebuilding, `system.open_rom` after.
  Boot after reset: wait ~5 s, A (Health & Safety), A (intro), title menu, A on
  Continue. Never press Begin. Extras (Album, Sound, Mini Game) is locked on the
  current save.
- `CLAUDE.md` and `docs/NAVIGATION_GUIDE.md` are partly stale: the patcher is
  `src/translate_r00_graphics.py` (not `src/investigation/`), output is
  `roms/YNAJA4_00_patched.nds` (`_v4` is retired), work now happens on `main` /
  this branch, not `attempting-to-translate-tiles`.

## What this branch contains (not yet built into a ROM or tested in-game)
1. Text pipeline (`relocate_script.py`, `wrap_english_lines.py`, new
   `text_rules.py`, new `lint_translations.py`):
   - Placeholders now bind only to value control codes (01/02/03/05) and are
     type-checked. Layout codes 04/09/0B are kept in the output stream.
     Previously e.g. "pay up to [PRICE] yen." inserted a job name.
   - The wrapper no longer deletes `/` ("pass/fail" stayed "passfail" before).
   - Narration vs memo boundary aligned (memo hints at 0x0207EFxx were getting
     narration indent and 37-column lines on a 32-column screen).
   - New lint fails the build on bad translation rows.
2. Graphics step (`lzss_compress.py`, `translate_r00_graphics.py`, new
   `test_lzss_roundtrip.py`): hash-chain LZSS compressor, step 7 went from
   124 s to 20.5 s with byte-identical output, and re-running step 7 on its own
   output is now a no-op (mg3 banners used to drift).

## To do, in order
1. Fix or allowlist the translation rows the new checks flag:
   `python src/lint_translations.py` (119 findings) and strict relocate
   (399 placeholder/control-code binding problems). Known bad rows: unknown
   tokens `[VALUE]` x3 (probably meant `[VAL]`), `[BLAST]` x3, `[Info]`;
   truncated rows 0x020852F1 and 0x020852F8 ("[NAME], do y"; 0x020852F1 looks
   misaligned, its JP is just "2。"); 0x02082944 "is closed to" (JP は、定休日です);
   ~104 rows with text glued to a placeholder like `[NAME]'s`. Translation text
   is the user's call: propose edits, do not change them silently.
2. Rebuild the full ROM (steps 3-8) and run `src/verify_patched_rom.py`.
3. Check in BizHawk: dialogue lines with [PRICE]/[MONEY]/[TIME]/[NAME], the
   character memo hints (Notebook), the schedule "Rent....[COST] yen" line, and
   a few R00 screens (title, Fashion, map, Family Diner).
4. Optional guard (user has not decided): the patch's RAM (text bank
   0x02300000, remap 0x02350000, hooks 0x023C0000, trace 0x023D0000) lies inside
   the game's only heap (0x021C21B8-0x023E0000). Measured live: game buffers
   never got within ~1 MB, bank never touched. Guard = in `build_patched_rom.py`
   change the word at 0x0201C0A4 from `E3C0201F` to `E3A02623`
   (MOV R2,#0x02300000) with an original-word check, plus a check in
   `verify_patched_rom.py`. Nothing else allocates from that arena.

## Other review findings not yet addressed
- Hook sizes for `script_en.bin` / `script_remap.bin` are baked into the hook at
  assembly time, and `verify_patched_rom.py` does not check them. Rerunning
  `relocate_script.py` without `build_boot_hook.py` ships a wrong-size copy.
- Hooks 2 and 4 never load the files themselves. Hooks 1 and 3 use separate
  "loaded" flags, so the ~390 KB load can happen twice. Debug trace buffer
  ships in release.
- Text bank has only ~7 KB left before it reaches the remap area (build fails
  loudly when it does).
- Global ARM9 find/replace for Wage/Money/Min Day/MinHrs in step 7 should be
  pinned to exact addresses with original-byte checks (20 of 46 hits are the
  real targets in a 0x020DExxx table).
- Hard-coded `C:/Windows/Fonts/arial.ttf` / `arialbd.ttf` (non-portable,
  output depends on font version). Step 7 uses CWD-relative paths and writes
  the ROM in place non-atomically.
- `tools/translate_r00_file.py` and 6 `src/investigation/` scripts fail to
  import `lzss` (it moved to `src/`).
- Untranslated: Family Diner order line "< チャーハン・・・・・1000円 >".
- Docs drift: remap address appears as 0x02350000, 0x0234C000 and 0x023B0000.
