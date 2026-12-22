# YNAJ main-RAM layout (derived from save-state RAM diffs + live debugging)

All addresses are in the **ARM9 main-RAM** window `**0x02000000..0x023FFFFF`** (4 MiB).
A **linear 4MB dump** (No$GBA / melonDS export) uses **file offset 0 = `0x02000000`**.
Derived from three independent diffs plus live no$gba breakpoint captures.

**Cross-checks:** `python src/investigation/inspect_tile_table_ptr.py` (pointer at `0x0202A150` + u16 table at `ptr+0x3C`); [`encoding_second_byte_model.md`](encoding_second_byte_model.md) (script two-byte model + Ghidra xrefs).

## Confirmed regions


| Addr                      | Size        | Role                                                    | Evidence                                                                                                                                    |
| ------------------------- | ----------- | ------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `0x0205F000..0x02062000`  | ~12 KB      | Font glyph descriptor tables (big + small font)         | Loaded at boot, stable across scenes; TMGS↔internal table at ROM `0x000630C8` (MRAM `0x0205F0C8`). Export: `python src/investigation/encoding_rom_map.py` |
| `0x0206A276`              | 30,720 B    | **1BPP staff/dialog font sheet** (2560 glyphs × 12 B)   | 32×80 grid, pages `0x90`..`0xA3`, cells `0x10`..`0x8F` per glyph; `python src/investigation/extract_1bpp_font_sheet.py`                                   |
| `0x02074000..0x020A0000`  | (span)      | **Script / dialog text** region (engine buffers)        | Scanned for `script_digraph_freq` in `build_encoding_full_coverage.py` across `sample_*_main_4mb.bin` + `paired_dumps/main_ram_4mb.bin`     |
| `0x020EC200..0x020ECAC0`  | ~2.2 KB     | **Scene task/object graph** (24 B records, self-linked) | Pointer-heavy; record count at `0x020EC230` differs per scene                                                                               |
| `0x021BA000..0x021BA7FF`  | 2 KB        | **BG tilemap** — "which tile goes where" grid           | u16 LE entries, written by `Write_F0xx_Tilemap` at `0x0202A5E4` (older notes cited `0x0202A6E8` before rename)                              |
| `0x021BA4F2 / 0x021DC506` | up to 310 B | BG tilemap — "dialog reveal" region                     | `0xF020, 0xF021, ...` grow with typewriter progress; two mirrors 0x22000 apart                                                              |
| `0x021D1242..0x021D13C0`  | 380 B       | BG tilemap — "full dialog box glyphs"                   | Palette=0xF, tile indices 0x01..0xAE per glyph                                                                                              |


## Script → F0xx tile index (runtime)

`Translate_Script_To_TileIndices` (`0x02029CB4`, Ghidra) does **not** add a constant to the script byte; it loads u16s from a **struct** in main RAM. Decompilation pattern: `*(short *)(ptr + script_byte * 2 + 0x3C)` (adjust if your types differ).


| Addr              | Size     | Role                                                                                        | Evidence                                                                                                                                            |
| ----------------- | -------- | ------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| `0x0202A150`      | 4 B      | **Storage slot** for u32 `g_TileIndex_LookupTable_Ptr` (struct base, not the raw u16 array) | Read from 4MB dump at file offset `0x2A150`                                                                                                         |
| e.g. `0x021BC0B4` | (varies) | **Example** runtime struct base in `paired_dumps/main_ram_4mb.bin`                          | `+0x0`..`+0x3B`: header/other fields (incl. ASCII “DS YNAJ game …” in one capture); `**+0x3C`**: first u16 **F0xx-style** tile words for the lookup |


## Font Rendering Pipeline Memory Map

These regions form the decompression + rendering pipeline. Listed in
data-flow order:


| Addr                     | Size     | Role                                                             | Evidence                                                    |
| ------------------------ | -------- | ---------------------------------------------------------------- | ----------------------------------------------------------- |
| `0x021C6F40`             | ~10 KB   | **LZSS compressed source** — 3-byte BE24 header + LZSS bitstream | Cart-read destination; R5=`0x021C6F44` at decoder entry     |
| `0x021C96C0..0x021D0010` | 26,960 B | **LZSS decoded output** — raw 4bpp tiles (210 glyphs of 16x16)   | R4=`0x021C96C0` (output base), R1=`0x021D0010` (output end) |
| `0x021C7BA0`             | ~2,832 B | **Staging buffer** — palette-shifted tiles ready for DMA         | DMA3 source; palette-shift adds `0x20` to each halfword     |
| `0x0601C020`             | variable | **VRAM tile cache** — DMA destination                            | DMA3 DAD register value                                     |


### R00 File Table (confirmed)

The struct at `0x02072FF8` contains the `BMP/CHARA.R00` chunk directory:

- `+0x00`: total file size / flags
- `+0x08`: filename string `"BMP/CHARA.R00"`
- `+0x1C`: **65** entries of `(u32 compressed_size, u32 file_offset)` pairs (see `src/investigation/decode_chara_font_chunks.py` / `translation_data/chara_lzss_chunks/`)

The ROM loader at `0x0201BF24` cart-reads directly from `chara.R00` at the
chunk's offset into `0x021C6F40`. The ROM data IS the LZSS bitstream -- no
R00/RLE intermediate decompression stage exists. 

## Font resource headers


| Addr         | Role                                           | Evidence                            |
| ------------ | ---------------------------------------------- | ----------------------------------- |
| `0x021C6F20` | Secondary RF+DU header                         | Contains font resource metadata     |
| `0x021C7620` | Top-level font-resource header (RF + DU magic) | Located within the cart-read region |
| `0x021C72D0` | DU sub-chunk header (points to `0x021C7070`)   | Font metric data                    |


## Other data regions


| Addr                     | Size     | Role                                                | Evidence                                                            |
| ------------------------ | -------- | --------------------------------------------------- | ------------------------------------------------------------------- |
| `0x021D4E00..0x021DBFFF` | ~60 KB   | **Glyph scratch / pre-DMA buffer** (8bpp grayscale) | Mid-gray pixel values `0x6C..0x72`, anti-aliased edges `0xF0..0xFA` |
| `0x021C9B00..0x021CA1E0` | ~1.7 KB  | Secondary scratch region (long dialogs)             | Identical structure to above                                        |
| `0x021DE000..0x021DEAC0` | ~2.6 KB  | Pointer tables / tilemap cache                      | 35-60% pointer density, changes per scene                           |
| `0x021DC098`             | variable | Render-dest struct + 2-byte-entry table at +0x48    | Persistent across dialog transitions                                |


## Code addresses


| Address      | Function                                                                                           | Confirmed?                                                  |
| ------------ | -------------------------------------------------------------------------------------------------- | ----------------------------------------------------------- |
| `0x0201BF24` | **NitroFS_OpenReadAlloc** -- cart-reads file by NitroFS path; alloc, fill, return ptr              | ✓ BP confirmed (R0=struct, R1=offset, R2=size)              |
| `0x0201C100` | `Mem_Alloc` (heap allocator)                                                                       | ✓ Identified                                                |
| `0x0201C120` | `Mem_Free`                                                                                          | ✓ Identified                                                |
| `0x0201DD44` | **LZSS inner decoder** (function entry with push)                                                  | ✓ Disassembled + verified                                   |
| `0x0201DD4C` | LZSS inner decoder (wrapper-call entry, skips push)                                                | ✓ Disassembled                                              |
| `0x0201DD18` | `read_3bytes` -- reads 3-byte BE24 header                                                          | ✓ Disassembled                                              |
| `0x0201DD20` | `read_N_bytes` -- reads N bytes (caller sets R1)                                                   | ✓ Disassembled                                              |
| `0x0201DDDC` | **LZSS wrapper** -- push, reads size, allocs buffer, calls inner                                   | ✓ Confirmed via LR chain                                    |
| `0x0202BA64` | **LZSS caller** -- calls ROM loader then LZSS wrapper                                              | ✓ Disassembled                                              |
| `0x0201D2EC` | Palette-shift copy function                                                                        | ✓ BP confirmed                                              |
| `0x0201D350` | Palette-shift inner loop (STRH)                                                                    | ✓ BP confirmed                                              |
| `0x020409D0` | **Dialogue_Script_Parser** -- frame-tick parser; reads cursor from `script_state[+4]`              | ✓ Disassembled + Renamed                                    |
| `0x0203FFE8` | **Script_Launch(`r0=script_ptr, r1=mode`)** -- single gateway for all dialog scripts; sets cursor + base. Modes: 0/3 reset state; 1/2 queue if busy; 0x80 retarget cursor only | ✓ Disassembled + Renamed (this is the hook site)            |
| `0x02040540` | **Script_Engine_Is_Busy** -- returns true if `script_state[+4]!=0` OR `(script_state[+0x10] & 0x140000)!=0` | ✓ Disassembled                                              |
| `0x0204143C` | **OP11_Dispatch** -- variable-length scene-control opcode handler. Returns new cursor; called from parser as `pcVar10 = FUN_0204143c(pcVar10, 0)`. Length depends on byte[1] sub-code; see table below | ✓ Disassembled (transcribed into `op11_length()` in `src/relocate_script.py`) |
| `0x0202A178` | **Draw_Translated_String** -- prepares string for rendering; calls Translate_Script_To_TileIndices | ✓ Disassembled + Renamed                                    |
| `0x02029CB4` | **Translate_Script_To_TileIndices** -- script byte → F0xx tile index via lookup table. Buffer alloc `DAT_0202a13c` (1347 B), loop limit `DAT_0202a174` (673 iterations). | ✓ Disassembled + Renamed                                    |
| `0x0202603C` | **FUN_0202603c** -- universal text renderer. Takes raw script-encoded bytes (`r0`), renders to pixel buffer. Processes page selects (0x90+), CMD bytes (0x01-0x0F), glyphs (0x10-0x8F). Called by Draw_Translated_String, FUN_020355a4 (items), FUN_0203e04c (jobs), FUN_02048714 (questions), and many more. Hooked at entry to redirect script-region pointers to EN text bank. | ✓ Decompiled + Hooked                                       |
| `0x0202B9D0` | **FUN_0202b9d0** -- narration/question text loader. If `param_2 >= 0xCF`: reads pointer from table at `DAT_0202bb04` (0x02073680), calls Translate. If `param_2 < 0xCF`: loads NitroFS graphic resource. Called by 0x11 handler and question scene (FUN_02048cc4). | ✓ Decompiled                                                |
| `0x0202A5E4` | **Write_F0xx_Tilemap** -- writes F0xx/F1xx entries to buffer                                       | ✓ Disassembled + Renamed (older disasm listed `0x0202A6E8`) |
| `0x0202A150` | **g_TileIndex_LookupTable_Ptr** — u32 *slot*; value is struct base in RAM, u16 table at `ptr+0x3C` | ✓ `inspect_tile_table_ptr.py` on 4MB dump                   |
| `0x0206A276` | Base of 1BPP 32×80 font sheet (see `extract_1bpp_font_sheet.py`)                                   | ✓ Stable when staff font loaded                             |
| `0x02072FF8` | `BMP/CHARA.R00` chunk **directory** (65× size+offset pairs)                                        | ✓ `decode_chara_font_chunks.py`                             |
| `0x0201D1FC` | Small memset helper (clears tilemap)                                                               | ✓ BP confirmed                                              |
| `0x02016FE8` | Font-resource loader/parser (uses RF/DU magic)                                                     | ✓ Identified                                                |
| `0x02066F2C` | Global dialog-state pointer slot                                                                   | Identified                                                  |
| `0x02000B68` | **NDS autoload table** (list_start / list_end pair). The boot autoload walker copies init-data sections from end-of-ARM9 image to their RAM destinations BEFORE BSS clear. We extend this list to install the runtime translation hook (see *Hook regions* below). | ✓ Disassembled                                              |


## Script engine state struct (`script_state` @ `0x021BE358`)

The single struct that `Dialogue_Script_Parser`, `Script_Launch`, and `Script_Engine_Is_Busy` all share. Stored as `DAT_02041330` (parser), `DAT_02040118` (Script_Launch), `DAT_02040568` (busy check) — same RAM address.


| Offset  | Size | Field             | Notes                                                                                          |
| ------- | ---- | ----------------- | ---------------------------------------------------------------------------------------------- |
| `+0x00` | 4    | (header / reserved) | Always 0 at idle                                                                             |
| `+0x04` | 4    | **cursor**        | Current bytecode position. Parser walks from here; saved back on each iteration. `cursor==0` means no script is running. |
| `+0x08` | 4    | **current_base**  | Set by Script_Launch to the script_ptr arg. Identifies which script is currently running.    |
| `+0x0c` | 4    | **queued**        | Mode-0/3 calls write to here when busy; the parser drains it on the next idle frame via `Script_Launch(queued, 0)`. Mode 1/2 calls **silently drop** when busy (no queue, no write). |
| `+0x10` | 4    | **flags**         | Bit field. Known bits: `0x140000`=busy mask (used by `Script_Engine_Is_Busy`); `0x40000`/`0x80000` = unknown completion flags; `0x300000`=pause; `0x2000000`=wait-state |
| `+0x14` | 4    | (cursor stash)    | Used during 0x16/0x03 forward-jump bookkeeping                                                |
| `+0x2c..+0x34` | 12 | call-stack fields | Initialized to `0xFFFFFFFF` (sentinels). Used for the 0x16 sub=0x05 sub-script call stack    |


## Script bytecode opcodes (`Dialogue_Script_Parser` dispatch)

The parser dispatches on `*cursor`:


| Opcode           | Length         | Behavior                                                                                       |
| ---------------- | -------------- | ---------------------------------------------------------------------------------------------- |
| `0x00`           | 1              | EOM — increments frame-iter counter `iVar6`, saves cursor, returns from frame                  |
| `0x10`           | 4              | Speaker/scene marker (fixed)                                                                   |
| `0x11`           | 2..18 (variable, sub-code on byte[1]) | Scene-control. Length determined by `OP11_Dispatch` @ 0x0204143C. See sub-code table |
| `0x12`           | NUL-terminated | Inline label (string + 1)                                                                      |
| `0x13`, `0x14`   | 1              | Single-byte opcodes                                                                            |
| `0x15`           | **always 2**   | Wait/predicate family. *Never* a 10-byte structure (legacy mistake — that was actually 0x16/0x00) |
| `0x16` sub `0x03`| 4 + skip       | Unconditional forward jump. 16-bit BE skip at bytes [2..3]. cursor += skip + 4                |
| `0x16` sub `0x00`| 10 (+ skip on false) | **Conditional jump** with 16-bit BE skip at bytes [8..9]. byte[2]=inner-opcode, byte[3]=cmp-op (0..6). When condition true: cursor += 10. When false: cursor += 10 + skip |
| `0x16` other     | (unused)       | Parser doesn't advance — does not occur in real bytecode                                       |
| default          | NUL-terminated | Glyph stream — passed to `Draw_Translated_String`, walked to next NUL+1                        |


### `0x11` sub-code length table (transcribed from `OP11_Dispatch`, param_2=0 path)


| Sub-code byte[1] | Length            | Notes                                                          |
| ---------------- | ----------------- | -------------------------------------------------------------- |
| `0x00..0x3F`     | 4                 | No switch case; the default reads two operand bytes (was listed as 2 until 2026-12-18) |
| `0x40`           | 4                 |                                                                |
| `0x41..0x48`     | 5                 |                                                                |
| `0x49..0x4D`     | 4                 | break → default fallthrough +4                                 |
| `0x4E..0x4F`     | 2                 | goto default with cursor untouched                             |
| `0x50..0x52`     | 4                 |                                                                |
| `0x53..0x54`     | 6                 |                                                                |
| `0x55`           | 3..15+ (variable) | Sub-sub on byte[2]; sub-sub-codes 0x1E/0x1F take `10 + byte[3]` |
| `0x56..0x57`     | 4..16 (variable)  | Dispatch on `(byte[2] & 0xE0)` and byte[3]                     |
| `0x58`           | 4                 |                                                                |
| `0x59`, `0x5B`, `0x5C` | 6           |                                                                |
| `0x5A`           | 2                 | No operands                                                    |
| `0x5D`           | 4                 |                                                                |
| `0x5E`           | 7                 |                                                                |
| `0x5F`           | 5                 |                                                                |
| `0x60`           | 4                 |                                                                |
| `0x61`           | 18                |                                                                |
| `0x62..0x63`     | 4                 |                                                                |
| `0x64..0x65`     | 5                 |                                                                |
| `0x66+`          | 4                 | Default break                                                  |


## Hook regions (autoload-extension translation patch)

The runtime translation patch grows the ARM9 image, appends a third autoload entry, and rewrites the autoload-table list bounds at `0x02000B68`. The boot autoload walker (which runs BEFORE BSS clear, so heap regions ≥ `0x021C2180` are safe) copies these blobs into RAM at boot time:


| RAM addr     | Size    | Source                                 | Purpose                                                                               |
| ------------ | ------- | -------------------------------------- | ------------------------------------------------------------------------------------- |
| `0x02300000` | ~282 KB | `/sou/script_en.bin` (NitroFS, lazy)   | Packed EN text bank (CMD prefix + EN glyphs + 0x00 0x00 per message). Loaded on first `Script_Launch` call (Phase 1). |
| `0x023A0000` | ~60 KB  | `/sou/script_remap.bin` (NitroFS, lazy)| Sorted `(jp_va, en_va)` pair table (7,630 entries) for binary-search address translation. Includes message VAs, shifted bogus VAs, embedded-null segment VAs, CMD prefix VAs, narration pointer table entries, and job name VAs. Room for 128 KB. |
| `0x023C0000` | 32 B    | `boot_hook.bin` (autoload init-data)   | Hook 1 (Script_Launch): r0 translation for narration, chain. |
| `0x023C0400` | 28 B    | (within `boot_hook.bin`)               | Hook 2 (Translate_Script_To_TileIndices): remap redirect for dialog. |
| `0x023C0600` | 352 B   | (within `boot_hook.bin`)               | Info block (`NANAHOOK`, two file sizes), then the loader/lookup routine (`xlat`, +0x10) shared by Hooks 1-4. |
| `0x023C0800` | 28 B    | (within `boot_hook.bin`)               | Hook 3 (FUN_0202603c): remap redirect for menu/item/job/question text. |
| `0x023C0C00` | 40 B    | (within `boot_hook.bin`)               | Hook 4 (FUN_02022688): card game text; remaps the struct's text pointer at r0+4 before the stack copy. |
| `0x023C0E00` | 140 B   | (within `boot_hook.bin`)               | Hook 5 (CMD 01 name copy loop at 0x02029DC8): copies the player name, full-width A-Z/a-z (page 0x93) -> half-width page 0x90. |
| `0x023C0F00` | 240 B   | (within `boot_hook.bin`)               | Hook 6 (speaker name tag), scratch at `0x023C1000`. |
| `0x023C1100` | 216 B   | (within `boot_hook.bin`)               | Hook 7 (Schedule tab "Fri 1st"), data at `0x023C1200`. |
| `0x023C1300` | 608 B   | (within `boot_hook.bin`)               | Hook 8 (date box line 1), data at `0x023C1600` (12.6 KB), 1 KB buffer at `0x023C4800`. |
| `0x023C15A0` | 44 B    | (within `boot_hook.bin`)               | Hook 9 (item price " yen"). |
| `0x023C4C00` | 264 B   | (within `boot_hook.bin`)               | Hook 10 (profile page date, site `0x02053178`), data at `0x023C4E00` (64 B). |
| `0x023D0000` | 32 KB   | (debug builds only)                    | Trace buffer, written only by `build_boot_hook.py --trace` builds; 16-byte entries `(r0_in, r0_out, r1_mode, 0)`. Magic `'TRC1'` at +0x0C. Decoder: `src/investigation/_diag_decode_trace.py`. |

These addresses are defined in `src/patch_layout.py`. The game's heap used to
span all of them; step 6 now ends it at `0x02300000` (heap guard: the word at
`0x0201C0A4` is `mov r2, #0x02300000`).

### Patch entry-point summary

**Architecture: "JP control flow, EN text bank"** — the parser walks original
JP bytecode for all control flow; only text rendering is redirected to English.

**Hook 1** — `B 0x023C0000` planted at `Script_Launch[0]` (`0x0203FFE8`):

1. Calls the shared `xlat` routine. If `r0` is in the remap it becomes the EN
   text bank address. This catches narration entries (which start with glyph
   bytes). Dialog scene entries start with control opcodes, are NOT in the
   remap, and pass through unchanged.
2. Replays `push {r4, r5, r6, lr}` and chains to `Script_Launch + 4` with r1
   (the mode) intact.

**`xlat`** (`0x023C0610`, shared by Hooks 1-4): the first call from any hook
loads `/sou/script_en.bin` to `0x02300000` and `/sou/script_remap.bin` to
`0x023A0000`, once. It then range-checks `r0` against
`[0x02065890, 0x020EADF9)` and binary-searches the remap. It changes only
r0, r12 and lr. If a file cannot be opened the remap stays empty and the game
shows Japanese. Offline test: `src/test_text_hooks.py` (unicorn).

**Hook 2** — `B 0x023C0400` planted at `Translate_Script_To_TileIndices[0]` (`0x02029CB4`):

1. `xlat` on `r0`.
2. Replay `push {r3-r11, lr}` and chain to `Translate + 4`.

This catches all dialog rendering from the parser's default case
(`Draw_Translated_String` → `Translate_Script_To_TileIndices`).

**Hook 3** — `B 0x023C0800` planted at `FUN_0202603c[0]` (`0x0202603C`):

1. `xlat` on `r0` (the text pointer); r1-r3 are kept.
2. Replay `push {r4-r11, lr}` and chain to `FUN_0202603c + 4`.

`FUN_0202603c` is the **universal text renderer** — it takes raw script-encoded
bytes and renders them to a pixel/tile buffer. Every menu, item description,
job listing, question bubble, and notification popup goes through this function.
For dialog text, `r0` is already Translate's output (heap address, not in the
script region), so Hook 3 passes through without redirecting. Hook 3 catches
all callers that pass direct script-region pointers (Category A). However, 6
callers compose text into temporary buffers first (Category B) — for those,
the source pointer tables must be patched to point to EN text. See the
*Text rendering call graph* section for the full map.

**Hook 4** — `B 0x023C0C00` planted at `FUN_02022688[0]` (`0x02022688`):

1. Reads text pointer from struct at `*(r0+4)`.
2. `xlat`, then stores the result back in the struct.
3. Replays `PUSH {r3, lr}` and chains to `FUN_02022688 + 4`.

`FUN_02022688` handles sevens card game reaction text. It copies text to a
stack buffer with a preamble before calling `Draw_Translated_String`, so
Hook 2 would see a stack address (not a script-region pointer). Hook 4
intercepts at the function entry, remapping the source pointer in the
struct BEFORE the copy happens.

**Hook 5** — `B 0x023C0E00` replaces `mov r2, #0` (`0xE3A02000`) at
`0x02029DC8`, the start of the player-name copy loop in
`Translate_Script_To_TileIndices`' CMD 01 handler (every branch into the loop
targets this word). In: r1 = name buffer, r7 = output pointer, r5 = page byte.

1. Copies until NUL, at most 16 bytes, walking page+cell pairs (never splits one).
2. `0x93 0x3B..0x54` -> `0x90 0x41..0x5A`, `0x93 0x55..0x6E` -> `0x90 0x61..0x7A`.
3. `B 0x02029DF0` (re-emits r5, continues the handler). Clobbers r0-r3, r12 only.

Offline test: `src/test_name_hook.py` (unicorn). The speaker name tag above
the dialog box uses a different renderer; Hook 6 covers it (`src/test_name_tag_hook.py`).

**Narration rendering — two distinct styles:**

*Style 1 — Pointer table narration* (182 entries at `0x02073680`):
`Narration_Question_Router` (0x0202B9D0) reads text pointers from this table
and passes them to `Translate_Script_To_TileIndices`. Each entry is a single
text stream containing both positioning and content. The translation pipeline
wraps these at width 34 with 3-space left padding and a leading newline
(`relocate_script.py` narration handling). 160 matched to static_strings
entries, 22 are credits/formatting with manual translations.

*Style 2 — Script-embedded narration* (67 pairs in 0x02074000-0x02078000):
The parser processes TWO sequential text streams per narration line:

1. **Preamble segment** — contains only newlines (`0x0A`) and vertical
   positioning CMD `0x09` with a parameter byte. No glyph content. This
   controls WHERE on screen the text appears. Example at `0x02079374`:
   `0A 0A 0A 0A 0A 09 00` (5 newlines + CMD 0x09 param 0x00).

2. **Content segment** — contains the actual text (glyph bytes, page
   selects). This is what the player reads. Example at `0x0207937B`:
   `92 1F 3D 4D 4D...` → "このままではどうしようもないこと".

**Critical rule:** translations must go on the CONTENT segment VA, never
the preamble. Translating the preamble replaces the positioning data with
English text, causing the content to render at the wrong position. The
preamble must pass through untranslated so the original newlines and CMD
0x09 provide correct vertical placement.

**CMD prefix remap entries**: The parser and FUN_0202603c may call rendering
functions with a pointer to the CMD prefix bytes (0x01-0x0B) that precede the
glyph stream, rather than the glyph start itself. For each message with CMD
bytes before its static_strings VA, the remap includes the prefix start address.

**Dynamic placeholder system**: EN text can contain placeholders that are
replaced with original JP CMD bytes during encoding:
- `[NAME]`, `[STR]` → CMD 0x01 XX (player/character name) or CMD 0x05 XX (job name via `Job_Text_Lookup`)
- `[TIME]`, `[DAYS]`, `[MONEY]`, `[PRICE]`, `[HOUR]`, `[MIN]`, `[COST]`, `[VAL]`, ... → CMD 0x02/0x03 XX (number insertion)

(`src/text_rules.py` `PLACEHOLDER_CMDS` is the authoritative list.) Only
these value CMDs can fill a placeholder; 0x04/0x09/0x0B XX are layout CMDs
that `Translate_Script_To_TileIndices` copies through verbatim.

`bind_placeholders()` in `relocate_script.py` gives each placeholder, in EN
order, the earliest unused JP value CMD of its type, taking the message's
leading (prefix) CMDs first so a leading name CMD feeds `[NAME]` instead of
printing a second name. Prefix layout CMDs and unused prefix value CMDs stay
in the emitted prefix (e.g. `05 16` + "pay up to [PRICE] yen." renders
"<job> pay up to N yen."). The build fails with
`translation_data/relocate_cmd_report.tsv` on a type mismatch, a placeholder
with no CMD left, or a body value CMD no placeholder used, unless the row is
in `translation_data/lint_allowlist.tsv`. Script opcodes (0x10-0x16) at the
start of a text stream are skipped whole when collecting CMDs, so a message
boundary that overlaps the preceding instruction (`11 57 80 01 92 ...`)
doesn't yield a bogus `01 92`.

**CMD 0x02 → 0x03 conversion**: `Translate_Script_To_TileIndices` handles
CMD 0x02 and CMD 0x03 identically for value lookup, but CMD 0x02 renders
digits using page-3 tile indices (JP font) while CMD 0x03 uses sprintf on
page 0 (ASCII). Since our EN font only covers page 0, the encoder converts
all CMD 0x02 to CMD 0x03 during placeholder insertion.

**CMD 0x05**: Inserts a job name via `Job_Text_Lookup(2, param)`, reading
from job data table offset 0x00. These pointers are Category B patched to
point to EN text, so the inserted job name renders in English.


## Text rendering call graph (all callers of FUN_0202603c)

FUN_0202603c is the universal text renderer — every on-screen text string
passes through it. Hook 3 redirects `r0` when it points into the JP script
region `[0x02065890, 0x020EADF9)`. Some callers pass direct pointers (Hook 3
catches); others compose text into temporary buffers first (Hook 3 misses).

### Category A — direct pointers (Hook 3 catches)

These callers pass script-region pointers straight to FUN_0202603c.

| Caller | Call site | Pointer source | Content |
|--------|-----------|----------------|---------|
| FUN_0202b9d0 | 0x0202BAA4 | Narration table at `0x02073680` (182 entries) | Narration text |
| Draw_Translated_String | 0x0202A1E4 | Translate output (heap) | Dialog text (already translated by Hook 2) |
| FUN_0202a284 | 0x0202A2D8 | Calls Translate internally | Auto-translated |
| FUN_02036fe4 | 0x02037048 | Table at `0x0207EBAC` (0x68-byte records, +0x00 = ptr) | Shop/location descriptions |
| FUN_0203d624 | 0x0203D968 | Table at `0x02081870` (6 ptrs) | Evaluation/advice strings |
| FUN_0203e04c | 0x0203E6D4 | Table at `0x02081838` (indexed) | Status/condition text |
| FUN_02048714 | 0x0204874C | Table at `0x020E41C0` (0x18-byte records, +0x00 = ptr) | **Question text** |
| FUN_02050af8 | 0x02050B2C | Table at `0x020E8F30` (4 ptrs) | Screen text |
| FUN_02050cd4 | 0x02050D20 | Table at `0x020E8F3C` (indexed) | Screen text |

**Known remap gap:** FUN_02048714 reads pointers from `0x020E41C0` which point
to CMD prefix starts (e.g. `0x020E42E0`), but the remap has `0x020E42DF`
(backward walker off-by-one) and `0x020E42E2` (message VA). Fix: add
pointer-table values directly to the remap.

### Category B — buffer composition (Hook 3 misses)

These callers compose text into temporary buffers, then pass the buffer to
FUN_0202603c. The buffer address is on the stack or heap, outside the script
region. Fix: patch the source pointer tables to point to EN-encoded text.

#### FUN_0203da94 — calendar event message composer (0x0203DA94)

Template-based composition using a mini-language:
- `0x01` — insert day name from name table
- `0x02` — insert formatted time via FUN_0200ef7c (sprintf-like)
- `0x04 XX` — insert CMD byte pair
- `0x00` — end of template
- Other bytes — copy directly (glyph/page bytes)

Reads template pointer → walks byte-by-byte → writes to `abStack_50`
(52-byte stack buffer) → `FUN_0202603c(abStack_50, ...)`.

| Table | Address | Entries | Entry size | Content |
|-------|---------|---------|------------|---------|
| Day names | `0x020818A4` | 7 | 4 (ptr) | 月曜日 through 日曜日 |
| Status templates | `0x02081860` | 4 | 4 (ptr) | Templates with 01/02 control codes |
| Job data (templates) | `0x02082218` | ≤54 | 0x18 | +0x00 = event template pointer |
| Menu options | `0x02081854` | 3 | 4 (ptr) | "Quit", "Back", "Confirm" texts |

#### FUN_02037d24 — schedule grid composer (0x02037D24)

Builds multi-line schedule text: time ranges + event descriptions.
Iterates over schedule entries from FUN_0203a3a4, formatting times with
FUN_0200ef7c and appending description text. Output goes to a runtime
buffer at `*(*DAT_020380f8 + 0x10)` → `FUN_0202603c(buf, ...)`.

9 entry types (bVar17 = 0..8), text from different sources:

| Type | Source | Table address | Content |
|------|--------|---------------|---------|
| 1 | FUN_0203cc98(0, idx) | Job data +0x14 via `0x0208222C` | Job descriptions (variant 1) |
| 2 | FUN_0203cc98(1, idx) | Job data +0x10 via `0x02082228` | Job descriptions (variant 2) |
| 3 | Pointer table | `0x0207FF64` (≤50 ptrs) | Character events ("ナナとファミレスで食事" etc.) |
| 4 | Pointer table | `0x0207FD58` (5 ptrs) | Band events ("ブラストライブ" etc.) |
| 5 | Fixed pointer | `0x0208054C` | "お引越し！" (Moving day) |
| 6 | Fixed pointer | `0x02080354` | "収入/お仕事の給料日" (Payday) |
| 7 | Fixed pointer | `0x020803B8` | "収入/内職の入金日" (Side job payment) |
| 8 | Fixed pointer | `0x02080454` | "支出/月末のいろんな支払い" (Month-end expenses) |

The time format string at `0x0208013C` is `%.2d:%.2d` (printf-style, no translation needed).
Case 8 also calls `Translate_Script_To_TileIndices(DAT_02038128)` for rent text.

**Ghidra-verified newline behavior**: The compositor's byte-by-byte copy loop
automatically adds `'\n'` after each entry's null terminator. Do NOT add
trailing `␤` to schedule entries (0x02080xxx) — it creates double newlines.
The ONE exception is the rent text (type 8 special case), which is appended
via `FUN_0200ef7c` (sprintf) without an auto-newline. The rent entry at
`0x0208022C` needs a manual trailing `␤` in the translation.

**Job name trailing space**: Job names at offset 0x00 get a trailing space
(`0x90 0x20`) injected by `relocate_script.py` during Category B encoding.
This provides a visible separator when the script renders `[JobName][template]`
(e.g., "Convenience Store shift skipped."). The trailing space is invisible
in the calendar grid (the compositor adds `'\n'` after null, so the space
is at end-of-line).

FUN_0203cc98 reads from the **same job data table** at `0x02082218`:
- param_1=0 → field +0x14 (job descriptions variant 1)
- param_1=1 → field +0x10 (job descriptions variant 2)
- param_1=2 → field +0x00 (event templates)

#### FUN_0203813c — scrolling text renderer (0x0203813C)

Reads the pre-composed buffer from FUN_02037d24 (at `*(*0x0207FD30 + 0x10)`)
and renders it line-by-line with scrolling. Not a composer itself — just
re-renders the buffer that FUN_02037d24 already built.

#### FUN_02027120 — UI field renderer / location info (0x02027120)

Renders multi-field UI screens (character detail, item detail, **location info
bubbles**). Makes 4-7 calls to FUN_0202603c per screen, each at a specific
Y position determined by the caller (lr value):

| lr value | Field | Content |
|----------|-------|---------|
| `0x020271CC` | STATUS | " Open" / " Closed" (0x02066B40, 0x02066B50, etc.) |
| `0x0202723C` | HOURS | Composed time range from heap buffer, or "(Open 24 Hours)" |
| `0x020272B8` | CLOSED_DAYS | NULL if none, or closure text |
| `0x020272EC` | CATEGORY | ".Clothing", ".Dining", fee info, etc. |
| `0x020272FC` | DESC_ONLY | Combined closure + category (single field) |
| `0x02027294` | HOURS_ALT | Alternate hours display |
| `0x02027154` | RESET | NULL (clears previous screen) |

**Location info text entries** live at `0x02066900..0x02066F00`:

| Range | Content | Examples |
|-------|---------|----------|
| `0x020669C4..0x02066AF0` | Location names, single categories | "Park", "Gallery", ".Clothing", ".Anything" |
| `0x02066B00..0x02066BA0` | Status labels, category labels | " Open", " Closed", ".Entertainment" |
| `0x02066BB0..0x02066C98` | More location names | "studio NOIZE", "Karaoke Box", "Formal Wear" |
| `0x02066CAC..0x02066CF8` | Multi-category entries | ".Cosmetics", "♪Instruments␤♪Sheet Music" |
| `0x02066D4C..0x02066ED0` | DESC_ONLY combined entries | "Closed on Wed␤.Clothing", ".Viewing␤Admission 1000 Yen" |

**Formatting rules** (wrapper skips these — formatting preserved as-is):
- Category fields: `.Category` (dot prefix, no leading ␤)
- DESC_ONLY fields: `Closed on Day␤.Category` or `.Activity␤Fee: XXXX Yen`
- Multi-category: `.Cat1␤.Cat2`
- Status: leading space for centering

Calls 3-4 in the original analysis format numeric values (stats, time)
into a stack buffer (composed hours from FUN_0200ef7c).

### Script region data ranges (text by screen type)

These ranges within the script region (`0x02065890..0x020EADF9`) contain
text entries that render on specific game screens with different widths.
The wrapper (`wrap_english_lines.py`) uses VA-based rules to apply the
correct width and formatting for each range.

| Range | Count | Screen | Wrap width | Notes |
|-------|-------|--------|------------|-------|
| `0x02065890..0x0206605C` | 117 | Sevens card game dialogs | 38 (default) | Pass/ranking dialog, card game reactions. Start of script region. |
| `0x020669B8..0x02066ED0` | 71 | Location info bubbles | 16 chars (bubble) / skip (names) | 34 locations at `0x02066700` (stride 0x14): +0x00 = name ptrs (wider label, skip), +0x0C = info ptrs (bubble, 16 chars). 8 status labels at `0x02066158` (bubble). Wrapper uses Ghidra-verified `LOCATION_BUBBLE_VAS` set (42 VAs) to distinguish; `wrap_preserve_breaks` keeps existing `␤` hard breaks intact. |
| `0x02066F1C..0x0206A244` | 38 | Character names | N/A (short strings) | Rearrange table at `0x02067094` (40 entries, 35 non-empty). 42 hardcoded in `CHAR_NAME_TRANSLATIONS` + "ちゃん" suffix (empty in EN). |
| `0x02074AA8..0x0207941C` | 205 | Narration + emails | 34 chars, 9 lines + 3-space indent | 182-entry pointer table at `0x02073680` (`DAT_0202bb04`, index 0..0xB5). Read by `Narration_Question_Router` (0x0202B9D0). Preamble entries (leading `␤␤` positioning) are excluded — only content VAs are translated. |
| `0x0207CAC0..0x0207E70C` | 224 | Item descriptions | 14 chars, 6 lines | Shop screen 14 chars, inventory 15 chars — use 14 for both. |
| `0x0207EF70..0x0207FCEC` | 89 | Memo / character info | 32 chars, 8 lines | Bottom screen memo notebook. Pointer table `0x0207EBA8`: 9 characters x 13 pairs (hint flag u32, text pointer), `0xFFFF` ends; FUN_02036EE8 skips a hint whose flag is not set (`beq` at `0x02036F50`). |
| `0x02080118..0x02080650` | 63 | Schedule events | 26 chars, 3 lines | Calendar grid entries from 3 Ghidra-verified tables: character events (`0x0207FF64`, 50 ptrs), band events (`0x0207FD58`, 5 ptrs), fixed DATs (6 ptrs). Wrapped via `wrap_preserve_breaks` (keeps existing `␤` intact). |
| `0x02082728..0x02083A58` | 192 | Job data + listings + constraints | 26 chars (schedule) / 28 chars (other) | Job table at `0x02082218` (54 entries × 0x18): +0x10/+0x14 descriptions (108 VAs) wrapped at 26 chars via `JOB_SCHEDULE_VAS`; +0x00 job names (54 VAs) used in dialog via CMD 0x05, not wrapped at 26. Remaining entries (help text, constraints, menu options, day names) at 28 chars, 8 lines. |
| `0x02084000..0x020E3FFF` | 5,824 | Main game dialog | 38 chars, 3 lines (default) | Conversations, events, phone calls, work scenes. Includes CMD-prefix and glyph-start variants of the same messages. Reached by script parser only (no pointer table). |
| `0x020E42A4..0x020E4500` | 11 (9 unique) | Question bubbles | 16 chars, 2-3 lines | Multiple-choice overlay (54-entry table at `0x020E41C0`). 2 questions have CMD-prefix + glyph-start VA pairs. Entries with CMD 0x0B prefix limited to 2 lines. |
| `0x020E913C..0x020EADEF` | 18 | System / character input | 38 (default) | 3 name prompts (0x020E913C) + 15 reactions (0x020EA9B3). |

#### FUN_020355a4 — stats display (0x020355A4)

3 calls: call 1 uses fixed ptr `0x0207CAB0`, call 3 reads from table at
`0x0207B8AC` (0x14-byte records) — both Category A. Call 2 builds a number
string on the stack via digit-to-tile conversion — Category B.

#### FUN_02029b38 — tile rearrangement renderer (0x02029B38)

Receives a text pointer (may be in script region — Hook 3 catches the inner
FUN_0202603c call), renders into a Mem_Alloc'd buffer, then rearranges tiles
into a second buffer via a copy loop. The rearrangement is purely graphical
(tile positioning), not a text composition. Callers include FUN_02029bc8
(table at `0x02067094`) and FUN_0205055c.

### Category Skip — NULL/clear

| Caller | Notes |
|--------|-------|
| FUN_02035438 (0x020354A0) | Passes literal `0` — clears tile buffer |

### Shared job data table at `0x02082218`

Central 0x18-byte-per-entry table (up to 54 jobs). Three fields carry text
pointers, each used by different rendering paths:

| Offset | Used by | Purpose | Patch type |
|--------|---------|---------|------------|
| +0x00 | FUN_0203da94 (calendar compositor), CMD 0x05 in `Translate_Script_To_TileIndices`, script parser | Short job name ("Convenience Store", "Security Guard") | Cat-B pointer + remap + trailing space |
| +0x10 | FUN_02037d24 via FUN_0203cc98(1, idx) | Schedule description variant 2 ("Part-time at conbini") | Cat-B pointer |
| +0x14 | FUN_02037d24 via FUN_0203cc98(0, idx) | Schedule description variant 1 ("Part-time int. at conbini") | Cat-B pointer |


## What we have NOT yet located

1. ~~**The pre-processing stage**~~: RESOLVED. No pre-processing exists.
  ROM loader at `0x0201BF24` cart-reads LZSS data directly into `0x021C6F40`.
2. **Pre-rendered UI text** (NOT in the script byte stream):
   - Calendar HUD (“1ヶ月目 01日(金) PM 08:00”) — BG tiles
   - Stylized menu buttons (title screen ribbons, quiz answer buttons)
   - Field labels (“苗字”, “あだな”)
   - Price/balance displays (“所持金 100000円”, “利用料金・・・3000円”)
   All are pre-baked into graphics tilesets or rendered by UI compositors
   that bypass our text hooks. Verified via DeSmuME tracing. Would require
   graphics file editing (R00 redraw + LZSS recompression) to translate.
3. **`01 00 1c` prefix entries**: Some script text entries have a 3-byte
   prefix (`01 00 1c`) that the parser processes as two separate text streams
   before reaching the main text. The static extractor captures the full entry
   (including prefix) but the game passes the address +3 to Draw_Translated_String.
   Known instances: 0x0208BC34→0x0208BC37, 0x0208C63C→0x0208C63F. Both the
   prefix VA and the +3 VA need remap entries.

## R00 graphics chunk tables

Pre-rendered button graphics are stored in NitroFS R00 files as sequences
of LZSS-compressed chunks (tilemap, ANCG tile data, ANCL palette). The
game locates chunks within each file via a table of `(u32 offset, u32 size)`
entries baked into the ARM9 binary. When recompressing a chunk (e.g. after
editing tile graphics), the table **must** be updated or the game will read
wrong data and crash.

| File | ARM9 table addr | Entries | ANCG indices | Content |
|------|----------------|---------|--------------|---------|
| `bmp/st1.R00` | `0x020E8CA0` | 3 | 1 | Character creation labels (Hair, Color, Outfit, etc.) |
| `bmp/st0.R00` | `0x020E40F0` | 26 | 7-25 | Quiz answer buttons (19 labels, 96 tiles each) |

### st1.R00 chunk layout

| Index | Content | Decoded size |
|-------|---------|-------------|
| 0 | Tilemap (Konami custom) | 15,616 B |
| 1 | ANCG — 412 OBJ tiles (4bpp) | 13,192 B |
| 2 | ANCL — 10 palettes (16 colors each) | 328 B |

Label tile ranges in chunk 1: Hair(192), Color(200), Outfit(208), Color(216),
Face(224), Skin(232). Each label is 4×2 tiles (32×16 px). Single-kanji
labels (Outfit/Face/Skin) have transparent borders that are expanded to white
for English text readability. Palette 3 (blue) is the active palette.

### st0.R00 chunk layout

| Index | Content | Decoded size |
|-------|---------|-------------|
| 0-2 | Tilemap + shared ANCG + ANCL | varies |
| 3-6 | Frame ANCG + palette variants | varies |
| 7-25 | 19 quiz answer ANCG chunks | 3,080 B each (96 tiles) |

Each answer chunk contains 96 tiles arranged as 3 sprites × 32 tiles
(3 × 64×32 px = 192×32 px total). Shared frame tiles (button border)
are identical across all 19 answers; only the text tiles differ.
Palette 1 from `bmp/mg_sel.R00` ANCL is the active palette (pink/amber).

### LZSS format

3-byte big-endian decompressed size header followed by bitstream:
- Control byte ≥ 0: literal run of (ctrl+1) bytes
- Control byte < 0: backref, length = ((ctrl & 0x7C) >> 2) + 3,
  distance = ((ctrl & 3) << 8) | next_byte

ARM9 decoder at `0x0201DD44`. Wrapper at `0x0201DDDC` (alloc + decompress).

## Notes

- **Dump format:** for tools that expect `main_ram_4mb.bin`, the file must be **4,194,304** bytes with **offset 0 = VA `0x02000000`** (not a DeSmuME `.sav` with a 0xC6A0 prefix — that path is `src/investigation/inspect_ram_address.py`).
- Read BPs on `0x021C7xxx` always catch **DMA** (PC in ARM9 BIOS at
`0x01FF8230`), never the CPU decoder. The DMA reads occur before/during
VRAM copy, not during LZSS decode.
- The LZSS decoder at `0x0201DD6C` does **not** fire for every dialog
transition — some transitions reuse cached data. The value of R5 changes
across F9 presses even within the same dialog, confirming the decoder
processes multiple chunks per scene load.
- We never successfully caught ITCM entries (`0x01FFxxxx`) via write BP on
VRAM — suspected DMA bypass of CPU write BP. Stay with MRAM-side BPs.

