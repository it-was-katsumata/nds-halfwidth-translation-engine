# st3.R00 chunk 7 — system menu (Save / Options / Quit Game / Back)

How the in-game system menu is rendered and how the patch in
[translate_r00_graphics.py](../src/investigation/translate_r00_graphics.py)
(`patch_st3_sysmenu`) maps to it. This was a major blocker before
2026-05-23; capturing the derivation here so it doesn't have to be
rediscovered.

## The wrong path we burned weeks on

Before py-desmume gave us VRAM access, we assumed the four buttons were
laid out as a flat 32-tile-wide BG grid in chunk 7. That was wrong on
three counts:

1. **Wrong engine.** The system menu lives on the bottom screen, which
   is rendered by the **SUB** engine (POWCNT1 `0x820F` bit 15 = LCD
   swap set — Engine A → bottom; the OBJ data confirms that in this
   scene SUB drives the bottom screen).
2. **Wrong layer.** Buttons are not BG tiles. They are **OBJ sprites**
   in SUB OAM. The BG layers only hold the decorative wallpaper and
   the L/R indicator frame.
3. **Wrong tile arithmetic.** Even when we guessed the right tile
   range, we treated 8×4 sprites as a 32-wide grid with `stride=32`,
   which scrambled rows and missed the first sprite of every button.

The Lua dumps we'd been doing fell back to BG tilemap inspection only
and never showed us the OAM, so we stayed lost. py-desmume reading the
real DS address space (VRAM/OAM/IO at `0x04xxxxxx`/`0x06xxxxxx`/
`0x07xxxxxx`) ended that.

## Ground-truth state (DeSmuME save state via py-desmume)

User captured DeSmuME save slot 1 (`StateSlots/YNAJA4_00.ds1`) with the
system menu visible on the bottom screen. py-desmume loads that state
via `emu.savestate.load_file()`, then `emu.memory.unsigned[addr]` reads
any DS memory region. Dump script: [pydesmume_dump_sysmenu.py](../tools/pydesmume_dump_sysmenu.py).

Key registers at the moment of capture:

```
DISPCNT_A = 0x00111D18  (Main engine)
DISPCNT_B = 0x00111810  (Sub  engine)
POWCNT1   = 0x820F      (LCD swap bit set)
VRAMCNT_A = 0x83  enable=1 mst=3            (texture)
VRAMCNT_B = 0x81  enable=1 mst=1            (main BG)
VRAMCNT_C = 0x84  enable=1 mst=4            (sub BG)
VRAMCNT_D = 0x84  enable=1 mst=4            (sub OBJ at 0x06600000)
VRAMCNT_E = 0x82  enable=1 mst=2            (main OBJ)
VRAMCNT_G = 0x83  enable=1 mst=3            (main OBJ extra)
VRAMCNT_I = 0x80  enable=1 mst=0            (LCDC)
```

SUB engine has BG3 and OBJ on. The character profile on the top screen
uses BG3 + OBJ; the four system menu buttons are entirely OBJ sprites.

## SUB OAM layout (full list captured live)

`tools/parse_main_oam.py sub` parses the dump. Columns are
`# Y X tile WxH pri pal`:

```
  0   8   4    0 4x4 2  2     L button indicator (top-left)
  1   8 187    8 4x4 2  2     R button indicator (top-right)
  2 252   0   16 4x4 2  2     offscreen duplicate of L
  3 252 224   24 4x4 2  2     offscreen duplicate of R
  4  33  32   32 8x4 2  4 \
  5  33  96   48 8x4 2  4  >  Save     (3 sprites side-by-side, 192x32 px)
  6  33 160   64 8x4 2  4 /
  7  77  32   80 8x4 2  3 \
  8  77  96   96 8x4 2  3  >  Options
  9  77 160  112 8x4 2  3 /
 10 121  32  128 8x4 2  3 \
 11 121  96  144 8x4 2  3  >  Quit Game
 12 121 160  160 8x4 2  3 /
 13 159   8  176 8x4 2  5 \
 14 159  72  192 4x4 2  5  >  Back   (8+4+1 wide = 104x32 px)
 15 159 104  200 1x4 2  5 /
```

## OBJ 1D mapping with boundary multiplier 2

DISPCNT_B bits decode as:
- bit 4 (`0x10`) set → **OBJ 1D mapping enabled**
- bits 20-22 = `1` → tile boundary index 1 → multiplier 2

That second part is the booby trap. With 1D mapping and boundary=1, the
OAM `tile` field is **divided** by 2 relative to real VRAM tiles:
**real VRAM tile = OAM tile × 2**. That is why Save's three OAM tile
indices 32 / 48 / 64 turn into chunk-7 real tiles 64 / 96 / 128 (each
8×4 sprite occupies 32 real tiles, so successive sprites jump by 32
real tiles = 16 OAM tile indices).

A common dead-end is to read the OAM tile field as the real tile and
build a layout that "almost works" — three button-shaped blocks that
overlap each other. If your buttons look like they are crammed into
half their width, the boundary multiplier is the cause.

## Resulting chunk-7 tile ranges (404 tiles total)

| Tiles     | Sprite layout            | Palette | Content    |
|-----------|--------------------------|---------|------------|
| 0-15      | one 4×4                  | 2       | L indicator |
| 16-31     | one 4×4                  | 2       | R indicator |
| 32-47     | one 4×4 (offscreen copy) | 2       | duplicate L |
| 48-63     | one 4×4 (offscreen copy) | 2       | duplicate R |
| 64-159    | three 8×4 (32+32+32)     | 4       | **Save**    |
| 160-255   | three 8×4 (32+32+32)     | 3       | **Options** |
| 256-351   | three 8×4 (32+32+32)     | 3       | **Quit Game** |
| 352-383   | one 8×4 (32)             | 5       | Back sprite 1 |
| 384-399   | one 4×4 (16)             | 5       | Back sprite 2 |
| 400-403   | one 1×4 (4)              | 5       | Back sprite 3 |

Each 8×4 sprite stores its tiles **row-major**: row 0 (8 tiles), row 1
(8 tiles), row 2 (8 tiles), row 3 (8 tiles) → 32 tiles. To render text
that crosses sprite boundaries, the renderer concatenates all sprites
in a button into one canvas, then maps each canvas (col, row) back to
a tile index in chunk 7 using:

```python
def tile_index_at(canvas_col, canvas_row, sprite_starts, sprite_widths):
    rem = canvas_col
    for i, sw in enumerate(sprite_widths):
        if rem < sw:
            return sprite_starts[i] + canvas_row * sw + rem
        rem -= sw
```

## Patch algorithm (`_clear_and_render_sysmenu_button`)

1. Read every tile in the button's sprite range into one canvas
   (192×32 px for the wide buttons, 104×32 for Back).
2. For each row, compute the most common gradient-color index
   (palette indices 6-12) — that's the row's "natural" fill.
3. Inside the rectangle `text_x_range × text_y_range` only, replace
   any text-colored pixel (palette 1-5 or 13-15) with the row's
   gradient mode. Pixels outside the rectangle — icons, decorative
   end caps, and the button's horizontal outline strokes — are
   untouched.
4. Render English text centered inside the rectangle. Fill stroke
   becomes palette 14 (white), outline becomes palette 3 (dark).
5. Write the canvas back tile-by-tile.

`text_x_range` and `text_y_range` are the tight bounding rectangle of
the original Japanese text on each button. Clearing + rendering happen
inside that rectangle only, so three things stay intact:

1. icons (left of `tx_start`)
2. decorative end caps (right of `tx_end`)
3. the horizontal white outline strokes that run across the full
   button width near the top and bottom (above `ty_start` and below
   `ty_end`)

| Button    | Canvas | Icon         | font | text_x_range | text_y_range |
|-----------|--------|--------------|------|--------------|--------------|
| Save      | 192×32 | notebook+pen | 14   | (71, 121)    | (8, 24)      |
| Options   | 192×32 | wrench       | 14   | (55, 138)    | (8, 24)      |
| Quit Game | 192×32 | door         | 14   | (38, 165)    | (8, 24)      |
| Back      | 104×32 | B button     | 13   | (38, 76)     | (14, 30)     |

Quit Game's left edge is intentionally inside the door icon's nominal
x-extent so the leftmost stroke of `ゲ` (which overlaps the icon by a
few pixels) gets fully cleared. Back uses a lower y-range because the
original `戻る` sits in the bottom half of the button rather than
center. Auto-detection script:
[tools/detect_jp_bbox.py](../tools/detect_jp_bbox.py); palette-coded
canvas visualisations: [tools/visualize_palette_indices.py](../tools/visualize_palette_indices.py).

## Verification workflow

1. **Standalone preview** — render each button as a PNG from chunk 7
   directly, without the emulator:
   ```
   PYTHONIOENCODING=utf-8 venv/Scripts/python.exe \
       tools/render_st3_chunk7_buttons.py roms/YNAJA4_00_st3only.nds
   ```
   Outputs in `translation_data/sysmenu_dump/chunk7_preview_patched/`.
   This catches tile-layout and palette mistakes immediately, with no
   emulator state involved.

2. **In-game** — load the patched ROM in DeSmuME (NOT via save state —
   see [py_desmume_workflow.md](py_desmume_workflow.md) on why save
   states bake the old VRAM in), play through the intro, open the
   system menu, eyeball the four buttons.

## Pitfalls to remember

- **Save states preserve the OLD VRAM.** Loading a `.ds1` saved on the
  baseline ROM into a patched ROM still renders the baseline tiles
  because the state restores VRAM verbatim. Writing patched tile bytes
  to SUB OBJ VRAM via `emu.memory.write_byte()` after `load_file()`
  also did **not** make the screen update — DeSmuME's renderer reads
  from a different VRAM mirror or caches. The only reliable check is
  a fresh boot of the patched ROM. (User has to do this manually until
  the save autodetect bug in py-desmume is fixed.)
- **Engine assignment can flip mid-game.** POWCNT1 bit 15 is the LCD
  swap; the SUB engine is on the *bottom* screen in this scene but
  could be on the *top* in others. Always read POWCNT1 + DISPCNT +
  OAM live for the scene you're translating; don't carry over the
  assumption.
- **The 32-wide grid assumption.** OBJ tiles are stored per-sprite,
  not as a flat grid. Treating a multi-sprite button as a single
  contiguous 24-wide grid misorders every row beyond the first.
