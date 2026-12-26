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
- **Honest status.** `docs/SPEC_COVERAGE.md` and `docs/CLOSURE_PASS.md`
  record what is complete and what remains, requirement by requirement.
  Update them when your change moves a component.

## Development

```sh
cargo build --release          # Stage 0 compiler (Rust bootstrap)
cargo test                     # compiler test suite
python3 scripts/check_*.py     # component verification checks
```

Run `cargo fmt` and `cargo clippy` before submitting; both must be clean.
New standard-library units go in `std/` written in YEV itself, with a
matching `scripts/check_*.py` verification script.

## Pull requests

- Keep each pull request to one component or one coherent change.
- Include the verification evidence: test counts and reference comparisons.
- Describe what remains open, by name, if the component is not fully closed.

## License

By contributing, you agree that your contributions are licensed under the
[MIT License](LICENSE).
