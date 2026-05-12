#!/usr/bin/env python3
"""
Scan extracted DS assets for Shift-JIS text.

- Recursively scans ./extracted_files and ./binaries
- Attempts ndspy.lz10.decompress() for files beginning with 0x10 or 0x11
- Emits matches longer than 5 characters to ./translation_data/global_scan.csv
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

import ndspy.lz10


CSV_HEADERS = ["File_Path", "Offset", "Japanese_Text", "Is_Compressed"]
MIN_TEXT_LENGTH = 6  # "longer than 5 characters"
TARGET_DIRS = ("extracted_files", "binaries")


JAPANESE_RE = re.compile(
    r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uff66-\uff9f\u3000-\u303f]"
)


def _iter_files(root: Path):
    for path in root.rglob("*"):
        if path.is_file():
            yield path


def _is_valid_sjis_single(b: int) -> bool:
    return (0x20 <= b <= 0x7E) or (0xA1 <= b <= 0xDF)


def _is_valid_sjis_lead(b: int) -> bool:
    return (0x81 <= b <= 0x9F) or (0xE0 <= b <= 0xFC)


def _is_valid_sjis_trail(b: int) -> bool:
    return (0x40 <= b <= 0xFC) and b != 0x7F


def _extract_shift_jis_sequences(data: bytes):
    """
    Yield (offset, text) for candidate Shift-JIS runs in bytes.
    """
    i = 0
    n = len(data)
    while i < n:
        start = i
        j = i

        while j < n:
            b0 = data[j]
            if _is_valid_sjis_single(b0):
                j += 1
                continue
            if j + 1 < n and _is_valid_sjis_lead(b0) and _is_valid_sjis_trail(data[j + 1]):
                j += 2
                continue
            break

        if j > start:
            chunk = data[start:j]
            try:
                text = chunk.decode("shift_jis")
            except UnicodeDecodeError:
                text = ""

            if len(text) >= MIN_TEXT_LENGTH and JAPANESE_RE.search(text):
                stripped = text.strip("\x00\r\n\t ")
                if len(stripped) >= MIN_TEXT_LENGTH:
                    yield start, stripped

            i = j
        else:
            i += 1


def _scan_one_file(path: Path, base: Path):
    raw = path.read_bytes()
    is_compressed = False
    scan_data = raw

    if raw and raw[0] in (0x10, 0x11):
        try:
            # Requirement: attempt ndspy LZ decompression for DS headers.
            scan_data = ndspy.lz10.decompress(raw)
            is_compressed = True
        except Exception:
            scan_data = raw
            is_compressed = False

    rel = path.relative_to(base).as_posix()
    for offset, text in _extract_shift_jis_sequences(scan_data):
        yield [rel, offset, text, str(is_compressed)]


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    out_dir = root / "translation_data"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_csv = out_dir / "global_scan.csv"

    rows = []
    for dir_name in TARGET_DIRS:
        target = root / dir_name
        if not target.exists():
            continue
        for file_path in _iter_files(target):
            rows.extend(_scan_one_file(file_path, root))

    with out_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(CSV_HEADERS)
        writer.writerows(rows)

    print(f"Wrote {len(rows)} match(es) to {out_csv}")


if __name__ == "__main__":
    main()
