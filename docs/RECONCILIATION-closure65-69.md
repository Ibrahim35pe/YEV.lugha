# Reconciliation: closure 65–69 with the merged update PRs

Base `19c9934` (closure batch 64). Ibrahim's closure batches 65–69
(`1583388`, 45 commits, 134 files) landed on `main` first; the two
update pull requests were then built from the older base and merged
over them, so 23 files that both sides had changed kept only the
update-PR version. This change is the three-way reconciliation of
those 23 files (base / closure65–69 / merged PRs), so neither side's
work is lost. The other 111 files of closure65–69 were never touched
and are unchanged here.

## Conflict decisions (36 conflicts in 15 files; 8 files merged cleanly)

- **Process execution — both APIs kept.** `proc_run`
  (std/process.yev) and `io_process_run` (std/io.yev) coexist in the
  checker, LSP, YIR and all three runtime files. Their local
  assembler labels collided (`.Lproc_*` in both implementations);
  the io_process_run block now uses `.Lioproc_*`. Build scripts
  refuse the whole `process_*` family plus both builtins
  (closure69-b's wider rule).
- **Debugger — merged tracking, `<moved>` rendering.** The
  branch/loop/match move-state merging from the update PRs and the
  closure68-a collector both run; a moved binding renders as
  `<moved>` and stays out of the `set` list.
- **Raw strings — closure69-a contract.** Lexer and self-hosted
  lexer diagnostics (`rf"..."`/`fr"..."`/`f#"..."` refused with a
  targeted message, CRLF normalized to LF), formatter preserves the
  written raw form, and any line carrying part of a raw literal is
  never wrapped. A synthetic value containing a newline or quote
  still prints in raw form.
- **Studio — both.** `--lang ar|en` and the ar/en STRINGS dictionary
  (closure67-a) plus the 8-language UI, host allowlist
  (`--allow-host`), visual debugger/registry/settings keys in both
  dictionaries, and exactly one live phone preview (no second
  designer canvas).
- **gfx alpha — closure66-c exact formula** (contract-tested
  88/159/215), superseding the stronger gamma lift.
- **Accessibility — whole-codepoint slicing** kept (the Arabic
  mid-character crash fix).
- **Android frame — exact proportional scale and the 2560 cap**
  kept, with closure66-d's extreme-dimension checks (updated to the
  2560 cap). The merged bridge/logic/activity are re-synced into
  `apps/external` and `apps/external`.
- **Guide** — closure69-a raw-string contract plus the
  `std/arabic_text.yev` pointer and HTML example.

## Check scripts updated to the reconciled reality

- closure65–69 unit-count assertions: 118 then, **162** after the
  later units.
- closure67-a: `@derive(Ord/Hash)` are positive parity cases now
  (closure68-a implemented them); studio dictionary covers the new
  tool keys.
- closure67-c: Devanagari U+093B advance is non-zero now that the
  world-font expansion gives it a glyph.
- closure69-d: frame scale is exact-proportional (1080×2400 →
  965×2146) with the 2560 cap.
- deepen8 studio: type-resolved member rename (B untouched) and the
  token warning line before the server URL.

## Verification

- `cargo test --release`: 174 passed.
- Studio `cargo test --release`: 27 passed.
- closure65–69 check scripts: 20/20 passed.
- `scripts/check_mobile.py`: passed.
- `scripts/check_deepen8_studio.py`: 127 checks, 0 failures.
- Android host logic test: 145 checks, 0 failures.
- Both process APIs exercised from one program
  (`proc_run` and `io_process_run` both ran `/bin/echo`).
- Self-hosted `proc_run` parity: the self-hosted checker and
  compiler now know `proc_run:LSISL>D`, and the self-hosted
  runtime implements `yev_rt_proc_run` over the closure69-b
  `io_process_run` engine (same contract: execve directly, no
  shell, separate stdout/stderr capture, stdin fed while
  draining, timeout kills the process group, `extra_env`
  overlays the inherited environment, empty cwd inherits,
  `Err(errno)` for a program that cannot start; one documented
  difference: each captured stream is capped at 64 MiB here
  before `Err(27)`, where Stage 0 allows 128 MiB). The generic
  builtin call emission also learned the fifth/sixth argument
  registers (`r8`/`r9`) and stack arguments from the seventh
  on, which `io_process_run` (8 arguments) needs as well.
  Verified by compiling a `std/process.yev` program with the
  self-hosted compiler and running it: echo output and exit 0,
  stdin/env/cwd/stderr/exit 7 through `/bin/sh`, missing
  program `Err(2)`, a program exiting 127 reported as Ok with
  exit 127, and a 200 ms timeout on `/bin/sleep` reported
  `timed_out=true`. `scripts/check_closure69_b.py` now covers
  this in its self-host probe.

Counts unchanged: 162 std units, 143 unit examples, 164 doc pages.
