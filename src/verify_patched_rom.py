"""Check the finished ROM without running it (step 8).

Text engine:
  - the hook code is in ARM9 behind the third autoload entry, matches
    boot_hook.bin and is what the current source assembles to
  - the ten branches of patch_layout.HOOK_SITES are planted
  - /sou/script_en.bin and /sou/script_remap.bin are in the ROM and equal the
    local files; the sizes the hook was assembled for match them
  - every pointer of ptr_table_patches.bin is in place and points into the text bank
  - the in-place edits: item price, Sales Pitch lists, heap end, fixed ARM9 labels
  - step 7 filled the data blocks of Hooks 7, 8 and 10
Graphics:
  - every rewritten .R00 file is exactly what step 7 wrote (graphics_build.tsv)
  - every chunk of these files lies inside the file, unpacks, and is the same kind of
    data as in the original game
  - every file no step rewrites is untouched
  - with --graphics: running step 7 again gives the same ROM (about a minute)
Also: header checksum and DS menu title.

Exits non-zero if any check fails, or if a file to compare with is missing.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import struct
import sys
from pathlib import Path

import ndspy.rom

sys.path.insert(0, str(Path(__file__).resolve().parent))
from patch_layout import (  # noqa: E402
    HOOK_ADDR, HOOK_INFO_MAGIC, HOOK_SITES, REMAP_BASE, SCRIPT_REGION_BASE, XLAT_ADDR, check_sizes, padded_size,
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
PTR_PATCHES_BIN = ROOT / "translation_data" / "ptr_table_patches.bin"
GRAPHICS_TSV = ROOT / "translation_data" / "graphics_build.tsv"
REMAP_BIN    = ROOT / "translation_data" / "script_msg_remap.bin"
HOOK_BIN     = ROOT / "translation_data" / "boot_hook.bin"

ARM9_RAM_BASE       = 0x02000000
HOOK_RAM_ADDR       = HOOK_ADDR      # loaded via autoload entry
SCRIPT_LAUNCH       = HOOK_SITES[1].site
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


def check_graphics(chk: Check, rom, rom_path: Path, rebuild: bool) -> None:
    """The .R00 files step 7 rewrote, the files it must leave alone, the ARM9 labels."""
    from lzss import decode_lzss_blob
    import translate_r00_graphics as gfx
    orig = ndspy.rom.NintendoDSRom.fromFile(str(ORIGINAL_ROM))
    rewritten = {f for files in gfx.PATCH_OP_FILES.values() for f in files}

    bad, chunks, changed = [], 0, 0
    for fname in sorted(rewritten):
        new, old = rom.getFileByName(fname), orig.getFileByName(fname)
        table, count = gfx.R00_CHUNK_TABLES[fname]
        n_changed = 0
        for i in range(count):
            o, s = gfx.read_chunk_entry(rom.arm9, table, i)
            oo, os_ = gfx.read_chunk_entry(orig.arm9, table, i)
            chunks += 1
            if o + s > len(new):
                bad.append(f"{fname}[{i}] runs past the file")
                continue
            if new[o:o + s] == old[oo:oo + os_]:
                continue
            n_changed += 1
            was, was_info = decode_lzss_blob(bytes(old[oo:oo + os_]))
            now, info = decode_lzss_blob(bytes(new[o:o + s]))
            if not was_info.get("match"):       # stored as it is, without packing
                if s != os_ or new[o:o + 8] != old[oo:oo + 8]:
                    bad.append(f"{fname}[{i}] changed size or header")
            elif not info.get("match"):
                bad.append(f"{fname}[{i}] does not unpack")
            elif now[:4] != was[:4] or len(now) < 8:
                bad.append(f"{fname}[{i}] changed its kind of data")
        if not n_changed:
            bad.append(f"{fname} is still the Japanese file")
        changed += n_changed
    chk(f"{len(rewritten)} graphics files: {chunks} chunks in bounds, "
        f"{changed} redrawn chunks unpack", not bad, "; ".join(bad[:5]))

    wrote = dict(ln.split("\t") for ln in GRAPHICS_TSV.read_text(encoding="utf-8").splitlines())
    bad = [f for f in sorted(rewritten)
           if hashlib.sha256(rom.getFileByName(f)).hexdigest() != wrote.get(f)]
    chk("The graphics files are exactly what step 7 wrote", not bad, ", ".join(bad[:5]))

    touched = [orig.filenames.filenameOf(i) for i, data in enumerate(orig.files)
               if rom.files[i] != data and orig.filenames.filenameOf(i) not in rewritten]
    chk("Files no step rewrites are the original ones", not touched, ", ".join(map(str, touched[:5])))

    bad = [f"0x{a:08x}" for jp, en, addrs in gfx.ARM9_LABELS for a in addrs
           if bytes(rom.arm9[a - ARM9_RAM_BASE:][:len(en)]) != en]
    chk("Fixed-width ARM9 labels (Wage, Money...) are English", not bad, ", ".join(bad))

    if rebuild:
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            again = Path(tmp) / "again.nds"
            run = subprocess.run([sys.executable, str(Path(gfx.__file__)), "--rom-in", str(rom_path),
                                  "--rom-out", str(again)], stdout=subprocess.DEVNULL)
            chk("Step 7 run again gives the same ROM",
                run.returncode == 0 and again.read_bytes() == rom_path.read_bytes(),
                f"step 7 exit code {run.returncode}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom",        type=Path, default=PATCHED_ROM)
    ap.add_argument("--script-bin", type=Path, default=SCRIPT_BIN)
    ap.add_argument("--remap-bin",  type=Path, default=REMAP_BIN)
    ap.add_argument("--hook-bin",   type=Path, default=HOOK_BIN)
    ap.add_argument("--graphics", action="store_true",
                    help="Also run step 7 again and require the same ROM.")
    args = ap.parse_args()

    for f in (args.rom, args.script_bin, args.remap_bin, args.hook_bin, PTR_PATCHES_BIN,
              GRAPHICS_TSV, ORIGINAL_ROM):
        if not f.is_file():
            print(f"ERROR: {f} not found; run the build steps first"); return 1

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

    # 2. The ten branches to the hooks
    for n, h in HOOK_SITES.items():
        got = struct.unpack_from("<I", arm9, h.site - ARM9_RAM_BASE)[0]
        chk(f"Hook {n}: 0x{h.site:08x} ({h.what}) = {'BL' if h.link else 'B'} 0x{h.hook:08x}",
            got == h.branch_word, f"got 0x{got:08x}, expected 0x{h.branch_word:08x}")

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
            rom_data == local.ljust(padded_size(len(local)), b"\0"),
            f"rom={len(rom_data):,}b vs local={len(local):,}b")

    # 4. /sou/script_remap.bin reachable + matches local
    fid_remap = rom.filenames.idOf("sou/script_remap.bin")
    chk("/sou/script_remap.bin reachable", fid_remap is not None,
        f"file id = {fid_remap}")
    if fid_remap is not None and args.remap_bin.is_file():
        local = args.remap_bin.read_bytes()
        rom_data = rom.files[fid_remap]
        chk("/sou/script_remap.bin contents match local",
            rom_data == local.ljust(padded_size(len(local)), b"\0"),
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

    # 5d. Hook 5 must be present at its offset in the hook blob.
    NAME_COPY_HOOK_ADDR = HOOK_SITES[5].hook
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

    # 5e. Hook 6 (speaker name tag)
    NAME_TAG_HOOK_ADDR = HOOK_SITES[6].hook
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

    # 5f. Hook 7 (Schedule tab), and its data block filled by step 7.
    SCHED_TAB_HOOK_ADDR = HOOK_SITES[7].hook
    SCHED_TAB_DATA = 0x023C1200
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

    # 5g. Hook 8 (date box), and its data block filled by step 7.
    DATE_BOX_HOOK_ADDR = HOOK_SITES[8].hook
    DATE_BOX_DATA = 0x023C1600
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

    # 5h. Item price "1000 yen": hook 9, digit table, words.
    PRICE_YEN_HOOK_ADDR = HOOK_SITES[9].hook
    try:
        from build_boot_hook import assemble_price_yen_hook
        hook9 = assemble_price_yen_hook()
    except ImportError as e:   # keystone missing
        chk("Hook 9 bytes present in ROM hook blob", False, f"cannot assemble: {e}")
    else:
        h9 = PRICE_YEN_HOOK_ADDR - HOOK_RAM_ADDR
        chk(f"Hook 9 bytes present at 0x{PRICE_YEN_HOOK_ADDR:08x} ({len(hook9)} bytes)",
            bytes(arm9[hook_init_off + h9:hook_init_off + h9 + len(hook9)]) == hook9)
    from build_patched_rom import (
        DIGIT_TABLE_ADDR, DIGIT_TABLE_NEW, HEAP_END_NEW_WORD, HEAP_END_SITE,
        PRICE_WORD_EDITS, SALES_PITCH_LISTS, load_ptr_patches,
    )
    t_off = DIGIT_TABLE_ADDR - ARM9_RAM_BASE
    chk(f"Digit table 0x{DIGIT_TABLE_ADDR:08x} is half-width (0x90 + ASCII)",
        bytes(arm9[t_off:t_off + 20]) == DIGIT_TABLE_NEW)
    for addr, _orig, word, _what in PRICE_WORD_EDITS:
        got = struct.unpack_from("<I", arm9, addr - ARM9_RAM_BASE)[0]
        chk(f"Price routine word 0x{addr:08x} = 0x{word:08x}", got == word, f"got 0x{got:08x}")

    # 5h2. Hook 10 (profile page date), and its data block filled by step 7.
    PD_HOOK, PD_DATA = HOOK_SITES[10].hook, 0x023C4E00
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
    hg_word = struct.unpack_from("<I", arm9, HEAP_END_SITE - ARM9_RAM_BASE)[0]
    chk(f"Heap guard 0x{HEAP_END_SITE:08x} = mov r2, #0x{SCRIPT_REGION_BASE:08x}",
        hg_word == HEAP_END_NEW_WORD, f"got 0x{hg_word:08x}, expected 0x{HEAP_END_NEW_WORD:08x}")

    # 5h3. Sales Pitch quiz: each speech points at its own question list.
    for addr, _orig, want, what in SALES_PITCH_LISTS:
        got = struct.unpack_from("<I", arm9, addr - ARM9_RAM_BASE)[0]
        chk(f"Sales Pitch 0x{addr:08x} -> 0x{want:08x} ({what})", got == want, f"got 0x{got:08x}")

    # 5j. Pointers of text the game composes itself (weekdays, schedule, jobs...)
    if PTR_PATCHES_BIN.is_file():
        patches = load_ptr_patches(PTR_PATCHES_BIN)
        bank_end = SCRIPT_REGION_BASE + n_script
        bad = [off for off, want in patches
               if struct.unpack_from("<I", arm9, off)[0] != want
               or not SCRIPT_REGION_BASE <= want < bank_end]
        chk(f"All {len(patches)} text pointers of {PTR_PATCHES_BIN.name} are in place",
            bool(patches) and not bad,
            f"{len(bad)} wrong, first at 0x{ARM9_RAM_BASE + bad[0]:08x}" if bad else "")
    else:
        chk(f"{PTR_PATCHES_BIN.name} exists", False, "run relocate_script.py")

    check_graphics(chk, rom, args.rom, args.graphics)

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
