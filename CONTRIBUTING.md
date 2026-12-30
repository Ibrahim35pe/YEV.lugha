# Contributing to YEV

Thank you for your interest in YEV, an independent programming language.

## Ground rules

- **Additions only.** Never delete or weaken existing features, settings,
  APIs or integrations to simplify a change. Preserve the project as it is
  and build on top of it.
- **Verify before claiming.** Every change must be tested on the real path:
  compile and run a program that uses it, and compare against an independent
  reference (Python, OpenSSL, SQLite, RFC test vectors, …) where one exists.
- **Security first.** Mandatory verification (TLS certificates, package
  signatures, AEAD) is never weakened or made optional.
- **Honest status.** `docs/std/STATUS.md` records each standard-library
  unit's closure-audit status, and `docs/README.md` says which documents
  are current references and which are dated historical reports. Update
  the current references when your change moves a component; never rewrite
  a dated report to make its counts look current.

## Development

```sh
cargo build --release -j2      # Stage 0 compiler (Rust bootstrap)
cargo test --release -j2       # compiler test suite
python3 scripts/run_checks.py  # mandatory verification checks (sequential)
```

`scripts/run_checks.py` is the one entry point for the check suite: it
runs the mandatory checks one at a time, each with its own timeout, and
fails if any of them fails, times out, or is missing. `--list` shows the
mandatory set; `--only <name>` runs a single check. The many dated
`scripts/check_closure*.py` / `check_deepen*.py` scripts are historical
batch probes — several assert the unit counts of their day (for example
118 std units) and are expected to fail on today's tree; they are kept
for the record and are not part of the mandatory set.

Before submitting, all of these must be clean — exactly what CI
(`.github/workflows/ci.yml`) runs:

```sh
cargo fmt --all -- --check
cargo clippy --release --all-targets -j2 -- -D warnings
cargo test --release -j2
cargo build --release -j2
python3 scripts/run_checks.py
```

New standard-library units go in `std/` written in YEV itself, with a
verification check added to the mandatory list in
`scripts/run_checks.py`, a generated reference page
(`python3 scripts/gen_std_docs.py` — pages in `docs/std/` are generated,
never hand-edited), and a runnable, output-verified example in
`examples/std/` (all 162 current units have one; do not add a unit
without one).
Unit/example counts quoted in `README.md`, `docs/README.md` and
`docs/guide/13-standard-library.md` must match the tree;
`scripts/check_closure_docs.py` (part of the mandatory set) enforces
that.

## Pull requests

- Keep each pull request to one component or one coherent change.
- Include the verification evidence: test counts and reference comparisons.
- Describe what remains open, by name, if the component is not fully closed.

## License

YEV is released under the [MIT License](LICENSE) — the same license named
in `Cargo.toml` and `README.md`. By contributing, you agree that your
contributions are licensed under the [MIT License](LICENSE).
