<p align="center">
  <img src="docs/assets/yev-logo.png" alt="YEV — an independent programming language" width="760">
</p>

<p align="center">
  <strong>An independent programming language — its own grammar, compiler, libraries,
  engines and tools, compiled ahead-of-time (AOT) to native machine code.</strong>
</p>

<p align="center">
  <code>AOT native</code> · <code>x86-64 + AArch64</code> · <code>ownership, no mandatory GC</code> ·
  <code>no default null</code> · <code>162 std units written in YEV</code> · <code>105 locales</code> ·
  <code>498 IANA time zones</code> · <code>self-hosting</code> · <code>Arabic RTL first-class</code>
</p>

<p align="center">
  <a href="#the-language">The Language</a> ·
  <a href="#compiler-and-tools">Compiler &amp; Tools</a> ·
  <a href="#standard-library">Standard Library</a> ·
  <a href="#engines">Engines</a> ·
  <a href="#packages-and-registry">Packages</a> ·
  <a href="#studio-and-lsp">Studio</a> ·
  <a href="#mobile">Mobile</a> ·
  <a href="#arabic-and-localization">Arabic &amp; Localization</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#contributing">Contributing</a> ·
  <a href="#license">License</a>
</p>

YEV is not a front-end over another language, and a developer is never forced to
write another language inside a YEV project. It has its own grammar, its own
compiler, its own intermediate representation (**YIR**), **x86-64** and
**AArch64** code generators, its own assembler and **ELF** linker, its own
**ABI**, a standard library of **162 units written in YEV itself**, application
engines, a signed package manager and registry, an Arabic RTL Studio, and a
compiler written in YEV that compiles its own source to a byte-identical fixed
point.

For a native program the output is a static executable — no libc, and no
other language's toolchain in the build path:

<p align="center">
  <img src="docs/assets/terminal-hello.png" alt="Building and running hello.yev" width="860">
</p>

```yev
fn main() -> Int {
    println("Hello, YEV");
    return 0;
}
```

## The Language

<p align="center">
  <img src="docs/assets/features.png" alt="YEV at a glance" width="920">
</p>

### Ownership & borrowing

Compile-time memory safety: one owner, `&` and `&mut` borrows, no mandatory
garbage collector and no surprise pauses. Arabic text is a natural part of the
language, and f-strings embed values directly.

### No default null — pattern matching, Option & Result

Absence and failure are types, not surprises: `Option<T>` and `Result<T, E>`
with exhaustive pattern matching, guards, ranges, destructuring and the `?`
operator.

### Generics, closures & traits

Generic functions, structs and enums, closures that capture by value or by
reference, traits with default methods, and monomorphized native code.

### Inheritance

Single inheritance with `extends`, interfaces with `implements`, dynamic
dispatch, `super`, abstract/final/sealed classes, visibility control and
checked downcasts only.

### Async, channels & select

`async`/`await`, structured concurrency with task scopes and cooperative
cancellation, typed `Channel<T>`, and `select` over channels and timers.

### Actors & supervision

Actors with typed mailboxes, supervision trees with restart strategies, and
isolated state — built into the language and the standard library.

### Contracts & generators

Pre/postconditions and invariants checked at runtime, lazy generators with
`yield`, computed properties, `defer` and `guard`.

### Macros, derive & reflection

Hygienic macros, `@derive` for serialization and comparison, annotations, and
compile-time reflection over types and fields.

### Numeric types

The full family — signed/unsigned integers, floats, `Decimal` exact arithmetic,
`Char` with full Unicode semantics, checked arithmetic that never wraps
silently.

## Compiler and Tools

<p align="center">
  <img src="docs/assets/architecture.png" alt="YEV language map" width="920">
</p>

- **Frontend** — lexer, parser and checker with precise diagnostics in Arabic
  and English, exhaustiveness checking, and ownership analysis.
- **YIR** — YEV's own intermediate representation with a verifier and an
  optimizer (inlining, constant folding, dead-code elimination).
- **Native backend** — x86-64 and AArch64 code generation, YEV's own
  assembler and ELF linker, static binaries, reproducible builds.
- **Self-hosting** — the compiler written in YEV compiles its own source to a
  byte-identical fixed point, with differential testing against Stage 0.
- **CLI** — `yevc build`, `run`, `check`, `test`, `fmt`, `doc`, `bench`,
  `debug`, `mobile`, package commands and more.

<p align="center">
  <img src="docs/assets/terminal-yevc.png" alt="yevc command line" width="860">
</p>

## Standard Library

**162 units in `std/`, all written in YEV itself** — from TLS and QUIC to
SQLite, JPEG, regex with full Unicode, and Arabic localization. Every unit
has a generated reference page in [`docs/std/`](docs/std/README.md)
(164 pages including the index and status table), all of them with a
runnable example in `examples/std/`, and
[`docs/std/STATUS.md`](docs/std/STATUS.md) lists each unit's
closure-audit status.

<p align="center">
  <img src="docs/assets/std-map.png" alt="Standard library map" width="920">
</p>

### Core & data

`core` · `collections` · `text` · `math` · `time` · `datetime` · `tzdata` ·
`decimal` · `random` · `sort` · `encoding` · `csv` · `ini` · `toml` · `xml` ·
`yaml` · `json` · `data` · `diff` · `glob` · `zip` · `url` · `validation` ·
`contracts` · `markdown` · `template` · `cbor` · `qrcode` ·
`vector_index`

- Collections with lazy sequences, sorted structures and search results.
- Time with the full embedded IANA database — 498 zones, wall-clock and
  monotonic clocks kept separate.
- JSON/data with strict decoding and `@derive(Serialize, Deserialize)`.
- Exact `Decimal` arithmetic, full numeric family, seeded randomness.

<p align="center">
  <img src="docs/assets/terminal-collections.png" alt="Collections in YEV" width="860">
</p>

### Network & security

`net` · `http` · `http2` · `https` · `tls` · `x509` · `crypto` · `hash` ·
`security` · `dns` · `quic` · `websocket` · `mqtt` · `mqtt5` · `mqtt_broker` ·
`smtp` · `server` · `oauth` · `live_api` · `cloud_sync` ·
`payments` · `jose` · `webauthn`

- IPv6, hostname resolution, Happy Eyeballs, absolute deadlines, typed errors.
- HTTP/1.1 and HTTP/2 client and server, HPACK, multiplexing, flow control.
- TLS 1.2 and 1.3 client and server with mandatory certificate and hostname
  verification, mTLS and PSK — implemented in YEV.
- QUIC v1 client and server, DNS over QUIC/TLS/HTTPS, DNSSEC validation,
  mDNS/DNS-SD.
- AEAD-only encryption, Ed25519/ECDSA signatures, Argon2id password hashing,
  an encrypted secure store, and automatic secret redaction in logs.

### Concurrency & tooling

`concurrent` · `supervision` · `log` · `test` · `testkit` · `proptest` ·
`observability` · `debugger` · `plugin` · `resource`

- Actors, supervision trees, task scopes, channels and cancellation.
- Structured logging with metrics and W3C tracing; consent-gated diagnostics.
- A test library with property tests, seeded fuzzing with shrinking,
  benchmarks, mocks, fakes and fixtures.

### Storage & data engines

`storage` · `db` · `kv` · `sqlite_write` · `secure_storage` · `files_share`

- One storage API over three drivers: real SQLite files, an in-process
  schema-enforced memory driver, and YEV's own crash-atomic snapshot driver.
- Migrations with checksum history, savepoints, encrypted backup/restore,
  preferences, caches and TTL key-value storage.
- Secure storage with real AEAD encryption at rest (ChaCha20-Poly1305;
  passphrase via PBKDF2 or a platform-supplied key), compartments,
  lockout and redacted diagnostics.

### Media & graphics

`gfx` · `graphics3d` · `ui` · `mobile_ui` · `animation` · `state` ·
`navigation` · `accessibility` · `localization` · `locdata` · `photo` ·
`video` · `audio` · `media` · `media_session` · `vision` · `ml` · `ai` ·
`game` · `geo` · `maps` · `h264` · `gpu_raster` · `font_world`

- 2D graphics with paths, gradients, textures and Arabic text; 3D scene
  rendering; a declarative UI with layout solvers and keyed reconciliation.
- State graphs with signals, bindings, stores and snapshots; animation with
  CSS/WAAPI direction and fill, transitions and reduced-motion policy.
- JPEG baseline/progressive/arithmetic/12-bit decoding, image processing,
  maps and geodesy, video streaming decisions (HLS/DASH/ABR).

<p align="center">
  <img src="docs/assets/gfx-demo.png" alt="Graphics rendered by YEV" width="720">
</p>

### Mobile & device

`mobile` · `device` · `device_adapters` · `hardware_sessions` · `camera` ·
`location` · `sensors` · `biometric` · `bluetooth_nfc` · `haptics` ·
`contacts_calendar` · `gpu` · `hot_reload` · `cloud`

- Camera, location, sensors, biometrics, Bluetooth/NFC, haptics, contacts and
  calendar engines with full decision/state logic (decision layers: each
  unit header states exactly what is wired to hardware and what is not).
- Android adapter facts probe, compile-verified hardware sessions, hot
  reload and GPU decision layers; sensors, haptics and Keystore storage
  are wired in the Tasks app bridge.

## Engines

The engines named in the YEV specification and the Mobile Extensions
specification are implemented in the standard library: UI, Layout,
Rendering and Input in `ui`/`gfx`, and State, Animation, Navigation,
Accessibility, Localization, Media, Observability, Graphics3D, Resource,
Device, Plugin, ML, Cloud, Debugger, Camera, Photo, Video, Location,
Maps, Sensors, Bluetooth/NFC, Biometric, Contacts/Calendar, Files/Share,
Haptics, Secure Storage, AI, Media Session, Contracts, Validation and
TestKit in their own units.

## Packages and Registry

- A package manager with real semver resolution, lockfile v2 with tamper
  detection, workspaces, vendoring for offline builds, `update` and
  `outdated`.
- A registry over TLS (HTTP/2 and HTTP/1.1 keep-alive) with mandatory
  Ed25519 signing, owner tokens, self-service accounts with TOTP,
  yank/unyank, channels, advisories, SBOMs, per-IP rate limits,
  gzip/deflate compression, and a hash-chained audit log with signed
  Merkle transparency checkpoints that independent witnesses cosign.
- The self-hosted compiler resolves `pkg:` imports and fetches over HTTPS
  with mandatory verification.

## Studio and LSP

- **YEV Studio** — an Arabic RTL development environment with live preview.
- **LSP server** — diagnostics, hover, go-to-definition, completion, symbols,
  references, rename, formatting and semantic tokens.
- A formatter that handles macros, `@derive`, reflection, contracts and
  actors across the whole repository.

## Mobile

- Android first: a declarative Arabic RTL app written in YEV
  (`android/app/yev_tasks.yev`) over a small platform bridge, packaged as a
  signed, reproducible APK (and AAB when bundletool is available) by
  `scripts/build_android_app.py`, with least permissions and no INTERNET
  permission unless the app asks for it.
- TalkBack bridge, notification channels and actions, warm deep links,
  sensor/Keystore/SAF/share/haptics adapters.
- `yevc mobile` tooling (`init`, `check`, `privacy`, `release`, `android`)
  for project setup and release checks.

## Arabic and Localization

- 105 locales with embedded CLDR data, Hijri/Persian/Buddhist calendars,
  full UAX #9 bidirectional text, extended Arabic shaping.
- Arabic identifiers and strings are first-class; RTL layout is built into
  the UI engine, not bolted on.
- Regex with all 165 Unicode scripts, grapheme clusters (UAX #29) and
  `\p{...}` properties.

## Quick Start

```sh
# One-command install (builds Stage 0, installs to ~/.local/bin)
./install.sh

# Three commands to a running, tested project
yevc new myapp
cd myapp
yevc run
yevc test .

# Check, format, document, benchmark
yevc check src/main.yev
yevc fmt -w src/main.yev
yevc bench src/main.yev --runs 5
```

Honest limits are stated where they apply: per-unit status in
[`docs/std/STATUS.md`](docs/std/STATUS.md), dated snapshots marked as
archives (see [`docs/README.md`](docs/README.md)), and device-only behaviour (phone codec, sensors, store
publishing) never claimed from host tests alone.

## Examples

The `examples/` directory holds 327 runnable programs (165 at the root
and 162 standard-library examples in `examples/std/`) for every part of
the language: ownership, inheritance, async and actors, contracts, macros, HTTP
servers, TLS, SQLite, graphics scenes, an Arabic store, and a mobile app.
The documentation check (`scripts/check_closure_docs.py`, part of the
mandatory `scripts/run_checks.py` suite) extracts every documented
example from `docs/std/` and `docs/guide/`, compiles and runs it, and
compares its output with the documented output; it also compiles and
runs the root examples (with their documented arguments where an
example takes any).

## Documentation

- [`docs/README.md`](docs/README.md) — which documents are current
  references and which are dated historical snapshots.
- [`docs/guide/`](docs/guide/README.md) — the language guide
  (13 chapters), every code block output-verified.
- `docs/std/` — a generated reference page for every one of the 162
  standard-library units (164 pages with index and status), 162 with a
  runnable example; `docs/std/STATUS.md` — per-unit closure status.
- `docs/GRAMMAR.ebnf`, `docs/YIR.md`, `docs/ABI.md` — grammar, intermediate
  representation and ABI.
- Dated snapshots (counts describe the tree when written, see
  `docs/README.md`): `docs/SPEC_COVERAGE.md`,
  `docs/CLOSURE_PASS.md`, the per-batch `docs/closure*.md` reports and
  the wave reports `docs/DEEPEN2_WAVE.md` … `docs/DEEPEN13_WAVE.md`.

## Contributing

Contributions are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md)
first: additions only (never delete existing features to simplify), every
change verified with tests against an independent reference where one exists,
and the exact gates CI runs — `cargo fmt --all -- --check`,
`cargo clippy --release --all-targets -j2 -- -D warnings`,
`cargo test --release -j2` and the mandatory sequential check suite
`python3 scripts/run_checks.py` — green before submitting.

## License

YEV is released under the [MIT License](LICENSE).
