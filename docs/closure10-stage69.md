# Closure batch 10 track E — stages 6–9 remainders

Worktree `yev-closure10-stage69`, branch `closure10-stage69`
from `89e2391`, additions only, no push, phone proof last.
Blocked tracks were not attempted: `yev.net` runtime
UTS #46 / DNSSEC in the resolver, and `yev.device` /
`yev.media` beyond what earlier batches closed.

Evidence: `scripts/check_closure10_stage69.py` **28/28**
(OpenSSL-generated P-521/Ed448 chains and live handshakes in
both directions, a YEVRES1 bundle written from the layout in
Python, a local-registry package fixture). Counters do not
move: still 5 libraries complete here, 29+ complete except
device proof, chapters 0/31, 103 std units, and no stage
fully closed — each stage below keeps named remainders.

## Stage 6 — TLS P-521 / Ed448 certificates

- `std/crypto.yev`: P-521 arithmetic on the generic Jacobian
  EC code (constants verified independently: generator on
  curve, n·G = ∞), ECDSA sign/verify with RFC 6979
  HMAC-SHA-512 deterministic k and low-s; Ed448 per
  RFC 8032 §5.2 (Solinas field arithmetic, dom4 SHAKE256,
  cofactorless verify rejecting small-order A/R and S ≥ L).
- `std/x509.yev`: key kinds EC P-521 (`1.3.132.0.35`) and
  Ed448 (`1.3.101.113`, parameters must be absent), signature
  verification in chains, SEC1/PKCS#8 private keys for both.
- `std/tls.yev`: schemes `ecdsa_secp521r1_sha512` (0x0603)
  and `ed448` (0x0808) offered and selected in TLS 1.3;
  P-521 also in TLS 1.2. Long-form DER lengths and 66-byte
  INTEGER width so P-521 signatures encode correctly (the
  check caught a 64-byte truncation here).
- Verified against OpenSSL: chains verify, cross-kind anchor
  rejects, YEV client ↔ OpenSSL server and OpenSSL
  `s_client` ↔ YEV server echo for both leaf kinds.
- Remainders: Ed448 is TLS 1.3-only (not offered in 1.2);
  constant-time audit, AIA over https and live OCSP requests
  stay open from earlier batches.

## Stage 7 — resource streaming, plugin sandbox, contracts, test

- **Resource true disk streaming** (`std/resource.yev`, new
  builtin `io_read_range` in all three runtimes + selfhost
  tables; AArch64/selfhost emission-only here): a `.yres`
  bundle is scanned on disk in bounded chunks
  (`resource_stream_open_chunked`), entry payloads counted
  and hashed incrementally, never buffered whole;
  `resource_stream_get` range-reads and fingerprint-checks
  one entry, `resource_stream_verify_entry` stream-decodes
  and hashes, `resource_stream_get_range` decodes only the
  covering base64 groups (explicitly an unverified slice).
  The check opens an 80 KB entry with 64-byte chunks:
  peak buffer < 4 KB, tamper rejected. Streaming requires
  canonical LF bundles; `resource_parse` remains the tolerant
  whole-file path.
- **Plugin source sandbox** (`std/plugin.yev`):
  `plugin_sandbox_audit` lexically audits plugin source
  (comments and string contents stripped first) against the
  granted permissions; imports and always-refused forms
  (`extern`, `unsafe`, `spawn`, `exit`, `panic`, `input`,
  interpolated f-strings) fail closed. A sandboxed registry
  (`plugin_registry_new_sandboxed`, `plugin_load_sandboxed`)
  refuses a violating plugin at load naming the missing
  permission. Honest boundary: the engine still does not
  execute plugin source, so this is a load-time audit for
  hosts that compile/run it themselves — not runtime
  isolation, and a lexical audit can be evaded by computed
  names the audit cannot see.
- **Contracts across files** (`src/parser.rs`, `src/main.rs`):
  contract declarations (ancestor clauses, class invariants,
  parent links) are harvested from plain-imported files
  before parsing, so an override in another file inherits
  the ancestor contract — precondition weakened (OR),
  postcondition strengthened (AND), parent invariant chained
  — with violations naming the clause and its declaring
  file. Limits: `pkg:` imports, rich alias/names imports and
  cfg-gated imports are not harvested (renamed declarations
  would reference unrenamed names); an ancestor declared
  later in the same file is still not inherited.
- **`yevc test` discovery + real coverage** (`src/main.rs`,
  `src/debugger.rs`): program tests (`tests/**/*.yev` +
  `.expected`, unchanged) plus discovered unit tests —
  zero-argument `fn test_*() -> Bool` in `src/` or in
  `tests/` without a `.expected` — each run in its own
  process via a generated harness (the file's own `main` is
  renamed out of the way). `--list`, `--filter <substr>`,
  and `--coverage`: statement-line markers in the root
  file's free functions, reported per file with uncovered
  line numbers and a total. Not counted: imported files,
  methods, generic/async/reference-returning functions, and
  tail expressions.

## Stage 9 — formatter preservation, package manager subset

- **Formatter** (`src/ast.rs`, `src/parser.rs`, `src/fmt.rs`):
  the source-preserving parse now records `if let` /
  `while let` chains, pattern `let ... else`, interpolated
  f-strings and the `interface` keyword as written, and
  `yevc fmt` prints them back instead of their desugaring.
  Idempotent on the check sample, which still builds and
  runs identically. Remaining canonicalizations from
  `docs/deepen9-fmt.md` (e.g. `fn f() async`, `defer expr;`)
  were not in this batch's scope.
- **Package manager** (`src/tools.rs`, loader in
  `src/main.rs`):
  - *Multiple versions*: when no single version satisfies
    every requirement but they split into distinct semver
    compatibility classes (major, or minor under 0.x), one
    version per class resolves; conflicts inside a class and
    conflicting local sources stay errors. The lockfile pins
    each version, keying sha256/signer as `name@version`
    when a name repeats; the loader picks the version the
    importer's requirement names. Flat-namespace limit: two
    versions imported plainly collide on duplicate names —
    alias one import (`import "pkg:x" as x1;`).
  - *Target dependencies*: `[target.<name>.dependencies]`
    for linux/macos/windows/android/ios/unix/debug/release
    join resolution only when the target matches the build
    host; unknown target names are refused.
  - *Feature unification*: inline `features = [...]` and
    `default-features = false`; a package's enabled set is
    the union across dependents (plus `default` when any
    dependent allows it), expanding `dep:<name>`, optional
    names and nested features recursively. Unknown features
    are refused by name. There is no `--features` CLI flag
    yet, and the Studio lockfile UI remainder is untouched.
