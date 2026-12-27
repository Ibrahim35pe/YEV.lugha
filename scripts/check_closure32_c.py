#!/usr/bin/env python3
"""Closure batch 32 track C: stage 5 self-host umbrella.

Differential Stage 0 vs self-host parser/checker/compiler
for supertraits, generic trait methods, dyn associated-type
bindings/defaults/generic traits/Self methods/upcasts,
bound associated-type constraints, trait impls for builtin
generic owners (incl. std/core Clone), wide types in
generic/derive/multi-import contexts, exact float-to-wide
conversion, Array/List equality and printing rejects,
rich-import scoped shadowing, imported syntax positions,
and RAII drop temporaries/conditional moves/duplicates.
No new std units. NO push in this batch.
Run: python3 scripts/check_closure32_c.py
Env: TOOLS_DIR=<dir with parser/checker/compiler> YEVC=<stage0>
"""
import os, shutil, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
YEVC=Path(os.environ.get("YEVC", ROOT/"target"/"release"/"yevc" if (ROOT/"target"/"release"/"yevc").exists() else ROOT/"target"/"debug"/"yevc"))
TMP=ROOT/"target"/"check-tmp"/"closure32-c-check"
TOOLS=Path(os.environ.get("TOOLS_DIR", TMP/"tools"))
CHECKS=0; FAILURES=[]
def run(cmd,timeout=600):
 env=dict(os.environ); env["TMPDIR"]=str(TMP)
 r=subprocess.run(cmd,capture_output=True,text=True,timeout=timeout,env=env)
 return r.returncode,r.stdout,r.stderr
def check(label,cond,detail=""):
 global CHECKS; CHECKS+=1
 print(("[ok] " if cond else "[FAIL] ")+label+("" if cond else " "+detail))
 if not cond: FAILURES.append(label)
def build_tools():
 if os.environ.get("TOOLS_DIR"): return
 TOOLS.mkdir(parents=True,exist_ok=True)
 for name in ("parser","checker","compiler"):
  rc,out,err=run([str(YEVC),"build",str(ROOT/"selfhost"/f"{name}.yev"),"-o",str(TOOLS/name)])
  check(f"build self-host {name}",rc==0,err[-400:])
def fixture(name,files):
 d=TMP/name; shutil.rmtree(d,ignore_errors=True); d.mkdir(parents=True)
 for rel,src in files.items():
  p=d/rel; p.parent.mkdir(parents=True,exist_ok=True); p.write_text(src)
 return d
def diff(name,files,main="main.yev",want_override=None):
 d=fixture(name,files); m=d/main
 rc,out,err=run([str(YEVC),"build",str(m),"-o",str(d/"bin0")])
 if rc!=0: check(name,False,f"stage0 build: {err[-400:]}"); return
 rc,want,err=run([str(d/"bin0")])
 if want_override is not None: want=want_override
 ok=rc==0; detail=""
 for t in ("parser","checker"):
  rc2,o2,e2=run([str(TOOLS/t),str(m)])
  if rc2!=0: ok=False; detail+=f" {t}: {e2[-300:]}"
 rc2,o2,e2=run([str(TOOLS/"compiler"),str(m),str(d/"p.s")])
 if rc2!=0: ok=False; detail+=f" compiler: {e2[-300:]}"
 else:
  rc2,o2,e2=run(["cc","-nostdlib","-static",str(d/"p.s"),"-o",str(d/"bin1")])
  if rc2!=0: ok=False; detail+=f" link: {e2[-300:]}"
  else:
   rc2,got,e2=run([str(d/"bin1")])
   if got!=want: ok=False; detail+=f" stdout want {want!r} got {got!r}"
 check(name,ok,detail)
def reject(name,files,code,frag,tools=("checker","compiler")):
 d=fixture(name,files); m=d/"main.yev"
 rc,o,e=run([str(YEVC),"check",str(m)])
 ok=rc!=0 and code in e; detail="" if ok else f" stage0 rc={rc} {e[-300:]}"
 for t in tools:
  args=[str(TOOLS/t),str(m)]
  if t=="compiler": args.append(str(d/"p.s"))
  rc,o,e=run(args)
  if rc==0: ok=False; detail+=f" {t} accepted"
  elif frag not in e: ok=False; detail+=f" {t} frag missing: {e[-300:]}"
 check(name,ok,detail)
def fragment_sync():
 marker="// ---------- closure7: langtools desugar (self-host parity) ----------"
 frags={}
 for name in ("parser","checker","compiler"):
  s=(ROOT/"selfhost"/f"{name}.yev").read_text(); i=s.index(marker); j=s.index("\nfn main()",i); frag=s[i:j]
  # parser/checker keep pkg-leave branch; compiler resolves pkg imports.
  frag=frag.split("// ---------- wave 12/13")[0]
  import re
  frag=re.sub(r"fn checker_resolve_pkg.*?\n}\n","",frag,flags=re.S)
  frags[name]=frag
 check("langtools fragment sync parser==checker",frags["parser"]==frags["checker"])
 print("[info] compiler fragment differs only by pkg resolution branch (checked by closure9 script)")
def main():
 TMP.mkdir(parents=True,exist_ok=True); build_tools(); fragment_sync()
 diff('array_eq_var',{'main.yev': 'fn main() -> Int { let a: Array<Int, 2> = [1, 2]; let b: Array<Int, 2> = [1, 2];\n println(a == b); println(a != b); return 0; }'})
 diff('array_imported_shadow',{'a.yev': 'struct Array { n: Int, }', 'main.yev': 'import "a.yev";\nfn main() -> Int { let x = Array { n: 5 }; println(x.n); return 0; }'})
 diff('array_print_nested',{'main.yev': '\nfn main() -> Int { let a: Array<Int, 2> = [1, 2];\n println(to_string(a[0])); return 0; }'})
 diff('array_untyped',{'main.yev': '\nfn main() -> Int { let a: Array<Int, 3> = [1, 2, 3];\n println(a[0] + a[2]);\n let xs: List<Array<Int, 2>> = [[1, 2], [3, 4]];\n println(xs[1][0]);\n println(a == a); return 0; }'})
 diff('assoc_generic_owner_t',{'main.yev': '\ntrait Iter { type Item; fn next(self: &mut Self) -> Option<Self::Item>; }\nstruct Box<T> { v: T, }\nimpl Iter for Box<T> { type Item = T;\n fn next(self: &mut Self) -> Option<T> { return Option::Some(self.v); } }\nfn first<T: Iter>(it: &mut T) -> Option<T::Item> { return it.next(); }\nfn main() -> Int { var b = Box { v: 42 };\n println(match b.next() { Some(v) => v, None => 0 });\n println(match first(&mut b) { Some(v) => v, None => 0 }); return 0; }'})
 diff('bound_assoc_constraint',{'main.yev': '\ntrait Iter { type Item; fn next(self: &mut Self) -> Option<Self::Item>; }\nstruct Counter { n: Int, }\nimpl Iter for Counter { type Item = Int;\n fn next(self: &mut Self) -> Option<Int> { self.n += 1; return Option::Some(self.n); } }\nfn first<T: Iter<Item = Int>>(it: &mut T) -> T::Item {\n return match it.next() { Some(v) => v, None => 0 }; }\nfn main() -> Int { var c = Counter { n: 0 }; println(first(&mut c)); return 0; }'})
 diff('drop_temp_arg',{'main.yev': '\nstruct Res { n: Int, }\nimpl Res { fn drop(self: &mut Self) -> Unit { println(self.n); } }\nfn make(n: Int) -> Res { return Res { n: n }; }\nfn show(r: &Res) -> Int { return r.n; }\nfn main() -> Int { println(show(&make(7))); println("after"); return 0; }'})
 diff('drop_temp_stmt',{'main.yev': '\nstruct Res { n: Int, }\nimpl Res { fn drop(self: &mut Self) -> Unit { println(self.n); } }\nfn make(n: Int) -> Res { return Res { n: n }; }\nfn main() -> Int { make(3); println("after"); return 0; }'})
 diff('drop_temporary',{'main.yev': '\nstruct Res { n: Int, }\nimpl Res { fn drop(self: &mut Self) -> Unit { println(self.n); } }\nfn make(n: Int) -> Res { return Res { n: n }; }\nfn main() -> Int { println(make(1).n); println("after");\n let x = make(2).n + 10; println(x); return 0; }'})
 diff('dyn_binding',{'main.yev': '\ntrait Iter { type Item; fn next(self: &mut Self) -> Option<Self::Item>; }\nstruct Counter { n: Int, }\nimpl Iter for Counter { type Item = Int;\n fn next(self: &mut Self) -> Option<Int> { self.n += 1; return Option::Some(self.n); } }\nfn main() -> Int { var it: dyn Iter<Item = Int> = Counter { n: 0 };\n println(match it.next() { Some(v) => v, None => 0 }); return 0; }'})
 diff('dyn_default_assoc',{'main.yev': '\ntrait Iter { type Item = Int; fn next(self: &mut Self) -> Option<Self::Item>; }\nstruct Counter { n: Int, }\nimpl Iter for Counter { type Item = Int;\n fn next(self: &mut Self) -> Option<Int> { self.n += 1; return Option::Some(self.n); } }\nfn main() -> Int { var it: dyn Iter = Counter { n: 4 };\n println(match it.next() { Some(v) => v, None => 0 }); return 0; }'})
 diff('dyn_generic_trait',{'main.yev': '\ntrait Conv<T> { fn conv(self: &Self, x: T) -> T; }\nstruct S { n: Int, }\nimpl Conv<Int> for S { fn conv(self: &Self, x: Int) -> Int { return x + self.n; } }\nfn main() -> Int { let d: dyn Conv<Int> = S { n: 10 }; println(d.conv(5)); return 0; }'})
 diff('dyn_mut_self_upcast',{'main.yev': '\ntrait A { fn inc(self: &mut Self) -> Int; }\ntrait B: A { fn val(self: &Self) -> Int; }\nstruct S { n: Int, }\nimpl A for S { fn inc(self: &mut Self) -> Int { self.n += 1; return self.n; } }\nimpl B for S { fn val(self: &Self) -> Int { return self.n; } }\nfn main() -> Int { var d: dyn B = S { n: 10 }; var a: dyn A = d; println(a.inc()); return 0; }'})
 diff('dyn_self_arg',{'main.yev': '\ntrait Eq2 { fn same(self: &Self, other: &Self) -> Bool; fn val(self: &Self) -> Int; }\nstruct S { n: Int, }\nimpl Eq2 for S { fn same(self: &Self, other: &S) -> Bool { return self.n == other.n; }\n fn val(self: &Self) -> Int { return self.n; } }\nfn main() -> Int { let d: dyn Eq2 = S { n: 3 }; println(d.val()); return 0; }'})
 diff('dyn_self_return',{'main.yev': '\ntrait Dup { fn dup(self: &Self) -> Self; fn val(self: &Self) -> Int; }\nstruct S { n: Int, }\nimpl Dup for S { fn dup(self: &Self) -> S { return S { n: self.n * 2 }; }\n fn val(self: &Self) -> Int { return self.n; } }\nfn main() -> Int { let d: dyn Dup = S { n: 21 }; println(d.val()); return 0; }'})
 diff('dyn_upcast',{'main.yev': '\ntrait A { fn a(self: &Self) -> Int; }\ntrait B: A { fn b(self: &Self) -> Int; }\nstruct S { n: Int, }\nimpl A for S { fn a(self: &Self) -> Int { return self.n; } }\nimpl B for S { fn b(self: &Self) -> Int { return self.n + 1; } }\nfn show(x: dyn A) -> Int { return x.a(); }\nfn main() -> Int { let d: dyn B = S { n: 7 }; let a: dyn A = d; println(a.a());\n let d2: dyn B = S { n: 9 }; println(show(d2)); return 0; }'})
 diff('float_to_wide_big',{'main.yev': '\nfn main() -> Int { println(toInt128(1.0e30)); println(toUInt128(0.0 - 1.0));\n println(toInt128(0.0 - 2.9)); println(toUInt128(3.0e38)); return 0; }'})
 diff('float_wide_small',{'main.yev': 'fn main() -> Int { println(toInt128(2.9)); println(toUInt128(2.9));\n println(toInt128(0.0 - 2.9)); let f: Float = 3.5; println(toInt128(f)); return 0; }'})
 diff('generic_trait_method',{'main.yev': '\ntrait Conv { fn conv<U>(self: &Self, x: U) -> U; }\nstruct S { n: Int, }\nimpl Conv for S { fn conv<V>(self: &Self, x: V) -> V { return x; } }\nfn via<T: Conv>(x: &T) -> String { return x.conv::<String>("bound"); }\nfn main() -> Int { let s = S { n: 1 }; println(s.conv(42)); println(via(&s)); return 0; }'})
 diff('impl_list',{'main.yev': '\ntrait Named { fn name(self: &Self) -> String; }\nimpl Named for List<Int> { fn name(self: &Self) -> String { return "ints"; } }\nfn show<T: Named>(x: &T) -> String { return x.name(); }\nfn main() -> Int { let xs: List<Int> = [1, 2]; println(xs.name()); println(show(&xs)); return 0; }'})
 diff('impl_list_generic',{'main.yev': '\ntrait Named { fn name(self: &Self) -> String; }\nimpl Named for List<T> { fn name(self: &Self) -> String { return "list"; } }\nfn main() -> Int { let xs: List<Int> = [1]; println(xs.name());\n let ys: List<String> = ["a"]; println(ys.name()); return 0; }'})
 diff('impl_option_result_box',{'main.yev': '\ntrait Named { fn name(self: &Self) -> String; }\nimpl Named for Option<Int> { fn name(self: &Self) -> String { return "opt"; } }\nfn main() -> Int { let x: Option<Int> = Option::Some(1); println(x.name()); return 0; }'})
 diff('rich_visibility_scoped',{'a.yev': 'fn chosen() -> Int { return 1; }\nfn secret() -> Int { return 2; }', 'main.yev': 'import "a.yev" { chosen };\nfn main() -> Int { let secret = 5; println(secret); println(chosen()); return 0; }'})
 diff('supertrait',{'main.yev': '\ntrait A { fn a(self: &Self) -> Int; }\ntrait B: A { fn b(self: &Self) -> Int; }\nstruct S { n: Int, }\nimpl A for S { fn a(self: &Self) -> Int { return self.n; } }\nimpl B for S { fn b(self: &Self) -> Int { return self.n + 1; } }\nfn f<T: B>(x: &T) -> Int { return x.a() + x.b(); }\nfn main() -> Int { let s = S { n: 10 }; println(f(&s));\n let d: dyn B = S { n: 20 }; println(d.a()); println(d.b()); return 0; }'})
 diff('supertrait_assoc_constraint',{'main.yev': '\ntrait Iter { type Item; fn next(self: &mut Self) -> Option<Self::Item>; }\ntrait NamedIter: Iter<Item = Int> { fn name(self: &Self) -> String; }\nstruct Counter { n: Int, }\nimpl Iter for Counter { type Item = Int;\n fn next(self: &mut Self) -> Option<Int> { self.n += 1; return Option::Some(self.n); } }\nimpl NamedIter for Counter { fn name(self: &Self) -> String { return "c"; } }\nfn first<T: NamedIter>(it: &mut T) -> Int { return match it.next() { Some(v) => v, None => 0 }; }\nfn main() -> Int { var c = Counter { n: 0 }; println(first(&mut c));\n var d: dyn NamedIter = Counter { n: 5 };\n println(match d.next() { Some(v) => v, None => 0 }); println(d.name()); return 0; }'})
 diff('wide_generic',{'main.yev': '\nfn id<T>(x: T) -> T { return x; }\nstruct Box<T> { v: T, }\nfn main() -> Int { println(id(5i128)); println(id(6u128)); println(id(1.5f16));\n let b = Box { v: 7i128 }; println(b.v);\n let xs: List<Int128> = [1i128, 2i128]; println(xs[0] + xs[1]); return 0; }'})
 diff('wide_generic_annot',{'main.yev': 'fn id<T>(x: T) -> T { return x; }\nfn main() -> Int { let a: Int128 = id(5i128); println(a);\n let b: Float16 = id(1.5f16); println(b); return 0; }'})
 diff('wide_multi_import',{'a.yev': 'fn fa() -> Int128 { return 1i128; }', 'b.yev': 'fn fb() -> Int128 { return 2i128; }', 'main.yev': 'import "a.yev";\nimport "b.yev";\nfn main() -> Int { println(fa()); println(fb()); return 0; }'})
 diff('wide_reflect',{'main.yev': 'struct S { v: Int128, }\nfn main() -> Int { let a = S { v: 5i128 }; println(a.v); return 0; }'})
 reject('array_nested_len_bad',{'main.yev': 'fn main() -> Int { let xs: List<Array<Int, 2>> = [[1, 2], [3]]; println(xs[0][0]); return 0; }'},'E102','array literal has 1 element(s)')
 reject('array_print_fstr',{'main.yev': 'fn main() -> Int { let a: Array<Int, 2> = [1, 2]; println(f"{a}"); return 0; }'},'E102','`to_string` cannot convert Array<Int, 2>')
 reject('array_return_bad',{'main.yev': 'fn f() -> Array<Int, 3> { return [1, 2]; }\nfn main() -> Int { println(f()[0]); return 0; }'},'E102','array literal has 2 element(s)')
 reject('array_tostring',{'main.yev': 'fn main() -> Int { let a: Array<Int, 2> = [1, 2]; println(to_string(a)); return 0; }'},'E102','`to_string` cannot convert Array<Int, 2>')
 reject('array_var_len_bad',{'main.yev': 'fn main() -> Int { let xs: List<Int> = [1, 2]; let a: Array<Int, 3> = xs; println(a[0]); return 0; }'},'E102','expected Array<Int,3>')
 reject('drop_shadow',{'main.yev': '\nstruct Res { n: Int, }\nimpl Res { fn drop(self: &mut Self) -> Unit { println(self.n); } }\nfn main() -> Int { let a = Res { n: 1 }; let a = Res { n: 2 }; println("x"); return 0; }'},'E101','duplicate name `a` in this scope')
 reject('generic_assoc_fn',{'main.yev': '\ntrait Make { fn make<U>(x: U) -> U; }\nstruct S { n: Int, }\nimpl Make for S { fn make<V>(x: V) -> V { return x; } }\nfn main() -> Int { let x: Int = S::make(42); println(x); return 0; }'},'E102','is not a generic function')
 reject('imported_syntax_pos',{'a.yev': 'fn f() -> Int {\n return 1 +\n}\n', 'main.yev': 'import "a.yev";\nfn main() -> Int { println(1); return 0; }'},'E002','3:1')
 reject('reject_bound_assoc_wrong',{'main.yev': '\ntrait Iter { type Item; fn next(self: &mut Self) -> Option<Self::Item>; }\nstruct S { n: Int, }\nimpl Iter for S { type Item = String;\n fn next(self: &mut Self) -> Option<String> { return Option::Some("x"); } }\nfn first<T: Iter<Item = Int>>(it: &mut T) -> Int { return 0; }\nfn main() -> Int { var s = S { n: 0 }; println(first(&mut s)); return 0; }'},'E102','does not satisfy bound')
 reject('reject_dyn_binding_wrong',{'main.yev': '\ntrait Iter { type Item; fn next(self: &mut Self) -> Option<Self::Item>; }\nstruct S { n: Int, }\nimpl Iter for S { type Item = String;\n fn next(self: &mut Self) -> Option<String> { return Option::Some("x"); } }\nfn main() -> Int { var it: dyn Iter<Item = Int> = S { n: 0 }; return 0; }'},'E102','type mismatch in')
 reject('reject_dyn_downcast',{'main.yev': '\ntrait A { fn a(self: &Self) -> Int; }\ntrait B: A { fn b(self: &Self) -> Int; }\nstruct S { n: Int, }\nimpl A for S { fn a(self: &Self) -> Int { return self.n; } }\nimpl B for S { fn b(self: &Self) -> Int { return self.n; } }\nfn main() -> Int { let a: dyn A = S { n: 1 }; let b: dyn B = a; return 0; }'},'E102','type mismatch in')
 reject('reject_generic_method_dyn',{'main.yev': '\ntrait Conv { fn conv<U>(self: &Self, x: U) -> U; fn val(self: &Self) -> Int; }\nstruct S { n: Int, }\nimpl Conv for S { fn conv<V>(self: &Self, x: V) -> V { return x; }\n fn val(self: &Self) -> Int { return self.n; } }\nfn main() -> Int { let d: dyn Conv = S { n: 1 }; println(d.conv(42)); return 0; }'},'E205','cannot be dispatched through `dyn Conv`')
 reject('reject_missing_supertrait',{'main.yev': '\ntrait A { fn a(self: &Self) -> Int; }\ntrait B: A { fn b(self: &Self) -> Int; }\nstruct S { n: Int, }\nimpl B for S { fn b(self: &Self) -> Int { return 1; } }\nfn main() -> Int { return 0; }'},'E102','requires `impl A for S`')
 reject('rich_closure_shadow_leak',{'a.yev': 'fn chosen() -> Int { return 1; } fn secret() -> Int { return 2; }', 'main.yev': 'import "a.yev" { chosen }; fn main() -> Int { let g = |secret: Int| -> Int { return secret; }; println(g(5)); println(secret()); return 0; }'},'E101','unknown function `secret`')
 reject('rich_scope_leak',{'a.yev': 'fn chosen() -> Int { return 1; } fn secret() -> Int { return 2; }', 'main.yev': 'import "a.yev" { chosen }; fn f() -> Int { let secret = 5; return secret; } fn main() -> Int { println(f()); println(secret()); return 0; }'},'E101','unknown function `secret`')
 reject('wide_derive',{'main.yev': '\n@derive(Debug, Eq, Clone)\nstruct S { v: Int128, }\nfn main() -> Int { let a = S { v: 5i128 }; let b = a.clone();\n println(a == b); println(a.debug()); return 0; }'},'E101','Int128 has no method')
 reject('wide_derive_debug',{'main.yev': '@derive(Debug)\nstruct S { v: Int128, }\nfn main() -> Int { let a = S { v: 5i128 }; println(a.debug()); return 0; }'},'E101','Int128 has no method `debug`')
 reject('wide_derive_eq',{'main.yev': '@derive(Eq)\nstruct S { v: Int128, }\nfn main() -> Int { let a = S { v: 5i128 }; let b = S { v: 5i128 }; println(a == b); return 0; }'},'E101','Int128 has no method `eq`')
 diff('drop_conditional_move_exactly_once',{'main.yev': '\nstruct Res { n: Int, }\nimpl Res { fn drop(self: &mut Self) -> Unit { println(self.n); } }\nfn take(r: Res) -> Int { return r.n; }\nfn main() -> Int { var a = Res { n: 1 };\n if true { println(take(a)); } else { println(0); }\n println("end"); return 0; }'},want_override='1\nend\n')
 diff('drop_cond_else_exactly_once',{'main.yev': '\nstruct Res { n: Int, }\nimpl Res { fn drop(self: &mut Self) -> Unit { println(self.n); } }\nfn take(r: Res) -> Int { return r.n; }\nfn main() -> Int { var a = Res { n: 1 };\n if false { println(take(a)); } else { println(0); }\n println("end"); return 0; }'},want_override='0\nend\n1\n')
 diff("std_core_clone",{"main.yev":'import "'+str(ROOT/"std"/"core.yev")+'";\nfn main() -> Int { let xs: List<Int> = [1,2]; let ys = xs.clone(); println(ys[0] + ys[1]); let o: Option<Int> = Option::Some(3); let p = o.clone(); println(match p { Some(v) => v, None => 0 }); return 0; }'})
 for ex in ("closure29_d","closure30_a","closure30_b","closure32_c"):
  diff("example_"+ex,{"main.yev":(ROOT/"examples"/f"{ex}.yev").read_text()})
 print(f"{CHECKS-len(FAILURES)}/{CHECKS} checks passed")
 if FAILURES: print("FAILURES:",FAILURES); sys.exit(1)
if __name__=="__main__": main()
