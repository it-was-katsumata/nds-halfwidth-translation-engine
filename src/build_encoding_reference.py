"""Build translation_data/encoding_reference.tsv from encoding_inferred.tsv + scans.

- **Never modifies** `encoding_inferred.tsv` (read-only).
- Copies every parsed data row with `source=inferred`.
- Appends engine control/CMD reference rows and script-RAM page+digraph candidates.

Regenerate: ``python src/build_encoding_reference.py``
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INFERRED = ROOT / "translation_data" / "encoding_inferred.tsv"
OUT = ROOT / "translation_data" / "encoding_reference.tsv"
MRAM_PATH = ROOT / "translation_data" / "paired_dumps" / "main_ram_4mb.bin"
SCRIPT_LO = 0x02074000
SCRIPT_HI = 0x020A0000

RE_ROW = re.compile(
    r"^(0x[0-9a-fA-F]{2})(?:\.(?:0x)?([0-9a-fA-F]{2}))?\t",
)


def key_for(b1: int, b2: int | None) -> str:
    if b2 is None:
        return f"{b1:02x}"
    return f"{b1:02x}.{b2:02x}"


def code_display(b1: int, b2: int | None) -> str:
    if b2 is None:
        return f"0x{b1:02x}"
    return f"0x{b1:02x}.0x{b2:02x}"


def parse_inferred(path: Path) -> tuple[list[tuple[str, str, str, str, str]], set[str], dict[str, tuple[str, str]]]:
    """Return rows, all keys, and short-only byte -> (char, confidence) for heuristics."""
    rows: list[tuple[str, str, str, str, str]] = []
    keys: set[str] = set()
    short_only: dict[str, tuple[str, str]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = RE_ROW.match(line)
        if not m:
            continue
        b1 = int(m.group(1), 16)
        b2 = int(m.group(2), 16) if m.group(2) else None
        keys.add(key_for(b1, b2))
        rest = line[m.end() :]
        parts = rest.split("\t", 2)
        char = parts[0] if parts else ""
        confidence = parts[1] if len(parts) > 1 else ""
        evidence = (parts[2] if len(parts) > 2 else "").replace("\t", " ")
        rows.append((code_display(b1, b2), char, confidence, evidence, "inferred"))
        if b2 is None:
            sk = f"{b1:02x}"
            if sk not in short_only:
                short_only[sk] = (char, confidence)
    return rows, keys, short_only


def guess_long_via_short(
    page: int, idx: int, short_only: dict[str, tuple[str, str]]
) -> tuple[str, str, str] | None:
    """If `0x92.idx` likely mirrors short-form `idx` (hiragana long page).

    Returns (char, confidence, evidence_suffix) or None.
    """
    if page != 0x92:
        return None
    sk = f"{idx:02x}"
    if sk not in short_only:
        return None
    ch, sconf = short_only[sk]
    ev = f"heuristic: page 0x92 + index 0x{sk} matches short-form row (was {sconf}); verify in-game"
    return (ch, "medium", ev)


def scan_page_digraphs(mram: bytes) -> Counter[tuple[int, int]]:
    lo, hi = SCRIPT_LO - 0x02000000, SCRIPT_HI - 0x02000000
    if lo < 0 or hi > len(mram):
        return Counter()
    blob = mram[lo:hi]
    c: Counter[tuple[int, int]] = Counter()
    for i in range(len(blob) - 1):
        b0, b1 = blob[i], blob[i + 1]
        if 0x90 <= b0 <= 0x9F:
            c[(b0, b1)] += 1
    return c


def main() -> None:
    inferred_rows, known, short_only = parse_inferred(INFERRED)
    lines: list[str] = [
        "# encoding_reference.tsv — generated. encoding_inferred.tsv stays curated; not overwritten.",
        "# Regenerate: python src/build_encoding_reference.py",
        "#",
        "code\tchar\tconfidence\tsource\tevidence",
    ]

    for code, char, conf, ev, src in inferred_rows:
        lines.append(f"{code}\t{char}\t{conf}\t{src}\t{ev}")

    engine_rows: list[tuple[str, str, str, str, str]] = [
        ("0x00", "[EOM]", "high", "engine_doc", "End of message"),
        ("0x0a", "[LF]", "high", "engine_doc", "Newline within message"),
        ("0xff.0xf8", "[END_RECORD]", "high", "engine_doc", "Record terminator (two bytes)"),
        ("0x15.0x7f", "[META]", "high", "engine_doc", "META opener (two bytes)"),
    ]
    for c in [0x41, 0x42, 0x43, 0x45, 0x51, 0x53, 0x57, 0x59, 0x5C, 0x61, 0x62, 0x63, 0x66]:
        engine_rows.append(
            (
                f"0x{c:02x}",
                "[CMD_BYTE]",
                "medium",
                "engine_doc",
                "Dispatch table entry when prefixed by 0x11 (see inferred header)",
            )
        )

    for code, char, conf, src, ev in engine_rows:
        if code == "0x00":
            k = "00"
        elif code == "0x0a":
            k = "0a"
        elif code == "0xff.0xf8":
            k = "ff.f8"
        elif code == "0x15.0x7f":
            k = "15.7f"
        else:
            k = f"{int(code, 16):02x}"
        if k in known:
            continue
        lines.append(f"{code}\t{char}\t{conf}\t{src}\t{ev}")

    mram = MRAM_PATH.read_bytes() if MRAM_PATH.exists() else b""
    if mram:
        dig = scan_page_digraphs(mram)
        min_freq = 24
        for (b0, b1), cnt in dig.most_common():
            if cnt < min_freq:
                break
            kk = key_for(b0, b1)
            if kk in known:
                continue
            guess = guess_long_via_short(b0, b1, short_only)
            if guess:
                char_g, conf_g, ev_g = guess
                lines.append(
                    f"{code_display(b0, b1)}\t{char_g}\t{conf_g}\t"
                    f"script_region_scan+heuristic_92\tpair freq={cnt}; {ev_g}"
                )
            else:
                lines.append(
                    f"{code_display(b0, b1)}\t?\tlow\tscript_region_scan\t"
                    f"pair freq={cnt} in 0x{SCRIPT_LO:08X}..0x{SCRIPT_HI:08X} (not in inferred)"
                )

    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {OUT} ({len(lines) - 5} data rows + header)")


if __name__ == "__main__":
    main()
