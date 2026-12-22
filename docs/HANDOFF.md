# Handoff: translation patch

Current branch: `image-cleanup`, from `main`. (`review-fixes` is merged and deleted.)

## Start here (2026-12-21, evening)
**State.** Branch `image-cleanup`, ahead of `main`, **not pushed** (push only when the user says so). The full
review (`tmp_lint_review/FULL_REVIEW_2026-12-21.md`, with the corrections by Astra and Neon at its top) is fixed and
committed. The user approved the redrawn pictures on 2026-12-21: 31 ending cards, 9 `mg4` banners, 10 arrival
banners, the name-entry buttons and "Outfit". **Album picture 14 stays as it was; the user prefers it.**
The cards and banners were then seen in the running game (see "Seen in game 2026-12-21").
The unpushed commits were rewritten to remove a private folder path; old hashes in notes may not exist.
Step 8 runs 58 checks and needs step 7 to have run (`translation_data/graphics_build.tsv`). The full
`translated_script.tsv` (6,021 rows) is git-ignored: back it up before editing, and **edit it (and every TSV)
as plain text lines, never with csv.reader / csv.writer**.

**What the user is doing now: the final check before calling it "ready to ship".** The kit is in
`final_check/` (local, git-ignored; `final_check/README.txt` explains it):
- `roms/NANA_EN.nds` (as it ships), `NANA_EN_extras_unlocked.nds` (Album + Sound open),
  `NANA_EN_extras_minigame.nds` (Album opens the hidden Mini Game screen). Test ROMs only differ in code words.
- `saves/clean.sav` (unedited, "Kana", month 1 Fri 1st 7 PM) and `saves/friendship_high.sav` (all nine scores
  1000, nothing else changed). The old test saves also set a "stage" byte per character, and **that** is
  what broke the clothes on the Fashion and status screens; `tools/make_affinity_save.py --stage` must not be
  used for screenshots of clothes.
- `images/`: 50 sheets and 2,207 single pairs (every changed picture, JP left / EN right) and `assembled/`
  (pictures built from several sprites, put together as the game shows them).
Rebuild it after a change: build, `tmp_lint_review/session_tools/make_final_check.py`, then
`tools/_make_jp_vs_en.py` and copy `all_screens/jp_vs_en/` into `final_check/images/`.
Wait for the user's findings; fix them the usual way (label TSV or `src/`, full build, look at the sheet).

**Headless emulator (new, 2026-12-20).** py-desmume reaches the game if the save is loaded with
`e.backup.import_file(sav)` right after `e.open(rom)`. Driver: `tmp_lint_review/session_tools/pyds.py`
(`Game(rom, sav).boot()`, `press`, `touch`, `shot`). One emulator per Python process. After `boot()`, wait
~240 frames before input; Fashion on the main room is touch (190, 106). Work on copies (scratchpad).

**Part 3 (pictures review): finished.** Both outside reviewers (Neon = Gemini, Astra = ChatGPT/Codex) checked
the fixes three times; nothing is open. Tables, outside the repo (the reviewers must not see each other's
reports): `~/Documents/NANA_review/part3_comparison.md` (findings + status),
`part3_quick_review_comparison.md` (the quick reviews + status), `part3_fixes_for_review.md` (the message
sent to them). Notable changes from part 3:
- Fix of an **original-game bug**: the Sales Pitch quiz lists (`SALES_PITCH_LISTS` in `build_patched_rom.py`,
  checked by the verifier, noted in the README). Astra played all three speeches in DeSmuME.
- ★ on the six career jobs (`star_rows`, drawn with Segoe UI Symbol); "Pro Stylist" kept.
- Rebuilt art by voting across sibling pictures (`bonus_cards.py`, arrival banners, System buttons, name entry,
  character confirm), shift-oval shading, the ending choice's OK (frame list at 0x020EBB50), Album pictures.
  The method is in `docs/ui_button_style_notes.md`.
- Every label scan stops the build on a chunk it cannot read (a skipped chunk would shift later labels).
- Kept on purpose: Sevens rules page, the faint 完成度 behind COOKING, Album 12's headline, あ in the MESSAGE
  icon, ナナ under the logo, Blast / Trapnest in title case on the ending labels.
Evidence and preview scripts: `tmp_lint_review/part3/` (`*_preview.py` render one patch from the original ROM,
`sprite_dump.py`, `changed_sheet.py`, `astra_q.py <va>...`).

**Preferences the user stated**
- Gemini's wording is welcome when it fits the line limits. Wording fixes for cohesion need no permission;
  report them afterwards.
- Buttons must look like the originals; the lettering style we use is good. All labels on one height.
- Puu-saku, not "Buu-saku". "Let's see..." stays for えーっと.
- Tiny unreadable Japanese in pictures may stay.
- The staff names in the ending credits stay Japanese (decided 2026-12-21): their eight rows in
  `translated_script.tsv` are empty on purpose, so the audit counts "8 lines have no English yet".
- When the two reviewers disagree, the user goes with Astra.

**Seen in game 2026-12-20**: all 89 memo pages, all 59 item descriptions, the six shift warnings, the quiz
pills, the new-game questions, name entry and look screens, the countdowns of eight minigames.
Memos can all be shown at once: RAM `0x02036F50` (beq) -> `E1A00000`.
Seen by Astra in DeSmuME on the final builds: START! in Cooking / Photo Shoot / Ticket Check, "Left: 10",
"Shiny Lip Gloss!" as the right answer, the three Sales Pitch speeches, the mg3 banner in five minigames.

**Seen in game 2026-12-21** (headless, on copies; screenshots in `final_check/images/in_game/`): a rental from
start to finish, the endings of all six careers for both bands (one choice each) with the credits and the player's own credit page,
the writer's six articles, all 31 ending cards with their descriptions and the OK button, 574 of the 577
conversation buttons (not "Just a little" / "For a while" / "For a long time": no menu shows them), the System menu, name entry, the confirm screen, the shift screen, all nine `mg4` topics, the nine arrival banners with the
roulette and bonus cards, the six ★ career jobs, the shortened Change Shift help. How to get there again:
- **Any script**: in the main room write `[0x021BE35C]=0`, then `[0x021BE364]=script address`. BLAST ending
  `0x020D0BC8`, TRAPNEST `0x020D29B8`; one of the ending choices `0x020D1C98`.
- **A career's ending**: before launching, write (16-bit) `[0x021BE42A] = career << 4` and `[0x021BE434] = career`;
  0 musician, 1 hair & makeup, 2 stylist, 3 writer, 4 photographer, 5 stage design.
- **Any conversation menu**: launch the script `11 52 <menu, 2 bytes> 15 7A 00`. Menus 0-7 are fixed ones; from 8
  on they come in sixes, the same three answers in every order, up to 1171; 1172 is Yes / No.
- **Any minigame**: the hidden Mini Game screen with `0x0203296C = E3A05000 | N` (13-17 are the `mg4` games).
- **A friend arrives in it**: `0x02057E9C = E3A00001`, `0x02057EA0 = E12FFF1E`, and `E3A00000 | character` (0-8)
  at `0x020583EC`, `0x0205840C`, `0x02058680`.
- **Change Shift help**: write `[0x02081838]=0x02083A58` before opening Find Work.
- **Rental**: Ando Real Estate, 09:00-18:00 (route in `SCREEN_RECIPES.md`; hold the map edges ~900 frames).

- **Work trials**: all 20 were run (`gm4.py`), with all six Proofreading passages. In a script they are
  `11 61 00 00 00 02 <game, 4 bytes> <0, 4 bytes> 00 00 00 F1`, then `15 7B`; game 1-20, F0 for a normal shift.
  From the Mini Game screen game 12 is Proofreading: `0x02032A88 = E1A00000` for the magazine passages,
  `E2855004` for the fashion ones.
- Opening a scene from the main room leaves the room's menu behind it; the Japanese game does the same.

The scripts for all of this are in `tmp_lint_review/session_tools/live/`.

**Open questions for the user**
- The old local branches, worktrees and a stash hold the history from before the rewrite: never push them.

**Tools.** `tmp_lint_review/session_tools/` (local, README inside): `build_all.sh` (full build + checks;
`STEPS="translate_r00_graphics"` for art only), `close.py` before a build, `mktest.py` after it (test ROM with
Album / Sound open), `make_final_check.py` (the final-check kit), `pyds.py` (headless emulator),
`baselines.py`, `refresh_sheets.py <stem>...` (JP/EN sheets and `all_screens/changed_buttons/`), `unseen1.py`,
`memos.py`, `shift_warnings.py`, `itemfix.py`, `qz.py`. After rewording a starter line, run
`src/export_starter_lines.py`. Never name a script after a standard module (a `warnings.py` broke every script).
Start BizHawk with `EmuHawk.exe --lua=C:/BizHawk-mcp/src/bizhawk_debug_api.lua roms/YNAJA4_00_patched_test.nds`;
on New Game the overwrite question defaults to No, and never press Begin.
Comparison sheets: `tools/_make_jp_vs_en.py` -> `all_screens/jp_vs_en/`; gallery:
`tools/_render_all_graphics.py`, then `tools/_make_gallery.py`.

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
   from `src/` again (eleven `src/investigation/` scripts were still broken; fixed 2026-12-21).

Checked in BizHawk: title menu, Fashion, map + Family Diner info card, diner
menu and order prompt ("Cash: 99000 yen / < Ramen.....500 yen >"), "Paid 500
yen.", schedule "Rent···50000 yen". NOT reachable on the available saves (no
contacts, no jobs, no memo hints yet): emails, interview appointment lines,
memo hints. Check those when a save gets there.

BizHawk notes: EmuHawk does not lock the ROM file on this setup (still
close/rebuild/open to reload). Game state autosaves only through the game, but
BizHawk flushes SaveRAM on close: test on a copied ROM name with a copied save.
Bridge (`C:\BizHawk-mcp`) fixes are on its branch `fix-write-verify`.

## Review fixes: done 2026-12-19
Two reviewers (Astra, and Neon = Gemini) checked the decoding (part 1) and the English (part 2) of
0e50a7a. Their findings, each checked by us, are in `Documents/NANA_review/` (outside the repo).
Backup from before the fixes: `E:/ds_translation_backups/2026-12-19_before_review_fixes/`.
- **Character table**: 53 entries of `docs/user_encoding.tsv` were lookalikes (ピ, ロ, 終, 一, 技, small
  kana...). The decoder no longer guesses brackets at the start of a line.
- **Rows**: 6,021 now. 17 false ones are gone (16 starting in the middle of a command, word or page,
  one of blanks only), 今 at 0x0209ed94 is new, every `rom_off` is right, and three endings have their
  full length (they stopped after one sentence).
- **`[PARTNER]`** is CMD 06, one byte: the character with the highest score, used in the endings. Its
  name table (0x02066FDC) and the default name of a blank entry ("Player") are pointer patches.
- **Layout**, seen in game: 09 00 centres ONE row, so centred narration needs it before every row; 0B 06
  hides a third question row, so it is dropped when ours has three; 04 10 ends the red heading of the
  job help; leading newlines of a mail are not drawn. Hearts and notes are two columns wide, a job name
  up to 26. Mail headers are limited to 34 columns, and a line that does not fit now stops the build.
- Rent and deposit are stored in units of 100 yen: keep the `00` after the number.
- Jumps in scripts are signed (`relocate_script.py`, `audit_text_coverage.py`). Hook 8 saves r11.
- **Buttons** misread from the art: Kanga, Ao Dai, Flex Your Biceps, Kiss a Tree, Little sister type and
  others. Read the picture, not the `japanese` column.
- **Pills** (user, 2026-12-20): every 96-tile button now uses the game's own pill, not our template. mg1
  has a speech bubble and plain stripes, text right after the bubble (`own_pill`). The pink and purple
  ones (dialogue, shop, locations, jobs, notebook, Fashion) are recovered from the lettered originals by
  `src/game_pills.py`. `short/long_button_template.png`, the user's own drawings, stay as the fallback.
- Names: Puu-saku, Demon King, Wife Next Door 3, Gyudon Machinoya, Pro Stylist (the starred job).
- **Left as they were**: the text loader does not retry a missing file (a test asks for that); "It was!"
  at 0x020b3d3e; Kasai-san; "day(s)"; Blast / Trapnest in title case on the ending labels.

## Full script revision: done 2026-12-19
Every English line was reread against the Japanese; 4,891 of the 6,037 rows changed. Pre-edit copy:
`translated_script.pre_revision_20261219.tsv`. The shared files were exported again
(`starter_lines.tsv`, `starter_allowlist.tsv`, the sample).
- **Player name restored** in about 230 rows that had dropped it, so `lint_allowlist.tsv` went from
  370 entries to 52. "Sis" was a wrong guess for "ねえ、[NAME]さん". Still without the name: the seven
  first-reply emails (no room), one line that already says it once, and the debug strings.
- **Real mistakes fixed** on the way, such as シンのピアス read as "bass" (it is his earring) and the
  afro wig sold to Yasu as "a shirt".
- **Quiz button**: モンチ was read as モシチ, so the answer said "Moshichi"; it is "Monchi" now, the name
  in the dialogue (`mg1_labels.tsv` 275, chunks 409 and 411).
- **Wording to keep**: "show", not "live"; "Oh," not "Ah,"; hearts and notes replace the final
  punctuation ("See you♪"); Shin-chan, Misato-chan, Seiji-san, Mr. Kudo, Mr. Narita; no "-chan" on
  `[NAME]`; item names as on the shop cards; quiz dialogue uses the words on the answer buttons.
- `[NAME]job`, `[NAME]shift`, `[NAME]interview`, `[NAME]pay`: job names bring their own space.
- A row two bytes after another one can start **after** the value command, so it cannot show the value
  and needs its own wording (0x020bd7d9, 0x020bf03f, 0x020bf565 and five more).

## Mismatched names: done 2026-12-18
105 rows of `translated_script.tsv`, readings checked by a reviewer agent. Pre-edit copy:
`translated_script.pre_placenames_20261218.tsv`. Lint clean, 48 verifier checks pass.
- **Name tags.** The table at `0x02067094` feeds the tag above the dialogue box, and eight
  rows showed the wrong speaker (Kyosuke as "Hachi"). `relocate_script.py` had the right
  names in `CHAR_NAME_TRANSLATIONS`, but a row filled in the TSV wins over that table: keep
  the two in step. Now Mika, Shoji, Senpai, Kyosuke, Receptionist, Sachiko, Uehara, Yuri.
  美加 = Mika is the least certain reading.
- **Seiji** replaces "Hoshiji" / "Shinji". 0x02096e3b keeps "you": he is the one spoken to.
- **Places** use the map's names, including ファミレス = the Family Diner, except 0x02086d34
  (what do you eat at a family restaurant: the kind, not the place).
- Checked in game: all eight tags (by pointing Ren's slot, RAM `0x020670BC`, at each name),
  Hachi's email and its Schedule entry on day 4, and six more Schedule entries (up to
  three lines) by the same trick. The other rows were not seen in game.
- Testing: Schedule pointers are patched to the English text, so swap in the value held by
  another slot, not a Japanese address (that shows Japanese).
- The live heap end is at `0x021C219C` (reads `0x02300000`), not `0x021C2194`.

**Wording approved by the user and applied 2026-12-18** (48 more rows; pre-edit copy
`translated_script.pre_wording_20261218.tsv`):
- 21 rows that start one byte early (0x020c47ca-0x020c50dd) had a wrong or missing weekday,
  or "month" for "week". Each now copies the row one byte later.
- "Mr. Seiji" -> "Seiji-san"; Narita is "Mr." everywhere (from a reviewer's memory of the
  manga, not seen in game); "the Dept. Store" / "the Discount Shop" in dialogue, emails,
  memos and the Schedule; "Photographer's assistant" in Schedule rows 0x02083820 and
  0x02083848; "Yeah, I am." in 0x02096dcb.

**Cohesion fixes, 2026-12-18** (the user: such changes need no permission, just report
them). Pre-edit copy `translated_script.pre_assistant_20261218.tsv`.
- The job is "Photographer's Assistant" on its button (job.R00 chunk 73), in dialogue
  (0x02082924) and on the Schedule; the button "Stylist Helper" (chunk 93) is now
  "Stylist Assistant", as in the script.
- 0x0208f89f: "Mr. Narita, this is who did the styling for me the other day."

## Work shift screen (2026-12-18)
The user won the Stage Design trial and landed on this screen, which was still Japanese. It
opens after being hired and from Job Manager > Change Shift; the job overview before it uses
the same labels.
- **Art**: op `shift_screen` in step 7, drawn by `src/shift_screen.py`. Labels and units are
  sprites in job.R00 chunk 0 (palette 1; live tile = OAM tile * 2), the weekday circles are
  8bpp background tiles in chunk 5, map 13. Chunks 4 and 5 hold several maps each: a section
  is {count, end offset of each entry in words, data}. Edited in place, no tile added.
- **Status line** (day + time + message): templates at `0x02081860`, filled in by
  `FUN_0203da94`. The build used to skip templates that start with a control code; three now
  have English in `STATUS_TEMPLATES` (`relocate_script.py`): Available / Off hours / is a day off.
- **Warnings** (pop-up of two lines, 21 letters; table `0x02081870`): they were wrapped for a
  wider box and cut mid-word. New layout `shift_warning` in `text_rules.py`, centred by hand.
- **Job names** in dialogue now match their buttons (21 rows), and the "job added" messages have
  one form: New job added: "Place - Job". Pre-edit copy
  `translated_script.pre_jobnames_20261218.tsv`.
- "Um, I'm the one who called about the part-time job." replaces "I'm calling about" (0x020c8570:
  she is there in person).
- Seen in game: hired flow to "The interview is over.", both screens, Off hours, Available, and
  the warnings for hours, days and one start per day. Not seen: "is a day off", the other three
  warnings, the lines for not being hired.
- The test save is now in the main room, Sun 3rd 6 PM, with the Live House job. The save from before
  is next to it as `YNAJA4 00 patched test.before_hired_20261218.SaveRAM`.

## Skill ratings, rejection lines, meter label (2026-12-18)
- **Skill ratings** on the status screen: op `skill_ratings` (`src/skill_ratings.py`), st3.R00
  chunk 2, tiles 1360-1539, ten levels: Hopeless, Not Great, Iffy, Average, Not Bad, Pretty
  Good, Nice!, Amazing!, Perfect!, Unreal!. Critic PASS. Their frames are at `0x020E9B4E` + 28 per
  level (tile at +0, +8, +16): change those in RAM before opening the screen to see any level.
  The test save only has Hopeless and Pretty Good.
- **Failing an interview** seen in game (Salon Staff, Hair & Makeup trial left to time out):
  "Hmm... sorry, but you didn't pass. Study more and come back." / "Oh, I see... That's too
  bad..." / "The interview is over." The other bosses' lines were read in the script only.
- **Completion meter** of Hair & Makeup: 完成度 -> "Finish", op `meter_label`
  (`src/meter_label.py`), mg4.R00 chunk 2 tile 898.
- **Schedule mood stamps do not exist.** The old note came from digits and arrow buttons
  sliced at the wrong size; the three rows are gone from `schedule_embedded_labels.tsv`.
- Test save: Tue 5th 9 AM, one hour before the Salon Staff interview (Beauty Salon, then Kill
  Time 1 hour). Earlier ones are kept next to it: `.live_house_20261218`, `.before_hired_20261218`.
- **The clothes glitch is the edited test save, not the patch** (checked 2026-12-18): noise line
  and scrambled lower body on the status and Fashion screens, body parts over the face in
  Makeup. The same save shows it on the original Japanese ROM; the normal save ("Kana") is clean
  on both ROMs. Judge clothes, hair and makeup art with the normal save only.

## Makeup panel headings (2026-12-18)
Fashion > Makeup, paged with L / R: Lipstick, Blush, Eye Shadow, Mascara. Op `makeup_headings`
(`src/makeup_headings.py`), osyare.R00 chunk 3, 8bpp panel maps 1, 3, 4, 5. The plaid repeats
every 64 px, so the background is copied from a clean stretch. The new words reuse the tiles the
old ones free: with the baseline on row 20 they fit, one row lower they do not. Seen in game.
To play with a normal save: `roms/YNAJA4_00_patched_normal.nds` (re-copy it after a rebuild),
whose save is a copy of `YNAJA4 00 patched.SaveRAM`.

## Japanese lines the patch missed (2026-12-18)
The user had seen rare Japanese lines in Sevens and sometimes after sleeping. Cause: the hooks
translate a line only when the game asks for its exact address. `src/audit_text_coverage.py`
now lists every Japanese line the game can ask for that the remap lacks (stored pointers, and
every message reached by walking the dialogue scripts down both sides of each branch). It found
45 and runs as step 4b, so a new gap stops the build.
- **Sevens**: two of the twelve opponents say "Pass" at 0x02065890 / 0x02065898, just below the
  old lower bound of the lookup (`REGION_START`, now 0x02065890).
- **Seven spoken lines were in no data file**: they follow the stage command `11 57 80 01` and had
  been taken for part of it. Two are Ren and Reira visiting the player's room with a present after
  a live (0x020c67d0, 0x020c69f7): most likely the line seen after sleeping.
- **15 minigame reactions** are asked for at their leading newline, one byte early;
  `relocate_script.py` now adds an entry for any stored pointer to a message's layout bytes.
- Also added: four "the live begins" captions, the band and staff captions (these show the player's
  name: "Guitar: [NAME]"), "Rare Item", and two notices for an invalid job.
- Three caption rows started one byte late, which turned a layout command into a name; they have
  aligned rows now (0x02077a7c, 0x02077af8, 0x02077bb8).
- Pre-edit copy: `translated_script.pre_coverage_20261218.tsv`. Every line was checked through the
  real hooks offline. **None has been seen in game yet.**
- Left in Japanese on purpose: the copyright line and the kana keyboards (`KEEP` in the script).

### The other way round: rows that are not real text (2026-12-18)
- **Command lengths corrected.** `op11_length` had `11 00`-`11 3F` as 2 bytes (they are 4) and
  `11 5A` as 6 (it is 2), and `15` sometimes as 10 (always 2). All 23,623 commands in the scripts
  now match the game's own decoder (FUN_0204143C run under unicorn).
- **Garbled rows removed.** 863 of the 6,880 rows were not real lines: most started a byte or more
  early and repeated the line after them with garbage in front. They are gone from `script_map.tsv`,
  so extracting the Japanese gives clean lines, and from our script. 14 credits / narration rows
  that started late moved to their real address.
- 504 real lines used to show the English of their garbled double. A subagent chose the better
  wording for each, and the result is on the real row. Pre-edit copy:
  `translated_script.pre_junk_20261218.tsv`; both old wordings are in `junk_row_pairs.tsv`.
- Gift names now match the shop buttons in all four places (hint, memo, shop, "Sold ..."), and the
  three hints about 奈々 say Hachi instead of Nana. Checked offline only.
- A row at a real address now always wins in `relocate_script.py`, which also gave 12 lines their
  first words back ("Yeah. Thanks!"). `audit_text_coverage.py` fails on a garbled row.

## Starter lines for other translators (2026-12-18)
The repo ships our English for 1,384 of the 6,021 lines (the user's choice): names, fixed layouts, lines
that must match buttons, lines with an inserted name or number, emails, and the intro. The 934 lines that
only mention a character stay out, unless they are in one of those groups. `populate_script_text.py` fills
them in (`--blank` skips them) and marks inserted values in the Japanese as `[NAME]` / `[VAL]`.
**After rewording one of these lines, run `python src/export_starter_lines.py`**: it rewrites
`starter_lines.tsv`, `starter_allowlist.tsv` and the intro sample. Tested from two fresh clones: the
starter build and the sample build both pass all 48 checks.

## Next
See the artwork queue under Open items for the Japanese known to be left. Not seen in game yet: the Sevens
card game text, the other jobs' work trials.

## Full graphics sweep (2026-12-19, branch `image-cleanup`)
`tools/_render_all_graphics.py` (local) renders every picture of all 32 R00 files from the patched
ROM into `all_screens/` (local, never committed) and marks each as changed or identical to the
Japanese ROM. It also decodes the DS 3D textures (formats 1, 3, 4, 6) in osyare, chara and
Flash_data, which the older tools could not.
- Found and fixed: 206 item name cards (item.R00 449-672), System / Notebook / Quit in loc_com and
  shop, the closed-shop badge on the map, Clear Time / Time Left on the results, 第N問 in the
  interview minigames, the Belongings / Collection List headers, the headlines and the entrance
  sign in the Album (`leftover_labels.py`,
  `print_labels.py`; op `leftover_labels`).
- The mg1 label read as "Time 10 left" is 残り10問: "Questions 10 left".
- Word cards: a card's palette is the chunk AFTER it. "for a" and "Only in" were garbled in game.
- Result cards: each 64x64 sprite bounces on its own, so each holds one word (WELL DONE, GAME OVER,
  YOUR TIME IS UP!). To see a time-out, write 20 to the timer at 0x021BE42A (u16).
- Flash_data.R00 87-98 are animation scripts (2-byte commands; each opens with `0x20nn, picture + 1`
  pairs that together name all 87 pictures); no text. map.R00 chunk 1 is the right half of the town
  map, with the palette of chunk 0. Flash_data picture 71 is the title logo, used by script 94.
- The DS menu title is set in step 6 (`banner.py`).
- Item cards sit in a frame narrower than their sprite: keep the text within 98 px.
- Script: 23 lines had lost the name Hachi, the voice cast missed four actors and had the wrong
  one for Naoki, and the memory quiz used other words than its answer buttons (Guts!!, Pop Rock).
  Menu bullets are the Japanese list bullet (0x95 0x1D). Pre-edit copy of the script:
  `translated_script.pre_names_20261219.tsv`.
- The hidden Extras > Mini Game screen: in RAM change 0x0202F15C from E3A00080 to E3A000A0, then
  open Album. Byte 5 of the struct at *0x02079D80 is the minigame (0-20) that Play starts.

## Open items
0. **Artwork sweep: done 2026-12-19.** Found by listing every R00 chunk that is still
   identical to the Japanese ROM; the notes had called these files done.
   - Profile page date, "1st month  Fri 1st" like the date box (user's request): Hook 10 at
     0x023C4C00. FUN_02053108 sets obj 56-59 once when the page opens; the hook rewrites the
     RAM records of frames 58 and 59, hides obj 57 and centres the line under the Nickname
     field. Art: `draw_date_sprites`, 344 tiles appended to st3.R00 chunk 2 (1562 -> 1906;
     the names start at OBJ tile 1970). Tested offline for all 651 dates and in game on three.
   - Seen in game: the question header, Sevens emblem (4th), profile page labels, title tagline (the recognized English
     name, the user's choice) (`bg_labels.py`); the
     Album bubble (`word_cards.py`) and the Album's PAGE label (`patch_album`).
   - Seen in game 2026-12-21: the Proofreading word cards (`word_cards.py`) and the mg1
     instruction banners. The banners had been drawn since June, but the `mg1` op rebuilt
     the file from the original ROM and dropped them. Step 7 now fails when a later step
     undoes an earlier one (`DISCARDED` in `rebuild_r00`).
   - The st0 answer buttons have their full border again (step 7 used to fill the middle
     with cream). `qa_button_render.py` fails them: it takes indices 6-12 for the pill body,
     which on these buttons are border and letter edges. Checked pixel by pixel instead.
   - To open Album and Sound without playing through: in a throwaway copy of the ROM, change
     the `cmp rN, #2` at 0x0202EB20, 0x0202EE38 and 0x0202F114 to `cmp rN, #0xFF`.
1. **Job ad cards: done 2026-12-17.** Text in `translation_data/job_card_labels.tsv`,
   op `job_cards` in step 7. Wording reviewed by a second agent and accepted by the
   user; six cards seen in game. 高坂 = Kosaka is the least certain name reading.
2. **Minigame rules pages and title cards: done 2026-12-17** (critic PASS, all 40 seen
   in game, approved by the user). The small pictures on 39-50 are the minigames' own
   sprites (`mg3.R00`, `mg4.R00`), placed by matching them to the pixels the Japanese
   lettering leaves visible. Best guesses: the model in the middle row of 46, the dish
   at the middle left of 48. The answer buttons on 32-38 stay empty (user's choice). `bmp/sn_bg.R00` 31-50
   (rules) and 51-70 (titles). Text in `translation_data/mg_guide_labels.tsv`, drawn by
   `src/mg_guides.py` (op `mg_guides` in step 7, replaces `snbg_photoshoot`). Wording
   reviewed by a second agent. (Later: 第N問 on cards 56-58 is "Question N" too.) It had stayed Japanese, like the
   in-game emblem.
3. Memo hints: in English, confirmed by the user 2026-12-18. You get them by talking to the
   bartender at the bar.
4. Stretch: the AKINDO listing line "...for 700 for 1 hours!" and the AKINDO
   card's wrap (fixed).
5. `.claude/skills/translate-button/SKILL.md` still names the old patcher path
   and the `_v4` ROM (not changed: `.claude/` is never staged).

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
main OBJ when POWCNT1 bit 15 (LCD swap) is set, else sub (the Job Manager > Find Work
screen drives the top screen from engine B). It does nothing when the first
HUD object is not alive (screens without the box still run the update with a
stale frame base). Step 7 fills the data block (strip, pieces, widths; Arial
Bold 12/8 because Verdana does not fit). Checked in game: main room, Notebook,
map, Family Diner, Park, Job Manager > Find Work, and after Kill Time (PM 07:00). The
flea market (market.R00) was checked by the user: AKINDO (next to the Park) ->
open the shop, list an item, choose the time; the box shows correctly. The black blocks on
the status screen after Kill Time stay with the guard in place, so they are not
Hook 8; they come from the edited test save (confirmed 2026-12-18, see above).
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

## Done 2026-12-17
- **Heap guard.** The game's heap now ends at `0x02300000` (word at `0x0201C0A4`).
  Measured live: heap end `0x02300000`, 1.3 MB free in one block, and sentinel
  words at `0x02240000`..`0x022FFFF8` untouched after menus, shopping, sleeping
  two days, location visits and job applications.
- **Family Diner order line.** Already English in this build: all nine dishes,
  and ordering Fried Rice through to "Paid 1000 yen.". The line exists once in the
  ROM, with one pointer, and that address is remapped. If Japanese shows up there
  again, note the build and whether a save state was loaded.
- **Location survey.** All 24 locations: `docs/SCREEN_RECIPES.md`.
- **Review findings**, all fixed:
  - Hooks 1-4 share one loader/lookup routine (`xlat`, `0x023C0610`): any of them
    loads the files, once. Offline test: `src/test_text_hooks.py`.
  - The trace buffer is only in `build_boot_hook.py --trace` builds.
  - The hook records the file sizes it was built for; steps 6 and 8 refuse a
    stale one.
  - The remap moved to `0x023A0000`: the text bank has 640 KB (was 320 KB with
    1.5 KB left). All addresses are in `src/patch_layout.py`.
  - Step 7: nine ARM9 labels pinned by address (the 37 shop-order hits are
    dropped; those lines go through the remap), fonts found by `src/fonts.py`
    (`NANA_FONT_DIR`, warns on another font version), paths independent of the
    current folder, ROM written to a temp file and swapped in.
  - CLAUDE.md, NAVIGATION_GUIDE, ram_map and README match the code again.
- **Interview lines checked in game**: appointment ("Please come on day 3 at
  17:00."), the Schedule entry, "Ah! It's time for my Live House Management
  interview." and the start of the interview. Route in `docs/SCREEN_RECIPES.md`.
  The mini game was not played, so hired / not hired lines are unchecked.
- The verifier now runs 51 checks.
- Keystone pitfall: it encodes a conditional call to a label defined later
  (`bleq label`) as a branch to itself, without an error. Branch around a plain
  `bl` instead, and run `src/test_text_hooks.py`.
- BizHawk pitfall: every screenshot stalls the emulator. Polling screenshots in a
  tight loop slows the game several times over and looks like a hang; put
  `wait 25` (frames) between them.
- **Names and prices evened out** (user request): no thousands commas, "yen" in lower
  case, and each dish has one name on its button, its order line and in the clerk
  dialogue. Pre-edit copy: `translated_script.pre_names_20261217.tsv`.
- **Map descriptions lined up** (user request). Bubble = 16-px lines, 16 half-width
  cells: line 0 status, line 1 hours; the description starts on line 2 when the place
  has a closing day (struct byte +5 != 8), else on line 3 (FUN_02027120). Layout used:
  status centred over the hours, closing day on line 2, category always on line 4, left
  edge at column 1. Pointers to an empty string are no longer remapped (Ando Shipping
  and Gatten Ginpei showed "Park").
- **Job ad card format** (`job.R00` 6-63): u32 3, word offsets of tiles and map, a
  128-colour palette, 8bpp tiles, 26x19 map with horizontal flips; at most 391 tiles.
- **Job names** now agree between the ad cards, the job buttons and the script
  (Photographer, Photo / Studio / Salon Assistant, Visual Design Instructor...). Three
  job names had no trailing space and would have printed "Photographerinterview".
  Pre-edit copy: `translated_script.pre_jobs_20261217.tsv`.
- Full-screen 8bpp pictures share one codec, `src/section_blob.py`. Tile limits seen in
  the originals: 391 for job cards, 468 for minigame pages.
- To see any minigame page in game: stop right before a minigame intro and point its two
  entries in the sn_bg chunk table (RAM `0x0207419C` + 8 * chunk) at other chunks.
