#!/usr/bin/env python3
"""
Build translation-ready units from:
  - translation_data/master_map.json (Phase B scrape), and/or
  - translation_data/r00_pointer_validation.json (pointer targets).

Outputs:
  - translation_data/translation_units.json
  - translation_data/translation_units.csv

Schema fields: id, file, record_id, offset, original, original_hex, length_bytes,
control_pattern, max_inplace_bytes, priority
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

# Run as `python extract_translation_units.py` from src/ or project root.
_SRC = Path(__file__).resolve().parent
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from scrape_to_json import (  # noqa: E402
    JAPANESE_RE,
    GAME_MARKER_BYTES,
    _can_resume_after_bridge,
    _has_hard_stop,
    _read_sjis_char,
)

CONTROL_BRACKET_RE = re.compile(r"\[([0-9A-F]{2})\]")


def _stable_unit_id(file_rel: str, offset: int, original_hex: str) -> str:
    h = hashlib.sha256(
        f"{file_rel}\0{offset}\0{original_hex}".encode("utf-8")
    ).hexdigest()
    return h[:16]


def _control_pattern(original: str) -> str:
    parts = CONTROL_BRACKET_RE.findall(original)
    if not parts:
        return ""
    return ",".join(f"0x{p}" for p in parts)


def extract_string_at(data: bytes, start: int) -> dict | None:
    """
    One SJIS stream from `start`, same bridging / hard-stop rules as scrape_to_json.
    """
    if start < 0 or start >= len(data):
        return None
    if _read_sjis_char(data, start) is None:
        return None

    pos = start
    chars: list[str] = []
    raw_chunks = bytearray()
    size = len(data)

    while pos < size:
        if _has_hard_stop(data, pos):
            break

        parsed = _read_sjis_char(data, pos)
        if parsed is not None:
            next_pos, decoded, raw = parsed
            chars.append(decoded)
            raw_chunks.extend(raw)
            pos = next_pos
            continue

        bridged = False
        for bridge_len in (1, 2):
            if pos + bridge_len > size:
                continue
            bridge_bytes = data[pos : pos + bridge_len]
            if bridge_len == 2 and bridge_bytes == b"\x00\x00":
                continue
            if not _can_resume_after_bridge(data, pos, bridge_len):
                continue
            raw_chunks.extend(bridge_bytes)
            chars.extend(f"[{b:02X}]" for b in bridge_bytes)
            pos += bridge_len
            bridged = True
            break

        if bridged:
            continue
        break

    raw_bytes = bytes(raw_chunks)
    text = "".join(chars).strip("\x00\r\n\t ")
    if not raw_bytes:
        return None
    return {
        "original": text,
        "original_hex": raw_bytes.hex().upper(),
        "length_bytes": len(raw_bytes),
        "has_marker": GAME_MARKER_BYTES in raw_bytes,
    }


def _read_pointer(data: bytes, at: int, width: int) -> int | None:
    if width == 4:
        if at + 4 > len(data):
            return None
        return struct.unpack_from("<I", data, at)[0]
    if width == 2:
        if at + 2 > len(data):
            return None
        return struct.unpack_from("<H", data, at)[0]
    return None


def _apply_transform(raw_value: int, transform: str, table_start: int) -> int:
    if transform == "raw":
        return raw_value
    if transform == "add_table_start":
        return raw_value + table_start
    if transform == "mul2":
        return raw_value * 2
    if transform == "mul4":
        return raw_value * 4
    if transform == "mul2_add_table_start":
        return (raw_value * 2) + table_start
    if transform == "mul4_add_table_start":
        return (raw_value * 4) + table_start
    if transform == "sub_0x200":
        return raw_value - 0x200
    if transform == "add_0x200":
        return raw_value + 0x200
    return raw_value


def _pointer_row_offsets(
    data: bytes,
    table: dict,
    max_rows: int,
) -> list[tuple[int, int]]:
    table_start = int(table["table_start"])
    entry_size = int(table["entry_size"])
    row_count = int(table["row_count"])
    field_off = int(table["pointer_field_offset"])
    width = int(table["pointer_width"])
    transform = str(table.get("pointer_transform", "raw"))

    n = min(row_count, max_rows)
    out: list[tuple[int, int]] = []
    for row in range(n):
        at = table_start + row * entry_size + field_off
        raw_val = _read_pointer(data, at, width)
        if raw_val is None:
            break
        val = _apply_transform(raw_val, transform, table_start)
        if 0 <= val < len(data):
            out.append((val, row))
    return out


def units_from_master_map(
    project_root: Path,
    master_path: Path,
    file_filters: list[str] | None,
) -> list[dict]:
    raw = json.loads(master_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise SystemExit(f"Expected JSON array: {master_path}")

    units: list[dict] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        rel = str(entry.get("file", ""))
        if file_filters and not any(f in rel for f in file_filters):
            continue

        offset = int(entry["offset"])
        original = str(entry.get("original", ""))
        original_hex = str(entry.get("original_hex", ""))
        length_bytes = int(entry.get("length_bytes", len(original_hex) // 2))
        has_marker = bool(entry.get("has_marker"))
        priority = str(entry.get("priority", "High" if has_marker else "Normal"))

        uid = _stable_unit_id(rel, offset, original_hex)
        record_id = f"mm:{offset:08X}"

        units.append(
            {
                "id": uid,
                "file": rel,
                "record_id": record_id,
                "offset": offset,
                "original": original,
                "original_hex": original_hex,
                "length_bytes": length_bytes,
                "control_pattern": _control_pattern(original),
                "max_inplace_bytes": length_bytes,
                "priority": priority,
            }
        )

    units.sort(key=lambda u: (u["file"], u["offset"], u["record_id"]))
    return units


def units_from_pointer_validation(
    project_root: Path,
    validation_path: Path,
    *,
    min_confidence: float,
    max_tables_per_file: int,
    max_rows_per_table: int,
    require_japanese: bool,
) -> list[dict]:
    payload = json.loads(validation_path.read_text(encoding="utf-8"))
    files = payload.get("files", [])
    units: list[dict] = []

    for finfo in files:
        path_str = finfo.get("file", "")
        if not path_str:
            continue
        abs_path = Path(path_str)
        try:
            rel = abs_path.relative_to(project_root).as_posix()
        except ValueError:
            rel = abs_path.as_posix()

        if not abs_path.is_file():
            continue

        data = abs_path.read_bytes()
        tables = finfo.get("validated_tables") or []
        tables = sorted(
            tables,
            key=lambda t: float(t.get("table_confidence_score", 0.0)),
            reverse=True,
        )
        kept = 0
        for table in tables:
            if float(table.get("table_confidence_score", 0.0)) < min_confidence:
                continue
            if kept >= max_tables_per_file:
                break
            kept += 1

            table_start = int(table["table_start"])
            rows = _pointer_row_offsets(data, table, max_rows_per_table)
            for offset, row_idx in rows:
                seq = extract_string_at(data, offset)
                if seq is None:
                    continue
                if require_japanese and not JAPANESE_RE.search(seq["original"]):
                    continue

                original_hex = seq["original_hex"]
                uid = _stable_unit_id(rel, offset, original_hex)
                record_id = f"tbl{table_start:08X}_row{row_idx:04d}"

                has_marker = seq["has_marker"]
                priority = "High" if has_marker else "Normal"

                units.append(
                    {
                        "id": uid,
                        "file": rel,
                        "record_id": record_id,
                        "offset": offset,
                        "original": seq["original"],
                        "original_hex": original_hex,
                        "length_bytes": seq["length_bytes"],
                        "control_pattern": _control_pattern(seq["original"]),
                        "max_inplace_bytes": seq["length_bytes"],
                        "priority": priority,
                    }
                )

    units.sort(key=lambda u: (u["file"], u["offset"], u["record_id"]))
    return units


def _dedupe_units(units: list[dict]) -> list[dict]:
    seen: set[tuple[str, int, str]] = set()
    out: list[dict] = []
    for u in units:
        key = (u["file"], u["offset"], u["original_hex"])
        if key in seen:
            continue
        seen.add(key)
        out.append(u)
    return out


def _write_json(path: Path, units: list[dict], meta: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = {"meta": meta, "units": units}
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_csv(path: Path, units: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "id",
        "file",
        "record_id",
        "offset",
        "original",
        "original_hex",
        "length_bytes",
        "control_pattern",
        "max_inplace_bytes",
        "priority",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for u in units:
            row = dict(u)
            row["offset"] = f"0x{int(row['offset']):X}"
            w.writerow(row)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Extract translation units from master_map and/or pointer validation."
    )
    p.add_argument(
        "--source",
        choices=("master-map", "pointer-validation", "both"),
        default="master-map",
        help="Where to pull units from (default: master-map only).",
    )
    p.add_argument(
        "--master-map",
        default="translation_data/master_map.json",
        help="Path to master_map.json",
    )
    p.add_argument(
        "--pointer-validation",
        default="translation_data/r00_pointer_validation.json",
        help="Path to r00_pointer_validation.json",
    )
    p.add_argument(
        "--files",
        nargs="*",
        default=None,
        help="Only include master_map rows whose file path contains one of these substrings.",
    )
    p.add_argument(
        "--min-table-confidence",
        type=float,
        default=0.0,
        help="Minimum table_confidence_score for pointer-validation mode (default: 0).",
    )
    p.add_argument(
        "--max-tables-per-file",
        type=int,
        default=3,
        help="Max validated tables per file for pointer mode (default: 3).",
    )
    p.add_argument(
        "--max-rows-per-table",
        type=int,
        default=512,
        help="Max pointer rows to read per table (default: 512).",
    )
    p.add_argument(
        "--no-japanese-filter",
        action="store_true",
        help="Pointer mode: do not require Japanese regex in extracted text.",
    )
    p.add_argument(
        "--out-json",
        default="translation_data/translation_units.json",
        help="Output JSON path",
    )
    p.add_argument(
        "--out-csv",
        default="translation_data/translation_units.csv",
        help="Output CSV path",
    )
    return p.parse_args()


def main() -> None:
    args = parse_args()
    project_root = Path(__file__).resolve().parent.parent

    master_path = Path(args.master_map)
    if not master_path.is_absolute():
        master_path = project_root / master_path

    val_path = Path(args.pointer_validation)
    if not val_path.is_absolute():
        val_path = project_root / val_path

    out_json = Path(args.out_json)
    if not out_json.is_absolute():
        out_json = project_root / out_json
    out_csv = Path(args.out_csv)
    if not out_csv.is_absolute():
        out_csv = project_root / out_csv

    all_units: list[dict] = []
    meta: dict = {"sources": []}

    if args.source in ("master-map", "both"):
        if not master_path.is_file():
            raise SystemExit(f"Missing master map: {master_path}")
        all_units.extend(
            units_from_master_map(project_root, master_path, args.files)
        )
        meta["sources"].append(
            {"type": "master_map", "path": master_path.as_posix()}
        )

    if args.source in ("pointer-validation", "both"):
        if not val_path.is_file():
            if args.source == "pointer-validation":
                raise SystemExit(f"Missing pointer validation: {val_path}")
        else:
            all_units.extend(
                units_from_pointer_validation(
                    project_root,
                    val_path,
                    min_confidence=args.min_table_confidence,
                    max_tables_per_file=args.max_tables_per_file,
                    max_rows_per_table=args.max_rows_per_table,
                    require_japanese=not args.no_japanese_filter,
                )
            )
            meta["sources"].append(
                {"type": "pointer_validation", "path": val_path.as_posix()}
            )

    if args.source == "both":
        all_units = _dedupe_units(all_units)

    meta["unit_count"] = len(all_units)
    if args.files:
        meta["file_filters"] = args.files

    _write_json(out_json, all_units, meta)
    _write_csv(out_csv, all_units)

    print(f"Wrote {len(all_units)} unit(s)")
    print(f"JSON: {out_json}")
    print(f"CSV : {out_csv}")


if __name__ == "__main__":
    main()
