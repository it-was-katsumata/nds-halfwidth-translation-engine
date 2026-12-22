# Screen recipes: how to reach screens of interest

Verified routes, newest at the bottom. Each one starts from a fresh boot of the
ROM named in its Setup line. Coordinates are bottom-screen touch positions
(x 0-255, y 0-191).

The map, the location list and the routes work for anyone, in any emulator or on
hardware. The parts that name `tools/make_affinity_save.py`, `tmp_lint_review/` or
`C:\BizHawk-mcp` are the author's local test setup, which is not in this repository.

## Common setup

**Never test on the real save.** BizHawk writes SaveRAM back to disk on
`close_rom` and on exit, so test play can overwrite it. Saves from older ROM
builds don't carry over, so make the test save from the current one:

```
cp roms/YNAJA4_00_patched.nds roms/YNAJA4_00_patched_test.nds
python tools/make_affinity_save.py \
    --base "E:/Emulators/BizHawk-2.11.1-win-x64/NDS/SaveRAM/YNAJA4 00 patched.SaveRAM" \
    --affinity 1000 --stage 20 \
    --out  "E:/Emulators/BizHawk-2.11.1-win-x64/NDS/SaveRAM/YNAJA4 00 patched test.SaveRAM"
```

`--stage 20` is what breaks clothes and body parts (on the Japanese ROM too); the friendship scores alone do
not (checked 2026-12-21). For screenshots of Fashion, Makeup or the status screen, raise only the scores, as
`tmp_lint_review/session_tools/make_final_check.py` does for `final_check/saves/friendship_high.sav`. Affinity 1000 makes characters ask their questions. The base save is day 1 of
month 1, 6 PM, player name "Kana", 99000 yen. Re-copy the ROM after every
rebuild, and boot fresh: save states hold the old English text bank in RAM.

**Driving the emulator without the MCP server:**
`venv/Scripts/python.exe tmp_lint_review/bh.py <tool> '<json args>'`
(for example `emu_ds_input_sequence`, `emu_ds_touch`, `emu_ds_screenshot`).
Launch EmuHawk with
`EmuHawk.exe --lua=C:\BizHawk-mcp\src\bizhawk_debug_api.lua <rom>`.

**Boot to the main room** ("What to do...", 6 action buttons):
`raw input.sequence {"seq":"press A; sleep 6; press A; sleep 2.5; press A; sleep 8"}`

## Main room buttons

| Button | Touch |
|---|---|
| Sleep | (80, 75) |
| Go Out (map) | (190, 75) |
| Cell Phone | (80, 105) |
| Fashion | (190, 105) |
| Hobby | (80, 155) |
| Job Manager | (190, 155) |
| Notebook | press R |

## Map

How it works:
- Go Out puts the map on the bottom screen. **Characters are not shown on the
  map**: visit a location to find out who is there. Moving costs no time.
- Opening the map from the main room always shows the same **default view**,
  with the cursor at the same spot. Close and reopen it to reset.
- Tapping moves the cursor to the tapped point and selects any building there;
  the top-screen card shows its name. Press A (Move) to go there.
- The pink arrows at the edges scroll the map while held: left (8,96),
  right (248,96), up (128,10), down (128,183). One push of about 80 frames
  reaches the edge, so the whole map is four views, one per corner. To push to
  a corner, hold its horizontal arrow for 400 frames, then its vertical arrow
  for 400 frames.
- In the top-right view, the Back and Move buttons cover Family Diner and
  Gyudon Machinoya, so use the routes below for those two.
- Leaving a location: its last menu item (Leave Store / Go Elsewhere), usually
  near (128, 166); Cookie Music's Go Elsewhere is at (128, 134). B on the map
  goes back to the main room.
- Reference screenshots (`docs/map_views/`):

| Default view | Top-left | Top-right |
|---|---|---|
| ![Default view of the map](map_views/default.png) | ![Top-left corner of the map](map_views/tl.png) | ![Top-right corner of the map](map_views/tr.png) |

| Bottom-left | Bottom-right |
|---|---|
| ![Bottom-left corner of the map](map_views/bl.png) | ![Bottom-right corner of the map](map_views/br.png) |

Every route below was replayed and checked against the location's card
(2026-12-15, test save). 24 locations are on the map in this save: top-left 6,
top-right 7 (including Family Diner and Gyudon Machinoya), bottom-left 8,
bottom-right 3. Junko's Room (Day)/(Night) is one location. About six
placeholder buildings may become locations later. Not on the map yet: Ando
Shipping, Design Office, AKINDO, Coffee Shop, Serizawa-ken, Stylist Office,
LOOK! Editorial, Event Planning Co., Gatten Ginpei.

| Location | Route (from the map, opened from the main room) |
|---|---|
| Family Diner | default view, tap (175, 75) |
| Gyudon Machinoya | default view, hold right 400f, tap (192, 62) |
| Dept. Store | top-left, tap (52, 36) |
| Terminal Records | top-left, tap (196, 36) |
| studio NOIZE | top-left, tap (52, 60) |
| Discount Shop | top-left, tap (124, 60) |
| Convenience Store | top-left, tap (124, 132) |
| Park | top-left, tap (220, 132) |
| Yazawa Music Shop | top-right, tap (76, 36) |
| Right-On Unique | top-right, tap (172, 36) |
| PARADISE | top-right, tap (172, 84) |
| Formalwear | top-right, tap (76, 108) |
| Happy Berry | top-right, tap (228, 90) |
| Ando Real Estate | bottom-left, tap (28, 36) |
| Beauty Salon | bottom-left, tap (172, 36) |
| Yazawa Art Academy | bottom-left, tap (124, 60) |
| Drugstore | bottom-left, tap (52, 84) |
| Karaoke Box | bottom-left, tap (196, 108) |
| Cinema Seventh | bottom-left, tap (220, 108) |
| the club NOIZE | bottom-left, tap (28, 132) |
| Photo Studio Kurata | bottom-left, tap (148, 132) |
| Gallery | bottom-right, tap (220, 36) |
| COOKIE MUSIC | bottom-right, tap (28, 60); or default view, tap (145, 158) |
| Junko's Room | bottom-right, tap (172, 156) |
| AKINDO (flea market) | top-left, tap (190, 148), just above the Move button. **Event: open Sat & Sun 09:00-15:00 only**; on other days or hours it is not there. Found by the user 2026-12-16 (test save, month 1 Sat 2nd, 11:00 AM). Save states (`tmp_lint_review/*.State`) are only safe with the build they were made on: loading one after a rebuild crashed the game in Try Open Shop. To get there on a fresh boot: Sleep (tap (66, 61); 4 Hours = Down x3, A) four times from Fri 6 PM to Sat 10 AM, dismissing "Time to get up" with A before each Sleep tap. Inside: open the shop / buy screen shows 所持金 and 99000 円, the item title card and the price in the bubble. |

### What each location contains

Surveyed 2026-12-17 on the test save: each location entered once, any
conversation played through, its menu recorded. Fri 1st 6 PM unless noted.
"Standard" = Kill Time, Cell Phone, Makeup, Leave Store. No Japanese text was
left on any of these screens apart from signs in the background art.

| Location | Menu | Notes |
|---|---|---|
| Family Diner | Place Order + standard | Gyoza 300, Ramen 500, Chashu Ramen 1000, Fried Rice 1000, Pasta Set 1000, Grilled Meat Set 1000, Pickled Garlic 1500, Hamburg Steak Set 1500, Steak Set 2000 |
| Gyudon Machinoya | Place Order + standard | Ren is there at 6 PM; the talk takes an hour |
| Dept. Store | Go Shopping + standard | Naoki at 6 PM; takes an hour |
| Terminal Records | Go Shopping + standard | Nobu at 6 PM; takes an hour |
| studio NOIZE | Practice + standard | Usage fee 3000; Nana at 6 PM; takes an hour |
| Discount Shop | Go Shopping + standard | |
| Convenience Store | Go Shopping + standard | Lip Palette A 3000, Blush Palette A 3000, Eye Shadow A 3000, Job Listings #1 1000, Monthly Manga 500, Stylist Course Kit 5000 (unlocks Fashion Study under Hobby) |
| Park | Take a Walk, Cell Phone, Makeup, Go Elsewhere | |
| Yazawa Music Shop | Go Shopping + standard | |
| Right-On Unique | Go Shopping + standard | |
| PARADISE | Go Shopping + standard | |
| Formalwear | Go Shopping + standard | |
| Happy Berry | Go Shopping + standard | |
| Ando Real Estate | Find Property, Leave Store | Open 09:00-18:00; seen Sat 2 PM |
| Beauty Salon | Get Haircut + standard | |
| Yazawa Art Academy | Take Lesson, Go Elsewhere | Open 09:00-17:00, closed Sat/Sun; tuition 3000; seen Mon 2 PM |
| Drugstore | Go Shopping + standard | |
| Karaoke Box | Do Karaoke + standard | Usage fee 1000 |
| Cinema Seventh | Watch Movie + standard | Admission 1700 |
| the club NOIZE | Watch Live + standard | Admission 3000 |
| Photo Studio Kurata | Take Photo + standard | Open 09:00-17:00; photo fee 2000; seen Sat 2 PM |
| Gallery | Appreciate, Leave Store | Open 12:00-17:00; admission 1000; seen Sat 2 PM |
| COOKIE MUSIC | Take Lesson, Go Elsewhere | Tuition 3000 |
| Junko's Room | Place Order, Talk, Sevens + standard | |

Shelves were only listed for the Family Diner and the Convenience Store.
An email arrives on the first stop after a night's sleep.

**Advancing the clock:** Sleep (80, 75) offers 1-12 hours; Up from "1 Hour"
wraps to "12 Hours". Presses made before the list is ready are lost, so check
that the labels scrolled before pressing A. The clock can be read at
`0x021BCFB2`: month - 1, day - 1, hour (one byte each).

Scripts: `tmp_lint_review/map_scan.py` (finds locations),
`tmp_lint_review/map_verify.py` (replays and checks every route).

## Screens

### Family Diner order prompt (shop "Cash / < item...price >" lines)
Setup: test save. Boot → Go Out → tap (175, 75) → A (Move) → A (Place Order).
The top screen shows `Cash: 99000 yen / < Gyoza.....300 yen >`. Press Down to
change items. Ordering (A) plays the clerk dialogue, ending in "Paid 500 yen."

### Cookie Music tuition prompt (`[ Tuition...3000 yen ]`)
Setup: test save. Boot → Go Out → tap (145, 158) → A. The lesson itself is
locked on this save ("only authorized personnel").

### Ren conversation (question + Hachi's email)
Setup: test save (affinity 1000). Boot → Go Out → hold right arrow 400f →
tap (192, 62) (Gyudon Machinoya) → A. Ren is there at 6 PM ("Ah, hello."); at 7 PM
he says "Ah, good evening." Press A through: Kana's line → "(Chatted for a
while...)" → Ren's question "Kana, what flavor miso soup do you like?" with
3 answers → his reply → goodbye → back at the location. Then an email arrives:
"Oh, an email. Who's it from?", then Hachi's invite. From arriving at
Gyudon Machinoya, the email screen is exactly the 10th A press (A, sleep 2.3 s
each). It can't be reopened from the phone (Email there only sends mail).

### Finding a job and the interview appointment
Setup: test save. Job Manager > Find Work is empty until you own a job magazine.
1. Go Out → Convenience Store (top-left, tap (124, 132)) → A → Go Shopping (A) →
   A past "Welcome." → Down x3 to **Job Listings #1** (1000 yen) → A (Buy) → B.
2. A past the clerk's lines → Leave Store → B on the map → main room.
3. Job Manager (190, 155) → Find Work (A): the job list. The card on the top screen is
   still Japanese. A (Apply) → "First, let's get in touch!" → "Hello?" → the
   **appointment line**: "Please come on day 3 at 17:00."
4. Notebook (R) → Schedule (A) → day 3: "17:00 ~ / Operations staff interview at
   the club NOIZE".
5. Be at the club before the hour: Sleep 12, 12, 12 and 8 hours from Fri 8 PM to
   Sun 4 PM (A also closes the status screen after each sleep), Go Out → the club
   NOIZE. Refuse Reira's phone call. Kill Time → 1 Hour. At 17:00: "Ah! It's time
   for my Live House Management interview." → Kasai → the work trial (mini game).

### Work shift screen
Setup: test save with a job. Main room → R (Notebook) → Down → A (Job Manager) → Down → A
(Change Shift): the job overview. A → phone call ("Shift change? What do you want?") → A: the
hours grid. Touch a blue slot to add an hour (slot x = 37 + 7-9 px per hour, rows 24 px apart
from y = 30); OK is at (243, 163). Too few hours or days brings up the warnings. Check that the
highlight has moved before each A: a press while a page opens is lost.

### Schedule: rent line
Setup: real or test save. Main room → R (Notebook) → A (Schedule) → R (next
month) → move the cursor to month 2, day 30: "Expenses: Month-end bills /
Rent···50000 yen".

### Notebook: Character Info
Main room → R → Down, Down → A → pick a character → A. Memo hints stay empty
until you get them by talking to the bartender at the bar (from the user, 2026-12-18).

## Opening scenes directly (for testing)

These need an emulator that can write RAM or a test copy of the ROM. Addresses are the game's
own, so they work on the Japanese ROM too. "Mini Game screen" is the hidden one: Extras > Album
opens it with `0x0202F15C = E3A000A0`, and the byte `FF` at `0x0202EB20`, `0x0202EE38` and
`0x0202F114` unlocks Extras. Use a copy of the save.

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
- **Rental**: Ando Real Estate, 09:00-18:00 (route above; hold the map edges ~900 frames).

- **Work trials**: in a script they are
  `11 61 00 00 00 02 <game, 4 bytes> <0, 4 bytes> 00 00 00 F1`, then `15 7B`; game 1-20, F0 for a normal shift.
  From the Mini Game screen game 12 is Proofreading: `0x02032A88 = E1A00000` for the magazine passages,
  `E2855004` for the fashion ones.
- Opening a scene from the main room leaves the room's menu behind it; the Japanese game does the same.
