"""Dump the first 32 bytes of every R00 file and categorize by header pattern.

Header hypothesis:
    u8  flags
    u24 decompressed_size_le
    u32 method_word
    <compressed data>

We want to see which method_word values exist across all R00 files.
"""

from __future__ import annotations

import ndspy.rom


def main() -> int:
    rom = ndspy.rom.NintendoDSRom.fromFile("roms/YNAJA4_00.nds")

    def walk(folder, prefix=""):
        for file_id, name in folder.files:
            yield prefix + name
        for sub_name, sub_folder in folder.folders:
            yield from walk(sub_folder, prefix + sub_name + "/")

    # Iterate using the flat filenames list instead
    filenames = []
    def collect(folder, prefix=""):
        for sub_name, sub_folder in folder.folders:
            collect(sub_folder, prefix + sub_name + "/")
        for filename in folder.files:
            filenames.append(prefix + filename)

    # Try the standard attribute
    try:
        # ndspy has Filenames.files (list) and .folders (list of (name, Filenames))
        fs = rom.filenames
        def recurse(fs_obj, prefix=""):
            for f in fs_obj.files:
                filenames.append(prefix + f)
            for f_name, child in fs_obj.folders:
                recurse(child, prefix + f_name + "/")
        recurse(fs)
    except Exception as e:
        print(f"err walking filenames: {e}")
        return 1

    # Filter to R00 only
    r00_files = sorted([f for f in filenames if f.endswith(".R00")])
    print(f"found {len(r00_files)} R00 files")

    by_method: dict[int, list[str]] = {}
    rows = []
    for path in r00_files:
        data = rom.getFileByName(path)
        if len(data) < 16:
            continue
        flags = data[0]
        dec_size = data[1] | (data[2] << 8) | (data[3] << 16)
        method_word = int.from_bytes(data[4:8], "little")
        method_lo = method_word & 0xFF
        # Sample rest of header
        hex32 = " ".join(f"{b:02X}" for b in data[:32])
        rows.append((path, flags, dec_size, method_word, method_lo, hex32))
        by_method.setdefault(method_lo, []).append(path)

    # Print table sorted by method
    rows.sort(key=lambda r: (r[4], r[0]))
    print()
    print(f"{'file':32s}  fl  {'dec_size':>10s}  {'method_word':>12s}  mlo  {'header32':s}")
    for path, flags, dec_size, method_word, method_lo, hex32 in rows:
        print(f"  {path:30s}  {flags:02X}  {dec_size:10,}  0x{method_word:08X}   {method_lo:3}  {hex32}")

    print("\n=== methods (low byte) ===")
    for m, files in sorted(by_method.items()):
        print(f"  method={m} (0x{m:02X}): {len(files)} files")
        for f in files[:5]:
            print(f"    {f}")
        if len(files) > 5:
            print(f"    ... and {len(files) - 5} more")

    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
