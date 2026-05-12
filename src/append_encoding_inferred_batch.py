"""Append new data rows to encoding_inferred.tsv from a small TSV batch file.

Batch format (no header required; lines starting with # ignored):
  code<TAB>char<TAB>confidence<TAB>evidence

`code` must match 0xNN or 0xNN.0xMM (same as encoding_inferred).

Refuses to overwrite an existing code key already present in encoding_inferred.tsv.

Usage:
  python src/append_encoding_inferred_batch.py translation_data/my_batch.tsv
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INF = ROOT / "translation_data" / "encoding_inferred.tsv"

RE_ROW = re.compile(
    r"^(0x[0-9a-fA-F]{2})(?:\.(?:0x)?([0-9a-fA-F]{2}))?\t",
)


def key_for_line(line: str) -> str | None:
    m = RE_ROW.match(line)
    if not m:
        return None
    b1 = int(m.group(1), 16)
    b2 = int(m.group(2), 16) if m.group(2) else None
    if b2 is None:
        return f"{b1:02x}"
    return f"{b1:02x}.{b2:02x}"


def existing_keys(text: str) -> set[str]:
    keys: set[str] = set()
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        k = key_for_line(line)
        if k:
            keys.add(k)
    return keys


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: append_encoding_inferred_batch.py <batch.tsv>")
        return 1
    batch_path = Path(sys.argv[1])
    if not batch_path.is_file():
        print(f"Not found: {batch_path}")
        return 1
    base = INF.read_text(encoding="utf-8")
    have = existing_keys(base)
    to_add: list[str] = []
    for line in batch_path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        k = key_for_line(line)
        if not k:
            print(f"skip (bad code): {line[:60]}")
            continue
        if k in have:
            print(f"skip (exists): {k}")
            continue
        to_add.append(line.rstrip())
        have.add(k)
    if not to_add:
        print("Nothing to append.")
        return 0
    new_text = base.rstrip() + "\n" + "\n".join([f"# batch: {batch_path.name}"] + to_add) + "\n"
    INF.write_text(new_text, encoding="utf-8")
    print(f"Appended {len(to_add)} row(s) to {INF}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
