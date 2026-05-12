"""Embed `encoding_gaps_two_byte_with_idx` + `user_encoding` into translation_data/transcription_tool.html.

- Only the single line `const GLYPHS = ...` is replaced. Do not regenerate the whole file:
  the HTML/JS shell is hand-edited (filters, Noise/Empty tabs, pre-fill vs table-confirmed UI).

- Rows from the gap TSV: `char` is from `user_encoding` when the code appears there, else
  `?` (ignores the gap file's char column).
- Codes that appear only in `user_encoding` (confirmed; no longer in the gap list after
  a regen) are still included: metadata comes from `encoding_full_coverage.tsv` so
  `idx_1bpp_2560` / script_digraph_freq stay available for the same layout as before.

  python src/build_transcription_tool_html.py
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GAPS = ROOT / "translation_data" / "encoding_gaps_two_byte_with_idx.tsv"
USER = ROOT / "docs" / "user_encoding.tsv"
FULL = ROOT / "translation_data" / "encoding_full_coverage.tsv"
HTML = ROOT / "translation_data" / "transcription_tool.html"
RE_CODE = re.compile(
    r"^(0x[0-9a-fA-F]{2})(?:\.(?:0x)?([0-9a-fA-F]{2}))?$", re.IGNORECASE
)
RE_START = re.compile(r"^(0x[0-9a-fA-F]{2})(?:\.(?:0x)?([0-9a-fA-F]{2}))?\t", re.I)


def key_for(b1: int, b2: int | None) -> str:
    if b2 is None:
        return f"{b1:02x}"
    return f"{b1:02x}.{b2:02x}"


def key_from_code_field(code: str) -> str | None:
    m = RE_CODE.match(code.strip())
    if not m:
        return None
    b1 = int(m.group(1), 16)
    b2 = int(m.group(2), 16) if m.group(2) else None
    return key_for(b1, b2)


def in_font_1bpp_grid(k: str) -> bool:
    if "." not in k:
        return False
    a, b = k.split(".", 1)
    p, s = int(a, 16), int(b, 16)
    return 0x90 <= p <= 0x9F and 0x10 <= s <= 0x8F


def code_display_from_key(k: str) -> str:
    a, b = k.split(".", 1)
    p, s = int(a, 16), int(b, 16)
    return f"0x{p:02x}.0x{s:02x}"


def load_full_coverage_index(path: Path) -> dict[str, dict[str, str]]:
    if not path.is_file():
        return {}
    out: dict[str, dict[str, str]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#") or line.startswith("code\t"):
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        code = parts[0].strip()
        k = key_from_code_field(code)
        if not k or "." not in k:
            continue
        # header: code char confidence source evidence script_digraph_freq idx_1bpp_2560
        keys = [
            "code",
            "char",
            "confidence",
            "source",
            "evidence",
            "script_digraph_freq",
            "idx_1bpp_2560",
        ]
        d = {keys[i]: (parts[i] if i < len(parts) else "") for i in range(len(keys))}
        out[k] = d
    return out


def load_user_map(path: Path) -> dict[str, tuple[str, str]]:
    out: dict[str, tuple[str, str]] = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m = RE_START.match(line)
        if not m:
            continue
        b1 = int(m.group(1), 16)
        b2 = int(m.group(2), 16) if m.group(2) else None
        k = key_for(b1, b2)
        rest = line[m.end() :]
        parts = rest.split("\t", 2)
        ch = parts[0] if parts else ""
        ev = (parts[2] if len(parts) > 2 else "").replace("\t", " ")
        out[k] = (ch, ev)
    return out


def main() -> int:
    if not GAPS.is_file():
        print(f"Missing {GAPS}; run list_encoding_gaps.py first", file=sys.stderr)
        return 1
    if not HTML.is_file():
        print(f"Missing {HTML}", file=sys.stderr)
        return 1

    user = load_user_map(USER)
    full = load_full_coverage_index(FULL)
    glyphs: list[dict[str, str]] = []
    seen: set[str] = set()
    with GAPS.open(encoding="utf-8", newline="") as f:
        r = csv.DictReader(f, delimiter="\t")
        for row in r:
            code = (row.get("code") or "").strip()
            if not code:
                continue
            k = key_from_code_field(code)
            if not k:
                continue
            seen.add(k)
            if k in user:
                ch, uev = user[k]
                glyphs.append(
                    {
                        "code": code,
                        "char": ch,
                        "confidence": "high",
                        "source": "user_encoding",
                        "evidence": uev,
                        "script_digraph_freq": (row.get("script_digraph_freq") or "").strip(),
                        "idx_1bpp_2560": (row.get("idx_1bpp_2560") or "").strip(),
                    }
                )
            else:
                glyphs.append(
                    {
                        "code": code,
                        "char": "",
                        "confidence": (row.get("confidence") or "").strip(),
                        "source": (row.get("source") or "").strip(),
                        "evidence": (row.get("evidence") or row.get("ev") or "").strip(),
                        "script_digraph_freq": (row.get("script_digraph_freq") or "").strip(),
                        "idx_1bpp_2560": (row.get("idx_1bpp_2560") or "").strip(),
                    }
                )

    n_extra = 0
    for k, (ch, uev) in user.items():
        if k in seen or not in_font_1bpp_grid(k):
            continue
        row = full.get(k)
        if not row or not (row.get("idx_1bpp_2560") or "").strip():
            continue
        code = (row.get("code") or "").strip() or code_display_from_key(k)
        glyphs.append(
            {
                "code": code,
                "char": ch,
                "confidence": "high",
                "source": "user_encoding",
                "evidence": uev,
                "script_digraph_freq": (row.get("script_digraph_freq") or "").strip(),
                "idx_1bpp_2560": (row.get("idx_1bpp_2560") or "").strip(),
            }
        )
        n_extra += 1

    def _glyph_sort_key(g: dict[str, str]) -> tuple[int, int, str]:
        s = (g.get("idx_1bpp_2560") or "").strip()
        try:
            idx = int(s, 10)
        except ValueError:
            idx = 1 << 30
        k = g.get("code") or ""
        p2, c2 = 0, 0
        m = RE_CODE.match((k or "").strip())
        if m:
            p2, c2 = int(m.group(1), 16), int(m.group(2), 16) if m.group(2) else 0
        return (idx, p2 << 8 | c2, k)

    glyphs.sort(key=_glyph_sort_key)

    blob = json.dumps(glyphs, ensure_ascii=False, separators=(",", ":"))
    new_line = f"const GLYPHS   = {blob};\n"
    out_lines: list[str] = []
    replaced = False
    for line in HTML.read_text(encoding="utf-8").splitlines(keepends=True):
        if line.startswith("const GLYPHS"):
            out_lines.append(new_line)
            replaced = True
        else:
            out_lines.append(line)
    if not replaced:
        print("const GLYPHS line not found in HTML", file=sys.stderr)
        return 1
    HTML.write_text("".join(out_lines), encoding="utf-8")
    print(
        f"Wrote {HTML} ({len(glyphs)} glyphs; {len(glyphs) - n_extra} from gaps +"
        f" {n_extra} user-only with idx, {len(user)} user file rows)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
