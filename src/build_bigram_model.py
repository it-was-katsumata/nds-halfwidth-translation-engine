"""Build a bigram frequency model from known-good game text.

Uses the raw ROM bytes at VAs from translated_clean.tsv (confirmed game text)
to build a byte-pair frequency distribution. Then scores candidate text
segments against this model to distinguish real text from data/noise.

Also converts user_encoding.tsv to Cartographer-compatible .tbl format.

Outputs:
  translation_data/bigram_model.bin    — serialized frequency model
  translation_data/encoding.tbl        — Cartographer .tbl table file
  translation_data/scored_candidates.tsv — v3 entries scored by bigram confidence
"""
from __future__ import annotations

import io
import json
import math
import struct
import sys
from collections import Counter
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def _find_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "roms" / "YNAJA4_00.nds").is_file():
            return p
    return start


ROOT = _find_root(Path(__file__).resolve().parents[1])
ROM_PATH      = ROOT / "roms" / "YNAJA4_00.nds"
ENC_TSV       = ROOT / "docs" / "user_encoding.tsv"
TRANSLATED    = ROOT / "translation_data" / "translated_clean_unified.tsv"
V3_TSV        = ROOT / "translation_data" / "static_strings_all_v3.tsv"
OUT_TBL       = ROOT / "translation_data" / "encoding.tbl"
OUT_MODEL     = ROOT / "translation_data" / "bigram_model.json"
OUT_SCORED    = ROOT / "translation_data" / "scored_candidates.tsv"

ARM9_ROM_OFF  = 0x4000
ARM9_RAM_BASE = 0x02000000
REGION_START  = 0x020658A0
REGION_END    = 0x020EADF9


def build_tbl_file() -> None:
    """Convert user_encoding.tsv to .tbl format for Cartographer/CrystalTile2."""
    lines: list[str] = []
    skip_markers = {"[noise]", "[unused]", "[pad/noise]", "[empty space]", "[empty]"}

    for ln in ENC_TSV.read_text(encoding="utf-8").splitlines():
        if not ln.strip() or ln.startswith("#"):
            continue
        parts = ln.split("\t")
        if len(parts) < 2 or not parts[0].startswith("0x"):
            continue

        code = parts[0].strip().lower()
        raw_char = parts[1].rstrip("\r\n")

        # Clean up annotations
        char = raw_char.strip()
        if not char or char in skip_markers:
            continue
        # Strip state/alternate annotations
        for sep in (" / ", " [", " or "):
            idx = char.find(sep)
            if idx > 0:
                char = char[:idx].strip()
                break

        if "." in code:
            # Two-byte: 0x90.0x3f → 903F
            page, cell = code.split(".")
            hex_key = page[2:].upper() + cell[2:].upper()
        else:
            # Single-byte: 0x10 → 10
            hex_key = code[2:].upper()

        lines.append(f"{hex_key}={char}")

    # Add special entries
    lines.append("0A=\\n")
    lines.append("00=\\0")

    OUT_TBL.write_text("\n".join(sorted(lines)) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_TBL} ({len(lines)} entries)")


def build_bigram_model(arm9: bytes) -> dict[str, float]:
    """Build byte-pair frequency model from known-good translated text."""
    bigram_counts: Counter[tuple[int, int]] = Counter()
    total_bigrams = 0
    n_messages = 0

    for ln in TRANSLATED.read_text(encoding="utf-8").splitlines()[1:]:
        parts = ln.split("\t")
        if len(parts) < 9 or not parts[8].strip():
            continue
        try:
            va = int(parts[0], 16)
        except ValueError:
            continue
        if va < REGION_START or va >= REGION_END:
            continue
        n_bytes = int(parts[2])
        off = va - ARM9_RAM_BASE
        if off + n_bytes > len(arm9):
            continue

        msg_bytes = arm9[off:off + n_bytes]
        for i in range(len(msg_bytes) - 1):
            if msg_bytes[i] == 0x00:
                break
            bigram_counts[(msg_bytes[i], msg_bytes[i + 1])] += 1
            total_bigrams += 1
        n_messages += 1

    # Normalize to probabilities with Laplace smoothing
    vocab_size = 256 * 256
    model: dict[str, float] = {}
    for (b1, b2), count in bigram_counts.items():
        key = f"{b1:02x}{b2:02x}"
        model[key] = (count + 1) / (total_bigrams + vocab_size)

    # Store the default (unseen bigram) probability
    model["_default"] = 1.0 / (total_bigrams + vocab_size)
    model["_total_bigrams"] = float(total_bigrams)
    model["_n_messages"] = float(n_messages)

    print(f"Bigram model: {n_messages:,} messages, {total_bigrams:,} bigrams, "
          f"{len(bigram_counts):,} unique pairs")
    return model


def score_segment(data: bytes, start: int, end: int,
                  model: dict[str, float]) -> float:
    """Score a byte segment against the bigram model.

    Returns log-likelihood per bigram (higher = more text-like).
    Typical scores:
      Real text:  -6 to -9
      Data/noise: -11 to -15+
    """
    default_prob = model.get("_default", 1e-10)
    n = 0
    log_sum = 0.0
    for i in range(start, min(end - 1, start + 100)):
        b1, b2 = data[i], data[i + 1]
        if b1 == 0x00:
            break
        key = f"{b1:02x}{b2:02x}"
        prob = model.get(key, default_prob)
        log_sum += math.log(prob)
        n += 1
    if n == 0:
        return -20.0
    return log_sum / n


def score_v3_entries(arm9: bytes, model: dict[str, float]) -> None:
    """Score every v3 entry and write results."""
    if not V3_TSV.is_file():
        print(f"No {V3_TSV} found, skipping scoring")
        return

    lines = V3_TSV.read_text(encoding="utf-8").splitlines()
    header = lines[0] + "\tbigram_score"
    out_lines = [header]

    scores_by_bucket: dict[str, list[float]] = {
        "translated": [], "untranslated": []
    }

    # Load existing translations for comparison
    translated_vas: set[str] = set()
    for ln in TRANSLATED.read_text(encoding="utf-8").splitlines()[1:]:
        parts = ln.split("\t")
        if len(parts) >= 9 and parts[8].strip():
            translated_vas.add(parts[0])

    for ln in lines[1:]:
        parts = ln.split("\t")
        if len(parts) < 9:
            out_lines.append(ln + "\t")
            continue

        va_str = parts[0]
        try:
            va = int(va_str, 16)
        except ValueError:
            out_lines.append(ln + "\t")
            continue

        n_bytes = int(parts[2])
        off = va - ARM9_RAM_BASE
        if off + n_bytes > len(arm9) or off < 0:
            out_lines.append(ln + "\t-99")
            continue

        score = score_segment(arm9, off, off + n_bytes, model)
        out_lines.append(f"{ln}\t{score:.2f}")

        if not parts[4]:  # unique (no dup_of)
            bucket = "translated" if va_str in translated_vas else "untranslated"
            scores_by_bucket[bucket].append(score)

    OUT_SCORED.write_text("\n".join(out_lines) + "\n", encoding="utf-8")

    # Print score distribution
    for bucket, scores in scores_by_bucket.items():
        if not scores:
            continue
        scores.sort()
        n = len(scores)
        p10 = scores[n // 10] if n >= 10 else scores[0]
        p25 = scores[n // 4]
        p50 = scores[n // 2]
        p75 = scores[3 * n // 4]
        p90 = scores[9 * n // 10] if n >= 10 else scores[-1]
        print(f"  {bucket:>14}: n={n:>5}  "
              f"p10={p10:.1f}  p25={p25:.1f}  median={p50:.1f}  "
              f"p75={p75:.1f}  p90={p90:.1f}")


def main() -> int:
    nds = ROM_PATH.read_bytes()
    arm9_size = struct.unpack_from("<I", nds, 0x2C)[0]
    arm9 = nds[ARM9_ROM_OFF:ARM9_ROM_OFF + arm9_size]

    # 1. Build .tbl file
    print("=== Building .tbl file ===")
    build_tbl_file()

    # 2. Build bigram model
    print("\n=== Building bigram frequency model ===")
    model = build_bigram_model(arm9)
    OUT_MODEL.write_text(json.dumps(model), encoding="utf-8")
    print(f"Wrote {OUT_MODEL}")

    # 3. Score v3 entries
    print("\n=== Scoring v3 entries ===")
    score_v3_entries(arm9, model)
    print(f"Wrote {OUT_SCORED}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
