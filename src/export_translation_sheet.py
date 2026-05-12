#!/usr/bin/env python3
"""
Convert translation_units.json into a translator-friendly sheet (CSV or TSV).

- Preserves stable `id` for round-trip import.
- Adds an empty `translation` column for editors to fill.
- Default output: translation_data/translation_sheet.csv (UTF-8 with BOM for Excel).
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


DEFAULT_IN = "translation_data/translation_units.json"
DEFAULT_OUT = "translation_data/translation_sheet.csv"

# Columns translators see first; technical fields follow for reference.
SHEET_FIELDS = [
    "id",
    "file",
    "offset_hex",
    "original",
    "translation",
    "max_inplace_bytes",
    "control_pattern",
    "priority",
]

OPTIONAL_HEX_FIELDS = [
    "original_hex",
    "length_bytes",
    "record_id",
]


def _root() -> Path:
    return Path(__file__).resolve().parent.parent


def _load_units(path: Path) -> tuple[dict, list[dict]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        return {}, payload
    if isinstance(payload, dict) and "units" in payload:
        meta = payload.get("meta") or {}
        units = payload["units"]
        if not isinstance(units, list):
            raise SystemExit(f"Invalid units array in {path}")
        return meta, units
    raise SystemExit(f"Expected {{ 'units': [...] }} or a JSON array in {path}")


def _row_from_unit(u: dict, *, include_extra: bool) -> dict[str, str | int]:
    offset = u.get("offset", 0)
    try:
        off_int = int(offset)
    except (TypeError, ValueError):
        off_int = 0
    if isinstance(offset, str) and offset.startswith("0x"):
        off_int = int(offset, 16)

    row: dict[str, str | int] = {
        "id": str(u.get("id", "")),
        "file": str(u.get("file", "")),
        "offset_hex": f"0x{off_int:X}",
        "original": str(u.get("original", "")),
        "translation": str(u.get("translation", "")),
        "max_inplace_bytes": int(u.get("max_inplace_bytes", u.get("length_bytes", 0)) or 0),
        "control_pattern": str(u.get("control_pattern", "")),
        "priority": str(u.get("priority", "Normal")),
    }
    if include_extra:
        row["original_hex"] = str(u.get("original_hex", ""))
        row["length_bytes"] = int(u.get("length_bytes", 0) or 0)
        row["record_id"] = str(u.get("record_id", ""))
    return row


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Export translation_units.json to a translator CSV/TSV sheet."
    )
    p.add_argument(
        "--input",
        "-i",
        default=DEFAULT_IN,
        help=f"Path to translation_units.json (default: {DEFAULT_IN})",
    )
    p.add_argument(
        "--output",
        "-o",
        default=DEFAULT_OUT,
        help=f"Output path (default: {DEFAULT_OUT})",
    )
    p.add_argument(
        "--format",
        choices=("csv", "tsv"),
        default="csv",
        help="Delimiter: comma or tab (default: csv).",
    )
    p.add_argument(
        "--no-bom",
        action="store_true",
        help="Write plain UTF-8 without BOM (default: UTF-8 with BOM for Excel).",
    )
    p.add_argument(
        "--include-technical",
        action="store_true",
        help="Append original_hex, length_bytes, record_id columns.",
    )
    p.add_argument(
        "--files",
        nargs="*",
        default=None,
        help="Only export units whose file path contains one of these substrings.",
    )
    return p.parse_args()


def main() -> None:
    args = parse_args()
    root = _root()

    in_path = Path(args.input)
    if not in_path.is_absolute():
        in_path = root / in_path
    out_path = Path(args.output)
    if not out_path.is_absolute():
        out_path = root / out_path

    if not in_path.is_file():
        raise SystemExit(f"Input not found: {in_path}")

    _meta, units = _load_units(in_path)
    if args.files:
        subs = args.files
        units = [u for u in units if any(s in str(u.get("file", "")) for s in subs)]

    fieldnames = list(SHEET_FIELDS)
    if args.include_technical:
        fieldnames.extend(OPTIONAL_HEX_FIELDS)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    encoding = "utf-8" if args.no_bom else "utf-8-sig"
    delimiter = "\t" if args.format == "tsv" else ","

    with out_path.open("w", encoding=encoding, newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=fieldnames,
            extrasaction="ignore",
            quoting=csv.QUOTE_MINIMAL,
        )
        w.writeheader()
        for u in units:
            if not isinstance(u, dict):
                continue
            row = _row_from_unit(u, include_extra=args.include_technical)
            # Normalize all values to strings for CSV
            w.writerow({k: row.get(k, "") for k in fieldnames})

    print(f"Exported {len(units)} row(s) to {out_path}")
    print(f"Format: {args.format.upper()}  encoding: {encoding}")


if __name__ == "__main__":
    main()
