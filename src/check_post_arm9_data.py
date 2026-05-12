"""Check for post-ARM9 data and other overlooked ROM regions.

The NDS ROM has the following layout (from header at offset 0):
  +0x20  arm9_rom_offset (u32)
  +0x24  arm9_entry_addr (u32)
  +0x28  arm9_ram_addr   (u32)
  +0x2C  arm9_size       (u32)
  +0x30  arm7_rom_offset (u32)
  +0x34  arm7_entry_addr (u32)
  +0x38  arm7_ram_addr   (u32)
  +0x3C  arm7_size       (u32)
  +0x40  fnt_rom_offset  (u32)  -- filename table
  +0x44  fnt_size        (u32)
  +0x48  fat_rom_offset  (u32)  -- file allocation table
  +0x4C  fat_size        (u32)
  +0x50  arm9_overlay_rom_offset (u32)
  +0x54  arm9_overlay_size (u32)
  +0x58  arm7_overlay_rom_offset (u32)
  +0x5C  arm7_overlay_size (u32)

  Additional at +0x80: total ROM size, header size (0x4000 typical)

If there's a gap between arm9_rom_offset+arm9_size and arm7_rom_offset,
it's "post-arm9 data" — often BSS init values, static data, or compressed
payloads loaded into main RAM beyond the arm9 image.
"""

import struct
from pathlib import Path


def main() -> int:
    rom = Path("roms/YNAJA4_00.nds").read_bytes()
    print(f"ROM size: {len(rom):,} bytes")
    print()

    h = {}
    h["arm9_rom_off"] = struct.unpack_from("<I", rom, 0x20)[0]
    h["arm9_entry"] = struct.unpack_from("<I", rom, 0x24)[0]
    h["arm9_ram"] = struct.unpack_from("<I", rom, 0x28)[0]
    h["arm9_size"] = struct.unpack_from("<I", rom, 0x2C)[0]
    h["arm7_rom_off"] = struct.unpack_from("<I", rom, 0x30)[0]
    h["arm7_entry"] = struct.unpack_from("<I", rom, 0x34)[0]
    h["arm7_ram"] = struct.unpack_from("<I", rom, 0x38)[0]
    h["arm7_size"] = struct.unpack_from("<I", rom, 0x3C)[0]
    h["fnt_rom_off"] = struct.unpack_from("<I", rom, 0x40)[0]
    h["fnt_size"] = struct.unpack_from("<I", rom, 0x44)[0]
    h["fat_rom_off"] = struct.unpack_from("<I", rom, 0x48)[0]
    h["fat_size"] = struct.unpack_from("<I", rom, 0x4C)[0]
    h["a9_ov_off"] = struct.unpack_from("<I", rom, 0x50)[0]
    h["a9_ov_size"] = struct.unpack_from("<I", rom, 0x54)[0]
    h["a7_ov_off"] = struct.unpack_from("<I", rom, 0x58)[0]
    h["a7_ov_size"] = struct.unpack_from("<I", rom, 0x5C)[0]
    h["rom_total"] = struct.unpack_from("<I", rom, 0x80)[0]

    print("=== Header fields ===")
    for k, v in h.items():
        print(f"  {k:18s}: 0x{v:08X}  ({v:,})")

    a9_end = h["arm9_rom_off"] + h["arm9_size"]
    print()
    print(f"ARM9 occupies ROM 0x{h['arm9_rom_off']:08X} - 0x{a9_end:08X}")
    print(f"ARM7 starts at   ROM 0x{h['arm7_rom_off']:08X}")
    gap = h["arm7_rom_off"] - a9_end
    print(f"Gap between ARM9 end and ARM7 start: {gap:,} bytes")
    print()

    # --- Dump the gap if any
    if gap > 0:
        gap_data = rom[a9_end : h["arm7_rom_off"]]
        print(f"=== First 256 bytes of post-ARM9 data ===")
        for i in range(0, min(256, len(gap_data)), 16):
            chunk = gap_data[i : i + 16]
            hx = " ".join(f"{b:02X}" for b in chunk)
            ascii_s = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
            print(f"  +0x{i:04X}  {hx}  |{ascii_s}|")
        print()
        # Save it for later analysis
        Path("binaries/post_arm9.bin").write_bytes(gap_data)
        print(f"Saved gap to binaries/post_arm9.bin ({len(gap_data):,} bytes)")
        print()

        # Scan for F0xx u16 patterns in post_arm9
        f0_positions: list[int] = []
        for i in range(0, len(gap_data) - 1):
            if gap_data[i + 1] == 0xF0:
                f0_positions.append(i)
        print(f"  Raw 'xx F0' u16 occurrences in post-ARM9: {len(f0_positions)}")
        # Long runs
        clusters: list[tuple[int, int]] = []
        i = 0
        while i < len(f0_positions):
            start = f0_positions[i]
            while i + 1 < len(f0_positions) and f0_positions[i + 1] == f0_positions[i] + 2:
                i += 1
            end = f0_positions[i] + 2
            n = (end - start) // 2
            if n >= 3:
                clusters.append((start, n))
            i += 1
        print(f"  F0xx clusters (>=3 consecutive chars): {len(clusters)}")
        for start, n in clusters[:15]:
            sample = gap_data[start : start + min(64, 2 * n)]
            hx = " ".join(f"{b:02X}" for b in sample)
            print(f"    off 0x{start:08X}  len={n}  {hx}")

    # --- Also: check if the R00 files cover the NitroFS + everything
    print()
    print("=== File allocation table summary ===")
    fat_data = rom[h["fat_rom_off"] : h["fat_rom_off"] + h["fat_size"]]
    n_files = h["fat_size"] // 8
    print(f"FAT has {n_files} file entries")
    total_file_bytes = 0
    max_end = 0
    for i in range(n_files):
        start = struct.unpack_from("<I", fat_data, i * 8)[0]
        end = struct.unpack_from("<I", fat_data, i * 8 + 4)[0]
        total_file_bytes += end - start
        max_end = max(max_end, end)
    print(f"Max file end offset: 0x{max_end:08X}")
    print(f"ROM total vs max-file-end: {h['rom_total']:,} vs {max_end:,}")
    print(f"Bytes beyond last file: {h['rom_total'] - max_end:,}")

    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
