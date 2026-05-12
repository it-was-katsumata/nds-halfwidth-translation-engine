"""Properly parse R00 files as a sequence of Konami-compressed sub-blocks.

Each block header (DS BIOS uncomp header format):
    u8  method_tag   (0x30 = RLUncomp, 0x10 = LZ77, 0x20 = Huffman, 0x00 = raw?)
    u24 decompressed_size_le

Actually, the Konami header we saw is: `00 XX YY ZZ 03 00 00 00 <data>` which is
8 bytes. That doesn't match the 4-byte DS BIOS header. Let me re-examine.

Looking at `scenario_chr.R00`:
    00 2E 28 04  03 00 00 00  <data...>
    \__ u24 + 0 __/  \__ method word __/

Interpretation: `[u8 flags=0][u24 dec_size_LE][u32 method_id]` = 8-byte header,
followed by method-specific compressed payload.

For method 3 (RLUncomp), data follows until consumed.  We need to decompress
up to `dec_size` bytes and see what's left in the file.
"""

from __future__ import annotations

import sys
from pathlib import Path

import ndspy.rom

from r00_decompressor import decompress_rle_v1, count_f0xx_in


def parse_header(data: bytes, off: int) -> tuple[int, int, int] | None:
    """Parse an 8-byte Konami block header at offset `off`.

    Returns (flags, dec_size, method) or None if bad.
    """
    if off + 8 > len(data):
        return None
    flags = data[off]
    dec_size = data[off + 1] | (data[off + 2] << 8) | (data[off + 3] << 16)
    method = int.from_bytes(data[off + 4 : off + 8], "little")
    return flags, dec_size, method


def decompress_block_v1(src: bytes, off: int, dec_size: int) -> tuple[bytes, int]:
    """Decompress a method-3 RLUncomp block starting at `off`, producing
    exactly `dec_size` bytes.

    Returns (decompressed, bytes_consumed_from_src_starting_at_off).
    """
    out = bytearray()
    i = off
    start = off
    while i < len(src) and len(out) < dec_size:
        ctrl = src[i]
        i += 1
        length = ctrl & 0x7F
        if ctrl & 0x80:
            if i >= len(src):
                break
            byte = src[i]
            i += 1
            n = length + 3
            # truncate to dec_size
            n = min(n, dec_size - len(out))
            out.extend([byte] * n)
        else:
            n = length + 1
            n = min(n, dec_size - len(out))
            out.extend(src[i : i + n])
            i += n
    return bytes(out), i - start


def parse_r00(data: bytes, verbose: bool = True) -> list[tuple[int, int, int, int, bytes]]:
    """Parse an R00 file into a list of blocks.

    Returns list of (block_offset, method, dec_size, consumed, decompressed).
    """
    blocks: list[tuple[int, int, int, int, bytes]] = []
    pos = 0
    block_idx = 0
    while pos < len(data):
        # Skip 4-byte-aligned padding
        while pos < len(data) and data[pos : pos + 8] == b"\x00" * 8:
            pos += 4

        if pos >= len(data):
            break

        hdr = parse_header(data, pos)
        if hdr is None:
            break
        flags, dec_size, method = hdr

        if verbose:
            print(f"  block@0x{pos:08X}  flags=0x{flags:02X}  dec_size={dec_size:>10}  method={method}")

        if method == 3:
            dec, consumed = decompress_block_v1(data, pos + 8, dec_size)
            blocks.append((pos, method, dec_size, 8 + consumed, dec))
            pos += 8 + consumed
            # Align to 4
            pos = (pos + 3) & ~3
        elif method == 0 and dec_size == 0:
            # Padding?
            pos += 8
        else:
            if verbose:
                print(f"    unknown method={method}, stopping at 0x{pos:08X}")
            break

        block_idx += 1
        if block_idx > 200:
            if verbose:
                print(f"    too many blocks, stopping")
            break

    return blocks


def main() -> int:
    rom = ndspy.rom.NintendoDSRom.fromFile("roms/YNAJA4_00.nds")

    targets = sys.argv[1:] if len(sys.argv) > 1 else ["bmp/scenario_chr.R00"]

    out_dir = Path("decompressed_blocks")
    out_dir.mkdir(exist_ok=True)

    for path in targets:
        data = rom.getFileByName(path)
        print(f"\n===== {path}  ({len(data):,} bytes) =====")
        blocks = parse_r00(data, verbose=True)
        print(f"  -> {len(blocks)} blocks parsed")
        name = path.split("/")[-1]
        for i, (off, method, dec_size, consumed, dec) in enumerate(blocks):
            total, max_run, region_off = count_f0xx_in(dec)
            sample = dec[region_off : region_off + 32] if max_run else b""
            shx = " ".join(f"{b:02X}" for b in sample)
            print(f"    block{i:02d}  out={len(dec):>10,}  f_u16={total:>6}  max_run={max_run:>4}  @0x{region_off:08X}  {shx[:48]}")
            # Save
            out_path = out_dir / f"{name}.block{i:02d}.bin"
            out_path.write_bytes(dec)

    return 0


if __name__ == "__main__":
    sys.exit(main())
