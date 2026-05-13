#!/usr/bin/env python3
"""
Load an NDS ROM from ./roms, extract the NitroFS tree to ./extracted_files,
and unpack NARC archives into subfolders named after each archive (basename
without extension, so the .narc file remains alongside the folder on Windows).
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

import ndspy.narc
import ndspy.rom


def _safe_rel_path(rom_path: str) -> Path:
    """Turn ROM-style 'a/b/c' into a pathlib Path (no leading slash)."""
    return Path(*[part for part in rom_path.replace("\\", "/").split("/") if part])


def _narc_unpack_destination(file_path: Path) -> Path:
    """
    Directory to unpack a NARC: same parent, folder named after the archive.
    Uses stem so 'foo.narc' -> 'foo/' next to 'foo.narc'.
    Extensionless names use '<name>_narc' to avoid clashing with the file.
    """
    if file_path.suffix:
        return file_path.parent / file_path.stem
    return file_path.parent / f"{file_path.name}_narc"


def _looks_like_narc(data: bytes) -> bool:
    return len(data) >= 4 and data[:4] == b"NARC"


def _unpack_narc_tree(data: bytes, dest_dir: Path) -> None:
    """Unpack one NARC into dest_dir; recurse into nested NARC payloads."""
    try:
        narc = ndspy.narc.NARC(data)
    except (struct.error, ValueError):
        return

    for i in range(len(narc.files)):
        inner = narc.files[i]
        rel = narc.filenames.filenameOf(i)
        if rel is None:
            rel = f"file_{i:04d}.bin"
        out = dest_dir / _safe_rel_path(rel)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(inner)
        if _looks_like_narc(inner):
            sub = _narc_unpack_destination(out)
            sub.mkdir(parents=True, exist_ok=True)
            _unpack_narc_tree(inner, sub)


def _find_nds(rom_dir: Path) -> Path:
    matches = sorted(rom_dir.glob("*.nds"))
    if not matches:
        raise FileNotFoundError(f"No .nds file found in {rom_dir.resolve()}")
    if len(matches) > 1:
        print(f"Warning: multiple .nds files; using {matches[0].name}", file=sys.stderr)
    return matches[0]


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    rom_dir = root / "roms"
    out_root = root / "extracted_files"

    if not rom_dir.is_dir():
        print(f"Error: ROM directory does not exist: {rom_dir}", file=sys.stderr)
        sys.exit(1)

    nds_path = _find_nds(rom_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    rom = ndspy.rom.NintendoDSRom.fromFile(nds_path)
    print(f"Loaded {nds_path.name} ({len(rom.files)} files)")

    for i in range(len(rom.files)):
        data = rom.files[i]
        rel_str = rom.filenames.filenameOf(i)
        if rel_str is None:
            rel_str = f"unnamed/file_{i:04d}.bin"
        rel = _safe_rel_path(rel_str)
        out_path = out_root / rel
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(data)
        if _looks_like_narc(data):
            unpack_dir = _narc_unpack_destination(out_path)
            unpack_dir.mkdir(parents=True, exist_ok=True)
            _unpack_narc_tree(data, unpack_dir)

    print(f"Done. Extracted to {out_root}")


if __name__ == "__main__":
    main()
