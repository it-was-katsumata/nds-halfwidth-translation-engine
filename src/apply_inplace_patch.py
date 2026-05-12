#!/usr/bin/env python3
"""
Apply in-place translations: copy originals to patched_root, write cp932 bytes
at each unit offset (padded to max_inplace_bytes), emit manifest for verify_patched_files.py.

Inputs:
  - translation_units.json (with per-unit "translation" and/or --sheet CSV merge)

Outputs:
  - patched_files/<mirrored path>
  - translation_data/inplace_patch_manifest.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from preflight_inplace_patch import (  # noqa: E402
    DEFAULT_UNITS,
    _check_unit,
    _encode_cp932,
    _load_sheet_translations,
    _load_units_json,
    _merge_sheet,
    _parse_offset,
)
from verify_patched_files import _intervals_overlap_error  # noqa: E402

DEFAULT_MANIFEST = "translation_data/inplace_patch_manifest.json"
DEFAULT_PATCHED_ROOT = "patched_files"


def _root() -> Path:
    return Path(__file__).resolve().parent.parent


def _padded_payload(raw: bytes, span: int, pad_byte: int) -> bytes:
    if len(raw) > span:
        raise ValueError(f"payload {len(raw)} bytes > span {span}")
    pad = bytes([pad_byte & 0xFF]) * (span - len(raw))
    return raw + pad


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Apply cp932 in-place patches and write manifest for verification."
    )
    p.add_argument(
        "--units",
        default=DEFAULT_UNITS,
        help=f"translation_units.json (default: {DEFAULT_UNITS})",
    )
    p.add_argument(
        "--sheet",
        default=None,
        help="Filled translation_sheet CSV/TSV (id + translation)",
    )
    p.add_argument(
        "--patched-root",
        default=DEFAULT_PATCHED_ROOT,
        help=f"Output root for patched copies (default: {DEFAULT_PATCHED_ROOT})",
    )
    p.add_argument(
        "--manifest-out",
        default=DEFAULT_MANIFEST,
        help=f"Manifest JSON path (default: {DEFAULT_MANIFEST})",
    )
    p.add_argument(
        "--strict-control",
        action="store_true",
        help="Same as preflight: reject if [XX] token counts differ",
    )
    p.add_argument(
        "--padding-byte",
        type=int,
        default=0,
        help="Pad byte for unused tail of each slot (default: 0)",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Build manifest only; do not write patched files",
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
        units = _merge_sheet(units, _load_sheet_translations(sheet_path))

    # Collect apply-ready units (preflight-equivalent ok)
    to_apply: list[dict] = []
    skipped: list[tuple[str, str]] = []

    for u in units:
        if not isinstance(u, dict):
            continue
        r = _check_unit(u, strict_control=args.strict_control)
        st = str(r.get("status", ""))
        if st == "ok":
            to_apply.append(u)
        else:
            skipped.append((str(u.get("id", "")), st))

    if not to_apply:
        raise SystemExit("No units with status=ok after checks (add translations or relax --strict-control).")

    by_file: dict[str, list[dict]] = {}
    for u in to_apply:
        rel = str(u.get("file", ""))
        if not rel:
            continue
        by_file.setdefault(rel, []).append(u)

    manifest_entries: list[dict] = []
    patched_root = Path(args.patched_root)
    if not patched_root.is_absolute():
        patched_root = root / patched_root

    for rel in sorted(by_file.keys()):
        ents = by_file[rel]
        orig_path = root / rel
        if not orig_path.is_file():
            raise SystemExit(f"Original file missing: {orig_path}")

        intervals: list[tuple[int, int]] = []
        patch_ops: list[tuple[dict, bytes, int]] = []

        for u in ents:
            off = _parse_offset(u)
            span = int(u.get("max_inplace_bytes", u.get("length_bytes", 0)) or 0)
            tr = str(u.get("translation", "")).strip()
            raw, err = _encode_cp932(tr)
            if raw is None or err:
                raise SystemExit(f"encode error {u.get('id')}: {err}")
            payload = _padded_payload(raw, span, args.padding_byte)
            intervals.append((off, off + span))
            patch_ops.append((u, payload, span))

        oerr = _intervals_overlap_error(intervals)
        if oerr:
            raise SystemExit(f"{rel}: {oerr}")

        data = bytearray(orig_path.read_bytes())

        for u, payload, span in patch_ops:
            off = _parse_offset(u)
            data[off : off + span] = payload
            manifest_entries.append(
                {
                    "id": str(u.get("id", "")),
                    "file": rel,
                    "offset": off,
                    "patched_bytes_hex": payload.hex().upper(),
                    "span_bytes": span,
                    "padding_byte": int(args.padding_byte) & 0xFF,
                }
            )

        out_path = patched_root / rel
        if not args.dry_run:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(data)

    man_path = Path(args.manifest_out)
    if not man_path.is_absolute():
        man_path = root / man_path
    man_path.parent.mkdir(parents=True, exist_ok=True)

    manifest = {
        "version": 1,
        "patched_root": args.patched_root,
        "padding_byte_default": int(args.padding_byte) & 0xFF,
        "source_units": units_path.as_posix(),
        "dry_run": args.dry_run,
        "applied_count": len(manifest_entries),
        "skipped_count": len(skipped),
        "entries": manifest_entries,
    }
    man_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Manifest: {man_path}  entries={len(manifest_entries)}  skipped={len(skipped)}")
    if args.dry_run:
        print("Dry-run: patched files not written.")
    else:
        print(f"Patched root: {patched_root}")


if __name__ == "__main__":
    main()
