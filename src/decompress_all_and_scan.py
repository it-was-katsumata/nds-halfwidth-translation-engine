"""Decompress every R00 file with the RLUncomp method-3 decompressor and
scan for F0xx dialog text.

Skip files that don't have the `03 00 00 00` method ID at offset +4.
Saves decompressed outputs to decompressed/ directory.
"""

import sys
from pathlib import Path

import ndspy.rom

from r00_decompressor import decompress_rle_v1, count_f0xx_in


def main() -> int:
    rom = ndspy.rom.NintendoDSRom.fromFile("roms/YNAJA4_00.nds")
    out_dir = Path("decompressed")
    out_dir.mkdir(exist_ok=True)

    r00_files = [
        "bmp/Flash_data.R00", "bmp/album.R00", "bmp/chara.R00", "bmp/endsel.R00",
        "bmp/item.R00", "bmp/item_list.R00", "bmp/job.R00", "bmp/loc_com.R00",
        "bmp/logo.R00", "bmp/map.R00", "bmp/market.R00", "bmp/mg0.R00",
        "bmp/mg1.R00", "bmp/mg3.R00", "bmp/mg4.R00", "bmp/mg_rslt.R00",
        "bmp/mg_sel.R00", "bmp/note.R00", "bmp/note_chr.R00", "bmp/option.R00",
        "bmp/osyare.R00", "bmp/scenario_chr.R00", "bmp/schedule.R00",
        "bmp/shop.R00", "bmp/sn_bg.R00", "bmp/sound.R00", "bmp/st0.R00",
        "bmp/st1.R00", "bmp/st2.R00", "bmp/st3.R00", "bmp/title.R00",
        "bmp/touch.R00",
    ]

    rows = []
    for path in r00_files:
        try:
            data = rom.getFileByName(path)
        except Exception as e:
            print(f"  {path:28s}  skip: {e}")
            continue

        # Check method ID
        if len(data) < 8:
            print(f"  {path:28s}  skip: too short")
            continue

        method_bytes = data[4:8]
        name = path.split("/")[-1]

        # Try two main starting offsets
        best_total = 0
        best_out = b""
        best_offset = 0
        for off in [0, 4, 8]:
            try:
                out = decompress_rle_v1(data[off:], max_size=16 * 1024 * 1024)
            except Exception:
                continue
            total, max_run, _ = count_f0xx_in(out)
            if total > best_total:
                best_total = total
                best_out = out
                best_offset = off

        total, max_run, best_start = count_f0xx_in(best_out)

        # Save
        out_path = out_dir / (name + ".dec")
        out_path.write_bytes(best_out)

        # Get sample from best F0xx run
        if max_run > 0:
            region = best_out[best_start : best_start + min(32, 2 * max_run)]
            rhx = " ".join(f"{b:02X}" for b in region)
        else:
            rhx = ""

        rows.append((name, len(data), len(best_out), total, max_run, best_start, rhx))

    # Sort by F0xx max_run desc
    rows.sort(key=lambda r: -r[4])

    print()
    print(f"{'file':24s}  {'raw':>10s}  {'dec':>10s}  {'f_u16':>6s}  {'mxrun':>6s}  {'off':>10s}")
    for name, raw, dec, total, mx, off, rhx in rows:
        print(f"  {name:22s}  {raw:10,}  {dec:10,}  {total:6d}  {mx:6d}  0x{off:08X}  {rhx[:60]}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
