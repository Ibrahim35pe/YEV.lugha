#!/usr/bin/env python3
r"""Closure65-a: compiler/self-host parity priority.

Ibrahim insists on a full compiler in YEV itself; an
external reviewer claimed the self-host compiler is
incomplete/a sub-compiler. This batch closes the
named remainders from docs/closure64-a.md, each
reproduced against the base (ef38148) self-hosted
tools before fixing:

1. Bound method values in the self-host compiler
   (`let f = p.get;`): &Self/&mut Self/owning/async/
   generic methods, builtin String/List methods, and
   associated-function/constructor/builtin/generic
   function values. The checker accepts them too.
2. Joint exhaustiveness of nested patterns in the
   self-host checker/compiler: pattern summaries keep
   nested sub-patterns and coverage is a pattern
   matrix, so `Some(Some(v)) | Some(None) | None`,
   `Some(true) | Some(false) | None`, joint tuple/
   struct/Bool/range coverage match Stage 0.
3. Generic alias bounds in the self-host compiler
   (annotation, signature, struct/qualified
   construction, where clauses on either side).
4. Const traps in blocks/matches/structs in the
   self-host tools (const-evaluation environment with
   pattern binding; dead branches honoured).
5. Sibling/complementary inference in compiler and
   checker (`Option::None == Option::Some(1)`,
   `Result::Ok(1) == Result::Err("bad")`, if/list/
   match siblings, empty-list sibling), plus
   Option/Result/List/tuple equality, which the
   self-host tools rejected outright.
6. Local-fn annotation enforcement
   (@must_use/@deprecated/@allow(deprecated), async
   local fns, sibling/forward references, annotation
   before a non-function is E205).
7. Slice boundary trap in the self-host-generated
   runtime (UTF-8 boundary and string bounds).
8. Derive import hints verified in parser/checker/
   compiler (struct/enum, Serialize/Deserialize).
9. Fresh defect: an if/else as a block tail was
   treated as a statement (block type Unit) in all
   three self-host tools.

Honest remainders are in docs/closure65-a.md.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []


def check(name, ok, detail=""):
    print(("ok - " if ok else "FAIL - ") + name)
    if not ok:
        fails.append(name)
        if detail:
            print(detail[-2000:])


def run(cmd, timeout=600):
    return subprocess.run(cmd, capture_output=True,
                          text=True, timeout=timeout)


for tool in ("parser", "checker", "compiler"):
    text = (ROOT / "selfhost" / f"{tool}.yev").read_text()
    check(f"selfhost {tool} Closure65-a markers",
          text.count("Closure65-a") >= 3)

YEVC = pathlib.Path(os.environ.get("YEVC", ""))
if not YEVC.is_file():
    YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.is_file():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.is_file():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure65-a structural")
    sys.exit(1 if fails else 0)
YEVC = str(YEVC)

EXPECTED_EXAMPLE = (
    "42\n42\n84\n43\nhi\n3\nHELLO\né\n10\n1\n"
    "false\nfalse\nyes\n0\nrex\n18\n5\n")

BOUND = """struct Counter { n: Int }
impl Counter {
    fn get(self: &Self) -> Int { return self.n; }
    fn add(self: &mut Self, x: Int) -> Int {
        self.n = self.n + x; return self.n; }
    fn doubled(self: Self) -> Int { return self.n * 2; }
    async fn fetched(self: Self) -> Int {
        return self.n + 1; }
    fn id<T>(self: &Self, x: T) -> T { return x; }
}
fn main() -> Int {
    var c = Counter { n: 40 };
    let add = c.add;
    println(to_string(add(2)));
    let get = c.get;
    println(to_string(get()));
    let d = c.doubled;
    println(to_string(d()));
    println(to_string(d()));
    let f = c.fetched;
    println(to_string(f().join()));
    let idf: fn(String) -> String = c.id;
    println(idf("hi"));
    var xs = [1, 2];
    let push = xs.push;
    push(3);
    let len = xs.len;
    println(to_string(len()));
    println(to_string(xs[2]));
    let s = "hello";
    let upper = s.upper;
    println(upper());
    let sl = s.slice;
    println(sl(1, 3));
    return 0;
}
"""

VALUES = """struct Counter { n: Int }
impl Counter {
    fn get(self: &Self) -> Int { return self.n; }
    fn of(n: Int) -> Counter { return Counter { n: n }; }
}
fn identity<T>(x: T) -> T { return x; }
fn inc(x: Int) -> Int { return x + 1; }
fn main() -> Int {
    let make = Counter::of;
    println(to_string(make(2).get()));
    let some: fn(Int) -> Option<Int> = Option::Some;
    println(to_string(some(9) ?? 0));
    let show: fn(String) -> Unit = println;
    show("bound println");
    let render: fn(Int) -> String = to_string;
    println(render(42));
    let id_int: fn(Int) -> Int = identity;
    println(to_string(id_int(7)));
    let f = inc;
    println(to_string(f(1)));
    return 0;
}
"""

JOINT = """fn main() -> Int {
    let o: Option<Option<Int>> =
        Option::Some(Option::None);
    let r = match o {
        Option::Some(Option::Some(v)) => v,
        Option::Some(Option::None) => 10,
        Option::None => 20,
    };
    println(to_string(r));
    let b: Option<Bool> = Option::Some(true);
    let r2 = match b {
        Option::Some(true) => 1,
        Option::Some(false) => 2,
        Option::None => 3,
    };
    println(to_string(r2));
    let t: (Bool, Bool) = (true, false);
    let r3 = match t {
        (true, true) => 1,
        (true, false) => 2,
        (false, _) => 3,
    };
    println(to_string(r3));
    return 0;
}
"""

SIBLING = """fn main() -> Int {
    println(to_string(Option::None == Option::Some(1)));
    println(to_string(Option::Some(1) == Option::None));
    let a = if true { Option::None }
        else { Option::Some(2) };
    println(to_string(a ?? 9));
    let b = if false { Option::Some(3) }
        else { Option::None };
    println(to_string(b ?? 9));
    let xs = [Option::None, Option::Some(4)];
    println(to_string(xs[1] ?? 0));
    let ys = [Option::Some(5), Option::None];
    println(to_string(ys[0] ?? 0));
    let m = match Option::Some(1) {
        Option::Some(v) => Option::None,
        Option::None => Option::Some(6) };
    println(to_string(m ?? 7));
    println(to_string(Result::Ok(1) == Result::Err("bad")));
    let e = if true { [] } else { [1, 2] };
    println(to_string(e.len()));
    println(to_string([1, 2] == [1, 2]));
    println(to_string((1, "x") == (1, "x")));
    return 0;
}
"""

COMPL = """fn main() -> Int {
    println(to_string(Result::Ok(1) == Result::Err("bad")));
    let picked = if true { Result::Ok("yes") }
        else { Result::Err("no") };
    println(match picked {
        Result::Ok(v) => v, Result::Err(e) => e });
    return 0;
}
"""

ALIAS_OK = """trait Speak { fn speak(self: &Self) -> String; }
struct Dog { n: String }
impl Speak for Dog {
    fn speak(self: &Self) -> String { return self.n + ""; } }
struct Pair<T> { v: T }
type Sorted<T: Speak> = Pair<T>;
type Pack<T> = List<T> where T: Speak;
fn get(p: Sorted<Dog>) -> String { return p.v.speak(); }
fn main() -> Int {
    let p = Sorted { v: Dog { n: "rex" } };
    println(get(p));
    let q: Pack<Dog> = [Dog { n: "fido" }];
    println(q[0].speak());
    return 0;
}
"""

CONST_OK = """struct P { x: Int }
const A: Int = { let a = 3;
    if a > 2 { a * 2 } else { 1 / 0 } };
const B: Int = match Option::Some(4) {
    Option::Some(v) => v + 1, Option::None => 1 / 0 };
const C: P = P { x: 7 };
fn main() -> Int {
    println(to_string(A + B + C.x)); return 0; }
"""

LOCAL_OK = """fn main() -> Int {
    @deprecated("use other") fn old() -> Int { return 1; }
    @allow(deprecated) fn wrap() -> Int {
        return old() + 2; }
    println(to_string(wrap()));
    fn later(x: Int) -> Int { return x * 3; }
    fn use_later() -> Int { return later(2); }
    println(to_string(use_later()));
    @must_use fn helper(x: Int) -> Int { return x + 1; }
    println(to_string(helper(1)));
    async fn job() -> Int { return 4; }
    println(to_string(job().join()));
    return 0;
}
"""

IF_TAIL = """fn pick(x: Int) -> Result<String, String> {
    if x == 1 {
        return Result::Ok("a");
    } else if x == 2 {
        return Result::Err("b");
    } else {
        return Result::Ok("c");
    }
}
fn pick2(x: Int) -> Int {
    if x == 1 {
        return 1;
    } else if x == 2 {
        return 2;
    }
    return 3;
}
fn main() -> Int {
    let a = { let x = 3;
        if x > 2 { x * 2 } else { 0 } };
    println(to_string(a));
    let b = { if true { 1 } else { 2 } 3 };
    println(to_string(b));
    println(match pick(2) {
        Ok(v) => v, Err(e) => e });
    println(to_string(pick2(2)));
    return 0;
}
"""

SLICE_OK = """fn main() -> Int {
    println("héllo".slice(0, 1));
    println("héllo".slice(1, 3));
    println("héllo".slice(3, 6));
    println(to_string("héllo".byte_at(1)));
    return 0;
}
"""

PARITY = [
    ("bound", BOUND,
     "42\n42\n84\n84\n43\nhi\n3\n3\nHELLO\nel\n"),
    ("values", VALUES,
     "2\n9\nbound println\n42\n7\n2\n"),
    ("joint", JOINT, "10\n1\n2\n"),
    ("sibling", SIBLING,
     "false\nfalse\n9\n9\n4\n5\n7\nfalse\n0\ntrue\ntrue\n"),
    ("compl", COMPL, "false\nyes\n"),
    ("alias_ok", ALIAS_OK, "rex\nfido\n"),
    ("const_ok", CONST_OK, "18\n"),
    ("local_ok", LOCAL_OK, "3\n6\n2\n4\n"),
    ("if_tail", IF_TAIL, "6\n3\nb\n2\n"),
    ("slice_ok", SLICE_OK, "h\né\nllo\n195\n"),
]

# Rejected by Stage 0, self-host checker and compiler.
NEGATIVE = [
    ("joint_nonexhaustive",
     "fn main() -> Int {"
     " let o: Option<Option<Int>> = Option::None;"
     " let r = match o {"
     " Option::Some(Option::Some(v)) => v,"
     " Option::None => 20 };"
     " println(to_string(r)); return 0; }\n"),
    ("alias_bound_annotation",
     "trait Speak { fn speak(self: &Self) -> String; }\n"
     "struct Pair<T> { v: T }\n"
     "type Sorted<T: Speak> = Pair<T>;\n"
     "fn main() -> Int { let p: Sorted<Int> ="
     " Pair { v: 3 }; return p.v; }\n"),
    ("alias_bound_construction",
     "trait Speak { fn speak(self: &Self) -> String; }\n"
     "struct Pair<T> { v: T }\n"
     "type Sorted<T: Speak> = Pair<T>;\n"
     "fn main() -> Int { let p = Sorted { v: 3 };"
     " return p.v; }\n"),
    ("alias_bound_where",
     "trait Speak { fn speak(self: &Self) -> String; }\n"
     "type Pack<T> = List<T> where T: Speak;\n"
     "fn main() -> Int { let p: Pack<Int> = [1];"
     " return p[0]; }\n"),
    ("const_trap_block",
     "const A: Int = { let a = 3; a / 0 };\n"
     "fn main() -> Int { return A; }\n"),
    ("const_trap_match",
     "const A: Int = match Option::Some(3) {"
     " Option::Some(v) => v / 0,"
     " Option::None => 0 };\n"
     "fn main() -> Int { return A; }\n"),
    ("const_trap_struct",
     "struct P { x: Int }\n"
     "const A: P = P { x: 1 / 0 };\n"
     "fn main() -> Int { return A.x; }\n"),
    ("local_must_use",
     "fn main() -> Int {\n"
     "    @must_use fn helper(x: Int) -> Int"
     " { return x + 1; }\n"
     "    helper(1);\n    return 0;\n}\n"),
    ("local_deprecated",
     "fn main() -> Int {\n"
     "    @deprecated(\"use other\") fn old() -> Int"
     " { return 1; }\n"
     "    println(to_string(old()));\n"
     "    return 0;\n}\n"),
    ("annotation_non_fn",
     "fn main() -> Int { @must_use let x = 3;"
     " return x; }\n"),
    ("derive_hint_struct",
     "@derive(Serialize)\nstruct P { x: Int }\n"
     "fn main() -> Int { return 0; }\n"),
    ("derive_hint_enum",
     "@derive(Deserialize) enum E { A(Int), B }\n"
     "fn main() -> Int { return 0; }\n"),
    ("sibling_uninferable",
     "fn main() -> Int { let x = Option::None;"
     " return 0; }\n"),
    ("compl_same_side",
     "fn main() -> Int {"
     " println(to_string(Result::Ok(1)"
     " == Result::Ok(2))); return 0; }\n"),
]

# Runtime traps in self-host-compiled programs:
# (name, source, stderr needle)
TRAPS = [
    ("slice_boundary",
     "fn main() -> Int {"
     " println(\"héllo\".slice(0, 2)); return 0; }\n",
     "string slice is not on a UTF-8 character boundary"),
    ("slice_bounds",
     "fn main() -> Int {"
     " println(\"abc\".slice(0, 9)); return 0; }\n",
     "string index out of bounds"),
    ("byte_at_bounds",
     "fn main() -> Int {"
     " println(to_string(\"abc\".byte_at(9)));"
     " return 0; }\n",
     "string index out of bounds"),
]

with tempfile.TemporaryDirectory() as td:
    tmp = pathlib.Path(td)
    example = ROOT / "examples" / "closure65_a.yev"
    for label, opt in (("plain", []), ("--opt", ["--opt"])):
        exe = tmp / ("example" + label.replace("-", "_"))
        r = run([YEVC, "build", str(example), "-o", str(exe)]
                + opt)
        check(f"example builds {label}",
              r.returncode == 0, r.stdout + r.stderr)
        if r.returncode == 0:
            r = run([str(exe)])
            check(f"example output {label}",
                  r.returncode == 0
                  and r.stdout == EXPECTED_EXAMPLE,
                  r.stdout + r.stderr)
    for emit in ("emit-yir", "emit-asm",
                 "emit-asm-aarch64"):
        r = run([YEVC, emit, str(example)])
        check(f"{emit} example",
              r.returncode == 0 and len(r.stdout) > 100,
              r.stderr)
    r = run([YEVC, "fmt", str(example)])
    check("fmt example", r.returncode == 0, r.stderr)
    formatted = tmp / "fmt_out.yev"
    formatted.write_text(r.stdout)
    r2 = run([YEVC, "fmt", str(formatted)])
    check("fmt idempotent (example)",
          r2.stdout == r.stdout, r2.stdout + r2.stderr)

    tools = {}
    for tool in ("parser", "checker", "compiler"):
        exe = tmp / f"sh-{tool}"
        r = run([YEVC, "build",
                 str(ROOT / "selfhost" / f"{tool}.yev"),
                 "-o", str(exe)])
        check(f"selfhost {tool} builds",
              r.returncode == 0, r.stdout + r.stderr)
        tools[tool] = str(exe)

    for name, src, expected in PARITY:
        f = tmp / f"par_{name}.yev"
        f.write_text(src)
        r0 = run([YEVC, "check", str(f)])
        rp = run([tools["parser"], str(f), "--compact"])
        rc = run([tools["checker"], str(f)])
        check(f"parity {name} parser+checker accept",
              r0.returncode == 0 and rp.returncode == 0
              and rc.returncode == 0,
              rp.stderr + rc.stdout + rc.stderr)
        exe0 = tmp / f"par_{name}_stage0"
        r = run([YEVC, "build", str(f), "-o", str(exe0)])
        out0 = run([str(exe0)]).stdout \
            if r.returncode == 0 else "<build failed>"
        rcomp = run([tools["compiler"], str(f)])
        out_sh = "<compile failed>"
        if rcomp.returncode == 0:
            asm = tmp / f"par_{name}.s"
            asm.write_text(rcomp.stdout)
            exe_sh = tmp / f"par_{name}_sh"
            ra = run([YEVC, "assemble", str(asm),
                      "-o", str(exe_sh)])
            if ra.returncode == 0:
                out_sh = run([str(exe_sh)]).stdout
        check(f"parity {name} outputs match",
              out0 == expected and out_sh == expected,
              f"stage0={out0!r} selfhost={out_sh!r} "
              f"expected={expected!r} "
              f"compiler_err={rcomp.stderr[-500:]!r}")

    for name, src in NEGATIVE:
        f = tmp / f"neg_{name}.yev"
        f.write_text(src)
        r0 = run([YEVC, "check", str(f)])
        rc = run([tools["checker"], str(f)])
        rcomp = run([tools["compiler"], str(f)])
        check(f"negative {name} rejected by all",
              r0.returncode != 0 and rc.returncode != 0
              and rcomp.returncode != 0,
              f"stage0={r0.returncode} "
              f"checker={rc.returncode} "
              f"compiler={rcomp.returncode}\n"
              + r0.stdout + r0.stderr + rc.stdout
              + rc.stderr + rcomp.stderr[-500:])

    for name, src, needle in TRAPS:
        f = tmp / f"trap_{name}.yev"
        f.write_text(src)
        rcomp = run([tools["compiler"], str(f)])
        ok = False
        detail = rcomp.stderr
        if rcomp.returncode == 0:
            asm = tmp / f"trap_{name}.s"
            asm.write_text(rcomp.stdout)
            exe_sh = tmp / f"trap_{name}_sh"
            ra = run([YEVC, "assemble", str(asm),
                      "-o", str(exe_sh)])
            if ra.returncode == 0:
                rr = run([str(exe_sh)])
                ok = rr.returncode == 101 \
                    and needle in rr.stderr
                detail = f"rc={rr.returncode} " \
                    f"stderr={rr.stderr!r}"
        check(f"runtime trap {name}", ok, detail)

print(f"{'FAIL' if fails else 'PASS'} closure65-a "
      f"({len(fails)} failure(s))")
sys.exit(1 if fails else 0)
