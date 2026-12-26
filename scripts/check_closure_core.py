#!/usr/bin/env python3
"""Closure pass for yev.core (spec ch20.1 + ch20 general rule).

Enumerates EVERY catalogued requirement of ch20.1 (8 operations)
plus the types they imply (TypeInfo, Any, Dynamic, Ref, Owned,
Clone, Default, Never) and the related clauses in ch7.1
(Any/Dynamic), ch11.2 (Owned), ch12.4 (assert/panic), ch14.3 /
mobile 4.5 (limited reflection), verifies each by running real
programs (valid, failing, and must-not-compile), and runs an
outside-developer trial using only the catalogued API surface.

Pinned signatures (ch20 signatures are preliminary): see the
header of std/core.yev and docs/closure-core.md.
"""
import os
import re
import subprocess
import sys
import tempfile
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
CORE = ROOT / "std" / "core.yev"
CHECKS = [0]

# ch20.1 catalogue: (catalogued name, YEV surface realising it)
CATALOGUE = [
    ("typeOf", ["typeOf", "type_of", "TypeInfo", "Any"]),
    ("clone", ["clone", "Clone"]),
    ("drop", ["drop", "Owned"]),
    ("assert", ["assert", "assert_opt"]),
    ("panic", []),  # language builtin: panic(&message) -> Never
    ("identity", ["identity"]),
    ("swap", ["swap", "Ref", "swapped"]),
    ("default", ["default", "Default"]),
]


def fail(msg):
    print("FAIL", msg)
    sys.exit(1)


def check(cond, msg):
    CHECKS[0] += 1
    if not cond:
        fail(msg)


def ensure_yevc():
    if YEVC.exists():
        return
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env.get("PATH", "")
    r = subprocess.run(["cargo", "build"], cwd=ROOT, env=env,
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-4000:], r.stderr[-4000:])
        fail("cargo build failed")


def build_and_run(src, name="prog"):
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        p = Path(td) / f"{name}.yev"
        exe = Path(td) / name
        p.write_text(src.replace("{core}", str(CORE)), encoding="utf-8")
        r = subprocess.run([str(YEVC), "build", str(p), "-o", str(exe)],
                           capture_output=True, text=True, cwd=ROOT)
        if r.returncode != 0:
            return ("compile", r.returncode, r.stdout + r.stderr)
        r2 = subprocess.run([str(exe)], capture_output=True, text=True)
        return ("run", r2.returncode, r2.stdout, r2.stderr)


def expect_kv(src, want, name):
    kind, code, out, *rest = build_and_run(src, name)
    check(kind == "run" and code == 0,
          f"{name}: expected clean run, got {kind} {code} {out} {rest}")
    got = {}
    for line in out.splitlines():
        if "=" in line:
            k, _, v = line.partition("=")
            got[k] = v
    for k, v in want.items():
        check(got.get(k) == v, f"{name} {k}: got {got.get(k)!r} want {v!r}")
    return got


def expect_panic(src, want_stderr, name):
    kind, code, out, *rest = build_and_run(src, name)
    err = rest[0] if rest else ""
    check(kind == "run" and code == 101,
          f"{name}: expected panic exit 101, got {kind} {code} {out} {err}")
    check(err.strip() == want_stderr,
          f"{name}: stderr {err.strip()!r} want {want_stderr!r}")


def expect_compile_error(src, needle, name):
    kind, code, out, *rest = build_and_run(src, name)
    check(kind == "compile" and code != 0,
          f"{name}: expected compile error, got {kind} {code} {out}")
    check(needle in out, f"{name}: error {out!r} lacks {needle!r}")
    check("panicked at" not in out,
          f"{name}: compiler panicked instead of diagnosing: {out!r}")


MAIN = r'''
import "{core}";

@derive(Clone, Default, Debug)
struct Point { x: Int, tags: List<String> }

@derive(Clone, Default, Debug)
enum Shape { Circle(Int), Square }

struct Manual { n: Int }
impl Clone for Manual {
    fn clone(self: &Self) -> Self { return Manual { n: self.n }; }
}
impl Default for Manual {
    fn default() -> Self { return Manual { n: 7 }; }
}

fn duplicate<T: Clone>(v: &T) -> (T, T) {
    return (clone(v), clone(v));
}
fn fresh<T: Default>() -> T {
    return default();
}

fn main() -> Int {
    // identity: scalars, strings, lists (move), Copy keeps original
    println("id_int=" + to_string(identity(41) + 1));
    println("id_str=" + identity("hi"));
    var xs: List<Int> = [1, 2];
    var ys = identity(xs);
    ys.push(3);
    println("id_list=" + to_string(ys.len()));
    var n = 5;
    println("id_copy=" + to_string(identity(n) + n));

    // clone: independence at every level
    var s = "hi";
    var t = clone(&s);
    t += "!";
    println("clone_str=" + s + "/" + t);
    var nested: List<List<String>> = [["a"], ["b"]];
    var nested2 = clone(&nested);
    nested2[0].push("z");
    nested2[1] = ["changed"];
    println("clone_nested=" + to_string(nested[0].len()) + "/"
        + nested[1][0] + "/" + to_string(nested2[0].len()));
    var opts: List<Option<String>> = [Option::Some("x"), Option::None];
    var opts2 = clone(&opts);
    match &opts2[0] {
        Some(v) => println("clone_opt=" + v),
        None => println("clone_opt=none")
    };
    let res: Result<Int, String> = Result::Err("bad");
    match clone(&res) {
        Ok(v) => println("clone_res=" + to_string(v)),
        Err(e) => println("clone_res=" + e)
    };
    // clone preserves -0.0 and NaN; Int extremes survive
    let neg_zero = clone(&(0.0 / (0.0 - 1.0)));
    println("clone_negzero=" + to_string(1.0 / neg_zero < 0.0));
    let nan = 0.0 / 0.0;
    println("clone_nan=" + to_string(clone(&nan) != clone(&nan)));
    println("clone_max=" + to_string(clone(&9223372036854775807)));
    println("clone_f32=" + to_string(clone(&1.5f32) == 1.5f32));
    println("clone_byte=" + to_string(clone(&255u8) == 255u8));
    println("clone_char=" + to_string(clone(&'é')));
    let (d1, d2) = duplicate(&"ab");
    println("dup=" + d1 + d2);
    // derived + manual Clone/Default satisfy the bounds
    var p = Point { x: 1, tags: ["a"] };
    var q = clone(&p);
    q.tags.push("b");
    println("derive_clone=" + to_string(p.tags.len()) + "/"
        + to_string(q.tags.len()));
    println("derive_default=" + default::<Point>().debug());
    println("enum_clone=" + clone(&Shape::Circle(5)).debug());
    println("enum_default=" + default::<Shape>().debug());
    println("manual=" + to_string(clone(&Manual { n: 3 }).n)
        + "/" + to_string(default::<Manual>().n));
    println("fresh_int=" + to_string(fresh::<Int>()));

    // default: every core type, turbofish and inference, in
    // sequence (regression: stale generic-owner cache)
    let dl: List<Int> = default();
    println("def_list=" + to_string(dl.len()));
    println("def_bool=" + to_string(default::<Bool>()));
    println("def_float=" + to_string(default::<Float>() == 0.0));
    println("def_char_len=" + to_string(to_string(default::<Char>()).len()));
    println("def_str=" + to_string(default::<String>().len()));
    let dopt: Option<String> = default();
    match dopt {
        Some(v) => println("def_opt=" + v),
        None => println("def_opt=none")
    };
    println("def_i8=" + to_string(default::<Int8>() == 0i8));
    println("def_u64=" + to_string(default::<UInt64>() == 0u64));
    println("def_f32=" + to_string(default::<Float32>() == 0.0f32));
    println("def_any=" + any_kind_name(&default::<Any>()));
    println("def_dyn=" + dynamic_kind_name(&default::<Dynamic>()));
    println("def_ref=" + to_string(default::<Ref<Int>>().value));
    println("def_owned=" + to_string(
        owned_into_inner(default::<Owned<String>>()).len()));
    println("def_typeinfo=" + type_info_to_string(&default::<TypeInfo>()));
    let du: Unit = default();
    println("def_unit=ok");

    // swap / Ref cells: exchange, aliasing, self-swap via alias
    var a: Ref<Int> = ref_new(1);
    var b: Ref<Int> = ref_new(2);
    swap(&mut a, &mut b);
    println("swap=" + to_string(a.value) + "/" + to_string(b.value));
    var alias = a;
    alias.value = 99;
    println("alias=" + to_string(a.value));
    swap(&mut a, &mut alias);
    println("self_swap=" + to_string(a.value));
    var sa: Ref<String> = ref_new("left");
    var sb: Ref<String> = ref_new("right");
    swap(&mut sa, &mut sb);
    println("swap_str=" + sa.value + "/" + sb.value);
    println("ref_value=" + to_string(ref_value(&a)));
    ref_set(&mut a, 10);
    println("ref_replace=" + to_string(ref_replace(&mut a, 20))
        + "/" + to_string(a.value));
    ref_update(&mut a, |v: &Int| -> Int { return v + 1; });
    println("ref_update=" + to_string(a.value));
    let (y2, x2) = swapped(10, 20);
    println("swapped=" + to_string(x2) + "/" + to_string(y2));
    var cell = ref_new([1, 2]);
    var cell2 = clone(&cell);
    cell2.value.push(3);
    println("ref_clone=" + to_string(cell.value.len()) + "/"
        + to_string(cell2.value.len()));

    // drop / Owned
    var owned: Owned<String> = owned_new("resource");
    println("owned_value=" + owned_value(&owned));
    drop(owned);
    drop_value("temp");
    drop_value(42);
    println("after_drop=ok");
    println("owned_inner=" + owned_into_inner(owned_new("inner")));

    // assert passing forms (imported default argument included)
    assert(true);
    assert(1 == 1, "math");
    assert_opt(true, Option::None);
    assert_opt(true, Option::Some("ok"));
    println("asserts=ok");

    // typeOf / Any: every kind, checked access, no coercion
    println("typeof_unit=" + typeOf(any_unit()).name);
    println("typeof_bool=" + typeOf(any_bool(true)).kind);
    println("typeof_int=" + typeOf(any_int(3)).name);
    println("typeof_float=" + type_of(&any_float(1.5)).name);
    println("typeof_char=" + typeOf(any_char('x')).name);
    println("typeof_str=" + typeOf(any_string(&"s")).name);
    println("typeof_list=" + typeOf(any_list([])).name);
    let profile = any_map(&["name", "age", "admin"],
        &[any_string(&"ib"), any_int(30), any_bool(true)]);
    println("typeof_map=" + typeOf(clone(&profile)).name);
    println("any_display=" + any_to_string(&profile));
    match any_map_get(&profile, &"age") {
        Some(v) => {
            match any_as_int(&v) {
                Some(i) => println("any_age=" + to_string(i)),
                None => println("any_age=wrong")
            };
            match any_as_float(&v) {
                Some(f) => println("any_coerce=yes"),
                None => println("any_coerce=no")
            };
        },
        None => println("any_age=missing")
    };
    println("any_has=" + to_string(any_map_has(&profile, &"name"))
        + "/" + to_string(any_map_has(&profile, &"nope")));
    println("any_map_len=" + to_string(any_map_len(&profile))
        + "/" + to_string(any_map_len(&any_int(1))));
    let lst = any_list([any_int(1), any_string(&"two"), any_bool(false)]);
    println("any_list=" + any_to_string(&lst));
    println("any_list_len=" + to_string(any_list_len(&lst))
        + "/" + to_string(any_list_len(&any_int(1))));
    match any_list_get(&lst, 1) {
        Some(v) => println("any_elem=" + any_to_string(&v)),
        None => println("any_elem=missing")
    };
    match any_list_get(&lst, 0 - 1) {
        Some(v) => println("any_neg=found"),
        None => println("any_neg=none")
    };
    // any_eq: structural, NaN unequal, -0.0 == 0.0, order matters
    println("any_eq=" + to_string(any_eq(&profile, &clone(&profile))));
    println("any_eq_nan=" + to_string(
        any_eq(&any_float(nan), &any_float(nan))));
    println("any_eq_zero=" + to_string(
        any_eq(&any_float(0.0 / (0.0 - 1.0)), &any_float(0.0))));
    println("any_eq_kind=" + to_string(
        any_eq(&any_int(1), &any_float(1.0))));
    // any_map pairing: truncation + duplicate first-wins
    let trunc = any_map(&["a", "b", "c"], &[any_int(1)]);
    println("any_trunc=" + to_string(any_map_len(&trunc)));
    let dup = any_map(&["k", "k"], &[any_int(1), any_int(2)]);
    match any_map_get(&dup, &"k") {
        Some(v) => println("any_dup=" + any_to_string(&v)),
        None => println("any_dup=missing")
    };
    // Any clone independence
    var box1 = any_list([any_list([any_int(1)])]);
    var box2 = clone(&box1);
    match any_list_get(&box2, 0) {
        Some(inner) => println("any_clone=" + any_to_string(&inner)),
        None => println("any_clone=missing")
    };

    // Dynamic: checked extraction only
    let dyn = dynamic_string(&"hello");
    println("dyn_type=" + dynamic_type_of(&dyn).name);
    match dynamic_as_string(&dyn) {
        Some(v) => println("dyn_str=" + v),
        None => println("dyn_str=wrong")
    };
    match dynamic_as_int(&dyn) {
        Some(i) => println("dyn_int=" + to_string(i)),
        None => println("dyn_int=none")
    };
    println("dyn_is=" + to_string(dynamic_is_string(&dyn))
        + "/" + to_string(dynamic_is_int(&dyn)));
    println("dyn_eq=" + to_string(
        dynamic_eq(&dynamic_int(7), &dynamic_int(7))));

    // TypeInfo + compile-time reflection bridge
    let info = type_info_struct(&type_name!(Point), &field_names!(Point));
    println("info=" + type_info_to_string(&info) + "/"
        + to_string(info.field_count) + "/"
        + to_string(type_info_is(&info, &"Point")));
    let einfo = type_info_enum(&type_name!(Shape), &variant_names!(Shape));
    println("einfo=" + type_info_to_string(&einfo) + "/"
        + to_string(einfo.variant_count));
    println("info_eq=" + to_string(type_info_eq(&info, &clone(&info))));
    println("info_prim=" + type_info_to_string(&type_info_int()) + "/"
        + to_string(type_info_int().is_copy) + "/"
        + to_string(type_info_string().is_copy));
    return 0;
}
'''

WANT = {
    "id_int": "42", "id_str": "hi", "id_list": "3", "id_copy": "10",
    "clone_str": "hi/hi!", "clone_nested": "1/b/2", "clone_opt": "x",
    "clone_res": "bad", "clone_negzero": "true", "clone_nan": "true",
    "clone_max": "9223372036854775807", "clone_f32": "true",
    "clone_byte": "true", "clone_char": "é", "dup": "abab",
    "derive_clone": "1/2", "derive_default": "Point { x: 0, tags: [] }",
    "enum_clone": "Circle(5)", "enum_default": "Circle(0)",
    "manual": "3/7", "fresh_int": "0",
    "def_list": "0", "def_bool": "false", "def_float": "true",
    "def_char_len": "1", "def_str": "0", "def_opt": "none",
    "def_i8": "true", "def_u64": "true", "def_f32": "true",
    "def_any": "unit", "def_dyn": "unit", "def_ref": "0",
    "def_owned": "0", "def_typeinfo": " (unknown)", "def_unit": "ok",
    "swap": "2/1", "alias": "99", "self_swap": "99",
    "swap_str": "right/left", "ref_value": "99",
    "ref_replace": "10/20", "ref_update": "21", "swapped": "10/20",
    "ref_clone": "2/3",
    "owned_value": "resource", "after_drop": "ok",
    "owned_inner": "inner", "asserts": "ok",
    "typeof_unit": "Unit", "typeof_bool": "bool", "typeof_int": "Int",
    "typeof_float": "Float", "typeof_char": "Char",
    "typeof_str": "String", "typeof_list": "List<Any>",
    "typeof_map": "Map<String, Any>",
    "any_display": "{name: ib, age: 30, admin: true}",
    "any_age": "30", "any_coerce": "no", "any_has": "true/false",
    "any_map_len": "3/-1", "any_list": "[1, two, false]",
    "any_list_len": "3/-1", "any_elem": "two", "any_neg": "none",
    "any_eq": "true", "any_eq_nan": "false", "any_eq_zero": "true",
    "any_eq_kind": "false", "any_trunc": "1", "any_dup": "1",
    "any_clone": "[1]",
    "dyn_type": "String", "dyn_str": "hello", "dyn_int": "none",
    "dyn_is": "true/false", "dyn_eq": "true",
    "info": "Point (struct)/2/true", "einfo": "Shape (enum)/2",
    "info_eq": "true", "info_prim": "Int (int)/true/false",
}

TRIAL = r'''
import "{core}";
// Outside-developer trial: a small settings store built only
// on the catalogued core surface.
@derive(Clone, Default, Debug)
struct Settings { volume: Int, muted: Bool, label: String }

fn load(raw: &Dynamic) -> Settings {
    var out: Settings = default();
    match dynamic_as_int(raw) {
        Some(v) => { out.volume = v; },
        None => { }
    };
    return out;
}

fn main() -> Int {
    var current: Ref<Settings> = ref_new(load(&dynamic_int(8)));
    var backup: Ref<Settings> = ref_new(clone(&current.value));
    assert(current.value.volume == 8, "loaded volume");
    current.value.volume = 3;
    swap(&mut current, &mut backup);
    println("volume=" + to_string(current.value.volume));
    println("backup=" + to_string(backup.value.volume));
    let snapshot = any_map(&["volume", "muted"],
        &[any_int(current.value.volume), any_bool(current.value.muted)]);
    println("snapshot=" + any_to_string(&snapshot));
    println("kind=" + type_of(&snapshot).kind);
    let owned: Owned<Settings> = owned_new(clone(&current.value));
    drop(owned);
    println("done=" + identity("yes"));
    return 0;
}
'''


def main():
    ensure_yevc()
    src = CORE.read_text(encoding="utf-8")
    # Catalogue surface present in std/core.yev.
    for catalogued, surface in CATALOGUE:
        for name in surface:
            check(re.search(rf"\b{re.escape(name)}\b", src) is not None,
                  f"catalogue {catalogued}: {name} missing from std/core.yev")
    # Ch20 general rule: every public fn states effect/errors/cost
    # in its leading comment; permissions stated in the header.
    check("Permissions are none throughout" in src,
          "header must state permission requirements")
    lines = src.splitlines()
    fn_count = 0
    for i, line in enumerate(lines):
        m = re.match(r"fn ([A-Za-z_][A-Za-z0-9_]*)", line)
        if not m:
            continue
        fn_count += 1
        above = "\n".join(lines[max(0, i - 16):i]).lower()
        check("cost" in above and "error" in above,
              f"{m.group(1)}: leading comment must state errors and cost")
    check(fn_count >= 80, f"expected the full core surface, found {fn_count} fns")

    expect_kv(MAIN, WANT, "core_main")
    expect_kv(TRIAL, {
        "volume": "8", "backup": "3",
        "snapshot": "{volume: 8, muted: false}",
        "kind": "map", "done": "yes",
    }, "core_trial")

    # panic / assert failure paths: exit 101 + exact diagnostic.
    expect_panic(
        'import "{core}";\nfn main() -> Int { assert(false); return 0; }',
        "yev panic: assertion failed", "assert_fail")
    expect_panic(
        'import "{core}";\nfn main() -> Int { assert(1 == 2, "math broke"); return 0; }',
        "yev panic: assertion failed: math broke", "assert_fail_msg")
    expect_panic(
        'import "{core}";\nfn main() -> Int { assert_opt(false, Option::Some("why")); return 0; }',
        "yev panic: assertion failed: why", "assert_opt_fail")
    expect_panic(
        'import "{core}";\nfn f(x: Int) -> Int { if x < 0 { panic(&"negative"); } return x; }\n'
        'fn main() -> Int { let y: Int = panic(&"boom"); return y; }',
        "yev panic: boom", "panic_never")

    # Must-not-compile: ownership, bounds, borrow rules.
    expect_compile_error(
        'import "{core}";\nfn main() -> Int { var o = owned_new("x"); drop(o); println(o.value); return 0; }',
        "use of moved value", "use_after_drop")
    expect_compile_error(
        'import "{core}";\nfn main() -> Int { var s = "x"; drop_value(s); println(s); return 0; }',
        "use of moved value", "use_after_drop_value")
    expect_compile_error(
        'import "{core}";\nstruct P { x: Int }\nfn main() -> Int { var p = P { x: 1 }; var q = clone(&p); return 0; }',
        "does not implement trait `Clone`", "clone_non_clone")
    expect_compile_error(
        'import "{core}";\nstruct P { x: Int }\nfn main() -> Int { var xs: List<P> = [P { x: 1 }]; var ys = clone(&xs); return 0; }',
        "does not implement trait `Clone`", "clone_list_non_clone")
    expect_compile_error(
        'import "{core}";\nstruct P { x: Int }\nfn main() -> Int { var xs: List<P> = [P { x: 1 }]; var ys = xs.clone(); return 0; }',
        "does not implement trait `Clone`", "clone_list_direct_non_clone")
    expect_compile_error(
        'import "{core}";\nstruct P { x: Int }\nfn main() -> Int { println(default::<P>().x); return 0; }',
        "does not implement trait `Default`", "default_non_default")
    expect_compile_error(
        'import "{core}";\nfn main() -> Int { let r: Result<Int, String> = default(); return 0; }',
        "does not implement trait `Default`", "default_result")
    expect_compile_error(
        'import "{core}";\nfn main() -> Int { var a: Ref<Int> = ref_new(1); swap(&mut a, &mut a); return 0; }',
        "borrow", "swap_same_var")
    expect_compile_error(
        'import "{core}";\nfn main() -> Int { var x = 1; var y = 2; swap(&mut x, &mut y); return 0; }',
        "cannot infer", "swap_plain_ints")
    expect_compile_error(
        'import "{core}";\nfn main() -> Int { var s = "x"; var t = identity(s); println(s); return 0; }',
        "use of moved value", "identity_move")

    print(f"check_closure_core PASSED ({CHECKS[0]} checks, "
          f"{len(CATALOGUE)} catalogued requirements, {fn_count} core fns)")


if __name__ == "__main__":
    main()
