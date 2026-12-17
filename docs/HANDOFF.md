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
several dates, and by the critic. The Schedule screen now matches it (below).

### Schedule screen (2026-12-16, done, awaiting user approval)
Reach it: main room -> R (Notebook) -> A (Schedule). Op `schedule_labels` in
`src/translate_r00_graphics.py` (runs after `schedule`, edits the current file so
the Back/OK patch in chunk 4 survives). Same labels and fonts as the date box:
- Top tab "1日(金)" -> "1d Fr": the tab is two OBJ sprites at y=-8 (OAM y=248
  wraps), NOT main BG2 as noted earlier: chunk 1 tiles 0 (64x32, holds 日( )
  and 32 (32x32, holds ")"). Ink erased to the per-column body pink, "d" drawn in
  Verdana Bold 12. Digits are untouched sprites at x=41 (+x=31 for tens).
  Weekday glyphs: chunk 1 tiles 88+4i, Mon-first, Arial Bold 11 like the date box.
- `今日` -> "Today": chunk 1 tiles 116 (64x32, palette 1), Arial Narrow Bold 11
  (Arial Bold 10 touched the rim; critic fail, fixed).
- Header "1ヶ月目" -> "1 mo": chunk 4 tiles 24 (ヶ月) + 40 (目), drawn as one 48x32
  canvas, Verdana Bold Italic 22, solid blue glyph + white rim + dark outline.
  The digit sprite (x=96) is fixed by code, so the group centres at x=126.5
  (JP was 128.5).
- Weekday row -> "Su Mo Tu We Th Fr Sa": sub BG2 (not BG0), 8bpp; chunk 3 tile
  data starts at byte 220 (= VRAM 0x06210000). Map rows 3-5 tile IDs are
  hard-coded from the live map; ink ramps are palette indices (palette and map
  are not stored raw in the chunk). A tile used twice must come out identical.
Checked in game (test save): month 1 day 1 (Fr) with Today, days 23 Sa / 24 Su,
month 2 days 1 Su / 11 We / 24 Tu, header "2 mo". Critic PASS on round 2.
Screenshots: qa/schedule_labels_ingame.png, qa/schedule_labels_round2.png.

### Own-number date labels (user decision 2026-12-16; all three done, see below)
Mockups in qa/ (git-ignored): schedule_header_mockup_C.png, top_tab_mockup_wd_first.png,
top_datebox_mockup_wd_first.png. The user liked all of them and left the choice to
Claude. Chosen:
- Schedule header: Option C, "1st month" (big number, small raised ordinal, then
  "month"), our own blue/white/outline lettering (Verdana Bold Italic 22/13/19), centred
  on x=128. The game only has 3 month glyphs (chunk 4 tiles 0/8/16), so 3 labels.
- Schedule tab: "Fri 1st" (Verdana Bold 12, ordinal 8, raised).
- Date box top line: "1st month  Fri 1st" in Arial Bold 12 / 8 (Verdana does not fit
  the ~112 px line: 136 px worst case). "PM 06:00" stays as is.
- Heights: align each piece by measuring dark ink rows against the game's own digit
  glyph (never by a font's "0" bbox: Verdana's 0 overshoots 1 px, which put "d" 1 px high).
**Schedule header: DONE 2026-12-16** ("1st/2nd/3rd month", critic PASS, in game).
Pure data edit in `_sched_header` (step 7): frames 22-24 -> one 64x32 sprite each,
frame 25 -> 64x32 + 32x32 parts, objects 70/71 re-centred (label centres 129.5 /
126.5 / 128), 144 tiles appended to schedule.R00 chunk 4 (the game loads them:
VRAM matched tile for tile). The ARM9 records are restored from the original ROM
first, so step 7 stays idempotent (checked: two runs give identical ROMs).
**Schedule tab: DONE 2026-12-16** ("Fri 1st", critic PASS, in game; every label
measured at x=61.0-62.5, target 62). Needs code because the ordinal depends on the
whole number: Hook 7 (`build_boot_hook.py`, 0x023C1100, data block 0x023C1200)
replaces `sub r1, r5, r1` at 0x020386BC in the tab update FUN_02038668 (r0 = day,
r1 = weekday 0 = Sun). It points obj 5 at frame 13 and obj 6 at frame 20, rewrites
those frames' RAM records as 32x16 sprites (our art, appended to schedule.R00
chunk 1 at tiles 148-451: "1st".."31st", then "Sun".."Sat") and centres the pair;
obj 4 (tens digit) stays hidden. Step 7 fills the data block (tile bases, centre,
gap, ink widths) by finding the "SCHEDTAB" magic in ARM9. Steps 5, 6 and 7 must
all be rerun after changing it; the verifier checks the branch, the hook bytes and
that the data block is filled (32 checks).
**Date box line 1: DONE 2026-12-16** ("1st month  Fri 1st", user approved the look,
critic skipped at the user's request). Hook 8 (`build_boot_hook.py`, 0x023C1300,
data block 0x023C1600, 12.6 KB; RAM buffer 0x023C4800) replaces the last
`strh r1, [r0, r2]` (0x02034414) of FUN_0203427C, the HUD update every scene
calls on load and on time changes. It moves the month/day/weekday objects off
screen (y = 0; clearing their visible bit does not stick), copies the clean top
strip of the box frame to the buffer, blits the "1st month", weekday and "1st"
pieces there centred on frame x 66, and copies it into the frame's tiles. The
sheet base comes from the scene's digit-0 frame record (tile - 128); the VRAM is
main OBJ when POWCNT1 bit 15 (LCD swap) is set, else sub (the Jobs > Find Work
screen drives the top screen from engine B). It does nothing when the first
HUD object is not alive (screens without the box still run the update with a
stale frame base). Step 7 fills the data block (strip, pieces, widths; Arial
Bold 12/8 because Verdana does not fit). Checked in game: main room, Notebook,
map, Family Diner, Park, Jobs > Find Work, and after Kill Time (PM 07:00). The
flea market (market.R00) was checked by the user: AKINDO (next to the Park) ->
open the shop, list an item, choose the time; the box shows correctly. The black blocks on
the status screen after Kill Time stay with the guard in place, so they are not
Hook 8; the user has seen them before and puts them down to the edited test save.
**Shop / flea-market money box and price: DONE 2026-12-16** (checked in game at
AKINDO buy + listing screens and the Convenience Store).
- 所持金 -> "Money", 円 -> "yen": baked into one 128x64 OBJ frame (palette 2, the
  digits are separate sprites) at tiles 212-339 of market.R00 chunk 2 AND shop.R00
  chunk 1. Op `money_box` (step 7) erases both labels and draws them, placed by
  measured ink ("yen" 3 px after the last digit; 2 px read as "99000yen").
- Bubble price "１０００円" -> "1000 yen": built by the routine at 0x02035600 from
  the digit table 0x0207CA98 (full-width 0-9, then 円). Step 6 makes the table
  half-width (0x90 + ASCII; its only other user is the JP-only CMD 0x02), Hook 9
  (0x023C15A0) writes " yen" in place of 円, two stores are NOPed and the centring
  widths become 6 px per digit / 24 for " yen". Verifier: 43 checks.
- Not issues (user, 2026-12-16): the item title cards (e.g. "THE左脳力！Vol.1",
  "リップパレットA") and the JP fee strings in the map card data at
  0x02066DA0-0x02066F1B.
- Stretch (user, 2026-12-16): the listing line "Let's try listing this item for
  700 for 1 hours!" (no "yen", "1 hours"), and the AKINDO map card wrapping
  "★Vendors" as "★Vendor / s".
- Testing lesson: loading a save state made on an earlier build after swapping the
  ROM crashed the game in Try Open Shop (heap free-list corruption in the 0x320
  file-table block, CPU exception handler at 0x02005C68). The same flow from a
  fresh boot works. Use save states only within the same build.
How the scene data works (same for the top screen):
- Object table in ARM9 (Schedule at 0x0207FD9C main / 0x0207FE00.. sub): 8-byte
  records (4, frame, centre x, centre y), -1 ends. Objects live at
  0x021B0B5C + n*0x84; obj+0x08 = current frame, obj+0x0E/+0x10 = x/y * 16.
- Frame list in ARM9 (Schedule frames 3-50 around 0x0207FF00-0x02080100): kind 0 =
  (0, tile, shape<<4|size); kind 1 = inline parts (tile, ss, x, y) .. -1. Built at
  scene load (0x020192AC) into 16-byte RAM records at 0x021AFED8 + 16*frame
  (+4 tile, +8/+0xA shape/size bits, +0xC part-list pointer).
- Renderer 0x0201A2E0: sprite left = centre - half size (bounding box for parts).
Findings that led there, Schedule header:
- Sub OAM shadow buffer at 0x021B8F90 (entry n at +8n); header = entries 12-14.
- OAM is built every frame by a cell renderer at 0x0201ACxx-0x0201AEAC (writes attr2
  at 0x0201AEA4): r7 = cell OBJ entry (attrs at +4/+6/+8/+0xA), r9 = sprite object,
  final x/y on the stack (sp+0x4C/0x4E). Month change only switches the digit
  sprite's tile (OAM tile 0 -> 4 -> 8), so the layout comes from a cell bank loaded
  at runtime, not from code immediates (no MOV #0x60/#0x71/#0x91 in ARM9; no overlays).
- Next step: find which file/chunk the cell bank comes from (break on writes to the
  cell entries at scene load) and whether giving the header wider sprites is a data edit.
- Also still JP: the flea market and shop "ヶ月目" counters (market ch2, shop ch1).
Disassembly: capstone is not in the venv; a scratch copy was used (pip --target).

## Next session (2026-12-17): task order set by the user
1. **Heap guard.** In `build_patched_rom.py` change the word at 0x0201C0A4 from
   `E3C0201F` (BIC R2,R0,#0x1F) to `E3A02623` (MOV R2,#0x02300000) with an
   original-word check, plus a matching check in `verify_patched_rom.py`. Caps the
   game's heap below the patch RAM (text bank 0x02300000, remap, hooks at
   0x023C0000-0x023C4740 incl. Hook 8's data, Hook 8 buffer 0x023C4800, trace
   0x023D0000). Re-measure heap use in game afterwards (memory note
   project_patch_ram_in_game_heap: peak use was ~0x02212414).
2. **Family Diner order line** "< チャーハン・・・・・1000円 >" still JP.
3. **Location survey:** visit every map location and record its contents (menus,
   shop items/prices, lessons, characters, leftover JP) in `docs/SCREEN_RECIPES.md`.
4. Then the review findings below, in this order: stale hook sizes (relocate
   without build_boot_hook), Hooks 2/4 not loading + double load + trace buffer
   in release, text bank space, step 7 Wage/Money/Min Day/MinHrs global search ->
   exact addresses, step 7 portability (font paths, cwd paths, non-atomic ROM
   write), stale docs (CLAUDE.md, NAVIGATION_GUIDE.md, remap address given as
   0x02350000 / 0x0234C000 / 0x023B0000).
- The user will explain how to reach the **interview screen** (interview
  appointment lines are still unchecked in game); add the route to
  `docs/SCREEN_RECIPES.md` when given.
- Stretch: the listing line "...for 700 for 1 hours!" and the AKINDO card's
  "★Vendor / s" wrap. Deferred: Schedule mood stamps (ハッピー/ノーマル/ワルイ),
  memo hints (not reachable on the test save yet).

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
