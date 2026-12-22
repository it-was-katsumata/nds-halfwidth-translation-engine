"""Put the English text engine into the ROM (step 6).

How the hooks get into memory: the space that looks free inside ARM9 is not
(0x02073AC8 holds a resource table the game writes to), so the hook code goes
to 0x023C0000 through the DS autoload list instead. That address is past
BSS_end (0x021C2180), so the start-up clear leaves it alone.

  1. The bytes of boot_hook.bin go where the autoload list was, at the end of
     ARM9, followed by the list with a third entry
     { dest = 0x023C0000, size = len(boot_hook.bin), bss = 0 }.
  2. The autoload table at 0x02000B68 gets the new start and end of the list.
     The init-data start and the BSS bounds stay as they were.
  3. The ten instructions in patch_layout.HOOK_SITES become branches to the hooks.
  4. A few words change in place: the item price routine, the Sales Pitch
     question lists, the end of the heap, and the pointers of
     ptr_table_patches.bin (text the game composes in its own buffers).

At boot the autoload code copies the hooks to 0x023C0000. The first hook that
runs loads the two files this step adds to NitroFS, /sou/script_en.bin and
/sou/script_remap.bin.

Every replaced word is checked against the original game first.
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
    HEAP_END, HOOK_ADDR, HOOK_INFO_MAGIC, HOOK_SITES, XLAT_ADDR, check_sizes,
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

# Item price in the shop / flea-market bubble: "１０００円" -> "1000 yen".
# The price routine (0x02035600) copies 2-byte digits from the table at
# 0x0207CA98 (full-width ０-９, then 円); English text has no full-width digits
# (the encoder turns CMD 0x02 into the ASCII CMD 0x03), so the table gets the
# half-width codes (0x90 page + ASCII cell). Its only other user is that CMD
# 0x02. Hook 9 replaces the 円 store with " yen"; the routine's own width
# sums for centring change from 12 px per digit / 12 for 円 to 6 / 24.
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


def load_ptr_patches(path: Path) -> list[tuple[int, int]]:
    """Read ptr_table_patches.bin: (offset in ARM9, new pointer) pairs."""
    data = path.read_bytes()
    n = struct.unpack_from("<I", data, 0)[0]
    if len(data) != 4 + 8 * n:
        raise SystemExit(f"ERROR: {path} is damaged - rerun relocate_script.py")
    return [struct.unpack_from("<II", data, 4 + 8 * i) for i in range(n)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom",         type=Path, default=ROM_PATH)
    ap.add_argument("--script-bin",  type=Path, default=SCRIPT_BIN)
    ap.add_argument("--remap-bin",   type=Path, default=REMAP_BIN)
    ap.add_argument("--hook-bin",    type=Path, default=HOOK_BIN)
    ap.add_argument("--out",         type=Path, default=PATCHED_ROM)
    args = ap.parse_args()

    for f in [args.rom, args.script_bin, args.remap_bin, args.hook_bin, PTR_PATCHES_BIN]:
        if not f.is_file():
            print(f"ERROR: {f} not found"); return 1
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
    last = max(h.hook for h in HOOK_SITES.values())
    if HOOK_DEST_RAM + len(hook_blob) <= last:
        print(f"ERROR: {args.hook_bin} ends at 0x{HOOK_DEST_RAM+len(hook_blob):08x}, "
              f"before the hook at 0x{last:08x} - rerun build_boot_hook.py")
        return 1

    def put(addr: int, orig: int, new: int, what: str) -> None:
        """Replace one ARM9 word, after checking that the original is there."""
        off = addr - ARM9_RAM_BASE
        cur = struct.unpack_from("<I", arm9, off)[0]
        if cur != orig:
            raise SystemExit(f"ERROR: 0x{addr:08x} = 0x{cur:08x}, expected 0x{orig:08x} ({what})")
        struct.pack_into("<I", arm9, off, new)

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
    #   ARM9+0xEC160..          : NEW entry 2 init = hook bytes
    #   then                    : list (3 entries x 12 b = 36 b)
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

    # ── 4. Branches to the hooks ──
    for n, h in HOOK_SITES.items():
        put(h.site, h.orig_word, h.branch_word, h.what)
        print(f"  [4] Hook {n:<2} {h.what}: 0x{h.site:08x} -> "
              f"{'BL' if h.link else 'B'} 0x{h.hook:08x}")

    # ── 5. Words changed in place ──
    t_off = DIGIT_TABLE_ADDR - ARM9_RAM_BASE
    if bytes(arm9[t_off:t_off + 20]) != DIGIT_TABLE_ORIG:
        print(f"ERROR: digit table 0x{DIGIT_TABLE_ADDR:08x} is not the original"); return 1
    arm9[t_off:t_off + 20] = DIGIT_TABLE_NEW
    for edit in PRICE_WORD_EDITS:
        put(*edit)
    print(f"  [5] Item price: half-width digit table, {len(PRICE_WORD_EDITS)} word edits")
    for edit in SALES_PITCH_LISTS:
        put(*edit)
    print(f"      Sales Pitch quiz: {len(SALES_PITCH_LISTS)} question lists put back "
          f"with their speeches (a bug of the original game)")
    put(HEAP_END_SITE, HEAP_END_ORIG_WORD, HEAP_END_NEW_WORD, "heap end")
    print(f"      Heap guard: the heap ends at 0x{HEAP_END:08x}")

    patches = load_ptr_patches(PTR_PATCHES_BIN)
    for off, new_addr in patches:
        if not 0 <= off <= list_start_off - 4:
            print(f"ERROR: {PTR_PATCHES_BIN.name}: offset 0x{off:x} is outside the original ARM9")
            return 1
        struct.pack_into("<I", arm9, off, new_addr)
    print(f"      {len(patches)} text pointers now point into the English text bank")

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
