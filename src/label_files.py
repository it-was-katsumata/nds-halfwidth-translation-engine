"""Reading the label files (translation_data/*_labels.tsv), and small text helpers."""
from __future__ import annotations

import csv
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "translation_data"


def read_tsv(name: str) -> list[dict[str, str]]:
    """The rows as dicts. Plain tab-separated text: a quote mark is a letter like any other."""
    with open(DATA_DIR / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def ordinal(n: int) -> str:
    """The letters behind a number: 1 -> st, 2 -> nd, 11 -> th."""
    return "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
