#!/usr/bin/env python3
"""Closure batch 17 track E: language/compiler parity + counter audit.

Closes, with no new std units:
1. Operator overloading completed (chapter 8): bitwise/shift
   binary operators (`& | ^ << >>` -> bitand/bitor/bitxor/
   shl/shr) and unary `~` -> bitnot join add/sub/mul/div/rem/
   eq/ne/lt/le/gt/ge/neg/not.
2. Compound assignment through the operator method
   (`place += v` is `place = place.add(v)`, place evaluated
   once; receiver must be `&Self`, result the place type),
   for name, field, property and user-index places.
3. Index assignment through `set` (`g[i] = v` is
   `g.set(i, v)`, base and index evaluated once; index/value
   types are the method's), mirroring index reads via `get`;
   compound index assignment needs both.
4. AArch64 runtime/codegen parity with x86-64: the
   call-depth guard (yev_rt_depth_enter/exit, 60000 limit,
   clean exit 101) in every AArch64 function, and SIGPIPE
   ignored at entry on AArch64 and on the x86-64 libc entry
   (the x86-64 syscall entry already did).

Differential: operator form vs explicit method-call form must
print identical output; compound/index forms are compared
against hand-computed values. AArch64 is assemble-verified
with clang (no device/emulator here; phone proof is last).
Counter audit: 118 std units, the named (1) 5 / (2) 30 lists
re-checked against the tree; nothing is promoted.
Blocked tracks untouched: yev.net runtime (UTS #46/DNSSEC),
yev.device/media.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "release" / "yevc"
CHECKS = 0
FAILURES = []


def check(cond, label, detail=""):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"[ok] {label}")
    else:
        FAILURES.append(label)
        print(f"[FAIL] {label} {detail}")


def run_yevc(args, cwd):
    return subprocess.run(
        [str(YEVC)] + args, cwd=cwd, capture_output=True, text=True, timeout=180
    )


def build_run(tmp, name, src, extra=None):
    (tmp / f"{name}.yev").write_text(src)
    r = run_yevc(["build", f"{name}.yev", "-o", f"{name}.bin"] + (extra or []), tmp)
    if r.returncode != 0:
        return None, r.stdout + r.stderr
    r = subprocess.run(
        [str(tmp / f"{name}.bin")], capture_output=True, text=True, timeout=60
    )
    return r.stdout, r.stderr + f" rc={r.returncode}"


def check_src(tmp, name, src):
    (tmp / f"{name}.yev").write_text(src)
    return run_yevc(["check", f"{name}.yev"], tmp)


BITS = """
struct Bits { v: Int }
impl Bits {
    fn add(self: &Self, o: &Self) -> Bits { return Bits { v: self.v + o.v }; }
    fn sub(self: &Self, o: &Self) -> Bits { return Bits { v: self.v - o.v }; }
    fn mul(self: &Self, o: &Self) -> Bits { return Bits { v: self.v * o.v }; }
    fn bitand(self: &Self, o: &Self) -> Bits { return Bits { v: self.v & o.v }; }
    fn bitor(self: &Self, o: &Self) -> Bits { return Bits { v: self.v | o.v }; }
    fn bitxor(self: &Self, o: &Self) -> Bits { return Bits { v: self.v ^ o.v }; }
    fn shl(self: &Self, n: Int) -> Bits { return Bits { v: self.v << n }; }
    fn shr(self: &Self, n: Int) -> Bits { return Bits { v: self.v >> n }; }
    fn bitnot(self: &Self) -> Bits { return Bits { v: ~self.v }; }
}
"""


def main():
    if not YEVC.exists():
        print(f"yevc not built at {YEVC}; run cargo build --release first")
        return 1
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)

        # --- 1. bitwise/shift/bitnot operators, differential
        # against explicit method calls ---
        ops = BITS + """
fn main() -> Int {
    let a: Bits = Bits { v: 12 };
    let b: Bits = Bits { v: 10 };
    println((a & b).v);
    println((a | b).v);
    println((a ^ b).v);
    println((a << 2).v);
    println((a >> 2).v);
    println((~a).v);
    return 0;
}
"""
        explicit = BITS + """
fn main() -> Int {
    let a: Bits = Bits { v: 12 };
    let b: Bits = Bits { v: 10 };
    println(a.bitand(&b).v);
    println(a.bitor(&b).v);
    println(a.bitxor(&b).v);
    println(a.shl(2).v);
    println(a.shr(2).v);
    println(a.bitnot().v);
    return 0;
}
"""
        out_ops, err = build_run(tmp, "ops", ops)
        out_exp, err2 = build_run(tmp, "explicit", explicit)
        check(out_ops == "8\n14\n6\n48\n3\n-13\n", "bitwise/shift/bitnot values",
              f"{out_ops!r} {err}")
        check(out_ops == out_exp and out_ops is not None,
              "operator form == explicit method form", f"{out_exp!r} {err2}")

        # Integer bitwise/shift still builtin (no hijack).
        out, err = build_run(tmp, "intops", """
fn main() -> Int {
    var x: Int = 12;
    x &= 10;
    x <<= 2;
    println(x);
    println(~x);
    return 0;
}
""")
        check(out == "32\n-33\n", "integer bitwise/compound unchanged", f"{out!r} {err}")

        # --- 2. compound assignment through operator methods ---
        compound = BITS + """
struct Holder { inner: Bits }
fn main() -> Int {
    var e: Bits = Bits { v: 1 };
    let b: Bits = Bits { v: 10 };
    e += b;
    println(e.v);
    e -= b;
    println(e.v);
    e *= b;
    println(e.v);
    e &= Bits { v: 12 };
    println(e.v);
    e |= Bits { v: 3 };
    println(e.v);
    e ^= Bits { v: 15 };
    println(e.v);
    e <<= 2;
    println(e.v);
    e >>= 3;
    println(e.v);
    var h: Holder = Holder { inner: Bits { v: 5 } };
    h.inner += b;
    println(h.inner.v);
    return 0;
}
"""
        out, err = build_run(tmp, "compound", compound)
        check(out == "11\n1\n10\n8\n11\n4\n16\n2\n15\n",
              "compound assignment via operator methods (name+field)",
              f"{out!r} {err}")

        # Compound through a computed property (getter+setter).
        prop = BITS + """
struct Cell { v: Int }
impl Cell {
    get bits -> Bits { return Bits { v: self.v }; }
    set bits(value: Bits) { self.v = value.v; }
}
fn main() -> Int {
    var c: Cell = Cell { v: 7 };
    c.bits += Bits { v: 5 };
    println(c.v);
    return 0;
}
"""
        out, err = build_run(tmp, "prop", prop)
        check(out == "12\n", "compound assignment through property", f"{out!r} {err}")

        # --- 3. index assignment through set, compound via get+set ---
        index = """
struct Grid { v: Int }
impl Grid {
    fn get(self: &Self, i: Int) -> Int { return self.v + i; }
    fn set(self: &mut Self, i: Int, x: Int) -> Unit { self.v = x - i; }
}
struct Bag { total: Int }
impl Bag {
    fn get(self: &Self, k: String) -> Int { return self.total + k.len(); }
    fn set(self: &mut Self, k: String, x: Int) -> Unit {
        self.total = x - k.len();
    }
}
fn idx() -> Int { println(99); return 2; }
fn main() -> Int {
    var g: Grid = Grid { v: 5 };
    println(g[2]);
    g[2] = 20;
    println(g.v);
    g[idx()] += 10;
    println(g.v);
    var bag: Bag = Bag { total: 0 };
    bag["abcd"] = 10;
    println(bag.total);
    println(bag["ab"]);
    bag["a"] += 100;
    println(bag.total);
    return 0;
}
"""
        out, err = build_run(tmp, "index", index)
        # g: 7, set -> v=18, compound idx once (one 99):
        # get(2)=20, +10=30, set(2,30) -> v=28.
        # bag: total=6, get("ab")=8, compound get("a")=7 +100
        # =107, set("a",107) -> total=106.
        check(out == "7\n18\n99\n28\n6\n8\n106\n",
              "index set/get, String keys, index evaluated once",
              f"{out!r} {err}")

        # List index assignment/compound unchanged.
        out, err = build_run(tmp, "listidx", """
fn main() -> Int {
    var xs: List<Int> = [1, 2, 3];
    xs[1] = 20;
    xs[1] += 2;
    println(xs[1]);
    return 0;
}
""")
        check(out == "22\n", "list index assignment unchanged", f"{out!r} {err}")

        # --- error cases ---
        bad_byvalue = """
struct V { v: Int }
impl V {
    fn add(self: Self, o: &Self) -> V { return V { v: self.v + o.v }; }
}
fn main() -> Int {
    var a: V = V { v: 1 };
    a += V { v: 2 };
    return 0;
}
"""
        r = check_src(tmp, "bad_byvalue", bad_byvalue)
        check(r.returncode != 0 and "E102" in r.stderr
              and "self: &Self" in r.stderr,
              "compound with by-value receiver rejected with guidance",
              r.stderr)

        bad_nomethod = """
struct V { v: Int }
fn main() -> Int {
    var a: V = V { v: 1 };
    a += V { v: 2 };
    return 0;
}
"""
        r = check_src(tmp, "bad_nomethod", bad_nomethod)
        check(r.returncode != 0 and "is not defined for V" in r.stderr
              and "fn add" in r.stderr,
              "compound without method rejected with hint", r.stderr)

        bad_noset = """
struct G { v: Int }
impl G {
    fn get(self: &Self, i: Int) -> Int { return self.v + i; }
}
fn main() -> Int {
    var g: G = G { v: 1 };
    g[0] = 3;
    return 0;
}
"""
        r = check_src(tmp, "bad_noset", bad_noset)
        check(r.returncode != 0 and "cannot index G" in r.stderr
              and "fn set" in r.stderr,
              "index assignment without set rejected with hint", r.stderr)

        bad_noget = """
struct G { v: Int }
impl G {
    fn set(self: &mut Self, i: Int, x: Int) -> Unit { self.v = x; }
}
fn main() -> Int {
    var g: G = G { v: 1 };
    g[0] += 3;
    return 0;
}
"""
        r = check_src(tmp, "bad_noget", bad_noget)
        check(r.returncode != 0 and "needs `fn get" in r.stderr,
              "compound index without get rejected", r.stderr)

        bad_setrecv = """
struct G { v: Int }
impl G {
    fn set(self: &Self, i: Int, x: Int) -> Unit { }
}
fn main() -> Int {
    var g: G = G { v: 1 };
    g[0] = 3;
    return 0;
}
"""
        r = check_src(tmp, "bad_setrecv", bad_setrecv)
        check(r.returncode != 0 and "&mut Self" in r.stderr,
              "set with &Self receiver rejected", r.stderr)

        bad_bitwise = """
struct V { v: Int }
fn main() -> Int {
    let a: V = V { v: 1 };
    let b: V = V { v: 2 };
    println((a & b).v);
    return 0;
}
"""
        r = check_src(tmp, "bad_bitwise", bad_bitwise)
        check(r.returncode != 0 and "E102" in r.stderr,
              "bitwise without bitand still rejected", r.stderr)

        # --- 4. depth guard + SIGPIPE (x86-64 behaviour) ---
        deep = """
fn f(n: Int) -> Int { return f(n + 1); }
fn main() -> Int { println(f(0)); return 0; }
"""
        (tmp / "deep.yev").write_text(deep)
        r = run_yevc(["build", "deep.yev", "-o", "deep.bin"], tmp)
        check(r.returncode == 0, "deep recursion builds", r.stderr)
        r = subprocess.run([str(tmp / "deep.bin")], capture_output=True,
                           text=True, timeout=60)
        check(r.returncode == 101
              and "stack overflow (call depth limit)" in r.stderr,
              "deep recursion dies cleanly exit 101 (x86-64)",
              f"rc={r.returncode} {r.stderr!r}")

        finite = """
fn f(n: Int) -> Int {
    if n == 0 { return 0; }
    return f(n - 1) + 1;
}
fn main() -> Int { println(f(30000)); return 0; }
"""
        out, err = build_run(tmp, "finite", finite)
        check(out == "30000\n", "finite deep recursion under limit runs",
              f"{out!r} {err}")

        # SIGPIPE: print far more than a pipe buffer, close the
        # read end early; the process must not die by SIGPIPE
        # (-13), on either entry (syscall default, libc via cc).
        noisy = """
fn main() -> Int {
    var i: Int = 0;
    while i < 200000 {
        println(i);
        i += 1;
    }
    return 0;
}
"""
        (tmp / "noisy.yev").write_text(noisy)
        for label, extra in [("syscall", []), ("libc", ["--linker=cc"])]:
            r = run_yevc(["build", "noisy.yev", "-o", f"noisy_{label}.bin"]
                         + extra, tmp)
            check(r.returncode == 0, f"noisy builds ({label})", r.stderr)
            if r.returncode != 0:
                continue
            p = subprocess.Popen([str(tmp / f"noisy_{label}.bin")],
                                 stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True)
            p.stdout.readline()
            p.stdout.close()
            rc = p.wait(timeout=60)
            check(rc != -13, f"SIGPIPE ignored at entry ({label})",
                  f"rc={rc}")

        # --- AArch64 parity: emitted asm + assemble ---
        r = run_yevc(["emit-asm-aarch64", "deep.yev"], tmp)
        asm = r.stdout
        check(r.returncode == 0, "emit-asm-aarch64 runs", r.stderr)
        for needle in ["yev_rt_depth_enter:", "yev_rt_depth_exit:",
                       "yev_call_depth:", "yev_rt_ignore_sigpipe:",
                       "bl yev_rt_depth_enter", "bl yev_rt_depth_exit",
                       "bl yev_rt_ignore_sigpipe",
                       "stack overflow (call depth limit)"]:
            check(needle in asm, f"aarch64 asm contains {needle}")
        enters = asm.count("bl yev_rt_depth_enter")
        exits = asm.count("bl yev_rt_depth_exit")
        check(enters >= 2 and exits >= 2,
              "aarch64 depth guard in user fns (f + main)",
              f"enters={enters} exits={exits}")
        # Entry order: sigpipe before gc init before user main.
        entry = asm.rsplit("main:", 1)[-1]
        check(0 <= entry.find("bl yev_rt_ignore_sigpipe")
              < entry.find("bl yev_gc_init_main")
              < entry.find("bl yev_user_main"),
              "aarch64 entry order sigpipe < gc-init < user main")
        clang = shutil.which("clang")
        if clang:
            (tmp / "deep_a64.s").write_text(asm)
            r = subprocess.run(
                [clang, "--target=aarch64-linux-gnu", "-c",
                 str(tmp / "deep_a64.s"), "-o", str(tmp / "deep_a64.o")],
                capture_output=True, text=True, timeout=180)
            check(r.returncode == 0, "aarch64 asm assembles (clang)",
                  r.stderr[:2000])
        else:
            check(False, "clang available for aarch64 assemble check")

        # Runtime symbol parity: every yev_rt_* defined for
        # x86-64 (either runtime) is defined for AArch64, and
        # vice versa, excluding arch-internal helpers.
        import re

        def defined(*files):
            out = set()
            for f in files:
                for line in (ROOT / f).read_text().splitlines():
                    m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*):", line)
                    if m and m.group(1).startswith("yev_rt_"):
                        out.add(m.group(1))
            return out

        # Channel runtime is embedded asm in the codegens.
        x86 = defined("runtime/yev_rt.s", "runtime/yev_rt_syscall.s",
                      "src/codegen.rs")
        a64 = defined("runtime/yev_rt_aarch64.s",
                      "src/codegen_aarch64.rs")
        # Every yev_rt_* the checker/YIR/codegens reference by
        # name must be defined in both runtimes. The only
        # x86-only definitions are internal helpers
        # (memcpy/send_checked/write_all/write_checked) whose
        # AArch64 equivalents call libc directly / use
        # internal names; nothing references them by name.
        refs = set()
        for f in ["src/checker.rs", "src/yir.rs", "src/codegen.rs",
                  "src/codegen_aarch64.rs"]:
            refs |= {r for r in re.findall(r'"(yev_rt_[a-z0-9_]+)"',
                                           (ROOT / f).read_text())
                     if not r.endswith("_")}
        check(refs <= x86 and refs <= a64,
              "referenced yev_rt_* defined in both runtimes",
              f"missing x86={sorted(refs - x86)} "
              f"missing a64={sorted(refs - a64)}")
        check({"yev_rt_depth_enter", "yev_rt_depth_exit",
               "yev_rt_ignore_sigpipe"} <= x86 & a64,
              "depth guard + sigpipe symbols in both runtimes")
        check(a64 - x86 == set() and x86 - a64 == {
            "yev_rt_memcpy", "yev_rt_send_checked",
            "yev_rt_write_all", "yev_rt_write_checked",
            "yev_rt_thread_main"},
            "no other runtime symbol asymmetry",
            f"x86-only={sorted(x86 - a64)} a64-only={sorted(a64 - x86)}")

        # --- counter audit ---
        units = sorted(p.name for p in (ROOT / "std").glob("*.yev"))
        check(len(units) == 118, "std units still 118 (no new units)",
              f"{len(units)}")
        full = ["collections.yev", "time.yev", "data.yev", "json.yev",
                "localization.yev", "text.yev"]
        check(all(u in units for u in full),
              "(1) complete-in-full units present by name (5 libraries)")
        except_device_files = [
            "math.yev", "core.yev", "camera.yev", "location.yev",
            "haptics.yev", "secure_storage.yev", "files_share.yev",
            "maps.yev", "contacts_calendar.yev", "video.yev",
            "sensors.yev", "io.yev", "state.yev", "animation.yev",
            "ui.yev", "gfx.yev", "log.yev", "test.yev",
            "storage.yev", "db.yev", "security.yev", "crypto.yev",
            "concurrent.yev", "navigation.yev", "resource.yev",
            "accessibility.yev", "observability.yev",
            "android_transport15.yev",
        ]
        check(all(u in units for u in except_device_files),
              "(2) except-device file-backed units present by name",
              str([u for u in except_device_files if u not in units]))

        # std regression: importing a (1) complete-in-full
        # unit and using it still builds and runs.
        out, err = build_run(tmp, "stdreg", f"""
import "{ROOT}/std/collections.yev";
fn main() -> Int {{
    var m: StrIntMap = map_new();
    map_put(&mut m, &"a", 41);
    println(map_get_or(&m, &"a", 0) + 1);
    return 0;
}}
""")
        check(out == "42\n", "std/collections import still runs",
              f"{out!r} {err[:1000]}")

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("FAILURES:", FAILURES)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
