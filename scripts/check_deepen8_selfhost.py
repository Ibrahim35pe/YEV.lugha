#!/usr/bin/env python3
"""Self-host wave 8 track 2 check: async/await execution in
the YEV-written parser/checker/compiler, differentially
against Stage 0 (docs/deepen8-selfhost.md).

Scope chosen by inspection: async/await complete (free and
generic functions, specification form, methods, associated
functions, trait declarations/implementations, class methods
including inherited, async closures, async fn types and
function values, Task<T>, await, join, plain spawn) running
on real OS threads; actors remain a clear compiler subset
rejection.

Valid programs: byte-identical stdout/stderr/exit through
Stage 0 and the self compiler, accepted by self checker and
parser, plus a concurrency timing proof (two 300 ms tasks
finish well under the sequential bound in both). Invalid
programs: rejected by Stage 0, self checker (frozen code)
and self compiler. Subset: actors, lazy generators,
CancelToken/cancellation, channels/select, Float, type
aliases, defer/guard and default/named arguments (the last
two pre-existing for all functions) are accepted by Stage 0
and rejected clearly by the self tools. Named gaps asserted
as such: ownership (await/join twice, moved task) is checker
territory, so the self compiler alone accepts while Stage 0
and the self checker reject; a field default containing
await in a never-instantiated class is likewise only caught
by Stage 0/checker. Stage 0 defects asserted as such, not
copied: panic/exit/overflow inside a task hangs Stage 0's
join, and an unjoined task delays/loses main's exit; the
self compiler exits the whole process promptly with the
right code. Byte-identical fixed point; gen-2 compiler
compiles and runs an async program.

Run:  python3 scripts/check_deepen8_selfhost.py
Env:  YEVC=/path/to/yevc  SKIP_FIXED_POINT=1
"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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


YEVC = Path(os.environ.get("YEVC", ROOT / "target/debug/yevc"))
FAILURES = []
CHECKS = 0


def check(name, cond, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"ok {CHECKS} - {name}")
    else:
        print(f"FAIL {CHECKS} - {name} {detail}")
        FAILURES.append(name)


def run(cmd, timeout=120):
    try:
        r = subprocess.run([str(c) for c in cmd],
                           capture_output=True, text=True,
                           timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode() if isinstance(e.stdout, bytes) \
            else (e.stdout or "")
        err = e.stderr.decode() if isinstance(e.stderr, bytes) \
            else (e.stderr or "")
        return "timeout", out, err


class Harness:
    def __init__(self, tmp):
        self.tmp = Path(tmp)
        self.n = 0
        self.tools = {}
        for tool in ("parser", "checker", "compiler"):
            out = self.tmp / tool
            rc, _, err = run([YEVC, "build",
                              ROOT / f"selfhost/{tool}.yev",
                              "-o", out])
            if rc != 0:
                print(f"cannot build selfhost/{tool}.yev:\n{err}")
                sys.exit(1)
            self.tools[tool] = out

    def src(self, text):
        self.n += 1
        path = self.tmp / f"case{self.n}.yev"
        path.write_text(text)
        return path

    def build_self(self, path):
        asm = self.tmp / f"case{self.n}.s"
        rc, _, err = run([self.tools["compiler"], path, asm])
        if rc != 0:
            return None, err
        exe = self.tmp / f"case{self.n}_self"
        rc, _, err = run(["cc", "-nostdlib", "-static", asm,
                          "-o", exe])
        if rc != 0:
            return None, err
        return exe, ""

    def valid(self, name, text, expected_out):
        path = self.src(text)
        rc, out, err = run([self.tools["parser"], path,
                            "--compact"])
        check(f"{name}: parser accepts", rc == 0,
              err.strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker accepts", rc == 0,
              (out + err).strip()[:300])
        exe0 = self.tmp / f"case{self.n}_stage0"
        rc, _, err = run([YEVC, "build", path, "-o", exe0])
        check(f"{name}: stage0 builds", rc == 0,
              err.strip()[:300])
        if rc != 0:
            return
        rc0, out0, err0 = run([exe0], timeout=15)
        exe1, err = self.build_self(path)
        check(f"{name}: self compiler builds+links",
              exe1 is not None, err.strip()[:300])
        if exe1 is None:
            return
        rc1, out1, err1 = run([exe1], timeout=15)
        check(f"{name}: stdout expected", out1 == expected_out,
              f"got {out1!r} want {expected_out!r}")
        check(f"{name}: identical to stage0",
              (out1, err1, rc1) == (out0, err0, rc0),
              f"self {(out1, err1, rc1)!r} "
              f"stage0 {(out0, err0, rc0)!r}")

    def concurrent(self, name, text, expected_out, bound_s):
        # Two sleeping tasks must overlap: elapsed wall time
        # for the self-compiled program stays well under the
        # sequential bound (proof of real threads, not eager
        # or synchronous execution).
        path = self.src(text)
        exe1, err = self.build_self(path)
        check(f"{name}: self compiler builds+links",
              exe1 is not None, err.strip()[:300])
        if exe1 is None:
            return
        t0 = time.monotonic()
        rc1, out1, err1 = run([exe1], timeout=15)
        elapsed = time.monotonic() - t0
        check(f"{name}: stdout expected",
              (rc1, out1) == (0, expected_out),
              f"rc={rc1} out={out1!r} err={err1!r}")
        check(f"{name}: tasks overlap ({elapsed:.2f}s "
              f"< {bound_s}s)", elapsed < bound_s)

    def invalid(self, name, text, code=None):
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 rejects", rc != 0,
              (out + err).strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        ok = rc != 0 and (code is None or code in err)
        check(f"{name}: self checker rejects"
              + (f" {code}" if code else ""), ok,
              (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler rejects", rc != 0,
              err.strip()[:200])

    def subset(self, name, text, needle):
        # Stage 0 and self checker accept; self compiler
        # subset-rejects clearly.
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 accepts (subset limit)",
              rc == 0, (out + err).strip()[:300])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker accepts (subset limit)",
              rc == 0, (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler subset-rejects",
              rc != 0 and needle in err, err.strip()[:300])

    def subset_all(self, name, text):
        # Stage 0 accepts; self checker and self compiler
        # both reject clearly (feature outside the self-host
        # subset in both tools).
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 accepts (subset limit)",
              rc == 0, (out + err).strip()[:300])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker rejects (subset limit)",
              rc != 0, (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler rejects (subset limit)",
              rc != 0, err.strip()[:300])

    def gap(self, name, text):
        # Named gap: Stage 0 and self checker reject; the
        # self compiler alone accepts (ownership is checker
        # territory; defaults compile at literal sites only).
        path = self.src(text)
        rc, out, err = run([YEVC, "check", path])
        check(f"{name}: stage0 rejects (named gap)", rc != 0,
              (out + err).strip()[:200])
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker rejects (named gap)",
              rc != 0, (out + err).strip()[:300])
        rc, _, err = run([self.tools["compiler"], path,
                          self.tmp / f"case{self.n}.s"])
        check(f"{name}: self compiler accepts (named gap)",
              rc == 0, err.strip()[:200])

    def stage0_defect(self, name, text, want_rc, want_out,
                      want_err=""):
        # Named Stage 0 defect, not copied: Stage 0 hangs in
        # join or loses the exit code; the self compiler
        # exits promptly with the correct code/output.
        path = self.src(text)
        exe0 = self.tmp / f"case{self.n}_stage0"
        rc, out, err = run([YEVC, "build", path, "-o", exe0])
        check(f"{name}: stage0 builds (defect)", rc == 0,
              (out + err).strip()[:200])
        if rc == 0:
            rc0, out0, err0 = run([exe0], timeout=3)
            check(f"{name}: stage0 hangs/loses exit (defect)",
                  (rc0, out0, err0) != (want_rc, want_out,
                                         want_err),
                  f"stage0 {(rc0, out0, err0)!r}")
        rc, out, err = run([self.tools["checker"], path])
        check(f"{name}: self checker accepts (defect)",
              rc == 0, (out + err).strip()[:300])
        exe1, err = self.build_self(path)
        check(f"{name}: self compiler builds+links (defect)",
              exe1 is not None, err.strip()[:300])
        if exe1 is None:
            return
        rc1, out1, err1 = run([exe1], timeout=5)
        check(f"{name}: self exits correctly (defect)",
              (rc1, out1, err1) == (want_rc, want_out,
                                     want_err),
              f"self {(rc1, out1, err1)!r}")


def main():
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as tmp:
        h = Harness(tmp)

        # ---- parser S-expression forms ----
        path = h.src(
            "async fn f(x: Int) -> Int { return await g(x); }\n"
            "fn g(x: Int) async -> Int { return x; }\n"
            "trait T { async fn fetch(self: Self) -> Int; "
            "fn other(self: Self) async -> Int; }\n"
            "struct H { f: async fn(Int) -> Int }\n"
            "fn main() -> Int { let c = async |x: Int| -> Int "
            "{ return x; }; return 0; }\n")
        rc, out, err = run([h.tools["parser"], path,
                            "--compact"])
        for frag in ("(async-fn f", "(async-fn g",
                     "(async-method fetch",
                     "(async-method other",
                     "(async-fn-type", "(async-closure",
                     "(await"):
            check(f"parser form {frag}", rc == 0 and frag in out,
                  (out + err).strip()[:300])

        # ---- valid ----
        h.valid("basic-await",
                "async fn f(x: Int) -> Int { return x + 1; } "
                "async fn main() -> Int { "
                "println(await f(41)); return 0; }", "42\n")
        h.valid("plain-main-join",
                "async fn f() -> Int { return 7; } "
                "fn main() -> Int { println(f().join()); "
                "return 0; }", "7\n")
        h.valid("spec-form",
                "fn f(x: Int) async -> Int { return x * 2; } "
                "async fn main() -> Int { "
                "println(await f(3)); return 0; }", "6\n")
        h.valid("unit-and-identity",
                "async fn u() -> Unit { println(1); } "
                "async fn main() -> Int { await u(); "
                "println(await 7); return 0; }", "1\n7\n")
        h.valid("await-exprs",
                "async fn f() -> String { return \"abc\"; } "
                "async fn g() -> Int { return 5; } "
                "async fn main() -> Int { "
                "println((await f()).len()); "
                "println(await g() + 1); "
                "println(-await g()); return 0; }",
                "3\n6\n-5\n")
        h.valid("arg-eval-order",
                "fn side(x: Int) -> Int { println(x); "
                "return x; } "
                "async fn add(a: Int, b: Int) -> Int { "
                "return a + b; } "
                "async fn main() -> Int { "
                "println(await add(side(1), side(2))); "
                "return 0; }", "1\n2\n3\n")
        h.valid("many-args",
                "async fn f(a: Int, b: Int, c: Int, d: Int, "
                "e: Int, g: Int, h: Int, i: Int) -> Int { "
                "return a + b + c + d + e + g + h + i; } "
                "async fn main() -> Int { "
                "println(await f(1, 2, 3, 4, 5, 6, 7, 8)); "
                "return 0; }", "36\n")
        h.valid("generic-async",
                "async fn id<T>(x: T) -> T { return x; } "
                "async fn main() -> Int { "
                "println(await id(9)); "
                "println(await id(\"hi\")); "
                "println(await id::<Int>(3)); return 0; }",
                "9\nhi\n3\n")
        h.valid("spec-generic",
                "fn id<T>(x: T) async -> T { return x; } "
                "async fn main() -> Int { "
                "println(await id(4)); return 0; }", "4\n")
        h.valid("async-recursion",
                "async fn fib(n: Int) -> Int { "
                "if n < 2 { return n; } "
                "let a = fib(n - 1); let b = fib(n - 2); "
                "return await a + await b; } "
                "async fn main() -> Int { "
                "println(await fib(10)); return 0; }", "55\n")
        h.valid("method-and-assoc",
                "struct S { v: Int } impl S { "
                "async fn get(self: Self) -> Int { "
                "return self.v; } "
                "async fn make(x: Int) -> Self { "
                "return S { v: x }; } } "
                "async fn main() -> Int { "
                "let s = await S::make(5); "
                "println(await s.get()); return 0; }", "5\n")
        h.valid("trait-bound",
                "trait Fetcher { async fn fetch(self: Self) "
                "-> Int; } struct S { v: Int } "
                "impl Fetcher for S { "
                "async fn fetch(self: Self) -> Int { "
                "return self.v; } } "
                "async fn via<T: Fetcher>(s: T) -> Int { "
                "return await s.fetch(); } "
                "async fn main() -> Int { "
                "println(await via(S { v: 4 })); return 0; }",
                "4\n")
        h.valid("trait-spec-form",
                "trait F { fn fetch(self: Self) async -> Int; } "
                "struct S { v: Int } impl F for S { "
                "fn fetch(self: Self) async -> Int { "
                "return self.v; } } "
                "async fn main() -> Int { "
                "println(await S { v: 2 }.fetch()); "
                "return 0; }", "2\n")
        h.valid("class-inherited",
                "class A { pub v: Int, "
                "pub async fn get(self: Self) -> Int { "
                "return self.v; } } "
                "class B extends A { } "
                "async fn main() -> Int { "
                "let b = B { v: 6 }; "
                "println(await b.get()); return 0; }", "6\n")
        h.valid("class-spec-form",
                "class C { pub v: Int, "
                "pub fn get(self: Self) async -> Int { "
                "return self.v; } } "
                "async fn main() -> Int { "
                "println(await C { v: 9 }.get()); "
                "return 0; }", "9\n")
        h.valid("generic-owner",
                "struct Box<T> { v: T } impl Box { "
                "async fn get(self: Self) -> T { "
                "return self.v; } "
                "async fn make(v: T) -> Self { "
                "return Box { v: v }; } } "
                "async fn main() -> Int { "
                "let b = await Box::make(6); "
                "println(await b.get()); return 0; }", "6\n")
        h.valid("impl-int-async",
                "impl Int { async fn dbl(self: Self) -> Int { "
                "return self * 2; } } "
                "async fn main() -> Int { "
                "println(await 21.dbl()); return 0; }", "42\n")
        h.valid("async-closure",
                "async fn main() -> Int { "
                "let f = async |x: Int| -> Int { "
                "return x * 2; }; "
                "println(await f(21)); return 0; }", "42\n")
        h.valid("async-closure-expr-body",
                "fn main() -> Int { "
                "let f = async |x: Int| -> Int x + 1; "
                "println(f(1).join()); return 0; }", "2\n")
        h.valid("closure-capture-var",
                "fn main() -> Int { var n = 10; "
                "let f = async || -> Int { n = n + 1; "
                "return n; }; "
                "println(f().join()); println(f().join()); "
                "println(n); return 0; }", "11\n12\n10\n")
        h.valid("nested-async-closure",
                "async fn f() -> Int { return 2; } "
                "async fn main() -> Int { "
                "let g = async || -> Int { "
                "return await f() + 1; }; "
                "println(await g()); return 0; }", "3\n")
        h.valid("async-fn-value",
                "async fn inc(x: Int) -> Int { return x + 1; } "
                "async fn main() -> Int { "
                "let f: async fn(Int) -> Int = inc; "
                "println(await f(1)); return 0; }", "2\n")
        h.valid("async-fn-field",
                "struct H { f: async fn(Int) -> Int } "
                "async fn inc(x: Int) -> Int { return x + 1; } "
                "async fn main() -> Int { "
                "let h = H { f: inc }; "
                "println(await h.f(1)); return 0; }", "2\n")
        h.valid("async-fn-param-return",
                "async fn inc(x: Int) -> Int { return x + 1; } "
                "fn pick() -> async fn(Int) -> Int { "
                "return inc; } "
                "async fn apply(f: async fn(Int) -> Int, "
                "x: Int) -> Int { return await f(x); } "
                "async fn main() -> Int { "
                "println(await apply(pick(), 1)); return 0; }",
                "2\n")
        h.valid("spawn-plain",
                "fn main() -> Int { "
                "let t = spawn(|| -> Int { return 7; }); "
                "println(t.join()); return 0; }", "7\n")
        h.valid("await-spawn",
                "async fn main() -> Int { "
                "println(await spawn(|| -> Int { return 3; })); "
                "return 0; }", "3\n")
        h.valid("spawn-fn-var",
                "fn five() -> Int { return 5; } "
                "fn main() -> Int { "
                "let f: fn() -> Int = five; "
                "println(spawn(f).join()); return 0; }", "5\n")
        h.valid("list-of-tasks",
                "fn main() -> Int { "
                "var xs: List<Task<Int>> = []; var i = 0; "
                "while i < 50 { let n = i; "
                "xs.push(spawn(|| -> Int { return n; })); "
                "i = i + 1; } var sum = 0; "
                "for t in xs { sum = sum + t.join(); } "
                "println(sum); return 0; }", "1225\n")
        h.valid("struct-task-field",
                "struct H { t: Task<Int> } "
                "async fn f() -> Int { return 4; } "
                "fn main() -> Int { let h = H { t: f() }; "
                "println(h.t.join()); return 0; }", "4\n")
        h.valid("option-task",
                "async fn f() -> Int { return 8; } "
                "fn main() -> Int { "
                "let o: Option<Task<Int>> = Option::Some(f()); "
                "match o { Some(t) => { println(t.join()); }, "
                "None => { println(0); } }; return 0; }",
                "8\n")
        h.valid("match-task",
                "async fn f() -> Int { return 8; } "
                "fn main() -> Int { "
                "match f() { t => { println(t.join()); } }; "
                "return 0; }", "8\n")
        h.valid("if-let-task",
                "async fn f() -> Int { return 8; } "
                "fn main() -> Int { "
                "let o: Option<Task<Int>> = Option::Some(f()); "
                "if let Some(t) = o { println(t.join()); } "
                "return 0; }", "8\n")
        h.valid("double-await",
                "async fn inner() -> Int { return 2; } "
                "async fn outer() -> Task<Int> { "
                "return inner(); } "
                "async fn main() -> Int { "
                "println(await await outer()); return 0; }",
                "2\n")
        h.valid("fstring-await",
                "async fn f() -> Int { return 3; } "
                "async fn main() -> Int { "
                "println(f\"v={await f()}\"); return 0; }",
                "v=3\n")
        h.valid("field-default-async",
                "async fn f() -> Int { return 3; } "
                "class C { pub t: Task<Int> = f() } "
                "fn main() -> Int { let c = C {}; "
                "println(c.t.join()); return 0; }", "3\n")
        h.valid("impl-task-extra",
                "impl Task { fn hi(self: &Self) -> Int { "
                "return 9; } } "
                "async fn f() -> Int { return 1; } "
                "fn main() -> Int { let t = f(); "
                "println(t.hi()); "
                "println(t.join()); return 0; }", "9\n1\n")
        # Stage 0 defect (not copied): an associated function
        # in `impl Task` passes `yevc check` but fails to link
        # (undefined label); self checker/compiler run it.
        path = h.src(
            "impl Task { fn answer() -> Int { return 42; } } "
            "fn main() -> Int { println(Task::answer()); "
            "return 0; }")
        rc, out, err = run([YEVC, "build", path, "-o",
                            Path(tmp) / "task_assoc_stage0"])
        check("impl-task-assoc: stage0 fails to link (defect)",
              rc != 0, (out + err).strip()[:200])
        rc, out, err = run([h.tools["checker"], path])
        check("impl-task-assoc: self checker accepts (defect)",
              rc == 0, (out + err).strip()[:300])
        exe1, err = h.build_self(path)
        rc1, out1, err1 = run([exe1], timeout=15) \
            if exe1 is not None else (-1, "", err)
        check("impl-task-assoc: self runs (defect)",
              (rc1, out1) == (0, "42\n"),
              f"rc={rc1} out={out1!r} err={err1!r}")
        h.valid("alloc-stress",
                "async fn work(n: Int) -> Int { "
                "var xs: List<Int> = []; var i = 0; "
                "while i < 2000 { xs.push(i + n); i = i + 1; } "
                "var s = \"\"; i = 0; "
                "while i < 200 { s = s + \"x\"; i = i + 1; } "
                "return xs[1999] + s.len(); } "
                "fn main() -> Int { "
                "var ts: List<Task<Int>> = []; var i = 0; "
                "while i < 20 { ts.push(work(i)); i = i + 1; } "
                "var sum = 0; "
                "for t in ts { sum = sum + t.join(); } "
                "println(sum); return 0; }", "44170\n")
        h.valid("generator-in-async",
                "generator fn nums() -> Int { yield 1; "
                "yield 2; } "
                "async fn main() -> Int { let xs = nums(); "
                "println(xs[0] + xs[1]); return 0; }", "3\n")
        h.valid("main-called",
                "async fn main() -> Int { println(1); "
                "return 0; } "
                "async fn other() -> Int { "
                "return await main(); }", "1\n")
        h.concurrent("concurrent-sleep",
                     "async fn f() -> Int { sleep_ms(300); "
                     "return 1; } "
                     "fn main() -> Int { let a = f(); "
                     "let b = f(); "
                     "println(a.join() + b.join()); "
                     "return 0; }", "2\n", 0.55)

        # ---- invalid ----
        h.invalid("await-plain",
                  "fn main() -> Int { println(await 1); "
                  "return 0; }", "E204")
        h.invalid("await-plain-closure",
                  "async fn f() -> Int { "
                  "let g = || -> Int { return await 1; }; "
                  "return g(); } "
                  "fn main() -> Int { return f().join(); }",
                  "E204")
        h.invalid("await-generator",
                  "generator fn g() -> Int { yield await 1; } "
                  "fn main() -> Int { return 0; }", "E204")
        h.invalid("await-field-default",
                  "async fn f() -> Int { return 1; } "
                  "class C { pub x: Int = await f() } "
                  "fn main() -> Int { let c = C {}; "
                  "println(c.x); return 0; }", "E204")
        h.invalid("borrowed-param",
                  "async fn f(x: &Int) -> Int { return x; } "
                  "fn main() -> Int { return 0; }", "E203")
        h.invalid("borrowed-self",
                  "struct S { v: Int } impl S { "
                  "async fn get(self: &Self) -> Int { "
                  "return self.v; } } "
                  "fn main() -> Int { return 0; }", "E203")
        h.invalid("borrowed-closure-param",
                  "fn main() -> Int { "
                  "let f = async |x: &Int| -> Int { return x; }; "
                  "return 0; }", "E203")
        h.invalid("borrowed-fn-type",
                  "fn main() -> Int { "
                  "let f: async fn(&Int) -> Int = "
                  "async |x: Int| -> Int { return x; }; "
                  "return 0; }", "E203")
        h.invalid("capture-borrowed-async",
                  "struct S { v: Int } impl S { "
                  "fn m(self: &Self) -> Int { "
                  "let f = async || -> Int { "
                  "return self.v; }; return f().join(); } } "
                  "fn main() -> Int { return S { v: 1 }.m(); }",
                  "E203")
        h.invalid("capture-borrowed-plain",
                  "struct S { v: Int } impl S { "
                  "fn make(self: &Self) -> fn() -> Int { "
                  "return || -> Int { return self.v; }; } } "
                  "fn main() -> Int { return 0; }", "E203")
        h.invalid("contract-on-async",
                  "async fn f(x: Int) -> Int requires x > 0 { "
                  "return x; } fn main() -> Int { return 0; }",
                  "E002")
        h.invalid("async-generator",
                  "async generator fn g() -> Int { yield 1; } "
                  "fn main() -> Int { return 0; }", "E002")
        h.invalid("generator-async",
                  "generator async fn g() -> Int { yield 1; } "
                  "fn main() -> Int { return 0; }", "E002")
        h.invalid("duplicate-async",
                  "async fn f() async -> Int { return 1; } "
                  "fn main() -> Int { return 0; }", "E002")
        h.invalid("trait-mismatch-async-plain",
                  "trait F { async fn fetch(self: Self) "
                  "-> Int; } struct S { v: Int } "
                  "impl F for S { fn fetch(self: Self) "
                  "-> Task<Int> { return spawn(|| -> Int { "
                  "return 1; }); } } "
                  "fn main() -> Int { return 0; }", "E102")
        h.invalid("trait-mismatch-plain-async",
                  "trait F { fn fetch(self: Self) "
                  "-> Task<Int>; } struct S { v: Int } "
                  "impl F for S { async fn fetch(self: Self) "
                  "-> Int { return 1; } } "
                  "fn main() -> Int { return 0; }", "E102")
        h.invalid("abstract-async",
                  "abstract class A { "
                  "pub abstract async fn get(self: Self) "
                  "-> Int; } fn main() -> Int { return 0; }",
                  "E102")
        h.invalid("async-override",
                  "class A { pub fn get(self: &Self) -> Int { "
                  "return 1; } } class B extends A { "
                  "pub override async fn get(self: Self) "
                  "-> Int { return 2; } } "
                  "fn main() -> Int { return 0; }", "E102")
        h.invalid("plain-over-async",
                  "class A { pub async fn get(self: Self) "
                  "-> Int { return 1; } } "
                  "class B extends A { "
                  "pub override fn get(self: &Self) -> Int { "
                  "return 2; } } "
                  "fn main() -> Int { return 0; }", "E102")
        h.invalid("super-async",
                  "class A { pub v: Int, "
                  "pub async fn get(self: Self) -> Int { "
                  "return self.v; } } class B extends A { "
                  "pub async fn get2(self: Self) -> Int { "
                  "return await super.get(); } } "
                  "fn main() -> Int { return 0; }", "E104")
        h.invalid("fn-type-mismatch-1",
                  "async fn f(x: Int) -> Int { return x; } "
                  "fn main() -> Int { "
                  "let g: fn(Int) -> Int = f; return 0; }",
                  "E102")
        h.invalid("fn-type-mismatch-2",
                  "fn f(x: Int) -> Int { return x; } "
                  "fn main() -> Int { "
                  "let g: async fn(Int) -> Int = f; "
                  "return 0; }", "E102")
        h.invalid("spawn-async-closure",
                  "fn main() -> Int { "
                  "let t = spawn(async || -> Int { "
                  "return 1; }); return t.join(); }", "E102")
        h.invalid("spawn-bare-name",
                  "fn five() -> Int { return 5; } "
                  "fn main() -> Int { "
                  "return spawn(five).join(); }", "E101")
        h.invalid("spawn-with-params",
                  "fn main() -> Int { "
                  "let t = spawn(|x: Int| -> Int { "
                  "return x; }); return 0; }", "E102")
        h.invalid("join-with-arg",
                  "async fn f() -> Int { return 1; } "
                  "fn main() -> Int { return f().join(1); }",
                  "E102")
        h.invalid("task-unknown-method",
                  "async fn f() -> Int { return 1; } "
                  "fn main() -> Int { let t = f(); "
                  "println(t.is_done()); return 0; }", "E101")
        h.invalid("print-task",
                  "async fn f() -> Int { return 1; } "
                  "fn main() -> Int { println(f()); "
                  "return 0; }", "E102")
        h.invalid("task-equality",
                  "async fn f() -> Int { return 1; } "
                  "fn main() -> Int { println(f() == f()); "
                  "return 0; }", "E102")
        h.invalid("await-borrow",
                  "async fn f() -> Int { return 1; } "
                  "async fn main() -> Int { let t = f(); "
                  "println(await &t); return 0; }", "E202")
        h.invalid("join-borrow",
                  "async fn f() -> Int { return 1; } "
                  "fn main() -> Int { let t = f(); "
                  "println((&t).join()); return 0; }", "E202")
        h.invalid("task-two-args",
                  "fn main() -> Int { "
                  "let t: Task<Int, Int> = "
                  "spawn(|| -> Int { return 1; }); "
                  "return 0; }", "E101")
        h.invalid("task-no-arg",
                  "fn main() -> Int { let t: Task = "
                  "spawn(|| -> Int { return 1; }); "
                  "return 0; }", "E101")
        h.invalid("wrong-arg-type",
                  "async fn f(x: Int) -> Int { return x; } "
                  "async fn main() -> Int { "
                  "println(await f(\"s\")); return 0; }",
                  "E102")
        h.invalid("task-as-int",
                  "async fn f() -> Int { return 1; } "
                  "fn main() -> Int { let x: Int = f(); "
                  "println(x); return 0; }", "E102")
        h.invalid("duplicate-async-fn",
                  "async fn f() -> Int { return 1; } "
                  "async fn f() -> Int { return 2; } "
                  "fn main() -> Int { return 0; }", "E101")
        h.invalid("unknown-async-fn",
                  "async fn main() -> Int { "
                  "println(await nope()); return 0; }", "E101")
        h.invalid("await-as-ident",
                  "fn main() -> Int { let await = 1; "
                  "return await; }", "E002")
        h.invalid("assoc-as-value",
                  "struct S { v: Int } impl S { "
                  "async fn make(x: Int) -> Int { return x; } } "
                  "fn main() -> Int { "
                  "let f: async fn(Int) -> Int = S::make; "
                  "return 0; }", "E102")
        h.invalid("method-as-value",
                  "struct S { v: Int } impl S { "
                  "async fn get(self: Self) -> Int { "
                  "return self.v; } } "
                  "fn main() -> Int { "
                  "let f: async fn(S) -> Int = S::get; "
                  "return 0; }", "E102")
        h.invalid("impl-task-join-redefine",
                  "impl Task { fn join(self: Self) -> Int { "
                  "return 9; } } fn main() -> Int { return 0; }",
                  "E101")
        h.invalid("async-actor-handler",
                  "actor C { count: Int, "
                  "async fn get(self: &Self) -> Int { "
                  "return self.count; } } "
                  "fn main() -> Int { return 0; }", "E002")
        h.invalid("generic-async-as-value",
                  "async fn id<T>(x: T) -> T { return x; } "
                  "fn main() -> Int { let f = id; return 0; }",
                  "E102")
        h.invalid("await-method-chain",
                  "async fn f() -> String { return \"abc\"; } "
                  "async fn main() -> Int { "
                  "println(await f().len()); return 0; }",
                  "E101")

        # ---- subset ----
        # Wave 9 made actors valid; this was the wave-8
        # subset case, now asserted as a valid program.
        h.valid("actor",
                "actor Counter { count: Int, "
                "fn inc(self: &mut Self, by: Int) -> Unit { "
                "self.count += by; } "
                "fn get(self: &Self) -> Int { "
                "return self.count; } } "
                "fn main() -> Int { "
                "let (counter, done) = Counter::spawn(16, 0); "
                "counter.inc(2); println(counter.get()); "
                "println(counter.stop()); "
                "println(done.join().count); return 0; }",
                "2\ntrue\n2\n")
        h.valid("lazy-generator-wave10",
                 "lazy generator fn naturals() -> Int { "
                 "var i = 0; loop { yield i; i += 1; } } "
                 "fn main() -> Int { "
                 "println(naturals().take(3)[2]); return 0; }",
                 "2\n")
        h.valid("cancel-token-wave10",
                 "fn main() -> Int { "
                 "let token = cancel_token(); "
                 "let t = spawn_cancellable(token, "
                 "|| -> Int { return 1; }); t.join(); "
                 "println(1); return 0; }", "1\n")
        h.valid("channel-wave10",
                 "async fn prod(ch: Channel<Int>) -> Unit { "
                 "ch.send(1); } "
                 "fn main() -> Int { "
                 "let ch: Channel<Int> = channel(1); "
                 "let t = prod(ch); "
                 "match ch.recv() { Some(v) => println(v), "
                 "None => println(0) }; t.join(); return 0; }",
                 "1\n")
        h.valid("float-async-wave11",
                 "async fn f() -> Float { return 1.5; } "
                 "fn main() -> Int { println(f().join()); "
                 "return 0; }", "1.5\n")
        h.valid("task-alias-wave10",
                 "type T = Task<Int>; "
                 "async fn f() -> Int { return 1; } "
                 "fn main() -> Int { let t: T = f(); "
                 "println(t.join()); return 0; }", "1\n")
        h.valid("defer-in-async-wave10",
                     "async fn f() -> Int { defer println(9); "
                     "return 1; } "
                     "async fn main() -> Int { "
                     "println(await f()); return 0; }",
                     "9\n1\n")
        h.valid("guard-in-async-wave10",
                     "async fn f() -> Int { "
                     "guard true else { return 0; } "
                     "return 1; } "
                     "async fn main() -> Int { "
                     "println(await f()); return 0; }",
                     "1\n")
        h.valid("default-arg-wave10",
                     "async fn f(x: Int = 5) -> Int { "
                     "return x; } "
                     "async fn main() -> Int { "
                     "println(await f()); "
                     "println(await f(2)); return 0; }",
                     "5\n2\n")
        h.valid("named-arg-wave10",
                     "async fn f(x: Int, y: Int) -> Int { "
                     "return x - y; } "
                     "async fn main() -> Int { "
                     "println(await f(y: 1, x: 10)); "
                     "return 0; }", "9\n")

        # ---- named gaps (compiler alone) ----
        h.gap("await-twice",
              "async fn f() -> Int { return 1; } "
              "async fn main() -> Int { let t = f(); "
              "println(await t); println(await t); "
              "return 0; }")
        h.gap("join-twice",
              "async fn f() -> Int { return 1; } "
              "fn main() -> Int { let t = f(); "
              "println(t.join()); println(t.join()); "
              "return 0; }")
        h.gap("moved-task",
              "async fn f() -> Int { return 1; } "
              "fn main() -> Int { let t = f(); let u = t; "
              "println(u.join()); println(t.join()); "
              "return 0; }")
        h.gap("await-default-uninstantiated",
              "async fn f() -> Int { return 1; } "
              "class C { pub x: Int = await f() } "
              "fn main() -> Int { return 0; }")

        # ---- Stage 0 defects, not copied ----
        h.stage0_defect(
            "panic-in-task",
            "async fn f() -> Int { panic(&\"boom\"); "
            "return 1; } "
            "async fn main() -> Int { "
            "println(await f()); return 0; }",
            101, "", "yev panic: boom\n")
        h.stage0_defect(
            "exit-in-task",
            "async fn f() -> Int { exit(7); return 1; } "
            "async fn main() -> Int { "
            "println(await f()); return 0; }",
            7, "")
        h.stage0_defect(
            "overflow-in-task",
            "async fn f() -> Int { "
            "let x = 9223372036854775807; return x + 1; } "
            "async fn main() -> Int { "
            "println(await f()); return 0; }",
            101, "", "yev: integer overflow\n")
        h.stage0_defect(
            "unjoined-task-main-returns",
            "async fn f() -> Int { sleep_ms(300); "
            "println(99); return 1; } "
            "fn main() -> Int { let t = f(); println(1); "
            "return 0; }",
            0, "1\n")
        h.stage0_defect(
            "exit-main-unjoined",
            "async fn f() -> Int { sleep_ms(300); "
            "println(99); return 1; } "
            "fn main() -> Int { let t = f(); exit(3); "
            "return 0; }",
            3, "")

        # ---- fixed point ----
        if os.environ.get("SKIP_FIXED_POINT") == "1":
            print("fixed point skipped (SKIP_FIXED_POINT=1)")
        else:
            comp_src = ROOT / "selfhost/compiler.yev"
            asm_a = Path(tmp) / "gen1.s"
            rc, _, err = run([h.tools["compiler"], comp_src,
                              asm_a], timeout=300)
            check("fixed point: gen-1 compiles compiler.yev",
                  rc == 0, err.strip()[:300])
            gen2 = Path(tmp) / "compiler_gen2"
            rc, _, err = run(["cc", "-nostdlib", "-static",
                              asm_a, "-o", gen2], timeout=120)
            check("fixed point: gen-2 links", rc == 0,
                  err.strip()[:300])
            asm_b = Path(tmp) / "gen2.s"
            rc, _, err = run([gen2, comp_src, asm_b],
                              timeout=300)
            check("fixed point: gen-2 compiles compiler.yev",
                  rc == 0, err.strip()[:300])
            a = asm_a.read_bytes() if asm_a.exists() else b""
            b = asm_b.read_bytes() if asm_b.exists() else b""
            check(f"fixed point: byte-identical ({len(a)} "
                  f"bytes)", a == b and len(a) > 0,
                  f"gen1 {len(a)} gen2 {len(b)}")
            print(f"FIXED_POINT_BYTES={len(a)}")
            # Gen-2 compiles and runs an async program.
            path = h.src(
                "async fn f(x: Int) -> Int { "
                "sleep_ms(50); return x + 1; } "
                "async fn main() -> Int { let a = f(1); "
                "let b = f(2); "
                "println(await a + await b); return 0; }")
            asm = Path(tmp) / "gen2_async.s"
            rc, _, err = run([gen2, path, asm], timeout=60)
            check("gen-2 compiles async program", rc == 0,
                  err.strip()[:300])
            exe = Path(tmp) / "gen2_async"
            rc, _, err = run(["cc", "-nostdlib", "-static",
                              asm, "-o", exe], timeout=60)
            check("gen-2 async program links", rc == 0,
                  err.strip()[:300])
            rc, out, err = run([exe], timeout=15)
            check("gen-2 async program runs",
                  (rc, out) == (0, "5\n"),
                  f"rc={rc} out={out!r} err={err!r}")

    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        sys.exit(1)
    print("CHECK DEEPEN8 SELFHOST PASSED")


if __name__ == "__main__":
    main()
