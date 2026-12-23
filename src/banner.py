"""The title the DS menu shows next to the game's icon.

The banner holds one title per system language, 128 UTF-16 units each from 0x240, and at
offset 2 a CRC-16 of everything from 0x20 on. The Japanese ROM has the same Japanese title
in all six.
"""
from __future__ import annotations

import struct

TITLE = "NANA\nLive Staff Mass Recruiting!\nKonami Digital Entertainment"
TITLES_AT, TITLE_SIZE, LANGUAGES = 0x240, 0x100, 6
CRC_END = 0x840                         # banner version 1


def crc16(data):
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = crc >> 1 ^ (0xA001 if crc & 1 else 0)
    return crc


def translate(banner):
    out = bytearray(banner)
    if out[0] != 1 or struct.unpack_from("<H", out, 2)[0] != crc16(out[0x20:CRC_END]):
        raise RuntimeError("unexpected banner version or checksum")
    title = TITLE.encode("utf-16le").ljust(TITLE_SIZE, b"\0")
    if len(title) != TITLE_SIZE:
        raise RuntimeError("the DS menu title is too long")
    for i in range(LANGUAGES):
        out[TITLES_AT + i * TITLE_SIZE:TITLES_AT + (i + 1) * TITLE_SIZE] = title
    struct.pack_into("<H", out, 2, crc16(out[0x20:CRC_END]))
    return bytes(out)


def is_translated(banner):
    return (banner == translate(banner)
            and banner[TITLES_AT:].startswith(TITLE.encode("utf-16le")))
