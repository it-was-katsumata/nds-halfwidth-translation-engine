"""Assemble the final patched NDS ROM (autoload-extension design).

Key insight discovered after multiple failed attempts:

  The original "free space at ARM9+0x73AC1 (RAM 0x02073AC1)" is not actually
  free — it's a 12-entry x 144-byte resource array, base 0x02073AC8, used by
  FUN_0202B9D0 etc. (BMP/CHARA.R00 loader and friends). Putting our hook
  there gets clobbered at runtime.

  The clean solution: use the NDS autoload mechanism. We add a NEW autoload
  entry that copies our hook code to RAM 0x023C0000 — which is past BSS_end
  (0x021C2180), so BSS clear doesn't touch it. Concretely:

    1. Append 424 bytes of hook init-data at the end of the existing
       autoload init-data section (between the original last entry's data
       and the autoload list).
    2. Append a third entry to the autoload list:
         { dest=0x023C0000, size=424, bss_size=0 }
    3. Update the autoload table at RAM 0x02000B68:
         +0x00 (list_start) from 0x020EC160 -> 0x020EC308
         +0x04 (list_end)   from 0x020EC178 -> 0x020EC32C
       (The init-data start at +0x08/0x0C and BSS_end at +0x10 are
       unchanged — BSS_start = 0x020EBE00, BSS_end = 0x021C2180 stays
       fixed; our growth is between init-data start and the moved list.)
    4. Bump ARM9 size in NDS header by 436 bytes (424 + 12).
    5. Patch Script_Launch[0] (RAM 0x0203FFE8) with `B 0x023C0000`.

  At boot:
    - BIOS copies extended ARM9 image from cart to RAM 0x02000000..
    - Entry function calls FUN_020009FC (autoload walker) which copies our
      hook bytes from RAM 0x020EC160 -> RAM 0x023C0000.
    - BSS clear zeros 0x020EBE00..0x021C2180 (= original autoload init-data
      area + BSS). Our hook at 0x023C0000 survives.
    - Game runs normally; first Script_Launch hits our hook.

Also adds the two NitroFS files /sou/script_en.bin and /sou/script_remap.bin
(the hook does runtime translation by binary-searching the remap on every
Script_Launch call).
"""
from __future__ import annotations

import argparse
import io
import struct
import sys
from pathlib import Path

import ndspy.rom

sys.path.insert(0, str(Path(__file__).resolve().parent))
from patch_layout import (  # noqa: E402
    HEAP_END, HOOK_ADDR, HOOK_INFO_MAGIC, XLAT_ADDR, check_sizes,
)
import banner  # noqa: E402
from rom_io import write_rom_atomic  # noqa: E402


if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def _find_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "roms" / "YNAJA4_00.nds").is_file():
            return p
    return start


ROOT            = _find_root(Path(__file__).resolve().parents[1])
ROM_PATH        = ROOT / "roms" / "YNAJA4_00.nds"
SCRIPT_BIN      = ROOT / "translation_data" / "script_en.bin"
REMAP_BIN       = ROOT / "translation_data" / "script_msg_remap.bin"
HOOK_BIN        = ROOT / "translation_data" / "boot_hook.bin"
PTR_PATCHES_BIN = ROOT / "translation_data" / "ptr_table_patches.bin"
SL_REPLACE_BIN  = ROOT / "translation_data" / "script_launch_replacement.bin"
NC_REPLACE_BIN  = ROOT / "translation_data" / "name_copy_replacement.bin"
NT_REPLACE_BIN  = ROOT / "translation_data" / "name_tag_replacement.bin"
ST_REPLACE_BIN  = ROOT / "translation_data" / "sched_tab_replacement.bin"
DB_REPLACE_BIN  = ROOT / "translation_data" / "date_box_replacement.bin"
PY_REPLACE_BIN  = ROOT / "translation_data" / "price_yen_replacement.bin"
PD_REPLACE_BIN  = ROOT / "translation_data" / "profile_date_replacement.bin"
PATCHED_ROM     = ROOT / "roms" / "YNAJA4_00_patched.nds"

# ARM9 layout — original
ARM9_RAM_BASE       = 0x02000000
ORIG_ARM9_END_RAM   = 0x020EC178
AUTOLOAD_TABLE_ADDR = 0x02000B68     # autoload metadata block (in ARM9 image)
ORIG_LIST_START     = 0x020EC160
ORIG_LIST_END       = 0x020EC178     # = ARM9 image end (fits at very end)
INIT_DATA_START     = 0x020EBE00     # also = BSS_start

# Hook destination RAM (in heap region, past BSS_end at 0x021C2180)
HOOK_DEST_RAM       = HOOK_ADDR

# Script_Launch site
SCRIPT_LAUNCH       = 0x0203FFE8
ORIG_FIRST_WORD     = 0xE92D4070     # `push {r4,r5,r6,lr}`

# Translate_Script_To_TileIndices site (called directly by table-driven
# render paths that bypass Script_Launch). We patch its first instruction
# to branch to our second hook stub at TRANSLATE_HOOK_ADDR.
TRANSLATE_SCRIPT_FN     = 0x02029CB4
TRANSLATE_FIRST_WORD    = 0xE92D4FF8     # `push {r3-r11, lr}`
TRANSLATE_HOOK_ADDR     = 0x023C0400     # must match build_boot_hook.py

# FUN_0202603c (universal text renderer) — hooked to catch menu/item/job text
TEXT_RENDER_FN          = 0x0202603C
TEXT_RENDER_FIRST_WORD  = 0xE92D4FF0     # `push {r4-r11, lr}`
TEXT_RENDER_HOOK_ADDR   = 0x023C0800     # must match build_boot_hook.py

# FUN_02022688 (card game reaction display) — copies text to stack before render
CARD_GAME_FN            = 0x02022688
CARD_GAME_FIRST_WORD    = 0xE92D4008     # `push {r3, lr}`
CARD_GAME_HOOK_ADDR     = 0x023C0C00     # must match build_boot_hook.py

# Player-name copy loop in Translate_Script_To_TileIndices' CMD 01 handler.
# Its first word is replaced with `B` to Hook 5 (half-width player name).
NAME_COPY_SITE          = 0x02029DC8
NAME_COPY_ORIG_WORD     = 0xE3A02000     # `mov r2, #0`
NAME_COPY_HOOK_ADDR     = 0x023C0E00     # must match build_boot_hook.py

# Speaker name tag: FUN_02029B38 calls the text renderer at 0x02029B64; that
# BL is redirected to Hook 6 (half-width player name in the tag).
NAME_TAG_SITE           = 0x02029B64
NAME_TAG_ORIG_WORD      = 0xEBFFF134     # `bl 0x0202603C`
NAME_TAG_HOOK_ADDR      = 0x023C0F00     # must match build_boot_hook.py
# Schedule tab update: `sub r1, r5, r1` at 0x020386BC becomes `B` to Hook 7
# (own-number "Fri 1st" date tab).
SCHED_TAB_SITE          = 0x020386BC
SCHED_TAB_ORIG_WORD     = 0xE0451001     # `sub r1, r5, r1`
SCHED_TAB_HOOK_ADDR     = 0x023C1100     # must match build_boot_hook.py
# Date box HUD update: the weekday frame store at 0x02034414 becomes `B` to
# Hook 8 (own-number "1st month  Fri 1st" on the top-screen date box).
DATE_BOX_SITE           = 0x02034414
DATE_BOX_ORIG_WORD      = 0xE18010B2     # `strh r1, [r0, r2]`
DATE_BOX_HOOK_ADDR      = 0x023C1300     # must match build_boot_hook.py
# Profile page date: the weekday frame store at 0x02053178 becomes `B` to
# Hook 10 (own-number "1st month  Fri 1st").
PROFILE_DATE_SITE       = 0x02053178
PROFILE_DATE_ORIG_WORD  = 0xE1C017B4     # `strh r1, [r0, #0x74]`
PROFILE_DATE_HOOK_ADDR  = 0x023C4C00     # must match build_boot_hook.py
# Item price in the shop / flea-market bubble: "１０００円" -> "1000 yen".
# The price routine (0x02035600) copies 2-byte digits from the table at
# 0x0207CA98 (full-width ０-９, then 円); English text has no full-width digits
# (the encoder turns CMD 0x02 into the ASCII CMD 0x03), so the table gets the
# half-width codes (0x90 page + ASCII cell). Its only other user is that CMD
# 0x02. Hook 9 replaces the 円 store with " yen"; the routine's own width
# sums for centring change from 12 px per digit / 12 for 円 to 6 / 24.
PRICE_YEN_SITE          = 0x020356E4
PRICE_YEN_ORIG_WORD     = 0xE5C84000     # `strb r4, [r8]`
PRICE_YEN_HOOK_ADDR     = 0x023C15A0     # must match build_boot_hook.py
DIGIT_TABLE_ADDR        = 0x0207CA98
DIGIT_TABLE_ORIG        = bytes.fromhex("9371937293739374937593769377937893799" "37a")
DIGIT_TABLE_NEW         = bytes(b for d in range(10) for b in (0x90, 0x30 + d))
PRICE_WORD_EDITS = [    # (address, original word, new word, what)
    (0x020356AC, 0xE287700C, 0xE2877006, "add r7, r7, #12 -> #6 (digit width)"),
    (0x020356F4, 0xE287100C, 0xE2871018, "add r1, r7, #12 -> #24 (' yen' width)"),
    (0x0203570C, 0xE5C82001, 0xE1A00000, "strb r2, [r8, #1] -> nop (2nd byte of 円)"),
    (0x02035720, 0xE5C87002, 0xE1A00000, "strb r7, [r8, #2] -> nop (NUL; Hook 9 writes it)"),
]

# Sales Pitch quiz: a bug of the Japanese game. The quiz records at 0x020DEF3C
# (12 bytes: speech pointer, question-list pointer, ...) give the 30%-off speech
# (0x02091FC8) a copy of the first speech's questions and the half-price speech
# (0x02094988) the 30%-off questions; the half-price list 0x020DF188 is never used.
# Each speech now gets its own list (found by the part 3 reviews, tested in RAM).
SALES_PITCH_LISTS = [   # (slot, original list, new list, speech)
    (0x020DEF7C, 0x020DF2C8, 0x020DF048, "30%-off speech 0x02091FC8"),
    (0x020DEFA0, 0x020DF048, 0x020DF188, "half-price speech 0x02094988"),
]

# Heap guard. The game's only heap is created at boot (0x0201C088) over the
# whole main arena, up to 0x023E0000, which includes our text bank, remap,
# hooks and buffers. `bic r2, r0, #0x1f` (r2 = aligned arena end) becomes
# `mov r2, #0x02300000`, so the heap ends where the text bank starts.
HEAP_END_SITE           = 0x0201C0A4
HEAP_END_ORIG_WORD      = 0xE3C0201F     # `bic r2, r0, #0x1f`
HEAP_END_NEW_WORD       = 0xE3A02600 | (HEAP_END >> 20)     # `mov r2, #0x02300000`

SCRIPT_DIR  = "sou"


def round_up_to_4(n: int) -> int:
    return (n + 3) & ~3


def add_to_sou(rom: ndspy.rom.NintendoDSRom, name: str, data: bytes) -> int:
    sub = rom.filenames.subfolder(SCRIPT_DIR)
    if sub is None:
        raise RuntimeError(f"/{SCRIPT_DIR}/ folder not found")
    full_path = f"{SCRIPT_DIR}/{name}"
    existing = rom.filenames.idOf(full_path)
    if existing is not None:
        rom.files[existing] = data
        return existing
    new_fid = sub.firstID + len(sub.files)
    if new_fid != len(rom.files):
        raise RuntimeError(f"new fid {new_fid} != len(rom.files) {len(rom.files)}")
    rom.files.append(data)
    sub.files.append(name)
    return new_fid


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom",         type=Path, default=ROM_PATH)
    ap.add_argument("--script-bin",  type=Path, default=SCRIPT_BIN)
    ap.add_argument("--remap-bin",   type=Path, default=REMAP_BIN)
    ap.add_argument("--hook-bin",    type=Path, default=HOOK_BIN)
    ap.add_argument("--out",         type=Path, default=PATCHED_ROM)
    args = ap.parse_args()

    for f in [args.rom, args.script_bin, args.remap_bin, args.hook_bin]:
        if not f.is_file():
            print(f"ERROR: {f} not found"); return 1
    for f in (SL_REPLACE_BIN, NC_REPLACE_BIN, NT_REPLACE_BIN, ST_REPLACE_BIN,
              DB_REPLACE_BIN, PY_REPLACE_BIN, PD_REPLACE_BIN):
        if not f.is_file():
            print(f"ERROR: {f} not found - run build_boot_hook.py"); return 1

    print(f"Loading {args.rom} ...")
    rom = ndspy.rom.NintendoDSRom.fromFile(str(args.rom))
    arm9 = bytearray(rom.arm9)
    orig_arm9_size = len(arm9)
    if orig_arm9_size != (ORIG_ARM9_END_RAM - ARM9_RAM_BASE):
        print(f"ERROR: ARM9 size 0x{orig_arm9_size:x} != expected 0x{ORIG_ARM9_END_RAM-ARM9_RAM_BASE:x}")
        return 1

    # Pad files to 4-byte boundary
    script_blob = args.script_bin.read_bytes()
    script_blob = script_blob + b"\x00" * (round_up_to_4(len(script_blob)) - len(script_blob))
    remap_blob  = args.remap_bin.read_bytes()
    remap_blob  = remap_blob  + b"\x00" * (round_up_to_4(len(remap_blob))  - len(remap_blob))
    hook_blob   = args.hook_bin.read_bytes()
    hook_blob   = hook_blob   + b"\x00" * (round_up_to_4(len(hook_blob))   - len(hook_blob))

    print(f"Hook stub:   {len(hook_blob):>9,} bytes")
    print(f"Script blob: {len(script_blob):>9,} bytes")
    print(f"Remap table: {len(remap_blob):>9,} bytes")
    # The hook copies exactly the sizes it was assembled for.
    err = check_sizes(len(script_blob), len(remap_blob))
    if err:
        print(f"ERROR: {err}"); return 1
    info = struct.pack("<8sII", HOOK_INFO_MAGIC, len(script_blob), len(remap_blob))
    info_off = XLAT_ADDR - HOOK_DEST_RAM
    if hook_blob[info_off:info_off + len(info)] != info:
        print(f"ERROR: {args.hook_bin} was not assembled for these script_en.bin / "
              f"script_msg_remap.bin files - rerun build_boot_hook.py")
        return 1
    # An older boot_hook.bin stops before the later hooks and the planted
    # branches would jump into zeros.
    if HOOK_DEST_RAM + len(hook_blob) <= PROFILE_DATE_HOOK_ADDR:
        print(f"ERROR: {args.hook_bin} ends at 0x{HOOK_DEST_RAM+len(hook_blob):08x}, "
              f"before Hook 10 at 0x{PROFILE_DATE_HOOK_ADDR:08x} - rerun build_boot_hook.py")
        return 1
    if HOOK_DEST_RAM + len(hook_blob) <= PRICE_YEN_HOOK_ADDR:
        print(f"ERROR: {args.hook_bin} ends at 0x{HOOK_DEST_RAM+len(hook_blob):08x}, "
              f"before Hook 9 at 0x{PRICE_YEN_HOOK_ADDR:08x} - rerun build_boot_hook.py")
        return 1
    if HOOK_DEST_RAM + len(hook_blob) <= DATE_BOX_HOOK_ADDR:
        print(f"ERROR: {args.hook_bin} ends at 0x{HOOK_DEST_RAM+len(hook_blob):08x}, "
              f"before Hook 8 at 0x{DATE_BOX_HOOK_ADDR:08x} - rerun build_boot_hook.py")
        return 1
    if HOOK_DEST_RAM + len(hook_blob) <= SCHED_TAB_HOOK_ADDR:
        print(f"ERROR: {args.hook_bin} ends at 0x{HOOK_DEST_RAM+len(hook_blob):08x}, "
              f"before Hook 7 at 0x{SCHED_TAB_HOOK_ADDR:08x} - rerun build_boot_hook.py")
        return 1
    if HOOK_DEST_RAM + len(hook_blob) <= NAME_TAG_HOOK_ADDR:
        print(f"ERROR: {args.hook_bin} ends at 0x{HOOK_DEST_RAM+len(hook_blob):08x}, "
              f"before Hook 6 at 0x{NAME_TAG_HOOK_ADDR:08x} - rerun build_boot_hook.py")
        return 1

    # ── 1. Verify the autoload table is where we expect ──
    table_off = AUTOLOAD_TABLE_ADDR - ARM9_RAM_BASE
    cur_list_start = struct.unpack_from("<I", arm9, table_off + 0x00)[0]
    cur_list_end   = struct.unpack_from("<I", arm9, table_off + 0x04)[0]
    if cur_list_start != ORIG_LIST_START or cur_list_end != ORIG_LIST_END:
        print(f"ERROR: autoload table mismatch: list_start=0x{cur_list_start:08x} "
              f"list_end=0x{cur_list_end:08x}; expected 0x{ORIG_LIST_START:08x}/0x{ORIG_LIST_END:08x}")
        return 1
    print(f"  [1] Autoload table OK at ARM9+0x{table_off:x}: "
          f"list 0x{cur_list_start:08x}..0x{cur_list_end:08x}")

    # ── 2. Insert hook init-data + extended list at end of ARM9 image ──
    # New layout (last bytes of extended ARM9 image):
    #   ARM9+0xEBE00..0xEC100  : entry 0 init  (768 b, unchanged)
    #   ARM9+0xEC100..0xEC160  : entry 1 init  (96  b, unchanged)
    #   ARM9+0xEC160..0xEC308  : NEW entry 2 init = hook bytes (424 b)
    #   ARM9+0xEC308..0xEC32C  : list (3 entries x 12 b = 36 b)
    list_start_off = ORIG_LIST_START - ARM9_RAM_BASE   # 0xEC160
    list_end_off   = ORIG_LIST_END   - ARM9_RAM_BASE   # 0xEC178

    # Save the old list (24 bytes), then rewrite the trailing region.
    old_list_bytes = bytes(arm9[list_start_off:list_end_off])
    if len(old_list_bytes) != 24:
        print(f"ERROR: old list is {len(old_list_bytes)} bytes, expected 24"); return 1

    # Truncate ARM9 to the position where the list starts; everything after
    # gets reconstructed below.
    arm9 = arm9[:list_start_off]

    # 2a. Append hook bytes at this position (= becomes init-data for entry 2)
    arm9.extend(hook_blob)

    # 2b. Append the new list (3 entries: existing 2 + new one for hook)
    new_list = bytearray()
    new_list.extend(old_list_bytes)              # entries 0 and 1 unchanged
    new_list.extend(struct.pack("<III",          # new entry 2
                                HOOK_DEST_RAM,    # dest
                                len(hook_blob),   # size
                                0))               # bss_size
    arm9.extend(new_list)
    new_list_start_ram = list_start_off + len(hook_blob) + ARM9_RAM_BASE
    new_list_end_ram   = new_list_start_ram + len(new_list)

    print(f"  [2] Inserted {len(hook_blob)} bytes hook init-data at ARM9+0x{list_start_off:x}")
    print(f"      Appended new list (3 entries, {len(new_list)} bytes) at ARM9+0x{list_start_off+len(hook_blob):x}")
    print(f"      New list bounds: 0x{new_list_start_ram:08x}..0x{new_list_end_ram:08x}")
    print(f"      ARM9 size: 0x{orig_arm9_size:x} -> 0x{len(arm9):x} (+0x{len(arm9)-orig_arm9_size:x})")

    # ── 3. Update autoload table to point at new list ──
    struct.pack_into("<I", arm9, table_off + 0x00, new_list_start_ram)
    struct.pack_into("<I", arm9, table_off + 0x04, new_list_end_ram)
    print(f"  [3] Updated autoload table: list_start={new_list_start_ram:08x}, "
          f"list_end={new_list_end_ram:08x}")

    # ── 4. Patch Script_Launch[0] with `B 0x023C0000` ──
    # Need to recompute the B offset since target changed (was 0x02073AC4, now 0x023C0000).
    sl_off = SCRIPT_LAUNCH - ARM9_RAM_BASE
    cur = struct.unpack_from("<I", arm9, sl_off)[0]
    if cur != ORIG_FIRST_WORD:
        print(f"ERROR: Script_Launch[0] = 0x{cur:08x}, expected 0x{ORIG_FIRST_WORD:08x}"); return 1
    pc_after = SCRIPT_LAUNCH + 8
    rel = (HOOK_DEST_RAM - pc_after) >> 2
    if rel < -(1 << 23) or rel >= (1 << 23):
        print(f"ERROR: hook too far for B (rel={rel:+})"); return 1
    branch_instr = 0xEA000000 | (rel & 0x00FFFFFF)
    struct.pack_into("<I", arm9, sl_off, branch_instr)
    print(f"  [4] Script_Launch[0] (ARM9+0x{sl_off:x}) "
          f"0x{cur:08x} -> 0x{branch_instr:08x}  (B 0x{HOOK_DEST_RAM:08x})")

    # ── 4b. Patch Translate_Script_To_TileIndices[0] with B to second hook ──
    t_off = TRANSLATE_SCRIPT_FN - ARM9_RAM_BASE
    cur_t = struct.unpack_from("<I", arm9, t_off)[0]
    if cur_t != TRANSLATE_FIRST_WORD:
        print(f"ERROR: Translate[0] = 0x{cur_t:08x}, expected 0x{TRANSLATE_FIRST_WORD:08x}")
        return 1
    pc_after_t = TRANSLATE_SCRIPT_FN + 8
    rel_t = (TRANSLATE_HOOK_ADDR - pc_after_t) >> 2
    if rel_t < -(1 << 23) or rel_t >= (1 << 23):
        print(f"ERROR: translate hook too far for B (rel={rel_t:+})"); return 1
    branch_t = 0xEA000000 | (rel_t & 0x00FFFFFF)
    struct.pack_into("<I", arm9, t_off, branch_t)
    print(f"  [4b] Translate_Script_To_TileIndices[0] (ARM9+0x{t_off:x}) "
          f"0x{cur_t:08x} -> 0x{branch_t:08x}  (B 0x{TRANSLATE_HOOK_ADDR:08x})")

    # ── 5. Patch FUN_0202603c[0] (universal text renderer) with B to hook 3 ──
    tr_off = TEXT_RENDER_FN - ARM9_RAM_BASE
    cur_tr = struct.unpack_from("<I", arm9, tr_off)[0]
    if cur_tr != TEXT_RENDER_FIRST_WORD:
        print(f"ERROR: FUN_0202603c[0] = 0x{cur_tr:08x}, expected 0x{TEXT_RENDER_FIRST_WORD:08x}")
        return 1
    pc_after_tr = TEXT_RENDER_FN + 8
    rel_tr = (TEXT_RENDER_HOOK_ADDR - pc_after_tr) >> 2
    if rel_tr < -(1 << 23) or rel_tr >= (1 << 23):
        print(f"ERROR: text render hook too far for B (rel={rel_tr:+})"); return 1
    branch_tr = 0xEA000000 | (rel_tr & 0x00FFFFFF)
    struct.pack_into("<I", arm9, tr_off, branch_tr)
    print(f"  [5] FUN_0202603c[0] (ARM9+0x{tr_off:x}) "
          f"0x{cur_tr:08x} -> 0x{branch_tr:08x}  (B 0x{TEXT_RENDER_HOOK_ADDR:08x})")

    # ── 5c. Patch FUN_02022688[0] (card game) with B to hook 4 ──
    cg_off = CARD_GAME_FN - ARM9_RAM_BASE
    cur_cg = struct.unpack_from("<I", arm9, cg_off)[0]
    if cur_cg != CARD_GAME_FIRST_WORD:
        print(f"ERROR: FUN_02022688[0] = 0x{cur_cg:08x}, expected 0x{CARD_GAME_FIRST_WORD:08x}")
        return 1
    pc_after_cg = CARD_GAME_FN + 8
    rel_cg = (CARD_GAME_HOOK_ADDR - pc_after_cg) >> 2
    if rel_cg < -(1 << 23) or rel_cg >= (1 << 23):
        print(f"ERROR: card game hook too far for B (rel={rel_cg:+})"); return 1
    branch_cg = 0xEA000000 | (rel_cg & 0x00FFFFFF)
    struct.pack_into("<I", arm9, cg_off, branch_cg)
    print(f"  [5c] FUN_02022688[0] (ARM9+0x{cg_off:x}) "
          f"0x{cur_cg:08x} -> 0x{branch_cg:08x}  (B 0x{CARD_GAME_HOOK_ADDR:08x})")

    # ── 5d. Patch the CMD 01 name copy loop (0x02029DC8) with B to hook 5 ──
    nc_off = NAME_COPY_SITE - ARM9_RAM_BASE
    cur_nc = struct.unpack_from("<I", arm9, nc_off)[0]
    if cur_nc != NAME_COPY_ORIG_WORD:
        print(f"ERROR: name copy loop 0x{NAME_COPY_SITE:08x} = 0x{cur_nc:08x}, "
              f"expected 0x{NAME_COPY_ORIG_WORD:08x}")
        return 1
    pc_after_nc = NAME_COPY_SITE + 8
    rel_nc = (NAME_COPY_HOOK_ADDR - pc_after_nc) >> 2
    if rel_nc < -(1 << 23) or rel_nc >= (1 << 23):
        print(f"ERROR: name copy hook too far for B (rel={rel_nc:+})"); return 1
    branch_nc = 0xEA000000 | (rel_nc & 0x00FFFFFF)
    built_nc = struct.unpack("<I", NC_REPLACE_BIN.read_bytes()[:4])[0]
    if built_nc != branch_nc:
        print(f"ERROR: {NC_REPLACE_BIN} holds 0x{built_nc:08x}, expected 0x{branch_nc:08x} "
              f"- NAME_COPY_HOOK_ADDR differs from build_boot_hook.py")
        return 1
    struct.pack_into("<I", arm9, nc_off, branch_nc)
    print(f"  [5d] Name copy loop (ARM9+0x{nc_off:x}) "
          f"0x{cur_nc:08x} -> 0x{branch_nc:08x}  (B 0x{NAME_COPY_HOOK_ADDR:08x})")

    # ── 5e. Patch the name tag render call (0x02029B64) with BL to hook 6 ──
    nt_off = NAME_TAG_SITE - ARM9_RAM_BASE
    cur_nt = struct.unpack_from("<I", arm9, nt_off)[0]
    if cur_nt != NAME_TAG_ORIG_WORD:
        print(f"ERROR: name tag call 0x{NAME_TAG_SITE:08x} = 0x{cur_nt:08x}, "
              f"expected 0x{NAME_TAG_ORIG_WORD:08x}")
        return 1
    rel_nt = (NAME_TAG_HOOK_ADDR - (NAME_TAG_SITE + 8)) >> 2
    if rel_nt < -(1 << 23) or rel_nt >= (1 << 23):
        print(f"ERROR: name tag hook too far for BL (rel={rel_nt:+})"); return 1
    bl_nt = 0xEB000000 | (rel_nt & 0x00FFFFFF)
    built_nt = struct.unpack("<I", NT_REPLACE_BIN.read_bytes()[:4])[0]
    if built_nt != bl_nt:
        print(f"ERROR: {NT_REPLACE_BIN} holds 0x{built_nt:08x}, expected 0x{bl_nt:08x} "
              f"- NAME_TAG_HOOK_ADDR differs from build_boot_hook.py")
        return 1
    struct.pack_into("<I", arm9, nt_off, bl_nt)
    print(f"  [5e] Name tag call (ARM9+0x{nt_off:x}) "
          f"0x{cur_nt:08x} -> 0x{bl_nt:08x}  (BL 0x{NAME_TAG_HOOK_ADDR:08x})")

    # ── 5f. Patch the Schedule tab update (0x020386BC) with B to hook 7 ──
    st_off = SCHED_TAB_SITE - ARM9_RAM_BASE
    cur_st = struct.unpack_from("<I", arm9, st_off)[0]
    if cur_st != SCHED_TAB_ORIG_WORD:
        print(f"ERROR: Schedule tab site 0x{SCHED_TAB_SITE:08x} = 0x{cur_st:08x}, "
              f"expected 0x{SCHED_TAB_ORIG_WORD:08x}")
        return 1
    rel_st = (SCHED_TAB_HOOK_ADDR - (SCHED_TAB_SITE + 8)) >> 2
    if rel_st < -(1 << 23) or rel_st >= (1 << 23):
        print(f"ERROR: Schedule tab hook too far for B (rel={rel_st:+})"); return 1
    b_st = 0xEA000000 | (rel_st & 0x00FFFFFF)
    built_st = struct.unpack("<I", ST_REPLACE_BIN.read_bytes()[:4])[0]
    if built_st != b_st:
        print(f"ERROR: {ST_REPLACE_BIN} holds 0x{built_st:08x}, expected 0x{b_st:08x} "
              f"- SCHED_TAB_HOOK_ADDR differs from build_boot_hook.py")
        return 1
    struct.pack_into("<I", arm9, st_off, b_st)
    print(f"  [5f] Schedule tab update (ARM9+0x{st_off:x}) "
          f"0x{cur_st:08x} -> 0x{b_st:08x}  (B 0x{SCHED_TAB_HOOK_ADDR:08x})")

    # ── 5g. Patch the date box HUD update (0x02034414) with B to hook 8 ──
    db_off = DATE_BOX_SITE - ARM9_RAM_BASE
    cur_db = struct.unpack_from("<I", arm9, db_off)[0]
    if cur_db != DATE_BOX_ORIG_WORD:
        print(f"ERROR: date box site 0x{DATE_BOX_SITE:08x} = 0x{cur_db:08x}, "
              f"expected 0x{DATE_BOX_ORIG_WORD:08x}")
        return 1
    rel_db = (DATE_BOX_HOOK_ADDR - (DATE_BOX_SITE + 8)) >> 2
    if rel_db < -(1 << 23) or rel_db >= (1 << 23):
        print(f"ERROR: date box hook too far for B (rel={rel_db:+})"); return 1
    b_db = 0xEA000000 | (rel_db & 0x00FFFFFF)
    built_db = struct.unpack("<I", DB_REPLACE_BIN.read_bytes()[:4])[0]
    if built_db != b_db:
        print(f"ERROR: {DB_REPLACE_BIN} holds 0x{built_db:08x}, expected 0x{b_db:08x} "
              f"- DATE_BOX_HOOK_ADDR differs from build_boot_hook.py")
        return 1
    struct.pack_into("<I", arm9, db_off, b_db)
    print(f"  [5g] Date box HUD update (ARM9+0x{db_off:x}) "
          f"0x{cur_db:08x} -> 0x{b_db:08x}  (B 0x{DATE_BOX_HOOK_ADDR:08x})")

    # ── 5h. Item price "1000 yen": B to hook 9, half-width digit table, widths ──
    py_off = PRICE_YEN_SITE - ARM9_RAM_BASE
    cur_py = struct.unpack_from("<I", arm9, py_off)[0]
    if cur_py != PRICE_YEN_ORIG_WORD:
        print(f"ERROR: price yen site 0x{PRICE_YEN_SITE:08x} = 0x{cur_py:08x}, "
              f"expected 0x{PRICE_YEN_ORIG_WORD:08x}")
        return 1
    b_py = 0xEA000000 | (((PRICE_YEN_HOOK_ADDR - (PRICE_YEN_SITE + 8)) >> 2) & 0x00FFFFFF)
    built_py = struct.unpack("<I", PY_REPLACE_BIN.read_bytes()[:4])[0]
    if built_py != b_py:
        print(f"ERROR: {PY_REPLACE_BIN} holds 0x{built_py:08x}, expected 0x{b_py:08x} "
              f"- PRICE_YEN_HOOK_ADDR differs from build_boot_hook.py")
        return 1
    struct.pack_into("<I", arm9, py_off, b_py)
    t_off = DIGIT_TABLE_ADDR - ARM9_RAM_BASE
    if bytes(arm9[t_off:t_off + 20]) != DIGIT_TABLE_ORIG:
        print(f"ERROR: digit table 0x{DIGIT_TABLE_ADDR:08x} is not the original"); return 1
    arm9[t_off:t_off + 20] = DIGIT_TABLE_NEW
    for addr, orig, new, what in PRICE_WORD_EDITS:
        off = addr - ARM9_RAM_BASE
        cur = struct.unpack_from("<I", arm9, off)[0]
        if cur != orig:
            print(f"ERROR: 0x{addr:08x} = 0x{cur:08x}, expected 0x{orig:08x} ({what})"); return 1
        struct.pack_into("<I", arm9, off, new)
    print(f"  [5h] Item price: B 0x{PRICE_YEN_HOOK_ADDR:08x} at 0x{PRICE_YEN_SITE:08x}, "
          f"half-width digit table, {len(PRICE_WORD_EDITS)} word edits")

    # ── 5h2. Patch the profile page date (0x02053178) with B to hook 10 ──
    pd_off = PROFILE_DATE_SITE - ARM9_RAM_BASE
    cur_pd = struct.unpack_from("<I", arm9, pd_off)[0]
    if cur_pd != PROFILE_DATE_ORIG_WORD:
        print(f"ERROR: profile date site 0x{PROFILE_DATE_SITE:08x} = 0x{cur_pd:08x}, "
              f"expected 0x{PROFILE_DATE_ORIG_WORD:08x}")
        return 1
    b_pd = 0xEA000000 | (((PROFILE_DATE_HOOK_ADDR - (PROFILE_DATE_SITE + 8)) >> 2) & 0x00FFFFFF)
    built_pd = struct.unpack("<I", PD_REPLACE_BIN.read_bytes()[:4])[0]
    if built_pd != b_pd:
        print(f"ERROR: {PD_REPLACE_BIN} holds 0x{built_pd:08x}, expected 0x{b_pd:08x} "
              f"- PROFILE_DATE_HOOK_ADDR differs from build_boot_hook.py")
        return 1
    struct.pack_into("<I", arm9, pd_off, b_pd)
    print(f"  [5h2] Profile date (ARM9+0x{pd_off:x}) "
          f"0x{cur_pd:08x} -> 0x{b_pd:08x}  (B 0x{PROFILE_DATE_HOOK_ADDR:08x})")

    # ── 5h3. Sales Pitch quiz: each speech asks about itself ──
    for addr, orig, new, what in SALES_PITCH_LISTS:
        off = addr - ARM9_RAM_BASE
        cur = struct.unpack_from("<I", arm9, off)[0]
        if cur != orig:
            print(f"ERROR: Sales Pitch slot 0x{addr:08x} = 0x{cur:08x}, expected 0x{orig:08x} ({what})")
            return 1
        struct.pack_into("<I", arm9, off, new)
    print(f"  [5h3] Sales Pitch quiz: {len(SALES_PITCH_LISTS)} question lists put back "
          f"with their speeches (a bug of the original game)")

    # ── 5i. Heap guard: end the game's heap at the text bank ──
    hg_off = HEAP_END_SITE - ARM9_RAM_BASE
    cur_hg = struct.unpack_from("<I", arm9, hg_off)[0]
    if cur_hg != HEAP_END_ORIG_WORD:
        print(f"ERROR: heap end site 0x{HEAP_END_SITE:08x} = 0x{cur_hg:08x}, "
              f"expected 0x{HEAP_END_ORIG_WORD:08x}")
        return 1
    struct.pack_into("<I", arm9, hg_off, HEAP_END_NEW_WORD)
    print(f"  [5i] Heap guard (ARM9+0x{hg_off:x}) "
          f"0x{cur_hg:08x} -> 0x{HEAP_END_NEW_WORD:08x}  (heap ends at 0x02300000)")

    # ── 5b. Apply Category B pointer table patches ──
    if PTR_PATCHES_BIN.is_file():
        patches_data = PTR_PATCHES_BIN.read_bytes()
        n_patches = struct.unpack_from("<I", patches_data, 0)[0]
        for i in range(n_patches):
            off = 4 + i * 8
            arm9_off = struct.unpack_from("<I", patches_data, off)[0]
            new_addr = struct.unpack_from("<I", patches_data, off + 4)[0]
            if arm9_off + 4 <= len(arm9):
                struct.pack_into("<I", arm9, arm9_off, new_addr)
        print(f"  [5b] Applied {n_patches} Category B pointer table patches")
    else:
        print(f"  [5b] No pointer patches file found (skipped)")

    rom.arm9 = bytes(arm9)

    # ── 6. Add /sou/script_en.bin and /sou/script_remap.bin ──
    fid_script = add_to_sou(rom, "script_en.bin", script_blob)
    fid_remap  = add_to_sou(rom, "script_remap.bin", remap_blob)
    print(f"  [6] /sou/script_en.bin    -> file id {fid_script}")
    print(f"      /sou/script_remap.bin -> file id {fid_remap}")

    # ── 6. Save ──
    args.out.parent.mkdir(parents=True, exist_ok=True)
    try:
        rom.iconBanner = banner.translate(bytes(rom.iconBanner))
        write_rom_atomic(args.out, rom.save())
    except OSError as e:
        print(f"ERROR: cannot write {args.out} ({e}); close it in BizHawk first"); return 1
    out_size = args.out.stat().st_size
    print()
    print(f"Wrote {args.out} ({out_size:,} bytes / {out_size/1024/1024:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
