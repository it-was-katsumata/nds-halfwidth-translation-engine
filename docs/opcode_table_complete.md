# Complete Opcode Table — Dialogue_Script_Parser (0x020409D0)

Recovered from full Ghidra decompilation. **No hidden opcodes exist.**
The parser dispatches on `*cursor` with an explicit switch. Everything not
listed below falls through to `default` (text stream → Draw_Translated_String).

## Opcode Dispatch

| Byte | Length | Behavior |
|------|--------|----------|
| `0x00` | 1 | EOM — increments frame counter, may drain queued script |
| `< 0` | — | Falls to default (text). Impossible for unsigned byte but decompiler shows explicit check |
| `0x10` | 4 | Speaker/scene marker (fixed) |
| `0x11` | variable | Scene control — dispatched to `FUN_0204143c` (OP11_Dispatch). Sub-codes 0x00-0x66, lengths 2-18 bytes (table in `ram_map.md`). Special handling for sub-codes `0x60`, `0x5B`, `0x5E`. |
| `0x12` | NUL-terminated | Inline label — skip string + 1 |
| `0x13` | 1 | Single-byte opcode |
| `0x14` | 1 | Single-byte opcode |
| `0x15` | 2 | Wait / predicate family. See sub-code table below. |
| `0x16` | variable | Jump/conditional. Sub 0x03 = forward skip; Sub 0x00 = 10-byte conditional. |
| `default` | NUL-terminated | Text stream → `Draw_Translated_String(cursor)`, walk to past NUL |

## Opcode 0x15 Sub-Code Table

The parser checks `cursor[1]` for specific values:

| Sub-code | Length | Behavior |
|----------|--------|----------|
| `0x00` | 2 (conditional) | Wait — calls FUN_020406d4, FUN_0202ac44. Advances cursor only if both return non-zero. |
| `0x7A` ('z') | 2 (conditional) | Bool check via FUN_02028e70. Advances if non-zero. |
| `0x7B` ('{') | 2 (conditional) | Bool check via FUN_020494b4. Advances if non-zero. |
| `0x7C` ('\|') | 2 | Skip — always advances cursor by 2. |
| `0x7D` ('}') | 2 (conditional) | Complex predicate — multiple function calls, may set wait state. |
| `0x7E` ('~') | 2 | Skip 2 bytes — always advances cursor by 2. |
| `0x7F` | 2 (conditional) | Predicate path — may or may not advance. |
| **default** | 2 (conditional) | Waits for a button, the pen or a timer; then advances by 2. |

Every sub-code is 2 bytes long. "Conditional" means that the parser stays on the instruction until
the predicate holds. An earlier version of this page described the default case as a 10-byte
conditional jump; the disassembly (`0x02040EFC`-`0x02040FF4`) shows `add r6, r6, #2` there as well.
Corrected 2026-12-18, together with the `0x11` lengths, by running the game's own decoder
(`FUN_0204143C`) over all 23,623 commands in the scripts.

## Confirmation

**There are NO opcodes beyond 0x00, 0x10-0x16.** The "default = text" assumption
in our extractor is confirmed safe. Any byte value not in {0x00, 0x10, 0x11,
0x12, 0x13, 0x14, 0x15, 0x16} IS a text stream start.
