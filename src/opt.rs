//! YIR optimizer (`yevc build --opt`).
//!
//! Passes, all semantics-preserving under YEV's checked arithmetic
//! (overflow / division by zero / bad shift trap with exit 101, so a
//! transformation is only applied when it provably cannot remove or
//! introduce such a trap):
//!
//! * small-function inlining (non-recursive callees only; a callee that
//!   can reach its caller through the call graph is never inlined, so
//!   recursion — direct or mutual — keeps real calls). Inlined `ret`
//!   becomes a store to a fresh result local plus a branch, so the
//!   call-depth guard stays balanced (the inlined call simply does not
//!   consume a depth level, like any inliner).
//! * constant folding (existing) — never folds a trapping operation.
//! * algebraic simplification (identities / annihilators / `x-x`,
//!   `x^x`, self-comparisons for Int/Bool, `x*-1`/`0-x`/`x/-1` to
//!   `neg.checked`, double negation). Float identities are *not*
//!   applied (`x+0.0` changes `-0.0`, NaN payloads are observable
//!   through printing), and neither are strength reductions that
//!   would drop an overflow trap (`x*2` is not `x<<1` here).
//! * block-local CSE for pure/trapping-but-already-executed
//!   expressions and local loads (invalidated by stores/calls).
//! * local value propagation: a CFG dataflow that proves a local
//!   holds a specific SSA temp on every path, turning loads into
//!   aliases of that temp. Locals whose address is ever taken are
//!   never tracked.
//! * branch simplification (constant condition, both-arms-same,
//!   `br.cond (not x)` arm swap, jump threading through
//!   single-`br` blocks).
//! * unreachable-code elimination, dead-store elimination for scalar
//!   locals (CFG liveness), dead pure-temp elimination, and
//!   dead-function elimination (functions unreachable from `main`
//!   through `call`/`FnAddr`; only when a `main` exists).
//!
//! Alias rewrites rely on YIR's structured lowering (a temp's
//! definition dominates its uses); the local-propagation pass
//! additionally guards on program order so the YIR verifier's
//! use-after-definition rule always holds.

use crate::ast::BinOp;
use crate::checker::Type;
use crate::yir::{Inst, Local, Temp, YirFn, YirModule};
use std::collections::{HashMap, HashSet};

/// What the optimizer did, for `--opt-stats` and tests.
#[derive(Clone, Copy, Default, Debug)]
pub struct OptStats {
    pub inlined: usize,
    pub dead_fns: usize,
    pub folded: usize,
    pub algebraic: usize,
    pub cse: usize,
    pub local_prop: usize,
    pub branches: usize,
    pub unreachable: usize,
    pub dead_stores: usize,
    pub dead_insts: usize,
}

impl OptStats {
    pub fn total(&self) -> usize {
        self.inlined
            + self.dead_fns
            + self.folded
            + self.algebraic
            + self.cse
            + self.local_prop
            + self.branches
            + self.unreachable
            + self.dead_stores
            + self.dead_insts
    }
}

impl std::fmt::Display for OptStats {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "inlined={} dead_fns={} folded={} algebraic={} cse={} \
             local_prop={} branches={} unreachable={} dead_stores={} \
             dead_insts={}",
            self.inlined,
            self.dead_fns,
            self.folded,
            self.algebraic,
            self.cse,
            self.local_prop,
            self.branches,
            self.unreachable,
            self.dead_stores,
            self.dead_insts
        )
    }
}

const MAX_INLINE_INSTS: usize = 40;
const MAX_CALLER_INSTS: usize = 3000;
const MAX_INLINES: usize = 256;

pub fn optimize(module: &mut YirModule) -> OptStats {
    let mut stats = OptStats::default();
    // Inline, simplify (which shrinks callees), inline again: a chain
    // of small wrappers collapses over a few cycles.
    for _ in 0..3 {
        let before = stats.inlined;
        inline_module(module, &mut stats);
        for f in &mut module.fns {
            optimize_fn(f, &mut stats);
        }
        if stats.inlined == before {
            break;
        }
    }
    stats.dead_fns += eliminate_dead_fns(module);
    stats
}

fn optimize_fn(f: &mut YirFn, stats: &mut OptStats) {
    for _ in 0..16 {
        let mut round = 0;
        let n = fold_constants(f);
        stats.folded += n;
        round += n;
        let n = algebraic(f);
        stats.algebraic += n;
        round += n;
        let n = cse(f);
        stats.cse += n;
        round += n;
        let n = local_prop(f);
        stats.local_prop += n;
        round += n;
        let n = simplify_branches(f);
        stats.branches += n;
        round += n;
        let n = remove_unreachable(f);
        stats.unreachable += n;
        round += n;
        let n = remove_dead_stores(f);
        stats.dead_stores += n;
        round += n;
        let n = remove_dead_pure(f);
        stats.dead_insts += n;
        round += n;
        if round == 0 {
            break;
        }
    }
}

// ---------------------------------------------------------------------
// Shared helpers
// ---------------------------------------------------------------------

fn inst_uses(inst: &Inst) -> Vec<Temp> {
    match inst {
        Inst::StoreLocal(_, t) => vec![*t],
        Inst::Bin(_, _, a, b, _)
        | Inst::BinWrap(_, _, a, b, _)
        | Inst::BinOverflow(_, _, a, b, _) => vec![*a, *b],
        Inst::Neg(_, a, _)
        | Inst::Not(_, a)
        | Inst::ToFloat(_, a)
        | Inst::ToInt(_, a)
        | Inst::Convert(_, a, _, _) => vec![*a],
        Inst::Call(_, _, args, _, _) => args.clone(),
        Inst::CallIndirect(_, callee, args, _, _) => {
            let mut v = vec![*callee];
            v.extend(args.iter().copied());
            v
        }
        Inst::RtCall(_, _, args, _) => args.clone(),
        Inst::FieldLoad(_, base, _, _) => vec![*base],
        Inst::FieldStore(base, _, val) => vec![*base, *val],
        Inst::FieldAddr(_, base, _) => vec![*base],
        Inst::BrCond(c, _, _) => vec![*c],
        Inst::Ret(t, _) => t.iter().copied().collect(),
        _ => Vec::new(),
    }
}

fn inst_def(inst: &Inst) -> Option<Temp> {
    match inst {
        Inst::ConstInt(t, _)
        | Inst::ConstFloat(t, _)
        | Inst::ConstFloat32(t, _)
        | Inst::ConstBool(t, _)
        | Inst::ConstStr(t, _)
        | Inst::LoadLocal(t, _)
        | Inst::AddrLocal(t, _)
        | Inst::FnAddr(t, _)
        | Inst::AllocBox(t, _)
        | Inst::Bin(t, _, _, _, _)
        | Inst::BinWrap(t, _, _, _, _)
        | Inst::BinOverflow(t, _, _, _, _)
        | Inst::Neg(t, _, _)
        | Inst::Not(t, _)
        | Inst::ToFloat(t, _)
        | Inst::ToInt(t, _)
        | Inst::Convert(t, _, _, _)
        | Inst::Call(t, _, _, _, _)
        | Inst::CallIndirect(t, _, _, _, _)
        | Inst::RtCall(t, _, _, _)
        | Inst::FieldLoad(t, _, _, _)
        | Inst::FieldAddr(t, _, _) => Some(*t),
        _ => None,
    }
}

/// Rewrite every temp use in `inst` through `map` (single step; the
/// caller resolves chains into `map` first when needed).
fn rewrite_uses(inst: &mut Inst, map: &HashMap<Temp, Temp>) {
    let r = |t: &mut Temp| {
        if let Some(n) = map.get(t) {
            *t = *n;
        }
    };
    match inst {
        Inst::StoreLocal(_, t) => r(t),
        Inst::Bin(_, _, a, b, _)
        | Inst::BinWrap(_, _, a, b, _)
        | Inst::BinOverflow(_, _, a, b, _) => {
            r(a);
            r(b);
        }
        Inst::Neg(_, a, _)
        | Inst::Not(_, a)
        | Inst::ToFloat(_, a)
        | Inst::ToInt(_, a)
        | Inst::Convert(_, a, _, _) => r(a),
        Inst::Call(_, _, args, _, _) => args.iter_mut().for_each(r),
        Inst::CallIndirect(_, callee, args, _, _) => {
            r(callee);
            args.iter_mut().for_each(r);
        }
        Inst::RtCall(_, _, args, _) => args.iter_mut().for_each(r),
        Inst::FieldLoad(_, base, _, _) => r(base),
        Inst::FieldStore(base, _, val) => {
            r(base);
            r(val);
        }
        Inst::FieldAddr(_, base, _) => r(base),
        Inst::BrCond(c, _, _) => r(c),
        Inst::Ret(Some(t), _) => r(t),
        _ => {}
    }
}

/// Apply an alias map: resolve chains, drop the defining instruction
/// of every aliased temp, rewrite all remaining uses. The defining
/// instruction must be one whose removal is safe (pure, or a trapping
/// op that provably cannot trap / already executed identically).
fn apply_aliases(f: &mut YirFn, aliases: &HashMap<Temp, Temp>) -> usize {
    if aliases.is_empty() {
        return 0;
    }
    let resolve = |mut t: Temp| -> Temp {
        let mut seen = HashSet::new();
        while let Some(n) = aliases.get(&t) {
            if !seen.insert(t) {
                break;
            }
            t = *n;
        }
        t
    };
    let resolved: HashMap<Temp, Temp> = aliases
        .keys()
        .map(|k| (*k, resolve(*k)))
        .filter(|(k, v)| k != v)
        .collect();
    if resolved.is_empty() {
        return 0;
    }
    let before = f.insts.len();
    f.insts.retain(|inst| {
        inst_def(inst)
            .map(|d| !resolved.contains_key(&d))
            .unwrap_or(true)
    });
    for inst in &mut f.insts {
        rewrite_uses(inst, &resolved);
    }
    before - f.insts.len()
}

fn label_index(f: &YirFn) -> HashMap<String, usize> {
    let mut map = HashMap::new();
    for (i, inst) in f.insts.iter().enumerate() {
        if let Inst::Label(l) = inst {
            map.insert(l.clone(), i);
        }
    }
    map
}

/// Basic blocks as (start, end) instruction ranges. A block starts at
/// a label (or instruction 0) and ends after a terminator or just
/// before the next label.
fn blocks(f: &YirFn) -> Vec<(usize, usize)> {
    let mut out = Vec::new();
    let mut start = 0;
    for (i, inst) in f.insts.iter().enumerate() {
        let is_label = matches!(inst, Inst::Label(_));
        if is_label && i > start {
            out.push((start, i));
            start = i;
        }
        if matches!(inst, Inst::Br(_) | Inst::BrCond(..) | Inst::Ret(..)) {
            out.push((start, i + 1));
            start = i + 1;
        }
    }
    if start < f.insts.len() {
        out.push((start, f.insts.len()));
    }
    out
}

fn block_successors(
    f: &YirFn,
    blks: &[(usize, usize)],
    labels: &HashMap<String, usize>,
    b: usize,
) -> Vec<usize> {
    let (s, e) = blks[b];
    if s >= e {
        return Vec::new();
    }
    let block_of = |inst_idx: usize| {
        blks.iter()
            .position(|(bs, be)| inst_idx >= *bs && inst_idx < *be)
    };
    match &f.insts[e - 1] {
        Inst::Br(l) => labels
            .get(l)
            .and_then(|i| block_of(*i))
            .into_iter()
            .collect(),
        Inst::BrCond(_, t, el) => [t, el]
            .iter()
            .filter_map(|l| labels.get(*l))
            .filter_map(|i| block_of(*i))
            .collect(),
        Inst::Ret(..) => Vec::new(),
        _ => {
            if b + 1 < blks.len() {
                vec![b + 1]
            } else {
                Vec::new()
            }
        }
    }
}

// ---------------------------------------------------------------------
// Inlining
// ---------------------------------------------------------------------

fn call_graph(module: &YirModule) -> HashMap<String, HashSet<String>> {
    let mut graph: HashMap<String, HashSet<String>> = HashMap::new();
    for f in &module.fns {
        let entry = graph.entry(f.name.clone()).or_default();
        for inst in &f.insts {
            if let Inst::Call(_, name, _, _, _) = inst {
                entry.insert(name.clone());
            }
        }
    }
    graph
}

/// Can `from` reach `to` through direct calls?
fn reaches(graph: &HashMap<String, HashSet<String>>, from: &str, to: &str) -> bool {
    let mut stack = vec![from.to_string()];
    let mut seen: HashSet<String> = HashSet::new();
    while let Some(n) = stack.pop() {
        if n == to {
            return true;
        }
        if seen.insert(n.clone()) {
            if let Some(next) = graph.get(&n) {
                stack.extend(next.iter().cloned());
            }
        }
    }
    false
}

/// Is `name` on a call cycle (direct or mutual recursion)? Such a
/// callee is never inlined: inlining it would reintroduce the same
/// call in the caller and repeat without bound. This also covers a
/// callee that can reach its caller, since the caller reaches the
/// callee through the call site itself.
fn on_call_cycle(graph: &HashMap<String, HashSet<String>>, name: &str) -> bool {
    match graph.get(name) {
        Some(next) => next.iter().any(|n| reaches(graph, n, name)),
        None => false,
    }
}

fn inline_module(module: &mut YirModule, stats: &mut OptStats) {
    let mut counter = 0usize;
    loop {
        if stats.inlined >= MAX_INLINES {
            return;
        }
        let graph = call_graph(module);
        let by_name: HashMap<String, usize> = module
            .fns
            .iter()
            .enumerate()
            .map(|(i, f)| (f.name.clone(), i))
            .collect();
        // Find the first inlinable call site.
        let mut site: Option<(usize, usize, usize)> = None; // caller, inst, callee
        'scan: for (ci, caller) in module.fns.iter().enumerate() {
            if caller.insts.len() > MAX_CALLER_INSTS {
                continue;
            }
            for (ii, inst) in caller.insts.iter().enumerate() {
                let Inst::Call(_, name, args, _, _) = inst else {
                    continue;
                };
                if name == "main" || *name == caller.name {
                    continue;
                }
                let Some(&ki) = by_name.get(name) else {
                    continue;
                };
                let callee = &module.fns[ki];
                if callee.insts.len() > MAX_INLINE_INSTS
                    || callee.params.len() != args.len()
                    || matches!(callee.ret, Type::Never)
                    || on_call_cycle(&graph, name)
                {
                    continue;
                }
                // A `ret` with no value is only inlinable for Unit.
                if callee.ret != Type::Unit
                    && callee.insts.iter().any(|i| matches!(i, Inst::Ret(None, _)))
                {
                    continue;
                }
                site = Some((ci, ii, ki));
                break 'scan;
            }
        }
        let Some((ci, ii, ki)) = site else {
            return;
        };
        let callee = module.fns[ki].clone();
        counter += 1;
        inline_one(&mut module.fns[ci], ii, &callee, counter);
        stats.inlined += 1;
    }
}

fn inline_one(caller: &mut YirFn, at: usize, callee: &YirFn, counter: usize) {
    let (result_temp, args) = match &caller.insts[at] {
        Inst::Call(t, _, args, _, _) => (*t, args.clone()),
        _ => unreachable!("inline site is a call"),
    };
    // Fresh label namespace, unique within the caller.
    let existing: HashSet<String> = caller
        .insts
        .iter()
        .filter_map(|i| match i {
            Inst::Label(l) => Some(l.clone()),
            _ => None,
        })
        .collect();
    let mut n = counter;
    let prefix = loop {
        let p = format!("inl{n}_");
        if !existing.iter().any(|l| l.starts_with(&p)) {
            break p;
        }
        n += 1;
    };
    let entry_label = format!("{prefix}entry");
    let end_label = format!("{prefix}end");
    let rename = |l: &str| format!("{prefix}{l}");

    // Fresh temps above every caller temp; fresh locals appended.
    let temp_offset = caller
        .temp_types
        .keys()
        .copied()
        .chain(caller.insts.iter().filter_map(inst_def))
        .max()
        .unwrap_or(0);
    for (t, ty) in &callee.temp_types {
        caller.temp_types.insert(t + temp_offset, ty.clone());
    }
    let local_offset = caller.locals.len();
    caller.locals.extend(callee.locals.iter().cloned());
    let result_local = caller.locals.len();
    caller.locals.push(callee.ret.clone());

    // Parameters that are never stored to / addressed / dropped can
    // be substituted by the argument temp directly, which lets
    // constant arguments fold inside the body.
    let mut param_alias: HashMap<Temp, Temp> = HashMap::new(); // body temp -> arg
    let mut param_stores: Vec<Inst> = Vec::new();
    for ((plocal, _), arg) in callee.params.iter().zip(args.iter()) {
        let touched = callee.insts.iter().any(|i| match i {
            Inst::StoreLocal(l, _) | Inst::AddrLocal(_, l) | Inst::DropLocal(l, _) => l == plocal,
            _ => false,
        });
        if touched {
            param_stores.push(Inst::StoreLocal(plocal + local_offset, *arg));
        } else {
            for inst in &callee.insts {
                if let Inst::LoadLocal(t, l) = inst {
                    if l == plocal {
                        param_alias.insert(t + temp_offset, *arg);
                    }
                }
            }
        }
    }

    // Transform the callee body.
    let first_label = match callee.insts.first() {
        Some(Inst::Label(l)) => Some(l.clone()),
        _ => None,
    };
    let first_label_targeted = first_label.as_ref().map(|fl| {
        callee.insts.iter().any(|i| match i {
            Inst::Br(l) => l == fl,
            Inst::BrCond(_, a, b) => a == fl || b == fl,
            _ => false,
        })
    }) == Some(true);
    let mut body: Vec<Inst> = Vec::new();
    body.push(Inst::Br(entry_label.clone()));
    body.push(Inst::Label(entry_label.clone()));
    body.extend(param_stores);
    if first_label_targeted {
        // Keep the callee entry label separate so branches back to it
        // do not re-run the parameter stores.
        body.push(Inst::Br(rename(first_label.as_ref().unwrap())));
    }
    let mut fresh_temp = temp_offset + callee.temp_types.keys().copied().max().unwrap_or(0) + 1;
    for (idx, inst) in callee.insts.iter().enumerate() {
        if idx == 0 && first_label.is_some() && !first_label_targeted {
            continue; // merged into our entry label
        }
        if let Some(d) = inst_def(inst) {
            if param_alias.contains_key(&(d + temp_offset)) {
                continue; // substituted load
            }
        }
        let mut inst = shift_inst(inst, temp_offset, local_offset, &rename);
        rewrite_uses(&mut inst, &param_alias);
        match inst {
            Inst::Ret(t, _) => {
                match t {
                    Some(t) => body.push(Inst::StoreLocal(result_local, t)),
                    None => {
                        // Unit return: store a defined zero.
                        caller.temp_types.insert(fresh_temp, Type::Int);
                        body.push(Inst::ConstInt(fresh_temp, 0));
                        body.push(Inst::StoreLocal(result_local, fresh_temp));
                        fresh_temp += 1;
                    }
                }
                body.push(Inst::Br(end_label.clone()));
            }
            other => body.push(other),
        }
    }
    body.push(Inst::Label(end_label));
    body.push(Inst::LoadLocal(result_temp, result_local));

    let tail: Vec<Inst> = caller.insts.drain(at + 1..).collect();
    caller.insts.truncate(at);
    caller.insts.extend(body);
    caller.insts.extend(tail);
}

/// Shift temps/locals and rename labels of one callee instruction.
fn shift_inst(
    inst: &Inst,
    temp_offset: Temp,
    local_offset: Local,
    rename: &dyn Fn(&str) -> String,
) -> Inst {
    let t = |x: Temp| x + temp_offset;
    let l = |x: Local| x + local_offset;
    match inst {
        Inst::Label(name) => Inst::Label(rename(name)),
        Inst::ConstInt(a, v) => Inst::ConstInt(t(*a), *v),
        Inst::ConstFloat(a, v) => Inst::ConstFloat(t(*a), *v),
        Inst::ConstFloat32(a, v) => Inst::ConstFloat32(t(*a), *v),
        Inst::ConstBool(a, v) => Inst::ConstBool(t(*a), *v),
        Inst::ConstStr(a, v) => Inst::ConstStr(t(*a), v.clone()),
        Inst::LoadLocal(a, x) => Inst::LoadLocal(t(*a), l(*x)),
        Inst::StoreLocal(x, a) => Inst::StoreLocal(l(*x), t(*a)),
        Inst::AddrLocal(a, x) => Inst::AddrLocal(t(*a), l(*x)),
        Inst::Bin(a, op, x, y, ty) => Inst::Bin(t(*a), *op, t(*x), t(*y), ty.clone()),
        Inst::BinWrap(a, op, x, y, ty) => Inst::BinWrap(t(*a), *op, t(*x), t(*y), ty.clone()),
        Inst::BinOverflow(a, op, x, y, ty) => {
            Inst::BinOverflow(t(*a), *op, t(*x), t(*y), ty.clone())
        }
        Inst::Convert(a, x, from, to) => Inst::Convert(t(*a), t(*x), from.clone(), to.clone()),
        Inst::Neg(a, x, ty) => Inst::Neg(t(*a), t(*x), ty.clone()),
        Inst::Not(a, x) => Inst::Not(t(*a), t(*x)),
        Inst::ToFloat(a, x) => Inst::ToFloat(t(*a), t(*x)),
        Inst::ToInt(a, x) => Inst::ToInt(t(*a), t(*x)),
        Inst::Call(a, name, args, tys, ret) => Inst::Call(
            t(*a),
            name.clone(),
            args.iter().map(|x| t(*x)).collect(),
            tys.clone(),
            ret.clone(),
        ),
        Inst::FnAddr(a, name) => Inst::FnAddr(t(*a), name.clone()),
        Inst::CallIndirect(a, callee, args, tys, ret) => Inst::CallIndirect(
            t(*a),
            t(*callee),
            args.iter().map(|x| t(*x)).collect(),
            tys.clone(),
            ret.clone(),
        ),
        Inst::RtCall(a, name, args, ret) => Inst::RtCall(
            t(*a),
            name,
            args.iter().map(|x| t(*x)).collect(),
            ret.clone(),
        ),
        Inst::AllocBox(a, slots) => Inst::AllocBox(t(*a), *slots),
        Inst::FieldLoad(a, base, idx, ty) => Inst::FieldLoad(t(*a), t(*base), *idx, ty.clone()),
        Inst::FieldStore(base, idx, val) => Inst::FieldStore(t(*base), *idx, t(*val)),
        Inst::FieldAddr(a, base, idx) => Inst::FieldAddr(t(*a), t(*base), *idx),
        Inst::DropLocal(x, ty) => Inst::DropLocal(l(*x), ty.clone()),
        Inst::Br(name) => Inst::Br(rename(name)),
        Inst::BrCond(c, a, b) => Inst::BrCond(t(*c), rename(a), rename(b)),
        Inst::Ret(a, ty) => Inst::Ret(a.map(t), ty.clone()),
    }
}

// ---------------------------------------------------------------------
// Dead-function elimination
// ---------------------------------------------------------------------

fn eliminate_dead_fns(module: &mut YirModule) -> usize {
    if !module.fns.iter().any(|f| f.name == "main") {
        return 0;
    }
    let mut reachable: HashSet<String> = HashSet::new();
    let mut stack = vec!["main".to_string()];
    while let Some(name) = stack.pop() {
        if !reachable.insert(name.clone()) {
            continue;
        }
        if let Some(f) = module.fns.iter().find(|f| f.name == name) {
            for inst in &f.insts {
                match inst {
                    Inst::Call(_, callee, _, _, _) | Inst::FnAddr(_, callee) => {
                        stack.push(callee.clone())
                    }
                    _ => {}
                }
            }
        }
    }
    let before = module.fns.len();
    module.fns.retain(|f| reachable.contains(&f.name));
    before - module.fns.len()
}

// ---------------------------------------------------------------------
// Constant folding (never folds a trapping operation)
// ---------------------------------------------------------------------

#[derive(Clone, PartialEq)]
enum Const {
    Int(i64),
    Float(u64),
    Float32(u32),
    Bool(bool),
    /// Integer/Char constant of a non-Int type: signed value
    /// (codepoint for Char) and its type. Folding must respect
    /// the type's width and signedness, never i64 semantics.
    TypedInt(i128, Type),
}

fn const_map(f: &YirFn) -> HashMap<Temp, Const> {
    let mut map = HashMap::new();
    for inst in &f.insts {
        match inst {
            Inst::ConstInt(t, n) => {
                let ty = f.temp_types.get(t).cloned().unwrap_or(Type::Int);
                let c = if ty == Type::Int {
                    Const::Int(*n)
                } else if ty.is_integer() || ty == Type::Char {
                    Const::TypedInt(slot_value(*n, &ty), ty)
                } else {
                    continue;
                };
                map.insert(*t, c);
            }
            Inst::ConstFloat(t, n) => {
                map.insert(*t, Const::Float(n.to_bits()));
            }
            Inst::ConstFloat32(t, n) => {
                map.insert(*t, Const::Float32(n.to_bits()));
            }
            Inst::ConstBool(t, b) => {
                map.insert(*t, Const::Bool(*b));
            }
            _ => {}
        }
    }
    map
}

/// Signed value of a slot bit pattern for an integer/Char type.
fn slot_value(bits: i64, ty: &Type) -> i128 {
    if ty.is_signed_int() {
        bits as i128
    } else {
        bits as u64 as i128
    }
}

/// Slot bit pattern of a value that fits an integer/Char type.
fn value_slot(value: i128) -> i64 {
    value as i64
}

fn const_int_value(c: &Const) -> Option<i128> {
    match c {
        Const::Int(v) => Some(*v as i128),
        Const::TypedInt(v, _) => Some(*v),
        _ => None,
    }
}

/// Checked integer arithmetic in i128, range-checked against
/// `ty`. Returns the result value, or None when the operation
/// would trap (overflow, division by zero, shift out of range)
/// and therefore must not fold.
fn fold_int_bin(op: BinOp, x: i128, y: i128, ty: &Type) -> Option<i128> {
    let (min, max) = ty.int_range()?;
    let bits = ty.int_bits()?;
    let result = match op {
        BinOp::Add => x.checked_add(y)?,
        BinOp::Sub => x.checked_sub(y)?,
        BinOp::Mul => x.checked_mul(y)?,
        BinOp::Div => {
            if y == 0 {
                return None;
            }
            x.checked_div(y)?
        }
        BinOp::Mod => {
            if y == 0 {
                return None;
            }
            x.checked_rem(y)?
        }
        BinOp::BitAnd | BinOp::BitOr | BinOp::BitXor => {
            // Bitwise on the width-limited two's-complement form.
            let mask: i128 = if bits == 64 {
                u64::MAX as i128
            } else {
                (1i128 << bits) - 1
            };
            let (ux, uy) = (x & mask, y & mask);
            let u = match op {
                BinOp::BitAnd => ux & uy,
                BinOp::BitOr => ux | uy,
                _ => ux ^ uy,
            };
            if ty.is_signed_int() && u > max {
                u - (mask + 1)
            } else {
                u
            }
        }
        BinOp::Shl => {
            if y < 0 || y >= bits as i128 {
                return None;
            }
            // Bits shifted out are discarded (wrapping within
            // the width), matching runtime shift semantics.
            let mask: i128 = if bits == 64 {
                u64::MAX as i128
            } else {
                (1i128 << bits) - 1
            };
            let u = ((x & mask) << y) & mask;
            if ty.is_signed_int() && u > max {
                u - (mask + 1)
            } else {
                u
            }
        }
        BinOp::Shr => {
            if y < 0 || y >= bits as i128 {
                return None;
            }
            if ty.is_signed_int() {
                x >> y
            } else {
                (x as u128 >> y) as i128
            }
        }
        _ => return None,
    };
    if result < min || result > max {
        return None;
    }
    Some(result)
}

fn fold_cmp(op: BinOp, ord: std::cmp::Ordering) -> Option<bool> {
    use std::cmp::Ordering::*;
    Some(match op {
        BinOp::Eq => ord == Equal,
        BinOp::NotEq => ord != Equal,
        BinOp::Lt => ord == Less,
        BinOp::Le => ord != Greater,
        BinOp::Gt => ord == Greater,
        BinOp::Ge => ord != Less,
        _ => return None,
    })
}

fn fold_bin(op: BinOp, a: &Const, b: &Const, operand_ty: &Type) -> Option<Inst> {
    // Integer and Char operands: fold with the operand type's
    // own width/signedness (Char only compares).
    if operand_ty.is_integer() || *operand_ty == Type::Char {
        let (x, y) = (const_int_value(a)?, const_int_value(b)?);
        if let Some(v) = fold_cmp(op, x.cmp(&y)) {
            return Some(Inst::ConstBool(0, v));
        }
        if *operand_ty == Type::Char {
            return None;
        }
        let v = fold_int_bin(op, x, y, operand_ty)?;
        return Some(Inst::ConstInt(0, value_slot(v)));
    }
    match (a, b) {
        (Const::Float(xb), Const::Float(yb)) => {
            let x = f64::from_bits(*xb);
            let y = f64::from_bits(*yb);
            let float_result = match op {
                BinOp::Add => Some(x + y),
                BinOp::Sub => Some(x - y),
                BinOp::Mul => Some(x * y),
                BinOp::Div => Some(x / y),
                BinOp::Mod => Some(x % y),
                _ => None,
            };
            if let Some(v) = float_result {
                if v.is_finite() {
                    return Some(Inst::ConstFloat(0, v));
                }
                return None;
            }
            let bool_result = match op {
                BinOp::Eq => Some(x == y),
                BinOp::NotEq => Some(x != y),
                BinOp::Lt => Some(x < y),
                BinOp::Le => Some(x <= y),
                BinOp::Gt => Some(x > y),
                BinOp::Ge => Some(x >= y),
                _ => None,
            };
            bool_result.map(|v| Inst::ConstBool(0, v))
        }
        (Const::Float32(xb), Const::Float32(yb)) => {
            let x = f32::from_bits(*xb);
            let y = f32::from_bits(*yb);
            let float_result = match op {
                BinOp::Add => Some(x + y),
                BinOp::Sub => Some(x - y),
                BinOp::Mul => Some(x * y),
                BinOp::Div => Some(x / y),
                BinOp::Mod => Some(x % y),
                _ => None,
            };
            if let Some(v) = float_result {
                if v.is_finite() {
                    return Some(Inst::ConstFloat32(0, v));
                }
                return None;
            }
            let bool_result = match op {
                BinOp::Eq => Some(x == y),
                BinOp::NotEq => Some(x != y),
                BinOp::Lt => Some(x < y),
                BinOp::Le => Some(x <= y),
                BinOp::Gt => Some(x > y),
                BinOp::Ge => Some(x >= y),
                _ => None,
            };
            bool_result.map(|v| Inst::ConstBool(0, v))
        }
        (Const::Bool(x), Const::Bool(y)) => {
            let v = match op {
                BinOp::And => Some(*x && *y),
                BinOp::Or => Some(*x || *y),
                BinOp::Eq => Some(x == y),
                BinOp::NotEq => Some(x != y),
                _ => None,
            };
            v.map(|v| Inst::ConstBool(0, v))
        }
        _ => None,
    }
}

/// Fold a checked conversion of a constant. Returns None when
/// the conversion would panic at runtime (never fold a trap).
fn fold_convert(c: &Const, from: &Type, to: &Type) -> Option<Inst> {
    if from == to {
        return match c {
            Const::Int(v) => Some(Inst::ConstInt(0, *v)),
            Const::TypedInt(v, _) => Some(Inst::ConstInt(0, value_slot(*v))),
            Const::Float(b) => Some(Inst::ConstFloat(0, f64::from_bits(*b))),
            Const::Float32(b) => Some(Inst::ConstFloat32(0, f32::from_bits(*b))),
            Const::Bool(_) => None,
        };
    }
    // Integer/Char source.
    if let Some(v) = const_int_value(c) {
        if to.is_integer() {
            let (min, max) = to.int_range()?;
            if v < min || v > max {
                return None;
            }
            return Some(Inst::ConstInt(0, value_slot(v)));
        }
        if *to == Type::Char {
            let ch = u32::try_from(v).ok().and_then(char::from_u32)?;
            return Some(Inst::ConstInt(0, ch as i64));
        }
        if *to == Type::Float {
            // i128 -> f64 rounds to nearest, as cvtsi2sd does
            // for the in-range source values.
            return Some(Inst::ConstFloat(0, v as f64));
        }
        if *to == Type::Float32 {
            return Some(Inst::ConstFloat32(0, v as f32));
        }
        return None;
    }
    // Float source.
    let fv: f64 = match c {
        Const::Float(b) => f64::from_bits(*b),
        Const::Float32(b) => f32::from_bits(*b) as f64,
        _ => return None,
    };
    if to.is_integer() {
        if !fv.is_finite() {
            return None;
        }
        let trunc = fv.trunc();
        let (min, max) = to.int_range()?;
        // trunc is integral; compare in f64 with the exclusive
        // upper bound max+1 (exact for all widths up to 64).
        if trunc < min as f64 || trunc >= (max as f64) + 1.0 {
            return None;
        }
        return Some(Inst::ConstInt(0, value_slot(trunc as i128)));
    }
    if *to == Type::Float {
        return Some(Inst::ConstFloat(0, fv));
    }
    if *to == Type::Float32 {
        return Some(Inst::ConstFloat32(0, fv as f32));
    }
    None
}

fn fold_constants(f: &mut YirFn) -> usize {
    let consts = const_map(f);
    let mut changed = 0;
    for inst in &mut f.insts {
        let replacement = match inst {
            Inst::Bin(t, op, a, b, ty) => match (consts.get(a), consts.get(b)) {
                (Some(x), Some(y)) => fold_bin(*op, x, y, ty).map(|mut r| {
                    match &mut r {
                        Inst::ConstInt(rt, _)
                        | Inst::ConstFloat(rt, _)
                        | Inst::ConstFloat32(rt, _)
                        | Inst::ConstBool(rt, _) => *rt = *t,
                        _ => {}
                    }
                    r
                }),
                _ => None,
            },
            Inst::BinWrap(t, op, a, b, ty) => match (consts.get(a), consts.get(b)) {
                (Some(x), Some(y)) => {
                    let (x, y) = (const_int_value(x), const_int_value(y));
                    match (x, y) {
                        (Some(x), Some(y)) => {
                            let raw = match op {
                                BinOp::Add => Some(x.wrapping_add(y)),
                                BinOp::Sub => Some(x.wrapping_sub(y)),
                                BinOp::Mul => Some(x.wrapping_mul(y)),
                                _ => None,
                            };
                            raw.and_then(|raw| {
                                let bits = ty.int_bits()?;
                                let mask: i128 = if bits == 64 {
                                    u64::MAX as i128
                                } else {
                                    (1i128 << bits) - 1
                                };
                                let u = raw & mask;
                                let (_, max) = ty.int_range()?;
                                let v = if ty.is_signed_int() && u > max {
                                    u - (mask + 1)
                                } else {
                                    u
                                };
                                Some(Inst::ConstInt(*t, value_slot(v)))
                            })
                        }
                        _ => None,
                    }
                }
                _ => None,
            },
            Inst::BinOverflow(t, op, a, b, ty) => match (consts.get(a), consts.get(b)) {
                (Some(x), Some(y)) => match (const_int_value(x), const_int_value(y)) {
                    (Some(x), Some(y)) => fold_int_bin(*op, x, y, ty)
                        .map_or(Some(Inst::ConstBool(*t, true)), |_| {
                            Some(Inst::ConstBool(*t, false))
                        }),
                    _ => None,
                },
                _ => None,
            },
            Inst::Convert(t, a, from, to) => match consts.get(a) {
                Some(c) => fold_convert(c, from, to).map(|mut r| {
                    match &mut r {
                        Inst::ConstInt(rt, _)
                        | Inst::ConstFloat(rt, _)
                        | Inst::ConstFloat32(rt, _) => *rt = *t,
                        _ => {}
                    }
                    r
                }),
                None => None,
            },
            Inst::Neg(t, a, ty) => match consts.get(a) {
                Some(Const::Int(x)) => x.checked_neg().map(|v| Inst::ConstInt(*t, v)),
                Some(Const::TypedInt(x, _)) => {
                    let (min, max) = ty
                        .int_range()
                        .unwrap_or((i64::MIN as i128, i64::MAX as i128));
                    let v = -*x;
                    if v < min || v > max {
                        None
                    } else {
                        Some(Inst::ConstInt(*t, value_slot(v)))
                    }
                }
                Some(Const::Float(xb)) => Some(Inst::ConstFloat(*t, -f64::from_bits(*xb))),
                Some(Const::Float32(xb)) => Some(Inst::ConstFloat32(*t, -f32::from_bits(*xb))),
                _ => None,
            },
            Inst::Not(t, a) => match consts.get(a) {
                Some(Const::Bool(x)) => Some(Inst::ConstBool(*t, !x)),
                _ => None,
            },
            Inst::ToFloat(t, a) => match consts.get(a) {
                Some(Const::Int(x)) => Some(Inst::ConstFloat(*t, *x as f64)),
                _ => None,
            },
            Inst::ToInt(t, a) => match consts.get(a) {
                Some(Const::Float(xb)) => {
                    let v = f64::from_bits(*xb);
                    if v.is_finite() && v.abs() < 9.0e18 {
                        Some(Inst::ConstInt(*t, v as i64))
                    } else {
                        None
                    }
                }
                _ => None,
            },
            _ => None,
        };
        if let Some(r) = replacement {
            *inst = r;
            changed += 1;
        }
    }
    changed
}

// ---------------------------------------------------------------------
// Algebraic simplification
// ---------------------------------------------------------------------

enum Simp {
    Alias(Temp),
    ConstInt(i64),
    ConstBool(bool),
    NegOf(Temp),
}

fn algebraic(f: &mut YirFn) -> usize {
    let consts = const_map(f);
    let cint = |t: &Temp| match consts.get(t) {
        Some(Const::Int(v)) => Some(*v),
        _ => None,
    };
    let cbool = |t: &Temp| match consts.get(t) {
        Some(Const::Bool(v)) => Some(*v),
        _ => None,
    };
    // Definitions, for double-negation.
    let defs: HashMap<Temp, usize> = f
        .insts
        .iter()
        .enumerate()
        .filter_map(|(i, inst)| inst_def(inst).map(|d| (d, i)))
        .collect();

    let mut aliases: HashMap<Temp, Temp> = HashMap::new();
    let mut replacements: Vec<(usize, Inst)> = Vec::new();
    for (i, inst) in f.insts.iter().enumerate() {
        let simp = match inst {
            Inst::Bin(t, op, a, b, ty) => {
                let s = simplify_bin(*op, *a, *b, ty, cint(a), cint(b), cbool(a), cbool(b));
                s.map(|s| (*t, s))
            }
            Inst::Neg(t, a, _) => match defs.get(a).map(|i| &f.insts[*i]) {
                // -(-x): the inner neg already trapped on i64::MIN.
                Some(Inst::Neg(_, inner, _)) => Some((*t, Simp::Alias(*inner))),
                _ => None,
            },
            Inst::Not(t, a) => match defs.get(a).map(|i| &f.insts[*i]) {
                Some(Inst::Not(_, inner)) => Some((*t, Simp::Alias(*inner))),
                _ => None,
            },
            _ => None,
        };
        if let Some((t, s)) = simp {
            match s {
                Simp::Alias(target) => {
                    if target != t {
                        aliases.insert(t, target);
                    }
                }
                Simp::ConstInt(v) => replacements.push((i, Inst::ConstInt(t, v))),
                Simp::ConstBool(v) => replacements.push((i, Inst::ConstBool(t, v))),
                Simp::NegOf(x) => replacements.push((i, Inst::Neg(t, x, Type::Int))),
            }
        }
    }
    let mut changed = replacements.len();
    for (i, inst) in replacements {
        f.insts[i] = inst;
    }
    changed += apply_aliases(f, &aliases);
    changed
}

#[allow(clippy::too_many_arguments)]
fn simplify_bin(
    op: BinOp,
    a: Temp,
    b: Temp,
    ty: &Type,
    ca: Option<i64>,
    cb: Option<i64>,
    ba: Option<bool>,
    bb: Option<bool>,
) -> Option<Simp> {
    match ty {
        Type::Int => match op {
            BinOp::Add => {
                if ca == Some(0) {
                    Some(Simp::Alias(b))
                } else if cb == Some(0) {
                    Some(Simp::Alias(a))
                } else {
                    None
                }
            }
            BinOp::Sub => {
                if cb == Some(0) {
                    Some(Simp::Alias(a))
                } else if a == b {
                    Some(Simp::ConstInt(0))
                } else if ca == Some(0) {
                    Some(Simp::NegOf(b))
                } else {
                    None
                }
            }
            BinOp::Mul => {
                if ca == Some(0) || cb == Some(0) {
                    Some(Simp::ConstInt(0))
                } else if ca == Some(1) {
                    Some(Simp::Alias(b))
                } else if cb == Some(1) {
                    Some(Simp::Alias(a))
                } else if ca == Some(-1) {
                    Some(Simp::NegOf(b))
                } else if cb == Some(-1) {
                    Some(Simp::NegOf(a))
                } else {
                    None
                }
            }
            BinOp::Div => {
                if cb == Some(1) {
                    Some(Simp::Alias(a))
                } else if cb == Some(-1) {
                    // x / -1 traps exactly when -x traps (i64::MIN).
                    Some(Simp::NegOf(a))
                } else {
                    None
                }
            }
            BinOp::Mod => {
                if cb == Some(1) {
                    Some(Simp::ConstInt(0))
                } else {
                    None
                }
            }
            BinOp::BitAnd => {
                if ca == Some(0) || cb == Some(0) {
                    Some(Simp::ConstInt(0))
                } else if ca == Some(-1) {
                    Some(Simp::Alias(b))
                } else if cb == Some(-1) || a == b {
                    Some(Simp::Alias(a))
                } else {
                    None
                }
            }
            BinOp::BitOr => {
                if ca == Some(0) {
                    Some(Simp::Alias(b))
                } else if cb == Some(0) || a == b {
                    Some(Simp::Alias(a))
                } else if ca == Some(-1) || cb == Some(-1) {
                    Some(Simp::ConstInt(-1))
                } else {
                    None
                }
            }
            BinOp::BitXor => {
                if ca == Some(0) {
                    Some(Simp::Alias(b))
                } else if cb == Some(0) {
                    Some(Simp::Alias(a))
                } else if a == b {
                    Some(Simp::ConstInt(0))
                } else {
                    None
                }
            }
            BinOp::Shl | BinOp::Shr => {
                if cb == Some(0) {
                    Some(Simp::Alias(a))
                } else {
                    None
                }
            }
            BinOp::Eq | BinOp::NotEq | BinOp::Lt | BinOp::Le | BinOp::Gt | BinOp::Ge if a == b => {
                Some(Simp::ConstBool(matches!(
                    op,
                    BinOp::Eq | BinOp::Le | BinOp::Ge
                )))
            }
            _ => None,
        },
        Type::Bool => match op {
            BinOp::And => {
                if ba == Some(false) || bb == Some(false) {
                    Some(Simp::ConstBool(false))
                } else if ba == Some(true) {
                    Some(Simp::Alias(b))
                } else if bb == Some(true) || a == b {
                    Some(Simp::Alias(a))
                } else {
                    None
                }
            }
            BinOp::Or => {
                if ba == Some(true) || bb == Some(true) {
                    Some(Simp::ConstBool(true))
                } else if ba == Some(false) {
                    Some(Simp::Alias(b))
                } else if bb == Some(false) || a == b {
                    Some(Simp::Alias(a))
                } else {
                    None
                }
            }
            BinOp::Eq if a == b => Some(Simp::ConstBool(true)),
            BinOp::NotEq if a == b => Some(Simp::ConstBool(false)),
            _ => None,
        },
        _ => None,
    }
}

// ---------------------------------------------------------------------
// Block-local CSE
// ---------------------------------------------------------------------

fn cse(f: &mut YirFn) -> usize {
    let addr_taken: HashSet<Local> = f
        .insts
        .iter()
        .filter_map(|i| match i {
            Inst::AddrLocal(_, l) => Some(*l),
            _ => None,
        })
        .collect();
    let mut aliases: HashMap<Temp, Temp> = HashMap::new();
    // expression key -> first temp defining it in this block
    let mut seen: HashMap<String, Temp> = HashMap::new();
    for inst in &f.insts {
        match inst {
            Inst::Label(_) | Inst::Br(_) | Inst::BrCond(..) | Inst::Ret(..) => {
                seen.clear();
            }
            Inst::StoreLocal(l, _) | Inst::DropLocal(l, _) => {
                seen.remove(&format!("load:{l}"));
            }
            Inst::Call(..) | Inst::CallIndirect(..) | Inst::RtCall(..) | Inst::FieldStore(..) => {
                // Memory may change; temp expressions stay valid.
                seen.retain(|k, _| !k.starts_with("load:"));
            }
            _ => {}
        }
        let key = cse_key(inst, &addr_taken);
        if let (Some(key), Some(def)) = (key, inst_def(inst)) {
            match seen.get(&key) {
                Some(first) if *first != def => {
                    aliases.insert(def, *first);
                }
                _ => {
                    seen.insert(key, def);
                }
            }
        }
    }
    apply_aliases(f, &aliases)
}

fn cse_key(inst: &Inst, addr_taken: &HashSet<Local>) -> Option<String> {
    match inst {
        Inst::ConstInt(_, v) => Some(format!("ci:{v}")),
        Inst::ConstFloat(_, v) => Some(format!("cf:{}", v.to_bits())),
        Inst::ConstFloat32(_, v) => Some(format!("cf32:{}", v.to_bits())),
        Inst::ConstBool(_, v) => Some(format!("cb:{v}")),
        Inst::LoadLocal(_, l) if !addr_taken.contains(l) => Some(format!("load:{l}")),
        Inst::AddrLocal(_, l) => Some(format!("addr:{l}")),
        Inst::FnAddr(_, name) => Some(format!("fnaddr:{name}")),
        Inst::FieldAddr(_, base, idx) => Some(format!("faddr:{base}:{idx}")),
        Inst::Neg(_, a, ty) => Some(format!("neg:{a}:{ty:?}")),
        Inst::Not(_, a) => Some(format!("not:{a}")),
        Inst::ToFloat(_, a) => Some(format!("tof:{a}")),
        Inst::ToInt(_, a) => Some(format!("toi:{a}")),
        Inst::Convert(_, a, from, to) => Some(format!("cvt:{a}:{from:?}:{to:?}")),
        Inst::BinWrap(_, op, a, b, ty) => Some(format!("binwrap:{op:?}:{a}:{b}:{ty:?}")),
        Inst::BinOverflow(_, op, a, b, ty) => Some(format!("binover:{op:?}:{a}:{b}:{ty:?}")),
        Inst::Bin(_, op, a, b, ty) => {
            // Commutative normalization only where it is exact.
            let commutative = matches!(
                op,
                BinOp::Add
                    | BinOp::Mul
                    | BinOp::BitAnd
                    | BinOp::BitOr
                    | BinOp::BitXor
                    | BinOp::Eq
                    | BinOp::NotEq
                    | BinOp::And
                    | BinOp::Or
            ) && matches!(ty, Type::Int | Type::Bool);
            let (x, y) = if commutative && a > b { (b, a) } else { (a, b) };
            Some(format!("bin:{op:?}:{x}:{y}:{ty:?}"))
        }
        _ => None,
    }
}

// ---------------------------------------------------------------------
// Local value propagation (CFG dataflow)
// ---------------------------------------------------------------------

#[derive(Clone, Copy, PartialEq)]
enum LocalVal {
    Top,
    Known(Temp),
    Unknown,
}

fn meet(a: LocalVal, b: LocalVal) -> LocalVal {
    match (a, b) {
        (LocalVal::Top, x) | (x, LocalVal::Top) => x,
        (LocalVal::Known(x), LocalVal::Known(y)) if x == y => LocalVal::Known(x),
        _ => LocalVal::Unknown,
    }
}

fn local_prop(f: &mut YirFn) -> usize {
    let nlocals = f.locals.len();
    if nlocals == 0 || f.insts.len() > 6000 {
        return 0;
    }
    let addr_taken: HashSet<Local> = f
        .insts
        .iter()
        .filter_map(|i| match i {
            Inst::AddrLocal(_, l) => Some(*l),
            _ => None,
        })
        .collect();
    let blks = blocks(f);
    let labels = label_index(f);
    let succs: Vec<Vec<usize>> = (0..blks.len())
        .map(|b| block_successors(f, &blks, &labels, b))
        .collect();
    let mut preds: Vec<Vec<usize>> = vec![Vec::new(); blks.len()];
    for (b, ss) in succs.iter().enumerate() {
        for s in ss {
            preds[*s].push(b);
        }
    }
    let transfer = |state: &mut Vec<LocalVal>, inst: &Inst| match inst {
        Inst::StoreLocal(l, t) => {
            if *l < nlocals {
                state[*l] = if addr_taken.contains(l) {
                    LocalVal::Unknown
                } else {
                    LocalVal::Known(*t)
                };
            }
        }
        Inst::DropLocal(l, _) if *l < nlocals => {
            state[*l] = LocalVal::Unknown;
        }
        _ => {}
    };
    let mut in_state: Vec<Vec<LocalVal>> = vec![vec![LocalVal::Top; nlocals]; blks.len()];
    let mut out_state: Vec<Vec<LocalVal>> = vec![vec![LocalVal::Top; nlocals]; blks.len()];
    if !blks.is_empty() {
        in_state[0] = vec![LocalVal::Unknown; nlocals];
    }
    for _ in 0..(blks.len() * 4 + 16) {
        let mut changed = false;
        for b in 0..blks.len() {
            if b != 0 && !preds[b].is_empty() {
                let mut merged = vec![LocalVal::Top; nlocals];
                for p in &preds[b] {
                    for l in 0..nlocals {
                        merged[l] = meet(merged[l], out_state[*p][l]);
                    }
                }
                if merged != in_state[b] {
                    in_state[b] = merged;
                    changed = true;
                }
            }
            let mut state = in_state[b].clone();
            for inst in &f.insts[blks[b].0..blks[b].1] {
                transfer(&mut state, inst);
            }
            if state != out_state[b] {
                out_state[b] = state;
                changed = true;
            }
        }
        if !changed {
            break;
        }
    }
    // Program-order guard for the verifier's use-after-definition rule.
    let def_index: HashMap<Temp, usize> = f
        .insts
        .iter()
        .enumerate()
        .filter_map(|(i, inst)| inst_def(inst).map(|d| (d, i)))
        .collect();
    let mut aliases: HashMap<Temp, Temp> = HashMap::new();
    for (b, (s, e)) in blks.iter().enumerate() {
        let mut state = in_state[b].clone();
        for (i, inst) in f.insts.iter().enumerate().take(*e).skip(*s) {
            if let Inst::LoadLocal(t, l) = inst {
                if *l < nlocals {
                    if let LocalVal::Known(k) = state[*l] {
                        if k != *t && def_index.get(&k).map(|d| *d < i).unwrap_or(false) {
                            aliases.insert(*t, k);
                        }
                    }
                }
            }
            transfer(&mut state, inst);
        }
    }
    apply_aliases(f, &aliases)
}

// ---------------------------------------------------------------------
// Branch simplification + jump threading
// ---------------------------------------------------------------------

fn simplify_branches(f: &mut YirFn) -> usize {
    let consts = const_map(f);
    let not_of: HashMap<Temp, Temp> = f
        .insts
        .iter()
        .filter_map(|inst| match inst {
            Inst::Not(t, inner) => Some((*t, *inner)),
            _ => None,
        })
        .collect();
    // label -> target, for blocks that are exactly `label: br target`
    let mut thread: HashMap<String, String> = HashMap::new();
    for w in f.insts.windows(2) {
        if let (Inst::Label(l), Inst::Br(target)) = (&w[0], &w[1]) {
            thread.insert(l.clone(), target.clone());
        }
    }
    let resolve = |start: &str| -> String {
        let mut cur = start.to_string();
        let mut seen: HashSet<String> = HashSet::new();
        while let Some(next) = thread.get(&cur) {
            if !seen.insert(cur.clone()) || *next == cur {
                break;
            }
            cur = next.clone();
        }
        cur
    };
    let mut changed = 0;
    for inst in &mut f.insts {
        match inst {
            Inst::BrCond(c, then_l, else_l) => {
                if let Some(Const::Bool(v)) = consts.get(c) {
                    let target = if *v { then_l.clone() } else { else_l.clone() };
                    *inst = Inst::Br(resolve(&target));
                    changed += 1;
                } else if then_l == else_l {
                    *inst = Inst::Br(resolve(then_l));
                    changed += 1;
                } else if let Some(inner) = not_of.get(c) {
                    let inner = *inner;
                    *inst = Inst::BrCond(inner, resolve(else_l), resolve(then_l));
                    changed += 1;
                } else {
                    let (t, e) = (resolve(then_l), resolve(else_l));
                    if t != *then_l || e != *else_l {
                        *then_l = t;
                        *else_l = e;
                        changed += 1;
                    }
                }
            }
            Inst::Br(l) => {
                let t = resolve(l);
                if t != *l {
                    *l = t;
                    changed += 1;
                }
            }
            _ => {}
        }
    }
    changed
}

// ---------------------------------------------------------------------
// Unreachable-code elimination
// ---------------------------------------------------------------------

fn remove_unreachable(f: &mut YirFn) -> usize {
    if f.insts.is_empty() {
        return 0;
    }
    let labels = label_index(f);
    let mut reachable = vec![false; f.insts.len()];
    let mut stack = vec![0usize];
    while let Some(i) = stack.pop() {
        if i >= f.insts.len() || reachable[i] {
            continue;
        }
        reachable[i] = true;
        match &f.insts[i] {
            Inst::Br(l) => {
                if let Some(t) = labels.get(l) {
                    stack.push(*t);
                }
            }
            Inst::BrCond(_, a, b) => {
                for l in [a, b] {
                    if let Some(t) = labels.get(l) {
                        stack.push(*t);
                    }
                }
            }
            Inst::Ret(..) => {}
            _ => stack.push(i + 1),
        }
    }
    let before = f.insts.len();
    let mut idx = 0;
    f.insts.retain(|_| {
        let keep = reachable[idx];
        idx += 1;
        keep
    });
    before - f.insts.len()
}

// ---------------------------------------------------------------------
// Dead-store elimination (scalar locals, CFG liveness)
// ---------------------------------------------------------------------

fn is_scalar(ty: &Type) -> bool {
    ty.is_numeric() || matches!(ty, Type::Bool | Type::Char)
}

fn remove_dead_stores(f: &mut YirFn) -> usize {
    let nlocals = f.locals.len();
    if nlocals == 0 {
        return 0;
    }
    let addr_taken: HashSet<Local> = f
        .insts
        .iter()
        .filter_map(|i| match i {
            Inst::AddrLocal(_, l) => Some(*l),
            _ => None,
        })
        .collect();
    let blks = blocks(f);
    let labels = label_index(f);
    let succs: Vec<Vec<usize>> = (0..blks.len())
        .map(|b| block_successors(f, &blks, &labels, b))
        .collect();
    // Backward liveness over locals.
    let mut live_in: Vec<HashSet<Local>> = vec![HashSet::new(); blks.len()];
    let mut live_out: Vec<HashSet<Local>> = vec![HashSet::new(); blks.len()];
    for _ in 0..(blks.len() * 4 + 16) {
        let mut changed = false;
        for b in (0..blks.len()).rev() {
            let mut out: HashSet<Local> = HashSet::new();
            for s in &succs[b] {
                out.extend(live_in[*s].iter().copied());
            }
            let mut live = out.clone();
            for inst in f.insts[blks[b].0..blks[b].1].iter().rev() {
                match inst {
                    Inst::LoadLocal(_, l) | Inst::AddrLocal(_, l) | Inst::DropLocal(l, _) => {
                        live.insert(*l);
                    }
                    Inst::StoreLocal(l, _) => {
                        live.remove(l);
                    }
                    _ => {}
                }
            }
            if out != live_out[b] || live != live_in[b] {
                live_out[b] = out;
                live_in[b] = live;
                changed = true;
            }
        }
        if !changed {
            break;
        }
    }
    let mut dead: HashSet<usize> = HashSet::new();
    for (b, (s, e)) in blks.iter().enumerate() {
        let mut live = live_out[b].clone();
        for i in (*s..*e).rev() {
            match &f.insts[i] {
                Inst::LoadLocal(_, l) | Inst::AddrLocal(_, l) | Inst::DropLocal(l, _) => {
                    live.insert(*l);
                }
                Inst::StoreLocal(l, _) => {
                    if *l < nlocals
                        && is_scalar(&f.locals[*l])
                        && !addr_taken.contains(l)
                        && !live.contains(l)
                    {
                        dead.insert(i);
                    }
                    live.remove(l);
                }
                _ => {}
            }
        }
    }
    let before = f.insts.len();
    let mut idx = 0;
    f.insts.retain(|_| {
        let keep = !dead.contains(&idx);
        idx += 1;
        keep
    });
    before - f.insts.len()
}

// ---------------------------------------------------------------------
// Dead pure-temp elimination
// ---------------------------------------------------------------------

fn is_pure(inst: &Inst) -> bool {
    match inst {
        Inst::ConstInt(..)
        | Inst::ConstFloat(..)
        | Inst::ConstFloat32(..)
        | Inst::ConstBool(..)
        | Inst::FnAddr(..)
        | Inst::LoadLocal(..)
        | Inst::AddrLocal(..)
        | Inst::FieldAddr(..)
        | Inst::Not(..)
        | Inst::ToFloat(..)
        | Inst::ToInt(..) => true,
        // Wrapping ops and overflow predicates never trap.
        Inst::BinWrap(..) | Inst::BinOverflow(..) => true,
        // Checked integer ops can trap; only non-trapping ops are pure.
        Inst::Bin(_, op, _, _, ty) => {
            ty.is_float()
                || matches!(
                    op,
                    BinOp::BitAnd
                        | BinOp::BitOr
                        | BinOp::BitXor
                        | BinOp::Eq
                        | BinOp::NotEq
                        | BinOp::Lt
                        | BinOp::Le
                        | BinOp::Gt
                        | BinOp::Ge
                        | BinOp::And
                        | BinOp::Or
                )
        }
        Inst::Neg(_, _, ty) => ty.is_float(),
        _ => false,
    }
}

fn remove_dead_pure(f: &mut YirFn) -> usize {
    let mut used: HashSet<Temp> = HashSet::new();
    for inst in &f.insts {
        used.extend(inst_uses(inst));
    }
    let before = f.insts.len();
    f.insts.retain(|inst| match inst_def(inst) {
        Some(t) => used.contains(&t) || !is_pure(inst),
        None => true,
    });
    before - f.insts.len()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn func(
        name: &str,
        params: Vec<(Local, Type)>,
        ret: Type,
        locals: Vec<Type>,
        insts: Vec<Inst>,
    ) -> YirFn {
        let mut temp_types = HashMap::new();
        for inst in &insts {
            if let Some(d) = inst_def(inst) {
                temp_types.insert(d, Type::Int);
            }
        }
        YirFn {
            name: name.to_string(),
            line: 1,
            params,
            ret,
            locals,
            temp_types,
            insts,
        }
    }

    #[test]
    fn inlines_small_fn_and_eliminates_dead_fn() {
        // fn add(a, b) { return a + b; }
        let add = func(
            "add",
            vec![(0, Type::Int), (1, Type::Int)],
            Type::Int,
            vec![Type::Int, Type::Int],
            vec![
                Inst::Label("entry".into()),
                Inst::LoadLocal(1, 0),
                Inst::LoadLocal(2, 1),
                Inst::Bin(3, BinOp::Add, 1, 2, Type::Int),
                Inst::Ret(Some(3), Type::Int),
            ],
        );
        let unused = func(
            "unused",
            vec![],
            Type::Int,
            vec![],
            vec![
                Inst::Label("entry".into()),
                Inst::ConstInt(1, 9),
                Inst::Ret(Some(1), Type::Int),
            ],
        );
        let main = func(
            "main",
            vec![],
            Type::Int,
            vec![],
            vec![
                Inst::Label("entry".into()),
                Inst::ConstInt(1, 40),
                Inst::ConstInt(2, 2),
                Inst::Call(
                    3,
                    "add".into(),
                    vec![1, 2],
                    vec![Type::Int, Type::Int],
                    Type::Int,
                ),
                Inst::Ret(Some(3), Type::Int),
            ],
        );
        let mut module = YirModule {
            fns: vec![add, unused, main],
        };
        let stats = optimize(&mut module);
        assert_eq!(stats.inlined, 1);
        assert_eq!(module.fns.len(), 1, "add inlined, unused eliminated");
        assert_eq!(module.fns[0].name, "main");
        // 40 + 2 folds to a constant return.
        assert!(module.fns[0]
            .insts
            .iter()
            .any(|i| matches!(i, Inst::ConstInt(_, 42))));
        assert!(module.verify().is_ok(), "{:?}", module.verify());
    }

    #[test]
    fn does_not_inline_recursive_fn() {
        // fn f(n) { return f(n); } called from main.
        let f = func(
            "f",
            vec![(0, Type::Int)],
            Type::Int,
            vec![Type::Int],
            vec![
                Inst::Label("entry".into()),
                Inst::LoadLocal(1, 0),
                Inst::Call(2, "f".into(), vec![1], vec![Type::Int], Type::Int),
                Inst::Ret(Some(2), Type::Int),
            ],
        );
        let main = func(
            "main",
            vec![],
            Type::Int,
            vec![],
            vec![
                Inst::Label("entry".into()),
                Inst::ConstInt(1, 1),
                Inst::Call(2, "f".into(), vec![1], vec![Type::Int], Type::Int),
                Inst::Ret(Some(2), Type::Int),
            ],
        );
        let mut module = YirModule { fns: vec![f, main] };
        let stats = optimize(&mut module);
        assert_eq!(stats.inlined, 0);
        assert_eq!(module.fns.len(), 2);
        assert!(module.verify().is_ok());
    }

    #[test]
    fn algebraic_identities_and_traps_kept() {
        // main(x-ish): (v * 1 + 0) with v loaded from a local, plus a
        // division by a non-constant that must stay (it can trap).
        let main = func(
            "main",
            vec![],
            Type::Int,
            vec![Type::Int],
            vec![
                Inst::Label("entry".into()),
                Inst::LoadLocal(1, 0),
                Inst::ConstInt(2, 1),
                Inst::Bin(3, BinOp::Mul, 1, 2, Type::Int),
                Inst::ConstInt(4, 0),
                Inst::Bin(5, BinOp::Add, 3, 4, Type::Int),
                Inst::Bin(6, BinOp::Div, 5, 1, Type::Int),
                Inst::Ret(Some(6), Type::Int),
            ],
        );
        let mut module = YirModule { fns: vec![main] };
        let stats = optimize(&mut module);
        assert!(stats.algebraic >= 2, "{stats}");
        let insts = &module.fns[0].insts;
        assert!(
            insts
                .iter()
                .any(|i| matches!(i, Inst::Bin(_, BinOp::Div, _, _, _))),
            "trapping division must remain: {insts:?}"
        );
        assert!(
            !insts
                .iter()
                .any(|i| matches!(i, Inst::Bin(_, BinOp::Mul, _, _, _))),
            "x*1 must be simplified away: {insts:?}"
        );
        assert!(module.verify().is_ok());
    }
}
