"""LZSS compressor matching `lzss.lzss_decode_stream` / ARM9 0x0201DD44.

Format:
  - Optional 3-byte big-endian decompressed size prefix (written by `compress_with_header`).
  - Control byte (signed): >= 0 → literal run of (ctrl+1) bytes from source stream
  - Control byte < 0 → backref: length = ((ctrl & 0x7C) >> 2) + 3  (3..34),
    distance low byte + high 2 bits: d in 0..1023, ref = output_end - 1 - d

Greedy encoder: prefer longest match in last 1024 bytes, min length 3; on a
tie the farthest (oldest) source wins.  Batches consecutive literals into
single commands (up to 128 per command).
"""
from __future__ import annotations

WINDOW = 1024
MIN_MATCH = 3
MAX_MATCH = 34


def _find_best_match(raw: bytes, pos: int, max_len: int = MAX_MATCH) -> tuple[int, int] | None:
    """Return (distance, length) or None. Supports overlapping matches.

    Picks the longest match and, among equally long ones, the oldest start.
    The window scan runs in C via `bytes.find`: a match of length L at
    `start` is exactly an occurrence of raw[pos:pos+L] beginning in
    [pos-1024, pos-1] (an occurrence running past `pos` IS an overlapping
    match, since those bytes are the ones the decoder will have written).
    Each search asks for one byte more than the best so far, starting just
    past the current best, so the first hit is always the oldest start of a
    strictly longer match.
    """
    lim = min(max_len, len(raw) - pos)
    if lim < MIN_MATCH:
        return None
    target = raw[pos:pos + lim]
    win_start = max(0, pos - WINDOW)
    start = raw.find(target[:MIN_MATCH], win_start, pos + MIN_MATCH - 1)
    if start < 0:
        return None
    t_int = int.from_bytes(target, "big")
    best_len = best_start = 0
    while True:
        # Common-prefix length via XOR: the highest differing bit sits in the
        # first mismatching byte.
        x = int.from_bytes(raw[start:start + lim], "big") ^ t_int
        n = lim - ((x.bit_length() + 7) >> 3)
        if n > best_len:
            best_len, best_start = n, start
            if n == lim:
                break
        start = raw.find(target[:best_len + 1], start + 1, pos + best_len)
        if start < 0:
            break
    return (pos - best_start, best_len)


def compress_payload(raw: bytes) -> bytes:
    """Return LZSS bitstream only (no 3-byte size header)."""
    raw = bytes(raw)
    out = bytearray()
    pos = 0
    lit_start = 0
    n_raw = len(raw)

    def flush_lits(end):
        i = lit_start
        while i < end:
            n = min(128, end - i)
            out.append(n - 1)  # ctrl = 0..127 → 1..128 literals
            out.extend(raw[i:i + n])
            i += n

    while pos < n_raw:
        m = _find_best_match(raw, pos)
        if m is not None:
            flush_lits(pos)
            dist, ln = m
            d = dist - 1
            out.append(0x80 | ((ln - 3) << 2) | ((d >> 8) & 3))
            out.append(d & 0xFF)
            pos += ln
            lit_start = pos
        else:
            pos += 1

    flush_lits(n_raw)
    return bytes(out)


def compress_with_header(raw: bytes) -> bytes:
    """3-byte BE24 size + LZSS payload."""
    sz = len(raw)
    hdr = bytes([(sz >> 16) & 0xFF, (sz >> 8) & 0xFF, sz & 0xFF])
    return hdr + compress_payload(raw)


def roundtrip_test(raw: bytes) -> bool:
    from lzss import lzss_decode_stream

    packed = compress_with_header(raw)
    dec, _ = lzss_decode_stream(packed, 0, header_skip=3)
    return dec == raw


if __name__ == "__main__":
    import sys
    from pathlib import Path

    # Self-test with various patterns
    samples = [
        b"\x00" * 100,
        bytes(range(256)),
        b"abc" * 200,
        b"\xff" * 50 + b"\x00" * 50,
        bytes([i % 7 for i in range(500)]),
    ]
    all_ok = True
    for s in samples:
        packed = compress_with_header(s)
        ok = roundtrip_test(s)
        ratio = len(packed) / len(s) * 100
        print(f"roundtrip len={len(s):>4}: {'OK' if ok else 'FAIL'}  "
              f"compressed={len(packed):>4} ({ratio:.0f}%)")
        if not ok:
            all_ok = False

    # Compare against original R00 chunk if ROM available
    if len(sys.argv) >= 2:
        p = Path(sys.argv[1])
        raw = p.read_bytes()
        out = p.with_suffix(p.suffix + ".lzss")
        out.write_bytes(compress_with_header(raw))
        print(f"wrote {out} ({len(out.read_bytes())} bytes from {len(raw)} raw)")
    elif all_ok:
        # Quick benchmark against st1.R00 chunk1
        try:
            sys.path.insert(0, str(Path(__file__).parent))
            from lzss import decode_lzss_blob
            import ndspy.rom
            import struct
            rom = ndspy.rom.NintendoDSRom.fromFile("roms/YNAJA4_00.nds")
            arm9 = rom.arm9
            st1 = rom.getFileByName("bmp/st1.R00")
            tbl_off = 0x020E8CA0 - 0x02000000
            c1_o, c1_s = struct.unpack_from("<II", arm9, tbl_off + 1 * 8)
            orig_compressed = bytes(st1[c1_o : c1_o + c1_s])
            dec, _ = decode_lzss_blob(orig_compressed)
            new_compressed = compress_with_header(dec)
            print(f"\nst1.R00 chunk1 benchmark:")
            print(f"  original compressed: {len(orig_compressed)} bytes")
            print(f"  new compressed:      {len(new_compressed)} bytes")
            print(f"  ratio: {len(new_compressed)/len(orig_compressed)*100:.0f}%")
        except Exception as e:
            print(f"  benchmark skipped: {e}")
