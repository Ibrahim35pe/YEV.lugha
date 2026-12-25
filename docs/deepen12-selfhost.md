# YEV deepening wave 12, track 3 — self-host completion: `pkg:` imports, AArch64 emission, Char range patterns

Date: 2026-12-25. Scope: the three remaining self-host
items named by the wave-11 document that this track was
assigned — (1) `pkg:` package imports in the YEV-written
compiler, resolving like the Stage 0 single-file loader,
(2) AArch64 assembly emission from the YEV-written
compiler, and (3) the Char range-pattern divergence (the
self tools accepted Char range patterns and Char `for`
ranges while Stage 0 rejected them). Directory builtins
(`list_dir`, `is_dir`, `is_symlink`, `make_dir`,
`remove_dir`) were added everywhere because the self
compiler cannot enumerate registry/vendor versions or
mirror Stage 0's symlink/directory refusal without them.

Generic classes, extending generics, `@derive` on extended
classes, `super(...)` chaining, YAML/Markdown/Template and
the docs/examples track were blocked for this track and
were not attempted.

**Classification: partial.** The self-host component is
not complete in the documents' full sense, and no spec
chapter is claimed complete; the count stays 0/31. The
wave-12 surface below is implemented and differentially
tested as described, but the remaining-requirements
enumeration at the end still has closable-here items
(chiefly HTTPS fetching and Ed25519 verification in the
self compiler, `pkg:` resolution in the self checker,
checker gradual-typing/imported-body gaps, AArch64
execution proof, and broader differential corpora), so
"complete" would be an overclaim.

## Declared completion criteria

1. `import "pkg:name"` in the self compiler resolves the
   same package entry file as the Stage 0 loader for the
   same project tree and environment: nearest `yev.toml`
   project context, workspace membership and lock
   directory, path dependencies, workspace-member
   shadowing, vendor directories, local registries,
   yanked versions, lockfile pins, semver requirements,
   published-package metadata with entry-hash and
   per-file SHA-256/size integrity, symlink refusal, and
   HTTP registries with a verified cache. Each resolved
   file is meta-expanded separately (macros/reflection
   stay same-file; derive/annotation metadata crosses
   files), diamond imports inline once, and cycles and
   resolution failures are E101 with the import position.
   Named exceptions are listed under Remaining
   requirements (HTTPS fetch, Ed25519 signatures,
   canonical-path depth, lock digest/signer checks).
2. `compiler --aarch64 <file.yev> [out.s]` emits AArch64
   assembly for the same subset the self compiler accepts
   for x86-64, equivalent in behavior to the x86-64
   output, and the output assembles with the available
   AArch64 assembler (`clang --target=aarch64-linux-gnu
   -c`). Execution on AArch64 hardware or under emulation
   is not available here and is a named limit, not a
   claim.
3. Char range patterns and Char `for` ranges work in
   Stage 0 and in the self tools with identical behavior:
   closed/open/half-open patterns, Char and unsuffixed
   integer bounds, mixed bounds, surrogate-gap skipping
   in iteration, gap-split exhaustiveness, and E002/E102/
   E103 rejection of the invalid forms. This follows
   `docs/NUMERIC_TYPES.md`, which requires range patterns
   and `for` ranges for every integer type and `Char`;
   the divergence was closed by implementing the feature
   in Stage 0, not by aligning rejection.
4. The byte-identical fixed point is preserved: the self
   compiler compiles its own source to identical bytes
   across generations, and the second-generation compiler
   resolves a `pkg:` import and emits AArch64.
5. Differential verification against Stage 0 (behavior
   and exit codes) in `scripts/check_deepen12_selfhost.py`,
   plus `cargo test` and the wave 8–11 self-host checks.

## What was built

### Char ranges in Stage 0 (and self-tool fixes)

- `src/ast.rs`: `RangeBound` gained `is_char`.
- `src/parser.rs`: Char literal pattern bounds parse
  (`'a'..='z'`, `..='c'`, `'j'..`); a negated Char bound
  is E002; a lone Char literal is still a literal pattern.
- `src/checker.rs`: Char `for` ranges (loop variable is
  `Char`); range patterns over `Char`; a Char bound on a
  non-Char scrutinee is E102; suffixed bounds must match
  the scrutinee exactly (a `Byte` bound on `Char` is
  E102); unsuffixed bounds adopt the scrutinee type and
  must be in range (`0..=0x10FFFF` for `Char`); empty
  ranges are E102; Char exhaustiveness covers both scalar
  ranges `0..=0xD7FF` and `0xE000..=0x10FFFF`, so
  `..='\u{D7FF}'` plus `'\u{E000}'..` is exhaustive
  without `_`.
- `src/yir.rs`: Char `for` increment skips the surrogate
  gap (`0xD800` becomes `0xE000`), so
  `'\u{D7FE}'..='\u{E001}'` iterates exactly 4 values.
- `src/fmt.rs`: Char bounds render as Char literals.
- `docs/GRAMMAR.ebnf`: wave-12 section documenting the
  forms, typing, and exhaustiveness.
- Self tools: the compiler's Char `for` increment now
  skips surrogates (it previously iterated 2,052 raw
  codepoints for the range above); the checker's Char
  exhaustiveness now jumps the surrogate gap (it
  previously rejected the gap-split form). A pre-existing
  self-compiler bug found by the new tests was also
  fixed: `skip_primary` did not skip Char/Float literal
  primaries, so a Char literal as a user-function call
  argument was rejected.

Known remaining divergence, named not hidden: a
non-exhaustive Char (or integer) `match` is E103 in
Stage 0 and the self checker, but the self compiler
alone accepts it (exhaustiveness is checker territory in
the self-host split). The check script asserts this
explicitly.

### Directory builtins

New builtins in Stage 0, the self compiler, and the self
checker, with x86-64 (own-assembler and cc paths) and
AArch64 runtime implementations:

```yev
list_dir(path: &String) -> Result<List<String>, String>
is_dir(path: &String) -> Bool
is_symlink(path: &String) -> Bool
make_dir(path: &String) -> Bool
remove_dir(path: &String) -> Bool
```

`list_dir` returns entry names only (no `.`/`..`), in OS
order, or `Err("cannot read directory")`. `is_dir`
follows symlinks; `is_symlink` checks the link itself.
`make_dir` creates one level and is true iff a directory
exists afterwards (including pre-existing); `remove_dir`
removes one empty directory. The x86-64 runtime uses raw
syscalls (`getdents64`, `stat`/`lstat`, `mkdir`, `rmdir`);
the AArch64 runtime uses libc equivalents and is verified
by emission + assembly only. LSP completion/hover list
the new names.

### `pkg:` resolution in the self compiler

A resolver written in YEV inside `selfhost/compiler.yev`
(~3,600 lines) mirrors the Stage 0 loader:

- Project context: nearest `yev.toml` at or above the
  importer; registry/vendor search directories and lock
  pins accumulate across nested contexts, first pin wins.
- Workspaces: a `[workspace] members` manifest is a root;
  an ancestor workspace claims a directory only if it
  lists it as a member; the lock directory is the
  workspace root. Member symlink, member escaping the
  root, duplicate member directory, nested workspace, and
  duplicate member name are all refused. The root package
  is a local candidate when the root manifest has a name.
- Manifests: `[package]`/`[dependencies]`/`[workspace]`
  (package keys also top-level), defaults
  `name="app"`, `version="0.1.0"`, `entry="src/main.yev"`,
  quote-aware comments, multi-line arrays/inline tables,
  TOML string escapes, duplicate-dependency refusal,
  dependency string or `{ version, path }` inline table
  (unknown keys refused).
- Names/versions validated with Stage 0's rules. Semver:
  exact, `=`, caret, tilde, comparator ranges, partial
  versions, wildcards, prerelease precedence and the npm
  prerelease matching rule, build metadata ignored for
  precedence; legacy non-semver versions sort below
  semver and are selected only by an exact requirement.
  Invalid requirements are refused.
- Lockfile (`yev.lock`): `dependency` pins honoured when
  they satisfy the requirement; `member`,
  `dependency-sha256`, and `dependency-signer` line shapes,
  duplicates, and orphan pins validated. Digest/signer
  verification of the resolved package against the lock
  is not complete (see Remaining).
- Local/path/workspace packages: manifest name must match,
  entry must be relative without `..`, not a symlink, and
  readable; the requirement is checked against the local
  version. A published importer (a `yev-package.json` in
  the context directory) never honours path dependencies
  or workspace shadowing.
- Vendor/registry: `$YEV_VENDOR` first, then vendor-marked
  (`.yev-vendor.json`) accumulated directories; a vendored
  package wins and its failure does not fall through.
  `$YEV_REGISTRY` as a local directory is authoritative;
  otherwise accumulated extra directories then
  `./yev-registry`, first directory containing the package
  is authoritative. Package/version/entry symlinks are
  refused. Yanked versions (`.registry/yanked.json`) are
  excluded unless `YEV_ALLOW_YANKED` is `1`/`true`/`yes`;
  an exact yanked version is refused unless allowed.
  Legacy packages without metadata use `src/lib.yev`,
  `lib.yev`, or `src/main.yev`. Published packages
  (`yev-package.json`): metadata name/version/entry must
  match, entry must be a safe relative path, the FNV-1a
  entry hash is verified when present, and listed files
  must match the directory exactly (path, SHA-256, size;
  missing/changed/unlisted files refused, collecting
  strictly and refusing symlinks and secret/metadata
  files). FNV-1a and SHA-256 are implemented in YEV.
  Signature policy environment (`YEV_REQUIRE_SIGNATURE`,
  `YEV_TRUSTED_PUBLIC_KEYS`) is parsed; unsigned packages
  are refused when policy requires a signature.
- HTTP registries: plain `http://` index/metadata/file
  fetch with redirects (301/302/307/308, http-to-http or
  absolute-path, at most 3), chunked and content-length
  bodies, in-memory SHA-256/size verification of every
  file before touching the cache, staging-directory
  install by rename, verified-cache reuse, `YEV_OFFLINE=1`
  cache-only mode, and `YEV_NO_CACHE` bypass. Cache root
  is `$YEV_CACHE`, else `$HOME/.cache/yev/http-registry`,
  else `/tmp/yev-http-registry`, keyed by an FNV hash of
  the registry URL.

The self checker was not given the resolver: it still
treats `pkg:` imports gradually (valid programs accepted;
invalid packages may also be accepted there, while Stage
0 and the self compiler reject them). That is a named
remaining item below; the assigned scope was the self
compiler.

### AArch64 emission from the self compiler

`compiler --aarch64 <file.yev> [out.s]` (the flag must be
first). Rather than duplicating code generation at every
emission point in a 24k-line compiler, the self compiler
generates its existing x86-64 assembly internally and a
translator written in YEV (~2,000 lines) translates that
assembly text to AArch64. The default x86-64 streaming
path is unchanged.

- Register map: arguments `x0`–`x5`, accumulator `x9`,
  `rcx`→`x10`, callee-saved `x19`–`x23`, frame pointer
  `x29`, and a virtual stack pointer `x28` seeded from
  the real `sp` in `_start`. Push/pop/call/ret/leave use
  8-byte virtual-stack slots, so stack offsets match the
  x86-64 layout exactly and AArch64 SP alignment cannot
  fault. Clone children reseed the virtual stack.
- Partial registers: 32-bit writes zero-extend; byte/word
  writes merge with `bfi` (high-byte registers at bit
  offset 8); byte/word reads mask/`ubfx`.
- Memory: base/index/scale/displacement/RIP-relative
  addressing; label addresses via `adrp` + `:lo12:`;
  sized loads/stores.
- Flags: the translator tracks flag kind (sub/cmp/test
  vs add vs float compare) because AArch64 carry polarity
  differs from x86 after subtraction. Add/sub use
  `adds`/`subs` for signed overflow; logic ops clear
  carry/overflow; byte/word ALU reflects operand width;
  `inc`/`dec` preserve carry; `neg` flips carry to x86
  polarity; `imul`/`mul` set overflow from the high half;
  float compares map unordered to V plus Z so the
  generated NaN `sete`/`setnp` sequences keep their
  meaning (`jp`→`b.vs`, `setp`→`cset vs`).
- 128/64 `div`/`idiv` are implemented as restoring
  division loops with sign normalization (x86 trap
  behavior on divide-by-zero/overflow is not emulated;
  generated code checks first). `xchg` and
  `lock cmpxchg` use exclusive load/store loops;
  `rep movsb/stosb/movsq/stosq` become loops (direction
  flag assumed clear); `pause` becomes `yield`.
- Syscalls are translated by number (tracked from the
  preceding `mov rax, imm`; unknown numbers are a clear
  error): read/write/close/mmap/mprotect/nanosleep/
  socket/connect/sendto/recvfrom/bind/listen/getsockname/
  setsockopt/flock/fsync/futex/getdents64/clock_gettime/
  exit/exit_group map directly; open/access/rename/mkdir/
  rmdir/unlink become the `*at` forms with argument
  shuffles; accept becomes accept4; clone swaps
  child_tid/tls and reseeds the child stack. The
  `stat`/`lstat` directory-kind block is replaced with
  hand-written AArch64 (`newfstatat`, `st_mode` at +16
  instead of x86-64's +24).
- Unsupported instruction forms die with the assembly
  line number instead of emitting wrong code.

## Verification

`scripts/check_deepen12_selfhost.py`: **179/179 checks
passed**, including the fixed point. Coverage:

- Char: pattern+`for`, open/mixed bounds, surrogate
  skipping with gap-split exhaustiveness, full-range
  exhaustiveness — Stage 0, self checker, and
  self-compiled output/exit codes identical. Invalid:
  Char bound on `Int`, `Byte` bound on `Char`, empty
  range, out-of-range bound, negated Char bound, mixed
  `for` ends — rejected by all three; non-exhaustive
  match asserted as the named self-compiler gap.
- Directory builtins: listing with a subdirectory, file
  and directory symlinks, and a broken symlink;
  `is_dir`/`is_symlink`/`make_dir`/`remove_dir` behavior
  identical across Stage 0 and self-compiled; arity, type,
  and redefinition rejections.
- `pkg:` valid trials (Stage 0 and self-compiled output
  and exit codes identical): path dependency (prints 42),
  workspace member, registry caret range choosing 1.2.0
  over 1.0.0/2.0.0, lock pin overriding a newer
  satisfying version, yanked version excluded, latest
  stable ignoring a prerelease, vendor winning over
  registry, transitive `pkg:` + relative import +
  cross-file `@derive`, diamond imports, published
  importer not honouring path shadowing, HTTP fetch from
  a local server, HTTP offline verified-cache reuse, and
  a Stage 0 HTTP fetch comparison.
- `pkg:` invalid trials: exact yanked version, import
  cycle, missing package, invalid package name, local
  name mismatch, unsatisfied local version, symlinked
  version directory, entry-hash tamper, file SHA-256
  tamper — rejected by Stage 0 and the self compiler.
  Signed package: Stage 0 rejects the forged signature;
  the self compiler refuses signed packages with the
  named Ed25519 diagnostic; the checker is gradual.
  HTTPS cache miss: named diagnostic.
- AArch64: Fibonacci, numeric, inheritance, and a feature
  program (Float, division/modulo, Char range, list/
  string) — self `--aarch64` output contains no x86
  register/mnemonic remnants, contains `_start:` and
  `svc #0`, and assembles with
  `clang --target=aarch64-linux-gnu -c`; Stage 0
  `emit-asm-aarch64` output also assembles for
  comparison. Fibonacci and six further examples plus
  the list_dir and pkg trial programs were also assembled
  manually during development.
- Fixed point: generation-1 compiles
  `selfhost/compiler.yev`, generation-2 links and compiles
  the same source to **byte-identical** output,
  **5,450,169 bytes**; generation-2 resolves a `pkg:`
  path dependency (prints 42) and emits AArch64 for
  Fibonacci that clang assembles.

Regression: wave 11 self-host 187/187 (the two Char
divergence cases became ordinary valid cases, hence
fewer checks than wave 11's 190), wave 10 279/279, wave 9
428/428, wave 8 476/476 (all with `SKIP_FIXED_POINT=1`;
the wave-12 run verified the fixed point in full),
`cargo test` 78/78, `cargo fmt` applied.

Environment note: no `aarch64-linux-gnu` toolchain and no
`qemu-aarch64` exist on this host; `clang` assembles
AArch64 to ELF relocatable objects, and linking/execution
were not possible here. AArch64 semantic risks therefore
remain in float-flag handling, clone/thread stack
reseeding, futex, atomics, partial registers, syscall
argument shuffles, the division loops, and the replaced
stat block — assembly success is necessary, not
sufficient.

## Remaining requirements

(a) Closable here, not done:

- HTTPS registry fetching in the self compiler (its
  source has no TLS client): HTTPS registries resolve
  from the verified cache only; a cache miss is a clear
  diagnostic. Plain HTTP fetch is limited by
  `tcp_connect` to localhost/dotted IPv4 authorities.
- Ed25519 signature verification in the self compiler:
  signed packages are refused with a clear diagnostic
  after hash integrity checks rather than silently
  trusted; Stage 0 verifies and may accept valid signed
  packages. This is a real divergence.
- `pkg:` resolution in the self checker (currently
  gradual: invalid packages can pass the checker while
  Stage 0 and the self compiler reject them), and the
  checker's other gradual-typing/imported-body gaps.
- True canonical-path checks in the resolver (currently
  textual; package/version/entry and collected-file
  symlinks are refused, but a symlinked intermediate
  directory inside a package could escape in ways Stage
  0's canonical checks catch), full lock digest/signer
  verification against the resolved package, and the
  full-project dependency-graph preferred-version
  resolution (the self compiler is a single-file-loader
  equivalent).
- AArch64 execution proof (needs hardware or qemu), and
  translating the compiler's own ~5.4 MB assembly to
  AArch64 (not attempted; AArch64 mode materializes the
  whole assembly and translation in memory).
- Self-compiler match exhaustiveness checking (E103)
  instead of relying on the checker.
- Broader differential corpora (more examples, std
  units, and package-graph shapes through all three
  tools and both targets).

(b) Externally blocked / not attempted:

- Generic classes, extending generics, `@derive` on
  extended classes, `super(...)` chaining,
  YAML/Markdown/Template, and the docs/examples track
  (blocked for this track by instruction).
- AArch64 linking/execution on this host (no cross
  linker or emulator installed); iOS/macOS anything.
- A public hosted package registry to resolve against
  (none exists; HTTP was verified against a local
  server).
