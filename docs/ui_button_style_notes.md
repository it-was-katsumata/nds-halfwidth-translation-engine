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

Notes:
- The "white" index differs per file palette: **15** in map.R00 / option.R00,
  **14** in st3.R00. Both render as white; the dark outline is **palette 1** in
  every case.
- All four button types now use **font size 14**.
- Verified in-game (map screen, System menu, Options screen).
