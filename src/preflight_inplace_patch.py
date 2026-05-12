#!/usr/bin/env python3
"""
Preflight in-place patches: verify Shift-JIS (cp932) byte length and optional
control-token ([XX]) counts before writing binaries.

Inputs:
  - translation_units.json (with optional per-unit "translation" fields), and/or
  - a filled translation_sheet.csv merged by stable `id`

Output:
  - translation_data/inplace_preflight_report.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

CONTROL_BRACKET_RE = re.compile(r"\[([0-9A-F]{2})\]")

DEFAULT_UNITS = "translation_data/translation_units.json"
DEFAULT_OUT = "translation_data/inplace_preflight_report.csv"


def _root() -> Path:
    return Path(__file__).resolve().parent.parent


def _load_units_json(path: Path) -> tuple[dict, list[dict]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        return {}, payload
    if isinstance(payload, dict) and "units" in payload:
        return payload.get("meta") or {}, payload["units"]
    raise SystemExit(f"Expected {{'units': [...]}} or a JSON array: {path}")


def _parse_offset(u: dict) -> int:
    off = u.get("offset", 0)
    if isinstance(off, str) and off.strip().lower().startswith("0x"):
        return int(off, 16)
    return int(off)


def _count_control_tokens(text: str) -> int:
    return len(CONTROL_BRACKET_RE.findall(text))


def _load_sheet_translations(path: Path) -> dict[str, str]:
    """id -> translation string from CSV/TSV."""
    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    with path.open(encoding="utf-8-sig", newline="") as fp:
        reader = csv.DictReader(fp, delimiter=delimiter)
        if not reader.fieldnames:
            return {}
        fn = [f.strip().lstrip("\ufeff") for f in reader.fieldnames]
        if "id" not in fn or "translation" not in fn:
            raise SystemExit(
                f"{path} must have 'id' and 'translation' columns (found: {reader.fieldnames})"
            )
        rows = list(reader)
    out: dict[str, str] = {}
    for row in rows:
        uid = str(row.get("id", "")).strip()
        tr = row.get("translation")
        if uid and tr is not None:
            out[uid] = str(tr).strip()
    return out


def _merge_sheet(units: list[dict], sheet_map: dict[str, str]) -> list[dict]:
    merged: list[dict] = []
    for u in units:
        if not isinstance(u, dict):
            continue
        uid = str(u.get("id", ""))
        row = dict(u)
        if uid in sheet_map and sheet_map[uid]:
            row["translation"] = sheet_map[uid]
        merged.append(row)
    return merged


def _encode_cp932(text: str) -> tuple[bytes | None, str | None]:
    try:
        return text.encode("cp932"), None
    except UnicodeEncodeError as e:
        return None, f"cp932: {e.reason} (position {e.start})"


def _check_unit(
    u: dict,
    *,
    strict_control: bool,
) -> dict[str, str | int]:
    uid = str(u.get("id", ""))
    file_rel = str(u.get("file", ""))
    offset = _parse_offset(u)
    offset_hex = f"0x{offset:X}"
    original = str(u.get("original", ""))
    translation = u.get("translation")
    if translation is None:
        translation = ""
    translation = str(translation).strip()
    max_b = int(u.get("max_inplace_bytes", u.get("length_bytes", 0)) or 0)

    orig_ctrl = _count_control_tokens(original)
    trans_ctrl = _count_control_tokens(translation)

    row_base: dict[str, str | int] = {
        "id": uid,
        "file": file_rel,
        "offset_hex": offset_hex,
        "max_inplace_bytes": max_b,
        "original_control_tokens": orig_ctrl,
        "translation_control_tokens": trans_ctrl,
        "translation_byte_len": "",
        "status": "",
        "notes": "",
    }

    if not translation:
        row_base["status"] = "skip_empty"
        row_base["notes"] = "No translation text"
        return row_base

    data, err = _encode_cp932(translation)
    if data is None:
        row_base["status"] = "fail_encode"
        row_base["notes"] = err or "encode error"
        return row_base

    tl = len(data)
    row_base["translation_byte_len"] = tl

    notes: list[str] = []
    if orig_ctrl != trans_ctrl:
        msg = f"control_token_count {orig_ctrl} -> {trans_ctrl}"
        if strict_control:
            row_base["status"] = "fail_control_tokens"
            row_base["notes"] = msg
            return row_base
        notes.append(msg)

    if tl > max_b:
        row_base["status"] = "fail_too_long"
        row_base["notes"] = f"{tl} bytes > max {max_b}"
        return row_base

    row_base["status"] = "ok"
    if notes:
        row_base["notes"] = "; ".join(notes)
    else:
        row_base["notes"] = ""
    return row_base


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Preflight in-place translations: cp932 length and control tokens."
    )
    p.add_argument(
        "--units",
        default=DEFAULT_UNITS,
        help=f"translation_units.json path (default: {DEFAULT_UNITS})",
    )
    p.add_argument(
        "--sheet",
        default=None,
        help="Optional filled translation_sheet.csv/.tsv (id + translation) merged by id",
    )
    p.add_argument(
        "--out",
        "-o",
        default=DEFAULT_OUT,
        help=f"Report CSV path (default: {DEFAULT_OUT})",
    )
    p.add_argument(
        "--strict-control",
        action="store_true",
        help="Fail if [XX] control token count differs from original",
    )
    p.add_argument(
        "--only-failures",
        action="store_true",
        help="Only write rows that are not ok/skip_empty",
    )
    return p.parse_args()


def main() -> None:
    args = parse_args()
    root = _root()

    units_path = Path(args.units)
    if not units_path.is_absolute():
        units_path = root / units_path
    if not units_path.is_file():
        raise SystemExit(f"Units file not found: {units_path}")

    _meta, units = _load_units_json(units_path)
    if args.sheet:
        sheet_path = Path(args.sheet)
        if not sheet_path.is_absolute():
            sheet_path = root / sheet_path
        if not sheet_path.is_file():
            raise SystemExit(f"Sheet not found: {sheet_path}")
        translations = _load_sheet_translations(sheet_path)
        units = _merge_sheet(units, translations)

    rows_out: list[dict[str, str | int]] = []
    counts: dict[str, int] = {}

    for u in units:
        if not isinstance(u, dict):
            continue
        r = _check_unit(u, strict_control=args.strict_control)
        st = str(r["status"])
        counts[st] = counts.get(st, 0) + 1
        if args.only_failures and st in ("ok", "skip_empty"):
            continue
        rows_out.append(r)

    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = root / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "id",
        "file",
        "offset_hex",
        "status",
        "max_inplace_bytes",
        "translation_byte_len",
        "original_control_tokens",
        "translation_control_tokens",
        "notes",
    ]

    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        for r in rows_out:
            w.writerow(r)

    ok = counts.get("ok", 0)
    skipped = counts.get("skip_empty", 0)
    failed = sum(v for k, v in counts.items() if k not in ("ok", "skip_empty"))

    print(f"Wrote {len(rows_out)} row(s) to {out_path}")
    print(
        f"Summary: ok={ok} skip_empty={skipped} other={failed} "
        f"({', '.join(f'{k}={v}' for k, v in sorted(counts.items()))})"
    )


if __name__ == "__main__":
    main()
