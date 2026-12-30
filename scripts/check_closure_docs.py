#!/usr/bin/env python3
"""Closure pass for documentation and examples.

Enumerates the documentation requirements of both spec documents
(main ch6.1 doc comments, ch18 engine documentation, ch20 general
rule, ch22 `yev doc`, ch27.1 quality criteria; mobile Documentation
Engine) and verifies, by extraction and execution:

- every std unit has a generated reference page (docs/std/<unit>.md)
  and a runnable example (examples/std/<unit>.yev), and the pages
  are fresh (scripts/gen_std_docs.py --check);
- every ```yev block in docs/std/*.md and docs/guide/*.md compiles,
  runs, and prints exactly the ```output block that follows it;
- every pre-existing examples/*.yev compiles, and runs with its
  documented behaviour (argument examples print usage and exit 2;
  the graphics demo saves its PPM);
- `yevc doc` carries /// and /** */ doc comments into the
  generated API documentation;
- stale-count/stale-row guards: README unit count and the
  SPEC_COVERAGE rows this pass corrected stay corrected;
- guide/std index links resolve to real files.

Compilation is parallel (4 workers); a full run takes a few
minutes because it really builds ~140 programs.
"""
import os
import re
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
    r = subprocess.run(["cargo", "build"], cwd=ROOT, env=env,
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
    """job: (label, source_path, cwd, timeout). Returns result tuple."""
    label, src, cwd, timeout = job
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        exe = Path(td) / "prog"
        r = subprocess.run([str(YEVC), "build", str(src), "-o", str(exe)],
                           capture_output=True, text=True, timeout=300,
                           cwd=ROOT)
        if r.returncode != 0:
            return label, "compile", r.returncode, "", r.stdout + r.stderr
        try:
            r2 = subprocess.run([str(exe)], capture_output=True, text=True,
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

    # Every unit documented with a runnable example.
    index = (ROOT / "docs/std/README.md").read_text(encoding="utf-8")
    for unit in units:
        check((ROOT / f"docs/std/{unit}.md").exists(),
              f"docs/std/{unit}.md missing")
        check((ROOT / f"examples/std/{unit}.yev").exists(),
              f"examples/std/{unit}.yev missing")
        check(f"({unit}.md)" in index, f"std index lacks {unit}")
    # Unit count is derived, not hardcoded: every std unit must
    # have exactly one generated reference page (README/STATUS
    # are the two non-unit pages), so adding a unit without its
    # page (or leaving a stale page) fails here.
    unit_pages = [p for p in (ROOT / "docs/std").glob("*.md")
                  if p.name not in ("README.md", "STATUS.md")]
    check(len(unit_pages) == len(units),
          f"std units {len(units)} != reference pages "
          f"{len(unit_pages)}")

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
            jobs.append((label, tmp, None, 30))
            expected[label] = out
    check(len(jobs) >= len(units) + 13,
          f"expected >={len(units) + 13} documented examples, "
          f"found {len(jobs)}")

    # Pre-existing examples: compile all, run with documented
    # behaviour. Argument examples exit 2 with usage; gfx_demo
    # renders and saves a PPM (slow in a debug build); the log/test
    # catalog reads its snapshot relative to the repo root.
    usage_examples = {"http2.yev", "jpeg_decode.yev", "tls_echo.yev",
                      # driver examples for their own check scripts
                      # (check_closure25_a.py / check_closure26_a.py):
                      # with no arguments they print usage, exit 2.
                      "closure25_a.yev", "closure26_a_sqlite.yev"}
    example_jobs = []
    for ex in sorted((ROOT / "examples").glob("*.yev")):
        cwd = ROOT if ex.name == "log_test_catalog.yev" else None
        # gfx_demo renders a PPM; closure29_c writes and lazily
        # re-reads a 20,000-row database (~22s alone) and
        # closure28_d runs a 2,000-row recursive CTE through
        # triggers (~31s alone); both exceed 60s under the 4
        # parallel workers. They get the long timeout; their
        # assertions are unchanged.
        timeout = 180 if ex.name in ("gfx_demo.yev",
                                     "closure28_d.yev",
                                     "closure29_c.yev") else 60
        example_jobs.append((f"examples/{ex.name}", ex, cwd, timeout))

    try:
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(build_and_run, jobs + example_jobs))
    finally:
        for tmp in tmp_files:
            tmp.unlink(missing_ok=True)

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
