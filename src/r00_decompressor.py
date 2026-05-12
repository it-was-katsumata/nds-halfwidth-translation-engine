"""Konami R00 decompressor — compression method 3 (RLUncomp / RLE).

Based on Nintendo DS BIOS RLUnCompWRAM format and loveemu labo's documentation
of Konami DS compression formats.

Header (8 bytes):
  +0  XX             reserved/flag byte
  +1  XX XX XX       u24 decompressed size (LE)? OR something else
  +4  03 00 00 00    method ID = 3 (RLUncomp)

Payload:
  Repeat until output buffer is filled:
    flag = next_byte()
    if flag & 0x80:
      # compressed: repeat byte (length+3) times
      length = (flag & 0x7F) + 3
      byte = next_byte()
      emit byte * length
    else:
      # uncompressed: copy (length+1) literal bytes
      length = (flag & 0x7F) + 1
      emit next_byte() * length   (wait — copy N literal bytes, not repeat)

Usage:
    python src/r00_decompressor.py bmp/scenario_chr.R00 [output_path]
"""

import struct
import sys
from pathlib import Path

import ndspy.rom


def decompress_rle_v1(data: bytes, max_size: int | None = None) -> bytes:
    """Standard RLUncomp: bit 7 = flag, low 7 bits = length.

    flag=0: copy (length+1) literal bytes
    flag=1: repeat next byte (length+3) times
    """
    out = bytearray()
    i = 0
    while i < len(data):
        if max_size is not None and len(out) >= max_size:
            break
        ctrl = data[i]
        i += 1
        length = ctrl & 0x7F
        if ctrl & 0x80:
            # RLE run of (length+3) bytes
            if i >= len(data):
                break
            byte = data[i]
            i += 1
            out.extend([byte] * (length + 3))
        else:
            # literal (length+1) bytes
            n = length + 1
            out.extend(data[i : i + n])
            i += n
    return bytes(out)


def decompress_rle_v2(data: bytes, max_size: int | None = None) -> bytes:
    """Variant: flag 1 = literal, flag 0 = RLE (opposite of v1)."""
    out = bytearray()
    i = 0
    while i < len(data):
        if max_size is not None and len(out) >= max_size:
            break
        ctrl = data[i]
        i += 1
        length = ctrl & 0x7F
        if ctrl & 0x80:
            n = length + 1
            out.extend(data[i : i + n])
            i += n
        else:
            if i >= len(data):
                break
            byte = data[i]
            i += 1
            out.extend([byte] * (length + 3))
    return bytes(out)


def count_f0xx_in(out: bytes) -> tuple[int, int, int]:
    """Return (total_u16_with_F_high, max_run_length, start_of_max_run)."""
    HIGH_OK = {0xF0, 0xF1, 0xF5, 0xF6, 0xF7, 0xF8, 0xF9, 0xFA}
    total = 0
    max_run = 0
    cur_run = 0
    best_start = -1
    run_start = 0
    i = 0
    while i < len(out) - 1:
        if out[i + 1] in HIGH_OK:
            total += 1
            if cur_run == 0:
                run_start = i
            cur_run += 1
            i += 2
        else:
            if cur_run > max_run:
                max_run = cur_run
                best_start = run_start
            cur_run = 0
            i += 1
    if cur_run > max_run:
        max_run = cur_run
        best_start = run_start
    return total, max_run, best_start


def try_decompress_variants(data: bytes, expected_size_hint: int = 16 * 1024 * 1024) -> None:
    """Try all decompression variants starting from a few offsets."""
    print(f"Input: {len(data):,} bytes")
    # Try starting at offset 0, 4, 8 (in case header is 0/4/8 bytes)
    for offset in [0, 4, 8]:
        payload = data[offset:]
        print(f"\n=== Starting at offset +{offset} ===")
        for name, fn in [("v1 (top-bit=RLE)", decompress_rle_v1),
                         ("v2 (top-bit=literal)", decompress_rle_v2)]:
            try:
                out = fn(payload, max_size=expected_size_hint)
            except Exception as e:
                print(f"  {name:25s}  ERROR: {e}")
                continue
            total, max_run, best = count_f0xx_in(out)
            # Show a sample from the output
            sample = out[:48]
            hx = " ".join(f"{b:02X}" for b in sample)
            # Printable chars
            txt = "".join(chr(b) if 32 <= b < 127 else "." for b in sample)
            print(f"  {name:25s}  out={len(out):9,}  f_u16_total={total:6d}  max_run={max_run:4d} @0x{best:08X}")
            # If we got a promising max_run, show the region
            if max_run >= 5:
                start = best
                end = min(start + 32, len(out))
                region = out[start:end]
                rhx = " ".join(f"{b:02X}" for b in region)
                print(f"      region@0x{start:X}: {rhx}")


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: r00_decompressor.py <rom_path> [out_path]")
        print("       Path can be relative to ROM (e.g. bmp/scenario_chr.R00)")
        return 2

    arg = sys.argv[1]
    if "/" in arg or "\\" in arg:
        # Treat as ROM file path
        rom = ndspy.rom.NintendoDSRom.fromFile("roms/YNAJA4_00.nds")
        data = rom.getFileByName(arg.replace("\\", "/"))
    else:
        data = Path(arg).read_bytes()

    print(f"Header: {' '.join(f'{b:02X}' for b in data[:16])}")
    print()

    try_decompress_variants(data)

    return 0


if __name__ == "__main__":
    sys.exit(main())
