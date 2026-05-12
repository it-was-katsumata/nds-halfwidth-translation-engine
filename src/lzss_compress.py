"""LZSS compressor matching `lzss.lzss_decode_stream` / ARM9 0x0201DD44.

Format:
  - Optional 3-byte big-endian decompressed size prefix (written by `compress_with_header`).
  - Control byte (signed): >= 0 → literal run of (ctrl+1) bytes from source stream
  - Control byte < 0 → backref: length = ((ctrl & 0x7C) >> 2) + 3  (3..34),
    distance low byte + high 2 bits: d in 0..1023, ref = output_end - 1 - d

Greedy encoder: prefer longest match in last 1024 bytes, min length 3.
"""
from __future__ import annotations


def _find_best_match(window: bytes, lookahead: bytes, max_len: int = 34) -> tuple[int, int] | None:
    """Return (distance, length) with length in [3, max_len], distance in [0, 1023], or None."""
    if len(lookahead) < 3:
        return None
    best_len = 0
    best_dist = 0
    win_len = len(window)
    lim = min(max_len, len(lookahead))
    # search backwards for longest match
    for dist in range(1, min(1024, win_len) + 1):
        start = win_len - dist
        n = 0
        while n < lim and start + n < win_len and lookahead[n] == window[start + n]:
            n += 1
        if n > best_len:
            best_len = n
            best_dist = dist
    if best_len < 3:
        return None
    return (best_dist, best_len)


def compress_payload(raw: bytes) -> bytes:
    """Return LZSS bitstream only (no 3-byte size header)."""
    out = bytearray()
    pos = 0
    while pos < len(raw):
        window = raw[:pos]
        lookahead = raw[pos:]
        m = _find_best_match(window, lookahead)
        if m is not None:
            dist, ln = m
            # Decoder: rp = len(out) - 1 - d with d = (dh<<8)|dl. Our dist is 1..min(1024,win)
            # from end of window (match starts at win_len - dist). So d = dist - 1.
            d = dist - 1
            dh = (d >> 8) & 3
            dl = d & 0xFF
            # Bit 7 set → signed negative → decoder backref path (matches ARM ldrsb + blt)
            ctrl = 0x80 | (((ln - 3) << 2) | dh)
            out.append(ctrl & 0xFF)
            out.append(dl)
            pos += ln
        else:
            # one literal: ctrl=0 → copy 1 byte
            lit = raw[pos]
            out.append(0)
            out.append(lit)
            pos += 1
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

    # tiny self-test
    samples = [b"\x00" * 100, bytes(range(256)), b"abc" * 200]
    for s in samples:
        ok = roundtrip_test(s)
        print(f"roundtrip len={len(s)}: {'OK' if ok else 'FAIL'}")
    if len(sys.argv) >= 2:
        p = Path(sys.argv[1])
        raw = p.read_bytes()
        out = p.with_suffix(p.suffix + ".lzss")
        out.write_bytes(compress_with_header(raw))
        print(f"wrote {out} ({len(out.read_bytes())} bytes from {len(raw)} raw)")
