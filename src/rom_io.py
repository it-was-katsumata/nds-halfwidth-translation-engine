"""Write a ROM without ever leaving a half-written file behind."""
from __future__ import annotations

import os
from pathlib import Path


def is_writable(path: str | Path) -> bool:
    """False when `path` exists and another process keeps it from being written."""
    path = Path(path)
    if not path.exists():
        return True
    try:
        with open(path, "r+b"):
            return True
    except OSError:
        return False


def write_rom_atomic(path: str | Path, data: bytes) -> None:
    """Write `data` next to `path`, then swap it in. On error the old file stays."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise
