# R00 Button Audit Ledger

> **A record of the audit of May and June 2026, not the present state.** Much was redone
> later: the Sevens round headers and ranking emblems are English, `mg4` banners, ending
> cards and arrival banners are drawn differently, the Extras unlock is gone, and about 25
> groups were added. What is translated today is in `PATCH_OP_FILES` and
> `R00_CHUNK_TABLES` in `src/translate_r00_graphics.py`; the English is in
> `translation_data/*_labels.tsv`.

Working table of the offline-first QA/polish audit of the R00 button
translations. One row per patch op in `src/translate_r00_graphics.py`
`main()` (dispatch lines ~4563–4804). Method column is **code-verified**, not from docs.
Plan: `~/.claude/plans/abstract-doodling-token.md`. Prose tracker:
`docs/r00_translation_progress.md` (kept separate, links here).

Status flips each session. `offline_qa` starts `unaudited`; Phase 2/3 set it to `pass`
or `BAD`. Only `BAD` rows get fixed (Phase 4), conservatively.

> **Full-audit campaign (2026-06-10 →):** a multi-session completeness + quality sweep of
> ALL 32 R00 files is tracked in `docs/r00_full_audit.md` (coverage map incl. the 7
> never-touched files, findings register, session log).
> **Sweep result 2026-06-10: EVERY row below = sweep✓** — all translated chunks rendered
> orig-vs-v4 under their groups' own palettes, zero bad EN renders found; the 3 reverts
> verified byte-identical.
> **Findings update (2026-06-23):** the coverage findings FIND-001..008 are now ALL
> resolved per `docs/r00_full_audit.md` — translated or ratified leave-as-is (FIND-001
> closed 2026-06-12). The remaining open item is NOT ratification but the user's single
> in-game boot pass over the hard-to-reach minigame/ending screens still marked `unconf`
> below (mg0_64, mg4_256, endsel_256/128, mg_rslt_96/128; the mg0_128 and mg1_48 reverts
> are byte-identical JP), which carry the offline FIND-005 and FIND-007 fixes.

## Method legend
- **OLD-shared** — generic `patch_r00_with_table()` on a **non-96t** chunk → per-pixel
  `shared_bg` modal (can leave AA-halo / flattened stripe; garbles multi-element sheets).
  Highest junk risk.
- **OLD-template** — generic `patch_r00_with_table()` on a **96t** chunk → clean SHORT/LONG
  pill template + centered label. Lower risk, but still assumes one label per chunk.
- **NEW** — per-row stripe wipe / consensus / dedicated per-button renderer (clean).
- **no-op** — call site kept valid but does nothing (handled elsewhere).

`confidence`: **good** = user has high in-game visual confidence; **unconf** = not directly
confirmed (mostly hard-to-reach minigame/end screens); **na** = not a rendered button.

## Priority for Phase 2 (highest junk risk, unconfirmed, first)
`mg_rslt_128` (known) → `endsel_256` → `endsel_128` → `mg4_256` → `mg0_128` → `mg0_64` →
`mg1_48` → `mg1`(96t) → `map`(64t). Everything `good`/NEW is a fast spot-check only.

## Ledger

| skip-token | R00 / chunks | table / entries | tiles | renderer (fn) | method | junk | misread | confidence | offline_qa | notes |
|---|---|---|---|---|---|---|---|---|---|---|
| title | title.R00 ch2 (7 btns) | 0x02079648 / 4 | 96 | patch_title | NEW | low | low | good | unaudited | per-row modal + bbox; block7 untouched |
| st1 | st1.R00 ch1 (6 lbl) | 0x020E8CA0 / 3 | 202 | patch_st1 / render_st1_label | NEW | low | low | good | unaudited | char-creation labels |
| st2 | st2.R00 ch1 (6 lbl) | 0x020E8F70 / 5 | 202 | patch_st2 | NEW | low | low | good | unaudited | name-input labels |
| st2_tabs | st2.R00 ch0 (4 tabs) | 0x020E8F70 / 5 | 222t blob | patch_st2_tabs | NEW | low | low | good | fix✓(2026-06-15) | keyboard mode tabs Kana/Kata/A-Z/Kanji. BLACK-BOX BACKDROP FIX: the bottom-screen argyle is engine-B BG3 (256-colour) drawn by a RUNTIME bg tilemap from chunk-0 tiles 1-183 — not a chunk-0 cell, so it never entered `keep`. The old recycle pool overwrote those tiles with tab glyphs and punched black holes in the argyle (worst at the edges). Now protect tiles 0-183 and span `seen` over the protected set; that shrinks the recycle pool so all 3 tab states no longer fit the 256-tile char block, so re-encode only bright+dim (the resting states) at font 11 and alias the transient pressed cells (12-15) onto the bright tiles. Backdrop now byte-identical to JP; blob 222->254 tiles; in-game confirmed |
| st3_sysmenu | st3.R00 ch7 | 0x020E97E4 / 63 | 404 | patch_st3_sysmenu (consensus + sysmenu) | NEW | low | low | good | unaudited | Save/Options/Quit/Back |
| schedule | schedule.R00 ch4 | 0x0207FDC8 / 6 | 104 | patch_schedule / _render_calendar_button | NEW | low | low | good | unaudited | calendar Back/OK |
| market | market.R00 ch4 (2 lbl) | 0x020E9310 / 6 | 96 | patch_market / _render_calendar_button | NEW | low | low | good | fix✓(2026-06-09, user-found) | Back / Open Shop REWORKED: live sub-OAM proved both are standard 8+4+1-sprite 104×32 pills (the old `_patch_embedded` 8×2 blocks at t136/t192 landed mid-sprite → the in-game "Shop … Open" garble + 戻る residue). Gate PASS + critic PASS_OFFLINE + user confirmed in-game |
| mg_sel | mg_sel.R00 (3) | 0x02079d94 / 3 | — | patch_mg_sel / _patch_embedded | NEW | low | low | good | unaudited | Extras sub-menu (Play/Back) |
| item_list | item_list.R00 ch3 | 0x0208078C / 230 | — | patch_item_list | no-op | n/a | n/a | good | pass | Back handled by shared_back |
| st0 | st0.R00 ch7–25 (19) | 0x020E40F0 / 26 | 96 | patch_st0 / render_quiz_button | NEW | low | med | good | unaudited | consensus frame + clear-to-white |
| osyare | osyare.R00 (fashion btns) | 0x020E6094 / 1396 | 96 | patch_osyare (consensus) | NEW | low-med | low | good | unaudited | 4 fashion buttons, consensus template |
| osyare(lr) | osyare.R00 ch4 | 0x020E6094 / 1396 | — | patch_osyare_fashion_lr / _render_lr_pill | NEW | low | low | good | unaudited | System/Notebook pills |
| scenario_chr | scenario_chr.R00 ch1 + 96t btns | 0x02067224 / 614 | 208/96 | patch_scenario_chr (_render_lr_pill + short/long template) | NEW/HYBRID | low | high | good | unaudited | HUD L/R + dialogue; user-confirmed excellent |
| loc_com | loc_com.R00 ch4+ | 0x020DE024 / 111 | 96 | patch_r00_with_table | OLD-template | low | high | good | unaudited | user-confirmed excellent (Nana fixed c98ecd4) |
| shop | shop.R00 | 0x020810DC / 231 | 96 | patch_r00_with_table | OLD-template | low-med | high | good | unaudited | 218 items incl CD1–18 (legit) |
| job | job.R00 | 0x02081E40 / 123 | 96 | patch_r00_with_table | OLD-template | low-med | med | good | unaudited | job listings |
| note | note.R00 | 0x0207E99C / 25 | 96 | patch_r00_with_table | OLD-template | low-med | med | good | unaudited | notebook tabs |
| sound | sound.R00 | 0x02079F74 / 32 | 96 | patch_r00_with_table | OLD-template | low-med | med | good | unaudited | melody names kept JP (25 skipped) |
| map | map.R00 ch14+ | 0x02066580 / 48 | 64 | patch_r00_with_table | **OLD-shared** | med | med | good | pass | 64t = 2×8×4; AKINDO/PARADISE legit |
| mg0_64 | mg0.R00 (64t) | 0x02064DA4 / 19 | 64 | patch_mg0_announce / _render_mg0_card | NEW | low | low | unconf | fix✓(4B) | PASS/GIVE UP/DONE — 8×8 card, frame+checker kept, EN overlay; 3/3 critic PASS |
| mg0_128 | mg0.R00 (128t) | 0x02064DA4 / 19 | 128 | (forced into skip) | revert | n/a | n/a | unconf | revert✓ | rankings 1位–4位 REVERTED to JP (skip set); chunks byte-identical |
| mg0_sevens | mg0.R00 ch3 | 0x02064DA4 / 19 | — | patch_mg0_sevens_buttons | NEW | low | low | good | fix✓(2026-06-11) | Sevens Pass/OK/Continue/Quit (green palette). Continue/Quit added 2026-06-11 (FIND-007: post-game 続ける/終了 missed by the original live-dump survey — the dump captured the playing state only; found via the ARM9 OAM-spec carve, specs 38/39 @0x02064E36, two-sprite 128×32 clusters t456+488 / t520+552). RESTYLE same day per user review: all four labels centered between each pill's two idx-4 red vertical lines (measured midpoints [B]-pills cx74 / [A]-pills cx54, tools/_mg0_lines_probe.py) and drawn white-fill idx15 + 1px idx1 edge to match the other A/B buttons. Re-gated 4/4 PASS (ink centers exactly on field centers, _mg0_center_proof.py), critic 4/4; in-game check on the boot list |
| mg1 | mg1.R00 (96t) | 0x020E0434 / 606 | 96 | patch_r00_with_table | OLD-template | low-med | high | good | pass | 455 card-game labels (Sevens confirmed) |
| mg1_48 | mg1.R00 (48t) | 0x020E0434 / 606 | 48 | (forced into skip) | revert | n/a | n/a | unconf | revert✓ | round headers 第N回 REVERTED to JP (skip set); chunks byte-identical |
| mg4_256 | mg4.R00 (256t) | 0x020EB244 / 110 | 256 | patch_mg4_banners / _render_mg4_banner | NEW | low | med | unconf | fix✓(4B, USER-APPROVED rework) | 9 topic/instr banners (ch101–109); 2 layouts (short/tall pill); baked clean Gemini bg + regenerated crisp idx13/15 checker + uniform size-15 EN, white fill + 1px dark-pink outline; bins mg4_256_bg_{short,tall}.bin. Pal audit 2026-06-10: PALETTE-SWAP art (~13 themes); v4 verified clean under all candidates (pal_audit/v4_mg4_*.png) |
| endsel_256 | endsel.R00 (256t) | 0x020EBB9C / 69 | 256 | patch_endsel_narration / _render_endsel_narration | NEW | low | med | unconf | fix✓(4B, USER-APPROVED rework) | 31 narration banners; baked clean thought-bubble (endsel_256_bubble_bg.bin from user-cleaned _spr_side_clean.png) + uniform size-11 EN <=2 lines, lavender fill + 1px black outline, clipped to bubble body (composes on current ROM). Pal audit 2026-06-10: previews used the WRONG palette (ch1p0 maroon; live is likely ch1p1 lavender / ch1p2 pink); the bake is index-EXACT so in-game art is safe — v4 verified clean under all candidates |
| endsel_128 | endsel.R00 (128t) | 0x020EBB9C / 69 | 128 | patch_endsel_cards / _render_endsel_card | NEW | low | med | unconf | fix✓(4B; pal-fix 2026-06-10) | 31 choice cards; tall 8×16, frame+bubble kept, wrapped EN. Pal-fix: wipe fill changed from hardcoded idx1 (a FIXED brown in every theme — only looked like the body under the wrong preview palette) to the card's dominant interior index (glyph-only indices excluded), so body/frame/text theme together under ch36p0/p1 + ch44p0/p1. Diamond-texture flattening in the text zone = USER-ACCEPTED tradeoff |
| mg_rslt_96 | mg_rslt.R00 (96t) | 0x020EAB50 / 37 | 96 | patch_r00_with_table → overwritten by patch_mg_rslt_buttons / _render_mg_rslt_effect | NEW (was OLD-template) | low | med | unconf | fix✓(2026-06-10, USER-APPROVED rework) | 8 effect banners ch20–27 (192×32 gold pill, ch19 ANCL: pal0 gold live, pal1 variant, pals2–15 FADE ramps). Old template pass replaced the art with "roulette frame" junk (only visible once rendered under the CORRECT palette). Rework = index-faithful glyph wipe (core 2/3, AA 5/6, fill 15) + row-wise ramp-interpolated dithered inpaint + EN size-15 in original style (fill 15, outline 5/2) |
| mg_rslt_128 | mg_rslt.R00 (128t) | 0x020EAB50 / 37 | 128 | patch_r00_with_table (use_patched) | **OLD-shared** | high | med | unconf | pass(junk) | **KNOWN: corrupts ch2/6 (then fixed below)** |
| mg_rslt_buttons | mg_rslt.R00 ch2,6,9–18,20–27 | 0x020EAB50 / 37 | 128/96 | patch_mg_rslt_buttons / _render_mg128_button + _render_mg_rslt_banner + _render_mg_rslt_effect | NEW | low | low | good(ch6) | fix✓(4B; pal-rework 2026-06-10) | ch6 Continue/Quit (Quit confirmed; v4 verified under all ch7 themes); ch2 reverted-JP; ch9–18 arrival banners NANA!…HELP'S OVER! REWORKED index-faithful 2026-06-10: old RGB-quantized bake (mg_rslt_banner_bg.bin) used the WRONG palette (ch1p0; true = ch7 6 themes + ch8) → speckle + idx0 "black" outline that is really the TRANSPARENCY key (see-through halos in-game). Now: glyph-idx wipe {1,3,5,7,9,15} + 2px dilate + BFS inpaint on the ORIGINAL tiles, EN fill 15 / outline 5+3 (theme-colors like the JP did); ch20–27 effects added (see mg_rslt_96 row) |
| shared_back | loc_com/job/st1/note/shop/note_chr/item_list | various | — | patch_shared_back_button | NEW | low | low | good | unaudited | shared [B] 戻る→Back |
| shared_ok | st1[1]/job[2] | — | — | patch_shared_ok_button / _render_calendar_button | NEW | low | low | good | unaudited | shared 決定→OK |
| scene_a_buttons | job[2]/shop[4] | — | — | patch_scene_a_buttons / _render_calendar_button | NEW | low | low | good | unaudited | Apply / Buy |
| schedule_tall | schedule/job tall ovals | — | — | patch_schedule_tall_buttons | NEW | low | low | good | unaudited | Back/Quit/OK ovals (Arial bold) |
| map_ui_buttons | map.R00 ch5 | 0x02066580 / 48 | — | patch_map_ui_buttons / _render_lr_pill | NEW | low | low | good | unaudited | Move/Back + L/R pills |
| yesno_dialog | st3.R00 dialogs | 0x020E97E4 / 63 | — | patch_yesno_dialog | NEW | low | low | good | unaudited | save-overwrite/load panels (excellent) |
| char_confirm | st3.R00 ch4 | 0x020E97E4 / 63 | 448 | patch_char_confirm_buttons | NEW | low | low | good | unaudited | Begin/Start Over/Rename/Return |
| option_buttons | option.R00 ch1 | 0x02079c18 / 3 | — | patch_option_buttons | NEW | low | low | good | unaudited | Cancel/Save (uncompressed) |
| album | album.R00 ch0 | 0x020799f8 / 63 | — | patch_album / _clear_and_render_sysmenu_button | NEW | low | low | good | unaudited | Album Back (tile 314) |
| title_back | title.R00 ch2 | 0x02079648 / 4 | — | patch_title_back_button / _patch_back_sprite_16w_at | NEW | low | low | good | unaudited | Extras Back (16w layout) |
| sound_back | sound.R00 ch4 | 0x02079F74 / 32 | — | patch_sound_back_button / _patch_back_sprite_at | OLD-simple | low | low | good | unaudited | Sound Back (tight bbox modal) |
| arm9_labels | ARM9 binary | — | — | inline byte patch | na | na | na | good | pass | Extras unlock + 4 job labels (not R00) |

## Known-good roster (confidence = good → do NOT touch)
Every patch op is already a row above; the `confidence` column is the known-good signal
(`good` = high in-game visual confidence). This roster is just the `good` rows pulled out
for quick reference. Earlier the ledger only encoded this in the column, with no standalone
list (the BAD list was the only called-out subset) — added here on request.

- **Menus / system:** `title`, `title_back`, `st3_sysmenu` (Save/Options/Quit/Back),
  `option_buttons` (Cancel/Save), `yesno_dialog` (save-overwrite/load panels),
  `char_confirm` (Begin/Start Over/Rename/Return), `mg_sel` (Extras Play/Back), `album`.
- **Character creation / naming:** `st1` (Hair/Color/Fit/Face/Skin), `st2` (Last/First
  Name/Nickname/Clear All/Back/Confirm), `st0` (19 quiz answers — all 19 offline renders
  user-approved 2026-06-10, qa/phase4b/st0_quiz_all_p*.png).
- **Town / navigation:** `loc_com` (location "what to do", Nana fixed), `map` (64t location
  names + L/R System/Notebook pills + Move/Back), `schedule` (calendar Back/OK + tall ovals),
  `market` (Back/Open Shop), `osyare` (fashion buttons + L/R pills).
- **HUD / dialogue:** `scenario_chr` (L/R HUD + 577 dialogue choices, user-confirmed
  excellent), and the shared `shared_back` ([B] Back), `shared_ok` (決定→OK),
  `scene_a_buttons` (Apply/Buy), `schedule_tall`.
- **Lists / shops:** `shop` (218 items, CD1–18 legit), `job` (56), `note` (18 tabs),
  `sound` (melody names kept JP, intentionally), `item_list` (Back via shared).
- **Minigames (confirmed-good only):** `mg0_sevens` (Sevens Pass/OK + 2026-06-11
  Continue/Quit, green palette),
  `mg1` (455 card labels, all 4 audit batches clean), `mg_rslt_buttons` (Time's-Up
  Continue/Quit), `map_64`. (`mg_rslt_96` moved out 2026-06-10: the old template output
  was junk under the correct palette — reworked, pending in-game confirmation.)
- **ARM9:** `arm9_labels` (Extras unlock + 4 job labels).

The complement of this roster is exactly the **BAD list** below (the hard-to-reach
minigame/end groups) plus their carry-over text issues. Everything not in either is `good`.

## Palette audit (2026-06-10)

Triggered by the user questioning the "weird" mg_rslt_96 original renders: every Phase-4B
preview/bake used `first_ancl_pal` (the file's FIRST ANCL), which usually belongs to a
*different* chunk (mg_rslt ch1 pairs with ch0, not the banners). The audit
(`tools/_pal_audit.py` chunk/ANCL map, `_pal_audit_render.py` originals under all candidate
palettes, `_pal_audit_v4.py` v4 under all candidates) established:

- **Most groups are PALETTE-SWAPPED art** — one ANCG shown under several ANCL palettes
  (mg_rslt ch7 = 6 arrival themes, ch19 = gold + 14 fade ramps, mg4 ≈ 13 banner themes,
  endsel ch36/ch44 = per-group card themes). A preview under one (wrong) palette can hide
  index scrambling and lie to approval.
- **Verdicts:** st0 quiz / mg4_256 / endsel_256 / mg_rslt ch6 → v4 clean under every
  candidate (index-exact or index-sampled edits survive theming). endsel_128 → wipe used a
  hardcoded non-themed index (fixed). mg_rslt_128 arrivals → RGB-quantized bake under the
  wrong palette caused speckle + an idx0 (transparency-key!) outline (reworked
  index-faithful). mg_rslt_96 effects → old template junk only visible under the correct
  gold palette (reworked index-faithful with ramp-interpolated dithered inpaint).
- **Standing rules** (memory: palette-swap-art): never `first_ancl_pal`; probe a group's
  own ANCL; edits index-faithful only; idx0 = OBJ transparency key; QA sheets must sweep
  ALL of a group's palettes. Evidence: `qa/phase4b/pal_audit/*.png`.
- Fix commits: `aa5ba78` (market + arrivals + cards), `23f74d2` (effects). v4 rebuilt
  2026-06-10 (40,035,016 B) with all three palette fixes; in-game confirmation pending.

## BAD list

> **✅ RESOLVED offline (Phase 4B, 2026-06-07).** Items 1–6 below are all addressed — mg4_256,
> endsel_256, endsel_128, mg0_64 and the mg_rslt_128 ch9–18 banners (item 7) were re-rendered with
> dedicated renderers; mg1_48 and mg0_128 were REVERTED to JP. See the Phase 4B outcome table above.
> In-game verification is still pending (user's single-boot step). The original Phase-2 findings are
> kept below for the record.

Generated by `tools/render_r00_atlas.py` (orig-vs-v4 per chunk). Phase 2 swept every
OLD-shared non-96t pass + a 96t-template spot-check. **Refined pattern:** OLD-shared is
clean on single-line simple chunks (map names render perfectly), and only junks
**multi-line / multi-element / large-stylized** chunks. The 96t-template path is clean
everywhere sampled.

### Hard junk — fix or revert (Phase 4)
1. **mg4_256** — minigame topic banners (9 chunks, ch101–109). Un-erased multi-line JP
   kanji ghosts behind the English; 2-line JP squashed to one overflowing English line.
   Evidence: `qa/atlas/mg4_256_page*.png`. Unconfirmed/hard-to-reach. Action: per-element
   wrapped render with full erase, or revert to JP.
2. **endsel_256** — end-selection NARRATION banners (31 chunks, ch3–33). Heavy un-erased
   multi-line JP residue across the whole banner; English squashed to one line. These are
   full sentences, not button labels. Evidence: `qa/atlas/endsel_256_page*.png`.
   Unconfirmed (game-ending). Action: likely revert to JP (long narration isn't cleanly
   button-translatable) or a true multi-line renderer.
3. **endsel_128** — end-selection sheets (31 chunks, ch37+). MULTI-ELEMENT (left panel +
   right vertical-text box); single-label render garbles both + residue. Same class as the
   mg_rslt ch6 bug. Evidence: `qa/atlas/endsel_128_page*.png`. Unconfirmed. Action:
   per-element render or revert to JP.
4. **mg1_48** — Sevens round headers (10 chunks, ch6–15). The big stylized 第N回 emblem is
   NOT erased; small "Round N" stamped over it, original ghosts heavily. Evidence:
   `qa/atlas/mg1_48_page*.png`. Unconfirmed (round transitions). Action: full erase +
   render, or keep the universal number and drop the kanji.

### Minor — clean but style downgrade (decide: accept vs restyle)
5. **mg0_64** — 3 chunks: パス/ギブアップ/あがり → small "Pass/Give Up/Done" on black; the
   flashy stylized announcement is gone. Clean (no residue). `qa/atlas/mg0_64_page00.png`.
6. **mg0_128** — 4 chunks: 1位–4位 → small "1st–4th" on black instead of the big ranking
   emblem. Clean. `qa/atlas/mg0_128_page00.png`.

### Misread / missed-translation — carry to Phase 3/4
7. **mg_rslt_128 ch9–18** — character-arrival banners ("ナナが来た!"/"ノブが来た!" = "Nana/Nobu/…
   came!") left UNTRANSLATED because `mg_rslt_128_labels.tsv` mislabels them "roulette
   frame" (no-kana → skipped). They are real text. `qa/atlas/mg_rslt_128_page*.png`.
   Action: correct the TSV + translate, or accept JP.

### Confirmed clean this pass (offline_qa = pass)
`map_64`, `mg_rslt_96`, `mg_rslt_128` (junk: ch6 fixed + banners), `mg1_96`. By extension
the other 96t-template passes (`loc_com` user-confirmed; `shop`/`job`/`note`/`sound`) are
treated as pass via the proven template path — fast spot-check only if time permits.

## Phase 3 — Misread consensus (≥3 independent reviewers per group)
Each group reviewed by ≥3 `general-purpose` subagents independently; agreement tallied.
Actionable = items multiple reviewers agree on. `tools/render_r00_atlas.py --tsv` produces
the labeled orig-vs-v4 atlas the reviewers read.

**Running consensus tally (≥3 reviewers each).** 9 confirmed misreads, ALL of the
same class — a JP **transcription misread** that shipped wrong English. PHASE 3 COMPLETE.
**⚠ map u10 was a FALSE POSITIVE** (3/3 reviewers misread ユニ as コミ *backwards*; the
original "Right-On Unique" was correct — user-confirmed + glyph render; reverted in Phase 4):
| group | u | wrong | correct |
|---|---|---|---|
| loc_com | u26 | へについて / "About" | 人について / "About Person" |
| ~~map~~ | ~~u10~~ | ~~Right-On Unique~~ | ~~FALSE POSITIVE — kept "Right-On Unique"~~ |
| map | u31 | ガッテン鯛平 / "Gatten Taihei" | ガッテン銀平 / "Gatten Ginpei" (金 radical, glyph-confirmed) |
| scenario_chr | u76 | 個展 / "Solo show" | 親展 / "Confidential" |
| scenario_chr | u478 | トランスの曲 / "Trance Music" | トラネスの曲 / "TRAPNEST song" |
| scenario_chr | u545 | 会話に凱える / "Talking Back" | 会話に飢える / "Craving conversation" |
| mg1 | u231 | 眠しそうな顔をする / "Look Sleepy" | 眩しそうな顔をする / "Look Dazzled" (squint at light) |
| mg1 | u439 | 開店から閉店まで / "Open to Close" (dup of u437) | 閉店から閉店まで / "Close to Close" (nonsense distractor) |
| mg1 | u450 | カアシア / "Kaashia" | オアシス / "Oasis" |
| mg1 | u453 | プラッシャー / "Plusher" | フラッシャー / "Flasher" |

Clean (3/3): **job, note, shop (both halves), scenario_chr (all 5 batches), mg1 (all 4
batches)**. Not audited: **sound** (intentionally JP). Remaining to review: **st0, st1, st2,
market, osyare** (small embedded-label groups — render whole chunks; mostly confirmed-good),
plus the BAD-junk minigame groups' text (mg4/endsel/mg0/mg1_48 — translations pending rework).

### loc_com (107 buttons) — 3 reviewers
| u | jp (true glyph) | current en | issue | suggest | agree | conf |
|---|---|---|---|---|---|---|
| **u26** | 人について (TSV mistranscribes as へについて) | About | transcription error (へ→人, same class as ＋＋→ナナ); "About" drops the subject; pairs with u27 仕事について="About Work" | About Person / About Them (+ fix TSV jp to 人について) | **3/3** | high |
| u41 | ゲーム | Sevens | Game→Sevens substitution | intentional localization (minigame IS Sevens) — dismissed | 1/3 | low |

→ Phase-4 actionable: **u26** (3/3). u41 dismissed.

### job (56 buttons) — 3 reviewers
**NO ERRORS (3/3 clean).** All translations faithful, transcriptions match, AM/PM
(朝刊→AM / 夕刊→PM) correct, ★ "recommended" markers correctly dropped, none untranslated.

### map (34 buttons) — 3 reviewers
| u | jp (true glyph) | current en | issue | suggest | agree | conf |
|---|---|---|---|---|---|---|
| ~~u10~~ | ライトオンユニーク (real glyph) | Right-On Unique | **FALSE POSITIVE**: 3/3 reviewers read ユニ as コミ *backwards*. Glyph is ユニーク (the ニ has 2 strokes, not ミ's 3); "Right-On" is a real apparel chain → "Unique" fits, "Comic" doesn't. User-confirmed. | keep Right-On Unique | ~~3/3~~ wrong | — |
| **u31** | ガッテン銀平 (TSV: ガッテン鯛平) | Gatten Taihei | 銀 misread as 鯛 (last kanji has 金 metal radical, glyph-confirmed) | Gatten Ginpei | **3/3** + render | high |

→ Phase-4 actionable: **u31 only** (`map_labels.tsv` idx 31). u10 reverted to original.
**Lesson:** even 3/3 katakana consensus can invert ユニ↔コミ / similar pairs — glyph-render
every map/katakana "fix" before shipping (added to the Phase-4 gate).

### note (18 buttons) — 3 reviewers
**NO ERRORS (3/3 clean).**

### sound (25 buttons) — not audited
All 25 are melody names intentionally kept Japanese (0 translated, v4==orig). Nothing to
audit for misreads.

### shop (218 buttons) — 3 reviewers, split A(p0–9) / B(p10–18)
- **A (u0–u119, cosmetics/clothing/accessories): NO ERRORS (3/3 clean).** Color codes,
  ワン/ツーピース, 亀=turtle (not 鯛) all verified.
- **B (u120–u217, media/goods/CDs): NO ERRORS (3/3 clean).** CDs/TRAPNEST/BLAST correctly
  kept English; dense kanji goods (麻雀牌, 高価な純米酒, etc.) all transcribe correctly.

### scenario_chr (577 buttons) — 3 reviewers, batched (p0–9 done; p10–48 pending)
- **A (u0–u119): 1 confirmed misread.** 2/3 reviewers NO ERRORS; 1/3 flagged u76, ADJUDICATED CONFIRMED by 10x glyph render:
  | u76 | jp=個展 (glyph: **親展**) | "Solo show" | 親→個 misread; 10x render shows 親 (立+木+見), no 亻 radical; 親展="confidential" | Confidential | **CONFIRMED** (1/3 + render) | high |
  Negations, band names (BLAST/TRAPNEST), and crude-joke pair (花/鼻) all verified correct by ≥2.
  → Phase-4 actionable: **u76** (`scenario_chr_labels.tsv` idx 76: jp 個展→親展, en "Solo show"→"Confidential").
- **B (u120–u227): NO ERRORS (3/3 clean).** Character names (Aki/Miyo/Yumi/Miyu-chan, Nana),
  negations, マムシ/虫/大魔王 all correct.
- **C (u228–u335): NO ERRORS (3/3 clean).** Cell-by-cell verified — food/fashion/feelings,
  negations (痛いから嫌/興味ない/信じない) all correct.
- **D (u336–u443): NO ERRORS (3/3 clean).** Generations/topics/食 correct; u398
  ナナへの連絡→"Contact Nana" and u381 親友 (親 not 個) verified.
- **E (u444–u576): 2 findings (both 3/3):**
  | u478 | jp=トランスの曲 (glyph: トラ**ネ**スの曲) | "Trance Music" | ネ misread as ン → band TRAPNEST became genre "Trance" | TRAPNEST song | **3/3** | high |
  | u545 | jp=会話に凱えること (glyph: 飢) | "Talking Back" | 飢 misread as 凱 | Craving conversation | **3/3** | high |

### mg1 (455 buttons) — 3 reviewers, batched (p0–37 COMPLETE)
- **A (u0–u119): mostly clean.** 2/3 NO ERRORS. 1/3 flagged:
  | u43 | jp=アオサイ | "Ao Dai" | consistency: siblings アカサイ/クロサイ→"Red Sai"/"Black Sai";
    アオサイ rendered "Ao Dai" (a real garment) breaks the joke triplet | Blue Sai | **1/3** | nit |
  Joke triplets (Kashiga/Toshiga, Sari/Seri/Sori) and near-miss cosmetics verified by ≥2.
- **B (u120–u227): NO ERRORS (3/3 clean).** Baby-care/cosmetics/expressions; in-game font
  oddities (カゴ飯, サンガード, 通く) match the original glyph and are correctly handled.
- **C (u228–u335): 1 confirmed + 1 dismissed.** 2/3 NO ERRORS; reviewer #1 flagged two:
  | u231 | jp=眠しそうな顔をする (glyph: **眩**) | "Look Sleepy" | 眩→眠 misread: 眠しそう is ungrammatical (し marks -shii adj 眩しい *mabushii*=dazzled); adjudicated by 10x glyph render (radical 目+玄) + grammar | Look Dazzled / Squint at the Light | **CONFIRMED** (1/3 headcount, decisive adjudication) | high |
  | u238 | jp=木をロつけする | "Mouth a Tree" | 1/3 said "should be Kiss a Tree"; 2/3 examined and CLEARED — original ROM glyph itself uses katakana ロ, English faithfully renders the source quirk | (none) | dismissed 2/3 | — |
  → Phase-4 actionable: **u231** (`mg1_labels.tsv` idx 231: jp 眠→眩, en "Look Sleepy"→"Look Dazzled").
- **D (u336–u454): 3 confirmed misreads.** All adjudicated by 10x glyph render (+ crop-zoom):
  | u439 | jp=開店から閉店まで (glyph: 閉店から閉店まで, both kanji 閉) | "Open to Close" | first kanji 閉→開 misread; nonsense distractor shipped identical to the correct u437 | Close to Close | **CONFIRMED** (2/3 + render) | high |
  | u450 | jp=カアシア (glyph: オアシス) | "Kaashia" | オ→カ, ス→ア misread → garbage; band is real loanwords (Salon/Crystal/Creator…) | Oasis | **CONFIRMED** (3/3 + render) | high |
  | u453 | jp=プラッシャー (glyph: フラッシャー, no handakuten ゜) | "Plusher" | フ→プ misread; crop-zoom confirms no ゜ on first glyph; -er agent-noun band | Flasher | **CONFIRMED** (1/3 + render adjudication) | high |
  → Phase-4 actionable: **u439, u450, u453** (`mg1_labels.tsv` idx 439, 450, 453).

### st0 quiz answers (19 buttons) — 3 reviewers
**NO ERRORS (3/3 clean).** All 19 personality-quiz answers verified jp→en (中庭→Garden,
家の中→Indoors, どちらでもない→Neither, 洋食→Western, エスニック→Ethnic, スポーツ→Sports,
勉強→Studying, 遊び→Play, 仕事→Work, 黒/白/金/赤→Black/White/Gold/Red, ビート系/バラード系→
Beat/Ballad, スカート/ズボン→Skirts/Pants, ロック/ポップ→Rock/Pop). Labels are hardcoded
(`ST0_LABELS`), not TSV — no transcription surface; only translation-fit was at risk. Clean.

### st1 / st2 / market / osyare — no audit surface
Translator-AUTHORED hardcoded English (no `*_labels.tsv`), so the transcription-misread class
structurally cannot occur. Code-verified label sets: st1 = Hair/Color/Fit/Face/Skin;
st2 = Last Name/First Name/Nickname/Clear All/Back/Confirm; market = Back/Open Shop;
osyare L/R = runtime-font (not patched). All `confirmed-good` in-game. Not given a 3-reviewer
pass (nothing to transcribe-misread); spot-checked against the original JP labels — correct.

**Adjudication of disputes — DONE.** scenario_chr u76 → **CONFIRMED** misread (親展, by glyph
render). Remaining open item is **mg1 u43**, which is NOT a misread (アオサイ transcribed
correctly) but a localization nit: the joke set is サイ=犀 "rhino" (クロサイ=black rhino is
real), so アカサイ/クロサイ/アオサイ → "Red/Black/Blue Sai"; current u43 "Ao Dai" (a real-garment
pun) breaks the trio. Defensible either way → **user decision in Phase 4** (accept-as-is, or
change to "Blue Sai").

## PHASE 3 — COMPLETE
Every translated group with a transcription surface reviewed by ≥3 independent reviewers;
all disputes adjudicated by direct glyph render. **Final: 9 confirmed misreads** (loc_com u26;
map u31; scenario_chr u76, u478, u545; mg1 u231, u439, u450, u453), **1 nit→Blue Sai**
(mg1 u43), **1 dismissed** (mg1 u238), **1 FALSE POSITIVE caught at Phase 4** (map u10 — 3/3
reviewers inverted ユニ↔コミ; reverted to "Right-On Unique"). The BAD-junk minigame groups
(mg4_256 / endsel_256/128 / mg0_64/128 / mg1_48) are NOT separately misread-audited because
their *renders* are already flagged BAD in Phase 2 and slated for rework — their text gets
re-checked when re-rendered in Phase 4.

## PHASE 4 — misread fixes APPLIED (offline-verified)
9 confirmed fixes + 1 nit (Blue Sai) applied as pure TSV text edits (same clean renderers,
no method change), rebuilt into v4, each changed button re-rendered orig-vs-v4 and eyeballed:
centered, white-fill+outline, background fully wiped, no overflow. **map u10 was reverted**
(false positive — see map section). Plus a project-wide band-name standardization.

| group | TSV idx | jp fixed | en now | render check |
|---|---|---|---|---|
| loc_com | 26 | へ→人について | About Person | clean, fits LONG pill |
| ~~map~~ | ~~10~~ | — | **REVERTED to "Right-On Unique"** | false positive (ユニ≠コミ) |
| map | 31 | 鯛→銀平 (金 radical glyph-confirmed) | Gatten Ginpei | clean blue 64t |
| scenario_chr | 76 | 個→親展 | Confidential | clean, centered |
| scenario_chr | 478 | ン→ネ (トラネス) | TRAPNEST song | clean, centered |
| scenario_chr | 545 | 凱→飢える | Craving conversation | clean, long text fits |
| mg1 | 43 | (アオサイ kept) | Blue Sai | clean SHORT pill |
| mg1 | 231 | 眠→眩しそう | Look Dazzled | clean, centered |
| mg1 | 439 | 開→閉店から閉店 | Close to Close | clean, centered |
| mg1 | 450 | カアシア→オアシス | Oasis | clean SHORT pill |
| mg1 | 453 | プ→フラッシャー | Flasher | clean SHORT pill |

**Band-name standardization (user rule: always "Trapnest", never "Trapness").** The project
was inconsistent — `endsel` used "Trapnest" but `scenario_chr`/`shop` used "TRAPNESS".
Fixed all 5 all-caps occurrences → **TRAPNEST** (matches sibling BLAST styling):
`scenario_chr_labels.tsv` idx 13, 66, 69, 478; `shop_labels.tsv` idx 136. (endsel's
"Trapnest" already correct, untouched.)

mg1 u43 resolved per user → **"Blue Sai"** (matches Red/Black Sai rhino trio). Verification
montages: `tools/_v4chk_<group>_u<idx>.png` + `tools/_map_u10_*.png` (gitignored scratch).
**Pending:** rebuild v4 (with u10 revert + TRAPNEST), in-game spot-check, human OK, commit.

## Orphan TSV audit (label TSVs with NO patch pass wired up)
Cross-checked every `translation_data/*_labels.tsv` against the names the patcher actually
references. Orphans = exist on disk but the code never applies them. Renders in
`qa/orphan_review/`.

| TSV | status | verdict |
|---|---|---|
| `mg4_64_labels.tsv` (45) | no pass; rendered 45 chunks, **0 changed** | **icons only** (`[no text]`) — nothing to translate |
| `mg3_labels.tsv` (123) | no pass; `mg3.R00` unpatched | **icons/onomatopoeia** (music notes) — intentional, reference only |
| `endsel_labels.tsv` (62) | no pass by this name | **superset** of `endsel_128`/`endsel_256` (both ARE patched) — reference |
| `item_list_embedded_labels.tsv` (1) | `patch_item_list` is no-op | the one row (戻る→Back) is handled by the shared `[B] Back` pass |
| `st2_labels.tsv` (6) | no pass by this name | handled inline by `ST2_LABELS` (Last Name/First Name/…) — reference |
| `market_embedded_labels.tsv` (4) | `patch_market` does **only** ch4 Back/Open Shop | ⚠ **OVERLOOKED:** ch2 `所持金`→Money, `ヶ月目`→Month never translated |
| `schedule_embedded_labels.tsv` (6) | `SCHEDULE_BUTTONS` covers **only** Back/OK | ⚠ **OVERLOOKED:** ch4 mood stamps `ハッピー/ノーマル/ワルイ`→Happy/Normal/Bad, ch1 `日(`→date never translated |

**New finding — genuinely-untranslated reachable UI text** (distinct from the Phase-2
hard-to-reach junk): the flea-market **Money / month counter** labels and the calendar
**mood-stamp + date** labels. Both screens are reachable, so they can be verified in-game
and (if wanted) translated by extending `_patch_embedded`/`SCHEDULE_BUTTONS`. Offline block
renders (`qa/orphan_review/market|schedule/*_overlooked.png`) confirm the JP but the composite
sheet layout isn't perfectly reconstructed — in-game screenshot is the clean check.

## Phase 4B — BAD-list + overlooked-label resolution (OFFLINE COMPLETE — in-game pending)

### Execution outcome (offline phase done, 2026-06-07)
Ran as a Ralph loop (14 iterations) per the user's "do the full list offline first, single
in-game boot at the end" rule. Live tracker: [`docs/phase4b_progress.md`](phase4b_progress.md).
All renderers were verified by calling them DIRECTLY on the decoded orig chunk (no per-tweak
rebuild; `tools/_*preview*.py`), then a single clean rebuild at the end.

| target | outcome | renderer (new) | gate |
|---|---|---|---|
| mg1_48 (round headers) | **REVERTED to JP** | — (skip set) | chunks byte-identical ✓ |
| mg0_128 (rankings) | **REVERTED to JP** | — (skip set) | chunks byte-identical ✓ |
| mg0_64 (Pass/Give Up/Done) | **TRANSLATED** → PASS / GIVE UP / DONE | `_render_mg0_card` / `patch_mg0_announce` | 3/3 critic PASS |
| mg_rslt_128 (ch9–18 arrivals) | **TRANSLATED** → NANA!…HELP OVER! | `_render_mg_rslt_banner` (in `patch_mg_rslt_buttons`) | objective tie-break (oval-centre); ch6 byte-identical |
| mg4_256 (9 topic banners) | **TRANSLATED** | `_render_mg4_banner` / `patch_mg4_banners` | 6/9 critic PASS + 3 objectively refuted |
| endsel_128 (31 choice cards) | **TRANSLATED** | `_render_endsel_card` / `patch_endsel_cards` | 3 representative critic PASS, all 31 clean |
| endsel_256 (31 narration) | **TRANSLATED** (un-reverted) | `_render_endsel_narration` / `patch_endsel_narration` | 3 representative critic PASS, all 31 clean |
| market 所持金 → Money | **DEFERRED to in-game** | — | composite money-bar fragment; needs save-state-1 layout (user reserved) |

Final rebuild: `roms/YNAJA4_00_patched.nds` = 40,029,896 B. Reverts byte-identical to JP;
all 5 translation groups applied; mg_rslt ch6 preserved, ch2 reverted-JP. ROM reopened in
BizHawk and navigated to "What to do" (Continue path). **HANDED OFF for user in-game
verification** of the minigame/end screens + ratification of the 2 deviations (market deferral,
mg_rslt name+"!" shortening). Method note on the mg_rslt critic contradictory-verdict trap and
its objective resolution lives in `docs/phase4b_progress.md` (T3) and `[[reference_button_method]]`.
**Nothing committed yet** (uncommitted: `translate_r00_graphics.py`, `mg_rslt_128_labels.tsv`,
this ledger, `docs/phase4b_progress.md`).

### Decisions (user, 2026-06-07)
| item | decision | notes / verify |
|---|---|---|
| market `所持金` → Money | **TRANSLATE** | ONLY the white kanji right of the coin symbol (top screen, top-right). Verify **save state 1** (market buy screen). |
| market `ヶ月目` → Month | **LEAVE AS-IS** | likely too hard; appears on the "what to do" screen. Verify **save state 2** (reference only). |
| schedule moods + date | **DEFER** | no clear read yet; note for later verification, ignore for now. |
| mg4_64 | **NO ACTION** | confirmed icons / non-text. |
| mg4_256 (9 topic banners) | **FIX offline** | un-erased JP ghosts + squashed overflow. |
| endsel_256 (31 narration) | **FIX offline** | full-sentence banners; needs multi-line render. |
| endsel_128 (31 sheets) | **FIX offline** | multi-element (panel + vertical box); per-element render. |
| mg0_64 (Pass/Give Up/Done) | **FIX offline** | restyle to match the original flashy look. |
| mg_rslt_128 (9 arrival banners) | **TRANSLATE offline** | "Xが来た!"; **MUST NOT regress ch6** (Continue/Quit already done). |
| mg1_48 (round headers) | **REVERT to JP** | leave untranslated — removes the 第N回 junk overlay. |
| mg0_128 (rankings) | **REVERT to JP** | "leave untranslated" → restore original 1位–4位 emblem. *(confirm if you meant keep current English instead.)* |

### Process (mandatory, per user)
- Every fix runs through the **/translate-button** gated loop.
- The **button-critic** subagent is used **extensively** (offline render gate on each chunk).
- **Accurate offline visualization** of every target button so the user can eyeball as work
  proceeds — current `render_r00_atlas` uses `_tile_layout` guesses that garble 256t/128t
  sheets, so an accurate per-group renderer is a prerequisite (Step 0).
- v4-only; `close_rom → patch → open_rom`; never regress a confirmed-good chunk (esp. ch6).

### Plan of action (ordered safe/quick → hard)
0. **Accurate render harness** — for each target group determine the TRUE on-screen layout
   (OBJ sprite config / BG width) + live palette. Reachable groups (market, mg0, mg_rslt) via
   BizHawk OAM/VRAM dump; hard-to-reach (mg4, endsel) via Ghidra sprite-config / tile probing.
   Output accurate orig-vs-v4 atlases to `qa/phase4b/<group>/` for eyeballing. **Gate for all
   later steps** (no fix ships on a guessed layout).
1. **Reverts** (no rendering, safest): mg1_48 → JP, mg0_128 → JP. Rebuild, assert chunks ==
   original bytes.
2. **market `所持金` → "Money"** (reachable): extend `_patch_embedded` (ch2 block). qa gate +
   critic + in-game screenshot (save state 1).
3. **mg0_64 restyle** (3 buttons): re-render Pass/Give Up/Done flashy. qa + critic + in-game.
4. **mg_rslt_128 arrival banners** (9): correct the "roulette frame" TSV mislabel, translate,
   render via the proven `_render_mg128_button`. `--skip` every other mg_rslt pass; assert ch6
   byte-identical afterward. qa + critic per chunk.
5. **mg4_256 topic banners** (9): new 256t renderer — full text-zone erase, English centered
   (short) or wrapped (multi-line). qa + critic per chunk.
6. **endsel_128 sheets** (31): per-element renderer (panel + vertical box), mg_rslt-ch6 class.
   qa + critic per chunk.
7. **endsel_256 narration** (31, hardest): multi-line wrapped render + full erase; verify fit
   and legibility carefully. qa + critic per chunk.
8. **Closure**: full clean rebuild, smoke atlas, `qa_button_render --selftest`, flip ledger
   rows to fixed/verified, commit (per item or grouped, user's call).

## Notes / open
- `scenario_chr` dialogue buttons share the SHORT/LONG template path inside
  `patch_scenario_chr`; classified NEW/HYBRID — user-confirmed excellent, low priority.
- Misread risk is rated by translated-row count (scenario_chr 577, mg1 455, shop 218,
  loc_com 107 = high). The Phase-3 skip-exploit sweep covers every TSV regardless.
- `mg3.R00` is NOT patched (narrative icons/onomatopoeia, intentionally untranslated) — no
  ledger row; its `mg3_labels.tsv` is reference only.
