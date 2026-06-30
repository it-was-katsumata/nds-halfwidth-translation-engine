# Reverse-Engineering NANA: A Solo Fan-Translation (Short Version)

*March–June 2026*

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
> and memory files. This is the short version. The full logbook, which names the specific tools and
> models used at each step, with every dead end, RAM address, and opcode, is the companion file
> `NANA_DS_TRANSLATION_HISTORY.md`.*

---

## The wall: a game with no readable text

The plan was the obvious one, and it was wrong within a day. Dump the ROM, find the Japanese strings,
swap in English. The first research session, on March 22, set up `ndspy`, pulled the ROM apart, and
went looking for Shift-JIS, the standard Japanese text encoding. There was none. Not in the ROM, not
in any decompressed archive, not anywhere a text search could reach. A naive byte scan for plausible
Shift-JIS sequences returned 168,534 candidate strings, and essentially every one of them was noise.

The wall went up properly on March 30, with a search for the words that simply had to be in the game
somewhere: ナナ (the heroine's name), セーブ and ロード (save and load), はい and いいえ (yes and no), run
across every data file and the main ARM9 binary, in both Shift-JIS and UTF-16. Zero hits. Not a few
near-misses, zero. That result is the keystone the rest of the project rests on, so it is worth
stating plainly: NANA does not store its dialogue as characters in any standard encoding at all. It
uses a custom, game-specific scheme, short single-byte codes for kana and control, and two-byte
`(page, index)` pairs for kanji, fed through a runtime lookup table into a bitmap font.

There was a nastier twist underneath. A 30 KB 1BPP font sheet sits in the middle of the ARM9 script
region, and its raw pixel bytes happen to form valid Shift-JIS at nearly every offset. The naive scan
had spent most of its 168,534 hits reading a picture of a font as if it were text. The tools weren't
broken. They were answering the wrong question. And that reframed the whole effort: this was never
going to be a translation project that happened to need some tooling, it was a reverse-engineering
project that happened to end in a translation.

## Cracking the encoding, live

If you can't read the text statically, you watch the game decode it as it runs. The whole second
phase, roughly late March through April, ran on emulators and debuggers, each one picked up when the
last hit a wall and set down the moment it hit its own. It began in **DeSmuME**, simply because it
ran the game and had a scripting console. The basic move was crude and effective: play up to a line
of dialog, save a state, dump the full 4 MB of main RAM to a file, and go looking for structure in
the bytes.

The first real progress needed no encoding knowledge at all, which was the only way to break a
chicken-and-egg problem: you can't search for a Japanese string without knowing the encoding, and you
can't work out the encoding without first finding a string. The way around it was to search the RAM
dumps for *repetition* instead of for values. A two-character name like ナナ, where the same character
appears twice, leaves the same byte value repeated at a fixed stride no matter how the game encodes
it. Finding that pattern located custom-encoded text in memory before a single character had been
identified.

DeSmuME got the project that far and then ran out of road. Catching the actual text renderer meant
setting a write-breakpoint on the dialog tilemap, and DeSmuME's breakpoints were too blunt for it: no
address ranges, no conditions, no filtering by value. The work moved to **no$gba**, chosen for
exactly the breakpoint features DeSmuME lacked. The first thing it caught wasn't the renderer at all,
it was a memory-fill loop clearing the previous dialog box, but a register saved in that call frame
pointed at a stretch of RAM nothing had touched before. That stretch was the live script buffer, and
opening it showed the encoding in the raw: dense two-byte `(page, index)` pairs interleaved with
command codes. They looked briefly like Shift-JIS and weren't, the page bytes only ever ran
`0x90`–`0x9F` and the command opcodes fit no standard encoding. A side-quest testing whether NANA
borrowed the XOR cipher from another Konami DS game went nowhere, for the structural reason that a
two-byte page scheme cannot be undone by a single-byte XOR. This was NANA's own encoding, and now it
was on screen.

From there the table was built by hand from **paired dumps**: five 64 KB captures pulled from no$gba
at the script-buffer address, each one taken alongside a screenshot of the exact dialog on screen at
that instant. Read the Japanese character by character, find the matching byte pair in the hex, write
down the mapping. About forty solid entries came out of the first pass, and over a thousand within
the week. One more trick filled in a dimension the dumps couldn't show directly. An autocorrelation
over the 4 MB dumps, sliding a copy of memory against itself to look for periodicity, spiked at a lag
of 128 bytes, which matched the hardware exactly: a 4bpp 16×16 glyph is four 8×8 tiles at 32 bytes
each, 128 bytes per glyph. It had measured the size of a structure without knowing what the structure
was.

Live debugging had revealed the *shape* of the encoding, but rebuilding the entire decoder by poking
at running memory was slow and kept stalling. The decisive pivot, on April 25, was to stop chasing
the decoder at runtime and read it statically instead, disassembling the ARM9 binary in **Ghidra**,
driven by a language model through an MCP bridge. That single change, from narrating live memory to
reading the actual instructions, is what turned a stall into progress. It still took its share of
dead ends: a write-breakpoint that turned out to be catching a DMA copy into VRAM rather than the
decode, a false "two-stage pipeline" theory, a stubborn 0x218-byte ROM offset error that threw every
address off by a fixed amount. Then an **execute-breakpoint** on the right function finally cracked it
open in early May, and the payoff was a struct at a known address that turned out to be the file
table: 65 pairs of `(compressed_size, file_offset)`, one per chunk. That was the Rosetta Stone for the
container format, and once the decode was understood it was checked byte-for-byte against the game's
own output rather than eyeballed.

## Seven thousand glyphs, and the part a model couldn't do

Understanding the format was not the same as having a translation. The font held thousands of glyphs,
and 7,527 of them came out of the game as raw pixel images, roughly 12×12 each, with no labels
attached. Knowing a glyph existed told you nothing about *which* character it was, and mapping those
pixels back to Unicode, at a size where 糸 (thread) collapses to three stacked legs and a stone radical
differs from a person radical by a pixel or two, was the heart of the project and the place it stayed
most honest about its limits.

The thing that cracked it was a small local web page, not a model. Its first version threw every
possible character into one pool and showed a single best guess per glyph, which at 12×12 was wrong
often enough to be useless: the right answer might rank first or fifteenth, and you had to eyeball them
all to find out. The unlock was a structural observation. The font isn't a flat scramble of all of
Japanese; the two-byte encoding lays characters out in pages of 128 cells, in roughly JIS X 0208
order, so kanji that share a radical or a meaning sit near each other, the water-radical characters
together, the speech-radical characters together. Once an unknown glyph could be pinned to its page and
neighborhood, the tool could show it beside its five most likely neighbors and let a human pick. One
unverifiable guess became five candidates in the right family, and the human cost collapsed from
"identify from scratch" to "confirm or reject." That single change is what made the densest character
files, CHARA.R00 above all, tractable at all.

Behind the picker sat real machinery. A matcher rendered every Shift-JIS character through an ensemble
of three fonts at seven sub-pixel offsets and ranked candidates by Hamming distance against the game
glyph, gated by category so a kana cell never proposed a kanji, with a "sharp" flag when the top match
clearly beat the rest. One of the three fonts was picked specifically because it simplifies strokes at
small sizes the way a hand-tuned pixel font does. A companion tool came at the problem from context
instead of shape, listing each unknown cell between its already-confirmed neighbors so the JIS row
ordering itself narrowed the field. And for the blockiest hold-outs, the ones pixel-simplified into
near-twins of other characters, a separate line of work decomposed each glyph into named radical parts
and asked which character combines exactly those (the top of one component, the bottom of another, "立
plus 木 plus 見 is 親"). That played to the real division of labor: a model is good at reasoning from
named parts to a character and bad at seeing which parts are actually present in noisy pixels, so the
human supplied the ground truth at the pixel level.

And here is the honest part. The table was never fully automatic. For the ambiguous glyphs the final
call was always a person looking at a pixel image and choosing. Closing that last step, identifying
every dense kanji at 12×12 to the standard the patch needed, was something no model in the chain could
do reliably, and the project said so plainly rather than pretending otherwise. That gap is not a
failure. It is a precise description of where a translation at this resolution, in 2026, still needs a
human eye.

## The engine nobody had to build

With the encoding understood, the text patch could have been a brute rewrite. It wasn't. The
architecture, captured in the first git commit on May 12, fit in one phrase: **"JP control flow, EN
text bank."** Let the game keep walking its original Japanese bytecode for every scene, branch, and
state transition. Intercept only the instant of text rendering and redirect it to English. The
game's logic never had to be understood, just its text boundaries.

What made that clean was a property of NANA that had looked irrelevant when first noticed: the game
has **zero ARM9 overlays.** Most commercial DS games page code in and out with overlays, and the
usual patch sites assume them. With no overlays, the memory above the heap was stable and safe to
occupy. By appending an entry to the boot autoload table and expanding the ARM9 image, the patch
could have its hook stubs copied into RAM before the game even cleared BSS, with nothing to overwrite
them mid-session. The zero-overlay "problem" was the zero-overlay gift.

The English lives in a bank loaded lazily from a NitroFS file (`/sou/script_en.bin`, around 312 KB),
in exactly the CMD-prefixed format the game's own renderer already expected, minus the Japanese. A
sorted remap table of 8,326 `(jp_address, en_address)` pairs redirects each original message to its
translation, covering not just message starts but mid-CMD entries, narration preambles, and dynamic
job names. Four separate hooks were needed because the game reached its text through four different
call paths, and missing any one meant either Japanese leaking through or control flow being mistaken
for text. The whole thing builds through a seven-step pipeline from extraction to a patched ROM,
with a diagnostic trace ring buffer (never shipped) to confirm the hooks fired on the right entries.

Getting English in was only half the engine; getting the Japanese out cleanly was the other half, and
harder than it sounds. The extractor had to walk the original script and decide, entry by entry, what
was displayable text as opposed to control flow, table data, or padding that merely looked like text.
Early passes either conjured a thousand phantom entries out of a single misread opcode or dropped real
ones; the version that held scored each candidate on several independent signals at once and kept only
what cleared a confidence bar. Then the accepted English had to be re-wrapped per screen, because the
game has on the order of ten different text-box widths, from a 15-character location bubble to a
34-character narration line, and a sentence that fits one box overflows another.

The numbers it landed on: an encoding table of 4,352 rows with 3,978 resolved, a shipping decoder of
1,696 confirmed entries, and 98.1% coverage against the 5,704 entries confirmed through actual
gameplay. The 110 entries it provably could not reach by static analysis all computed their
addresses from live runtime state, scene IDs, calendar, relationship flags, and Ghidra's own
backward slicing confirmed they were unreachable by any static method. Knowing exactly why the last
1.9% was out of reach was itself a result.

## The graphics: repainting pixels that were never text

A second, separate reverse-engineering project hid inside the first. A lot of what the player sees
first, the menu buttons, the HUD pill labels, the confirmation dialogs, the schedule calendar, the
fashion-screen tiles, is not text at all. It is pre-rendered Japanese artwork: 4bpp tiles,
LZSS-compressed, loaded straight into sprite memory and drawn exactly as stored. There is no string to
swap and no pointer to redirect. Translating one means decompressing a chunk, repainting the Japanese
pixels in palette-index space, recompressing to the same size or smaller, and stitching the result
back into the ARM9 image with its offset table fixed up, all without wrecking the gradients and icons
that give each button its identity.

The method that finally worked is best called decoration-preserving. The early attempts erased a
rectangle, filled it flat, and stamped English on top, which left a dead patch where the original had
a smooth gradient: legible, and obviously the work of an amateur. The realization was that the
gradient isn't painted on, it is encoded into the palette indices row by row, and it survives any
redraw that doesn't overwrite it. So rather than erase, the renderer samples a few clean columns at
each row's edges, outside the old kanji, to learn what the pill body should be there, and uses that to
restore the background before drawing centered English over it. Pill bodies, gradients, decorative
caps, and dashed accent lines come through untouched.

Two traps recurred often enough to harden into rules. The first was a tile-address formula, the real
tile is the sprite's tile index doubled on this game's display engine, which has to be applied or the
patch writes to the wrong tiles and the buttons render crammed into half their width, overlapping and
garbled. The second was colour: a render that looks perfect offline means nothing if it was judged
under the wrong palette. One whole pass came out green where the live game showed blue, because the
preview had borrowed a palette belonging to a different chunk, and that became a standing rule of its
own, validate the palette against a real screenshot before trusting anything. Index 0 was a trap by
itself: it is the hardware transparency key, so English accidentally drawn in index 0 comes out
invisible, perfectly centered and completely gone.

The single hardest button taught the deepest lesson. The four fashion-screen buttons store their
tiles in an 8×12 block that the hardware retiles into a 192×32 pill, and getting that right meant
working out the exact storage-to-display mapping by hand, after an early tool "helpfully" detected
duplicate tiles that were really just a smooth gradient's near-identical neighbors and built its map
out of that noise. The offline render passed anyway, because it read back through the very same wrong
map it had written through, a clean, self-deceiving result that only the in-game screenshot exposed.
That is where the rule that governs the whole phase comes from: a clean offline render does not prove
a clean in-game render, and the in-game image is the authority, every time.

There was restraint in it too. Where a label was already English, or where the original art carried
too much identity to overwrite legibly, the right move was to leave it alone, and a few stylized
emblems were consciously reverted to the Japanese and verified byte-for-byte identical rather than
shipped as a worse English version. By the time the phase wound down in early June it had run across
the whole corpus, hundreds of buttons and labels, on one unchanging loop: repaint offline, gate it,
reach the screen, look.

## The way of working: gates, critics, and a model that played the game

Holding to "the in-game image is the authority" had a practical cost: the project constantly needed
to reach specific screens, on demand, and photograph them, and meeting that need is most of what the
toolchain became. It was built on the way up, each tool the answer to the previous one's failure. The
debugging emulators that had cracked the text, DeSmuME and no$gba, could read memory but could not
drive the game to a chosen screen and capture it, which is exactly what verifying graphics required.
Two headless options were tried for that and each broke in its own way: **PyNDS** silently clamped
every memory read to the first 4 MB, leaving sprite VRAM, OAM, and palettes simply invisible, and
**py-desmume** could reach them but misdetected NANA's save type and greyed out the Continue button,
so scripted navigation could not even start. What finally worked was **BizHawk**, its MelonDS core
wrapped in a Lua bridge forked from an open-source NES "debug API for AI" and bent into a Nintendo DS
tool. That bridge is what let the model stop describing screenshots and start actually playing the
game: navigating menus, dumping VRAM and OAM and palettes, taking its own screenshots to check its
own work. It came with its own hard-won gotchas (the right display engine is the "sub" engine, not
what the emulator labels; a touch-input XOR quirk that demanded the mouse be parked at 0,0), all
written down so they wouldn't be rediscovered.

The quality machinery was the part that most resembled my day job. Each translated button went
through a two-stage gate: a deterministic checker doing palette-index math (is the text actually in a
visible ink index, is it centered, did the body survive, does it overflow), and then an **adversarial
"button-critic": a separate model instance, clean context, told to default to FAIL and hunt for
reasons to reject**, judging residue and wrong glyphs the math can't see. Crucially the critic is a
different process that cannot know what the generating step "wanted" to be true. Nothing was
committed until both gates passed and I had looked at the in-game screenshot myself. The whole loop
exists because an earlier, single, lenient check had quietly accepted broken buttons.

Underneath it ran an infrastructure most solo projects don't have: a dozen parallel git worktrees for
subagents working in isolation, and a three-tier memory of notes documents that grew with every
button and every mistake, so the loop stopped relearning the same lessons. Different models played
different roles: one as the workhorse, another as a research bridge, and, late, a newer one taking
the glyph-automation further than the others had managed, though never all the way to the fully
hands-off glyph identification I kept chasing.

## The audit

By June the work turned from building to proving, because nobody had yet answered honestly whether any
of it was *right*. The campaign was deliberately staged: an offline visual sweep of every translated
render under its correct palette, then a misread pass in which several independent reviewers judged
each glyph without seeing one another's verdicts, then fixes, then one in-game confirmation at the end.
The independence was the point, the goal was judgments that weren't quietly anchored to each other.

It caught real things, the kind of error that stays invisible unless you go looking. Nine character
misreads survived to confirmation across the files: ン misread as ネ had turned the band name TRAPNEST
into the genre word "Trance"; オアシス (Oasis) had come out as the nonsense "Kaashia"; a restaurant's
name turned on a single radical that only a 10× render could settle. The most instructive case was one
the audit got *wrong*. All three reviewers unanimously read a clothing-store name as "Right-On Comic"
rather than "Right-On Unique," taking ニ for ミ, and they were wrong in the same way, because at tile
size a two-stroke kana plausibly passes for the three-stroke one. Rendering the glyph at 10× settled
it, ニ has two strokes, and the original label was restored. The rule written from that is the whole
project in miniature: glyph-render every katakana fix, even the unanimous ones, because a confident
consensus can still be a shared illusion.

The sweep had a second target, coverage: somewhere across the thirty-two graphics files there could be
whole screens of Japanese the first survey never reached. Cracking two more of the file formats late
in the campaign surfaced eight such findings, among them a minigame's photo-shoot backdrop that had
been filed as background scenery until it was decoded at the right scale and turned out to be UI-class
labels. A few stylized emblems were left in Japanese on purpose, a localizer's call that some art reads
better untranslated, and every such revert was checked byte-for-byte against the original so that a
"revert" never quietly meant one changed byte.

The headline result is the boring kind, which is the kind I trust. Swept under their correct palettes,
the translated renders showed **zero bad English** anywhere: no garbled labels, no leftover kanji
ghosts, no overflowed text. Everything still open was a coverage gap, untranslated Japanese, which is a
scope decision rather than a defect. For what the pipeline had been pointed at, it had worked. On June
13 the last of the versioning scaffolding came down and the patcher began writing a single, unversioned
output in place.

## What it taught me

Three things stay with me.

It was really two reverse-engineering projects wearing one trench coat, a custom text encoding and a
pre-rendered graphics pipeline, held together by a toolchain we built as we went.

It was LLM-assisted but test-gated, and I'll say the awkward part plainly: I never read the code. The
models did the engineering. I did the part I've done for years, refused to believe any of it until I
watched the output prove itself, offline at 4× and in-game on a real New 3DS LL. If there's a
transferable lesson, it's that a tester's reflexes, gate everything, trust nothing you haven't seen
run, write the dead ends down, matter more than knowing the platform. I started knowing nothing about
the DS. That was fine. I knew how to not get fooled.

And almost every good thing here started as a wrong thing. Shift-JIS. The XOR cipher. The
write-breakpoint. The 0x218 offset. The one-candidate matcher. The wrong engine, the wrong palette,
the three reviewers who were confidently, unanimously wrong. Each mistake, taken seriously and checked
against the actual game, is what pointed at the next true thing. That's the whole method, really. Be
wrong faster, and never let the wrongness stand.

---

*This is the condensed version of a longer logbook. For the full account, with every dead end, RAM
address, opcode, and the dated event timeline, see `NANA_DS_TRANSLATION_HISTORY.md` in this repo.*
