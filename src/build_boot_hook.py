"""Assemble the Script_Launch hook (runtime translation design).

Strategy
--------
Architecture: "JP control flow, EN text bank"

Hooks 1-4 sit on the game's four text entry points. Each passes its text
pointer to one shared routine (`xlat`, at XLAT_ADDR), which
  1. on the first call from any hook, loads two files from NitroFS into RAM:
       /sou/script_en.bin     -> SCRIPT_REGION_BASE (EN text bank)
       /sou/script_remap.bin  -> REMAP_BASE         (sorted remap table)
  2. binary-searches the remap and returns the EN address, or the pointer
     unchanged when it is not in the table.

Hook 1 (Script_Launch) sees narration pointers translated; dialog scenes are
not in the remap, so the parser walks JP bytecode for control flow and Hook 2
(Translate_Script_To_TileIndices) redirects each message as it is rendered.

The addresses are in patch_layout.py. `--trace` adds a debug buffer that
records every Script_Launch call (read it with
investigation/_diag_decode_trace.py); release builds leave it out.

Output
------
- translation_data/boot_hook.bin                -- assembled hook bytes
- translation_data/script_launch_replacement.bin -- 4-byte `B hook` to overwrite
                                             Script_Launch's first word
- translation_data/name_copy_replacement.bin    -- 4-byte `B hook 5` for the
                                             CMD 01 name copy loop (0x02029DC8)
- translation_data/name_tag_replacement.bin     -- 4-byte `BL hook 6` for the
                                             speaker name tag render call (0x02029B64)
"""
from __future__ import annotations

import argparse
import io
import struct
import sys
from pathlib import Path

import keystone as ks

sys.path.insert(0, str(Path(__file__).resolve().parent))
from patch_layout import (  # noqa: E402
    HOOK_ADDR, HOOK_INFO_MAGIC, HOOK_INFO_SIZE, REMAP_BASE, SCRIPT_REGION_BASE,
    TRACE_BASE, XLAT_ADDR, check_sizes, padded_size,
)


if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def _find_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "translation_data" / "script_en.bin").is_file():
            return p
    return start


ROOT          = _find_root(Path(__file__).resolve().parents[1])
SCRIPT_BIN    = ROOT / "translation_data" / "script_en.bin"
REMAP_BIN     = ROOT / "translation_data" / "script_msg_remap.bin"
OUT_BIN       = ROOT / "translation_data" / "boot_hook.bin"
OUT_REPLACE_BIN = ROOT / "translation_data" / "script_launch_replacement.bin"

# Anchor addresses (all RAM)
# HOOK_ADDR is past BSS_end (0x021C2180), in the heap region. The autoload
# mechanism in build_patched_rom.py copies the hook bytes there at boot
# (using a custom 3rd entry in the existing autoload list). BSS clear runs
# only over [0x020EBE00, 0x021C2180] so our hook at 0x023C0000 survives.
NITROFS_OPEN_READ_ALLOC = 0x0201BF24
MEM_FREE                = 0x0201C120

# ── Trace buffer (--trace builds only: every Script_Launch call) ───────────
# Layout at TRACE_BASE:
#   +0x00: u32 next_byte_offset (init 0; first slot at +0x10)
#   +0x04: u32 capacity_bytes  (informational; total room for entries)
#   +0x08: u32 dropped_count   (# entries skipped after buffer full)
#   +0x0C: u32 magic           ("TRC1" 0x31435254)
#   +0x10..: entries, 16 bytes each
#
# Entries are 16 bytes: r0_in, r0_out, r1 (mode), 0. The shared loader writes
# the header the first time any hook runs.
TRACE_CAPACITY_BYTES    = 0x8000          # 32 KB
TRACE_MAGIC             = 0x31435254      # "TRC1"

# Original script region bounds
REGION_START            = 0x02065890   # two Sevens players' "パス" come first
REGION_END              = 0x020EADF9

# Script_Launch site
SCRIPT_LAUNCH      = 0x0203FFE8
SCRIPT_LAUNCH_NEXT = 0x0203FFEC      # Script_Launch + 4
ORIG_FIRST_INSTR   = 0xE92D4070      # push {r4, r5, r6, lr}

# Translate_Script_To_TileIndices site (called directly from many tables that
# bypass Script_Launch -- e.g., FUN_0202A284 / FUN_0202B9D0 / FUN_02037D24).
# We hook this so any direct caller passing a JP-region pointer gets routed
# through our remap and walks the EN bytecode.
TRANSLATE_SCRIPT_FN     = 0x02029CB4
TRANSLATE_SCRIPT_NEXT   = 0x02029CB8     # +4
TRANSLATE_FIRST_INSTR   = 0xE92D4FF8     # push {r3-r11, lr}

# Address inside our autoload blob where the second hook lives.
# Must be after the Script_Launch hook; the shared routine follows at XLAT_ADDR.
TRANSLATE_HOOK_ADDR     = 0x023C0400

# FUN_0202603c — universal text renderer used by menus, items, jobs,
# questions, and other UI that bypasses Translate_Script_To_TileIndices.
# We hook it to redirect script-region text pointers to the EN text bank.
TEXT_RENDER_FN          = 0x0202603C
TEXT_RENDER_NEXT        = 0x02026040     # +4
TEXT_RENDER_FIRST_INSTR = 0xE92D4FF0     # push {r4-r11, lr}
TEXT_RENDER_HOOK_ADDR   = 0x023C0800

# FUN_02022688 — sevens card game reaction display. Receives a struct in r0
# with text pointer at +0x04. Copies text to stack with a preamble (0x0A
# 0x0A 0x09) and calls Draw_Translated_String. Without this hook, the text
# is copied from the original JP address and rendered in Japanese because
# the stack address fails Hook 2's bounds check.
CARD_GAME_FN            = 0x02022688
CARD_GAME_NEXT          = 0x0202268C     # +4
CARD_GAME_FIRST_INSTR   = 0xE92D4008     # push {r3, lr}
CARD_GAME_HOOK_ADDR     = 0x023C0C00

# Hook 5: player-name copy loop inside Translate_Script_To_TileIndices' CMD 01
# handler. The loop copies the NUL-terminated name buffer (r1) to the output
# stream (r7), at most 16 bytes. Every branch into it targets 0x02029DC8
# (`mov r2, #0`), so that one word is replaced with `B NAME_COPY_HOOK_ADDR`.
# The hook rewrites full-width Latin letters (page 0x93) to the half-width
# ASCII cells on page 0x90 and returns to 0x02029DF0 (`strb r5, [r7], #1`).
NAME_COPY_SITE          = 0x02029DC8
NAME_COPY_ORIG_WORD     = 0xE3A02000     # mov r2, #0
NAME_COPY_RETURN        = 0x02029DF0
NAME_COPY_HOOK_ADDR     = 0x023C0E00
# Hook 6: player name in the speaker name tag above the dialog box.
# FUN_02029B38 renders a speaker's name tag and passes the name string to the
# text renderer with `BL 0x0202603C` at 0x02029B64 (lr = 0x02029B68). For the
# player it passes one of the save-slot name buffers or the copy at
# 0x0206A244, all in full-width letters. That BL is redirected to Hook 6,
# which copies such a name half-width into NAME_TAG_SCRATCH and passes that
# instead. Any other pointer goes through untouched (Hook 3 remaps it).
NAME_TAG_SITE           = 0x02029B64
NAME_TAG_ORIG_WORD      = 0xEBFFF134     # bl 0x0202603C
NAME_TAG_TARGET         = 0x0202603C     # FUN_0202603c (itself hooked by Hook 3)
NAME_TAG_HOOK_ADDR      = 0x023C0F00
NAME_TAG_SCRATCH        = 0x023C1000     # 32 bytes after Hook 6: converted name + NUL
NAME_TAG_BUFFERS        = (0x021BC0DC, 0x021BC0ED, 0x021BC0FE, 0x0206A244)
# Hook 7: Schedule screen date tab ("Fri 1st", own numbers, centred).
# FUN_02038668 updates the tab: it hides the tens-digit object (obj 4), sets
# obj 4/5 to digit frames 4+digit and obj 6 to weekday frame 13+wd (Sun = 20).
# The `sub r1, r5, r1` at 0x020386BC (r1 = weekday, 0 = Sun; r0 = day 1..31)
# becomes `B hook7`. Hook 7 points obj 5 at frame 13 and obj 6 at frame 20,
# rewrites those two frames' RAM records to 32x16 sprites showing our "Nst"
# and weekday art, and places both objects so the pair is centred. It returns
# to 0x0203872C with r0 as the code there expects. The art's tile bases and
# ink widths are filled into SCHED_TAB_DATA by step 7 (translate_r00_graphics).
SCHED_TAB_SITE          = 0x020386BC
SCHED_TAB_ORIG_WORD     = 0xE0451001     # sub r1, r5, r1
SCHED_TAB_RETURN        = 0x0203872C
SCHED_TAB_R0_LITERAL    = 0x021BC0B4     # word at 0x02038794; r0 = it + 0xE00
SCHED_TAB_HOOK_ADDR     = 0x023C1100
SCHED_TAB_DATA          = 0x023C1200     # 64 bytes, layout below
SCHED_TAB_MAGIC         = b"SCHEDTAB"
SCHED_OBJS              = 0x021B0B5C     # object n at + n * 0x84 (+8 frame, +0xE/+0x10 x/y * 16)
SCHED_FRAMES            = 0x021AFED8     # frame record f at + f * 16 (+4 tile, +8/+0xA shape/size)
# Hook 8: top-screen date box line 1 ("1st month  Fri 1st", own numbers,
# centred). FUN_0203427C (every scene's HUD update, run on scene load and when
# the time changes) sets the HUD objects' frames; its last `strh r1, [r0, r2]`
# at 0x02034414 (the weekday frame) becomes `B hook8`. Hook 8 does that store,
# moves the month, day-tens, day-ones and weekday objects (first HUD object
# + 0/1/2/8) off screen (y = 0; clearing their visible bit does not stick,
# the game sets it again), then draws the line itself into the box frame's own tiles: it
# copies the clean top strip (frame rows 0-15, both 64x64 halves) from its data
# block to a RAM buffer, blits the month, weekday and day pieces there at x
# positions that centre the line, and copies the buffer to OBJ VRAM. The box
# frame is the same art in all six HUD sheets; its tile is found from the
# scene's digit-0 frame record (sheet base = that tile - 128). Screens without
# the box (e.g. the status screen after Kill Time) still run this update with a
# stale frame base, so Hook 8 does nothing unless the first HUD object is alive
# (flags bit 0); drawing there corrupted other sprites. Step 7 fills the
# data block (see DATE_BOX_* in translate_r00_graphics.py for the layout).
DATE_BOX_SITE           = 0x02034414
DATE_BOX_ORIG_WORD      = 0xE18010B2     # strh r1, [r0, r2]
DATE_BOX_HOOK_ADDR      = 0x023C1300
DATE_BOX_DATA           = 0x023C1600
DATE_BOX_DATA_SIZE      = 12608
DATE_BOX_MAGIC          = b"DATEHUD1"
DATE_BOX_BUF            = 0x023C4800     # 1 KB composition buffer (outside the blob)
DATE_BOX_DATE           = 0x021BC0B4 + 0xE00   # +0xFE month index, +0xFF day index
DATE_BOX_OBJ_BASE_IDX   = 0x021BE0B6     # s16: first HUD object
DATE_BOX_FRAME_BASE     = 0x021BE0B4     # s16: HUD frame base (digit d = base + 1 + d)
# Hook 9: shop / flea-market price in the item bubble ("1000 yen"). The price
# routine at 0x02035600 builds "<digits>円" on the stack from the digit table
# at 0x0207CA98 (made half-width by build_patched_rom.py) and stores the two
# bytes of 円 plus a NUL. Its first store, `strb r4, [r8]` at 0x020356E4,
# becomes `B hook9`, which writes " yen" + NUL (ASCII cells; the digits leave
# page 0x90 selected); the two later stores are NOPed by build_patched_rom.py.
PRICE_YEN_SITE          = 0x020356E4
PRICE_YEN_ORIG_WORD     = 0xE5C84000     # strb r4, [r8]
PRICE_YEN_RETURN        = 0x020356E8
PRICE_YEN_HOOK_ADDR     = 0x023C15A0     # between Hook 8's code and its data
PRICE_YEN_TEXT          = b" yen"
# Hook 10: date on the profile page (System, then L/R), "1st month  Fri 1st" like the
# date box. FUN_02053108 fills the page once: obj 56 = month digit, 57/58 = day digits
# (frames 58 + digit), 59 = weekday (frame 51 + Mon..Sun). Its `strh r1, [r0, #0x74]`
# at 0x02053178 (the weekday frame) becomes `B hook10`, which does that store, turns the
# RAM records of frames 58 and 59 into a 64x32 month and a 32x16 day piece (art that
# step 7 appends to the sheet), hides obj 57 (y = 0) and centres the three pieces.
PROFILE_DATE_SITE       = 0x02053178
PROFILE_DATE_ORIG_WORD  = 0xE1C017B4     # strh r1, [r0, #0x74]
PROFILE_DATE_RETURN     = 0x0205317C
PROFILE_DATE_HOOK_ADDR  = 0x023C4C00     # after Hook 8's buffer
PROFILE_DATE_DATA       = 0x023C4E00     # 64 bytes, filled by step 7 (bg_labels.py)
PROFILE_DATE_MAGIC      = b"PROFDATE"
OBJ_VRAM_MAIN           = 0x06400000     # the box is on the top screen: main engine when
OBJ_VRAM_SUB            = 0x06600000     # POWCNT1 bit 15 (LCD swap) is set, else sub (Jobs)
# Everything in boot_hook.bin is copied to 0x023C0000 by the autoload entry,
# so the blob must end below the trace buffer.
HOOK_BLOB_LIMIT         = TRACE_BASE


# Shared by Hooks 1-4. `xlat` takes a text pointer in r0 and returns its EN
# address (or r0 unchanged) in r0. It changes only r0, r12, lr and the flags,
# so a hook saves lr and whatever argument registers it needs around the BL.
#
# The files load on the first call from ANY hook, whichever fires first, and
# only once. The pointer is range-checked after that, because Category B
# tables point straight into the text bank and never reach the search. If a
# file cannot be opened the remap count stays 0 and the game shows Japanese.
XLAT_TEMPLATE = """
info:
.ascii "{magic}"
.word 0x{script_size:08x}
.word 0x{remap_size:08x}
xlat:
push    {{r1, r2, r3, lr}}
ldr     r12, =xl_loaded
ldrb    r1, [r12]
cmp     r1, #0
bne     xl_ready
bl      xl_load                     @ not `bleq`: keystone encodes that as a branch to itself
xl_ready:
ldr     r12, =0x{region_start:08x}
cmp     r0, r12
blo     xl_ret
ldr     r12, =0x{region_end:08x}
cmp     r0, r12
bhs     xl_ret
ldr     r12, =0x{remap_dest:08x}
mov     r1, #0                      @ r1 = low
ldr     r2, [r12], #4               @ r2 = high = entry count
xl_loop:
cmp     r1, r2
bge     xl_ret
add     r3, r1, r2
lsr     r3, r3, #1
ldr     lr, [r12, r3, lsl #3]
cmp     r0, lr
addhi   r1, r3, #1
movlo   r2, r3
bne     xl_loop
add     r12, r12, r3, lsl #3
ldr     r0, [r12, #4]
xl_ret:
pop     {{r1, r2, r3, pc}}

xl_load:
push    {{r0, r4, r5, lr}}
mov     r1, #1
strb    r1, [r12]                   @ set first: loading must not re-enter
ldr     r5, =0x{remap_dest:08x}
mov     r1, #0
str     r1, [r5]                    @ no entries until the remap is in
{trace_init}
adr     r0, xl_fname_script
ldr     r4, =0x{script_dest:08x}
ldr     r5, =0x{script_size:08x}
bl      xl_file
cmp     r0, #0
beq     xl_load_done                @ no bank: leave the remap empty
adr     r0, xl_fname_remap
ldr     r4, =0x{remap_dest:08x}
ldr     r5, =0x{remap_size:08x}
bl      xl_file
xl_load_done:
pop     {{r0, r4, r5, pc}}

@ xl_file(r0 = name, r4 = destination, r5 = size): r0 = 0 on failure
xl_file:
push    {{r6, lr}}
mov     r1, #0
mov     r2, r5
mov     r3, #0
ldr     r12, =0x{open_addr:08x}
blx     r12
cmp     r0, #0
beq     xl_file_ret
mov     r1, r0
xl_copy:
ldr     r2, [r1], #4
str     r2, [r4], #4
subs    r5, r5, #4
bgt     xl_copy
ldr     r12, =0x{free_addr:08x}
blx     r12
mov     r0, #1
xl_file_ret:
pop     {{r6, pc}}

xl_loaded:
.word 0
xl_fname_script:
.asciz "/sou/script_en.bin"
.balign 4
xl_fname_remap:
.asciz "/sou/script_remap.bin"
.balign 4
.ltorg
"""

TRACE_INIT_ASM = """
ldr     r5, =0x{trace_base:08x}
str     r1, [r5]                    @ next_byte_offset = 0
ldr     r2, =0x{trace_capacity:08x}
str     r2, [r5, #4]
str     r1, [r5, #8]                @ dropped_count = 0
ldr     r2, =0x{trace_magic:08x}
str     r2, [r5, #12]
"""

# Hook 1: `B` planted at Script_Launch[0]. r0 = script pointer, r1 = mode.
# Script_Launch returns 0 without starting anything when r1 is not a known
# mode, so r1 must survive.
HOOK_TEMPLATE = """
push    {{r0, r1, r2, r3, r4, lr}}
bl      0x{xlat:08x}
{trace_record}
add     sp, sp, #4                  @ drop r0_in, keep the translated r0
pop     {{r1, r2, r3, r4, lr}}
push    {{r4, r5, r6, lr}}          @ the original Script_Launch[0]
ldr     r12, =0x{cont:08x}          @ Script_Launch + 4
bx      r12
.ltorg
"""

TRACE_RECORD_ASM = """
ldr     r3, =0x{trace_base:08x}
ldr     r1, [r3]                    @ next_byte_offset
ldr     r2, =0x{trace_payload_cap:08x}
cmp     r1, r2
ldrhs   r2, [r3, #8]
addhs   r2, r2, #1
strhs   r2, [r3, #8]                @ full: count the drop
bhs     trace_done
add     r2, r3, r1
ldr     r4, [sp]
str     r4, [r2, #16]               @ r0_in
str     r0, [r2, #20]               @ r0_out
ldr     r4, [sp, #4]
str     r4, [r2, #24]               @ r1 (mode)
mov     r4, #0
str     r4, [r2, #28]
add     r1, r1, #16
str     r1, [r3]
trace_done:
"""

# Hook 2: `B` planted at Translate_Script_To_TileIndices[0], for the callers
# that bypass Script_Launch (FUN_0202A284, FUN_0202B9D0, FUN_02037D24...).
# r0 = script pointer.
TRANSLATE_HOOK_TEMPLATE = """
push    {{r3, lr}}
bl      0x{xlat:08x}
pop     {{r3, lr}}
push    {{r3, r4, r5, r6, r7, r8, r9, r10, r11, lr}}   @ the original first instruction
ldr     r12, =0x{t_cont:08x}
bx      r12
.ltorg
"""

# Hook 3: `B` planted at FUN_0202603c[0], the text renderer behind menus,
# items, jobs and questions. r0 = text pointer; r1-r3 are arguments too. For
# dialog text r0 is Translate's output (a heap address) and passes through.
TEXT_RENDER_HOOK_TEMPLATE = """
push    {{r3, lr}}
bl      0x{xlat:08x}
pop     {{r3, lr}}
push    {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}       @ the original first instruction
ldr     r12, =0x{tr_cont:08x}
bx      r12
.ltorg
"""

# Hook 4: `B` planted at FUN_02022688[0] (Sevens reactions). r0 = struct with
# the text pointer at +4; it is replaced before the function copies the text.
CARD_GAME_HOOK_TEMPLATE = """
push    {{r0, r1, r3, lr}}
mov     r1, r0
ldr     r0, [r1, #4]
bl      0x{xlat:08x}
str     r0, [r1, #4]
pop     {{r0, r1, r3, lr}}
push    {{r3, lr}}                  @ the original first instruction
ldr     r12, =0x{cg_cont:08x}
bx      r12
.ltorg
"""


def _asm(src: str, addr: int) -> bytes:
    encoded, _ = ks.Ks(ks.KS_ARCH_ARM, ks.KS_MODE_ARM).asm(src, addr=addr)
    return bytes(encoded)


def assemble_xlat(script_size: int, remap_size: int, trace: bool = False) -> bytes:
    """Assemble the shared loader / lookup routine at XLAT_ADDR (info block first)."""
    init = TRACE_INIT_ASM.format(
        trace_base=TRACE_BASE, trace_capacity=TRACE_CAPACITY_BYTES,
        trace_magic=TRACE_MAGIC) if trace else ""
    return _asm(XLAT_TEMPLATE.format(
        magic=HOOK_INFO_MAGIC.decode(), script_size=script_size, remap_size=remap_size,
        region_start=REGION_START, region_end=REGION_END,
        script_dest=SCRIPT_REGION_BASE, remap_dest=REMAP_BASE,
        open_addr=NITROFS_OPEN_READ_ALLOC, free_addr=MEM_FREE,
        trace_init=init), XLAT_ADDR)


def assemble_text_hooks(trace: bool = False) -> dict[int, bytes]:
    """Assemble Hooks 1-4; returns {address: bytes}."""
    xlat = XLAT_ADDR + HOOK_INFO_SIZE
    record = TRACE_RECORD_ASM.format(
        trace_base=TRACE_BASE,
        trace_payload_cap=TRACE_CAPACITY_BYTES - 16) if trace else ""
    return {
        HOOK_ADDR: _asm(HOOK_TEMPLATE.format(
            xlat=xlat, cont=SCRIPT_LAUNCH_NEXT, trace_record=record), HOOK_ADDR),
        TRANSLATE_HOOK_ADDR: _asm(TRANSLATE_HOOK_TEMPLATE.format(
            xlat=xlat, t_cont=TRANSLATE_SCRIPT_NEXT), TRANSLATE_HOOK_ADDR),
        TEXT_RENDER_HOOK_ADDR: _asm(TEXT_RENDER_HOOK_TEMPLATE.format(
            xlat=xlat, tr_cont=TEXT_RENDER_NEXT), TEXT_RENDER_HOOK_ADDR),
        CARD_GAME_HOOK_ADDR: _asm(CARD_GAME_HOOK_TEMPLATE.format(
            xlat=xlat, cg_cont=CARD_GAME_NEXT), CARD_GAME_HOOK_ADDR),
    }


# Hook 5. Entered by `B` from 0x02029DC8 with r1 = source name buffer,
# r7 = output write pointer, r5 = current page byte (re-emitted at the return
# address, never touched here). r0-r3 and r12 are dead after the original
# loop; r4, r6, r8-r11, sp and lr are left alone.
#
# The original loop copies bytes until NUL, at most 16. This one does the same
# but walks the text in pairs: a page byte (0x90..0x9F) and its cell are copied
# together and count as 2 of the 16 bytes. A pair that does not fit in the
# remaining room ends the copy (never splits a pair). Pairs 0x93 0x3B..0x54
# (full-width A-Z) become 0x90 0x41..0x5A and 0x93 0x55..0x6E (full-width a-z)
# become 0x90 0x61..0x7A. Every other byte is copied unchanged. A page byte
# directly followed by NUL is copied on its own, as the original would.
NAME_COPY_HOOK_TEMPLATE = """
mov     r2, #0                      @ bytes written
nc_loop:
cmp     r2, #0x10
bge     nc_done
ldrb    r0, [r1]
cmp     r0, #0
beq     nc_done
sub     r12, r0, #0x90
cmp     r12, #0x10                  @ page byte 0x90..0x9F?
bhs     nc_single
ldrb    r3, [r1, #1]
cmp     r3, #0
beq     nc_single                   @ page byte right before NUL: copy it alone
cmp     r2, #0x0F
bge     nc_done                     @ only 1 byte of room left: never split a pair
cmp     r0, #0x93
bne     nc_pair
sub     r12, r3, #0x3B
cmp     r12, #0x1A                  @ full-width A..Z (0x3B..0x54)?
movlo   r0, #0x90
addlo   r3, r3, #0x06
blo     nc_pair
sub     r12, r3, #0x55
cmp     r12, #0x1A                  @ full-width a..z (0x55..0x6E)?
movlo   r0, #0x90
addlo   r3, r3, #0x0C
nc_pair:
strb    r0, [r7], #1
strb    r3, [r7], #1
add     r1, r1, #2
add     r2, r2, #2
b       nc_loop
nc_single:
strb    r0, [r7], #1
add     r1, r1, #1
add     r2, r2, #1
b       nc_loop
nc_done:
b       0x{nc_ret:08x}
"""


# Hook 6. Entered by `BL` from 0x02029B64 with r0 = name string, r1/r2 =
# renderer args (r3 passed through too). lr already holds 0x02029B68, so the
# hook ends with a plain `B 0x0202603C`. Only r12 is clobbered on the
# pass-through path; the conversion path saves and restores r1-r5.
NAME_TAG_HOOK_TEMPLATE = """
ldr     r12, =0x{b0:08x}
cmp     r0, r12
beq     nt_conv
ldr     r12, =0x{b1:08x}
cmp     r0, r12
beq     nt_conv
ldr     r12, =0x{b2:08x}
cmp     r0, r12
beq     nt_conv
ldr     r12, =0x{b3:08x}
cmp     r0, r12
beq     nt_conv
b       0x{target:08x}
nt_conv:
push    {{r1, r2, r3, r4, r5}}
ldr     r4, =0x{scratch:08x}
mov     r5, r4
mov     r2, #0                      @ bytes written
nt_loop:
cmp     r2, #0x10
bge     nt_done
ldrb    r1, [r0]
cmp     r1, #0
beq     nt_done
sub     r12, r1, #0x90
cmp     r12, #0x10                  @ page byte 0x90..0x9F?
bhs     nt_single
ldrb    r3, [r0, #1]
cmp     r3, #0
beq     nt_single
cmp     r2, #0x0F
bge     nt_done                     @ never split a pair
cmp     r1, #0x93
bne     nt_pair
sub     r12, r3, #0x3B
cmp     r12, #0x1A                  @ full-width A..Z
movlo   r1, #0x90
addlo   r3, r3, #0x06
blo     nt_pair
sub     r12, r3, #0x55
cmp     r12, #0x1A                  @ full-width a..z
movlo   r1, #0x90
addlo   r3, r3, #0x0C
nt_pair:
strb    r1, [r4], #1
strb    r3, [r4], #1
add     r0, r0, #2
add     r2, r2, #2
b       nt_loop
nt_single:
strb    r1, [r4], #1
add     r0, r0, #1
add     r2, r2, #1
b       nt_loop
nt_done:
mov     r1, #0
strb    r1, [r4]
mov     r0, r5
pop     {{r1, r2, r3, r4, r5}}
b       0x{target:08x}
.ltorg
"""


def assemble_name_tag_hook() -> bytes:
    """Assemble Hook 6 at NAME_TAG_HOOK_ADDR (also used by test_name_tag_hook.py)."""
    k = ks.Ks(ks.KS_ARCH_ARM, ks.KS_MODE_ARM)
    b = NAME_TAG_BUFFERS
    encoded, _ = k.asm(NAME_TAG_HOOK_TEMPLATE.format(
        b0=b[0], b1=b[1], b2=b[2], b3=b[3],
        scratch=NAME_TAG_SCRATCH, target=NAME_TAG_TARGET), addr=NAME_TAG_HOOK_ADDR)
    return bytes(encoded)


# Hook 7 data block (SCHED_TAB_DATA), filled by step 7:
#   +0  magic "SCHEDTAB"   +8 u16 day-art tile   +10 u16 weekday-art tile
#   +12 u16 centre x       +14 u16 gap (px)      +16 u8 width[32] by day (1..31)
#   +48 u8 width[8] by weekday (0 = Sun)
# Each label is a 32x16 sprite (8 tiles), ink starting at column 0.
SCHED_TAB_TEMPLATE = """
    sub     r1, r5, r1
    push    {{r2, r6, r7}}
    ldr     r3, =0x{data:08x}
    ldr     ip, =0x{frames:08x}
    mov     r6, #0x4000
    mov     r7, #0x8000
    ldrh    r4, [r3, #8]
    sub     r5, r0, #1
    add     r4, r4, r5, lsl #3
    strh    r4, [ip, #(13*16+4)]
    strh    r6, [ip, #(13*16+8)]
    strh    r7, [ip, #(13*16+10)]
    ldrh    r4, [r3, #10]
    add     r4, r4, r1, lsl #3
    add     ip, ip, #(20*16)
    strh    r4, [ip, #4]
    strh    r6, [ip, #8]
    strh    r7, [ip, #10]
    add     r4, r3, #16
    ldrb    r6, [r4, r0]
    add     r4, r3, #48
    ldrb    r7, [r4, r1]
    ldrh    r2, [r3, #14]
    add     r4, r6, r7
    add     r4, r4, r2
    ldrh    r5, [r3, #12]
    sub     r5, r5, r4, lsr #1
    ldr     ip, =0x{obj6:08x}
    add     r4, r5, #16
    lsl     r4, r4, #4
    strh    r4, [ip, #0xe]
    mov     r4, #(20*16)
    strh    r4, [ip, #0x10]
    mov     r4, #20
    strh    r4, [ip, #8]
    ldr     ip, =0x{obj5:08x}
    add     r4, r5, r7
    add     r4, r4, r2
    add     r4, r4, #16
    lsl     r4, r4, #4
    strh    r4, [ip, #0xe]
    mov     r4, #(20*16)
    strh    r4, [ip, #0x10]
    mov     r4, #13
    strh    r4, [ip, #8]
    pop     {{r2, r6, r7}}
    ldr     r0, =0x{r0lit:08x}
    add     r0, r0, #0xe00
    b       0x{ret:08x}
.ltorg
"""


def assemble_sched_tab_hook() -> bytes:
    """Assemble Hook 7 at SCHED_TAB_HOOK_ADDR (code only; the data block is separate)."""
    k = ks.Ks(ks.KS_ARCH_ARM, ks.KS_MODE_ARM)
    encoded, _ = k.asm(SCHED_TAB_TEMPLATE.format(
        data=SCHED_TAB_DATA, frames=SCHED_FRAMES,
        obj5=SCHED_OBJS + 5 * 0x84, obj6=SCHED_OBJS + 6 * 0x84,
        r0lit=SCHED_TAB_R0_LITERAL, ret=SCHED_TAB_RETURN), addr=SCHED_TAB_HOOK_ADDR)
    return bytes(encoded)


# Hook 8 data block offsets (must match DATE_BOX_* in translate_r00_graphics.py):
#   +0 magic, +8 u16 centre x, +10 gap month->weekday, +12 gap weekday->day,
#   +16 u8 month widths[4], +20 u8 weekday widths[8] (Mon = 0), +28 u8 day
#   widths[32] (by day), +64 clean strip (1024 B: half 0 rows 0-7, half 0 rows
#   8-15, half 1 rows 0-7, half 1 rows 8-15; 8 tiles each), +1088 month pieces
#   (3 x 64x16, 4bpp row-major, low nibble = left pixel), +2624 weekday pieces
#   (7 x 32x16), +4416 day pieces (32 x 32x16, by day).
DATE_BOX_TEMPLATE = """
    strh    r1, [r0, r2]
    push    {{fp}}                      @ the hooked function does not save it
    mov     fp, r4
    ldr     sl, =0x{data:08x}
    ldr     r1, =0x{objidx:08x}
    ldrsh   r1, [r1]
    mov     r2, #0x84
    mul     r3, r1, r2
    ldr     r5, =0x{objs:08x}
    add     r5, r5, r3
    ldr     r6, [r5]
    tst     r6, #1
    beq     db_done
    mov     r6, #0
    strh    r6, [r5, #0x10]
    add     r5, r5, #0x84
    strh    r6, [r5, #0x10]
    add     r5, r5, #0x84
    strh    r6, [r5, #0x10]
    add     r5, r5, #0x318
    strh    r6, [r5, #0x10]
    ldr     r0, =0x{date:08x}
    ldrsb   r8, [r0, #0xfe]
    ldrsb   r9, [r0, #0xff]
    add     r9, r9, #1
    ldr     r0, =0x{buf:08x}
    add     r1, sl, #64
    mov     r2, #1024
db_copy1:
    ldr     r3, [r1], #4
    str     r3, [r0], #4
    subs    r2, r2, #4
    bne     db_copy1
    add     r0, sl, #16
    ldrb    r4, [r0, r8]
    add     r0, sl, #20
    ldrb    r5, [r0, fp]
    add     r0, sl, #28
    ldrb    r6, [r0, r9]
    add     r2, r4, r5
    add     r2, r2, r6
    ldrh    r0, [sl, #10]
    add     r2, r2, r0
    ldrh    r0, [sl, #12]
    add     r2, r2, r0
    ldrh    r3, [sl, #8]
    sub     r7, r3, r2, lsr #1
    add     r0, sl, #0x440
    add     r0, r0, r8, lsl #9
    mov     r1, #64
    mov     r2, r7
    bl      db_blit
    add     r0, sl, #16
    ldrb    r4, [r0, r8]
    ldrh    r1, [sl, #10]
    add     r7, r7, r4
    add     r7, r7, r1
    ldr     r0, =0x{wdpieces:08x}
    add     r0, r0, fp, lsl #8
    mov     r1, #32
    mov     r2, r7
    bl      db_blit
    add     r0, sl, #20
    ldrb    r4, [r0, fp]
    ldrh    r1, [sl, #12]
    add     r7, r7, r4
    add     r7, r7, r1
    ldr     r0, =0x{daypieces:08x}
    add     r0, r0, r9, lsl #8
    mov     r1, #32
    mov     r2, r7
    bl      db_blit
    ldr     r1, =0x{fbase:08x}
    ldrsh   r1, [r1]
    add     r1, r1, #1
    ldr     r2, =0x{frames:08x}
    add     r2, r2, r1, lsl #4
    ldrh    r2, [r2, #4]
    sub     r2, r2, #128
    ldr     r3, =0x04000304
    ldrh    r3, [r3]
    tst     r3, #0x8000
    ldrne   r3, =0x{vram:08x}
    ldreq   r3, =0x{vram_sub:08x}
    add     r3, r3, r2, lsl #5
    ldr     r0, =0x{buf:08x}
    mov     r4, #0
db_blk:
    and     r5, r4, #1
    mov     r6, r4, lsr #1
    mov     r6, r6, lsl #6
    add     r6, r6, r5, lsl #3
    add     r6, r3, r6, lsl #5
    mov     r5, #256
db_copy2:
    ldr     ip, [r0], #4
    str     ip, [r6], #4
    subs    r5, r5, #4
    bne     db_copy2
    add     r4, r4, #1
    cmp     r4, #4
    blt     db_blk
db_done:
    pop     {{fp}}
    pop     {{r4, r5, r6, r7, r8, sb, sl, pc}}

@ db_blit(r0 = piece, r1 = width px, r2 = x in the 128-px frame): draws the
@ piece's non-zero pixels into the buffer, rows 0-15.
db_blit:
    push    {{r4, r5, r6, r7, r8, r9, lr}}
    ldr     r9, =0x{buf:08x}
    mov     r3, #0
db_y:
    mov     r4, #0
db_x:
    mul     r5, r3, r1
    add     r5, r5, r4
    ldrb    r6, [r0, r5, lsr #1]
    tst     r5, #1
    lsrne   r6, r6, #4
    ands    r6, r6, #0xf
    beq     db_next
    add     r5, r2, r4
    cmp     r5, #128
    bhs     db_next
    mov     r7, r5, lsr #6
    mov     r8, r3, lsr #3
    add     r7, r8, r7, lsl #1
    and     r8, r5, #63
    mov     r8, r8, lsr #3
    add     r7, r8, r7, lsl #3
    mov     r7, r7, lsl #5
    and     r8, r3, #7
    add     r7, r7, r8, lsl #2
    and     r8, r5, #7
    add     r7, r7, r8, lsr #1
    ldrb    r8, [r9, r7]
    tst     r5, #1
    biceq   r8, r8, #0x0f
    orreq   r8, r8, r6
    bicne   r8, r8, #0xf0
    orrne   r8, r8, r6, lsl #4
    strb    r8, [r9, r7]
db_next:
    add     r4, r4, #1
    cmp     r4, r1
    blt     db_x
    add     r3, r3, #1
    cmp     r3, #16
    blt     db_y
    pop     {{r4, r5, r6, r7, r8, r9, pc}}
.ltorg
"""


def assemble_date_box_hook() -> bytes:
    """Assemble Hook 8 at DATE_BOX_HOOK_ADDR (code only; the data block is separate)."""
    k = ks.Ks(ks.KS_ARCH_ARM, ks.KS_MODE_ARM)
    encoded, _ = k.asm(DATE_BOX_TEMPLATE.format(
        data=DATE_BOX_DATA, objidx=DATE_BOX_OBJ_BASE_IDX, objs=SCHED_OBJS,
        date=DATE_BOX_DATE, buf=DATE_BOX_BUF, fbase=DATE_BOX_FRAME_BASE,
        frames=SCHED_FRAMES, vram=OBJ_VRAM_MAIN, vram_sub=OBJ_VRAM_SUB,
        wdpieces=DATE_BOX_DATA + 2624, daypieces=DATE_BOX_DATA + 4416),
        addr=DATE_BOX_HOOK_ADDR)
    return bytes(encoded)


def assemble_price_yen_hook() -> bytes:
    """Assemble Hook 9 at PRICE_YEN_HOOK_ADDR: write " yen" + NUL at [r8]."""
    lines = []
    for i, ch in enumerate(PRICE_YEN_TEXT + b"\x00"):
        lines += [f"mov ip, #0x{ch:02x}", f"strb ip, [r8, #{i}]"]
    lines.append(f"b 0x{PRICE_YEN_RETURN:08x}")
    k = ks.Ks(ks.KS_ARCH_ARM, ks.KS_MODE_ARM)
    encoded, _ = k.asm("\n".join(lines), addr=PRICE_YEN_HOOK_ADDR)
    return bytes(encoded)


# Hook 10 data block: +0 magic, +8 u16 month tile, +10 u16 day tile, +12 u16 centre x,
# +14 u8 gap month->weekday, +15 u8 gap weekday->day, +16 u8 month widths[4],
# +20 u8 weekday widths[8] (Mon = 0), +28 u8 day widths[32] (by day).
# Ink starts at column 3 of each sprite; an object's x is the middle of its sprite.
# The caller reloads r0-r3, ip and lr after the site and pops r4.
PROFILE_DATE_TEMPLATE = """
    strh    r1, [r0, #0x74]
    push    {{r5, r6, r7, r8}}
    sub     r1, r1, #0x33
    ldr     r0, =0x{date:08x}
    ldrsb   r2, [r0, #0xfe]
    ldrsb   r3, [r0, #0xff]
    add     r3, r3, #1
    ldr     r8, =0x{data:08x}
    ldr     r5, =0x{frame58:08x}
    ldrh    r4, [r8, #8]
    add     r4, r4, r2, lsl #5
    strh    r4, [r5, #4]
    mov     r6, #0x4000
    strh    r6, [r5, #8]
    mov     r7, #0xc000
    strh    r7, [r5, #10]
    ldrh    r4, [r8, #10]
    sub     r7, r3, #1
    add     r4, r4, r7, lsl #3
    strh    r4, [r5, #20]
    strh    r6, [r5, #24]
    mov     r7, #0x8000
    strh    r7, [r5, #26]
    add     r4, r8, #16
    ldrb    r4, [r4, r2]
    add     r5, r8, #20
    ldrb    r5, [r5, r1]
    add     r6, r8, #28
    ldrb    r6, [r6, r3]
    ldrb    r7, [r8, #14]
    ldrb    r0, [r8, #15]
    add     r2, r4, r5
    add     r2, r2, r6
    add     r2, r2, r7
    add     r2, r2, r0
    ldrh    r3, [r8, #12]
    sub     r2, r3, r2, lsr #1
    ldr     r1, =0x{obj56:08x}
    add     r3, r2, #29
    lsl     r3, r3, #4
    strh    r3, [r1, #0xe]
    mov     r3, #58
    strh    r3, [r1, #8]
    add     r1, r1, #0x84
    mov     r3, #0
    strh    r3, [r1, #0x10]
    add     r2, r2, r4
    add     r2, r2, r7
    add     r3, r2, #13
    lsl     r3, r3, #4
    add     ip, r1, #0x108
    strh    r3, [ip, #0xe]
    add     r2, r2, r5
    add     r2, r2, r0
    add     r3, r2, #13
    lsl     r3, r3, #4
    add     ip, r1, #0x84
    strh    r3, [ip, #0xe]
    mov     r3, #59
    strh    r3, [ip, #8]
    pop     {{r5, r6, r7, r8}}
    b       0x{ret:08x}
.ltorg
"""


def assemble_profile_date_hook() -> bytes:
    """Assemble Hook 10 at PROFILE_DATE_HOOK_ADDR (code only; the data block is separate)."""
    k = ks.Ks(ks.KS_ARCH_ARM, ks.KS_MODE_ARM)
    encoded, _ = k.asm(PROFILE_DATE_TEMPLATE.format(
        date=DATE_BOX_DATE, data=PROFILE_DATE_DATA, frame58=SCHED_FRAMES + 58 * 16,
        obj56=SCHED_OBJS + 56 * 0x84, ret=PROFILE_DATE_RETURN), addr=PROFILE_DATE_HOOK_ADDR)
    return bytes(encoded)


def arm_bl(src: int, dst: int) -> int:
    """Encode an ARM-mode `BL dst` placed at address src."""
    return 0x0B000000 | arm_branch(src, dst)


def assemble_name_copy_hook() -> bytes:
    """Assemble Hook 5 at NAME_COPY_HOOK_ADDR (also used by test_name_hook.py)."""
    k = ks.Ks(ks.KS_ARCH_ARM, ks.KS_MODE_ARM)
    encoded, _ = k.asm(NAME_COPY_HOOK_TEMPLATE.format(nc_ret=NAME_COPY_RETURN),
                       addr=NAME_COPY_HOOK_ADDR)
    return bytes(encoded)


def arm_branch(src: int, dst: int) -> int:
    """Encode an ARM-mode `B dst` placed at address src."""
    rel = (dst - (src + 8)) >> 2
    if rel < -(1 << 23) or rel >= (1 << 23):
        raise ValueError(f"B 0x{dst:08x} out of range from 0x{src:08x}")
    return 0xEA000000 | (rel & 0x00FFFFFF)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--script-bin", type=Path, default=SCRIPT_BIN)
    ap.add_argument("--remap-bin",  type=Path, default=REMAP_BIN)
    ap.add_argument("--out", type=Path, default=OUT_BIN)
    ap.add_argument("--trace", action="store_true",
                    help="Debug build: record every Script_Launch call at TRACE_BASE.")
    args = ap.parse_args()

    if not args.script_bin.is_file():
        print(f"ERROR: {args.script_bin} not found"); return 1
    if not args.remap_bin.is_file():
        print(f"ERROR: {args.remap_bin} not found"); return 1

    script_size = padded_size(args.script_bin.stat().st_size)
    remap_size  = padded_size(args.remap_bin.stat().st_size)
    print(f"script_en.bin   padded size: {script_size:>9,}  (0x{SCRIPT_REGION_BASE:08x}.."
          f"0x{SCRIPT_REGION_BASE + script_size:08x})")
    print(f"script_remap    padded size: {remap_size:>9,}  (0x{REMAP_BASE:08x}.."
          f"0x{REMAP_BASE + remap_size:08x})")
    err = check_sizes(script_size, remap_size)
    if err:
        print(f"ERROR: {err}"); return 1

    # Hooks 1-4 and the routine they share, each padded up to the next one.
    parts = assemble_text_hooks(args.trace)
    parts[XLAT_ADDR] = assemble_xlat(script_size, remap_size, args.trace)
    names = {HOOK_ADDR: "Hook 1 (Script_Launch)", TRANSLATE_HOOK_ADDR: "Hook 2 (Translate)",
             XLAT_ADDR: "Shared loader/lookup", TEXT_RENDER_HOOK_ADDR: "Hook 3 (TextRender)",
             CARD_GAME_HOOK_ADDR: "Hook 4 (CardGame)"}
    blob1 = b""
    for addr in sorted(parts):
        if HOOK_ADDR + len(blob1) > addr:
            print(f"ERROR: the code before {names[addr]} runs past 0x{addr:08x}"); return 1
        blob1 = blob1.ljust(addr - HOOK_ADDR, b"\x00") + parts[addr]
        print(f"{names[addr] + ':':<24}{len(parts[addr])} bytes "
              f"(RAM 0x{addr:08x}..0x{addr + len(parts[addr]):08x})")
    if args.trace:
        print(f"Trace buffer ON at 0x{TRACE_BASE:08x} (debug build)")
    if HOOK_ADDR + len(blob1) > NAME_COPY_HOOK_ADDR:
        print("ERROR: hook 4 too large; bump NAME_COPY_HOOK_ADDR"); return 1
    blob1 = blob1.ljust(NAME_COPY_HOOK_ADDR - HOOK_ADDR, b"\x00")

    # Assemble Hook 5 (half-width player name, CMD 01 copy loop)
    blob5 = assemble_name_copy_hook()
    print(f"Hook 5 (NameCopy):      {len(blob5) // 4} instructions -> {len(blob5)} bytes "
          f"(RAM 0x{NAME_COPY_HOOK_ADDR:08x}..0x{NAME_COPY_HOOK_ADDR+len(blob5):08x})")
    if NAME_COPY_HOOK_ADDR + len(blob5) > HOOK_BLOB_LIMIT:
        print(f"ERROR: hook 5 runs into the trace buffer at 0x{HOOK_BLOB_LIMIT:08x}")
        return 1

    # Combined blob (autoload copies it as one block)
    # Pad blob5 up to NAME_TAG_HOOK_ADDR, then Hook 6 (player name tag)
    if NAME_COPY_HOOK_ADDR + len(blob5) > NAME_TAG_HOOK_ADDR:
        print(f"ERROR: hook 5 too large; bump NAME_TAG_HOOK_ADDR")
        return 1
    blob5 = blob5 + b"\x00" * (NAME_TAG_HOOK_ADDR - (NAME_COPY_HOOK_ADDR + len(blob5)))
    blob6 = assemble_name_tag_hook()
    print(f"Hook 6 (NameTag):       {len(blob6) // 4} words -> {len(blob6)} bytes "
          f"(RAM 0x{NAME_TAG_HOOK_ADDR:08x}..0x{NAME_TAG_HOOK_ADDR+len(blob6):08x}), "
          f"scratch 0x{NAME_TAG_SCRATCH:08x}")
    if NAME_TAG_HOOK_ADDR + len(blob6) > NAME_TAG_SCRATCH:
        print(f"ERROR: hook 6 runs into its scratch buffer at 0x{NAME_TAG_SCRATCH:08x}")
        return 1

    # Pad past Hook 6's scratch to Hook 7 (Schedule tab), then its data block.
    blob6 = blob6 + b"\x00" * (SCHED_TAB_HOOK_ADDR - (NAME_TAG_HOOK_ADDR + len(blob6)))
    blob7 = assemble_sched_tab_hook()
    print(f"Hook 7 (SchedTab):      {len(blob7) // 4} words -> {len(blob7)} bytes "
          f"(RAM 0x{SCHED_TAB_HOOK_ADDR:08x}..0x{SCHED_TAB_HOOK_ADDR+len(blob7):08x}), "
          f"data 0x{SCHED_TAB_DATA:08x}")
    if SCHED_TAB_HOOK_ADDR + len(blob7) > SCHED_TAB_DATA:
        print(f"ERROR: hook 7 runs into its data block at 0x{SCHED_TAB_DATA:08x}")
        return 1
    blob7 = blob7 + b"\x00" * (SCHED_TAB_DATA - (SCHED_TAB_HOOK_ADDR + len(blob7)))
    blob7 += SCHED_TAB_MAGIC + b"\x00" * (64 - len(SCHED_TAB_MAGIC))   # step 7 fills it
    # Hook 8 (date box line 1), then its data block (filled by step 7).
    blob7 = blob7 + b"\x00" * (DATE_BOX_HOOK_ADDR - (SCHED_TAB_DATA + 64))
    blob8 = assemble_date_box_hook()
    print(f"Hook 8 (DateBox):       {len(blob8) // 4} words -> {len(blob8)} bytes "
          f"(RAM 0x{DATE_BOX_HOOK_ADDR:08x}..0x{DATE_BOX_HOOK_ADDR+len(blob8):08x}), "
          f"data 0x{DATE_BOX_DATA:08x} ({DATE_BOX_DATA_SIZE} B), buffer 0x{DATE_BOX_BUF:08x}")
    if DATE_BOX_HOOK_ADDR + len(blob8) > DATE_BOX_DATA:
        print(f"ERROR: hook 8 runs into its data block at 0x{DATE_BOX_DATA:08x}")
        return 1
    if DATE_BOX_DATA + DATE_BOX_DATA_SIZE > DATE_BOX_BUF:
        print(f"ERROR: hook 8 data runs into its buffer at 0x{DATE_BOX_BUF:08x}")
        return 1
    if DATE_BOX_HOOK_ADDR + len(blob8) > PRICE_YEN_HOOK_ADDR:
        print(f"ERROR: hook 8 runs into Hook 9 at 0x{PRICE_YEN_HOOK_ADDR:08x}")
        return 1
    blob8 = blob8 + b"\x00" * (PRICE_YEN_HOOK_ADDR - (DATE_BOX_HOOK_ADDR + len(blob8)))
    blob9 = assemble_price_yen_hook()
    print(f"Hook 9 (PriceYen):      {len(blob9) // 4} words -> {len(blob9)} bytes "
          f"(RAM 0x{PRICE_YEN_HOOK_ADDR:08x}..0x{PRICE_YEN_HOOK_ADDR+len(blob9):08x})")
    if PRICE_YEN_HOOK_ADDR + len(blob9) > DATE_BOX_DATA:
        print(f"ERROR: hook 9 runs into Hook 8's data at 0x{DATE_BOX_DATA:08x}")
        return 1
    blob8 = blob8 + blob9 + b"\x00" * (DATE_BOX_DATA - (PRICE_YEN_HOOK_ADDR + len(blob9)))
    blob8 += DATE_BOX_MAGIC + b"\x00" * (DATE_BOX_DATA_SIZE - len(DATE_BOX_MAGIC))
    blob7 += blob8

    # Hook 10 (profile date) and its data block, past Hook 8's buffer.
    blob10 = assemble_profile_date_hook()
    print(f"Hook 10 (ProfileDate):  {len(blob10) // 4} words -> {len(blob10)} bytes "
          f"(RAM 0x{PROFILE_DATE_HOOK_ADDR:08x}..0x{PROFILE_DATE_HOOK_ADDR+len(blob10):08x}), "
          f"data 0x{PROFILE_DATE_DATA:08x}")
    if PROFILE_DATE_HOOK_ADDR + len(blob10) > PROFILE_DATE_DATA:
        print(f"ERROR: hook 10 runs into its data block at 0x{PROFILE_DATE_DATA:08x}")
        return 1
    blob7 += b"\x00" * (PROFILE_DATE_HOOK_ADDR - (DATE_BOX_DATA + DATE_BOX_DATA_SIZE))
    blob7 += blob10.ljust(PROFILE_DATE_DATA - PROFILE_DATE_HOOK_ADDR, b"\x00")
    blob7 += PROFILE_DATE_MAGIC.ljust(64, b"\x00")

    blob = blob1 + blob5 + blob6 + blob7
    if HOOK_ADDR + len(blob) > HOOK_BLOB_LIMIT:
        print(f"ERROR: hook blob ends at 0x{HOOK_ADDR+len(blob):08x}, "
              f"past 0x{HOOK_BLOB_LIMIT:08x}")
        return 1
    args.out.write_bytes(blob)
    print(f"Wrote {args.out} (combined {len(blob)} bytes)")

    # Build the 4-byte replacement instruction for Script_Launch[0]:
    pc_after = SCRIPT_LAUNCH + 8
    rel = (HOOK_ADDR - pc_after) >> 2
    if rel < -(1 << 23) or rel >= (1 << 23):
        print(f"ERROR: hook too far for B"); return 1
    branch_instr = 0xEA000000 | (rel & 0x00FFFFFF)
    OUT_REPLACE_BIN.write_bytes(struct.pack("<I", branch_instr))
    print(f"Wrote {OUT_REPLACE_BIN}: B 0x{HOOK_ADDR:08x} (encoded 0x{branch_instr:08x})")

    # Replacement for Translate_Script_To_TileIndices[0]:
    pc_after_t = TRANSLATE_SCRIPT_FN + 8
    rel_t = (TRANSLATE_HOOK_ADDR - pc_after_t) >> 2
    if rel_t < -(1 << 23) or rel_t >= (1 << 23):
        print(f"ERROR: translate hook too far for B"); return 1
    branch_instr_t = 0xEA000000 | (rel_t & 0x00FFFFFF)
    out_t_replace = OUT_REPLACE_BIN.parent / "translate_replacement.bin"
    out_t_replace.write_bytes(struct.pack("<I", branch_instr_t))
    print(f"Wrote {out_t_replace}: B 0x{TRANSLATE_HOOK_ADDR:08x} (encoded 0x{branch_instr_t:08x})")

    # Replacement for FUN_02022688[0] (card game):
    pc_after_cg = CARD_GAME_FN + 8
    rel_cg = (CARD_GAME_HOOK_ADDR - pc_after_cg) >> 2
    if rel_cg < -(1 << 23) or rel_cg >= (1 << 23):
        print(f"ERROR: card game hook too far for B"); return 1
    branch_instr_cg = 0xEA000000 | (rel_cg & 0x00FFFFFF)
    out_cg_replace = OUT_REPLACE_BIN.parent / "cardgame_replacement.bin"
    out_cg_replace.write_bytes(struct.pack("<I", branch_instr_cg))
    print(f"Wrote {out_cg_replace}: B 0x{CARD_GAME_HOOK_ADDR:08x} (encoded 0x{branch_instr_cg:08x})")

    # Replacement for FUN_0202603c[0]:
    pc_after_tr = TEXT_RENDER_FN + 8
    rel_tr = (TEXT_RENDER_HOOK_ADDR - pc_after_tr) >> 2
    if rel_tr < -(1 << 23) or rel_tr >= (1 << 23):
        print(f"ERROR: text render hook too far for B"); return 1
    branch_instr_tr = 0xEA000000 | (rel_tr & 0x00FFFFFF)
    out_tr_replace = OUT_REPLACE_BIN.parent / "textrender_replacement.bin"
    out_tr_replace.write_bytes(struct.pack("<I", branch_instr_tr))
    print(f"Wrote {out_tr_replace}: B 0x{TEXT_RENDER_HOOK_ADDR:08x} (encoded 0x{branch_instr_tr:08x})")

    # Replacement for the name copy loop at 0x02029DC8 (Hook 5):
    branch_instr_nc = arm_branch(NAME_COPY_SITE, NAME_COPY_HOOK_ADDR)
    out_nc_replace = OUT_REPLACE_BIN.parent / "name_copy_replacement.bin"
    out_nc_replace.write_bytes(struct.pack("<I", branch_instr_nc))
    print(f"Wrote {out_nc_replace}: B 0x{NAME_COPY_HOOK_ADDR:08x} (encoded 0x{branch_instr_nc:08x})")

    # Replacement for the name tag render call at 0x02029B64 (Hook 6):
    bl_instr_nt = arm_bl(NAME_TAG_SITE, NAME_TAG_HOOK_ADDR)
    out_nt_replace = OUT_REPLACE_BIN.parent / "name_tag_replacement.bin"
    out_nt_replace.write_bytes(struct.pack("<I", bl_instr_nt))
    print(f"Wrote {out_nt_replace}: BL 0x{NAME_TAG_HOOK_ADDR:08x} (encoded 0x{bl_instr_nt:08x})")

    # Replacement for the Schedule tab weekday computation at 0x020386BC (Hook 7):
    b_instr_st = arm_branch(SCHED_TAB_SITE, SCHED_TAB_HOOK_ADDR)
    out_st_replace = OUT_REPLACE_BIN.parent / "sched_tab_replacement.bin"
    out_st_replace.write_bytes(struct.pack("<I", b_instr_st))
    print(f"Wrote {out_st_replace}: B 0x{SCHED_TAB_HOOK_ADDR:08x} (encoded 0x{b_instr_st:08x})")

    # Replacement for the HUD weekday frame store at 0x02034414 (Hook 8):
    b_instr_db = arm_branch(DATE_BOX_SITE, DATE_BOX_HOOK_ADDR)
    out_db_replace = OUT_REPLACE_BIN.parent / "date_box_replacement.bin"
    out_db_replace.write_bytes(struct.pack("<I", b_instr_db))
    print(f"Wrote {out_db_replace}: B 0x{DATE_BOX_HOOK_ADDR:08x} (encoded 0x{b_instr_db:08x})")

    # Replacement for the price routine's 円 store at 0x020356E4 (Hook 9):
    b_instr_py = arm_branch(PRICE_YEN_SITE, PRICE_YEN_HOOK_ADDR)
    out_py_replace = OUT_REPLACE_BIN.parent / "price_yen_replacement.bin"
    out_py_replace.write_bytes(struct.pack("<I", b_instr_py))
    print(f"Wrote {out_py_replace}: B 0x{PRICE_YEN_HOOK_ADDR:08x} (encoded 0x{b_instr_py:08x})")

    # Replacement for the profile page's weekday store at 0x02053178 (Hook 10):
    b_instr_pd = arm_branch(PROFILE_DATE_SITE, PROFILE_DATE_HOOK_ADDR)
    out_pd_replace = OUT_REPLACE_BIN.parent / "profile_date_replacement.bin"
    out_pd_replace.write_bytes(struct.pack("<I", b_instr_pd))
    print(f"Wrote {out_pd_replace}: B 0x{PROFILE_DATE_HOOK_ADDR:08x} (encoded 0x{b_instr_pd:08x})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
