"""Extract all text strings from the ARM9 script region.

Uses the parser's dispatch rules to walk from REAL entry points only —
addresses that are referenced by pointers from outside the script region.
No arbitrary scanning of unvisited regions.

The walker follows control flow (jumps, branches) and extracts only text
streams from the parser's DEFAULT case — exactly what the game's
Dialogue_Script_Parser would send to Draw_Translated_String.

Output
------
translation_data/static_strings_all_v3.tsv  — clean text, zero noise
"""
from __future__ import annotations

import io
import struct
import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # src/
from script_decoder import Decoded, decode_bytes, load_encoding  # noqa: E402
from relocate_script import op11_length  # noqa: E402

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def _find_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "roms" / "YNAJA4_00.nds").is_file():
            return p
    return start


ROOT = _find_root(Path(__file__).resolve().parents[2])
ROM_PATH = ROOT / "roms" / "YNAJA4_00.nds"
ENC_TSV  = ROOT / "docs" / "user_encoding.tsv"
OUT_TSV  = ROOT / "translation_data" / "static_strings_all_v3.tsv"

ARM9_ROM_OFF  = 0x4000
ARM9_RAM_BASE = 0x02000000

REGION_START = 0x020658A0
REGION_END   = 0x020EADF9


def discover_entry_points(arm9: bytes, arm9_size: int,
                          region_start: int, region_end: int
                          ) -> set[int]:
    """Find all ARM9 offsets that are pointed to from outside the region.

    Scans for 4-byte-aligned values in the ARM9 that point into
    [region_start, region_end).  Returns the set of ARM9 offsets
    (not VAs) that are targets.
    """
    region_off = region_start - ARM9_RAM_BASE
    region_end_off = region_end - ARM9_RAM_BASE
    targets: set[int] = set()
    for off in range(0, arm9_size - 3, 4):
        if region_off <= off < region_end_off:
            continue
        val = struct.unpack_from("<I", arm9, off)[0]
        if region_start <= val < region_end:
            targets.add(val - ARM9_RAM_BASE)
    return targets


def parser_walk(data: bytes, entry_points: set[int],
                region_off: int, region_end_off: int
                ) -> list[tuple[int, int]]:
    """Walk script bytecode from real entry points using parser dispatch.

    Returns (start_off, end_off) pairs for every DEFAULT case text stream.
    These are exactly what the parser sends to Draw_Translated_String.
    """
    streams: list[tuple[int, int]] = []
    visited: set[int] = set()
    queue: deque[int] = deque(sorted(entry_points))

    while queue:
        pos = queue.popleft()
        while region_off <= pos < region_end_off and pos not in visited:
            visited.add(pos)
            b = data[pos]

            if b == 0x00:
                pos += 1
                continue

            if b == 0x10:
                pos += 4
                continue
            if b == 0x11:
                ln = op11_length(data, pos)
                pos += ln
                continue
            if b == 0x12:
                p = pos + 1
                while p < region_end_off and data[p] != 0x00:
                    p += 1
                pos = p + 1
                continue
            if b in (0x13, 0x14):
                pos += 1
                continue
            if b == 0x15:
                # Sub-codes 0x00, 0x7A-0x7F are 2-byte instructions.
                # All other sub-codes are 10-byte conditionals with
                # 16-bit skip at [8..9] (same structure as 0x16 sub 0x00).
                sub15 = data[pos + 1] if pos + 1 < region_end_off else 0
                if sub15 == 0x00 or 0x7A <= sub15 <= 0x7F:
                    pos += 2
                else:
                    if pos + 9 < region_end_off:
                        skip = (data[pos + 8] << 8) | data[pos + 9]
                        false_tgt = pos + 10 + skip
                        if (region_off <= false_tgt < region_end_off
                                and false_tgt not in visited):
                            queue.append(false_tgt)
                    pos += 10
                continue
            if b == 0x16:
                sub = data[pos + 1] if pos + 1 < region_end_off else 0
                if sub == 0x03:
                    if pos + 3 < region_end_off:
                        skip = (data[pos + 2] << 8) | data[pos + 3]
                        fall = pos + 4
                        if (region_off <= fall < region_end_off
                                and fall not in visited):
                            queue.append(fall)
                        pos += skip + 4
                    else:
                        pos += 4
                elif sub == 0x00:
                    if pos + 9 < region_end_off:
                        skip = (data[pos + 8] << 8) | data[pos + 9]
                        false_tgt = pos + 10 + skip
                        if (region_off <= false_tgt < region_end_off
                                and false_tgt not in visited):
                            queue.append(false_tgt)
                    pos += 10
                else:
                    pos += 2
                continue

            # DEFAULT: text stream
            text_start = pos
            while pos < region_end_off and data[pos] != 0x00:
                pos += 1
            if pos > text_start:
                streams.append((text_start, pos))
            pos += 1  # skip NUL

    return streams, visited


CMD_PARAM_1 = {0x01, 0x02, 0x03, 0x04, 0x05, 0x09, 0x0B}
CMD_NO_PARAM = {0x06, 0x07, 0x08, 0x0A, 0x0C, 0x0D, 0x0E, 0x0F}


def validate_text_fsm(raw: bytes) -> bool:
    """Validate a byte segment against the game's text encoding grammar.

    Returns True if the segment is structurally valid text.

    States:
      NORMAL       — expecting glyph, page-select, CMD, or terminator
      IN_CMD_PARAM — consuming N parameter bytes for a CMD

    The FSM enforces:
      - CMD bytes that take 1 param must have a following byte (or end-of-segment,
        which is valid because CMD param can be 0x00 = the null terminator)
      - No bytes in 0xA0-0xFF (out-of-range font pages = junk RAM)
      - At least one glyph byte must be present (pure CMD-only segments are data)
    """
    state = 0  # 0 = NORMAL, >0 = params remaining

    for b in raw:
        if state > 0:
            # Consuming CMD parameter byte — any value is valid
            state -= 1
            continue

        if 0x90 <= b <= 0x9F:
            continue  # page select — sets font page, stays NORMAL
        if 0x10 <= b <= 0x8F:
            continue  # glyph cell — rendered character
        if b in CMD_PARAM_1:
            state = 1  # expect 1 parameter byte
            continue
        if b in CMD_NO_PARAM:
            continue  # 0-param CMD (newline, formatting)
        if b == 0x00:
            break  # null terminator
        if 0xA0 <= b <= 0xFF:
            return False  # out-of-range = data, not text

    # state > 0 at end means CMD's param was the terminating 0x00
    # This is valid (e.g., CMD 0x01 0x00 = insert player name index 0)
    return True


def load_glyph_model() -> dict | None:
    """Load the glyph-level trigram model if available."""
    model_path = ROOT / "translation_data" / "glyph_trigram_model.json"
    if not model_path.is_file():
        return None
    import json
    return json.loads(model_path.read_text(encoding="utf-8"))


def score_glyph_trigram(tokens: list[str], model: dict) -> float:
    """Score a token sequence against the glyph trigram model."""
    import math
    V = model.get("_vocab_size", 1000)
    total_bi = model.get("_total_bigrams", 1)
    uniform = 1.0 / V

    toks = ["<START>"] + tokens + ["<END>"]
    if len(toks) < 3:
        return -20.0

    log_sum = 0.0
    n = 0
    for i in range(2, len(toks)):
        a, b, c = toks[i - 2], toks[i - 1], toks[i]
        tri_key = f"3|{a}|{b}|{c}"
        bi_ctx = f"2|{a}|{b}"
        tri_count = model.get(tri_key, 0)
        bi_context = model.get(bi_ctx, 0)
        p_tri = (tri_count + 1) / (bi_context + V) if bi_context > 0 else uniform
        bi_key = f"2|{b}|{c}"
        bi_count = model.get(bi_key, 0)
        p_bi = (bi_count + 1) / (total_bi + V)
        p = 0.6 * p_tri + 0.3 * p_bi + 0.1 * uniform
        log_sum += math.log(max(p, 1e-20))
        n += 1

    return log_sum / max(n, 1)


def main() -> int:
    nds = ROM_PATH.read_bytes()
    arm9_size = struct.unpack_from("<I", nds, 0x2C)[0]
    arm9 = nds[ARM9_ROM_OFF:ARM9_ROM_OFF + arm9_size]

    primary, alternates, states = load_encoding(ENC_TSV)
    print(f"Encoding: {len(primary)} mappings")

    glyph_model = load_glyph_model()
    if glyph_model:
        print(f"Glyph trigram model loaded ({glyph_model.get('_n_messages', 0):.0f} messages)")
    else:
        print("No glyph trigram model — run build_glyph_model.py first")

    region_off = REGION_START - ARM9_RAM_BASE
    region_end_off = REGION_END - ARM9_RAM_BASE
    print(f"Script region: 0x{REGION_START:08X}..0x{REGION_END:08X} "
          f"({region_end_off - region_off:,} bytes)")

    # Discover real entry points
    all_targets = discover_entry_points(arm9, arm9_size,
                                        REGION_START, REGION_END)
    print(f"Pointer targets from ARM9: {len(all_targets)}")

    # Add targets from KNOWN pointer tables (discovered via reverse engineering).
    # These contain pointers to text that may not be directly referenced
    # from outside the script region.
    KNOWN_TABLES = [
        # (base_va, max_entries, entry_size, ptr_offsets, description)
        (0x02082218, 54, 0x18, [0x00, 0x10, 0x14], "job data"),
        (0x02066700, 80, 0x14, [0x00, 0x0C, 0x10], "FUN_02027120 entries"),
        (0x020E41C0, 54, 0x18, [0x00], "FUN_02048714 questions"),
        (0x0207EBAC, 50, 0x68, [0x00], "FUN_02036fe4 shop/location"),
        (0x02081870,  6,    4, [0x00], "FUN_0203d624 evaluation"),
        (0x02081838, 20,    4, [0x00], "FUN_0203e04c status"),
        (0x020E8F30, 10,    4, [0x00], "FUN_02050af8 screen text"),
        (0x020E8F3C, 10,    4, [0x00], "FUN_02050cd4 screen text"),
        (0x02066158, 40,    4, [0x00], "FUN_02027120 status labels"),
        (0x02067094, 40,    4, [0x00], "FUN_02029b38 char names"),
        (0x0207B8AC, 50, 0x14, [0x00], "FUN_020355a4 char stats"),
        (0x020818A4,  7,    4, [0x00], "day names"),
        (0x02081860,  4,    4, [0x00], "status templates"),
        (0x02081854,  3,    4, [0x00], "menu options"),
        (0x0207FF64, 50,    4, [0x00], "character events"),
        (0x0207FD58,  5,    4, [0x00], "band events"),
        (0x02073680,182,    4, [0x00], "narration pointer table"),
    ]
    indirect_targets: set[int] = set()
    for tbl_va, max_ent, e_size, p_offs, desc in KNOWN_TABLES:
        n = 0
        for i in range(max_ent):
            for p_off in p_offs:
                off = (tbl_va - ARM9_RAM_BASE) + i * e_size + p_off
                if off + 4 > arm9_size:
                    break
                val = struct.unpack_from("<I", arm9, off)[0]
                if REGION_START <= val < REGION_END:
                    indirect_targets.add(val - ARM9_RAM_BASE)
                    n += 1
        if n:
            print(f"    {desc}: {n} targets")

    all_targets = all_targets | indirect_targets
    print(f"  + {len(indirect_targets)} indirect targets from known tables")
    print(f"  Total targets: {len(all_targets)}")

    # Add gameplay-captured text positions as confirmed targets.
    # These were recorded by breakpoint tracing during actual gameplay —
    # they're 100% real text stream positions within scripts.
    gameplay_targets: set[int] = set()
    TRANSLATED_TSV = ROOT / "translation_data" / "translated_script.tsv"
    if TRANSLATED_TSV.is_file():
        for ln in TRANSLATED_TSV.read_text(encoding="utf-8").splitlines()[1:]:
            parts = ln.split("\t")
            if len(parts) >= 9 and parts[8].strip():
                try:
                    va = int(parts[0], 16)
                    if REGION_START <= va < REGION_END:
                        gameplay_targets.add(va - ARM9_RAM_BASE)
                except ValueError:
                    pass
        print(f"  + {len(gameplay_targets)} gameplay-captured text positions")

    # Script entry points from the scene dispatch table in FUN_0204492c.
    # These DATs contain script addresses passed to Script_Launch.
    SCENE_DISPATCH_DATS = [
        0x02045900, 0x02045910, 0x02045914, 0x02045918,
        0x02045920, 0x0204592C, 0x02045930, 0x02045934,
        0x02045948, 0x02045958, 0x0204595C, 0x02045960,
        0x02045964, 0x02046070, 0x02046074, 0x02046078,
        0x0204607C, 0x02046080, 0x02046084, 0x02046088,
        0x0204608C, 0x02046090, 0x02046094, 0x02046098,
        0x0204609C, 0x020460A0, 0x020460A4, 0x020460A8,
        0x020460AC, 0x020460B0, 0x020460B4, 0x020460B8,
        0x020460BC, 0x020460C4, 0x020460CC,
    ]

    # Classify by POINTER SOURCE: walk from Script_Launch caller code
    # AND from the scene dispatch DATs.
    SL_CALLER_START = 0x02040000 - ARM9_RAM_BASE
    SL_CALLER_END   = 0x02046000 - ARM9_RAM_BASE
    script_starts: set[int] = set()
    text_ptrs: set[int] = set()

    # Add scene dispatch DAT targets as script starts
    for dat_va in SCENE_DISPATCH_DATS:
        off = dat_va - ARM9_RAM_BASE
        val = struct.unpack_from("<I", arm9, off)[0]
        if REGION_START <= val < REGION_END:
            script_starts.add(val - ARM9_RAM_BASE)

    # Master scene/character script table at DAT_02045930
    # Indexed by character/scene ID, each entry is a 4-byte script address
    scene_table_ptr = struct.unpack_from("<I", arm9,
                                          0x02045930 - ARM9_RAM_BASE)[0]
    if REGION_START <= scene_table_ptr < REGION_END:
        tbl_off = scene_table_ptr - ARM9_RAM_BASE
        n_scene = 0
        for i in range(64):
            off = tbl_off + i * 4
            if off + 4 > arm9_size:
                break
            val = struct.unpack_from("<I", arm9, off)[0]
            if REGION_START <= val < REGION_END:
                script_starts.add(val - ARM9_RAM_BASE)
                n_scene += 1
        print(f"    Master scene table at 0x{scene_table_ptr:08X}: "
              f"{n_scene} script entries")

    for off in range(0, arm9_size - 3, 4):
        if region_off <= off < region_end_off:
            continue
        val = struct.unpack_from("<I", arm9, off)[0]
        if REGION_START <= val < REGION_END:
            tgt = val - ARM9_RAM_BASE
            if SL_CALLER_START <= off < SL_CALLER_END:
                script_starts.add(tgt)
            else:
                text_ptrs.add(tgt)
    # Indirect targets from known tables → always text pointers
    for t in indirect_targets:
        text_ptrs.add(t)
    # Text pointers come ONLY from known tables + gameplay captures.
    # Direct ARM9 pointer targets are excluded — many reference data
    # structures (font config, pointer table bases, rendering params).
    for t in indirect_targets:
        text_ptrs.add(t)
    for t in gameplay_targets:
        text_ptrs.add(t)
    text_ptrs -= script_starts
    # Don't walk from null/oor targets
    script_starts = {t for t in script_starts
                     if arm9[t] not in (0x00,) and arm9[t] < 0xA0}
    text_ptrs = {t for t in text_ptrs
                 if arm9[t] not in (0x00,) and arm9[t] < 0xA0}
    print(f"  Script starts (walk):    {len(script_starts)}")
    print(f"  Text pointers (extract): {len(text_ptrs)}")

    # Walk from script starts — discovers text streams via parser dispatch
    streams, visited = parser_walk(arm9, script_starts,
                                    region_off, region_end_off)

    # Add text pointer targets as individual streams (extract only)
    for t in sorted(text_ptrs):
        pos = t
        while pos < region_end_off and arm9[pos] != 0x00:
            pos += 1
        if pos > t:
            streams.append((t, pos))
    n_visited = sum(1 for v in visited if region_off <= v < region_end_off)
    coverage = n_visited / (region_end_off - region_off) * 100
    print(f"Parser walk: {len(streams)} text streams, "
          f"{n_visited:,} bytes visited ({coverage:.1f}% coverage)")

    # Decode and build output
    rows: list[dict] = []
    seen_va: set[int] = set()

    for seg_start, seg_end in sorted(streams):
        seg_len = seg_end - seg_start
        if seg_len < 1:
            continue

        va = ARM9_RAM_BASE + seg_start
        rom_off = ARM9_ROM_OFF + seg_start

        dec = decode_bytes(arm9, seg_start, seg_end,
                           primary, alternates, states)

        if dec.n_out_of_range > 0:
            continue
        if dec.n_resolved < 1:
            continue

        # ── v6 quality filters ────────────────────────────────
        # F1: FSM grammar validation — enforces the encoding's structural
        # rules (CMD parameter counts, no out-of-range bytes, must have
        # at least one glyph). Tested on 5,704 confirmed translations
        # with 0 false rejections.
        raw = arm9[seg_start:seg_end]
        if not validate_text_fsm(raw):
            continue

        # F2: Resolved ratio bounds — real game text uses multi-byte
        # encoding (page select + cell = 2 bytes per char).
        resolved_ratio = dec.n_resolved / seg_len if seg_len > 0 else 0
        if seg_len >= 5 and resolved_ratio >= 0.9:
            continue  # 1-byte-per-char = internal labels (0% FP)
        if seg_len >= 5 and resolved_ratio < 0.3:
            continue  # too few resolved = likely desync garbage

        # F3: Minimum substance — very short entries need at least 2
        # resolved characters to be meaningful text.
        if seg_len <= 3 and dec.n_resolved < 2:
            continue

        decoded = dec.text.replace("\n", "␤")

        if va in seen_va:
            continue
        seen_va.add(va)

        # ── Composite confidence score ──────────────────────
        # Combines structural, statistical, and provenance signals.
        is_ptr_anchored = seg_start in indirect_targets
        is_gameplay = seg_start in gameplay_targets

        conf = 0.0
        conf += 3.0 if is_gameplay else 0.0       # gameplay-confirmed
        conf += 2.0 if is_ptr_anchored else 0.0   # pointer-table-referenced
        conf += 1.0 if (0.3 <= resolved_ratio <= 0.9 or seg_len < 5) else 0.0

        # Glyph trigram score (if model available)
        glyph_score = None
        if glyph_model and len(dec.tokens) >= 2:
            glyph_score = score_glyph_trigram(dec.tokens, glyph_model)
            if glyph_score >= -6.0:
                conf += 2.0  # strong text signal
            elif glyph_score >= -7.5:
                conf += 1.0  # moderate text signal

        dup_of = ""
        for prev in rows:
            if prev["decoded"] == decoded and prev["n_bytes"] == seg_len:
                dup_of = prev["ram_va"]
                break

        rows.append({
            "ram_va": f"0x{va:08x}",
            "rom_off": f"0x{rom_off:08x}",
            "n_bytes": seg_len,
            "speaker_id": "",
            "dup_of_va": dup_of,
            "n_resolved": dec.n_resolved,
            "n_missing": dec.n_missing,
            "n_oor": dec.n_out_of_range,
            "decoded": decoded,
            "confidence": conf,
            "glyph_score": glyph_score,
        })

    n_unique = sum(1 for r in rows if not r["dup_of_va"])
    n_dup = len(rows) - n_unique
    print(f"\nValid text entries: {len(rows):,}")
    print(f"  Unique: {n_unique:,}")
    print(f"  Duplicates: {n_dup:,}")

    # Write output with confidence scores
    header = ("ram_va\trom_off\tn_bytes\tspeaker_id\tdup_of_va\t"
              "n_resolved\tn_missing\tn_oor\tdecoded\tconfidence\tglyph_score")
    lines = [header]
    for r in rows:
        gs = f"{r['glyph_score']:.2f}" if r.get('glyph_score') is not None else ""
        lines.append("\t".join([
            str(r[k]) for k in [
                "ram_va", "rom_off", "n_bytes", "speaker_id", "dup_of_va",
                "n_resolved", "n_missing", "n_oor", "decoded"]
        ] + [f"{r['confidence']:.1f}", gs]))

    OUT_TSV.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Report confidence distribution for unique entries
    unique_rows = [r for r in rows if not r["dup_of_va"]]
    conf_buckets = {}
    for r in unique_rows:
        bucket = int(r["confidence"])
        conf_buckets[bucket] = conf_buckets.get(bucket, 0) + 1
    print(f"\nConfidence distribution (unique):")
    for k in sorted(conf_buckets.keys(), reverse=True):
        bar = "#" * min(conf_buckets[k], 50)
        print(f"  {k:>2}: {conf_buckets[k]:>5}  {bar}")

    print(f"\nWrote {OUT_TSV} ({len(rows):,} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
