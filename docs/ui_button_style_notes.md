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
- Verified in-game (map screen, System menu, Options screen, Album Back, Sound Back).
