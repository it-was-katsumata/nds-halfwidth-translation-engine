"""Scan every file in the NDS ROM (and arm9.bin/arm7.bin) for the Konami
F0xx, F1xx, F5xx-FAxx text-encoding signatures.

For each file, count:
  - Total raw u16-LE values whose high byte is 0xF0, 0xF1, 0xF5..0xFA.
  - Longest contiguous run of such values.
  - Number of multi-char clusters (>=3).
"""

import struct
import sys
from pathlib import Path

import ndspy.rom


HIGH_OK = {0xF0, 0xF1, 0xF5, 0xF6, 0xF7, 0xF8, 0xF9, 0xFA}


def scan(data: bytes, name: str) -> None:
    total = 0
    max_run = 0
    clusters = 0
    cur_run = 0
    biggest_run_start = -1
    i = 0
    while i < len(data) - 1:
        if data[i + 1] in HIGH_OK:
            total += 1
            if cur_run == 0:
                run_start = i
            cur_run += 1
            i += 2
        else:
            if cur_run >= 3:
                clusters += 1
                if cur_run > max_run:
                    max_run = cur_run
                    biggest_run_start = run_start
            cur_run = 0
            i += 1
    if cur_run >= 3:
        clusters += 1
        if cur_run > max_run:
            max_run = cur_run
            biggest_run_start = run_start

    if total > 0 or clusters > 0:
        print(f"  {name:30s}  size={len(data):10,}  total_f_u16={total:6d}  "
              f"max_run={max_run:4d}  clusters={clusters:4d}  "
              f"best@0x{biggest_run_start:08X}")


def main() -> int:
    print("=== Scanning for Konami F-prefix text patterns ===")
    print()

    # arm9.bin, arm7.bin
    for p in ["binaries/arm9.bin", "binaries/arm7.bin"]:
        data = Path(p).read_bytes()
        scan(data, p.split("/")[-1])

    # ROM files
    rom = ndspy.rom.NintendoDSRom.fromFile("roms/YNAJA4_00.nds")

    r00_files = [
        "bmp/Flash_data.R00", "bmp/album.R00", "bmp/chara.R00", "bmp/endsel.R00",
        "bmp/item.R00", "bmp/item_list.R00", "bmp/job.R00", "bmp/loc_com.R00",
        "bmp/logo.R00", "bmp/map.R00", "bmp/market.R00", "bmp/mg0.R00",
        "bmp/mg1.R00", "bmp/mg3.R00", "bmp/mg4.R00", "bmp/mg_rslt.R00",
        "bmp/mg_sel.R00", "bmp/note.R00", "bmp/note_chr.R00", "bmp/option.R00",
        "bmp/osyare.R00", "bmp/scenario_chr.R00", "bmp/schedule.R00",
        "bmp/shop.R00", "bmp/sn_bg.R00", "bmp/sound.R00", "bmp/st0.R00",
        "bmp/st1.R00", "bmp/st2.R00", "bmp/st3.R00", "bmp/title.R00",
        "bmp/touch.R00", "mbList/icon.char", "mbList/icon.plt",
        "mbList/signed_dl.srl",
    ]
    for path in r00_files:
        try:
            data = rom.getFileByName(path)
        except Exception:
            continue
        scan(data, path.split("/")[-1])

    # Also scan NANA.sdat (just in case)
    try:
        data = rom.getFileByName("sou/NANA.sdat")
        scan(data, "NANA.sdat")
    except Exception:
        pass

    return 0


if __name__ == "__main__":
    sys.exit(main())
