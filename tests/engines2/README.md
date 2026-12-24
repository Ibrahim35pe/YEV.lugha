# engines2 — the six engines that were missing in SPEC_COVERAGE

Tests for `std/resource.yev`, `std/device.yev`, `std/plugin.yev`,
`std/ml.yev`, `std/cloud.yev` and `std/debugger.yev` (chapter 18
engines previously marked ناقص), plus a combined smoke test that
imports all six into one program.

Run everything (builds each test with `target/debug/yevc`, runs
it, and compares stdout to the matching `.expected` file):

```sh
cargo build
python3 tests/engines2/run_all.py
```

Or one test by hand:

```sh
./target/debug/yevc build tests/engines2/ml_test.yev -o /tmp/ml_test
/tmp/ml_test
```

Notes:

- `device_test` reads the real machine via `/proc`, so it asserts
  invariants (memory positive, available ≤ total, …) rather than
  fixed values, and needs `YEV_ENGINES2_X=present` in the
  environment (the runner sets it).
- `cloud_test` spawns a real local HTTP server on port 18751 and
  also probes port 18752 expecting nothing to listen there.
- Each test prints its check counts and `ALL CHECKS PASSED`, and
  exits non-zero on any failure.
