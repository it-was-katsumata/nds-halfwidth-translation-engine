# Shared UI button text style (Back / Move / Cancel / Save)

The system-menu **Back** button (st3.R00 chunk 7) is the reference style for the
small `[B]/[A]`-icon pill buttons: **white text fill + a dark blue outline**, font
size **14**, rendered by `_render_text_on_sysmenu_button` (white = palette 14,
outline = palette 1, `stroke_width=1`).

These buttons were brought in line with it so they all read the same on screen:

| Screen   | Button(s)      | Function / file                      | Change made |
|----------|----------------|--------------------------------------|-------------|
| Map      | Back, Move     | `patch_map_ui_buttons` (map.R00 ch5) | `outline` flag flipped to `True` in `MAP_UI_BUTTONS`, so the label now draws white fill (palette 15) + outline (palette 1) instead of flat white. |
| System   | Back           | `patch_st3_sysmenu` (st3.R00 ch7)    | font size 13 -> 14 in `ST3_SYSMENU_BUTTONS` (text_x_range left at `(38, 76)`). |
| Options  | Cancel, Save   | `patch_option_buttons` (option.R00 ch1) | label render switched from a flat single colour (`OPTION_BUTTON_TEXT_IDX = 1`) to white fill (palette 15) + outline (palette 1), font 14. |
| In-game  | Back (shared)  | `patch_shared_back_button` (loc_com.R00[1] + 6 dup chunks) | the shared `[B] 戻る` Back drawn in Sleep / Hobby / Job / Note / Shop / Item-list etc. now uses the same params as the System Back: **font 13 -> 14** and y-range `(14, 30) -> (11, 29)` (centre y 22 -> 20), so its label matches in size and height. Verified in-game on the Sleep screen. |
| Calendar | Back, OK       | `patch_schedule` (schedule.R00 ch4) via `_render_calendar_button` | the Schedule calendar `[B] 戻る` / `決定 [A]` pills now draw white fill (palette 15) + outline (palette 1), font 14, on the preserved blue stripe pill, replacing the old flat hollow text. **Layout pitfall:** these are NOT the 8x2 tiles 224/280 the old code assumed — a live sub-OAM trace (y=159 row, sub-OBJ pal 5) showed each is a 3-sprite **8+4+1 x 4h (104x32)** button at chunk-4 tiles **216/248/264 (Back)** and **268/300/316 (OK)**, same shape as the sysmenu Back. The `[B]` icon is on the LEFT (x4-22), `[A]` on the RIGHT (x78-100); labels centre on the pill text-region midpoint (cx 58 / 43) and on cy=20 (the stripe band sits low in the 32px sprite). |
| Job / Shop | Apply, Buy   | `patch_scene_a_buttons` (job.R00[2] / shop.R00[4]) via `_render_calendar_button` | the Change-Shift **Apply** (連絡する) and shop **Buy** (購入) A-buttons now use the calendar renderer instead of the old flat hollow text: white fill (15) + outline (1), font 14, on the preserved striped pill, `[A]` icon on the RIGHT. Same 8+4+1 x 4h layout at tiles **148/180/196**, confirmed from a live OAM trace. Labels centre at cx=42, cy=20 (cy lowered so the "Apply" descenders clear and the baseline matches the Back button beside it). The Apply screen only renders when an active job exists. |
| Extras / Album / Sound | Back | `patch_title_back_button` (title.R00[2]) / `patch_album` (album.R00[0]) / `patch_sound_back_button` (sound.R00[4]) | the **front-end** `[B] 戻る` Back on the Title sub-menu (Extras), Album, and Sound screens now go through the same `_clear_and_render_sysmenu_button` (font 14, white fill 14 + thin outline 3) as the in-game shared Back, replacing the old `_patch_back_sprite_at` / `_patch_back_sprite_16w_at` (font 12, `stroke_width=2`) whose small label + 2-px stroke overshoot left a dark halo/artifact above "Back". **Album** (tile 314) and **Sound** (tile 0) are the 8+4+1 x 4h (104×32) layout → bbox x(38,76) y(11,29), centre y19.5, byte-identical to the in-game shared Back (verified in-game). **Extras** (title.R00[2] tile 704) is a DIFFERENT **16w (two 8×4 sprites, 128×32)** layout where the text band sits higher: the original 戻る is at x47-72 y5-18, so bbox x(40,78) y(5,20) centres "Back" at y11.5 where the kanji sat (1-px-down tune from y(4,19), confirmed against the original position). |
| Char Creation | OK | `patch_shared_ok_button` (st1.R00[1] + job.R00[2]) via `_render_calendar_button` | the shared `決定 [A]` OK button now uses the calendar renderer (explicit pure-stripe `sample_xs`) instead of `_clear_and_render_sysmenu_button`. **Pitfall fixed:** the `[A]` icon is on the RIGHT (x82-102) so the sysmenu band-sampler sampled x80-92 to the right of the text, pulled the icon's border colour into the per-row modal, destroyed the stripes and clipped the blue accent. The calendar renderer samples pure pill columns (`[8,12,16,68,72]`), clears x18-70 over 決定, centres "OK" at cx=42 cy=20 (equal ~29px margins in the left pill, same balance value as Apply/Buy), fill=14/outline=3 to match the Back on the same screen. |
| Char Confirm | Begin / Start Over / Rename / Return to Title | `patch_char_confirm_buttons` (st3.R00 ch4, tiles 64/160/256/352) | these are **orange rounded pills with a WHITE text band** (not striped sysmenu pills). The text centring was already good; the **background** was the problem — a pink **scalloped** decorative wave framed the JP text top and bottom of the white band, and the old sysmenu per-row modal (clear y10-22) both left a narrow strip and, because the kanji+scallop span nearly the full width, sampled kanji colour instead of white, so scallop + kanji ghosts survived. Fix: a local `confirm_render` **flat-fills the whole white band y6-24 with white (15)**, scanning each row inward from the orange frame edge (`CONFIRM_FRAME={6,8,9,12}`) so the orange border and the lavender end-cap decorations are preserved, then renders EN in white(14)+pink-outline(3). |
| Item List | Back (Belongings / Collection List) | `patch_item_list` (item_list.R00[3]) | the `[B] Back` button is rendered by the shared Back patch (`SHARED_BACK_CHUNKS`, tiles 128/160/176, the live sub-OAM y=159 button). `patch_item_list` previously ALSO drew an embedded 8x2 "Back" at tile 126, but tile 126 has no JP in the original (it is button/icon body art), so that render painted a **spurious second "Back" that bled into the rows above the [B] icon** (a stray-label artifact on both the Belongings and Collection List screens). Fix: `patch_item_list` is now a no-op — the shared Back supplies the only label and tiles 124-140 keep the clean original art. Verified in-game on the Collection List screen (navigated Continue → Notebook (R) → Item List → Collection List). |
| Change Shift | Back / Quit / OK (oval buttons) | `patch_schedule_tall_buttons` (job.R00[2], tiles 252/284/316) | the 3 tall **oval** buttons on the schedule grid (4w×8h = 32×64 each, main-OBJ pal 5, a blue ramp). **Tile pitfall:** a live main-OAM trace (x=228, y=11/71/131, boundary 1) showed the DISPLAYED ovals are at chunk tiles **252/284/316**, NOT the 260/292/324 an old signature search assumed — patching the wrong tiles left the visible kanji and bled EN in (the "butchered" look). Fix keeps the light-lavender outer RING (idx 12), then per row fills strictly between the OUTERMOST ring pixels with **navy idx 1** (the oval's own dark centre) to erase the vertical kanji AND the interior idx-12 highlight dots, then renders plain white(15) EN centred, no outline. **Font pitfall:** Arial REGULAR at 9px dropped thin strokes — lowercase "i" of "Quit" rendered as **0 px (invisible)**, "u"/"k" too faint, so words looked half-missing. Switched these labels to **Arial BOLD** (`SCHED_OVAL_FONT_PATH`, font 9): every glyph survives, Quit's white px went 27→52. Dark interior + bold white = legible at this tiny size. Verified in-game on the schedule grid (Continue → Job Manager → Change Shift → Apply → paper icon). |
| Sevens (card game) | Pass / OK (bottom action buttons) | `patch_mg0_sevens_buttons` (mg0.R00[3], tile bases 328/360/392/424) | the two bottom action buttons on the Sevens minigame. These are **sub-OBJ sprites** (not BG, despite the busy card-table background) sourced from **mg0.R00 chunk 3** (688 tiles) — found by dumping live sub-OBJ VRAM (`debug/sevens_*` dumps) and signature-matching back to the chunk. Each button is an 8x4 (64x32) sprite at a contiguous 32-tile base: Pass=328 (with the ス tail spilling onto 360), OK=392+424. The `[B]`/`[A]` icon boxes and the 3 `PPP` pellets are SEPARATE sprites — preserved by not touching them. **PALETTE PITFALL (cost a whole wrong pass):** these use the **sub-OBJ standard palette at `0x05000600`, row 4 — a GREEN ramp**, NOT the blue palette an earlier dump read from the wrong address. idx10/13 = the horizontal STRIPE field (alternating per row), idx4 = the bright-green frame band + vertical divider line, idx15 = white frame edge, idx1 = dark green (reads as "black"). The obfuscation per row replaces the kanji ink with THAT row's stripe colour (`MG0_STRIPE={10,13}`), preserving the stripes, the idx-4 vertical divider, the frame, and the icons (`MG0_PRESERVE={0,4,15}`), then renders the EN label in idx1 (black) centred on a tuned cx, raised ~4px. **Off-by-one pitfall:** `range(tx0,tx1)` must reach the sprite's last column — a clear stopping at x63 left the ス rightmost column as a smudge, and the ス tail tip at x0 of the next sprite (360) showed as a "dot" after Pass. Verified in-game on the Sevens screen (reached via the map → minigame). |

Notes:
- The "white" index differs per file palette: **15** in map.R00 / option.R00,
  **14** in st3.R00 and in the album/sound/title front-end Back buttons (the
  `_clear_and_render_sysmenu_button` default fill=14, outline=3). Both 14 and 15
  render as white in their respective palettes.
- All these button types now use **font size 14**.
- **Per-button vertical band is NOT universal.** The 8+4+1 / 104px Back sits with
  its text centred at y≈19.5 (bbox y11-29); the 16w / 128px Extras Back sits
  higher at y≈11.5 (bbox y5-20). Always measure where the original kanji sits in
  the *actual* OAM sprite shape before picking a y-range — the same chunk bytes
  read as a different shape land the text at a different height.
- **One baseline for every word (user, 2026-12-20).** Never centre a label by its own ink box: the
  tail of a y / p / g pushed the word up 1-2 px, and a "t" (1 px taller than a capital in Arial) pushed
  it down 1, so buttons side by side sat at 19, 20 and 21. `_level()` in `translate_r00_graphics.py`
  centres by the height of a capital letter instead; every 96-tile pill now has its baseline at 20,
  the dots of "........." included (user: they must not float in the middle).
- Verified in-game (map screen, System menu, Options screen, Album Back, Sound Back).
- **Part 3 review fixes (2026-12-20): rebuild a background from its siblings, never wipe by colour
  alone.** Most damage the reviewers found came from wipes that treat every pixel of a colour as
  lettering, or from filling a hole with its nearest pixel. What worked instead:
  - **Vote across sibling art.** Buttons and cards of one kind share their art bit for bit, and each
    letters a different spot: the per-pixel majority (leaving out pixels at or next to lettering) is
    the clean background. Used for the bonus cards (`bonus_cards.py`), the arrival banners
    (`_mg_rslt_banner_background`), Save / Options / Quit Game (`_consensus_clean_st3_sysmenu`), the
    character-confirm band and the name-entry rows (`patch_st2`).
  - **What no sibling shows, fill smoothly on the art's own ramp** (harmonic fill, then a 2x2 ordered
    dither): nearest-pixel fill pulls rim colours in as streaks.
  - **Stop the wipe at the frame.** Fill a row only between its first and last body pixel (st2,
    character confirm), or stop the box before the decoration (System x 141; the oval past it is
    copied from the siblings). The old boxes ran into rims and ovals and flattened them.
  - **Shading is part of the button.** The shift-screen ovals get their ring-to-centre steps back
    (b-8-6 after a 2-px ring, 9-7-6 after a 3-px ring, centre 5), not a flat fill.
  - **Never pick colour 0** when matching a colour in a picture: it is transparent on these screens
    (`print_labels.py`, `word_cards.py`).
  - **Find a sprite layout in its frame list.** The ending choice's 決定 button was found from the
    chunk table's only reference (literal pool at 0x0205C4C0); its frame list sits just before the
    table, at 0x020EBB50.
- **Stars and other symbols the label fonts lack** (2026-12-21): draw them with Segoe UI Symbol
  (`seguisym.ttf`, hashed in `fonts.py`) in the same three layers as the word (edge, outline, fill), and
  count them in the fit. Cutting the star out of the Japanese art failed: the recovered pill does not match
  the button pixel for pixel, and the star's outline runs into the next character.
- **Small ovals:** pick the widest font whose letters *and* outline keep one pixel clear of the ring; Arial
  Bold 9 "Back" and "Quit" touched it.
- **Ending cards, `mg4` and arrival banners** (2026-12-21, approved by the user):
  - Keep the original frame. Do not paint a cleaned copy over it: the redrawn `mg4` pills lost their inner
    outline and had specks along the edge.
  - A patterned ground can be rebuilt by voting at the same phase of the pattern: the cards' dots repeat
    every 8 px, the `mg4` ground is a checkerboard of 13 and 15.
  - White letters on a pattern need the outline colour the Japanese letters had (ending cards 2 or 3,
    arrival banners 1 outside and 3 inside).
  - One letter size for a whole set. A single word that is too wide is squeezed, not shrunk ("Pompadour").
- **Album picture 14:** the user prefers the blended right edge to a plain dark strip. Leave it.
- **Rows add up:** a heading and a text wrapped apart need one shared limit (job help lost its last line).
