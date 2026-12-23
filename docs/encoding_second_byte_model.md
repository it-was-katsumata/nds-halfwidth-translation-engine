# Second-byte model vs 1BPP sheet (NTR-YNAJ-JPN)

> **Historical.** The scripts named here (`regen_encoding_pipeline.py` and what it called)
> are not in the repository. The encoding is complete; `user_encoding.tsv` is what the
> build reads, and it is edited by hand.

## Full matrix (script engine)

- Two-byte keys: first `0x90`..`0x9F` (16 pages), second `0x00`..`0xFF` = **4096** pairs
(`translation_data/encoding_full_coverage.tsv` — local-only artifact, regenerate via `python src/regen_encoding_pipeline.py`).
- **1BPP RAM grid** ([`src/investigation/extract_1bpp_font_sheet.py`](../src/investigation/extract_1bpp_font_sheet.py) @ `0x0206A276`): **128** cells per page
  in the classic layout: second byte **`0x10`..`0x8F`** only. That is **2048** pairs
(16×128) with a direct `idx_1bpp_2560` column; the other **2048** pairs (second
byte `0x00`..`0x0F` or `0x90`..`0xFF`) have **no** 1BPP index in the 32×80 sheet
and need script alignment, other RAM, or RE.

## Ghidra (MCP `user-ghidra-server`, session snapshot)

### `Translate_Script_To_TileIndices` @ `0x02029CB4`

**Callers (xrefs to function):**

- `Draw_Translated_String` @ `0x0202A178` — `0x0202A1C4` (UNCONDITIONAL_CALL)
- `FUN_0202B9D0` @ `0x0202BA94` (UNCONDITIONAL_CALL)
- `FUN_02037D24` @ `0x02038014` (UNCONDITIONAL_CALL)
- `FUN_0202A284` @ `0x0202A2C4` (UNCONDITIONAL_CALL)

### `g_TileIndex_LookupTable_Ptr` @ `0x0202A150`

**Xrefs to address** (read sites inside one function — table pointer loaded in
`Translate_Script_To_TileIndices`):

- `0x0202A088`, `0x02029E04`, `0x02029EF0`, `0x02029F54`, `0x02029D9C`, `0x02029D74` (all READ from `Translate_Script_To_TileIndices`)

### 1BPP blob @ `0x0206A276`

**Xrefs in Ghidra:** none found (likely **runtime** base, not a direct pointer in
the static image — or indirection/offset from another symbol). Dumps for
`extract_1bpp_font_sheet.py` must be taken when the **staff / font** view is
loaded so this region matches the 1BPP sheet.

### Optional: export runtime tile table for diff (Ghidra / emulator)

The word table behind `g_TileIndex_LookupTable_Ptr` is **RAM**, not a static ROM
array. To diff against `encoding_inferred.tsv` you need a **live** snapshot:

1. Break or save-state when dialog is about to print.
2. Read **`current_mem.getInt(0x0202A150)`** (or the slot shown in your DB) to get
   the table base, then dump **`2 × 256` bytes per page** (or whatever struct the
   decompiler shows for `short` entries) — adjust after inspecting
   `Translate_Script_To_TileIndices` decompilation.
3. Or use **no$gba** / **melonDS** memory export for `0x02000000`..`0x023FFFFF`
   (4MB, file offset 0 = `0x02000000`) and parse the same region the game uses.
   Quick cross-check: `python src/inspect_tile_table_ptr.py` reads the u32 at
   `0x0202A150` and can list the first u16s at `ptr+0x3C` (Ghidra’s lookup
   offset) for comparison with the decompiler.

A small **emulator script** that logs `(script_byte → u16 tile)` at the return
of `Translate_Script_To_TileIndices` is often faster than guessing struct size
in Ghidra alone.

## Work queues (machine-generated, local-only)

These TSVs and the 1BPP viewer are local research artifacts (not in this repo).
Regenerate with `python src/regen_encoding_pipeline.py`.


| File (under `translation_data/`)              | Contents                                                                                         |
| --------------------------------------- | ------------------------------------------------------------------------------------------------ |
| `encoding_gaps_two_byte_with_idx.tsv`   | `?` + `idx_1bpp_2560` set — transcribe from `1bpp_font_viewer.html` + PNG                        |
| `encoding_gaps_two_byte_no_idx.tsv`     | `?` + no idx — use `script_digraph_freq`, script dumps, RE                                       |
| `encoding_gaps_single_byte.tsv`         | `?` single-byte — new captures; keep ambiguity notes (e.g. `0x1c`, `0x3a`, `CMD_57` state)       |