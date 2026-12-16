# Handoff: code review fixes (branch `review-fixes`)

## Context
- Project: NTR-YNAJ-JPN (Nintendo DS) JP to EN patch. Pipeline order:
  `populate_script_text` -> `wrap_english_lines` -> `relocate_script` ->
  `build_boot_hook` -> `build_patched_rom` (steps 1-6, text) ->
  `translate_r00_graphics` (step 7, graphics). See README.
- Use `venv/Scripts/python.exe`. Commit as `it-was-katsumata` (repo-local config).
  Never stage `.claude/`, `*.jsonl`, `debug/`, `tmp_*`, `tools/_*`.
- In-game testing: BizHawk + Lua MCP bridge (`C:\BizHawk-mcp`). Reload after a
  rebuild: `system.close_rom`, rebuild, `system.open_rom`.
  Boot after reset: wait ~5 s, A (Health & Safety), A (intro), title menu, A on
  Continue. Never press Begin. Extras (Album, Sound, Mini Game) is locked on the
  current save.
- `CLAUDE.md` and `docs/NAVIGATION_GUIDE.md` are partly stale: the patcher is
  `src/translate_r00_graphics.py` (not `src/investigation/`), output is
  `roms/YNAJA4_00_patched.nds` (`_v4` is retired), work now happens on `main` /
  this branch, not `attempting-to-translate-tiles`.

## Status (2026-12-15)
Done on this branch, built into `roms/YNAJA4_00_patched.nds` (22/22 verify checks):
1. Flagged rows fixed or allowlisted. 140 English edits in `translated_script.tsv`
   (pre-edit copy: `translated_script.pre_lint_20261215.tsv`); per-row record with
   JP, old/new EN and reason in `translation_data/lint_proposals.tsv`; accepted
   rows in `translation_data/lint_allowlist.tsv` (411). These files are git-ignored
   like the rest of the translation data. Lint: 0 blocking. Strict relocate:
   0 unallowlisted placeholder problems. Main findings:
   - Off-by-one rows (garbled JP = next row read 1 byte early) had an invented
     `[NAME]`; they now copy the aligned row's English.
   - Email invites said "(date)/(time)"; interview lines dropped the day/hour or
     bound the day as the time; fee lines said "__ yen"; job-name lines dropped
     the job. All restored ("on day [DAYS] at [HOUR]:00", "[NAME]shift" with no
     space because job names carry their own trailing space).
   - `[NAME]'s` / `-chan` on character names (CMD 01) is fine: only job names
     (CMD 05) have a trailing space. ~270 rows that say "you" instead of the
     player's nickname are allowlisted on purpose.
2. Wrapper kept dropping a leading space (" is closed today" rendered glued to
   the place name). Fixed in `wrap_english` (3 rows affected).
3. Shop order prompts (Family Diner etc.) showed JP: the game passes the address
   of the leading layout CMDs (`0b 02 09 00`), 4 bytes before any script_map row.
   `relocate_script.py` now builds those 44 entries (money line
   `text_rules.SHOP_MONEY_LINE` + the item row's EN, JP CMD layout mirrored).
4. `tools/translate_r00_file.py`, `tools/classify_pill_widths.py` import `lzss`
   from `src/` again (`src/investigation/` scripts were already fixed).

Checked in BizHawk: title menu, Fashion, map + Family Diner info card, diner
menu and order prompt ("Cash: 99000 yen / < Ramen.....500 yen >"), "Paid 500
yen.", schedule "Rent···50000 yen". NOT reachable on the available saves (no
contacts, no jobs, no memo hints yet): emails, interview appointment lines,
memo hints. Check those when a save gets there.

BizHawk notes: EmuHawk does not lock the ROM file on this setup (still
close/rebuild/open to reload). Game state autosaves only through the game, but
BizHawk flushes SaveRAM on close: test on a copied ROM name with a copied save.
Bridge (`C:\BizHawk-mcp`) fixes are on its branch `fix-write-verify`.

## To do
1. Optional guard (user has not decided): the patch's RAM (text bank
   0x02300000, remap 0x02350000, hooks 0x023C0000, trace 0x023D0000) lies inside
   the game's only heap (0x021C21B8-0x023E0000). Measured live: game buffers
   never got within ~1 MB, bank never touched. Guard = in `build_patched_rom.py`
   change the word at 0x0201C0A4 from `E3C0201F` to `E3A02623`
   (MOV R2,#0x02300000) with an original-word check, plus a check in
   `verify_patched_rom.py`. Nothing else allocates from that arena.
2. In-game checks still open: emails ([NAME]/[DAYS]/[TIME]), interview lines,
   memo hints.

## Other review findings not yet addressed
- Hook sizes for `script_en.bin` / `script_remap.bin` are baked into the hook at
  assembly time, and `verify_patched_rom.py` does not check them. Rerunning
  `relocate_script.py` without `build_boot_hook.py` ships a wrong-size copy.
- Hooks 2 and 4 never load the files themselves. Hooks 1 and 3 use separate
  "loaded" flags, so the ~390 KB load can happen twice. Debug trace buffer
  ships in release.
- Text bank has only ~4.4 KB left before it reaches the remap area (build fails
  loudly when it does).
- Global ARM9 find/replace for Wage/Money/Min Day/MinHrs in step 7 should be
  pinned to exact addresses with original-byte checks (20 of 46 hits are the
  real targets in a 0x020DExxx table). It also writes "Money" into the JP shop
  order messages; harmless now that those are remapped, but it shows the risk.
- Hard-coded `C:/Windows/Fonts/arial.ttf` / `arialbd.ttf` (non-portable,
  output depends on font version). Step 7 uses CWD-relative paths and writes
  the ROM in place non-atomically.
- Docs drift: remap address appears as 0x02350000, 0x0234C000 and 0x023B0000.
