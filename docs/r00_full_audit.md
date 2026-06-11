# R00 Full Audit Campaign — tracker

Multi-session completeness + quality audit of ALL R00 graphics (plan:
`~/.claude/plans/buzzing-weaving-hare.md`). Motivated by two near-misses: the market.R00
Back/Open Shop garble (naive block write, caught only in-game) and the 2026-06-10 palette
audit (`first_ancl_pal` previews lied). Goals: (a) find anything never translated,
(b) find any shipped EN render that is offline-bad.

**Rules every session:** group's OWN ANCL palette, never `first_ancl_pal`; sweep is
LOG-ONLY (fixes happen in the fix wave, Session 6); NO emulator until the final boot
(layout checks = static tile analysis + Ghidra); commit tracker + ledger updates each
session as it-was-katsumata, never push, never stage `tools/_*`.

## Session checklist
- [x] S1 — tooling + coverage map (2026-06-10): `tools/_audit_sweep.py` (proven on st2 +
      market), `tools/_tsv_text_qa.py` (23 TSVs / 1,853 rows: ZERO real flags — only LONG
      advisories on endsel narration + mg4 instructions, both have verified wrap logic),
      `tools/_r00_table_finder.py` (found all 6 untouched-file tables, sanity-checked
      against st2/mg_rslt), `tools/_untouched_scan.py` (classification below).
- [ ] S2 — untouched-file triage (user-in-loop): compound-container probe
      (sn_bg/chara/Flash_data/logo sub-format), sample atlases, JP-text triage table.
- [ ] S3 — quality sweep batch A (system/small): title st1 st2 st3 schedule market mg_sel
      option album sound(back) item_list note_chr map(ch5) osyare. Extra rigor: static
      layout analysis for mg_sel ch1 Back/Play + st1 labels (naive-method class).
- [ ] S4 — quality sweep batch B (bulk templates): shop loc_com job note st0 sound map(64t)
      + programmatic qa_button_render.measure() batch over every translated chunk.
- [ ] S5 — quality sweep batch C (minigame/end): mg1(96t) mg1_48+mg0_128 reverts
      (byte-identical assert) mg0 mg4 mg_rslt endsel scenario_chr.
- [ ] S6 — fix wave (work findings register by severity; gates: qa floor + button-critic).
- [ ] S7 — final rebuild + testing-checklist update + user single-boot pass.

## Coverage map (32 R00 files)

### Touched by the patcher (25)
| file | table / entries | sweep batch | sweep status |
|---|---|---|---|
| bmp/title.R00 | 0x02079648 / 4 | A | |
| bmp/st0.R00 | 0x020E40F0 / 26 | B | |
| bmp/st1.R00 | 0x020E8CA0 / 3 | A (naive-method rigor) | |
| bmp/st2.R00 | 0x020E8F70 / 5 | A | S1 smoke: 2 ANCG, ch1 changed, ch3 identical (big sheet — eyeball in S3) |
| bmp/st3.R00 | 0x020E97E4 / 63 | A | |
| bmp/schedule.R00 | 0x0207FDC8 / 6 | A | |
| bmp/market.R00 | 0x020E9310 / 6 | A | S1 smoke: ch4 changed (Back/Open Shop, in-game ✓); ch2 identical = known deferred Money/Month JP |
| bmp/mg_sel.R00 | 0x02079D94 / 3 | A (naive-method rigor) | |
| bmp/item_list.R00 | 0x0208078C / 230 | A | |
| bmp/osyare.R00 | 0x020E6094 / 1396 | A | |
| bmp/scenario_chr.R00 | 0x02067224 / 614 | C | |
| bmp/loc_com.R00 | 0x020DE024 / 111 | B | |
| bmp/shop.R00 | 0x020810DC / 231 | B | |
| bmp/job.R00 | 0x02081E40 / 123 | B | |
| bmp/note.R00 | 0x0207E99C / 25 | B | |
| bmp/note_chr.R00 | 0x0207EAC8 / 12 | A | |
| bmp/sound.R00 | 0x02079F74 / 32 | A(back)+B(labels) | |
| bmp/map.R00 | 0x02066580 / 48 | A(ch5)+B(64t) | |
| bmp/mg0.R00 | 0x02064DA4 / 19 | C | |
| bmp/mg1.R00 | 0x020E0434 / 606 | C | |
| bmp/mg4.R00 | 0x020EB244 / 110 | C | |
| bmp/endsel.R00 | 0x020EBB9C / 69 | C | |
| bmp/mg_rslt.R00 | 0x020EAB50 / 37 | C | |
| bmp/option.R00 | 0x02079C18 / 3 | A | |
| bmp/album.R00 | 0x020799F8 / 63 | A | |

Known deferred items (re-ratify in S7, do not re-investigate): market ch2 所持金 Money +
ヶ月目 Month, schedule moods, st3 profiles, title block 7 (shared UI sheet), osyare
runtime-font katakana (ARM9 class), mg_rslt ch2 (reverted-JP, layout unconfirmed).

### Never touched (7) — tables discovered S1 (`tools/_r00_table_finder.py`)
| file | size | table / entries | S1 classification | triage (S2) |
|---|---|---|---|---|
| bmp/sn_bg.R00 | 4,184,622 | 0x0207419C / 126 | 126× compound bin (0x03000000 container) | needs sub-format probe |
| bmp/chara.R00 | 1,400,825 | 0x02073008 / 207 | 207× compound bin (mostly 0x04000002) | needs sub-format probe |
| bmp/item.R00 | 1,120,658 | 0x0207A358 / 673 | 224 items × (ANCG 64t icon + ANCG 384t art + ANCL 16p) | likely pure art; sample-render |
| bmp/Flash_data.R00 | 1,044,162 | 0x020EB618 / 99 | 99× compound bin (0x04000002 / 0x012001xx) | needs sub-format probe |
| bmp/logo.R00 | 1,395 | (no table; whole file = one LZSS compound 0x03) | splash logo? | render |
| bmp/touch.R00 | 2,148 | 0x020EB960 / 3 | 1× ANCG 80t + ANCL 2p + 1 bin | render (tiny) |
| bmp/mg3.R00 | 126,956 | 0x020EA17C / 251 | 123× (ANCG 64t + ANCL 1p) + ANCG 454t + ANCG 966t | intentional skip per ledger — confirm by sample |

## Findings register
Format: `FIND-NNN | file/chunk | severity (BAD-render / untranslated-JP / text-QA /
cosmetic) | evidence | proposed fix`

(none yet — sweeps start S3; S1 TSV sweep produced zero real findings)

## Tooling (all gitignored under tools/_)
- `_audit_sweep.py` — universal orig-vs-v4 chunk sweep: own-ANCL palette resolution
  (nearest following, else preceding), layout via patcher `_tile_layout` + overrides
  (endsel 128t card) + 16-wide grid fallback for big sheets, paginated to
  `qa/audit_sweep/<stem>/`, prints changed/identical/other stats. Run:
  `venv\Scripts\python.exe tools\_audit_sweep.py <stem...>|--all`
- `_tsv_text_qa.py` — JP-in-EN / empty / banned-spelling / fullwidth / LONG sweep over
  all `translation_data/*_labels.tsv`.
- `_r00_table_finder.py` — ARM9 (offset,size)-pair array scanner; full-coverage +
  chunk-0-decode validation; sanity-checked against known tables.
- `_untouched_scan.py` — chunk-kind histogram for the 7 untouched files.
- Gates for the fix wave (unmodified): `tools/qa_button_render.py` + button-critic.

## Log (newest first)
- **2026-06-10 S1:** tracker created. Tools built + proven (st2/market smoke). TSV sweep
  clean (1,853 rows). Untouched-file tables found (6/6 + logo single-blob) and classified;
  compound-container sub-format identified as the S2 unlock for sn_bg/chara/Flash_data/logo.
  No findings registered.
