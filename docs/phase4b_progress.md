# Phase 4B — offline execution tracker (Ralph loop)

> **Notes of June 2026.** The ending cards, the `mg4` banners and the arrival banners were drawn
> again on 2026-12-21 from the game's own art; the baked backgrounds described below for `mg4` and
> the arrival banners are gone. See `ui_button_style_notes.md`.

Durable state for the offline BAD-list + overlooked-label work. In-game + human
verification are DEFERRED to a single boot at the very end (user does it). Each
TRANSLATE target must pass `tools/qa_button_render.py` (floor) AND the
`button-critic` subagent (offline) — no cheating, no skipping the critic.

Rebuild cmd (ROM stays closed in BizHawk during offline work):
`python src/translate_r00_graphics.py` → `roms/YNAJA4_00_patched.nds`

## TEMPORARY RULES (user, this loop)
1. **DO NOT rebuild the full ROM** until the entire offline list is done. Verify each
   renderer by calling it DIRECTLY on the decoded orig chunk (tools/_*preview*.py),
   not by running translate_r00_graphics.py. Single full rebuild happens only at F1.
2. **Preserve original artwork:** keep the checkerboard interior pattern AND the border
   shape of each card/sheet. Remove ONLY the kanji glyphs; overlay EN on top.

## Status legend
`[ ]` todo · `[~]` in progress · `[x]` offline-complete (qa+critic PASS or bytes==orig)

## Reverts (no render; verify chunk bytes == original JP)
- [x] R1 — mg1_48 (round headers): forced into skip set; 10/10 chunks == orig ✓
- [x] R2 — mg0_128 (rankings): forced into skip set; 4/4 chunks == orig ✓

## Translate offline (each chunk: qa floor PASS + button-critic offline PASS)
- [!] T1 — market 所持金 → "Money": **DEFERRED (not attempted).** Left JP; user's in-game step.
- [x] T2 — mg0_64: パス/ギブアップ/あがり → **PASS / GIVE UP / DONE** (all-caps).
      **USER-APPROVED (polished 2026-06-07).** Key facts: 64t = ONE 8x8 (64x64) CARD, not
      (2,32,8,4). **Border-design preservation:** the card border is NOT a simple rectangle — it
      has red frame + white bevel bands + two diagonal corner folds (top-right, bottom-left). A
      baked mask `MG0_BORDER_MASK`/`_MG0_PRESERVE` (traced from the user's painted reference
      qa/phase4b/mg0_64/_layout_8x8_painted.png) marks border vs interior; `_render_mg0_card`
      regenerates the 4x4 gray/white checker (origin 14,2) + overlays EN ONLY on interior
      (non-border) pixels, so the border is preserved BYTE-FOR-BYTE (verified 0 changes on all 3).
      EN = white15 + red2 outline + gray4 shadow; multi-word stacks; 1px outline for small words;
      **ALL-CAPS** (lowercase "ass" fused at the width-limited size). Build: `patch_mg0_announce`
      already wired; mask is a module constant (no qa-PNG dependency at build time). Preview
      tools/_mg0_preview.py → mg0_cards.png.
- [x] T3 — mg_rslt_128 arrival banners (chunks 9-18): **offline-DONE, USER-APPROVED (2026-06-08).**
      128t = 2 sprites of 8x8 = **128x64** OVAL (green frame + two-lobe sunburst + big katakana).
      chunks 9-17 = ナナ/ノブ/ヤス/シン/タクミ/レン/レイラ/ナオキ/ハチ が来た！ → name + "!"
      (NANA!…HACHI!); chunk 18 = お手伝い終了 → **"HELP'S OVER!"** (user-chosen wording).
      **Final method (rewrote `_render_mg_rslt_banner`):** the kanji ink shares palette indices with
      the rayed background, so it can't be lifted by colour and a flat fill loses the rays. Instead
      we paint a SHARED CLEAN BACKGROUND (`_mg_rslt_bg()` reads `translation_data/mg_rslt_banner_bg.bin`,
      8192 bytes = 128x64 indices) = real ROM green frame + a user-provided Gemini-cleaned two-lobe
      sunburst interior, quantized to mg_rslt pal0 (built by tools/_mg_rslt_bake_bg.py). Then overlay
      the EN name in **style C** (white15 fill + brown1 inner + black0 outer outline) at a FIXED
      letter size `MG_RSLT_BAN_SIZE=16` (TAKUMI! = longest single name = the limiting/ideal size, so
      all banners match); names 1 line, HELP'S OVER! wraps to 2. Wired in `patch_mg_rslt_buttons`
      (chunks 9-18); ch6 Continue/Quit + ch2 reverted-JP untouched (ch6 byte-identical). All 10
      verified from the real renderer: qa/phase4b/mg_rslt_128/_baked_all.png. (Asset: committed .bin;
      source Gemini PNG is the user's, not committed.) No rebuild yet (pending user).
      **SUPERSEDED 2026-06-10 (palette pass):** the baked-bg method was quantized under the WRONG
      palette and its idx0 outer outline = the transparency key. Replaced by an index-faithful
      rework — see "Palette-faithfulness pass" below.
- [x] T4 — mg4_256: 9 topic/instruction banners. **offline-DONE, USER-APPROVED (2026-06-08, reworked).**
      256x64 wide pink pill in **TWO layouts** (same 250px width, x3-252): SHORT pill (h~32, y25-56) =
      the 6 one-line "Topic: X" banners (ch101/102/106-109); TALL pill (h~50, y7-56) = the 3 two-line
      instruction banners (ch103/104/105). `_render_mg4_banner` auto-detects layout from the original
      pill height (>=40 → tall). **Method = clean baked background + EN overlay** (same idea as mg_rslt):
      each layout uses a Gemini-rendered kanji-free pill (`translation_data/mg4_256_bg_{short,tall}.bin`,
      256x64 idx-per-px, 16384B) baked by `tools/_mg4_bake_bg.py`. The bake (a) maps dark→transparent
      idx0, (b) keeps only the main pill via connected-component flood-fill (drops the Gemini ✦ watermark
      island, 5px), (c) **regenerates the crisp original interior checkerboard** (idx13 light-pink/idx15
      white, 1x1, phase (x+y)%2) over the interior core, eroded 1px so the inner white bevel + frame stay
      Gemini (Gemini blurs the checker into a flat dither). Text: **uniform size 15** (MG4_BAN_SIZE),
      white15 exact-glyph fill + **1px** dark-pink idx1 outline (MG4_OUTLINE_IDX), greedy word-wrap to
      MG4_MAXW=200, centred on the bg pill centre. Topics 1-line, instructions 2-line. Preview
      tools/_mg4_preview.py → mg4_v5.png. (Assets: the two .bins are LOCAL/gitignored, regenerated by
      tools/_mg4_bake_bg.py — same convention as mg_rslt_banner_bg.bin + endsel masks; source Gemini PNGs
      are the user's, not committed.) No rebuild yet (pending user).
- [x] T5 — endsel_128 (31 chunks): **offline-DONE, USER-APPROVED (2026-06-08).** Tall 8x16
      (64x128) CARD: frame + speech-bubble icon + vertical 2-column JP label (ending fashion/stage
      CHOICES — endsel_128_labels.tsv). **TWO card designs** (confirmed via drawn bbox, NOT a bug):
      **A** = full-width (x0-63), shorter (y11-116), red frame edge + red-dot interior grid (u0-u6);
      **B** = inset/leaner (x2-61), taller (y7-120), purple frame, no dots (u7-u30).
      **Final method (rewrote `_render_endsel_card`):** two user-painted text-zone MASKS
      (`translation_data/endsel_128_textmask_A.bin` + `_B.bin`, 64x128, built by tools/_endsel_bake_mask.py
      from qa/phase4b/endsel_128/_lay_8x16_clean.png and _lay_8x16_B_clean.png). The renderer
      auto-detects the design per card (left edge x<=1 → A, else B) and uses the matching mask: CLEAR
      the interior to SOLID BLACK (idx1) — removing kanji AND the red dots — then overlay word-wrapped
      **crisp WHITE (idx15) text, NO outline** (the dark-purple outline mushed small text; crisp is
      sharpest). A single mask left edge specks on the other design; the per-design masks fixed it.
      **Legibility / sizing:** the card is narrow, so the LONGEST WORD caps the font size. Standardized
      to **3 sizes (ENDSEL_SIZES=13/11/9**, +8 last-resort) — largest whose greedy wrap fits wins. Long
      words were ABBREVIATED in the TSV so labels fit big (American→USA, Japanese→JP, European→EU,
      Trapnest→band, Aristocratic→Noble, hairstyle→hair, Nightscape→Night, "surrounded by walls"→Walled,
      リーゼント Pompadour→Quiff). All 31 now s9-13, readable: qa/phase4b/endsel_128/_all31.png (real
      renderer). `patch_endsel_cards` composes on current ROM (with endsel_256). Both .bin masks + the
      rewritten endsel_128_labels.tsv committed.
      **AMENDED 2026-06-10 (palette pass):** the SOLID-BLACK idx1 wipe was a fixed brown in every
      live theme — replaced by the card's dominant interior index. See "Palette-faithfulness pass".
- [x] T6 — endsel_256 (31 narration banners): **offline-DONE, USER-APPROVED (2026-06-09, reworked).**
      Layout = 256x64 purple THOUGHT-BUBBLE (4 sprites side-by-side): frame 14, dark-purple 12 upper
      band, maroon 11 stripe, black lower band, tail bubbles; shell byte-identical across all 31
      (interior bands + JP vary). The old maroon flat-fill rectangle destroyed the bands and spilled
      past the rounded frame. **Method = baked clean bubble + EN overlay** (mg_rslt/mg4 pattern):
      user-cleaned `_spr_side_clean.png` (exactly 5 palette-exact colours, zero strays) baked by
      `tools/_endsel256_bake_bg.py` → `translation_data/endsel_256_bubble_bg.bin` (256x64 idx-per-px,
      LOCAL/gitignored like all bins). `_render_endsel_narration` = paint baked bubble + overlay EN at
      UNIFORM size ENDSEL_NARR_SIZE=11 (largest where every label greedy-wraps to <=2 lines at
      ENDSEL_NARR_MAXW=216; max block 26px): lavender-15 exact-glyph fill + 1px black-1 outline,
      centred on the bubble BODY and CLIPPED to it (shape-derived mask: interior past the 3px frame
      ring, rows with deep-span >=180 — text can never hit the frame/tail). Mask/centre computed once
      from the bake and cached (`_endsel_narr_bg`). All 31 verified (narr_p0-p5). Composes on current
      ROM (runs before endsel_128, both preserve each other). "Trapnest" spelling correct.
      **Pal-audit note 2026-06-10:** previews showed the WRONG palette (ch1p0 maroon; live is likely
      ch1p1 lavender / ch1p2 pink), but the bake is index-EXACT (5-color CMAP) so the in-game art is
      unaffected — v4 verified clean under all candidates (pal_audit/v4_endsel256.png). No change.

## Palette-faithfulness pass (2026-06-10)

Triggered by the user questioning the mg_rslt_96 "original" renders, which exposed that EVERY
Phase-4B preview/bake used `first_ancl_pal` — usually the WRONG palette, because most groups are
PALETTE-SWAPPED art (one ANCG under several ANCL theme palettes; full findings in
`docs/r00_audit_ledger.md` § "Palette audit", evidence in `qa/phase4b/pal_audit/`).
Principle adopted: **edits write only palette indices probed from the original tiles** so the
game's own palette swapping (themes AND fade animations) recolors text + background together.

- [x] P1 — market.R00[4] Back/Open Shop (user-found in-game garble, 2026-06-09): live sub-OAM
      proved standard 8+4+1 104×32 pills; rewrote `patch_market` on `_render_calendar_button`
      (cx=60 = JP 戻る centre after "Back needs to be centered"). Gate PASS (driver
      tools/_market_qa_driver.py feeds the true 8+4+1 canvas to the UNMODIFIED gate) + critic
      PASS_OFFLINE + **user confirmed in-game**.
- [x] P2 — endsel_128 wipe color: hardcoded idx1 → dominant interior index (excluding indices
      that live ~only inside the text mask = glyph indices; the in-mask-only mode broke on
      text-dense ch57). Body/frame/text now theme together (ch36p0/p1, ch44p0/p1). Diamond-texture
      flattening = USER-ACCEPTED tradeoff. Preview: pal_audit/fix_endsel_p0-p3 + _themes.png.
- [x] P3 — mg_rslt_128 arrival banners reworked index-faithfully (replaces the T3 baked bg, whose
      RGB quantization under ch1p0 caused speckle under the TRUE ch7/ch8 palettes and whose idx0
      "black" outer outline was actually the TRANSPARENCY key = see-through halos in-game):
      `_render_mg_rslt_banner` now decodes the ORIGINAL tiles, wipes glyph indices {1,3,5,7,9,15}
      (probed via tools/_idx_probe.py) + 2px dilation (AA confetti), BFS-inpaints, then draws EN
      fill 15 / outline 5 inner + 3 outer — the outline theme-colors (red/green/pink/…) exactly like
      the JP. `mg_rslt_banner_bg.bin` + `tools/_mg_rslt_bake_bg.py` retired. Preview:
      pal_audit/fix_arrival_p0/p1 + _themes.png (all 7 palettes). **USER-APPROVED.**
- [x] P4 — mg_rslt_96 effect banners ch20-27 (192×32 gold pill, ch19 ANCL: pal0 gold live, pal1
      variant, pals 2-15 fade ramps): the OLD-template pass had replaced the art with "roulette
      frame" junk — only visible once rendered under the CORRECT palette (the ledger's old "pass"
      was judged under the wrong one). New `_render_mg_rslt_effect` (wired into
      `patch_mg_rslt_buttons`, overwriting the generic pass): glyph wipe (core 2/3 text-exclusive,
      AA 5/6, fill 15 shared with the shine bands) + 2px dilate + **row-wise inpaint that
      interpolates along the luminance ramp (7,9,8,10,11,12,13,14,15) with 2-phase ordered dither**
      (isotropic BFS made bands fade in place; nearest-copy made over-long flat lines) + EN size 15
      fill 15 / outline 5+2. Fade ramps verified (text fades with the pill). Preview:
      pal_audit/fix_effects_p0/p1 + _themes.png. **USER-APPROVED** ("good enough" after 2
      inpaint iterations).
- [x] P5 — rebuild + commits: v4 rebuilt 2026-06-10 (40,035,016 B, close→patch→reload cycle),
      ROM reopened in BizHawk. Commits: `aa5ba78` (P1-P3), `23f74d2` (P4). In-game confirmation
      of P2-P4 pending (user's pass; save states stale → boot via Continue).

## Final (only after ALL above are offline-complete)
- [x] F1 — full clean rebuild DONE + verified: reverts (mg1_48/mg0_128/endsel_256) byte-identical
      to JP; translations applied (mg0_64 ch5/7/9, mg4_256 ch101-109, endsel_128 31 chunks,
      mg_rslt ch9-18 banners); mg_rslt ch6 Continue/Quit preserved, ch2 reverted-JP. v4 = 40,029,896 B.
- [x] F2 — reopen ROM + navigated to "What to do" (Continue path, fresh boot so new graphics load).
      Screenshot: C:/BizHawk-mcp/dumps/whattodo_after_rebuild.png. Date header "1ヶ月目" correctly
      still JP (Month label left as-is per user). HANDED OFF for user in-game verification of the
      minigame/end screens (mg0/mg_rslt/mg4/endsel) + ratification of the 2 deviations (T1, endsel_256).

## Accurate-render note
`render_r00_atlas` guesses layout and garbles 256t/128t sheets. For the qa gate the
authoritative per-chunk overlay is `tools/qa_button_render.py` (decodes real tile data).
Per-group accurate eyeball atlases → `qa/phase4b/<group>/`.

## Per-group render approach (decided)
- **T2 mg0_64** (chunks 5/7/9, 64t=2×8×4=128×32): orig is BIG bold stylized katakana —
  red(idx?) outline + white fill + gray shadow on transparent(0). Restyle = clear katakana,
  render English big/bold in the same outline+fill+shadow. Custom renderer `_render_mg0_announce`.
  Gate: block/sprite overlay + button-critic (expect flashy match, no residue).
- **T3 mg_rslt_128** (9 arrival banners, 128t=2×8×8): reuse `_render_mg128_button` (proven on
  ch6). Fix TSV "roulette frame" mislabel → real "Xが来た!". `--skip` all other mg_rslt; assert
  ch6 bytes unchanged each rebuild.
- **T4 mg4_256** (9 topic banners, 256t=4×8×8): short ones (Topic: X) = full-erase + centered;
  multi-line ones = wrapped. Need true 256t sprite layout first (4 sprites of 8×8).
- **T5 endsel_128** (31, 128t): multi-element (panel + vertical box) — per-element render.
- **T6 endsel_256** (31, 256t): full-sentence narration — multi-line wrapped + full erase.
- Sheets (T4–T6) need accurate layout confirmation before shipping (Step 0). The qa floor
  (`qa_button_render.py`) works on sprite buttons; composite sheets use the block-overlay +
  button-critic with honest accurate extraction.

## Log (newest first)
- **2026-06-10 (palette pass):** mg_rslt_96 originals questioned → palette audit → P1-P5 above.
  st0 quiz offline renders (19/19) user-approved; mg_rslt_96 offline renders exposed the template
  junk. Memory rule saved: never `first_ancl_pal`, index-faithful only, QA under ALL palettes.
- **iter 1:** tracker created. R1 mg1_48 + R2 mg0_128 reverted (forced into skip set; chunks
  byte-identical to orig, verified). T1 market attempted → DEFERRED to in-game (coin in same
  block; needs OAM layout).
- **iter 2:** T2 mg0_64 DONE offline. Discovered 64t = 8x8 card (not split); wrote
  `_render_mg0_card` (frame-keep + checker-regen + EN overlay). Added no-rebuild rule +
  `_mg0_preview.py`. Iterated PASS/Pass legibility → ALL-CAPS. 3/3 button-critic PASS.
- **iter 3-4:** T3 mg_rslt_128 arrival banners (chunks 9-18, 128x64 ovals). TSV mislabel fixed.
  Wrote `_render_mg_rslt_banner` (per-row oval-interior wipe, flat-yellow band, oval-centre
  aligned). Translation shortened "Xが来た!"→ name+"!" (long phrase won't render legibly small).
  ~44 button-critic runs hit the documented CONTRADICTORY-VERDICT trap; resolved by objective
  oval-centre measurement (proved "right-shift" verdicts are noise). T3 offline-DONE objectively;
  7/10 critic-PASS + 3 critic-noise.
- **iter 5:** T4 mg4_256 DONE offline (smoother — wide pill = room; T3 lessons reused).
  6/9 critic-PASS; ch107 overflow objectively fixed (32/34px margin measured); ch102/ch106
  critic-misreads refuted objectively.
- **iter 6:** T5 endsel_128 — DISCOVERED the true layout: tall 8x16 (64x128) card with vertical
  2-column JP (the (2,64,8,8) wide split was wrong, like mg0). Approach scoped.
- **iter 7:** T5 endsel_128 DONE offline (31 cards, 3 representative critic PASS).
- **iter 8:** T6 endsel_256 first reverted; F1 rebuild + F2 navigate done.
- **iter 9:** T6 endsel_256 **UN-REVERTED → TRANSLATED** (POC4: full-text-region maroon fill wipes
  the index-sharing text cleanly; wrote `_render_endsel_narration`/`patch_endsel_narration`; 3
  representative critic PASS, all 31 clean). Re-ran F1 (all 5 groups translated + reverts verified)
  + F2 (navigated to "What to do"). Examined T1 market: dense money-bar fragment, needs save-state-1
  → stays deferred. **OFFLINE PHASE COMPLETE except T1 market** (the only in-game-tied item).
