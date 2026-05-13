#!/usr/bin/env python3
"""
Load an NDS from ./roms and extract executable binaries:
  - arm9.bin, arm7.bin  -> ./binaries/
  - ARM9/ARM7 overlays  -> ./binaries/overlays/ (overlay_XXXX.bin pattern for ARM9;
    ARM7 overlays use overlay_arm7_XXXX.bin if present, to avoid ID clashes).
"""

from __future__ import annotations

import sys
from pathlib import Path

import ndspy.rom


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
    bin_root = root / "binaries"
    ov_dir = bin_root / "overlays"

    if not rom_dir.is_dir():
        print(f"Error: ROM directory does not exist: {rom_dir}", file=sys.stderr)
        sys.exit(1)

    nds_path = _find_nds(rom_dir)
    bin_root.mkdir(parents=True, exist_ok=True)
    ov_dir.mkdir(parents=True, exist_ok=True)

    rom = ndspy.rom.NintendoDSRom.fromFile(nds_path)

    (bin_root / "arm9.bin").write_bytes(rom.arm9)
    (bin_root / "arm7.bin").write_bytes(rom.arm7)

    arm9_ovs = rom.loadArm9Overlays()
    for ov_id in sorted(arm9_ovs):
        ov = arm9_ovs[ov_id]
        name = f"overlay_{ov_id:04d}.bin"
        (ov_dir / name).write_bytes(bytes(ov.data))

    arm7_ovs = rom.loadArm7Overlays()
    for ov_id in sorted(arm7_ovs):
        ov = arm7_ovs[ov_id]
        name = f"overlay_arm7_{ov_id:04d}.bin"
        (ov_dir / name).write_bytes(bytes(ov.data))

    n9, n7 = len(arm9_ovs), len(arm7_ovs)
    print(f"Extracted {nds_path.name}")
    print(f"  {bin_root / 'arm9.bin'} ({len(rom.arm9)} bytes)")
    print(f"  {bin_root / 'arm7.bin'} ({len(rom.arm7)} bytes)")
    print(f"  {n9} ARM9 overlay(s) -> {ov_dir}")
    if n7:
        print(f"  {n7} ARM7 overlay(s) -> {ov_dir} (overlay_arm7_XXXX.bin)")


if __name__ == "__main__":
    main()
