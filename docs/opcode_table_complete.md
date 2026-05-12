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
| `0x11` | variable | Scene control — dispatched to `FUN_0204143c` (OP11_Dispatch). Sub-codes 0x00-0x66, lengths 2-18 bytes. Special handling for sub-codes `0x60`, `0x5B`, `0x5E`. |
| `0x12` | NUL-terminated | Inline label — skip string + 1 |
| `0x13` | 1 | Single-byte opcode |
| `0x14` | 1 | Single-byte opcode |
| `0x15` | **variable** | Complex predicate/wait family. See sub-code table below. |
| `0x16` | variable | Jump/conditional. Sub 0x03 = forward skip; Sub 0x00 = 10-byte conditional. |
| `default` | NUL-terminated | Text stream → `Draw_Translated_String(cursor)`, walk to past NUL |

## Opcode 0x15 Sub-Code Table (NEW — previously documented as "always 2")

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
| **default** | 2 (conditional) | 10-byte conditional structure with 16-bit skip at [8..9] when predicate is false. **NOT always 2 bytes.** |

### CRITICAL BUG FOUND

Our walker in `relocate_script.py` treats opcode `0x15` as **always 2 bytes**:
```python
if b == 0x15:
    instr_ranges.append((pos, 2))
    pos += 2
    continue
```

But the **default sub-case** of 0x15 is a **10-byte conditional** (same structure as 0x16 sub 0x00). The walker should check `cursor[1]` and handle the 10-byte case.

Sub-codes 0x00, 0x7A-0x7F always consume 2 bytes. All OTHER sub-code values trigger the 10-byte conditional path.

## Confirmation

**There are NO opcodes beyond 0x00, 0x10-0x16.** The "default = text" assumption
in our extractor is confirmed safe. Any byte value not in {0x00, 0x10, 0x11,
0x12, 0x13, 0x14, 0x15, 0x16} IS a text stream start.
