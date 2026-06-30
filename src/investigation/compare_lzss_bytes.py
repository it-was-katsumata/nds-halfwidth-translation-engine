"""Compare original LZSS chunk1 bytes vs my recompressed bytes to find differences."""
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


def parse_lzss_commands(payload: bytes, max_iter: int = 100):
    """Parse first N LZSS commands from payload (after 3-byte BE24 header)."""
    cmds = []
    si = 3
    while si < len(payload) and len(cmds) < max_iter:
        ctrl = payload[si]
        cs = ctrl if ctrl < 128 else ctrl - 256
        si += 1
        if cs >= 0:
            literals = []
            for _ in range(cs + 1):
                if si < len(payload):
                    literals.append(payload[si])
                    si += 1
            cmds.append(("LIT", cs + 1, bytes(literals)))
        else:
            if si >= len(payload):
                break
            dl = payload[si]
            si += 1
            rl = ((ctrl & 0x7C) >> 2) + 3
            dh = ctrl & 3
            d = (dh << 8) + dl
            cmds.append(("REF", rl, d))
    return cmds


def main():
    rom = ndspy.rom.NintendoDSRom.fromFile("roms/YNAJA4_00.nds")
    data = rom.getFileByName("bmp/st1.R00")
    chunks = find_st1_chunks(data)

    # Original chunk1 compressed bytes
    orig_c1 = bytes(data[chunks[1][0] : chunks[1][0] + chunks[1][1]])
    print(f"Original chunk1: {len(orig_c1)} bytes")
    print(f"  First 32 bytes: {' '.join(f'{b:02X}' for b in orig_c1[:32])}")

    # Re-compress same data
    new_c1 = compress_with_header(chunks[1][2])
    print(f"\nRecompressed chunk1: {len(new_c1)} bytes")
    print(f"  First 32 bytes: {' '.join(f'{b:02X}' for b in new_c1[:32])}")

    # Headers should match
    print(f"\nOriginal header: {orig_c1[:3].hex()}")
    print(f"Recompressed header: {new_c1[:3].hex()}")

    # Parse ALL commands and statistics
    orig_cmds = parse_lzss_commands(orig_c1, max_iter=999999)
    new_cmds = parse_lzss_commands(new_c1, max_iter=999999)

    print(f"\nOriginal: {len(orig_cmds)} commands")
    print(f"My encoded: {len(new_cmds)} commands")

    def stats(name, cmds):
        lit_count = sum(1 for c in cmds if c[0] == "LIT")
        ref_count = sum(1 for c in cmds if c[0] == "REF")
        lit_lens = sorted({c[1] for c in cmds if c[0] == "LIT"})
        ref_lens = sorted({c[1] for c in cmds if c[0] == "REF"})
        print(f"\n{name}:")
        print(f"  LIT commands: {lit_count}, unique lengths: {lit_lens}")
        print(f"  REF commands: {ref_count}, unique lengths: {ref_lens}")
        # Distribution of LIT lengths
        from collections import Counter
        lit_freq = Counter(c[1] for c in cmds if c[0] == "LIT")
        print(f"  LIT length distribution (top 10): {dict(sorted(lit_freq.items())[:10])}")

    stats("Original", orig_cmds)
    stats("My encoded", new_cmds)


if __name__ == "__main__":
    main()
