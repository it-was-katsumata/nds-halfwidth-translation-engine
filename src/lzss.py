"""LZSS decoder matching ARM9 @ 0x0201DD44 (NTR-YNAJ-JPN)."""
from __future__ import annotations


def read_be24(b: bytes, i: int = 0) -> int:
    return (b[i] << 16) | (b[i + 1] << 8) | b[i + 2]


def lzss_decode_stream(src: bytes, max_output: int, header_skip: int = 3) -> tuple[bytes, int]:
    """Decode LZSS payload after optional 3-byte BE24 decompressed size header.

    Returns (decoded_bytes, source_bytes_consumed_including_header).
    """
    si = header_skip
    if header_skip >= 3:
        target = read_be24(src, 0)
        if max_output <= 0:
            max_output = target
    output = bytearray()
    while si < len(src) and len(output) < max_output:
        ctrl = src[si]
        cs = ctrl if ctrl < 128 else ctrl - 256
        si += 1
        if cs >= 0:
            for _ in range(cs + 1):
                if si < len(src) and len(output) < max_output:
                    output.append(src[si])
                    si += 1
        else:
            rl = ((ctrl & 0x7C) >> 2) + 3
            dh = ctrl & 3
            if si >= len(src):
                break
            dl = src[si]
            si += 1
            d = (dh << 8) + dl
            rp = len(output) - 1 - d
            for j in range(rl):
                if 0 <= rp + j < len(output) and len(output) < max_output:
                    output.append(output[rp + j])
                elif len(output) < max_output:
                    output.append(0)
    return bytes(output), si


def decode_lzss_blob(blob: bytes) -> tuple[bytes, dict]:
    """Decode a full chara chunk (3-byte BE24 + LZSS). Returns payload + info dict."""
    if len(blob) < 4:
        return b"", {"error": "too_short"}
    dec_size = read_be24(blob, 0)
    dec, consumed = lzss_decode_stream(blob, dec_size, header_skip=3)
    return dec, {
        "declared_size": dec_size,
        "decoded_len": len(dec),
        "consumed": consumed,
        "match": len(dec) == dec_size,
    }
