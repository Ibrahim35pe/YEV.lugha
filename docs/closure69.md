# Closure batch 69 — language gaps + design parity

Base `448c7b1`, 118 std units (no new), no push until ارفع, no app
sent. Ibrahim orders: process exec, Arabic-safe char API, raw
strings; phone design must match Studio preview design. Studio/
editor untouched (his).

- **A raw strings:** `r"..."`, `r#"..."#` hash-delimited, no
  escapes/interpolation, multiline, plain String everywhere
  (pattern/const/default/annotation/import), targeted E001
  diagnostics, formatter preserves form, self-host parity,
  dual-compiler stdout identical. No `rf` raw interpolation
  (deliberate, diagnosed). Detail: docs/closure69-a.md.
- **B process exec:** `io_process_run` builtin + typed
  `process_run`/`process_run_with` in std/io (still 118 units).
  No shell ever (direct execve, exact argv), capture/inherit per
  stream, stdin feed, env overlay/replace, cwd, timeout with
  process-group SIGTERM→SIGKILL, output caps, errno-pipe start
  failures (never fake 127), build-script/plugin sandbox refusal.
  x86-64 syscall+libc+self-host runtimes real-program verified;
  AArch64 bionic-safe assemble-verified. Detail:
  docs/closure69-b.md.
- **C Arabic-safe char API:** three named units — byte
  (`len`/`byte_len`/`byte_slice`), char core methods
  (`char_count`, `char_at -> Option<Char>`, `chars`,
  `slice_chars` never traps, `is_valid_utf8`), cluster
  (`text_clusters` UAX #29 + lam-alef merge; سلام 8 bytes/4
  chars/3 clusters). Invalid UTF-8 defined, never traps, bytes
  preserved. Stage0 + self-host parity. Detail:
  docs/closure69-c.md.
- **D phone-vs-preview design parity (engine-side):** layout no
  longer depends on density (exact scale, boxes identical
  750–3500 milli; before body text 151–159dp by density),
  canonical `MuiHostInputs` phone defaults (was density 1000/LTR/
  light/zero insets), unknown icon zero ink (was fake dot), OS
  bold-text applied, one engine high-contrast scheme, single
  density source in Java. Exact input contract Studio preview
  must pass documented in docs/closure69-d.md (Studio not edited).

Verification merged sequentially (fresh release yevc):
check_closure69_{a,b,c,d} 0 failures, cargo fmt --check clean,
clippy `--release --all-targets -D warnings` clean,
cargo test --release 169/169, mobile_ui_test 323/323 (track D).
Pre-existing: app self-test mains slice crash identical on base.
Remainders: Android process-exec + design-parity phone proof
pending (host/assemble only); frame-cap upscale by design;
Studio must adopt MuiHostInputs tuple; LSP raw-string scanners +
char-method completion (editor side, untouched); no streaming
spawn handle; len()/for-byte compat kept with named alternatives.
