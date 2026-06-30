# py-desmume workflow

How we use [py-desmume](https://github.com/SkyTemple/py-desmume) (the
SkyTemple-maintained Python bindings to DeSmuME 0.9.13) to introspect
game state and verify patches. This replaced PyNDS, which could only
read main RAM.

## Why not PyNDS

PyNDS wraps NooDS via a custom Cython binding. Its `readRam(addr)`
function is hardcoded to the main-RAM array and clamps the address to
`0x3FFFFF`. That means **anything above `0x023FFFFF` is silently
truncated** — including:

- IO registers (`0x04000000`)
- Palette RAM (`0x05000000`)
- VRAM (`0x06000000`)
- OAM (`0x07000000`)

You cannot inspect the GPU's state at all. We confirmed this against
the NooDS C++ source on GitHub before switching tools.

py-desmume goes through DeSmuME's real MMU. `emu.memory.unsigned[addr]`
and `emu.memory.write_byte(addr, val)` cover the full 32-bit DS
address space and respect VRAM bank mappings, MST/offset bits in
`VRAMCNT_x`, etc.

## Install

```
venv/Scripts/pip.exe install py-desmume
```

Built against Pillow ≥6.1 (already in venv). Ships as a prebuilt wheel
for Windows; no compile step.

## Basic recipes

### Headless boot + read memory

```python
from desmume.emulator import DeSmuME

emu = DeSmuME()
emu.open("roms/YNAJA4_00.nds")
for _ in range(600):
    emu.cycle()                              # advance frames headless

vramcnt = [emu.memory.unsigned[0x04000240 + i] for i in range(9)]
sub_bg_tile = bytes(emu.memory.unsigned[0x06200000 + i] for i in range(32))
emu.destroy()
```

### Screenshot

```python
img = emu.screenshot()    # PIL Image, 256×384 (both screens stacked)
img.save("out.png")
```

### Button + touch input

```python
from desmume.controls import Keys, keymask

emu.input.keypad_add_key(keymask(Keys.KEY_A))
for _ in range(8): emu.cycle()
emu.input.keypad_rm_key(keymask(Keys.KEY_A))

emu.input.touch_set_pos(128, 96)
for _ in range(15): emu.cycle()
emu.input.touch_release()
```

### Save state load

```python
emu.savestate.load_file("roms/YNAJA4_00.ds1")
for _ in range(2): emu.cycle()
```

States are interchangeable with DeSmuME 0.9.13 (`StateSlots/*.ds1`).
The state is a full memory snapshot — it restores RAM/VRAM/OAM/IO from
the moment of capture, regardless of which ROM is currently loaded.

## Live DS-memory dump for a given scene

The pattern used to crack the st3 sysmenu layout
([st3_sysmenu_notes.md](st3_sysmenu_notes.md)) is reusable for any
scene-specific BG/OBJ work:

1. In DeSmuME proper (the desktop app), reach the scene, save to a
   numbered slot. The state file lives at
   `E:/Emulators/desmume-0.9.13-win64/StateSlots/<ROM>.ds1`.
2. Copy that file into `roms/<ROM>.ds1`.
3. Run [tools/pydesmume_dump_sysmenu.py](../tools/pydesmume_dump_sysmenu.py)
   (adapt as needed — it's a template, not specific to the sysmenu).
   It dumps:
   - DISPCNT_A/B, VRAMCNT_A..I, POWCNT1
   - For each enabled BG: CNT register + 24×32 tilemap (raw u16
     entries and 10-bit tile index masks)
   - SUB and MAIN OAM (1 KB each)
   - SUB and MAIN OBJ VRAM (first 128 KB each)
   - SUB and MAIN BG VRAM (128 KB)
   - palette RAM (1 KB BG + 512 B OBJ for each engine)
4. Parse the OAM with [tools/parse_main_oam.py](../tools/parse_main_oam.py)
   `main|sub` to get a printed `# Y X tile WxH pri pal` table.

## Verifying patched tiles

Two ways, in order of confidence:

### 1. Standalone PNG render (fast, no emulator state)

Read the patched chunk straight from the ROM and re-render the
sprites/tiles into a PNG using the OAM-derived layout. Example for
st3 chunk 7:
```
PYTHONIOENCODING=utf-8 venv/Scripts/python.exe \
    tools/render_st3_chunk7_buttons.py roms/YNAJA4_00_st3only.nds
```
Outputs in `translation_data/sysmenu_dump/chunk7_preview_patched/`.
Catches tile-byte / palette / layout errors immediately.

### 2. Fresh boot of patched ROM in DeSmuME (currently manual)

Open `roms/YNAJA4_00_<patch>.nds` in DeSmuME 0.9.13, navigate through
the intro to the scene, screenshot. **Do not use save states for this
check** — they preserve the baseline VRAM contents and would mask the
patch. See "Save-state VRAM gotcha" below.

We would prefer to script this with py-desmume (load ROM, drive input,
screenshot), but it's blocked by the save-autodetection bug (next
section).

## Loading .dsv saves (works around autodetect)

py-desmume's autodetection picks EEPROM 4Kbit (512 B) for this game's
8192-byte saves, leaving the Continue button grayed out. Workaround:

```python
emu = DeSmuME()
emu.set_savetype(2)        # EEPROM 64Kbit, per mc.cpp save_types table
emu.open(os.path.abspath(rom_path))
emu.backup.import_file(os.path.abspath(dsv_path), 0)  # 0 = use file size
```

Three requirements:

1. **Absolute paths.** Relative paths sometimes resolve against the
   working directory in a way the wrapper doesn't expect, and the
   autodetect path can silently fail to find the `.dsv`.
2. **DSV base name must match the ROM base name** and live in the
   same directory. `YNAJA4_00_st3only.nds` ↔ `YNAJA4_00_st3only.dsv`.
3. **No stray `.sav`** next to the ROM. If both `.dsv` and `.sav` are
   present, autodetect can pick the wrong one and overwrite state.

The `import_file` call comes *after* `open()` because the BackupDevice
is initialised during `open()`. The triple `BackupDevice: size = 64 Kbit`
log lines are normal — that's the open→import→commit resize sequence.

Verified end-to-end: with this recipe, touching Continue (around
`(128, 85)` on the bottom screen) loads the saved game straight into
the main room.

The underlying autodetection bug is still present and worth fixing
upstream if a non-Konami game's save type is different, but this
workaround is reliable for YNAJA4 (and any game with 8192-byte EEPROM
64Kbit saves — pass the appropriate save-type index for other games).

## Save-state VRAM gotcha

If you load a save state captured on the **baseline** ROM into a
**patched** ROM, the screen still shows the baseline graphics. The
state restores RAM/VRAM/OAM verbatim, so the old tile data sits in
VRAM. Writing patched bytes to VRAM after the load with
`emu.memory.write_byte(0x06600000 + i, b)` updates the VRAM bytes
(verified by reading them back), but DeSmuME's renderer does not
redraw — `tools/verify_st3_sysmenu_ingame.py` confirmed this. The
GPU is probably reading from a cached copy or a different mirror.

Conclusion: save states are great for *inspecting* a scene but cannot
be used to verify a graphics patch. For that, boot the patched ROM
fresh.
