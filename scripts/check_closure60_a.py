#!/usr/bin/env python3
r"""Closure60-a: language/compiler quality.

Every defect below was reproduced against the base compiler
(77aac46) before fixing; the first three are the remainders
closure59-a named:

1. Bound builtin method values were rejected (`let f =
   s.len;` / `xs.push` drew "builtin method ... cannot be
   used as a value yet"). Every builtin method arm of the
   method checker now has a value signature mirroring the
   direct call (list/string/array/char/numeric, channel,
   generator, task `is_done`, cancel token), the wrapper
   body is the ordinary builtin call on the captured
   receiver, mutating methods require a mutable receiver at
   binding time, and the consuming ones (`Task.join`,
   generator `take`/`collect`) get a clean diagnostic
   instead of a value that would consume twice.
2. Builtin function values drew "unknown name `println`".
   Fixed-signature builtins (file/net/io tables included)
   bind directly; the polymorphic ones (`print` family,
   `to_string`, `debug_render`, numeric conversions) bind
   under an expected fn type, validated like the direct
   call.
3. Async and owning-`self` method values were rejected.
   They bind now with exactly the semantics of the closure
   the old diagnostic suggested (receiver captured, heap
   shares its box, scalars copy); an async method's value
   type is `async fn(...)`, so calling it spawns and
   returns `Task<ret>`.
4. A generic free function under an expected fn type was
   rejected ("generic function `id` cannot be used as a
   value") although a generic method/constructor under an
   expected fn type already worked. The expected type
   fixes the instantiation, recorded at the binding span
   for the YIR wrapper call.
5. A variadic free function bound silently as
   `fn(List<T>) -> R` (`let f = total; f(4, 5)` then drew
   a closure-arity error), unlike a variadic method or
   associated function. The fn type cannot express `...T`,
   so it gets the same clean diagnostic now.
6. `@must_use` was lost through a bound value: `let f =
   compute; f();` discarded silently although the direct
   call is E205. The binding remembers the annotation
   (function, bound method incl. the trait-annotation
   rule, associated function, variant constructor, copy
   of another bound variable, reassignment), and a
   discarded call through it is E205.

Declared remainders: variadic callables still cannot be
values (no variadic fn type in the language); `@must_use`
does not follow a value stored in a field/list or passed
as an argument; `for ch in "..."` still iterates UTF-8
bytes as Int; self-host parity for builtin/async/owning
method values, builtin/generic function values and bound
`@must_use`.
"""
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)


# --- structural ---
checker = (ROOT / "src" / "checker.rs").read_text()
yir = (ROOT / "src" / "yir.rs").read_text()
check("builtin method value signature",
      "fn builtin_method_value_sig" in checker)
check("builtin function value signature",
      "fn builtin_fn_value_sig" in checker)
check("must_use follows bound value", "fn must_use_of_value" in checker)
check("async method value wrapper", "ExprKind::Await(Box::new(call))" in yir)
check("builtin method wrapper", "bound builtin method" in yir)
del checker, yir

YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.exists():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure60-a structural")
    sys.exit(1 if fails else 0)

PROBE = r'''
struct Counter { n: Int }
impl Counter {
    fn doubled(self: Self) -> Int { return self.n * 2; }
    async fn fetched(self: Self) -> Int { return self.n + 1; }
}
fn identity<T>(x: T) -> T { return x; }
fn first<A, B>(a: A, b: B) -> A { return a; }
fn main() -> Int {
    // bound builtin methods
    let s = "hello";
    let slen = s.len;
    println(to_string(slen()));
    var xs = [1, 2];
    let push = xs.push;
    push(3);
    println(to_string(xs.len()));
    println(to_string(xs[2]));
    let pop = xs.pop;
    println(match pop() { Option::Some(v) => to_string(v), Option::None => "none" });
    println(to_string(xs.len()));
    let ins = xs.insert;
    ins(0, 9);
    println(to_string(xs[0]));
    let get = xs.get;
    println(match get(1) { Option::Some(v) => to_string(v), Option::None => "none" });
    let has = xs.contains;
    println(to_string(has(9)));
    let rem = xs.remove;
    println(match rem(0) { Option::Some(v) => to_string(v), Option::None => "none" });
    let clr = xs.clear;
    clr();
    println(to_string(xs.len()));
    let up = s.upper;
    println(up());
    let contains = s.contains;
    println(to_string(contains(&"ell")));
    let slice = s.slice;
    println(slice(1, 3));
    let rep = s.repeat;
    println(rep(2));
    let n = -5;
    let abs = n.abs;
    println(to_string(abs()));
    let mn = n.min;
    println(to_string(mn(3)));
    let ch = 'A';
    let cp = ch.code_point;
    println(to_string(cp()));
    // channel builtin methods
    let chn = channel::<Int>(4);
    let send = chn.send;
    println(match send(5) { Result::Ok(v) => "ok", Result::Err(e) => "err" });
    let recv = chn.recv;
    println(match recv() { Option::Some(v) => to_string(v), Option::None => "none" });
    // builtin function values
    let show: fn(String) -> Unit = println;
    show("bound println");
    let render: fn(Int) -> String = to_string;
    println(render(42));
    let rf = read_file;
    println(match rf(&"nope-closure60.txt") { Result::Ok(v) => v, Result::Err(e) => "err" });
    let ac = arg_count;
    println(to_string(ac() >= 1));
    let conv: fn(Float) -> Int = toInt;
    println(to_string(conv(3.7)));
    // owning-self and async method values
    let c = Counter { n: 20 };
    let doubled = c.doubled;
    println(to_string(doubled()));
    println(to_string(doubled()));
    let fetched = c.fetched;
    println(to_string(fetched().join()));
    println(to_string(fetched().join()));
    // generic function values under an expected fn type
    let id_int: fn(Int) -> Int = identity;
    println(to_string(id_int(7)));
    let id_str: fn(String) -> String = identity;
    println(id_str("seven"));
    let fst: fn(Int, String) -> Int = first;
    println(to_string(fst(9, "y")));
    return 0;
}
'''

EXPECTED = """5
3
3
3
2
9
1
true
9
0
HELLO
true
el
hellohello
5
-5
65
ok
5
bound println
42
err
true
3
40
40
21
21
7
seven
9
"""

DIAGNOSTICS = [
    ("mutating builtin on immutable receiver",
     "fn main() -> Int { let xs = [1]; let f = xs.push; return 0; }",
     "cannot bind mutating builtin method `push` on immutable `xs`", 1),
    ("consuming join cannot bind",
     "async fn work() -> Int { return 1; } "
     "fn main() -> Int { let t = work(); let f = t.join; return 0; }",
     "`join` consumes the task, so it cannot be bound as a value", 1),
    ("polymorphic builtin needs expected fn type",
     "fn main() -> Int { let p = println; return 0; }",
     "builtin function `println` used as a value needs an expected fn type", 1),
    ("polymorphic builtin wrong return",
     "fn main() -> Int { let p: fn(Int) -> String = println; return 0; }",
     "`println` returns Unit, not String", 1),
    ("conversion needs expected fn type",
     "fn main() -> Int { let f = toInt; return 0; }",
     "builtin conversion `toInt` used as a value needs an expected fn type", 1),
    ("generic function needs expected fn type",
     "fn id<T>(x: T) -> T { return x; } "
     "fn main() -> Int { let f = id; return 0; }",
     "generic function `id` used as a value needs an expected fn type", 1),
    ("generic function mismatched fn type",
     "fn id<T>(x: T) -> T { return x; } "
     "fn main() -> Int { let f: fn(Int) -> String = id; return 0; }",
     "generic function `id` does not match the expected function type", 1),
    ("variadic function value",
     "fn total(xs: ...Int) -> Int { return 0; } "
     "fn main() -> Int { let f = total; return 0; }",
     "variadic function `total` cannot be used as a value yet", 1),
    ("must_use through bound function",
     "@must_use fn compute() -> Int { return 1; } "
     "fn main() -> Int { let f = compute; f(); return 0; }",
     "unused result of `compute`, which is annotated `@must_use`", 1),
    ("must_use through bound method",
     "struct C { n: Int } impl C { @must_use fn get(self: &Self) -> Int "
     "{ return self.n; } } "
     "fn main() -> Int { let c = C { n: 1 }; let f = c.get; f(); return 0; }",
     "unused result of `C::get`, which is annotated `@must_use`", 1),
    ("must_use through bound associated function",
     "struct C { n: Int } impl C { @must_use fn of(n: Int) -> C "
     "{ return C { n: n }; } } "
     "fn main() -> Int { let f = C::of; f(2); return 0; }",
     "unused result of `C::of`, which is annotated `@must_use`", 1),
    ("must_use through copied binding",
     "@must_use fn compute() -> Int { return 1; } "
     "fn main() -> Int { let f = compute; let g = f; g(); return 0; }",
     "unused result of `compute`, which is annotated `@must_use`", 1),
]

# A bound `@must_use` value used (not discarded), and a
# reassignment to a plain function, must stay clean.
CLEAN = [
    ("must_use bound value used",
     "@must_use fn compute() -> Int { return 1; } "
     "fn main() -> Int { let f = compute; println(to_string(f())); return 0; }"),
    ("must_use cleared by reassignment",
     "@must_use fn compute() -> Int { return 1; } "
     "fn other() -> Int { return 2; } "
     "fn main() -> Int { var f = compute; f = other; f(); return 0; }"),
]


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120, **kw)


with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    probe = tmp / "probe.yev"
    probe.write_text(PROBE)
    for opt in ([], ["--opt"]):
        tag = "opt" if opt else "plain"
        exe = tmp / f"probe_{tag}"
        r = run([str(YEVC), "build", str(probe), "-o", str(exe)] + opt)
        check(f"probe builds {tag}", r.returncode == 0)
        if r.returncode != 0:
            print(r.stdout + r.stderr)
        else:
            r = run([str(exe)])
            check(f"probe output {tag}",
                  r.returncode == 0 and r.stdout == EXPECTED)
            if r.stdout != EXPECTED:
                print("got:\n" + r.stdout)
        for emit in ("emit-yir", "emit-asm", "emit-asm-aarch64"):
            r = run([str(YEVC), emit, str(probe)] + opt)
            check(f"probe {emit} {tag}", r.returncode == 0 and len(r.stdout) > 0)
    r = run([str(YEVC), "fmt", str(probe)])
    check("fmt probe", r.returncode == 0)
    check("fmt keeps bound builtin methods",
          "let push = xs.push;" in r.stdout
          and "let show: fn(String) -> Unit = println;" in r.stdout)
    formatted = tmp / "probe_fmt.yev"
    formatted.write_text(r.stdout)
    r2 = run([str(YEVC), "fmt", str(formatted)])
    check("fmt idempotent", r2.stdout == r.stdout)
    exe = tmp / "probe_fmt"
    r = run([str(YEVC), "build", str(formatted), "-o", str(exe)])
    check("formatted builds", r.returncode == 0)
    if r.returncode == 0:
        r = run([str(exe)])
        check("formatted output", r.stdout == EXPECTED)
    for name, src, needle, count in DIAGNOSTICS:
        f = tmp / "diag.yev"
        f.write_text(src)
        r = run([str(YEVC), "check", str(f)])
        out = r.stderr + r.stdout
        check(f"diagnostic: {name}",
              r.returncode != 0 and needle in out
              and out.count(needle) >= count
              and "$bound" not in out and "$local$" not in out)
    for name, src in CLEAN:
        f = tmp / "clean.yev"
        f.write_text(src)
        r = run([str(YEVC), "check", str(f)])
        check(f"clean: {name}", r.returncode == 0)

example = ROOT / "examples" / "closure60_a.yev"
r = run([str(YEVC), "check", str(example)])
check("example checks", r.returncode == 0)

print(f"{'FAIL' if fails else 'PASS'} closure60-a ({len(fails)} failures)")
sys.exit(1 if fails else 0)
