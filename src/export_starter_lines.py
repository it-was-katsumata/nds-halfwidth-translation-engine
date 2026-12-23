"""Write the lines a new translation starts from (translation_data/starter_lines.tsv).

Most of the script can be translated freely. These lines cannot, so our English for them is
in the repo and populate_script_text.py fills it in:
  name     characters, places, jobs, weekdays: the game reuses them all over
  layout   map info, Schedule, shop prices, pop-up warnings: small boxes, fixed breaks
  item     gift hints, "Sold ...", "Got ...", "New job added": must match the English buttons
  value    a name or number is inserted while the game runs
  email    FROM / SUBJ layout
  intro    the opening scenes (sample_translated_script.tsv), a first playable piece

Also writes starter_allowlist.tsv, the accepted lint findings of those lines, and brings the
sample up to date. Run it after changing one of these lines in translated_script.tsv:
    python src/export_starter_lines.py
"""
from __future__ import annotations

import re
import struct
from pathlib import Path

from audit_text_coverage import BASE, Audit
from relocate_script import ROOT, leading_cmd_list, parse_tsv, text_cmds
from text_rules import (
    ALLOWLIST_TSV_NAME, JOB_SCHEDULE_VAS, LOCATION_BUBBLE_VAS, SCHEDULE_RANGE,
    SHIFT_WARNING_VAS, SHOP_ORDER_RANGE, STAFF_NAMES_RANGE, STARTER_ALLOWLIST_NAME, VALUE_CMDS,
)

DATA = ROOT / "translation_data"
PLACEHOLDER = re.compile(r"\[[A-Z]+\]")
ITEM_JP = re.compile("欲しがって|を.売った…|手に入れた！|が追加されました")
CHARACTER_NAMES = ((0x02066F1C, 0x02066F2C), (0x0206A0F0, 0x0206A220))
WEEKDAYS = (0x02082728, 0x0208275C)
PLACE_TABLE, N_PLACES = 0x02066700, 34          # 0x14 bytes each, name pointer first
JOB_TABLE, N_JOBS = 0x02082218, 54              # 0x18 bytes each, name pointer first


def groups(audit, rows):
    """{row address: group}; a row in several groups gets the first that fits."""
    def word(va):
        return struct.unpack_from("<I", audit.arm, va - BASE)[0]

    def inserts_value(va):
        msg = audit.message(va)
        lead = leading_cmd_list(msg)
        n = sum(map(len, lead))
        return any(c[0] in VALUE_CMDS for c in lead) or any(
            c[0] in VALUE_CMDS for c in text_cmds(msg, n))

    _, sample = parse_tsv(DATA / "sample_translated_script.tsv")
    intro = {int(r["ram_va"], 16) for r in sample}
    names = ({word(PLACE_TABLE + 0x14 * i) for i in range(N_PLACES)}
             | {word(JOB_TABLE + 0x18 * i) for i in range(N_JOBS)})
    out = {}
    for r in rows:
        va, en, jp = int(r["ram_va"], 16), r["english"], r["decoded"].replace("␤", " ")
        key = f"0x{va:08x}"
        if (va in names or any(a <= va < b for a, b in CHARACTER_NAMES)
                or WEEKDAYS[0] <= va < WEEKDAYS[1]):
            out[va] = "name"
        elif en.lstrip("␤ ").startswith(("FROM:", "TO:")):
            out[va] = "email"
        elif (key in LOCATION_BUBBLE_VAS or key in JOB_SCHEDULE_VAS or va in SHIFT_WARNING_VAS
                or SCHEDULE_RANGE[0] <= va < SCHEDULE_RANGE[1]
                or SHOP_ORDER_RANGE[0] <= va < SHOP_ORDER_RANGE[1]
                or (en[:1] == " " and en.strip())):
            out[va] = "layout"
        elif ITEM_JP.search(jp):
            out[va] = "item"
        elif PLACEHOLDER.search(en) or inserts_value(va):
            out[va] = "value"
        elif va in intro:
            out[va] = "intro"
    return out


def write(path: Path, lines: list[str]) -> None:
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))


def main() -> int:
    hdr, rows = parse_tsv(DATA / "translated_script.tsv")
    staff = range(*STAFF_NAMES_RANGE)       # stays Japanese, so it is no starter line
    rows = [r for r in rows if r.get("english", "").strip() or int(r["ram_va"], 16) not in staff]
    blank = [r["ram_va"] for r in rows if not r["english"].strip()]
    if blank:
        print(f"ERROR: {len(blank):,} rows have no English yet; export from a finished script")
        return 1
    chosen = groups(Audit(), rows)
    english = {int(r["ram_va"], 16): r["english"] for r in rows}
    write(DATA / "starter_lines.tsv", ["ram_va\tgroup\tenglish"] + [
        f"0x{va:08x}\t{g}\t{english[va]}" for va, g in sorted(chosen.items())])

    accepted = []
    for ln in (DATA / ALLOWLIST_TSV_NAME).read_text(encoding="utf-8").splitlines():
        if ln.startswith("0x") and int(ln.split("\t")[0], 16) in chosen:
            accepted.append(ln)
    write(DATA / STARTER_ALLOWLIST_NAME, ["ram_va\tcheck\tnote"] + sorted(accepted))

    s_hdr, sample = parse_tsv(DATA / "sample_translated_script.tsv")
    by_va = {r["ram_va"]: r for r in rows}
    kept = [by_va[r["ram_va"]] for r in sample if r["ram_va"] in by_va]
    write(DATA / "sample_translated_script.tsv",
          ["\t".join(s_hdr)] + ["\t".join(r.get(h, "") for h in s_hdr) for r in kept])

    count = {g: list(chosen.values()).count(g) for g in dict.fromkeys(chosen.values())}
    print(f"starter_lines.tsv: {len(chosen):,} of {len(rows):,} lines "
          + ", ".join(f"{g} {n}" for g, n in sorted(count.items())))
    print(f"{STARTER_ALLOWLIST_NAME}: {len(accepted)} accepted findings")
    print(f"sample_translated_script.tsv: {len(kept)} of {len(sample)} lines kept")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
