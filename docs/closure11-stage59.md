# Closure batch 11 track D — stages 5–9 remainders

Base `c609300` (closure batch 10), branch `closure11-stage59`.
Additions only; the one behavior change to an old check is
noted under HTTP/2. Blocked tracks untouched: `yev.net`
runtime (UTS #46 / DNSSEC) and `yev.device` / `yev.media`
were not attempted. No phone/device proof in this batch.

Evidence: `scripts/check_closure11_stage59.py` — 36/36,
including an outside trial (format → build → run → test
with imported coverage on a small project). Regressions: `cargo test` 99/99;
`scripts/check_closure10_stage69.py` 28/28;
`scripts/check_closure_stage5.py` re-run against the debug
binary — HTTP/2 sections including the extended CONNECT
tunnel passed; the script timed out in later sections at
240 s (debug-binary speed) with two pre-existing stale
subset expectations (`companion`, `multi_bound` are now
supported at base `c609300`, so the old "clear rejection"
checks fail there too).

Counters unchanged from batch 10: **5 libraries complete
here, 29+ complete except deferred device proof, chapters
0/31 in the documents' full sense, 103 std units, no stage
1–13 fully closed.** This batch closes named remainders
inside stages 5–9; it does not close any stage.

## HTTP/2 extended CONNECT (stage 5)

RFC 8441 completed in `std/http2.yev`:

- `SETTINGS_ENABLE_CONNECT_PROTOCOL` (8): advertised by an
  opted-in server (`Http2Config.enable_connect_protocol`,
  default off) in connection SETTINGS and h2c upgrade
  settings; recorded from peer settings on both paths;
  values other than 0/1 are a PROTOCOL_ERROR.
- Client `http2_conn_open_extended_connect` waits for peer
  SETTINGS and refuses unless the server advertised the
  setting. (This is why `scripts/check_closure_stage5.py`'s
  raw peer now advertises setting 8 = 1.)
- Header validation: duplicate `:protocol`, `:protocol` on
  a non-CONNECT request, and extended CONNECT without
  exactly one `:authority` are rejected.
- Server tunnel handler: `http2_serve_once_with_connect` /
  `http2_serve_connection_with_connect` with
  `Http2ConnectDecision` (`http2_connect_accept(echo,
  greeting)` / `http2_connect_reject(status)`). Not opted
  in → 501 without calling the handler. Accepted tunnels
  send the 2xx head, optional greeting DATA, echo DATA
  verbatim when requested, close on client END_STREAM;
  RST/GOAWAY account for live tunnels.
- `Http2Request` carries `protocol`.

Remainder: tunnel DATA is frame-granular echo/discard; a
handler cannot consume tunnel bytes or send its own DATA
beyond the greeting (no stream-callback API yet).

## Resource streaming (stage 7)

- Streaming scanner tolerates CRLF bundles (checksum still
  covers the exact file bytes).
- `resource_stream_get_range_verified`: whole-entry
  fingerprint verified in bounded chunks before the range
  is decoded; tampered entries return `None`.
- `resource_stream_extract_entry`: decodes aligned base64
  chunks from disk straight to a destination file,
  verifying size + SHA-256 while writing; never holds the
  decoded entry whole; partial destinations are removed on
  any failure.

## Plugin sandbox (stage 7)

Lexical audit hardened in `std/plugin.yev`: char literals
blanked whole (closes a `'"'` stripper evasion), macro
declarations and `name!(` invocations refused, annotations
in annotation position refused (pattern `@` bindings still
allowed), f-string scan skips comments/strings/chars,
`os_random` → `env` and file-lock builtins →
`storage-write` permission mapping.

Honest boundary unchanged: the engine does not execute
plugin source; this is a load-time audit for hosts that
compile/run plugin source themselves, not runtime
isolation.

## Contracts across files (stage 7)

Harvest now follows plain, `pub` re-export, alias
(`import "x.yev" as b;` + `extends b::Account`), names
(`{Account as Acct}`), cfg-gated (host-matching only) and
`pkg:` imports, with seeds renamed to loader names
including transitive contract owners. An ancestor declared
later in the same file now seeds its earlier subclass.

Remainder: in names imports, a contract clause mentioning
a helper that was not imported is dropped rather than
seeded broken (unlisted declarations get loader-generated
names). Import the helper name to keep such clauses.

## `yevc test` discovery + coverage (stage 7)

- Discovery also scans `lib/**/*.yev`.
- `--coverage-imports`: imported project files are
  instrumented and reported (std imports excluded unless
  the root is std).
- `--coverage-json`: machine-readable per-file report.
- Method coverage: `impl` and non-generic class method
  bodies count; match arms and closures count (see
  debugger instrumentation).
- Exclusions remain: generic/async/reference-returning
  methods and tail expressions are not coverable lines.

## Debugger (stage 8)

- `set` works on parameters (mutable shadow copies in
  debug builds; reference parameters excluded) at entry
  and line pauses, and on scalar/String struct fields
  (`set p.x 40`).
- Stepping enters match arms, closures and expression
  blocks, with pattern bindings and captures in scope
  (captures read-only inside closures).
- Async closures are deliberately not instrumented (they
  run on another thread and must not read debugger stdin).

## LSP (stage 8)

Pull diagnostics: `diagnosticProvider` capability and
`textDocument/diagnostic` returning a full report plus
`relatedDocuments` for imported files, from the same
computation as `publishDiagnostics` (shared
`diagnostic_groups`). Range formatting already existed.

## Formatter (stage 9)

Last declared canonicalizations preserved: postfix async
(`fn work(n: Int) async -> Int`, incl. trait methods) and
`defer expr;` round-trip as written, idempotently.

## Packages (stage 9)

Multiple versions / target deps / feature unification
landed in batch 10. Batch 11 adds CLI feature selection
for project builds: `--features a,b` (repeatable,
`--features=a,b`) and `--no-default-features`, resolved
against root-package features; unknown features are
refused by name. Optional dependencies not enabled by the
effective feature set no longer participate in resolution
(includes default-enabled optionals when default features
are off).

Remainders: Studio lockfile UI was inspected — Studio
already has manifest/lockfile viewing; no change made.
Self-hosting remainders (associated types, Array length
checking, dyn Trait, Int128/UInt128/Float16, destructors,
generic statics, rich-import visibility) are unchanged and
remain named remainders, not attempted in this batch.
