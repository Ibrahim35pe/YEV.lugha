"""Self-host wave 10 track 2 check: lazy generators,
channels, select, cancellation, defer/guard, type aliases,
named/default arguments, pipeline, const expressions,
properties and TCP in the YEV-written parser/checker/compiler,
differentially against Stage 0 (docs/deepen10-selfhost.md).

Valid programs: byte-identical stdout/stderr/exit through
Stage 0 and the self compiler, accepted by self checker and
parser. Invalid programs: rejected by Stage 0, self checker
(frozen code) and self compiler. Remaining subset limits are
asserted by name. Stage 0 defects asserted as such, not
copied: panic/exit in a lazy producer and a generator
temporary/field/capture leak hang or are swallowed by
Stage 0; the self compiler exits promptly.
Byte-identical fixed point; gen-2 compiles and runs a
lazy+channel+select+defer+named+pipeline program.

Run:  python3 scripts/check_deepen10_selfhost.py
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
                      want_err="", stage0_build_fails=False):
        # Named Stage 0 defect, not copied: Stage 0 hangs in
        # join or loses the exit code; the self compiler
        # exits promptly with the correct code/output.
        path = self.src(text)
        exe0 = self.tmp / f"case{self.n}_stage0"
        rc, out, err = run([YEVC, "build", path, "-o", exe0])
        if stage0_build_fails:
            check(f"{name}: stage0 build crashes (defect)",
                  rc != 0, (out + err).strip()[:200])
            rc = -1
        else:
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
            "type MyInt = Int;\n"
            "fn sub(a: Int, b: Int = 1) -> Int { a - b }\n"
            "fn main() -> Int {\n"
            "    let ch: Channel<Int> = channel(1);\n"
            "    defer println(\"d\");\n"
            "    guard true else { return 1; };\n"
            "    select {\n"
            "        x = ch.recv() => { println(1); },\n"
            "        timeout(5) => { println(2); }\n"
            "    }\n"
            "    println(10 |> sub(b: 3));\n"
            "    return 0;\n"
            "}\n")
        rc, out, err = run([h.tools["parser"], path,
                            "--compact"])
        for frag in ("(type-alias MyInt Int)",
                     "(default (int 1))",
                     "(named b (int 3))",
                     "(defer-expr",
                     "(guard",
                     "(select (recv-arm x",
                     "(timeout-arm (int 5)",
                     "(generic Channel Int)"):
            check(f"parser form {frag}",
                  rc == 0 and frag in out,
                  (out + err).strip()[:300])

        # ---- channels ----
        h.valid("channel-basic",
            "fn main() -> Int {"
            " let ch: Channel<Int> = channel(2);"
            " println(ch.capacity()); println(ch.len());"
            " println(match ch.send(10) { Ok(_) => 1,"
            " Err(v) => v });"
            " println(match ch.send(20) { Ok(_) => 1,"
            " Err(v) => v });"
            " println(ch.len()); println(ch.is_closed());"
            " println(match ch.recv() { Some(v) => v,"
            " None => 0 - 1 });"
            " println(ch.close()); println(ch.close());"
            " println(ch.is_closed());"
            " println(match ch.recv() { Some(v) => v,"
            " None => 0 - 1 });"
            " println(match ch.recv() { Some(v) => v,"
            " None => 0 - 1 });"
            " println(match ch.send(30) { Ok(_) => 1,"
            " Err(v) => v });"
            " return 0; }",
            "2\n0\n1\n1\n2\nfalse\n10\ntrue\nfalse\ntrue\n"
            "20\n-1\n30\n")
        h.valid("channel-turbofish-generic",
            "fn relay<T>(ch: Channel<T>, value: T) -> T {"
            " ch.send(value);"
            " match ch.recv() { Some(v) => v,"
            " None => panic(&\"empty\") } }"
            " fn main() -> Int {"
            " let ch = channel::<String>(1);"
            " println(relay(ch, \"hi\"));"
            " let ch2: Channel<Int> = channel(1);"
            " println(relay(ch2, 42)); return 0; }",
            "hi\n42\n")
        h.valid("channel-mpmc",
            "fn main() -> Int {"
            " let ch: Channel<Int> = channel(1);"
            " let t1: Task<Int> = spawn(|| -> Int {"
            " ch.send(1); ch.send(2); ch.close(); 0 });"
            " var sum: Int = 0; var more: Bool = true;"
            " while more { match ch.recv() {"
            " Some(v) => { sum = sum + v; },"
            " None => { more = false; } } }"
            " t1.join(); println(sum); return 0; }",
            "3\n")
        h.valid("channel-try-ops",
            "fn main() -> Int {"
            " let ch: Channel<Int> = channel(1);"
            " println(match ch.try_recv() { Some(v) => v,"
            " None => 0 - 1 });"
            " ch.try_send(5);"
            " println(match ch.try_send(6) { Ok(_) => 1,"
            " Err(v) => v });"
            " println(match ch.try_recv() { Some(v) => v,"
            " None => 0 - 1 }); return 0; }",
            "-1\n6\n5\n")
        h.valid("channel-struct-field",
            "struct Holder { ch: Channel<Int> }"
            " fn main() -> Int {"
            " let h: Holder = Holder { ch: channel(1) };"
            " h.ch.send(7);"
            " println(match h.ch.recv() { Some(v) => v,"
            " None => 0 }); return 0; }",
            "7\n")
        h.valid("channel-impl-extra",
            "impl Channel {"
            " fn first_or(self: Self, fallback: T) -> T {"
            " match self.try_recv() { Some(v) => v,"
            " None => fallback } } }"
            " fn main() -> Int {"
            " let ch: Channel<Int> = channel(1);"
            " println(ch.first_or(9)); ch.send(3);"
            " println(ch.first_or(9)); return 0; }",
            "9\n3\n")

        # ---- lazy generators ----
        h.valid("lazy-basic",
            "lazy generator fn nats(n: Int) -> Int {"
            " var i: Int = 0;"
            " while i < n { yield i; i = i + 1; } }"
            " fn main() -> Int {"
            " var g: Generator<Int> = nats(3);"
            " println(match g.next() { Some(v) => v,"
            " None => 0 - 1 });"
            " println(g.is_closed());"
            " let rest: List<Int> = g.collect();"
            " println(rest.len()); println(rest[0]);"
            " println(rest[1]);"
            " var h: Generator<Int> = nats(100);"
            " let first: List<Int> = h.take(3);"
            " println(first.len()); println(first[2]);"
            " for x in nats(3) { println(x); }"
            " return 0; }",
            "0\nfalse\n2\n1\n2\n3\n2\n0\n1\n2\n")
        h.valid("lazy-infinite-take-close",
            "lazy generator fn inf() -> Int {"
            " defer eprintln(\"prod-done\");"
            " var i: Int = 0;"
            " loop { yield i; i = i + 1; } }"
            " fn main() -> Int {"
            " var g: Generator<Int> = inf();"
            " let xs: List<Int> = g.take(3);"
            " println(xs[2]);"
            " var h: Generator<Int> = inf();"
            " println(h.close()); println(h.close());"
            " println(h.is_closed()); return 0; }",
            "2\ntrue\nfalse\ntrue\n")
        h.valid("lazy-drop-scopes",
            "lazy generator fn inf(tag: Int) -> Int {"
            " defer eprintln(tag);"
            " loop { yield tag; } }"
            " fn take_param(g: Generator<Int>) -> Int {"
            " println(1); return 0; }"
            " fn main() -> Int {"
            " if true { var g: Generator<Int> = inf(10);"
            " println(match g.next() { Some(v) => v,"
            " None => 0 }); }"
            " eprintln(20);"
            " var h: Generator<Int> = inf(30);"
            " h = inf(40); eprintln(50);"
            " take_param(inf(60)); eprintln(70);"
            " return 0; }",
            "10\n1\n")
        h.valid("lazy-yield-from",
            "lazy generator fn inner() -> Int {"
            " yield 1; yield 2; }"
            " lazy generator fn outer() -> Int {"
            " yield 0; yield from inner(); yield 3; }"
            " generator fn eager() -> Int {"
            " yield from outer(); yield 4; }"
            " fn main() -> Int {"
            " for x in outer() { println(x); }"
            " let xs: List<Int> = eager();"
            " println(xs.len()); println(xs[4]);"
            " return 0; }",
            "0\n1\n2\n3\n5\n4\n")
        h.valid("lazy-generic-method-fnvalue",
            "lazy generator fn repeat(value: Int, n: Int)"
            " -> Int { var i: Int = 0;"
            " while i < n { yield value; i = i + 1; } }"
            " lazy generator fn words(n: Int) -> String {"
            " var i: Int = 0;"
            " while i < n { yield \"ab\"; i = i + 1; } }"
            " struct Counter { start: Int }"
            " impl Counter {"
            " lazy generator fn seq(self: Self, n: Int)"
            " -> Int { var i: Int = 0;"
            " while i < n { yield self.start + i;"
            " i = i + 1; } } }"
            " fn main() -> Int {"
            " for x in words(2) { println(x); }"
            " let c: Counter = Counter { start: 10 };"
            " for x in c.seq(2) { println(x); }"
            " let f: fn(Int) -> Generator<Int> ="
            " |n: Int| -> Generator<Int> {"
            " repeat(7, n) };"
            " for x in f(2) { println(x); }"
            " return 0; }",
            "ab\nab\n10\n11\n7\n7\n")
        h.valid("lazy-for-break-outer",
            "lazy generator fn inf() -> Int {"
            " defer eprintln(\"closed\");"
            " loop { yield 1; } }"
            " fn main() -> Int {"
            " var outer: Int = 0;"
            " while outer < 2 {"
            " for x in inf() { break; }"
            " eprintln(outer); outer = outer + 1; }"
            " println(outer); return 0; }",
            "2\n")

        # ---- select ----
        h.valid("select-basic",
            "fn main() -> Int {"
            " let a: Channel<Int> = channel(1);"
            " let b: Channel<String> = channel(1);"
            " b.send(\"bee\"); a.send(1);"
            " select {"
            " x = a.recv() => {"
            " println(match x { Some(v) => v,"
            " None => 0 - 1 }); },"
            " y = b.recv() => {"
            " println(match y { Some(v) => v,"
            " None => \"none\" }); }"
            " }"
            " select {"
            " y = b.recv() => {"
            " println(match y { Some(v) => v,"
            " None => \"none\" }); },"
            " timeout(10) => { println(\"timeout\"); }"
            " }"
            " select {"
            " x = a.recv() => { println(\"a\"); },"
            " default => { println(\"default\"); }"
            " }"
            " a.close();"
            " select {"
            " x = a.recv() => {"
            " println(match x { Some(v) => v,"
            " None => 0 - 9 }); }"
            " }"
            " return 0; }",
            "1\nbee\ndefault\n-9\n")
        h.valid("select-timeout-loop",
            "fn main() -> Int {"
            " let ch: Channel<Int> = channel(1);"
            " var n: Int = 0;"
            " while n < 2 {"
            " select {"
            " x = ch.recv() => { println(\"got\"); },"
            " timeout(5) => { n = n + 1;"
            " println(n); }"
            " } }"
            " ch.send(3);"
            " select { _ = ch.recv() => {"
            " println(\"drained\"); } }"
            " return 0; }",
            "1\n2\ndrained\n")

        # ---- cancellation ----
        h.valid("cancel-basic",
            "fn main() -> Int {"
            " let token: CancelToken = cancel_token();"
            " println(token.is_cancelled());"
            " println(sleep_cancellable(token, 1));"
            " println(token.cancel());"
            " println(token.cancel());"
            " println(token.is_cancelled());"
            " println(sleep_cancellable(token, 1000));"
            " let ch: Channel<Int> = channel(1);"
            " println(match ch.send_cancellable(token, 5) {"
            " Ok(_) => 1, Err(v) => v });"
            " println(ch.len());"
            " println(match ch.recv_cancellable(token) {"
            " Some(v) => v, None => 0 - 1 });"
            " return 0; }",
            "false\ntrue\ntrue\nfalse\ntrue\nfalse\n5\n0\n-1\n")
        h.valid("cancel-spawn",
            "fn main() -> Int {"
            " let token: CancelToken = cancel_token();"
            " let t: Task<Option<Int>> ="
            " spawn_cancellable(token,"
            " || -> Int { 42 });"
            " println(match t.join() { Some(v) => v,"
            " None => 0 - 1 });"
            " let token2: CancelToken = cancel_token();"
            " token2.cancel();"
            " let t2: Task<Option<Int>> ="
            " spawn_cancellable(token2,"
            " || -> Int { 42 });"
            " println(match t2.join() { Some(v) => v,"
            " None => 0 - 1 });"
            " return 0; }",
            "42\n-1\n")

        # ---- defer / guard ----
        h.valid("defer-guard",
            "fn classify(n: Int) -> Int {"
            " guard n > 0 else { return 0 - 1; };"
            " defer eprintln(\"exit\");"
            " if n > 10 { return 2; }"
            " return 1; }"
            " fn main() -> Int {"
            " var x: Int = 1;"
            " defer println(x);"
            " defer { println(\"block\"); };"
            " x = 2;"
            " println(classify(0 - 5));"
            " println(classify(5));"
            " var i: Int = 0;"
            " while i < 2 { defer println(i);"
            " i = i + 1; }"
            " return 0; }",
            "-1\n1\n1\n2\nblock\n2\n")
        h.valid("defer-gen-order",
            "lazy generator fn inf() -> Int {"
            " defer eprintln(\"producer\");"
            " loop { yield 1; } }"
            " fn main() -> Int {"
            " defer eprintln(\"main\");"
            " var g: Generator<Int> = inf();"
            " println(match g.next() { Some(v) => v,"
            " None => 0 });"
            " return 0; }",
            "1\n")

        # ---- aliases, named/default, pipeline, const ----
        h.valid("alias",
            "type MyInt = Int; type Alias = MyInt;"
            " struct Point { x: Int }"
            " type P = Point; type Ints = List<Int>;"
            " fn main() -> Int {"
            " let a: Alias = 40;"
            " let p: P = Point { x: 2 };"
            " let xs: Ints = [a, p.x];"
            " println(xs[0] + xs[1]); return 0; }",
            "42\n")
        h.valid("named-default",
            "const BASE: Int = 40;"
            " fn greet(name: String, punct: String = \"!\","
            " times: Int = 1) -> String {"
            " var out: String = \"\"; var i: Int = 0;"
            " while i < times { out = out + name + punct;"
            " i = i + 1; } out }"
            " fn add(a: Int, b: Int = BASE + 2) -> Int {"
            " a + b }"
            " fn main() -> Int {"
            " println(greet(\"hi\"));"
            " println(greet(times: 2, name: \"yo\"));"
            " println(add(0)); println(add(1, b: 2));"
            " return 0; }",
            "hi!\nyo!yo!\n42\n3\n")
        h.valid("named-eval-order",
            "fn side(v: Int) -> Int { println(v); v }"
            " fn f(a: Int, b: Int) -> Int { a * 10 + b }"
            " fn main() -> Int {"
            " println(f(b: side(2), a: side(1)));"
            " return 0; }",
            "1\n2\n12\n")
        h.valid("pipeline",
            "fn inc(x: Int) -> Int { x + 1 }"
            " fn sub(a: Int, b: Int = 1) -> Int { a - b }"
            " fn id<T>(x: T) -> T { x }"
            " struct P { x: Int }"
            " impl P { fn add(self: &Self, v: Int) -> Int {"
            " self.x + v } }"
            " fn main() -> Int {"
            " println(1 + 2 |> inc |> sub(b: 1));"
            " println(10 |> sub);"
            " println(5 |> id::<Int>());"
            " println(5 |> id);"
            " println(1 |> |v: Int| -> Int { v + 2 });"
            " let p: P = P { x: 10 };"
            " println(2 |> p.add);"
            " println(42 |> to_string);"
            " return 0; }",
            "3\n9\n5\n5\n3\n12\n42\n")
        h.valid("const-expr",
            "const A: Int = B + 1; const B: Int = 2 * 20;"
            " const S: String = \"a\" + \"b\";"
            " const XS: List<Int> = [1 + 1, 2 * 3];"
            " struct P { x: Int }"
            " const P0: P = P { x: 3 };"
            " fn main() -> Int {"
            " var ys: List<Int> = XS; ys.push(9);"
            " println(A); println(S);"
            " println(XS.len()); println(ys.len());"
            " println(P0.x); return 0; }",
            "41\nab\n2\n3\n3\n")
        h.valid("many-params",
            "fn f(a0: Int, a1: Int, a2: Int, a3: Int,"
            " a4: Int, a5: Int, a6: Int, a7: Int, a8: Int,"
            " a9: Int, a10: Int, a11: Int, a12: Int,"
            " a13: Int) -> Int {"
            " a0+a1+a2+a3+a4+a5+a6+a7+a8+a9+a10+a11+a12+a13 }"
            " fn main() -> Int {"
            " println(f(1,2,3,4,5,6,7,8,9,10,11,12,13,14));"
            " return 0; }",
            "105\n")
        h.valid("properties",
            "class A { pub x: Int,"
            " get val -> Int { self.x }"
            " set val(v: Int) { self.x = v; } }"
            " class B extends A {"
            " override get val -> Int { super.val + 100 } }"
            " fn main() -> Int {"
            " var b: B = B { x: 1 };"
            " var a: A = b;"
            " println(a.val); a.val = 5;"
            " println(b.x); println(a.val);"
            " a.val += 1; println(b.x);"
            " return 0; }",
            "101\n5\n105\n106\n")
        h.valid("tcp-loopback",
            "fn main() -> Int {"
            " let server: Int = tcp_listen(19419);"
            " println(server >= 0);"
            " let t: Task<String> = spawn(|| -> String {"
            " let client: Int = tcp_accept(server);"
            " let msg: String = tcp_recv(client);"
            " tcp_send(client, &\"pong\");"
            " tcp_close(client); msg });"
            " let fd: Int = tcp_connect(&\"127.0.0.1\","
            " 19419);"
            " println(fd >= 0);"
            " println(tcp_send(fd, &\"ping\"));"
            " println(tcp_recv(fd));"
            " println(tcp_close(fd));"
            " println(t.join());"
            " println(tcp_close(server));"
            " println(tcp_connect(&\"999.1.1.1\", 80));"
            " return 0; }",
            "true\ntrue\ntrue\npong\ntrue\nping\ntrue\n-1\n")
        h.valid("some-inference",
            "fn f(x: Int) -> Option<Int> {"
            " Option::Some(x + 1) }"
            " fn main() -> Int {"
            " println(match f(1) { Some(v) => v,"
            " None => 0 });"
            " println(1 |> f() |>"
            " |o: Option<Int>| -> Int {"
            " match o { Some(v) => v, None => 0 } });"
            " return 0; }",
            "2\n2\n")

        # ---- invalid: same frozen codes ----
        h.invalid("channel-bare-type",
            "fn main() -> Int {"
            " let ch: Channel = channel(1); return 0; }",
            "E101")
        h.invalid("channel-unknown-method",
            "fn main() -> Int {"
            " let ch: Channel<Int> = channel(1);"
            " ch.is_empty(); return 0; }", "E101")
        h.invalid("channel-eq",
            "fn main() -> Int {"
            " let a: Channel<Int> = channel(1);"
            " let b: Channel<Int> = channel(1);"
            " println(a == b); return 0; }", "E102")
        h.invalid("lazy-borrowed-param",
            "lazy generator fn g(x: &Int) -> Int {"
            " yield 1; }"
            " fn main() -> Int { return 0; }", "E002")
        h.invalid("lazy-next-immutable",
            "lazy generator fn g() -> Int { yield 1; }"
            " fn main() -> Int {"
            " let gen: Generator<Int> = g();"
            " gen.next(); return 0; }", "E104")
        h.invalid("lazy-close-immutable",
            "lazy generator fn g() -> Int { yield 1; }"
            " fn main() -> Int {"
            " let gen: Generator<Int> = g();"
            " gen.close(); return 0; }", "E104")
        h.invalid("select-empty",
            "fn main() -> Int { select { } return 0; }",
            "E002")
        h.invalid("select-non-channel",
            "fn main() -> Int {"
            " select { x = 1.recv() => { println(1); } }"
            " return 0; }", "E102")
        h.invalid("select-timeout-default",
            "fn main() -> Int {"
            " let ch: Channel<Int> = channel(1);"
            " select {"
            " x = ch.recv() => { println(1); },"
            " timeout(1) => { println(2); },"
            " default => { println(3); } }"
            " return 0; }", "E102")
        h.invalid("defer-return",
            "fn main() -> Int {"
            " defer { return 1; }; return 0; }", "E102")
        h.invalid("guard-no-diverge",
            "fn main() -> Int {"
            " guard true else { println(1); };"
            " return 0; }", "E102")
        h.invalid("named-duplicate",
            "fn f(a: Int) -> Int { a }"
            " fn main() -> Int { f(1, a: 2); return 0; }",
            "E205")
        h.invalid("named-unknown",
            "fn f(a: Int) -> Int { a }"
            " fn main() -> Int { f(z: 1); return 0; }",
            "E205")
        h.invalid("named-method",
            "struct P { x: Int }"
            " impl P { fn add(self: &Self, v: Int) -> Int {"
            " self.x + v } }"
            " fn main() -> Int {"
            " let p: P = P { x: 1 }; p.add(v: 2);"
            " return 0; }", "E205")
        h.invalid("default-not-last",
            "fn f(a: Int = 1, b: Int) -> Int { b }"
            " fn main() -> Int { return f(b: 2); }",
            "E205")
        h.invalid("default-nonconst",
            "fn g() -> Int { 1 }"
            " fn f(a: Int = g()) -> Int { a }"
            " fn main() -> Int { return f(2); }", "E205")
        h.invalid("pipeline-non-callable",
            "fn main() -> Int { println(1 |> 2);"
            " return 0; }", "E002")
        h.invalid("const-call",
            "fn g() -> Int { 1 }"
            " const A: Int = g();"
            " fn main() -> Int { println(A); return 0; }",
            "E102")
        h.invalid("const-cycle",
            "const A: Int = B; const B: Int = A;"
            " fn main() -> Int { println(A); return 0; }",
            "E102")
        h.invalid("property-read-only",
            "class C { pub x: Int,"
            " get val -> Int { self.x } }"
            " fn main() -> Int {"
            " var c: C = C { x: 1 }; c.val = 2;"
            " return 0; }", "E104")
        h.invalid("property-write-only",
            "class C { pub x: Int,"
            " set val(v: Int) { self.x = v; } }"
            " fn main() -> Int {"
            " let c: C = C { x: 1 }; println(c.val);"
            " return 0; }", "E104")
        h.invalid("string-index",
            "fn main() -> Int {"
            " let s: String = \"abc\"; println(s[0]);"
            " return 0; }", "E102")
        h.invalid("struct-eq",
            "struct P { x: Int }"
            " fn main() -> Int {"
            " println(P { x: 1 } == P { x: 1 });"
            " return 0; }", "E102")

        # ---- wave 11: former subset limits now valid ----
        h.valid("float-wave11",
            "fn main() -> Int {"
            " let x: Float = 1.5; println(x); return 0; }",
            "1.5\n")
        h.valid("derive-wave11",
            "@derive(Debug) struct S { x: Int }"
            " fn main() -> Int {"
            " println(S { x: 1 }.debug()); return 0; }",
            "S { x: 1 }\n")
        h.valid("macro-wave11",
            "macro twice(x) => x + x;"
            " fn main() -> Int { println(twice!(21));"
            " return 0; }", "42\n")
        h.valid("reflection-wave11",
            "struct P { x: Int }"
            " fn main() -> Int {"
            " println(field_count!(P)); return 0; }", "1\n")
        (Path(tmp) / "lib_meta.yev").write_text(
            "fn lib_value() -> Int { 1 }\n")
        h.valid("import-wave11",
            "import \"lib_meta.yev\";"
            " fn main() -> Int { println(lib_value());"
            " return 0; }", "1\n")

        # ---- Stage 0 defects, not copied ----
        h.stage0_defect(
            "panic-in-lazy-producer",
            "lazy generator fn g() -> Int {"
            " yield 1; sleep_ms(50); panic(&\"boom\"); }"
            " fn main() -> Int {"
            " for x in g() { eprintln(x); }"
            " return 0; }", 101, "",
            "1\nyev panic: boom\n")
        h.stage0_defect(
            "generator-temporary-leak",
            "lazy generator fn inf() -> Int {"
            " defer eprintln(\"done\");"
            " loop { yield 1; } }"
            " fn main() -> Int { inf(); println(1);"
            " return 0; }", 0, "1\n")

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
            path = h.src(
                "lazy generator fn nats(n: Int) -> Int {"
                " var i: Int = 0;"
                " while i < n { yield i; i = i + 1; } }"
                " fn sub(a: Int, b: Int = 1) -> Int {"
                " a - b }"
                " fn main() -> Int {"
                " defer println(\"done\");"
                " let ch: Channel<Int> = channel(1);"
                " ch.send(40);"
                " select {"
                " x = ch.recv() => {"
                " println(match x { Some(v) => v,"
                " None => 0 }); },"
                " timeout(10) => { println(0); } }"
                " for x in nats(3) { println(x); }"
                " println(10 |> sub(b: 3));"
                " return 0; }")
            asm = Path(tmp) / "gen2_wave10.s"
            rc, _, err = run([gen2, path, asm], timeout=60)
            check("gen-2 compiles wave10 program", rc == 0,
                  err.strip()[:300])
            exe = Path(tmp) / "gen2_wave10"
            rc, _, err = run(["cc", "-nostdlib", "-static",
                              asm, "-o", exe], timeout=60)
            check("gen-2 wave10 program links", rc == 0,
                  err.strip()[:300])
            rc, out, err = run([exe], timeout=15)
            check("gen-2 wave10 program runs",
                  (rc, out) == (0, "40\n0\n1\n2\n7\ndone\n"),
                  f"rc={rc} out={out!r} err={err!r}")

    print(f"{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", ", ".join(FAILURES))
        sys.exit(1)
    print("CHECK DEEPEN10 SELFHOST PASSED")


if __name__ == "__main__":
    main()
