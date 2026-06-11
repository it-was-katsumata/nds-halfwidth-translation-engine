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
- [x] S2 — untouched-file triage (2026-06-10): compound formats cracked enough to render —
      type4 (chara 128×192 pal@0x20 pix@0x220; Flash_data fullscreen, pixels=last dsize bytes,
      pal 512B before) and type3 (tiled 8bpp, pal@20, start auto-picked by smoothness; no
      tilemap assembly needed for glyph-spotting). Atlases in qa/audit_sweep/<stem>/triage_*.
      Triage table below; FIND-001/002 registered. Caveats (all LOW): item renders dark
      (palette-variant pick), Flash_data type3/0x2001 anim cells unrendered, logo tiny grid
      inconclusive.
- [x] S3 — quality sweep batch A (2026-06-10): all 14 files swept (sweep tool upgraded to
      diff+render RAW chunks — album ch0 / option ch1 were invisible to the ANCG-only diff).
      PASS: title (menu + Back clean), st2 ch1, schedule (ch4 Back/OK; ch1 = known-deferred
      moods), market, option ch1 (Cancel/Save), album ch0 (Back), sound (untouched chunks
      are NATIVE EN "Now Playing"/"melody NN" — the 25-skip is correct), st3 (changed =
      hardware-verified dialogs/sysmenu; identical ch9-25 = face icons, no text), item_list
      (224 identical chunks = 32t item icons, no text), map (labels clean; ch3 = deferred
      Month sheet), note_chr Back, osyare (259 identical = clothing thumbnails). mg_sel +
      st1: fallback-grid render inconclusive for layout, but BOTH have explicit user
      in-game confirmation (2026-06-10: "character-creation labels are fine. Extras is
      also fine") — naive-method risk accepted on that evidence. NEW: FIND-003, FIND-004.
- [x] S4 — quality sweep batch B (2026-06-10): shop/loc_com/job/note/st0 swept (sound +
      map already covered in batch A). **Method note:** the planned per-chunk
      qa_button_render gate is NOT applicable to OLD-template groups — it false-fails by
      construction (408/408, incl. st0's 19 user-approved-perfect chunks) because
      body_preserved/no_overflow assume surgical edits while these groups are whole-template
      replacements (tools/_gate_batch.py kept for surgical-render groups). Verdict instrument
      = orig-vs-v4 eyeball under correct palettes: shop/job/note/loc_com/st0 labels all clean
      and style-consistent (the interior oval decorations are legit template furniture
      matching the originals). shop identical ch151-168 = the 18 native-EN CD labels ✓.
      Notes: shop ch1 = same untranslated money/month furniture sheet as market ch2
      (known-deferred class, now spanning market/shop/map); loc_com ch1 has residual JP
      tiles beyond the patched Back (screens user-confirmed in-game — likely unused states,
      LOW).
- [x] S5 — quality sweep batch C (2026-06-10): all swept. REVERTS VERIFIED byte-identical
      (mg0_128 ch11/13/15/17, mg1_48 ch6-15, mg_rslt ch2). Labels clean: mg1 96t sample,
      scenario_chr sample, mg0 cards/sevens, mg4 banners, endsel both (the palette-pass
      renders stand). Big-sheet checks: mg0 ch1 = card deck art ✓, mg4 ch0/ch2 = game
      art (+native "miss") ✓, endsel ch0 = small art ✓. NEW: FIND-005 (mg_rslt result
      title cards 成功/時間切れ untranslated — biggest find of the campaign), FIND-006
      (mg1 ch1 board sheet JP message text).
- [ ] S6 — fix wave: **BLOCKED on user ratification** — zero BAD-render findings exist;
      every FIND is an untranslated-JP scope decision (translate / leave / defer) that is
      the user's call per the campaign rules. Once ratified: fixes use index-faithful
      method + qa floor + button-critic.
      **S6-prep done (2026-06-10, no emulator needed):**
      - FIND-005 LAYOUTS VERIFIED by render coherence (tools/_mgrslt_titlecard_probe.py →
        qa/audit_sweep/mg_rslt/titlecard_layouts.png): ch2 失敗 = standard 2×(8×8) 128×64,
        ch4 時間切れ = standard 4×(8×8) 256×64, ch0 成功 = two 8×8 kanji sprites + 80t gold
        bonus strip. The "unconfirmed layout" blocker that reverted ch2 is RESOLVED — all
        three title cards are translate-ready.
      - FIND-004 usage CONFIRMED on-screen: C:/BizHawk-mcp/dumps/v_nameinput.png shows
        苗字を入力してください live on the name-input screen (st2 ch3 sheet).
      - FIND-003 usage CONFIRMED: nana_profile.png shows JP page furniture (name header,
        ページ counter; bio prose may be script-side, out of graphics scope).
      - FIND-006 usage CONFIRMED: sevens_live.png shows the JP opponent plates
        (レイラ/シン/淳子 + のこり/パス counters) on the live Sevens board.
- [~] S7 — v4 REBUILT 2026-06-10 (40,031,944 B, close→patch→reload done) including the
      FIND-005 title cards. Remaining: the user's single-boot pass. During that boot,
      capture BG-layer dumps on three screens to unlock the parked finds (the game's own
      tilemaps give the arrangement the type-3 container hides): name-input screen
      (FIND-004), notebook Character-Info profile page (FIND-003), Sevens board
      (FIND-006). Fixes then land offline + one final rebuild.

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

### Never touched (7) — tables discovered S1, triaged S2
| file | size | table / entries | content (S2 triage) | verdict (user to ratify) |
|---|---|---|---|---|
| bmp/sn_bg.R00 | 4,184,622 | 0x0207419C / 126 | scenario backgrounds (stages, rooms, street, magazine collage) | **FIND-001**: in-world JP signage/print in several (ch12 magazine paragraphs + BLACK STONES wall, ch66 storefronts, ch102 info-board). Recommend LEAVE-AS-IS (baked flavor art) |
| bmp/chara.R00 | 1,400,825 | 0x02073008 / 207 | chibi character sprites 128×192 (+small cells) | no text — NO ACTION |
| bmp/item.R00 | 1,120,658 | 0x0207A358 / 673 | 224 items × (64t icon + 384t art + ANCL 16p) | no text expected; sample renders dark (palette variant) — NO ACTION, optional pal-sweep re-render |
| bmp/Flash_data.R00 | 1,044,162 | 0x020EB618 / 99 | fullscreen cutscene stills + full-body character art (type4); type3/0x2001 anim cells unrendered | no text in rendered art — NO ACTION |
| bmp/logo.R00 | 1,395 | (single LZSS type3 blob) | tiny; grid render shows no readable text | LOW — leave |
| bmp/touch.R00 | 2,148 | 0x020EB960 / 3 | one 80t graphic, no glyphs | NO ACTION |
| bmp/mg3.R00 | 126,956 | 0x020EA17C / 251 | 123 onomatopoeia icon pairs (skip stands) + 2 big UI sheets | **FIND-002**: ch3 (966t) has JP strings + digit sets + "HIT?!"; ch1 (454t) already EN (TIME/miss). Candidate translate — user call |

## Findings register
Format: `FIND-NNN | file/chunk | severity (BAD-render / untranslated-JP / text-QA /
cosmetic) | evidence | proposed fix`

- FIND-001 | sn_bg.R00 ch12 (+ch66/ch102 signage class) | untranslated-JP (baked into
  background art: magazine paragraphs, storefront signs, info board) |
  qa/audit_sweep/sn_bg/triage_p000/p003/p005.png | recommend LEAVE-AS-IS (in-world flavor
  art; translating baked BG print = large art effort, atypical for fan patches) — user call
- FIND-002 | mg3.R00 ch3 (966t big UI sheet) | untranslated-JP (minigame UI strings, two
  digit sets, "HIT?!" — beyond the ratified onomatopoeia-icon skip; ch1 sheet is already
  EN "TIME"/"miss") | qa/audit_sweep/mg3/triage_p001.png | candidate translate in fix wave;
  needs usage/layout check first — user call
- FIND-003 | note_chr.R00 ch1 (182t) | untranslated-JP (Character Info notebook page
  furniture: vertical JP columns + stat-label glyphs; only the shared Back was patched) |
  qa/audit_sweep/note_chr/note_chr_p000.png | candidate translate; needs proper layout
  render to read the labels — user call
- FIND-004 | st2.R00 ch3 (540t, byte-identical) | untranslated-JP (name-entry screen
  prompt text sheet — multiple 入力/名前 prompt variants) |
  qa/audit_sweep/st2/st2_p001.png | usage CONFIRMED on-screen (v_nameinput.png).
  **S6 analysis (2026-06-10):** prompts identified (苗字/名前/あだ名 + 入力してください
  variants); ink idx {1,2,3}, 42 ink-tile runs mapped (tools/_st2_prompt_strips.py) but
  NO plain grid width reassembles the lines — the sheet is TILEMAP-ARRANGED (st2 ch0
  OTHER chunk likely holds the screen map). Next step: ASCR-map decoder, which also
  unlocks FIND-003 (note_chr) and FIND-006 (mg1 board) — same screen-furniture class.
- FIND-005 | mg_rslt.R00 ch0/ch2/ch4 result title cards | **FIXED-OFFLINE 2026-06-10**:
  成功→SUCCESS, 失敗→GAME OVER (replaces the old ch2 revert — layout verified), 時間切れ→
  TIME'S UP. Index-faithful style transfer (per-row gradient profile + original outline
  index, `_render_mg_rslt_titlecard` in patch_mg_rslt_buttons); ch0's 80t gold bonus strip
  byte-preserved (still JP — sub-layout unknown, logged as residual). Button-critic 3/3
  PASS_OFFLINE. Evidence: qa/audit_sweep/mg_rslt/titlecard_final.png. Needs final-boot
  in-game confirmation + rebuild.
- FIND-006 | mg1.R00 ch1 (846t board sheet; ch3 likely same class) | untranslated-JP
  (Sevens board furniture: dense JP message/help strings; card labels themselves are all
  EN ✓) | qa/audit_sweep/mg1/mg1_p000.png | candidate translate; needs usage check (which
  screens show these strings) — user call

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
- **2026-06-10 S6 (2/4, in progress):** FIND-004 analysis: prompt texts identified +
  ink runs mapped, but the sheet needs its tilemap (ch0) to reassemble — building an
  ASCR-map decoder is the next unit of work and unlocks FIND-003/004/006 together.
- **2026-06-10 S6 (1/4):** FIND-005 FIXED offline — result title cards SUCCESS / GAME
  OVER / TIME'S UP via index-faithful style transfer; critic 3/3 PASS_OFFLINE; ch2's
  revert retired. Scope basis: S6 "untranslated-JP quick wins" on already-translated
  files per the approved plan + user's repeated keep-going. FIND-001/002 (untouched-file
  triage items) remain ratification-gated. Next: FIND-004 st2 prompts.
- **2026-06-10 S6-prep:** all verification legwork done without the emulator. Title-card
  layouts solved statically (ch2's revert blocker gone); FIND-003/004/006 usage confirmed
  against existing in-game dumps; ledger banner updated (all rows sweep✓). S6 fixes remain
  gated on per-finding translate/leave ratification.
- **2026-06-10 S5:** batch C swept; all 3 reverts byte-identical-verified; FIND-005
  (mg_rslt Success/Time's Up title cards) + FIND-006 (mg1 board JP strings) registered.
  **Quality half of the campaign is CLOSED: zero bad EN renders found anywhere.** All
  remaining findings are coverage (untranslated-JP) scope decisions awaiting the user.
- **2026-06-10 S4:** batch B swept; gate-not-applicable note; shop money-furniture class.
- **2026-06-10 S3:** batch A swept (14 files, ~95 pages in qa/audit_sweep/). Sweep tool
  now diffs RAW chunks (album/option were silent before — both render correctly). Zero
  BAD-render findings; two new untranslated-JP findings (FIND-003 note_chr char-info
  labels, FIND-004 st2 name-entry prompts). Known-deferred items confirmed visible where
  expected (market ch2, schedule moods, map Month sheet).
- **2026-06-10 S2:** untouched-file triage done. Compound formats solved for rendering
  (tools/_compound_probe.py, _compound_render_trial.py, _snbg_struct_probe.py,
  _untouched_atlas.py). 7 files triaged: 5 clean (chara/item/Flash_data/logo/touch),
  FIND-001 (sn_bg in-world JP signage, recommend leave) + FIND-002 (mg3 ch3 UI sheet JP,
  candidate translate) await user ratification.
- **2026-06-10 S1:** tracker created. Tools built + proven (st2/market smoke). TSV sweep
  clean (1,853 rows). Untouched-file tables found (6/6 + logo single-blob) and classified;
  compound-container sub-format identified as the S2 unlock for sn_bg/chara/Flash_data/logo.
  No findings registered.
