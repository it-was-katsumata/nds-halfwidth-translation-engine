"""Add the 22 missing narration table entries to translated_clean.tsv and static_strings_clean.tsv."""
from pathlib import Path

ROOT = Path(r"C:\ds_translation_patch")
STATIC_TSV = ROOT / "translation_data" / "static_strings_clean.tsv"
CLEAN_TSV  = ROOT / "translation_data" / "translated_clean.tsv"

# The 22 missing entries: (va_hex, n_bytes, decoded_jp, english)
MISSING = [
    ("0x02076768", 41, "そして␤ついにライブが始まる…。",
     "And so... the live finally begins..."),
    ("0x02076838", 41, "そして␤ついにライブが始まる…。",
     "And so... the live finally begins..."),
    ("0x02076968", 41, "そして␤今、ライブが始まる…。",
     "And now... the live begins..."),
    ("0x02076a98", 37, "そして␤今、ライブが始まる…。",
     "And now... the live begins..."),
    ("0x0207798c", 125, "©矢沢漫画制作所/集英社 VAP マッドハウス NTV ©2007 Konami Digital Entertainment Co.,Ltd.",
     "Yazawa Manga Production / Shueisha VAP Madhouse NTV 2007 Konami Digital Entertainment"),
    ("0x02077a0c", 14, "",
     ""),
    ("0x02077a1c", 60, "ドラムス␤ヤス␤ベース␤シン",
     "Drums: Yasu / Bass: Shin"),
    ("0x02077a3c", 28, "ベース␤シン",
     "Bass: Shin"),
    ("0x02077a5c", 28, "ギター␤ノブ",
     "Guitar: Nobu"),
    ("0x02077a9c", 61, "ドラムス␤ナオキ␤ベース␤タクミ",
     "Drums: Naoki / Bass: Takumi"),
    ("0x02077abc", 29, "ベース␤タクミ",
     "Bass: Takumi"),
    ("0x02077adc", 62, "ギター␤レン␤ヴォーカル␤レイラ",
     "Guitar: Ren / Vocals: Reira"),
    ("0x02077b1c", 26, "ギター",
     "Guitar"),
    ("0x02077b38", 28, "キーボード",
     "Keyboard"),
    ("0x02077b58", 157, "タンバリン␤ヘアメイク␤スタイリスト␤音楽ライター␤カメラマン",
     "Tambourine / Hair and Makeup / Stylist / Music Writer / Photographer"),
    ("0x02077b78", 125, "ヘアメイク␤スタイリスト␤音楽ライター␤カメラマン",
     "Hair and Makeup / Stylist / Music Writer / Photographer"),
    ("0x02077b98", 93, "スタイリスト␤音楽ライター␤カメラマン",
     "Stylist / Music Writer / Photographer"),
    ("0x02077bd8", 29, "カメラマン",
     "Photographer"),
    ("0x02077bf8", 30, "舞台美術",
     "Stage Art"),
    ("0x02077c18", 1, "", ""),
    ("0x02077c1c", 1, "", ""),
    ("0x02079374", 30, "このままではどうしようもないこと",
     "That things can't go on like this."),
]


def main():
    # Add to static_strings_clean.tsv
    static_lines = STATIC_TSV.read_text(encoding="utf-8").splitlines()
    existing_vas = set()
    for line in static_lines[1:]:
        parts = line.split("\t")
        if parts:
            existing_vas.add(parts[0])

    added_static = 0
    for va_hex, n_bytes, decoded, _ in MISSING:
        if va_hex in existing_vas:
            continue
        # Format: ram_va, rom_off, n_bytes, speaker_id, dup_of_va, n_resolved, n_missing, n_oor, decoded
        rom_off = int(va_hex, 16) - 0x02000000
        static_lines.append(f"{va_hex}\t0x{rom_off:08x}\t{n_bytes}\t\t\t0\t0\t0\t{decoded}")
        added_static += 1

    STATIC_TSV.write_text("\n".join(static_lines) + "\n", encoding="utf-8")
    print(f"Added {added_static} entries to {STATIC_TSV.name}")

    # Add to translated_clean.tsv
    clean_lines = CLEAN_TSV.read_text(encoding="utf-8").splitlines()
    existing_clean = set()
    for line in clean_lines[1:]:
        parts = line.split("\t")
        if parts:
            existing_clean.add(parts[0])

    # Get header to know column count
    hdr = clean_lines[0].split("\t")
    n_cols = len(hdr)
    va_idx = hdr.index("ram_va")
    en_idx = hdr.index("english") if "english" in hdr else n_cols - 1

    added_clean = 0
    for va_hex, n_bytes, decoded, english in MISSING:
        if va_hex in existing_clean or not english:
            continue
        # Build row matching header columns
        row = [""] * n_cols
        row[va_idx] = va_hex
        row[en_idx] = english
        # Fill japanese column if it exists
        if "japanese" in hdr:
            row[hdr.index("japanese")] = decoded
        clean_lines.append("\t".join(row))
        added_clean += 1

    CLEAN_TSV.write_text("\n".join(clean_lines) + "\n", encoding="utf-8")
    print(f"Added {added_clean} entries to {CLEAN_TSV.name}")


if __name__ == "__main__":
    main()
