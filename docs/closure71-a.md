# Closure batch 71 track A — compiler/self-host real-app paths

Base `fe24f98` (162 std units, none added), branch
`closure71-a`, worktree `yev-b71-a`. Ibrahim authorized
processing/testing this repo and ordered missing work
completed fully, highest accuracy, additions only, no
push. This track audited the `docs/closure70*.md`
remainders and the self-host scope header, probed the
closable compiler/self-host gaps, and fixed the real
defects found. Phone/device proof last, none claimed
here.

## Defects found by probing and fixed

- **Binary slice trap — the closure70-d `closure_docs`
  slice-trap root cause.** `String` is YEV's byte
  buffer: binary file/network/codec data lives in it
  (built with `byte_string`, read with `read_file`),
  and std parsers slice frames at arbitrary byte
  offsets. But `slice`/`byte_slice` trapped whenever a
  bound landed on a UTF-8 continuation byte, so e.g.
  slicing a PNG-like frame `[137, 80, 78, 71, 200,
  169, 65]` at `(1, 5)` died with "string slice is not
  on a UTF-8 character boundary" in both Stage 0 and
  the self-host compiler. The join helpers named in
  closure70-d were not the root: `slice(0, len)` was
  already exempt; interior binary bounds were not.
  Fix, identical in all four runtimes (x86-64 libc
  `runtime/yev_rt.s`, x86-64 syscall
  `runtime/yev_rt_syscall.s`, AArch64
  `runtime/yev_rt_aarch64.s`, self-host embedded
  runtime in `selfhost/compiler.yev`): a bound that
  looks like it splits a character traps **only when
  the whole string is valid UTF-8**. An already-invalid
  string is a byte buffer and slices at arbitrary byte
  offsets; an empty slice never traps (the self-host
  runtime also lacked that exemption — parity fixed);
  valid Arabic/emoji text keeps the boundary trap
  exactly. The validity scan runs only on the
  would-trap path, so ordinary slices stay O(1) and
  large-buffer parsing does not become quadratic. No
  std unit changed: every existing binary `slice` call
  site benefits, and no text call site loses its trap.
- **Unused `Option<drop-type>` crashed Stage 0.** A
  local or parameter of type `Option<Res>` (Res has a
  destructor) that was never moved failed compilation
  with `internal error: invalid YIR: block without
  terminator before label`: the `Some` arm of
  `emit_destructors` in `src/yir.rs` fell through to
  the end label without a branch, unlike the
  Result/enum arms. Fixed with the missing branch;
  `Option::None`, parameters, block scope, returned
  options and `Option<List<Res>>` all drop correctly
  now. In the self-host tools the same shape compiled
  but silently never dropped when written
  `let x = Option::Some(make(7));` — payload inference
  in `lt_pass_drop` only handled struct-literal
  arguments. It now also resolves a call argument's
  return type, identically in parser/checker/compiler
  (fragment sync preserved).
- **Bare owned temporary never dropped.** `make(3);`,
  `Res { n: 4 };`, `[make(5), make(6)];` and
  `Option::Some(make(7));` ran no destructor in either
  implementation (named in closure70-a as a Stage 0
  defect not replicated; probing showed the self-host
  tools shared it). A bare owned temporary now drops
  exactly once at statement end: Stage 0 in
  `Stmt::Expr` lowering (call/struct/list/tuple/match/
  if/block/try/await results with a destructor;
  place expressions excluded so an existing owner is
  never double-dropped), self-host via a statement-start
  rewrite in `lt_pass_drop` (free/associated call,
  struct literal, list literal, `Option::Some(..)`),
  identically in all three tools.
- **Header truth.** The self-host compiler header now
  documents the closure71-a slice semantics and
  replaces the stale "Stage 0 drop defects are not
  replicated" line with what is actually closed and
  what remains (below).

## Remainders (named, not hidden)

- Field/method-receiver temporaries still do not drop
  in either implementation: `make(7).n`,
  `make(7).get()` and `make(8).n + make(9).n` run no
  destructor. This is consistent between Stage 0 and
  self-host, but it is not exactly-once RAII for those
  shapes; a general owned-temporary lifetime pass in
  YIR and the langtools desugar is the remaining work.
- A binary buffer that happens to be valid UTF-8 as a
  whole still traps on a continuation-byte bound: by
  construction it is indistinguishable from text.
  `slice_chars` remains the character API; there is no
  separate raw-byte slice that bypasses the trap for
  valid-UTF-8 buffers.
- `proc_run` capture cap divergence stands (self-host
  64 MiB per stream before `Err(27)`, Stage 0
  128 MiB): the self-host path delegates to the shared
  `io_process_run` engine whose documented hard limit
  is 64 MiB, and raising it would change that public
  contract and its tests, so it is not done silently
  here.
- Closure70-a declared limits otherwise stand: dyn
  unfixed associated type / generic method through
  `dyn` is E205, dyn `Self`-argument mismatch panics
  by name in self-host where Stage 0 unwraps unchecked,
  `Array<T,N>` has no const-generic `N` expression or
  checked `List` conversion, trait renaming under rich
  imports has no renaming effect, the generic-owner
  associated-type bound shape is a gradual superset in
  self-host, a generic associated function on a
  concrete type is E101 self-host vs E102 Stage 0,
  panic-path and program-exit static destructors are
  declared limits in both, the compiler core does no
  ownership/borrow checking (checker.yev's job),
  expected-type inference for empty list/`None` may
  need annotation, or-pattern same-name bindings from
  different positions are a subset diagnostic, and a
  `|>` scrutinee in a let-chain is unsupported in
  self-host.
- External, separate: AArch64 emission is assembled
  in other tracks, not executed on AArch64 hardware
  here; device/phone proof, hosted services and codec
  completeness are other tracks' remainders, unchanged
  (audit counter still 15 / 38 / 109).

## Verification

Sequential; scratch under `target/check-tmp/closure71-a`.

- `scripts/check_closure71_a.py` (with
  `YEVC=target/debug/yevc`): **81/81 checks passed** —
  static markers for all four runtimes, fragment sync,
  AArch64 asm carries the gated scan, differential
  binary and invalid-variant slices (overlong,
  surrogate, truncated, valid-prefix-plus-invalid),
  valid Arabic and emoji boundary traps in both
  implementations, bare-temp / Option / exactly-once
  RAII, the outside example `examples/closure71_a.yev`
  byte-identical under Stage 0 and self-host, and the
  fixed point: gen-1 and gen-2 assembly both
  **23,095,782 bytes**, SHA-256
  `8e2f2b0a4a937895784ed4d0ee5761282f5e81c04e612a60e685c64c8bef810d`,
  byte-identical, gen-2 runs the example
  byte-identically.
- `cargo test -j2`: **174 passed, 0 failed**.
  `cargo fmt --all -- --check`: clean.
- Regression: `scripts/check_closure61_a.py` PASS
  (0 failures; the valid-text slice trap it pins is
  unchanged) and `scripts/check_closure69_c.py` OK
  (Arabic-safe char API parity unchanged).

No push.
