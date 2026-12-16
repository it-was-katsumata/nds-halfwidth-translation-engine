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
3. Location survey (user request): enter every map location and record what
   it contains (menu options, shop items/prices, lessons, characters seen, any
   untranslated text) in `docs/SCREEN_RECIPES.md`. Routes to all 24 current
   locations are in that file. On this save 10 of the 34 `map_labels.tsv`
   entries are not on the map yet (about 6 placeholder buildings may become
   locations later); Junko's Room (Day)/(Night) is one location.

## In-game review of the Ren conversation + email (2026-12-15)
Route: `docs/SCREEN_RECIPES.md` -> "Ren conversation".
Fixed and checked in game:
- Periods rendered as a raised dot ("hello·"): the encoder picked cell 0x15
  (a JP-style mid dot) for `.`; it now prefers a character's own ASCII cell
  (also fixes `"` -> 0x22 instead of the dakuten 0x1E, `-` -> 0x2D).
- `[` rendered as `(` (fee prompts showed "( Tuition ]"): the glyph map
  dropped the real `[` at 0x5B.
- Name split across lines ("Kan / a."): the wrapper reserves columns for
  placeholders: `[NAME]` 8 (10 before Hook 5 made the name half-width),
  6 for money, 3 for small numbers.
- Email: "at 16" -> "at 16:00" (37 rows). FROM/SUBJ/body ran together and
  overlapped the phone icons: emails now get the JP layout (`␤` after sender
  and subject in the data; `format_email` indents with the full-width space
  0x92 0x10 like the JP, since the mail renderer drops leading ASCII spaces).
  Email twins (each mail exists twice) now share one wording.
- **Player name rendered full-width** ("K a n a"). Fixed by two hooks, both
  checked in game with an 8-letter name ("Christie", in all three save slots):
  Hook 5 (`0x023C0E00`, 140 B)
  replaces the CMD 01 name copy loop (`B` at `0x02029DC8`, original word
  `0xE3A02000` checked) and writes full-width A-Z/a-z (`0x93 0x3B..0x6E`) as
  half-width `0x90` cells. Offline: `python src/test_name_hook.py` (unicorn,
  19 cases pass); `verify_patched_rom.py` gains 3 checks. `[NAME]`/`[STR]`
  now wrap at 8 columns (was 10), so rerun `wrap_english_lines.py`.
  Hook 6 (`0x023C0F00`, 240 B, scratch `0x023C1000`) covers the speaker name
  tag: `FUN_02029B38` passes the name string to the text renderer with
  `BL 0x0202603C` at `0x02029B64` (original `0xEBFFF134` checked); Hook 6
  converts the name when r0 is a player-name buffer (`0x021BC0DC`, `0x021BC0ED`,
  `0x021BC0FE`, or the copy at `0x0206A244`) and passes everything else through,
  so other speakers' tags still get Hook 3's remap. Offline:
  `python src/test_name_tag_hook.py` (15 cases).

## Top-screen date/time box (2026-12-16)
"1ヶ月目 01日 (金)" now reads "1 mo 01d Fr" (user's wording and placement;
"month" did not fit, "m" left too big a gap). It is OBJ art, not text: each
scene's R00 carries its own "HUD sheet" (scenario_chr[5], note[1], shop[1],
map[3], market[2], job[0]); two 64x64 frame sprites hold the baked-in labels,
16x16 glyph sprites the digits, AM/PM and weekdays (Mon-first). Op `date_hud`
in `src/translate_r00_graphics.py` finds the sheet by content, erases label ink
from the dithered gradient (same-parity template rows), draws "mo"/"d" in
Verdana Bold 12 and the weekdays in Arial Bold 11 (two letters don't fit
16px at digit size; brackets removed). Checked in game by the user across
several dates, and by the critic. Still JP: the Schedule screen's "1 ヶ月目"
header, its 日月火水木金土 weekday row and the `今日` (Today) button.

### Next: Schedule screen (findings 2026-12-16, not started)
Reach it: main room -> R (Notebook) -> A (Schedule). Use the same labels as the
date box ("mo", "d", Mo-Su). Where each Japanese piece lives:
- Top tab "4日(月)": the digit and the weekday are main-engine sprites (weekday
  = OAM tile 44 -> real tile 88, found in `bmp/schedule.R00` chunk 1 at tile 88).
  `日(` and `)` plus the `今日` (Today) button are baked into main BG2, one image
  (map 0x0600F000, tiles 0x01-0x90, palette 15); the earlier audit listed `日(`
  as schedule.R00 chunk 1 tile 16 (translation_data/schedule_embedded_labels.tsv).
- Bottom "1 ヶ月目" header: sub-engine sprites at y=-5: idx 12 = the digit
  (16x32, OAM tile 0), idx 13 = ヶ月 (32x32, OAM tile 12 -> real 24),
  idx 14 = 目 (16x32, OAM tile 20 -> real 40). Source chunk not found yet (the
  search crashed on console encoding; rerun with PYTHONIOENCODING=utf-8).
- Bottom weekday row 日月火水木金土: sub BG0 rows 3-5, cols 4-27 (tiles
  0x16-0x56), found in `bmp/schedule.R00` chunk 3.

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
