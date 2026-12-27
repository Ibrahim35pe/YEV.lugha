# Closure batch 28 track A — stage 2 closed, stage 3 start

Base `6f6b6e2` (closure batch 27 merged), branch
`closure28-a`, worktree `~/workspace/yev-wt28a`.
Additions only, no new std units (118), no push.
Blocked tracks untouched (`yev.net` UTS #46/DNSSEC,
`yev.device`/`yev.media`, Stage 1 self-host content).
Phone/device proof last.

**Stage 2 closable-here remainders: 1 before, 0 after.**
**Stage 3 closable-here remainders: 1 before, 1 after**
(MP3/AAC PCM synthesis, narrowed below).
Counters otherwise unchanged: **118 std units, 5
libraries complete in full here, 30 complete except
deferred device proof, chapters 0/31 in the documents'
full sense, no stage 1–13 fully closed** (device,
hosted and declared items remain in every stage; a
stage's code closing here is not the stage fully
closing).

Evidence: `scripts/check_closure28_a.py` (count at the
end), outside trial `examples/closure28_a.yev`.

## 1. Official CommonMark suite — stage 2 closed

Source, honestly: no `spec.txt`/`spec.json` existed
anywhere in the repo or workspace. The official
CommonMark **0.31.2** `spec.json` (652 examples) was
obtained from `https://spec.commonmark.org/0.31.2/spec.json`
and is vendored unmodified in
`tests/commonmark-0.31.2/spec.json` with attribution
(CC-BY-SA 4.0, Copyright (C) 2014-16 John MacFarlane;
see `tests/commonmark-0.31.2/README.md`), so the proof
re-runs offline.

Baseline at base: **590/652**. After this batch:
**651/652 pass exactly** (YEV heading `id="..."`
attributes normalized away, as before). Every section
is at full marks except Autolinks 18/19. The sole
difference is example 611 (`https://example.com` alone
on a line): YEV's documented GFM bare-autolink
extension linkifies it; plain CommonMark leaves it as
text. That is an intentional extension difference, not
a failure — the same class the batch-27 document named
(tables, strikethrough, task lists, emoji, math,
footnotes, alerts, heading ids), none of which any
official example exercises. The check script asserts
the difference list is exactly `[611]` and that the
extensions still work.

The 61 genuine failures fixed, grouped:

- **Entities**: `&DifferentialD;` was U+2145, is
  U+2146; numeric references enforce the spec digit
  limits (1–7 decimal, 1–6 hex, hex digits only), so
  `&#87654321;` stays literal.
- **Code spans**: line endings become spaces and all
  other spaces are preserved (`code  \nspan` →
  `code   span`); paragraph assembly no longer eats
  trailing spaces before inline parsing (a single
  space before a newline is dropped inline, two or
  more still make a hard break).
- **Autolinks / raw HTML**: `<>` autolink hrefs are
  percent-encoded (`\`, backtick, brackets); email
  autolinks reject backslashes and other invalid
  characters; bare autolinks no longer fire after
  `< `; abrupt comments `<!-->` / `<!--->` are raw,
  `--` inside a comment is allowed; inline tag
  scanning is quote-aware (attributes may contain
  `<em>` and newlines); a closing `</pre>` does not
  interrupt a paragraph (type-1 tags interrupt only
  on opening); HTML blocks preserve their original
  indentation.
- **Blocks**: ATX headings accept a tab after the
  hashes; thematic breaks accept tabs; fenced-code
  info strings are backslash-unescaped and
  entity-decoded (`foo\+bar`, `f&ouml;&ouml;`); an
  unclosed fence at EOF gains no phantom blank line
  (the preprocess line model no longer invents a final
  empty line); a lazy setext underline in a blockquote
  stays paragraph text; fenced code inside a
  blockquote is not lazy-continued.
- **Lists**: a thematic break ends a list instead of
  becoming nested items (`* Foo / * * * / * Bar`);
  blank-separated content inside an item makes the
  list loose (including indented code after a blank),
  but blanks inside a fence or a nested list do not
  loosen the outer list; continuation after a blank
  must reach the item's content indent (`- one`,
  blank, ` two` leaves `two` outside); an empty item
  followed by a blank line ends the list; an empty
  item (ordered too) never interrupts a paragraph;
  `<li>` formatting for heading/hr first children.
- **Links / references**: the reference label must be
  adjacent (`[foo] [bar]` is not a full reference);
  labels may not contain unescaped `[`, in uses or
  definitions (`[ref[bar]]:` is not a definition);
  a failed inline target falls back to a shortcut
  reference (`[foo](not a link)`); brackets inside raw
  HTML tags/autolinks in link text do not close it;
  image alt text honours inner-link precedence
  (`![[[foo](uri1)](uri2)](uri3)` → alt
  `[foo](uri2)`); reference labels case-fold beyond
  ASCII (Greek, Cyrillic, Latin-1/Extended, `ẞ`/`SS`,
  final sigma); definitions cannot interrupt a
  paragraph (`Foo` then `[bar]: /baz` is paragraph
  text); labels and titles may span lines
  (`[Foo\n  bar]: /url`, multiline quoted titles).

Batch 27's embedded 347-example corpus had 17
expectations authored from memory that the official
suite shows were wrong; they are corrected to the
official outputs in `scripts/check_closure27_a.py`,
which now passes 347/347 plus the official run.
Stale limit statements in `docs/std/markdown.md` and
the `std/markdown.yev` header (tab expansion,
looseness, emoji subset) are updated to match.

## 2. Stage 3 start: MP4 gapless info; PCM still 1

MP3/AAC PCM synthesis (Layer III Huffman/IMDCT/
polyphase, AAC Huffman/IMDCT) is **not** implemented
and not claimed; `audio_codec_decide` still reports
`supported_decode=false` for both, and the check
script asserts that. The Huffman/codebook and
scalefactor-band tables those decoders need are not in
this repo, and transcribing them from an existing
codec was not done. This remains the one stage-3
closable-here remainder.

What is added, closing the iTunSMPB sub-tail named in
`docs/closure27-d.md`, in `std/audio.yev`:
`audio_mp4_gapless` walks the MP4 box tree and reports
encoder delay, end padding, trimmed total and raw
sample counts from either source — the iTunes
`iTunSMPB` metadata item (hex delay/padding/total) or
the edit list (`elst` media_time = priming,
segment_duration = trimmed length, the form ffmpeg
writes). Verified on synthetic fixtures for both
sources and on a real ffmpeg AAC/M4A encode (0.5 s at
44.1 kHz: delay 1024, padding 478, total 22050, raw
23552 = 23 frames). ADTS gapless delay is still not
carried in ADTS and remains reported unknown.

## Verification

Sequential, `TMPDIR` under `target/`:
`scripts/check_closure28_a.py` **7/7** (official suite
651/652 with the sole `[611]` extension difference,
extensions intact, gapless edit-list + iTunSMPB +
ffmpeg oracle, AAC decode not claimed);
`examples/closure28_a.yev` runs as documented
(including `-- song.m4a` gapless output on the ffmpeg
fixture); regressions `scripts/check_closure27_a.py`
**12/12** (embedded corpus 347/347, official 651/652),
`scripts/check_closure27_d.py` **40/40**,
`scripts/check_closure19_a.py` **64/64**,
`scripts/check_closure20_a.py` **36/36**;
`cargo test --release` **148 passed**;
`cargo fmt --check` clean.
No Rust changed. No push.

## Remaining tails, named

- Stage 2: **0 closable-here remainders.** Declared
  `0-RTT`, self-host parity for the batch-27 actor
  surface (blocked Stage 1 track), and AArch64/device
  proof remain as before — none is stage-2 code
  closable here.
- Stage 3: **1 closable-here remainder — MP3/AAC PCM
  synthesis** (Layer III and AAC Huffman/IMDCT/
  filterbank decoding to PCM, to be verified against
  an ffmpeg oracle), plus ADTS gapless delay (not
  carried in ADTS), and the excluded GPU / hosted
  registry-mail-witness-OAuth / camera-playback device
  items.
