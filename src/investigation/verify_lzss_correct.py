"""Verify LZSS encoder produces decompressable output for original chunk1.

If decompressing my recompressed output produces the same bytes as the original
chunk1's decompressed data, the encoder is functionally correct.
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


def main():
    rom = ndspy.rom.NintendoDSRom.fromFile("roms/YNAJA4_00.nds")
    data = rom.getFileByName("bmp/st1.R00")
    chunks = find_st1_chunks(data)

    print("Original file chunks:")
    for i, (off, consumed, dec) in enumerate(chunks):
        print(f"  chunk{i}: compressed={consumed}b decoded={len(dec)}b")

    # Test 1: Recompress chunk1 with no changes, check roundtrip
    orig_dec = chunks[1][2]
    new_compressed = compress_with_header(orig_dec)
    new_dec, info = decode_lzss_blob(new_compressed)
    print(f"\nTest 1: recompress chunk1 unchanged")
    print(f"  recompressed size: {len(new_compressed)}b (was {chunks[1][1]}b)")
    print(f"  round-trip dec equal to original: {new_dec == orig_dec}")
    if new_dec != orig_dec:
        # Find first diff
        for i in range(min(len(new_dec), len(orig_dec))):
            if new_dec[i] != orig_dec[i]:
                print(f"  first diff at offset 0x{i:X}: orig=0x{orig_dec[i]:02X} new=0x{new_dec[i]:02X}")
                break

    # Test 2: rebuild full file and check NEW->decode roundtrip on all chunks
    out = bytearray()
    out += data[chunks[0][0] : chunks[0][0] + chunks[0][1]]
    while len(out) % 4 != 0:
        out.append(0)
    out += new_compressed
    while len(out) % 4 != 0:
        out.append(0)
    out += data[chunks[2][0] : chunks[2][0] + chunks[2][1]]
    while len(out) < len(data):
        out.append(0)

    new_chunks = find_st1_chunks(bytes(out))
    print(f"\nTest 2: rebuilt file")
    print(f"  rebuilt size: {len(out)}b (original: {len(data)}b)")
    print(f"  found {len(new_chunks)} chunks")
    for i, (off, consumed, dec) in enumerate(new_chunks):
        orig_dec_i = chunks[i][2]
        match = dec == orig_dec_i
        print(f"  chunk{i}: off=0x{off:04X} compressed={consumed}b decoded={len(dec)}b match_orig={match}")

    # Test 3: Check if my chunk0 was preserved EXACTLY at byte level
    new_c0 = bytes(out[new_chunks[0][0] : new_chunks[0][0] + new_chunks[0][1]])
    orig_c0 = bytes(data[chunks[0][0] : chunks[0][0] + chunks[0][1]])
    print(f"\nTest 3: chunk0 byte-level preservation")
    print(f"  match: {new_c0 == orig_c0}")
    print(f"  size: new={len(new_c0)} orig={len(orig_c0)}")

    new_c2 = bytes(out[new_chunks[2][0] : new_chunks[2][0] + new_chunks[2][1]])
    orig_c2 = bytes(data[chunks[2][0] : chunks[2][0] + chunks[2][1]])
    print(f"\nTest 4: chunk2 byte-level preservation")
    print(f"  match: {new_c2 == orig_c2}")
    print(f"  size: new={len(new_c2)} orig={len(orig_c2)}")


if __name__ == "__main__":
    main()
