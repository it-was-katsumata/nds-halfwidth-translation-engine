# Text Extraction Pipeline — v6

## Problem

The ARM9 script region (0x020658A0-0x020EADF9, 546KB) contains five
interleaved data types: script bytecode, text strings, pointer tables,
a 30KB 1BPP font bitmap sheet, and character name arrays. All share
overlapping byte ranges, making naive scanning produce thousands of
false positives.

## v6 Pipeline (current)

### Step 1: Discover entry points

| Source | Count | How discovered |
|--------|-------|----------------|
| Script starts | 71 | Script_Launch callers (0x02040000-0x02046000), scene dispatch DATs in Scene_Event_Dispatcher, master scene table at 0x020DDD98 |
| Pointer table targets | 611 | 17 reverse-engineered tables (job data, map locations, character names, narration, events, etc.) |
| Gameplay captures | 5,704 | Breakpoint tracing on Text_Renderer during actual gameplay (translated_clean.tsv) |

### Step 2: Walk script bytecode from 71 script starts

Uses the parser's own dispatch rules. Complete opcode table confirmed via
Ghidra decompilation of Dialogue_Script_Parser — see
[`docs/opcode_table_complete.md`](opcode_table_complete.md) for the full
table. Only opcodes 0x00 and 0x10-0x16 are handled; everything else is text.

**Critical bug fixed in v6:** Opcode 0x15 was previously treated as always
2 bytes. The default sub-case is actually a 10-byte conditional (same as
0x16 sub 0x00). This caused ~1,000 noise entries from desync.

### Step 3: Extract text at pointer/gameplay targets

Read bytes until null terminator for each of 611 + 5,704 non-script targets.

### Step 4: Decode and validate

- **Decoder**: script_decoder.py with 1,696-entry encoding table
- **Reject if**: n_out_of_range > 0 (bytes 0xA0-0xFF = junk font pages)
- **Reject if**: n_resolved < 1 (no characters decoded)

### Step 5: Quality filters

| Filter | Catches | False positive rate |
|--------|---------|-------------------|
| FSM grammar validator | Out-of-range bytes, truncated CMD | 0.00% (0/5,704) |
| resolved_ratio ≥ 0.9 (n_bytes ≥ 5) | Internal labels (1-byte-per-char) | 0.00% |
| resolved_ratio < 0.3 (n_bytes ≥ 5) | Desync garbage | ~0.1% |
| n_bytes ≤ 3 AND n_resolved < 2 | Alignment padding, single bytes | ~0.05% |

**FSM validator** enforces encoding grammar as a state machine:
- NORMAL → page select (0x90-0x9F), glyph (0x10-0x8F), CMD, newline
- IN_CMD_PARAM → consume parameter bytes, return to NORMAL
- Any byte 0xA0-0xFF → DEAD (reject)
- CMD param being 0x00 at segment end → valid (known encoding pattern)

**Removed from v4/v5:** Grammar check for consecutive page selects — these
ARE valid. The renderer sets page state without consuming the next byte.
Multiple page selects in a row just override each other.

### Step 6: Composite confidence scoring

Each entry gets a score 0-8 combining:

| Signal | Points | Source |
|--------|--------|--------|
| Gameplay confirmed | 3.0 | In translated_clean.tsv |
| Pointer table anchored | 2.0 | From known table target |
| Glyph trigram score ≥ -6.0 | 2.0 | Strong linguistic match |
| Glyph trigram score ≥ -7.5 | 1.0 | Moderate linguistic match |
| Valid resolved ratio | 1.0 | 0.3 ≤ ratio ≤ 0.9 (or short) |

**Score interpretation:**

| Confidence | Confirmed | New | Meaning |
|-----------|-----------|-----|---------|
| 6-8 | 4,134 | 0 | HIGH — gameplay + pointer + good glyph score |
| 5 | 382 | 78 | MEDIUM — pointer-anchored or strong glyph |
| 3-4 | 0 | 765 | LOW — parser walk, moderate glyph score |
| 1-2 | 0 | 1,336 | UNCERTAIN — parser walk, weak glyph score |

## Results

| Metric | Value |
|--------|-------|
| Total unique entries | 6,695 |
| Coverage of confirmed translations | 98.1% (5,594/5,704) |
| Missing (dynamic-only) | 110 |
| Confidence ≥ 5 entries | 4,594 |
| New entries needing translation | ~1,100 (confidence ≥ 3) |

## Key discoveries

### 1BPP font bitmap sheet (0x0206A276-0x02071A76)

30,720 bytes of pixel data for 2,560 glyphs (12 bytes each). Pixel values
span 0x00-0xFF, overlapping all encoding ranges. Entry-point seeding
naturally avoids this region (no pointer targets inside it).

### Opcode 0x15 bug

Previously treated as always 2 bytes. Sub-codes 0x00, 0x7A-0x7F are 2 bytes.
ALL other sub-codes trigger a 10-byte conditional with 16-bit skip at [8..9].
The bug caused the walker to desync, producing ~1,000 noise entries and
missing text hidden behind misinterpreted instructions.

### Master scene dispatch table (0x020DDD98)

56 entries mapping scene/character IDs to script addresses, indexed by
`*(short *)(game_state + 0x28)`. Discovered inside Scene_Event_Dispatcher
(FUN_0204492c). Provides 27 unique script entry points.

### Page select behavior

Page selects (0x90-0x9F) do NOT consume the next byte as a cell. They just
configure rendering state. Consecutive page selects are valid — each overrides
the previous. The old grammar filter wrongly rejected these, causing 128
false positives on real text with ♥/♪ characters.

### DeSmuME dynamic capture validation

146 text addresses captured during gameplay, 141 matched static extraction
(96.6% hit rate). 5 blind spots found:
- 4 were text VAs coincidentally aligned with table entry boundaries,
  excluded by an overzealous `table_bases` filter (fixed)
- 1 was an empty placeholder entry

### Narration rendering styles

The game uses two distinct narration rendering patterns:

**Style 1 — Pointer table narration** (182 entries via 0x02073680):
Single text stream per entry. The pipeline wraps at width 34 with 3-space
left padding and a leading newline. Translations go directly on the entry VA.

**Style 2 — Script-embedded narration** (67 pairs in 0x02074000-0x02078000):
Each narration line is split into TWO text streams processed sequentially:
- **Preamble**: newlines + CMD 0x09 (vertical positioning). NO translation.
- **Content**: the actual text. Translation goes HERE only.

Translating the preamble replaces positioning data with English text, causing
the content to render at the wrong screen position. The preamble must pass
through untranslated.

## Tools

| Tool | Purpose |
|------|---------|
| `src/extract_static_strings.py` | v6 extractor with FSM + composite scoring |
| `src/build_glyph_model.py` | Glyph-level trigram model trainer |
| `src/build_bigram_model.py` | Byte bigram model + .tbl converter |
| `tools/desmume_text_logger.lua` | DeSmuME Lua hook for dynamic text capture |
| `tools/process_desmume_log.py` | Diff dynamic vs static extraction |

## Glyph trigram model

Trained on 5,704 confirmed translations. Operates on decoded token streams
(`r:XX` single-byte glyphs, `g:XXYY` two-byte glyphs, `CMD_XX` control
bytes, `LF` newlines) rather than raw bytes. Uses interpolated trigram
backoff (λ₁=0.6 trigram, λ₂=0.3 bigram, λ₃=0.1 uniform). Produces
sharper text/noise separation than byte-level bigrams:

| | Byte bigram median | Glyph trigram median |
|---|---|---|
| Confirmed text | -7.3 | -5.2 |
| Noise | -11.6 | -7.4 |
| Gap | 4.3 | 2.2 (but tighter clusters) |

## Theoretical limits

100% static coverage is theoretically impossible — script entry points are
computed from runtime game state (scene IDs, calendar, relationships).
P-code backward slicing in Ghidra confirmed all table lookups go through
double-indirect LOAD chains requiring runtime values. The remaining 110
missing entries can only be found via dynamic capture (DeSmuME Lua hook)
or emulator automation.
