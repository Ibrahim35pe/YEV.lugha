#!/usr/bin/env python3
"""Closure49-a: language/compiler quality.

Verified-in-code defects fixed (additions only):
1. Option/Result equality crashed the compiler: the checker
   accepts `==`/`!=` on Option/Result (supports_equality is
   recursive over them), but YIR `tagged_eq` left the last
   variant's fall-through block without a terminator, so
   every such comparison (also nested in List/Tuple/generic
   instantiations, x86-64 and AArch64) died with
   "internal error: invalid YIR: block without terminator".
2. Overload diagnostics leaked internal mangled names
   (`duplicate overload of `$scope$<hash>$f``,
   `ambiguous call to overloaded `$scope$<hash>$f``): those
   sites formatted fn_base_name instead of fn_display_name.
3. One bad comparison produced two diagnostics at the same
   span (`1 < 2 < 3`: "cannot compare Bool with Int" plus
   "Bool is not ordered").
4. Unknown name/function/type/field/variant diagnostics had
   no "did you mean" suggestion.

Checks: structural (fix present) and, when yevc is built,
behavioural probes (equality truth table in normal and
--opt builds, AArch64 asm emission, diagnostic text).
"""
import os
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


checker = (ROOT / "src" / "checker.rs").read_text()
yir = (ROOT / "src" / "yir.rs").read_text()

# --- structural ---
tagged = yir.split("fn tagged_eq", 1)[1].split("fn const_str_chain", 1)[0]
check("tagged_eq terminates fall-through block",
      tagged.count("Inst::Br(end_l.clone())") >= 2)
check("suggestion helper present", "pub fn suggestion_suffix" in checker)
for site in ("self.name_hint(name)", "self.fn_hint(name)",
             "self.type_hint(name)"):
    check(f"hint wired: {site}", checker.count(site) >= 1)
check("no fn_base_name in overload diagnostics",
      "duplicate overload of `{}`" in checker
      and "fn_display_name(&f.name)" in checker
      and "ambiguous call to overloaded `{}`" in checker)
# fn_base_name remains only for grouping/logic, never directly
# inside a format! diagnostic for the sites fixed here.
check("comparison cascade guard present",
      "} else if !self.supports_equality(&ld) {" in checker
      and "} else if !(ld.is_numeric()" in checker)

YEVC = ROOT / "target" / "release" / "yevc"
if not YEVC.exists():
    YEVC = ROOT / "target" / "debug" / "yevc"
if not YEVC.exists():
    print("skip - yevc not built; structural checks only")
    print(f"{'FAIL' if fails else 'PASS'} closure49-a structural")
    sys.exit(1 if fails else 0)

PROBE = r'''
@derive(Eq)
struct P { x: Int }
enum E { A(Int), B }
fn same<T>(a: T, b: T) -> Bool { return a == b; }
fn kv(k: &String, v: Bool) -> Unit {
    println(k + "=" + to_string(v));
}
fn main() -> Int {
    let s1: Option<Int> = Option::Some(1);
    let s2: Option<Int> = Option::Some(1);
    let s3: Option<Int> = Option::Some(2);
    let n1: Option<Int> = Option::None;
    let n2: Option<Int> = Option::None;
    kv(&"some_eq", s1 == s2);
    kv(&"some_ne_val", s1 == s3);
    kv(&"none_eq", n1 == n2);
    kv(&"some_none", s1 == n1);
    kv(&"some_none_neq", s1 != n1);
    kv(&"inline_eq", Option::Some(1) == Option::Some(1));
    let t1: Option<String> = Option::Some("x");
    let t2: Option<String> = Option::Some("x");
    let t3: Option<String> = Option::Some("y");
    kv(&"str_eq", t1 == t2);
    kv(&"str_ne", t1 == t3);
    let l1: Option<List<Int>> = Option::Some([1, 2]);
    let l2: Option<List<Int>> = Option::Some([1, 2]);
    let l3: Option<List<Int>> = Option::Some([1, 3]);
    kv(&"list_eq", l1 == l2);
    kv(&"list_ne", l1 == l3);
    let o1: Option<Option<Int>> = Option::Some(Option::Some(1));
    let o2: Option<Option<Int>> = Option::Some(Option::Some(1));
    let o3: Option<Option<Int>> = Option::Some(Option::None);
    kv(&"nested_eq", o1 == o2);
    kv(&"nested_ne", o1 == o3);
    let r1: Result<Int, String> = Result::Ok(1);
    let r2: Result<Int, String> = Result::Ok(1);
    let r3: Result<Int, String> = Result::Err("x");
    let r4: Result<Int, String> = Result::Err("x");
    let r5: Result<Int, String> = Result::Err("y");
    kv(&"ok_eq", r1 == r2);
    kv(&"ok_err", r1 == r3);
    kv(&"err_eq", r3 == r4);
    kv(&"err_ne", r3 == r5);
    kv(&"err_neq", r3 != r5);
    kv(&"in_list", [s1] == [s2]);
    kv(&"in_list_ne", [s1] == [n1]);
    kv(&"in_tuple", (s1, 2) == (s2, 2));
    kv(&"generic_opt", same(s1, s2));
    kv(&"generic_opt_ne", same(s1, n1));
    let p1: Option<P> = Option::Some(P { x: 1 });
    let p2: Option<P> = Option::Some(P { x: 1 });
    let p3: Option<P> = Option::Some(P { x: 2 });
    kv(&"derive_eq", p1 == p2);
    kv(&"derive_ne", p1 == p3);
    if s1 == Option::Some(1) { println("if_eq=yes"); } else { println("if_eq=no"); }
    return 0;
}
'''
EXPECTED = {
    "some_eq": "true", "some_ne_val": "false", "none_eq": "true",
    "some_none": "false", "some_none_neq": "true",
    "inline_eq": "true", "str_eq": "true", "str_ne": "false",
    "list_eq": "true", "list_ne": "false", "nested_eq": "true",
    "nested_ne": "false", "ok_eq": "true", "ok_err": "false",
    "err_eq": "true", "err_ne": "false", "err_neq": "true",
    "in_list": "true", "in_list_ne": "false", "in_tuple": "true",
    "generic_opt": "true", "generic_opt_ne": "false",
    "derive_eq": "true", "derive_ne": "false", "if_eq": "yes",
}

DIAG_CASES = [
    # (name, source, must contain, must not contain, exact error lines or None)
    ("dup_overload_plain_name",
     "fn f() -> Int { return 1; }\nfn f() -> Int { return 2; }\n"
     "fn main() -> Int { return f(); }\n",
     ["duplicate overload of `f`"], ["$scope$"], None),
    ("ambiguous_plain_name",
     "fn f(x: Int) -> Int { return x; }\n"
     "fn f(x: Int) -> String { return \"hi\"; }\n"
     "fn main() -> Int { println(to_string(f(1))); return 0; }\n",
     ["ambiguous call to overloaded `f`"], ["$scope$"], None),
    ("cmp_chain_single_error",
     "fn main() -> Int { println(to_string(1 < 2 < 3)); return 0; }\n",
     ["cannot compare Bool with Int"], ["is not ordered"], 1),
    ("eq_mismatch_single_error",
     "fn main() -> Int { println(to_string(true == 1)); return 0; }\n",
     ["cannot compare Bool with Int"], ["does not support equality"], 1),
    ("suggest_name",
     "fn main() -> Int { let count = 1; println(to_string(cuont)); return 0; }\n",
     ["unknown name `cuont`; did you mean `count`?"], [], 1),
    ("suggest_function",
     "fn main() -> Int { printl(\"x\"); return 0; }\n",
     ["unknown function `printl`; did you mean `println`?"], [], 1),
    ("suggest_type",
     "fn main() -> Int { let x: Integr = 1; return x; }\n",
     ["unknown type `Integr`; did you mean `Int`?"], [], 1),
    ("suggest_field",
     "struct P { count: Int }\n"
     "fn main() -> Int { let p = P { count: 1 }; return p.cuont; }\n",
     ["has no field or property `cuont`; did you mean `count`?"], [], 1),
    ("suggest_field_literal",
     "struct P { count: Int }\n"
     "fn main() -> Int { let p = P { cuont: 1 }; return p.count; }\n",
     ["has no field `cuont`; did you mean `count`?"], [], None),
    ("suggest_variant",
     "enum E { Circle(Int), Square(Int) }\n"
     "fn main() -> Int { let e = E::Circl(1); return 0; }\n",
     ["has no variant `Circl`; did you mean `Circle`?"], [], 1),
    ("suggest_variant_pattern",
     "enum E { Circle(Int), Square(Int) }\n"
     "fn main() -> Int { let e = E::Circle(1); "
     "return match e { Circl(r) => r, Square(s) => s }; }\n",
     ["has no variant `Circl`; did you mean `Circle`?"], [], None),
    ("no_suggestion_when_far",
     "fn main() -> Int { let count = 1; println(to_string(zzzzzz)); return 0; }\n",
     ["unknown name `zzzzzz`"], ["did you mean"], 1),
]

with tempfile.TemporaryDirectory() as td:
    td = pathlib.Path(td)
    probe = td / "probe.yev"
    probe.write_text(PROBE)
    outputs = {}
    for label, extra in (("plain", []), ("opt", ["--opt"])):
        exe = td / f"probe_{label}"
        r = subprocess.run([str(YEVC), "build", str(probe), "-o", str(exe)]
                           + extra, capture_output=True, text=True, timeout=120)
        check(f"probe builds ({label})", r.returncode == 0)
        if r.returncode != 0:
            print(r.stdout, r.stderr)
            continue
        r = subprocess.run([str(exe)], capture_output=True, text=True,
                           timeout=30)
        outputs[label] = r.stdout
        got = dict(line.split("=", 1) for line in r.stdout.splitlines()
                   if "=" in line)
        for k, v in EXPECTED.items():
            check(f"eq {k}={v} ({label})", got.get(k) == v)
    if len(outputs) == 2:
        check("opt output == plain output",
              outputs["plain"] == outputs["opt"])
    r = subprocess.run([str(YEVC), "emit-asm-aarch64", str(probe)],
                       capture_output=True, text=True, timeout=120)
    check("aarch64 asm emits for Option/Result eq",
          r.returncode == 0 and "internal error" not in r.stderr)
    r = subprocess.run([str(YEVC), "emit-yir", str(probe)],
                       capture_output=True, text=True, timeout=120)
    check("yir emits for Option/Result eq",
          r.returncode == 0 and "internal error" not in r.stderr)

    for name, src, must, must_not, lines in DIAG_CASES:
        f = td / f"{name}.yev"
        f.write_text(src)
        r = subprocess.run([str(YEVC), "check", str(f)],
                           capture_output=True, text=True, timeout=60)
        out = r.stdout + r.stderr
        check(f"diag {name} rejected", r.returncode != 0)
        for m in must:
            check(f"diag {name} contains {m!r}", m in out)
        for m in must_not:
            check(f"diag {name} lacks {m!r}", m not in out)
        if lines is not None:
            errs = [ln for ln in out.splitlines() if "error[" in ln]
            check(f"diag {name} has {lines} error line(s)",
                  len(errs) == lines)

print(f"{'FAIL' if fails else 'PASS'} closure49-a "
      f"({len(fails)} failures)")
sys.exit(1 if fails else 0)
