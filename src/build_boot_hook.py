"""Assemble the Script_Launch hook (runtime translation design).

Strategy
--------
Architecture: "JP control flow, EN text bank"

The Script_Launch hook (at 0x023C0000) does two things:
  1. On first call, loads two files from NitroFS into RAM:
       /sou/script_en.bin     -> RAM 0x02300000  (EN text bank)
       /sou/script_remap.bin  -> RAM 0x023B0000  (sparse remap table)
  2. Records a trace entry for debugging.

It does NOT translate r0 -- the parser walks JP bytecode for control flow.
Translation happens in the second hook (Translate_Script_To_TileIndices),
which redirects text message pointers from JP addresses to EN text bank
addresses via binary search of the remap table.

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
HOOK_ADDR              = 0x023C0000
NITROFS_OPEN_READ_ALLOC = 0x0201BF24
MEM_FREE                = 0x0201C120
SCRIPT_REGION_BASE      = 0x02300000
REMAP_BASE              = 0x02350000

# ── Trace buffer (records every Script_Launch r0 the hook sees) ────────────
# Layout at TRACE_BASE:
#   +0x00: u32 next_byte_offset (init 0; first slot at +0x10)
#   +0x04: u32 capacity_bytes  (informational; total room for entries)
#   +0x08: u32 dropped_count   (# entries skipped after buffer full)
#   +0x0C: u32 magic           ("TRC1" 0x31435254)
#   +0x10..: entries, each 8 bytes (u32 r0_in, u32 r0_out_after_translation)
#
# The buffer holds 4096 entries (32 KB) so it can record an entire play
# session before wrapping. Lives above script + remap, below TCM. Heap
# isn't BSS-cleared, so phase 1 writes the magic and zeroes the index
# the first time the hook runs.
TRACE_BASE              = 0x023D0000
TRACE_CAPACITY_BYTES    = 0x8000          # 32 KB = 4096 entries
TRACE_MAGIC             = 0x31435254      # "TRC1"

# Original script region bounds
REGION_START            = 0x020658A0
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
# Must be after the Script_Launch hook (currently ~628 bytes).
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
OBJ_VRAM_MAIN           = 0x06400000     # the box is on the top screen: main engine when
OBJ_VRAM_SUB            = 0x06600000     # POWCNT1 bit 15 (LCD swap) is set, else sub (Jobs)
# Everything in boot_hook.bin is copied to 0x023C0000 by the autoload entry,
# so the blob must end below the trace buffer.
HOOK_BLOB_LIMIT         = TRACE_BASE


HOOK_TEMPLATE = """
@ ARM-mode runtime-translation hook for Script_Launch.
@ Entered via `B 0x023C0000` planted at Script_Launch[0]. LR is the BL
@ caller's return address. r0 = script_ptr arg. r1 = mode arg.

@ -- Save r0_in AND r1_in for the trace pass and chain --
@ This must happen before any code that clobbers r0 / r1. We park them
@ in fixed memory slots so we don't have to thread them through the stack.
@ r1 = mode argument to Script_Launch -- it MUST be preserved across the
@ trace block, otherwise Script_Launch sees garbage and silently returns 0.
ldr     r12, =r0_in_slot
str     r0, [r12]
ldr     r12, =r1_in_slot
str     r1, [r12]

@ -- Phase 1: One-time init (load files from NitroFS, init trace buf) --
ldr     r12, =flag_loc
ldrb    r12, [r12]
cmp     r12, #0
bne     phase2_translate

push    {{r0, r1, r2, r3, r4, r5, r6, r7, lr}}

@ Set the flag now so any unlikely re-entry through this site short-circuits.
ldr     r4, =flag_loc
mov     r5, #1
strb    r5, [r4]

@ Initialize trace header at TRACE_BASE: index=0, capacity, dropped=0, magic.
ldr     r4, =0x{trace_base:08x}
mov     r5, #0
str     r5, [r4]                     @ next_byte_offset = 0
ldr     r5, =0x{trace_capacity:08x}
str     r5, [r4, #4]                 @ capacity_bytes
mov     r5, #0
str     r5, [r4, #8]                 @ dropped_count = 0
ldr     r5, =0x{trace_magic:08x}
str     r5, [r4, #12]                @ magic

@ Load /sou/script_en.bin -> SCRIPT_REGION_BASE
adr     r0, fname_script
mov     r1, #0
ldr     r2, =0x{script_size:08x}
mov     r3, #0
ldr     r4, =0x{open_addr:08x}
blx     r4
cmp     r0, #0
beq     skip_script_load
mov     r4, r0
ldr     r5, =0x{script_dest:08x}
ldr     r6, =0x{script_size:08x}
mov     r7, r4
copy_script:
ldr     r0, [r7], #4
str     r0, [r5], #4
subs    r6, r6, #4
bgt     copy_script
mov     r0, r4
ldr     r4, =0x{free_addr:08x}
blx     r4
skip_script_load:

@ Load /sou/script_remap.bin -> REMAP_BASE
adr     r0, fname_remap
mov     r1, #0
ldr     r2, =0x{remap_size:08x}
mov     r3, #0
ldr     r4, =0x{open_addr:08x}
blx     r4
cmp     r0, #0
beq     skip_remap_load
mov     r4, r0
ldr     r5, =0x{remap_dest:08x}
ldr     r6, =0x{remap_size:08x}
mov     r7, r4
copy_remap:
ldr     r0, [r7], #4
str     r0, [r5], #4
subs    r6, r6, #4
bgt     copy_remap
mov     r0, r4
ldr     r4, =0x{free_addr:08x}
blx     r4
skip_remap_load:

pop     {{r0, r1, r2, r3, r4, r5, r6, r7, lr}}

@ -- Phase 2: Translate r0 if in remap (enables narration translation) --
@ Dialog scene entries start with control opcodes (0x10-0x16) and are NOT
@ in the remap, so r0 passes through unchanged for dialog.  Narration
@ entries start with glyph bytes and ARE in the remap, so r0 gets
@ redirected to the EN text bank.  The text bank has 0x00 separators
@ after each message so the parser exits cleanly after rendering.
phase2_translate:
ldr     r12, =0x{region_start:08x}
cmp     r0, r12
blo     trace_record
ldr     r12, =0x{region_end:08x}
cmp     r0, r12
bhs     trace_record

push    {{r4, r5, r6, r7, r8, r9, lr}}
ldr     r4, =0x{remap_dest:08x}
ldr     r5, [r4], #4
cmp     r5, #0
beq     end_search
mov     r6, #0
mov     r7, r5
search_loop:
cmp     r6, r7
bge     end_search
add     r8, r6, r7
asr     r8, r8, #1
add     r9, r4, r8, lsl #3
ldr     lr, [r9]
cmp     r0, lr
beq     search_found
bhi     search_higher
mov     r7, r8
b       search_loop
search_higher:
add     r6, r8, #1
b       search_loop
search_found:
ldr     r0, [r9, #4]
end_search:
pop     {{r4, r5, r6, r7, r8, r9, lr}}

@ -- Trace: Append (r0_in, r0_out, r1_mode, reserved) to trace --
@ Each entry is 16 bytes now so we can also record the mode argument
@ (r1) to detect modes 1/2 that silently get dropped by Script_Launch
@ when a script is already running.
trace_record:
mov     r12, r0                      @ r12 = r0_out (preserve across trace)
ldr     r3, =0x{trace_base:08x}      @ r3 = trace header base
ldr     r1, [r3]                     @ r1 = next_byte_offset
ldr     r2, =0x{trace_payload_cap:08x}    @ r2 = payload capacity in bytes
cmp     r1, r2
bhs     trace_full
add     r2, r3, #16                  @ r2 = &entries[0]
add     r2, r2, r1                   @ r2 = &entries[next_byte_offset]
ldr     r0, =r0_in_slot
ldr     r0, [r0]                     @ r0 = r0_in
str     r0, [r2]                     @ entries[i].r0_in        (+0)
str     r12, [r2, #4]                @ entries[i].r0_out       (+4)
ldr     r0, =r1_in_slot
ldr     r0, [r0]                     @ r0 = r1_in (mode)
str     r0, [r2, #8]                 @ entries[i].r1_mode      (+8)
mov     r0, #0
str     r0, [r2, #12]                @ entries[i].reserved     (+12)
add     r1, r1, #16                  @ next_byte_offset += 16
str     r1, [r3]                     @ store updated index
b       trace_done
trace_full:
ldr     r0, [r3, #8]                 @ dropped_count
add     r0, r0, #1
str     r0, [r3, #8]
trace_done:
mov     r0, r12                      @ restore r0 = r0_out
@ Restore r1 (mode arg) -- trace_record clobbered it. Script_Launch is
@ extremely sensitive to r1 -- modes outside 0,1,2,3,0x80 silently
@ return 0 without setting the cursor.
ldr     r1, =r1_in_slot
ldr     r1, [r1]

@ -- Phase 3: Replay overwritten Script_Launch[0] and chain to +4 --
replay_and_chain:
push    {{r4, r5, r6, lr}}          @ this is the original Script_Launch[0]
ldr     r12, =0x{cont:08x}          @ Script_Launch + 4
bx      r12

flag_loc:
.byte 0
.balign 4
r0_in_slot:
.word 0
r1_in_slot:
.word 0
t_r0_in_slot:
.word 0
fname_script:
.asciz "/sou/script_en.bin"
.balign 4
fname_remap:
.asciz "/sou/script_remap.bin"
.balign 4
"""


# Second hook: hooks Translate_Script_To_TileIndices entry to translate JP r0
# to EN r0 BEFORE the function walks the bytes. This catches every direct
# render path that bypasses Script_Launch (table-driven calls in FUN_0202A284,
# FUN_0202B9D0, FUN_02037D24, etc.).
#
# Translate_Script_To_TileIndices takes a single arg in r0 and uses Mem_Alloc
# right at entry (which clobbers r1-r3), so we don't need to preserve r1.
# Just save r0_in, translate via the same remap, then replay+chain.
#
# This hook is positioned at TRANSLATE_HOOK_ADDR (offset within our autoload
# blob). It relies on the remap being loaded to REMAP_BASE before any text
# rendering. Hook 3 (FUN_0202603c) self-initialises on first call, so the
# remap is loaded regardless of which hook fires first. In practice
# Translate is always called after Script_Launch or Hook 3 has already run.
TRANSLATE_HOOK_TEMPLATE = """
@ ARM-mode runtime-translation hook for Translate_Script_To_TileIndices.
@ Entered via `B 0x{t_hook_addr:08x}` planted at fn[0]. r0 = script_ptr.

ldr     r12, =t_r0_in_slot_2
str     r0, [r12]

@ Bounds check: if r0 not in JP region, skip translation.
ldr     r12, =0x{region_start:08x}
cmp     r0, r12
blo     t_replay
ldr     r12, =0x{region_end:08x}
cmp     r0, r12
bhs     t_replay

@ Binary search remap for r0
push    {{r4, r5, r6, r7, r8, r9, lr}}
ldr     r4, =0x{remap_dest:08x}
ldr     r5, [r4], #4
cmp     r5, #0
beq     t_end_search
mov     r6, #0
mov     r7, r5
t_search_loop:
cmp     r6, r7
bge     t_end_search
add     r8, r6, r7
asr     r8, r8, #1
add     r9, r4, r8, lsl #3
ldr     lr, [r9]
cmp     r0, lr
beq     t_search_found
bhi     t_search_higher
mov     r7, r8
b       t_search_loop
t_search_higher:
add     r6, r8, #1
b       t_search_loop
t_search_found:
ldr     r0, [r9, #4]
t_end_search:
pop     {{r4, r5, r6, r7, r8, r9, lr}}

@ Replay the original first instruction of Translate_Script_To_TileIndices
@ and chain to +4. Original instr is `push {{r3-r11, lr}}` (0xE92D4FF8).
t_replay:
push    {{r3, r4, r5, r6, r7, r8, r9, r10, r11, lr}}
ldr     r12, =0x{t_cont:08x}
bx      r12

t_r0_in_slot_2:
.word 0
"""


# Third hook: hooks FUN_0202603c (universal text renderer) to redirect
# script-region text pointers to the EN text bank. This catches ALL
# menu/item/job/question text that bypasses Translate_Script_To_TileIndices.
# For dialog text, param_1 is Translate's output (heap address, not in
# script region), so the hook passes through without redirecting.
#
# This hook self-initialises: on first call it loads the EN text bank and
# remap from NitroFS, because FUN_0202603c can fire before Script_Launch
# (e.g. calendar events, job listings, questions shown at game start).
TEXT_RENDER_HOOK_TEMPLATE = """
@ ARM-mode hook for FUN_0202603c (universal text renderer).
@ r0 = text_ptr (param_1). If in JP region and in remap, redirect to EN.
@
@ This hook can fire BEFORE Script_Launch (e.g. calendar events, job
@ listings, questions shown at game start). So it self-initialises:
@ loads the EN text bank + remap from NitroFS on first call.

@ -- One-time init: load EN text bank + remap if not yet loaded --
ldr     r12, =tr_init_flag
ldrb    r12, [r12]
cmp     r12, #0
bne     tr_skip_init

push    {{r0, r1, r2, r3, r4, r5, r6, r7, lr}}

ldr     r4, =tr_init_flag
mov     r5, #1
strb    r5, [r4]

@ Load /sou/script_en.bin -> SCRIPT_REGION_BASE
adr     r0, tr_fname_script
mov     r1, #0
ldr     r2, =0x{script_size:08x}
mov     r3, #0
ldr     r4, =0x{open_addr:08x}
blx     r4
cmp     r0, #0
beq     tr_skip_script
mov     r4, r0
ldr     r5, =0x{script_dest:08x}
ldr     r6, =0x{script_size:08x}
mov     r7, r4
tr_copy_script:
ldr     r0, [r7], #4
str     r0, [r5], #4
subs    r6, r6, #4
bgt     tr_copy_script
mov     r0, r4
ldr     r4, =0x{free_addr:08x}
blx     r4
tr_skip_script:

@ Load /sou/script_remap.bin -> REMAP_BASE
adr     r0, tr_fname_remap
mov     r1, #0
ldr     r2, =0x{remap_size:08x}
mov     r3, #0
ldr     r4, =0x{open_addr:08x}
blx     r4
cmp     r0, #0
beq     tr_skip_remap
mov     r4, r0
ldr     r5, =0x{remap_dest:08x}
ldr     r6, =0x{remap_size:08x}
mov     r7, r4
tr_copy_remap:
ldr     r0, [r7], #4
str     r0, [r5], #4
subs    r6, r6, #4
bgt     tr_copy_remap
mov     r0, r4
ldr     r4, =0x{free_addr:08x}
blx     r4
tr_skip_remap:

pop     {{r0, r1, r2, r3, r4, r5, r6, r7, lr}}

tr_skip_init:

@ -- Bounds check + binary search remap --
ldr     r12, =0x{region_start:08x}
cmp     r0, r12
blo     tr_replay
ldr     r12, =0x{region_end:08x}
cmp     r0, r12
bhs     tr_replay

push    {{r4, r5, r6, r7, r8, r9, lr}}
ldr     r4, =0x{remap_dest:08x}
ldr     r5, [r4], #4
cmp     r5, #0
beq     tr_end_search
mov     r6, #0
mov     r7, r5
tr_search_loop:
cmp     r6, r7
bge     tr_end_search
add     r8, r6, r7
asr     r8, r8, #1
add     r9, r4, r8, lsl #3
ldr     lr, [r9]
cmp     r0, lr
beq     tr_search_found
bhi     tr_search_higher
mov     r7, r8
b       tr_search_loop
tr_search_higher:
add     r6, r8, #1
b       tr_search_loop
tr_search_found:
ldr     r0, [r9, #4]
tr_end_search:
pop     {{r4, r5, r6, r7, r8, r9, lr}}

tr_replay:
push    {{r4, r5, r6, r7, r8, r9, r10, r11, lr}}
ldr     r12, =0x{tr_cont:08x}
bx      r12

tr_init_flag:
.byte 0
.balign 4
tr_fname_script:
.asciz "/sou/script_en.bin"
.balign 4
tr_fname_remap:
.asciz "/sou/script_remap.bin"
.balign 4
"""


CARD_GAME_HOOK_TEMPLATE = """
@ Hook 4: Sevens card game reaction display (FUN_02022688).
@ r0 = struct pointer. *(r0+4) = text address in script region.
@ We remap the text pointer before the function copies it to stack.

push    {{r4, r5, r6, r7, r8, r9, lr}}

@ Read text pointer from struct
ldr     r1, [r0, #4]

@ Bounds check
ldr     r12, =0x{region_start:08x}
cmp     r1, r12
blo     cg_end_search
ldr     r12, =0x{region_end:08x}
cmp     r1, r12
bhs     cg_end_search

@ Binary search remap for r1
ldr     r4, =0x{remap_dest:08x}
ldr     r5, [r4], #4
cmp     r5, #0
beq     cg_end_search
mov     r6, #0
mov     r7, r5
cg_search_loop:
cmp     r6, r7
bge     cg_end_search
add     r8, r6, r7
asr     r8, r8, #1
add     r9, r4, r8, lsl #3
ldr     lr, [r9]
cmp     r1, lr
beq     cg_search_found
bhi     cg_search_higher
mov     r7, r8
b       cg_search_loop
cg_search_higher:
add     r6, r8, #1
b       cg_search_loop
cg_search_found:
@ Patch the struct's text pointer to EN text bank address
ldr     r1, [r9, #4]
str     r1, [r0, #4]
cg_end_search:
pop     {{r4, r5, r6, r7, r8, r9, lr}}

@ Replay displaced instruction and chain
push    {{r3, lr}}
ldr     r12, =0x{cg_cont:08x}
bx      r12
"""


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


def round_up_to_4(n: int) -> int:
    return (n + 3) & ~3


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--script-bin", type=Path, default=SCRIPT_BIN)
    ap.add_argument("--remap-bin",  type=Path, default=REMAP_BIN)
    ap.add_argument("--out", type=Path, default=OUT_BIN)
    args = ap.parse_args()

    if not args.script_bin.is_file():
        print(f"ERROR: {args.script_bin} not found"); return 1
    if not args.remap_bin.is_file():
        print(f"ERROR: {args.remap_bin} not found"); return 1

    script_size = round_up_to_4(args.script_bin.stat().st_size)
    remap_size  = round_up_to_4(args.remap_bin.stat().st_size)
    print(f"script_en.bin   padded size: {script_size:>9,}")
    print(f"script_remap    padded size: {remap_size:>9,}")
    print(f"REMAP_BASE = 0x{REMAP_BASE:08x}, "
          f"SCRIPT_BASE_END = 0x{SCRIPT_REGION_BASE+script_size:08x}")
    if SCRIPT_REGION_BASE + script_size > REMAP_BASE:
        print(f"ERROR: script region overlaps remap base; bump REMAP_BASE"); return 1

    # The trace header is 16 bytes; remaining capacity is for entries.
    trace_payload_cap = TRACE_CAPACITY_BYTES - 16
    asm_src = HOOK_TEMPLATE.format(
        script_size=script_size,
        remap_size=remap_size,
        open_addr=NITROFS_OPEN_READ_ALLOC,
        free_addr=MEM_FREE,
        script_dest=SCRIPT_REGION_BASE,
        remap_dest=REMAP_BASE,
        region_start=REGION_START,
        region_end=REGION_END,
        cont=SCRIPT_LAUNCH_NEXT,
        trace_base=TRACE_BASE,
        trace_capacity=TRACE_CAPACITY_BYTES,
        trace_payload_cap=trace_payload_cap,
        trace_magic=TRACE_MAGIC,
    )
    k = ks.Ks(ks.KS_ARCH_ARM, ks.KS_MODE_ARM)
    encoded, count = k.asm(asm_src, addr=HOOK_ADDR)
    blob1 = bytes(encoded)
    print(f"Hook 1 (Script_Launch): {count} statements -> {len(blob1)} bytes "
          f"(RAM 0x{HOOK_ADDR:08x}..0x{HOOK_ADDR+len(blob1):08x})")
    if HOOK_ADDR + len(blob1) > TRANSLATE_HOOK_ADDR:
        print(f"ERROR: hook 1 too large; bump TRANSLATE_HOOK_ADDR (need >0x{HOOK_ADDR+len(blob1):08x})")
        return 1

    # Pad blob1 up to TRANSLATE_HOOK_ADDR so blob2 sits at the correct address.
    pad_len = TRANSLATE_HOOK_ADDR - (HOOK_ADDR + len(blob1))
    blob1 = blob1 + b"\x00" * pad_len

    # Assemble Hook 2 (Translate_Script_To_TileIndices)
    asm_src_t = TRANSLATE_HOOK_TEMPLATE.format(
        t_hook_addr=TRANSLATE_HOOK_ADDR,
        region_start=REGION_START,
        region_end=REGION_END,
        remap_dest=REMAP_BASE,
        t_cont=TRANSLATE_SCRIPT_NEXT,
    )
    encoded2, count2 = k.asm(asm_src_t, addr=TRANSLATE_HOOK_ADDR)
    blob2 = bytes(encoded2)
    print(f"Hook 2 (Translate):     {count2} statements -> {len(blob2)} bytes "
          f"(RAM 0x{TRANSLATE_HOOK_ADDR:08x}..0x{TRANSLATE_HOOK_ADDR+len(blob2):08x})")

    # Pad blob2 up to TEXT_RENDER_HOOK_ADDR
    if TRANSLATE_HOOK_ADDR + len(blob2) > TEXT_RENDER_HOOK_ADDR:
        print(f"ERROR: hook 2 too large; bump TEXT_RENDER_HOOK_ADDR")
        return 1
    pad_len2 = TEXT_RENDER_HOOK_ADDR - (TRANSLATE_HOOK_ADDR + len(blob2))
    blob2 = blob2 + b"\x00" * pad_len2

    # Assemble Hook 3 (FUN_0202603c — universal text renderer)
    asm_src_tr = TEXT_RENDER_HOOK_TEMPLATE.format(
        region_start=REGION_START,
        region_end=REGION_END,
        remap_dest=REMAP_BASE,
        tr_cont=TEXT_RENDER_NEXT,
        script_size=script_size,
        remap_size=remap_size,
        open_addr=NITROFS_OPEN_READ_ALLOC,
        free_addr=MEM_FREE,
        script_dest=SCRIPT_REGION_BASE,
    )
    encoded3, count3 = k.asm(asm_src_tr, addr=TEXT_RENDER_HOOK_ADDR)
    blob3 = bytes(encoded3)
    print(f"Hook 3 (TextRender):    {count3} statements -> {len(blob3)} bytes "
          f"(RAM 0x{TEXT_RENDER_HOOK_ADDR:08x}..0x{TEXT_RENDER_HOOK_ADDR+len(blob3):08x})")

    # Pad blob3 up to CARD_GAME_HOOK_ADDR
    if TEXT_RENDER_HOOK_ADDR + len(blob3) > CARD_GAME_HOOK_ADDR:
        print(f"ERROR: hook 3 too large; bump CARD_GAME_HOOK_ADDR")
        return 1
    pad_len3 = CARD_GAME_HOOK_ADDR - (TEXT_RENDER_HOOK_ADDR + len(blob3))
    blob3 = blob3 + b"\x00" * pad_len3

    # Assemble Hook 4 (FUN_02022688 — sevens card game)
    asm_src_cg = CARD_GAME_HOOK_TEMPLATE.format(
        region_start=REGION_START,
        region_end=REGION_END,
        remap_dest=REMAP_BASE,
        cg_cont=CARD_GAME_NEXT,
    )
    encoded4, count4 = k.asm(asm_src_cg, addr=CARD_GAME_HOOK_ADDR)
    blob4 = bytes(encoded4)
    print(f"Hook 4 (CardGame):      {count4} statements -> {len(blob4)} bytes "
          f"(RAM 0x{CARD_GAME_HOOK_ADDR:08x}..0x{CARD_GAME_HOOK_ADDR+len(blob4):08x})")

    # Pad blob4 up to NAME_COPY_HOOK_ADDR
    if CARD_GAME_HOOK_ADDR + len(blob4) > NAME_COPY_HOOK_ADDR:
        print(f"ERROR: hook 4 too large; bump NAME_COPY_HOOK_ADDR")
        return 1
    pad_len4 = NAME_COPY_HOOK_ADDR - (CARD_GAME_HOOK_ADDR + len(blob4))
    blob4 = blob4 + b"\x00" * pad_len4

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

    blob = blob1 + blob2 + blob3 + blob4 + blob5 + blob6 + blob7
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
