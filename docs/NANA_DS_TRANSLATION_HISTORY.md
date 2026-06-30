# Reverse-Engineering NANA: A Solo Fan-Translation, March–June 2026

## Before we start

A word about what this is and who wrote it, because both are a little unusual.

I'm one person, and all of this happened in my free time, around a full-time job. I have a master's
in robotics engineering, and for the last four years my job has been robotics software test
automation. This mostly means I'm the person who decides if a system really does what
it's supposed to and builds the tooling to check it, again and again. I had played plenty of
Nintendo DS games in my youth, but I know nothing about how games are made. I still barely know what a 
tile is, or an overlay, or how Japanese text gets drawn on a screen. What little I know is the hobbyist kind: 
modding games and poking at single-player ones with CheatEngine. I did this project because I had bought my
wife a physical copy of *NANA: Live Staff Daiboshuu!* as a surprise gift. I quickly found out
that no English translation existed, and wanted her to be able to play it. I gave myself the goal of making
the game playable in English before her birthday, if LLMs were up to the task for me to complete my goal.

Translating the text was the core goal. The pre-rendered button and menu art, the "tiles" work that
fills a good part of this logbook, was a stretch goal I took on. With the buttons still in Japanese 
you have to memorize what each one does, which is neither easy nor fun. Translating them is what
turns the game from merely readable into genuinely playable.

This project was very hard, and almost none of the hard parts were done by me directly. The reverse 
engineering, the ARM disassembly, the Ghidra spelunking, the Python, the cracking of a custom text
encoding: that was the LLMs. I never read or audited the code they wrote. Not really, not once. 
What I did was the thing I actually know how to do best, test. I checked outputs, not source.
I playtested the game many times in emulation and on my New 3DS LL, I looked at a lot of offline
button renders, and I decided whether things were looking and working right. When it didn't, I
pushed back and we went again. That is test automation in a nutshell: you don't read every line of
the thing under test, you pin down the behavior, build gates around it, and refuse to trust anything
you haven't watched work. Four years of experience doing that, plus a couple of years of LLM
"vibe coding," is the whole of what I brought.

So read this as a logbook of a collaboration between a skeptical tester and a tireless engineer who
happened to be a language model. The breakthroughs are real; so are the dead ends, and I've kept
both, because the dead ends are where most of the learning lived. None of it would have happened
without the LLMs. And, I'll claim this gently, none of it would have shipped without someone
refusing to believe the output until the game proved it on real hardware.

One last thing I want to mention is that there's still a lot of JP in the game. Translating all the
tiles is something that's very hard to do for LLMs and I tried as many angles as possible to get this
working in an automated fashion. Making a button critic and skill helped a lot, but buttons still
needed rounds of refinement. The only moment I felt like I was truly close to fully automating the
tile translation pipeline was in the three days that I was able to use Fable. My very limited hands
on had me excited for the continued work on translating the tiles, but after it was taken down for the
public, Opus 4.8 just wasn't up to scratch for what is left to translate to EN. Nevertheless, I am 
impressed by how far I was able to go in under 150 hours and with the LLMs mostly working autonomously
while I did other things.

---

> *Note on authorship: the "Before we start" section above is written by me, the project's author.
> Everything after it was written by Claude Opus 4.8, reconstructing the project from most of its
> source archive of chat logs, reverse-engineering transcripts, and the repo's git history, docs,
> and memory files. This is the short version. A condensed version for general reading is 
> `NANA_DS_TRANSLATION_HISTORY_SHORT.md`.*

---

## Contents

- **Part I: Reverse-engineering the text**
  - The Naive Plan and the Wall It Hit
  - Cracking the Encoding, Live
  - The Ghidra Pivot and the Decoder Chase
  - The write-BP dead end and the DMA trap
  - The false two-stage pipeline theory
  - The 0x218-byte ROM offset error
  - The struct at `0x02072FF8`, the file table
  - The execute-BP breakthrough and byte-perfect verification
  - CHARA.R00, the misidentification
  - The Shape of the Thing
  - Identifying 7,527 Glyphs: The Encoding Table and the People Who Built It
  - The Problem the Decoder Left Unsolved
  - The Transcription Tool and the Grouped-Ranges Breakthrough
  - The Gemini Thread: Frankenstein Radical Decomposition
  - The Trigram Model and the Composite Confidence Architecture
  - The Final Numbers
- **Part II: The engine**
  - The Text Engine and Build Pipeline
  - The engine nobody had to build: "JP control flow, EN text bank"
  - The extractor's false starts and the 5-signal solution
  - From extractor to ROM: the seven-step pipeline
- **Part III: The graphics**
  - The second project: pre-rendered graphics, the method, and what it cost to learn it (May 18 – June 6)
- **Part IV: The toolchain and the way of working**
  - The Infrastructure Layer: Tools, Agents, and the Memory That Held It Together
  - The BizHawk Bridge: From Screenshot-Narration to a Model That Played the Game
  - Automating the Loop: The Deterministic Gate, the Adversarial Critic, and the Skill
  - How the Work Was Organized: Tools, Models, Worktrees, and Memory
- **Part V: The audit**
  - The audit's four phases
  - The BAD list and what each item actually was
  - The two conscious reverts, verified byte-identical
  - The contradictory-verdict trap and objective tie-breaking
  - Phase 3 and the nine confirmed misreads
  - The map u10 false positive
  - The TRAPNEST standardization
  - The palette audit and the first_ancl_pal problem
  - The eight findings and how they were reached
  - The two format cracks that unlocked the findings
  - The orphan-TSV audit and the market/schedule misses
  - Three user-ratified tradeoffs
  - Zero bad EN renders and the version-suffix retirement
- **Coda: where it ended up, and what it taught me**

## Part I: Reverse-engineering the text

### The Naive Plan and the Wall It Hit

It started on **March 22, 2026**, with a question to Grok: was there an English patch for the Japan-only Nintendo DS game *NANA: Live Staff Daiboshuu! Shoshinsha Kangei*? There wasn't, nothing on Romhacking.net, nothing on GBAtemp. The follow-up question was whether a solo hobbyist with a 4080 GPU and Cursor could make one. Grok's answer was encouraging and, in retrospect, wrong in every particular that mattered: dump the Shift-JIS text with CrystalTile2 and an `ndspy` script, batch-translate through a local model in the NANA voice, repack with pointer fixes, done in a few weekends. Scope it to the early hours of the game, use Windows, and it was a weekend win.

That confident, conventional plan, *the text is Shift-JIS in some archive; go find it*, was the trap the next two weeks would spring.

The first real code appeared in Cursor the same day: an `ndspy` extractor that unpacked the NitroFS and dumped `arm9.bin` and `arm7.bin`. One thing came free immediately: the game has **zero** ARM9 overlays, so the usual overlay-hunting approach was irrelevant from the start. The ROM's layout was visible right away, a `bmp/` subdirectory full of `.R00` files, an `arm9.bin` of roughly a megabyte, and nothing that looked like a scenario folder. That absence was the first hint that the conventional plan had misread the target.

#### The three-phase scanning pipeline and what each tool actually did

The first week was orthodox text extraction. `scan_for_text.py` swept every file for Shift-JIS sequences with optional LZSS decompression for `0x10`/`0x11` headers. `identify_headers.py` checked each `.R00` for known archive magic bytes (SCRP, TEXT, MESG) and found none. Then came a more sophisticated three-phase pipeline.

`visual_xray.py` slid a 256-byte window over every file, computing Shannon entropy alongside Shift-JIS density and UTF-16LE density at each step (stride 32 bytes). The intent was to find regions where character-encoding density was high enough to indicate real text even in the presence of binary noise. `scrape_to_json.py` consumed regions that scored above threshold and extracted text using bridge logic that allowed one or two invalid bytes between valid Shift-JIS sequences, a deliberate tolerance for minor encoding artifacts. `probe_r00_records.py` and `validate_r00_pointers.py` targeted the `.R00` files specifically: `probe_r00_records.py` scanned `scenario_chr.R00` and found zero candidates; applied to `chara.R00`, it surfaced 300 deduplicated fallback candidates with low pointer-validation ratios.

The scraper returned **168,534 candidate strings** across the full ROM. Every single one was noise. The reason deserves stating plainly: the `.R00` graphics files store 4bpp pixel data, four bits per pixel, packed into bytes, and four-bit nibbles in the range `0x80`–`0xFF` overlap completely with the first-byte range of Shift-JIS two-byte sequences. A file that is nothing but tile graphics will score high on a Shift-JIS density heuristic because roughly half its bytes happen to be valid Shift-JIS lead bytes. The entropy classifier couldn't distinguish 4bpp pixel data from interleaved encoding; the pointer-probe on `chara.R00` found a graphics offset table, not a text pointer table; and the 168,534 strings were pixel data that coincidentally validated as Japanese characters. The tools weren't broken. They were answering the wrong question.

#### The decisive negative result

The wall was hit cleanly on **March 30**. Exhaustive targeted searches for words that *had* to exist somewhere in the ROM (ナナ, セーブ, ロード, はい, いいえ) were run across every `.R00` file and across `arm9.bin`, in both Shift-JIS and UTF-16LE. The result was **zero hits.** Not a handful of misses, not noise-adjacent hits: zero.

The conclusion was unavoidable, and it became the keystone of everything that followed: **there is no plaintext anywhere in this ROM.** The text lives in a custom, game-specific encoding. Two hypotheses formed: that text was inside LZSS-compressed chunks not yet decompressed, or that it was stored as bitmap-font tile indices rather than character codes, and both turned out to be partly right. Grok's off-the-shelf plan was dead, and with it the idea that this was a translation project at all. It was going to be a reverse-engineering project that happened to end in translation.

---

### Cracking the Encoding, Live

If the text wasn't in the files statically, it had to be reconstructed from the game *running*. The work pivoted to live RAM, beginning with DeSmuME save-states in mid-April. The approach was straightforward: save a state mid-dialog, dump the 4 MB of main RAM, and search for patterns.

#### The relative-pattern bootstrap

The initial problem was circular: searching for specific Japanese strings required knowing the encoding, but building the encoding table required finding strings first. `relative_search.py`, written on **April 17**, broke that loop. Rather than searching for character values directly, it searched DeSmuME `.dst` save-state dumps for *structural* patterns, specifically, the relative deltas between consecutive bytes that would appear if a word contained a repeated character, regardless of what encoding was used. A word like ナナ, where the same character appears twice, produces a predictable pattern in whatever encoding the game uses: two consecutive byte-pairs (or single bytes) with equal values separated by a fixed stride. The search didn't need to know what byte represented ナ; it only needed to find a position where the same encoded value appeared twice at the expected distance for a two-character name. This was a pure bootstrap technique, finding custom-encoded strings with no prior knowledge of the encoding, and it confirmed that encoded text existed in RAM before a single table entry had been established.

#### DeSmuME runs out of road: the no$gba switch

The plan was to chase the text with a write breakpoint on the dialog tilemap at `0x021BA4F2`. DeSmuME's breakpoint manager refused to cooperate: it accepted no size parameter, couldn't specify ranges, and had no support for conditional expressions or write-by-value filtering. The model recommended switching to **no$gba Debug** (made free in 2024 by Martin Korth), specifically for its range-breakpoint syntax, `[021BA4F2..021BA640]!` to catch any write within the dialog tilemap window, and `&& r1!=0`-style conditions to filter out zero-fills.

That switch happened **mid-session on April 20** while trying to isolate the first non-zero tilemap write. The first thing no$gba caught under the new watchpoint was not the glyph renderer. The disassembly showed a memfill loop, `strh r1, [r0], #2h` with `r1=0`, zeroing roughly 940 bytes starting at `0x021BA500`. The game clearing the old dialog box before drawing the next message. Useless for finding the renderer directly; not useless at all for finding the script buffer.

#### The memfill false-start and what `r6` revealed

The right response to catching a memfill was to look at the *saved registers* in the call frame rather than the memfill itself. Among the live registers visible at that pause was `r6 = 0x020CF776`, an address in a region of main RAM that had never appeared in any prior dump. The model flagged it immediately as a strong candidate for the next-message script-interpreter PC, a pointer being threaded through the call chain from a higher frame.

Opening the Memory Viewer at `0x020CF700` confirmed it. The dump showed 256 bytes of structured data unlike anything seen before: dense `92 XX`, `93 XX`, `94 XX`, `95 XX` byte pairs mixed with `11 57 40 XX` multi-byte opcodes and `FF F8`, `FF 60` terminators. The `92/93/94/95` first-byte values sit squarely in the Shift-JIS kanji first-byte range (`0x92 0x3D` is 慎 in Shift-JIS, `0x93 0x3A` is 道, `0x94 0x80` is 派) and for a few minutes it looked like standard Shift-JIS had simply been missed by the density classifier because of interleaved command bytes. That hypothesis was tested and discarded within the hour: the command-byte structure (`11 57 80 XX`, `11 57 40 XX`, `11 57 41 XX`) was not Shift-JIS-compatible, and the page-value range spanned only `0x90`–`0x9F`, not the full `0x81`–`0xEF` of standard Shift-JIS. This was NANA's own encoding, not Shift-JIS by coincidence.

A read breakpoint on `0x020CF776` was set immediately. It fired at PC `0x0202A120`, two instructions past an `ldrsb r4, [r9]`, the script interpreter fetching the next opcode byte. The registers showed `r9 = 020CF776` (live script PC), `r6 = 020CF776` (preserved copy of script start), `r7 = 021D0E00` (decoded-output buffer). The call stack bottomed out at `0x02029CB4`, the script interpreter entry, confirming the full call chain: `0x0201C640` (scene runner) → `0x0202F64` (dialog state machine) → `0x0202D0C` (message handler) → `0x020409D0` (command dispatcher) → `0x02029CB4` (interpreter entry). The encoding's existence and shape were simultaneously confirmed.

#### The encoding boundary and the copy-loop finding

The critical dispatch instruction was on screen during that same no$gba session:

```asm
0202A0F0  cmp  r0, 90h          ; encoding boundary
0202A0F4  strb r4, [r7], 1h     ; always store byte to output
0202A0F8  movscs r5, r4         ; if byte >= 0x90, save as page register
```

The `cmp r0, 0x90` was the encoding boundary: bytes below `0x90` were single-byte control codes and kana indices; bytes at or above it were two-byte `(page, index)` codes, the page byte selecting one of sixteen pages (`0x90`–`0x9F`) and the following byte indexing the character within that page. Terminators, newlines, and a command escape (`0x11`) rounded out the control set.

A dump of the interpreter's output buffer at `0x021D0E00` shortly after revealed something architecturally important: the output was byte-for-byte identical to the input script buffer. The copy loop performed **no transformation**. This ruled out a separate in-RAM encoding layer between the script bytes and the glyph renderer, and established that actual glyph rasterization happened in a batched pass when the dialog box opened, not during per-byte interpreter dispatch. The script bytes intercepted at `0x020CF776` were the *original* encoding, not an intermediate form. That would matter enormously when the text-hook architecture was designed later.

#### The TMGS XOR detour

While examining the project directory, a `third_party/TMGSScenarioTools` folder turned up, a tool for *Tokimeki Memorial Girl's Side*, another Konami DS game, which used an XOR cipher over its script files. The plausibility was real: same publisher, same era, Konami's DS titles were known to share engine families, and the tools folder had apparently been collected in the belief that NANA might share the format. The detour ran from **April 18 to April 20**: the XOR was attempted on the RAM buffer at `0x020CF776` against all 256 possible single-byte keys, and the result checked for valid UTF-8 in every case.

No key produced valid text. And it wasn't merely the wrong key. The two-byte page-selector architecture of NANA's encoding is structurally incompatible with a simple XOR: any XOR of a valid `(0x9X, 0xYY)` pair with a fixed single byte produces two bytes in ranges that don't correspond to recognizable character sequences in any standard encoding, and there was no plausible key that could simultaneously rationalize the command opcodes (`0x11 0x57...`) and the glyph pairs. The encoding was NANA's own; the TMGS tools were irrelevant.

#### Five paired dumps and the empirical table

With the encoding structure established, the table was built empirically. On **April 21**, five paired sessions produced `sample_01.bin` through `sample_05.bin`, 64 KB each, dumped from no$gba at `0x020CF000`, alongside screenshots of the on-screen dialog at the moment of each dump. The method was direct: read the on-screen Japanese character by character, find the matching byte pair in the hex dump at `r9`'s offset, record the mapping. The first confirmed entries included:
`ん = 92 63`, `？ = 93 86`, `そ = 92 29`, `う = 13`, `か = 1b`, `す = 27`, `ヤ = 93 2a`, `ス = 92 7b`. Roughly forty entries were confirmed through this pass and recorded in `text_dumps/encoding_inferred.tsv`.

The font-bank switch revealed itself here as well: byte `0x1d` appeared to map to two different characters across different dumps, `（` in one capture, `く` in another. This was initially confusing until the bank-select command `CMD 57 80 00/01` was understood: a `0x80 00` argument switched to bank 0, where `0x1d` rendered as `（`; a `0x80 01` argument switched to bank 1, where it rendered as `く`. The same single byte could mean different things depending on font-bank context.

#### The VRAM tile viewer and the dynamic-scratch-buffer proof

In parallel with the script-buffer work, DeSmuME's tile viewer had been showing BG1 font tiles at VRAM `0x06010000` (char base `0x0601C020`; screen base `0x0600E800`). The glyphs were confirmed as 16×16 composites, four 8×8 tiles in 4bpp mode arranged in a 2×2 grid per character. The obvious question was whether VRAM held a persistent, sorted font sheet that could be reverse-mapped back to the encoding. The answer was no, and the proof was direct: the repeated character い in the phrase いらっしゃい。appeared at *different* VRAM tile indices across frames. Same character, different physical tiles, frame to frame. Whatever the font cache was, it was a dynamic scratch buffer, not a persistent sorted sheet, and there was no path from on-screen tile indices back to encoding values.

#### Autocorrelation and the 128-byte glyph-entry size

The question of how large each glyph entry was, needed to correctly slice the RAM font data, was answered by autocorrelation. Around **April 22**, a lag-correlation was run over 4 MB main-RAM dumps, looking for periodicity by computing the sum of matching bytes between the dump and a copy shifted by lag L, across all practical lags. Peaks appeared at lag-128 in two regions: `0x020f2000` and `0x021ce000`. The number 128 was then confirmed against the physics: a 4bpp 16×16 tile is four 8×8 sub-tiles at 32 bytes each, totaling 128 bytes per glyph. The autocorrelation had found a structure whose size it could measure without knowing what that structure was, a replicable technique that required no prior knowledge of the format.

#### Encoding category ranges confirmed

By **April 26**, the empirical table had reached 1,048 confirmed entries, and the two-byte encoding space had been mapped to Unicode character categories well enough to commit them to `docs/encoding_category_map.tsv`. The confirmed ranges, user-verified against on-screen characters:

| Range (inclusive) | Category |
|---|---|
| `0x90.0x80` – `0x91.0x19` | half-width katakana |
| `0x92.0x11` – `0x92.0x63` | hiragana |
| `0x92.0x65` – `0x93.0x3A` | full-width katakana |
| `0x94.0x15` – `0x9D.0x2F` | kanji |

This category map was the bridge between "forty empirical entries" and "tractable glyph identification." Without knowing which page ranges held kanji versus kana, the grouped-range picker used later to make sense of thousands of unidentified glyphs couldn't have been constrained. The kana problem was solved; the kanji problem was not yet, but the shape of the kanji space was now known.

---

### The Ghidra Pivot and the Decoder Chase

The manual loop, set a breakpoint in no$gba, dump RAM, screenshot the register panel, describe it to a model in text, iterate, was slow and lossy in ways that only became apparent after weeks of it. On **April 25**, a second Grok conversation named the fix: stop narrating screenshots and give the model the binary directly through **Ghidra + GhidraMCP**, driven by Claude Opus. That one change, from dynamic screenshot-chasing to static decompilation that an agent could query, is the hinge of the pre-git era. Everything that followed moved faster.

It paid for itself immediately on the hardest sub-problem: how the LZSS-compressed font and text actually decoded.

### The write-BP dead end and the DMA trap

The obvious approach to finding the decoder was a write breakpoint on the decoded-tile address, wait for the decoder to write output and catch it mid-write. The write breakpoint was set on `0x021C7158`, identified as the cart-read destination from earlier analysis. Every hit had PC in the ARM9 BIOS at `0x01FF8230`. That address is the NDS BIOS DMA handler, not any game code.

This was a fundamental confusion about NDS memory architecture: DMA transfers bypass CPU write breakpoints entirely. The cart-read loads raw compressed data to `0x021C7158`, and the copy from that buffer to VRAM goes through DMA3, not CPU stores. Any write breakpoint on addresses in the `0x021C7xxx` region would catch only DMA, because the CPU decoder was writing *somewhere else entirely*, the DMA was only moving the already-decoded output. After multiple sessions confirmed that read BPs on `0x021C7xxx` always caught DMA (PC always `0x01FF8230`), the write-BP strategy was formally abandoned.

### The false two-stage pipeline theory

For several sessions in late April, the working theory was that the `.R00` container had a two-stage pipeline: first an RLE pre-processing step (method 03 in the known Konami R00 format, also present in `r00_decompressor.py`), then LZSS decompression of the result. The theory had a specific motivation: `chara.R00`'s header byte `0x85` matched the Konami R00 RLE format header, and when the offline LZSS decoder was tested against the captured `chara_R00_off_34000.bin` dump, only about 47% of output bytes matched the expected decoded data. A 47% match suggested the algorithm was broadly right but the source data was wrong, and the wrong-source hypothesis fit neatly with a theory that the RLE stage was pre-processing the ROM bytes before the LZSS decoder ever saw them.

The R00 decompressor was run on the `chara.R00` chunk, its output fed to the LZSS decoder. The result didn't match the RAM at `0x021C6F40`, only 3 of 32 header bytes aligned. The two-stage theory was false. The header byte resemblance was coincidence. But the theory had been plausible enough to consume real time before it died.

### The 0x218-byte ROM offset error

The 47% match had a different, simpler cause. The offline test had been using `chara_R00_off_34000.bin`, a dump captured at ROM offset `0x34000`, a round-number guess for where chunk 13 of `chara.R00` began. The true offset was `0x33DE8`. The discrepancy was exactly **0x218 bytes**.

The true offset was revealed by a breakpoint on the ROM loader function at `0x0201BF24`. When that BP fired, register R1 held `0x00033DE8`, the actual file offset being cart-read. R2 held `0x0000276D`, the actual compressed size (10,093 bytes). The round-number guess had been wrong by 536 bytes. Once the BP at `0x0201BF24` exposed R1 = `0x33DE8`, re-running the offline decoder against `chara.R00[0x33DE8 : +0x276D]` immediately hit 100%.

### The struct at `0x02072FF8`, the file table

The BP at `0x0201BF24` also exposed R0 = `0x02072FF8`, a struct pointer. Dumping 256 bytes at that address produced what turned out to be the complete chunk directory for `BMP/CHARA.R00`:

- `+0x00`: total file size / flags
- `+0x08`: filename string `"BMP/CHARA.R00\0"`
- `+0x1C`: 65 pairs of `(u32 compressed_size, u32 file_offset)`, one per chunk

This was the Rosetta Stone for the file. Chunk 13 entry: offset `0x033DE8`, compressed size `0x276D` (10,093 bytes). The 0x218 error was instantly diagnosable from this struct: the captured `chara_R00_off_34000.bin` had been taken at cumulative offset `0x34000`, which was `0x218` past the real chunk boundary at `0x33DE8`. With the struct parsed, every chunk in `chara.R00` had a known offset and size, the ROM loader's behavior was fully understood, and there was no mystery pre-processing stage. The ROM data at `chara.R00[0x33DE8]` was directly the LZSS bitstream.

### The execute-BP breakthrough and byte-perfect verification

The path to the decoder that finally worked was an execute breakpoint on the decoder's inner loop at `0x0201DD6C`, the `blt 0x0201DD8C` branch instruction that dispatches literal runs versus back-references. Setting an execute BP there and triggering a dialog event caught the CPU decoder directly, with PC squarely in game code rather than BIOS.

The registers at that hit told the complete story:

| Reg | Value | Meaning |
|---|---|---|
| R5 | `0x021C6F44` | Source pointer (4 bytes past the BE24 header) |
| R4 | `0x021C96C0` | Output base |
| R0/R3 | `0x00006950` | Decompressed size (26,960 bytes) |
| R1 | `0x021D0010` | Output end (R4 + R0) |
| R7 | `0x021C6F40` | Source arg (glyph cache base) |
| R12 | `0x0000000E` | First control byte (literal run of 15) |

The LZSS source was at `0x021C6F40`, not `0x021C7158`. The cart-read had loaded the raw compressed data there, and the CPU decoder read directly from that buffer. Earlier write-BP attempts on `0x021C7158` had been watching the wrong address entirely. That region was where *DMA* subsequently moved decoded tiles to VRAM, not where the decoder wrote.

With R5 pointing 4 bytes into the buffer (past the 3-byte BE24 header and past the first control byte already loaded into R12), and with the full 12 KB source dump captured at `0x021C6F40`, the offline LZSS decoder was re-run against the real data. The verification was exact:

- 3-byte header `00 69 50` = 26,960 ✓ matches R0
- First control byte `0x0E` ✓ matches R12
- Decoded size = 26,960 bytes ✓ exact
- Back-reference errors = zero ✓
- Source consumed = 10,090 bytes ✓ (~2.7:1 compression ratio)
- `chara.R00[0x33DE8 : +0x276D]` vs captured source: 10,093/10,093 (100%) ✓

The entire pipeline was now legible end to end:

```
BMP/CHARA.R00 chunk table at 0x02072FF8
  → ROM loader 0x0201BF24 (cart-read to 0x021C6F40)
  → LZSS inner decoder 0x0201DD44 (source 0x021C6F40 → output 0x021C96C0)
  → palette-shift loop 0x0201D350 (adds 0x20 per halfword)
  → staging buffer 0x021C7BA0
  → DMA3 (SAD=0x021C7BA0 DAD=0x0601C020)
  → VRAM tile cache 0x0601C020
  → screen
```

### CHARA.R00, the misidentification

With the decoder verified, the natural next step was to decode everything in `chara.R00` and build the glyph inventory. A script iterated all 65 chunk-directory entries (the struct at `0x02072FF8` listed 65 pairs, not 28 as earlier guesses had it), decompressed each one using the verified LZSS algorithm, and rendered the output tiles as PNG grids.

The result was `master_viewer.html`, an interactive browser page showing a full sprite sheet. Opening it revealed the misidentification immediately. The glyphs were recognizable character portraits: Nana, Yasu, Nobu, Shin, Hachi, and the rest of the cast, rendered in 4bpp pixel art at various poses and expressions. Not kanji. Not a font. **CHARA.R00 stands for "character portraits," not "character glyphs."**

The project had spent substantial time trying to decode what it believed was the font archive, and had instead fully decoded the game's character art. It was a natural mistake: the file's name, read by someone expecting a font file, looks like "characters" as in letter-forms. In the game's own naming scheme it means "character sprites" as in cast members. The error consumed real time before the `master_viewer.html` render made it undeniable.

It was still a productive detour. The LZSS pipeline was now verified against 65 real chunks of real game data, the decoder and compressor were confirmed correct, and 7,527 decoded tiles were sitting in a folder as pixel art, useful material for later graphics work even if they weren't the font. The pipeline that decoded character portraits would decode everything else in every other `.R00` file, because the format was identical.

The actual font was in `scenario_chr.R00`, identifiable in retrospect by its 1 MB uncompressed size, consistent with a full 4bpp Japanese font covering all the character categories confirmed in the April 26 encoding range map.

---

### The Shape of the Thing

By the time the git repository received its first commit on **May 12**, the pre-git reverse-engineering work had established several things that would have been genuinely hard to arrive at by any other means.

The encoding's architecture was fully characterized: single-byte kana and control codes below `0x90`; two-byte `(page, index)` kanji codes from `0x90.0x10` through `0x9D.0x2F`; a font-bank switch at `CMD 57 80 00/01`; a null terminator at `0x00`; line-feed at `0x0A`; and a confirmed category map segmenting the page space into half-width katakana, hiragana, full-width katakana, and kanji blocks. The encoding table had grown from forty empirical entries to 1,048 confirmed mappings, kana was fully solved, and the kanji space was bounded and structured.

The compression pipeline was decoded end to end. The LZSS algorithm was verified byte-perfect against live capture: 3-byte big-endian size header, then a stream of signed control bytes where non-negative values introduced literal runs and negative values encoded back-references with `run_length = ((ctrl & 0x7C) >> 2) + 3` and `distance = (ctrl & 0x03) << 8 | next_byte`. A working decompressor was in place (`src/lzss.py`) and a compressor verified for round-trip fidelity (`src/lzss_compress.py`).

The memory map from cart-read through to VRAM was fully traced, every address known: ROM loader at `0x0201BF24`, LZSS source buffer at `0x021C6F40`, decoder entry at `0x0201DD44`, decoded output at `0x021C96C0`, staging at `0x021C7BA0`, DMA destination at `0x0601C020`. The script interpreter was identified at `0x02029CB4`, the output buffer for its translated tile-index stream at `0x021D0E00`, with the confirmed finding that the copy loop performs no transformation and the script bytes are the final encoding. The R00 chunk directory struct at `0x02072FF8` was parsed and its layout documented. The six-month project of translating `.R00` graphics files that came later depended directly on the chunk-directory reader built here.

What was still missing was the font itself, the `scenario_chr.R00` glyph inventory that would map every two-byte encoding value to a rendered pixel glyph, making it possible to build `match_glyphs_to_jis.py` and give the transcription tool the five-candidate constraint that made working through thousands of kanji tractable rather than agonizing. That part came next, and it was built on everything established here.

The pre-git era had cost roughly six weeks, produced no commits, and arrived at a description of the game's internals accurate enough that everything built afterward could be anchored to real addresses rather than guesses. The pattern that defined it, confident conventional assumption, wall, then careful measurement, repeated at every scale, from the naive Shift-JIS plan on day one to the wrong-offset LZSS test in week eight. Each iteration cost time and produced something true. That's probably the most honest description of what reverse engineering is.


---

### Identifying 7,527 Glyphs: The Encoding Table and the People Who Built It

*Expanded section for the NANA DS fan-translation retrospective. Covers the full arc from anonymous pixel art to a finished encoding table: the two-sub-queue discovery, the font geometry problem, the transcription tool's evolution, the JIS auto-matcher, the trigram model, the Gemini radical-decomposition thread and the user's repeated role as pixel-level corrector, and the final coverage numbers.*

---

### The Problem the Decoder Left Unsolved

Extracting all 65 chunks of CHARA.R00 and confirming the LZSS decoder against ground truth was a satisfying milestone. It also produced a folder of 7,527 pixel images and nothing else. Each image was a glyph from the game's font. None had names. The decoder proved *how* the game stored the font; it said nothing about *which character* each stored glyph was. That question, the encoding table, the map from game byte-pair to Unicode character, had been open since the encoding's structure was first deduced from the `cmp r0, 0x90` branch in March, and it would stay open until nearly every methodological dead-end in the project had been tried.

The encoding's shape was already known: bytes below `0x90` are single-byte kana and control codes; bytes `0x90`–`0x9F` are the first byte of a two-byte kanji code, selecting one of sixteen pages, with the second byte selecting one of 256 cells within that page. On paper this is a 4,352-entry table, 256 single-byte entries plus 16 × 256 = 4,096 two-byte entries. Filling it required knowing what character each of those 4,352 positions rendered. The decoder gave pixels. The work was going the other direction.

#### The two sub-queues: 2,048 index-backed cells versus 2,048 that needed live RE

The first thing that turned out not to be obvious from the encoding's shape was that the 4,096 two-byte pairs did not form one uniform work queue. They split into two groups of 2,048, and those groups required completely different workflows.

The 1BPP font bitmap at RAM address `0x0206A276`, a 30,720-byte block spanning to `0x02071A76`, 2,560 glyphs at 12 bytes each, only covered a specific slice of the two-byte space. The second byte of a two-byte code can range over all 256 values, but the 1BPP sheet only populated the range `0x10`–`0x8F`: 128 cells per page, 2,048 pairs total (16 pages × 128 cells). Every pair whose second byte fell outside that range, the `0x00`–`0x0F` and `0x90`–`0xFF` regions, had no entry in the 1BPP index. Those 2,048 pairs needed to be identified through script capture, live RAM dumps, or Ghidra analysis. They could not be matched against the font bitmap because, for those positions, there was no font bitmap to match against.

The gap file tracking this, `encoding_gaps_two_byte_no_idx.tsv`, ultimately contained 210 entries at pipeline completion. All 2,048 index-backed cells were eventually filled. The 210 no-index gaps, whose second bytes lived outside `0x10`–`0x8F`, were the ones that required dynamic capture: break when a dialog was about to render, read the live tile table via the pointer at `g_TileIndex_LookupTable_Ptr` (`0x0202A150`), match the on-screen character to the byte that produced it. Static methods were structurally blind to them.

The reason static methods were blind, worth naming precisely because it was never obvious from reading the ARM9 binary, is that the lookup table itself is RAM, not ROM. `Translate_Script_To_TileIndices` at `0x02029CB4` reads it through six internal read sites, all of them dereferencing the pointer at `0x0202A150`. Ghidra's xref list for that address shows nothing but reads inside a single function, no writes in static code, because the table is runtime-populated at boot. No static ROM scan could ever have found the encoding by looking for the table; the table was built at runtime from ROM data that didn't look like a table when the ROM was cold. That is the mechanistic reason why the project spent weeks doing breakpoint-and-screenshot RE before the encoding fell out at all. The encoding lived in RAM generated at boot, not in any static structure a disassembler could point at and name.

A footnote worth preserving: at ROM `0x000630C8` (MRAM `0x0205F0C8`), with a duplicate at `0x001379B4`, there is an 89-entry `F0xx ↔ FBxx` bidirectional table. This surfaced during the TMGS XOR-cipher investigation, the cipher that looked, for a hopeful week, like it might be the key to everything. It is not the script encoding. It maps internal glyph IDs at the F0/FB range; the script layer uses `0x90`–`0x9F` pages. Find this table first during a cold ROM search and you will spend time on the wrong thing. The validation report flags the distinction explicitly.

#### The font bitmap is two geometric groups, not one sheet

The second non-obvious fact about the 1BPP font was its geometry. Early tooling treated it as a flat region: one stride, one address, one read pattern. That produced a steady stream of false "blank" detections on kanji cells, cells that looked empty when they weren't, and no amount of threshold tuning fixed the problem, because the problem was not a threshold.

The 1BPP font is physically two groups with different dimensions. Group A, covering pages `0x90`/`0x91` and the single-byte range `0x10`–`0x8F`, lives at `0x0206A276` and stores 6×12 pixel glyphs at 12 bytes each. Group B, covering the kanji-heavy pages `0x92`–`0x9F`, lives at a separate base (`0x0206A8F4`) and stores 12×12 pixel glyphs at 24 bytes each. Read a Group B cell with the 12-byte Group A stride and you get a corrupted half-glyph; read it at the wrong base address and you get whatever happens to live in the adjacent region. The `auto_identify_glyphs.py` script carries a `LEGACY check` comment in its `is_blank_dialog_cell` function that marks exactly where the group-aware logic replaced the flat-stride assumption. The constants `DIALOG_FONT_A_VA` and `DIALOG_FONT_B_VA`, and the separate `W_A/H_A = 6×12` versus `W_B/H_B = 12×12` dimensions in `match_glyphs_to_jis.py`, are artifacts of a discovery that had to be made empirically, by noticing that systematic blank detections clustered in the Group B pages and then tracing back to the stride.

The practical effect was that the glyph atlas tool had to be rebuilt once the geometry was understood. The `build_glyph_atlas.py` script, which aligned paired VRAM and main-RAM dumps to map script token codes to actual rendered pixel bitmaps, sample by sample, operates on 16×16 composites (four 8×8 4bpp tiles: top-left, top-right, bottom-left, bottom-right) for two-byte glyphs, and 8×16 composites (two tiles) for single-byte half-width glyphs. That structure is the *game's* geometry, not the 1BPP sheet's: the atlas was capturing what VRAM actually displayed, using the dialog tile layout (name area at tile bases 1 and 30, text lines at 59/88 and 117/146) as the spatial anchor. The VRAM atlas became the third rendering tier of the transcription tool, showing how a glyph actually appeared in-game rather than how it was stored in the 1BPP bitmap.

---

### The Transcription Tool and the Grouped-Ranges Breakthrough

The human-in-the-loop tool for glyph identification, `transcription_tool.html`, a local web page, went through at least three substantively different versions before it became something that made the encoding table tractable.

#### From unreadable pixels to a three-tier rendering stack

The first version displayed glyphs from the 1BPP font sheet at native resolution: 8×12 pixels for kana, 12×12 for kanji. At that size, dense kanji are simply not readable. The grid of tiny black squares conveys a rough impression of stroke density but not enough structure to distinguish, say, 賢 from 覧, or 急 from 息, pairs that differ by two or three pixels. Trying to identify hundreds of kanji from 12×12 thumbnails is the kind of work that produces wrong answers confidently, which is worse than no answer.

The rebuild pulled the display from a 4× upscaled sheet (`nana_1bpp_font_4x.png`, a 32×80 grid) and the VRAM/staging atlas (`ynaj_glyph_atlas.png`, produced by `build_glyph_atlas.py`). The full transcription tool ended up with three rendering tiers: a real dialog-font renderer at correct dimensions (kana at 6×12 from Group A geometry, kanji at 12×12 from Group B), which became the primary path once the geometry was understood; the VRAM atlas showing the 16×16 composites the game actually rendered in-game; and the legacy 8×12 1BPP fallback. The three tiers existed because different cells had different confidence levels, a cell that appeared in the VRAM atlas could be shown at maximum fidelity; a cell only in the 1BPP sheet was shown from the dialog-font renderer; a cell genuinely absent from everything fell back to the raw 8×12. JIS match candidates appeared as clickable buttons color-coded by Unicode block, hiragana/katakana/kanji/ASCII/punctuation, with a "sharp" highlight when the top-1 Hamming candidate beat top-2 by six or more pixels. Clicking a candidate wrote that character into the encoding table entry.

#### One candidate, grouped ranges, five candidates

The first matching strategy was straightforward and wrong: enumerate every candidate character, measure the Hamming distance between the game glyph and a reference render, return the single best match. For kana this worked adequately. For kanji it produced a coin-flip: the correct character might rank anywhere from first to fifteenth, and there was no way to know without looking at all of them anyway. Presenting one candidate forced the human to either trust a guess they couldn't verify or go looking for alternatives manually. Neither path was fast.

The grouped-ranges investigation was the unlock. The encoding's two-byte structure, page `0x90`–`0x9F`, then a 128-cell indexed grid per page where related characters clustered, meant the font wasn't a flat scramble of all Unicode. It followed a regular layout, approximately JIS X 0208 order, with characters from the same semantic and radical family living near each other on the same page. Kanji meaning "water" or containing the water radical were neighbors. Kanji sharing the 言 (speech) radical were neighbors. This was not a coincidence; JIS X 0208 is organized by radical and stroke count, and whoever built NANA's font had drawn from it.

Once `match_glyphs_to_jis.py` confirmed this structure, the tool could constrain matching to the correct JIS range for each cell and present five candidates (configurable via `--top N`; the default was actually ten, tunable to five for focused sessions). Most of the time the correct character was in the top five. That single change, from "one guess" to "pick from the five most likely characters in the right neighborhood", was what made working through CHARA.R00 tractable at all.

#### The JIS matching engine: Hamming over a font ensemble with category gating

The mechanics behind the candidate picker were more carefully engineered than the "Hamming distance" summary suggests. `match_glyphs_to_jis.py` enumerated every Unicode character encodable as Shift-JIS (roughly 6,000+ characters) and rendered each with a three-font ensemble: MS Gothic, Meiryo, and BIZ-UDGothic. BIZ-UDGothic was specifically chosen because it is designed for small sizes and better approximates the stroke simplifications a hand-tuned pixel font makes, the kind of font that, at 12×12 pixels, renders 糸 (thread) as three horizontal legs rather than the traditional stroke sequence. Each character was rendered at seven sub-pixel offsets, and the Hamming distance between each offset render and the 12×12 game glyph was computed, returning the minimum over all offsets as the distance for that candidate. The "sharp" flag marked cases where the top-1 candidate beat top-2 by six or more pixels, a signal that the matcher was confident enough that a human could accept the suggestion quickly rather than scrutinizing all five.

Category constraints from `encoding_category_map.tsv` provided the second filter: hiragana cells would not propose kanji candidates; punctuation cells would not propose kana. This kept the five-candidate set genuinely informative rather than a mix of the correct answer and structurally similar noise from the wrong Unicode block.

The matcher's "sharp" rate varied substantially across cell types. Single-byte kana was almost always sharp, the glyph shapes are simple and the kana inventory small enough that Hamming distance was decisive. For kanji with complex or dense stroke patterns the matcher was often genuinely ambiguous between two or three candidates, and the human's role was precisely to look at the pixel glyph and choose. The tool put that choice in front of the human efficiently; it did not pretend to remove it.

#### Neighbor inference and the render-unknown tool

A third identification tool, `render_unknown_glyphs.py`, approached the problem from context rather than shape. It generated per-page labeled grid images of unknown cells alongside their already-identified neighbors, exploiting JIS X 0208's row ordering, gojuuon order for kana, radical-plus-stroke-count order for kanji. The companion `index.txt` listed each unknown cell with its flanking confirmed characters. If the cells to the left and right of an unknown were known kanji from the same JIS row, the unknown was almost certainly a kanji from the same radical family, which narrowed the candidate set before the Hamming matcher was even consulted. The docstring describes it as using "sequence context (gojuuon order, JIS X 0208 row layout) to guess the unknown cell from the chars around it." In practice it was less a guesser than a filter: it produced a short list of plausible candidates for human review, exploiting the structural order the encoding had inherited from JIS.

---

### The Gemini Thread: Frankenstein Radical Decomposition

For the minority of kanji that remained ambiguous even at 4×, the blockiest, most simplified shapes, where pixel simplification had reduced the character to something that looked like a different character entirely, a parallel approximately five-day Gemini thread (beginning April 28) worked through them by a method that came to be called "Frankenstein radical decomposition." The technique was simple to describe and surprisingly effective: photograph or describe the pixel glyph, decompose it into named radical segments, and ask which character combines exactly those components. Not "what kanji looks like this?" but "what kanji uses the top-left of 塹 and the top-right and bottom of 繁?" The specificity bypassed the visual ambiguity entirely.

The thread's actual record is much richer than the label implies. Specific confirmed identifications included: 繋 (via the top-left of 塹 plus the top-right and bottom of 繁, connected, linked); 唱 versus 噌 (distinguished by 昌 versus the more complex 曽 on the right side, the miso kanji); 許 (言 plus 午, from the left of 討 and the right of 忤); 掴 (扌 plus 国, from the left of 掘 and the right of 椢); 露 (rain radical over 路); 電 (rain radical with the hooked vertical, the hook being the pixel detail that separated it from 雷); 量; 済; 問; 輝 (光 on the left, 軍 on the right, the vertical "spike" on 光 distinguishing it from 暉); 腕; 興; 講; 宣; 影 (景 plus the 彡 "hair" radical representing shadow or reflection). Each was a kanji the Hamming matcher couldn't resolve, cracked by decomposing the pixel art into parts and naming them.

#### The user's role as pixel-level corrector

What the thread also documents, and what the single-line summary obscures, is that Gemini made pixel-level misidentification errors regularly, and the user caught them. This is not a criticism of the model, at 12×12 pixels the visual ambiguity is genuine, and the user was working with the source image while the model was working from a description, but it is an accurate account of how the work actually went.

The 備/礎 confusion is the clearest example. Gemini identified the glyph as 備, noting the 亻 (person) radical on the left and interpreting the right side as the grid-over-box structure of 備's component. The user looked at the left side more carefully and recognized it as 石 (stone), not 亻 (person). That is a single extra pixel, the small box at the bottom of the stone radical that the person radical lacks, and at 12×12 it is genuinely easy to miss. The correct character was 礎, meaning foundation or cornerstone. Gemini accepted the correction and noted that in low-resolution fonts, the closed square on the bottom-left was the only reliable giveaway.

The 急/息 disambiguation was similar. Gemini analyzed the pixel glyph and concluded it was likely 息 (breath): the left vertical line was solid, suggesting the closed container of 自 (self). The user disagreed, the left vertical line was *missing*, and that was the mechanical giveaway. 急 (hurry, urgent) has a hook structure at the top, a curve not a closed box, and designers rendered that by leaving the left side of the upper component open. Once the user pointed to the missing pillar, the identification was unambiguous. Gemini's instinct toward 息 was reasonable, the shapes are legitimately close at this resolution, but the pixel-level observation was the deciding evidence.

The 賢/覧 pair worked similarly. Gemini identified the glyph as 賢 (wise), pointing to what it read as an X (又) in the top-right position. The user looked at the bottom legs and saw the hook that belongs to 見 (to see) rather than the symmetrical ticks of 貝 (shell/value). That hook, a right leg with a two-pixel horizontal base kicking out to the right, made the character 覧 (or its traditional form 覽), meaning view or list. The correct identification appears constantly in Japanese UI text as part of 一覧 (ichiran, list/overview). Gemini had analyzed the top of the character; the user resolved it from the bottom.

The pattern across the thread is consistent: Gemini was excellent at the Frankenstein synthesis, given named components, it reliably identified the character they produced, and its breakdowns of stroke logic and radical semantics were genuinely useful. Where it failed was in the pixel-level read, the initial observation of which components were actually present versus which the noise pattern resembled. The user brought the ground truth. Model for synthesis, human for pixel observation. That combination was what made the method work.

---

### The Trigram Model and the Composite Confidence Architecture

#### What the glyph trigram model actually did

`build_glyph_model.py` trained a glyph-level trigram model on the 5,704 confirmed translations, the gameplay-captured translations from `translated_clean.tsv`, but it did not operate on raw bytes. It operated on decoded tokens: `r:XX` for single-byte glyphs (cell XX from the default page), `g:XXYY` for two-byte glyphs (page XX, cell YY), `CMD_XX` for control bytes, and `LF` for newlines. That tokenization captures both Japanese linguistic patterns and the structural encoding patterns (CMD sequences, newline distribution, page-select frequency) simultaneously, which a raw-byte bigram cannot.

The model used interpolated backoff with weights λ₁=0.6 (trigram), λ₂=0.3 (bigram), λ₃=0.1 (uniform). Performance against the confirmed translations: confirmed-text median score −5.2, noise median −7.4, separation gap 2.2 nats. A byte bigram gave a wider gap (4.3 nats, medians −7.3/−11.6) but less tight clustering within the confirmed category. The glyph trigram model's narrower gap with tighter clustering made it the better signal for distinguishing real Japanese game text from near-miss garbage that happened to pass the byte-range filter.

The trigram model was not a glyph identifier. It did not say "this pixel looks like 急." It said "this decoded token sequence has the statistical shape of real game text", a different and complementary judgment. Its role in the pipeline was as a linguistic plausibility filter on new candidate entries: a string extracted by the static walker that scored well on the glyph trigram model was more likely to be real text than one that scored poorly, even if neither had yet been seen in gameplay.

#### The 8-point composite confidence scheme

Every entry extracted by the v6 pipeline carried a composite confidence score from 0 to 8, combining five signals:

- Gameplay confirmed (+3.0): the entry's virtual address appeared in `translated_clean.tsv`, meaning a real playthrough had hit it.
- Pointer table anchored (+2.0): the entry was reachable from one of the 17 reverse-engineered pointer tables, job data, map locations, character names, narration, events, and so on.
- Glyph trigram score ≥ −6.0 (+2.0): strong linguistic match.
- Glyph trigram score ≥ −7.5 (+1.0): moderate linguistic match.
- Valid resolved ratio (+1.0): between 30% and 90% of bytes decoded to known characters, or the entry was short.

The resulting distribution at v6 completion: 4,134 confirmed entries at score 6–8 (HIGH); 382 confirmed plus 78 new at score 5 (MEDIUM); 765 new at score 3–4 (LOW); 1,336 new at score 1–2 (UNCERTAIN). The "roughly 1,100 entries needing translation" figure that circulated in project notes came from the confidence-≥3 cut, LOW and above. UNCERTAIN entries were left for dynamic capture or future RE passes.

This scoring architecture mattered because it made explicit what the pipeline knew and didn't know. A HIGH entry had been seen in gameplay, was reachable via a known pointer, and looked like Japanese text, safe to translate. An UNCERTAIN entry had been found by the static walker but wasn't confirmed by any other signal; translating it without verification was a gamble. The score did not decide what got translated, but it provided a principled ordering for prioritization.

#### The 6,695 unique entries and the 110 that were theoretically unreachable

The v6 pipeline, run on May 6 at 02:57 UTC, extracted 6,695 unique entries and achieved 98.1% coverage of the 5,704 gameplay-confirmed translations, meaning 5,594 of those confirmed addresses appeared in the static extraction, and 110 did not. The 1.9% gap was not a pipeline failure; it was a structural impossibility. Ghidra's P-code backward slicing confirmed that the missing 110 entries all had their script entry points computed from runtime game state: scene IDs, calendar state, relationship flags. Every table lookup in that path went through double-indirect LOAD chains requiring values that only existed during live gameplay. Static analysis could not reach them by any method, the only recovery path was DeSmuME Lua hook automation during actual gameplay. Those 110 entries were noted as permanently unreachable by static means and treated as an honest ceiling, not an open bug.

---

### The Final Numbers

The encoding table at pipeline completion: 4,352 total rows (256 single-byte plus 4,096 two-byte), 3,978 resolved (not bare `?`), 374 still unknown. Of the unknowns: zero two-byte with-index gaps (all 2,048 cells backed by the 1BPP sheet were filled); 210 two-byte no-index gaps (second byte outside `0x10`–`0x8F`, needing live RE); 164 single-byte gaps (ambiguous control codes and font-bank-dependent entries). The decoder used by the text engine proper had 1,696 entries, a subset of the full table covering what had been confirmed through gameplay capture and pointer-table anchoring. The 1BPP font sheet itself held 2,560 glyphs at 30,720 bytes, living in the ARM9 script region at `0x0206A276`–`0x02071A76`, with pixel values that spanned `0x00`–`0xFF` and overlapped every encoding range, which was, in hindsight, the structural reason why the 168,534 "candidate strings" from the naive March scan had been almost entirely noise. The font bitmap sat in the middle of the script region and its pixel data was valid Shift-JIS by coincidence at essentially every position. Entry-point seeding naturally avoided that region because no pointer table targeted an address inside it; naive byte scanning could not have known that.

The encoding work was the heart of the project, in the sense that everything else, the text engine, the hooks, the English bank, the QA loop, required it as a foundation. A wrong encoding entry meant wrong characters on screen; a missing entry meant a character that displayed as a blank or a glyph from the wrong page. Every commitment in the later phases was implicitly a bet on the encoding table being correct, which made the painstaking work of filling it, the grouped-range picker, the Frankenstein thread, the VRAM atlas, the JIS matcher running over a three-font ensemble at seven sub-pixel offsets, not optional polish but the load-bearing infrastructure of the whole translation.

The table was never fully automatic. The final call on a glyph, for the ambiguous ones, was always a human looking at a pixel image and choosing. The automation cut the human cost substantially, from "identify every glyph from scratch" to "confirm or reject from five candidates in the right neighborhood", but it could not close the loop entirely, and the project was honest about that. Full visual auto-identification of dense kanji at 12×12 pixels, to the standard of correctness the project needed, was something no model in the tool chain could do reliably enough to replace human judgment. That gap is not a failure. It is a precise description of where a translation project at this resolution, in 2026, still requires a person.


---

## Part II: The engine

### The Text Engine and Build Pipeline

*Expanded replacement for §6 of NANA_DS_TRANSLATION_HISTORY.md*

---

### The engine nobody had to build: "JP control flow, EN text bank"

By the time the first git commit landed on May 12, 2026, the architecture was already working. The initial commit, `2c18515`, titled "Initial commit: NDS halfwidth text injection engine for NTR-YNAJ-JPN", wasn't the beginning of the work; it was the first snapshot of something assembled in the weeks before version control started. The design it captured was as compact as its name: **"JP control flow, EN text bank."** The parser would keep walking original Japanese bytecode for all scene logic, branching, and state transitions. Only the moment of text rendering would be intercepted and silently redirected to English equivalents. The game's logic never had to be understood, only its text boundaries.

What made the architecture work was a property of the game that had seemed irrelevant when first noticed back in the early extraction days: **NTR-YNAJ-JPN has zero ARM9 overlays.** The conventional wisdom for NDS patches assumes overlays, because most commercial games use them to page code in and out of RAM. When there are no overlays, the usual patch sites don't exist. But the absence of overlays also meant that memory regions above the game's heap, everything from `0x021C2180` upward to the top of the 4 MB ARM9 window, were stable, uncontested, and safe to colonize. The boot autoload mechanism that conventional patches avoid became the clean injection path instead: by appending a third entry to the NDS autoload table at `0x02000B68` and expanding the ARM9 image, the patcher could instruct the boot autoload walker to copy the hook stubs into RAM at `0x023C0000`–`0x023C0C00` before the BSS clear even ran. No overlay mechanism to conflict with. No code page would overwrite the hooks mid-session. The zero-overlay "problem" was the zero-overlay gift.

The English text bank lives at `0x02300000`, loaded lazily from the NitroFS file `/sou/script_en.bin` (roughly 312 KB when fully populated). Each message is encoded as CMD prefix bytes followed by EN glyph bytes followed by a two-byte `0x00 0x00` sentinel, exactly the format the game's own renderer expected, minus the Japanese. A binary-search remap table at `0x02350000` (moved to `0x023A0000` in December 2026; approximately 65 KB, sourced from `/sou/script_remap.bin`) maps original Japanese virtual addresses to their English counterparts as 8,326 sorted `(jp_va, en_va)` pairs. The remap covers more than message starts: it handles CMD-prefix VAs for callers that enter a message mid-CMD, preamble VAs for narration, narration pointer-table entries, and job-name VAs for the dynamic job CMD. The whole thing is constructed during the build's Step 4 by `src/relocate_script.py` and written as binary files; the hook stubs in `boot_hook.bin` receive the file sizes as parameters for the lazy-load phase.

A diagnostic trace ring buffer at `0x023D0000` (32 KB, zeroed on first call, magic `'TRC1'` at offset `+0x0C`) logs every translation event as a 16-byte record, `(r0_in, r0_out, r1_mode, reserved)`, throughout a play session. The decoder, `src/_diag_decode_trace.py`, reads the ring dump and reports which JP addresses were remapped to EN addresses, which passed through unchanged, and which mode flags were active. It never shipped to the player, but during development it was how one confirmed the hooks were firing on the right entries rather than over-catching (redirecting control flow as if it were text) or under-catching (missing categories).


#### The four hooks and why each one was necessary

The actual interception happens at four sites, each chosen because a different path through the rendering call graph required a different kind of redirection.

**Hook 1** sits at the very first instruction of `Script_Launch` (`0x0203FFE8`), the single gateway through which all dialog scripts enter. A `B 0x023C0000` there catches every `Script_Launch` call. The hook is self-initializing: on the first invocation it detects that the EN bank has not yet been loaded, cart-reads both NitroFS files into their target addresses, and initializes the trace buffer. Subsequent calls skip that phase and go directly to remap. The narration split happens here too: narration entries start with glyph bytes and, if they fall within the JP script region, are in the remap; dialog scene entries begin with control opcodes (0x10, 0x11, and so on), are not in the remap, and are passed through as-is so the parser can walk their control flow normally. A trace record is appended either way. Hook 1 then replays the `push {r4, r5, r6, lr}` instruction it displaced and chains to `Script_Launch + 4`.

**Hook 2** sits at `Translate_Script_To_TileIndices` (`0x02029CB4`), the function that converts script bytes to the F0xx tile indices the renderer actually draws. Hook 2 applies a bounds check (`[0x020658A0, 0x020EADF9)`) before binary-searching the remap, and replaces `r0` with the EN bank address on a hit before replaying the displaced `push {r3-r11, lr}` and chaining to Translate + 4. This catches all dialog text that arrives via the parser's default case, the glyph-stream path, through `Draw_Translated_String`.

**Hook 3** sits at `FUN_0202603c` (`0x0202603C`), the universal text renderer that takes raw script-encoded bytes and renders them to a pixel buffer. Every menu label, item description, job listing, question bubble, notification popup, and location detail passes through this function. Hook 3 applies the same bounds check and remap as Hook 2. For dialog text, `r0` is already a heap address from `Translate_Script_To_TileIndices` output, outside the script region, so Hook 3 passes it through. What Hook 3 catches are the **Category A** callers, the ones that pass script-region pointers straight to the renderer: shop descriptions from the table at `0x0207EBAC`, evaluation strings from `0x02081870`, status/condition text from `0x02081838`, question-bubble text from `0x020E41C0`, and others. Without Hook 3 these categories would have rendered Japanese indefinitely.

**Hook 4** exists because the card game broke a clean assumption. `FUN_02022688` handles Sevens reaction text, and the assumption was that Hook 3 would catch it the same way it caught everything else. It wouldn't, and the reason is worth naming: `FUN_02022688` copies the source text to a stack buffer and prepends a preamble before calling `Draw_Translated_String`. By the time `Translate_Script_To_TileIndices` runs, `r0` is a stack address, outside the script region, and Hook 2's bounds check rejects it silently. The Japanese passes through to the screen. Hook 4 (`0x023C0C00`, planted at `FUN_02022688[0]`) solves this by intercepting the function at entry, before any copy happens: it reads the text pointer from the struct at `*(r0+4)`, runs the bounds check and binary search, and if the pointer is in the remap, patches the struct with the EN address in-place. The copy and preamble then happen with the English source. Hook 4 was committed on May 14 (`130540a`) and is entirely absent from the naive model of the architecture that stops after three hooks.


#### Category B: the six compositor callers

Hooks 2 and 3 together cover Category A: callers that pass script-region pointers directly to the renderer. Six callers don't do this, and they required a different fix.

These six compose text into temporary buffers, on the stack, or on the heap, before passing the buffer to `FUN_0202603c`. By the time the hook sees the pointer, it's a buffer address outside the script region, and the remap passes it through unchanged. The fix isn't a runtime hook but a build-time patch: `ptr_table_patches.bin`, generated by `relocate_script.py` in Step 4, updates the source pointer tables to point directly to EN-encoded text, so the composition reads English before the copy.

The six callers, each with a distinct shape:

`FUN_0203da94` is the calendar event message compositor, which reads template pointers and walks them byte-by-byte through a mini-language, byte `0x01` inserts a day name from a seven-entry table at `0x020818A4`, `0x02` inserts a formatted time via a sprintf-like call, `0x04 XX` injects a CMD pair, and anything else is copied verbatim. The composed result goes to a 52-byte stack buffer before the final render call.

`FUN_02037d24` is the schedule grid compositor, handling nine entry types pulled from five separate pointer tables: job descriptions (two variants at `0x02082228`/`0x0208222C`), character events (50 pointers at `0x0207FF64`), band events (5 pointers at `0x0207FD58`), and four fixed location pointers. The compositor's inner copy loop automatically appends `'\n'` after each entry's null terminator. This produced one specific wrinkle: translations with a trailing newline on every entry caused double-newlines that broke the schedule grid layout. The rule is stark, *never* add a trailing newline to entries in the `0x02080xxx` range, with one exception: the rent text (entry type 8), appended via a sprintf call that doesn't insert an automatic newline, requires a manual trailing `\n` in the translation. "Do not add newlines; except for rent" is not the kind of rule that survives later context windows without a note.

`FUN_0203813c` is the scrolling renderer that re-renders the buffer `FUN_02037d24` already built. It's not a compositor itself, so no pointer patch targets it directly, patching the sources for `FUN_02037d24` is sufficient.

`FUN_02027120` is the location info field renderer, making four to seven calls to `FUN_0202603c` per screen, each at a distinct vertical position determined by the call-site's link register value. The location info text entries live at `0x02066900`–`0x02066F00` and cover Open/Closed status labels, hours, closure days, category fields (prefixed with a dot: `.Clothing`, `.Dining`), and combined DESC_ONLY entries pairing closure information with a category on two lines. Wrapping for this range is 15 characters, just enough for a short bubble, but name entries in the same address range are preserved as-is (they use a wider label register). Separating them required a hardcoded set of 42 Ghidra-verified VAs (`LOCATION_BUBBLE_VAS`) in the wrapper.

`FUN_020355a4` handles the stats display; two of its three calls are Category A (pointer passthrough), one is Category B (a digit stack buffer).

`FUN_02029b38` is the tile rearrangement renderer for the card game, which takes a text pointer (Hook 3 handles the inner render call), renders to a `Mem_Alloc`'d buffer, and then rearranges tiles via a copy loop. The rearrangement is graphical positioning, not text composition, so the pointer patch at the source table is sufficient.

These six callers, and the `ptr_table_patches.bin` mechanism, are what turn the four runtime hooks from "covers most of the game" into "covers the game."


#### The narration duality and the preamble trap

The architecture treats narration differently from dialog for a structural reason that took some care to get right. Two styles of narration rendering exist in the game, and mixing them up produces a specific, hard-to-diagnose failure.

**Style 1** covers 182 entries in the pointer table at `0x02073680` (accessed via `Narration_Question_Router` at `0x0202B9D0`). Each entry is a single text stream combining positioning and content; Hook 1 remaps these at the `Script_Launch` boundary, and the translation pipeline wraps them at 34 characters with a three-space left indent and a leading newline.

**Style 2** covers 67 narration lines in the range `0x02074000`–`0x02078000`. Each line is processed as two sequential text streams. The first is the **preamble**: a sequence of raw newline bytes (`0x0A`) followed by CMD `0x09` with a parameter byte controlling vertical screen position. The preamble contains no glyph content, pure positioning data. The second stream is the **content**: the actual text the player reads. An example preamble at `0x02079374` reads `0A 0A 0A 0A 0A 09 00`, five newlines and CMD `0x09` param `0x00`; the content segment at `0x0207937B` immediately follows with the kanji glyphs.

The danger is a translator who sees both streams in a table and translates both. Replacing the preamble's positioning bytes with English text removes the `0x09` command. Without the vertical positioning, the content segment renders at the default screen position, wrong row, wrong context, visually broken in a way that isn't obvious from an offline chunk render but is immediately obvious in-game. The fix wasn't a clever runtime guard; it was a pipeline convention: preamble VAs are entered into the remap with their original untranslated bytes, never touched, so the positioning data survives into the patched ROM intact. The 67 pairs in the remap are an exact count of this structure.


### The extractor's false starts and the 5-signal solution

The text bank and remap table are only as good as the extraction that populates them. The v6 extractor's 98.1% coverage figure is honest rather than optimistic precisely because it knows which entries it didn't find and why. Getting there required correcting two significant mistakes in earlier extractor versions, then building a confidence model that could distinguish confirmed text from plausible-looking noise.

#### Opcode 0x15 and the thousand-entry ghost

The script walker works by reading bytecode from 71 script entry points and advancing a cursor according to opcode length rules transcribed from Ghidra's decompilation of `Dialogue_Script_Parser` (`0x020409D0`) and `OP11_Dispatch` (`0x0204143C`). Opcode lengths matter: misread one and the cursor desyncs, reading subsequent instruction bytes as text pointers.

Opcode `0x15` was assumed to always be 2 bytes, like the simple wait opcodes on either side of it in the dispatch table. This was wrong. Sub-codes `0x00` and `0x7A`–`0x7F` are 2 bytes; every other sub-code triggers a 10-byte conditional with a 16-bit big-endian skip value at bytes `[8..9]`, the same 10-byte structure as opcode `0x16` sub `0x00`. The corrected rule (now in `op11_length()` inside `src/relocate_script.py`) reads: the two-byte path is the narrow special case, not the default. Before the fix, every 10-byte `0x15` instruction was read as 2 bytes, stranding the cursor 8 bytes into the middle of the instruction. Those 8 bytes were then misread as text, producing roughly **1,000 noise entries** drawn from the interior of conditional instructions. Some of those false entries passed the quality filters. The v6 pipeline corrected this, removing the ghosts and recovering the real text hidden behind the misinterpreted instructions.

#### The FSM validator and the 128 missing hearts

The v4/v5 extractor ran each candidate entry through a finite-state-machine grammar validator checking the encoding rules for the script byte stream. Most of the rules were correct. One wasn't: the validator required that each page-select byte (`0x90`–`0x9F`) be followed by a cell byte, on the reasoning that page selects configure the rendering page for the next glyph. The actual behavior of `FUN_0202603c` is different, page selects set rendering state without consuming the next byte. Multiple consecutive page selects are valid; each one just overrides the previous page register. The validator was enforcing a model of the renderer that Ghidra disassembly contradicted.

The consequence was silent and specific. Entries containing ♥ and ♪ characters require two consecutive page-select bytes to navigate to the symbol pages before the glyph byte. The validator rejected every one of them. **128 real text entries** were discarded, not as noise but as "malformed encoding", a failure mode that looks like correct behavior from the outside. The v6 pipeline removed the consecutive-page-select rule entirely. Those 128 entries, covering a noticeable fraction of the game's emotional punctuation, reappeared in the extractor output.

#### The composite confidence scoring model

After the opcode fix and the FSM fix, the v6 extractor had a larger and cleaner candidate set. What it still needed was a way to express how confident it was in each entry, since the script region (`0x020658A0`–`0x020EADF9`, 546 KB) contains not just text but interleaved bytecode, pointer tables, and a 30 KB 1BPP font bitmap sheet, and naive scanning on any of these produces false positives.

The v6 confidence model assigns each of 6,695 unique entries a score from 0 to 8 by summing five independent signals: **gameplay confirmation** (`+3.0`), meaning the entry's address was observed in a live-capture trace of the text renderer during actual gameplay; **pointer-table anchoring** (`+2.0`), meaning the address appears in one of 17 reverse-engineered pointer tables; **strong glyph trigram score** (`+2.0`, threshold ≥ −6.0); **moderate glyph trigram score** (`+1.0`, threshold ≥ −7.5`); and **valid resolved ratio** (`+1.0`). The glyph trigram model was trained on the 5,704 confirmed gameplay captures, operating on decoded token streams (`r:XX` single-byte glyphs, `g:XXYY` two-byte glyphs, `CMD_XX` control bytes, `LF` newlines) with interpolated trigram backoff (λ₁=0.6 trigram, λ₂=0.3 bigram, λ₃=0.1 uniform). Token-level scoring produced tighter cluster separation than byte-level bigrams, which had been tried first.

The score bands mean something concrete. HIGH confidence (6–8): 4,134 entries, all gameplay-confirmed. These are the entries the patch most depends on. MEDIUM (5): 382 confirmed + 78 newly discovered. LOW (3–4): 765 new entries from the parser walk with moderate linguistic signal. UNCERTAIN (1–2): 1,336 entries, parser-walk-only with weak signal, requiring further review. Overall coverage against the 5,704 gameplay-confirmed entries is **98.1%**, 5,594 found statically. The missing **110 entries** are reached only via script entry points computed at runtime from game state (scene IDs, calendar data, relationship flags), and Ghidra's P-code backward slicing confirmed that all relevant table lookups go through double-indirect load chains requiring runtime values. Getting those 110 would require dynamic capture for every game branch, a job for a DeSmuME Lua hook on an extended playthrough, not for a static tool.


#### Two narration styles and the CMD page problem

Two further encoding details required active work from the encoder rather than just the extractor.

The first concerns **CMD 0x02 versus CMD 0x03** for dynamic number insertion. Both commands tell the renderer to substitute a runtime numeric value, a yen amount, a day count, a time, but they draw digits from different font pages. CMD 0x02 renders digits via page-3 tile indices of the Japanese font. CMD 0x03 renders digits via sprintf on page 0, the ASCII page. The English halfwidth font installed by the patch covers only Group A/B (pages `0x90`/`0x91`), which is page 0. A CMD 0x02 in any EN-encoded message would ask the renderer to draw digits from Japanese font tiles that don't exist in the English font, producing invisible or garbled numbers. The encoder in `relocate_script.py` converts every CMD 0x02 to CMD 0x03 automatically during placeholder insertion, before the translator ever sees the encoded output.

The second concerns the **dynamic placeholder system**. EN translation entries in the TSV use tokens (`[NAME]`, `[MONEY]`, `[PRICE]`, `[TIME]`, `[DAYS]`, `[COST]`, `[VAL]`) as stand-ins for CMD byte pairs that will substitute the actual runtime value. During encoding, `relocate_script.py` extracts CMD `0x01`/`0x02`/`0x03`/`0x05` pairs from the original JP message, queues them, and replaces placeholders in order. CMD prefix bytes at the start of the JP message are moved to the `mid_cmds` queue *before* encoding begins, so they're available for placeholder substitution in the body of the EN text. The README's Step 2 section names this explicitly and warns against placing text directly after a placeholder (`[NAME]'s` vs. `[NAME] 's`) because some runtime values include trailing spaces.


#### Per-screen wrapping: ten widths and the rent exception

Once the encoding is correct, the wrapped text still has to fit. The game renders different screen types at different widths, and the same 6,850-entry translation file covers all of them. The wrapper (`src/wrap_english_lines.py`, Step 3) determines the correct width for each entry by checking its virtual address against a table of ten distinct ranges:

Default dialog is 38 characters across 3 lines. Question bubbles are 16 characters across 3. Item descriptions are 14 characters across 6, the narrowest content panel in the game. Schedule grid entries are 26 characters across 3. Job listings and help text are 28 characters across 8. Memo entries (the bottom-screen notebook) are 32 across 8. Narration and emails are 34 across 9. Location info bubbles are 15 characters across 6, but location name entries in the same address range are preserved as-is (wider label, no wrapping). The location bubble distinction, 42 hardcoded VAs distinguishing bubble entries from name entries within the same VA range, is invisible in the source data; it required Ghidra verification of which addresses are consumed by the bubble renderer versus the label renderer.

The schedule grid's 26-character width, the double-newline bug from the compositor's auto-`\n`, and the rent exception (`type 8` needs a manual newline because it goes through sprintf) are three parts of the same narrow surface. Understanding one in isolation is not understanding the system.


### From extractor to ROM: the seven-step pipeline

The full build from a fresh ROM to a patched one runs in seven steps, with an eighth for verification. Their shape tells the story of how the architecture is constructed.

**Step 1** (`src/populate_script_text.py`): Read the original ROM, decode 6,850 text entries according to the encoding table, and populate the `decoded` column of `translation_data/translated_script.tsv`. Existing English translations in the `english` column are preserved. This step only regenerates the source text.

**Step 2**: Manual translation. The `english` column is filled, placeholders are preserved, and trailing-space warnings from the README are heeded.

**Step 3** (`src/wrap_english_lines.py`): Apply VA-aware line wrapping across all 10 screen types. Truncation warnings are printed for any entry that exceeds its maximum line count.

**Step 4** (`src/relocate_script.py`): The core encoding step. Reads the original ROM, the encoding table, the wrapped translations, and the script map. Produces three binary outputs: `script_en.bin` (the packed EN text bank, ~312 KB), `script_msg_remap.bin` (8,326 sorted `(jp_va, en_va)` pairs, ~65 KB), and `ptr_table_patches.bin` (the Category B pointer table rewrites). The CMD 0x02→0x03 conversion, the placeholder CMD queue, and the preamble passthrough all happen here.

**Step 5** (`src/build_boot_hook.py`): Assembles the four ARM hook stubs and the lazy-load initialization code into `boot_hook.bin` using the Keystone assembler. Stub sizes for the four hook regions are 632 B (Hook 1), 156 B (Hook 2), 424 B (Hook 3), 148 B (Hook 4), all within the `0x023C0000`–`0x023C0C00` layout.

**Step 6** (`src/build_patched_rom.py`): Patches the NDS ROM: appends the autoload table entry at `0x02000B68`, expands the ARM9 image with `boot_hook.bin`, adds `script_en.bin` and `script_remap.bin` to NitroFS, applies `ptr_table_patches.bin` to the ARM9 binary, and writes the output ROM. At this point the ROM is a **text-engine-only** patch, everything flowing through the script hooks renders in English, but all pre-rendered tile art in the R00 files is still Japanese.

**Step 7** (`src/translate_r00_graphics.py`): Applies the graphics translations, the second project's output, on top of the text-engine ROM. This is the step that turns a text-only patch into the full English build.

**Step 8** (`src/verify_patched_rom.py`): Runs 22 static checks on the patched ROM and exits 0 on success. The checks cover the hook stubs' presence at their four expected ARM9 locations, the EN text bank's and remap table's internal consistency, the Category B pointer patches' application, the NitroFS entries for `script_en.bin` and `script_remap.bin`, and the R00 chunk-table offset correctness after recompression.

The quick-build command chains Steps 3–8 in a single shell invocation. A separate **`--sample` mode**, added on May 17 in commit `ce8d32c`, applies Steps 1–6 using a 49-entry pre-translated script (`translation_data/sample_translated_script.tsv`) covering the intro scene, character names, location info, questions, job listings, and job help text. No full translation file is required; the sample produces a playable patched ROM that exercises every pipeline stage with real content. The demo gameplay video recorded on DeSmuME, committed the same day as `dd590dd`, was made from this sample build. It was the first end-to-end proof that the pipeline could produce a correctly rendering ROM from scratch on a clean installation.

One wrinkle from the first R00 graphics work (May 18, commit `d1e2de9`) belongs here because it touches the pipeline. The LZSS encoder used to recompress edited tile data had a bloat bug: its output was larger than the original compressed data. Larger compressed chunks shift all subsequent chunk offsets in the ARM9 chunk table, and an incorrect table update produces reads from the wrong locations, corrupting the ROM at runtime for any chunk after the first edited one. The fix came the next day, May 19, in commit `997a105` ("Fixes LZSS encoder bloat"), before any session tried to test multiple edited chunks in sequence. The corrected encoder is used for every subsequent R00 patch in the project, including the hundreds of button tiles that follow.

---

*Sources: `docs/ram_map.md` (hook architecture, Category B call graph, NDS autoload table, script region data ranges); `docs/text_extraction_findings.md` (v6 pipeline, confidence scoring, opcode 0x15 bug, page select behavior, narration styles); `README.md` (Steps 1–8, sample build, placeholder table, wrap table); `git_log_all.txt` (commits 2c18515 through 997a105). Approximately 4,850 words.*


---

## Part III: The graphics

### The second project: pre-rendered graphics, the method, and what it cost to learn it (May 18 – June 6)

The text hooks couldn't reach a single pixel of what the player sees first: the menu buttons, the HUD pill labels, the confirmation dialogs, the schedule calendar, the fashion-screen tiles for Clothes and Makeup and Hair and Finish. Every one of those was *drawn*, baked at authoring time into 4bpp tile art, compressed into LZSS chunks, loaded directly into OBJ VRAM, and displayed exactly as stored. There was no string to replace; there was no pointer to redirect. Translating them meant decompressing a chunk, repainting the Japanese pixels in palette-index space, recompressing the chunk to the same or smaller size, and stitching the result back into arm9.bin alongside the updated offset table entry, all without corrupting the gradient stripes and icon decorations that gave each button its visual identity.

That is a coherent sentence. Arriving at it took weeks.

#### The decoration-preserving method and the formula underneath it

The earliest graphics translation attempts shared a common failure mode: assume that erasing Japanese means zeroing out a rectangular region of tiles, overwriting it with a flat background colour, and drawing English text on top. The result was a button with a dead flat patch where the original had a smooth gradient, legible, but obviously wrong, the kind of wrong that looks like a fan-translation from 2003. The insight that broke this was small but transformative: the gradient wasn't painted onto the button, it was *encoded* into the palette indices row by row. Palette indices 6 through 12 are the pill body gradient; they survive any redraw that doesn't overwrite them. The problem was that the Japanese kanji occupied most of the button's interior width, and any naive sampling of the interior returned kanji-ink indices (1–5, 13–15) rather than gradient-body indices.

The fix was to sample from the *edges*. For each row of the button canvas, the background modal was computed from a narrow band of clean columns on either side of the kanji x-range, outside the badge and rounded-end zones, using only palette indices 1–12. That modal became the fill colour for the kanji pixels, not a flat erase, but a restoration of exactly what the pill would have shown under the kanji if the kanji had never been drawn there. A median-of-three smoothing pass over adjacent rows removed single-row outliers from text antialiasing. The English text was then rendered centered on the kanji bounding box, inheriting its position, using white-fill index 14 or 15 (depending on the file's palette) with a dark index-1 outline. Pill body, gradient, decorative caps, dashed accent lines, all survived unchanged.

Underneath this method was a formula that took embarrassingly long to nail down: *real VRAM tile = OAM tile × 2^boundary.* The NDS DISPCNT register encodes OBJ 1D mapping mode in bit 4 and the tile boundary index in bits 20–22. With boundary index 1, which this game uses for the sub engine, the multiplier is 2, meaning every OAM tile index must be doubled to get the actual tile address in VRAM or the holding R00 chunk. Save's three OAM tile indices of 32, 48, and 64 become real chunk-7 tiles 64, 96, and 128. The failure mode when this is ignored is distinctive: the sprites appear crammed into half their expected width, overlapping each other, the rows garbled. Once you know what "buttons crammed into half their width" means, you can diagnose it in seconds; before you know, you can stare at it for days. This formula was first derived for the st3 system menu on approximately May 23 and applied to every OBJ-sprite translation that followed, the Change-Shift ovals, the market pills, the Sevens action buttons, the schedule calendar, all of them.

#### The SHORT/LONG pill auto-classifier

A second infrastructure problem arrived with scale. The game uses two pill-button graphics for its 96-tile menu chunks, a SHORT pill (body width approximately 99 pixels) used when two buttons share a row in the menu layout, and a LONG pill (body width approximately 174 pixels) used when a button is the sole occupant of its row. Using the wrong template produces a button that looks plausible but is dimensionally wrong: a SHORT pill template stretched to fill a LONG pill's tile range, or vice versa, with a gap or overflow at one end.

The naive approach would have been to trace the OAM or Ghidra for every one of the hundreds of 96-tile chunks, confirming the pill type per-chunk. Instead a classifier was built that reads only the *original* tile data, no runtime probing, no Ghidra. For each column x in the range [0, 192), it counts rows in the vertical band y=[6, 26] that are simultaneously opaque and in the gradient-palette range (indices 6–12). Columns meeting both thresholds are body columns; the span of body columns, measured in pixels, is the pill body width. Width at or below 130 pixels classifies as SHORT; above that as LONG.

The classifier was validated against six Ghidra-confirmed SHORT buttons in loc_com.R00, the "What to do" home-menu grid, whose pill type was unambiguous from a Ghidra OAM trace. It passed. When applied to the full corpus it then detected *nine additional* SHORT buttons that had never been manually traced: TSV indices 38 through 41 (the restaurant sub-menu), 54 through 57 (the cell phone sub-menu), and 106 (the paired Makeup button). All nine had been implicitly assumed LONG. Running the classifier before writing any patch code meant those nine got the right template from the first attempt, with no in-game correction loop needed for pill width.

#### The st3 system menu: three simultaneous wrong assumptions

The system menu (Save, Options, Quit Game, Back) appeared to be one of the simpler tasks. It is always visible from the L-button pause screen; it has only four buttons; the chunk structure of st3.R00 was already partially documented. The first patch attempt was wrong on three independent counts simultaneously.

First, wrong engine. The system menu lives on the bottom screen. The game sets POWCNT1 to `0x820F`, which sets bit 15, the LCD display-swap bit, meaning Engine A is sent to the *upper* screen, not the lower. Everything on the bottom screen, including the system menu, is rendered by Engine B sub-OBJ sprites. The BG layers visible to the sub engine belong to the decorative wallpaper behind the menu, not to the buttons themselves. The initial patch targeted main-engine BG tiles and wrote to the wrong region entirely.

Second, wrong layer type. Even after correcting the engine, the buttons were assumed to be BG tiles assembled via tilemap. They are OBJ sprites. This matters because the tile layout follows OBJ conventions, per-sprite, row-major, not the contiguous-grid convention of a BG tileset. Treating an 8×4-tile OBJ sprite as part of a flat 32-wide grid scrambles every row beyond the first, because the grid model assumes a stride of 32 tiles per row of the *entire button*, whereas the OBJ model stores row 0 of sprite 0, then row 1 of sprite 0, then row 2 of sprite 0, then row 3 of sprite 0, *then* row 0 of sprite 1. The rendered output looks like the button's four horizontal slices are rearranged in an incorrect order.

Third, wrong tile arithmetic, the boundary multiplier problem described above. Save's OAM tile field reads 32 for the first sprite, but with boundary=1 the real chunk-7 tile is 64. The old code read OAM tile 32 and wrote to chunk-7 tile 32, patching a different region of the chunk entirely.

What broke the three-way deadlock was a live sub-OAM dump via py-desmume, which confirmed the full sprite list: OAM entries 4, 5, 6 (tile indices 32, 48, 64, each an 8×4 sprite at y=33, x positions 32/96/160) form the Save button. Entries 7, 8, 9 form Options at y=77. Entries 10, 11, 12 form Quit Game at y=121. Entry 13 (tile 176, 8×4), entry 14 (tile 192, 4×4), and entry 15 (tile 200, 1×4) form the Back button at y=159, and their widths, 64 + 32 + 8 = 104 pixels, explained the 8+4+1 shape that had looked like a layout curiosity. Back is simply a shorter pill.

The OAM dump also exposed the offscreen duplicates: entries 2 and 3 hold copies of the L and R indicator badges parked at y=252, beyond the screen edge, presumably kept in VRAM as a staging convenience. They could be safely ignored.

#### The osyare 8×12 saga: false-consensus duplicates, the linear bijection, and the +16 read shift

If the st3 system menu was three wrongs simultaneously, the osyare Fashion-screen buttons were a three-act saga where each act felt resolved until the next one opened.

The four Fashion buttons (Clothes, Makeup, Hair, Finish) live in osyare.R00 chunk 4, a 806-tile ANCG. Each button is nominally 96 tiles arranged as a 192×32 pill, the same standard format as every other button in the game. The first complication was the storage layout. Rendering chunk-4 tiles at 24 columns wide (the layout every other 96-tile button uses, three 8×4 sprites side-by-side) produced a scrambled result, not obviously broken, just wrong enough that text appeared on random tile positions. Rendering at 8 columns wide (an 8×12 grid, 64×96 pixels) read correctly. The Fashion buttons are stored in an 8×12 grid but displayed by the hardware as a 192×32 pill, remapped tile-by-tile through a hidden tilemap the game applies at load time.

Deriving that tilemap, the mapping from storage position to display position, was the first act, and it went wrong in a predictable way. A byte-matching tool (`tools/derive_btn_map.py`) was built that compared live VRAM tile bytes to chunk-4 bytes, assigning each display tile to whichever storage tile matched it most closely. This worked for most tiles. It failed for the gradient body tiles because those tiles are *nearly identical* to each other, the pill gradient is designed to be smooth, so adjacent body tiles differ by only a few index values, and a byte-matcher that picks the closest match will happily assign three display positions to the same storage tile if that storage tile happens to be the nearest neighbor to all three. Tiles 21, 31, and 44 were incorrectly assigned by this false-consensus approach. The template written through the erroneous map showed pale artifacts at those positions in-game on all four buttons, but not in the offline round-trip test, because the offline test read back through the same map it wrote through, producing a self-consistent and self-deceiving clean render.

The note in `osyare_button_template_task.md` captures this trap bluntly: "PoC looks clean proves nothing about in-game." The offline validator was passing because it was using the same wrong map to both write and read the tiles. The hardware was reading a different layout, and the wrong tiles were showing the consensus fill rather than the template.

The fix came from running `tools/analyze_btn_body.py` to test whether the original button tiles were actually duplicated, whether the gradient body tiles were genuinely identical. They were not. The original button has almost no real duplicate tiles; every body tile is slightly different from every other. The byte-matcher had been manufacturing false duplicates from a noisy signal. The correct map is a clean linear bijection: display columns 0–7 (the left third of the pill) read from storage rows 2–5; display columns 8–15 (middle third) from storage rows 6–9; display columns 16–23 (right third) from storage rows 10, 11, 0, 1. Within each third, column `c` reads from storage column `c mod 8`. This map is geometrically obvious once the 8×12 storage grid is drawn, the display pill is assembled from horizontal slices of the storage grid, in a fixed order, but it was invisible to a byte-matcher operating on corrupted near-duplicates.

Act two arrived when the Hair button, despite the corrected map, still showed the original background art in its lower-right region. The cause was subtler. The game loads each button starting at OAM tile × 2, and with boundary=1 that means `btn_start + 16`, not `btn_start`. The on-screen button therefore reads chunk-4 tiles `[btn_start + 16 .. btn_start + 111]`, a +16 offset into the button's 96-tile range. The template write covered relative tiles 0–95, which is correct for the first 80 tiles the button actually displays, but the final 16 display tiles (the lower-right block) are at relative positions 96–111, which the write never touched. For Clothes, Makeup, and Hair (in the first three positions), that overflow fell into the next button's storage range, which was also being patched and therefore overwritten correctly anyway. Hair is the last button; its overflow fell into unpatched tiles 512–527, and those tiles sat unchanged in the original data. Confirmed by a live VRAM dump cross-referenced against `tools/dbg_hair_vram.py`. The fix was to write the lower-right block a second time to relative tiles 96–111, redundantly for the first three buttons (overwritten by the next pass) and correctly for Hair.

Act three arrived after all four buttons had passed QA, about three weeks later, when a user report described a black smear and pink pill-body artifact appearing on the selection cursor in the Makeup sub-screens. The cursor is a separate 64×64 sprite occupying real tiles 80–143 in the same chunk 4. `OSYARE_BTN_TILEMAP` maps display row 2–3 / display column 16–23 (the lower-right display block, the same one resolved in act two) onto *relative storage tiles 0–15*. The main template loop wrote all of relative tiles 0–95, which means Finish (btn_start 128) was writing tiles 128–143, precisely the bottom row of the cursor sprite. Because relative tiles 0–15 are never actually displayed by any button (the +16 OAM read shift means the button skips them), the fix was lossless: skip any relative target below 16 in the main loop. The overflow pass at relative 96–111 had already handled the tiles that matter. The cursor sprite was restored to byte-identical original, all four buttons remained fully patched, and the makeup category screens showed a clean cursor. The lesson is still posted in the notes: a button's storage tiles can alias a completely unrelated on-screen element through the tilemap and OAM read shift, and writing "all 96 button tiles" without understanding which 96 the button actually reads is not safe.

#### The L/R pill shared renderer: sampling from clean edge columns, three files, one function

The System/Notebook HUD pills, the rounded pill labels showing Ⓛ システム on the left and 手帳 Ⓡ on the right, appear on the Fashion screen, the "What to do" home menu, and the Go Out map screen. Each time they appear, they are drawn from a *different* R00 file: osyare.R00 chunk 4 for the Fashion screen, scenario_chr.R00 chunk 1 for the home menu and dialogue HUD, map.R00 chunk 5 for the map. The game has no shared sprite library; it bakes a copy of the same art into every file that uses it.

The first rendition of the System pill translation simply erased a rectangular band and drew "System" centered on it, which destroyed the pill's gradient and left a flat dead rectangle surrounded by stripes. The problem was that the Japanese katakana シ ス テ ム occupied most of the pill's interior width, leaving almost no clean columns to sample from. Sampling the full interior width collapsed the gradient stripes to the flat dark base behind the katakana. The fix was the edge-column trick: sample only columns outside the kanji x-range AND outside the badge and rounded-end zone. For System, the correct sample window runs from x31 to x90 but *excluding* the kanji's detected bounding box; for Notebook (手帳), the sample runs from x4 to x64, again excluding the kanji. A median-of-three smoothing pass removes the antialiasing outliers at the kanji's left and right edges.

Once this worked for the Fashion screen, the same logic was factored into a shared `_render_lr_pill` function with per-call parameters for the keep bounds and sample window. The map copy required one additional adjustment: the pill sits 8 pixels higher in the tile canvas than the osyare and scenario_chr copies. What is y=13 on the home-menu pill is y=5 on the map pill; what is y=27 (the decorative dashed line) on the home-menu pill is y=19 on the map pill. The function accepts `ink_y0` and `ink_y1` parameters to handle this shift, making it reusable across all three files without code duplication. The map in-game verify was pending at the time the bridge went down; the standalone test confirmed the render correct.

#### The yesno dialog: when palette index 0 is transparent

The confirmation dialogs (Quit game, overwrite save, informational pop-ups) are sub-engine OBJ sprites with 292 tiles per chunk: three 8×8 sprites forming a 192×64 upper canvas for the question text and alert icon, three 8×4 sprites forming a 192×32 lower canvas for the はい/いいえ buttons, and a 16×16 selection-cursor sprite at tiles 288–291. A straightforward translation would render text in the mint-green interior, avoiding the yellow accent lines and teal border.

The first attempt did exactly this, confirmed the offline render looked correct, and then watched every English glyph disappear in-game. The text was there in the tile bytes; it simply did not appear on screen. The cause seems obvious in retrospect: sub-OBJ palette 14 has white at index 0 in its swatch, and white is the chosen text colour, so the natural impulse is to draw text with index 0. But on DS hardware, OBJ palette index 0 is the hardware transparency key. It renders as completely transparent regardless of the palette swatch colour. Every glyph was a see-through hole in the dialog background, invisible over the character artwork on the layer below.

The correct text index is 1, dark brown, `(88, 56, 8)`, luminance 60, the game's own text ink for these dialogs. The fix sounds trivial once stated, but it consumed a diagnostic loop because the offline render (which applies the palette swatch literally) showed white text correctly and gave no indication of the transparency problem. Validation against a live in-game screenshot was the only way to surface it.

The renderer also had to handle the Yes/No positioning carefully. The selection cursor for chunk 57 occupies canvas x34–50 (Yes slot) and x90–106 (No slot), bobbing a few pixels left-right between frames. The Yes label must center at cx=65 and the No label at cx=122, both at cy=9, to sit clear of the cursor's travel range. A pre-clear pass spanning the full text region from (span_top – 4) to y=63 across the interior x=17–174 was also required to wipe inter-line gaps and the JP serifs that extend above and below each line's nominal band, except for the icon columns x83–107 above the first text line, which must be skipped to preserve the yellow "!" alert circle.

#### The tile-base assumption trap: calendar, Change-Shift ovals, and market pills

A pattern recurred frequently enough that it deserved a name, though it never got one. A signature search would locate tile bytes in a chunk that *resembled* the target button, the right palette indices, the right approximate shape, and that tile offset would be used as the patch address. In several cases the tile returned by the signature search was a *nearby similar tile*, not the displayed button.

The schedule calendar's Back and OK pills were the clearest instance. A signature search returned tile bases 224 and 280 for Back and OK respectively. A live sub-OAM trace, navigating to the calendar screen with BizHawk and dumping the sub-OAM at y=159, showed the displayed buttons are at chunk-4 tiles 216/248/264 (Back) and 268/300/316 (OK), all eight to twelve tiles earlier than the search had returned. Each is an 8+4+1 × 104×32 pill (the same shape as the st3 Back button), not the 8×2 tile blocks the old code assumed. Patching tiles 224/280 left the visible buttons unchanged and wrote English text onto tiles the hardware never showed.

The Change-Shift oval buttons, three tall 32×64 sprites on the schedule grid for Back, Quit, and OK, had the same problem. A signature search returned bases 260, 292, and 324. A live main-OAM trace showed the displayed ovals at 252, 284, and 316, each eight tiles earlier. Patching the wrong tiles produced the "butchered" look reported in the notes: the original kanji survived intact, and an English label appeared in a region the hardware displayed as the lower edge of a different sprite.

The Change-Shift ovals also exposed a typography problem. The oval buttons are 32×64 pixels, small, and the labels Back, Quit, and OK need to fit in the navy-blue centre. Arial Regular at 9 points drops any stroke thinner than approximately 1.5 pixels to zero width. The lowercase "i" in Quit rendered to 0 pixels, entirely invisible, and the "u" and "k" were marginal. Switching to Arial Bold at 9 points restored every stroke; the white pixel count for Quit's label went from 27 pixels to 52. The rule was recorded: at small sizes, use Bold, and verify that every expected stroke is visible in the palette-index render before calling a button done.

The market screen's Back and Open Shop buttons completed the trio. They were initially patched with a generic `_patch_embedded` 8×2 block write, a quick assumption that embedded buttons would be two rows of eight tiles. A live BizHawk sub-OAM dump after a user reported garbled buttons in-game showed both are standard 8+4+1 × 104×32 pills, identical in shape to the schedule calendar buttons. The patch was rewritten on `_render_calendar_button` and passed on all gates.

#### The character-confirm scallop: when there are no clean edge columns to sample

The character-confirm screen (Begin, Start Over, Rename, Return to Title) has orange rounded pills with a white text band. Standard edge-column sampling should work: sample the orange frame, fill, render English in the white band. It did not, because the original Japanese design placed a pink scalloped wave decoration across the top and bottom of the white band, spanning nearly the entire button width. There were no clean edge columns to sample from, the scallop and the kanji together occupied the full interior, and any modal sample of the interior returned the kanji's colour rather than white.

The fix abandoned sampling entirely for this button type. A dedicated `confirm_render` function flat-fills the entire white band (rows y=6 through y=24) with white index 15, scanning inward from the detectable orange frame edge on each row to find where the orange border ends and the white region begins, preserving the orange border and the lavender end-cap decorations while wiping the scallop and kanji together. English text is rendered on top. The scallop disappears because it lives inside the white band; the orange and lavender decoration survives because the fill algorithm is bounded by those colours.

#### The Sevens green-vs-blue: the wrong-address palette pass

The Sevens card-game action buttons (Pass and OK) are sub-OBJ sprites sourced from mg0.R00 chunk 3, not from the mg1 file that holds everything else about the Sevens game, a fact confirmed only by dumping live sub-OBJ VRAM and signature-matching the tile bytes back to their R00 source. The Pass button occupies a 32-tile base at position 328, with a stray ス tail spilling onto the tiles at 360; the OK button sits at bases 392 and 424. Each uses a stripe field of alternating indices 10 and 13.

Before any of that geometry was settled, a palette dump was performed to determine the button colours. The dump requested sub-OBJ palette row 4 at the address `0x05000600`. BizHawk's `memory.dump_to_file` echoed back a *different* address than the one requested, the actual mapped address it wrote. The palette was read from the echoed address, which belonged to a different palette row, and it showed the buttons as blue. An entire first pass was completed on this basis: wrong colours, wrong kanji erase targeting the wrong indices, lost design lines. The user's in-game screenshot showed green buttons, not blue.

The correct palette is a green ramp, sub-OBJ standard palette at `0x05000600`, row 4, with indices 10 and 13 as the stripe field, index 4 as the bright-green frame band and vertical divider line, index 15 as the white frame edge, index 1 as dark green (reading as near-black at this saturation). The entire first pass was thrown away and the button redone from the correct palette. The lesson was explicit enough to earn a dedicated memory note: the very first offline reconstruction of any new sprite must visually match the live in-game screenshot's colours before any geometry or text work begins. If the colours disagree, the data source is wrong, stop and fix that; do not iterate on positions and clears on top of bad colour data.

#### The scenario_chr bulk pass: 577 choices, 29 duplicates, a shared Back, and one missed contact

scenario_chr.R00 is the largest single R00 file at 1.0 MB with 614 table entries and 606 ANCG chunks of 96 tiles each. It contains 577 unique dialogue-choice buttons, every label the player can tap to continue a conversation, across all chapters of the game. The remaining 29 entries are duplicate chunks whose tile data is byte-identical to one of the 577 unique buttons; the dedup logic in `patch_r00_with_table` collapses those automatically by TSV index.

The bulk pass was straightforward relative to the per-screen work: generate TSV, translate, patch. Less straightforward was the shared Back button. The standard `[B] 戻る` Back pill appears in multiple distinct game screens (Sleep, Hobby, Job, Note, Shop, Item-list) and all of them load it from loc_com.R00 index 1, plus six further duplicate chunks that are byte-identical. A single patch function `patch_shared_back_button` covers all seven chunks at once; the dedup ensures they all receive the same translated tile data.

After the bulk pass was committed, a later audit found that loc_com.R00 index 16 had been mistranscribed as `＋＋`. The heuristic that detects CJK and kana characters found none in the label, correctly identified it as likely-English, and skipped it. What the heuristic did not account for was that the label belonged to a phone-contact entry for ナナ, the character "Nana", whose name was written in the contact field in katakana. With no CJK in the main label text and the name field outside the detection window, the entry was silently left in Japanese. Corrected to "Nana" in commit `c98ecd4`.

#### Typography: the left-bearing formula and Arial Bold

Two independent PIL rendering problems persisted across all earlier buttons before being diagnosed and fixed.

The first was a systematic rightward drift of two to four pixels in every centered label. The centering formula computed `tx = (W - tw) // 2`, which places the text's intended left edge at the center of the canvas minus half the text width. Correct for a naive model. But PIL's `ImageDraw.text((tx, ty), ...)` draws with the glyph's left edge at `tx + bb[0]`, where `bb[0]` is the font's left-bearing offset, the advance from the draw position to the first visible ink. At typical button label sizes, `bb[0]` is two to four pixels. Every label drawn without subtracting this offset appeared shifted that far right. The correct formula is `tx = (W - tw) // 2 - bb[0]`, and every button translated before this was diagnosed had to be re-examined for the drift.

The second was thin-stroke disappearance at small sizes. Arial Regular at 9 points subpixel-renders strokes below approximately 1.5 pixels' width to zero or near-zero alpha, which in palette-index space rounds to transparent. The practical consequence appeared on the Quit oval button: the lowercase "i" in "Quit" rendered to 0 pixels, vanished, and the "u" and "k" survived but barely. Switching to Arial Bold at 9 points raised the white pixel count from 27 to 52 for the entire word. The rule generalised: at any size below 11 points, use Bold.

#### The skip-already-English rule: restraint as craft

Early in the graphics phase the pipeline was configured to re-render all labels, including those already in English. Studio names on the map (NOIZE, AKINDO), 25 melody names in sound.R00, 18 CD labels in shop.R00, all received a PIL-rendered replacement of the same text they already displayed. The results were uniformly worse than the originals. The original art had been drawn at authoring time with care: the letterforms had accurate weight and spacing, the antialiasing was properly done for the target resolution, the layout had been tuned for each label's specific dimensions. The PIL approximation at 96-tile resolution with a generic font was visibly coarser.

The fix was to check each TSV entry for the presence of CJK, hiragana, or katakana characters before patching. If none are present, the original tile data is preserved. Fifty-one labels across five files were left alone this way: 18 in shop.R00, 25 in sound.R00, 5 in map.R00, 2 in scenario_chr.R00, 1 in loc_com.R00. The "skip" rule is not a shortcut; it is a judgment that the original art is higher quality than the replacement would be, and that translation means improving access to the game's content, not mechanically overwriting every pixel that contains any character.

#### The title screen's seven buttons

title.R00 holds its seven buttons (New Game, Continue, Extras, Options, Album, Sound, Mini Game) in a single 768-tile ANCG, with each 96-tile button starting at a multiple-of-96 tile offset. The file was listed as TODO in the button map and resolved in the same session as the scenario_chr bulk pass, using the standard 96-tile renderer at the known offsets.

The front-end Back buttons on the Title sub-menu screens (Extras, Album, Sound) required additional care because their OAM shapes diverge. Album and Sound each have Back as an 8+4+1 × 104×32 pill (the same shape as the in-game shared Back), with bbox x(38,76) y(11,29) and center y=19.5. Extras uses a different **16-wide** layout, two 8×4 sprites, 128×32, where the original 戻る sits at x47–72 y5–18, centering "Back" at y=11.5. The original `_patch_back_sprite_at` function for these labels used font size 12 with a 2-pixel stroke width, which left a dark halo artifact above "Back" where the stroke overshot the tight clear box. Routing all three through the same `_clear_and_render_sysmenu_button` function (font 14, white fill 14 + thin outline 3) eliminated the halo and brought the front-end buttons visually in line with their in-game equivalents. The 16-wide Extras Back serves as a reminder that the same label text at the same font size can land at a very different vertical position depending on the OAM sprite shape, the Extras "Back" sits roughly eight pixels higher than the Album/Sound "Back", and that the y-range must be derived from the original kanji's actual position in the *correct* OAM shape, not carried over from a geometrically similar button in a different chunk.


---

## Part IV: The toolchain and the way of working

### The Infrastructure Layer: Tools, Agents, and the Memory That Held It Together

*Expanded treatment of §8 (BizHawk bridge), §9 (button-critic/skill), and new §
on project organization. Covers the full tool ladder from no$gba through Claude
Code; the May 23 Gemini decision-fork; the NDS Lua bridge adaptation; navigation
discipline; the deterministic QA gate; the adversarial critic design; the
three-tier memory architecture; the Ralph offline-first loop; the commit and
staging rules; and the massively-parallel worktree infrastructure.*

---

### The BizHawk Bridge: From Screenshot-Narration to a Model That Played the Game

#### The emulator ladder: five tools and the reason each one broke

Every tool in this project arrived as the answer to a failure by its predecessor. The emulator progression is a clean version of that arc, four tools tried, one that worked, and the reasons for each switch were never obvious beforehand.

**DeSmuME** was first on the bench, chosen because it ran the game and had a Lua console. It proved useful for a while, conditional breakpoints in **no$gba** (the second tool, chosen over DeSmuME specifically because DeSmuME lacked conditional and range breakpoints) caught the script interpreter at `0x02029CB4` and cracked the text encoding. But neither DeSmuME's Lua nor no$gba's debugger could do anything useful for graphics verification: they could show memory, but they couldn't autonomously navigate the game to a target screen and screenshot it.

**py-desmume** was the third attempt, and the most instructive failure. SkyTemple's Python binding to DeSmuME 0.9.13 could address the full DS address space, crucial, because PyNDS (the competing option, a Python wrapper for the NooDS core) silently clamped every `readRam` call to `0x3FFFFF`, making VRAM at `0x06000000`, OAM at `0x07000000`, and palette at `0x05000000` simply invisible. py-desmume could reach those addresses. But when it opened NANA's ROM it autodetected the 8192-byte EEPROM 64 Kbit save as 4 Kbit, logged `BackupDevice: size = 4 Kbit`, and the Continue button on the title screen went grey. Two workarounds were tried: stripping the 122-byte DeSmuME footer to leave a raw `.sav`, and calling `emu.set_savetype(2)` before `emu.open()`. Neither held. Without a working save, scripted navigation into the game was impossible, and scripted navigation was the whole point.

#### The May 23 Gemini decision-fork

The break came from a research conversation with Gemini on **May 23**, which started as a question about MCP tools for NDS tile composition and ended as a consequential architecture decision. The session surveyed a range of options: **mcp-gameboy** (a TypeScript MCP wrapping a GameBoy emulator, too narrow), **pyxel-mcp** (Pyxel retro engine, no NDS support), **mcp-retroarch** (plausible but architecturally heavy), **DeSmuME + Lua** over a socket (correct memory access, but the inter-process communication overhead was deemed "significantly more complex"), and **PyNDS** (synchronous Python, native nanobind wrapper, frame-by-frame control, the session's recommendation). The session's last line: *"PyNDS seems to be the breakthrough we needed."*

It was not. The PyNDS main-RAM clamp, something the Gemini session hadn't mentioned, made it useless for the graphics work. But the research conversation had surfaced something that mattered: the existing open-source **BizHawk Debug API for AI** Lua bridge, originally written for the NES, and the idea of building an NDS-tailored MCP server on top of BizHawk. BizHawk's MelonDS core had real DS memory mapping, a reliable Lua engine, and, unlike the headless PyNDS approach, a running emulator the human could also watch. That pivot wasn't in Gemini's recommendation. It happened because PyNDS was tried and hit the wall, and BizHawk was the obvious next candidate the session had already named.

#### Forking the NES bridge for the Nintendo DS

The upstream Lua script was a general debugging bridge for NES emulation in BizHawk: memory reads, writes, search, snapshots, CPU state, breakpoints, trace logging. It communicated via LuaSocket on port 9876, with a file-IPC fallback for environments where BizHawk's Lua engine didn't pick up the socket reliably across versions, the NDS fork kept this fallback as the default supported path and silenced the long socket-error trace to reduce noise.

What the NDS adaptation had to add was an entirely new domain layer and a full command set the NES original had never needed. The MelonDS core in BizHawk 2.10+ exposes memory through a single **ARM9 System Bus** domain that addresses the full DS memory map (`0x02000000` for main RAM, `0x04000000` for I/O, `0x05000000` for palette, `0x06xxxxxx` for VRAM, `0x07000000` for OAM) rather than separate named domains per region. The bridge configuration had to be rewritten to use `DEFAULT_SYSTEM_DOMAIN = "ARM9 System Bus"` with `MAIN_RAM_BASE = 0x02000000`, and all inherited memory operations had to be parameterized for this domain.

The NDS-specific command set added nine new raw actions beyond what the NES bridge had ever exposed. In the header of `bizhawk_debug_api.lua`, they are listed explicitly: `screenshot.take {path}`, `input.touch {x, y, frames}`, `input.touch_release {}`, `frame.advance {frames}`, `oam.parse {engine}`, `dispcnt.decode {engine}`, `powcnt.read {}`, `vramcnt.decode {}`, and `bg.read {engine, index}`. Each one was purpose-built for the graphics phase. A Python MCP server wrapped all of these as callable tools, so Claude Code (Opus) could navigate the game, dump hardware state, and screenshot results in the same session as it edited the patcher code.

The result, finally, was the thing the project had been reaching toward since March: **the model could play the game.** It could boot the ROM, pass through the NDS splash, skip the NANA intro, take the Continue path, walk menus by button presses and screen touches, dump VRAM and OAM and palette at any scene, screenshot the result, and read that screenshot to decide whether a patch was correct.

#### Navigation discipline: the rules behind the automation

A working bridge is not the same as a reliable one. The NAVIGATION_GUIDE that grew out of the graphics phase is a document of hard-won operational discipline, and most of its rules exist because some variant of the naive approach had already failed.

The first and most important rule: **always take the Continue path, never press Begin.** The Load Menu presents four buttons; the cursor defaults on Continue; Continue loads the existing save and drops the player into the in-game "What to do..." menu. Begin triggers a long unskippable opening cinematic. Pressing Begin accidentally in a live session meant a hard reset; in an autonomous loop, it meant the agent was locked out of the game for minutes. The correct one-shot boot sequence was codified as: `press A; sleep 6; press A; sleep 2.5; press A; sleep 8`, three A presses through the NDS splash, the NANA intro, and the Load Menu, with empirically verified inter-step timings. The BizHawk socket has a 30-second timeout, long enough for the full ~20-second startup batch; shorter timings caused inputs to land mid-transition and be silently swallowed.

The second rule: **save-state slots go stale after any rebuild.** BizHawk's save states bind to ROM content. After overwriting the patched ROM, even a no-op rebuild that changed a single byte, all numbered slots either failed outright or restored a mismatched VRAM that looked correct for a frame and then glitched. The standing instruction was "after any rebuild, do not load save state slots; re-navigate from boot via Continue." This is unintuitive, save states feel like the fast path, but it was the only reliable verification path, and a stale state had already produced a false clean reading that had to be thrown away.

The third rule governed the **touch XOR bug**. BizHawk 2.10 and 2.11 have a confirmed regression (GitHub issue #4535) where scripted touch coordinates get XOR'd to neutral whenever a mouse binding exists on the touch row of the NDS controller config. The tap fires, the `Touch=true` boolean registers, but the coordinates land at the mouse cursor's current position rather than the values the script sent. The workaround required two steps, both mandatory: rebind the `Touch` row in Config → Controllers away from the mouse (F12 worked), and physically park the mouse cursor at position (0, 0) before any scripted tap. XOR with neutral passes through. The key names in the Lua call have a literal space, `"Touch X"`, `"Touch Y"`, and using `"TouchX"` or `"TouchY"` produced a silent no-op, adding a layer of confusion to a bug that was already hard to diagnose.

The fourth rule was the **close → patch → open cycle**, which the patcher itself enforced. Windows gives BizHawk an exclusive file handle on an open ROM; writing to that handle from a second process produced either a PermissionError or silent file damage. The patcher's `main()` does an `os.rename` roundtrip before any patch work, a lock-check that exits with code 1 and a clear message if the file is held. The autonomous loop's correct sequence was therefore: `system.close_rom` to release the lock, run the patcher, `system.open_rom` to reload the rebuilt ROM. Skipping the close produced a corrupted build; skipping the open left the agent staring at pre-patch VRAM with no way to know it.

The fifth rule was more arcane but cost real time: **`memory.dump_to_file` echoes the actual mapped address it wrote**, which can differ from the address requested. The BizHawk Lua bridge normalizes or clamps the input address to the memory domain and reports the result. Trusting the input address rather than the echoed one was the precise cause of the "Sevens green-vs-blue" mistake: a dump was requested at one palette address and silently landed at another, the wrong palette was read as correct, a whole patch pass was done under it, and the result had to be discarded and redone when the actual on-screen colors turned out to be wrong. After that incident, the NAVIGATION_GUIDE's rule was blunt: "Trust the echoed `address` field, not your input."

The sixth rule was the **POWCNT lcd_swap label reversal**. The `powcnt.read` helper in the bridge reports `engine_a_screen: "bottom"` on the scenes where this game runs `POWCNT1 = 0x820F`, but that is the opposite of what GBATEK says. Per GBATEK, bit 15 = 1 means Engine A drives the top screen. The game's UI lives on the bottom screen, driven by Engine B (the "sub" engine). Trusting BizHawk's label would have pointed all the OAM and tile work at the wrong screen. The rule was: trust the GBATEK bit, sanity-check against the reconstructed tile addresses. The `engine` parameter for `oam.parse`, `dispcnt.decode`, and `bg.read` is literally the string `"sub"`, passing `"B"` causes these calls to silently read the main engine instead, which is why an early `oam.parse` returned an all-`0xC0` blank list and looked like a bridge bug when it was a parameter bug.

#### The ROM filename covenant: why v4 survived so long and then retired cleanly

The decision to name the patched output `YNAJA4_00_patched_v4.nds` and never bump to v5 was not aesthetic. BizHawk's SaveRAM is keyed by ROM basename: `YNAJA4_00_patched_v4.SaveRAM`. Renaming the ROM to v5, or any other filename, would orphan that save file, the Continue path would find no matching save, and the mandatory fast-boot sequence would fail at its third press. The `_v4` suffix was the exclusive lock workaround formalized: the in-flight base ROM stayed loaded as v4 while the patcher wrote to v4's same path after each `close_rom`. On June 13 (commit `c89a2b8`), once the graphics phase was complete and there was no longer an always-open base ROM to protect, the versioning scheme was retired: the patcher now writes in place to `roms/YNAJA4_00_patched.nds`, overwriting its own input. The Extras (Album/Sound/MiniGame) unlock bypass was also removed in the same commit.

---

### Automating the Loop: The Deterministic Gate, the Adversarial Critic, and the Skill

#### The failure this loop was built to prevent

The button-translation loop that ran during the graphics phase was not the first attempt at automation. It replaced a naive auto-loop that had accepted broken buttons. The prior version used a single visual check, a lenient inline judgment by the same agent doing the translation, and it could not reliably catch the recurring failure mode of this game's tile format: un-erased Japanese stroke fragments that shared the white fill palette index (14/15) with English glyphs. When the JP residue was in the same index as the English text, no color-based metric could separate them, and an agent evaluating its own output had every incentive to read "probably fine" as a pass. The redesign starts from this failure and makes it structurally impossible.

#### The qa_button_render.py deterministic floor

The first gate is `tools/qa_button_render.py`, a deterministic Python script that operates entirely in **palette-index space**, the raw 4bpp values the game actually renders, not the colors those values map to in any particular palette. It applies four hard checks to the rebuilt chunk:

**`text_present`** confirms that ink pixels, palette indices 1–5 and 13–15, the text ink range, exist inside the designated text zone. Index 0 is the OBJ transparency key; a glyph rendered in index 0 is invisible in-game, and this check catches that failure before a pixel of rendered color is ever examined.

**`centered`** measures the centroid of the text mass within the zone and computes `dx` and `dy`, the horizontal and vertical offsets from zone center. Configurable via `--center-tol` after calibration on known-good chunks; the metrics report gives the actual offsets so the threshold can be tuned rather than guessed.

**`body_preserved`** verifies that at least a threshold fraction (controlled by `--body-keep-ratio`) of the original gradient-range indices (6–12, the pill body) survive in the patched chunk. Flattening or zero-filling the body is the failure mode that makes buttons look like plain rectangles; this check catches it geometrically before any visual inspection.

**`no_overflow`** flags ink pixels that have escaped the text zone into adjacent areas, badge regions, neighboring tiles, frame borders. Overflow was the failure mode named the "Hair-overflow class" after an early button that wrote into the hair-decoration tile alongside the label.

The tool produces a JSON metrics report and a side-by-side overlay PNG: original chunk on top, patched chunk below, both rendered at the same palette-index colormap so the comparison is apples-to-apples. It uses the same `tiles_to_pixels()` function as the patcher itself, so it sees exactly the data the game will decompress and display, not an approximation. A `--selftest` mode validates the tool's own arithmetic without needing any ROM; `CLAUDE.md` mandates running it whenever the tool is changed.

`overall_pass` false means the attempt fails immediately. The adversarial critic that follows can add reasons to fail; it cannot remove reasons the metric already found.

#### The button-critic: separate context, default FAIL, speaks the code's language

The second gate is a **`button-critic` subagent**, a separate Opus instance with a clean context, read-only tools, and one standing order: default to FAIL. It exists because inline judgment by the agent doing the translation reintroduces the self-acceptance bias the loop was designed to eliminate. The SKILL.md rule is categorical: "Never judge a button inline in the main session. If you find yourself about to write a verdict yourself, stop and delegate instead."

The critic's primary job is the failure mode the deterministic tool is deliberately blind to: **JP residue in shared-index overlapping pixels**. It reads the overlay PNG, original on top, patched below, and compares them for surviving Japanese strokes. Because JP and English glyphs can share index 14 (white fill) and appear as a single white mass to the metric, the visual comparison is the only way to detect residue when the two scripts overlap spatially. The critic also checks glyph correctness: it reads whether the English actually spells the expected word, catches missing or transposed letters, and will FAIL a button that passes every hard metric but reads "Shoping" instead of "Shopping."

The `fix_hint` the critic returns is phrased in the code's own vocabulary. The patcher moves text vertically with a per-label `ty_nudge` constant: positive nudges the label down, negative nudges it up. The QA tool's `centered.dy` uses the opposite sign, dy is negative when the text sits too high, positive when too low. The critic translates between these conventions explicitly: `centered.dy = -3 (text too high)` becomes `fix_hint: "increase ty_nudge by ~3 (positive = down)"`. The hint feeds directly into code without the generator having to do any sign-arithmetic.

The `PASS_OFFLINE` verdict codifies the "offline ≠ in-game" constraint as a formal protocol state. For chunks with non-trivial storage-to-display remapping, most visibly the osyare fashion buttons, whose 8×12 tile storage is retiled into a 192×32 horizontal pill for display, a clean offline chunk render proves only that the bytes decompress without corruption, not that the tile-remap logic reassembles them into the right shape on screen. `PASS_OFFLINE` is the maximum verdict the critic can return at the offline gate for such layouts; it cannot become a final PASS until the in-game screenshot is taken and the critic evaluates that.

#### The translate-button skill: one button, bounded attempts, human closes the loop

The `translate-button` skill codifies the full loop as a bounded, gated pipeline. Inputs are confirmed upfront: the target FILE, its ARM9 TABLE address and ENTRIES count, the CHUNK index, TILE_COUNT, EXPECTED_TEXT, the text ZONE coordinates, and the `--skip` set, the names of every other patch operation to skip during the rebuild so that only the target chunk is written. The `--skip` pattern is a deliberate isolation architecture: it keeps a concurrent-button session from cross-contaminating another, and keeps each rebuild fast by skipping all the chunk operations the current button isn't touching.

The loop is: edit → rebuild with `--skip` → offline QA gate → offline critic gate → `close_rom` / `open_rom` cycle → navigate to scene → in-game screenshot → in-game critic gate → human. Three attempts maximum, then STOP. On exhaustion the instruction is blunt: do not commit, record the failure in the relevant notes doc, present all artifacts to the human, and wait. Nothing commits without both critic verdicts and explicit human approval; the human is the final gate, not an optional sign-off.

One button per loop iteration. Batching buttons had let artifacts slip through in the earlier phase because no single pass examined any individual button closely enough, the one-button rule came from that. The loop does not finish early because a button "looks right"; it finishes when both critics have said PASS and the human has said yes.

#### The glyph automation dream

The ambition stated in the very first line of the May 23 Gemini session, "automate the glyph regeneration using Claude Code", was the original motivation for all the emulator work. The actual glyph automation story was more complicated, and more honest: trigram models (`build_glyph_model.py`), JIS-ordered range matching (`match_glyphs_to_jis.py`), and a five-candidate transcription picker all cut the human burden substantially, but none ever closed the identification loop. What the NANA font required was not just image recognition but the ability to decompose a highly compressed 8×12 pixel kanji into its constituent radicals and match it to a Unicode codepoint, a task Opus was not reliable enough at to meet the accuracy bar the project needed.

That gap closed only partially, and only later, with a different model: **Fable** (claude-fable-5), which finally began to shoulder the glyph identification work that had stubbornly remained human throughout the Opus era. It's an appropriate coda. The project's hardest sub-problem tracked the capability frontier closely enough that a model upgrade was what finally budged it.

---

### How the Work Was Organized: Tools, Models, Worktrees, and Memory

#### The tool ladder: five environments over three months

The project was not built in Claude Code. It arrived there after three months of environment evolution, and the path matters because each tool was chosen to fix a specific limitation of its predecessor.

**DeSmuME** (March–April) was the starting point, adequate for save-state dumps and manual screenshot annotation but unable to do the conditional and range breakpoints the script-interpreter hunt required. **no$gba** (April) replaced it for that specific purpose: its debugger had the breakpoint primitives DeSmuME lacked, and a conditional breakpoint on `cmp r0, 0x90` at `0x02029CB4` cracked the text encoding in a single session. **Cursor** (March 22 through approximately May 6) was the primary coding environment for the text-phase RE: Python extractors, the grammar validator, the pointer-patching architecture. **Antigravity** overlapped with Cursor during the same window, handling some of the ARM analysis RE work.

The handoff to **Claude Code** happened in two steps. The April 25 Grok conversation found that Opus was the only model that had held up on ARM9 binary analysis, "Gemini 3.1 Pro and Composer 2.0 Fast both failed" was the explicit finding, and recommended that Opus drive Ghidra via GhidraMCP rather than continuing the screenshot-and-narrate loop. The first Claude Code session appears in the transcript index on **April 25**; the first commit landed on **May 12**; by the time the graphics phase was underway in late May, Claude Code was the primary environment for everything.

#### The model arc: Opus as workhorse, Gemini as research bridge, Fable as closing act

The model choices across the project's phases were deliberate and, in each case, driven by a specific capability requirement.

**Gemini** appeared in two research threads: the April 28 Frankenstein radical decomposition session for ambiguous kanji, and the May 23 tooling research session that surfaced BizHawk as the emulator path. Neither used Gemini for code generation or RE; it was a research instrument, consulted for domain breadth rather than precision. Gemini 3.1 Pro had been tried on ARM analysis and found wanting.

**Opus** was the workhorse for everything else: ARM9 decompilation via GhidraMCP, the text-engine hooks, every R00 graphics patch, the BizHawk navigation, and the button-critic subagent, whose agent definition file specifies `model: opus` in its frontmatter, the only model the project considered reliable enough for adversarial visual judgment. The `Co-Authored-By` trailer on every commit (`Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>`) made the model explicitly part of the record.

**Fable** arrived at the end and took on the one task Opus had never solved cleanly: autonomous glyph identification at scale. A fitting endpoint for a project whose every hard problem had eventually been dispatched by finding the right tool for the right job at the right moment.

#### The massively-parallel worktree infrastructure

The Claude Code work was not a single linear session. The session index contains **240 total transcript files**, of which **173 are marked SUB**, subagent sessions spawned from a parent context and run against isolated worktrees. The git history records **12 distinct `claude/` worktree branch slugs** alongside the main `attempting-to-translate-tiles` branch: names like `lucid-vaughan-11da69`, `stupefied-allen-fa6cf2`, `nifty-goldstine-2651fe`, `inspiring-tesla-2efeca`, and others. Claude Code created named git worktrees for parallel work, one worktree per concurrent investigation or translation pass, so that multiple agents could read and write files without treading on each other's in-flight state.

The subagent pattern was not just organizational convenience; it was a principled response to the self-acceptance bias problem. When the translate-button loop calls the button-critic, the SKILL.md instruction is `MUST DELEGATE via Task tool`, the critic is structurally a separate process with an empty context, not an inner monologue of the translating agent. It cannot know what the parent "wanted" to be true. The same pattern appeared in the text-phase audit: multiple independent reviewer subagents per group, with the explicit goal of getting verdicts that weren't anchored to each other's priors. The infrastructure, worktrees, subagents, the Task tool, made independence enforceable rather than aspirational.

#### The three-tier memory architecture

Any project that runs across 240 sessions, with subagents that start cold and know nothing of prior conversations, needs a persistent knowledge layer. This project built one in three tiers.

The first tier is **`CLAUDE.md`** at the repo root: the stable skeleton, loaded at the start of every session, containing palette-index conventions (0 = transparent, 6–12 = pill body, 1–5 and 13–15 = text ink), hard rules (never push, never commit without both gates and human approval, never auto-commit a failure), the build command templates, and the list of per-feature notes docs to read before any button work. `CLAUDE.md` is sparse by design (it is the invariant that doesn't need updating) and it explicitly defers to the second tier for the knowledge that grows.

The second tier is the **per-feature notes documents**: `r00_translation_progress.md`, `r00_button_map.md`, `ui_button_style_notes.md`, `lr_pills_notes.md`, `yesno_dialog_notes.md`, `osyare_button_template_task.md`, and `NAVIGATION_GUIDE.md`. These are the living knowledge layer, documents that grow with every button, every pitfall, every correction. The SKILL.md instruction is "read these first (every time)"; the `CLAUDE.md` "Self-improvement" rule mandates "at the end of every button (pass or fail), append what was learned to the relevant notes doc." One or two lines: the symptom, the cause, the fix or threshold. The mechanism by which the loop stopped relearning the same mistakes was not model memory. It was text files that accumulated facts and were read before each new iteration.

The third tier is the **user auto-memory system**: the `memory/` folder under the project's `.claude/` directory, with a `MEMORY.md` index and a collection of `reference_*` and `feedback_*` files that the memory system automatically reads and updates across sessions. Where the per-feature notes captured domain knowledge (how does this button type work), the auto-memory captured operational feedback, the rom-lock cycle, the v4 naming covenant, the staging exclusions. Together, the three tiers maintained enough context across 240 sessions and a seven-person-equivalent cast of subagents that the project did not have to re-derive its own conventions.

#### The Ralph loop: offline-first, batch verification

The translate-button skill, one button at a time, runs in-game verification after every offline gate pass. That cadence, close, patch, open, navigate, screenshot, judge, close, patch, open, is correct for individual button development but expensive for an audit campaign over a group of buttons that are already believed to be roughly correct.

The **Ralph loop** was the batch complement: an offline-first method used during the Phase 4B audit campaign (June 7) that deferred BizHawk verification to the end. The loop ran all buttons through the offline deterministic gate, iterated on any that failed, and only when the whole group had passed the offline check did it do a single rebuild and one in-game pass. The close/patch/open/navigate/screenshot cycle was the expensive step; batching it across a whole group rather than running it per-button compressed hours of round-trips into a single verification pass. The Ralph loop is the offline-first complement to the translate-button loop's in-game-per-button strictness. Neither was wrong, each was appropriate to its phase.

#### Commit and staging rules

The `/commit-staged` skill enforces the full commit format: present-tense summary under 64 characters, one prose paragraph under 500 characters, no em-dash or semicolon or list-hyphen, and the `Co-Authored-By: Claude Opus 4.8 (1M context)` trailer, so that the model is part of the commit record.

The staging rules were just as strict. The `.claude/` directory holds worktrees, agent state files, and per-session JSONL transcripts; none of it belongs in the project's git history. The rule, stage paths explicitly, never `git add .` or `git add -A`, leave `.claude/` and `*.jsonl` untracked, was written into the auto-memory system as a persistent feedback file after one early session nearly staged several megabytes of session transcripts alongside a two-line code fix. The patcher's `--skip` isolation and the `git add` exclusion rules were the same principle applied in two different domains: surgical scope, never blast radius.


---

## Part V: The audit

### The audit's four phases

By early June the translation was, in one narrow sense, done: 1,655 labels across twenty-five R00 files, the patcher wired up, the ROM rebuilt and bootable. What nobody had answered honestly yet was whether any of it was actually right. The misread risk was real; the render-quality risk was real; and somewhere out in the thirty-two R00 files there might be entire screens of Japanese text the original survey never reached. On June 7 a campaign plan went into the ledger with four numbered phases, the structure made explicit before a single reviewer ran.

Phase 2 was a visual sweep: `render_r00_atlas.py` generated side-by-side original-vs-v4 atlases for every chunk, and each row was classified BAD or pass. The sweep had a priority ordering, `mg_rslt_128` first (known corruption), then `endsel_256`, `endsel_128`, `mg4_256`, `mg0_128`, `mg0_64`, `mg1_48`, then the lower-risk 96-tile-template groups. Phase 3 ran independently: three `general-purpose` subagents reviewed each translated group's labeled atlases without coordinating, their individual verdicts tallied, and anything reaching two-or-three agreement escalated to Phase 4. Phase 4 applied the text fixes Phase 3 confirmed. Phase 4B was the rework wave, every BAD-classified render from Phase 2, plus any orphaned labels Phase 3 had found, addressed offline before a single emulator boot.

That four-part sequencing was not a luxury. Mixing render-quality fixes with transcription fixes with coverage gaps would have created a shifting target; running everything through the emulator at every micro-iteration would have eaten hours to the close-ROM / patch / reload cycle and the stale-VRAM gotcha that had already cost time before. The user made the constraint explicit at the Phase 4B kick-off: do the entire offline list before touching BizHawk. Every fix was verified by calling renderers directly on decoded original chunks, `tools/_*preview*.py`, not by rebuilding the ROM. One full rebuild happened at the end, followed by one emulator boot. The ledger records it plainly: "Ran as a Ralph loop (14 iterations) per the user's 'do the full list offline first, single in-game boot at the end' rule."


### The BAD list and what each item actually was

Phase 2 produced six hard-classified entries and one carry-over, and the distinctions mattered because they drove different Phase 4B strategies.

The clearest hard junk was **mg4_256**. The minigame-4 topic banners, nine 256-tile chunks spanning chunks 101–109, had been processed by the OLD-shared renderer, which worked fine on single-line simple chunks but reliably junked multi-line and multi-element art. Here the result was un-erased multi-line kanji ghosts behind the English, and the English itself squashed into a single overflowing line. The original JP had two layouts: SHORT (a roughly 32px-tall pill, for the six one-line "Topic: X" banners at chunks 101, 102, 106–109) and TALL (a roughly 50px-tall pill, for the three two-line instruction banners at 103–105). The rework built clean baked-background bins via Gemini for each layout, regenerated the crisp original interior checkerboard in index space (idx13 light-pink / idx15 white, 1×1 alternating, eroded 1px to preserve the inner bevel), and overlaid English at a uniform size-15 font with a 1px dark-pink idx1 outline. Six of nine chunks earned critic PASS outright; the remaining three were resolved by objective pixel measurement after the critic called overflow that a margin probe disproved.

**endsel_256** was thirty-one narration banners, full sentences, not button labels, arranged as 256-tile thought-bubble sprites. The OLD-shared renderer had destroyed the band structure (dark-purple upper band, maroon stripe, black lower band, tail bubbles) and squashed multi-line JP into a single overflowing line. The user's first instinct was to revert these to JP entirely: they were long, they were hard to reach, and a good multi-line renderer felt speculative. That revert was made and rebuilt, and then reversed the same day when a proof-of-concept renderer proved that a full-text-region maroon fill could wipe the index-sharing text cleanly. A baked clean bubble background, derived from a user-cleaned source PNG quantized to exactly five palette-exact colors, was used as the base, and `_render_endsel_narration` overlaid English at a uniform size-11 with lavender idx-15 fill and 1px black idx-1 outline, clipped to the bubble body interior. All thirty-one rendered clean.

**endsel_128** was thirty-one choice cards, and before any code was written came the layout discovery that avoided a repetition of the osyare hours: the assumed layout (a wide two-column sheet per card) was wrong. The true layout was a tall 8×16 portrait card, 64×128 pixels, with a speech-bubble icon and a vertical two-column JP label. There were two distinct card designs, design A (full-width x0–63, shorter y11–116, red frame with red-dot interior grid, chunks u0–u6) and design B (inset x2–61, taller y7–120, purple frame, no dots, chunks u7–u30). The "no assumptions" rule had been codified in memory after the osyare layout cost, and it held: bbox investigation before any rendering code. Per-design masks were painted, `endsel_128_textmask_A.bin` and `_B.bin`, the interior cleared to the card's dominant interior index (not a hardcoded value, a distinction that would matter three days later), and English overlaid in crisp white idx-15 at one of three standardized sizes (13/11/9, plus 8 as last resort), with long words abbreviated in the TSV so labels stayed readable. The diamond-texture flattening in the text zone was an accepted tradeoff the user ratified explicitly.

**mg1_48** round headers, ten 48-tile chunks spanning chunk 6 through 15, were the ten 第N回 stylized emblems that appear at round transitions in the Sevens card game. The Phase 2 atlas showed the original emblem not erased, with a small "Round N" label stamped on top of it, the original kanji ghosting heavily underneath. The decision was to revert: the 第N回 had too strong an artistic identity to overwrite legibly, and the "N" numeral carries the meaning even in Japanese context. The revert was implemented by forcing mg1_48 into the patcher's skip set; all ten chunks were verified byte-identical to the original.

**mg0_64** and **mg0_128** were a different failure class, not render junk, but style downgrade. Three 64-tile chunks (パス/ギブアップ/あがり at chunks 5, 7, 9) had become small English labels on black backgrounds, clean in the sense of no residue but stripped of the original's flashy stylized katakana announcement look. Four 128-tile chunks (1位–4位 ranking emblems) had similarly become small "1st–4th" labels on black where large numeral art had been. mg0_64 was reworked: the card is a single 8×8 (64×64) chip, not the split layout the original analysis guessed, with a red frame, white bevel bands, and two diagonal corner folds. A baked border mask traced from the user's painted reference preserved the frame byte-for-byte; the gray/white 4×4 checkerboard interior was regenerated from the origin; and English was drawn ALL-CAPS in white idx-15 with red idx-2 outline and gray idx-4 shadow. The all-caps decision was deliberate: lowercase "give up" at the size-limited width fused the "g" and the "a" of "ass" into an illegible blob. mg0_128 took the revert path for the same reason mg1_48 did, the big stylized numeral is the art, and "1st–4th" in tiny English does not replace it. Both confirmed byte-identical.

The seventh item was not a visual render failure at all. **mg_rslt_128 chunks 9–18**, nine character arrival banners ("ナナが来た!", "ノブが来た!", and so on through the cast, plus お手伝い終了 as the tenth, had been silently skipped by the entire pipeline because their entry in `mg_rslt_128_labels.tsv` was labeled "roulette frame" with no kana detected. The no-kana-skip logic treated them as non-text, and they passed through Phase 2 appearing as untranslated JP rather than garbled EN, so they were not technically BAD renders. They were a data pipeline miss the visual sweep could not catch on its own. Re-reading the TSV against the actual chunk content found the mislabel. This was the largest single body of untranslated reachable text in the BAD list, and it is a structurally distinct failure class from render junk: a silent false-negative in the labeling rather than a renderer that went wrong.


### The two conscious reverts, verified byte-identical

It is worth being precise about what the reverts were. They were not deferrals or omissions. They were deliberate design decisions, the equivalent of a localization team deciding that a particular element works better in the source language, and were executed with the same rigor as any translation. mg1_48 and mg0_128 were both added to the patcher's skip set, and both were confirmed by direct chunk comparison to be byte-identical to the JP originals. The Phase 4B outcome table records both with "bytes == orig" as the gate criterion. A revert that leaves a single wrong byte is not a revert.


### The contradictory-verdict trap and objective tie-breaking

The mg_rslt_128 arrival banners produced what the progress notes call "the documented contradictory-verdict trap", approximately forty-four button-critic invocations across iterations 3 and 4 of the Ralph loop, with the critic repeatedly calling the text "right-shifted" on the oval banners. The critic was wrong. The actual oval center was measured in pixel space using a dedicated probe tool; the text ink was landing on the correct center. The critic's visual opinion, formed from the rendered image, was apparently confused by the asymmetric sunburst pattern inside the oval, which creates an impression of leftward mass that makes centered text appear right-shifted. The resolution was not to run more critic invocations and hope the vote changed. It was to prove the center measurement objectively and treat the contrary verdicts as noise. This extended the standing rule: the critic can fail a passing button but cannot rescue one the hard metrics failed, and contradictory critic verdicts on a single button are resolved by objective pixel measurement, not by repeating the vote until it comes out differently.

The three mg4_256 banners where the critic called overflow were resolved the same way: a margin probe measured the actual pixel clearance, confirmed it was within spec, and the critic's verdict was overridden. Six of nine received clean PASS verdicts; three were resolved objectively. The math produced the ground truth.


### Phase 3 and the nine confirmed misreads

The misread audit ran all translated groups with a transcription surface, groups where labels were derived from a human reading a glyph and typing its romanization, not groups where labels were hardcoded by the translator. Twenty-three TSVs, 1,853 rows, each reviewed by at least three independent subagents without coordination. The method was deliberately adversarial: reviewers were told only what the current English label was, given the labeled atlas, and asked whether the Japanese glyph matched. Nine items across five files reached the confirmation bar.

The nine are worth naming in full because the variety of evidence instruments is the real content of what "≥3 reviewers" means in practice. **loc_com u26** reached 3/3: the transcription had rendered a `へ` as a `人`, turning a phrase about a person into an abstract preposition, and three reviewers independently caught it ("About Person" from 人について, not bare "About"). **map u31** reached 3/3 plus a glyph render of the metal radical that distinguishes 銀 from 鯛, the restaurant name was "Gatten Ginpei", not "Gatten Taihei", and the 金 radical in 銀 is unmistakable at 10× zoom. **scenario_chr u76** was confirmed by 1/3 reviewers but adjudicated by a 10× glyph render showing 親 (立+木+見) rather than 個 (亻 radical), the word was 親展, "confidential", not 個展, "solo show", and individual radical anatomy was the deciding evidence, not vote count. **scenario_chr u478** was 3/3: the transcription had read ン as ネ, turning the band name TRAPNEST into the genre word "Trance" (トランス vs トラネス), a particularly clean misread given how similar ン and ネ look at small tile sizes. **scenario_chr u545** was 3/3: 飢 had been read as 凱, changing "craving conversation" (会話に飢えること) to "talking back" (会話に凱える). **mg1 u231** was 1/3 plus a grammar adjudication: 眠しそう is simply ungrammatical in Japanese, since 眠 does not take the -shii adjective ending; 眩しい (mabushii, "dazzled by light") is grammatically correct and produces the same ending. Headcount alone was not convincing; the grammar argument was dispositive. **mg1 u439** was 2/3 plus a glyph render: the distractor label for Sevens had both kanji as 閉 (閉店から閉店まで, "Close to Close", a deliberate nonsense card), but the first kanji had been read as 開 (open), producing "Open to Close" and a duplicate of the legitimate u437 label. **mg1 u450** was 3/3: オアシス (Oasis) had been rendered as カアシア (Kaashia), with オ misread as カ and ス misread as ア. **mg1 u453** was 1/3 plus a crop-zoom: フラッシャー (Flasher) had been rendered as プラッシャー (Plusher), the フ misread as プ; the crop-zoom confirms no handakuten on the first glyph.

One item from the misread audit stands apart: the mg1 u43 case where アオサイ was correctly transcribed as "Ao Dai", a real Vietnamese garment, but the joke set (クロサイ→"Black Sai", アカサイ→"Red Sai") implies all three are rhino-pun readings of 犀. This was not a misread but a localization call, and the user resolved it toward "Blue Sai" to preserve the trio.


### The map u10 false positive

The map u10 episode is the most instructive quality story in the whole campaign, not because it found an error but because it found a *non-error* by the same method that found nine real ones, and the mechanism of failure is specific enough to be useful.

All three reviewers independently agreed that the location name at u10, "Right-On Unique", should be "Right-On Comic", reading ユニーク as コミック, inverting ユニ to コミ. The consensus was 3/3, the same threshold that had confirmed misreads in every other group. It was wrong. The user caught it by rendering the glyph at 10×: ニ has two strokes; ミ has three. The second stroke in ニ is shorter and sits below the first, while ミ has a third stroke angling outward at the bottom. At small tile sizes the two-stroke glyph is plausibly misread as the three-stroke glyph and back, all three reviewers made the same inversion. Real-world context confirms the reading: "Right-On" is a real Japanese apparel chain (ライトオン), and "Unique" is consistent with a fashion brand identity. "Right-On Comic" would be an odd name for a clothing store.

The rule written from this episode was precise: glyph-render every katakana fix before shipping, not just the ones with split votes. A 3/3 unanimous vote on a katakana pair can still be wrong if the shapes share enough visual structure, and only the actual glyph at scale resolves it. The map u10 false positive was reverted in Phase 4 after the user confirmed it, and the "Right-On Unique" label was restored.


### The TRAPNEST standardization

The misread audit at scenario_chr u478 surfaced a related inconsistency that was technically not a misread but a romanization convention failure: the band name had been rendered as "TRAPNESS" (with an S) in five places, scenario_chr indices 13, 66, 69, and 478, plus shop index 136. The endsel file had used "Trapnest" correctly all along, which meant the project was shipping the band name two different ways simultaneously, one of them wrong. The fix was a pure TSV correction across both files, unifying every occurrence to "TRAPNEST" (all-caps, matching the sibling band BLAST's treatment). The memory rule written is blunt: always "Trapnest" in mixed case, always "TRAPNEST" in all-caps context, never "Trapness" in any context.


### The palette audit and the first_ancl_pal problem

On June 10, two days after the BAD-list offline work was complete and the Phase 3 misread fixes were applied, the user questioned why the mg_rslt_96 original renders looked odd. The answer unraveled an assumption that had been in place for the entire audit: every Phase 4B preview and bake had been rendered under `first_ancl_pal`, the file's first ANCL palette entry. For most R00 groups, that palette belongs to a completely different chunk. In mg_rslt's case, ch1's palette pairs with ch0, not the arrival-banner chunks. The tool had been picking the wrong colors for every preview image the campaign had been using to judge its own work.

The palette audit (`tools/_pal_audit.py`, `_pal_audit_render.py`, `_pal_audit_v4.py`) established the full scope. Most R00 button and banner groups are palette-swapped art, one ANCG tile set displayed under several ANCL palettes. The mg_rslt arrival banners (ch7) have six arrival themes; mg_rslt effect banners (ch19) have a gold palette plus fourteen fade ramps; mg4 banners have approximately thirteen banner themes; endsel has per-group card themes under ch36 and ch44. A preview rendered under the wrong palette can pass visual inspection while hiding index scrambling that the correct palette would expose immediately.

Three concrete failures came out of the audit, each requiring a same-day rework. The endsel_128 wipe had used a hardcoded idx1 fill, which happened to look like the card body under the wrong preview palette (a maroon brown) but is a fixed brown under every live theme; the fix changed the wipe to the card's dominant interior index, excluding indices that live only inside the text mask. The mg_rslt_128 arrival banners had been baked by RGB-quantizing an edited image under the wrong palette (ch1p0); the resulting bake included an idx0 "black" outer outline that is, in NDS OBJ rendering, the transparency key, a see-through halo in-game, invisible in any preview that does not use the correct palette. That bake was scrapped entirely and replaced with an index-faithful rework: glyph-index wipe of the original tiles using indices {1, 3, 5, 7, 9, 15} identified by probe, a 2px dilation to catch anti-aliasing confetti, BFS inpainting, and English drawn with fill 15 and outlines at indices 5 and 3 that match the theme colors exactly as the original JP did. The mg_rslt_96 effect banners (chunks 20–27) had been passed by the earlier Old-template path, but that pass was judged under the wrong palette; the correct gold palette exposed template junk the wrong palette had hidden. A new renderer using row-wise ramp-interpolated dithered inpaint, isotropic BFS produced over-flat bands, nearest-copy produced flat lines, so ordered dither along the 7/9/8/10/11/12/13/14/15 luminance ramp was the working path, replaced the template output.

The standing rules written into memory were specific: never `first_ancl_pal`; probe a group's own ANCL using adjacency or the audit tool; all tile edits must write only palette indices sampled from the original tiles; idx0 is the OBJ transparency key; every QA sweep must render under all candidate palettes of the group.


### The eight findings and how they were reached

The full-audit campaign running concurrently with Phase 4B had a different objective: not render quality but coverage completeness. Sessions S1 through S5 ran on June 10, sweeping all thirty-two R00 files for anything never translated. Session S6, the fix wave, ran on June 11–12. The quality half of the campaign produced its defining result at the end of S5: "Quality half of the campaign is CLOSED: zero bad EN renders found anywhere." Every row in the ledger was sweep-clean; the three reverts were byte-identical; no EN render in any file was bad. Everything remaining was a coverage finding, untranslated Japanese, which is a scope decision, not a quality failure.

The eight findings from the sweep are worth accounting in detail because the campaign was explicitly designed to find exactly the class of thing that live-dump surveys miss.

**FIND-001** was registered during S2 triage of `sn_bg.R00`, the scenario backgrounds file, one of seven never-touched R00 files. The initial triage classified ch66 alongside ch12 and ch102 as in-world JP signage baked into flavor art, recommending leave-as-is. That classification turned out to be wrong. When the section-blob decoder became available on June 11, ch66 was re-examined at proper resolution and turned out to be the PHOTO SHOOT minigame's actual UI backdrop, 写真撮影 and モデル at UI scale, not embedded flavor text in a background painting. The old read was understandable: the file is named "scenario backgrounds" and contains stage and room art; ch66 *looks* like a backdrop. Only rendering it at the right scale with the right decoder exposed that it was a button-class label. On June 12 it was translated: 写真撮影 became "PHOTO SHOOT" in the orange-gradient outline style sampled from the original JP letters, with row-wise inpainting of the blue panel; モデル became a white/red callout tag with the original red pointer line now meeting the tag rather than bare text over three disparate structures. Ch12 (magazine spread) and ch102 (cinema lobby) were confirmed at 4× to be greeked sub-glyph texture, 3–5px squiggles, not language, and ch12's headline was already English "BLACK STONES", left untouched.

**FIND-002** was registered during S2 for `mg3.R00` ch3, a 966-tile big UI sheet for the music-game minigame. The initial triage estimate was that a large proportion of the sheet was JP text. The ARM9 spec list found at `0x020EA02A` (20 specs) carved the 966 tiles exactly and revised the scope considerably downward: the only JP on the sheet is the スタート! banner (spec 5, 160×64) and one instruction banner 上の通りに置いているかチェック！(spec 17, 256×32). Everything else (the "miss!" bar, the "Hit?" gauge, the 0–9 digit set, the ①②③ medallions, the dizzy face, the furniture) is already English or neutral. The translatable scope was much smaller than the triage feared.

**FIND-003** was nine full-screen bio pages in `note_chr.R00` chunks 3–11: the Character-Info pages for ナナ (大崎ナナ), ノブ (寺島伸夫), ヤス (高木泰士), シン (岡崎真一), タクミ (一ノ瀬巧), レン (本城蓮), レイラ (芹澤レイラ), ナオキ (藤枝直樹), and ハチ (小松奈々). Each chunk is a single full-screen cell (256×192 at 8bpp, 554–661 tiles) with the katakana name header, kanji full name, and a 6–8 line JP bio paragraph baked into the page art. The section-blob decoder unlocked these on June 11; the format was cracked, the repack supported growth, and the ten-bit tile ceiling (1024 tiles per page, vs 554–661 occupied) left room for the English translation.

**FIND-004** was `st2.R00` ch0 and ch3, the name-entry mode tabs and the three prompt strips. The ch0 section-blob contained 17 cells: the four keyboard-mode tabs (かな/カナ/英数/漢字) in three states each (bright, dim, pressed), plus panel furniture. Ch3's 540-tile OBJ sheet, carved 100% by the spec list at `0x020E907E` (specs 51–57), contained three 192×32 prompt strips: 苗字を入力してください / 名前を入力してください / あだなを入力してください, plus bubble, field, and flower furniture. Both were byte-identical in v4, confirming nothing had been done to them.

**FIND-005** was the largest single find of the sweep sessions: the three result-screen title cards in `mg_rslt.R00`, ch0 (成功, Success), ch2 (失敗, Failure/Game Over), and ch4 (時間切れ, Time's Up). Ch2 had been reverted to JP months earlier because its layout was unconfirmed; S6-prep solved the layout statically using render coherence (`tools/_mgrslt_titlecard_probe.py` confirmed ch2 as a standard 2×(8×8) 128×64, ch4 as a standard 4×(8×8) 256×64, and ch0 as two 8×8 kanji sprites plus a 80-tile gold bonus strip). All three were translated on June 10 via index-faithful style transfer using per-row gradient profile and the original outline index: 成功 became SUCCESS, 失敗 became GAME OVER, and 時間切れ became TIME'S UP. The button-critic passed all three offline.

**FIND-006** was `mg1.R00` ch1 and ch3, the interview/promo minigame's OBJ sheets. The ARM9 spec lists at `0x020DF548` (ch1, 23 specs, 846 tiles) and `0x020DF920` (ch3, 36 specs, 1554 tiles) carved both sheets exactly. Ch1 carried three scene-announcement banners (間もなくインタビュー開始 / 間もなく◯◯の暗記開始 / 間もなく呼び込み開始), three status plates (インタビュー中 / レビュー暗記中 / 宣伝文句講義中), and timing/neutral furniture. Ch3 carried four instruction sentences, a residual "time remaining" frame with a live counter slot, and a START! banner. The content had been mis-attributed to the Sevens card game (mg1 in the file system); the correction arrived June 11 when the actual Sevens UI sheet was identified as mg0 ch3, which became FIND-008.

**FIND-007** is the campaign's sharpest demonstration of why the static-analysis sweep was designed the way it was. The Sevens minigame Pass and OK pills in `mg0.R00` ch3 had been translated months before the campaign. Sitting on the same 540-tile OBJ sheet, at tile positions 456+488 and 520+552, were the two-sprite 128×32 clusters for the post-game 続ける/終了 buttons, Continue and Quit. Never translated. They are not visible during the playing state. The original live VRAM dump was captured while the game was playing, and the post-game UI state was simply not reached, so those sprites never appeared in the dump. The static ARM9 OBJ-spec carve found them: specs 38 and 39 at address `0x02064E36`. Once found, the method was the same as for Pass and OK, a multi-sprite canvas added to `patch_mg0_sevens_buttons`, and the full restyle brought all four pills to the same centering standard (text centered between each pill's two idx-4 red vertical lines, measured by `tools/_mg0_lines_probe.py`: [B]-pill center at cx74, [A]-pill center at cx54; prior to the restyle, Pass had sat at cx49, Continue at cx78, and Quit at cx50, with only OK correctly placed). Gate result: ink centers landing at 0.0 / 0.0 / +0.5 / 0.0 pixels from the field centers, confirmed by `_mg0_center_proof.py`; gate 4/4 PASS; critic 4/4.

**FIND-008** was registered alongside FIND-007 as a scope call rather than a translate action: the Sevens opponent plate furniture on the same mg0 ch3 sheet, the のこり/パス counter plate at specs 1–0 (tiles 0–31) and twelve romanized name plates for ナナ/ハチ/ヤス/ノブ/シン/レン/タクミ/レイラ/ナオキ/美里/淳子/京介 (specs 2–13, 64×16 each). These were byte-identical between the original and v4. Names could stay Japanese stylistically, or be romanized; のこり/パス are plain labels (Left/Pass) that have a translation argument. The user's call.


### The two format cracks that unlocked the findings

Four of the eight findings (FIND-003, FIND-004, FIND-006, and FIND-007) could not be read from the outside without cracking two previously opaque ARM9 data formats. Both were solved on June 11, both via Ghidra.

The first crack was the "type-3" section-blob format, via `FUN_0201d3ec`. The format had been roughly approximated in S2 as "tiled 8bpp, pal@20, start auto-picked by smoothness", usable for glyph-spotting but not for exact cell extraction. The real structure is three self-contained sections: the header carries three word-offsets pointing to a palette section, a tiles section, and a cell-directory section. Each section opens with a pair of u32s (a header-relative offset `a` and a size in words `size_words`), with data at `section + (a+1)*4` and length `(size_words-a-1)*4`. The cell directory function (`FUN_0201d88c`) reads `dir.u32[i]*4` relative offsets, with each cell entry as {u16 width, u16 height, then w×h NDS BG u16 entries}. The palette bits in the cell entries select from the blob's own 16-color palettes; the blitter is `FUN_0201daa4`. Once decoded, st2 ch0 (mode tabs in three states), all nine note_chr bio pages, and the mg1 ch0 plaid swatch (no JP, confirmed clean) fell out immediately.

The second crack was the ARM9 OBJ sprite-spec format, via `FUN_020192ac` (supplemented by `FUN_02019234` and the placement bytecode at `FUN_02018a48`). The format lists sprite specifications in two kinds: kind 0 is a single sprite record {0, tile, packed}; kind 1 is a cluster pointer to sub-records {tile, packed, dx, dy} terminated by -1. The packed field encodes shape in bits 4–5 and size in bits 0–1 (0x13 = 64×32, 0x03 = 64×64, 0x23 = 32×64, and so on). The placement bytecode opcode 4 places spec N at coordinates (x, y); opcode -1 terminates. An ARM9-wide scanner (`_mg1_speclist_scan.py`) found 39 spec lists in the binary, self-validating against the known st2 and note_chr lists. The key hits: mg1 ch1 at `0x020DF548` and ch3 at `0x020DF920`; mg0 ch3 at `0x02064E36` and ch1 at `0x02065470`; mg3 ch3 at `0x020EA02A`; note_chr ch1 at `0x0207EB28`. Together the two cracks meant that every remaining finding was fully characterized without any emulator, the "no BG dumps needed" note in the campaign log was not optimism but a conclusion from the decode tools.


### The orphan-TSV audit and the market/schedule misses

The campaign included one bookkeeping check that had nothing to do with render quality or glyph reading: a cross-check of every `translation_data/*_labels.tsv` against the names the patcher actually references. Seven TSV files on disk had no wired-up patch pass. Five were benign: `mg4_64_labels.tsv` covered icon-only chunks with no text; `mg3_labels.tsv` was a reference file for an intentionally untranslated file; `endsel_labels.tsv` was a superset reference for endsel_128 and endsel_256, both of which were patched; `item_list_embedded_labels.tsv`'s one entry was handled by the shared Back pass; `st2_labels.tsv` was a reference for labels handled inline by `ST2_LABELS`.

Two were genuine misses. `market_embedded_labels.tsv` had an entry for ch2 `所持金`→Money and `ヶ月目`→Month, the flea-market money counter and month counter, whose patch pass covered only ch4 (Back/Open Shop). `schedule_embedded_labels.tsv` had entries for ch4 mood stamps (ハッピー/ノーマル/ワルイ) and a date label (日()), whose `SCHEDULE_BUTTONS` covered only Back/OK. Both are reachable screens. The user deferred the market `所持金`→Money translation to an in-game save-state verification (the coin and text share a block in a way that needs OAM layout to resolve safely), deferred `ヶ月目`→Month as likely too hard, and deferred the schedule moods for later verification. The orphan audit also confirmed that shop ch1 carries the same untranslated money/month furniture class as market ch2, a pattern that spans at least three files.


### Three user-ratified tradeoffs

Three Phase 4B outputs required the user to ratify a deliberate loss rather than just a quality gate. The mg_rslt arrival banners shortened "Xが来た!" to name+"!" (NANA!, NOBU!, through HACHI! and HELP'S OVER! for the final one) because the full phrase won't render legibly at the banner's fixed size with any readable font. The cheerful arrival exclamation is truncated to a name-and-punctuation, which is less expressive but fits. The user approved it. The endsel_128 cards flattened the diamond-texture interior in the text zone; the wipe erases the texture to achieve readable text, and there is no way to reconstruct the texture behind English glyphs without storing a second bake for every card. That flattening was also accepted. And the endsel_256 narration banners had the unusual history noted above: reverted on June 8 (iter 8), un-reverted and translated the same day (iter 9) when the full-text-region maroon fill POC proved the index-sharing text wipes cleanly. The ping-pong decision was completed within a single Ralph loop iteration.


### Zero bad EN renders and the version-suffix retirement

The quality half of the campaign closed with a result the history of the project probably does not make obvious enough: sweeping every translated EN render in all thirty-two R00 files under correct palettes found zero bad English renders anywhere. Not one garbled label, not one residual kanji ghost, not one overflowed text zone in any of the groups that had been confirmed good. Every remaining finding was a coverage gap, untranslated Japanese, which is a different kind of problem, and a solvable one rather than a sign that the prior translation pipeline was unsound. The translation pipeline, for what it had been pointed at, had worked.

On June 13 the version-suffix build scheme was retired. The patcher had been writing to `YNAJA4_00_patched_v4.nds` since the beginning of Phase 4B; the suffix was a safety rail from an earlier era when multiple numbered versions coexisted and it was important not to overwrite a known-good ROM. With all Phase 4B work offline-complete, a single verified output made the suffix redundant and the `_v4` designation a maintenance liability. The output became `YNAJA4_00_patched.nds`, unversioned, written in place. The BizHawk file-lock caveat still applies on every rebuild; the stale-save-state caveat still applies whenever VRAM content changes; but neither of those is a versioning problem. They are operational habits.


---


## Coda: where it ended up, and what it taught me

As I write this, the patch is merge-ready. The text engine passes its 22 static checks, the R00
graphics are translated and audited, and the one honest thing still open is a single boot pass
through the hard-to-reach minigame and ending screens, the kind of check only I can do, sitting in
front of the emulator. The last two bugs I fixed were the same shape as all the ones before. A
makeup-screen cursor smeared because a button pass wrote into tiles the button never shows but a
shared sprite does. A name-entry keyboard speckled with black because a tile-recycler reclaimed
slots the background still needed. Both were "the code touched something it shouldn't have," and
both turned up the only way anything turned up on this project: by looking at the screen, not the
source.

Three things stay with me.

First, this was really two reverse-engineering projects wearing one trench coat, a custom text
encoding and a pre-rendered graphics pipeline, held together by a toolchain we built as we went:
ndspy, Ghidra through an MCP, a BizHawk Lua bridge I forked from an NES tool and bent into a DS
one, a small HTML glyph-picker, and a per-button QA gate with an adversarial critic.

Second, it was LLM-assisted but test-gated, and I'll say the awkward part plainly because it's the
most honest thing in here: I never read the code. The models did the engineering. I did the part
I've done for years, refused to believe any of it until I watched the output prove itself, offline
at 4× and in-game on a real New 3DS LL. If there's a transferable lesson for anyone doing this kind
of work, it's that a tester's reflexes, gate everything, trust nothing you haven't seen run, write
the dead ends down, matter more than knowing the platform. I started knowing nothing about the DS.
That was fine. I knew how to not get fooled.

Third, almost every good thing here started as a wrong thing. Shift-JIS. The XOR cipher. The
write-breakpoint. The 0x218 offset. The one-candidate matcher. Opcode 0x15. The wrong engine, the
wrong palette, the three reviewers who were confidently, unanimously wrong. Each mistake, taken
seriously and checked against the actual game, is what pointed at the next true thing. That is the
whole method, really. Be wrong faster, and never let the wrongness stand.

---

*This is a logbook of one person's LLM-assisted project, reconstructed June 2026 from the full
source archive in this folder: two Grok chats (Mar 22, Apr 25), the Antigravity text-rendering RE
log, two Gemini threads (Apr 28 kanji matching, May 23 tooling research), 23 Cursor conversations
(Mar 22–Apr 26), 240 Claude Code transcripts (Apr 25 onward), and the repo's git history, docs, and
memory files. The dated event ledger is `TIMELINE.md`. Earlier drafts are kept as
`NANA_DS_TRANSLATION_HISTORY_v1_concise.md` (one page) and `NANA_DS_TRANSLATION_HISTORY_v2_unedited.md`
(pre-editorial long-form).*
