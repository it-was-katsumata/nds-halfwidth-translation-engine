> **Legacy document — not maintained since initial commit.** For current
> architecture, see [`docs/ram_map.md`](../ram_map.md) and
> [`docs/text_extraction_findings.md`](../text_extraction_findings.md).

# NTR-YNAJ-JPN — Font Decoder & Rendering Pipeline Analysis

## Status: LZSS Decoder VERIFIED ✓

The proprietary font decompressor has been fully identified, disassembled,
and verified offline with a byte-perfect decode of captured source data.

---

## Confirmed Pipeline

```
BMP/CHARA.R00  (**65** directory entries at `0x02072FF8`, each `u32 size` + `u32 offset`; most payloads are LZSS 4bpp tile data — run `python src/decode_chara_font_chunks.py`)
       │
       │  ROM loader at 0x0201BF24
       │  (cart-read: offset + size from chunk table)
       ▼
[LZSS source at 0x021C6F40]            ← 3-byte BE24 header + LZSS bitstream
       │
       │  LZSS wrapper at 0x0201DDDC / inner decoder at 0x0201DD44
       ▼
[Decoded tile buffer at 0x021C96C0]    ← 4bpp 8×8 tiles (26,960 bytes = 210 glyphs)
       │
       │  palette-shift loop at 0x0201D350 (adds 0x20 to each halfword)
       ▼
[Staging buffer at 0x021C7BA0]         ← tiles ready for VRAM DMA
       │
       │  DMA3 (SAD=0x021C7BA0 DAD=0x0601C020 CNT=0x84000588)
       ▼
[VRAM tile cache at 0x0601C020]
       │
       │  BG render engine
       ▼
[Screen]
```

### R00 File Table (confirmed)

The struct at `0x02072FF8` contains the `BMP/CHARA.R00` chunk directory:

- `+0x00`: total file size / flags
- `+0x08`: filename string `"BMP/CHARA.R00"`
- `+0x1C`: **65** pairs `(u32 compressed_size, u32 offset)` within the `chara.R00` file (see `translation_data/chara_lzss_chunks/_summary.md`)

The ROM data IS the LZSS bitstream -- no R00/RLE intermediate decompression.
The earlier "chara_R00_off_34000.bin" capture was 0x218 bytes off from the
real chunk offset (0x33DE8 vs 0x34000), which is why offline decode never matched.

---

## LZSS Decoder — Fully Verified

### Function Addresses


| Address      | Role                                                                         |
| ------------ | ---------------------------------------------------------------------------- |
| `0x0201BF24` | **ROM loader** — cart-reads chunk from R00 file into RAM buffer              |
| `0x0201DD44` | Inner decoder entry (push, setup, main loop, pop)                            |
| `0x0201DD4C` | Alternate entry point called by wrapper (skips push)                         |
| `0x0201DDDC` | **Wrapper entry** (push {r3-r7,lr}, then reads size, allocates, calls inner) |
| `0x0201DDE4` | Wrapper +0x08 (mov r6,r1 — where our BP landed, 2 instr into wrapper)        |
| `0x0201DD18` | `read_3bytes` helper (reads BE24 size header)                                |
| `0x0201DD20` | `read_N_bytes` helper (entry skipping init; uses caller's R1 as count)       |
| `0x0202BA64` | **Caller** — the function that invokes the LZSS wrapper with R0=source       |


### Inner Decoder Disassembly (0x0201DD44)

```arm
; ---- Function entry ----
0201DD44  push    {r3-r5, lr}
0201DD48  mov     r4, r1              ; r4 = output_base (arg1)
0201DD4C  mov     r5, r0              ; r5 = source (arg0)
0201DD50  bl      0x0201DD18          ; r0 = read_3bytes(source) = decompressed size
0201DD54  add     r1, r4, r0          ; r1 = output_end = output_base + size
0201DD58  add     r5, r5, #3          ; r5 = source + 3 (skip header)
0201DD5C  cmp     r4, r1              ; anything to decode?
0201DD60  popcs   {r3-r5, pc}         ; return if output_base >= output_end

; ---- Main loop ----
0201DD64  ldrsb   r12, [r5], #1       ; r12 = *source++ (signed control byte)
0201DD68  cmp     r12, #0
0201DD6C  blt     0x0201DD8C          ; if ctrl < 0 → back-reference

; ---- Literal run (ctrl >= 0): copy (ctrl+1) bytes ----
0201DD70  ldrb    r3, [r5], #1        ; r3 = *source++
0201DD74  sub     r2, r12, #1         ; r2 = remaining count - 1
0201DD78  mov     r2, r2, lsl #24
0201DD7C  strb    r3, [r4], #1        ; *output++ = r3
0201DD80  movs    r12, r2, asr #24    ; saturated decrement
0201DD84  bpl     0x0201DD70          ; loop while count >= 0
0201DD88  b       0x0201DDD0          ; → end check

; ---- Back-reference (ctrl < 0) ----
0201DD8C  and     r2, r12, #0x7C      ; r2 = ctrl & 0x7C
0201DD90  mov     r2, r2, asr #2      ; r2 = (ctrl & 0x7C) >> 2
0201DD94  add     r2, r2, #3          ; run_length = r2 + 3  [range: 3..34]
0201DD98  mov     r2, r2, lsl #24
0201DD9C  ldrb    r3, [r5], #1        ; r3 = *source++ (dist_lo)
0201DDA0  sub     r14, r4, #1         ; r14 = output_current - 1
0201DDA4  mov     r12, r12, lsl #30   ; dist_hi = ctrl & 0x03 (shifted to top)
0201DDA8  sub     r12, r14, r12, lsr #22  ; r12 = (output-1) - (dist_hi << 8)
0201DDAC  sub     r12, r12, r3        ; r12 = ref_pos = (output-1) - dist_hi*256 - dist_lo
0201DDB0  mov     r2, r2, asr #24
0201DDB4  sub     r2, r2, #1
0201DDB8  ldrb    r3, [r12], #1       ; r3 = *ref++
0201DDBC  mov     r2, r2, lsl #24
0201DDC0  mov     r2, r2, asr #24
0201DDC4  cmp     r2, #0
0201DDC8  strb    r3, [r4], #1        ; *output++ = r3
0201DDCC  bgt     0x0201DDB4          ; loop while count > 0

; ---- End check ----
0201DDD0  cmp     r4, r1              ; output < output_end?
0201DDD4  bcc     0x0201DD64          ; yes → next control byte
0201DDD8  pop     {r3-r5, pc}         ; return
```

### Algorithm Summary

```
Header:  3 bytes big-endian = decompressed size

Stream:  sequence of control bytes
  ctrl (signed byte via ldrsb):
    ctrl >= 0 → LITERAL: copy (ctrl + 1) bytes from source to output
    ctrl <  0 → BACKREF:
        run_length = ((ctrl & 0x7C) >> 2) + 3     [range: 3..34]
        dist_hi    = ctrl & 0x03                    [range: 0..3]
        dist_lo    = next source byte               [range: 0..255]
        distance   = (dist_hi << 8) + dist_lo       [range: 0..1023]
        ref_pos    = output_current - 1 - distance
        Copy run_length bytes from ref_pos forward into output
```

### Verification Results


| Check                             | Result                           |
| --------------------------------- | -------------------------------- |
| 3-byte header `00 69 50` = 26,960 | ✓ Matches R0 register            |
| First control byte `0x0E`         | ✓ Matches R12 register           |
| Decoded output size = 26,960      | ✓ Exact match                    |
| Back-reference errors             | ✓ Zero out-of-bounds             |
| Source consumed = 10,090 bytes    | ✓ ~2.7:1 compression ratio       |
| Nibble distribution (0,1,2,8,E)   | ✓ Valid 4bpp tile palette        |
| Visual render of 210 glyphs       | ✓ Recognizable character sprites |


LZSS decoder (canonical): `src/lzss.py` (used by `decode_chara_font_chunks.py`)
LZSS encoder for repack:   `src/lzss_compress.py`
Decoded output:            `translation_data/bp_fn_hits_nogba/lzss_decoded_output.bin`
Visual render:             `translation_data/decode_analysis/lzss_final_decode.png`

---

## Known Code Addresses (ARM9)

**Full list with RAM regions and pipeline order:** [docs/ram_map.md](docs/ram_map.md).


| Address                     | Function                                                                                              |
| --------------------------- | ----------------------------------------------------------------------------------------------------- |
| `0x0201BF24`                | **ROM loader** — cart-reads R00 chunk into RAM (e.g. `0x021C6F40`)                                    |
| `0x0201DD44`                | **LZSS inner decoder** (push entry)                                                                   |
| `0x0201DD4C`                | LZSS inner decoder (wrapper-call entry, skips push)                                                   |
| `0x0201DD18`                | `read_3bytes` — BE24 size from source                                                                 |
| `0x0201DD20`                | `read_N_bytes` — R1 = count                                                                           |
| `0x0201DDDC` / `0x0201DDE4` | **LZSS wrapper** — read size, alloc, call inner                                                       |
| `0x0202BA64`                | Invokes ROM loader + LZSS for font chunks                                                             |
| `0x0201D2EC`                | Palette-shift copy function                                                                           |
| `0x0201D350`                | Palette-shift inner loop (STRH)                                                                       |
| `0x020409D0`                | **Dialogue_Script_Parser** — R00 script opcodes and text                                              |
| `0x0202A178`                | **Draw_Translated_String** — feeds string to translator                                               |
| `0x02029CB4`                | **Translate_Script_To_TileIndices** — script bytes → F0xx u16s via RAM table                          |
| `0x0202A5E4`                | **Write_F0xx_Tilemap** — writes F0xx/F1xx into tilemap buffer (Ghidra; older notes used `0x0202A6E8`) |
| `0x0202A150`                | u32 **storage** for `g_TileIndex_LookupTable_Ptr` (struct base; u16s at `ptr+0x3C` per decompilation) |
| `0x0201D1FC`                | Small memset helper (clears tilemap)                                                                  |
| `0x02016FE0` / `0x02016FE4` | Literals 'RF' / 'DU'                                                                                  |
| `0x02016FE8`                | Font-resource loader/parser                                                                           |
| `0x02066F2C`                | Global dialog-state pointer slot                                                                      |


---

## Register State at Decoder Entry (captured via execute BP at 0x0201DD6C)


| Reg | Value        | Meaning                                        |
| --- | ------------ | ---------------------------------------------- |
| R0  | `0x00006950` | Decompressed size (26,960 bytes)               |
| R1  | `0x021D0010` | Output end = output_base + size                |
| R3  | `0x00006950` | Same as R0 (copy)                              |
| R4  | `0x021C96C0` | Output base (allocated buffer)                 |
| R5  | `0x021C6F44` | Source pointer (after 3-byte header + 1 ldrsb) |
| R7  | `0x021C6F40` | Source arg (glyph cache base)                  |
| R10 | `0x021C6F40` | Same as R7                                     |
| R12 | `0x0000000E` | First control byte (literal run of 15)         |
| R14 | `0x0201DD54` | Return address from read_3bytes                |
| PC  | `0x0201DD6C` | Main loop: `blt backref`                       |


---

## Why earlier debugging attempts missed the decoder

1. **Write BPs on `0x021C6F40`** caught the header-linking phase, not pixel writes — the decoder writes to `0x021C96C0`, not `0x021C6F40`.
2. **Read BPs on `0x021C7158`** caught DMA transfers (PC in BIOS at `0x01FF8230`), not the CPU decoder — DMA reads the data first for VRAM copy.
3. **The MRAM dumps from different captures were from different game states** — the source data changes with each dialog, so offline decode against stale MRAM never matched.
4. **Wrong ROM slice for offline tests** — `chara_R00_off_34000.bin` was **0x218 bytes** ahead of the real LZSS chunk (e.g. chunk 13 is at `**0x33DE8`**, size `**0x276D`**, and matches captured LZSS **byte-for-byte**). There is no extra pre-processing before LZSS.

---

## Script encoding vs ROM F0/FB table


| Artifact                                       | Role                                                                                                                                                                                                          |
| ---------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `translation_data/encoding_inferred.tsv`             | Script bytecode from samples (`0x11` = あ, long forms `0x92`+`0x11`, …). **Curated — do not replace with generated data.**                                                                                     |
| `translation_data/encoding_reference.tsv`            | **Generated** superset: copies inferred rows + engine controls + script-RAM digraph candidates (`python src/build_encoding_reference.py`).                                                                    |
| ROM `0x000630C8` (mirrored `0x0205F0C8`)       | **89×** pairs `**FBxx`, `F0xx`** (internal ↔ TMGS); duplicate block at `0x001379B4`. Export: `python src/encoding_rom_map.py`.                                                                                |
| `python src/validate_encoding_inferred.py`     | Consistency + script-RAM gap report → `docs/encoding_validation_report.md`.                                                                                                                             |
| `translation_data/encoding_full_coverage.tsv`        | **4352**-key matrix (generated): `python src/build_encoding_full_coverage.py`                                                                                                                                 |
| `python src/list_encoding_gaps.py`             | Gap work queues: `encoding_gaps_priority.tsv`, `encoding_gaps_two_byte_with_idx.tsv`, `encoding_gaps_two_byte_no_idx.tsv`, `encoding_gaps_single_byte.tsv`; optional `encoding_gaps_top{N}.tsv` via `--top N` |
| `python src/regen_encoding_pipeline.py`        | One shot: reference + full_coverage + list_gaps + validate; stamps `encoding_coverage_stats.md`                                                                                                               |
| `docs/encoding_coverage_stats.md`        | Fill stats + regen commands                                                                                                                                                                                   |
| `docs/encoding_second_byte_model.md`     | 1BPP vs `0x00..0xFF` second byte, Ghidra xrefs, runtime `g_TileIndex_LookupTable_Ptr` + `inspect_tile_table_ptr.py` note                                                                                      |
| `docs/ram_map.md`                        | **Main-RAM** regions, codec pipeline buffers, `0x0202A150` / `0x0206A276` / `0x02074000`..`0x020A0000`, code addresses; dump format (4MB linear)                                                              |
| `python src/inspect_tile_table_ptr.py`         | Read u32 at `0x0202A150` from a **4MB** `main_ram_4mb.bin`; optional u16 list at `ptr+0x3C` for Ghidra cross-check                                                                                            |
| `python src/append_encoding_inferred_batch.py` | Append vetted lines to `encoding_inferred.tsv` from a small batch TSV                                                                                                                                         |


Completing **glyph** coverage (all tiles in `chara.R00`) complements the script table; it does not replace `encoding_inferred.tsv`. **100% of the *character* column** is in progress: ~4200 `?` remain in the full matrix until transcribed (see `encoding_gaps_*.tsv` and `encoding_coverage_stats.md`).

---

## Next Steps

1. ~~**Identify the pre-processing stage**~~: DONE. No pre-processing — ROM
  data IS the LZSS stream. ROM loader at `0x0201BF24` does a direct cart-read.
2. **100% script key matrix + fill `?` with Unicode**: `python src/regen_encoding_pipeline.py`
  regenerates `encoding_full_coverage.tsv` (**4352** rows) and all
   `encoding_gaps_*.tsv`. Transcribe into `encoding_inferred.tsv` (batches:
   `append_encoding_inferred_batch.py`). See `encoding_coverage_stats.md` and
   `encoding_second_byte_model.md`. **65** `CHARA.R00` chunks (see
   `translation_data/chara_lzss_chunks/_summary.md`).
3. **Build LZSS compressor**: Done — see `src/lzss_compress.py` (inverse of
  `lzss.py`); may not match original compressor bit-for-bit, but
   roundtrips verified.
4. **Injection strategy**: Either:
  - (a) Replace LZSS-compressed chunks in `chara.R00` with English glyph data
  - (b) Inject pre-decoded English tiles directly at `0x021C96C0` via ARM9 patch
  - (c) Hook at `0x0201D350` (palette-shift) to swap glyphs post-decode
  - (d) Hook `Translate_Script_To_TileIndices` (`0x02029CB4`) to bypass the lookup table for ASCII bytes and inject an English tile offset directly.
5. **Translation**: Use the completed encoding table to repackage the script.
6. **UI button graphics localization** (see *Untranslatable UI text* section below).

---

## English-translation injection pipeline

[`src/inject_translations.py`](src/inject_translations.py) reads
`translation_data/translated_clean.tsv` (the Ollama output), encodes each
English string to the game's byte-stream format, and either writes a
plan TSV (default) or applies the patches to a copy of the ROM
(`--apply`). Original ROM is never modified.

### Encoding

90 of 95 ASCII printable characters have direct mappings in Group A
page 0 (`0x90`) cells: `A-Z`, `a-z`, `0-9`, space, `! " # $ % & ' ( ) *
+ , - . / : ; < = > ? @ ^ _ ~ |`. Missing: `[ \\ ` { }` (substituted
with similar characters: `[`→`(`, `\\`→`/`, `` ` ``→`'`, `{`→`(`, `}`→`)`).

Encoded format per message: `[leading-CMDs] [0x90 lead] [cell-byte-per-char]`.
Leading CMD bytes (`0x01 NN` speaker-name lookup, `0x02 NN`/`0x03 NN`
value substitution, `0x05 NN` string-table lookup) are **preserved
verbatim** so the translator runtime still inserts the right
speaker-name / value / lookup-string into the patched dialog.

Group A page 0 is the half-width font (6×12 px per char), narrower than
the Group B full-width font used for kanji. Visual-space-wise English
text takes roughly half the screen width per byte — so a 22-byte
English string occupies the same screen width as the original 11-byte
full-width Japanese.

### The byte-budget constraint

Each message lives in a fixed-size slot bounded by the next `0x00`
separator. **English encoding cannot exceed the original slot size**, or
the message would shift downstream content and break the parser's
embedded jump offsets in `case 0x10` / `case 0x15` opcodes.

When an English translation overflows, the injector marks the row
`OVERFLOW` and skips it. Three resolution strategies (in increasing
order of complexity):

1. **Re-prompt Ollama for shorter translations.** Many
   ranking/result lines (`しようがないですね。` → "Nothing we can do about it.")
   easily exceed budget. Prompting for terse forms ("Can't help it.") usually
   fits in the slot. This is the lowest-effort fix and recommended for the
   first patch iteration.
2. **Manual rewrites** for high-priority dialog where the LLM can't
   produce a usable short form.
3. **Repointing** (future work). Add a "patch space" region to ARM9
   (either by extending ARM9 size or claiming an unused chunk inside
   it), relocate overflowing strings to the patch space, and rewrite
   any references to them. Requires identifying all parser jumps
   (case 0x15 conditional-branch records, case 0x16 jump tables) and
   recomputing their byte offsets. Doable but invasive — most ROM
   hacks for similar JRPG-style games avoid this by sticking to
   fits-in-place translations.

### Current state per the smoke test (50-row ranking-message sample)

```
FITS:      7 rows (mostly "Pass!" — 6 bytes encoded fits in 6-byte slot)
OVERFLOW: 43 rows (avg 10.8 extra bytes per row)
```

This is worst-case for the injector — ranking messages have the
shortest slots in the script. Longer dialog/article slots will have
proportionally more headroom because Japanese-to-English text expansion
is roughly 1.5–2× and the original slots are sized around 100–200 bytes.

### Workflow

```bash
# 1. Translate everything with Ollama (qwen3.6:35b-iq2xl recommended)
python src/translate_with_ollama.py --no-resume

# 2. Plan injection — see how many rows overflow their slot
python src/inject_translations.py
#    → translation_data/injection_plan.tsv

# 3. Build shortening worklist — enriches OVERFLOW rows with exact
#    byte budget per row, dedup-aware (skips repeated strings since
#    the first occurrence's shortened version propagates via dup_of_va).
python src/build_overflow_worklist.py
#    → translation_data/overflow_worklist.tsv

# 4. Re-translate OVERFLOW rows with strict budget. Up to 3 retries per
#    row with progressively stronger prompts; if all 3 still overflow,
#    saves the SHORTEST attempt with status FORCED_SHORTEST. Preserves
#    proper nouns (Nana, Hachi, Yasu, Nobu, Shin, Takumi, Reira, Naoki,
#    Ren, Shoji, Junko, Kyosuke, Misato, Layla, BLAST, TRAPNEST).
python src/shorten_overflows_ollama.py --model qwen36-35b-iq2xl
#    → translation_data/translated_shortened.tsv

# 5. Re-plan with shortened versions overlaid (sanity check: see new
#    OVERFLOW count, hopefully much smaller)
python src/inject_translations.py --shortened translation_data/translated_shortened.tsv

# 6. Apply
python src/inject_translations.py --apply --shortened translation_data/translated_shortened.tsv

# 7. Test in emulator
#    The patched ROM is at roms/YNAJA4_00_patched.nds
#    Boot it in no$gba / DeSmuME — if it loads, the secure-area / CRC
#    didn't need recomputation. If rejected, see "NDS header notes" below.
```

### Shortener prompt strategy

[`src/shorten_overflows_ollama.py`](src/shorten_overflows_ollama.py) uses
escalating constraint pressure across the 3 retries:

1. **Attempt 1**: states the budget cleanly, lets the model find a
   natural shorter form.
2. **Attempt 2**: explicitly asks for "more aggressive" shortening,
   contractions (`you're`, `can't`, `won't`), and shorter synonyms.
3. **Attempt 3**: "maximally terse, sacrifice nuance to fit, even a
   fragment is OK".

Across all three attempts the prompt insists on:
- Hard character budget (computed per-row from `text_budget`)
- Preserve dialog INTENT and TONE
- Never abbreviate or substitute the proper-noun list
- ASCII-only output (no Japanese characters)
- Single-line output, no commentary, no quotes

If all 3 attempts fail, the script keeps the SHORTEST attempt and marks
the row `FORCED_SHORTEST`. The injector will reject it as OVERFLOW
during the final apply pass — but the recorded best attempt is there
for manual review and editing.

### NDS header notes

The injector writes bytes only to the ARM9 region. It does NOT
recompute:
- ARM9 / ARM9-overlay CRC fields (header offset 0x6E)
- Secure-area encryption (first 2 KB of ARM9, only relevant for
  retail-cartridge boot — emulators bypass this)

In practice no$gba and DeSmuME ignore the CRC fields, so a patched ROM
boots fine for testing. If we ever target hardware (real DS via
flashcart), the header CRC needs a fix (one-shot `ndstool -h` or
similar). Tracked as future work.

---

## Untranslatable UI text — pre-rendered tile graphics

A meaningful portion of on-screen text is NOT stored as script bytes anywhere in the
ROM. Examples encountered (verified absent under our 2-byte encoding, Shift-JIS, in
all R00 files after LZSS decompression, and in the ARM7 binary):

| Category | Examples seen in screenshots |
| --- | --- |
| Stylized red-ribbon menu buttons (title screen / character creation) | このままはじめる / 最初からつくりなおす / 名前をつけなおす / タイトル画面に戻る |
| Status field labels on the same character-creation screen | 苗字 / 名前 / あだな / プレイヤー / 所持金 |
| Date / calendar UI displays | 1ヶ月目 / 01日(金) / ヶ月 |
| Quiz answer buttons (lower screen) | 黒 / どちらでもない / 白 |
| Quiz prompt header (upper screen) | ナナたちの質問に / (残り 5問) |

Verification done:
- `find_misclassified_glyphs.py`-style search across the entire 64 MB ROM in our
  2-byte `0x9X.NN` encoding: **0 hits** for every menu/button string above.
- Whole-ROM Shift-JIS search: **0 hits**.
- LZSS-decompression of every menu R00 file (`title.R00`, `option.R00`, `endsel.R00`,
  `note.R00`, `mg_sel.R00`, `item_list.R00`, `shop.R00`, `schedule.R00`, `job.R00`)
  followed by the same byte-search: **0 hits**.
- ARM7 binary search (both encodings): **0 hits**.

Conclusion: these strings are **pre-rendered into the menu tile graphics**. They live
inside the 4bpp tile pages in R00 files (compressed with the same Konami LZSS we
already decode) and are drawn on-screen as images, never existing as decodable text.

Confirmation that the dialog system *does* contain this kind of content when it's
genuinely text-driven: the same character-creation screen's confirmation dialog
"タイトル画面に戻る前に セーブしますか？" IS captured (at RAM `0x0208c5a4`) because
that's a regular speech-bubble dialog using the dialog-script byte stream. Only the
button labels next to it are graphics.

### Future work items (UI-graphics localization)

These are out of scope for the text-translation pipeline but tracked for later:

1. **Identify which R00 files contain which menu graphics.**
   `title.R00` (17 KB) almost certainly holds the character-creation buttons in
   image 2; `mg_sel.R00` likely holds the quiz buttons in image 1; `option.R00`
   the options menu, etc. A `dump_r00_tiles.py` script would help by rendering
   each chunk as a PNG so we can visually identify which tile pages contain
   which buttons.
2. **Redraw button graphics in English** while preserving the stylized
   red-ribbon background and font appearance. Most buttons are short (one
   or two words in English: `START` / `RESTART` / `RENAME` / `BACK TO TITLE`).
3. **Re-encode and reinsert** using `lzss_compress.py` (already verified for
   `chara.R00` roundtrips — same compressor should work).
4. **Date/calendar UI** is trickier because it shows runtime-calculated values
   (month number, day of week). The labels (`月目`, `日`, `(金)` etc.) are tile
   graphics; the digits are likely tile graphics drawn from a separate small
   number-font sprite sheet that the renderer indexes by digit value. We'd need
   to redraw both the digit sprites and the unit labels, then potentially also
   patch the formatter to use a date format that fits English.
5. **Quiz answer UI** uses single-kanji button labels (黒/白) and a
   3-character katakana label (どちらでもない). Same approach: redraw as
   English ("Black"/"White"/"Either") on the same button background.

What the existing text pipeline DOES cover (already verified against the
screenshots):
- Speech-bubble dialog (image 1's `服は白と黒のどっちの色が好きかな？`)
- Inner monologue / narration screens (image 3's full Hachi opening narration)
- Magazine articles, letters/emails, scene-summary narratives
- Save-confirmation dialogs and other system prompts that go through the
  dialog box

---

## 🛑 MAJOR DISCOVERY: The Dialogue Parsing Call Chain

Through MCP Ghidra decompilation, we have fully traced the call chain from the `.R00` script to the `F0xx` tilemap. We have renamed the functions in the Ghidra database accordingly.

### 1. `0x020409D0` — `Dialogue_Script_Parser`

This is the primary parser loop. It iterates over the script buffer (`pcVar10`). It has a massive `switch` statement for engine control opcodes (`0x11`, `0x12`, etc.). When it hits regular text (default case), it reads until a null terminator and passes the string to `Draw_Translated_String`.

### 2. `0x0202A178` — `Draw_Translated_String`

Takes the parsed script string and prepares it for rendering. Crucially, it calls `Translate_Script_To_TileIndices` to convert the script bytecode string into an array of `F0xx` VRAM tile indices.

### 3. `0x02029CB4` — `Translate_Script_To_TileIndices`

**Hypothesis Corrected:** We previously suspected an additive offset (e.g., `Script Byte + 0xF099 = VRAM Tile Index`). **This is INCORRECT.** The game does NOT use a mathematical addition instruction. Instead, it uses a **dynamic lookup table in RAM**.

- **The Logic:** It loops through the string. For standard character bytes (e.g., `0x11`), it looks up the tile index using:
`sVar3 = *(short *)(g_TileIndex_LookupTable_Ptr + iVar10 * 2 + 0x3C);`
- **Pointer slot:** the u32 at `**0x0202A150`** is `g_TileIndex_LookupTable_Ptr`. At runtime it points to a **struct** in main RAM (e.g. `0x021BC0B4` in `paired_dumps/main_ram_4mb.bin`). The **F0xx u16 lookup** starts at `**ptr+0x3C`**, not at `ptr` (the first bytes of the struct can be a version string, etc.). Cross-check: `python src/inspect_tile_table_ptr.py --dump-entries 32` — see `docs/ram_map.md` § *Script → F0xx tile index*.
- While `0xF0AA - 0x11 = 0xF099`, that relationship is a consequence of how the table was **filled in RAM**, not a single `ADD` in the translated code path.

#### Translator preprocessor commands (script byte → expanded byte stream)

`Translate_Script_To_TileIndices` switches on the low script bytes and **expands**
several of them into multi-byte output before the renderer ever sees them. This
is why captured pre-translation script bytes contain bytes like `0x01 NN` that
never appear in the post-translation buffer the renderer renders.

| Script byte | Translator action                                                                                            | Output to renderer                                          |
| ----------- | ------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------- |
| `0x00`      | Terminator. Translator writes a final `0x00` and returns.                                                    | EOM byte                                                    |
| `0x01 NN`   | **Speaker name lookup.** Selects one of `DAT_0202a140 / 144 / 148` (3 runtime name buffers) based on the parameter byte's tile-index range, then copies up to 16 bytes of the name string. Appends `(byte)iVar11` (the most-recent 0x9X+ lead seen — page-restore byte; initially `0x90`). | Name characters + page-restore byte                         |
| `0x02 NN`, `0x03 NN` | **Number / value substitution** (item count, character ID, etc.). Calls `FUN_0203a8f0(...)` then encodes the integer to digit bytes via `FUN_0200ef7c`. Appends page-restore byte. | Digit bytes + page-restore byte                             |
| `0x04 NN`   | 2-byte CMD pass-through.                                                                                     | `0x04 NN` (renderer's case 4 also consumes 1 param)         |
| `0x05 NN`   | **String-table lookup** (`FUN_0203cc98(2, idx)`). Copies the looked-up string verbatim, then page-restore.   | String bytes + page-restore byte                            |
| `0x06`      | **Ranked-name pick** from 8-slot array `DAT_0202a170` (highest-scored entry). Copies the string + page-restore. | Name bytes + page-restore byte                              |
| `0x07`, `0x08`, `0x0A` | Pass-through.                                                                                       | The byte itself                                             |
| `0x09 NN`, `0x0B NN` | 2-byte CMD pass-through.                                                                              | Both bytes                                                  |
| `0x0C..0xFF`| **Default** (anything else) — copied verbatim. If `b > 0x8F`, also saves it as `iVar11` (latest page lead, used by case 1/2/3/5/6 to append the page-restore byte after their expansion). | The byte itself                                             |

Two consequences for the decoder:

1. **The captured `script_messages.tsv` is `param_1` to the translator** (i.e.
   pre-expansion script bytes). Bytes like `0x01 NN` appear in it. `script_decoder`
   skips them (treating `0x01` as a 2-byte CMD), so the speaker name does **not**
   appear in the decoded text — the name is supplied by the runtime name buffer,
   which is not statically present in ROM.
2. **Bytes `0x11`, `0x15`, `0x57`, `0x66`, `0x80`, etc. are NOT preprocessor
   commands** — the translator's default branch passes them through unchanged
   and the renderer renders them as glyphs at the current page. The capture
   tool's `CMD_11(...)` / `META_15(...)` token labels are pattern-based
   heuristics, not real commands. **An earlier "strip-preamble" experiment
   that dropped those tokens deleted real glyphs** (msg #6 broke from
   `ああ？映画…` to `あテ映画…`) and was rolled back.

### 4. `0x0202A5E4` — `Write_F0xx_Tilemap`

This function takes the translated `F0xx` tile indices and writes them into the staging buffer.

- **The Logic:** Since each 16x16 glyph consists of four 8x8 tiles, the writer places the top-left tile at the current position, the top-right at `pos + 1`, the bottom-left at `pos + 0x20` (using an addition of `0x1D` in memory layout), and the bottom-right at `pos + 0x21`.

### Implication for the English Patch

Since the `F0xx` translation uses a lookup table rather than a mathematical offset, we have a very clear path for injecting an English font:
We can write an **ARM9 Hook** inside `Translate_Script_To_TileIndices` (`0x02029CB4`). When `iVar10` (the script byte) is in the ASCII range (e.g., `< 0x80`), we can skip the table lookup entirely and force it to return an index pointing to our custom English font tiles in VRAM!

---

## Full-font 1BPP sheet ↔ script two-byte form

The “Real 1BPP Font” spritesheet (32×80 = **2560** cells) is laid out in **reading
order** (row-major). The **global linear index** matches the 2-byte script
encoding used in the wild for kanji and many kana:

- **Forward:** `globalIdx = (page - 0x90) * 128 + (cell - 0x10)`
- **Inverse:** `page = 0x90 + floor(globalIdx / 128)`, `cell = 0x10 + (globalIdx % 128)`  
(on this sheet, `page` runs **0x90..0xA3** — twenty pages; each page has
128 `cell` values **0x10..0x8F**).

This lines up with `encoding_inferred.tsv` (first byte = page/bank, second =
index in page) for the `0x90`.. two-byte class. The interactive
`translation_data/1bpp_font_viewer.html` tool (with `translation_data/ynaj_1bpp_font.png`)
shows `**0xPage 0xCell`** and global index on hover.

**Verified (visual):** Regenerate the PNG with `python src/extract_1bpp_font_sheet.py`
(ARM9 base `**0x0206A276`**, 4MB main-RAM dump such as
`translation_data/glyph_search/sample_*_main_4mb.bin`). The resulting sheet clearly
includes the **full English A–Z / alphanumerics** and **kanji** in the 32×80
grid — suitable for naming cells into `encoding_inferred.tsv` and for English
patch planning (same two-byte script space, different glyphs). **MCP
`user-ghidra-server*`* stays the right place to keep function names in sync
with [docs/ram_map.md](docs/ram_map.md) and this file.
---

## Script encoding category ranges (user-confirmed, 2026-04-26)

Within the dialog font's two-byte script space (`0x90.NN`–`0x9F.NN`), characters
are grouped by category in the following ranges. Outside these ranges glyphs
are mostly ASCII; punctuation/symbols can appear anywhere but are most common
within the kanji block.

| Range (inclusive)             | Category               | Notes                                               |
|-------------------------------|------------------------|-----------------------------------------------------|
| `0x90.0x80` .. `0x91.0x19`    | katakana (half-width)  | group A (6×12)                                      |
| `0x92.0x11` .. `0x92.0x63`    | hiragana               | group B (12×12) — gojuuon order starting at `あ`   |
| `0x92.0x65` .. `0x93.0x3A`    | katakana (full-width)  | group B (12×12)                                     |
| `0x94.0x15` .. `0x9D.0x2F`    | kanji                  | group B (12×12)                                     |
| (anywhere; mostly kanji range)| punctuation / symbols  | embedded in kanji block; no clean separation        |
| (outside the above ranges)    | mostly ASCII           |                                                     |

**Deprecated codepoints** (legacy slots; may still appear in the script —
treat as fall-through to whatever the cell renders):

- `0x92.0x61`
- `0x93.0x37`
- `0x93.0x38`

The machine-readable form lives at
[docs/encoding_category_map.tsv](docs/encoding_category_map.tsv);
`src/match_glyphs_to_jis.py` consumes it to filter candidates by expected
category per cell.

---

## Dialog font groups (RAM layout, ghidra-confirmed)

`Translate_Script_To_TileIndices` (`0x02029CB4`) emits a byte buffer that
`FUN_0202603C` (`0x0202603C`) renders into VRAM. The renderer reads pixel data
through a struct whose pointer lives at `DAT_02026610` (a runtime pointer to
`0x021BDF68`). Decoding the struct (24 bytes) reveals **two distinct fonts**,
not a single 1BPP sheet:

```
+0x00  byte    char_w_A        = 6     (group A glyph width in px)
+0x02  ushort  cell_stride_A   = 12    (bytes per cell)
+0x04  ushort  page_stride_A   = 1536  (bytes per page = 128 * 12)
+0x08  int     base_ptr_A      = 0x0206A276
+0x0C  byte    char_w_B        = 12    (group B glyph width in px)
+0x0E  ushort  cell_stride_B   = 24    (bytes per cell)
+0x10  ushort  page_stride_B   = 3072  (bytes per page = 128 * 24)
+0x14  int     base_ptr_B      = 0x0206A8F4
```

| Group | Base VA       | Cell    | Stride | Format                                             | Codepoints                                       |
| ----- | ------------- | ------- | ------ | -------------------------------------------------- | ------------------------------------------------ |
| A     | `0x0206A276`  | 6×12    | 12 B   | 1bpp packed, 1 byte/row, MSB-first, top 6 bits     | half-width kana + ASCII (single-byte 0x10..0x8F + pages 0x90/0x91) |
| B     | `0x0206A8F4`  | 12×12   | 24 B   | 1bpp packed, 2 bytes/row big-endian, top 12 bits, bit cursor resets per row | full-width kana + kanji (pages 0x92..0x9F)       |

The renderer's per-byte branch:

```c
if (bVar2 < 0x90)              // 0x10..0x8F → group-A cell at base_A + (b-0x10)*12
if (bVar2 < 0x92)              // 0x90/0x91  → group-A page lead, page_idx = (b+0x70) & 0xFF
else                           // 0x92..0xFF → group-B page lead, page_idx = (b+0x6E) & 0xFF
```

Single-byte `0xCC` and 2-byte `0x90.0xCC` therefore reference the **same**
group-A address — they're aliases. Pages `0xA0..0xFF` are valid 2-byte leads
but index group-B page slots 14+, which point past the loaded font region.
Bytes captured by breakpoint hooks in those ranges are non-text frames.

**Tools**: [`src/dump_dialog_font.py`](src/dump_dialog_font.py) renders both
groups as PNG sheets straight from a 4MB main-RAM dump.

---

## Script decoder rules (validated against on-screen captures)

[`src/script_decoder.py`](src/script_decoder.py) implements the canonical
walk over **renderer-input** bytes (post-translator). Both
[`src/decode_script.py`](src/decode_script.py) (full corpus) and
[`src/compare_paired_samples.py`](src/compare_paired_samples.py) (paired RAM +
VRAM ground truth) consume it. All rules below are confirmed by ghidra
disassembly of `Translate_Script_To_TileIndices` (`0x02029CB4`) and
`FUN_0202603C` (`0x0202603C`), and verified against on-screen text from
13/13 paired captures.

### Sticky page state (the core rule)

The renderer initializes its page base `iStack_30` from `DAT_02026610+8`
(Group A base) once at function entry, then walks the byte stream. **Lead
bytes update the state but emit nothing**; subsequent glyph bytes render
through the current page until another lead arrives. This is the single
biggest thing the decoder must get right:

```
default page at message entry  =  0x90  (Group A page 0)

byte 0x90 / 0x91  →  set page = b (Group A pages 0 / 1)               ; emits nothing
byte 0x92..0xFF   →  set page = b (Group B pages 0..0x6D)             ; emits nothing
byte 0x10..0x8F   →  render glyph from user_encoding["{page}.{cell}"]  ; emits one char
                    (page sticks until another lead overrides it)
```

There is **no** single-byte fallback — every glyph byte uses the current
sticky page. An earlier decoder version assumed bare bytes mapped to the
`0x90` page directly; that's only true at message entry. After any `0x9X`
lead, bare glyph bytes inherit that page.

### Per-byte behaviour

| Byte range                | Behaviour                                                                                                                    |
| ------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `0x00`                    | EOM (renderer checks `bVar2 == 0` at top of every loop iteration)                                                            |
| `0x01..0x05`              | Translator commands that consume **1** parameter byte (cases 1–5). `0x01 NN` is the speaker name lookup; `0x02/0x03 NN` are value substitutions; `0x05 NN` is string-table lookup. The decoder skips both bytes — the expansion content is not in the byte stream. |
| `0x06`                    | Ranked-name pick (no parameter)                                                                                              |
| `0x07`, `0x08`            | 1-byte pass-through                                                                                                          |
| `0x09 NN`, `0x0B NN`      | 2-byte CMD pass-through (consumes 1 param)                                                                                   |
| `0x0A`, `0x0D`            | Line feed (renderer cases `10` and `0xD` jump to `LAB_02026214`)                                                             |
| `0x0C`, `0x0E`, `0x0F`    | Reserved / passthrough                                                                                                       |
| `0x10..0x8F`              | Glyph byte, rendered through current sticky page. `0x16` is **not** a line break.                                            |
| `0x90 / 0x91`             | Group-A page lead (pages 0 / 1)                                                                                              |
| `0x92..0x9F`              | Group-B page lead, pages `0x00..0x0D` (the dialog text range covered by `user_encoding.tsv`)                                 |
| `0xA0..0xFF`              | Group-B page lead, pages `0x0E..0x6D` — valid renderer pages but **not mapped** in `user_encoding.tsv`. Resolves with `[oor:NNCC]` and tracked as `n_out_of_range`. In practice never appears inside real dialog (494 occurrences across 255 non-dialog frames). |

### Encoding loader and noise classification

`load_encoding(path)` returns `(primary, alternates, states, noise)`:

- `primary` — `{code: char}` mappings.
- `alternates` — `{code: (kana_form, kata_form)}` for entries annotated
  `X or Y`. Resolved via `pick_variant(prev_visible_char)`.
- `states` — `{code: (state1_form, state0_form)}` for entries annotated
  `[state=N]`. Used by paren-mode rendering: `0x90.0x1d` at line-start opens
  state-0 paren mode (`（`), state-dependent codes inside render their state-0
  form, `0x90.0x1e` closes (`）`).
- `noise` — set of codes explicitly marked `[noise]`/`[unused]`/`[pad/noise]`
  in `user_encoding.tsv` (662 cells). Decoder counts these as
  `n_out_of_range` rather than `n_missing` — known non-text cells aren't
  decoder failures.

`[empty space]` markers in `user_encoding.tsv` render as a literal space
(cells like `0x92.0x10` are intentionally blank).

### What the decoder does NOT do (and why)

- **It does not expand `0x01 NN` into the speaker name.** The name lives in a
  runtime buffer (`DAT_0202a140/144/148`) that's only populated when the
  dialog system is set up — there's no static name table. To recover names,
  either instrument the runtime or build a speaker-ID → name map from
  gameplay capture.
- **It does not strip `CMD_NN(...)` / `META_NN(...)` capture-tool tokens.**
  Those are pattern-based heuristic groupings of glyph bytes (`0x11`, `0x15`,
  `0x57`, `0x66`, `0x80`...) — not real preprocessor commands. The renderer
  renders them as glyphs at the current page. An experiment that stripped
  them broke real dialog (msg #6 `ああ？映画…` → `あテ映画…`) and was
  rolled back.

### Clean filter (decoded_script_clean.tsv)

`decode_script.py` writes a noise-filtered TSV. The filter is **structural**
(scans the byte stream) rather than glyph-count-based — short real dialog
like `おはよ。` (4 chars) would fail any `≥N glyphs` rule:

> Walk the first 16 bytes, correctly skipping translator CMD parameter
> bytes so a `04 00` doesn't get mistaken for EOM. Count how many bytes
> fall in the page-lead range `0x90..0xFF`. Keep the message if **≥2**
> leads appear in that window.

Why ≥2 leads:
- Real dialog requires page switches (the default Group A page only
  contains ASCII-style glyphs, so any actual Japanese needs a `0x92..0x9F`
  lead). Even the shortest real dialog like `おはよ。` has 2 leads in its
  first 8 bytes (`01 73 92 15 43 59 94 80 00`).
- Noise/UI frames either have no leads (pure `0x10..0x8F` ASCII garbage)
  or a single lead followed by EOM (e.g. `B船` = `05 11 42 01 16 03 08 9d
  16 00`, only one lead).
- Tested on 31 known noise frames + 15 known real dialog: 31/31 noise
  rejected, 15/15 real dialog kept (including edge cases like `元気ー？`,
  `おはよ。`, `..。fえっ？…`).

Result: ~500 dialog messages out of 12,220 captured frames. The remaining
~11,700 are non-dialog control frames captured by the breakpoint hook in
non-dialog moments.

### Static script extraction (full menu + dialog corpus)

The runtime breakpoint capture (`script_messages.tsv`) only covers the 64KB
RAM window `0x020c0000..0x020d0000` that was active during the recording
session. **The complete script — menus, item names, character names,
system prompts, and unsampled dialog — lives statically inside the ARM9
binary** at ROM `0x000C4000+` (and a broader text region at
`~0x00078000..0x000F0000`).

[`src/extract_static_strings.py`](src/extract_static_strings.py) walks the
entire ARM9, splits on `0x00` boundaries (correctly skipping CMD param
`0x00`s so it doesn't slice through messages mid-command), and runs the
same validated decoder over every chunk. Apply the same structural filter
afterward to get the cleanly-decoded subset.

| Source                              | Glyph-coverage | Cleanly-decoded strings |
| ----------------------------------- | -------------- | ----------------------- |
| Runtime breakpoint capture (64 KB)  | 100% on hits   | ~500 dialog messages    |
| Full ARM9 static walk (~860 KB)     | 100% on hits   | **~7,700 strings**      |

Sample of static-extracted content shows the breadth: short button
labels (`パス`), character-name table entries (`章司`, `シン`, `先輩`,
`ハチ`, `京助`), system messages (`「おしやれ」でリツプカラーの変更が
可能となる。`), tutorial text, schedule/menu prompts (`シフト変更するの？
どう変更しよっか？`), shop/item descriptions, save messages, and full
dialog scenes that the breakpoint never caught.

---

## Final coverage stats (script decoder, 12,220-frame corpus)

| Metric                                  | Result                  |
| --------------------------------------- | ----------------------- |
| Glyph-token coverage (in-range tokens)  | **100.0%** (22,532 / 22,532) |
| Messages with text, fully resolved      | **6,320**               |
| Out-of-range bytes ignored as non-text  | 501 (Group B pages 0x0E+ + known-noise cells) |
| Paired sample matches (ground truth)    | **13 / 13** (sample_10 fixed via decode-aware prev-msg-bounds) |
| `decoded_script_clean.tsv` (post-filter)| ~500 messages (real dialog only, structural filter: ≥2 page leads in first 16 bytes) |

The non-fully-resolved messages have **no text content** — they are empty,
pure-CMD, or pure-OOR frames captured by the breakpoint hook in non-dialog
moments (UI updates, scene transitions). They are not translatable content.

The translation working file is `decoded_script_clean.tsv` (structural
filter), or for a less-strict cut you can derive your own from
`decoded_script.tsv` by filtering on `n_resolved > 0`.

---

## Encoding-fix audit and confirmed misclassifications

After the decoder was finalized, two audit passes were run over
`user_encoding.tsv` to find misclassified glyph mappings. Both used
[`src/find_misclassified_glyphs.py`](src/find_misclassified_glyphs.py) and
[`src/scan_suspect_kanji.py`](src/scan_suspect_kanji.py) to identify cells
producing characters that never form real Japanese words in the corpus
contexts where they appear.

### Confirmed and fixed (4 cells)

| Cell        | Was   | Fixed to | Evidence                                                       | Hits |
| ----------- | ----- | -------- | -------------------------------------------------------------- | ---- |
| `0x94.0x58` | 曰    | 日       | `今曰→今日`, `曰本→日本`, `曰焼→日焼`, `曰曜曰→日曜日`           | 424  |
| `0x92.0x47` | は    | ほ       | `はんと→ほんと`, `はしい→ほしい`                                  | 77   |
| `0x92.0x3e` | ば    | ぱ       | `やっばり→やっぱり` (handakuten/dakuten visual confusion)         | 84   |
| `0x92.0x42` | ば    | ぽ       | `っばい→っぽい`                                                   | 10   |

After fixes: 0 residual occurrences of any of the typo forms in the
regenerated clean corpus.

### Audited and left as-is (other suspect cells the user verified)

These cells were flagged as suspicious by either the user's transcription
tool or the kanji-context scanner, but corpus-context analysis confirmed
the existing mapping is correct. Source: per-cell context dump in
[`translation_data/uncertain_cells_contexts.txt`](translation_data/uncertain_cells_contexts.txt).

| Cell        | Char | Typical contexts (corpus-confirmed)                     |
| ----------- | ---- | ------------------------------------------------------- |
| `0x94.0x1b` | 選   | 選ぶ, 選択, 選んで - 39 hits                             |
| `0x95.0x6a` | 縄   | 沖縄 (Okinawa)                                           |
| `0x95.0x6e` | 聞   | 聞く / 新聞 - 65 hits                                    |
| `0x96.0x17` | 溢   | ~れる ("overflow")                                       |
| `0x96.0x5b` | 暮   | 暮らす, 一人暮らし - 5 hits (user said this was the hardest to identify) |
| `0x99.0x86` | 整   | 整える                                                   |
| `0x9b.0x1b` | 貰   | 貰う ("receive") - 4 hits                                |
| `0x9b.0x2f` | 遽   | 急遽 ("urgent")                                          |
| `0x9b.0x33` | 袈   | 大袈裟 ("exaggerated")                                   |
| `0x9b.0x49` | 噂   | 噂 ("rumor")                                             |
| `0x9b.0x6a` | 唇   | 唇 (lips) - 3 hits                                       |
| `0x9c.0x71` | 箸   | お箸 ("chopsticks")                                      |
| `0x9d.0x12` | 網   | 放送網 ("broadcasting network"), 鉄条網 ("barbed wire") |
| `0x9c.0x1b` | 璋   | NAME context only (`朴 璋美 小松 奈々` cast credits) - left as low-confidence; verifying requires playthrough |

### Comprehensive kanji audit (1,043 cells with corpus hits)

The [`src/scan_suspect_kanji.py`](src/scan_suspect_kanji.py) tool scored
every kanji-mapped cell on whether its corpus contexts include
neighboring hiragana, particles, verb endings, or other kanji (the
morphological signals that surround real-Japanese kanji usage). Of 1,043
cells with at least one hit:

- **3 cells** flagged HIGH suspicion: all in cast-credit name lists
  (`朴`/`蓮`/`巧` — confirmed correct, just standalone names).
- **0 cells** flagged MEDIUM.
- **1 cell** flagged LOW: `0x94.0x38 = 円` (currency yen), false positive
  because 円 follows Western digits (`3000円`) which the scorer doesn't
  count as Japanese morphology.

Result: **kanji mappings are clean**. The 110 kanji-mapped cells with
zero corpus hits don't affect translation (they don't appear in any
text we extract).

---

## Script relocation patch — full design and findings

This section documents the structural translation patch that ships
the full English script as a relocated bytecode region. Section is
organized: rejected approaches, working approach, hardware-compat
analysis, runtime-vs-static-translation rationale, key Ghidra finds.

### Rejected approach 1: in-place injection + LLM shortener

The first approach tried to encode each English message into the same
byte slot the original Japanese occupied, then run an LLM-driven
shortener for everything that overflowed. Rejected for two reasons:

1. **92 % overflow rate** (5,249 of 5,704 messages over budget by
   avg 21.7 bytes). The original slots are sized for the exact
   Japanese text — natural English is fundamentally larger.
2. **Compromised quality**. After 3 retries with progressively
   stronger constraints, the shortener produced lines like
   `"Anyone up for a game of Seven-Seven-Seven~!"` →  `"Up 777~!"`
   and `"How about you give it a try?"` → `"Try it?"`. Even on
   "FITS" rows, ~30 % of compressions destroyed register and meaning.

### Rejected approach 2: static patching of literal-pool entries

Once we committed to relocation (re-emit the full script in English
into RAM 0x02300000), the next idea was to walk ARM9 looking for
4-byte literals whose value falls in the original script range
[0x020658A0, 0x020EADF9), and rewrite each to point at the relocated
copy. Three filtering modes were tried, all unworkable:

| Mode | What it patches | Result |
| --- | --- | --- |
| `all-aligned` (928 patches) | Every 4-aligned in-range word | Crashes at boot. ~230 of the 928 are ARM instruction encodings whose third byte happens to be 0x02 — patching them rewrites code. |
| `lp+neighbor` (698 patches) | LDR-PC-relative literal targets + clusters of consecutive in-range words | Boots, freezes ~75 s in (hardware busy-wait at 0x020060D0). Some patched word was a non-script pointer in a runtime data table. |
| `lp-only` (82 patches) | Only confirmed LDR-PC-relative literal targets | Crashes on first dialog (`bx 3` undefined opcode). One of the 82 was a function pointer in a vtable, redirected into relocated bytecode. |
| `msg-only` (121 patches) | Only literals whose value is exactly a known message ram_va | Crashes just before reaching Hachi opening narration. The same literals are *also* used by non-`Script_Launch` consumers (e.g. as `char*` strings in the schedule renderer `FUN_02037D24`). Half-redirected use cases create inconsistent state. |

**Root cause of every static-patching failure**: the same numeric value
(a script-region address) is used for many semantically different
purposes throughout ARM9 — message starts passed to `Script_Launch`,
character pointers passed to byte-copy loops, base addresses for
indirect tables, and incidental instruction-byte coincidences. There is
no static signature that distinguishes "this 4-byte word should be
treated as a script pointer when ARM9 dereferences it" from "this 4-byte
word should be treated as a function pointer / char\* / data".

Concrete evidence (msg-only mode):

- The 4 patches in the literal pool of `FUN_02037D24` (schedule
  renderer): one of them is reached via the function's `case 5..8`
  switch arms which assign `pcVar19 = DAT_xxx` and then byte-copy
  bytes at that address into a buffer. The byte-copy works fine
  against either Japanese or English, but other entries in the same
  pool are passed to `Translate_Script_To_TileIndices` *or* used as
  base pointers for `*(DAT_xxx + 0x10)` indirections that depend
  on *original* RAM layout.
- 0x02076AC4 (Hachi opening narration) has **zero static references in
  ARM9 code**. The game must reach it via a runtime-computed path
  (likely a pointer table read from RAM, written by some other
  function we haven't traced). No literal-pool patch can redirect it.
- The script region itself (0x020658A0..0x020EADF9) is **not pure
  bytecode** — at least one location (0x0207FD58) is a sub-table
  whose contents are themselves pointers into the script region.
  Treating the whole region as "messages plus inter-message control
  bytes" misses these embedded sub-tables.

### Working approach: runtime translation in the Script_Launch hook

We don't patch ARM9 at all. Instead, we hook `Script_Launch`
(`FUN_0203FFE8`) — the single gateway through which every dialog
script enters the parser — and translate r0 (the script-pointer
argument) at the entry point:

```text
hook (one-time init on first call):
  load /sou/script_en.bin    -> RAM 0x02300000  (relocated bytecode)
  load /sou/script_remap.bin -> RAM 0x02xxxxxx  (45 KB sorted (old, new) pairs)

hook (every call):
  if REGION_START <= r0 < REGION_END:
    binary-search remap; if hit, r0 := remap[r0]
  replay original `push {r4, r5, r6, lr}`
  bx Script_Launch + 4
```

Why this works where static patching failed:

- **Function pointers, char\* strings, vtables, sub-tables, and
  incidental instruction-byte coincidences are all completely
  untouched** — the static class of bug disappears.
- **Runtime-computed script pointers** (the path to Hachi narration)
  also get translated, because they end up in r0 as the
  `Script_Launch` arg regardless of how they were computed.
- **Mixed in-region uses are unaffected**: code that uses a message
  address as a `char*` reads original Japanese bytes; code that
  passes the same address to `Script_Launch` gets the relocated
  English. Both work without conflict.

The cost is a small runtime overhead (one bounds check + ~14
binary-search comparisons per dialog launch — single-digit
microseconds, imperceptible in normal play).

The remap table contains only the 5,704 message-start mappings
(45 KB), not byte-by-byte mapping. This matches what
`Script_Launch` is ever called with in practice — a script entry
point, never a mid-message byte. The hook returns r0 unchanged for
in-range values that miss the lookup, so any unexpected mid-message
or sub-script call falls through to original-region bytes.

### Why the hook must be triggered from Script_Launch (not at boot)

An earlier design hooked the `_entry_arm9` indirect call through
`DAT_02000934`, replacing it with a hook that does the FS load
before tail-calling the original target. Confirmed empirically with
diagnostic ROMs:

- Minimal hook at this site (just `bx GAME_MAIN`, no FS work) — works.
- Hook at this site that calls `NitroFS_OpenReadAlloc` — crashes
  immediately. The cart filesystem isn't initialized yet at the
  start of `_entry_arm9` (FS init happens inside `GameMain_Entry`'s
  early calls).

Hooking `Script_Launch` instead is safe: by the time any dialog
script can launch, the game has fully booted, the heap is up,
NitroFS is up, and the renderer is up.

### Hook placement details

- Hook stub installed at ARM9 ROM 0x00077AC4 (RAM 0x02073AC4),
  inside a 1.3 KB confirmed-zero free region we verified at boot.
- Replacement instruction: `Script_Launch[0]` (`push {r4,r5,r6,lr}`,
  encoded 0xE92D4070) is overwritten with `B 0x02073AC4` (encoded
  0xEA00CEB5). The hook chains back to `Script_Launch + 4` after
  re-emitting the displaced push.
- Original game-main entry at 0x02000BA4 is not touched.
- 0 bytes in the encrypted secure area (ROM 0x4000..0x8000) are
  modified — no Blowfish re-encryption needed; standard ndspy
  rebuild produces a hardware-bootable ROM.

### Nitro SDK FS API used by the hook

Renamed and documented in the Ghidra database:

| Function | Address | Role |
| --- | --- | --- |
| `NitroFS_OpenReadAlloc` | 0x0201BF24 | One-shot open + alloc + read + close. Returns malloc'd buffer. |
| `NitroFS_InitHandle` | 0x02008FDC | Zero a 72-byte file handle |
| `NitroFS_OpenByName` | 0x020092BC | Open file by path; case-insensitive |
| `NitroFS_Seek` | 0x02009458 | Seek (whence 0=SET, 1=CUR, 2=END) |
| `NitroFS_Read` | 0x02009448 | Read N bytes; thunks through `DAT_02009454` |
| `NitroFS_Close` | 0x02009304 | Close handle |
| `Mem_Alloc` | 0x0201C100 | Heap allocator |
| `Mem_Free` | 0x0201C120 | Heap free |

The hook uses the high-level `NitroFS_OpenReadAlloc(path, offset,
size, _)` plus `Mem_Free` — same pattern the game itself uses for
its 36 NitroFS files (e.g. `BMP/CHARA.R00`).

### Script_Launch identification

`Script_Launch` (`FUN_0203FFE8`, named in Ghidra) is the single
gateway for dialog script execution. Discovered via the
`Dialogue_Script_Parser` decompilation:

```c
pcVar10 = *(char **)(DAT_02041330 + 4);  // load script cursor
... dispatch on opcodes ...
*(char **)(DAT_02041330 + 4) = pcVar10;  // save cursor
```

`DAT_02041330` is a literal pool entry holding 0x021BE358 — the
`script_state` struct in BSS. Field layout:

| Offset | Field |
| --- | --- |
| +0x00 | wait/timer counter |
| +0x04 | char* current_cursor (advances each frame) |
| +0x08 | char* current_script_base |
| +0x0C | char* next_script (queued; parser starts when cursor==0) |
| +0x10 | uint flags (bits 0x100000, 0x400000, 0x40000, etc.) |
| +0x14 | char* trigger_script (one-shot) |

`Script_Launch(script_ptr, mode)` is the only function that writes
the cursor (script_state + 4). Found by searching xrefs to that
field. 12 direct callers in ARM9 code; many more callers via the
wrappers `FUN_02042D0C`, `FUN_020405E4`, `FUN_0204492C`.

### Halfwidth font confirmed available for English

The dialog renderer already uses **8x16 halfwidth glyphs for Group
A page 0** — the page our `0x90` lead selects. ASCII letters fit
in 8 pixels; the 256-pixel screen accommodates ~32 chars per line.
No font work needed for the patch. The `0x90` page contains both
ASCII letters (0x20-0x7F) and halfwidth katakana (0x10-0x1F,
0x80-0x8F) sharing the same 8-wide cell grid.

### Hardware compatibility (real DS / 3DS via TWiLight Menu++)

All four hardware risks check out clean:

| Check | Result |
| --- | --- |
| Patches in encrypted secure area (ROM 0x4000..0x8000) | 0 — no Blowfish re-encryption needed |
| ROM headroom for ARM9 in-place extension | 136 bytes — too small, but we don't extend |
| Cart capacity remaining | 25.67 MB free in 64 MB cart |
| Free space for boot-hook stub | 1300 bytes confirmed zero at ROM 0x77AC1 |

ROM is rebuilt via `ndspy` (recomputes header CRC and logo CRC
automatically). NitroFS additions are standard. This is the same
playbook used by Tales of Hearts/Innocence and Suzumiya Haruhi DS
fan-translation patches, all of which run on real hardware and
3DS via TWiLight Menu++.

---

## Hook implementation — final design

After three iterations (each with diagnostic ROMs and RAM dumps), the
working hook design is **autoload-extension + runtime translation**.

### Why naïve approaches all failed

| Attempt | Idea | Outcome |
| --- | --- | --- |
| 1 | Hook from `_entry_arm9` indirect call (`DAT_02000934`) — load files at boot, then patch all 928 ARM9 literals | NitroFS isn't initialised that early; FS calls crash immediately. Confirmed empirically with diagnostic ROMs E/F/G — even a single `NitroFS_OpenReadAlloc(...)` call kills boot. |
| 2 | Hook `Script_Launch[0]` instead (FS guaranteed up by then), but install the hook bytes in the "1.3 KB free zone" at ROM 0x00077AC1 (RAM 0x02073AC4) | RAM dump at the crash showed our hook bytes were NOT at 0x02073AC4 — overwritten with zeros (and a stray 0x27 at byte 0). The "free zone" is actually a **runtime data buffer**: it holds a 12-entry × 144-byte resource array based at `0x02073AC8`, used by `FUN_0202B9D0` and ten sibling functions (the BMP/CHARA.R00 loader and friends). Game zeros it at boot. |
| 3 | Static literal-pool patches (msg-only / lp-only / lp+neighbor) | Crashes at boot or in `cdpcc` undefined opcode. We can't statically distinguish "script pointer" from "function pointer / char\* / data table base" — same numeric value is used for many semantically different purposes throughout ARM9. |

### Working design

```
1. Extend ARM9 image by 436 bytes:
   - Insert 424 bytes of hook init-data at ARM9+0xEC160 (where the original
     autoload list started)
   - Append a new autoload list (3 entries × 12 bytes = 36 bytes) right
     after the inserted hook init-data
   - New ARM9 size: 0xEC178 -> 0xEC32C

2. Update the autoload table at RAM 0x02000B68:
   - +0x00 (list_start): 0x020EC160 -> 0x020EC308
   - +0x04 (list_end):   0x020EC178 -> 0x020EC32C
   - Other fields unchanged

3. New autoload entry: { dest = 0x023C0000, size = 0x1A8, bss = 0 }
   - 0x023C0000 is past BSS_end (0x021C2180), in the heap region
   - Survives the BSS clear that runs after autoload

4. At boot the BIOS / FUN_020009FC walks the 3 autoload entries:
   - Entry 0: copy 0x300 bytes from 0x020EBE00 -> ITCM 0x01FF8000 (unchanged)
   - Entry 1: copy 0x60 bytes from 0x020EC100 -> 0x027E0000 (unchanged)
   - Entry 2: copy 0x1A8 bytes from 0x020EC160 -> 0x023C0000 (our hook)

5. Patch Script_Launch[0] (RAM 0x0203FFE8) with `B 0x023C0000`
   (encoded: 0xEA0E0004). Every dialog launch now passes through our hook.
```

### Hook behaviour at runtime

```
hook (entered via B 0x023C0000 from Script_Launch[0]):
  Phase 1 (one-time init):
    if flag == 0:
      NitroFS_OpenReadAlloc("/sou/script_en.bin",   0, size, 0)
        -> memcpy buffer to 0x02300000 (relocated English bytecode)
        -> Mem_Free(buffer)
      NitroFS_OpenReadAlloc("/sou/script_remap.bin", 0, size, 0)
        -> memcpy buffer to 0x023B0000 (sorted (old, new) pairs)
        -> Mem_Free(buffer)
      flag := 1

  Phase 2 (every call):
    if r0 in [REGION_START, REGION_END):
      binary-search remap at 0x023B0000 for r0
      if hit: r0 := entry.new_va

  Phase 3 (every call):
    push {r4, r5, r6, lr}    @ replay overwritten Script_Launch[0]
    bx Script_Launch + 4     @ continue normal Script_Launch logic
```

### Remap table format and the "missed-addresses" gotcha

`/sou/script_remap.bin` format (binary, little-endian):

```
+0x00:  u32 count
+0x04:  count × 8 bytes — sorted (old_va: u32, new_va: u32) pairs
```

**Critical lesson learned from RAM dumps**: an early version of the
remap contained only the 5,704 message-start addresses from
`static_strings_clean.tsv`. With that remap, the game still rendered
all-Japanese — because the actual Script_Launch r0 values include
script-region addresses like `0x020CEE2C` whose first byte is `0x11`
(case 0x11 = scene-control opcode), not a glyph stream. The
static-strings extractor doesn't classify those as messages, so they
weren't in the remap.

Fix: when building the remap, also scan ARM9 for **every 4-byte literal-
pool word in the script range [0x020658A0, 0x020EADF9)** and add each
distinct value to the remap (using the byte-level remap to compute
new_va). This expanded the remap from 5,704 to **6,176 entries** and
covers the 472 control-opcode entry points the extraction missed.

### Complete RAM map of the running patched game

| RAM range | Contents | Source |
| --- | --- | --- |
| 0x02000000..0x020EC32C | Patched ARM9 image (extended by 436 b for autoload entry) | cart 0x4000..0xF032C, BIOS-loaded |
| 0x020EBE00..0x020EC100 | Autoload entry 0 init-data (ITCM module) | unchanged |
| 0x020EC100..0x020EC160 | Autoload entry 1 init-data | unchanged |
| 0x020EC160..0x020EC308 | Autoload entry 2 init-data = OUR HOOK BYTES | new |
| 0x020EC308..0x020EC32C | New 3-entry autoload list (36 b) | new |
| 0x020EBE00..0x021C2180 | BSS (zeroed at boot — clears the autoload init-data above) | unchanged |
| 0x01FF8000..0x01FF8300 | ITCM module (autoload entry 0 destination) | unchanged |
| 0x027E0000..0x027E0080 | Some runtime table (autoload entry 1 destination) | unchanged |
| **0x02300000..0x023A2F0C** | **Relocated English script bytecode** (~667 KB) | NitroFS `/sou/script_en.bin` |
| **0x023B0000..0x023BB244** | **Sorted (old_va, new_va) remap** (45 KB, 6,176 entries) | NitroFS `/sou/script_remap.bin` |
| **0x023C0000..0x023C01A8** | **Hook code** (424 bytes) | autoload entry 2 destination |

### Hook stub layout (`translation_data/boot_hook.bin`, 424 bytes)

| Offset | Bytes | Disassembly |
| --- | --- | --- |
| 0x000..0x00C | `60 c1 9f e5 00 c0 dc e5 00 00 5c e3 2a 00 00 1a` | `ldr ip, [pc, #0x160]; ldrb ip, [ip]; cmp ip, #0; bne phase2` (= flag check) |
| 0x010..0x05F | Phase 1: load `/sou/script_en.bin` -> 0x02300000 (alloc / blx open / memcpy / free) | |
| 0x060..0x0AF | Phase 1 cont.: load `/sou/script_remap.bin` -> 0x023B0000 | |
| 0x0B0..0x0B3 | `pop {r0,r1,r2,r3,r4,r5,r6,r7,lr}` (restore caller args after init) | |
| 0x0B4..0x0F3 | Phase 2: bounds check r0 in script range, then binary-search remap | |
| 0x0F4..0x12C | Binary-search loop body, found-handler, end-handler | |
| 0x12C..0x130 | `push {r4,r5,r6,lr}` (replay overwritten Script_Launch[0]) | |
| 0x130..0x138 | `ldr ip, =Script_Launch+4; bx ip` (chain to Script_Launch body) | |
| 0x138..0x13C | Flag byte (0x00 init; written 0x01 by phase 1) + 3-byte align padding | |
| 0x13C..0x14F | Filename "/sou/script_en.bin\0" + align | |
| 0x150..0x167 | Filename "/sou/script_remap.bin\0" + align | |
| 0x168..0x1A7 | Literal pool (flag_addr, REGION_START, REGION_END, NitroFS_OpenReadAlloc, Mem_Free, etc.) | |

### Ghidra renamings & key addresses (this session)

| Address | Original | New name | Role |
| --- | --- | --- | --- |
| 0x020409D0 | FUN_020409D0 | `Dialogue_Script_Parser` | Frame-tick parser; reads cursor at script_state[+4] |
| 0x0203FFE8 | FUN_0203FFE8 | `Script_Launch` | Single gateway: writes script_state[+4] cursor |
| 0x021BE358 | DAT_021BE358 | `script_state` | Parser state struct (counter / cursor / base / next / flags / trigger) |
| 0x02000B68 | DAT_02000B68 | (autoload table) | List bounds + BSS bounds + decompressor flag + magic 0xDEC00621 |
| 0x020009FC | FUN_020009FC | (autoload walker) | Reads autoload list, copies init-data to entry destinations, BSS-clears each |
| 0x02000950 | FUN_02000950 | (BLZ decompressor) | Backward-LZ; called with 0 (= no-op) for this game |
| 0x02000800 | _entry_arm9 | (entry) | ARM9 entry point; autoload then BSS clear then game-main |
| 0x02000BA4 | (none) | `GameMain_Entry` | Game main; renamed during investigation |
| 0x0203FC54 | FUN_0203FC54 | (returns 0) | Stub — Script_Launch's only "side-call" beyond state setup |
| 0x0201BF24 | FUN_0201BF24 | `NitroFS_OpenReadAlloc` | High-level: alloc + open + seek + read + close; returns malloc'd buffer |
| 0x02008FDC | FUN_02008FDC | `NitroFS_InitHandle` | Zero a 72-byte file handle |
| 0x020092BC | FUN_020092BC | `NitroFS_OpenByName` | Open file by path (case-insensitive vs FNT) |
| 0x02009458 | FUN_02009458 | `NitroFS_Seek` | Seek (whence: 0=SET, 1=CUR, 2=END) |
| 0x02009448 | FUN_02009448 | `NitroFS_Read` | Read N bytes; thunks via DAT_02009454 |
| 0x02009304 | FUN_02009304 | `NitroFS_Close` | Close file handle |
| 0x020091C4 | FUN_020091C4 | `NitroFS_FindFile` | Internal name->id lookup |
| 0x02008AB8 | FUN_02008AB8 | `NitroFS_Ioctl` | Cmd codes: 6=open, 8=close |
| 0x0201C100 | FUN_0201C100 | `Mem_Alloc` | Heap alloc |
| 0x0201C120 | FUN_0201C120 | `Mem_Free` | Heap free |

### Memory regions used by game runtime that aren't free space (gotchas)

| RAM range | What's there | Discovered via |
| --- | --- | --- |
| 0x02073AC8..0x02074188 | 12-entry × 144-byte resource buffer (BMP/CHARA loader array). 11 ARM9 literals reference it. | `pbVar4 = (byte *)(param_1 * 0x90 + DAT_0202BAF4)` in FUN_0202B9D0; verified by RAM-dump zero-state |
| 0x023C023B (offset +0x23B from our hook base) | An ARM9 literal points here — but it's outside our 424-byte hook so it's incidental | static scan |
| 0x023C0030 (offset +0x30 inside our hook) | An ARM9 literal points here — would be a problem if the game code that reads this runs before our hook is invoked. Not yet observed to cause issues; possibly a stale literal | static scan |

### Build & verification pipeline

| Tool | Role | Output |
| --- | --- | --- |
| `src/wrap_english_lines.py` | Word-wrap English at 30 chars per line | `translation_data/translated_wrapped.tsv` |
| `src/relocate_script.py` | Re-emit script with English; build byte-level + sparse remaps | `translation_data/script_en.bin`, `script_en_remap.bin` (byte-level), `script_msg_remap.bin` (sparse, with ARM9 literals included) |
| `src/build_boot_hook.py` | Assemble the 424-byte hook via Keystone | `translation_data/boot_hook.bin`, `translation_data/script_launch_replacement.bin` |
| `src/build_patched_rom.py` | Extend ARM9 with new autoload entry + insert hook init-data + add NitroFS files | `roms/YNAJA4_00_patched.nds` |
| `src/verify_patched_rom.py` | 19 static checks: hook bytes match, autoload table entries correct, both NitroFS files reachable, hook literal pool embeds expected constants, header CRC valid | exit 0 / non-zero |

### Diagnostic ROMs built during investigation

| File | What's in it | Purpose |
| --- | --- | --- |
| `roms/YNAJA4_00_test_a_baseline.nds` | Original ROM round-tripped through ndspy (no patches) | Verify ndspy save round-trip |
| `roms/YNAJA4_00_test_b_filemanual.nds` | + script_en.bin in NitroFS, no ARM9 changes | Verify file insertion |
| `roms/YNAJA4_00_test_c_hookonly.nds` | DAT_02000934-redirect hook + file | Test boot-time hook (failed: FS not ready) |
| `roms/YNAJA4_00_test_d_minimalhook.nds` | Minimal `bx GAME_MAIN` boot hook | Confirm redirect mechanism is OK |
| `roms/YNAJA4_00_test_e_open_only.nds` | Boot hook calls NitroFS_OpenReadAlloc and discards result | Pinpoint that NitroFS calls themselves are unsafe at this site |
| `roms/YNAJA4_00_test_f_short_copy.nds` | + 16-byte short copy from buffer | Same |
| `roms/YNAJA4_00_test_g_short_copy_free.nds` | + Mem_Free | Same |
| `roms/YNAJA4_00_test_h_hookonly_jp.nds` | Script_Launch hook, no pointer patches | Confirms hook + file-load are sound; game runs in Japanese |
| `roms/YNAJA4_00_test_i_lponly.nds` | Static msg-only patches (82) | Crashes at first dialog: `bx 3` undefined opcode (function pointer corrupted) |
| `roms/YNAJA4_00_test_j_msgonly.nds` | Static msg-only patches (121) | Crashes at Hachi narration; same diagnosis |

### Outstanding follow-ups

1. **Some Script_Launch addresses still missed**: the 6,176-entry remap covers all ARM9 literal-pool references plus all extracted message starts, but if any game code computes a script-region address at runtime (e.g., from a data table that's read before our hook gets to translate it), those won't translate. We'd need a more comprehensive scan or a different approach (byte-level remap, possibly in compressed form).
2. **0x023C0030 literal in ARM9 code**: a single stale reference whose semantics we haven't traced. Hasn't caused observable issues to date.
3. **Schedule / calendar text** stays Japanese — those use script-region addresses as `char*` strings (byte-copied by `FUN_02037D24` etc.), not as `Script_Launch` arguments, so our hook doesn't see them. Future work could extend translation to those renderers.
