"""Autonomous R00 file translation pipeline.

Usage: python tools/translate_r00_file.py <filename> [--dump-only]

Steps:
1. Find ARM9 chunk table
2. Inventory chunks, find 96-tile ANCG labels
3. Dump labels as images (8 per page)
4. Output: translation_data/<name>_labels.tsv (with japanese column filled,
   english column empty for manual translation or agent fill)
"""
from __future__ import annotations

import struct
import sys
import io
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src" / "investigation"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import ndspy.rom
from lzss import decode_lzss_blob
from PIL import Image, ImageDraw


def find_chunk_table(arm9: bytes, file_data: bytes, base: int = 0x02000000):
    """Search ARM9 for a chunk table matching this file's layout."""
    fsize = len(file_data)
    # Get first chunk's compressed size
    from lzss import decode_lzss_blob
    dec_size = (file_data[0] << 16) | (file_data[1] << 8) | file_data[2]
    if not (0 < dec_size < 2_000_000):
        return None, 0

    try:
        dec, info = decode_lzss_blob(bytes(file_data[:min(dec_size * 3, len(file_data))]))
        if not info.get("match"):
            return None, 0
        c0_size = info["consumed"]
    except Exception:
        return None, 0

    # Search for (offset=0, size=c0_size) pattern
    target = struct.pack("<II", 0, c0_size)
    pos = 0
    while True:
        idx = arm9.find(target, pos)
        if idx < 0:
            break
        # Count entries that fit the file
        count = 0
        last_end = 0
        for i in range(2000):
            o = struct.unpack_from("<I", arm9, idx + i * 8)[0]
            s = struct.unpack_from("<I", arm9, idx + i * 8 + 4)[0]
            if s == 0 or o + s > fsize + 10:
                break
            if i > 0 and o == 0:
                break
            last_end = o + s
            count += 1
            if abs(last_end - fsize) <= 4:
                return idx + base, count
        pos = idx + 4
    return None, 0


def inventory_chunks(arm9: bytes, file_data: bytes, table_addr: int,
                     n_entries: int, base: int = 0x02000000):
    """Decompress and classify all chunks."""
    tbl_off = table_addr - base
    chunks = []
    for i in range(n_entries):
        o, s = struct.unpack_from("<II", arm9, tbl_off + i * 8)
        if o + s > len(file_data) or s < 4:
            chunks.append((i, o, s, None, 0))
            continue
        try:
            dec, info = decode_lzss_blob(bytes(file_data[o : o + s]))
            if info.get("match"):
                magic = dec[:4]
                n_tiles = (len(dec) - 8) // 32 if magic == b"ANCG" else 0
                chunks.append((i, o, s, dec, n_tiles))
            else:
                chunks.append((i, o, s, None, 0))
        except Exception:
            chunks.append((i, o, s, None, 0))
    return chunks


def dump_labels(chunks, out_dir: Path, tile_count: int = 96):
    """Dump label chunks as batched images, 8 per page."""
    labels = [(i, dec) for i, o, s, dec, nt in chunks
              if dec and dec[:4] == b"ANCG" and nt == tile_count]

    # Deduplicate
    seen = set()
    unique = []
    for idx, dec in labels:
        td = dec[8:]
        if td not in seen:
            seen.add(td)
            unique.append((idx, dec))

    out_dir.mkdir(parents=True, exist_ok=True)
    scale = 2
    per_page = 8

    for page in range(0, len(unique), per_page):
        batch = unique[page : page + per_page]
        w_label = 192 * scale
        h_label = 32 * scale
        img = Image.new("L", (w_label + 40, h_label * len(batch)), 30)

        for li, (chunk_idx, dec) in enumerate(batch):
            td = dec[8:]
            for sprite in range(3):
                for t in range(32):
                    ti = sprite * 32 + t
                    txo = sprite * 64 + (t % 8) * 8
                    tyo = (t // 8) * 8
                    tile = td[ti * 32 : (ti + 1) * 32]
                    for y in range(8):
                        for x in range(0, 8, 2):
                            bi = y * 4 + x // 2
                            if bi < len(tile):
                                lo = (tile[bi] & 0xF) * 17
                                hi = ((tile[bi] >> 4) & 0xF) * 17
                                for dx in range(scale):
                                    for dy in range(scale):
                                        img.putpixel((txo*scale+x*scale+dx,
                                                      li*h_label+tyo*scale+y*scale+dy), lo)
                                        img.putpixel((txo*scale+(x+1)*scale+dx,
                                                      li*h_label+tyo*scale+y*scale+dy), hi)

            draw = ImageDraw.Draw(img)
            label_num = page + li
            draw.text((w_label + 2, li * h_label + 10), str(label_num), fill=200)

        img.save(out_dir / f"page_{page // per_page:03d}.png")

    return unique


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("filename", help="e.g., shop.R00")
    parser.add_argument("--dump-only", action="store_true")
    parser.add_argument("--tile-count", type=int, default=96)
    args = parser.parse_args()

    name = args.filename
    filepath = f"bmp/{name}"

    rom = ndspy.rom.NintendoDSRom.fromFile("roms/YNAJA4_00.nds")
    arm9 = rom.arm9
    file_data = rom.getFileByName(filepath)

    print(f"=== {filepath}: {len(file_data):,} bytes ===")

    # Find chunk table
    table_addr, n_entries = find_chunk_table(arm9, file_data)
    if table_addr is None:
        print("ERROR: could not find ARM9 chunk table")
        return 1
    print(f"ARM9 chunk table: 0x{table_addr:08X} ({n_entries} entries)")

    # Inventory
    chunks = inventory_chunks(arm9, file_data, table_addr, n_entries)
    tile_counts = Counter(nt for _, _, _, dec, nt in chunks if dec and dec[:4] == b"ANCG")
    print(f"ANCG tile counts: {dict(sorted(tile_counts.items()))}")

    target_count = args.tile_count
    n_labels = tile_counts.get(target_count, 0)
    print(f"Target {target_count}-tile labels: {n_labels}")

    if n_labels == 0:
        print("No labels to dump")
        return 0

    # Dump
    stem = name.replace(".R00", "").replace(".r00", "")
    out_dir = Path(f"translation_data/r00_tile_dumps/{stem}_batch")
    unique = dump_labels(chunks, out_dir, target_count)
    n_pages = (len(unique) + 7) // 8
    print(f"Dumped {len(unique)} unique labels ({n_pages} pages) to {out_dir}/")

    if args.dump_only:
        return 0

    # Write empty TSV template
    tsv_path = Path(f"translation_data/{stem}_labels.tsv")
    with open(tsv_path, "w", encoding="utf-8") as f:
        f.write("index\tjapanese\tenglish\n")
        for li, (chunk_idx, dec) in enumerate(unique):
            f.write(f"{li}\t\t\n")
    print(f"Wrote TSV template: {tsv_path} ({len(unique)} entries, needs translation)")

    return 0


if __name__ == "__main__":
    sys.exit(main())
