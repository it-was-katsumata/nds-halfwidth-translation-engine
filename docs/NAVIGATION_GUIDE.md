# NDS NANA — Autonomous Navigation Guide

This document is my reference for navigating the game in BizHawk
via MCP tools, so I can patch → relaunch ROM → reach the target
scene → screenshot → verify a fix, all without user help.

---

## ROM + save policy

- **Active test ROM**: `roms/YNAJA4_00_patched_v4.nds` — **the ONLY
  filename to use for patches**. Never bump to v5/v6 etc. (see below).
- **Original baseline**: `roms/YNAJA4_00.nds` — NEVER write. Useful
  for side-by-side comparison ("what does this screen look like
  unpatched?"). Load it via `system.open_rom`.
- **MANDATORY rebuild sequence** (close → patch → reload, never reordered, never skipped):
  ```
  1. raw_command system.close_rom
       → release BizHawk's file lock on v4
  2. (shell) python src/investigation/translate_r00_graphics.py
       → patcher writes to v4 (DO NOT bump filename)
  3. raw_command system.open_rom
       path="C:/ds_translation_patch/roms/YNAJA4_00_patched_v4.nds"
       → re-open the freshly built ROM
  ```
  Skipping step 1 corrupts the build (PermissionError or silent file
  damage that crashes the Lua bridge). Skipping step 3 leaves the user
  staring at pre-patch VRAM and save states are stale after a rebuild
  so reload IS the verification path. Never run the patcher hoping the
  user will reload manually — the autonomous flow must do both.
- **Save files**: BizHawk's SaveRAM is at
  `E:\Emulators\BizHawk-2.11.1-win-x64\NDS\SaveRAM\<rom name>.SaveRAM`
  (spaces in filename, not underscores). Don't touch this.

### CRITICAL: v4 is the only allowed output filename

The in-game `.dsv` SaveRAM is keyed by ROM basename. Continue from the
title screen only works because the save file matches `YNAJA4_00_patched_v4.SaveRAM`.
If a rebuild lands on v5 (or any new filename), Continue has no save
to load, the entire "Continue → What to do..." fast path breaks, and
the only way into the game is the full New Game flow with cutscenes.

So the rule is: **always overwrite v4 in place, never bump.** Use
`system.close_rom` to release the lock before each rebuild.

### CRITICAL: save state slots are invalidated by every v4 rebuild

BizHawk save states bind to ROM content. After overwriting v4 (any
amount of patcher work, even a no-op rebuild that changes a single
byte), all numbered save state slots become stale. `state.load slot=N`
either fails outright or restores a mismatched VRAM that looks correct
for a frame and then glitches.

**After any rebuild**, do NOT load save state slots. Re-navigate from
boot via the Continue path to reach in-game scenes. If you need quick
access to a specific scene after the rebuild, re-capture the slot
fresh from the new v4 build.

### ROM swap workflow (autonomous patch + verify)

```
1. system.close_rom                                                # release file lock
2. (shell) run the patcher, output to roms/YNAJA4_00_patched_v4.nds
3. system.open_rom path="C:/ds_translation_patch/roms/YNAJA4_00_patched_v4.nds"
4. Navigate to target scene via the canonical sequence
5. screenshot.take → Read → verify the fix
```

### Loading the original (unpatched) ROM

```
system.open_rom path="C:/ds_translation_patch/roms/YNAJA4_00.nds"
```

Useful for comparing "before vs after" on a specific screen. Save
states are ROM-specific in BizHawk, so slot 4 saved against the
patched ROM may not work cleanly against the original — re-navigate
from boot if needed.

### Known input-leak gotcha (NOT a Lua bug)

"Accept Background Input" makes BizHawk read your physical keyboard
even when the BizHawk window isn't focused. If you have NDS buttons
mapped to keyboard keys (default: Z=A, X=B, arrow keys = D-pad, etc.)
and you type in another window (e.g. a terminal), those keystrokes
leak to the game as button presses. The symptom looks like "random
inputs" — L/R pressed for no reason, quick saves triggered, the cursor
moving by itself.

**Fix**: in BizHawk → Config → Controllers → NDS Controller, unbind
the physical keyboard mappings (or just be careful not to type
anywhere while testing). The MCP bridge injects inputs via Lua's
`joypad.set` which doesn't go through the keyboard mapping at all, so
clearing the mappings has zero impact on automated control.

### BizHawk 2.10/2.11 NDS touch XOR bug (CRITICAL)

`joypad.setanalog` and `joypad.set` with numeric `Touch X` / `Touch Y`
get **XOR'd to neutral** whenever a mouse binding exists on the touch
row of the NDS controller config (it's the default). The tap "fires"
(`Touch=true` registers) but the coordinates land at the mouse cursor
position, not the values we sent. See [BizHawk issue #4535](https://github.com/TASEmulators/BizHawk/issues/4535)
— regression from 2.9.1, still present in 2.11.x. There is no fix in
released builds as of 2026-05.

**Workaround (two parts, both required):**

1. **Rebind the `Touch` row in BizHawk** away from mouse:
   - Config → Controllers → NDS Controller
   - Find the row labelled `Touch` (it usually shows
     `WMouse L, X1 Touchpad` by default)
   - Click the field and rebind to a keyboard key you won't press
     during testing — `F12` works well
   - Apply / OK. BizHawk persists this in its config file across
     restarts.
2. **Park the mouse cursor at top-left of the BizHawk window** (or
   off the BizHawk window entirely) before any scripted tap. The
   `Touch X` / `Touch Y` rows usually can't be rebound from mouse,
   so the only way to keep their mouse contribution neutral is to
   physically place the cursor at (0, 0). XOR with neutral = passthrough.

**Lua bridge note**: the `input.touch` action uses both `joypad.set`
(for the digital `Touch` boolean) AND `joypad.setanalog` (for the
numeric `Touch X` / `Touch Y` coords). Verified working — see the
2026-05-24 BizHawk-MCP edit `joypad.set + setanalog` in
`src/bizhawk_debug_api.lua`. The `Touch X` and `Touch Y` keys have a
LITERAL SPACE in the name — not `TouchX`/`TouchY`. Wrong key names
get silently dropped.

---

## BizHawk MCP tool cheatsheet

Two kinds of bridge call. **Raw actions** all go through the one MCP tool
`mcp__bizhawk__emu_debug_raw_command` with `action="<name>"` + `params={...}`
(written `raw_command(...)` below for brevity). The rest are **dedicated MCP
tools** (`mcp__bizhawk__emu_debug_*`). Param keys are matched exactly and a wrong
key is silently ignored, so they are spelled out verbatim here.

| What | Exact call (action + params) |
|---|---|
| Whole navigation in one shot | `raw_command(action="input.sequence", params={seq:"press A; sleep 6; press Right; touch 128 96"})` |
| Press one button for N frames | `raw_command(action="input.press", params={button:"A", frames:8})` (frames default 8, NOT one) |
| Touch (x,y) for N frames | `raw_command(action="input.touch", params={x:128, y:96, frames:8})` |
| Release a held touch | `raw_command(action="input.touch_release")` |
| Screenshot to PNG | `raw_command(action="screenshot.take", params={path:"C:/BizHawk-mcp/dumps/foo.png"})` |
| Close ROM (release file lock) | `raw_command(action="system.close_rom")` |
| Open ROM | `raw_command(action="system.open_rom", params={path:"C:/...nds"})` |
| Hard reset (reboot core) | `raw_command(action="system.reset")` |
| Dump memory region to file | `raw_command(action="memory.dump_to_file", params={address:"0x06600000", length:32768, path:"..."})` |
| Read POWCNT (lcd_swap) | `raw_command(action="powcnt.read")` |
| Decode DISPCNT | `raw_command(action="dispcnt.decode", params={engine:"main"})` — engine is `"main"`/`"sub"` |
| Decode VRAMCNT banks | `raw_command(action="vramcnt.decode")` |
| Read a BG layer + 32x24 tilemap | `raw_command(action="bg.read", params={engine:"sub", index:3})` — index 0-3 |
| Parse OAM sprites | `raw_command(action="oam.parse", params={engine:"sub"})` |
| Get emulator state | `mcp__bizhawk__emu_debug_get_emulator_state()` |
| Read a memory range | `mcp__bizhawk__emu_debug_read_memory_range(address="0x07000400", length=1024, domain="System Bus")` |
| Read one byte | `mcp__bizhawk__emu_debug_read_memory(address="0x...", domain="System Bus")` |
| Advance N frames | `mcp__bizhawk__emu_debug_frame_advance(count=N)` |
| Save / load state slot | `mcp__bizhawk__emu_debug_save_state(slot=N)` / `emu_debug_load_state(slot=N)` |

### Param gotchas (each of these cost real time — read before using the bridge)

- **`input.sequence` takes `seq` (one flat string), NOT `sequence` or `steps`.**
  A wrong key returns `success:true` with `ran:0` and does nothing. Grammar:
  steps split on `;`, fields on spaces:
  - `press <BTN> [frames]` (frames default 8) e.g. `press A`, `press Down 8`
  - `touch <x> <y> [frames]` e.g. `touch 128 96`
  - `wait <frames>` advance N emulated frames
  - `sleep <secs>` wall-clock real seconds (game keeps running during it)
  Button names: `A B X Y L R Up Down Left Right Start Select`.
- **`engine` is `"main"` or `"sub"`, NOT `"A"`/`"B"`.** `oam.parse`,
  `dispcnt.decode` and `bg.read` test `engine == "sub"`; ANY other value
  (including `"A"` and `"B"`) silently reads the **main** engine. Passing `"B"`
  is exactly why `oam.parse` once looked broken and returned an all-`0xC0` blank
  list: it read the empty top-screen (main) OAM, not the bottom screen. Use
  `engine:"sub"` for the Engine-B screen.
- **Which engine is the bottom screen?** Decide from `powcnt.read` `lcd_swap`
  (bit 15). This game runs `POWCNT 0x820F` (lcd_swap=true), so per GBATEK Engine A
  drives the TOP screen and **Engine B (`"sub"`) drives the bottom** UI. BizHawk's
  own `engine_a_screen` label reports the OPPOSITE of GBATEK, so trust the bit and
  sanity-check the returned `tile_addr`/`map_addr` against the screen you expect.
- **OAM direct-read fallback:** OAM is at `0x07000000` (main) and `0x07000400`
  (sub), 128 sprites x 8 bytes, attr0/1/2 little-endian. If `oam.parse` output
  ever looks wrong, read the region with `emu_debug_read_memory_range` and parse
  the attributes by hand (this is what unblocked the eyelash-cursor diagnosis).
- **`memory.dump_to_file` echoes the ACTUAL mapped address it wrote**, which can
  differ from the one requested. Trust the echoed `address` field, not your input.

### Button input pattern

To press a button for one frame and release: set input → advance 1
frame → clear input → advance 1+ frames. Wrap any UI action with a
~4-frame advance so the game can respond.

For touch: send `input.touch` with coordinates, advance frames,
send `input.touch_release`, advance more frames.

**NDS bottom screen coordinates**: 0-255 horizontal, 0-191 vertical.

---

## Hard reset

If a scene is stuck or an autonomous loop drifts off-track, reset:
- Equivalent to power cycle: load a known-good save state
- Recommended: keep slot 6 reserved for **Load Menu** state
  (capture this once and reuse)

---

## Boot sequence → Load Menu

After `File → Open ROM`:

1. **NDS boot screen** (the system "Nintendo DS" splash with the
   game cartridge slot prompt). Requires an **initial tap on the
   bottom screen** to proceed.
2. **Title intro** plays (NANA banner + animation). Tap anywhere on
   bottom screen again to skip.
3. **Load Menu** appears with 4 buttons (top to bottom):
   - **New Game** (top)
   - **Continue** ← cursor starts here
   - **Extras** ← contains Album, Sound, Mini Game
   - **Options** ← also reachable here (still in-progress work)

   These are touchable directly. To use cursor: D-pad up/down + A.

**RECOMMENDED**: First time after boot, save state into slot 6
("Load Menu") so future iterations skip BOTH the NDS boot tap AND
the NANA intro.

Approximate button touch coords on Load Menu (bottom screen, y=0
at top of bottom screen):
- New Game button: tap ~(128, 25)
- Continue button: ~(128, 65)
- Extras button: ~(128, 105)
- Options button: ~(128, 145)

(These are estimates — verify by screenshot if a tap doesn't register.)

---

## One-shot navigation via `input.sequence` (preferred)

The fast, reliable way to drive the game is a **single `input.sequence`**
command (one MCP round trip for a whole navigation instead of one per
button). Every code block in this section is the string value of the **`seq`**
param: `raw_command(action="input.sequence", params={seq:"press A; sleep 6; ..."})`.
The key is `seq` (not `sequence`/`steps`) or the call no-ops with `ran:0`. Two rules:

- **Use A-button presses, not touches, for the boot / intro / Load Menu.**
  A `touch` lands at fixed coordinates and can tap the wrong Load-Menu
  button (e.g. `(128, 96)` is right on **Extras**). `press A` advances each
  of those screens cleanly.
- **Startup timings are required, not approximate.** The bridge's socket and
  file timeouts are 30s, enough for a full ~20s startup batch. Elsewhere,
  `sleep 3` between screen transitions is a safe default, but the boot
  sequence below must use these exact waits or inputs land mid-transition
  and are swallowed.

| Transition | wait |
|---|---|
| boot screen → NANA intro (after 1st A) | `sleep 6` |
| intro → Load Menu (after 2nd A) | `sleep 2.5` |
| Continue → in-game load (after the A that activates Continue) | `sleep 8` |
| in-game cursor move (same screen) | `sleep 0.4` |
| any other screen transition | `sleep 3` (safe default) |

### Reload / Continue → "What to do…" (verified)

Two A presses reach the Load Menu (cursor defaults on Continue); a third A
activates Continue:

```
press A; sleep 6; press A; sleep 2.5; press A; sleep 8
```

You are then at the in-game "What to do…" menu (cursor on Sleep). Append the
per-scene cursor moves. Verified boot→Fashion in one command:

```
press A; sleep 6; press A; sleep 2.5; press A; sleep 8; press Right; sleep 0.4; press Down; sleep 0.4; press A; sleep 1
```

### New Game (verified)

Same first two A presses to reach the Load Menu, then **Up + A** (the cursor
starts on Continue, so Up moves it to New Game), then the long load wait:

```
press A; sleep 6; press A; sleep 2.5; press Up; sleep 0.5; press A; sleep 8
```

**Then take a screenshot to verify** — New Game branches one of two ways and
you must not assume which:

- it pops a **confirm / save-overwrite dialog** (when a save exists) → answer
  it (`press A` on the default, or move to the desired option first), then
  screenshot again; or
- it drops **straight into the 9 quiz questions**.

### Notes

- This replaces the per-tap touch sequences below for routine navigation;
  the touch coordinates are still useful for tapping specific on-screen
  targets (map locations, individual menu buttons).
- After any rebuild, the ROM must be loaded (`system.open_rom`) before the
  sequence — `input.sequence` advances frames, which errors on the NULL core
  if no ROM is loaded.

---

## From Load Menu to each target scene

### → Title sub-menu (Album / Sound / Mini-Game / Back)
- Tap **Extras** on Load Menu
- This is **S1** in the current save state inventory
- Has the `[B] Back` button at bottom-left (already fixed)

### → Album screen
- Load Menu → Extras → tap **Album**
- This is **S2** currently
- Album thumbnails grid + `[B] Back` at bottom-left

### → Sound screen
- Load Menu → Extras → tap **Sound**
- This is **S3** in the recent test set (note: my older save-state
  inventory differs)
- Sound list + `[B] Back`

### → Mini-Game selector
- Load Menu → Extras → tap **Mini Game**
- Mini-game selector. Currently `[B] Back` works; **Play** button
  not visible unless mini-games unlocked

### → Options screen
- Load Menu → tap **Options** directly
- Bottom-screen sliders + Cancel/Save buttons (already English)
- **Currently flagged as needing work** by user — needs investigation

### → Character creation flow (New Game path)
**Use only if explicitly testing character creation.** This path is
several minutes long. Better to have a save state of an in-progress
character-creation if needed.

1. Tap **New Game** → first of 9 question screens
2. For each question: tap any answer or press A (cursor moves on default)
3. After 9 questions → **Character Confirm screen** (currently needs A/B
   alignment + background fixes)
4. Press A → **Name Input screen** (currently needs left-of-alphabet
   button background fixes — kanji still showing)
5. **DO NOT press Confirm here** — triggers a long opening cinematic
6. To exit: load Load-Menu save state or hard-reset

### → Main "What to do..." menu (Continue path)
**Use this to reach in-game scenes — skips all intros.**

1. Reach it via the one-shot Continue sequence (see *One-shot navigation
   via `input.sequence`* above): `press A; sleep 6; press A; sleep 2.5;
   press A; sleep 8`.
2. Game resumes at the last in-game save → main room with
   "What to do..." speech bubble.
3. 6 action buttons (cursor starts on Sleep, top-left):
   ```
   Sleep        Go Out
   Cell Phone   Fashion
   Hobby        Job Manager
   ```
4. Empirically-verified touch coordinates (the button hit area
   extends ABOVE the visible label, so target high in each row):

   | Button       | Tap coords  |
   |--------------|-------------|
   | Sleep        | (80, 75)    |
   | Go Out       | (190, 75)   |
   | Cell Phone   | (80, 105)   |
   | Fashion      | (190, 105)  |
   | Hobby        | (80, 155)   |
   | Job Manager  | (190, 155)  |

   Tapping a row at the LABEL's Y position actually hits the row
   BELOW (the label sits low in the pill). Always target ~10-15 px
   above where the text appears.

### → Fashion sub-menu (L/R System/Notebook fixed in v4)
- Continue → tap **Fashion** at `(190, 105)`
- Top screen (Engine A): character preview
- Bottom screen (Engine B sub-OBJ): **L `System`** / **R `Notebook`** pills
  (osyare.R00 chunk 4 tiles 528/576 — fixed in v4) + 4 buttons (Clothes /
  Makeup / Hair / **Finish**, already English). No `[B] Back`; Finish
  (tap `(128, 180)`) is how you exit. See [lr_pills_notes.md](lr_pills_notes.md).

### → Sleep sub-menu
- Continue → tap **Sleep** at `(80, 75)`
- Top: "How long should I sleep…" speech bubble
- Bottom: 1 Hour (cursor default) / 2 Hours / 3 Hours, with `[B] Back`
  in the bottom-left. All English. Verified clean 2026-05-24.

### → Cell Phone sub-menu
- Continue → tap **Cell Phone** at `(80, 105)`
- Top: NANA-logo phone background (decorative graphic, no JP text)
- Bottom: Phone Call (dimmed/locked) / Email (dimmed/locked) / **Finish**
  (active). No `[B] Back` button — Finish at `(128, 165)` exits to
  "What to do…". All English. Verified clean 2026-05-24.

### → Hobby sub-menu
- Continue → tap **Hobby** at `(80, 155)`
- Top: "Hmm, what to do…" speech bubble
- Bottom: single option **Side Job** (cursor default). Other hobby
  options likely unlock with progression. `[B] Back` at bottom-left.
  All English. Verified clean 2026-05-24.

### → Job Manager sub-menu
- Continue → tap **Job Manager** at `(190, 155)`
- Top: "Let's think about work…" speech bubble
- Bottom: Find Work (cursor default) / Change Shift / **Finish**.
  No `[B] Back` button — Finish at `(128, 165)` exits. All English.
  Verified clean 2026-05-24.

### → Map screen (Go Out path)
- Continue → tap **Go Out**
- Map appears bottom-screen
- Top **L `System`** / **R `Notebook`** ← were corrupted, now fixed in v4
- Bottom corners: **Back** (left) / **Move** (right)
- Tap a location to fill top-screen info. **Closest to cursor =
  diner just right of the starting cursor position (Family Diner)**.

#### Location hover-info screen (top-screen card)

Tapping a location BUILDING ICON on the map (not just empty terrain)
moves the cursor there AND fills the top screen with that location's
info card: a thumbnail of the interior + EN name + business hours +
category (e.g. "Open / (Open 24 Hours) / ◎Dining"). This is the
canonical translation-target screen for each of the 34 map locations
listed in `translation_data/map_labels.tsv`.

**Verified path: Title → Family Diner hover info (2026-05-24)**

```
1. system.reset
2. input.touch x=128 y=96      # dismiss NDS boot
3. input.touch x=128 y=96      # skip NANA intro
4. input.touch x=128 y=70      # tap Continue on Load Menu
5. input.touch x=190 y=75      # tap Go Out (right column, row 1)
6. input.touch x=160 y=90      # tap Family Diner building icon
                                # → top screen shows Family Diner info
```

**Other locations**: each map building icon, when tapped, surfaces the
same kind of info card on top. To systematically catalog all 34
hover-info screens, walk the map screenshot and tap each visible
building icon, screenshot top-screen text per location.

**Caveat — empty terrain ≠ location**: tapping grass/water/path moves
the cursor there but the top screen stays blank. Building icons (the
small 8-16 px artwork pieces) are the only tappable info sources.

**Cursor behavior**: the purple flower indicator is the touch cursor.
First tap moves it. To CONFIRM (actually travel), tap the `[A] Move`
button in the bottom-right corner of the bottom screen (NOT what we
want for hover-info — just inspect the top-screen card and move on).

### → System (in-game pause/menu)
- From any in-game scene (e.g. "What to do…"), press the **`L`**
  hardware button — the bottom-screen L badge is the System shortcut.
- Bottom screen now shows 4 buttons (cursor starts on Save):
  ```
  Save        ← y ≈ 100, cursor default
  Options     ← y ≈ 130
  Quit Game   ← y ≈ 160 (confirms with "Return to Title?" JP dialog)
  Back        ← y ≈ 185 (also [B] hardware button)
  ```
- **Touch caveat**: in this menu the touch model "snaps cursor to
  tapped row AND activates in one tap" — but the snap targets the
  nearest button. Inter-row gaps (e.g. y=120-130) sometimes activate
  the row BELOW. Use **D-pad Up/Down + A** for reliability.
- Top screen: character profile + `だめだめ` stats panel (still JP —
  flagged as low-priority deferred item).
- Verified clean 2026-05-24: Save / Options / Quit Game / Back labels
  all English.

### → Options screen (System → Options)
- L (open System) → press Up to move cursor from Save to Options →
  press A (or tap Options at `(128, 130)`).
- Bottom screen: 4 sliders — BGM / SE / VOICE / MESSAGE — each with
  `−` and `+` buttons. `[B] Cancel` bottom-left, `Save` bottom-right.
- All labels English. Verified clean 2026-05-24.
- Top screen: same character profile + stats panel as System menu.

---

## Save state slot inventory

(Current snapshot — slots can be re-used as I work)

| Slot | Scene | Notes |
|---|---|---|
| 1 | Extras sub-menu | After tapping Extras from Load Menu |
| 2 | Album screen | After Extras → Album |
| 3 | Sound screen | After Extras → Sound |
| 4 | **Fashion sub-menu** | Continue → Fashion. JP L/R labels here. |
| 5 | Map screen (Go Out) | Continue → Go Out. L/R labels here. |
| 6 | **Load Menu** | Save here once for fast resets |
| 7 | **"What to do..." main menu** | Save here for fast scene access |
| 8 | **Character Creation** | Hair style (3 options) + Color (5 options) selectors. Top shows live character preview. Bottom: `[B] Back` (left) / `[A] OK` (right). Reach: from Confirm Character screen, tap Rename → on Name Input, tap on-screen Back button at (25, 155). |
| 9 | **Name Input** | Last-name field active, all three fields auto-filled with `ふ` from a tap-test. Reach: type at least one char in Last Name then tap Confirm to advance to Confirm Character. |
| 10 | **Confirm Character** | 4 English buttons: Begin / Start Over / Rename / Return to Title. Reach: from Name Input, tap Confirm with at least one kana in Last Name. |

### Character creation flow ordering

Confirmed 2026-05-24 by autonomous nav:

```
Title → New Game → "Save overwrite?" dialog → Yes
     → 9 quiz questions (Q1..Q9, 9 A presses to clear all)
     → Name Input (3 fields pre-filled from quiz defaults)
     → [tap a kana + tap Confirm]
     → Confirm Character (4 EN buttons)
     → [tap Begin] → game starts
```

Returning to Character Creation (appearance editor) is only reachable
via the **Rename → Back** route: from Confirm Character, tap Rename
(goes to Name Input with existing values preserved), then tap the
on-screen Back button at (25, 155). This pops Name Input off the stack
and reveals Character Creation underneath. Tapping Back on Name Input
from the **fresh new-game flow** (no Confirm Character yet) sends you
all the way back to Title — different back stack.

---

## Recovery and screen verification

Routine boot→scene navigation now uses the single `input.sequence` command in
**One-shot navigation via `input.sequence`** above. The previous eight-call
per-tap boot→Fashion sequence and the `frame.advance` discussion were removed
as redundant. This section keeps the setup pre-requisites, the recovery table,
and the screen-identification landmarks.

**Pre-requisites for input to reach the game:**
- BizHawk has `roms/YNAJA4_00_patched_v4.nds` loaded. Load it with
  `system.open_rom` after any rebuild — `input.sequence` advances frames,
  which errors on the NULL core when no ROM is loaded.
- Physical keyboard mappings on the NDS controller are unbound (Config →
  Controllers → NDS) so terminal typing doesn't leak as button presses.
  Lua-injected input (`joypad.set`) reaches the game regardless of window
  focus, so "Accept Background Input" is not required for it.

### Recovery: resume from anywhere

If a previous session left BizHawk in an unknown state:

| Current screen | Next step |
|---|---|
| NDS boot screen ("Touch the Touch Screen to continue.") | `press A; sleep 6; press A; sleep 2.5` to reach the Load Menu |
| NANA intro (any character animation) | `press A; sleep 2.5` to reach the Load Menu |
| Load Menu (cursor on Continue) | Continue: `press A; sleep 8`. New Game: `press Up; sleep 0.5; press A; sleep 8` then screenshot |
| "What to do..." menu | already in-game — run the per-scene cursor moves |
| Fashion screen | you are there |
| Anywhere else / unknown | `system.reset`, then the full boot→Continue sequence from One-shot navigation above |

### How to confirm you're on the right screen

Before assuming anything, `screenshot.take path=...` then `Read` the
image. The visual landmarks:

| Screen | Distinguishing feature |
|---|---|
| NDS boot | Black + "Touch the Touch Screen to continue." text |
| NANA intro | Pink NANA banner + animated character on top, paper-icon on bottom |
| Load Menu | NANA banner top + 4 stacked buttons (New Game / Continue / Extras / Options) |
| What to do | Character room top + 6 buttons in 2×3 grid (Sleep / Go Out / Cell Phone / Fashion / Hobby / Job Manager) |
| Fashion | Character preview top + L `システム` R `手帳` badges + 4 buttons (Clothes / Makeup / Hair / Finish) |

If a screenshot shows the intro replaying (i.e. you sat too long on
Load Menu), tap once to dismiss and re-screenshot.

**Important**: some save states (e.g. S1 = title sub-menu) can
**auto-transition** to an intro cinematic if left idle for a few
frames. Always screenshot immediately after a load + 4-frame
advance. If the scene has drifted, reload + start over.

---

## Standard verification cycle

For each fix iteration:

1. Identify target scene (e.g. "Fashion sub-menu — top L/R labels")
2. Load corresponding save state, screenshot, confirm the scene
3. Parse OAM (engine main + sub) at the relevant area
4. Identify the sprite that displays the JP text:
   - Real tile = OAM tile × 2 (boundary 1, 1D mapping)
   - Sprite size = `w_tiles × h_tiles × 8` px
5. Dump VRAM at sprite source (`0x06400000` MAIN OBJ, `0x06600000`
   SUB OBJ, `0x06000000`/`0x06200000` BG)
6. Render dump to PNG → confirm visible JP characters
7. Signature-search R00 chunks for those byte sequences using
   `tools/find_chunk_holding_tile.py`
8. Write surgical patch with:
   - Correct sprite layout (8w×4h vs 16w×4h vs 13w×4h …)
   - Tight kanji bbox (empirically measured per-row mode-deviation)
   - Per-row modal background preservation (not shared-bg, not
     palette-≤10 nuke)
9. Rebuild ROM to next version filename:
   `python src/investigation/translate_r00_graphics.py --rom-out roms/YNAJA4_00_patched_v5.nds`
10. Render-verify the patched chunk standalone
11. Update task list / queue

**Don't trust BizHawk save-state VRAM after rebuild** — save states
preserve old VRAM. To actually see the rebuilt content on screen,
the user (or I) must close the ROM and reopen the new one. The
authoritative verification is the standalone chunk render.

---

## Per-scene work notes (current as of 2026-05-24)

### Verified clean in v4
- Title menu (7 menu buttons with stripe pattern + arrows)
- Title sub-menu Back button
- Album screen Back button
- Sound screen Back button
- Map L "System" + R "Notebook" (Q1 fix in v4)
- Map "Family Diner" location name (Q2 fix in v4)
- ~1,400 location/shop/job labels via surgical render_button

### Known remaining work
- ~~**Fashion sub-menu** L/R~~ — DONE in v4 (osyare.R00 chunk 4 tiles
  528/576, sub-OBJ). See [lr_pills_notes.md](lr_pills_notes.md).
- ~~**Map `map.R00` chunk 5 L/R**~~ — DONE in v4 (the same pill shifted 8 px
  up; shared `_render_lr_pill` with offset band + `ty_nudge` 2/1). In-game
  verify pending (BizHawk bridge was down). See [lr_pills_notes.md](lr_pills_notes.md).
- **Options screen**: user flagged for work — investigate
- **Character Confirm screen** (post-9-questions): A/B alignment
  + background fixes
- **Name Input screen**: left-of-alphabet buttons still have kanji bg
- **Final audit pass** after user confirms v4 looks good

### Items intentionally out of scope (per prior decisions)
- Title screen NANA banner (composite 8bpp tiles)
- Date/time header (runtime font system)
- Schedule days-of-week (runtime font)
- Job listing `総労働時間` / `週間総賃金` (encoding-table mismatch)
- Restaurant item names (dynamic menu lookup)

---

## Tips and gotchas I've learned

- **POWCNT lcd_swap (IMPORTANT)** — `POWCNT1` bit 15 = 1 means Engine A
  drives the **TOP** screen (GBATEK), so Engine B (sub) drives the bottom.
  The BizHawk `powcnt.read` helper reports the OPPOSITE (`engine_a_screen:
  "bottom"`) on these scenes — do NOT trust that label, trust the GBATEK bit.
  On Fashion/home/map (`POWCNT1=0x820F`) the bottom screen (pills + buttons)
  is all **Engine B sub-OBJ**; the Engine A BG layers are the top-screen
  artwork. Cross-verify by reconstructing from sub-OAM
  (`tools/render_sub_obj_live.py`).
- **Sprite layouts vary per scene** — the same chunk-source bytes
  can be displayed as 8w×4h OR 16w×4h OR other shapes depending on
  the OAM sprite mapping. A patch that works on one screen may
  misalign on another (e.g. S1 Back button "ck elevated" bug).
- **Per-row modal background** — when removing kanji from a
  gradient-stripe button, sample modal from the EDGE columns
  (leftmost 1/5 + rightmost 1/5) of the canvas, not the center.
  The center has kanji pixels that pollute the modal.
- **Sample columns matter** — for title-style buttons (192×32, arrow
  decorations at edges), sample modal from x=34-46 + x=146-158 to be
  safely inside the alternating-stripe band, past the arrow shadow
  (which has palettes 8/9/10 that break the stripe).
- **Save-state idle drift** — some scenes auto-transition. Always
  screenshot first, then OAM-parse, all within a few frames.
- **ROM file lock** — patcher refuses to write if BizHawk has the
  ROM open. Either close BizHawk first or write to a new filename.
