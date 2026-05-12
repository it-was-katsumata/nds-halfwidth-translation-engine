"""Decode the Script_Launch r0 trace buffer from a 4MB main-RAM dump.

The hook (built by build_boot_hook.py) writes one (r0_in, r0_out) pair
per Script_Launch call into a fixed buffer at 0x023D0000:

    +0x00  u32  next_byte_offset    (set to 0 on first hook call)
    +0x04  u32  capacity_bytes      (informational; 32768)
    +0x08  u32  dropped_count       (entries that wouldn't fit)
    +0x0C  u32  magic               ('TRC1' = 0x31435254)
    +0x10  ...  entries[next_byte_offset / 16]
                   each: u32 r0_in, u32 r0_out, u32 r1_mode, u32 reserved

Usage
-----
::

    python src/_diag_decode_trace.py <main_ram_4mb.bin>

The dump is expected to be a 4 MB linear capture starting at RAM
0x02000000 (file offset 0 == VA 0x02000000). That matches the format
already documented in `docs/ram_map.md`.
"""
from __future__ import annotations

import argparse
import io
import struct
import sys
from collections import Counter
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def _find_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "roms" / "YNAJA4_00.nds").is_file():
            return p
    return start


ROOT = _find_root(Path(__file__).resolve().parents[1])
REMAP_BIN = ROOT / "translation_data" / "script_msg_remap.bin"

TRACE_BASE_VA = 0x023D0000
RAM_BASE_VA   = 0x02000000
TRACE_MAGIC   = 0x31435254  # 'TRC1'

REGION_START  = 0x020658A0
REGION_END    = 0x020EADF9
EN_REGION_BASE = 0x02300000


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("dump", type=Path,
                    help="4MB main-RAM dump (linear from 0x02000000)")
    args = ap.parse_args()

    if not args.dump.is_file():
        print(f"ERROR: {args.dump} not found"); return 1

    raw = args.dump.read_bytes()
    print(f"Dump size: {len(raw):,} bytes")
    if len(raw) < 4 * 1024 * 1024:
        print(f"WARNING: dump is smaller than 4 MB; may not include trace buffer")

    trace_off = TRACE_BASE_VA - RAM_BASE_VA
    if trace_off + 16 > len(raw):
        print(f"ERROR: trace base 0x{TRACE_BASE_VA:08x} not in dump")
        return 1

    next_byte_off = struct.unpack_from("<I", raw, trace_off)[0]
    capacity      = struct.unpack_from("<I", raw, trace_off + 4)[0]
    dropped       = struct.unpack_from("<I", raw, trace_off + 8)[0]
    magic         = struct.unpack_from("<I", raw, trace_off + 12)[0]

    ENTRY_SIZE = 16  # u32 r0_in, u32 r0_out, u32 r1_mode, u32 reserved
    print(f"\nTrace header @ 0x{TRACE_BASE_VA:08x}:")
    print(f"  next_byte_offset = {next_byte_off:>8} (={next_byte_off // ENTRY_SIZE} entries)")
    print(f"  capacity         = {capacity:>8} bytes")
    print(f"  dropped          = {dropped:>8}")
    print(f"  magic            = 0x{magic:08x} "
          f"({'OK' if magic == TRACE_MAGIC else 'MISMATCH (hook may not have fired)'})")

    if magic != TRACE_MAGIC:
        return 1
    if next_byte_off == 0:
        print("\nNo entries recorded. Either Script_Launch was never called or"
              " the trace buffer was reinitialized (hook re-ran phase 1).")
        return 0
    if next_byte_off % ENTRY_SIZE != 0:
        print(f"\nWARNING: next_byte_offset {next_byte_off} not divisible by {ENTRY_SIZE}")

    n_entries = next_byte_off // ENTRY_SIZE
    entries_off = trace_off + 16

    # Load remap so we know which addresses we already cover
    rmap_keys: set[int] = set()
    if REMAP_BIN.is_file():
        rmap_data = REMAP_BIN.read_bytes()
        count = struct.unpack_from("<I", rmap_data, 0)[0]
        for i in range(count):
            old_va, _ = struct.unpack_from("<II", rmap_data, 4 + i * 8)
            rmap_keys.add(old_va)
        print(f"\nRemap reference: {len(rmap_keys):,} entries loaded")

    # Decode all entries
    in_counter: Counter = Counter()
    pair_counter: Counter = Counter()
    mode_counter: Counter = Counter()
    n_translated = 0
    n_in_jp_unmapped = 0
    n_outside_region = 0
    n_already_en = 0
    queued_silently = []  # (r_in, mode) for mode=1/2 calls — these may queue and drop silently
    for i in range(n_entries):
        r_in, r_out, r1_mode, _ = struct.unpack_from("<IIII", raw, entries_off + i * ENTRY_SIZE)
        in_counter[r_in] += 1
        pair_counter[(r_in, r_out)] += 1
        mode_counter[r1_mode] += 1
        in_jp = REGION_START <= r_in < REGION_END
        in_en = r_out >= EN_REGION_BASE and r_out != r_in
        if in_jp and in_en:
            n_translated += 1
        elif in_jp and not in_en:
            n_in_jp_unmapped += 1
        elif not in_jp and r_in >= EN_REGION_BASE:
            n_already_en += 1
        else:
            n_outside_region += 1
        if r1_mode in (1, 2):
            queued_silently.append((i, r_in, r_out, r1_mode))

    print(f"\nTotals across {n_entries} call(s):")
    print(f"  translated (JP r0 -> EN r0)       : {n_translated}")
    print(f"  in JP region but UNMAPPED         : {n_in_jp_unmapped}")
    print(f"  already in EN region (re-entry)   : {n_already_en}")
    print(f"  outside JP region (other source)  : {n_outside_region}")
    print(f"  unique r0_in values               : {len(in_counter)}")
    print(f"  modes seen                        : "
          + ", ".join(f"mode={m} x{c}" for m, c in sorted(mode_counter.items())))

    # Top unmapped JP addresses — these are what we need to add to the remap
    print()
    print("=" * 72)
    print("UNMAPPED r0 values (in JP region, no translation produced)")
    print("Sorted by call frequency. These are what we're missing.")
    print("=" * 72)
    unmapped = [(va, n) for va, n in in_counter.items()
                if REGION_START <= va < REGION_END and va not in rmap_keys]
    unmapped.sort(key=lambda p: -p[1])
    for va, n in unmapped[:50]:
        print(f"  0x{va:08x}  x{n}")
    if len(unmapped) > 50:
        print(f"  ... and {len(unmapped) - 50} more unique unmapped r0 values")

    # Also: any r0 OUTSIDE [REGION_START, REGION_END) that isn't an EN re-entry
    print()
    print("=" * 72)
    print("r0 values NEITHER in JP region NOR in EN region")
    print("(These bypass the hook's bounds check; they would chain to original")
    print(" Script_Launch unchanged. May be unrelated functions sharing entry,")
    print(" or scripts in a region we haven't catalogued.)")
    print("=" * 72)
    weird = [(va, n) for va, n in in_counter.items()
             if not (REGION_START <= va < REGION_END) and va < EN_REGION_BASE]
    weird.sort(key=lambda p: -p[1])
    for va, n in weird[:30]:
        print(f"  0x{va:08x}  x{n}")
    if len(weird) > 30:
        print(f"  ... and {len(weird) - 30} more")

    # Highlight mode=1/2 calls — these go through Script_Launch's "queue" path.
    # If FUN_02040540 is true (script already running) the queued script is
    # written to script_state[+0xc] and the call returns 0 without setting
    # cursor. The parser will pick it up next frame ONLY if the running
    # script ends. If a mode=1 fires while script_state is busy and the
    # busy script never ends or also queues over it, the queued one is lost.
    print()
    print("=" * 72)
    print(f"MODE 1/2 calls (queue-path; can drop silently if a script is running): {len(queued_silently)}")
    print("=" * 72)
    for idx, r_in, r_out, mode in queued_silently[:30]:
        print(f"  [{idx:>5}]  mode={mode}  in=0x{r_in:08x}  out=0x{r_out:08x}")
    if len(queued_silently) > 30:
        print(f"  ...{len(queued_silently)-30} more")

    # Sequence (last N entries -- useful for matching against scene order)
    print()
    print("=" * 72)
    print("LAST 30 calls in chronological order (most recent at bottom):")
    print("=" * 72)
    start = max(0, n_entries - 30)
    for i in range(start, n_entries):
        r_in, r_out, r1_mode, _ = struct.unpack_from("<IIII", raw, entries_off + i * ENTRY_SIZE)
        if r_in == r_out:
            mark = "passthrough"
        elif r_out >= EN_REGION_BASE:
            mark = "translated"
        else:
            mark = "?"
        mode_str = f"mode={r1_mode}"
        print(f"  [{i:>5}]  {mode_str:<8}  in=0x{r_in:08x}  out=0x{r_out:08x}  {mark}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
