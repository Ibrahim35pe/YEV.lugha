#!/usr/bin/env python3
"""Unified sequential check runner (batch70-d).

One entry point for the verification suite that must pass on
today's tree — the same set CI (.github/workflows/ci.yml) runs
after `cargo fmt --check`, `cargo clippy -D warnings` and
`cargo test --release`:

    python3 scripts/run_checks.py            # all mandatory checks
    python3 scripts/run_checks.py --list     # show the mandatory set
    python3 scripts/run_checks.py --only closure69_a,closure_docs

Checks run strictly one at a time (never in parallel: several
build and run YEV programs and would contend for CPU/tmp), each
with its own timeout. A check that fails, times out, or is
missing fails the run; the remaining checks still run so one
failure does not hide another, and the summary names every
failure. Exit code is nonzero unless every mandatory check
passed.

The mandatory list is curated, not "every scripts/check_*.py":
most of those are dated batch probes (closure10…closure69,
deepen*) that pin the tree of their day — several assert 118 std
units and are expected to fail now that std/ has 162. They stay
in the repo as the historical record (see docs/README.md) and
can still be run individually, but they do not gate a change.
When a batch adds a check that must keep passing, add it here
with a timeout comfortably above its measured runtime; when a
mandatory check's expectation is superseded by a later batch,
update the check with the justification in place (as batch70-d
did for closure50_c/51_c) instead of dropping it silently.

Batch71-d added closure70_b (162/162 examples, pdf/image/font/
h264/aliases), closure70_c (Studio language layer) and
closure71_d (this coherence audit), closure71_b (pdf/image/
font/h264 oracles) and closure71_c (Studio mui preview +
ExternalApp) — batch70's checks other
than 70_d were not gating anything. Batch72-d gates closure71_a with SKIP_FIXED_POINT=1 (its slice/
RAII differential probes gate every change; only the fixed-point
re-proof, like closure70_a, stays a manual per-batch proof) and
closure72_d (this coherence audit). closure70_a (self-host
fixed-point re-proof) stays out deliberately: it recompiles
the self-host compiler twice (its own internal timeouts are
3600s per generation) and is a per-batch proof to run by hand
when the compiler changes, not a per-change gate; CI's job
timeout must stay above the sum of the timeouts below.

Requires target/release/yevc (cargo build --release); the
runner refuses to start without it so no check can silently
skip its probe or fall back to another tree's compiler.
"""
import argparse
import os
import pathlib
import signal
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent

# (name, argv, timeout_seconds) — sequential, in this order:
# cheap freshness first, then the pinned engine probes, the
# latest language batch, docs/examples, and this batch's audit.
MANDATORY = [
    ("gen_std_docs", ["scripts/gen_std_docs.py", "--check"], 300),
    ("closure50_c", ["scripts/check_closure50_c.py"], 900),
    ("closure51_c", ["scripts/check_closure51_c.py"], 900),
    ("closure69_a", ["scripts/check_closure69_a.py"], 1800),
    ("closure69_b", ["scripts/check_closure69_b.py"], 1800),
    ("closure69_c", ["scripts/check_closure69_c.py"], 1800),
    ("closure69_d", ["scripts/check_closure69_d.py"], 1800),
    ("closure70_b", ["scripts/check_closure70_b.py"], 900),
    ("closure70_c", ["scripts/check_closure70_c.py"], 300),
    ("closure_docs", ["scripts/check_closure_docs.py"], 3600),
    ("closure70_d", ["scripts/check_closure70_d.py"], 900),
    ("closure71_b", ["scripts/check_closure71_b.py"], 900),
    ("closure72_a", ["scripts/check_closure72_a.py"], 1800),
    ("closure72_b", ["scripts/check_closure72_b.py"], 900),
    ("closure72_c", ["scripts/check_closure72_c.py"], 300),
    ("closure71_d", ["scripts/check_closure71_d.py"], 300),
    ("closure71_a", ["scripts/check_closure71_a.py"], 1800),
    ("closure72_d", ["scripts/check_closure72_d.py"], 300),
]

# Per-check extra environment (merged over the runner's env).
CHECK_ENV = {
    # Differential probes gate; the fixed-point re-proof is the
    # manual per-batch proof (see header), not a per-change gate.
    "closure71_a": {"SKIP_FIXED_POINT": "1"},
    "closure72_a": {"SKIP_FIXED_POINT": "1"},
}


def run_one(name, argv, timeout, env):
    script = ROOT / argv[0]
    if not script.exists():
        print(f"FAIL {name}: missing {argv[0]}", flush=True)
        return False
    print(f"== {name}: {' '.join(argv)} (timeout {timeout}s)",
          flush=True)
    start = time.monotonic()
    proc = subprocess.Popen(
        [sys.executable, *argv], cwd=ROOT, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, errors="replace", start_new_session=True)
    try:
        out, _ = proc.communicate(timeout=timeout)
        code = proc.returncode
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        out, _ = proc.communicate()
        print(out[-6000:])
        print(f"FAIL {name}: timed out after {timeout}s",
              flush=True)
        return False
    elapsed = time.monotonic() - start
    if code == 0:
        tail = [ln for ln in out.splitlines() if ln.strip()][-1:]
        print(f"ok   {name} ({elapsed:.1f}s)"
              + (f" — {tail[0]}" if tail else ""), flush=True)
        return True
    print(out[-6000:])
    print(f"FAIL {name}: exit {code} after {elapsed:.1f}s",
          flush=True)
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--list", action="store_true",
                    help="list mandatory checks and exit")
    ap.add_argument("--only", metavar="NAMES",
                    help="comma-separated subset of mandatory names")
    args = ap.parse_args()

    if args.list:
        for name, argv, timeout in MANDATORY:
            print(f"{name}\t{timeout}s\t{' '.join(argv)}")
        return 0

    selected = MANDATORY
    if args.only:
        wanted = [n.strip() for n in args.only.split(",") if n.strip()]
        known = {name for name, _, _ in MANDATORY}
        unknown = [n for n in wanted if n not in known]
        if unknown:
            print(f"unknown check(s): {', '.join(unknown)}; "
                  f"mandatory: {', '.join(sorted(known))}")
            return 2
        selected = [c for c in MANDATORY if c[0] in wanted]

    yevc = ROOT / "target" / "release" / "yevc"
    if not yevc.exists():
        print("target/release/yevc missing — build it first: "
              "cargo build --release")
        return 2
    env = dict(os.environ)
    # Both spellings: checks variously read YEVC (closure69/70_a,
    # closure_docs) and YEV_YEVC (closure70_b). Exporting only
    # one let the other fall back to whatever binary it found.
    env["YEVC"] = str(yevc)
    env["YEV_YEVC"] = str(yevc)

    results = [(name, run_one(name, argv, timeout,
                              {**env, **CHECK_ENV.get(name, {})}))
               for name, argv, timeout in selected]
    failed = [name for name, ok in results if not ok]
    print(f"run_checks: {len(results) - len(failed)}/"
          f"{len(results)} mandatory checks passed"
          + (f"; FAILED: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
