#!/usr/bin/env python3
"""
Fix English translations using a local Ollama model with dialog context.

Feeds each line with 2 previous and 2 next lines (JP + current EN) so the
model can fix punctuation, speaker/addressee identity, unnatural expressions,
and Japanese-isms — without re-translating from scratch.

Input:  translation_data/translated_clean.tsv  (ram_va, japanese, english, ...)
Output: translation_data/translated_clean_context.tsv  (same format, fixed english)
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def _root() -> Path:
    return Path(__file__).resolve().parent.parent


DEFAULT_INPUT  = "translation_data/translated_clean.tsv"
DEFAULT_OUTPUT = "translation_data/translated_clean_context.tsv"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
DEFAULT_MODEL = "qwen36-35b-iq2xl"

SYSTEM_PROMPT = """\
You are fixing English translations for "NTR-YNAJ-JPN Mass Recruiting! Beginners Welcome",
a Nintendo DS game based on the source manga/anime. The game is about relationships, band life,
and dramatic dialogue between characters.

Characters:
- The player is a FEMALE character with a custom name (chosen by the player, not fixed).
  She refers to herself with feminine speech (あたし). Always translate her lines as female.
  Do NOT assume her name is Hachi, Misato, or any specific name.
- Nana Osaki: BLAST vocalist, bold personality, uses あたし
- Nobu (Nobuo): BLAST guitarist, casual male speech, uses おれ
- Yasu (Yasushi): BLAST drummer, calm/philosophical, uses おれ or 僕
- Shin: BLAST bassist, young, uses 僕
- Takumi: TRAPNEST bassist, confident, uses おれ
- Ren: TRAPNEST guitarist, quiet/cool, uses おれ
- Reira: TRAPNEST vocalist, gentle/feminine
- Naoki: TRAPNEST drummer, energetic
- Junko: bar owner, warm/casual

Rules:
- Output ONLY the fixed English line. No explanations, no quotes, no commentary.
- Do NOT use "/" as a line break or separator. Output clean continuous English.
- Fix missing punctuation: add periods at sentence ends where missing.
- Fix unnatural Japanese-isms: "please treat me well" → "nice to meet you";
  "please take care of me" → "I look forward to working with you" (context-dependent).
- Fix honorific translation: if someone says「さん」もいらない after using Mr./Ms.,
  translate as 'You don't need to use "Mr." either' (not "San").
- Do NOT confuse speaker with addressee. Use the Japanese pronouns and context lines
  to determine who is speaking and who is being addressed.
- Keep the translation concise — this is for a small DS screen.
- If the current translation is already good, return it EXACTLY unchanged. Do NOT
  rephrase, reword, or "improve" text that is already natural and correct.
  Only change what is genuinely wrong (missing punctuation, wrong speaker, unnatural phrasing).
- Do NOT add or remove [XX] control tokens if present.
- PRESERVE all dynamic placeholders exactly: [NAME], [TIME], [DAYS], [MONEY], [PRICE],
  [INCOME], [PAYMENT], [COUNT], [HOUR], [MIN], [COST], [STR], [VAL].
  These are filled by the game at runtime. Place them naturally in the English sentence.
  Example JP: "ねー[NAME]ちゃん、[DAYS]日後の[TIME]時に..."
  Example EN: "Hey, [NAME], in [DAYS] days at [TIME]..."
"""


# CMD byte → placeholder mapping for dynamic game values
CMD_PLACEHOLDERS = {
    (0x02, 0x01): "[MONEY]",
    (0x02, 0x02): "[INCOME]",
    (0x02, 0x03): "[INCOME]",
    (0x02, 0x04): "[PAYMENT]",
    (0x02, 0x10): "[PRICE]",
    (0x02, 0x11): "[TIME]",
    (0x02, 0x12): "[COUNT]",
    (0x02, 0x13): "[DAYS]",
    (0x03, 0x00): "[STR]",
    (0x03, 0x10): "[HOUR]",
    (0x03, 0x11): "[MIN]",
    (0x03, 0xff): "[COST]",
}
# 0x01 XX is always [NAME], 0x05 XX is always [STR]
CMD_2BYTE_SET = {0x01, 0x02, 0x03, 0x04, 0x05, 0x09, 0x0B}
CMD_1BYTE_SET = {0x06, 0x07, 0x08, 0x0C, 0x0E, 0x0F, 0x0A, 0x0D}


def _preprocess_jp(raw_bytes: bytes, tile_map: dict[str, str]) -> str:
    """Decode JP message bytes, replacing CMD bytes with readable placeholders."""
    decoded = []
    page = 0
    pos = 0
    while pos < len(raw_bytes):
        b = raw_bytes[pos]
        if b == 0x00:
            break  # null terminator — stop
        if b == 0x0A:
            decoded.append(" ")
            pos += 1; continue
        if 0x90 <= b <= 0x9F:
            page = b
            pos += 1; continue
        if b == 0x01 and pos + 1 < len(raw_bytes):
            decoded.append("[NAME]")
            pos += 2; continue
        if b == 0x05 and pos + 1 < len(raw_bytes):
            decoded.append("[STR]")
            pos += 2; continue
        if b in (0x02, 0x03) and pos + 1 < len(raw_bytes):
            param = raw_bytes[pos + 1]
            placeholder = CMD_PLACEHOLDERS.get((b, param), f"[VAL]")
            decoded.append(placeholder)
            pos += 2; continue
        if b in CMD_2BYTE_SET and pos + 1 < len(raw_bytes):
            pos += 2; continue  # skip other 2-byte CMDs silently
        if b in CMD_1BYTE_SET:
            pos += 1; continue  # skip 1-byte CMDs silently
        # Regular glyph
        key = f"{page}.{b}"
        decoded.append(tile_map.get(key, "?"))
        pos += 1
    return "".join(decoded)


def _build_prompt(
    jp_lines: list[str],
    en_lines: list[str],
    current_idx: int,
) -> str:
    parts = []
    labels = []
    for i, (jp, en) in enumerate(zip(jp_lines, en_lines)):
        if i == current_idx:
            labels.append(">>> CURRENT LINE (fix this) <<<")
        elif i < current_idx:
            labels.append(f"[Previous line {current_idx - i}]")
        else:
            labels.append(f"[Next line {i - current_idx}]")

    for i, (jp, en, label) in enumerate(zip(jp_lines, en_lines, labels)):
        parts.append(label)
        parts.append(f"  JP: {jp}")
        parts.append(f"  EN: {en}")
        parts.append("")

    parts.append("Output only the fixed English for the CURRENT LINE:")
    return "\n".join(parts)


def _ollama_chat(
    url: str, model: str, system: str, prompt: str,
    temperature: float, timeout_sec: int, think: bool,
) -> str:
    options: dict = {"temperature": temperature}
    if think:
        options["stop"] = ["<|im_start|>", "<|im_end|>"]
        options["num_ctx"] = 4096
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "stream": False,
        "options": options,
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace") if e.fp else ""
        raise RuntimeError(f"Ollama HTTP {e.code}: {detail[:200]}") from e
    data = json.loads(raw)
    msg = data.get("message", {})
    content = msg.get("content", "")
    thinking = msg.get("thinking", "") or ""
    # Strip <think>...</think> tags from content if model embeds them inline
    # Handle missing </think> too (model sometimes doesn't close the tag)
    import re as _re
    think_match = _re.search(r'<think>(.*?)</think>', content, _re.DOTALL)
    if think_match:
        thinking = think_match.group(1).strip()
        content = content[:think_match.start()] + content[think_match.end():]
    elif '<think>' in content:
        # Unclosed <think> — everything after it is thinking, no real content
        idx = content.index('<think>')
        thinking = content[idx + 7:].strip()
        content = content[:idx]
    content = content.strip().strip('"').strip("'").strip()
    # If content is empty after stripping (all was thinking), return empty
    return content, thinking.strip()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", "-i", default=DEFAULT_INPUT)
    ap.add_argument("--output", "-o", default=DEFAULT_OUTPUT)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--ollama-url", default=DEFAULT_OLLAMA_URL)
    ap.add_argument("--temperature", type=float, default=0.1)
    ap.add_argument("--timeout-sec", type=int, default=120)
    ap.add_argument("--start", type=int, default=0, help="Skip first N rows")
    ap.add_argument("--limit", type=int, default=0, help="Process at most N rows (0=all)")
    ap.add_argument("--enable-thinking", action="store_true")
    ap.add_argument("--log", default="translation_data/fix_translations.log",
                    help="Log file for terminal output")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    root = _root()

    # Tee all output to log file
    log_path = root / args.log if not Path(args.log).is_absolute() else Path(args.log)
    class Tee:
        def __init__(self, *streams):
            self.streams = streams
        def write(self, data):
            for s in self.streams:
                s.write(data)
        def flush(self):
            for s in self.streams:
                s.flush()
    log_f = open(log_path, "a", encoding="utf-8")
    sys.stdout = Tee(sys.stdout, log_f)
    sys.stderr = Tee(sys.stderr, log_f)
    in_path = root / args.input if not Path(args.input).is_absolute() else Path(args.input)
    out_path = root / args.output if not Path(args.output).is_absolute() else Path(args.output)

    lines = in_path.read_text(encoding="utf-8").splitlines()
    hdr = lines[0].split("\t")
    va_idx = hdr.index("ram_va")
    en_idx = hdr.index("english")
    jp_idx = None
    for candidate in ("japanese", "decoded", "original"):
        if candidate in hdr:
            jp_idx = hdr.index(candidate)
            break

    rows = []
    for line in lines[1:]:
        parts = line.split("\t")
        rows.append(parts)

    # Load tile map for decoding JP bytes with placeholders
    enc_tsv = root / "docs" / "user_encoding.tsv"
    tile_map: dict[str, str] = {}
    if enc_tsv.is_file():
        for eline in enc_tsv.read_text(encoding="utf-8").splitlines():
            eparts = eline.split("\t")
            if len(eparts) >= 2 and eparts[0].startswith("0x9"):
                try:
                    pc = eparts[0].split(".")
                    pg = int(pc[0], 16)
                    cl = int(pc[1], 16)
                    ch = eparts[1]
                    if len(ch) == 1:
                        tile_map[f"{pg}.{cl}"] = ch
                except Exception:
                    pass

    # Load raw bytes per VA from ROM for pre-processing JP with placeholders
    rom_path = root / "roms" / "YNAJA4_00.nds"
    nds_data = rom_path.read_bytes() if rom_path.is_file() else b""
    arm9_rom_off = 0x4000

    static_path = root / "translation_data" / "static_strings_clean.tsv"
    va_to_nbytes: dict[str, int] = {}
    jp_decoded_by_va: dict[str, str] = {}
    if static_path.is_file():
        slines = static_path.read_text(encoding="utf-8").splitlines()
        shdr = slines[0].split("\t")
        s_va_i = shdr.index("ram_va")
        s_nb_i = shdr.index("n_bytes")
        s_dec_i = shdr.index("decoded")
        for sline in slines[1:]:
            sp = sline.split("\t")
            if len(sp) > s_dec_i:
                va_to_nbytes[sp[s_va_i]] = int(sp[s_nb_i])
                jp_decoded_by_va[sp[s_va_i]] = sp[s_dec_i]

    # Build parallel JP/EN arrays — JP is pre-processed with placeholders
    all_jp = []
    all_en = []
    for parts in rows:
        va = parts[va_idx] if len(parts) > va_idx else ""
        en = parts[en_idx] if len(parts) > en_idx else ""
        # Try to decode JP from raw bytes (with placeholders)
        nb = va_to_nbytes.get(va, 0)
        if nb > 0 and nds_data:
            va_int = int(va, 16)
            rom_off = va_int - 0x02000000 + arm9_rom_off
            if 0 <= rom_off < len(nds_data) - nb:
                raw = nds_data[rom_off:rom_off + nb]
                jp = _preprocess_jp(raw, tile_map)
            else:
                jp = jp_decoded_by_va.get(va, "")
        else:
            jp = jp_decoded_by_va.get(va, "")
        all_jp.append(jp)
        all_en.append(en)

    total = len(rows)
    start = args.start
    limit = args.limit if args.limit > 0 else total - start

    # Resume from existing output if present — PRESERVE previous fixes
    existing_rows: list[str] | None = None
    if out_path.is_file():
        existing_lines = out_path.read_text(encoding="utf-8").splitlines()
        existing_count = len(existing_lines) - 1  # minus header
        print(f"Resuming from row {existing_count} (existing output has {existing_count} rows)")
        existing_rows = existing_lines[1:]  # save the fixed rows (no header)
        if existing_count > start:
            start = existing_count
    else:
        existing_rows = None

    print(f"Processing rows {start}..{start + limit - 1} of {total}")
    print(f"Model: {args.model}, thinking: {args.enable_thinking}")

    # Write header + already-done rows (from EXISTING OUTPUT, not input)
    out_f = open(out_path, "w", encoding="utf-8")
    out_f.write("\t".join(hdr) + "\n")
    for i in range(start):
        if existing_rows and i < len(existing_rows):
            out_f.write(existing_rows[i].rstrip("\n") + "\n")
        else:
            out_f.write("\t".join(rows[i]) + "\n")
    out_f.flush()

    n_fixed = 0
    n_kept = 0
    n_cached = 0
    n_err = 0
    cache: dict[str, str] = {}
    t0 = time.time()

    for i in range(start, min(start + limit, total)):
        en = all_en[i]
        if not en.strip():
            out_f.write("\t".join(rows[i]) + "\n")
            out_f.flush()
            n_kept += 1
            continue

        # Cache: if we already fixed this exact EN text, reuse the result
        if en in cache:
            rows[i][en_idx] = cache[en]
            out_f.write("\t".join(rows[i]) + "\n")
            out_f.flush()
            n_cached += 1
            if cache[en] != en:
                n_fixed += 1
            else:
                n_kept += 1
            continue

        # Build context window: 2 prev + current + 2 next
        ctx_indices = []
        for d in [-2, -1, 0, 1, 2]:
            idx = i + d
            if 0 <= idx < total and all_en[idx].strip():
                ctx_indices.append(idx)
            elif d != 0:
                continue
            else:
                ctx_indices.append(i)

        jp_ctx = [all_jp[j] for j in ctx_indices]
        en_ctx = [all_en[j] for j in ctx_indices]
        current_pos = ctx_indices.index(i)

        prompt = _build_prompt(jp_ctx, en_ctx, current_pos)

        try:
            fixed = None
            for attempt in range(3):
                result, thinking = _ollama_chat(
                    url=args.ollama_url,
                    model=args.model,
                    system=SYSTEM_PROMPT,
                    prompt=prompt,
                    temperature=args.temperature,
                    timeout_sec=args.timeout_sec,
                    think=args.enable_thinking,
                )
                if args.verbose and thinking:
                    print(f"    THINKING: {thinking[:200]}", flush=True)
                if result:
                    fixed = result
                    break
                print(f"  WARNING row {i}: empty after stripping think tags (attempt {attempt+1}/3)", flush=True)
            if not fixed:
                print(f"  ERROR row {i}: all 3 attempts returned empty, keeping original", flush=True)
                fixed = en
            # Clean up: no line breaks, no leading/trailing whitespace
            fixed = fixed.replace("\n", " ").replace("\r", " ").strip()
            fixed = " ".join(fixed.split())  # collapse whitespace

            if not fixed:
                fixed = en  # fallback to original

            cache[en] = fixed

            if fixed != en:
                n_fixed += 1
            else:
                n_kept += 1

            rows[i][en_idx] = fixed

        except Exception as e:
            n_err += 1
            fixed = en  # keep original on error
            if args.verbose:
                print(f"  ERROR row {i}: {e}", flush=True)

        out_f.write("\t".join(rows[i]) + "\n")
        out_f.flush()

        done = i - start + 1
        if done % 50 == 0 or args.verbose:
            elapsed = time.time() - t0
            rate = done / elapsed if elapsed > 0 else 0
            eta = (min(start + limit, total) - i - 1) / rate if rate > 0 else 0
            print(f"  [{done}/{limit}] fixed={n_fixed} kept={n_kept} cached={n_cached} err={n_err} "
                  f"rate={rate:.1f}/s ETA={eta/60:.0f}m", flush=True)

        if args.verbose:
            va = rows[i][va_idx] if len(rows[i]) > va_idx else "?"
            if fixed != en:
                print(f"  {va} CHANGED:", flush=True)
                print(f"    OLD: {en[:100]}", flush=True)
                print(f"    NEW: {fixed[:100]}", flush=True)

    out_f.close()
    elapsed = time.time() - t0
    print(f"\nDone in {elapsed/60:.1f}m. Fixed: {n_fixed}, Kept: {n_kept}, Errors: {n_err}")
    print(f"Output: {out_path}")


if __name__ == "__main__":
    main()
