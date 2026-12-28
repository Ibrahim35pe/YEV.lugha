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
    pub devirtualized: usize,
    pub escape_stacked: usize,
    pub unrolled: usize,
    pub vectorized: usize,
}

impl std::fmt::Display for OptStats {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "inlined={} dead_fns={} folded={} algebraic={} cse={} \
             local_prop={} branches={} unreachable={} dead_stores={} \
             dead_insts={} devirtualized={} escape_stacked={} \
             unrolled={} vectorized={}",
            self.inlined,
            self.dead_fns,
            self.folded,
            self.algebraic,
            self.cse,
            self.local_prop,
            self.branches,
            self.unreachable,
            self.dead_stores,
            self.dead_insts,
            self.devirtualized,
            self.escape_stacked,
            self.unrolled,
            self.vectorized
        )
    }
}

const MAX_INLINE_INSTS: usize = 40;
const MAX_CALLER_INSTS: usize = 3000;
const MAX_INLINES: usize = 256;

/// `tailrec` self tail calls become a loop (constant
/// stack). Every YIR value is one word, so parameters of
/// any type (String, List, struct, dyn, ...) rebind by
/// storing the already-computed argument temps. A site
/// only qualifies when `Ret` immediately follows the
/// call, which guarantees no frame cleanup (drops of
/// locals live across the call would sit between them)
/// is skipped by looping; drops on other paths still run
/// per iteration / at the final return. Runs with or
/// without `--opt`.
pub fn eliminate_tail_calls(module: &mut YirModule) -> usize {
    let mut done = 0;
    for f in &mut module.fns {
        if !f.tailrec {
            continue;
        }
        let mut sites: Vec<usize> = Vec::new();
        for i in 0..f.insts.len().saturating_sub(1) {
            if let Inst::Call(t, name, args, _, _) = &f.insts[i] {
                if *name == f.name
                    && args.len() == f.params.len()
                    && matches!(&f.insts[i + 1], Inst::Ret(Some(r), _) if r == t)
                {
                    sites.push(i);
                }
            }
        }
        if sites.is_empty() {
            continue;
        }
        let entry = format!("tailrec_entry_{}", f.name.replace('$', "_"));
        // Replace from the end so indices stay valid.
        for i in sites.iter().rev() {
            let Inst::Call(_, _, args, _, _) = f.insts[*i].clone() else {
                continue;
            };
            let mut replacement: Vec<Inst> = args
                .iter()
                .zip(f.params.iter())
                .map(|(arg, (local, _))| Inst::StoreLocal(*local, *arg))
                .collect();
            replacement.push(Inst::Br(entry.clone()));
            f.insts.splice(*i..=*i + 1, replacement);
            done += 1;
        }
        f.insts.insert(0, Inst::Label(entry));
    }
    done
}

/// Whole-program optimisation options (spec 16.3): LTO raises
/// inlining limits and runs the whole-program passes
/// (devirtualisation / escape analysis) to a fixed point; PGO
/// data (call counts from `yevc profile --json`, locked by the
/// caller) makes hot callees inline at a higher limit and
/// never-called callees not inline at all. `size_first`
/// (release size policy) disables unrolling/vectorisation and
/// shrinks the inline limit.
#[derive(Clone, Default)]
pub struct OptOptions {
    pub lto: bool,
    pub size_first: bool,
    pub pgo_calls: HashMap<String, u64>,
}

pub fn optimize(module: &mut YirModule) -> OptStats {
    optimize_with(module, &OptOptions::default())
}

pub fn optimize_with(module: &mut YirModule, opts: &OptOptions) -> OptStats {
    let mut stats = OptStats::default();
    eliminate_tail_calls(module);
    // Inline, simplify (which shrinks callees), inline again: a chain
    // of small wrappers collapses over a few cycles. Devirtualisation
    // runs each cycle: inlining a higher-order wrapper exposes the
    // known function box at the indirect call site.
    for _ in 0..3 {
        let before = stats.inlined;
        inline_module(module, &mut stats, opts);
        for f in &mut module.fns {
            optimize_fn(f, &mut stats);
            stats.devirtualized += devirtualize(f);
            stats.escape_stacked += escape_scalar_replace(f);
            if !opts.size_first {
                stats.vectorized += vectorize_pairs(f);
            }
        }
        if stats.inlined == before {
            break;
        }
    }
    if !opts.size_first {
        for f in &mut module.fns {
            stats.unrolled += unroll_loops(f);
            optimize_fn(f, &mut stats);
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
        Inst::CallIndirect(_, callee, args, _, _) | Inst::CallPtr(_, callee, args, _, _) => {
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
        | Inst::CallPtr(t, _, _, _, _)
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
        Inst::CallIndirect(_, callee, args, _, _) | Inst::CallPtr(_, callee, args, _, _) => {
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

fn inline_module(module: &mut YirModule, stats: &mut OptStats, opts: &OptOptions) {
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
                // `noinline` is never inlined; `inline`
                // raises the size threshold tenfold.
                let mut limit = if callee.inline_hint > 0 {
                    MAX_INLINE_INSTS * 10
                } else if opts.size_first {
                    MAX_INLINE_INSTS / 4
                } else if opts.lto {
                    MAX_INLINE_INSTS * 4
                } else {
                    MAX_INLINE_INSTS
                };
                // PGO: a callee the locked profile never called
                // is cold — inlining it only bloats; a hot one
                // earns a much larger budget.
                if let Some(&calls) = opts.pgo_calls.get(name) {
                    if calls == 0 {
                        continue;
                    }
                    if calls >= 100 {
                        limit *= 8;
                    } else if calls >= 10 {
                        limit *= 2;
                    }
                }
                if callee.inline_hint < 0
                    // A tailrec body is a loop after
                    // tail-call elimination; inlining it
                    // produced invalid YIR (and no win).
                    || callee.tailrec
                    || callee.insts.len() > limit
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
        Inst::CallPtr(a, callee, args, tys, ret) => Inst::CallPtr(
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
        Inst::GlobalLoad(a, name, ty) => Inst::GlobalLoad(t(*a), name.clone(), ty.clone()),
        Inst::GlobalStore(name, a) => Inst::GlobalStore(name.clone(), t(*a)),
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

/// Closure50-a: a constant's value *as* `ty`. Internal
/// lowering reuses plain `Int` constants as words of wider
/// or unsigned values (e.g. the low word of an Int128
/// literal is a `ConstInt(-5)` feeding a `UInt64` borrow
/// comparison); reading that as the signed value -5 folded
/// `0u64 < 2^64 - 5` to false and miscompiled
/// `0i128 - 18446744073709551611i128` under `--opt` (it
/// printed 5). Reinterpret the bit pattern at `ty`'s width
/// and signedness. Typed constants already carry their
/// value and pass through unchanged.
fn const_value_for(c: &Const, ty: &Type) -> Option<i128> {
    let v = const_int_value(c)?;
    if *ty == Type::Char {
        return Some(v);
    }
    let bits = ty.int_bits()?;
    if bits >= 128 {
        return Some(v);
    }
    let mask: i128 = (1i128 << bits) - 1;
    let u = v & mask;
    let (_, max) = ty.int_range()?;
    if ty.is_signed_int() && u > max {
        Some(u - (mask + 1))
    } else {
        Some(u)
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
            // Closure51-a: `MIN % -1` traps at runtime
            // (the quotient overflows, like `MIN / -1`;
            // `checked_rem` likewise returns None), but in
            // i128 the remainder of a narrower MIN is 0 and
            // in range, so folding it erased the trap:
            // `--opt` printed 0 where plain aborted with
            // `integer overflow`, at every signed width.
            if x == min && y == -1 {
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
        let (x, y) = (
            const_value_for(a, operand_ty)?,
            const_value_for(b, operand_ty)?,
        );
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
    if let Some(v) = const_value_for(c, from) {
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
                    let (x, y) = (const_value_for(x, ty), const_value_for(y, ty));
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
                (Some(x), Some(y)) => match (const_value_for(x, ty), const_value_for(y, ty)) {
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
            Inst::Call(..)
            | Inst::CallIndirect(..)
            | Inst::CallPtr(..)
            | Inst::RtCall(..)
            | Inst::FieldStore(..) => {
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

// ---------------------------------------------------------------------
// Devirtualisation, escape analysis, loop unrolling, vectorisation
// (spec 16.3 whole-program passes; docs/closure-compiler.md)
// ---------------------------------------------------------------------

fn fresh_temp(f: &YirFn) -> Temp {
    let mut m = 0;
    for inst in &f.insts {
        if let Some(d) = inst_def(inst) {
            m = m.max(d);
        }
        for u in inst_uses(inst) {
            m = m.max(u);
        }
    }
    m + 1
}

/// Devirtualisation: an indirect call whose callee box provably
/// holds one known function. YEV function values are boxes whose
/// slot 0 is the code address (`fn.addr`); when the box temp at a
/// `CallIndirect` was allocated in this function, slot 0 was
/// stored exactly once from a `FnAddr`, and nothing else stores
/// slot 0 of that box, the indirect call is exactly a direct
/// call to that function with the same env box as first
/// argument — the same call the indirect form makes after
/// loading `[box]`. Single-target virtual-method dispatch is
/// already devirtualised at lowering (`needs_dispatch`); this
/// pass covers function values exposed by inlining.
fn devirtualize(f: &mut YirFn) -> usize {
    // temp -> known function name for FnAddr temps.
    let mut fn_addr: HashMap<Temp, String> = HashMap::new();
    for inst in &f.insts {
        if let Inst::FnAddr(t, name) = inst {
            fn_addr.insert(*t, name.clone());
        }
    }
    // box temp -> known target, or None when slot 0 is written
    // with anything unknown / more than once.
    let mut known: HashMap<Temp, Option<String>> = HashMap::new();
    for inst in &f.insts {
        if let Inst::FieldStore(base, 0, val) = inst {
            let target = fn_addr.get(val).cloned();
            match known.get(base) {
                None => {
                    known.insert(*base, target);
                }
                Some(_) => {
                    known.insert(*base, None);
                }
            }
        }
    }
    let mut done = 0;
    for inst in &mut f.insts {
        if let Inst::CallIndirect(t, callee, args, arg_tys, ret) = inst {
            if let Some(Some(name)) = known.get(callee) {
                let mut all_args = vec![*callee];
                all_args.extend(args.iter().copied());
                *inst = Inst::Call(*t, name.clone(), all_args, arg_tys.clone(), ret.clone());
                done += 1;
            }
        }
    }
    done
}

/// Escape analysis + scalar replacement (stack allocation): a
/// heap box that never escapes this function — allocated here,
/// stored once into one local (or never stored), every use of
/// the box temp and of loads of that local is a field load or
/// store, all field types are scalar (so dropping it frees
/// memory and nothing else), and allocation-to-last-use stays
/// inside one straight-line region — is replaced by one fresh
/// stack local per slot. Field loads/stores become local
/// loads/stores, the allocation, the box store/loads and the
/// drop disappear. Anything that could observe the box
/// identity or address (calls, returns, field addresses,
/// storing it elsewhere, address-of the local) disqualifies it.
fn escape_scalar_replace(f: &mut YirFn) -> usize {
    let mut total = 0;
    loop {
        let mut replaced = false;
        'scan: for ai in 0..f.insts.len() {
            let Inst::AllocBox(box_t, slots) = f.insts[ai] else {
                continue;
            };
            if slots == 0 || slots > 8 {
                continue;
            }
            // The one local the box may be stored into.
            let mut box_local: Option<Local> = None;
            let mut ok = true;
            for inst in &f.insts {
                if let Inst::StoreLocal(l, t) = inst {
                    if *t == box_t {
                        if box_local.is_some() {
                            ok = false;
                        }
                        box_local = Some(*l);
                    }
                }
            }
            if !ok {
                continue;
            }
            if let Some(l) = box_local {
                // Stored exactly once overall, never addressed,
                // not a parameter.
                if f.params.iter().any(|(p, _)| *p == l)
                    || f.insts
                        .iter()
                        .filter(|i| matches!(i, Inst::StoreLocal(x, _) if *x == l))
                        .count()
                        != 1
                    || f.insts
                        .iter()
                        .any(|i| matches!(i, Inst::AddrLocal(_, x) if *x == l))
                {
                    continue;
                }
            }
            // Alias temps: the box temp plus loads of its local.
            let mut aliases: HashSet<Temp> = HashSet::from([box_t]);
            if let Some(l) = box_local {
                for inst in &f.insts {
                    if let Inst::LoadLocal(t, x) = inst {
                        if *x == l {
                            aliases.insert(*t);
                        }
                    }
                }
            }
            // Every use of an alias must be a field load/store
            // base; collect slot types (must all be scalar).
            let mut slot_tys: Vec<Option<Type>> = vec![None; slots];
            let mut last_use = ai;
            for (i, inst) in f.insts.iter().enumerate() {
                match inst {
                    Inst::FieldLoad(_, base, slot, ty) if aliases.contains(base) => {
                        if *slot >= slots || !is_scalar(ty) {
                            ok = false;
                        } else {
                            slot_tys[*slot] = Some(ty.clone());
                        }
                        last_use = last_use.max(i);
                    }
                    Inst::FieldStore(base, slot, val) if aliases.contains(base) => {
                        if *slot >= slots {
                            ok = false;
                        } else if let Some(ty) = f.temp_types.get(val) {
                            if !is_scalar(ty) {
                                ok = false;
                            } else if slot_tys[*slot].is_none() {
                                slot_tys[*slot] = Some(ty.clone());
                            }
                        }
                        last_use = last_use.max(i);
                    }
                    Inst::StoreLocal(l, t) if *t == box_t && Some(*l) == box_local => {
                        last_use = last_use.max(i);
                    }
                    Inst::LoadLocal(t, l) if aliases.contains(t) && Some(*l) == box_local => {}
                    _ => {
                        if inst_uses(inst).iter().any(|u| aliases.contains(u)) {
                            ok = false;
                        }
                    }
                }
            }
            if !ok || last_use == ai {
                continue;
            }
            // Straight-line region alloc..=last_use: no labels or
            // branches, so the box cannot be used on a path that
            // skipped its allocation or its field stores.
            if f.insts[ai..=last_use].iter().any(|i| {
                matches!(
                    i,
                    Inst::Label(_) | Inst::Br(_) | Inst::BrCond(..) | Inst::Ret(..)
                )
            }) {
                continue;
            }
            // Fresh stack local per slot, zero-initialised like
            // the heap box was.
            let mut slot_locals: Vec<Local> = Vec::new();
            for ty in &slot_tys {
                slot_locals.push(f.locals.len() as Local);
                f.locals.push(ty.clone().unwrap_or(Type::Int));
            }
            let zero_t = fresh_temp(f);
            f.temp_types.insert(zero_t, Type::Int);
            let mut out: Vec<Inst> = Vec::with_capacity(f.insts.len() + slots + 1);
            for (i, inst) in f.insts.iter().enumerate() {
                if i == ai {
                    out.push(Inst::ConstInt(zero_t, 0));
                    for l in &slot_locals {
                        out.push(Inst::StoreLocal(*l, zero_t));
                    }
                    continue;
                }
                match inst {
                    Inst::FieldLoad(t, base, slot, _) if aliases.contains(base) => {
                        out.push(Inst::LoadLocal(*t, slot_locals[*slot]));
                    }
                    Inst::FieldStore(base, slot, val) if aliases.contains(base) => {
                        out.push(Inst::StoreLocal(slot_locals[*slot], *val));
                    }
                    Inst::StoreLocal(l, t) if *t == box_t && Some(*l) == box_local => {}
                    Inst::LoadLocal(t, l) if aliases.contains(t) && Some(*l) == box_local => {}
                    Inst::DropLocal(l, _) if Some(*l) == box_local => {}
                    other => out.push(other.clone()),
                }
            }
            f.insts = out;
            total += 1;
            replaced = true;
            break 'scan;
        }
        if !replaced {
            return total;
        }
    }
}

/// Vectorisation (SLP pairs): two adjacent scalar lane
/// operations on slots 0 and 1 of two boxes, stored to slots
/// 0 and 1 of a third (possibly aliasing) box, become one
/// SIMD runtime call (`movdqu`/`paddq`/`psubq` for wrapping
/// i64 lanes, `movupd`/`addpd`/`subpd`/`mulpd` for f64
/// lanes; NEON on AArch64). Wrapping integer lanes are exact;
/// f64 lanes keep IEEE results (NaN payload selection is the
/// one thing packed and scalar forms may differ on, as across
/// architectures generally). Checked integer arithmetic is
/// never vectorised: its overflow trap has no packed form.
/// All four loads precede both operations and both stores, so
/// aliasing between the boxes cannot change the result.
fn vectorize_pairs(f: &mut YirFn) -> usize {
    let mut total = 0;
    'outer: loop {
        // Find a lane-0 operation and its lane-1 partner.
        for i in 0..f.insts.len() {
            let (r0, op, a0, b0, is_float) = match &f.insts[i] {
                Inst::BinWrap(r, op @ (BinOp::Add | BinOp::Sub), a, b, Type::Int) => {
                    (*r, *op, *a, *b, false)
                }
                Inst::Bin(r, op @ (BinOp::Add | BinOp::Sub | BinOp::Mul), a, b, Type::Float) => {
                    (*r, *op, *a, *b, true)
                }
                _ => continue,
            };
            // Lane sources must be field loads of slot 0.
            let load_of = |t: Temp| -> Option<(usize, Temp, usize)> {
                f.insts.iter().enumerate().find_map(|(j, inst)| match inst {
                    Inst::FieldLoad(d, base, slot, _) if *d == t => Some((j, *base, *slot)),
                    _ => None,
                })
            };
            let (Some((la0, box_a, 0)), Some((lb0, box_b, 0))) = (load_of(a0), load_of(b0)) else {
                continue;
            };
            // Partner operation on slot-1 loads of the same boxes.
            let mut partner = None;
            for (j, _) in f.insts.iter().enumerate() {
                if j == i {
                    continue;
                }
                let (r1, a1, b1) = match &f.insts[j] {
                    Inst::BinWrap(r, o, a, b, Type::Int) if !is_float && *o == op => (*r, *a, *b),
                    Inst::Bin(r, o, a, b, Type::Float) if is_float && *o == op => (*r, *a, *b),
                    _ => continue,
                };
                if let (Some((la1, ba, 1)), Some((lb1, bb, 1))) = (load_of(a1), load_of(b1)) {
                    if ba == box_a && bb == box_b {
                        partner = Some((j, r1, a1, b1, la1, lb1));
                        break;
                    }
                }
            }
            let Some((j, r1, a1, b1, la1, lb1)) = partner else {
                continue;
            };
            // Stores of r0/r1 to slots 0/1 of one box, after all
            // loads and operations; r0/r1/a*/b* used nowhere else.
            let mut store0 = None;
            let mut store1 = None;
            for (k, inst) in f.insts.iter().enumerate() {
                if let Inst::FieldStore(base, slot, val) = inst {
                    if *val == r0 && *slot == 0 {
                        store0 = Some((k, *base));
                    }
                    if *val == r1 && *slot == 1 {
                        store1 = Some((k, *base));
                    }
                }
            }
            let (Some((s0, box_c)), Some((s1, bc1))) = (store0, store1) else {
                continue;
            };
            if bc1 != box_c {
                continue;
            }
            // Loads and operations may interleave (the natural
            // lowering); what matters for aliasing is that both
            // stores come after every load and operation.
            let last_load = la0.max(lb0).max(la1).max(lb1);
            if s0 < i.max(j).max(last_load) || s1 < i.max(j).max(last_load) {
                continue;
            }
            // No other uses of the lane temps, and nothing with
            // side effects between the first load and last store
            // (the packed form reads/writes both lanes at once).
            let lane_temps: HashSet<Temp> = [a0, b0, a1, b1, r0, r1].into_iter().collect();
            let span_start = la0.min(lb0).min(la1).min(lb1);
            let span_end = s0.max(s1);
            let mut ok = true;
            for (k, inst) in f.insts.iter().enumerate() {
                let is_part = [la0, lb0, la1, lb1, i, j, s0, s1].contains(&k);
                if !is_part && inst_uses(inst).iter().any(|u| lane_temps.contains(u)) {
                    ok = false;
                }
                if k > span_start
                    && k < span_end
                    && !is_part
                    && matches!(
                        inst,
                        Inst::Call(..)
                            | Inst::CallIndirect(..)
                            | Inst::RtCall(..)
                            | Inst::FieldStore(..)
                            | Inst::Label(_)
                            | Inst::Br(_)
                            | Inst::BrCond(..)
                            | Inst::Ret(..)
                            | Inst::DropLocal(..)
                    )
                {
                    ok = false;
                }
            }
            if !ok {
                continue;
            }
            let rt = match (is_float, op) {
                (false, BinOp::Add) => "yev_rt_simd_add_i64x2",
                (false, _) => "yev_rt_simd_sub_i64x2",
                (true, BinOp::Add) => "yev_rt_simd_add_f64x2",
                (true, BinOp::Sub) => "yev_rt_simd_sub_f64x2",
                (true, _) => "yev_rt_simd_mul_f64x2",
            };
            let fresh = fresh_temp(f);
            f.temp_types.insert(fresh, Type::Unit);
            let mut out = Vec::with_capacity(f.insts.len());
            for (k, inst) in f.insts.iter().enumerate() {
                // Insert at the first store: the destination box
                // may be allocated between the operations and
                // the stores, and the call must follow it.
                if k == s0.min(s1) {
                    out.push(Inst::RtCall(
                        fresh,
                        rt,
                        vec![box_c, box_a, box_b],
                        Type::Unit,
                    ));
                }
                if [la0, lb0, la1, lb1, i, j, s0, s1].contains(&k) {
                    continue;
                }
                out.push(inst.clone());
            }
            f.insts = out;
            total += 1;
            continue 'outer;
        }
        return total;
    }
}

/// Loop unrolling: a counted `while` loop whose condition is
/// `load ind; const bound; cmp.lt; br.cond body/end` and whose
/// body is straight-line local computation (no calls, field
/// access, allocation, drops, labels or branches except the
/// back-edge) is unrolled by 4 with the condition re-checked
/// before every copy — the guarded form, exact for any trip
/// count, preserving trap order and every store. Temps defined
/// in the condition/body are renamed per copy; locals are
/// shared, which is the point. Returns copies added.
fn unroll_loops(f: &mut YirFn) -> usize {
    let mut total = 0;
    'outer: loop {
        let labels = label_index(f);
        for ci in 0..f.insts.len() {
            let Inst::Label(cond_label) = &f.insts[ci] else {
                continue;
            };
            if cond_label.starts_with("unroll") {
                continue;
            }
            // Condition block: exactly load/const/cmp/br.cond.
            let Some(Inst::LoadLocal(ind_t, ind_local)) = f.insts.get(ci + 1) else {
                continue;
            };
            let (ind_t, ind_local) = (*ind_t, *ind_local);
            let Some(Inst::ConstInt(bound_t, _)) = f.insts.get(ci + 2) else {
                continue;
            };
            let bound_t = *bound_t;
            let Some(Inst::Bin(cmp_t, BinOp::Lt, x, y, Type::Int)) = f.insts.get(ci + 3) else {
                continue;
            };
            if *x != ind_t || *y != bound_t {
                continue;
            }
            let cmp_t = *cmp_t;
            let Some(Inst::BrCond(c, body_label, end_label)) = f.insts.get(ci + 4) else {
                continue;
            };
            if *c != cmp_t {
                continue;
            }
            let (body_label, end_label) = (body_label.clone(), end_label.clone());
            let Some(&bi) = labels.get(&body_label) else {
                continue;
            };
            if bi != ci + 5 {
                continue;
            }
            // Body: straight-line until `br cond_label`.
            let mut ei = bi + 1;
            let mut ok = true;
            while ei < f.insts.len() {
                match &f.insts[ei] {
                    Inst::Br(l) if l == cond_label => break,
                    Inst::Label(_)
                    | Inst::Br(_)
                    | Inst::BrCond(..)
                    | Inst::Ret(..)
                    | Inst::Call(..)
                    | Inst::CallIndirect(..)
                    | Inst::RtCall(..)
                    | Inst::AllocBox(..)
                    | Inst::FieldLoad(..)
                    | Inst::FieldStore(..)
                    | Inst::FieldAddr(..)
                    | Inst::DropLocal(..)
                    | Inst::AddrLocal(..) => {
                        ok = false;
                        break;
                    }
                    _ => ei += 1,
                }
            }
            if !ok || ei >= f.insts.len() {
                continue;
            }
            let body = &f.insts[bi + 1..ei];
            if body.is_empty() || body.len() > 64 {
                continue;
            }
            // Induction local must be stored in the body (else
            // this is not a counted loop and unrolling only
            // bloats an infinite loop).
            if !body
                .iter()
                .any(|i| matches!(i, Inst::StoreLocal(l, _) if *l == ind_local))
            {
                continue;
            }
            // Build 3 extra guarded copies after the first body.
            let cond_label = cond_label.clone();
            let mut next = fresh_temp(f);
            let mut extra: Vec<Inst> = Vec::new();
            for copy in 1..4 {
                let cl = format!("unroll{copy}_{cond_label}");
                let bl = format!("unroll{copy}_{body_label}");
                // Rename temps defined in cond/body.
                let mut map: HashMap<Temp, Temp> = HashMap::new();
                for inst in f.insts[ci + 1..ci + 5].iter().chain(body.iter()) {
                    if let Some(d) = inst_def(inst) {
                        map.insert(d, next);
                        if let Some(ty) = f.temp_types.get(&d).cloned() {
                            f.temp_types.insert(next, ty);
                        }
                        next += 1;
                    }
                }
                extra.push(Inst::Label(cl));
                for inst in &f.insts[ci + 1..ci + 4] {
                    let mut c = inst.clone();
                    if let Some(d) = inst_def(&c) {
                        rename_def(&mut c, map[&d]);
                    }
                    rewrite_uses(&mut c, &map);
                    extra.push(c);
                }
                extra.push(Inst::BrCond(map[&cmp_t], bl.clone(), end_label.clone()));
                extra.push(Inst::Label(bl));
                for inst in body {
                    let mut c = inst.clone();
                    if let Some(d) = inst_def(&c) {
                        rename_def(&mut c, map[&d]);
                    }
                    rewrite_uses(&mut c, &map);
                    extra.push(c);
                }
                if copy == 3 {
                    extra.push(Inst::Br(cond_label.clone()));
                } else {
                    extra.push(Inst::Br(format!("unroll{}_{cond_label}", copy + 1)));
                }
            }
            // Splice: replace the body's back-edge with the
            // guarded copies (the last copy branches back).
            let mut out: Vec<Inst> = f.insts[..ei].to_vec();
            out.push(Inst::Br(format!("unroll1_{cond_label}")));
            out.extend(extra);
            out.extend(f.insts[ei + 1..].iter().cloned());
            f.insts = out;
            total += 3;
            continue 'outer;
        }
        return total;
    }
}

fn rename_def(inst: &mut Inst, new: Temp) {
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
        | Inst::Bin(t, ..)
        | Inst::BinWrap(t, ..)
        | Inst::BinOverflow(t, ..)
        | Inst::Neg(t, ..)
        | Inst::Not(t, _)
        | Inst::ToFloat(t, _)
        | Inst::ToInt(t, _)
        | Inst::Convert(t, ..)
        | Inst::Call(t, ..)
        | Inst::CallIndirect(t, ..)
        | Inst::RtCall(t, ..)
        | Inst::FieldLoad(t, ..)
        | Inst::FieldAddr(t, ..) => *t = new,
        _ => {}
    }
}

/// Sanitizer instrumentation (`--mode=sanitized`): before every
/// field load/store and indirect call, check the box pointer
/// is non-null and 8-byte aligned in the runtime
/// (`yev_rt_sanitize_ptr`, exit 102 with a message on failure).
/// YEV's checked arithmetic and bounds checks already trap;
/// this catches the pointer-shape violations a memory bug in
/// unsafe/FFI code could introduce. Inserted after
/// optimisation so it covers exactly the accesses that remain.
pub fn sanitize(module: &mut YirModule) -> usize {
    let mut total = 0;
    for f in &mut module.fns {
        let mut next = fresh_temp(f);
        let mut out: Vec<Inst> = Vec::with_capacity(f.insts.len());
        for inst in f.insts.drain(..) {
            let base = match &inst {
                Inst::FieldLoad(_, b, _, _)
                | Inst::FieldStore(b, _, _)
                | Inst::FieldAddr(_, b, _)
                | Inst::CallIndirect(_, b, _, _, _) => Some(*b),
                _ => None,
            };
            if let Some(b) = base {
                f.temp_types.insert(next, Type::Unit);
                out.push(Inst::RtCall(
                    next,
                    "yev_rt_sanitize_ptr",
                    vec![b],
                    Type::Unit,
                ));
                next += 1;
                total += 1;
            }
            out.push(inst);
        }
        f.insts = out;
    }
    total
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
            inline_hint: 0,
            tailrec: false,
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

    #[test]
    fn devirtualizes_known_fn_box() {
        // box = alloc 1; box.0 = fn.addr inc; call.indirect box(41)
        let main = func(
            "main",
            vec![],
            Type::Int,
            vec![],
            vec![
                Inst::Label("entry".into()),
                Inst::AllocBox(1, 1),
                Inst::FnAddr(2, "inc".into()),
                Inst::FieldStore(1, 0, 2),
                Inst::ConstInt(3, 41),
                Inst::CallIndirect(4, 1, vec![3], vec![Type::Int, Type::Int], Type::Int),
                Inst::Ret(Some(4), Type::Int),
            ],
        );
        let mut f = main;
        assert_eq!(devirtualize(&mut f), 1);
        assert!(f.insts.iter().any(
            |i| matches!(i, Inst::Call(_, n, args, _, _) if n == "inc" && args == &vec![1, 3])
        ));
        // A second, unknown store to slot 0 blocks it.
        let mut g = func(
            "main",
            vec![(0, Type::Int)],
            Type::Int,
            vec![Type::Int],
            vec![
                Inst::Label("entry".into()),
                Inst::AllocBox(1, 1),
                Inst::FnAddr(2, "inc".into()),
                Inst::FieldStore(1, 0, 2),
                Inst::LoadLocal(5, 0),
                Inst::FieldStore(1, 0, 5),
                Inst::ConstInt(3, 41),
                Inst::CallIndirect(4, 1, vec![3], vec![Type::Int, Type::Int], Type::Int),
                Inst::Ret(Some(4), Type::Int),
            ],
        );
        assert_eq!(devirtualize(&mut g), 0);
    }

    #[test]
    fn escape_scalar_replaces_non_escaping_box() {
        // p = alloc 2; p.0 = 3; p.1 = 4; return p.0 + p.1
        let mut f = func(
            "main",
            vec![],
            Type::Int,
            vec![Type::Int],
            vec![
                Inst::Label("entry".into()),
                Inst::ConstInt(1, 3),
                Inst::ConstInt(2, 4),
                Inst::AllocBox(3, 2),
                Inst::FieldStore(3, 0, 1),
                Inst::FieldStore(3, 1, 2),
                Inst::StoreLocal(0, 3),
                Inst::LoadLocal(4, 0),
                Inst::FieldLoad(5, 4, 0, Type::Int),
                Inst::LoadLocal(6, 0),
                Inst::FieldLoad(7, 6, 1, Type::Int),
                Inst::Bin(8, BinOp::Add, 5, 7, Type::Int),
                Inst::DropLocal(0, Type::Named("Point".into())),
                Inst::Ret(Some(8), Type::Int),
            ],
        );
        assert_eq!(escape_scalar_replace(&mut f), 1);
        assert!(!f.insts.iter().any(|i| matches!(
            i,
            Inst::AllocBox(..) | Inst::FieldLoad(..) | Inst::FieldStore(..) | Inst::DropLocal(..)
        )));
        // Escaping box (returned) is left alone.
        let mut g = func(
            "main",
            vec![],
            Type::Int,
            vec![],
            vec![
                Inst::Label("entry".into()),
                Inst::AllocBox(1, 1),
                Inst::ConstInt(2, 7),
                Inst::FieldStore(1, 0, 2),
                Inst::Ret(Some(1), Type::Int),
            ],
        );
        assert_eq!(escape_scalar_replace(&mut g), 0);
    }

    #[test]
    fn unrolls_counted_loop_by_four() {
        // while i < 100 { s += i; i += 1 }
        let mut f = func(
            "main",
            vec![],
            Type::Int,
            vec![Type::Int, Type::Int],
            vec![
                Inst::Label("entry".into()),
                Inst::ConstInt(1, 0),
                Inst::StoreLocal(0, 1),
                Inst::StoreLocal(1, 1),
                Inst::Br("while_cond1".into()),
                Inst::Label("while_cond1".into()),
                Inst::LoadLocal(2, 1),
                Inst::ConstInt(3, 100),
                Inst::Bin(4, BinOp::Lt, 2, 3, Type::Int),
                Inst::BrCond(4, "while_body2".into(), "while_end3".into()),
                Inst::Label("while_body2".into()),
                Inst::LoadLocal(5, 0),
                Inst::LoadLocal(6, 1),
                Inst::Bin(7, BinOp::Add, 5, 6, Type::Int),
                Inst::StoreLocal(0, 7),
                Inst::LoadLocal(8, 1),
                Inst::ConstInt(9, 1),
                Inst::Bin(10, BinOp::Add, 8, 9, Type::Int),
                Inst::StoreLocal(1, 10),
                Inst::Br("while_cond1".into()),
                Inst::Label("while_end3".into()),
                Inst::LoadLocal(11, 0),
                Inst::Ret(Some(11), Type::Int),
            ],
        );
        assert_eq!(unroll_loops(&mut f), 3);
        let bodies = f
            .insts
            .iter()
            .filter(|i| matches!(i, Inst::Label(l) if l.contains("body")))
            .count();
        assert_eq!(bodies, 4);
        let module = YirModule { fns: vec![f] };
        assert!(module.verify().is_ok(), "{:?}", module.verify());
    }

    #[test]
    fn vectorizes_wrapping_lane_pair() {
        // c.0 = a.0 +% b.0; c.1 = a.1 +% b.1  (boxes in locals)
        let mut f = func(
            "main",
            vec![(0, Type::Int), (1, Type::Int), (2, Type::Int)],
            Type::Int,
            vec![Type::Int, Type::Int, Type::Int],
            vec![
                Inst::Label("entry".into()),
                Inst::LoadLocal(1, 0),
                Inst::LoadLocal(2, 1),
                Inst::LoadLocal(3, 2),
                Inst::FieldLoad(4, 1, 0, Type::Int),
                Inst::FieldLoad(5, 2, 0, Type::Int),
                Inst::BinWrap(6, BinOp::Add, 4, 5, Type::Int),
                Inst::FieldLoad(7, 1, 1, Type::Int),
                Inst::FieldLoad(8, 2, 1, Type::Int),
                Inst::BinWrap(9, BinOp::Add, 7, 8, Type::Int),
                Inst::FieldStore(3, 0, 6),
                Inst::FieldStore(3, 1, 9),
                Inst::ConstInt(10, 0),
                Inst::Ret(Some(10), Type::Int),
            ],
        );
        assert_eq!(vectorize_pairs(&mut f), 1);
        assert!(f.insts.iter().any(|i| matches!(
            i,
            Inst::RtCall(_, "yev_rt_simd_add_i64x2", args, _) if args == &vec![3, 1, 2]
        )));
        // Checked arithmetic must not vectorise.
        let mut g = f.clone();
        g.insts = vec![
            Inst::Label("entry".into()),
            Inst::LoadLocal(1, 0),
            Inst::LoadLocal(2, 1),
            Inst::LoadLocal(3, 2),
            Inst::FieldLoad(4, 1, 0, Type::Int),
            Inst::FieldLoad(5, 2, 0, Type::Int),
            Inst::Bin(6, BinOp::Add, 4, 5, Type::Int),
            Inst::FieldLoad(7, 1, 1, Type::Int),
            Inst::FieldLoad(8, 2, 1, Type::Int),
            Inst::Bin(9, BinOp::Add, 7, 8, Type::Int),
            Inst::FieldStore(3, 0, 6),
            Inst::FieldStore(3, 1, 9),
            Inst::ConstInt(10, 0),
            Inst::Ret(Some(10), Type::Int),
        ];
        assert_eq!(vectorize_pairs(&mut g), 0);
    }

    #[test]
    fn sanitize_inserts_pointer_checks() {
        let main = func(
            "main",
            vec![(0, Type::Int)],
            Type::Int,
            vec![Type::Int],
            vec![
                Inst::Label("entry".into()),
                Inst::LoadLocal(1, 0),
                Inst::FieldLoad(2, 1, 0, Type::Int),
                Inst::Ret(Some(2), Type::Int),
            ],
        );
        let mut module = YirModule { fns: vec![main] };
        assert_eq!(sanitize(&mut module), 1);
        assert!(module.fns[0]
            .insts
            .iter()
            .any(|i| matches!(i, Inst::RtCall(_, "yev_rt_sanitize_ptr", _, _))));
    }
}
