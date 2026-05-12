"""Run the full encoding regeneration chain (plan Phase 1 / Phase 4 QC).

Order:
  1. build_encoding_reference.py  (from encoding_inferred + script scan)
  2. build_encoding_full_coverage.py
  3. list_encoding_gaps.py
  4. build_transcription_tool_html.py
  5. validate_encoding_inferred.py

Usage:
  python src/regen_encoding_pipeline.py
  python src/regen_encoding_pipeline.py --skip-validate
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def run(name: str) -> int:
    script = ROOT / "src" / f"{name}.py"
    print(f"--- {name} ---", flush=True)
    r = subprocess.run(
        [str(PY), str(script)], cwd=str(ROOT)
    )
    if r.returncode != 0:
        print(f"FAILED: {name} (exit {r.returncode})")
    return r.returncode


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--skip-validate", action="store_true")
    args = p.parse_args()

    steps = [
        "build_encoding_reference",
        "build_encoding_full_coverage",
        "list_encoding_gaps",
        "build_transcription_tool_html",
    ]
    if not args.skip_validate:
        steps.append("validate_encoding_inferred")

    code = 0
    for s in steps:
        code = run(s) or code

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    stats = ROOT / "translation_data" / "encoding_coverage_stats.md"
    if stats.is_file():
        t = stats.read_text(encoding="utf-8")
        if "**Last pipeline run:**" not in t:
            t = t.replace(
                "# Encoding full-coverage stats (generated)\n",
                f"# Encoding full-coverage stats (generated)\n\n**Last pipeline run:** {stamp} (`regen_encoding_pipeline.py`)\n",
            )
        else:
            t = re.sub(
                r"\*\*Last pipeline run:\*\*[^\n]+",
                f"**Last pipeline run:** {stamp} (`regen_encoding_pipeline.py`)",
                t,
                count=1,
            )
        stats.write_text(t, encoding="utf-8")

    print(f"--- done (exit {code}) ---")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
