#!/usr/bin/env python3
"""
Verify patched binaries against a patch manifest and original assets.

Checks (per manifest entry):
  - Patched file exists under patched_root with a path mirroring `file`
  - Bytes at [offset, offset + span_bytes) match padded `patched_bytes_hex`
  - File length matches the original unpatched file
  - Bytes outside all patch spans match the original (non-overlapping spans)

Optional:
  - cp932 decode spot-check on the logical patch payload (before padding)

Input:
  - translation_data/inplace_patch_manifest.json (from apply_inplace_patch.py)

Output:
  - translation_data/patch_verification_report.json

Manifest schema (version 1)::

    {
      "version": 1,
      "patched_root": "patched_files",
      "entries": [
        {
          "file": "extracted_files/bmp/chara.R00",
          "offset": 4096,
          "patched_bytes_hex": "83408140",
          "span_bytes": 16,
          "padding_byte": 0
        }
      ]
    }

- ``span_bytes`` is the in-place slot size (usually ``max_inplace_bytes``). Payload is
  ``bytes.fromhex(...)`` then padded/truncated to ``span_bytes`` using ``padding_byte``
  on the right (same rule intended for ``apply_inplace_patch.py``).
- If ``span_bytes`` is omitted, it defaults to the byte length of the hex payload.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


DEFAULT_MANIFEST = "translation_data/inplace_patch_manifest.json"
DEFAULT_OUT = "translation_data/patch_verification_report.json"


def _root() -> Path:
    return Path(__file__).resolve().parent.parent


def _parse_offset(v: Any) -> int:
    if isinstance(v, str) and v.strip().lower().startswith("0x"):
        return int(v, 16)
    return int(v)


def _normalize_hex(h: str) -> str:
    return "".join(h.split()).upper()


def _build_expected_span(patched_hex: str, span_bytes: int, padding_byte: int) -> tuple[bytes | None, str | None]:
    try:
        raw = bytes.fromhex(_normalize_hex(patched_hex))
    except ValueError as e:
        return None, str(e)
    if len(raw) > span_bytes:
        return None, f"patch {len(raw)} bytes > span_bytes {span_bytes}"
    if len(raw) < span_bytes:
        raw = raw + bytes([padding_byte & 0xFF]) * (span_bytes - len(raw))
    return raw, None


def _intervals_overlap_error(intervals: list[tuple[int, int]]) -> str | None:
    if len(intervals) < 2:
        return None
    intervals = sorted(intervals)
    for i in range(1, len(intervals)):
        s, e = intervals[i]
        ps, pe = intervals[i - 1]
        if s < pe:
            return f"overlapping spans: [{ps},{pe}) vs [{s},{e})"
    return None


def _outside_bytes_match(
    original: bytes,
    patched: bytes,
    intervals: list[tuple[int, int]],
) -> tuple[bool, int | None]:
    if len(original) != len(patched):
        return False, None
    n = len(original)
    for i in range(n):
        in_interval = any(s <= i < e for (s, e) in intervals)
        if not in_interval and original[i] != patched[i]:
            return False, i
    return True, None


def _decode_spotcheck(payload: bytes) -> str:
    # Strip trailing padding zeros for decode attempt
    trimmed = payload.rstrip(b"\x00")
    if not trimmed:
        return "empty"
    try:
        trimmed.decode("cp932")
        return "ok"
    except UnicodeDecodeError as e:
        return f"cp932_error: {e}"


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Verify patched files against manifest + originals.")
    p.add_argument(
        "--manifest",
        "-m",
        default=DEFAULT_MANIFEST,
        help=f"Patch manifest JSON (default: {DEFAULT_MANIFEST})",
    )
    p.add_argument(
        "--out",
        "-o",
        default=DEFAULT_OUT,
        help=f"Verification report JSON (default: {DEFAULT_OUT})",
    )
    p.add_argument(
        "--skip-outside",
        action="store_true",
        help="Do not verify bytes outside patched spans vs original",
    )
    p.add_argument(
        "--skip-decode",
        action="store_true",
        help="Skip cp932 decode spot-check on patch payloads",
    )
    return p.parse_args()


def main() -> None:
    args = parse_args()
    root = _root()

    man_path = Path(args.manifest)
    if not man_path.is_absolute():
        man_path = root / man_path
    if not man_path.is_file():
        raise SystemExit(
            f"Manifest not found: {man_path}\n"
            "Create it with apply_inplace_patch.py or hand-write per docstring schema."
        )

    payload = json.loads(man_path.read_text(encoding="utf-8"))
    version = payload.get("version", 1)
    patched_root = Path(payload.get("patched_root", "patched_files"))
    if not patched_root.is_absolute():
        patched_root = root / patched_root

    entries = payload.get("entries") or []
    if not isinstance(entries, list):
        raise SystemExit("Manifest 'entries' must be a list")

    # Group by file
    by_file: dict[str, list[dict[str, Any]]] = {}
    for i, ent in enumerate(entries):
        if not isinstance(ent, dict):
            continue
        rel = str(ent.get("file", ""))
        if not rel:
            continue
        by_file.setdefault(rel, []).append(ent)

    files_out: list[dict[str, Any]] = []
    total_pass = total_fail = 0

    for rel, ents in sorted(by_file.items()):
        orig_path = root / rel
        patch_path = patched_root / rel

        file_entry: dict[str, Any] = {
            "file": rel,
            "original_exists": orig_path.is_file(),
            "patched_exists": patch_path.is_file(),
        }

        if not orig_path.is_file():
            file_entry["status"] = "fail_missing_original"
            total_fail += 1
            files_out.append(file_entry)
            continue
        if not patch_path.is_file():
            file_entry["status"] = "fail_missing_patched"
            total_fail += 1
            files_out.append(file_entry)
            continue

        original = orig_path.read_bytes()
        patched = patch_path.read_bytes()
        intervals: list[tuple[int, int]] = []
        patch_reports: list[dict[str, Any]] = []

        file_ok = True

        if len(original) != len(patched):
            file_entry["file_size_match"] = False
            file_entry["original_size"] = len(original)
            file_entry["patched_size"] = len(patched)
            file_ok = False
        else:
            file_entry["file_size_match"] = True
            file_entry["size_bytes"] = len(original)

        for ent in ents:
            off = _parse_offset(ent.get("offset", 0))
            hex_key = None
            for k in ("patched_bytes_hex", "new_bytes_hex", "bytes_hex"):
                if k in ent:
                    hex_key = k
                    break
            if not hex_key:
                patch_reports.append(
                    {
                        "offset": off,
                        "status": "fail_manifest",
                        "notes": "missing patched_bytes_hex",
                    }
                )
                file_ok = False
                total_fail += 1
                continue

            pad = int(ent.get("padding_byte", 0))
            span = ent.get("span_bytes") or ent.get("slot_bytes") or ent.get("max_inplace_bytes")
            try:
                raw_plain = bytes.fromhex(_normalize_hex(str(ent[hex_key])))
            except ValueError as e:
                patch_reports.append(
                    {
                        "offset": off,
                        "status": "fail_hex",
                        "notes": str(e),
                    }
                )
                file_ok = False
                total_fail += 1
                continue

            if span is None:
                span_b = len(raw_plain)
            else:
                span_b = int(span)

            expected, err = _build_expected_span(str(ent[hex_key]), span_b, pad)
            if expected is None or err:
                patch_reports.append(
                    {
                        "offset": off,
                        "status": "fail_span",
                        "notes": err or "span",
                    }
                )
                file_ok = False
                total_fail += 1
                continue

            if off < 0 or off + span_b > len(patched):
                patch_reports.append(
                    {
                        "offset": off,
                        "status": "fail_bounds",
                        "notes": f"span ends at {off + span_b}, file len {len(patched)}",
                    }
                )
                file_ok = False
                total_fail += 1
                continue

            got = patched[off : off + span_b]
            pr: dict[str, Any] = {"offset": off, "span_bytes": span_b}
            if got != expected:
                pr["status"] = "fail_bytes_mismatch"
                pr["expected_hex"] = expected.hex().upper()
                pr["got_hex"] = got.hex().upper()
                file_ok = False
                total_fail += 1
            else:
                pr["status"] = "ok"
                total_pass += 1
                if not args.skip_decode:
                    pr["decode_cp932"] = _decode_spotcheck(raw_plain)

            patch_reports.append(pr)
            intervals.append((off, off + span_b))

        oerr = _intervals_overlap_error(intervals)
        if oerr:
            file_entry["interval_error"] = oerr
            file_ok = False

        outside_ok = True
        first_mismatch: int | None = None
        if (
            not args.skip_outside
            and file_entry.get("file_size_match")
            and oerr is None
        ):
            outside_ok, first_mismatch = _outside_bytes_match(original, patched, intervals)
            file_entry["outside_span_bytes_match"] = outside_ok
            if first_mismatch is not None:
                file_entry["first_outside_mismatch_offset"] = first_mismatch

        if not outside_ok:
            file_ok = False

        file_entry["patches"] = patch_reports
        file_entry["status"] = "ok" if file_ok else "fail"
        files_out.append(file_entry)

    out_payload = {
        "manifest": man_path.as_posix(),
        "manifest_version": version,
        "patched_root": patched_root.as_posix(),
        "summary": {
            "files": len(by_file),
            "patch_spans_ok": total_pass,
            "patch_spans_failed": total_fail,
            "skip_outside": args.skip_outside,
            "skip_decode": args.skip_decode,
        },
        "files": files_out,
    }

    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = root / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    failed_files = sum(1 for f in files_out if f.get("status") != "ok")
    print(f"Report: {out_path}")
    print(
        f"Files checked: {len(files_out)}  file-level failures: {failed_files}  "
        f"span ok/fail: {total_pass}/{total_fail}"
    )


if __name__ == "__main__":
    main()
