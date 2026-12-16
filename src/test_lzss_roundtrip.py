"""Roundtrip test for src/lzss_compress.py against the game's LZSS decoder.

Compresses and decodes (with lzss.lzss_decode_stream, the ARM9 0x0201DD44
port) every LZSS chunk referenced by the R00 chunk tables the graphics
patcher uses, read from the original ROM, plus synthetic edge cases.  The
synthetic cases also pin the encoder's output to a brute-force reference
(longest match, oldest start on ties) so compressed bytes stay stable.

    python src/test_lzss_roundtrip.py [--rom roms/YNAJA4_00.nds]

Exits non-zero on any failure.  Run from the repo root.
"""
from __future__ import annotations

import argparse
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lzss import decode_lzss_blob, lzss_decode_stream
from lzss_compress import compress_payload, compress_with_header
# (imported up front: it re-wraps sys.stdout on import)
from translate_r00_graphics import R00_CHUNK_TABLES, read_chunk_entry


def _reference_payload(raw: bytes) -> bytes:
    """Brute-force greedy encoder (the original implementation)."""
    out = bytearray()
    lits = bytearray()

    def flush():
        for i in range(0, len(lits), 128):
            run = lits[i:i + 128]
            out.append(len(run) - 1)
            out.extend(run)
        lits.clear()

    pos = 0
    while pos < len(raw):
        lim = min(34, len(raw) - pos)
        best_len = best_dist = 0
        if lim >= 3:
            for start in range(max(0, pos - 1024), pos):
                dist = pos - start
                n = 0
                while n < lim and raw[start + (n % dist)] == raw[pos + n]:
                    n += 1
                if n > best_len:
                    best_len, best_dist = n, dist
                    if n == lim:
                        break
        if best_len >= 3:
            flush()
            d = best_dist - 1
            out.append(0x80 | ((best_len - 3) << 2) | ((d >> 8) & 3))
            out.append(d & 0xFF)
            pos += best_len
        else:
            lits.append(raw[pos])
            pos += 1
    flush()
    return bytes(out)


def _roundtrip_ok(raw: bytes) -> bool:
    packed = compress_with_header(raw)
    dec, consumed = lzss_decode_stream(packed, 0, header_skip=3)
    return dec == raw and consumed == len(packed)


def synthetic_cases() -> list[bytes]:
    rng = random.Random(1234)
    cases = [
        b"", b"\x00", b"ab", b"abc", b"\x00" * 3, b"\x00" * 100,
        bytes(range(256)), b"abc" * 200, b"\xff" * 50 + b"\x00" * 50,
        bytes(i % 7 for i in range(500)),
        bytes(rng.randrange(256) for _ in range(300)),      # >128 literal run
        bytes(rng.randrange(4) for _ in range(3000)),        # dense matches
    ]
    # A repeat exactly at the window edge (distance 1024) and just past it.
    blk = bytes(rng.randrange(256) for _ in range(40))
    for gap in (1024 - 40, 1025 - 40):
        cases.append(blk + bytes(rng.randrange(256) for _ in range(gap)) + blk)
    return cases


def rom_lzss_chunks(rom_path: str):
    """Yield (file, index, raw) for every LZSS chunk in the patcher's tables."""
    import ndspy.rom

    rom = ndspy.rom.NintendoDSRom.fromFile(rom_path)
    for fname, (table_addr, n) in R00_CHUNK_TABLES.items():
        data = bytes(rom.getFileByName(fname))
        for i in range(n):
            o, s = read_chunk_entry(rom.arm9, table_addr, i)
            dec, info = decode_lzss_blob(data[o:o + s])
            if info.get("match") and info["consumed"] == s:
                yield fname, i, dec
            # else: a raw ANCG/ANCL/section chunk (option.R00, album.R00)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", default="roms/YNAJA4_00.nds")
    args = ap.parse_args()
    failures = 0

    for raw in synthetic_cases():
        if not _roundtrip_ok(raw):
            print(f"FAIL synthetic roundtrip len={len(raw)}")
            failures += 1
        elif compress_payload(raw) != _reference_payload(raw):
            print(f"FAIL synthetic output differs from reference len={len(raw)}")
            failures += 1
    print(f"synthetic: {len(synthetic_cases())} cases checked")

    t0 = time.perf_counter()
    n_chunks = n_bytes = 0
    for fname, i, raw in rom_lzss_chunks(args.rom):
        n_chunks += 1
        n_bytes += len(raw)
        if not _roundtrip_ok(raw):
            print(f"FAIL {fname}[{i}] roundtrip ({len(raw)} B)")
            failures += 1
    print(f"ROM: {n_chunks} LZSS chunks, {n_bytes:,} raw bytes roundtripped "
          f"in {time.perf_counter() - t0:.1f}s")
    if n_chunks == 0:
        print("FAIL: no LZSS chunks found")
        failures += 1

    print("PASS" if not failures else f"{failures} FAILURE(S)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
