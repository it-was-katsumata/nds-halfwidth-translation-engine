"""Test: rebuild st1.R00 with NO changes - just decompress+recompress.

If this also crashes the game, the LZSS compressor is broken.
If this works, my tile modifications are the issue.
"""
from __future__ import annotations

import sys
from pathlib import Path

import ndspy.rom

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # src/ (lzss moved here)
from lzss import decode_lzss_blob
from lzss_compress import compress_with_header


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


def main() -> int:
    rom_in = sys.argv[1] if len(sys.argv) > 1 else "roms/YNAJA4_00.nds"
    rom_out = sys.argv[2] if len(sys.argv) > 2 else "roms/YNAJA4_00_test_noop.nds"

    rom = ndspy.rom.NintendoDSRom.fromFile(rom_in)
    data = rom.getFileByName("bmp/st1.R00")
    print(f"Loaded {rom_in}: bmp/st1.R00 = {len(data)} bytes")

    chunks = find_st1_chunks(data)
    print(f"  {len(chunks)} chunks")
    for i, (off, consumed, dec) in enumerate(chunks):
        print(f"    chunk{i}: off=0x{off:04X} consumed={consumed} decoded={len(dec)}")

    # NO modifications - just recompress
    chunk0_raw = bytes(data[chunks[0][0] : chunks[0][0] + chunks[0][1]])
    chunk2_raw = bytes(data[chunks[2][0] : chunks[2][0] + chunks[2][1]])

    # Recompress chunk1 with NO changes
    chunk1_dec = chunks[1][2]
    chunk1_new = compress_with_header(chunk1_dec)
    print(f"\nRecompressed chunk1: {len(chunk1_new)} bytes (was {chunks[1][1]})")

    out = bytearray()
    out += chunk0_raw
    while len(out) % 4 != 0:
        out.append(0)
    out += chunk1_new
    while len(out) % 4 != 0:
        out.append(0)
    out += chunk2_raw
    while len(out) < len(data):
        out.append(0)

    # Verify roundtrip
    new_chunks = find_st1_chunks(bytes(out))
    if len(new_chunks) < 3:
        print(f"ERROR: only {len(new_chunks)} chunks in rebuilt file")
        return 1
    if new_chunks[1][2] != chunk1_dec:
        print(f"ERROR: chunk1 decoded mismatch")
        return 1
    print(f"Roundtrip verified")

    rom.setFileByName("bmp/st1.R00", bytes(out))
    rom.saveToFile(rom_out)
    print(f"Wrote {rom_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
