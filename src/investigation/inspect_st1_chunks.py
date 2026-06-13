"""Inspect each st1.R00 chunk in detail."""
from __future__ import annotations

import sys
from pathlib import Path

import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # src/ (lzss moved here)
from lzss import decode_lzss_blob


def find_st1_chunks(data: bytes):
    chunks = []
    pos = 0
    idx = 0
    while pos + 4 < len(data):
        dec_size = (data[pos] << 16) | (data[pos + 1] << 8) | data[pos + 2]
        if 0 < dec_size < 200_000:
            try:
                dec, info = decode_lzss_blob(bytes(data[pos:]))
                if info.get("match") and 8 <= len(dec) <= 200_000:
                    consumed = info["consumed"]
                    chunks.append((pos, consumed, dec))
                    pos += consumed
                    pos = (pos + 3) & ~3
                    idx += 1
                    if idx > 20:
                        break
                    continue
            except Exception:
                pass
        pos += 1
    return chunks


def main():
    rom = ndspy.rom.NintendoDSRom.fromFile("roms/YNAJA4_00.nds")
    data = rom.getFileByName("bmp/st1.R00")
    chunks = find_st1_chunks(data)

    print(f"=== chunk0 ({len(chunks[0][2])} bytes) ===")
    print(f"  First 64 bytes:")
    for i in range(0, 64, 16):
        hex_bytes = " ".join(f"{b:02X}" for b in chunks[0][2][i:i+16])
        print(f"    {i:04X}: {hex_bytes}")

    print(f"\n=== chunk1 ({len(chunks[1][2])} bytes) ===")
    print(f"  First 64 bytes:")
    for i in range(0, 64, 16):
        hex_bytes = " ".join(f"{b:02X}" for b in chunks[1][2][i:i+16])
        print(f"    {i:04X}: {hex_bytes}")
    # ANCG magic and structure
    if chunks[1][2][:4] == b"ANCG":
        print(f"  ANCG header: size_field = 0x{int.from_bytes(chunks[1][2][4:8], 'little'):08X} ({int.from_bytes(chunks[1][2][4:8], 'little')})")

    print(f"\n=== chunk2 ({len(chunks[2][2])} bytes) ===")
    print(f"  First 64 bytes:")
    for i in range(0, 64, 16):
        hex_bytes = " ".join(f"{b:02X}" for b in chunks[2][2][i:i+16])
        print(f"    {i:04X}: {hex_bytes}")

    # Check chunk0 - maybe it has pointers to chunks
    # First 16 bytes look like header: count + offsets?
    c0 = chunks[0][2]
    print(f"\n=== chunk0 header interpretation ===")
    for i in range(0, 32, 4):
        v = int.from_bytes(c0[i:i+4], "little")
        print(f"  +0x{i:02X}: 0x{v:08X} ({v})")


if __name__ == "__main__":
    main()
