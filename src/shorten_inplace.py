"""Auto-shorten translations for in-place patched messages (questions, items, jobs).

Run after any translation swap to ensure EN text fits within JP byte budgets.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def _find_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "roms" / "YNAJA4_00.nds").is_file():
            return p
    return start


ROOT = _find_root(Path(__file__).resolve().parents[1])

INPLACE_RANGES = [
    (0x020E42A6, 0x020E43E8, "questions"),
    (0x0207CA00, 0x0207E200, "item/shop descriptions"),
    (0x020827E0, 0x02083B20, "locations/jobs/work msgs"),
    (0x02084AE0, 0x02085300, "item acquisition msgs"),
]

SHORTENINGS = [
    (" can now be changed in Style.", " via Style."),
    (" can be changed in Style.", " via Style."),
    ("Interview for the ", ""),
    ("Interview for ", ""),
    ("interview for ", ""),
    (" interview", " int."),
    ("At the ", ""),
    ("At a ", ""),
    ("At ", ""),
    ("Working at ", ""),
    ("Work as a ", ""),
    ("Customer service", "Service"),
    ("customer service", "service"),
    ("Part-time job", "Part-time"),
    ("editorial department", "LOOK!"),
    ("Editorial Department", "LOOK!"),
    ("Photo Studio Kurata", "Studio Kurata"),
    ("Takakura Design Office", "Takakura Design"),
    ("Yazawa Art Academy", "Yazawa Academy"),
    ("Yazawa Art College", "Yazawa Academy"),
    ("Gatsuten Ginpei", "Gatten Ginpei"),
    ("Terminal Records", "Terminal Rec."),
    ("convenience store", "conbini"),
    ("family restaurant", "family rest."),
    ("department store", "dept. store"),
    ("Morning newspaper", "Morning paper"),
    ("Evening newspaper", "Evening paper"),
    ("morning newspaper", "morning paper"),
    ("evening newspaper", "evening paper"),
    ("Newspaper delivery", "Paper delivery"),
    ("newspaper delivery", "paper delivery"),
    ("Fashion Design Department", "Fashion Dept."),
    ("Night shift cleaning", "Night cleaning"),
    ("Camera assistant", "Camera asst."),
    ("Camera Assistant", "Camera Asst."),
    ("Stylist Assistant", "Stylist Asst."),
    ("stylist assistant", "stylist asst."),
    ("Operations clerk", "Ops clerk"),
    ("operations clerk", "ops clerk"),
    ("Cosmetics sales", "Cosmetics"),
    ("Saturday and Sunday", "Sat & Sun"),
    ("Saturdays and Sundays", "Sat & Sun"),
    ("Music magazine.", "Music mag."),
    ("A fashion catalog.", "Fashion catalog."),
    ("You obtained ", "Got "),
    ("You got ", "Got "),
    ("Acquired ", "Got "),
]

QUESTION_OVERRIDES = {
    "0x020e42a6": "Work or play?",
    "0x020e42c0": "Study or sports?",
    "0x020e42e2": "Where to put a doghouse?",
    "0x020e4300": "Dye hair gold or red?",
    "0x020e4320": "White or black clothes?",
    "0x020e4340": "Skirts or pants?",
    "0x020e4364": "Rock or pop music?",
    "0x020e438c": "Western or ethnic food?",
    "0x020e43b4": "Beat or ballad live?",
}

ITEM_OVERRIDES = {
    "lip color": "Lip color via Style.",
    "cheek color": "Cheek color via Style.",
    "eye shadow": "Eyeshadow via Style.",
    "eyeshadow": "Eyeshadow via Style.",
    "hair color": "Hair color via Style.",
    "hairstyle": "Hairstyle via Style.",
    "accessories": "Accessories via Style.",
    "outfit": "Change outfit via Style.",
    "clothing": "Change outfit via Style.",
}


def main() -> int:
    static_path = ROOT / "translation_data" / "static_strings_clean.tsv"
    clean_path = ROOT / "translation_data" / "translated_clean.tsv"

    static_lines = static_path.read_text(encoding="utf-8").splitlines()
    s_hdr = static_lines[0].split("\t")
    s_va = s_hdr.index("ram_va")
    s_nb = s_hdr.index("n_bytes")
    nb_by_va: dict[str, int] = {}
    for line in static_lines[1:]:
        parts = line.split("\t")
        if len(parts) > s_nb:
            nb_by_va[parts[s_va]] = int(parts[s_nb])

    lines = clean_path.read_text(encoding="utf-8").splitlines()
    hdr = lines[0].split("\t")
    va_idx = hdr.index("ram_va")
    en_idx = hdr.index("english")

    shortened = 0
    for i in range(1, len(lines)):
        parts = lines[i].split("\t")
        if len(parts) <= en_idx:
            continue
        va_hex = parts[va_idx]
        va_val = int(va_hex, 16)
        if not any(lo <= va_val <= hi for lo, hi, _ in INPLACE_RANGES):
            continue
        nb = nb_by_va.get(va_hex, 999)
        max_chars = nb - 2
        en = parts[en_idx]

        # Apply question overrides first
        if va_hex in QUESTION_OVERRIDES:
            parts[en_idx] = QUESTION_OVERRIDES[va_hex]
            lines[i] = "\t".join(parts)
            if QUESTION_OVERRIDES[va_hex] != en:
                shortened += 1
            continue

        if len(en) <= max_chars:
            continue

        new = en
        # Try item-specific overrides
        for keyword, replacement in ITEM_OVERRIDES.items():
            if keyword in new.lower():
                new = replacement
                break

        # Apply general shortenings
        if len(new) > max_chars:
            for old, repl in SHORTENINGS:
                new = new.replace(old, repl)

        # Trim trailing period if still too long
        while len(new) > max_chars and new.endswith("."):
            new = new[:-1]

        # Last resort: truncate
        if len(new) > max_chars:
            new = new[:max_chars]

        if new != en:
            parts[en_idx] = new
            lines[i] = "\t".join(parts)
            shortened += 1

    clean_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Shortened {shortened} in-place entries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
