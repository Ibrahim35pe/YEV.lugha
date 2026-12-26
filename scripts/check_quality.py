#!/usr/bin/env python3
"""Quality-wave regression: compiler semantics, std edge cases,
self-hosting lexer/parser fixtures. Run after cargo build."""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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


YEVC = os.path.join(ROOT, "target", "debug", "yevc")


def build_run(src_text, expect_out=None, expect_exit=0):
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        src = os.path.join(td, "t.yev")
        out = os.path.join(td, "t")
        open(src, "w").write(src_text)
        r = subprocess.run([YEVC, "build", src, "-o", out],
                           capture_output=True, text=True)
        assert r.returncode == 0, f"build failed: {r.stdout}{r.stderr}\n{src_text}"
        r = subprocess.run([out], capture_output=True, text=True, timeout=20)
        assert r.returncode == expect_exit, \
            f"exit {r.returncode} != {expect_exit}: {r.stdout}{r.stderr}\n{src_text}"
        if expect_out is not None:
            assert r.stdout == expect_out, f"{r.stdout!r} != {expect_out!r}\n{src_text}"
        return r


def build_rejected(src_text, code):
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        src = os.path.join(td, "t.yev")
        open(src, "w").write(src_text)
        r = subprocess.run([YEVC, "check", src], capture_output=True, text=True)
        assert r.returncode != 0 and code in (r.stdout + r.stderr), \
            f"expected {code}: {r.stdout}{r.stderr}\n{src_text}"


def run_file(rel, expected_rel):
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        out = os.path.join(td, "bin")
        src = os.path.join(ROOT, rel)
        r = subprocess.run([YEVC, "build", src, "-o", out],
                           capture_output=True, text=True)
        assert r.returncode == 0, f"{rel}: {r.stdout}{r.stderr}"
        r = subprocess.run([out], capture_output=True, text=True, timeout=60)
        expected = open(os.path.join(ROOT, expected_rel)).read()
        assert r.returncode == 0 and r.stdout == expected, \
            f"{rel}: exit {r.returncode}\n{r.stdout!r}\n!=\n{expected!r}\n{r.stderr}"
    print(f"[ok] {rel}")


def main():
    # typed lowering: no annotations needed
    build_run('fn main() -> Int { let xs = ["a", "b"]; println(xs[0]); return 0; }', "a\n")
    build_run('fn main() -> Int { let x = if 1 < 2 { 42 } else { 7 }; println(x); return 0; }', "42\n")
    build_run('fn main() -> Int { let x = match 3 { 3 => 42, _ => 7 }; println(x); return 0; }', "42\n")
    build_run('fn main() -> Int { let xs = [[1,2],[3]]; println(xs[0][1]); return 0; }', "2\n")
    # single evaluation
    build_run(
        'fn get() -> List<Int> { println("get"); var xs: List<Int> = [1]; return xs; }'
        'fn main() -> Int { get().push(2); return 0; }', "get\n")
    # semantics: string order, NaN, float printing, checked shift
    build_run('fn main() -> Int { println("b" > "a"); println("abc" < "abd"); return 0; }',
              "true\ntrue\n")
    build_run('fn main() -> Int { let x: Float = 0.0/0.0; println(x == x); println(x != x);'
              ' println(x < 1.0); return 0; }', "false\ntrue\nfalse\n")
    build_run('fn main() -> Int { println(1.0/0.0); println(0.0/0.0); println(0.9999999); return 0; }',
              "inf\nNaN\n1\n")
    build_run('fn main() -> Int { println(1 << 64); return 0; }', expect_exit=101)
    build_run('fn main() -> Int { println(1 << -1); return 0; }', expect_exit=101)
    # ownership / trait / const / duplicates rejected
    build_rejected('fn main() -> Int { let xs: List<Int> = [1,2]; xs.clear(); return 0; }', "E104")
    build_rejected('const A: Int = B; const B: Int = A; fn main() -> Int { return A; }', "E")
    build_rejected('struct Node { next: Node, v: Int } fn main() -> Int { return 0; }', "E102")
    build_rejected('fn println(x: Int) -> Int { return x; } fn main() -> Int { return 0; }', "E")
    print("[ok] compiler semantics + rejections")

    run_file("tests/engines/std_edge.yev", "tests/engines/std_edge.expected")

    # self-hosting lexer/parser fixtures
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        for name in ["lexer", "parser"]:
            out = os.path.join(td, name)
            src = os.path.join(ROOT, "selfhost", f"{name}.yev")
            r = subprocess.run([YEVC, "build", src, "-o", out],
                               capture_output=True, text=True)
            assert r.returncode == 0, r.stdout + r.stderr
            inp = os.path.join(ROOT, "tests/engines/selfhost", f"{name}_input.txt")
            expected = open(os.path.join(
                ROOT, "tests/engines/selfhost", f"{name}_expected.txt")).read()
            r = subprocess.run([out, inp], capture_output=True, text=True, timeout=30)
            assert r.returncode == 0 and \
                " ".join(r.stdout.split()) == " ".join(expected.split()), \
                f"selfhost {name}: {r.stdout!r} != {expected!r} {r.stderr}"
            print(f"[ok] selfhost {name} fixture")

    print("QUALITY CHECK PASSED")


if __name__ == "__main__":
    main()
