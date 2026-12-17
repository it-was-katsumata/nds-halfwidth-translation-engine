# Screen recipes: how to reach screens of interest

Verified routes, newest at the bottom. Each one starts from a fresh boot of the
ROM named in its Setup line. Coordinates are bottom-screen touch positions
(x 0-255, y 0-191).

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

Affinity 1000 makes characters ask their questions. The base save is day 1 of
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
| Jobs | (190, 155) |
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
  Gyudon Machiya, so use the routes below for those two.
- Leaving a location: its last menu item (Leave Store / Go Elsewhere), usually
  near (128, 166); Cookie Music's Go Elsewhere is at (128, 134). B on the map
  goes back to the main room.
- Reference screenshots: `docs/map_views/` (default view plus the four
  corners: tl, tr, bl, br).

Every route below was replayed and checked against the location's card
(2026-12-15, test save). 24 locations are on the map in this save: top-left 6,
top-right 7 (including Family Diner and Gyudon Machiya), bottom-left 8,
bottom-right 3. Junko's Room (Day)/(Night) is one location. About six
placeholder buildings may become locations later. Not on the map yet: Ando
Shipping, Design Office, AKINDO, Coffee Shop, Serizawa-ken, Stylist Office,
LOOK! Editorial, Event Planning Co., Gatten Ginpei.

| Location | Route (from the map, opened from the main room) |
|---|---|
| Family Diner | default view, tap (175, 75) |
| Gyudon Machiya | default view, hold right 400f, tap (192, 62) |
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
tap (192, 62) (Gyudon Machiya) → A. Ren is there at 6 PM ("Ah, hello."); at 7 PM
he says "Ah, good evening." Press A through: Kana's line → "(Chatted for a
while...)" → Ren's question "Kana, what flavor miso soup do you like?" with
3 answers → his reply → goodbye → back at the location. Then an email arrives:
"Oh, an email. Who's it from?", then Hachi's invite. From arriving at
Gyudon Machiya, the email screen is exactly the 10th A press (A, sleep 2.3 s
each). It can't be reopened from the phone (Email there only sends mail).

### Schedule: rent line
Setup: real or test save. Main room → R (Notebook) → A (Schedule) → R (next
month) → move the cursor to month 2, day 30: "Expenses: Month-end bills /
Rent···50000 yen".

### Notebook: Character Info
Main room → R → Down, Down → A → pick a character → A. Memo hints stay empty
until story events add them; not reached yet.
