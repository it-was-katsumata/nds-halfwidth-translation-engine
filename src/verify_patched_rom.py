"""Static-only sanity checks for the patched ROM (runtime-translation design).

Validates:
  - The boot-hook stub is installed at ARM9+0x73AC4 and matches boot_hook.bin
  - Script_Launch[0] is the expected `B hook` instruction
  - Hooks 2-5 are planted (Hook 5: B at the CMD 01 name copy loop 0x02029DC8)
    and Hook 5's bytes sit at 0x023C0E00 in the hook blob
  - /sou/script_en.bin and /sou/script_remap.bin both reachable in the FNT
  - Their contents match the local files (mod 4-byte padding)
  - The hook's literal pool embeds the expected addresses + sizes
  - NDS header CRC is valid

Exits non-zero if any check fails.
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
    HOOK_ADDR, HOOK_INFO_MAGIC, REMAP_BASE, SCRIPT_REGION_BASE, XLAT_ADDR, check_sizes,
)


if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def _find_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "roms" / "YNAJA4_00_patched.nds").is_file():
            return p
    return start


ROOT = _find_root(Path(__file__).resolve().parents[1])
PATCHED_ROM  = ROOT / "roms" / "YNAJA4_00_patched.nds"
ORIGINAL_ROM = ROOT / "roms" / "YNAJA4_00.nds"
SCRIPT_BIN   = ROOT / "translation_data" / "script_en.bin"
REMAP_BIN    = ROOT / "translation_data" / "script_msg_remap.bin"
HOOK_BIN     = ROOT / "translation_data" / "boot_hook.bin"

ARM9_RAM_BASE       = 0x02000000
HOOK_RAM_ADDR       = HOOK_ADDR      # loaded via autoload entry
SCRIPT_LAUNCH       = 0x0203FFE8
NITROFS_OPEN        = 0x0201BF24
MEM_FREE            = 0x0201C120
REGION_START        = 0x02065890
REGION_END          = 0x020EADF9
AUTOLOAD_TABLE      = 0x02000B68


class Check:
    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0

    def __call__(self, name: str, ok: bool, detail: str = "") -> None:
        mark = "[PASS]" if ok else "[FAIL]"
        if ok:
            self.passed += 1
        else:
            self.failed += 1
        print(f"  {mark} {name}" + (f"  -- {detail}" if detail else ""))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom",        type=Path, default=PATCHED_ROM)
    ap.add_argument("--script-bin", type=Path, default=SCRIPT_BIN)
    ap.add_argument("--remap-bin",  type=Path, default=REMAP_BIN)
    ap.add_argument("--hook-bin",   type=Path, default=HOOK_BIN)
    args = ap.parse_args()

    if not args.rom.is_file():
        print(f"ERROR: {args.rom} not found"); return 1

    print(f"Verifying {args.rom}")
    rom = ndspy.rom.NintendoDSRom.fromFile(str(args.rom))
    arm9 = rom.arm9
    chk = Check()

    # 1. Hook stub bytes are now embedded in ARM9 image as autoload entry init-data
    # (between the original list and the new list). Verify they're present in the
    # ARM9 image at the new init-data location.
    hook_init_off = 0xEC160   # where original list was; now hook init data
    if args.hook_bin.is_file():
        hook_bytes = args.hook_bin.read_bytes()
        # Pad up to 4 to match what build_patched_rom does
        pad = (4 - len(hook_bytes) % 4) % 4
        hook_bytes_padded = hook_bytes + b"\x00" * pad
        if hook_init_off + len(hook_bytes_padded) <= len(arm9):
            rom_hook = bytearray(arm9[hook_init_off:hook_init_off + len(hook_bytes_padded)])
            # Step 7 fills Hook 7's data block after the magic (0x023C1208..+0x38);
            # compare everything else.
            d0 = 0x023C1208 - HOOK_RAM_ADDR
            if len(rom_hook) >= d0 + 56:
                rom_hook[d0:d0 + 56] = hook_bytes_padded[d0:d0 + 56]
            # ...and Hook 8's data block after its magic (0x023C1608.., 12600 B).
            d1 = 0x023C1608 - HOOK_RAM_ADDR
            if len(rom_hook) >= d1 + 12600:
                rom_hook[d1:d1 + 12600] = hook_bytes_padded[d1:d1 + 12600]
            # ...and Hook 10's data block after its magic (0x023C4E08..+0x38).
            d2 = 0x023C4E08 - HOOK_RAM_ADDR
            if len(rom_hook) >= d2 + 56:
                rom_hook[d2:d2 + 56] = hook_bytes_padded[d2:d2 + 56]
            chk(f"Hook init-data in ARM9 matches boot_hook.bin ({len(hook_bytes_padded)} bytes, "
                f"data blocks filled by step 7 excepted)", bytes(rom_hook) == hook_bytes_padded)
        else:
            chk(f"Hook init-data fits in ARM9", False,
                f"need {len(hook_bytes_padded)}b at +0x{hook_init_off:x}, "
                f"ARM9 only {len(arm9)}b")

    # 2. Script_Launch[0] replacement
    sl_word = struct.unpack_from("<I", arm9, SCRIPT_LAUNCH - ARM9_RAM_BASE)[0]
    expected_rel = (HOOK_RAM_ADDR - (SCRIPT_LAUNCH + 8)) >> 2
    expected_word = 0xEA000000 | (expected_rel & 0x00FFFFFF)
    chk(f"Script_Launch[0] = B 0x{HOOK_RAM_ADDR:08x}",
        sl_word == expected_word,
        f"got 0x{sl_word:08x}, expected 0x{expected_word:08x}")

    # 2b. Autoload table updated to point at the new (extended) list
    table_off = AUTOLOAD_TABLE - ARM9_RAM_BASE
    new_list_start = struct.unpack_from("<I", arm9, table_off)[0]
    new_list_end   = struct.unpack_from("<I", arm9, table_off + 4)[0]
    expected_list_end = ARM9_RAM_BASE + len(arm9)
    expected_list_start = expected_list_end - 36   # 3 entries * 12 b
    chk(f"Autoload table list_start updated",
        new_list_start == expected_list_start,
        f"got 0x{new_list_start:08x}, expected 0x{expected_list_start:08x}")
    chk(f"Autoload table list_end updated",
        new_list_end == expected_list_end,
        f"got 0x{new_list_end:08x}, expected 0x{expected_list_end:08x}")
    # 2c. The new (third) autoload entry must point at HOOK_RAM_ADDR
    new_entry_off = (expected_list_start + 24) - ARM9_RAM_BASE
    e_dest = struct.unpack_from("<I", arm9, new_entry_off)[0]
    e_size = struct.unpack_from("<I", arm9, new_entry_off + 4)[0]
    e_bss  = struct.unpack_from("<I", arm9, new_entry_off + 8)[0]
    chk(f"3rd autoload entry: dest=0x{HOOK_RAM_ADDR:08x}",
        e_dest == HOOK_RAM_ADDR, f"got 0x{e_dest:08x}")
    chk(f"3rd autoload entry: size > 0 and bss=0",
        e_size > 0 and e_bss == 0,
        f"size=0x{e_size:x}, bss=0x{e_bss:x}")

    # 3. /sou/script_en.bin reachable + matches local
    fid_script = rom.filenames.idOf("sou/script_en.bin")
    chk("/sou/script_en.bin reachable", fid_script is not None,
        f"file id = {fid_script}")
    if fid_script is not None and args.script_bin.is_file():
        local = args.script_bin.read_bytes()
        rom_data = rom.files[fid_script]
        chk("/sou/script_en.bin contents match local",
            rom_data[:len(local)] == local,
            f"rom={len(rom_data):,}b vs local={len(local):,}b")

    # 4. /sou/script_remap.bin reachable + matches local
    fid_remap = rom.filenames.idOf("sou/script_remap.bin")
    chk("/sou/script_remap.bin reachable", fid_remap is not None,
        f"file id = {fid_remap}")
    if fid_remap is not None and args.remap_bin.is_file():
        local = args.remap_bin.read_bytes()
        rom_data = rom.files[fid_remap]
        chk("/sou/script_remap.bin contents match local",
            rom_data[:len(local)] == local,
            f"rom={len(rom_data):,}b vs local={len(local):,}b")
        # Sanity check the remap header
        if len(local) >= 4:
            count = struct.unpack_from("<I", local, 0)[0]
            expected_size = 4 + count * 8
            chk(f"Remap header count={count} matches file size",
                expected_size <= len(local) <= expected_size + 3,
                f"hdr says {expected_size}b, file is {len(local)}b")

    # 4b. The hook copies the sizes it was assembled for: they must be the
    # sizes of the files in this ROM, and each file must fit its RAM region.
    info_off = hook_init_off + XLAT_ADDR - HOOK_RAM_ADDR
    magic, n_script, n_remap = struct.unpack_from("<8sII", arm9, info_off)
    chk("Hook info block present", magic == HOOK_INFO_MAGIC, f"got {magic!r}")
    if fid_script is not None and fid_remap is not None:
        s_len, r_len = len(rom.files[fid_script]), len(rom.files[fid_remap])
        chk("Hook load sizes match the files in the ROM", (n_script, n_remap) == (s_len, r_len),
            f"hook {n_script:,}/{n_remap:,}, files {s_len:,}/{r_len:,}")
        err = check_sizes(s_len, r_len)
        chk("Text bank and remap fit their RAM regions", err is None, err or "")
    try:
        from build_boot_hook import assemble_text_hooks, assemble_xlat
        parts = assemble_text_hooks()
        parts[XLAT_ADDR] = assemble_xlat(n_script, n_remap)
    except ImportError as e:   # keystone missing
        chk("Hooks 1-4 are the release build", False, f"cannot assemble: {e}")
    else:
        bad = [f"0x{a:08x}" for a, b in parts.items()
               if bytes(arm9[hook_init_off + a - HOOK_RAM_ADDR:][:len(b)]) != b]
        chk("Hooks 1-4 and the shared loader are the release build (no trace buffer)",
            not bad, f"differs at {', '.join(bad)}" if bad else "")

    # 5. Hook literal pool embeds the right constants
    # (hook init-data is embedded at ARM9+0xEC160 — same place we wrote it)
    hook_data = bytes(arm9[hook_init_off:hook_init_off + 2048])
    expected_in_hook = {
        "NitroFS_OpenReadAlloc":  NITROFS_OPEN,
        "Mem_Free":               MEM_FREE,
        "SCRIPT_REGION_BASE":     SCRIPT_REGION_BASE,
        "REMAP_BASE":             REMAP_BASE,
        "REGION_START":           REGION_START,
        "REGION_END":             REGION_END,
        "Script_Launch + 4":      SCRIPT_LAUNCH + 4,
    }
    for name, val in expected_in_hook.items():
        encoded = struct.pack("<I", val)
        chk(f"Hook literal pool embeds {name} (0x{val:08x})",
            encoded in hook_data)

    # 5a. Translate_Script_To_TileIndices[0] must be patched too
    TRANSLATE_FN = 0x02029CB4
    TRANSLATE_HOOK_ADDR = 0x023C0400
    t_off = TRANSLATE_FN - ARM9_RAM_BASE
    t_word = struct.unpack_from("<I", arm9, t_off)[0]
    pc_after_t = TRANSLATE_FN + 8
    rel_t = (TRANSLATE_HOOK_ADDR - pc_after_t) >> 2
    expected_t = 0xEA000000 | (rel_t & 0x00FFFFFF)
    chk(f"Translate_Script_To_TileIndices[0] = B 0x{TRANSLATE_HOOK_ADDR:08x}",
        t_word == expected_t,
        f"got 0x{t_word:08x}, expected 0x{expected_t:08x}")

    # 5b. FUN_0202603c[0] (text renderer) must be patched
    TEXT_RENDER_FN = 0x0202603C
    TEXT_RENDER_HOOK_ADDR = 0x023C0800
    tr_off = TEXT_RENDER_FN - ARM9_RAM_BASE
    tr_word = struct.unpack_from("<I", arm9, tr_off)[0]
    pc_after_tr = TEXT_RENDER_FN + 8
    rel_tr = (TEXT_RENDER_HOOK_ADDR - pc_after_tr) >> 2
    expected_tr = 0xEA000000 | (rel_tr & 0x00FFFFFF)
    chk(f"FUN_0202603c[0] = B 0x{TEXT_RENDER_HOOK_ADDR:08x}",
        tr_word == expected_tr,
        f"got 0x{tr_word:08x}, expected 0x{expected_tr:08x}")

    # 5c. FUN_02022688[0] (card game) must be patched
    CARD_GAME_FN = 0x02022688
    CARD_GAME_HOOK_ADDR = 0x023C0C00
    cg_off = CARD_GAME_FN - ARM9_RAM_BASE
    cg_word = struct.unpack_from("<I", arm9, cg_off)[0]
    pc_after_cg = CARD_GAME_FN + 8
    rel_cg = (CARD_GAME_HOOK_ADDR - pc_after_cg) >> 2
    expected_cg = 0xEA000000 | (rel_cg & 0x00FFFFFF)
    chk(f"FUN_02022688[0] = B 0x{CARD_GAME_HOOK_ADDR:08x}",
        cg_word == expected_cg,
        f"got 0x{cg_word:08x}, expected 0x{expected_cg:08x}")

    # 5d. CMD 01 name copy loop (0x02029DC8) must branch to hook 5, and hook 5
    # must be present at its offset in the hook blob.
    NAME_COPY_SITE = 0x02029DC8
    NAME_COPY_HOOK_ADDR = 0x023C0E00
    nc_off = NAME_COPY_SITE - ARM9_RAM_BASE
    nc_word = struct.unpack_from("<I", arm9, nc_off)[0]
    rel_nc = (NAME_COPY_HOOK_ADDR - (NAME_COPY_SITE + 8)) >> 2
    expected_nc = 0xEA000000 | (rel_nc & 0x00FFFFFF)
    chk(f"Name copy loop 0x{NAME_COPY_SITE:08x} = B 0x{NAME_COPY_HOOK_ADDR:08x}",
        nc_word == expected_nc,
        f"got 0x{nc_word:08x}, expected 0x{expected_nc:08x}")
    nc_blob_off = NAME_COPY_HOOK_ADDR - HOOK_RAM_ADDR
    chk(f"Hook 5 fits inside the 3rd autoload entry (size 0x{e_size:x})",
        e_size > nc_blob_off, f"hook 5 starts at blob +0x{nc_blob_off:x}")
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from build_boot_hook import assemble_name_copy_hook
        hook5 = assemble_name_copy_hook()
    except ImportError as e:   # keystone missing
        chk("Hook 5 bytes present in ROM hook blob", False, f"cannot assemble: {e}")
    else:
        rom_hook5 = bytes(arm9[hook_init_off + nc_blob_off:
                               hook_init_off + nc_blob_off + len(hook5)])
        chk(f"Hook 5 bytes present at 0x{NAME_COPY_HOOK_ADDR:08x} ({len(hook5)} bytes)",
            rom_hook5 == hook5)

    # 5e. Speaker name tag call (0x02029B64) must BL to hook 6, and hook 6
    # must be present at its offset in the hook blob.
    NAME_TAG_SITE = 0x02029B64
    NAME_TAG_HOOK_ADDR = 0x023C0F00
    nt_word = struct.unpack_from("<I", arm9, NAME_TAG_SITE - ARM9_RAM_BASE)[0]
    rel_nt = (NAME_TAG_HOOK_ADDR - (NAME_TAG_SITE + 8)) >> 2
    expected_nt = 0xEB000000 | (rel_nt & 0x00FFFFFF)
    chk(f"Name tag call 0x{NAME_TAG_SITE:08x} = BL 0x{NAME_TAG_HOOK_ADDR:08x}",
        nt_word == expected_nt, f"got 0x{nt_word:08x}, expected 0x{expected_nt:08x}")
    nt_blob_off = NAME_TAG_HOOK_ADDR - HOOK_RAM_ADDR
    try:
        from build_boot_hook import assemble_name_tag_hook
        hook6 = assemble_name_tag_hook()
    except ImportError as e:   # keystone missing
        chk("Hook 6 bytes present in ROM hook blob", False, f"cannot assemble: {e}")
    else:
        chk(f"Hook 6 fits inside the 3rd autoload entry (size 0x{e_size:x})",
            e_size >= nt_blob_off + len(hook6), f"hook 6 ends at blob +0x{nt_blob_off + len(hook6):x}")
        rom_hook6 = bytes(arm9[hook_init_off + nt_blob_off:
                               hook_init_off + nt_blob_off + len(hook6)])
        chk(f"Hook 6 bytes present at 0x{NAME_TAG_HOOK_ADDR:08x} ({len(hook6)} bytes)",
            rom_hook6 == hook6)

    # 5f. Schedule tab update (0x020386BC) must B to hook 7; hook 7 must be in
    # the blob, and its data block filled by step 7 (magic + non-zero widths).
    SCHED_TAB_SITE = 0x020386BC
    SCHED_TAB_HOOK_ADDR = 0x023C1100
    SCHED_TAB_DATA = 0x023C1200
    st_word = struct.unpack_from("<I", arm9, SCHED_TAB_SITE - ARM9_RAM_BASE)[0]
    rel_st = (SCHED_TAB_HOOK_ADDR - (SCHED_TAB_SITE + 8)) >> 2
    expected_st = 0xEA000000 | (rel_st & 0x00FFFFFF)
    chk(f"Schedule tab update 0x{SCHED_TAB_SITE:08x} = B 0x{SCHED_TAB_HOOK_ADDR:08x}",
        st_word == expected_st, f"got 0x{st_word:08x}, expected 0x{expected_st:08x}")
    st_blob_off = SCHED_TAB_HOOK_ADDR - HOOK_RAM_ADDR
    data_off = SCHED_TAB_DATA - HOOK_RAM_ADDR
    try:
        from build_boot_hook import assemble_sched_tab_hook
        hook7 = assemble_sched_tab_hook()
    except ImportError as e:   # keystone missing
        chk("Hook 7 bytes present in ROM hook blob", False, f"cannot assemble: {e}")
    else:
        chk(f"Hook 7 and its data fit inside the 3rd autoload entry (size 0x{e_size:x})",
            e_size >= data_off + 64, f"data ends at blob +0x{data_off + 64:x}")
        rom_hook7 = bytes(arm9[hook_init_off + st_blob_off:
                               hook_init_off + st_blob_off + len(hook7)])
        chk(f"Hook 7 bytes present at 0x{SCHED_TAB_HOOK_ADDR:08x} ({len(hook7)} bytes)",
            rom_hook7 == hook7)
        data = bytes(arm9[hook_init_off + data_off:hook_init_off + data_off + 64])
        chk("Hook 7 data filled by step 7 (magic, tile bases, 31 day + 7 weekday widths)",
            data[:8] == b"SCHEDTAB" and all(struct.unpack_from("<4H", data, 8))
            and all(data[17:48]) and all(data[48:55]),
            f"data {data[:24].hex()}...")

    # 5g. Date box HUD update (0x02034414) must B to hook 8; hook 8 in the blob,
    # its data block filled by step 7.
    DATE_BOX_SITE = 0x02034414
    DATE_BOX_HOOK_ADDR = 0x023C1300
    DATE_BOX_DATA = 0x023C1600
    db_word = struct.unpack_from("<I", arm9, DATE_BOX_SITE - ARM9_RAM_BASE)[0]
    rel_db = (DATE_BOX_HOOK_ADDR - (DATE_BOX_SITE + 8)) >> 2
    expected_db = 0xEA000000 | (rel_db & 0x00FFFFFF)
    chk(f"Date box HUD update 0x{DATE_BOX_SITE:08x} = B 0x{DATE_BOX_HOOK_ADDR:08x}",
        db_word == expected_db, f"got 0x{db_word:08x}, expected 0x{expected_db:08x}")
    try:
        from build_boot_hook import assemble_date_box_hook, DATE_BOX_DATA_SIZE
        hook8 = assemble_date_box_hook()
    except ImportError as e:   # keystone missing
        chk("Hook 8 bytes present in ROM hook blob", False, f"cannot assemble: {e}")
    else:
        h8 = DATE_BOX_HOOK_ADDR - HOOK_RAM_ADDR
        d8 = DATE_BOX_DATA - HOOK_RAM_ADDR
        chk(f"Hook 8 and its data fit inside the 3rd autoload entry (size 0x{e_size:x})",
            e_size >= d8 + DATE_BOX_DATA_SIZE, f"data ends at blob +0x{d8 + DATE_BOX_DATA_SIZE:x}")
        chk(f"Hook 8 bytes present at 0x{DATE_BOX_HOOK_ADDR:08x} ({len(hook8)} bytes)",
            bytes(arm9[hook_init_off + h8:hook_init_off + h8 + len(hook8)]) == hook8)
        data = bytes(arm9[hook_init_off + d8:hook_init_off + d8 + DATE_BOX_DATA_SIZE])
        chk("Hook 8 data filled by step 7 (magic, centre, 3 month + 7 weekday + 31 day widths, strip)",
            data[:8] == b"DATEHUD1" and struct.unpack_from("<H", data, 8)[0] > 0
            and all(data[16:19]) and all(data[20:27]) and all(data[29:60]) and any(data[64:1088]),
            f"data {data[:32].hex()}...")

    # 5h. Item price "1000 yen": branch to hook 9, hook bytes, digit table, words.
    PRICE_YEN_SITE, PRICE_YEN_HOOK_ADDR = 0x020356E4, 0x023C15A0
    py_word = struct.unpack_from("<I", arm9, PRICE_YEN_SITE - ARM9_RAM_BASE)[0]
    expected_py = 0xEA000000 | (((PRICE_YEN_HOOK_ADDR - (PRICE_YEN_SITE + 8)) >> 2) & 0x00FFFFFF)
    chk(f"Item price 0x{PRICE_YEN_SITE:08x} = B 0x{PRICE_YEN_HOOK_ADDR:08x}",
        py_word == expected_py, f"got 0x{py_word:08x}, expected 0x{expected_py:08x}")
    try:
        from build_boot_hook import assemble_price_yen_hook
        hook9 = assemble_price_yen_hook()
    except ImportError as e:   # keystone missing
        chk("Hook 9 bytes present in ROM hook blob", False, f"cannot assemble: {e}")
    else:
        h9 = PRICE_YEN_HOOK_ADDR - HOOK_RAM_ADDR
        chk(f"Hook 9 bytes present at 0x{PRICE_YEN_HOOK_ADDR:08x} ({len(hook9)} bytes)",
            bytes(arm9[hook_init_off + h9:hook_init_off + h9 + len(hook9)]) == hook9)
    t_off = 0x0207CA98 - ARM9_RAM_BASE
    chk("Digit table 0x0207CA98 is half-width (0x90 + ASCII)",
        bytes(arm9[t_off:t_off + 20]) == bytes(b for d in range(10) for b in (0x90, 0x30 + d)))
    for addr, word in ((0x020356AC, 0xE2877006), (0x020356F4, 0xE2871018),
                       (0x0203570C, 0xE1A00000), (0x02035720, 0xE1A00000)):
        got = struct.unpack_from("<I", arm9, addr - ARM9_RAM_BASE)[0]
        chk(f"Price routine word 0x{addr:08x} = 0x{word:08x}", got == word, f"got 0x{got:08x}")

    # 5h2. Profile page date: branch to hook 10, hook bytes, data filled by step 7.
    PD_SITE, PD_HOOK, PD_DATA = 0x02053178, 0x023C4C00, 0x023C4E00
    pd_word = struct.unpack_from("<I", arm9, PD_SITE - ARM9_RAM_BASE)[0]
    expected_pd = 0xEA000000 | (((PD_HOOK - (PD_SITE + 8)) >> 2) & 0x00FFFFFF)
    chk(f"Profile date 0x{PD_SITE:08x} = B 0x{PD_HOOK:08x}",
        pd_word == expected_pd, f"got 0x{pd_word:08x}, expected 0x{expected_pd:08x}")
    try:
        from build_boot_hook import assemble_profile_date_hook
        hook10 = assemble_profile_date_hook()
    except ImportError as e:   # keystone missing
        chk("Hook 10 bytes present in ROM hook blob", False, f"cannot assemble: {e}")
    else:
        h10 = hook_init_off + PD_HOOK - HOOK_RAM_ADDR
        chk(f"Hook 10 bytes present at 0x{PD_HOOK:08x} ({len(hook10)} bytes)",
            e_size >= PD_DATA + 64 - HOOK_RAM_ADDR and bytes(arm9[h10:h10 + len(hook10)]) == hook10)
        data = bytes(arm9[hook_init_off + PD_DATA - HOOK_RAM_ADDR:][:64])
        chk("Hook 10 data filled by step 7 (magic, tiles, centre, gaps, widths)",
            data[:8] == b"PROFDATE" and all(struct.unpack_from("<3H", data, 8)) and all(data[14:16])
            and all(data[16:19]) and all(data[20:27]) and all(data[29:60]), f"data {data[:32].hex()}...")

    # 5i. Heap guard: the game's heap must end where the text bank starts.
    hg_word = struct.unpack_from("<I", arm9, 0x0201C0A4 - ARM9_RAM_BASE)[0]
    expected_hg = 0xE3A02600 | (SCRIPT_REGION_BASE >> 20)   # mov r2, #SCRIPT_REGION_BASE
    chk(f"Heap guard 0x0201c0a4 = mov r2, #0x{SCRIPT_REGION_BASE:08x}",
        hg_word == expected_hg, f"got 0x{hg_word:08x}, expected 0x{expected_hg:08x}")

    # 5h3. Sales Pitch quiz: each speech points at its own question list.
    from build_patched_rom import SALES_PITCH_LISTS
    for addr, _orig, want, what in SALES_PITCH_LISTS:
        got = struct.unpack_from("<I", arm9, addr - ARM9_RAM_BASE)[0]
        chk(f"Sales Pitch 0x{addr:08x} -> 0x{want:08x} ({what})", got == want, f"got 0x{got:08x}")

    # 6. NDS header CRC
    raw = args.rom.read_bytes()
    expected_crc = struct.unpack_from("<H", raw, 0x15E)[0]

    def crc16_modbus(buf: bytes) -> int:
        crc = 0xFFFF
        for b in buf:
            crc ^= b
            for _ in range(8):
                if crc & 1:
                    crc = (crc >> 1) ^ 0xA001
                else:
                    crc >>= 1
        return crc & 0xFFFF
    actual = crc16_modbus(raw[:0x15E])
    chk(f"Header CRC valid (0x{expected_crc:04x})", actual == expected_crc,
        f"computed 0x{actual:04x}")

    # 7. DS menu title
    import banner
    chk("DS menu title is English in all six languages, checksum valid",
        banner.is_translated(bytes(rom.iconBanner)))

    print()
    if chk.failed:
        print(f"FAILED: {chk.failed} of {chk.passed + chk.failed} checks")
        return 1
    print(f"OK: all {chk.passed} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
