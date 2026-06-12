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
        [CORRECTED 2026-06-11: those plates are mg0 ch3 content → now FIND-008;
        mg1 (FIND-006) is the interview minigame.]
      **S6 cell-map crack (2026-06-11):** the parked "ASCR decoder" is DONE and went
      further — FIND-003 and FIND-004 are now fully READ offline (exact layouts, no BG
      dumps needed); FIND-006 sheets characterized as the same OAM-spec class. See the
      findings register + Log.
- [~] S7 — v4 REBUILT 2026-06-11 (39,947,464 B) including EVERYTHING: the FIND-005
      title cards, FIND-007 Continue/Quit (+ centering/style rework), and the full
      P1-P9 wave (see Log). Remaining: the user's single-boot pass. Boot list:
      (1) mg_rslt result title cards, (2) Sevens: post-game Continue/Quit + Pass/OK
      recentering + Left/Pass plate + 12 romanized name plates, (3) name-entry
      screen: mode tabs ×3 states + top-screen prompts, (4) notebook: PAGE label +
      all nine Character-Info bio pages, (5) mg3: START! + instruction banner,
      (6) mg1 interview: banners/status/instructions/(Time…left)/START!.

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

- FIND-001 | sn_bg.R00 ch12/ch66/ch102 | **RESOLVED 2026-06-12 (P9, user-directed
  "try to do P9")**: proper section-blob renders re-examined all three. ch66 turned
  out to be the PHOTO-SHOOT minigame backdrop with real UI-scale JP — TRANSLATED
  (patch_snbg_photoshoot): 写真撮影 → "PHOTO SHOOT" (orange-gradient/outline/rim
  style sampled from the JP letters, row-wise inpaint of the blue panel) and モデル →
  "Model" as a white/red callout TAG (the JP bare text sat over three different
  structures — card edge/wall/grass — that no inpaint reconstructs; the original
  red pointer line now meets the tag). Critic: full PASS. ch12 (magazine spread)
  and ch102 (cinema lobby) were inspected at 4x: their "text" is GREEKED sub-glyph
  texture (3-5px squiggles, not language; ch12's headline is already EN "BLACK
  STONES") — left as-is, nothing translatable exists |
  qa/audit_sweep/sn_bg/p9_ch66_orig_vs_new.png, p9_zoom12a.png, p9_zoom102a/b.png |
- FIND-002 | mg3.R00 ch3 (966t big UI sheet) | untranslated-JP — **FULLY READ
  2026-06-11** via the spec list @0x020EA02A (20 specs, exact 966t): the only JP is
  the スタート! banner (spec5, 160×64) and ONE instruction banner
  上の通りに置いているかチェック！ (spec17, 256×32). Everything else is already EN
  ("miss!" bar, "Hit?" gauge) or neutral (digits 0-9, ①②③ medallions, dizzy face,
  furniture) — much smaller scope than the triage estimate |
  qa/audit_sweep/mg3/ch3_specs_p000..002.png | exact layout known — user call
- FIND-003 | note_chr.R00 ch3-ch11 (+ch1) | untranslated-JP — **FULLY READ 2026-06-11**:
  ch3-11 = nine section-blobs, each ONE full-screen cell (256×192, 8bpp, 554-661 tiles)
  = the Character-Info bio pages: ナナ(大崎ナナ)/ノブ(寺島伸夫)/ヤス(高木泰士)/
  シン(岡崎真一)/タクミ(一ノ瀬巧)/レン(本城蓮)/レイラ(芹澤レイラ)/ナオキ(藤枝直樹)/
  ハチ(小松奈々) — katakana name header + kanji full name + 6-8 line JP bio paragraph
  baked into the page art. ch0 blob = memo-pad backdrop ("memo" already Latin, no JP).
  ch1 (182t OBJ sheet, S3's "vertical JP columns") still needs its OAM-spec list (same
  decode as st2 ch1). | qa/audit_sweep/note_chr/ch03..ch11_cell0.png, cells_p000.png |
  translate = paragraph-scale re-render inside 9 single-cell screens (format cracked;
  repack supports growth; 10-bit tile ceiling 1024/page vs ~554-661 now) — user call
- FIND-004 | st2.R00 ch0/ch3 | untranslated-JP — **FULLY READ 2026-06-11** (cell-map
  + ARM9 OAM-spec decode; the "tilemap-arranged" blocker is GONE):
  ch0 section-blob, 17 cells = name-entry mode tabs かな/カナ/英数/漢字 in 3 states
  (bright cells 3-6 / dim 8-11 / pressed 12-15) + panel furniture (backdrop, edge
  strips, mascot cell 0) — qa/audit_sweep/st2/cells_p000..003.png; ch0 is
  byte-IDENTICAL in v4 → the tabs are the audit's only untranslated BUTTONS;
  ch3 OBJ sheet (540t, carved 100% by spec list 0x33 @0x020E907E) = three 192×32 prompt
  strips 苗字を入力してください / 名前を入力してください / あだなを入力してください +
  bubble/field/flower furniture — qa/audit_sweep/st2/ch3_specs.png; byte-identical in v4.
  [CORRECTION 2026-06-11: ch1's six buttons are ALREADY TRANSLATED in v4 by patch_st2
  (Last Name/First Name/Nickname/Clear All/Back/Confirm — verified visually,
  qa/audit_sweep/st2/ch1_specs_vs_v4.png); ch1 is NOT part of this finding.]
  Translate = cell-blob tile patch (ch0 tabs) + OBJ strip method (ch3 prompts);
  exact layouts known, no BG dump needed — user call
- FIND-005 | mg_rslt.R00 ch0/ch2/ch4 result title cards | **FIXED-OFFLINE 2026-06-10**:
  成功→SUCCESS, 失敗→GAME OVER (replaces the old ch2 revert — layout verified), 時間切れ→
  TIME'S UP. Index-faithful style transfer (per-row gradient profile + original outline
  index, `_render_mg_rslt_titlecard` in patch_mg_rslt_buttons); ch0's 80t gold bonus strip
  byte-preserved (still JP — sub-layout unknown, logged as residual). Button-critic 3/3
  PASS_OFFLINE. Evidence: qa/audit_sweep/mg_rslt/titlecard_final.png. Needs final-boot
  in-game confirmation + rebuild.
- FIND-006 | mg1.R00 ch1 (846t) + ch3 (1554t) OBJ sheets | untranslated-JP — **FULLY
  READ 2026-06-11** via the ARM9 spec lists @0x020DF548 (ch1, 23 specs, exact 846t)
  and @0x020DF920 (ch3, 36 specs, exact 1554t). CONTENT CORRECTION: mg1 is the
  INTERVIEW/PROMO minigame, not the Sevens board (the sevens_live.png plates belong
  to mg0 ch3 — see FIND-008). JP inventory — ch1: banners 間もなくインタビュー開始 /
  間もなく◯◯の暗記開始 / 間もなく呼び込み開始, status plates インタビュー中 /
  レビュー暗記中 / 宣伝文句講義中 (+ TIME bar, stopwatch frames, notes — neutral);
  ch3: four instruction sentences (お客様の欲しがっているものを…/お客様の欲しいものを…/
  ヘアメイクの人が…/カメラマンが…正しく答えてください), (残り…間) frame, スタート!
  banner; digits/miss!/①②③ already EN or neutral. ch0 section-blob = plaid swatch, no
  JP (cells_p000.png) | qa/audit_sweep/mg1/ch1_specs_p*.png, ch3_specs_p*.png |
  exact layouts known; translate is paragraph/banner-scale — user call
- FIND-007 | mg0.R00 ch3 (Sevens UI sheet) | **MISSED-BUTTON pair — FIXED-OFFLINE
  2026-06-11**: 続ける→Continue + 終了→Quit. The sheet's Pass/OK pills were translated
  long ago but the post-game Continue/Quit pair (same pill design, two-sprite 128×32
  clusters t456+488 / t520+552, specs 38/39 @0x02064E36) was missed because the
  original live VRAM dump captured the PLAYING state only — exactly the Back/Open-Shop
  class this campaign was briefed to catch. Fixed in patch_mg0_sevens_buttons with the
  user-approved Pass/OK index method (multi-sprite canvas support added); v4 REBUILT.
  RESTYLED 2026-06-11 per user review of all four pills: labels centered between each
  pill's two idx-4 red vertical lines ([B]-pills cx74 / [A]-pills cx54, measured by
  _mg0_lines_probe.py — Pass had sat at cx49, Continue cx78, Quit cx50; only OK was
  right) and redrawn white-fill idx15 + 1px idx1 dark edge to match the other A/B
  buttons. Re-gated: ink centers land EXACTLY on the field centers (offsets 0.0/0.0/
  +0.5/0.0 px, _mg0_center_proof.py); gate 4/4 PASS; critic 4/4 (Pass full PASS on
  proof re-judge, others PASS_OFFLINE) | qa/audit_sweep/mg0/ch3_specs_p002.png,
  gate_*.png, center_proof_Pass.png, gate_metrics.json | needs in-game confirm (boot list)
- FIND-008 | mg0.R00 ch3 (Sevens UI sheet) | untranslated-JP scope decision: the
  opponent plate furniture — のこり/パス counter plate (spec1 t0-31) + TWELVE name
  plates ナナ/ハチ/ヤス/ノブ/シン/レン/タクミ/レイラ/ナオキ/美里/淳子/京介 (specs 2-13,
  64×16 each) — all byte-identical orig↔v4. This is the sevens_live.png JP previously
  mis-attributed to mg1. Names could stay JP stylistically or be romanized; のこり/パス
  are plain labels (Left/Pass) | qa/audit_sweep/mg0/ch3_specs_p000.png | user call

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
- `_cellmap_decode.py` / `_cellmap_all.py` / `_cellmap_notechr.py` — **section-blob
  ("type-3") decoder, format cracked 2026-06-11 via Ghidra FUN_0201d3ec**: header
  u32[0..2] = WORD-offsets of three self-contained sections (palette / tiles /
  cell-directory); each section opens {u32 a, u32 size_words} with data at
  section+(a+1)*4, size (size_words-a-1)*4; bpp auto-detected (exact 8bpp fit on max
  referenced tile index wins, else 4bpp — st2/mg1 8bpp, note_chr ch0 4bpp); cell dir
  (FUN_0201d88c): dir.u32[i]*4 rel. offsets, entry 0 +4, cell = {u16 w,h; w*h NDS BG
  u16 entries}, pal bits select the blob's OWN 16-color palettes. FUN_0201daa4 =
  cell→screen blitter. NOTE: supersedes S2's "tiled 8bpp pal@20 smoothness-start"
  approximation.
- `_st2_oamspec.py` / `_st2_carve.py` — **ARM9 OBJ sprite-spec decode** (the engine
  that arranges "tilemap-arranged" OBJ sheets): FUN_020192ac lists (kind 0
  {0,tile,packed}; kind 1 = cluster ptr, sub-records {tile,packed,dx,dy} term -1),
  FUN_02019234 lists {tile,packed} term -2 — packed: shape=bits4-5, size=bits0-1
  (0x13=64×32, 0x03=64×64, 0x23=32×64...); FUN_02018a48 placement bytecode (op4 =
  place spec N at x,y; term -1). st2: list 0x33 @0x020E907E carves ch3's 540t exactly
  (specs 51-57), list 0x3d @0x020E8F98 carves ch1's 202t exactly (specs 61-70).
- `_mg1_speclist_scan.py` — whole-ARM9 scanner for FUN_020192ac-format lists (39
  found; self-validates on the known st2/note_chr lists). Key hits: mg1 ch1
  @0x020DF548 + ch3 @0x020DF920, mg0 ch3 @0x02064E36 + ch1 @0x02065470 (cards),
  mg3 ch3 @0x020EA02A (FIND-002 unlock), note_chr ch1 @0x0207EB28.
- `_notechr_carve.py` / `_mg1_carve.py` / `_mg0_carve.py` — per-file carve renderers
  (mg0 renders ORIG|V4 side by side and flags CHANGED specs); `_mg0_gate.py` runs the
  qa_button_render measure() gate on the FIND-007 pills (ink={1}, body={10,13});
  `_mg0_spec_dump.py` prints pill tile records; `_speclist_hunt.py` island dumper.
- Gates for the fix wave (unmodified): `tools/qa_button_render.py` + button-critic.

## Log (newest first)
- **2026-06-12 P9 done for real (user: "try to do P9"):** sn_bg re-examined with the
  exact section-blob decoder. ch66 = the photo-shoot minigame backdrop → translated
  (写真撮影 → PHOTO SHOOT in the JP letter style; モデル → "Model" callout tag);
  ch12/ch102 micro-print confirmed greeked texture (not language) at 4x — nothing
  to translate. Critic full PASS. v4 FINAL: 39,945,928 B. FIND-001 closed; the
  whole findings register is now resolved (translated or confirmed-nothing-to-do).
  Boot list += the photo-shoot backdrop.
- **2026-06-11 P1-P9 WAVE (user-ratified via findings_review/FINDINGS.md, "work the
  whole list in order"):** every open untranslated finding is now FIXED OFFLINE and
  baked into v4 (39,947,464 B, single final rebuild):
  P1 st2 mode tabs Kana/Kata/A-Z/Kanji ×3 states (cell-blob writer, patch_st2_tabs,
  tiles 222→222, panel cells byte-identical); P2 note_chr ページ→PAGE
  (patch_notechr_page); P3 Sevens のこり/パス plate→Left/Pass + P7 twelve opponent
  name plates romanized (inside patch_mg0_sevens_buttons); P4 st2 prompts → "Enter
  your last/first name / nickname" (patch_st2_prompts); P5 mg3 START! +
  instruction banner (patch_mg3_banners — START! via gradient style transfer, comet
  tail = accepted tradeoff); P6 mg1 interview set: 3 banners + 3 status plates + 4
  instruction cards + "(Time…left)" frame (live-counter gap preserved) + START!
  (patch_mg1_text); P8 nine note_chr bio pages translated (patch_notechr_bios —
  panel flattened to cream, watermark loss = accepted tradeoff, tile counts DROPPED
  554-661→411-483). P9 sn_bg signage = LEAVE enacted per the standing
  recommendation. Every item button-critic'd offline (PASS/PASS_OFFLINE; two
  critic eyeball-FAILs refuted by pixel measurements, one real catch fixed: mg1
  card edge-overflow + the 10px 'and'/'made' rasterization). FIND-001..008 are
  now ALL resolved (fixed or ratified-leave); remaining = the user's single boot.
- **2026-06-11 S6 (4/4 analysis complete) + FIND-007 FIXED:** ARM9-wide spec-list scan
  (39 lists) finished the arrangement decode for EVERY open finding: mg1 ch1/ch3 fully
  read (content correction: mg1 = interview minigame; FIND-006 rewritten), note_chr
  ch1 fully read (digits + ページ + arrows + the already-patched Back), mg3 ch3 list
  found (FIND-002 layout unlock), mg0 ch3 carved orig|v4 → **FIND-007 discovered: the
  Sevens post-game 続ける/終了 pills sat untranslated next to the translated Pass/OK —
  the exact missed-button class this campaign was briefed to catch. Fixed offline**
  (multi-sprite canvas in patch_mg0_sevens_buttons, same approved index method), v4
  rebuilt 40,031,432 B, gate 4/4 PASS, critic 2/2 PASS_OFFLINE. FIND-008 registered
  (Sevens のこり/パス plate + 12 opponent name plates — scope call, was mis-attributed
  to mg1). Remaining user-gated: ratify FIND-001/002/003/004/006/008, boot-confirm
  FIND-005 + FIND-007.
- **2026-06-11 S6 (3/4):** cell-map format CRACKED via Ghidra (FUN_0201d3ec): the
  "type-3" blobs are three self-contained sections (pal/tiles/cell-dir). Decoder built
  + run: st2 ch0 (17 cells = mode tabs ×3 states + furniture), note_chr ch0 (memo pad,
  no JP) + ch3-11 (NINE full-screen bio pages — whole cast, read), mg1 ch0 (plaid
  swatch, no JP). st2's remaining sheets solved via the ARM9 OAM-spec lists
  (FUN_020192ac/02019234/02018a48): **FIND-004 100% read** (tabs かな/カナ/英数/漢字,
  prompts 苗字/名前/あだな を入力してください, buttons 苗字/名前/あだな/全消し/戻る/決定),
  **FIND-003 100% read** (9 bio pages + memo backdrop), **FIND-006 characterized**
  (mg1 ch1/ch3 = same OAM-spec class, JP-dense; spec lists not yet located). S7's
  planned BG-layer dumps are now unnecessary for 003/004. All FINDs remain
  ratification-gated for actual translation.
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
