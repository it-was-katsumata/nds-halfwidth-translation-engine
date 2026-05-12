#!/usr/bin/env python3
"""
Auto-fill translation_sheet CSV/TSV using a local Ollama model.

Designed for this repo's in-place patch workflow:
- Preserves [XX] control tokens from original text.
- Enforces cp932 encodability.
- Enforces max_inplace_bytes constraint when available.

Input format (minimum columns):
- id
- original
- translation (may be empty)

Common optional columns used here:
- file
- offset_hex
- max_inplace_bytes

Output:
- New sheet with updated translation values and MT metadata columns:
  mt_status, mt_notes, mt_model, mt_attempts, mt_cp932_bytes
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import urllib.error
import urllib.request
from pathlib import Path


CONTROL_RE = re.compile(r"\[[0-9A-Fa-f]{2}\]")

DEFAULT_INPUT = "translation_data/translation_sheet.csv"
DEFAULT_OUTPUT = "translation_data/translation_sheet_mt.csv"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
DEFAULT_MODEL = "qwen3-thinking-30b-s"

# Thinking models (e.g. Qwen3 thinking) often have reasoning ON by default in Ollama, which is
# slow for line-by-line translation. We send think=false unless --enable-thinking.
# See: https://docs.ollama.com/capabilities/thinking

GAME_CONTEXT = (
    "This is text from a Nintendo DS game adaptation tied to the a manga/anime-based NDS title "
    "(relationships, music/band life, dramatic dialogue). Keep tone appropriate to that setting; "
    "still output only the English line, not commentary."
)

# Extra rules for lines that mix Japanese, [XX] bridge markers, and ROM-literal ASCII/garbage.
MIXED_LINE_HINTS = (
    "MIXED OR MESSY SOURCE LINES: "
    "Each [XX] is an opaque control-code placeholder from the ROM—copy every [XX] exactly; "
    "do not translate or remove them. "
    "Latin letters, digits, and punctuation (e.g. DD, -6&, |) are often literal bytes from the "
    "game string or mis-decoded junk; preserve those ASCII runs in place unless you are sure they "
    "are meant to be Japanese words in Latin letters. "
    "Half-width katakana (ｶﾅ) should be read for meaning and rendered as normal English words/phrases. "
    "If the line is mostly noise but a few kana/kanji are readable, translate those parts and keep "
    "the rest as-is to satisfy [XX] and length rules. "
    "Do not refuse; give the best-fit English string that still obeys [XX] and CP932 length."
)


def _root() -> Path:
    return Path(__file__).resolve().parent.parent


def _delimiter_for(path: Path) -> str:
    return "\t" if path.suffix.lower() == ".tsv" else ","


def _cp932_len(text: str) -> tuple[int | None, str | None]:
    try:
        return len(text.encode("cp932")), None
    except UnicodeEncodeError as e:
        return None, f"cp932 encode error: {e.reason} @ {e.start}"


def _extract_tokens(text: str) -> list[str]:
    return CONTROL_RE.findall(text)


def _normalize_answer(text: str) -> str:
    out = text.strip()
    # Remove wrapping quotes if model returns a quoted literal.
    if len(out) >= 2 and out[0] == out[-1] and out[0] in ("'", '"'):
        out = out[1:-1].strip()
    # Keep single-line cells stable for CSV.
    out = out.replace("\r\n", " ").replace("\n", " ").strip()
    return out


def _validate_candidate(
    original: str,
    candidate: str,
    max_bytes: int | None,
    require_control_match: bool,
) -> tuple[bool, str, int | None]:
    if not candidate:
        return False, "empty_response", None

    if require_control_match:
        orig_tokens = _extract_tokens(original)
        cand_tokens = _extract_tokens(candidate)
        if cand_tokens != orig_tokens:
            return False, f"control_tokens_mismatch {orig_tokens} != {cand_tokens}", None

    nbytes, err = _cp932_len(candidate)
    if err:
        return False, err, None

    if max_bytes is not None and max_bytes > 0 and nbytes is not None and nbytes > max_bytes:
        return False, f"too_long {nbytes}>{max_bytes}", nbytes

    return True, "ok", nbytes


def _build_prompt(
    *,
    original: str,
    max_bytes: int | None,
    file_path: str,
    offset_hex: str,
    attempt: int,
    prev_reason: str | None,
) -> str:
    constraints = [
        GAME_CONTEXT,
        "Translate Japanese to natural, concise English UI/dialogue for a Nintendo DS game.",
        "Return ONLY the translated text. No explanations, no quotes, no thinking tags.",
        "Preserve every [XX] token exactly and in the same order/count.",
        MIXED_LINE_HINTS,
    ]
    if max_bytes is not None and max_bytes > 0:
        constraints.append(
            f"IMPORTANT: The final text must fit <= {max_bytes} bytes when encoded in CP932/Shift-JIS."
        )
        constraints.append("Prefer shorter wording and abbreviations when needed.")
    if attempt > 1 and prev_reason:
        constraints.append(f"Previous attempt failed because: {prev_reason}. Fix this.")

    meta = []
    if file_path:
        meta.append(f"File: {file_path}")
    if offset_hex:
        meta.append(f"Offset: {offset_hex}")

    return (
        "\n".join(constraints)
        + "\n\n"
        + ("\n".join(meta) + "\n\n" if meta else "")
        + "Source text:\n"
        + original
    )


def _ollama_chat(
    *,
    url: str,
    model: str,
    prompt: str,
    temperature: float,
    timeout_sec: int,
    think: bool,
    num_predict: int | None,
) -> tuple[str, str | None]:
    """
    Returns (message_content, thinking_trace_or_none).
    For thinking models, disable thinking (think=false) unless user enables it — much faster.
    """
    options: dict = {"temperature": temperature}
    if num_predict is not None and num_predict > 0:
        options["num_predict"] = num_predict

    payload: dict = {
        "model": model,
        "stream": False,
        "think": think,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a strict translation engine for game ROM text. "
                    + GAME_CONTEXT
                    + " Obey length and [XX] token rules and mixed-line hints in the user message."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "options": options,
    }
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url=url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace") if e.fp else str(e)
        raise RuntimeError(f"Ollama HTTP {e.code}: {detail}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Ollama connection error: {e}") from e

    data = json.loads(raw)
    msg = data.get("message") or {}
    content = msg.get("content")
    if not isinstance(content, str):
        raise RuntimeError(f"Unexpected Ollama response: {data}")
    thinking = msg.get("thinking")
    thinking_str = thinking if isinstance(thinking, str) and thinking.strip() else None
    return content, thinking_str


def _translate_row(
    row: dict[str, str],
    *,
    url: str,
    model: str,
    max_attempts: int,
    temperature: float,
    timeout_sec: int,
    require_control_match: bool,
    think: bool,
    num_predict: int | None,
    verbose: bool,
    row_label: str,
) -> tuple[str | None, str, int, int | None]:
    original = str(row.get("original", "")).strip()
    if not original:
        return None, "skip_no_original", 0, None

    max_bytes: int | None = None
    mb = str(row.get("max_inplace_bytes", "")).strip()
    if mb:
        try:
            max_bytes = int(mb)
        except ValueError:
            max_bytes = None

    file_path = str(row.get("file", "")).strip()
    offset_hex = str(row.get("offset_hex", "")).strip()

    last_reason = "no_attempt"
    last_bytes: int | None = None
    for attempt in range(1, max_attempts + 1):
        prompt = _build_prompt(
            original=original,
            max_bytes=max_bytes,
            file_path=file_path,
            offset_hex=offset_hex,
            attempt=attempt,
            prev_reason=last_reason if attempt > 1 else None,
        )
        if verbose:
            preview = original.replace("\n", " ")[:200]
            more = "…" if len(original) > 200 else ""
            print(
                f"  [{row_label}] attempt {attempt}/{max_attempts} id={row.get('id', '')!r} "
                f"max_bytes={max_bytes} think={think}\n"
                f"    → sending: {preview}{more}",
                flush=True,
            )
        try:
            raw, thinking_trace = _ollama_chat(
                url=url,
                model=model,
                prompt=prompt,
                temperature=temperature,
                timeout_sec=timeout_sec,
                think=think,
                num_predict=num_predict,
            )
        except Exception as e:
            last_reason = f"ollama_error: {e}"
            if verbose:
                print(f"    ✗ {last_reason}", flush=True)
            continue

        if verbose and thinking_trace:
            tl = len(thinking_trace)
            print(
                f"    ← thinking trace: {tl} chars (disable with default --no-enable-thinking)",
                flush=True,
            )

        candidate = _normalize_answer(raw)
        if verbose:
            cp = candidate.replace("\n", " ")[:160]
            cm = "…" if len(candidate) > 160 else ""
            print(f"    ← reply: {cp}{cm}", flush=True)
        ok, reason, nbytes = _validate_candidate(
            original=original,
            candidate=candidate,
            max_bytes=max_bytes,
            require_control_match=require_control_match,
        )
        last_reason = reason
        last_bytes = nbytes
        if ok:
            return candidate, "ok", attempt, nbytes

    return None, last_reason, max_attempts, last_bytes


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Auto-translate translation_sheet using a local Ollama model."
    )
    p.add_argument("--input", "-i", default=DEFAULT_INPUT, help=f"Input sheet (default: {DEFAULT_INPUT})")
    p.add_argument("--output", "-o", default=DEFAULT_OUTPUT, help=f"Output sheet (default: {DEFAULT_OUTPUT})")
    p.add_argument("--model", default=DEFAULT_MODEL, help=f"Ollama model tag (default: {DEFAULT_MODEL})")
    p.add_argument("--ollama-url", default=DEFAULT_OLLAMA_URL, help=f"Ollama chat URL (default: {DEFAULT_OLLAMA_URL})")
    p.add_argument("--max-attempts", type=int, default=3, help="Retries per row (default: 3)")
    p.add_argument("--temperature", type=float, default=0.1, help="Sampling temperature (default: 0.1)")
    p.add_argument("--timeout-sec", type=int, default=120, help="HTTP timeout per request (default: 120)")
    p.add_argument("--overwrite", action="store_true", help="Overwrite existing non-empty translation values")
    p.add_argument("--start", type=int, default=0, help="Skip first N rows (default: 0)")
    p.add_argument("--limit", type=int, default=0, help="Process at most N rows after --start (0=all)")
    p.add_argument("--no-control-match", action="store_true", help="Allow [XX] token changes (not recommended)")
    p.add_argument(
        "--enable-thinking",
        action="store_true",
        help=(
            "Set Ollama think=true (reasoning on). Much slower on thinking models; "
            "default is think=false for faster line-by-line translation."
        ),
    )
    p.add_argument(
        "--num-predict",
        type=int,
        default=384,
        help="Ollama num_predict cap (default: 384) to limit rambling; set 0 to omit",
    )
    p.add_argument("-v", "--verbose", action="store_true", help="Print each row, prompt preview, and replies")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    root = _root()

    in_path = Path(args.input)
    if not in_path.is_absolute():
        in_path = root / in_path
    out_path = Path(args.output)
    if not out_path.is_absolute():
        out_path = root / out_path

    if not in_path.is_file():
        raise SystemExit(f"Input not found: {in_path}")

    delimiter = _delimiter_for(in_path)
    with in_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        rows = list(reader)
        fieldnames = list(reader.fieldnames or [])

    required = {"id", "original", "translation"}
    if not required.issubset(set(fieldnames)):
        raise SystemExit(
            f"Input missing required columns {sorted(required)}; found {fieldnames}"
        )

    extra_cols = ["mt_status", "mt_notes", "mt_model", "mt_attempts", "mt_cp932_bytes"]
    for c in extra_cols:
        if c not in fieldnames:
            fieldnames.append(c)

    start = max(0, args.start)
    end = len(rows) if args.limit <= 0 else min(len(rows), start + args.limit)

    num_predict: int | None = None if args.num_predict <= 0 else args.num_predict
    think_enabled = bool(args.enable_thinking)

    to_translate = 0
    for idx, row in enumerate(rows):
        if idx < start or idx >= end:
            continue
        existing = str(row.get("translation", "")).strip()
        if existing and not args.overwrite:
            continue
        if not str(row.get("original", "")).strip():
            continue
        to_translate += 1

    print(
        f"[mt] input={in_path}  rows_in_file={len(rows)}  "
        f"window=[{start},{end})  to_translate≈{to_translate}",
        flush=True,
    )
    print(
        f"[mt] model={args.model!r}  think={think_enabled}  "
        f"num_predict={num_predict}  timeout={args.timeout_sec}s  verbose={args.verbose}",
        flush=True,
    )
    if not think_enabled:
        print(
            "[mt] Tip: thinking models default to slow internal reasoning; "
            "we send think=false unless you pass --enable-thinking.",
            flush=True,
        )

    require_control_match = not args.no_control_match
    counts: dict[str, int] = {
        "ok": 0,
        "skip_existing": 0,
        "skip_out_of_range": 0,
        "skip_no_original": 0,
        "failed": 0,
    }

    for idx, row in enumerate(rows):
        if idx < start or idx >= end:
            row["mt_status"] = row.get("mt_status", "") or "skip_out_of_range"
            counts["skip_out_of_range"] += 1
            continue

        existing = str(row.get("translation", "")).strip()
        if existing and not args.overwrite:
            row["mt_status"] = "skip_existing"
            row["mt_notes"] = "translation already present"
            row["mt_model"] = args.model
            row["mt_attempts"] = "0"
            row["mt_cp932_bytes"] = ""
            counts["skip_existing"] += 1
            continue

        batch_total = max(1, end - start)
        row_in_batch = idx - start + 1
        row_label = f"{row_in_batch}/{batch_total}"
        if args.verbose:
            print(
                f"[mt] --- row {row_label} (absolute sheet line {idx + 1}) ---",
                flush=True,
            )

        translated, status, attempts, nbytes = _translate_row(
            row,
            url=args.ollama_url,
            model=args.model,
            max_attempts=max(1, args.max_attempts),
            temperature=args.temperature,
            timeout_sec=max(5, args.timeout_sec),
            require_control_match=require_control_match,
            think=think_enabled,
            num_predict=num_predict,
            verbose=args.verbose,
            row_label=row_label,
        )

        row["mt_model"] = args.model
        row["mt_attempts"] = str(attempts)
        row["mt_cp932_bytes"] = "" if nbytes is None else str(nbytes)

        if translated is not None:
            row["translation"] = translated
            row["mt_status"] = "ok"
            row["mt_notes"] = ""
            counts["ok"] += 1
        else:
            row["mt_status"] = "failed"
            row["mt_notes"] = status
            counts["failed"] += 1
            if status == "skip_no_original":
                counts["skip_no_original"] += 1

        if not args.verbose:
            oid = str(row.get("id", ""))[:12]
            st = row.get("mt_status", "")
            prv = str(row.get("original", "")).replace("\n", " ")[:60]
            pm = "…" if len(str(row.get("original", ""))) > 60 else ""
            print(f"[mt] {row_label} id={oid}… {st} | {prv}{pm}", flush=True)

        if (idx - start + 1) % 25 == 0:
            print(
                f"[mt] progress row={idx+1}/{len(rows)} "
                f"ok={counts['ok']} failed={counts['failed']} skipped={counts['skip_existing']}"
            )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_delim = _delimiter_for(out_path)
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=out_delim, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    print(f"Wrote translated sheet: {out_path}")
    print(
        "Summary: "
        + ", ".join(
            [
                f"ok={counts['ok']}",
                f"failed={counts['failed']}",
                f"skip_existing={counts['skip_existing']}",
                f"skip_out_of_range={counts['skip_out_of_range']}",
            ]
        )
    )


if __name__ == "__main__":
    main()
