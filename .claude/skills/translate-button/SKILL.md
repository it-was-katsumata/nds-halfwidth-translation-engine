---
name: translate-button
description: >
  Use when translating or QA-ing a single R00 button/label for NTR-YNAJ-JPN
  (graphics phase): rebuild the ROM with the patcher, gate the chunk
  deterministically and with the button-critic, verify in-game via the BizHawk
  MCP, then hand to the human before committing. Triggers on "translate this
  button", "fix the <X> button", "run the button loop", "QA <file> chunk N".
---

# Translate-button loop (R00 graphics)

A bounded, two-stage gated pipeline. The old auto-loop accepted broken buttons
because one lenient visual check decided everything. This version splits the
decision: a deterministic floor (`tools/qa_button_render.py`, palette-index math)
for what math does reliably, an adversarial `button-critic` for residue/glyph
judgment, and the **in-game screenshot as the authoritative gate** — because a
clean offline render does NOT prove a clean in-game render for remapped layouts
(the osyare PITFALL). Nothing commits without both gates AND the human.

## Read first (every time)
Before touching a button, read the relevant notes doc(s) — they are this
project's accumulated tribal knowledge and already encode most pitfalls:
`r00_translation_progress.md`, `r00_button_map.md`, `ui_button_style_notes.md`,
and the per-feature notes (`lr_pills_notes.md`, `yesno_dialog_notes.md`,
`osyare_button_template_task.md`). Re-apply known fixes; do not relearn them.

## Inputs to confirm
- target `FILE` (e.g. `bmp/loc_com.R00`), its ARM9 `TABLE` + `ENTRIES`, the
  `CHUNK` index, and `TILE_COUNT` (look these up in `r00_button_map.md` /
  `r00_translation_progress.md`)
- `EXPECTED_TEXT` and the text `ZONE` (96t LONG `24 168 6 26`, SHORT `45 145 6 26`)
- the `--skip` set = every patch op EXCEPT the one you're working on
- `MAX_ATTEMPTS` (default 3)

## Loop (per button)

1. **Edit + rebuild.** Make the change in `src/investigation/translate_r00_graphics.py`
   (or the relevant `translation_data/*.tsv`). Then rebuild — note the v4 file is
   separate so BizHawk can keep the old ROM open, and the patcher pre-flights a
   file lock:
   ```
   python src/investigation/translate_r00_graphics.py \
     --rom-in roms/YNAJA4_00_patched.nds \
     --rom-out roms/YNAJA4_00_patched_v4.nds \
     --skip <all other patch op names>
   ```
   If it prints `ERROR: cannot write ... file is locked`, run `system.close_rom`
   via the BizHawk MCP first, then rebuild.

2. **Offline gate (deterministic floor).** Decode the rebuilt chunk and measure
   it against the original in palette-index space:
   ```
   python tools/qa_button_render.py \
     --orig-rom roms/YNAJA4_00.nds --patched-rom roms/YNAJA4_00_patched_v4.nds \
     --file <FILE> --table <TABLE> --entries <ENTRIES> \
     --chunk <CHUNK> --tile-count <TILE_COUNT> --zone <ZONE> \
     --expected-text "<EXPECTED_TEXT>" \
     --out-json qa/<tag>.json --out-overlay qa/<tag>.png
   ```
   If `overall_pass` is false → this attempt FAILS; go to step 5 with the failed
   checks. (Hard gates: text_present, centered, body_preserved, no_overflow.)

3. **Critic gate (offline) — MUST DELEGATE.** Do NOT evaluate the button
   yourself. Use your Task / Agent tool to launch the `button-critic` subagent
   (subagent type `button-critic`) — the pass/fail decision is ITS job, not
   yours; judging inline reintroduces the self-acceptance bias this loop exists to
   prevent. The subagent starts with an EMPTY context, so the Task prompt MUST
   contain everything it needs: `stage=offline`, `expected_text`, `layout`,
   `overlay_path=qa/<tag>.png`, and the full contents of `qa/<tag>.json` pasted in.
   Wait for its verdict JSON. If verdict is FAIL → go to step 5 with `fix_hint`.
   If `PASS_OFFLINE` (remap layout) or `PASS` → proceed to step 4.

4. **In-game gate (authoritative).** The patcher already wrote v4. Then, via the
   BizHawk MCP:
   - `raw_command(action="system.close_rom")` then
     `raw_command(action="system.open_rom", params={path:"C:/ds_translation_patch/roms/YNAJA4_00_patched_v4.nds"})`.
     Do NOT rely on an old save-state slot to "see" the fix — save states preserve
     stale VRAM after a rebuild; you must reopen the ROM.
   - Navigate to the target scene using the canonical sequence in
     `NAVIGATION_GUIDE.md` (button pattern: set input → `emu_debug_frame_advance(count≈4)`
     → release → advance; touch: `input.touch {x,y}` → advance → `input.touch_release`).
     Heed the touch XOR workaround (Touch row rebound to F12 + mouse parked at 0,0;
     keys are literally `"Touch X"`/`"Touch Y"`).
   - `raw_command(action="screenshot.take", params={path:"C:/BizHawk-mcp/dumps/<tag>_ingame.png"})`.
   - **MUST DELEGATE again:** use your Task / Agent tool to launch the
     `button-critic` subagent (subagent type `button-critic`) with `stage=ingame`
     and the screenshot path (cropped to the button if possible). Do NOT judge the
     screenshot yourself. At this stage the critic returns only PASS or FAIL.
     FAIL → go to step 5.

5. **Retry or escalate.** If attempts remain, apply the specific `fix_hint`
   (e.g. "erase the right-edge ム, shift text +2px left") and return to step 1.
   If `MAX_ATTEMPTS` is exhausted: **STOP. Do not commit.** Record the failure in
   the relevant notes doc, present all artifacts (offline overlay, metrics JSON,
   in-game screenshot, both critic verdicts) to the human, and wait.

6. **Human gate.** On both gates passing, show the in-game screenshot and ask the
   human to confirm. Only the human approves the commit.

7. **Wrap up (on approval).** Update the relevant notes doc and
   `r00_translation_progress.md` (mark the chunk done; append any new pitfall/fix —
   this is what keeps the loop from relearning). Then stage and commit on branch
   `attempting-to-translate-tiles`, **excluding `.claude/` and `*.jsonl`**:
   ```
   git add <changed source/tsv/docs>      # NOT .claude/, NOT *.jsonl
   git commit -m "<FILE> chunk <CHUNK>: <EXPECTED_TEXT>"
   ```
   Stage and commit only — do not push.

## Hard rules
- The pass/fail decision is ALWAYS made by the `button-critic` subagent via the
  Task tool, at both gates. Never judge a button inline in the main session — that
  is the self-acceptance bias this loop exists to prevent. If you find yourself
  about to write a verdict yourself, stop and delegate instead.
- Never commit a button that didn't pass the offline gate, the in-game critic,
  and the human.
- The critic's eyes can FAIL a button but never override a failed hard metric.
- A clean offline render is NOT a final pass for remapped layouts (osyare 8×12):
  the in-game screenshot is mandatory there.
- One button per loop. Batching is how artifacts slipped through before.
- Calibrate the qa thresholds (`--center-tol`, `--body-keep-ratio`, etc.) on a
  few known-good and known-bad chunks; record the values in the notes doc.
