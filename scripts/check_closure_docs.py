#!/usr/bin/env python3
"""Closure pass for documentation and examples.

Enumerates the documentation requirements of both spec documents
(main ch6.1 doc comments, ch18 engine documentation, ch20 general
rule, ch22 `yev doc`, ch27.1 quality criteria; mobile Documentation
Engine) and verifies, by extraction and execution:

- every one of the 162 std units has a generated reference page
  (docs/std/<unit>.md) and a runnable example
  (examples/std/<unit>.yev) — 162/162 since batch70-b closed the
  last 19; the pages are fresh (scripts/gen_std_docs.py --check);
- every ```yev block in docs/std/*.md and docs/guide/*.md compiles,
  runs, and prints exactly the ```output block that follows it;
- every pre-existing examples/*.yev compiles, and runs with its
  documented behaviour (argument examples print usage and exit 2;
  SQLite trial examples get the database path / mode arguments
  their headers document, in a scratch directory; the graphics
  demo saves its PPM);
- `yevc doc` carries /// and /** */ doc comments into the
  generated API documentation;
- stale-count/stale-row guards: README unit count and the
  SPEC_COVERAGE rows this pass corrected stay corrected;
- guide/std index links resolve to real files.

Compilation is parallel (4 workers); a full run takes a few
minutes because it really builds ~350 programs. (Batch70-d:
updated from the 118-unit era to 162 units; batch71-d: 143 ->
162 examples, documented-argument invocation for the SQLite
trials, YEVC honoured, compile timeouts reported as failures
instead of crashing the check.)
"""
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


# Honour YEVC when the runner sets it (scripts/run_checks.py
# does), so the suite tests exactly the compiler it built;
# otherwise prefer the release compiler, then debug, and only
# build (release, -j2) when neither exists.
_env_yevc = os.environ.get("YEVC", "")
YEVC = Path(_env_yevc) if _env_yevc else ROOT / "target" / "release" / "yevc"
if not _env_yevc and not YEVC.exists() and \
        (ROOT / "target" / "debug" / "yevc").exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
CHECKS = [0]
FAILURES = []


def check(cond, msg):
    CHECKS[0] += 1
    if not cond:
        FAILURES.append(msg)
        print("FAIL", msg)


def ensure_yevc():
    if YEVC.exists():
        return
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env.get("PATH", "")
    r = subprocess.run(["cargo", "build", "--release", "-j2"],
                       cwd=ROOT, env=env,
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-4000:], r.stderr[-4000:])
        sys.exit(1)


def extract_pairs(md_path):
    """(yev_source, expected_stdout) pairs from a markdown file."""
    text = md_path.read_text(encoding="utf-8")
    pairs = []
    blocks = re.findall(r"```(yev|output)\n(.*?)```", text, re.S)
    pending = None
    for kind, body in blocks:
        if kind == "yev":
            check(pending is None,
                  f"{md_path.name}: yev block without output block")
            pending = body
        else:
            check(pending is not None,
                  f"{md_path.name}: output block without yev block")
            if pending is not None:
                pairs.append((pending, body.rstrip("\n")))
            pending = None
    check(pending is None, f"{md_path.name}: trailing yev block")
    return pairs


def build_and_run(job):
    """job: (label, source_path, cwd, timeout[, args]).

    Returns a result tuple; a compile that times out is a
    reported failure, never an exception that kills the check
    and hides every other result (batch71-d)."""
    label, src, cwd, timeout = job[:4]
    args = job[4] if len(job) > 4 else []
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        exe = Path(td) / "prog"
        try:
            r = subprocess.run([str(YEVC), "build", str(src),
                                "-o", str(exe)],
                               capture_output=True, text=True,
                               timeout=300, cwd=ROOT)
        except subprocess.TimeoutExpired:
            return label, "compile-timeout", -1, "", ""
        if r.returncode != 0:
            return label, "compile", r.returncode, "", r.stdout + r.stderr
        try:
            r2 = subprocess.run([str(exe), *args],
                                capture_output=True, text=True,
                                errors="replace",
                                timeout=timeout, cwd=cwd or td)
            return label, "run", r2.returncode, r2.stdout, r2.stderr
        except subprocess.TimeoutExpired:
            return label, "timeout", -1, "", ""


def main():
    ensure_yevc()
    units = sorted(p.stem for p in (ROOT / "std").glob("*.yev"))

    # Freshness of the generated reference.
    r = subprocess.run([sys.executable, "scripts/gen_std_docs.py", "--check"],
                       cwd=ROOT, capture_output=True, text=True)
    check(r.returncode == 0, f"gen_std_docs --check: {r.stdout}{r.stderr}")

    # Every unit documented and every unit with a runnable
    # example (162/162); a unit without one fails here even if
    # its page says so — the no-example era ended at batch70-b.
    index = (ROOT / "docs/std/README.md").read_text(encoding="utf-8")
    with_example = 0
    for unit in units:
        page = ROOT / f"docs/std/{unit}.md"
        check(page.exists(), f"docs/std/{unit}.md missing")
        check(f"({unit}.md)" in index, f"std index lacks {unit}")
        if (ROOT / f"examples/std/{unit}.yev").exists():
            with_example += 1
        else:
            check(page.exists()
                  and "No runnable example yet" in
                  page.read_text(encoding="utf-8"),
                  f"{unit}: no example and page does not say so")
    check(len(units) == 162, f"expected 162 std units, found {len(units)}")
    check(with_example == len(units),
          f"expected all {len(units)} units with examples, "
          f"found {with_example}")

    # Guide chapters exist and index links resolve.
    guide = ROOT / "docs/guide"
    chapters = sorted(p.name for p in guide.glob("*.md"))
    check(len(chapters) == 14, f"guide files: {chapters}")
    for md in [guide / "README.md", ROOT / "docs/std/README.md"]:
        for target in re.findall(r"\]\(([^)#]+)\)",
                                 md.read_text(encoding="utf-8")):
            if target.startswith("http"):
                continue
            check((md.parent / target).resolve().exists(),
                  f"{md.name}: dead link {target}")

    # Extract every documented example and run it. The extracted
    # file sits beside its markdown so relative imports resolve
    # exactly as a reader copying the block would need.
    jobs = []
    expected = {}
    tmp_files = []
    for md in sorted((ROOT / "docs/std").glob("*.md")) + \
            sorted(guide.glob("*.md")):
        if md.name == "README.md":
            continue
        for i, (src, out) in enumerate(extract_pairs(md)):
            label = f"{md.parent.name}/{md.name}#{i}"
            tmp = md.parent / f".check_closure_docs_{md.stem}_{i}.yev"
            tmp.write_text(src, encoding="utf-8")
            tmp_files.append(tmp)
            # 120s floor: several documented examples are
            # compute-heavy and 30s timed them out under the
            # 4-worker parallel load (batch71-d).
            jobs.append((label, tmp, None, 120))
            expected[label] = out
    check(len(jobs) >= 162 + 25,
          f"expected >=187 documented examples "
          f"(162 std pages + 25 guide), found {len(jobs)}")

    # Pre-existing examples: compile all, run with documented
    # behaviour. Argument examples exit 2 with usage; gfx_demo
    # renders and saves a PPM (slow in a debug build); the log/test
    # catalog reads its snapshot relative to the repo root.
    usage_examples = {"http2.yev", "jpeg_decode.yev", "tls_echo.yev"}
    # SQLite trial examples whose headers document a database
    # path (and, for the foreign-connection helpers, a mode):
    # run bare they fail with "cannot write database file" /
    # "unknown mode" — an invocation bug in this check, not in
    # the examples (batch71-d). The path is relative so the
    # database lands in the job's scratch directory.
    documented_args = {
        "closure11_stage4.yev": ["trial.db"],
        "closure15_b.yev": ["trial.db"],
        "closure17_b.yev": ["trial.db"],
        "closure18_c.yev": ["trial.db"],
        "closure19_b.yev": ["trial.db"],
        "closure28_d.yev": ["trial.db"],
        "closure25_a.yev": ["trial.db", "info"],
    }
    # closure26_a_sqlite is check_closure26_a.py's foreign-
    # connection helper: its insert mode writes into table t,
    # which that harness creates first. Prepare the same
    # database here (absolute path, cleaned up below) instead
    # of running it against a bare scratch file, where it
    # correctly reports "no such table: t".
    helper_dir = Path(tempfile.mkdtemp(dir=_check_tmp_parent()))
    helper_db = helper_dir / "trial.db"
    conn = sqlite3.connect(helper_db)
    conn.execute("CREATE TABLE t (v TEXT)")
    conn.commit()
    conn.close()
    documented_args["closure26_a_sqlite.yev"] = [
        str(helper_db), "insert", "v1", "100"]
    example_jobs = []
    for ex in sorted((ROOT / "examples").glob("*.yev")):
        cwd = ROOT if ex.name == "log_test_catalog.yev" else None
        # closure29_c alone takes ~35s; 60s timed it out under
        # parallel load (batch70-d), so the floor is 180s.
        timeout = 180
        example_jobs.append((f"examples/{ex.name}", ex, cwd, timeout,
                             documented_args.get(ex.name, [])))

    try:
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(build_and_run, jobs + example_jobs))
    finally:
        for tmp in tmp_files:
            tmp.unlink(missing_ok=True)
        shutil.rmtree(helper_dir, ignore_errors=True)

    for label, kind, code, out, err in results:
        if label in expected:
            check(kind == "run" and code == 0,
                  f"{label}: {kind} exit {code}: {out[-300:]}{err[-300:]}")
            if kind == "run" and code == 0:
                check(out.rstrip("\n") == expected[label],
                      f"{label}: stdout {out.rstrip()!r} != "
                      f"documented {expected[label]!r}")
        elif Path(label).name in usage_examples:
            check(kind == "run" and code == 2,
                  f"{label}: expected usage exit 2, got {kind} {code}")
            check("usage" in out.lower() or "serve" in out.lower()
                  or len(out) > 0,
                  f"{label}: no usage output")
        elif Path(label).name == "gfx_demo.yev":
            check(kind == "run" and code == 0
                  and "saved yev-gfx-demo.ppm" in out,
                  f"{label}: {kind} {code} {out!r}")
        else:
            check(kind == "run" and code == 0,
                  f"{label}: {kind} exit {code}: {out[-300:]}{err[-300:]}")

    # yevc doc carries doc comments (spec ch6.1 + ch22).
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        src = Path(td) / "documented.yev"
        src.write_text(
            "/// Adds one to its argument.\n"
            "/// Second line of detail.\n"
            "fn inc(x: Int) -> Int { return x + 1; }\n"
            "/** A point in the plane. */\n"
            "@derive(Clone, Debug)\n"
            "struct Point { x: Int, y: Int }\n"
            "fn main() -> Int { return inc(41); }\n",
            encoding="utf-8")
        r = subprocess.run([str(YEVC), "doc", str(src)],
                           capture_output=True, text=True, cwd=ROOT)
        check(r.returncode == 0, f"yevc doc failed: {r.stderr}")
        check("Adds one to its argument." in r.stdout,
              "yevc doc dropped /// comment")
        check("Second line of detail." in r.stdout,
              "yevc doc dropped second /// line")
        check("A point in the plane." in r.stdout,
              "yevc doc dropped /** */ comment")
        check("fn inc(x: Int) -> Int" in r.stdout,
              "yevc doc lost the signature")

    # Stale-doc guards.
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    check(f"{len(units)} std units" in readme
          and f"{len(units)} units in `std/`" in readme,
          "README std unit count is stale")
    root_examples = len(list((ROOT / "examples").glob("*.yev")))
    std_examples = len(list((ROOT / "examples/std").glob("*.yev")))
    check(f"{root_examples + std_examples} runnable programs "
          f"({root_examples} at the root" in readme
          and f"{std_examples} standard-library examples" in readme,
          "README example counts are stale "
          f"({root_examples}+{std_examples})")
    guide13 = (ROOT / "docs/guide/13-standard-library.md").read_text(
        encoding="utf-8")
    check(f"{len(units)} units in `std/`" in guide13
          and f"All {std_examples} units have a runnable" in guide13,
          "library guide unit/example counts are stale")
    docs_index = (ROOT / "docs/README.md").read_text(encoding="utf-8")
    check(f"all {std_examples} with a runnable example" in docs_index
          and f"{root_examples + std_examples} examples in total"
          in docs_index,
          "docs/README.md unit/example counts are stale")
    # License named identically everywhere it is stated.
    check('license = "MIT"' in
          (ROOT / "Cargo.toml").read_text(encoding="utf-8"),
          "Cargo.toml license is not MIT")
    check((ROOT / "LICENSE").read_text(
        encoding="utf-8").startswith("MIT License"),
        "LICENSE is not the MIT text")
    check("[MIT License](LICENSE)" in readme,
          "README license line missing")
    contrib = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    check("[MIT License](LICENSE)" in contrib
          and "scripts/run_checks.py" in contrib
          and "check_*.py" not in contrib.replace(
              "`scripts/check_closure*.py`", ""),
          "CONTRIBUTING license/check-suite instructions are stale")
    check((ROOT / "docs/README.md").exists(),
          "docs/README.md current-vs-historical index missing")
    coverage = (ROOT / "docs/SPEC_COVERAGE.md").read_text(encoding="utf-8")
    for stale in ["لا حساسات/جهاز بمعنى الوثيقة",
                  "spawn/join/Channel؛ لا actors",
                  "لا سجل عام، ولا نشر فوق TLS",
                  "ملفات + `std/kv.yev`؛ لا محرك DB",
                  "SHA-256 في `std/hash.yev`؛ توقيع حزم بالتوازي",
                  "`std/media.yev`؛ لا device",
                  "لا plugins ولا sandbox",
                  "لا محرك ML",
                  "لا محرك سحابة",
                  "15 ملف `std/` أساسي",
                  "لا generic classes ولا `@derive` على فئة موروثة",
                  "النشر فوقه لا"]:
        check(stale not in coverage, f"SPEC_COVERAGE stale row: {stale}")
    check("docs/closure-docs.md" in coverage,
          "SPEC_COVERAGE lacks the docs-track update note")

    if FAILURES:
        print(f"check_closure_docs FAILED ({len(FAILURES)} failures, "
              f"{CHECKS[0]} checks)")
        return 1
    print(f"check_closure_docs PASSED ({CHECKS[0]} checks, "
          f"{len(units)} std units documented, {len(jobs)} documented "
          f"examples extracted+run, {len(example_jobs)} repo examples "
          f"compiled+run)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
