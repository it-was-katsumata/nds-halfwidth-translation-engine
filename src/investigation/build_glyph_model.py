"""Build a glyph-level trigram model from known-good game text.

Instead of scoring raw byte pairs (which conflates encoding structure with
content), this model operates on DECODED TOKENS — glyph IDs, CMD opcodes,
newlines, and page-select events. This captures both Japanese linguistic
patterns and structural encoding patterns.

Token types produced by script_decoder.decode_bytes():
  r:XX      — single-byte glyph (cell XX from default page 0x90)
  g:XXYY    — two-byte glyph (page XX, cell YY)
  g_lead:XX — page-select without following cell (page setup)
  CMD_XX    — control byte (name insert, formatting, etc.)
  LF        — newline (0x0A or 0x0D)

Outputs:
  translation_data/glyph_trigram_model.json — trigram frequency model
  translation_data/scored_v6.tsv            — v6 entries scored by glyph model
"""
from __future__ import annotations

import io
import json
import math
import struct
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # src/
from script_decoder import decode_bytes, load_encoding  # noqa: E402

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def _find_root(start: Path) -> Path:
    for p in [start] + list(start.parents):
        if (p / "roms" / "YNAJA4_00.nds").is_file():
            return p
    return start


ROOT = _find_root(Path(__file__).resolve().parents[2])
ROM_PATH      = ROOT / "roms" / "YNAJA4_00.nds"
ENC_TSV       = ROOT / "docs" / "user_encoding.tsv"
TRANSLATED    = ROOT / "translation_data" / "translated_script.tsv"
V3_TSV        = ROOT / "translation_data" / "static_strings_all_v3.tsv"
OUT_MODEL     = ROOT / "translation_data" / "glyph_trigram_model.json"
OUT_SCORED    = ROOT / "translation_data" / "scored_v6.tsv"

ARM9_ROM_OFF  = 0x4000
ARM9_RAM_BASE = 0x02000000
REGION_START  = 0x020658A0
REGION_END    = 0x020EADF9


def tokenize_segment(arm9: bytes, off: int, n_bytes: int,
                     primary, alternates, states) -> list[str]:
    """Decode a byte segment to a token stream."""
    end = off + n_bytes
    # Find actual end (null terminator)
    for i in range(off, min(end, len(arm9))):
        if arm9[i] == 0x00:
            end = i
            break
    if end <= off:
        return []
    dec = decode_bytes(arm9, off, end, primary, alternates, states)
    # Add boundary tokens for better trigram context
    return ["<START>"] + dec.tokens + ["<END>"]


def build_trigram_model(arm9: bytes, primary, alternates, states
                        ) -> dict[str, float]:
    """Build token-level trigram model from confirmed translations."""
    trigram_counts: Counter[tuple[str, str, str]] = Counter()
    bigram_counts: Counter[tuple[str, str]] = Counter()
    total_trigrams = 0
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

        tokens = tokenize_segment(arm9, off, n_bytes, primary, alternates, states)
        if len(tokens) < 3:
            continue

        # Count trigrams
        for i in range(len(tokens) - 2):
            trigram_counts[(tokens[i], tokens[i+1], tokens[i+2])] += 1
            total_trigrams += 1
        # Count bigrams (for backoff)
        for i in range(len(tokens) - 1):
            bigram_counts[(tokens[i], tokens[i+1])] += 1
            total_bigrams += 1
        n_messages += 1

    # Build model with backoff: P(c|a,b) = λ₁·P_tri(c|a,b) + λ₂·P_bi(c|b) + λ₃·P_uni
    # For simplicity, store log-probabilities with Laplace smoothing
    vocab = set()
    for (a, b, c) in trigram_counts:
        vocab.update([a, b, c])
    for (a, b) in bigram_counts:
        vocab.update([a, b])
    V = max(len(vocab), 1)

    model = {
        "_type": "trigram",
        "_total_trigrams": total_trigrams,
        "_total_bigrams": total_bigrams,
        "_n_messages": n_messages,
        "_vocab_size": V,
    }

    # Store trigrams
    for (a, b, c), count in trigram_counts.items():
        key = f"3|{a}|{b}|{c}"
        model[key] = count

    # Store bigrams
    for (a, b), count in bigram_counts.items():
        key = f"2|{a}|{b}"
        model[key] = count

    print(f"Glyph trigram model: {n_messages:,} messages, "
          f"{total_trigrams:,} trigrams, {total_bigrams:,} bigrams, "
          f"vocab={V}")
    return model


def score_tokens(tokens: list[str], model: dict[str, float]) -> float:
    """Score a token sequence against the trigram model.

    Uses interpolated backoff: trigram → bigram → uniform.
    Returns average log-probability per token (higher = more text-like).
    """
    V = model.get("_vocab_size", 1000)
    total_bi = model.get("_total_bigrams", 1)
    lambda1 = 0.6   # trigram weight
    lambda2 = 0.3   # bigram weight
    lambda3 = 0.1   # uniform weight
    uniform = 1.0 / V

    if len(tokens) < 3:
        return -20.0

    log_sum = 0.0
    n = 0
    for i in range(2, len(tokens)):
        a, b, c = tokens[i-2], tokens[i-1], tokens[i]

        # Trigram probability
        tri_key = f"3|{a}|{b}|{c}"
        bi_context_key = f"2|{a}|{b}"
        tri_count = model.get(tri_key, 0)
        bi_context = model.get(bi_context_key, 0)
        p_tri = (tri_count + 1) / (bi_context + V) if bi_context > 0 else uniform

        # Bigram probability
        bi_key = f"2|{b}|{c}"
        bi_count = model.get(bi_key, 0)
        p_bi = (bi_count + 1) / (total_bi + V)

        # Interpolated probability
        p = lambda1 * p_tri + lambda2 * p_bi + lambda3 * uniform
        log_sum += math.log(max(p, 1e-20))
        n += 1

    return log_sum / max(n, 1)


def score_v6_entries(arm9: bytes, model: dict[str, float],
                     primary, alternates, enc_states) -> None:
    """Score every v6 entry and write results."""
    if not V3_TSV.is_file():
        print(f"No {V3_TSV} found, skipping scoring")
        return

    lines = V3_TSV.read_text(encoding="utf-8").splitlines()
    header = lines[0] + "\tglyph_score"
    out_lines = [header]

    translated_vas: set[str] = set()
    for ln in TRANSLATED.read_text(encoding="utf-8").splitlines()[1:]:
        parts = ln.split("\t")
        if len(parts) >= 9 and parts[8].strip():
            translated_vas.add(parts[0])

    scores_confirmed = []
    scores_new = []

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
            out_lines.append(f"{ln}\t-99")
            continue

        tokens = tokenize_segment(arm9, off, n_bytes, primary, alternates, enc_states)
        score = score_tokens(tokens, model)
        out_lines.append(f"{ln}\t{score:.2f}")

        if not parts[4]:  # unique
            if va_str in translated_vas:
                scores_confirmed.append(score)
            else:
                scores_new.append(score)

    OUT_SCORED.write_text("\n".join(out_lines) + "\n", encoding="utf-8")

    for label, scores in [("confirmed", scores_confirmed), ("new/unconfirmed", scores_new)]:
        if not scores:
            continue
        scores.sort()
        n = len(scores)
        p10 = scores[n // 10] if n >= 10 else scores[0]
        p25 = scores[n // 4]
        p50 = scores[n // 2]
        p75 = scores[3 * n // 4]
        p90 = scores[9 * n // 10] if n >= 10 else scores[-1]
        print(f"  {label:>16}: n={n:>5}  "
              f"p10={p10:.1f}  p25={p25:.1f}  median={p50:.1f}  "
              f"p75={p75:.1f}  p90={p90:.1f}")


def main() -> int:
    nds = ROM_PATH.read_bytes()
    arm9_size = struct.unpack_from("<I", nds, 0x2C)[0]
    arm9 = nds[ARM9_ROM_OFF:ARM9_ROM_OFF + arm9_size]

    primary, alternates, enc_states = load_encoding(ENC_TSV)
    print(f"Encoding: {len(primary)} mappings")

    # Build trigram model
    print("\n=== Building glyph-level trigram model ===")
    model = build_trigram_model(arm9, primary, alternates, enc_states)
    OUT_MODEL.write_text(json.dumps(model), encoding="utf-8")
    print(f"Wrote {OUT_MODEL}")

    # Score v6 entries
    print("\n=== Scoring v6 entries ===")
    score_v6_entries(arm9, model, primary, alternates, enc_states)
    print(f"Wrote {OUT_SCORED}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
