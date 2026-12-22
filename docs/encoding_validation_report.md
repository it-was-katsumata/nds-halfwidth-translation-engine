# Encoding validation report

> **Historical.** The scripts named here (`regen_encoding_pipeline.py` and what it called)
> are not in the repository. The encoding is complete; `user_encoding.tsv` is what the
> build reads, and it is edited by hand.

- Source: `translation_data/encoding_inferred.tsv` (local-only; regenerate via `python src/regen_encoding_pipeline.py`)
- Parsed entries: **1972**
- Parse issues (duplicate keys): **0**

## Script RAM scan (paired dump)

Range `0x02074000..0x020A0000` — bytes with frequency ≥8 in 0x10..0x9F not listed as **single-byte** keys in TSV:

These are **not necessarily missing glyphs**. Many are **engine opcodes** (e.g. `0x41`…`0x66` command bytes, `0x10` / `0x15` glyph prefixes, `0x7F` META, ASCII in debug strings).

| byte | count | note |
|---|--:|---|
| `0x16` | 3941 |  |
| `0x41` | 3317 | likely **CMD** (see `encoding_inferred.tsv` header) |
| `0x10` | 2287 | glyph / CMD prefix |
| `0x7F` | 1786 | META (after `0x15`) |
| `0x66` | 1744 | likely **CMD** (see `encoding_inferred.tsv` header) |
| `0x20` | 1499 | ASCII space (script/tooling noise) |
| `0x57` | 1482 | likely **CMD** (see `encoding_inferred.tsv` header) |
| `0x40` | 894 |  |
| `0x42` | 839 | likely **CMD** (see `encoding_inferred.tsv` header) |
| `0x49` | 796 |  |
| `0x56` | 708 |  |
| `0x54` | 618 |  |
| `0x45` | 555 | likely **CMD** (see `encoding_inferred.tsv` header) |
| `0x21` | 542 |  |
| `0x22` | 473 |  |
| `0x31` | 467 |  |
| `0x7B` | 455 |  |
| `0x5B` | 454 |  |
| `0x61` | 412 | likely **CMD** (see `encoding_inferred.tsv` header) |
| `0x5F` | 411 |  |
| `0x34` | 376 |  |
| `0x44` | 374 |  |
| `0x24` | 370 |  |
| `0x19` | 368 |  |
| `0x58` | 365 |  |
| `0x48` | 349 |  |
| `0x67` | 334 |  |
| `0x81` | 315 |  |
| `0x17` | 305 |  |
| `0x46` | 301 |  |
| `0x78` | 296 |  |
| `0x23` | 291 |  |
| `0x65` | 290 |  |
| `0x4B` | 267 |  |
| `0x83` | 265 |  |
| `0x50` | 264 |  |
| `0x4A` | 256 |  |
| `0x71` | 253 |  |
| `0x3F` | 247 |  |
| `0x47` | 242 |  |

## Relation to ROM `encoding_map` (F0xx ↔ FBxx)

The **89-entry** TMGS↔internal table at ROM `0x000630C8` (MRAM `0x0205F0C8`), plus a duplicate at `0x001379B4`, maps **`F0xx` ↔ `FBxx`**. It is **not** the same namespace as script bytecode (`0x11` = あ, `0x92`+`0x11`, …). The game engine translates script tokens → glyph indices / tile IDs; `encoding_inferred.tsv` documents the **script layer**. Run `python src/encoding_rom_map.py` to export the ROM table for cross-tools.

## LZSS / `chara.R00` (chunk 13)

Dialog glyphs are stored as **LZSS-compressed 4bpp tiles** in `BMP/CHARA.R00` (see [`legacy/analysis_findings.md`](legacy/analysis_findings.md)). Completing *glyph* coverage = decode all 28 chunks and map tile order to Unicode; that extends the font atlas, not this TSV. This file validates the **script opcode / character code** table only.

