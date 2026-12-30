//! M7 tools: lint warnings and project (yev.toml) support.
use crate::ast::*;
use std::collections::{HashMap, HashSet};

/// One lint warning. `line` is the raw span line (main.rs decodes the
/// per-file line offset used for import attribution).
pub struct LintWarning {
    pub line: usize,
    pub col: usize,
    pub message: String,
}

pub fn lint(prog: &Program) -> Vec<LintWarning> {
    let mut warnings = Vec::new();
    // A program without `main` is a library: its functions are the
    // exported API, not dead code.
    let is_library = !prog
        .items
        .iter()
        .any(|i| matches!(i, Item::Fn(f) if f.name == "main"));
    // Closure54-a: who calls each name, by caller identity.
    // The old set of called names had three holes: a
    // function called only from a class method (or a class
    // field default) was reported unused, a function that
    // only calls itself counted as used, and an unused
    // local function was reported under its hoisted
    // internal name (`$local$1$inner`).
    let mut called_by: HashMap<String, HashSet<String>> = HashMap::new();
    fn note_calls(called_by: &mut HashMap<String, HashSet<String>>, caller: String, body: &Block) {
        let mut names = HashSet::new();
        collect_calls_block(body, &mut names);
        for name in names {
            called_by.entry(name).or_default().insert(caller.clone());
        }
    }
    for item in &prog.items {
        match item {
            Item::Fn(f) => note_calls(&mut called_by, format!("fn:{}", f.name), &f.body),
            Item::Impl(im) => {
                for m in &im.methods {
                    note_calls(
                        &mut called_by,
                        format!("impl:{}:{}", im.type_name, m.name),
                        &m.body,
                    );
                }
            }
            Item::Class(c) => {
                for field in &c.fields {
                    if let Some(default) = &field.default {
                        let mut names = HashSet::new();
                        collect_calls_expr(default, &mut names);
                        for name in names {
                            called_by
                                .entry(name)
                                .or_default()
                                .insert(format!("class:{}:field", c.name));
                        }
                    }
                }
                for m in &c.methods {
                    note_calls(
                        &mut called_by,
                        format!("class:{}:{}", c.name, m.decl.name),
                        &m.decl.body,
                    );
                }
            }
            Item::Const(k) => {
                let mut names = HashSet::new();
                collect_calls_expr(&k.value, &mut names);
                for name in names {
                    called_by
                        .entry(name)
                        .or_default()
                        .insert(format!("const:{}", k.name));
                }
            }
            _ => {}
        }
    }
    for item in &prog.items {
        match item {
            Item::Impl(im) => {
                for m in &im.methods {
                    lint_block(&m.body, &mut warnings);
                }
            }
            Item::Class(c) => {
                for m in &c.methods {
                    lint_block(&m.decl.body, &mut warnings);
                }
            }
            Item::Fn(f) => {
                let self_caller = format!("fn:{}", f.name);
                let used = called_by
                    .get(&f.name)
                    .is_some_and(|callers| callers.iter().any(|c| *c != self_caller));
                // Synthetic declarations (`$async$...`,
                // contract inners) are not the user's dead
                // code; a hoisted local function is, under
                // its written name.
                let synthetic = f.name.starts_with('$') && !f.name.starts_with("$local$");
                if !is_library && f.name != "main" && !used && !synthetic {
                    warnings.push(LintWarning {
                        line: f.span.line,
                        col: f.span.col,
                        message: format!("unused function `{}`", lint_fn_display(&f.name)),
                    });
                }
                lint_block(&f.body, &mut warnings);
            }
            _ => {}
        }
    }
    // Closure53-a lint pass: unreachable match arms, pure
    // expression statements (`a == 2;` for `a = 2;`), and a
    // discarded `Result` from a same-file function. None of
    // these was reported before: a dead arm, a no-op
    // statement and an ignored error all passed `yevc lint`
    // with "ok: no warnings".
    let result_fns = result_returning_fns(prog);
    for item in &prog.items {
        match item {
            Item::Fn(f) => lint_effects_block(&f.body, &result_fns, &mut warnings),
            Item::Impl(im) => {
                for m in &im.methods {
                    lint_effects_block(&m.body, &result_fns, &mut warnings);
                }
            }
            Item::Class(c) => {
                for m in &c.methods {
                    lint_effects_block(&m.decl.body, &result_fns, &mut warnings);
                }
            }
            _ => {}
        }
    }
    warnings
}

/// Display form of a function name in a lint warning: a
/// hoisted local function (`$local$1$inner`) shows its
/// written name, anything else goes through the checker's
/// display-name decoding (closure54-a).
fn lint_fn_display(name: &str) -> String {
    if let Some(rest) = name.strip_prefix("$local$") {
        if let Some((_, base)) = rest.split_once('$') {
            return base.to_string();
        }
    }
    crate::checker::fn_display_name(name)
}

/// Same-file names whose every declaration returns
/// `Result<..>`: plain functions and methods separately
/// (closure54-a: a discarded `s.go()` was silent while a
/// discarded `go()` warned). A name with a non-`Result`
/// overload or same-named method on another type could be
/// the one a call resolves to, so it is excluded rather
/// than guessed.
struct ResultNames {
    fns: HashSet<String>,
    methods: HashSet<String>,
}

fn result_returning_fns(prog: &Program) -> ResultNames {
    fn note<'a>(by_name: &mut HashMap<&'a str, bool>, name: &'a str, ret: &TypeExpr) {
        let is_result = matches!(ret, TypeExpr::Result(..));
        by_name
            .entry(name)
            .and_modify(|all| *all = *all && is_result)
            .or_insert(is_result);
    }
    fn keep(by_name: HashMap<&str, bool>) -> HashSet<String> {
        by_name
            .into_iter()
            .filter(|(_, all_result)| *all_result)
            .map(|(name, _)| name.to_string())
            .collect()
    }
    let mut fns: HashMap<&str, bool> = HashMap::new();
    let mut methods: HashMap<&str, bool> = HashMap::new();
    for item in &prog.items {
        match item {
            Item::Fn(f) => note(&mut fns, &f.name, &f.ret),
            Item::Impl(im) => {
                for m in &im.methods {
                    note(&mut methods, &m.name, &m.ret);
                }
            }
            Item::Class(c) => {
                for m in &c.methods {
                    note(&mut methods, &m.decl.name, &m.decl.ret);
                }
            }
            _ => {}
        }
    }
    ResultNames {
        fns: keep(fns),
        methods: keep(methods),
    }
}

fn lint_effects_block(b: &Block, result_fns: &ResultNames, warnings: &mut Vec<LintWarning>) {
    for s in &b.stmts {
        lint_effects_stmt(s, result_fns, warnings);
    }
    if let Some(t) = &b.tail {
        lint_effects_expr(t, result_fns, warnings);
    }
}

fn lint_effects_stmt(s: &Stmt, result_fns: &ResultNames, warnings: &mut Vec<LintWarning>) {
    match s {
        Stmt::Expr(e) => {
            // A discarded `Result`: plain, qualified and
            // generic calls resolve against same-file
            // functions, a method call against same-file
            // methods (closure54-a).
            let discarded = match &e.kind {
                ExprKind::Call(callee, _) => match &callee.kind {
                    ExprKind::Name(name) if result_fns.fns.contains(name) => Some(name.clone()),
                    ExprKind::Qualified(parts)
                        if parts
                            .last()
                            .is_some_and(|name| result_fns.fns.contains(name)) =>
                    {
                        parts.last().cloned()
                    }
                    ExprKind::Field(_, name) if result_fns.methods.contains(name) => {
                        Some(name.clone())
                    }
                    _ => None,
                },
                ExprKind::GenericCall(name, _, _) if result_fns.fns.contains(name) => {
                    Some(name.clone())
                }
                _ => None,
            };
            if let Some(name) = discarded {
                warnings.push(LintWarning {
                    line: e.span.line,
                    col: e.span.col,
                    message: format!(
                        "unused `Result` returned by `{name}`; handle the error or assign it to `_`"
                    ),
                });
            } else if !matches!(e.kind, ExprKind::Call(..) | ExprKind::GenericCall(..))
                && expr_is_pure(e)
            {
                warnings.push(LintWarning {
                    line: e.span.line,
                    col: e.span.col,
                    message: "expression statement has no effect".into(),
                });
            }
            lint_effects_expr(e, result_fns, warnings);
        }
        Stmt::Let { value, .. } | Stmt::LetTuple { value, .. } => {
            lint_effects_expr(value, result_fns, warnings)
        }
        Stmt::Assign { place, value, .. } => {
            lint_effects_expr(place, result_fns, warnings);
            lint_effects_expr(value, result_fns, warnings);
        }
        Stmt::Return(Some(e), _) => lint_effects_expr(e, result_fns, warnings),
        Stmt::If {
            cond, then, els, ..
        } => {
            lint_effects_expr(cond, result_fns, warnings);
            lint_effects_block(then, result_fns, warnings);
            if let Some(el) = els {
                match &**el {
                    StmtOrBlock::Block(b) => lint_effects_block(b, result_fns, warnings),
                    StmtOrBlock::If(inner) => lint_effects_stmt(inner, result_fns, warnings),
                }
            }
        }
        Stmt::While { cond, body, .. } => {
            lint_effects_expr(cond, result_fns, warnings);
            lint_effects_block(body, result_fns, warnings);
        }
        Stmt::For { from, to, body, .. } => {
            lint_effects_expr(from, result_fns, warnings);
            lint_effects_expr(to, result_fns, warnings);
            lint_effects_block(body, result_fns, warnings);
        }
        Stmt::ForEach { iter, body, .. } => {
            lint_effects_expr(iter, result_fns, warnings);
            lint_effects_block(body, result_fns, warnings);
        }
        Stmt::IfLet {
            segs, then, els, ..
        } => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, value, _) | LetChainSeg::Cond(value) => {
                        lint_effects_expr(value, result_fns, warnings)
                    }
                }
            }
            lint_effects_block(then, result_fns, warnings);
            if let Some(el) = els {
                match &**el {
                    StmtOrBlock::Block(b) => lint_effects_block(b, result_fns, warnings),
                    StmtOrBlock::If(inner) => lint_effects_stmt(inner, result_fns, warnings),
                }
            }
        }
        Stmt::WhileLet { segs, body, .. } => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, value, _) | LetChainSeg::Cond(value) => {
                        lint_effects_expr(value, result_fns, warnings)
                    }
                }
            }
            lint_effects_block(body, result_fns, warnings);
        }
        Stmt::LetPattern { value, els, .. } => {
            lint_effects_expr(value, result_fns, warnings);
            if let Some(b) = els {
                lint_effects_block(b, result_fns, warnings);
            }
        }
        Stmt::GuardLet { value, els, .. } => {
            lint_effects_expr(value, result_fns, warnings);
            lint_effects_block(els, result_fns, warnings);
        }
        Stmt::LocalFn(decl) => lint_effects_block(&decl.body, result_fns, warnings),
        Stmt::Return(None, _) | Stmt::Break(..) | Stmt::Continue(..) => {}
    }
}

fn lint_effects_expr(e: &Expr, result_fns: &ResultNames, warnings: &mut Vec<LintWarning>) {
    match &e.kind {
        ExprKind::Match(scrut, arms) => {
            lint_unreachable_arms(arms, warnings);
            lint_effects_expr(scrut, result_fns, warnings);
            for arm in arms {
                if let Some(g) = &arm.guard {
                    lint_effects_expr(g, result_fns, warnings);
                }
                match &arm.body {
                    ArmBody::Expr(body) => lint_effects_expr(body, result_fns, warnings),
                    ArmBody::Block(b) => lint_effects_block(b, result_fns, warnings),
                }
            }
        }
        ExprKind::If(cond, then, els) => {
            lint_effects_expr(cond, result_fns, warnings);
            lint_effects_block(then, result_fns, warnings);
            lint_effects_block(els, result_fns, warnings);
        }
        ExprKind::Block(b) | ExprKind::Defer(b) => lint_effects_block(b, result_fns, warnings),
        ExprKind::Call(callee, args) => {
            lint_effects_expr(callee, result_fns, warnings);
            for a in args {
                lint_effects_expr(a, result_fns, warnings);
            }
        }
        ExprKind::GenericCall(_, _, args) | ExprKind::MacroCall(_, args) => {
            for a in args {
                lint_effects_expr(a, result_fns, warnings);
            }
        }
        ExprKind::Binary(_, a, b) | ExprKind::Index(a, b) | ExprKind::Coalesce(a, b) => {
            lint_effects_expr(a, result_fns, warnings);
            lint_effects_expr(b, result_fns, warnings);
        }
        ExprKind::Unary(_, a)
        | ExprKind::Field(a, _)
        | ExprKind::Try(a)
        | ExprKind::Await(a)
        | ExprKind::Yield(a)
        | ExprKind::YieldFrom(a)
        | ExprKind::Spread(a)
        | ExprKind::NamedArg(_, a)
        | ExprKind::DeferExpr(a) => lint_effects_expr(a, result_fns, warnings),
        ExprKind::ListLit(items) | ExprKind::TupleLit(items) | ExprKind::SpreadList(items) => {
            for i in items {
                lint_effects_expr(i, result_fns, warnings);
            }
        }
        ExprKind::StructLit(_, fields) => {
            for (_, v, _) in fields {
                lint_effects_expr(v, result_fns, warnings);
            }
        }
        ExprKind::Lambda { body, .. } | ExprKind::AsyncLambda { body, .. } => {
            lint_effects_expr(body, result_fns, warnings)
        }
        ExprKind::Guard { cond, els } => {
            lint_effects_expr(cond, result_fns, warnings);
            lint_effects_block(els, result_fns, warnings);
        }
        ExprKind::Select(arms) => {
            for arm in arms {
                match &arm.kind {
                    SelectArmKind::Recv { channel, .. } => {
                        lint_effects_expr(channel, result_fns, warnings)
                    }
                    SelectArmKind::Send { channel, value, .. } => {
                        lint_effects_expr(channel, result_fns, warnings);
                        lint_effects_expr(value, result_fns, warnings);
                    }
                    SelectArmKind::Timeout(t) => lint_effects_expr(t, result_fns, warnings),
                    SelectArmKind::Default => {}
                }
                lint_effects_block(&arm.body, result_fns, warnings);
            }
        }
        ExprKind::Interp(segs) => {
            for seg in segs {
                if let InterpSeg::Expr(inner) = seg {
                    lint_effects_expr(inner, result_fns, warnings);
                }
            }
        }
        ExprKind::When(scrut, arms) => {
            lint_effects_expr(scrut, result_fns, warnings);
            for arm in arms {
                if let Some(g) = &arm.guard {
                    lint_effects_expr(g, result_fns, warnings);
                }
                match &arm.body {
                    ArmBody::Expr(body) => lint_effects_expr(body, result_fns, warnings),
                    ArmBody::Block(b) => lint_effects_block(b, result_fns, warnings),
                }
            }
        }
        ExprKind::IfLet(segs, then, els) => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, value, _) | LetChainSeg::Cond(value) => {
                        lint_effects_expr(value, result_fns, warnings)
                    }
                }
            }
            lint_effects_block(then, result_fns, warnings);
            lint_effects_block(els, result_fns, warnings);
        }
        ExprKind::SafeNav(base, _, args) => {
            lint_effects_expr(base, result_fns, warnings);
            if let Some(args) = args {
                for a in args {
                    lint_effects_expr(a, result_fns, warnings);
                }
            }
        }
        ExprKind::Pipeline(a, b) => {
            lint_effects_expr(a, result_fns, warnings);
            lint_effects_expr(b, result_fns, warnings);
        }
        _ => {}
    }
}

/// An expression with no call, no assignment and no
/// trap-capable operation (index/div/mod/shift can panic,
/// so they are not called effect-free): evaluating it as a
/// statement cannot change anything.
fn expr_is_pure(e: &Expr) -> bool {
    match &e.kind {
        ExprKind::Int(_)
        | ExprKind::Float(_)
        | ExprKind::Num(_)
        | ExprKind::Str(_)
        | ExprKind::Bool(_)
        | ExprKind::Name(_)
        | ExprKind::Qualified(_) => true,
        ExprKind::Unary(UnOp::Ref | UnOp::RefMut, _) => false,
        ExprKind::Unary(_, a) | ExprKind::Field(a, _) => expr_is_pure(a),
        ExprKind::Binary(op, a, b) => {
            !matches!(op, BinOp::Div | BinOp::Mod | BinOp::Shl | BinOp::Shr)
                && expr_is_pure(a)
                && expr_is_pure(b)
        }
        ExprKind::ListLit(items) | ExprKind::TupleLit(items) => items.iter().all(expr_is_pure),
        ExprKind::StructLit(_, fields) => fields.iter().all(|(_, v, _)| expr_is_pure(v)),
        ExprKind::Interp(segs) => segs.iter().all(|seg| match seg {
            InterpSeg::Text(_) => true,
            InterpSeg::Expr(inner) => expr_is_pure(inner),
        }),
        ExprKind::If(cond, then, els) => {
            expr_is_pure(cond) && block_is_pure(then) && block_is_pure(els)
        }
        ExprKind::Match(scrut, arms) => {
            expr_is_pure(scrut)
                && arms.iter().all(|arm| {
                    arm.guard.as_ref().is_none_or(expr_is_pure)
                        && match &arm.body {
                            ArmBody::Expr(body) => expr_is_pure(body),
                            ArmBody::Block(b) => block_is_pure(b),
                        }
                })
        }
        ExprKind::Block(b) => block_is_pure(b),
        ExprKind::Lambda { .. } | ExprKind::AsyncLambda { .. } => true,
        _ => false,
    }
}

fn block_is_pure(b: &Block) -> bool {
    b.stmts
        .iter()
        .all(|s| matches!(s, Stmt::Expr(e) if expr_is_pure(e)))
        && b.tail.as_ref().is_none_or(|t| expr_is_pure(t))
}

/// A pattern that matches every value of its type, as far
/// as syntax alone can tell (`Some(v)` covers every `Some`
/// but is not a catch-all for the whole `Option`, and
/// `Some(3)` covers neither).
fn pattern_is_catch_all(p: &Pattern) -> bool {
    match p {
        Pattern::Wildcard | Pattern::Binding(_) => true,
        Pattern::At(_, inner) => pattern_is_catch_all(inner),
        Pattern::Or(alts) => alts.iter().any(pattern_is_catch_all),
        Pattern::Tuple(parts) => parts.iter().all(pattern_is_catch_all),
        Pattern::Struct { fields, .. } => fields.iter().all(|(_, sub)| pattern_is_catch_all(sub)),
        _ => false,
    }
}

/// The closed integer interval a literal/range pattern
/// covers, if it is one (`None` ends are open). Char
/// literals and ranges share the codepoint interval
/// space: every arm of a match has the same scrutinee
/// type, so an integer interval and a char interval
/// never meet in a program that passed the checker
/// (closure54-a: `'a'..='c'` then `'b'`, and a suffixed
/// literal inside an earlier range, were not reported).
fn pattern_int_interval(p: &Pattern) -> Option<(Option<i128>, Option<i128>)> {
    match p {
        Pattern::Literal(LitPat::Int(n)) => Some((Some(*n as i128), Some(*n as i128))),
        Pattern::Literal(LitPat::Num(v)) => {
            let n: i128 = match v {
                NumValue::Int8(n) => *n as i128,
                NumValue::Int16(n) => *n as i128,
                NumValue::Int32(n) => *n as i128,
                NumValue::Byte(n) => *n as i128,
                NumValue::UInt16(n) => *n as i128,
                NumValue::UInt32(n) => *n as i128,
                NumValue::UInt64(n) => *n as i128,
                NumValue::Int128(n) => *n,
                NumValue::UInt128(n) => i128::try_from(*n).ok()?,
                NumValue::Char(c) => *c as i128,
                NumValue::Float16(_) | NumValue::Float32(_) => return None,
            };
            Some((Some(n), Some(n)))
        }
        Pattern::Range { lo, hi, inclusive } => {
            let lo = lo.as_ref().map(|b| b.value);
            let hi = hi
                .as_ref()
                .map(|b| if *inclusive { b.value } else { b.value - 1 });
            Some((lo, hi))
        }
        Pattern::At(_, inner) => pattern_int_interval(inner),
        _ => None,
    }
}

/// Is `inner` covered by the union of `intervals`
/// (closure54-a: `0..=5`, `6..=10`, then `3..=8` is
/// unreachable even though no single earlier arm
/// contains it)?
fn interval_covered_by_union(
    intervals: &[(Option<i128>, Option<i128>)],
    inner: (Option<i128>, Option<i128>),
) -> bool {
    // Merge the earlier intervals (adjacent integer
    // intervals merge: 0..=5 and 6..=10 cover 0..=10).
    let mut sorted: Vec<(Option<i128>, Option<i128>)> = intervals.to_vec();
    sorted.sort_by_key(|iv| iv.0.unwrap_or(i128::MIN));
    let mut merged: Vec<(Option<i128>, Option<i128>)> = Vec::new();
    for iv in sorted {
        match merged.last_mut() {
            Some(last) => {
                let touches = match (last.1, iv.0) {
                    (None, _) | (_, None) => true,
                    (Some(hi), Some(lo)) => lo <= hi.saturating_add(1),
                };
                if touches {
                    last.1 = match (last.1, iv.1) {
                        (None, _) | (_, None) => None,
                        (Some(a), Some(b)) => Some(a.max(b)),
                    };
                } else {
                    merged.push(iv);
                }
            }
            None => merged.push(iv),
        }
    }
    merged.iter().any(|outer| {
        let lo_ok = match (outer.0, inner.0) {
            (None, _) => true,
            (Some(o), Some(i)) => o <= i,
            (Some(_), None) => false,
        };
        let hi_ok = match (outer.1, inner.1) {
            (None, _) => true,
            (Some(o), Some(i)) => i <= o,
            (Some(_), None) => false,
        };
        lo_ok && hi_ok
    })
}

/// Syntactic duplicate key for a literal/variant pattern,
/// including composites of them (`(1, 2)`, `P { x: 1 }`)
/// and char/suffixed literals (closure54-a).
fn pattern_dup_key(p: &Pattern) -> Option<String> {
    match p {
        Pattern::Literal(LitPat::Str(s)) => Some(format!("str:{s}")),
        Pattern::Literal(LitPat::Bool(b)) => Some(format!("bool:{b}")),
        Pattern::Literal(LitPat::Num(v)) => Some(format!("num:{}", v.render())),
        Pattern::Literal(LitPat::Int(n)) => Some(format!("int:{n}")),
        Pattern::Variant(name, subs) => {
            // Closure59-a: `Some(3)` and `Some(4)` are not
            // duplicates; only an all-binding payload
            // covers the whole variant.
            if subs.iter().all(pattern_is_catch_all) {
                Some(format!("variant:{name}"))
            } else {
                let keys: Option<Vec<String>> = subs.iter().map(pattern_dup_key).collect();
                keys.map(|keys| format!("variant:{name}({})", keys.join(",")))
            }
        }
        Pattern::Tuple(parts) => {
            let keys: Option<Vec<String>> = parts.iter().map(pattern_dup_key).collect();
            keys.map(|keys| format!("tuple:({})", keys.join(",")))
        }
        Pattern::Struct { name, fields, rest } => {
            let mut keys: Vec<String> = Vec::new();
            for (field, sub) in fields {
                keys.push(format!("{field}={}", pattern_dup_key(sub)?));
            }
            keys.sort();
            Some(format!(
                "struct:{name}{{{}}}{}",
                keys.join(","),
                if *rest { ".." } else { "" }
            ))
        }
        Pattern::At(_, inner) => pattern_dup_key(inner),
        _ => None,
    }
}

/// Is every value `p` can match already covered by the
/// earlier unguarded arms?
fn pattern_covered(
    p: &Pattern,
    intervals: &[(Option<i128>, Option<i128>)],
    dup_keys: &HashSet<String>,
) -> bool {
    match p {
        Pattern::Or(alts) => {
            !alts.is_empty()
                && alts
                    .iter()
                    .all(|alt| pattern_covered(alt, intervals, dup_keys))
        }
        Pattern::At(_, inner) => pattern_covered(inner, intervals, dup_keys),
        _ => {
            if let Some(iv) = pattern_int_interval(p) {
                if interval_covered_by_union(intervals, iv) {
                    return true;
                }
            }
            if let Pattern::Variant(name, _) = p {
                if dup_keys.contains(&format!("variant:{name}")) {
                    return true;
                }
            }
            pattern_dup_key(p).is_some_and(|key| dup_keys.contains(&key))
        }
    }
}

fn record_pattern(
    p: &Pattern,
    intervals: &mut Vec<(Option<i128>, Option<i128>)>,
    dup_keys: &mut HashSet<String>,
) {
    match p {
        Pattern::Or(alts) => {
            for alt in alts {
                record_pattern(alt, intervals, dup_keys);
            }
        }
        Pattern::At(_, inner) => record_pattern(inner, intervals, dup_keys),
        _ => {
            if let Some(iv) = pattern_int_interval(p) {
                intervals.push(iv);
            }
            if let Some(key) = pattern_dup_key(p) {
                dup_keys.insert(key);
            }
        }
    }
}

fn lint_unreachable_arms(arms: &[Arm], warnings: &mut Vec<LintWarning>) {
    let mut covered_all = false;
    let mut intervals: Vec<(Option<i128>, Option<i128>)> = Vec::new();
    let mut dup_keys: HashSet<String> = HashSet::new();
    for arm in arms {
        // `true` and `false` together cover every Bool,
        // so a later arm is unreachable (closure54-a).
        let bool_covered = dup_keys.contains("bool:true") && dup_keys.contains("bool:false");
        let unreachable =
            covered_all || bool_covered || pattern_covered(&arm.pattern, &intervals, &dup_keys);
        if unreachable {
            warnings.push(LintWarning {
                line: arm.span.line,
                col: arm.span.col,
                message: "unreachable match arm".into(),
            });
            continue;
        }
        // A guarded arm may not match, so it covers nothing
        // for the arms after it.
        if arm.guard.is_none() {
            if pattern_is_catch_all(&arm.pattern) {
                covered_all = true;
            }
            record_pattern(&arm.pattern, &mut intervals, &mut dup_keys);
        }
    }
}

/// One complete traversal for the lint name collectors
/// (closure54-a). The two hand-written walks it replaces
/// each skipped statement/expression forms (if-let,
/// while-let, let-pattern, guard-let, local functions,
/// interpolation, coalesce, pipeline, safe navigation,
/// spread, named arguments, `when`), so a use inside one
/// of those was invisible: a variable used only there was
/// reported unused, and a function called only there was
/// reported unused. `visit` receives every name
/// occurrence, plus call-target names (method, qualified
/// and generic-call names) flagged `true`.
fn walk_block(b: &Block, visit: &mut dyn FnMut(&str, bool)) {
    for s in &b.stmts {
        walk_stmt(s, visit);
    }
    if let Some(t) = &b.tail {
        walk_expr(t, visit);
    }
}

fn walk_stmt(s: &Stmt, visit: &mut dyn FnMut(&str, bool)) {
    match s {
        Stmt::Let { value, .. } | Stmt::LetTuple { value, .. } => walk_expr(value, visit),
        Stmt::Assign { place, value, .. } => {
            walk_expr(place, visit);
            walk_expr(value, visit);
        }
        Stmt::Return(Some(e), _) | Stmt::Expr(e) => walk_expr(e, visit),
        Stmt::Return(None, _) | Stmt::Break(..) | Stmt::Continue(..) => {}
        Stmt::If {
            cond, then, els, ..
        } => {
            walk_expr(cond, visit);
            walk_block(then, visit);
            if let Some(el) = els {
                match &**el {
                    StmtOrBlock::Block(b) => walk_block(b, visit),
                    StmtOrBlock::If(inner) => walk_stmt(inner, visit),
                }
            }
        }
        Stmt::While {
            cond,
            body,
            invariants,
            variant,
            ..
        } => {
            walk_expr(cond, visit);
            for e in invariants {
                walk_expr(e, visit);
            }
            if let Some(v) = variant {
                walk_expr(v, visit);
            }
            walk_block(body, visit);
        }
        Stmt::For {
            from,
            to,
            body,
            invariants,
            variant,
            ..
        } => {
            walk_expr(from, visit);
            walk_expr(to, visit);
            for e in invariants {
                walk_expr(e, visit);
            }
            if let Some(v) = variant {
                walk_expr(v, visit);
            }
            walk_block(body, visit);
        }
        Stmt::ForEach {
            iter,
            body,
            invariants,
            variant,
            ..
        } => {
            walk_expr(iter, visit);
            for e in invariants {
                walk_expr(e, visit);
            }
            if let Some(v) = variant {
                walk_expr(v, visit);
            }
            walk_block(body, visit);
        }
        Stmt::IfLet {
            segs, then, els, ..
        } => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, value, _) | LetChainSeg::Cond(value) => {
                        walk_expr(value, visit)
                    }
                }
            }
            walk_block(then, visit);
            if let Some(el) = els {
                match &**el {
                    StmtOrBlock::Block(b) => walk_block(b, visit),
                    StmtOrBlock::If(inner) => walk_stmt(inner, visit),
                }
            }
        }
        Stmt::WhileLet { segs, body, .. } => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, value, _) | LetChainSeg::Cond(value) => {
                        walk_expr(value, visit)
                    }
                }
            }
            walk_block(body, visit);
        }
        Stmt::LetPattern { value, els, .. } => {
            walk_expr(value, visit);
            if let Some(b) = els {
                walk_block(b, visit);
            }
        }
        Stmt::GuardLet { value, els, .. } => {
            walk_expr(value, visit);
            walk_block(els, visit);
        }
        Stmt::LocalFn(decl) => walk_block(&decl.body, visit),
    }
}

fn walk_expr(e: &Expr, visit: &mut dyn FnMut(&str, bool)) {
    match &e.kind {
        ExprKind::Int(_)
        | ExprKind::Float(_)
        | ExprKind::Num(_)
        | ExprKind::Str(_)
        | ExprKind::Bool(_) => {}
        ExprKind::Name(n) => visit(n, false),
        ExprKind::Qualified(parts) => {
            if let Some(n) = parts.last() {
                visit(n, true);
            }
        }
        ExprKind::Call(callee, args) => {
            match &callee.kind {
                ExprKind::Field(_, n) => visit(n, true),
                ExprKind::Qualified(parts) => {
                    if let Some(n) = parts.last() {
                        visit(n, true);
                    }
                }
                _ => {}
            }
            walk_expr(callee, visit);
            for a in args {
                walk_expr(a, visit);
            }
        }
        ExprKind::GenericCall(name, _, args) | ExprKind::MacroCall(name, args) => {
            visit(name, true);
            for a in args {
                walk_expr(a, visit);
            }
        }
        ExprKind::Binary(_, a, b)
        | ExprKind::Index(a, b)
        | ExprKind::Coalesce(a, b)
        | ExprKind::Pipeline(a, b) => {
            walk_expr(a, visit);
            walk_expr(b, visit);
        }
        ExprKind::Unary(_, a)
        | ExprKind::Field(a, _)
        | ExprKind::Try(a)
        | ExprKind::Await(a)
        | ExprKind::Yield(a)
        | ExprKind::YieldFrom(a)
        | ExprKind::Spread(a)
        | ExprKind::NamedArg(_, a)
        | ExprKind::DeferExpr(a) => walk_expr(a, visit),
        ExprKind::ListLit(items) | ExprKind::TupleLit(items) | ExprKind::SpreadList(items) => {
            for i in items {
                walk_expr(i, visit);
            }
        }
        ExprKind::StructLit(_, fields) => {
            for (_, v, _) in fields {
                walk_expr(v, visit);
            }
        }
        ExprKind::Lambda { body, .. } | ExprKind::AsyncLambda { body, .. } => {
            walk_expr(body, visit)
        }
        ExprKind::Defer(b) | ExprKind::Block(b) => walk_block(b, visit),
        ExprKind::Guard { cond, els } => {
            walk_expr(cond, visit);
            walk_block(els, visit);
        }
        ExprKind::Select(arms) => {
            for arm in arms {
                match &arm.kind {
                    SelectArmKind::Recv { channel, .. } => walk_expr(channel, visit),
                    SelectArmKind::Send { channel, value, .. } => {
                        walk_expr(channel, visit);
                        walk_expr(value, visit);
                    }
                    SelectArmKind::Timeout(t) => walk_expr(t, visit),
                    SelectArmKind::Default => {}
                }
                walk_block(&arm.body, visit);
            }
        }
        ExprKind::If(cond, then, els) => {
            walk_expr(cond, visit);
            walk_block(then, visit);
            walk_block(els, visit);
        }
        ExprKind::IfLet(segs, then, els) => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, value, _) | LetChainSeg::Cond(value) => {
                        walk_expr(value, visit)
                    }
                }
            }
            walk_block(then, visit);
            walk_block(els, visit);
        }
        ExprKind::Match(scrut, arms) | ExprKind::When(scrut, arms) => {
            walk_expr(scrut, visit);
            for arm in arms {
                if let Some(g) = &arm.guard {
                    walk_expr(g, visit);
                }
                match &arm.body {
                    ArmBody::Expr(body) => walk_expr(body, visit),
                    ArmBody::Block(b) => walk_block(b, visit),
                }
            }
        }
        ExprKind::Interp(segs) => {
            for seg in segs {
                if let InterpSeg::Expr(inner) = seg {
                    walk_expr(inner, visit);
                }
            }
        }
        ExprKind::SafeNav(base, _, args) => {
            walk_expr(base, visit);
            if let Some(args) = args {
                for a in args {
                    walk_expr(a, visit);
                }
            }
        }
    }
}

fn collect_calls_block(b: &Block, out: &mut HashSet<String>) {
    walk_block(b, &mut |name, _| {
        out.insert(name.to_string());
    });
}

fn collect_calls_expr(e: &Expr, out: &mut HashSet<String>) {
    walk_expr(e, &mut |name, _| {
        out.insert(name.to_string());
    });
}

fn names_in_stmt(s: &Stmt, out: &mut HashSet<String>) {
    walk_stmt(s, &mut |name, call_target| {
        if !call_target {
            out.insert(name.to_string());
        }
    });
}

fn names_in_expr(e: &Expr, out: &mut HashSet<String>) {
    walk_expr(e, &mut |name, call_target| {
        if !call_target {
            out.insert(name.to_string());
        }
    });
}

fn stmt_span(s: &Stmt) -> crate::diag::Span {
    match s {
        Stmt::Let { span, .. }
        | Stmt::Assign { span, .. }
        | Stmt::Return(_, span)
        | Stmt::Break(_, span)
        | Stmt::Continue(_, span)
        | Stmt::If { span, .. }
        | Stmt::While { span, .. }
        | Stmt::For { span, .. }
        | Stmt::ForEach { span, .. }
        | Stmt::LetTuple { span, .. } => *span,
        Stmt::Expr(e) => e.span,
        Stmt::GuardLet { span, .. }
        | Stmt::IfLet { span, .. }
        | Stmt::WhileLet { span, .. }
        | Stmt::LetPattern { span, .. } => *span,
        Stmt::LocalFn(decl) => decl.span,
    }
}

fn lint_block(b: &Block, warnings: &mut Vec<LintWarning>) {
    let mut terminated = false;
    for (i, s) in b.stmts.iter().enumerate() {
        if terminated {
            let span = stmt_span(s);
            warnings.push(LintWarning {
                line: span.line,
                col: span.col,
                message: "unreachable statement".into(),
            });
            break;
        }
        if let Stmt::Let { name, span, .. } = s {
            if !name.starts_with('_') {
                let mut used = HashSet::new();
                for rest in &b.stmts[i + 1..] {
                    names_in_stmt(rest, &mut used);
                }
                if let Some(t) = &b.tail {
                    names_in_expr(t, &mut used);
                }
                if !used.contains(name) {
                    warnings.push(LintWarning {
                        line: span.line,
                        col: span.col,
                        message: format!("unused variable `{name}`"),
                    });
                }
            }
        }
        // Closure54-a: nested blocks were only linted under
        // if/while/for, so an unused variable or dead
        // statement inside a match arm, an if-let body
        // (desugared to a match), a defer block, a lambda
        // body or a class method was never reported.
        lint_nested_stmt(s, warnings);
        if stmt_terminates(s) {
            terminated = true;
        }
    }
    if let Some(t) = &b.tail {
        lint_expr_blocks(t, warnings);
    }
}

/// Lint every block nested inside one statement (its own
/// sub-blocks and blocks inside its expressions).
fn lint_nested_stmt(s: &Stmt, warnings: &mut Vec<LintWarning>) {
    match s {
        Stmt::Let { value, .. } | Stmt::LetTuple { value, .. } => lint_expr_blocks(value, warnings),
        Stmt::Assign { place, value, .. } => {
            lint_expr_blocks(place, warnings);
            lint_expr_blocks(value, warnings);
        }
        Stmt::Return(Some(e), _) | Stmt::Expr(e) => lint_expr_blocks(e, warnings),
        Stmt::Return(None, _) | Stmt::Break(..) | Stmt::Continue(..) => {}
        Stmt::If {
            cond, then, els, ..
        } => {
            lint_expr_blocks(cond, warnings);
            lint_block(then, warnings);
            if let Some(el) = els {
                match &**el {
                    StmtOrBlock::Block(b) => lint_block(b, warnings),
                    StmtOrBlock::If(inner) => lint_nested_stmt(inner, warnings),
                }
            }
        }
        Stmt::While {
            cond,
            body,
            invariants,
            variant,
            ..
        } => {
            lint_expr_blocks(cond, warnings);
            for e in invariants {
                lint_expr_blocks(e, warnings);
            }
            if let Some(v) = variant {
                lint_expr_blocks(v, warnings);
            }
            lint_block(body, warnings);
        }
        Stmt::For {
            from,
            to,
            body,
            invariants,
            variant,
            ..
        } => {
            lint_expr_blocks(from, warnings);
            lint_expr_blocks(to, warnings);
            for e in invariants {
                lint_expr_blocks(e, warnings);
            }
            if let Some(v) = variant {
                lint_expr_blocks(v, warnings);
            }
            lint_block(body, warnings);
        }
        Stmt::ForEach {
            iter,
            body,
            invariants,
            variant,
            ..
        } => {
            lint_expr_blocks(iter, warnings);
            for e in invariants {
                lint_expr_blocks(e, warnings);
            }
            if let Some(v) = variant {
                lint_expr_blocks(v, warnings);
            }
            lint_block(body, warnings);
        }
        Stmt::IfLet {
            segs, then, els, ..
        } => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, value, _) | LetChainSeg::Cond(value) => {
                        lint_expr_blocks(value, warnings)
                    }
                }
            }
            lint_block(then, warnings);
            if let Some(el) = els {
                match &**el {
                    StmtOrBlock::Block(b) => lint_block(b, warnings),
                    StmtOrBlock::If(inner) => lint_nested_stmt(inner, warnings),
                }
            }
        }
        Stmt::WhileLet { segs, body, .. } => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, value, _) | LetChainSeg::Cond(value) => {
                        lint_expr_blocks(value, warnings)
                    }
                }
            }
            lint_block(body, warnings);
        }
        Stmt::LetPattern { value, els, .. } => {
            lint_expr_blocks(value, warnings);
            if let Some(b) = els {
                lint_block(b, warnings);
            }
        }
        Stmt::GuardLet { value, els, .. } => {
            lint_expr_blocks(value, warnings);
            lint_block(els, warnings);
        }
        Stmt::LocalFn(decl) => lint_block(&decl.body, warnings),
    }
}

/// Lint every block nested inside an expression. A block
/// found here is linted as a whole (which recurses into
/// its own nested blocks), never walked twice.
fn lint_expr_blocks(e: &Expr, warnings: &mut Vec<LintWarning>) {
    match &e.kind {
        ExprKind::Block(b) | ExprKind::Defer(b) => lint_block(b, warnings),
        ExprKind::Match(scrut, arms) | ExprKind::When(scrut, arms) => {
            lint_expr_blocks(scrut, warnings);
            for arm in arms {
                if let Some(g) = &arm.guard {
                    lint_expr_blocks(g, warnings);
                }
                match &arm.body {
                    ArmBody::Expr(body) => lint_expr_blocks(body, warnings),
                    ArmBody::Block(b) => lint_block(b, warnings),
                }
            }
        }
        ExprKind::If(cond, then, els) => {
            lint_expr_blocks(cond, warnings);
            lint_block(then, warnings);
            lint_block(els, warnings);
        }
        ExprKind::IfLet(segs, then, els) => {
            for seg in segs {
                match seg {
                    LetChainSeg::Pattern(_, value, _) | LetChainSeg::Cond(value) => {
                        lint_expr_blocks(value, warnings)
                    }
                }
            }
            lint_block(then, warnings);
            lint_block(els, warnings);
        }
        ExprKind::Lambda { body, .. } | ExprKind::AsyncLambda { body, .. } => {
            lint_expr_blocks(body, warnings)
        }
        ExprKind::Guard { cond, els } => {
            lint_expr_blocks(cond, warnings);
            lint_block(els, warnings);
        }
        ExprKind::Select(arms) => {
            for arm in arms {
                match &arm.kind {
                    SelectArmKind::Recv { channel, .. } => lint_expr_blocks(channel, warnings),
                    SelectArmKind::Send { channel, value, .. } => {
                        lint_expr_blocks(channel, warnings);
                        lint_expr_blocks(value, warnings);
                    }
                    SelectArmKind::Timeout(t) => lint_expr_blocks(t, warnings),
                    SelectArmKind::Default => {}
                }
                lint_block(&arm.body, warnings);
            }
        }
        ExprKind::Call(callee, args) => {
            lint_expr_blocks(callee, warnings);
            for a in args {
                lint_expr_blocks(a, warnings);
            }
        }
        ExprKind::GenericCall(_, _, args) | ExprKind::MacroCall(_, args) => {
            for a in args {
                lint_expr_blocks(a, warnings);
            }
        }
        ExprKind::Binary(_, a, b)
        | ExprKind::Index(a, b)
        | ExprKind::Coalesce(a, b)
        | ExprKind::Pipeline(a, b) => {
            lint_expr_blocks(a, warnings);
            lint_expr_blocks(b, warnings);
        }
        ExprKind::Unary(_, a)
        | ExprKind::Field(a, _)
        | ExprKind::Try(a)
        | ExprKind::Await(a)
        | ExprKind::Yield(a)
        | ExprKind::YieldFrom(a)
        | ExprKind::Spread(a)
        | ExprKind::NamedArg(_, a)
        | ExprKind::DeferExpr(a) => lint_expr_blocks(a, warnings),
        ExprKind::ListLit(items) | ExprKind::TupleLit(items) | ExprKind::SpreadList(items) => {
            for i in items {
                lint_expr_blocks(i, warnings);
            }
        }
        ExprKind::StructLit(_, fields) => {
            for (_, v, _) in fields {
                lint_expr_blocks(v, warnings);
            }
        }
        ExprKind::Interp(segs) => {
            for seg in segs {
                if let InterpSeg::Expr(inner) = seg {
                    lint_expr_blocks(inner, warnings);
                }
            }
        }
        ExprKind::SafeNav(base, _, args) => {
            lint_expr_blocks(base, warnings);
            if let Some(args) = args {
                for a in args {
                    lint_expr_blocks(a, warnings);
                }
            }
        }
        ExprKind::Int(_)
        | ExprKind::Float(_)
        | ExprKind::Num(_)
        | ExprKind::Str(_)
        | ExprKind::Bool(_)
        | ExprKind::Name(_)
        | ExprKind::Qualified(_) => {}
    }
}

/// Does control ever fall through past this block?
/// (Closure54-a: only a bare return/break/continue used
/// to count, so a statement after an if/else whose both
/// branches return, or after a match whose every arm
/// returns, was not reported unreachable.)
fn block_terminates(b: &Block) -> bool {
    b.stmts.iter().any(stmt_terminates)
}

fn stmt_terminates(s: &Stmt) -> bool {
    match s {
        Stmt::Return(..) | Stmt::Break(..) | Stmt::Continue(..) => true,
        Stmt::If { then, els, .. } => {
            block_terminates(then)
                && match els {
                    Some(el) => match &**el {
                        StmtOrBlock::Block(b) => block_terminates(b),
                        StmtOrBlock::If(inner) => stmt_terminates(inner),
                    },
                    None => false,
                }
        }
        Stmt::While { cond, body, .. } => {
            matches!(cond.kind, ExprKind::Bool(true)) && !block_has_own_break(body)
        }
        Stmt::Expr(e) => expr_terminates(e),
        _ => false,
    }
}

fn expr_terminates(e: &Expr) -> bool {
    match &e.kind {
        ExprKind::Match(_, arms) | ExprKind::When(_, arms) => {
            !arms.is_empty()
                && arms.iter().all(|arm| match &arm.body {
                    ArmBody::Expr(body) => expr_terminates(body),
                    ArmBody::Block(b) => block_terminates(b),
                })
        }
        ExprKind::If(_, then, els) => block_terminates(then) && block_terminates(els),
        ExprKind::Block(b) => block_terminates(b),
        _ => false,
    }
}

/// A `break` that exits the loop whose body this is: not
/// one inside a nested loop (a labelled break may target
/// this loop, so it counts), and not one inside a lambda
/// or local function (illegal there anyway).
fn block_has_own_break(b: &Block) -> bool {
    b.stmts.iter().any(stmt_has_own_break) || b.tail.as_ref().is_some_and(|t| expr_has_own_break(t))
}

fn stmt_has_own_break(s: &Stmt) -> bool {
    match s {
        Stmt::Break(label, _) => {
            let _ = label;
            true
        }
        Stmt::If { then, els, .. } => {
            block_has_own_break(then)
                || match els {
                    Some(el) => match &**el {
                        StmtOrBlock::Block(b) => block_has_own_break(b),
                        StmtOrBlock::If(inner) => stmt_has_own_break(inner),
                    },
                    None => false,
                }
        }
        Stmt::IfLet { then, els, .. } => {
            block_has_own_break(then)
                || match els {
                    Some(el) => match &**el {
                        StmtOrBlock::Block(b) => block_has_own_break(b),
                        StmtOrBlock::If(inner) => stmt_has_own_break(inner),
                    },
                    None => false,
                }
        }
        Stmt::LetPattern { els, .. } => els.as_ref().is_some_and(block_has_own_break),
        Stmt::GuardLet { els, .. } => block_has_own_break(els),
        Stmt::Let { value, .. } | Stmt::LetTuple { value, .. } => expr_has_own_break(value),
        Stmt::Assign { place, value, .. } => expr_has_own_break(place) || expr_has_own_break(value),
        Stmt::Return(Some(e), _) | Stmt::Expr(e) => expr_has_own_break(e),
        // A nested loop's unlabelled break is its own,
        // but a labelled break inside it may target this
        // loop, so it counts (conservatively).
        Stmt::While { body, .. }
        | Stmt::For { body, .. }
        | Stmt::ForEach { body, .. }
        | Stmt::WhileLet { body, .. } => block_has_labeled_break(body),
        _ => false,
    }
}

fn block_has_labeled_break(b: &Block) -> bool {
    // Reuse the own-break walk, but only a labelled
    // break at any depth counts here: approximate by
    // scanning statements recursively for `break label`.
    fn stmt_scan(s: &Stmt) -> bool {
        match s {
            Stmt::Break(Some(_), _) => true,
            Stmt::If { then, els, .. } | Stmt::IfLet { then, els, .. } => {
                block_scan(then)
                    || match els {
                        Some(el) => match &**el {
                            StmtOrBlock::Block(b) => block_scan(b),
                            StmtOrBlock::If(inner) => stmt_scan(inner),
                        },
                        None => false,
                    }
            }
            Stmt::While { body, .. }
            | Stmt::For { body, .. }
            | Stmt::ForEach { body, .. }
            | Stmt::WhileLet { body, .. } => block_scan(body),
            Stmt::LetPattern { els, .. } => els.as_ref().is_some_and(block_scan),
            Stmt::GuardLet { els, .. } => block_scan(els),
            Stmt::Expr(e) => expr_scan(e),
            _ => false,
        }
    }
    fn block_scan(b: &Block) -> bool {
        b.stmts.iter().any(stmt_scan)
    }
    fn expr_scan(e: &Expr) -> bool {
        match &e.kind {
            ExprKind::Block(b) | ExprKind::Defer(b) => block_scan(b),
            ExprKind::Match(_, arms) | ExprKind::When(_, arms) => {
                arms.iter().any(|arm| match &arm.body {
                    ArmBody::Expr(body) => expr_scan(body),
                    ArmBody::Block(b) => block_scan(b),
                })
            }
            ExprKind::If(_, then, els) | ExprKind::IfLet(_, then, els) => {
                block_scan(then) || block_scan(els)
            }
            _ => false,
        }
    }
    block_scan(b)
}

fn expr_has_own_break(e: &Expr) -> bool {
    match &e.kind {
        ExprKind::Block(b) | ExprKind::Defer(b) => block_has_own_break(b),
        ExprKind::Match(_, arms) | ExprKind::When(_, arms) => {
            arms.iter().any(|arm| match &arm.body {
                ArmBody::Expr(body) => expr_has_own_break(body),
                ArmBody::Block(b) => block_has_own_break(b),
            })
        }
        ExprKind::If(_, then, els) | ExprKind::IfLet(_, then, els) => {
            block_has_own_break(then) || block_has_own_break(els)
        }
        ExprKind::Guard { els, .. } => block_has_own_break(els),
        ExprKind::Select(arms) => arms.iter().any(|arm| block_has_own_break(&arm.body)),
        _ => false,
    }
}

#[derive(Clone)]
pub struct Manifest {
    pub name: String,
    pub version: String,
    pub entry: String,
    pub license: Option<String>,
    pub repository: Option<String>,
    /// (name, version requirement) — a bare `1.2.3` requirement is
    /// exact (historical YEV semantics); see `parse_requirement`.
    pub dependencies: Vec<(String, String)>,
    /// (name, relative path) for `name = { path = "../name" }`
    /// dependencies; the matching `dependencies` entry holds the
    /// version requirement (`*` when only a path was declared).
    pub path_dependencies: Vec<(String, String)>,
    /// `[workspace] members = [...]` relative member directories.
    /// Empty for a plain package.
    pub workspace_members: Vec<String>,
    /// `[workspace.dependencies]` declared at a workspace root;
    /// members inherit with `name = { workspace = true }`.
    pub workspace_dependencies: Vec<(String, String)>,
    pub workspace_path_dependencies: Vec<(String, String)>,
    /// Dependency names declared `{ workspace = true }`, resolved
    /// against the workspace root in `load_workspace`.
    pub inherited_dependencies: Vec<String>,
    /// `[dev-dependencies]`: parsed and validated, excluded from
    /// normal builds; closure18 makes them resolve in
    /// `yevc test` builds (see `dev_path_dependencies`).
    pub dev_dependencies: Vec<(String, String)>,
    /// Closure18: (alias, relative path) for dev-dependencies
    /// declared with `path = "..."` (plain or host-matching
    /// `[target.*.dev-dependencies]`). The path used to be
    /// dropped at parse time, so a test importing
    /// `pkg:<dev-dep>` fell through to the registry.
    pub dev_path_dependencies: Vec<(String, String)>,
    /// Closure19: dev-dependency names declared
    /// `{ workspace = true }` (plain or host-matching
    /// target dev-dependencies), resolved against the
    /// workspace root in `load_workspace` exactly like
    /// `inherited_dependencies` -- the batch-18 named
    /// remainder. Before this the declaration was
    /// recorded with requirement `*` and no path, so a
    /// test importing it fell through to the registry.
    pub inherited_dev_dependencies: Vec<String>,
    /// Closure21 stage 9: dev-dependencies declared
    /// `optional = true` (plain or host-matching target
    /// dev-dependencies). They join the full (lock/test)
    /// graph only when an enabled root feature names
    /// them, like optional normal dependencies.
    pub dev_optional_names: Vec<String>,
    /// Closure22 stage 9: `[build-dependencies]` (plain
    /// plus host-matching `[target.*.build-dependencies]`).
    /// They resolve and pin like dev-dependencies but are
    /// build-only: neither a normal build nor a test build
    /// may import them (yev has no build script for them
    /// to serve yet, so visibility is pin/vendor/SBOM/
    /// audit only, never program code).
    pub build_dependencies: Vec<(String, String)>,
    pub build_path_dependencies: Vec<(String, String)>,
    pub inherited_build_dependencies: Vec<String>,
    pub build_optional_names: Vec<String>,
    /// Closure22: feature/default-features/optional
    /// requests declared on `[workspace.dependencies]`
    /// at a workspace root: (name, features,
    /// default-features allowed, optional). Members
    /// inheriting the dependency union the features and
    /// AND the default-features choice with their own.
    pub workspace_dep_features: Vec<(String, Vec<String>, bool, bool)>,
    /// Optional dependencies (`optional = true`) not enabled by
    /// the default feature set; excluded from resolution.
    pub optional_dependencies: Vec<(String, String)>,
    /// `[features] name = ["dep", ...]`; `default` enables the
    /// optional dependencies it names.
    pub features: Vec<(String, Vec<String>)>,
    /// `[target.<name>.dependencies]` (closure10 stage 9):
    /// (target, name, requirement, optional). A target
    /// dependency joins resolution only when the target
    /// matches the build host (same names as `cfg(...)`:
    /// linux, macos, windows, android, ios, unix, debug,
    /// release), or when the target is a `cfg(...)` expression
    /// (closure12 stage 9: `[target.'cfg(unix)'.dependencies]`,
    /// with `all`/`any`/`not` and `target_os`/`target_family`/
    /// `target_arch`/`target_pointer_width`/`target_endian`
    /// predicates). An `optional = true` target dependency
    /// additionally needs an enabled feature naming it.
    pub target_dependencies: Vec<(String, String, String, bool)>,
    /// Closure23 stage 9: `[target.<name>.dev-dependencies]`
    /// declarations for *every* target, host-matching or
    /// not: (target, alias, requirement, optional). The
    /// host-matching ones also join `dev_dependencies`
    /// (test visibility); the non-host ones pin in the
    /// canonical lock graph for other platforms
    /// (`SCOPE_TARGET_DEV`) and are never importable here.
    pub target_dev_dependencies: Vec<(String, String, String, bool)>,
    /// Closure23: the same for
    /// `[target.<name>.build-dependencies]`
    /// (`SCOPE_TARGET_BUILD` when non-host).
    pub target_build_dependencies: Vec<(String, String, String, bool)>,
    /// Closure23: path sources declared under a target
    /// section, keyed by (target, alias, path) so two
    /// targets naming different trees for one alias do
    /// not collide in the alias-keyed path lists.
    pub target_path_dependencies: Vec<(String, String, String)>,
    pub target_dev_path_dependencies: Vec<(String, String, String)>,
    pub target_build_path_dependencies: Vec<(String, String, String)>,
    /// Closure23: `{ workspace = true }` declarations
    /// under a target section: (target, alias), resolved
    /// against `[workspace.dependencies]` in
    /// `load_workspace` like the plain inherited lists.
    pub inherited_target_dependencies: Vec<(String, String)>,
    pub inherited_target_dev_dependencies: Vec<(String, String)>,
    pub inherited_target_build_dependencies: Vec<(String, String)>,
    /// Closure23 stage 9 (spec §15.2 `scripts/plugins`,
    /// §14.2 build plugin, §15.3 plugin safety): the
    /// build script declared by `[package] build =
    /// "build.yev"`, `[build] script = "..."` or
    /// `[scripts] build = "..."`. It is a YEV program
    /// that may import `[build-dependencies]`; it runs
    /// only with explicit approval
    /// (`--allow-build-scripts` /
    /// `YEV_ALLOW_BUILD_SCRIPTS=1`), with a cleared
    /// environment, in its output directory, under a
    /// timeout, and with the permissions below.
    pub build_script: Option<String>,
    /// Declared build-script permissions beyond the
    /// default `log` + `storage-write` (its output
    /// directory): any of `network`, `storage-read`,
    /// `env`, `clock`. Unknown names are refused at
    /// parse time.
    pub build_permissions: Vec<String>,
    /// Closure23 round 2: generated files the build
    /// script writes into its output directory
    /// (`build/build-out/<name>-<version>/`) that are
    /// wired into the package entry automatically,
    /// declared as `[build] include = ["generated.yev"]`.
    /// The loader appends an `import "generated:<file>";`
    /// to the entry in memory (line numbers of the
    /// entry itself do not move), so the entry uses the
    /// generated declarations without a file-path import
    /// into `build/`. The same `generated:` import form
    /// is available explicitly in any file of the
    /// package. Paths are relative to the output
    /// directory and may not escape it.
    pub build_includes: Vec<String>,
    /// Closure23: optional names this manifest itself
    /// declared `optional = true` (plain or
    /// host-matching target), per section. Parse-time
    /// seeding adds inherited names to the optional
    /// lists so `[features]` may name them;
    /// `load_workspace` uses these to tell a
    /// member-declared optional from a seeded one when
    /// the root did not declare it optional.
    pub declared_optional_names: Vec<String>,
    pub declared_dev_optional_names: Vec<String>,
    pub declared_build_optional_names: Vec<String>,
    /// Per-dependency feature requests from dependency
    /// declarations: (name, requested features,
    /// default-features allowed, target when declared under
    /// `[target.<name>.dependencies]`). Every declaration of a
    /// dependency records one entry, so feature unification
    /// can union them (a plain declaration allows the default
    /// feature; a declaration under a non-matching target does
    /// not participate). Feature unification across
    /// dependents happens in `resolve_graph`.
    pub dep_features: Vec<(String, Vec<String>, bool, Option<String>)>,
    /// Closure21 stage 9: the same per-declaration
    /// feature requests for `[dev-dependencies]` /
    /// `[target.*.dev-dependencies]`, kept apart so a
    /// dev declaration's `default-features` choice
    /// cannot leak into a normal build's unification
    /// for an alias declared both ways. The full
    /// (lock/test) graph unions both lists.
    pub dev_dep_features: Vec<(String, Vec<String>, bool, Option<String>)>,
    /// Closure22: the same for `[build-dependencies]`,
    /// kept apart so a build declaration's features
    /// cannot leak into normal/dev unification
    /// (resolver-v2 style separation).
    pub build_dep_features: Vec<(String, Vec<String>, bool, Option<String>)>,
    /// Every dependency declared `optional = true`, whether or
    /// not the default feature set enabled it.
    pub optional_names: Vec<String>,
    /// Renamed dependencies (closure17 stage 9):
    /// (alias, real package name) for
    /// `alias = { package = "real", version = "..." }`.
    /// The alias is what `[features]`, `dep/feature` and
    /// `import "pkg:alias"` name; resolution, the lockfile
    /// and the registry use the real name, so two aliases
    /// of one package at different requirements resolve
    /// as two versions of the real package.
    pub renamed_dependencies: Vec<(String, String)>,
    /// Optional dependencies the manifest's own `default`
    /// feature enables (computed at parse time).
    pub default_optionals: Vec<String>,
    /// Whether each field was actually declared (vs. defaulted).
    pub has_name: bool,
    pub has_version: bool,
    pub has_entry: bool,
}

impl Manifest {
    pub fn is_workspace(&self) -> bool {
        !self.workspace_members.is_empty()
    }

    /// Feature request declared for dependency `name` on this
    /// host: (requested features, default-features allowed),
    /// unioned over every declaration of the dependency that
    /// participates here (normal plus host-matching target
    /// declarations; closure12 stage 9). The default feature
    /// is allowed when any participating declaration allows it.
    #[cfg(test)]
    pub fn dep_feature_request(&self, name: &str) -> (Vec<String>, bool) {
        self.dep_feature_request_dev(name, false)
    }

    /// As `dep_feature_request`; with `include_dev`
    /// the dev-dependency declarations union in too
    /// (the full lock/test graph, closure21).
    #[cfg(test)]
    pub fn dep_feature_request_dev(&self, name: &str, include_dev: bool) -> (Vec<String>, bool) {
        // Historical union form; the resolver itself
        // uses the per-scope form below so dev/build
        // requests cannot leak into a normal build.
        let (mut features, mut allow_default, declared) =
            self.dep_feature_request_scope_declared(name, SCOPE_NORMAL);
        let mut any_declared = declared;
        if include_dev {
            let (dev_features, dev_default, dev_declared) =
                self.dep_feature_request_scope_declared(name, SCOPE_DEV);
            if dev_declared {
                any_declared = true;
                for feature in dev_features {
                    if !features.contains(&feature) {
                        features.push(feature);
                    }
                }
                allow_default |= dev_default;
            }
        }
        if any_declared {
            (features, allow_default)
        } else {
            (Vec::new(), true)
        }
    }

    /// Closure22 resolver-v2 separation: the feature
    /// request declared for dependency `name` in one
    /// scope only (`SCOPE_NORMAL` reads
    /// `[dependencies]`/target declarations,
    /// `SCOPE_DEV` dev declarations, `SCOPE_BUILD`
    /// build declarations, `SCOPE_OPTIONAL` the normal
    /// declaration that pins an unenabled optional).
    pub fn dep_feature_request_scope(&self, name: &str, scope: u8) -> (Vec<String>, bool) {
        let (features, allow_default, declared) =
            self.dep_feature_request_scope_declared(name, scope);
        if declared {
            (features, allow_default)
        } else {
            (Vec::new(), true)
        }
    }

    /// Closure23: the feature request for one target
    /// declaration: the plain declaration's request
    /// unioned with the named target's (both apply on
    /// that platform), whether or not the target
    /// matches this host.
    pub fn dep_feature_request_target(
        &self,
        name: &str,
        scope: u8,
        target: &str,
    ) -> (Vec<String>, bool) {
        let declarations: &[(String, Vec<String>, bool, Option<String>)] = match scope {
            SCOPE_DEV => &self.dev_dep_features,
            SCOPE_BUILD => &self.build_dep_features,
            _ => &self.dep_features,
        };
        let mut features: Vec<String> = Vec::new();
        let mut allow_default = false;
        let mut declared = false;
        for (n, f, d, decl_target) in declarations {
            if n != name {
                continue;
            }
            if let Some(decl_target) = decl_target {
                if decl_target != target {
                    continue;
                }
            }
            declared = true;
            for feature in f {
                if !features.contains(feature) {
                    features.push(feature.clone());
                }
            }
            allow_default |= *d;
        }
        if declared {
            (features, allow_default)
        } else {
            (Vec::new(), true)
        }
    }

    fn dep_feature_request_scope_declared(
        &self,
        name: &str,
        scope: u8,
    ) -> (Vec<String>, bool, bool) {
        let mut features: Vec<String> = Vec::new();
        let mut allow_default = false;
        let mut declared = false;
        let declarations: &[(String, Vec<String>, bool, Option<String>)] = match scope {
            SCOPE_DEV => &self.dev_dep_features,
            SCOPE_BUILD => &self.build_dep_features,
            _ => &self.dep_features,
        };
        let declarations = declarations.iter();
        for (n, f, d, target) in declarations {
            if n != name {
                continue;
            }
            if let Some(target) = target {
                if !host_target_matches(target) {
                    continue;
                }
            }
            declared = true;
            for feature in f {
                if !features.contains(feature) {
                    features.push(feature.clone());
                }
            }
            allow_default |= *d;
        }
        (features, allow_default, declared)
    }

    /// Real package name behind a dependency alias
    /// (closure17); the alias itself when not renamed.
    pub fn real_dependency_name<'a>(&'a self, alias: &'a str) -> &'a str {
        self.renamed_dependencies
            .iter()
            .find(|(a, _)| a == alias)
            .map(|(_, real)| real.as_str())
            .unwrap_or(alias)
    }

    pub fn path_dependency(&self, name: &str) -> Option<&str> {
        self.path_dependencies
            .iter()
            .find(|(n, _)| n == name)
            .map(|(_, p)| p.as_str())
    }

    /// Closure18: path of a dev-dependency declared with
    /// `path = "..."`, by alias.
    pub fn dev_path_dependency(&self, name: &str) -> Option<&str> {
        self.dev_path_dependencies
            .iter()
            .find(|(n, _)| n == name)
            .map(|(_, p)| p.as_str())
    }

    /// Closure22: path of a build-dependency declared
    /// with `path = "..."`, by alias.
    pub fn build_path_dependency(&self, name: &str) -> Option<&str> {
        self.build_path_dependencies
            .iter()
            .find(|(n, _)| n == name)
            .map(|(_, p)| p.as_str())
    }

    /// Closure23: path source declared for `alias`
    /// under `[target.<target>.*-dependencies]` in the
    /// given declaration scope, when one was declared.
    pub fn target_path_dependency(&self, scope: u8, target: &str, name: &str) -> Option<&str> {
        let list = match scope {
            SCOPE_DEV => &self.target_dev_path_dependencies,
            SCOPE_BUILD => &self.target_build_path_dependencies,
            _ => &self.target_path_dependencies,
        };
        list.iter()
            .find(|(t, n, _)| t == target && n == name)
            .map(|(_, _, p)| p.as_str())
    }
}

/// Closure22 stage 9: dependency-graph scopes. A
/// resolved package carries the set of scopes it is
/// reachable in; feature unification is per scope
/// (resolver-v2 style), so a feature requested only
/// through a dev (or build) edge cannot enable an
/// optional dependency in the normal graph.
pub const SCOPE_NORMAL: u8 = 1;
pub const SCOPE_DEV: u8 = 2;
pub const SCOPE_BUILD: u8 = 4;
/// Pinned in `yev.lock` because it is an optional
/// dependency (or reachable only through one) that no
/// enabled feature turned on: cargo pins all
/// optionals, so a later feature build is still
/// `--locked`-clean. Never importable as-is.
pub const SCOPE_OPTIONAL: u8 = 8;
/// Closure23 stage 9: dependencies declared for a
/// target that does not match this host. Cargo's lock
/// pins every platform's graph; these scopes do the
/// same (normal/dev/build/optional, for other
/// platforms) while staying invisible to every build
/// on this host — no subset mask a build uses
/// (`SCOPE_NORMAL`, `SCOPE_NORMAL | SCOPE_DEV`,
/// `SCOPE_BUILD`) contains them. Their pin kind is
/// the underlying kind, so the lock lines are the
/// ordinary `dependency` / `dev-dependency` /
/// `build-dependency` / `optional-dependency` lines.
pub const SCOPE_TARGET_NORMAL: u8 = 16;
pub const SCOPE_TARGET_DEV: u8 = 32;
pub const SCOPE_TARGET_BUILD: u8 = 64;
pub const SCOPE_TARGET_OPTIONAL: u8 = 128;
/// Every non-host target scope bit.
pub const SCOPE_TARGET_ANY: u8 =
    SCOPE_TARGET_NORMAL | SCOPE_TARGET_DEV | SCOPE_TARGET_BUILD | SCOPE_TARGET_OPTIONAL;

/// Does a `[target.<name>.dependencies]` target match this
/// build host? Same names as `cfg(...)` in source, or a
/// `cfg(...)` expression (closure12 stage 9).
pub fn host_target_matches(target: &str) -> bool {
    if let Some(expr) = cfg_expression(target) {
        return eval_cfg(expr).unwrap_or(false);
    }
    match target {
        "linux" => cfg!(target_os = "linux"),
        "macos" => cfg!(target_os = "macos"),
        "windows" => cfg!(target_os = "windows"),
        "android" => cfg!(target_os = "android"),
        "ios" => cfg!(target_os = "ios"),
        "unix" => cfg!(unix),
        "debug" => cfg!(debug_assertions),
        "release" => !cfg!(debug_assertions),
        _ => false,
    }
}

pub const KNOWN_TARGETS: [&str; 8] = [
    "linux", "macos", "windows", "android", "ios", "unix", "debug", "release",
];

/// The inside of a `cfg(...)` target, with any surrounding
/// TOML quotes stripped: `'cfg(unix)'` and `cfg(unix)` both
/// give `unix`. `None` for a plain target name.
fn cfg_expression(target: &str) -> Option<&str> {
    let target = target.trim();
    let target = target
        .strip_prefix('\'')
        .and_then(|t| t.strip_suffix('\''))
        .or_else(|| target.strip_prefix('"').and_then(|t| t.strip_suffix('"')))
        .unwrap_or(target);
    target
        .strip_prefix("cfg(")
        .and_then(|t| t.strip_suffix(')'))
}

/// Validate a `[target.<name>.dependencies]` target: a known
/// plain name or a well-formed `cfg(...)` expression whose
/// predicates are all known. Returns the normalized target
/// to store (quotes stripped from a `cfg(...)`).
pub fn validate_target(target: &str) -> Result<String, String> {
    if let Some(expr) = cfg_expression(target) {
        eval_cfg(expr).map_err(|e| format!("invalid target `cfg({expr})`: {e}"))?;
        return Ok(format!("cfg({expr})"));
    }
    if KNOWN_TARGETS.contains(&target) {
        return Ok(target.to_string());
    }
    Err(format!(
        "unknown target `{target}` in [target.{target}.dependencies] (known: {}, or a cfg(...) expression)",
        KNOWN_TARGETS.join(", ")
    ))
}

/// Evaluate a `cfg(...)` predicate against this build host,
/// validating every predicate name/key/value so a typo is an
/// error instead of a silently non-matching target.
/// Grammar: `all(p, ...)`, `any(p, ...)`, `not(p)`, a bare
/// name (`unix`, `windows`, `debug_assertions`, or a known
/// plain target name), or `key = "value"` with key one of
/// `target_os`, `target_family`, `target_arch`,
/// `target_pointer_width`, `target_endian`.
fn eval_cfg(expr: &str) -> Result<bool, String> {
    struct CfgParser<'a> {
        chars: Vec<char>,
        pos: usize,
        expr: &'a str,
    }
    impl CfgParser<'_> {
        fn skip_ws(&mut self) {
            while self.pos < self.chars.len() && self.chars[self.pos].is_whitespace() {
                self.pos += 1;
            }
        }
        fn peek(&mut self) -> Option<char> {
            self.skip_ws();
            self.chars.get(self.pos).copied()
        }
        fn ident(&mut self) -> Result<String, String> {
            self.skip_ws();
            let start = self.pos;
            while self.pos < self.chars.len()
                && (self.chars[self.pos].is_ascii_alphanumeric()
                    || self.chars[self.pos] == '_'
                    || self.chars[self.pos] == '-')
            {
                self.pos += 1;
            }
            if self.pos == start {
                return Err(format!("expected a predicate in `cfg({})`", self.expr));
            }
            Ok(self.chars[start..self.pos].iter().collect())
        }
        fn expect(&mut self, c: char) -> Result<(), String> {
            if self.peek() == Some(c) {
                self.pos += 1;
                Ok(())
            } else {
                Err(format!("expected `{c}` in `cfg({})`", self.expr))
            }
        }
        fn predicate(&mut self) -> Result<bool, String> {
            let name = self.ident()?;
            match name.as_str() {
                "all" | "any" => {
                    self.expect('(')?;
                    let mut values = Vec::new();
                    loop {
                        if self.peek() == Some(')') {
                            self.pos += 1;
                            break;
                        }
                        values.push(self.predicate()?);
                        if self.peek() == Some(',') {
                            self.pos += 1;
                        } else {
                            self.expect(')')?;
                            break;
                        }
                    }
                    if values.is_empty() {
                        return Err(format!(
                            "`{name}()` in `cfg({})` needs at least one predicate",
                            self.expr
                        ));
                    }
                    Ok(if name == "all" {
                        values.iter().all(|v| *v)
                    } else {
                        values.iter().any(|v| *v)
                    })
                }
                "not" => {
                    self.expect('(')?;
                    let value = self.predicate()?;
                    self.expect(')')?;
                    Ok(!value)
                }
                _ => {
                    if self.peek() == Some('=') {
                        self.pos += 1;
                        self.skip_ws();
                        let quote = self.peek().filter(|c| *c == '"' || *c == '\'');
                        let Some(quote) = quote else {
                            return Err(format!(
                                "expected a quoted value for `{name}` in `cfg({})`",
                                self.expr
                            ));
                        };
                        self.pos += 1;
                        let start = self.pos;
                        while self.pos < self.chars.len() && self.chars[self.pos] != quote {
                            self.pos += 1;
                        }
                        let value: String = self.chars[start..self.pos].iter().collect();
                        self.expect(quote)?;
                        cfg_key_matches(&name, &value)
                    } else {
                        cfg_name_matches(&name)
                    }
                }
            }
        }
    }
    let mut parser = CfgParser {
        chars: expr.chars().collect(),
        pos: 0,
        expr,
    };
    let value = parser.predicate()?;
    if parser.peek().is_some() {
        return Err(format!("trailing characters in `cfg({expr})`"));
    }
    Ok(value)
}

fn cfg_name_matches(name: &str) -> Result<bool, String> {
    match name {
        "unix" => Ok(cfg!(unix)),
        "windows" => Ok(cfg!(windows)),
        "debug_assertions" | "debug" => Ok(cfg!(debug_assertions)),
        "release" => Ok(!cfg!(debug_assertions)),
        "linux" | "macos" | "android" | "ios" => Ok(host_target_matches(name)),
        _ => Err(format!(
            "unknown cfg predicate `{name}` (known: unix, windows, debug_assertions, {})",
            KNOWN_TARGETS.join(", ")
        )),
    }
}

fn cfg_key_matches(key: &str, value: &str) -> Result<bool, String> {
    match key {
        "target_os" => {
            if !["linux", "macos", "windows", "android", "ios"].contains(&value) {
                return Err(format!(
                    "unknown target_os value `{value}` (known: linux, macos, windows, android, ios)"
                ));
            }
            Ok(host_target_matches(value))
        }
        "target_family" => match value {
            "unix" => Ok(cfg!(unix)),
            "windows" => Ok(cfg!(windows)),
            _ => Err(format!(
                "unknown target_family value `{value}` (known: unix, windows)"
            )),
        },
        "target_arch" => {
            const ARCHES: [&str; 10] = [
                "x86_64", "x86", "aarch64", "arm", "wasm32", "wasm64", "riscv32",
                "riscv64", "powerpc64", "s390x",
            ];
            if !ARCHES.contains(&value) {
                return Err(format!(
                    "unknown target_arch value `{value}` (known: {})",
                    ARCHES.join(", ")
                ));
            }
            Ok(std::env::consts::ARCH == value)
        }
        "target_pointer_width" => match value {
            "32" => Ok(cfg!(target_pointer_width = "32")),
            "64" => Ok(cfg!(target_pointer_width = "64")),
            _ => Err(format!(
                "unknown target_pointer_width value `{value}` (known: 32, 64)"
            )),
        },
        "target_endian" => match value {
            "little" => Ok(cfg!(target_endian = "little")),
            "big" => Ok(cfg!(target_endian = "big")),
            _ => Err(format!(
                "unknown target_endian value `{value}` (known: little, big)"
            )),
        },
        _ => Err(format!(
            "unknown cfg key `{key}` (known: target_os, target_family, target_arch, target_pointer_width, target_endian)"
        )),
    }
}

/// What an enabled feature set turns on: optional
/// dependencies of the package itself, plus features to
/// request on its dependencies (`dep/feature` and weak
/// `dep?/feature` members; closure12 stage 9). A weak
/// request is recorded like a strong one: the resolver only
/// applies it when that dependency actually participates in
/// resolution (enabled by something else), which is exactly
/// the weak semantics.
#[derive(Clone, Default, PartialEq)]
pub struct FeatureExpansion {
    pub optionals: std::collections::HashSet<String>,
    /// (dependency name, feature) requests, sorted, unique.
    pub dep_features: Vec<(String, String)>,
}

/// Expand a feature request against a manifest. `requested`
/// features plus `default` (when allowed) expand recursively;
/// a member is `dep:<name>`, an optional dependency name,
/// another feature name, `dep/feature` (enables the optional
/// dependency `dep` and requests `feature` on it), or weak
/// `dep?/feature` (requests `feature` only if `dep` is
/// enabled by something else). An optional dependency also
/// answers to an implicit feature of its own name, unless a
/// feature uses `dep:<name>` for it (cargo's rule). An
/// unknown requested feature or member is an error (a typo
/// must not silently drop a dependency).
pub fn expand_features(
    manifest: &Manifest,
    requested: &[String],
    allow_default: bool,
) -> Result<FeatureExpansion, String> {
    let optional: std::collections::HashSet<&str> = manifest
        .optional_names
        .iter()
        .map(|n| n.as_str())
        .chain(
            manifest
                .optional_dependencies
                .iter()
                .map(|(n, _)| n.as_str()),
        )
        // Closure21: an optional dev-dependency answers
        // to features / `dep/feature` the same way; it
        // only ever participates in the full graph.
        .chain(manifest.dev_optional_names.iter().map(|n| n.as_str()))
        // Closure22: optional build-dependencies answer
        // to features the same way; they only ever
        // participate in the build/pinned graph.
        .chain(manifest.build_optional_names.iter().map(|n| n.as_str()))
        // Closure23: optional target dev/build
        // dependencies declared only for another
        // platform answer to features too (their tuple
        // carries the flag; the host optional-name
        // lists stay host-only so a plain declaration
        // of the same alias is not made optional).
        .chain(
            manifest
                .target_dev_dependencies
                .iter()
                .filter(|(_, _, _, optional)| *optional)
                .map(|(_, n, _, _)| n.as_str()),
        )
        .chain(
            manifest
                .target_build_dependencies
                .iter()
                .filter(|(_, _, _, optional)| *optional)
                .map(|(_, n, _, _)| n.as_str()),
        )
        .collect();
    // Every dependency name a `dep/feature` member may name:
    // normal, optional and target declarations.
    let declared: std::collections::HashSet<&str> = manifest
        .dependencies
        .iter()
        .map(|(n, _)| n.as_str())
        .chain(optional.iter().copied())
        .chain(
            manifest
                .target_dependencies
                .iter()
                .map(|(_, n, _, _)| n.as_str()),
        )
        // Closure21: a `dep/feature` request may name a
        // dev-dependency (CLI `--features devdep/feat`
        // in a test build, or a feature member); the
        // request is recorded and only applied when
        // that dependency participates (full graph).
        .chain(manifest.dev_dependencies.iter().map(|(n, _)| n.as_str()))
        // Closure22: `dep/feature` may also name a
        // build-dependency.
        .chain(manifest.build_dependencies.iter().map(|(n, _)| n.as_str()))
        // Closure23: a `dep/feature` member may name a
        // target dev/build dependency declared only
        // for another platform; the request is
        // recorded and applies in that target scope.
        .chain(
            manifest
                .target_dev_dependencies
                .iter()
                .map(|(_, n, _, _)| n.as_str()),
        )
        .chain(
            manifest
                .target_build_dependencies
                .iter()
                .map(|(_, n, _, _)| n.as_str()),
        )
        .collect();
    // Implicit features: an optional dependency's own name,
    // unless some feature enables it with `dep:<name>`.
    let dep_syntax: std::collections::HashSet<&str> = manifest
        .features
        .iter()
        .flat_map(|(_, members)| members.iter())
        .filter_map(|member| member.strip_prefix("dep:"))
        .collect();
    let implicit = |name: &str| {
        optional.contains(name)
            && !dep_syntax.contains(name)
            && !manifest.features.iter().any(|(n, _)| n == name)
    };
    let mut expansion = FeatureExpansion::default();
    // One `dep/feature` / weak `dep?/feature` request,
    // whether it came from a feature member (closure12)
    // or directly from the command line
    // (`--features dep/feature`, closure16): a strong
    // request enables an optional dependency, a weak one
    // only records the feature for when something else
    // enables it. Unknown dependencies are refused by
    // name either way.
    let apply_dep_feature =
        |context: &str, member: &str, expansion: &mut FeatureExpansion| -> Result<(), String> {
            let Some((dep_part, dep_feature)) = member.split_once('/') else {
                return Err(format!(
                    "{context} names `{member}`, which is not a valid `dep/feature` member"
                ));
            };
            let (dep, weak) = match dep_part.strip_suffix('?') {
                Some(dep) => (dep, true),
                None => (dep_part, false),
            };
            if dep.is_empty() || dep_feature.is_empty() || dep_feature.contains('/') {
                return Err(format!(
                    "{context} names `{member}`, which is not a valid `dep/feature` member"
                ));
            }
            if !declared.contains(dep) {
                return Err(format!(
                    "{context} names `{member}`, but `{dep}` is not a dependency of `{}`",
                    manifest.name
                ));
            }
            if weak && !optional.contains(dep) {
                return Err(format!(
                    "{context} names weak `{member}`, but `{dep}` is not an optional dependency"
                ));
            }
            if !weak && optional.contains(dep) {
                expansion.optionals.insert(dep.to_string());
            }
            let request = (dep.to_string(), dep_feature.to_string());
            if !expansion.dep_features.contains(&request) {
                expansion.dep_features.push(request);
            }
            Ok(())
        };
    let mut queue: Vec<String> = requested.to_vec();
    if allow_default
        && manifest.features.iter().any(|(n, _)| n == "default")
        && !queue.iter().any(|f| f == "default")
    {
        queue.push("default".to_string());
    }
    let mut seen: std::collections::HashSet<String> = std::collections::HashSet::new();
    while let Some(feature) = queue.pop() {
        if !seen.insert(feature.clone()) {
            continue;
        }
        let Some((_, members)) = manifest.features.iter().find(|(n, _)| n == &feature) else {
            if feature.contains('/') {
                apply_dep_feature(
                    &format!("requested feature of package `{}`", manifest.name),
                    &feature,
                    &mut expansion,
                )?;
                continue;
            }
            if implicit(&feature) {
                expansion.optionals.insert(feature);
                continue;
            }
            return Err(format!(
                "package `{}` has no feature `{feature}`",
                manifest.name
            ));
        };
        for member in members {
            if let Some(dep) = member.strip_prefix("dep:") {
                if optional.contains(dep) {
                    expansion.optionals.insert(dep.to_string());
                } else {
                    return Err(format!(
                        "feature `{feature}` of package `{}` enables `dep:{dep}`, which is not an optional dependency",
                        manifest.name
                    ));
                }
            } else if member.contains('/') {
                apply_dep_feature(
                    &format!("feature `{feature}` of package `{}`", manifest.name),
                    member,
                    &mut expansion,
                )?;
            } else if optional.contains(member.as_str()) {
                expansion.optionals.insert(member.clone());
            } else if manifest.features.iter().any(|(n, _)| n == member) {
                queue.push(member.clone());
            } else {
                return Err(format!(
                    "feature `{feature}` of package `{}` names `{member}`, which is neither an optional dependency nor a feature",
                    manifest.name
                ));
            }
        }
    }
    expansion.dep_features.sort();
    Ok(expansion)
}

/// The dependencies of `manifest` that participate in
/// resolution on this host: declared dependencies, optional
/// dependencies enabled by `enabled_optionals` (feature
/// unification; `None` = only the manifest's own default set,
/// already folded into `dependencies` at parse time), and
/// host-matching `[target.*.dependencies]`.
pub fn effective_dependencies(
    manifest: &Manifest,
    enabled_optionals: Option<&std::collections::HashSet<String>>,
) -> Vec<(String, String)> {
    let mut deps = manifest.dependencies.clone();
    if let Some(enabled) = enabled_optionals {
        // Optional dependencies the enabled set does not
        // name do not participate -- including ones the
        // manifest's own `default` feature enabled at parse
        // time when the dependent asked for
        // default-features = false (closure11).
        deps.retain(|(name, _)| !manifest.optional_names.contains(name) || enabled.contains(name));
        for dep in &manifest.optional_dependencies {
            if enabled.contains(&dep.0) && !deps.iter().any(|(n, _)| n == &dep.0) {
                deps.push(dep.clone());
            }
        }
    }
    for (target, name, req, optional) in &manifest.target_dependencies {
        if !host_target_matches(target) {
            continue;
        }
        // An optional target dependency participates only
        // when an enabled feature names it (closure12
        // stage 9): with a unified enabled set that set
        // decides; without one (the manifest's own default
        // set) the parse-time default expansion decides.
        let participates = match enabled_optionals {
            Some(enabled) => !manifest.optional_names.contains(name) || enabled.contains(name),
            None => !optional || manifest.default_optionals.contains(name),
        };
        if participates {
            deps.push((name.clone(), req.clone()));
        }
    }
    deps
}

/// Strip a `#` comment that is outside any quoted string.
fn strip_comment(line: &str) -> &str {
    let mut in_single = false;
    let mut in_double = false;
    let mut escaped = false;
    for (i, c) in line.char_indices() {
        if escaped {
            escaped = false;
            continue;
        }
        match c {
            '\\' if in_double => escaped = true,
            '\'' if !in_double => in_single = !in_single,
            '"' if !in_single => in_double = !in_double,
            '#' if !in_single && !in_double => return &line[..i],
            _ => {}
        }
    }
    line
}

/// Parse a TOML string value: "double" (with escapes), 'single'
/// (literal), or a bare value kept as-is.
fn toml_string(v: &str) -> String {
    let v = v.trim();
    if v.len() >= 2 && v.starts_with('\'') && v.ends_with('\'') {
        return v[1..v.len() - 1].to_string();
    }
    if v.len() >= 2 && v.starts_with('"') && v.ends_with('"') {
        let inner = &v[1..v.len() - 1];
        let mut out = String::new();
        let mut chars = inner.chars();
        while let Some(c) = chars.next() {
            if c == '\\' {
                match chars.next() {
                    Some('n') => out.push('\n'),
                    Some('t') => out.push('\t'),
                    Some('r') => out.push('\r'),
                    Some(other) => out.push(other),
                    None => out.push('\\'),
                }
            } else {
                out.push(c);
            }
        }
        return out;
    }
    v.to_string()
}

fn toml_key(k: &str) -> String {
    toml_string(k.trim())
}

pub fn read_manifest(dir: &std::path::Path) -> Result<Manifest, String> {
    let text = std::fs::read_to_string(dir.join("yev.toml"))
        .map_err(|e| format!("cannot read {}: {e}", dir.join("yev.toml").display()))?;
    parse_manifest(&text)
}

/// Split a TOML inline value list on top-level commas (quotes and
/// nested brackets/braces respected).
fn split_top_level(v: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut cur = String::new();
    let mut depth = 0i32;
    let mut in_single = false;
    let mut in_double = false;
    let mut escaped = false;
    for c in v.chars() {
        if escaped {
            escaped = false;
            cur.push(c);
            continue;
        }
        match c {
            '\\' if in_double => {
                escaped = true;
                cur.push(c);
            }
            '\'' if !in_double => {
                in_single = !in_single;
                cur.push(c);
            }
            '"' if !in_single => {
                in_double = !in_double;
                cur.push(c);
            }
            '[' | '{' if !in_single && !in_double => {
                depth += 1;
                cur.push(c);
            }
            ']' | '}' if !in_single && !in_double => {
                depth -= 1;
                cur.push(c);
            }
            ',' if depth == 0 && !in_single && !in_double => {
                out.push(cur.trim().to_string());
                cur = String::new();
            }
            _ => cur.push(c),
        }
    }
    if !cur.trim().is_empty() {
        out.push(cur.trim().to_string());
    }
    out
}

/// Parse `["a", "b"]` (a TOML string array) into its strings.
fn toml_string_array(v: &str) -> Option<Vec<String>> {
    let inner = v.trim().strip_prefix('[')?.strip_suffix(']')?;
    let mut out = Vec::new();
    for item in split_top_level(inner) {
        if item.is_empty() {
            continue;
        }
        out.push(toml_string(&item));
    }
    Some(out)
}

/// Closure23: (re)validate `[features]` against the
/// manifest's current optional sets and (re)place
/// normal dependencies between `dependencies`
/// (enabled by the default feature, or not optional)
/// and `optional_dependencies` (optional, not
/// default-enabled). Run at parse time and again in
/// `load_workspace` after inheritance resolves which
/// inherited dependencies the root actually declared
/// optional.
pub fn finalize_manifest_optionals(m: &mut Manifest) -> Result<(), String> {
    // Closure23: `optional_names` is authoritative.
    // A seeded inherited dependency the root did not
    // declare optional may still sit in
    // `optional_dependencies` from parse time; move it
    // back to the always-on set before validation, or
    // `expand_features` (which unions both lists)
    // would still treat it as optional.
    let mut i = 0;
    while i < m.optional_dependencies.len() {
        if m.optional_names.contains(&m.optional_dependencies[i].0) {
            i += 1;
        } else {
            let dep = m.optional_dependencies.remove(i);
            if !m.dependencies.iter().any(|(n, _)| n == &dep.0) {
                m.dependencies.push(dep);
            }
        }
    }
    // Closure23: validate every feature, not only the
    // default set — a member feature naming a
    // workspace-inherited dependency is seeded optional
    // at parse time and re-validated here after
    // inheritance, so naming a root-non-optional
    // inherited dependency refuses even when the
    // feature is not in `default` (cargo validates the
    // whole [features] table at load).
    for (feature, _) in m.features.clone() {
        expand_features(m, &[feature], false)?;
    }
    let expansion = expand_features(m, &[], true)?;
    m.default_optionals = expansion.optionals.iter().cloned().collect();
    m.default_optionals.sort();
    let mut all: Vec<(String, String)> = Vec::new();
    for dep in m
        .dependencies
        .drain(..)
        .chain(m.optional_dependencies.drain(..))
    {
        if !all.iter().any(|(n, _)| n == &dep.0) {
            all.push(dep);
        }
    }
    for dep in all {
        if m.optional_names.contains(&dep.0) && !expansion.optionals.contains(&dep.0) {
            m.optional_dependencies.push(dep);
        } else {
            m.dependencies.push(dep);
        }
    }
    Ok(())
}

pub fn parse_manifest(text: &str) -> Result<Manifest, String> {
    let mut m = Manifest {
        name: "app".into(),
        version: "0.1.0".into(),
        entry: "src/main.yev".into(),
        license: None,
        repository: None,
        dependencies: Vec::new(),
        path_dependencies: Vec::new(),
        workspace_members: Vec::new(),
        workspace_dependencies: Vec::new(),
        workspace_path_dependencies: Vec::new(),
        inherited_dependencies: Vec::new(),
        dev_dependencies: Vec::new(),
        dev_path_dependencies: Vec::new(),
        inherited_dev_dependencies: Vec::new(),
        dev_optional_names: Vec::new(),
        build_dependencies: Vec::new(),
        build_path_dependencies: Vec::new(),
        inherited_build_dependencies: Vec::new(),
        build_optional_names: Vec::new(),
        workspace_dep_features: Vec::new(),
        optional_dependencies: Vec::new(),
        features: Vec::new(),
        target_dependencies: Vec::new(),
        target_dev_dependencies: Vec::new(),
        target_build_dependencies: Vec::new(),
        target_path_dependencies: Vec::new(),
        target_dev_path_dependencies: Vec::new(),
        target_build_path_dependencies: Vec::new(),
        inherited_target_dependencies: Vec::new(),
        inherited_target_dev_dependencies: Vec::new(),
        inherited_target_build_dependencies: Vec::new(),
        build_script: None,
        build_permissions: Vec::new(),
        build_includes: Vec::new(),
        declared_optional_names: Vec::new(),
        declared_dev_optional_names: Vec::new(),
        declared_build_optional_names: Vec::new(),
        dep_features: Vec::new(),
        dev_dep_features: Vec::new(),
        build_dep_features: Vec::new(),
        optional_names: Vec::new(),
        renamed_dependencies: Vec::new(),
        default_optionals: Vec::new(),
        has_name: false,
        has_version: false,
        has_entry: false,
    };
    let mut section = String::new();
    // A value whose brackets are still open (multi-line array).
    let mut pending: Option<(usize, String, String)> = None; // (lineno, key, value-so-far)
    let raw_lines: Vec<&str> = text.lines().collect();
    let mut lineno = 0usize;
    while lineno < raw_lines.len() {
        let raw = raw_lines[lineno];
        lineno += 1;
        let line = strip_comment(raw).trim().to_string();
        if let Some((start_line, key, mut value)) = pending.take() {
            value.push(' ');
            value.push_str(&line);
            let depth: i32 = value
                .chars()
                .map(|c| match c {
                    '[' | '{' => 1,
                    ']' | '}' => -1,
                    _ => 0,
                })
                .sum();
            if depth > 0 {
                pending = Some((start_line, key, value));
                continue;
            }
            apply_manifest_value(&mut m, &section, &key, &value, start_line)?;
            continue;
        }
        if line.is_empty() {
            continue;
        }
        // A section header; it may contain `=` inside a
        // quoted cfg(...) target (closure12 stage 9), so the
        // brackets alone decide. A `key = [...]` assignment
        // never starts with `[`.
        if line.starts_with('[') && line.ends_with(']') {
            section = line[1..line.len() - 1].trim().to_string();
            continue;
        }
        if line.starts_with('[') && !line.contains('=') {
            return Err(format!("yev.toml:{lineno}: malformed section header"));
        }
        let Some((k, v)) = line.split_once('=') else {
            return Err(format!("yev.toml:{lineno}: expected `key = value`"));
        };
        let key = toml_key(k);
        let value = v.trim().to_string();
        let depth: i32 = value
            .chars()
            .map(|c| match c {
                '[' | '{' => 1,
                ']' | '}' => -1,
                _ => 0,
            })
            .sum();
        if depth > 0 && (value.starts_with('[') || value.starts_with('{')) {
            pending = Some((lineno, key, value));
            continue;
        }
        apply_manifest_value(&mut m, &section, &key, &value, lineno)?;
    }
    if let Some((start_line, key, _)) = pending {
        return Err(format!(
            "yev.toml:{start_line}: unterminated array/table value for `{key}`"
        ));
    }
    // Optional dependencies resolve only when an enabled
    // feature names them. At parse time only this manifest's
    // own `default` feature is known; dependents can enable
    // more during graph resolution (feature unification),
    // which reads `optional_dependencies` + `optional_names`.
    // Optional target dependencies count too (closure12
    // stage 9).
    let mut optional_names: Vec<String> = m
        .optional_dependencies
        .iter()
        .map(|(n, _)| n.clone())
        .collect();
    for (_, name, _, optional) in &m.target_dependencies {
        if *optional && !optional_names.contains(name) {
            optional_names.push(name.clone());
        }
    }
    // Closure23: a workspace-inherited dependency may
    // be optional at the root (`[workspace.dependencies]
    // x = { ..., optional = true }`), but that is only
    // known after inheritance in `load_workspace`.
    // Seed inherited names as optional here so a member
    // `[features]` entry may name one (`feat = ["x"]`,
    // `dep:x`, `x/feat`) without also declaring it
    // optional itself; `load_workspace` re-validates
    // and re-places every inherited dependency once
    // the root's real `optional` choice is known (a
    // feature naming a root-non-optional inherited
    // dependency is then refused, as cargo refuses it).
    for name in m
        .inherited_dependencies
        .iter()
        .chain(m.inherited_target_dependencies.iter().map(|(_, n)| n))
    {
        if !optional_names.contains(name) {
            optional_names.push(name.clone());
        }
    }
    for name in m
        .inherited_dev_dependencies
        .iter()
        .chain(m.inherited_target_dev_dependencies.iter().map(|(_, n)| n))
    {
        if !m.dev_optional_names.contains(name) {
            m.dev_optional_names.push(name.clone());
        }
    }
    for name in m
        .inherited_build_dependencies
        .iter()
        .chain(m.inherited_target_build_dependencies.iter().map(|(_, n)| n))
    {
        if !m.build_optional_names.contains(name) {
            m.build_optional_names.push(name.clone());
        }
    }
    if !optional_names.is_empty() || !m.features.is_empty() {
        m.optional_names = optional_names;
        finalize_manifest_optionals(&mut m).map_err(|e| format!("yev.toml: {e}"))?;
    }
    // Closure23 round 2 (audit P5): incompatible
    // requirements declared for two host-matching
    // targets refuse here, as a manifest error naming
    // the alias and both sections, instead of
    // resolving as two versions and failing later as
    // an ambiguous import. A `{ workspace = true }`
    // declaration still carries `*` at parse time;
    // `load_workspace` re-checks after inheritance.
    check_host_target_conflicts(&m).map_err(|e| format!("yev.toml: {e}"))?;
    // Closure23 round 2: `[build] include` names
    // generated files inside the build script's
    // output directory and needs a script to
    // generate them; refused at parse time so every
    // command (lock included) sees the same error.
    for include in &m.build_includes {
        let path = std::path::Path::new(include);
        if include.is_empty()
            || path.is_absolute()
            || path
                .components()
                .any(|c| matches!(c, std::path::Component::ParentDir))
        {
            return Err(format!(
                "yev.toml: [build] include `{include}` must be a relative path inside \
                 the build script output directory (build/build-out/{}-{})",
                m.name, m.version
            ));
        }
    }
    if !m.build_includes.is_empty() && m.build_script.is_none() {
        return Err(
            "yev.toml: [build] include declares generated files but no build script \
             ([package] build / [build] script / [scripts] build) generates them"
                .to_string(),
        );
    }
    Ok(m)
}

fn apply_manifest_value(
    m: &mut Manifest,
    section: &str,
    key: &str,
    raw_value: &str,
    lineno: usize,
) -> Result<(), String> {
    // Closure23 stage 9: build script declaration
    // (spec §15.2 `scripts/plugins`). `[build] script`
    // / `[build] permissions`, `[scripts] build`, and
    // `[package] build` (below) all name the same
    // script; two different declarations refuse.
    if section == "build" || section == "scripts" {
        match (section, key) {
            ("build", "script") | ("scripts", "build") => {
                let script = toml_string(raw_value);
                match &m.build_script {
                    Some(existing) if *existing != script => {
                        return Err(format!(
                            "yev.toml:{lineno}: build script declared as both `{existing}` and `{script}`"
                        ));
                    }
                    _ => m.build_script = Some(script),
                }
            }
            ("build", "permissions") => {
                let permissions = toml_string_array(raw_value).ok_or_else(|| {
                    format!("yev.toml:{lineno}: [build] permissions must be an array of names")
                })?;
                for permission in permissions {
                    if !matches!(
                        permission.as_str(),
                        "network" | "storage-read" | "storage-write" | "env" | "clock" | "log"
                    ) {
                        return Err(format!(
                            "yev.toml:{lineno}: unknown build-script permission `{permission}` \
                             (known: network, storage-read, storage-write, env, clock, log)"
                        ));
                    }
                    if !m.build_permissions.contains(&permission) {
                        m.build_permissions.push(permission);
                    }
                }
            }
            // Closure23 round 2: `[build] include =
            // ["generated.yev"]` wires generated output
            // into the entry automatically (see
            // `Manifest::build_includes`).
            ("build", "include") => {
                let includes = toml_string_array(raw_value).ok_or_else(|| {
                    format!("yev.toml:{lineno}: [build] include must be an array of file names")
                })?;
                for include in includes {
                    if m.build_includes.contains(&include) {
                        return Err(format!(
                            "yev.toml:{lineno}: [build] include lists `{include}` twice"
                        ));
                    }
                    m.build_includes.push(include);
                }
            }
            _ => {
                return Err(format!(
                    "yev.toml:{lineno}: unknown key `{key}` in [{section}] \
                     (supported: {})",
                    if section == "build" {
                        "script, permissions, include"
                    } else {
                        "build"
                    }
                ));
            }
        }
        return Ok(());
    }
    if section == "features" {
        let members = toml_string_array(raw_value).ok_or_else(|| {
            format!("yev.toml:{lineno}: [features] {key} must be an array of names")
        })?;
        m.features.push((key.to_string(), members));
        return Ok(());
    }
    let target_section: Option<String> = section
        .strip_prefix("target.")
        .and_then(|rest| rest.strip_suffix(".dependencies"))
        .map(|t| t.trim().to_string());
    // Closure16 stage 9: `[target.<name>.dev-dependencies]`
    // parses and validates like the target-dependencies
    // form; a host-matching target joins `dev_dependencies`
    // (parsed/validated, excluded from normal builds, like
    // plain dev-dependencies), a non-matching one is
    // validated and excluded.
    let target_dev_section: Option<String> = section
        .strip_prefix("target.")
        .and_then(|rest| rest.strip_suffix(".dev-dependencies"))
        .map(|t| t.trim().to_string());
    // Closure22 stage 9: `[target.<name>.build-dependencies]`
    // likewise; a host-matching target joins
    // `build_dependencies`, a non-matching one is
    // validated and excluded (like dev).
    let target_build_section: Option<String> = section
        .strip_prefix("target.")
        .and_then(|rest| rest.strip_suffix(".build-dependencies"))
        .map(|t| t.trim().to_string());
    if section == "dependencies"
        || section == "dev-dependencies"
        || section == "build-dependencies"
        || section == "workspace.dependencies"
        || target_section.is_some()
        || target_dev_section.is_some()
        || target_build_section.is_some()
    {
        // Normalize/validate the target once (plain name or
        // cfg(...) expression, closure12 stage 9); the stored
        // form has TOML quotes stripped.
        let target_section: Option<String> = match &target_section {
            Some(target) => {
                Some(validate_target(target).map_err(|e| format!("yev.toml:{lineno}: {e}"))?)
            }
            None => None,
        };
        let target_dev_section: Option<String> = match &target_dev_section {
            Some(target) => {
                Some(validate_target(target).map_err(|e| format!("yev.toml:{lineno}: {e}"))?)
            }
            None => None,
        };
        let target_build_section: Option<String> = match &target_build_section {
            Some(target) => {
                Some(validate_target(target).map_err(|e| format!("yev.toml:{lineno}: {e}"))?)
            }
            None => None,
        };
        if let Some(target) = &target_section {
            if m.target_dependencies
                .iter()
                .any(|(t, n, _, _)| t == target && n == key)
            {
                return Err(format!(
                    "yev.toml:{lineno}: duplicate dependency `{key}` for target `{target}`"
                ));
            }
        }
        // Closure23: the same target+alias twice in a
        // target dev/build section is a duplicate, like
        // target normal declarations.
        for (target, list, label) in [
            (
                &target_dev_section,
                &m.target_dev_dependencies,
                "dev-dependency",
            ),
            (
                &target_build_section,
                &m.target_build_dependencies,
                "build-dependency",
            ),
        ] {
            if let Some(target) = target {
                if list.iter().any(|(t, n, _, _)| t == target && n == key) {
                    return Err(format!(
                        "yev.toml:{lineno}: duplicate {label} `{key}` for target `{target}`"
                    ));
                }
            }
        }
        let existing = match section {
            "dev-dependencies" => &m.dev_dependencies,
            "build-dependencies" => &m.build_dependencies,
            "workspace.dependencies" => &m.workspace_dependencies,
            _ if target_dev_section.is_some() => &m.dev_dependencies,
            _ if target_build_section.is_some() => &m.build_dependencies,
            _ => &m.dependencies,
        };
        // Closure23: a non-host target dev/build
        // declaration may share its alias with a plain
        // (or another target's) declaration — each
        // platform's graph pins its own requirement.
        // A host-matching target dev/build declaration
        // still duplicates a plain one, as before.
        let nonhost_target = target_dev_section
            .as_ref()
            .is_some_and(|t| !host_target_matches(t))
            || target_build_section
                .as_ref()
                .is_some_and(|t| !host_target_matches(t));
        if target_section.is_none() && !nonhost_target && existing.iter().any(|(n, _)| n == key) {
            // Closure23 round 2: name the host-matching
            // target when that is what duplicates an
            // earlier declaration, so the error points
            // at the two sections that both apply here
            // rather than reading as a plain duplicate.
            let host_target = target_dev_section
                .as_ref()
                .filter(|t| host_target_matches(t))
                .map(|t| (t, "dev-dependencies"))
                .or_else(|| {
                    target_build_section
                        .as_ref()
                        .filter(|t| host_target_matches(t))
                        .map(|t| (t, "build-dependencies"))
                });
            if let Some((target, section_name)) = host_target {
                return Err(format!(
                    "yev.toml:{lineno}: duplicate dependency `{key}` for host-matching \
                     target `{target}` ([target.{target}.{section_name}]): `{key}` is \
                     already declared for this host (plainly or for another \
                     host-matching target); declare it once for this host"
                ));
            }
            return Err(format!(
                "yev.toml:{lineno}: duplicate dependency `{key}` (declare it once)"
            ));
        }
        let value = raw_value.trim();
        if value.starts_with('{') {
            // Inline table: { version = "^1.0", path = "../name" }
            let inner = value
                .strip_prefix('{')
                .and_then(|v| v.strip_suffix('}'))
                .ok_or_else(|| {
                    format!("yev.toml:{lineno}: malformed inline table for dependency `{key}`")
                })?;
            let mut req: Option<String> = None;
            let mut package: Option<String> = None;
            let mut path: Option<String> = None;
            let mut workspace = false;
            let mut optional = false;
            let mut features: Vec<String> = Vec::new();
            let mut default_features = true;
            for part in split_top_level(inner) {
                let Some((k, v)) = part.split_once('=') else {
                    return Err(format!(
                        "yev.toml:{lineno}: malformed inline table for dependency `{key}`"
                    ));
                };
                match toml_key(k).as_str() {
                    "version" => req = Some(toml_string(v)),
                    "package" => package = Some(toml_string(v)),
                    "path" => path = Some(toml_string(v)),
                    "workspace" => workspace = v.trim() == "true",
                    "optional" => optional = v.trim() == "true",
                    "features" => {
                        features = toml_string_array(v).ok_or_else(|| {
                            format!(
                                "yev.toml:{lineno}: `features` of dependency `{key}` must be an array of names"
                            )
                        })?;
                    }
                    "default-features" => default_features = v.trim() == "true",
                    other => {
                        return Err(format!(
                            "yev.toml:{lineno}: unknown key `{other}` in dependency `{key}` \
                             (supported: version, package, path, workspace, optional, features, default-features)"
                        ));
                    }
                }
            }
            if let Some(real) = &package {
                if !valid_package_name(real) {
                    return Err(format!(
                        "yev.toml:{lineno}: dependency `{key}` renames to invalid package name `{real}`"
                    ));
                }
                // Closure22: the same alias may be
                // declared in several sections (normal +
                // dev + build) renaming to the same real
                // package; renaming one alias to two
                // packages is still refused.
                match m.renamed_dependencies.iter().find(|(a, _)| a == key) {
                    Some((_, existing)) if existing != real => {
                        return Err(format!(
                            "yev.toml:{lineno}: dependency `{key}` renames to both `{existing}` and `{real}`"
                        ));
                    }
                    Some(_) => {}
                    None => m.renamed_dependencies.push((key.to_string(), real.clone())),
                }
            }
            if workspace && (req.is_some() || path.is_some()) {
                return Err(format!(
                    "yev.toml:{lineno}: dependency `{key}` combines workspace = true with version/path"
                ));
            }
            if !workspace && req.is_none() && path.is_none() {
                return Err(format!(
                    "yev.toml:{lineno}: dependency `{key}` declares neither version nor path"
                ));
            }
            let req_text = req.unwrap_or_else(|| "*".to_string());
            // Every participating declaration records its
            // feature request, so unification can union a
            // plain declaration (default allowed) with a
            // target declaration (closure12 stage 9).
            if section == "dependencies" || target_section.is_some() {
                m.dep_features.push((
                    key.to_string(),
                    features,
                    default_features,
                    target_section.clone(),
                ));
            } else if section == "dev-dependencies" || target_dev_section.is_some() {
                // Closure21: a dev-dependency's feature
                // request is recorded like a normal
                // declaration's (target-scoped for a
                // target dev-dependency), so the full
                // graph unifies it; a normal build never
                // creates a constraint for it.
                m.dev_dep_features.push((
                    key.to_string(),
                    features,
                    default_features,
                    target_dev_section.clone(),
                ));
            } else if section == "build-dependencies" || target_build_section.is_some() {
                // Closure22: build declarations record
                // their own feature requests, apart from
                // normal/dev (resolver-v2 separation).
                m.build_dep_features.push((
                    key.to_string(),
                    features,
                    default_features,
                    target_build_section.clone(),
                ));
            } else if section == "workspace.dependencies" {
                // Closure22: root feature/default-features
                // (and optional) requests are inherited by
                // members declaring `{ workspace = true }`.
                m.workspace_dep_features.push((
                    key.to_string(),
                    features,
                    default_features,
                    optional,
                ));
            }
            if let Some(target) = &target_section {
                m.target_dependencies
                    .push((target.clone(), key.to_string(), req_text, optional));
                if let Some(path) = path {
                    // Closure23: keyed by target too, so
                    // two targets may name different
                    // trees; the alias-keyed list keeps
                    // the host/plain source for the loader.
                    m.target_path_dependencies.push((
                        target.clone(),
                        key.to_string(),
                        path.clone(),
                    ));
                    if host_target_matches(target)
                        && !m.path_dependencies.iter().any(|(n, _)| n == key)
                    {
                        m.path_dependencies.push((key.to_string(), path));
                    }
                }
                if workspace {
                    m.inherited_target_dependencies
                        .push((target.clone(), key.to_string()));
                }
                return Ok(());
            }
            if let Some(target) = &target_dev_section {
                // Closure23: every target dev declaration
                // is stored; host-matching joins the test
                // graph, non-host pins for its platform.
                m.target_dev_dependencies.push((
                    target.clone(),
                    key.to_string(),
                    req_text.clone(),
                    optional,
                ));
                if let Some(path) = path {
                    m.target_dev_path_dependencies.push((
                        target.clone(),
                        key.to_string(),
                        path.clone(),
                    ));
                    if host_target_matches(target)
                        && !m.dev_path_dependencies.iter().any(|(n, _)| n == key)
                    {
                        m.dev_path_dependencies.push((key.to_string(), path));
                    }
                }
                if workspace {
                    m.inherited_target_dev_dependencies
                        .push((target.clone(), key.to_string()));
                }
                if host_target_matches(target) {
                    if optional {
                        if !m.dev_optional_names.iter().any(|n| n == key) {
                            m.dev_optional_names.push(key.to_string());
                        }
                        if !m.declared_dev_optional_names.iter().any(|n| n == key) {
                            m.declared_dev_optional_names.push(key.to_string());
                        }
                    }
                    m.dev_dependencies.push((key.to_string(), req_text));
                }
                return Ok(());
            }
            if let Some(target) = &target_build_section {
                m.target_build_dependencies.push((
                    target.clone(),
                    key.to_string(),
                    req_text.clone(),
                    optional,
                ));
                if let Some(path) = path {
                    m.target_build_path_dependencies.push((
                        target.clone(),
                        key.to_string(),
                        path.clone(),
                    ));
                    if host_target_matches(target)
                        && !m.build_path_dependencies.iter().any(|(n, _)| n == key)
                    {
                        m.build_path_dependencies.push((key.to_string(), path));
                    }
                }
                if workspace {
                    m.inherited_target_build_dependencies
                        .push((target.clone(), key.to_string()));
                }
                if host_target_matches(target) {
                    if optional {
                        if !m.build_optional_names.iter().any(|n| n == key) {
                            m.build_optional_names.push(key.to_string());
                        }
                        if !m.declared_build_optional_names.iter().any(|n| n == key) {
                            m.declared_build_optional_names.push(key.to_string());
                        }
                    }
                    m.build_dependencies.push((key.to_string(), req_text));
                }
                return Ok(());
            }
            match section {
                "dev-dependencies" => {
                    m.dev_dependencies.push((key.to_string(), req_text));
                    if let Some(path) = path {
                        m.dev_path_dependencies.push((key.to_string(), path));
                    }
                    if workspace {
                        m.inherited_dev_dependencies.push(key.to_string());
                    }
                    if optional {
                        if !m.dev_optional_names.iter().any(|n| n == key) {
                            m.dev_optional_names.push(key.to_string());
                        }
                        if !m.declared_dev_optional_names.iter().any(|n| n == key) {
                            m.declared_dev_optional_names.push(key.to_string());
                        }
                    }
                }
                "build-dependencies" => {
                    m.build_dependencies.push((key.to_string(), req_text));
                    if let Some(path) = path {
                        m.build_path_dependencies.push((key.to_string(), path));
                    }
                    if workspace {
                        m.inherited_build_dependencies.push(key.to_string());
                    }
                    if optional {
                        if !m.build_optional_names.iter().any(|n| n == key) {
                            m.build_optional_names.push(key.to_string());
                        }
                        if !m.declared_build_optional_names.iter().any(|n| n == key) {
                            m.declared_build_optional_names.push(key.to_string());
                        }
                    }
                }
                "workspace.dependencies" => {
                    m.workspace_dependencies.push((key.to_string(), req_text));
                    if let Some(path) = path {
                        m.workspace_path_dependencies.push((key.to_string(), path));
                    }
                }
                _ => {
                    m.dependencies.push((key.to_string(), req_text));
                    if let Some(path) = path {
                        m.path_dependencies.push((key.to_string(), path));
                    }
                    if workspace {
                        m.inherited_dependencies.push(key.to_string());
                    }
                    if optional {
                        m.optional_dependencies
                            .push((key.to_string(), String::new()));
                        if !m.declared_optional_names.iter().any(|n| n == key) {
                            m.declared_optional_names.push(key.to_string());
                        }
                    }
                }
            }
        } else {
            let req_text = toml_string(value);
            if section == "dependencies" || target_section.is_some() {
                m.dep_features
                    .push((key.to_string(), Vec::new(), true, target_section.clone()));
            } else if section == "dev-dependencies" || target_dev_section.is_some() {
                m.dev_dep_features.push((
                    key.to_string(),
                    Vec::new(),
                    true,
                    target_dev_section.clone(),
                ));
            } else if section == "build-dependencies" || target_build_section.is_some() {
                m.build_dep_features.push((
                    key.to_string(),
                    Vec::new(),
                    true,
                    target_build_section.clone(),
                ));
            } else if section == "workspace.dependencies" {
                m.workspace_dep_features
                    .push((key.to_string(), Vec::new(), true, false));
            }
            if let Some(target) = &target_section {
                m.target_dependencies
                    .push((target.clone(), key.to_string(), req_text, false));
                return Ok(());
            }
            if let Some(target) = &target_dev_section {
                m.target_dev_dependencies.push((
                    target.clone(),
                    key.to_string(),
                    req_text.clone(),
                    false,
                ));
                if host_target_matches(target) {
                    m.dev_dependencies.push((key.to_string(), req_text));
                }
                return Ok(());
            }
            if let Some(target) = &target_build_section {
                m.target_build_dependencies.push((
                    target.clone(),
                    key.to_string(),
                    req_text.clone(),
                    false,
                ));
                if host_target_matches(target) {
                    m.build_dependencies.push((key.to_string(), req_text));
                }
                return Ok(());
            }
            match section {
                "dev-dependencies" => {
                    m.dev_dependencies.push((key.to_string(), req_text));
                }
                "build-dependencies" => {
                    m.build_dependencies.push((key.to_string(), req_text));
                }
                "workspace.dependencies" => {
                    m.workspace_dependencies.push((key.to_string(), req_text));
                }
                _ => m.dependencies.push((key.to_string(), req_text)),
            }
        }
        return Ok(());
    }
    if section == "workspace" {
        if key == "members" {
            m.workspace_members = toml_string_array(raw_value).ok_or_else(|| {
                format!("yev.toml:{lineno}: [workspace] members must be an array of paths")
            })?;
        }
        return Ok(());
    }
    // [package] keys; also accept them at top level for old manifests.
    if section.is_empty() || section == "package" {
        let value = toml_string(raw_value);
        match key {
            "name" => {
                m.name = value;
                m.has_name = true;
            }
            "version" => {
                m.version = value;
                m.has_version = true;
            }
            "entry" => {
                m.entry = value;
                m.has_entry = true;
            }
            "license" => m.license = Some(value),
            "repository" => m.repository = Some(value),
            // Closure23: `[package] build = "build.yev"`
            // names the build script, like `[build]
            // script` / `[scripts] build`.
            "build" => match &m.build_script {
                Some(existing) if *existing != value => {
                    return Err(format!(
                        "yev.toml:{lineno}: build script declared as both `{existing}` and `{value}`"
                    ));
                }
                _ => m.build_script = Some(value),
            },
            _ => {}
        }
    }
    Ok(())
}

/// A package name is a single path component: letters, digits, `-`, `_`.
pub fn valid_package_name(name: &str) -> bool {
    !name.is_empty()
        && name.len() <= 64
        && !name.starts_with(['.', '-'])
        && name
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
}

/// A version is a single path component (no `/`, no `..`).
pub fn valid_version(version: &str) -> bool {
    !version.is_empty()
        && version.len() <= 64
        && !version.contains("..")
        && !version.starts_with('.')
        && version
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '-' | '_' | '+'))
}

// ---------------------------------------------------------------------
// Semantic versions and version requirements
//
// A dependency value in yev.toml is a requirement:
//   "1.2.3"          exact (the historical YEV meaning, unchanged)
//   "=1.2.3"         exact
//   "^1.2.3"         >=1.2.3 <2.0.0   (^0.2.3 <0.3.0, ^0.0.3 <0.0.4)
//   "~1.2.3"         >=1.2.3 <1.3.0   (~1.2 <1.3.0, ~1 <2.0.0)
//   ">=1.2.0, <2.0"  comma/space-separated comparators, ANDed
//   "1.2" / "1"      partial: >=1.2.0 <1.3.0 / >=1.0.0 <2.0.0
//   "1.2.x" "1.x" "*"  wildcards
// Precedence is semver 2.0.0 (prerelease < release, numeric
// prerelease identifiers compare numerically and below alphanumeric
// ones, build metadata ignored). A prerelease version matches only a
// requirement mentioning a prerelease of the same major.minor.patch
// (the npm rule), so ranges never silently pull prereleases.
// ---------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SemVer {
    pub major: u64,
    pub minor: u64,
    pub patch: u64,
    /// Dot-separated prerelease identifiers; empty = stable release.
    pub pre: Vec<String>,
}

impl SemVer {
    pub fn is_prerelease(&self) -> bool {
        !self.pre.is_empty()
    }

    fn core(&self) -> (u64, u64, u64) {
        (self.major, self.minor, self.patch)
    }
}

/// Parse a version as semver. The core may be partial (`1`, `1.2`)
/// when `allow_partial`; missing components are 0. Returns the
/// version plus how many core components were written.
fn parse_semver_partial(text: &str) -> Option<(SemVer, usize)> {
    let text = text.trim();
    if text.is_empty() || text.len() > 64 {
        return None;
    }
    // Build metadata does not affect precedence.
    let (text, build) = match text.split_once('+') {
        Some((v, b)) => (v, Some(b)),
        None => (text, None),
    };
    if let Some(build) = build {
        if build.is_empty()
            || !build.split('.').all(|id| {
                !id.is_empty() && id.chars().all(|c| c.is_ascii_alphanumeric() || c == '-')
            })
        {
            return None;
        }
    }
    let (core, pre) = match text.split_once('-') {
        Some((c, p)) => (c, Some(p)),
        None => (text, None),
    };
    let parts: Vec<&str> = core.split('.').collect();
    if parts.is_empty() || parts.len() > 3 {
        return None;
    }
    let mut nums = [0u64; 3];
    for (i, part) in parts.iter().enumerate() {
        if part.is_empty() || !part.chars().all(|c| c.is_ascii_digit()) {
            return None;
        }
        // Semver forbids leading zeroes in numeric identifiers.
        if part.len() > 1 && part.starts_with('0') {
            return None;
        }
        nums[i] = part.parse().ok()?;
    }
    let mut pre_ids = Vec::new();
    if let Some(pre) = pre {
        if pre.is_empty() {
            return None;
        }
        for id in pre.split('.') {
            if id.is_empty() || !id.chars().all(|c| c.is_ascii_alphanumeric() || c == '-') {
                return None;
            }
            if id.len() > 1 && id.starts_with('0') && id.chars().all(|c| c.is_ascii_digit()) {
                return None;
            }
            pre_ids.push(id.to_string());
        }
    }
    Some((
        SemVer {
            major: nums[0],
            minor: nums[1],
            patch: nums[2],
            pre: pre_ids,
        },
        parts.len(),
    ))
}

/// Parse a full `major.minor.patch[-pre][+build]` version.
pub fn parse_semver(text: &str) -> Option<SemVer> {
    let (v, written) = parse_semver_partial(text)?;
    if written != 3 {
        return None;
    }
    Some(v)
}

/// Semver precedence ordering. Versions that are not semver (legacy
/// registry entries) order below semver ones, lexically among
/// themselves, so ordering stays total and deterministic.
pub fn compare_versions(a: &str, b: &str) -> std::cmp::Ordering {
    use std::cmp::Ordering;
    match (parse_semver(a), parse_semver(b)) {
        (Some(va), Some(vb)) => compare_semver(&va, &vb).then_with(|| a.cmp(b)),
        (Some(_), None) => Ordering::Greater,
        (None, Some(_)) => Ordering::Less,
        (None, None) => version_key(a).cmp(&version_key(b)).then_with(|| a.cmp(b)),
    }
}

fn compare_semver(a: &SemVer, b: &SemVer) -> std::cmp::Ordering {
    use std::cmp::Ordering;
    let ord = a.core().cmp(&b.core());
    if ord != Ordering::Equal {
        return ord;
    }
    match (a.pre.is_empty(), b.pre.is_empty()) {
        (true, true) => Ordering::Equal,
        (true, false) => Ordering::Greater, // release > prerelease
        (false, true) => Ordering::Less,
        (false, false) => {
            for (x, y) in a.pre.iter().zip(b.pre.iter()) {
                let ord = compare_pre_id(x, y);
                if ord != Ordering::Equal {
                    return ord;
                }
            }
            a.pre.len().cmp(&b.pre.len())
        }
    }
}

fn compare_pre_id(a: &str, b: &str) -> std::cmp::Ordering {
    use std::cmp::Ordering;
    let na: Option<u64> = if a.chars().all(|c| c.is_ascii_digit()) {
        a.parse().ok()
    } else {
        None
    };
    let nb: Option<u64> = if b.chars().all(|c| c.is_ascii_digit()) {
        b.parse().ok()
    } else {
        None
    };
    match (na, nb) {
        (Some(x), Some(y)) => x.cmp(&y),
        (Some(_), None) => Ordering::Less, // numeric < alphanumeric
        (None, Some(_)) => Ordering::Greater,
        (None, None) => a.cmp(b),
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum CmpOp {
    Eq,
    Gt,
    Ge,
    Lt,
    Le,
}

#[derive(Clone, Debug)]
struct Comparator {
    op: CmpOp,
    version: SemVer,
}

/// One alternative of a version requirement: a conjunction of
/// comparators (`*` matches every stable version).
#[derive(Clone, Debug)]
struct VersionReqAlt {
    comparators: Vec<Comparator>,
    any: bool,
}

/// A parsed version requirement: alternatives separated by
/// `||`, each a conjunction of comparators. Hyphen ranges
/// (`1.2.3 - 2.3.4`, partial upper bounds widen like npm:
/// `1.2 - 2.3` is `>=1.2.0 <2.4.0`) are one alternative.
#[derive(Clone, Debug)]
pub struct VersionReq {
    alternatives: Vec<VersionReqAlt>,
}

impl VersionReq {
    pub fn matches(&self, version: &str) -> bool {
        let Some(v) = parse_semver(version) else {
            // A non-semver legacy version only matches an exact
            // requirement naming it (handled by the caller through
            // `requirement_exact`); ranges never select it.
            return false;
        };
        self.matches_semver(&v)
    }

    fn matches_semver(&self, v: &SemVer) -> bool {
        self.alternatives.iter().any(|alt| {
            if v.is_prerelease() {
                // npm rule: a prerelease only matches when some
                // comparator mentions a prerelease of the same core.
                let mentioned = alt
                    .comparators
                    .iter()
                    .any(|c| c.version.is_prerelease() && c.version.core() == v.core());
                if !mentioned {
                    return false;
                }
            }
            if alt.any {
                return true;
            }
            alt.comparators.iter().all(|c| {
                let ord = compare_semver(v, &c.version);
                match c.op {
                    CmpOp::Eq => ord == std::cmp::Ordering::Equal,
                    CmpOp::Gt => ord == std::cmp::Ordering::Greater,
                    CmpOp::Ge => ord != std::cmp::Ordering::Less,
                    CmpOp::Lt => ord == std::cmp::Ordering::Less,
                    CmpOp::Le => ord != std::cmp::Ordering::Greater,
                }
            })
        })
    }
}

/// Parse a version requirement (see the table above). `Err` carries
/// a human-readable reason.
pub fn parse_requirement(text: &str) -> Result<VersionReq, String> {
    let text = text.trim();
    if text.is_empty() || text == "*" || text.eq_ignore_ascii_case("x") {
        return Ok(VersionReq {
            alternatives: vec![VersionReqAlt {
                comparators: Vec::new(),
                any: true,
            }],
        });
    }
    let mut alternatives = Vec::new();
    for alt_text in text.split("||") {
        let alt_text = alt_text.trim();
        if alt_text.is_empty() {
            return Err(format!(
                "invalid version requirement `{text}`: empty alternative"
            ));
        }
        if alt_text == "*" || alt_text.eq_ignore_ascii_case("x") {
            alternatives.push(VersionReqAlt {
                comparators: Vec::new(),
                any: true,
            });
            continue;
        }
        let tokens: Vec<&str> = alt_text
            .split(|c: char| c == ',' || c.is_whitespace())
            .filter(|tok| !tok.is_empty())
            .collect();
        let mut comparators = Vec::new();
        let mut i = 0;
        while i < tokens.len() {
            // Hyphen range: `low - high` (spaces required, so
            // prerelease hyphens are never mistaken for it).
            if i + 2 < tokens.len() && tokens[i + 1] == "-" {
                parse_hyphen_range(tokens[i], tokens[i + 2], &mut comparators)
                    .map_err(|e| format!("invalid version requirement `{text}`: {e}"))?;
                i += 3;
                continue;
            }
            if tokens[i] == "-" {
                return Err(format!("invalid version requirement `{text}`: stray `-`"));
            }
            parse_comparator(tokens[i], &mut comparators)
                .map_err(|e| format!("invalid version requirement `{text}`: {e}"))?;
            i += 1;
        }
        if comparators.is_empty() {
            return Err(format!("invalid version requirement `{text}`: empty"));
        }
        alternatives.push(VersionReqAlt {
            comparators,
            any: false,
        });
    }
    Ok(VersionReq { alternatives })
}

fn parse_hyphen_range(low: &str, high: &str, out: &mut Vec<Comparator>) -> Result<(), String> {
    let (low_v, low_written) =
        parse_semver_partial(low).ok_or_else(|| format!("`{low}` is not a valid version"))?;
    let (high_v, high_written) =
        parse_semver_partial(high).ok_or_else(|| format!("`{high}` is not a valid version"))?;
    if low_written < 3 && low_v.is_prerelease() {
        return Err(format!(
            "`{low}`: a partial version cannot carry a prerelease"
        ));
    }
    out.push(Comparator {
        op: CmpOp::Ge,
        version: low_v,
    });
    if high_written == 3 {
        out.push(Comparator {
            op: CmpOp::Le,
            version: high_v,
        });
    } else if high_written == 2 {
        out.push(Comparator {
            op: CmpOp::Lt,
            version: SemVer {
                major: high_v.major,
                minor: high_v.minor + 1,
                patch: 0,
                pre: Vec::new(),
            },
        });
    } else {
        out.push(Comparator {
            op: CmpOp::Lt,
            version: SemVer {
                major: high_v.major + 1,
                minor: 0,
                patch: 0,
                pre: Vec::new(),
            },
        });
    }
    Ok(())
}

fn parse_comparator(token: &str, out: &mut Vec<Comparator>) -> Result<(), String> {
    let (op_text, rest) = {
        let mut split = 0;
        for c in token.chars() {
            if matches!(c, '^' | '~' | '>' | '<' | '=') {
                split += c.len_utf8();
            } else {
                break;
            }
        }
        token.split_at(split)
    };
    if rest.is_empty() {
        return Err(format!("`{token}` has no version"));
    }
    // Wildcards: 1.2.x, 1.x, 1.2.*, x (bare only, no operator).
    let lower = rest.to_ascii_lowercase();
    if lower == "x" || lower == "*" {
        if !op_text.is_empty() {
            return Err(format!("`{token}`: wildcard takes no operator"));
        }
        return Ok(()); // matches any stable version
    }
    if let Some(prefix) = lower
        .strip_suffix(".x")
        .or_else(|| lower.strip_suffix(".*"))
    {
        if !op_text.is_empty() {
            return Err(format!("`{token}`: wildcard takes no operator"));
        }
        let (base, written) = parse_semver_partial(prefix)
            .ok_or_else(|| format!("`{token}` is not a valid version"))?;
        if base.is_prerelease() || written > 2 {
            return Err(format!("`{token}` is not a valid wildcard range"));
        }
        push_partial_range(out, &base, written);
        return Ok(());
    }
    let (version, written) =
        parse_semver_partial(rest).ok_or_else(|| format!("`{token}` is not a valid version"))?;
    match op_text {
        "" => {
            if written == 3 {
                // Bare full version: exact (historical YEV meaning).
                out.push(Comparator {
                    op: CmpOp::Eq,
                    version,
                });
            } else {
                if version.is_prerelease() {
                    return Err(format!(
                        "`{token}`: a partial version cannot carry a prerelease"
                    ));
                }
                push_partial_range(out, &version, written);
            }
        }
        "=" => {
            if written != 3 {
                return Err(format!("`{token}`: `=` needs a full version"));
            }
            out.push(Comparator {
                op: CmpOp::Eq,
                version,
            });
        }
        "^" => {
            if written != 3 && version.is_prerelease() {
                return Err(format!(
                    "`{token}`: a partial version cannot carry a prerelease"
                ));
            }
            // Caret upper bound: first non-zero component (counting
            // only written components for partials) may not change.
            let upper = if version.major > 0 || written == 1 {
                SemVer {
                    major: version.major + 1,
                    minor: 0,
                    patch: 0,
                    pre: Vec::new(),
                }
            } else if version.minor > 0 || written == 2 {
                SemVer {
                    major: 0,
                    minor: version.minor + 1,
                    patch: 0,
                    pre: Vec::new(),
                }
            } else {
                SemVer {
                    major: 0,
                    minor: 0,
                    patch: version.patch + 1,
                    pre: Vec::new(),
                }
            };
            out.push(Comparator {
                op: CmpOp::Ge,
                version,
            });
            out.push(Comparator {
                op: CmpOp::Lt,
                version: upper,
            });
        }
        "~" => {
            if written != 3 && version.is_prerelease() {
                return Err(format!(
                    "`{token}`: a partial version cannot carry a prerelease"
                ));
            }
            let upper = if written == 1 {
                SemVer {
                    major: version.major + 1,
                    minor: 0,
                    patch: 0,
                    pre: Vec::new(),
                }
            } else {
                SemVer {
                    major: version.major,
                    minor: version.minor + 1,
                    patch: 0,
                    pre: Vec::new(),
                }
            };
            out.push(Comparator {
                op: CmpOp::Ge,
                version,
            });
            out.push(Comparator {
                op: CmpOp::Lt,
                version: upper,
            });
        }
        ">" | ">=" | "<" | "<=" => {
            if written != 3 {
                return Err(format!("`{token}`: `{op_text}` needs a full version"));
            }
            let op = match op_text {
                ">" => CmpOp::Gt,
                ">=" => CmpOp::Ge,
                "<" => CmpOp::Lt,
                _ => CmpOp::Le,
            };
            out.push(Comparator { op, version });
        }
        other => return Err(format!("unknown operator `{other}` in `{token}`")),
    }
    Ok(())
}

/// `1` => >=1.0.0 <2.0.0; `1.2` => >=1.2.0 <1.3.0.
fn push_partial_range(out: &mut Vec<Comparator>, base: &SemVer, written: usize) {
    let upper = if written <= 1 {
        SemVer {
            major: base.major + 1,
            minor: 0,
            patch: 0,
            pre: Vec::new(),
        }
    } else {
        SemVer {
            major: base.major,
            minor: base.minor + 1,
            patch: 0,
            pre: Vec::new(),
        }
    };
    out.push(Comparator {
        op: CmpOp::Ge,
        version: base.clone(),
    });
    out.push(Comparator {
        op: CmpOp::Lt,
        version: upper,
    });
}

/// A dist-tag requirement (`latest`, `stable`, `beta`,
/// `nightly`): resolved against the registry's release
/// channels at resolution time, never by version matching.
pub fn requirement_dist_tag(text: &str) -> Option<&str> {
    match text.trim() {
        tag @ ("latest" | "stable" | "beta" | "nightly") => Some(tag),
        _ => None,
    }
}

/// When a requirement names exactly one version (bare/`=` full
/// version), that version. Legacy non-semver exact strings (a
/// published version like `1.0` used as a dependency value before
/// requirements existed) also count as exact so old manifests keep
/// resolving the version they named.
pub fn requirement_exact(text: &str) -> Option<String> {
    let text = text.trim();
    // Dist-tags are channel names, never exact versions: the
    // legacy-exact rule below would otherwise claim `stable`
    // (a valid path component) and HTTP resolution would fetch
    // /packages/{name}/stable/... instead of the channel.
    if requirement_dist_tag(text).is_some() {
        return None;
    }
    if let Some(rest) = text.strip_prefix('=') {
        let rest = rest.trim();
        if parse_semver(rest).is_some() {
            return Some(rest.to_string());
        }
        return None;
    }
    if parse_semver(text).is_some() {
        return Some(text.to_string());
    }
    // Legacy exact: a single path-component version with no
    // requirement syntax.
    if valid_version(text)
        && !text.contains(['^', '~', '>', '<', '=', ',', ' ', '*'])
        && parse_requirement(text).is_err()
    {
        return Some(text.to_string());
    }
    None
}

/// Does `version` satisfy requirement `req`? Exact requirements
/// compare as strings (so build metadata must match when written);
/// ranged requirements use semver precedence.
pub fn requirement_matches(req: &str, version: &str) -> bool {
    if let Some(exact) = requirement_exact(req) {
        return exact == version;
    }
    match parse_requirement(req) {
        Ok(parsed) => parsed.matches(version),
        Err(_) => false,
    }
}

/// Closure23 round 2 (stage-9 audit P5): can one
/// version satisfy both requirements at once, in the
/// abstract (no registry consulted)? Interval
/// intersection over semver order, alternative by
/// alternative (`||`). A dist-tag (`latest`, …)
/// resolves through a registry channel, so it is
/// never provably incompatible here and reports
/// compatible; an exact requirement is compatible
/// exactly when the other requirement matches it.
/// Prerelease admission (the npm rule in
/// `VersionReq::matches_semver`) is not modelled:
/// this answers "provably no version", and only a
/// provable `false` becomes a manifest error, so an
/// unmodelled prerelease corner can at worst keep
/// the old resolution behaviour, never refuse a
/// manifest that could resolve.
pub fn requirements_compatible(a: &str, b: &str) -> bool {
    if requirement_dist_tag(a).is_some() || requirement_dist_tag(b).is_some() {
        return true;
    }
    if let Some(exact) = requirement_exact(a) {
        return requirement_matches(b, &exact);
    }
    if let Some(exact) = requirement_exact(b) {
        return requirement_matches(a, &exact);
    }
    let (Ok(req_a), Ok(req_b)) = (parse_requirement(a), parse_requirement(b)) else {
        // A malformed requirement is refused by
        // manifest validation on its own; it is not
        // also a compatibility conflict.
        return true;
    };
    req_a.alternatives.iter().any(|alt_a| {
        req_b
            .alternatives
            .iter()
            .any(|alt_b| requirement_alternatives_compatible(alt_a, alt_b))
    })
}

/// One conjunction of comparators as an interval:
/// (pin, lower bound, upper bound), bounds carrying
/// inclusivity. `None` when the conjunction is
/// empty by itself (`>=2.0.0 <1.0.0`, two pins).
fn requirement_interval(
    alt: &VersionReqAlt,
) -> Option<(
    Option<SemVer>,
    Option<(SemVer, bool)>,
    Option<(SemVer, bool)>,
)> {
    use std::cmp::Ordering;
    let mut pin: Option<SemVer> = None;
    let mut lower: Option<(SemVer, bool)> = None;
    let mut upper: Option<(SemVer, bool)> = None;
    if alt.any {
        return Some((None, None, None));
    }
    for comparator in &alt.comparators {
        match comparator.op {
            CmpOp::Eq => match &pin {
                Some(existing)
                    if compare_semver(existing, &comparator.version) != Ordering::Equal =>
                {
                    return None;
                }
                _ => pin = Some(comparator.version.clone()),
            },
            CmpOp::Gt | CmpOp::Ge => {
                let bound = (comparator.version.clone(), comparator.op == CmpOp::Ge);
                let stronger = match &lower {
                    None => true,
                    Some((version, inclusive)) => match compare_semver(&bound.0, version) {
                        Ordering::Greater => true,
                        Ordering::Equal => *inclusive && !bound.1,
                        Ordering::Less => false,
                    },
                };
                if stronger {
                    lower = Some(bound);
                }
            }
            CmpOp::Lt | CmpOp::Le => {
                let bound = (comparator.version.clone(), comparator.op == CmpOp::Le);
                let stronger = match &upper {
                    None => true,
                    Some((version, inclusive)) => match compare_semver(&bound.0, version) {
                        Ordering::Less => true,
                        Ordering::Equal => *inclusive && !bound.1,
                        Ordering::Greater => false,
                    },
                };
                if stronger {
                    upper = Some(bound);
                }
            }
        }
    }
    if let (Some((low, low_inclusive)), Some((high, high_inclusive))) = (&lower, &upper) {
        match compare_semver(low, high) {
            Ordering::Greater => return None,
            Ordering::Equal if !(*low_inclusive && *high_inclusive) => return None,
            _ => {}
        }
    }
    if let Some(pinned) = &pin {
        if let Some((low, inclusive)) = &lower {
            match compare_semver(pinned, low) {
                Ordering::Less => return None,
                Ordering::Equal if !inclusive => return None,
                _ => {}
            }
        }
        if let Some((high, inclusive)) = &upper {
            match compare_semver(pinned, high) {
                Ordering::Greater => return None,
                Ordering::Equal if !inclusive => return None,
                _ => {}
            }
        }
    }
    Some((pin, lower, upper))
}

fn requirement_alternatives_compatible(a: &VersionReqAlt, b: &VersionReqAlt) -> bool {
    use std::cmp::Ordering;
    let (Some((pin_a, lower_a, upper_a)), Some((pin_b, lower_b, upper_b))) =
        (requirement_interval(a), requirement_interval(b))
    else {
        return false;
    };
    if let (Some(pin_a), Some(pin_b)) = (&pin_a, &pin_b) {
        return compare_semver(pin_a, pin_b) == Ordering::Equal;
    }
    // A pin on one side must lie inside the other
    // side's interval (its own interval already
    // contains it, checked above).
    for (pin, lower, upper) in [(&pin_a, &lower_b, &upper_b), (&pin_b, &lower_a, &upper_a)] {
        if let Some(pin) = pin {
            if let Some((low, inclusive)) = lower {
                match compare_semver(pin, low) {
                    Ordering::Less => return false,
                    Ordering::Equal if !inclusive => return false,
                    _ => {}
                }
            }
            if let Some((high, inclusive)) = upper {
                match compare_semver(pin, high) {
                    Ordering::Greater => return false,
                    Ordering::Equal if !inclusive => return false,
                    _ => {}
                }
            }
        }
    }
    if pin_a.is_some() || pin_b.is_some() {
        return true;
    }
    // Interval overlap: the stronger lower bound
    // must not pass the stronger upper bound.
    let lower = match (&lower_a, &lower_b) {
        (Some(x), Some(y)) => Some(match compare_semver(&x.0, &y.0) {
            Ordering::Greater => x,
            Ordering::Less => y,
            Ordering::Equal => {
                if x.1 {
                    y
                } else {
                    x
                }
            }
        }),
        (Some(x), None) => Some(x),
        (None, Some(y)) => Some(y),
        (None, None) => None,
    };
    let upper = match (&upper_a, &upper_b) {
        (Some(x), Some(y)) => Some(match compare_semver(&x.0, &y.0) {
            Ordering::Less => x,
            Ordering::Greater => y,
            Ordering::Equal => {
                if x.1 {
                    y
                } else {
                    x
                }
            }
        }),
        (Some(x), None) => Some(x),
        (None, Some(y)) => Some(y),
        (None, None) => None,
    };
    match (lower, upper) {
        (Some((low, low_inclusive)), Some((high, high_inclusive))) => {
            match compare_semver(low, high) {
                Ordering::Less => true,
                Ordering::Equal => *low_inclusive && *high_inclusive,
                Ordering::Greater => false,
            }
        }
        _ => true,
    }
}

/// The highest version in `versions` satisfying every requirement,
/// or `None`. Prereleases are excluded by the requirement rules
/// themselves (see `VersionReq::matches`).
pub fn best_satisfying<'a>(versions: &'a [String], reqs: &[&str]) -> Option<&'a String> {
    versions
        .iter()
        .filter(|v| reqs.iter().all(|r| requirement_matches(r, v)))
        .max_by(|a, b| compare_versions(a, b))
}

/// "Latest": highest stable version, else highest prerelease, else
/// highest legacy version. Never a prerelease when a stable exists.
pub fn latest_version(versions: &[String]) -> Option<&String> {
    let stable: Vec<&String> = versions
        .iter()
        .filter(|v| parse_semver(v).is_some_and(|s| !s.is_prerelease()))
        .collect();
    if let Some(best) = stable.iter().max_by(|a, b| compare_versions(a, b)) {
        return Some(best);
    }
    versions.iter().max_by(|a, b| compare_versions(a, b))
}

/// Escape a string for inclusion in JSON output.
pub fn json_escape(s: &str) -> String {
    let mut out = String::new();
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{08}' => out.push_str("\\b"),
            '\u{0c}' => out.push_str("\\f"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out
}

pub fn fnv_hash(data: &[u8]) -> String {
    let mut h: u64 = 0xcbf29ce484222325;
    for b in data {
        h ^= *b as u64;
        h = h.wrapping_mul(0x100000001b3);
    }
    format!("{h:016x}")
}

fn ty_str(t: &TypeExpr) -> String {
    match t {
        TypeExpr::Named(n, _) => n.clone(),
        TypeExpr::Option(inner, _) => format!("Option<{}>", ty_str(inner)),
        TypeExpr::Result(a, b, _) => format!("Result<{}, {}>", ty_str(a), ty_str(b)),
        TypeExpr::List(inner, _) => format!("List<{}>", ty_str(inner)),
        TypeExpr::Tuple(ts, _) => {
            if ts.len() == 1 {
                format!("({},)", ty_str(&ts[0]))
            } else {
                format!("({})", ts.iter().map(ty_str).collect::<Vec<_>>().join(", "))
            }
        }
        TypeExpr::Generic(n, args, _) => {
            format!(
                "{}<{}>",
                n,
                args.iter().map(ty_str).collect::<Vec<_>>().join(", ")
            )
        }
        TypeExpr::Fn(params, ret, _) => format!(
            "fn({}) -> {}",
            params.iter().map(ty_str).collect::<Vec<_>>().join(", "),
            ty_str(ret)
        ),
        TypeExpr::Ref(mutable, inner, _) => {
            format!("&{}{}", if *mutable { "mut " } else { "" }, ty_str(inner))
        }
    }
}

fn fn_signature(f: &FnDecl) -> String {
    let tp = if f.type_params.is_empty() {
        String::new()
    } else {
        format!(
            "<{}>",
            f.type_params
                .iter()
                .map(|(n, b)| match b {
                    Some(bound) => format!("{n}: {}", crate::ast::display_bound(bound)),
                    None => n.clone(),
                })
                .collect::<Vec<_>>()
                .join(", ")
        )
    };
    let params = f
        .params
        .iter()
        .map(|(n, t, _)| format!("{n}: {}", ty_str(t)))
        .collect::<Vec<_>>()
        .join(", ");
    format!("fn {}{}({}) -> {}", f.name, tp, params, ty_str(&f.ret))
}

/// Doc comments (`///` lines and `/** ... */` blocks, spec ch6.1)
/// immediately preceding a declaration, keyed by declaration name.
/// Attribute lines (`@derive(...)`) between the comment and the
/// declaration do not break the attachment; anything else does.
fn doc_comments(source: &str) -> std::collections::HashMap<String, String> {
    let mut map: std::collections::HashMap<String, String> = Default::default();
    let mut pending: Vec<String> = Vec::new();
    let mut in_block = false;
    for raw in source.lines() {
        let line = raw.trim();
        if in_block {
            if let Some(end) = line.find("*/") {
                let text = line[..end].trim().trim_start_matches('*').trim();
                if !text.is_empty() {
                    pending.push(text.to_string());
                }
                in_block = false;
            } else {
                let text = line.trim_start_matches('*').trim();
                pending.push(text.to_string());
            }
            continue;
        }
        if let Some(rest) = line.strip_prefix("///") {
            pending.push(rest.trim().to_string());
            continue;
        }
        if let Some(rest) = line.strip_prefix("/**") {
            if let Some(end) = rest.find("*/") {
                let text = rest[..end].trim();
                if !text.is_empty() {
                    pending.push(text.to_string());
                }
            } else {
                if !rest.trim().is_empty() {
                    pending.push(rest.trim().to_string());
                }
                in_block = true;
            }
            continue;
        }
        if line.starts_with('@') {
            continue;
        }
        if !pending.is_empty() {
            let decl = [
                "fn ",
                "async fn ",
                "generator fn ",
                "struct ",
                "record ",
                "enum ",
                "union ",
                "trait ",
                "interface ",
                "class ",
                "abstract class ",
                "final class ",
                "sealed class ",
                "const ",
                "type ",
                "macro ",
                "actor ",
                "extension ",
            ]
            .iter()
            .find_map(|kw| line.strip_prefix(kw));
            if let Some(rest) = decl {
                let name: String = rest
                    .chars()
                    .take_while(|c| c.is_alphanumeric() || *c == '_')
                    .collect();
                if !name.is_empty() {
                    map.entry(name).or_insert_with(|| pending.join("\n"));
                }
            }
            pending.clear();
        }
    }
    map
}

/// Generate Markdown API documentation from a program's declarations,
/// including each declaration's `///` / `/** */` doc comment.
pub fn generate_doc(prog: &Program, title: &str, source: &str) -> String {
    let docs = doc_comments(source);
    let doc_for = |name: &str| -> String {
        match docs.get(name) {
            Some(text) => format!("{text}\n\n"),
            None => String::new(),
        }
    };
    let mut out = format!("# {title}\n\nGenerated by `yevc doc`.\n");
    for item in &prog.items {
        match item {
            Item::Fn(f) => {
                // Synthetic declarations (contract bodies) are an
                // implementation detail, not public API.
                if f.name.starts_with('$') {
                    continue;
                }
                out.push_str(&format!(
                    "\n## `{}`\n\n{}```yev\n{}\n```\n",
                    f.name,
                    doc_for(&f.name),
                    fn_signature(f)
                ));
            }
            Item::Struct(s) => {
                let tp = if s.type_params.is_empty() {
                    String::new()
                } else {
                    format!("<{}>", s.type_params.join(", "))
                };
                out.push_str(&format!(
                    "\n## `struct {}{}`\n\n{}| field | type |\n|---|---|\n",
                    s.name,
                    tp,
                    doc_for(&s.name)
                ));
                for (name, t, _) in &s.fields {
                    out.push_str(&format!("| `{name}` | `{}` |\n", ty_str(t)));
                }
            }
            Item::Enum(e) => {
                let tp = if e.type_params.is_empty() {
                    String::new()
                } else {
                    format!("<{}>", e.type_params.join(", "))
                };
                out.push_str(&format!(
                    "\n## `enum {}{}`\n\n{}",
                    e.name,
                    tp,
                    doc_for(&e.name)
                ));
                for (name, payload, _) in &e.variants {
                    if payload.is_empty() {
                        out.push_str(&format!("- `{name}`\n"));
                    } else {
                        out.push_str(&format!(
                            "- `{}({})`\n",
                            name,
                            payload.iter().map(ty_str).collect::<Vec<_>>().join(", ")
                        ));
                    }
                }
            }
            Item::Trait(t) => {
                out.push_str(&format!("\n## `trait {}`\n\n{}", t.name, doc_for(&t.name)));
                for m in &t.methods {
                    let params = m
                        .params
                        .iter()
                        .map(|(n, t, _)| format!("{n}: {}", ty_str(t)))
                        .collect::<Vec<_>>()
                        .join(", ");
                    out.push_str(&format!(
                        "- `fn {}({}) -> {}`{}\n",
                        m.name,
                        params,
                        ty_str(&m.ret),
                        // Closure55-a: a default method is
                        // inherited unless the impl overrides it.
                        if m.body.is_some() { " (default)" } else { "" }
                    ));
                }
            }
            Item::Impl(im) => {
                let head = match &im.trait_name {
                    Some(t) => format!("impl {t} for {}", im.type_name),
                    None => format!("impl {}", im.type_name),
                };
                out.push_str(&format!("\n## `{head}`\n\n"));
                for m in &im.methods {
                    if let Some(prop) = m.name.strip_prefix("$get$") {
                        out.push_str(&format!("- `get {prop} -> {}`\n", ty_str(&m.ret)));
                    } else if let Some(prop) = m.name.strip_prefix("$set$") {
                        let param = m
                            .params
                            .get(1)
                            .map(|(n, t, _)| format!("{n}: {}", ty_str(t)))
                            .unwrap_or_default();
                        out.push_str(&format!("- `set {prop}({param})`\n"));
                    } else if m.name.starts_with('$') {
                        continue;
                    } else {
                        out.push_str(&format!("- `{}`\n", fn_signature(m)));
                    }
                }
            }
            Item::Const(c) => {
                if c.name.starts_with('$') {
                    continue;
                }
                out.push_str(&format!(
                    "\n## `const {}: {}`\n\n{}",
                    c.name,
                    ty_str(&c.ty),
                    doc_for(&c.name)
                ));
            }
            Item::TypeAlias(a) => {
                out.push_str(&format!(
                    "\n## `type {} = {}`\n\n{}",
                    a.name,
                    ty_str(&a.ty),
                    doc_for(&a.name)
                ));
            }
            Item::Class(c) => {
                let mut head = String::new();
                if c.is_abstract {
                    head.push_str("abstract ");
                }
                if c.is_final {
                    head.push_str("final ");
                }
                if c.is_sealed {
                    head.push_str("sealed ");
                }
                head.push_str(&format!("class {}", c.name));
                if let Some((parent, _)) = &c.parent {
                    head.push_str(&format!(" extends {parent}"));
                }
                if !c.implements.is_empty() {
                    head.push_str(&format!(
                        " implements {}",
                        c.implements
                            .iter()
                            .map(|(n, _)| n.clone())
                            .collect::<Vec<_>>()
                            .join(", ")
                    ));
                }
                out.push_str(&format!("\n## `{head}`\n\n{}", doc_for(&c.name)));
                for field in &c.fields {
                    out.push_str(&format!(
                        "- `{} {}: {}`\n",
                        field.vis.keyword(),
                        field.name,
                        ty_str(&field.ty)
                    ));
                }
                for method in &c.methods {
                    let mut prefix = format!("{} ", method.vis.keyword());
                    if method.is_abstract {
                        prefix.push_str("abstract ");
                    }
                    if method.is_override {
                        prefix.push_str("override ");
                    }
                    if method.is_final {
                        prefix.push_str("final ");
                    }
                    let decl = &method.decl;
                    if let Some(prop) = decl.name.strip_prefix("$get$") {
                        out.push_str(&format!(
                            "- `{prefix}get {prop} -> {}`\n",
                            ty_str(&decl.ret)
                        ));
                    } else if let Some(prop) = decl.name.strip_prefix("$set$") {
                        let param = decl
                            .params
                            .get(1)
                            .map(|(n, t, _)| format!("{n}: {}", ty_str(t)))
                            .unwrap_or_default();
                        out.push_str(&format!("- `{prefix}set {prop}({param})`\n"));
                    } else if !decl.name.starts_with('$') {
                        out.push_str(&format!("- `{prefix}{}`\n", fn_signature(decl)));
                    }
                }
            }
            Item::Macro(m) => {
                out.push_str(&format!(
                    "\n## `macro {}({})`\n\n{}",
                    m.name,
                    m.params.join(", "),
                    doc_for(&m.name)
                ));
            }
            Item::Actor(a) => {
                out.push_str(&format!("\n## `actor {}`\n\n{}", a.name, doc_for(&a.name)));
                for (name, t, _) in &a.fields {
                    out.push_str(&format!("- `{name}: {}`\n", ty_str(t)));
                }
                for method in &a.methods {
                    if !method.name.starts_with('$') {
                        out.push_str(&format!("- `{}`\n", fn_signature(method)));
                    }
                }
            }
            Item::Import(_, _, _, _) => {}
        }
    }
    out
}

/// A package resolved from the local registry, with its entry point
/// and the verified hash of that entry file.
#[derive(Clone, Debug)]
pub struct ResolvedPackage {
    pub name: String,
    pub version: String,
    pub dir: std::path::PathBuf,
    pub entry: std::path::PathBuf,
    pub entry_hash: String,
    /// SHA-256 of the entry file.
    pub entry_sha256: String,
    /// Publishable files with verified hashes (empty for a legacy
    /// package without metadata).
    pub files: Vec<PackageFile>,
    /// Signer public key hex when the package is signed and the
    /// signature verified; `None` for an unsigned package.
    pub signer: Option<String>,
    /// Resolved from a local tree (workspace member / path
    /// dependency) rather than a registry or vendor directory.
    /// Local packages are never vendored and carry no signer.
    pub local: bool,
}

impl ResolvedPackage {
    /// SHA-256 over the canonical package payload (name, version,
    /// entry, entry hash, every file's SHA-256/size): one digest
    /// pinning the whole package, as recorded in yev.lock.
    pub fn package_digest(&self) -> String {
        let entry_rel = self
            .entry
            .strip_prefix(&self.dir)
            .map(|p| p.to_string_lossy().replace('\\', "/"))
            .unwrap_or_default();
        sha256_hex(&canonical_package_payload(
            &self.name,
            &self.version,
            &entry_rel,
            &self.entry_hash,
            &self.files,
        ))
    }
}

/// A directory is a vendor directory when `yevc vendor` marked it.
pub fn is_vendor_dir(dir: &std::path::Path) -> bool {
    dir.join(".yev-vendor.json").is_file()
}

/// Vendor directories to consult before any registry: $YEV_VENDOR,
/// then vendor-marked entries of `extra` (project/workspace vendor/).
pub fn vendor_candidates(extra: &[std::path::PathBuf]) -> Vec<std::path::PathBuf> {
    let mut out = Vec::new();
    if let Ok(vendor) = std::env::var("YEV_VENDOR") {
        if !vendor.is_empty() {
            out.push(std::path::PathBuf::from(vendor));
        }
    }
    for dir in extra {
        if is_vendor_dir(dir) && !out.contains(dir) {
            out.push(dir.clone());
        }
    }
    out
}

/// `YEV_OFFLINE=1`: never fetch from a network registry (vendor,
/// local registries and the verified HTTP cache still work).
pub fn offline_mode() -> bool {
    std::env::var("YEV_OFFLINE").is_ok_and(|v| matches!(v.trim(), "1" | "true" | "yes"))
}

/// Registry directories to search, in order: vendor directories,
/// then $YEV_REGISTRY when set (a local directory here; http(s)
/// URLs are handled by `resolve_package`) — an explicitly
/// configured registry is authoritative, project registries are
/// not consulted behind its back. Without $YEV_REGISTRY: each of
/// `extra` (e.g. `<project>/yev-registry`), then `./yev-registry`.
pub fn registry_candidates(extra: &[std::path::PathBuf]) -> Vec<std::path::PathBuf> {
    let mut out: Vec<std::path::PathBuf> = vendor_candidates(extra);
    if let Ok(reg) = std::env::var("YEV_REGISTRY") {
        let reg = reg.trim();
        if !reg.is_empty() && !reg.starts_with("http://") && !reg.starts_with("https://") {
            let reg = std::path::PathBuf::from(reg);
            if !out.contains(&reg) {
                out.push(reg);
            }
            return out;
        }
    }
    for dir in extra {
        if !out.contains(dir) {
            out.push(dir.clone());
        }
    }
    let fallback = std::path::PathBuf::from("yev-registry");
    if !out.contains(&fallback) {
        out.push(fallback);
    }
    out
}

/// Published (non-yanked) versions of `name` in one local registry
/// directory, sorted by semver precedence. Symlinked version
/// directories are not versions (see `resolve_in_registry`).
pub fn available_versions_in_registry(
    registry: &std::path::Path,
    name: &str,
) -> Result<Vec<String>, String> {
    if !valid_package_name(name) {
        return Err(format!("invalid package name `{name}`"));
    }
    let pkg_dir = registry.join(name);
    if std::fs::symlink_metadata(&pkg_dir)
        .map(|m| m.file_type().is_symlink())
        .unwrap_or(false)
    {
        return Err(format!(
            "package `{name}` in registry {} is a symlink; refusing to resolve through it",
            registry.display()
        ));
    }
    let yanked = yanked_versions(registry, name)?;
    let mut versions: Vec<String> = std::fs::read_dir(&pkg_dir)
        .map_err(|e| {
            format!(
                "package `{name}` not found in registry {}: {e}",
                registry.display()
            )
        })?
        .filter_map(|e| e.ok())
        .filter(|e| {
            e.file_type()
                .map(|t| t.is_dir() && !t.is_symlink())
                .unwrap_or(false)
        })
        .map(|e| e.file_name().to_string_lossy().to_string())
        .filter(|v| valid_version(v))
        .filter(|v| allow_yanked() || !yanked.iter().any(|y| y == v))
        .collect();
    versions.sort_by(|a, b| compare_versions(a, b));
    versions.dedup();
    Ok(versions)
}

fn version_key(v: &str) -> Vec<u64> {
    v.split(|c: char| !c.is_ascii_digit())
        .filter(|p| !p.is_empty())
        .map(|p| p.parse().unwrap_or(0))
        .collect()
}

/// Resolve one package inside one registry. `version` is a version
/// requirement when given (a bare `1.2.3` is exact; ranges pick the
/// highest satisfying published version); `None` picks the latest
/// stable version. Verifies yev-package.json (name/version/entry)
/// and the entry hash when metadata is present. Symlinked package
/// or version directories are refused: a registry entry must be a
/// real directory inside the registry, never a link out of it.
pub fn resolve_in_registry(
    registry: &std::path::Path,
    name: &str,
    version: Option<&str>,
) -> Result<ResolvedPackage, String> {
    if !valid_package_name(name) {
        return Err(format!("invalid package name `{name}`"));
    }
    // Operator blocklist (.registry/blocked.json): a blocked name
    // never resolves from this registry, whatever version or
    // channel was asked for. Vendor/cache directories carry no
    // .registry state, so already-downloaded packages are
    // unaffected (same rule as yanked versions below).
    if registry_is_blocked(registry, name)? {
        return Err(format!(
            "package `{name}` is blocked by registry policy in {}; \
             refusing to resolve it",
            registry.display()
        ));
    }
    let pkg_dir = registry.join(name);
    if std::fs::symlink_metadata(&pkg_dir)
        .map(|m| m.file_type().is_symlink())
        .unwrap_or(false)
    {
        return Err(format!(
            "package `{name}` in registry {} is a symlink; refusing to resolve through it",
            registry.display()
        ));
    }
    // Yanked versions (registry/.registry/yanked.json) are never
    // chosen by a range or as "latest" and an exact yanked version
    // is refused unless YEV_ALLOW_YANKED=1 (lockfile reproduction).
    // A cache/vendor directory has no .registry state, so
    // already-downloaded packages keep resolving offline after a yank.
    let yanked = yanked_versions(registry, name)?;
    let version = match version {
        Some(req) if requirement_dist_tag(req).is_some() => {
            let tag = requirement_dist_tag(req).unwrap();
            if tag == "latest" {
                let versions = available_versions_in_registry(registry, name)?;
                latest_version(&versions).cloned().ok_or_else(|| {
                    format!(
                        "package `{name}` has no published (non-yanked) versions in registry {}",
                        registry.display()
                    )
                })?
            } else {
                let channels = load_channels(registry)?;
                let picked = channels
                    .get(name)
                    .and_then(|m| m.get(tag))
                    .cloned()
                    .ok_or_else(|| {
                        format!(
                            "package `{name}` has no `{tag}` channel in registry {}",
                            registry.display()
                        )
                    })?;
                if yanked.iter().any(|y| y == &picked) && !allow_yanked() {
                    return Err(format!(
                        "package `{name}` {picked} (channel `{tag}`) is yanked in registry {}",
                        registry.display()
                    ));
                }
                picked
            }
        }
        Some(req) => match requirement_exact(req) {
            Some(exact) => {
                if !valid_version(&exact) {
                    return Err(format!("invalid version `{exact}` for package `{name}`"));
                }
                if yanked.iter().any(|y| y == &exact) && !allow_yanked() {
                    return Err(format!(
                        "package `{name}` {exact} is yanked in registry {}; \
                         refusing to resolve it (set YEV_ALLOW_YANKED=1 only to \
                         reproduce an existing lockfile)",
                        registry.display()
                    ));
                }
                exact
            }
            None => {
                parse_requirement(req).map_err(|e| format!("package `{name}`: {e}"))?;
                let versions = available_versions_in_registry(registry, name)?;
                best_satisfying(&versions, &[req]).cloned().ok_or_else(|| {
                    format!(
                        "no published version of `{name}` in registry {} satisfies \
                         requirement `{req}` (available: {})",
                        registry.display(),
                        if versions.is_empty() {
                            "none".to_string()
                        } else {
                            versions.join(", ")
                        }
                    )
                })?
            }
        },
        None => {
            let versions = available_versions_in_registry(registry, name)?;
            latest_version(&versions).cloned().ok_or_else(|| {
                format!(
                    "package `{name}` has no published (non-yanked) versions in registry {}",
                    registry.display()
                )
            })?
        }
    };
    let dir = pkg_dir.join(&version);
    if std::fs::symlink_metadata(&dir)
        .map(|m| m.file_type().is_symlink())
        .unwrap_or(false)
    {
        return Err(format!(
            "package `{name}` {version} in registry {} is a symlink;              refusing to resolve through it",
            registry.display()
        ));
    }
    if !dir.is_dir() {
        return Err(format!(
            "package `{name}` version {version} not found in registry {}",
            registry.display()
        ));
    }
    // Entry point + integrity from yev-package.json when present.
    // With metadata, the whole package is verified: entry hash,
    // every listed file's SHA-256 (exact set), signature when
    // present, and the consumer signature policy.
    let meta_path = dir.join("yev-package.json");
    let (entry_rel, expected_hash, verified_files, signer) = if meta_path.is_file() {
        let verified = verify_package_dir(&dir, Some(name), Some(&version))?;
        (
            verified.meta.entry.clone(),
            verified.meta.entry_hash.clone(),
            verified.files,
            verified.signer,
        )
    } else {
        // Legacy package without metadata: conventional entry points.
        let mut found = None;
        for candidate in ["src/lib.yev", "lib.yev", "src/main.yev"] {
            if dir.join(candidate).is_file() {
                found = Some(candidate.to_string());
                break;
            }
        }
        let entry = found.ok_or_else(|| {
            format!(
                "package `{name}` {version} has no yev-package.json and no src/lib.yev, lib.yev or src/main.yev"
            )
        })?;
        // A legacy package is unsigned by definition.
        signature_policy_check(None, &format!("`{name}` {version}"))?;
        (entry, None, Vec::new(), None)
    };
    // The entry must stay inside the package directory.
    let entry_path = std::path::Path::new(&entry_rel);
    if entry_path.is_absolute()
        || entry_path
            .components()
            .any(|c| matches!(c, std::path::Component::ParentDir))
    {
        return Err(format!(
            "package `{name}` {version} has an entry outside the package: `{entry_rel}`"
        ));
    }
    let entry = dir.join(entry_path);
    if std::fs::symlink_metadata(&entry)
        .map(|m| m.file_type().is_symlink())
        .unwrap_or(false)
    {
        return Err(format!(
            "package `{name}` {version} entry `{entry_rel}` is a symlink; refusing it"
        ));
    }
    let bytes = std::fs::read(&entry).map_err(|e| {
        format!(
            "package `{name}` {version} entry {} cannot be read: {e}",
            entry.display()
        )
    })?;
    if let (Ok(canon_dir), Ok(canon_entry)) = (dir.canonicalize(), entry.canonicalize()) {
        if !canon_entry.starts_with(&canon_dir) {
            return Err(format!(
                "package `{name}` {version} entry escapes the package directory"
            ));
        }
    }
    let entry_hash = fnv_hash(&bytes);
    if let Some(expected) = expected_hash {
        if expected != entry_hash {
            return Err(format!(
                "package `{name}` {version} failed its integrity check: entry hash {entry_hash} != published {expected} (registry copy is corrupted or was modified)"
            ));
        }
    }
    Ok(ResolvedPackage {
        name: name.to_string(),
        version,
        dir,
        entry,
        entry_sha256: sha256_hex(&bytes),
        entry_hash,
        files: verified_files,
        signer,
        local: false,
    })
}

/// Resolve a package from a local project directory (workspace
/// member or path dependency). The directory's own yev.toml is the
/// source of truth for name/version/entry; the entry must stay
/// inside the directory and may not be a symlink. Local packages
/// are unsigned by definition and are not subject to the registry
/// signature policy (they are the user's own tree).
pub fn resolve_local_package(
    dir: &std::path::Path,
    expected_name: &str,
) -> Result<ResolvedPackage, String> {
    let manifest = read_manifest(dir)?;
    if manifest.name != expected_name {
        return Err(format!(
            "local package at {} is named `{}`, expected `{expected_name}`",
            dir.display(),
            manifest.name
        ));
    }
    if !valid_package_name(&manifest.name) || !valid_version(&manifest.version) {
        return Err(format!(
            "local package `{}` at {} has invalid name/version `{} {}`",
            expected_name,
            dir.display(),
            manifest.name,
            manifest.version
        ));
    }
    let entry_path = std::path::Path::new(&manifest.entry);
    if entry_path.is_absolute()
        || entry_path
            .components()
            .any(|c| matches!(c, std::path::Component::ParentDir))
    {
        return Err(format!(
            "local package `{expected_name}` entry `{}` must be a relative path inside {}",
            manifest.entry,
            dir.display()
        ));
    }
    let entry = dir.join(entry_path);
    if std::fs::symlink_metadata(&entry)
        .map(|m| m.file_type().is_symlink())
        .unwrap_or(false)
    {
        return Err(format!(
            "local package `{expected_name}` entry `{}` is a symlink; refusing it",
            manifest.entry
        ));
    }
    let bytes = std::fs::read(&entry).map_err(|e| {
        format!(
            "local package `{expected_name}` entry {} cannot be read: {e}",
            entry.display()
        )
    })?;
    if let (Ok(canon_dir), Ok(canon_entry)) = (dir.canonicalize(), entry.canonicalize()) {
        if !canon_entry.starts_with(&canon_dir) {
            return Err(format!(
                "local package `{expected_name}` entry escapes {}",
                dir.display()
            ));
        }
    }
    let files = collect_package_files(dir, false)?;
    Ok(ResolvedPackage {
        name: manifest.name.clone(),
        version: manifest.version.clone(),
        dir: dir.to_path_buf(),
        entry,
        entry_sha256: sha256_hex(&bytes),
        entry_hash: fnv_hash(&bytes),
        files,
        signer: None,
        local: true,
    })
}

/// Published (non-yanked) versions of `name` from the configured
/// source: the vendor directory when the package is vendored, the
/// HTTP registry index when $YEV_REGISTRY is a URL (the verified
/// cache when offline), otherwise the union of local registries.
/// Sorted by semver precedence.
pub fn available_versions(name: &str, extra: &[std::path::PathBuf]) -> Result<Vec<String>, String> {
    if !valid_package_name(name) {
        return Err(format!("invalid package name `{name}`"));
    }
    for vendor in vendor_candidates(extra) {
        if vendor.join(name).is_dir() {
            return available_versions_in_registry(&vendor, name);
        }
    }
    if let Ok(reg) = std::env::var("YEV_REGISTRY") {
        let reg = reg.trim();
        if reg.starts_with("http://") || reg.starts_with("https://") {
            if offline_mode() {
                return available_versions_in_registry(&http_cache_root(reg), name).map_err(|e| {
                    format!("{e} (offline mode: only the verified cache is available)")
                });
            }
            return http_index_versions(reg, name);
        }
    }
    let candidates = registry_candidates(extra);
    let mut all: Vec<String> = Vec::new();
    let mut last_err = String::new();
    for registry in &candidates {
        match available_versions_in_registry(registry, name) {
            Ok(versions) => all.extend(versions),
            Err(e) => last_err = e,
        }
    }
    if all.is_empty() {
        return Err(format!(
            "{last_err} (searched: {}; set YEV_REGISTRY to your registry directory)",
            candidates
                .iter()
                .map(|p| p.display().to_string())
                .collect::<Vec<_>>()
                .join(", ")
        ));
    }
    all.sort_by(|a, b| compare_versions(a, b));
    all.dedup();
    Ok(all)
}

/// Resolve `import "pkg:name"`: `version` is a version requirement
/// when the importing project's yev.toml declares one (a bare
/// `1.2.3` is exact), otherwise the latest stable published
/// version. A vendored copy (project/workspace `vendor/` or
/// $YEV_VENDOR) wins over every registry and a vendored package
/// that fails verification fails resolution instead of falling
/// through to the network. When $YEV_REGISTRY is an http(s) URL the
/// package is fetched from that registry server (see the HTTP
/// registry section below), verified file by file against SHA-256
/// hashes, and cached locally; `YEV_OFFLINE=1` restricts that to
/// the verified cache.
pub fn resolve_package(
    name: &str,
    version: Option<&str>,
    extra: &[std::path::PathBuf],
) -> Result<ResolvedPackage, String> {
    if !valid_package_name(name) {
        return Err(format!("invalid package name `{name}`"));
    }
    if let Some(req) = version {
        if requirement_exact(req).is_none() && requirement_dist_tag(req).is_none() {
            parse_requirement(req).map_err(|e| format!("package `{name}`: {e}"))?;
        }
    }
    for vendor in vendor_candidates(extra) {
        if vendor.join(name).is_dir() {
            return resolve_in_registry(&vendor, name, version).map_err(|e| {
                format!(
                    "{e} (vendored copy in {}; not falling through to a registry)",
                    vendor.display()
                )
            });
        }
    }
    if let Ok(reg) = std::env::var("YEV_REGISTRY") {
        let reg = reg.trim();
        if reg.starts_with("http://") || reg.starts_with("https://") {
            return resolve_package_http(reg, name, version, &http_cache_root(reg));
        }
    }
    let candidates = registry_candidates(extra);
    let mut last_err = String::new();
    for registry in &candidates {
        match resolve_in_registry(registry, name, version) {
            Ok(pkg) => return Ok(pkg),
            Err(e) => {
                // A registry that has the package but fails to
                // resolve it (tampered, symlinked, yanked, no
                // satisfying version) is authoritative for that
                // package: never fall through to another registry
                // that might serve different bytes under the name.
                if std::fs::symlink_metadata(registry.join(name)).is_ok() {
                    return Err(e);
                }
                last_err = e;
            }
        }
    }
    Err(format!(
        "{last_err} (searched: {}; set YEV_REGISTRY to your registry directory)",
        candidates
            .iter()
            .map(|p| p.display().to_string())
            .collect::<Vec<_>>()
            .join(", ")
    ))
}

// ---------------------------------------------------------------------
// HTTP package registry (client)
//
// Setting YEV_REGISTRY to an http:// or https:// URL switches package
// resolution from a local directory to a registry server (the
// `yev-studio serve` command in studio/ is the reference HTTP server;
// `yevc registry serve` serves the same protocol over TLS, with the
// TLS and HTTP layers written in YEV itself, std/https.yev). Protocol:
//
//   GET {base}/packages/{name}
//       -> {"name": "...", "versions": ["1.0.0", ...],
//           "yanked": ["0.9.0", ...]}   (versions excludes yanked)
//   GET {base}/packages/{name}/{version}/yev-package.json
//       -> {"name": "...", "version": "...", "entry": "src/lib.yev",
//           "entry-hash": "<fnv, as published>",
//           "files": [{"path": "...", "sha256": "...", "size": N}, ...]}
//          plus "yanked":true on a yanked version; clients refuse
//          yanked versions unless YEV_ALLOW_YANKED=1
//   GET {base}/packages/{name}/{version}/files/{path}
//       -> raw file bytes (410 for a yanked version unless
//          ?allow-yanked=1, which the client sends only under
//          YEV_ALLOW_YANKED=1)
//   PUT {base}/packages/{name}/{version}   (https only)
//       Authorization: Bearer <token>; body is the package tar
//       (publishable files + signed yev-package.json). See the
//       public-registry section at the end of this file.
//   POST {base}/packages/{name}/{version}/yank | /unyank
//       Authorization: Bearer <token> (package owner only)
//
// Every downloaded file is verified against its SHA-256 from the
// metadata, and the entry file additionally against the publish-time
// FNV entry-hash (via resolve_in_registry on the cache). Verified
// packages are cached under $YEV_CACHE, else ~/.cache/yev, keyed by
// registry URL; a cache entry that still verifies against its stored
// metadata is reused without network access (published versions are
// immutable: the server refuses to republish a version). Set
// YEV_NO_CACHE=1 to force a fresh download.
//
// https:// fetches run through a helper program compiled from the
// YEV standard library (std/https.yev over std/tls.yev) and cached
// under the package cache; certificate verification is always on,
// against $YEV_REGISTRY_CA_FILE when set, else the system CA bundle.
// There is no skip-verify option. Signed packages are verified
// against the publisher's Ed25519 key before anything is cached, and
// YEV_REQUIRE_SIGNATURE / YEV_TRUSTED_PUBLIC_KEYS can refuse unsigned
// or untrusted packages; without that policy a malicious server can
// still serve a self-consistent unsigned (or self-signed) package.
// ---------------------------------------------------------------------

/// SHA-256 of `data`, lowercase hex. Implemented here because the
/// compiler is std-only (no external crates).
pub fn sha256_hex(data: &[u8]) -> String {
    hex_encode(&sha256_digest(data))
}

/// SHA-256 digest bytes (the hex form above wraps this).
fn sha256_digest(data: &[u8]) -> [u8; 32] {
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4,
        0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe,
        0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f,
        0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7,
        0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc,
        0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
        0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116,
        0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7,
        0xc67178f2,
    ];
    let mut h: [u32; 8] = [
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab,
        0x5be0cd19,
    ];
    let bit_len = (data.len() as u64).wrapping_mul(8);
    let mut msg = data.to_vec();
    msg.push(0x80);
    while msg.len() % 64 != 56 {
        msg.push(0);
    }
    msg.extend_from_slice(&bit_len.to_be_bytes());
    let (blocks, _) = msg.as_chunks::<64>();
    for chunk in blocks {
        let mut w = [0u32; 64];
        for i in 0..16 {
            w[i] = u32::from_be_bytes([
                chunk[i * 4],
                chunk[i * 4 + 1],
                chunk[i * 4 + 2],
                chunk[i * 4 + 3],
            ]);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16]
                .wrapping_add(s0)
                .wrapping_add(w[i - 7])
                .wrapping_add(s1);
        }
        let (mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh) =
            (h[0], h[1], h[2], h[3], h[4], h[5], h[6], h[7]);
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ ((!e) & g);
            let t1 = hh
                .wrapping_add(s1)
                .wrapping_add(ch)
                .wrapping_add(K[i])
                .wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);
            hh = g;
            g = f;
            f = e;
            e = d.wrapping_add(t1);
            d = c;
            c = b;
            b = a;
            a = t1.wrapping_add(t2);
        }
        for (slot, v) in h.iter_mut().zip([a, b, c, d, e, f, g, hh]) {
            *slot = slot.wrapping_add(v);
        }
    }
    let mut out = [0u8; 32];
    for (slot, value) in out.as_chunks_mut::<4>().0.iter_mut().zip(h) {
        slot.copy_from_slice(&value.to_be_bytes());
    }
    out
}

/// Minimal JSON value, enough for registry metadata.
#[derive(Debug, Clone, PartialEq)]
enum Json {
    Null,
    Bool(bool),
    Num(f64),
    Str(String),
    Arr(Vec<Json>),
    Obj(Vec<(String, Json)>),
}

impl Json {
    fn get(&self, key: &str) -> Option<&Json> {
        match self {
            Json::Obj(pairs) => pairs.iter().find(|(k, _)| k == key).map(|(_, v)| v),
            _ => None,
        }
    }
    fn as_str(&self) -> Option<&str> {
        match self {
            Json::Str(s) => Some(s),
            _ => None,
        }
    }
    fn as_arr(&self) -> Option<&[Json]> {
        match self {
            Json::Arr(a) => Some(a),
            _ => None,
        }
    }
    fn as_u64(&self) -> Option<u64> {
        match self {
            Json::Num(n) if *n >= 0.0 && n.fract() == 0.0 && *n <= u64::MAX as f64 => {
                Some(*n as u64)
            }
            _ => None,
        }
    }
}

fn parse_json(text: &str) -> Result<Json, String> {
    struct P<'a> {
        chars: std::iter::Peekable<std::str::Chars<'a>>,
    }
    impl P<'_> {
        fn ws(&mut self) {
            while matches!(self.chars.peek(), Some(c) if c.is_whitespace()) {
                self.chars.next();
            }
        }
        fn expect(&mut self, want: char) -> Result<(), String> {
            self.ws();
            match self.chars.next() {
                Some(c) if c == want => Ok(()),
                other => Err(format!("expected `{want}`, found {other:?}")),
            }
        }
        fn value(&mut self, depth: usize) -> Result<Json, String> {
            if depth > 64 {
                return Err("JSON nesting too deep".into());
            }
            self.ws();
            match self.chars.peek() {
                Some('{') => {
                    self.chars.next();
                    let mut pairs = Vec::new();
                    self.ws();
                    if self.chars.peek() == Some(&'}') {
                        self.chars.next();
                        return Ok(Json::Obj(pairs));
                    }
                    loop {
                        let key = match self.value(depth + 1)? {
                            Json::Str(s) => s,
                            _ => return Err("object key is not a string".into()),
                        };
                        self.expect(':')?;
                        let val = self.value(depth + 1)?;
                        pairs.push((key, val));
                        self.ws();
                        match self.chars.next() {
                            Some(',') => continue,
                            Some('}') => break,
                            other => return Err(format!("expected `,` or `}}`, found {other:?}")),
                        }
                    }
                    Ok(Json::Obj(pairs))
                }
                Some('[') => {
                    self.chars.next();
                    let mut items = Vec::new();
                    self.ws();
                    if self.chars.peek() == Some(&']') {
                        self.chars.next();
                        return Ok(Json::Arr(items));
                    }
                    loop {
                        items.push(self.value(depth + 1)?);
                        self.ws();
                        match self.chars.next() {
                            Some(',') => continue,
                            Some(']') => break,
                            other => return Err(format!("expected `,` or `]`, found {other:?}")),
                        }
                    }
                    Ok(Json::Arr(items))
                }
                Some('"') => Ok(Json::Str(self.string()?)),
                Some('t') => self.literal("true", Json::Bool(true)),
                Some('f') => self.literal("false", Json::Bool(false)),
                Some('n') => self.literal("null", Json::Null),
                Some(_) => self.number(),
                None => Err("unexpected end of JSON".into()),
            }
        }
        fn literal(&mut self, word: &str, val: Json) -> Result<Json, String> {
            for want in word.chars() {
                if self.chars.next() != Some(want) {
                    return Err(format!("invalid JSON literal, expected `{word}`"));
                }
            }
            Ok(val)
        }
        fn number(&mut self) -> Result<Json, String> {
            let mut text = String::new();
            while matches!(self.chars.peek(), Some(c) if c.is_ascii_digit() || matches!(c, '-' | '+' | '.' | 'e' | 'E'))
            {
                text.push(self.chars.next().unwrap());
            }
            text.parse::<f64>()
                .map(Json::Num)
                .map_err(|_| format!("invalid JSON number `{text}`"))
        }
        fn hex4(&mut self) -> Result<u32, String> {
            let mut code = 0u32;
            for _ in 0..4 {
                let c = self.chars.next().ok_or("truncated \\u escape")?;
                code = code * 16 + c.to_digit(16).ok_or("invalid \\u escape")?;
            }
            Ok(code)
        }
        fn string(&mut self) -> Result<String, String> {
            self.expect('"')?;
            let mut out = String::new();
            loop {
                match self.chars.next() {
                    None => return Err("unterminated JSON string".into()),
                    Some('"') => return Ok(out),
                    Some('\\') => match self.chars.next() {
                        Some('"') => out.push('"'),
                        Some('\\') => out.push('\\'),
                        Some('/') => out.push('/'),
                        Some('n') => out.push('\n'),
                        Some('t') => out.push('\t'),
                        Some('r') => out.push('\r'),
                        Some('b') => out.push('\u{08}'),
                        Some('f') => out.push('\u{0c}'),
                        Some('u') => {
                            let code = self.hex4()?;
                            if (0xD800..0xDC00).contains(&code) {
                                // High surrogate: a low one must follow.
                                if self.chars.next() == Some('\\') && self.chars.next() == Some('u')
                                {
                                    let low = self.hex4()?;
                                    let combined = 0x10000
                                        + ((code - 0xD800) << 10)
                                        + low.wrapping_sub(0xDC00);
                                    out.push(char::from_u32(combined).unwrap_or('\u{FFFD}'));
                                } else {
                                    return Err("unpaired surrogate in JSON string".into());
                                }
                            } else {
                                out.push(char::from_u32(code).unwrap_or('\u{FFFD}'));
                            }
                        }
                        other => return Err(format!("invalid JSON escape {other:?}")),
                    },
                    Some(c) => out.push(c),
                }
            }
        }
    }
    let mut p = P {
        chars: text.chars().peekable(),
    };
    let value = p.value(0)?;
    p.ws();
    if p.chars.next().is_some() {
        return Err("trailing characters after JSON value".into());
    }
    Ok(value)
}

struct HttpBase {
    /// True for https:// (TLS via the YEV std/https.yev helper),
    /// false for plain http://.
    https: bool,
    /// `host` or `host:port` or `[ipv6]:port`, for DNS + Host header.
    authority: String,
    /// Path prefix without trailing slash ("" or "/registry").
    prefix: String,
    /// The URL as given, for error messages.
    display: String,
}

fn parse_http_base(url: &str) -> Result<HttpBase, String> {
    let (https, rest) = if let Some(rest) = url.strip_prefix("https://") {
        (true, rest)
    } else if let Some(rest) = url.strip_prefix("http://") {
        (false, rest)
    } else {
        return Err(format!(
            "registry URL `{url}` must start with http:// or https://"
        ));
    };
    if rest.contains(['?', '#']) {
        return Err(format!(
            "registry URL `{url}` must not contain a query or fragment"
        ));
    }
    let (authority, prefix) = match rest.find('/') {
        Some(i) => (&rest[..i], rest[i..].trim_end_matches('/')),
        None => (rest, ""),
    };
    if authority.is_empty() || authority.contains('@') {
        return Err(format!("registry URL `{url}` has no valid host"));
    }
    // Validate host[:port] (IPv6 in brackets).
    let port_part = if let Some(close) = authority.find(']') {
        if !authority.starts_with('[') {
            return Err(format!("registry URL `{url}` has a malformed host"));
        }
        authority[close + 1..].strip_prefix(':')
    } else {
        authority.rsplit_once(':').map(|(_, p)| p)
    };
    if let Some(port) = port_part {
        if port.parse::<u16>().is_err() {
            return Err(format!("registry URL `{url}` has an invalid port"));
        }
    }
    Ok(HttpBase {
        https,
        authority: authority.to_string(),
        prefix: prefix.to_string(),
        display: url.trim_end_matches('/').to_string(),
    })
}

/// Percent-encode one URL path segment (unreserved chars stay).
fn url_encode_segment(segment: &str) -> String {
    let mut out = String::new();
    for b in segment.bytes() {
        match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'.' | b'_' | b'~' => {
                out.push(b as char)
            }
            _ => out.push_str(&format!("%{b:02X}")),
        }
    }
    out
}

/// Percent-encode a package-relative file path, segment by segment.
fn url_encode_path(path: &str) -> String {
    path.split('/')
        .map(url_encode_segment)
        .collect::<Vec<_>>()
        .join("/")
}

const HTTP_MAX_BODY: usize = 32 * 1024 * 1024;
const HTTP_MAX_HEADER: usize = 64 * 1024;

/// One HTTP/1.1 GET. Follows up to 3 redirects (https redirects
/// must stay https: a downgrade to http is refused). Returns the
/// body on 200; any other status is an error quoting the body.
fn http_get(base: &HttpBase, path: &str) -> Result<Vec<u8>, String> {
    use std::io::{Read, Write};
    let mut authority = base.authority.clone();
    let mut request_path = format!("{}{path}", base.prefix);
    for _redirect in 0..=3 {
        if base.https {
            let raw = https_fetch_raw(base, &authority, &request_path)?;
            let (status, location, body) = parse_raw_http_response(&raw, base, path)?;
            if matches!(status, 301 | 302 | 307 | 308) {
                let Some(loc) = location else {
                    return Err(format!(
                        "registry {} replied {status} without a Location header",
                        base.display
                    ));
                };
                if let Some(rest) = loc.strip_prefix("https://") {
                    let (auth, p) = match rest.find('/') {
                        Some(i) => (&rest[..i], &rest[i..]),
                        None => (rest, "/"),
                    };
                    authority = auth.to_string();
                    request_path = p.to_string();
                } else if loc.starts_with('/') {
                    request_path = loc;
                } else if loc.starts_with("http://") {
                    return Err(format!(
                        "registry {} tried to redirect https to plain http (`{loc}`); refusing the downgrade",
                        base.display
                    ));
                } else {
                    return Err(format!(
                        "registry {} sent an unsupported redirect to `{loc}`",
                        base.display
                    ));
                }
                continue;
            }
            if status != 200 {
                let snippet: String = String::from_utf8_lossy(&body).chars().take(200).collect();
                return Err(format!(
                    "registry {} replied {status} for {path}: {}",
                    base.display,
                    snippet.trim()
                ));
            }
            return Ok(body);
        }
        let addr = {
            use std::net::ToSocketAddrs;
            let with_port = if authority.starts_with('[') {
                if authority.contains("]:") {
                    authority.clone()
                } else {
                    format!("{authority}:80")
                }
            } else if authority.contains(':') {
                authority.clone()
            } else {
                format!("{authority}:80")
            };
            with_port
                .to_socket_addrs()
                .map_err(|e| format!("cannot resolve registry host `{authority}`: {e}"))?
                .next()
                .ok_or_else(|| format!("cannot resolve registry host `{authority}`"))?
        };
        let mut stream =
            std::net::TcpStream::connect_timeout(&addr, std::time::Duration::from_secs(5))
                .map_err(|e| {
                    format!("cannot connect to registry {} ({addr}): {e}", base.display)
                })?;
        let _ = stream.set_read_timeout(Some(std::time::Duration::from_secs(15)));
        let _ = stream.set_write_timeout(Some(std::time::Duration::from_secs(15)));
        let request = format!(
            "GET {request_path} HTTP/1.1\r\nHost: {authority}\r\n\
             User-Agent: yevc\r\nAccept: application/json, */*\r\nAccept-Encoding: gzip, deflate\r\nConnection: close\r\n\r\n"
        );
        stream
            .write_all(request.as_bytes())
            .map_err(|e| format!("cannot send request to registry {}: {e}", base.display))?;
        // Read the header block first (bounded), keeping any body
        // bytes that arrived with it.
        let mut buf: Vec<u8> = Vec::new();
        let mut chunk = [0u8; 8192];
        let header_end = loop {
            if let Some(pos) = find_subslice(&buf, b"\r\n\r\n") {
                break pos + 4;
            }
            if buf.len() > HTTP_MAX_HEADER {
                return Err(format!(
                    "registry {} sent an oversized response header",
                    base.display
                ));
            }
            let n = stream
                .read(&mut chunk)
                .map_err(|e| format!("cannot read from registry {}: {e}", base.display))?;
            if n == 0 {
                return Err(format!(
                    "registry {} closed the connection without a response",
                    base.display
                ));
            }
            buf.extend_from_slice(&chunk[..n]);
        };
        let header_text = String::from_utf8_lossy(&buf[..header_end]).to_string();
        let mut lines = header_text.lines();
        let status_line = lines.next().unwrap_or("");
        let status: u16 = status_line
            .split_whitespace()
            .nth(1)
            .and_then(|s| s.parse().ok())
            .ok_or_else(|| {
                format!(
                    "registry {} sent a malformed status line `{status_line}`",
                    base.display
                )
            })?;
        let mut content_length: Option<usize> = None;
        let mut chunked = false;
        let mut location: Option<String> = None;
        let mut content_encoding = String::new();
        for line in lines {
            if let Some((key, value)) = line.split_once(':') {
                let value = value.trim();
                match key.trim().to_ascii_lowercase().as_str() {
                    "content-length" => content_length = value.parse().ok(),
                    "transfer-encoding" => chunked = value.to_ascii_lowercase().contains("chunked"),
                    "location" => location = Some(value.to_string()),
                    "content-encoding" => content_encoding = value.to_string(),
                    _ => {}
                }
            }
        }
        if matches!(status, 301 | 302 | 307 | 308) {
            let Some(loc) = location else {
                return Err(format!(
                    "registry {} replied {status} without a Location header",
                    base.display
                ));
            };
            if let Some(rest) = loc.strip_prefix("http://") {
                let (auth, p) = match rest.find('/') {
                    Some(i) => (&rest[..i], &rest[i..]),
                    None => (rest, "/"),
                };
                authority = auth.to_string();
                request_path = p.to_string();
            } else if loc.starts_with('/') {
                request_path = loc;
            } else {
                return Err(format!(
                    "registry {} sent an unsupported redirect to `{loc}`",
                    base.display
                ));
            }
            continue;
        }
        let mut body: Vec<u8> = buf.split_off(header_end);
        if chunked {
            // Read to EOF (Connection: close), then de-chunk.
            loop {
                let n = stream
                    .read(&mut chunk)
                    .map_err(|e| format!("cannot read from registry {}: {e}", base.display))?;
                if n == 0 {
                    break;
                }
                body.extend_from_slice(&chunk[..n]);
                if body.len() > HTTP_MAX_BODY + HTTP_MAX_HEADER {
                    return Err(format!(
                        "registry {} sent a response over the {} MiB limit",
                        base.display,
                        HTTP_MAX_BODY / (1024 * 1024)
                    ));
                }
            }
            body = decode_chunked(&body).ok_or_else(|| {
                format!("registry {} sent a malformed chunked body", base.display)
            })?;
        } else if let Some(len) = content_length {
            if len > HTTP_MAX_BODY {
                return Err(format!(
                    "registry {} sent a response over the {} MiB limit",
                    base.display,
                    HTTP_MAX_BODY / (1024 * 1024)
                ));
            }
            while body.len() < len {
                let n = stream
                    .read(&mut chunk)
                    .map_err(|e| format!("cannot read from registry {}: {e}", base.display))?;
                if n == 0 {
                    break;
                }
                body.extend_from_slice(&chunk[..n]);
            }
            if body.len() < len {
                return Err(format!(
                    "registry {} closed early: got {} of {len} bytes",
                    base.display,
                    body.len()
                ));
            }
            body.truncate(len);
        } else {
            loop {
                let n = stream
                    .read(&mut chunk)
                    .map_err(|e| format!("cannot read from registry {}: {e}", base.display))?;
                if n == 0 {
                    break;
                }
                body.extend_from_slice(&chunk[..n]);
                if body.len() > HTTP_MAX_BODY {
                    return Err(format!(
                        "registry {} sent a response over the {} MiB limit",
                        base.display,
                        HTTP_MAX_BODY / (1024 * 1024)
                    ));
                }
            }
        }
        if !content_encoding.is_empty() {
            body =
                decode_content_encoding(&content_encoding, &body, HTTP_MAX_BODY).map_err(|e| {
                    format!("registry {} sent a bad compressed body: {e}", base.display)
                })?;
        }
        if status != 200 {
            let snippet: String = String::from_utf8_lossy(&body).chars().take(200).collect();
            return Err(format!(
                "registry {} replied {status} for {path}: {}",
                base.display,
                snippet.trim()
            ));
        }
        return Ok(body);
    }
    Err(format!(
        "registry {} redirected too many times for {path}",
        base.display
    ))
}

fn find_subslice(haystack: &[u8], needle: &[u8]) -> Option<usize> {
    haystack.windows(needle.len()).position(|w| w == needle)
}

fn decode_chunked(data: &[u8]) -> Option<Vec<u8>> {
    parse_chunked_body(data, HTTP_MAX_BODY)
        .ok()
        .map(|(body, _)| body)
}

// --- Content coding: gzip / deflate (closure batch 9) -------------
//
// The registry speaks HTTP content coding both ways, with no
// external crate: a DEFLATE (RFC 1951) inflater (stored, fixed
// and dynamic Huffman blocks) and a fixed-Huffman LZ77
// compressor, wrapped as gzip (RFC 1952, multi-member on
// decode, CRC-32 + ISIZE verified) and zlib (RFC 1950,
// Adler-32 verified). Every decode is output-capped by the
// caller, so a zip bomb is refused at the cap, not after
// expanding. `deflate` on the wire is the zlib form (RFC 9110);
// a bare raw-DEFLATE body is also accepted on decode, as some
// peers send that despite the RFC.

fn crc32_ieee(data: &[u8]) -> u32 {
    let mut crc: u32 = 0xffff_ffff;
    for &byte in data {
        crc ^= byte as u32;
        for _ in 0..8 {
            let mask = (crc & 1).wrapping_neg();
            crc = (crc >> 1) ^ (0xedb8_8320 & mask);
        }
    }
    !crc
}

fn adler32(data: &[u8]) -> u32 {
    let mut a: u32 = 1;
    let mut b: u32 = 0;
    for chunk in data.chunks(5552) {
        for &byte in chunk {
            a += byte as u32;
            b += a;
        }
        a %= 65521;
        b %= 65521;
    }
    (b << 16) | a
}

struct DeflateBits<'a> {
    data: &'a [u8],
    pos: usize, // bit position
}

impl DeflateBits<'_> {
    fn bit(&mut self) -> Result<u32, String> {
        let byte = *self
            .data
            .get(self.pos / 8)
            .ok_or("deflate stream is truncated")?;
        let value = (byte >> (self.pos % 8)) & 1;
        self.pos += 1;
        Ok(value as u32)
    }
    fn bits(&mut self, count: u32) -> Result<u32, String> {
        let mut value = 0u32;
        for i in 0..count {
            value |= self.bit()? << i;
        }
        Ok(value)
    }
    fn align_byte(&mut self) {
        self.pos = self.pos.div_ceil(8) * 8;
    }
}

/// Canonical Huffman decoder (the puff.c algorithm): counts
/// per code length plus symbols sorted by (length, symbol).
struct Huffman {
    counts: [u16; 16],
    symbols: Vec<u16>,
}

impl Huffman {
    fn new(lengths: &[u8]) -> Result<Huffman, String> {
        let mut counts = [0u16; 16];
        for &len in lengths {
            if len > 15 {
                return Err("deflate code length over 15".into());
            }
            counts[len as usize] += 1;
        }
        counts[0] = 0;
        // Over-subscription / incompleteness check, allowing
        // the single-code and empty alphabets DEFLATE permits.
        let mut left: i32 = 1;
        for count in counts.iter().skip(1) {
            left <<= 1;
            left -= *count as i32;
            if left < 0 {
                return Err("deflate Huffman code is over-subscribed".into());
            }
        }
        let total: usize = counts.iter().map(|c| *c as usize).sum();
        if left > 0 && total > 1 {
            return Err("deflate Huffman code is incomplete".into());
        }
        let mut offsets = [0usize; 16];
        for len in 1..15 {
            offsets[len + 1] = offsets[len] + counts[len] as usize;
        }
        let mut symbols = vec![0u16; total];
        for (symbol, &len) in lengths.iter().enumerate() {
            if len != 0 {
                symbols[offsets[len as usize]] = symbol as u16;
                offsets[len as usize] += 1;
            }
        }
        Ok(Huffman { counts, symbols })
    }
    fn decode(&self, bits: &mut DeflateBits) -> Result<u16, String> {
        let mut code: i32 = 0;
        let mut first: i32 = 0;
        let mut index: i32 = 0;
        for len in 1..16 {
            code |= bits.bit()? as i32;
            let count = self.counts[len] as i32;
            if code - first < count {
                return Ok(self.symbols[(index + (code - first)) as usize]);
            }
            index += count;
            first = (first + count) << 1;
            code <<= 1;
        }
        Err("deflate stream has an invalid Huffman code".into())
    }
}

const DEFLATE_LENGTH_BASE: [usize; 29] = [
    3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131,
    163, 195, 227, 258,
];
const DEFLATE_LENGTH_EXTRA: [u32; 29] = [
    0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0,
];
const DEFLATE_DIST_BASE: [usize; 30] = [
    1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537,
    2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577,
];
const DEFLATE_DIST_EXTRA: [u32; 30] = [
    0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13,
    13,
];

/// Inflate one raw DEFLATE stream. Returns the bytes and how
/// many input bytes the stream consumed (rounded up to a byte
/// boundary, where a gzip/zlib trailer begins).
fn inflate_raw(data: &[u8], max_out: usize) -> Result<(Vec<u8>, usize), String> {
    let mut bits = DeflateBits { data, pos: 0 };
    let mut out: Vec<u8> = Vec::new();
    loop {
        let final_block = bits.bits(1)? == 1;
        match bits.bits(2)? {
            0 => {
                bits.align_byte();
                let start = bits.pos / 8;
                let header = data
                    .get(start..start + 4)
                    .ok_or("deflate stored block is truncated")?;
                let len = u16::from_le_bytes([header[0], header[1]]) as usize;
                let nlen = u16::from_le_bytes([header[2], header[3]]);
                if len as u16 != !nlen {
                    return Err("deflate stored block length check failed".into());
                }
                let body = data
                    .get(start + 4..start + 4 + len)
                    .ok_or("deflate stored block is truncated")?;
                if out.len() + len > max_out {
                    return Err("decompressed body is over the size limit".into());
                }
                out.extend_from_slice(body);
                bits.pos = (start + 4 + len) * 8;
            }
            block_type @ (1 | 2) => {
                let (lit, dist) = if block_type == 1 {
                    let mut lit_lengths = [0u8; 288];
                    lit_lengths[..144].fill(8);
                    lit_lengths[144..256].fill(9);
                    lit_lengths[256..280].fill(7);
                    lit_lengths[280..].fill(8);
                    (Huffman::new(&lit_lengths)?, Huffman::new(&[5u8; 32])?)
                } else {
                    let hlit = bits.bits(5)? as usize + 257;
                    let hdist = bits.bits(5)? as usize + 1;
                    let hclen = bits.bits(4)? as usize + 4;
                    if hlit > 288 || hdist > 32 {
                        return Err("deflate dynamic header is out of range".into());
                    }
                    const ORDER: [usize; 19] = [
                        16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15,
                    ];
                    let mut code_lengths = [0u8; 19];
                    for &slot in &ORDER[..hclen] {
                        code_lengths[slot] = bits.bits(3)? as u8;
                    }
                    let code_code = Huffman::new(&code_lengths)?;
                    let mut lengths = vec![0u8; hlit + hdist];
                    let mut i = 0;
                    while i < lengths.len() {
                        let symbol = code_code.decode(&mut bits)?;
                        match symbol {
                            0..=15 => {
                                lengths[i] = symbol as u8;
                                i += 1;
                            }
                            16 => {
                                if i == 0 {
                                    return Err("deflate repeat with no previous length".into());
                                }
                                let previous = lengths[i - 1];
                                let repeat = 3 + bits.bits(2)? as usize;
                                if i + repeat > lengths.len() {
                                    return Err("deflate length repeat overruns".into());
                                }
                                lengths[i..i + repeat].fill(previous);
                                i += repeat;
                            }
                            17 => {
                                let repeat = 3 + bits.bits(3)? as usize;
                                if i + repeat > lengths.len() {
                                    return Err("deflate length repeat overruns".into());
                                }
                                i += repeat;
                            }
                            18 => {
                                let repeat = 11 + bits.bits(7)? as usize;
                                if i + repeat > lengths.len() {
                                    return Err("deflate length repeat overruns".into());
                                }
                                i += repeat;
                            }
                            _ => return Err("deflate length symbol out of range".into()),
                        }
                    }
                    if lengths[256] == 0 {
                        return Err("deflate stream has no end-of-block code".into());
                    }
                    (
                        Huffman::new(&lengths[..hlit])?,
                        Huffman::new(&lengths[hlit..])?,
                    )
                };
                loop {
                    let symbol = lit.decode(&mut bits)?;
                    match symbol {
                        0..=255 => {
                            if out.len() + 1 > max_out {
                                return Err("decompressed body is over the size limit".into());
                            }
                            out.push(symbol as u8);
                        }
                        256 => break,
                        257..=285 => {
                            let slot = (symbol - 257) as usize;
                            let length = DEFLATE_LENGTH_BASE[slot]
                                + bits.bits(DEFLATE_LENGTH_EXTRA[slot])? as usize;
                            let dist_symbol = dist.decode(&mut bits)? as usize;
                            if dist_symbol >= 30 {
                                return Err("deflate distance symbol out of range".into());
                            }
                            let distance = DEFLATE_DIST_BASE[dist_symbol]
                                + bits.bits(DEFLATE_DIST_EXTRA[dist_symbol])? as usize;
                            if distance > out.len() {
                                return Err("deflate distance reaches before the output".into());
                            }
                            if out.len() + length > max_out {
                                return Err("decompressed body is over the size limit".into());
                            }
                            let start = out.len() - distance;
                            for offset in 0..length {
                                let byte = out[start + offset];
                                out.push(byte);
                            }
                        }
                        _ => return Err("deflate literal/length symbol out of range".into()),
                    }
                }
            }
            _ => return Err("deflate block type 3 is reserved".into()),
        }
        if final_block {
            break;
        }
    }
    Ok((out, bits.pos.div_ceil(8)))
}

fn gzip_decompress(data: &[u8], max_out: usize) -> Result<Vec<u8>, String> {
    let mut out: Vec<u8> = Vec::new();
    let mut rest = data;
    if rest.is_empty() {
        return Err("gzip body is empty".into());
    }
    while !rest.is_empty() {
        if rest.len() < 18 || rest[0] != 0x1f || rest[1] != 0x8b || rest[2] != 8 {
            return Err("gzip body has a bad header".into());
        }
        let flags = rest[3];
        if flags & 0xe0 != 0 {
            return Err("gzip body sets reserved flag bits".into());
        }
        let mut pos = 10usize;
        if flags & 0x04 != 0 {
            // FEXTRA
            let extra = rest
                .get(pos..pos + 2)
                .ok_or("gzip extra field is truncated")?;
            pos += 2 + u16::from_le_bytes([extra[0], extra[1]]) as usize;
        }
        for flag in [0x08u8, 0x10] {
            // FNAME, FCOMMENT: NUL-terminated.
            if flags & flag != 0 {
                let end = rest[pos..]
                    .iter()
                    .position(|b| *b == 0)
                    .ok_or("gzip name/comment is truncated")?;
                pos += end + 1;
            }
        }
        if flags & 0x02 != 0 {
            pos += 2; // FHCRC (not verified, as in most readers)
        }
        if pos > rest.len() {
            return Err("gzip header is truncated".into());
        }
        let (member, consumed) = inflate_raw(&rest[pos..], max_out - out.len())?;
        let trailer = rest
            .get(pos + consumed..pos + consumed + 8)
            .ok_or("gzip trailer is truncated")?;
        let crc = u32::from_le_bytes(trailer[..4].try_into().unwrap());
        let isize = u32::from_le_bytes(trailer[4..].try_into().unwrap());
        if crc != crc32_ieee(&member) || isize != member.len() as u32 {
            return Err("gzip CRC-32 / size check failed".into());
        }
        out.extend_from_slice(&member);
        rest = &rest[pos + consumed + 8..];
    }
    Ok(out)
}

fn zlib_decompress(data: &[u8], max_out: usize) -> Result<Vec<u8>, String> {
    if data.len() < 6 {
        return Err("zlib body is truncated".into());
    }
    let (cmf, flg) = (data[0] as u32, data[1] as u32);
    if (cmf * 256 + flg) % 31 != 0 || cmf & 0x0f != 8 || cmf >> 4 > 7 {
        return Err("zlib body has a bad header".into());
    }
    if flg & 0x20 != 0 {
        return Err("zlib preset dictionaries are not supported".into());
    }
    let (out, consumed) = inflate_raw(&data[2..], max_out)?;
    let trailer = data
        .get(2 + consumed..2 + consumed + 4)
        .ok_or("zlib Adler-32 trailer is truncated")?;
    if u32::from_be_bytes(trailer.try_into().unwrap()) != adler32(&out) {
        return Err("zlib Adler-32 check failed".into());
    }
    if 2 + consumed + 4 != data.len() {
        return Err("zlib body has trailing bytes".into());
    }
    Ok(out)
}

/// Decode one `Content-Encoding` value (a comma list, applied
/// in order, so decoded in reverse). Unknown codings are an
/// error naming the coding, never a silent pass-through.
fn decode_content_encoding(encoding: &str, body: &[u8], max_out: usize) -> Result<Vec<u8>, String> {
    let mut current = body.to_vec();
    let codings: Vec<String> = encoding
        .split(',')
        .map(|c| c.trim().to_ascii_lowercase())
        .filter(|c| !c.is_empty())
        .collect();
    for coding in codings.iter().rev() {
        current = match coding.as_str() {
            "identity" => current,
            "gzip" | "x-gzip" => gzip_decompress(&current, max_out)?,
            "deflate" => match zlib_decompress(&current, max_out) {
                Ok(out) => out,
                Err(zlib_error) => inflate_raw(&current, max_out)
                    .map(|(out, _)| out)
                    .map_err(|_| zlib_error)?,
            },
            other => {
                return Err(format!(
                    "unsupported Content-Encoding `{other}` (gzip, deflate)"
                ))
            }
        };
    }
    Ok(current)
}

struct DeflateWriter {
    bytes: Vec<u8>,
    bit_buffer: u32,
    bit_count: u32,
}

impl DeflateWriter {
    fn new() -> DeflateWriter {
        DeflateWriter {
            bytes: Vec::new(),
            bit_buffer: 0,
            bit_count: 0,
        }
    }
    fn bits(&mut self, value: u32, count: u32) {
        self.bit_buffer |= value << self.bit_count;
        self.bit_count += count;
        while self.bit_count >= 8 {
            self.bytes.push((self.bit_buffer & 0xff) as u8);
            self.bit_buffer >>= 8;
            self.bit_count -= 8;
        }
    }
    /// Huffman codes are packed most-significant-bit first,
    /// unlike every other DEFLATE field.
    fn code(&mut self, code: u32, count: u32) {
        let reversed = code.reverse_bits() >> (32 - count);
        self.bits(reversed, count);
    }
    fn finish(mut self) -> Vec<u8> {
        if self.bit_count > 0 {
            self.bytes.push((self.bit_buffer & 0xff) as u8);
        }
        self.bytes
    }
}

fn deflate_fixed_literal(writer: &mut DeflateWriter, symbol: u16) {
    match symbol {
        0..=143 => writer.code(0x30 + symbol as u32, 8),
        144..=255 => writer.code(0x190 + (symbol as u32 - 144), 9),
        256..=279 => writer.code(symbol as u32 - 256, 7),
        _ => writer.code(0xc0 + (symbol as u32 - 280), 8),
    }
}

/// Compress as one fixed-Huffman DEFLATE block: greedy LZ77
/// over hash chains of 3-byte sequences (32 KiB window,
/// matches 3..=258). Not optimal parsing, but real
/// compression: repetitive registry JSON/text shrinks well
/// past half, and the caller only sends it when it is
/// actually smaller than the identity body.
fn deflate_compress(data: &[u8]) -> Vec<u8> {
    let mut writer = DeflateWriter::new();
    writer.bits(1, 1); // BFINAL
    writer.bits(1, 2); // BTYPE = fixed Huffman
    const HASH_BITS: u32 = 15;
    let hash = |at: usize| -> usize {
        let value = (data[at] as u32) << 16 | (data[at + 1] as u32) << 8 | data[at + 2] as u32;
        ((value.wrapping_mul(0x9e37_79b1)) >> (32 - HASH_BITS)) as usize
    };
    let mut head = vec![usize::MAX; 1 << HASH_BITS];
    let mut prev = vec![usize::MAX; data.len()];
    let mut pos = 0usize;
    while pos < data.len() {
        let mut best_len = 0usize;
        let mut best_dist = 0usize;
        if pos + 3 <= data.len() {
            let mut candidate = head[hash(pos)];
            let mut tries = 0;
            while candidate != usize::MAX && pos - candidate <= 32768 && tries < 32 {
                let max_len = (data.len() - pos).min(258);
                let mut len = 0;
                while len < max_len && data[candidate + len] == data[pos + len] {
                    len += 1;
                }
                if len >= 3 && len > best_len {
                    best_len = len;
                    best_dist = pos - candidate;
                    if len >= max_len {
                        break;
                    }
                }
                candidate = prev[candidate];
                tries += 1;
            }
        }
        if best_len >= 3 {
            // Length symbol: largest base not over the length
            // (258 is symbol 285 with no extra bits).
            let mut slot = 28usize;
            while slot > 0 && DEFLATE_LENGTH_BASE[slot] > best_len {
                slot -= 1;
            }
            deflate_fixed_literal(&mut writer, 257 + slot as u16);
            let extra = DEFLATE_LENGTH_EXTRA[slot];
            if extra > 0 {
                writer.bits((best_len - DEFLATE_LENGTH_BASE[slot]) as u32, extra);
            }
            let mut dist_slot = 29usize;
            while dist_slot > 0 && DEFLATE_DIST_BASE[dist_slot] > best_dist {
                dist_slot -= 1;
            }
            writer.code(dist_slot as u32, 5);
            let dist_extra = DEFLATE_DIST_EXTRA[dist_slot];
            if dist_extra > 0 {
                writer.bits(
                    (best_dist - DEFLATE_DIST_BASE[dist_slot]) as u32,
                    dist_extra,
                );
            }
            // Index the positions this match skips over, so
            // later matches can start inside it.
            let end = pos + best_len;
            while pos < end {
                if pos + 3 <= data.len() {
                    let slot = hash(pos);
                    prev[pos] = head[slot];
                    head[slot] = pos;
                }
                pos += 1;
            }
        } else {
            deflate_fixed_literal(&mut writer, data[pos] as u16);
            if pos + 3 <= data.len() {
                let slot = hash(pos);
                prev[pos] = head[slot];
                head[slot] = pos;
            }
            pos += 1;
        }
    }
    deflate_fixed_literal(&mut writer, 256);
    writer.finish()
}

fn gzip_compress(data: &[u8]) -> Vec<u8> {
    let mut out = vec![0x1f, 0x8b, 8, 0, 0, 0, 0, 0, 0, 255];
    out.extend_from_slice(&deflate_compress(data));
    out.extend_from_slice(&crc32_ieee(data).to_le_bytes());
    out.extend_from_slice(&(data.len() as u32).to_le_bytes());
    out
}

fn zlib_compress(data: &[u8]) -> Vec<u8> {
    let mut out = vec![0x78, 0x9c];
    out.extend_from_slice(&deflate_compress(data));
    out.extend_from_slice(&adler32(data).to_be_bytes());
    out
}

/// Parse a chunked transfer body (RFC 9112 section 7.1):
/// chunk extensions and trailers accepted, bare-LF lines
/// tolerated as elsewhere in this codebase, decoded size
/// capped. Returns the body and the encoded bytes consumed,
/// so pipelined data after the body stays identifiable.
fn parse_chunked_body(data: &[u8], max_out: usize) -> Result<(Vec<u8>, usize), String> {
    let mut out: Vec<u8> = Vec::new();
    let mut pos = 0usize;
    loop {
        let line_end = data[pos..]
            .iter()
            .position(|b| *b == b'\n')
            .map(|offset| pos + offset)
            .ok_or("chunked body is incomplete")?;
        let mut line = &data[pos..line_end];
        if line.last() == Some(&b'\r') {
            line = &line[..line.len() - 1];
        }
        let size_text =
            std::str::from_utf8(line).map_err(|_| "chunk size line is not ASCII".to_string())?;
        let size = usize::from_str_radix(size_text.split(';').next().unwrap_or("").trim(), 16)
            .map_err(|_| format!("malformed chunk size `{size_text}`"))?;
        pos = line_end + 1;
        if size == 0 {
            // Trailer section: header lines up to a blank line.
            loop {
                let end = data[pos..]
                    .iter()
                    .position(|b| *b == b'\n')
                    .map(|offset| pos + offset)
                    .ok_or("chunked trailers are incomplete")?;
                let mut trailer = &data[pos..end];
                if trailer.last() == Some(&b'\r') {
                    trailer = &trailer[..trailer.len() - 1];
                }
                pos = end + 1;
                if trailer.is_empty() {
                    return Ok((out, pos));
                }
                if !trailer.contains(&b':') || pos > data.len() {
                    return Err("malformed chunk trailer line".into());
                }
            }
        }
        if out.len() + size > max_out {
            return Err("chunked body is over the size limit".into());
        }
        let chunk = data
            .get(pos..pos + size)
            .ok_or("chunked body is incomplete")?;
        out.extend_from_slice(chunk);
        pos += size;
        // CRLF (or bare LF) after the chunk data.
        match data.get(pos) {
            Some(b'\r') if data.get(pos + 1) == Some(&b'\n') => pos += 2,
            Some(b'\n') => pos += 1,
            _ => return Err("missing CRLF after chunk".into()),
        }
    }
}

/// Where downloaded packages are cached for one registry URL:
/// $YEV_CACHE, else ~/.cache/yev/http-registry, else the temp dir;
/// a per-registry subdirectory keeps registries apart. The returned
/// directory has the local-registry layout (`<name>/<version>/...`),
/// so resolve_in_registry can verify and use it unchanged.
fn http_cache_root(base_url: &str) -> std::path::PathBuf {
    let root = if let Ok(dir) = std::env::var("YEV_CACHE") {
        if !dir.is_empty() {
            std::path::PathBuf::from(dir)
        } else {
            default_cache_root()
        }
    } else {
        default_cache_root()
    };
    root.join(fnv_hash(base_url.trim_end_matches('/').as_bytes()))
}

fn default_cache_root() -> std::path::PathBuf {
    if let Ok(home) = std::env::var("HOME") {
        if !home.is_empty() {
            return std::path::PathBuf::from(home).join(".cache/yev/http-registry");
        }
    }
    std::env::temp_dir().join("yev-http-registry")
}

/// A package-relative path from registry metadata must stay inside
/// the package: relative, no `..`, no empty or `.` segments, no
/// backslashes, no NUL, bounded length and depth.
fn safe_package_path(path: &str) -> bool {
    !path.is_empty()
        && path.len() <= 512
        && !path.starts_with('/')
        && !path.contains('\\')
        && !path.chars().any(|c| c.is_control())
        && path.split('/').count() <= 32
        && path
            .split('/')
            .all(|seg| !seg.is_empty() && seg != "." && seg != "..")
}

struct RemoteFile {
    path: String,
    sha256: String,
    size: u64,
}

struct RemoteMeta {
    /// The metadata JSON exactly as served (stored in the cache so
    /// resolve_in_registry can check the entry-hash offline).
    raw: String,
    files: Vec<RemoteFile>,
}

fn parse_remote_meta(
    text: &str,
    name: &str,
    version: &str,
    base: &HttpBase,
) -> Result<RemoteMeta, String> {
    let json = parse_json(text).map_err(|e| {
        format!(
            "registry {} sent invalid metadata for `{name}` {version}: {e}",
            base.display
        )
    })?;
    let field = |key: &str| -> Result<&str, String> {
        json.get(key).and_then(Json::as_str).ok_or_else(|| {
            format!(
                "registry {} metadata for `{name}` {version} has no \"{key}\" string",
                base.display
            )
        })
    };
    if field("name")? != name || field("version")? != version {
        return Err(format!(
            "registry {} metadata mismatch: asked for `{name}` {version}, got `{}` {}",
            base.display,
            field("name")?,
            field("version")?
        ));
    }
    if matches!(json.get("yanked"), Some(Json::Bool(true))) && !allow_yanked() {
        return Err(format!(
            "package `{name}` {version} is yanked in registry {}; \
             refusing to download it (set YEV_ALLOW_YANKED=1 only to \
             reproduce an existing lockfile)",
            base.display
        ));
    }
    let entry = field("entry")?.to_string();
    if !safe_package_path(&entry) {
        return Err(format!(
            "registry {} metadata for `{name}` {version} has an unsafe entry `{entry}`",
            base.display
        ));
    }
    // entry-hash is required: it is the publish-time fingerprint the
    // local resolver checks even when the cache is used offline.
    let _ = field("entry-hash")?;
    let files_json = json.get("files").and_then(Json::as_arr).ok_or_else(|| {
        format!(
            "registry {} metadata for `{name}` {version} has no \"files\" list; \
             refusing to download without per-file SHA-256 hashes",
            base.display
        )
    })?;
    if files_json.is_empty() || files_json.len() > 4096 {
        return Err(format!(
            "registry {} metadata for `{name}` {version} lists {} files (expected 1..=4096)",
            base.display,
            files_json.len()
        ));
    }
    let mut files = Vec::new();
    let mut total: u64 = 0;
    for f in files_json {
        let path = f.get("path").and_then(Json::as_str).ok_or_else(|| {
            format!(
                "registry {} metadata for `{name}` {version} has a file without a path",
                base.display
            )
        })?;
        let sha256 = f.get("sha256").and_then(Json::as_str).ok_or_else(|| {
            format!(
                "registry {} metadata for `{name}` {version} file `{path}` has no sha256",
                base.display
            )
        })?;
        let size = f.get("size").and_then(Json::as_u64).ok_or_else(|| {
            format!(
                "registry {} metadata for `{name}` {version} file `{path}` has no size",
                base.display
            )
        })?;
        if !safe_package_path(path) {
            return Err(format!(
                "registry {} metadata for `{name}` {version} has an unsafe file path `{path}`",
                base.display
            ));
        }
        if sha256.len() != 64 || !sha256.chars().all(|c| c.is_ascii_hexdigit()) {
            return Err(format!(
                "registry {} metadata for `{name}` {version} file `{path}` has a malformed sha256",
                base.display
            ));
        }
        if files.iter().any(|seen: &RemoteFile| seen.path == path) {
            return Err(format!(
                "registry {} metadata for `{name}` {version} lists `{path}` twice",
                base.display
            ));
        }
        total = total.saturating_add(size);
        if total > HTTP_MAX_BODY as u64 {
            return Err(format!(
                "package `{name}` {version} is over the {} MiB download limit",
                HTTP_MAX_BODY / (1024 * 1024)
            ));
        }
        files.push(RemoteFile {
            path: path.to_string(),
            sha256: sha256.to_ascii_lowercase(),
            size,
        });
    }
    if !files.iter().any(|f| f.path == entry) {
        return Err(format!(
            "registry {} metadata for `{name}` {version} does not list its entry `{entry}` in files",
            base.display
        ));
    }
    // Signature over the served metadata, verified before any file
    // is downloaded; policy (require/trusted keys) applies here too,
    // so a refused package never reaches the cache.
    let meta = parse_package_meta(text).map_err(|e| {
        format!(
            "registry {} sent invalid metadata for `{name}` {version}: {e}",
            base.display
        )
    })?;
    let signer = match &meta.signature {
        Some(sig) => {
            let package_files: Vec<PackageFile> = files
                .iter()
                .map(|f| PackageFile {
                    path: f.path.clone(),
                    sha256: f.sha256.clone(),
                    size: f.size,
                })
                .collect();
            Some(verify_package_signature(
                name,
                version,
                &entry,
                field("entry-hash")?,
                &package_files,
                sig,
            )?)
        }
        None => None,
    };
    signature_policy_check(signer.as_deref(), &format!("`{name}` {version}"))?;
    Ok(RemoteMeta {
        raw: text.to_string(),
        files,
    })
}

/// A cached package is reusable when its stored metadata parses and
/// every listed file still matches its SHA-256 on disk.
fn cache_is_valid(
    cache_root: &std::path::Path,
    name: &str,
    version: &str,
    base: &HttpBase,
) -> bool {
    let dir = cache_root.join(name).join(version);
    let Ok(text) = std::fs::read_to_string(dir.join("yev-package.json")) else {
        return false;
    };
    let Ok(meta) = parse_remote_meta(&text, name, version, base) else {
        return false;
    };
    meta.files.iter().all(|f| {
        let path = dir.join(&f.path);
        // A symlink in the cache must not redirect reads outside it.
        match std::fs::symlink_metadata(&path) {
            Ok(m) if m.file_type().is_symlink() => return false,
            Ok(_) => {}
            Err(_) => return false,
        }
        match std::fs::read(&path) {
            Ok(bytes) => bytes.len() as u64 == f.size && sha256_hex(&bytes) == f.sha256,
            Err(_) => false,
        }
    })
}

/// Warn (stderr) about advisories embedded in a registry index
/// (stage-3 route/field, spec 15.3: warn about
/// known-vulnerable packages). Both advisory shapes are read:
/// stage-7 `version` and stage-3 `versions` list.
fn warn_index_advisories(json: &Json, name: &str) {
    if let Some(advisories) = json.get("advisories").and_then(Json::as_arr) {
        for advisory in advisories {
            let id = advisory.get("id").and_then(Json::as_str).unwrap_or("");
            let severity = advisory
                .get("severity")
                .and_then(Json::as_str)
                .unwrap_or("");
            let summary = advisory.get("summary").and_then(Json::as_str).unwrap_or("");
            let versions = advisory
                .get("versions")
                .and_then(Json::as_arr)
                .map(|items| {
                    items
                        .iter()
                        .filter_map(|v| v.as_str())
                        .collect::<Vec<_>>()
                        .join(", ")
                })
                .filter(|v| !v.is_empty())
                .or_else(|| {
                    advisory
                        .get("version")
                        .and_then(Json::as_str)
                        .map(str::to_string)
                })
                .unwrap_or_default();
            if versions.is_empty() {
                eprintln!("warning: advisory {id} ({severity}) for `{name}`: {summary}");
            } else {
                eprintln!("warning: advisory {id} ({severity}) for `{name}` {versions}: {summary}");
            }
        }
    }
}

/// Published (non-yanked) versions from an HTTP registry index.
fn http_index_versions(base_url: &str, name: &str) -> Result<Vec<String>, String> {
    let base = parse_http_base(base_url)?;
    let body = http_get(&base, &format!("/packages/{}", url_encode_segment(name)))?;
    let text = String::from_utf8(body).map_err(|_| {
        format!(
            "registry {} sent a non-UTF-8 index for `{name}`",
            base.display
        )
    })?;
    let json = parse_json(&text).map_err(|e| {
        format!(
            "registry {} sent an invalid index for `{name}`: {e}",
            base.display
        )
    })?;
    warn_index_advisories(&json, name);
    let yanked: Vec<String> = json
        .get("yanked")
        .and_then(Json::as_arr)
        .map(|items| {
            items
                .iter()
                .filter_map(|v| v.as_str().map(str::to_string))
                .collect()
        })
        .unwrap_or_default();
    let mut versions: Vec<String> = json
        .get("versions")
        .and_then(Json::as_arr)
        .ok_or_else(|| {
            format!(
                "registry {} index for `{name}` has no \"versions\" list",
                base.display
            )
        })?
        .iter()
        .filter_map(|v| v.as_str().map(str::to_string))
        .filter(|v| valid_version(v))
        .filter(|v| allow_yanked() || !yanked.iter().any(|y| y == v))
        .collect();
    versions.sort_by(|a, b| compare_versions(a, b));
    versions.dedup();
    Ok(versions)
}

fn resolve_package_http(
    base_url: &str,
    name: &str,
    version: Option<&str>,
    cache_root: &std::path::Path,
) -> Result<ResolvedPackage, String> {
    if !valid_package_name(name) {
        return Err(format!("invalid package name `{name}`"));
    }
    let base = parse_http_base(base_url)?;
    // Exact requirements resolve directly; ranges and "latest" pick
    // from the index (or, offline, from the verified cache).
    let version = match version.and_then(requirement_exact) {
        Some(exact) => {
            if !valid_version(&exact) {
                return Err(format!("invalid version `{exact}` for package `{name}`"));
            }
            exact
        }
        None => {
            let versions = if offline_mode() {
                available_versions_in_registry(cache_root, name).map_err(|e| {
                    format!(
                        "{e} (offline mode: `{name}` is not in the verified cache; \
                         vendor it with `yevc vendor` or unset YEV_OFFLINE)"
                    )
                })?
            } else {
                http_index_versions(base_url, name)?
            };
            let picked = match version {
                Some(req) if requirement_dist_tag(req) == Some("latest") => {
                    latest_version(&versions).cloned().ok_or_else(|| {
                        format!(
                            "package `{name}` has no published versions in registry {}",
                            base.display
                        )
                    })?
                }
                Some(req) if requirement_dist_tag(req).is_some() => {
                    let tag = requirement_dist_tag(req).unwrap();
                    if offline_mode() {
                        return Err(format!(
                            "package `{name}` channel `{tag}` cannot be resolved offline; vendor it with `yevc vendor` or unset YEV_OFFLINE"
                        ));
                    }
                    let body = http_get(
                        &base,
                        &format!("/packages/{}/channels", url_encode_segment(name)),
                    )?;
                    let text = String::from_utf8(body).map_err(|_| {
                        format!("registry {} sent non-UTF-8 channel data", base.display)
                    })?;
                    let json = parse_json(&text).map_err(|e| {
                        format!("registry {} sent invalid channel data: {e}", base.display)
                    })?;
                    let picked = json
                        .get("channels")
                        .and_then(|c| c.get(tag))
                        .and_then(|v| v.as_str())
                        .map(|v| v.to_string())
                        .ok_or_else(|| {
                            format!(
                                "package `{name}` has no `{tag}` channel in registry {}",
                                base.display
                            )
                        })?;
                    // A channel yanked after it was set must not
                    // resolve fresh (the index list above already
                    // excludes yanked versions; lockfile
                    // reproduction sets YEV_ALLOW_YANKED=1).
                    if !versions.iter().any(|v| v == &picked) && !allow_yanked() {
                        return Err(format!(
                            "package `{name}` {picked} (channel `{tag}`) is yanked \
                             or not published in registry {}",
                            base.display
                        ));
                    }
                    picked
                }
                Some(req) => best_satisfying(&versions, &[req]).cloned().ok_or_else(|| {
                    format!(
                        "no published version of `{name}` in registry {} satisfies \
                         requirement `{req}` (available: {})",
                        base.display,
                        if versions.is_empty() {
                            "none".to_string()
                        } else {
                            versions.join(", ")
                        }
                    )
                })?,
                None => latest_version(&versions).cloned().ok_or_else(|| {
                    format!(
                        "package `{name}` has no published versions in registry {}",
                        base.display
                    )
                })?,
            };
            picked
        }
    };
    if offline_mode() {
        // Cache only: a verified cache entry resolves, anything
        // else is an offline error rather than a network fetch.
        if cache_is_valid(cache_root, name, &version, &base) {
            return resolve_in_registry(cache_root, name, Some(&version));
        }
        return Err(format!(
            "package `{name}` {version} is not in the verified cache and \
             YEV_OFFLINE=1 forbids fetching it from {}; vendor it with \
             `yevc vendor` or unset YEV_OFFLINE",
            base.display
        ));
    }
    let no_cache = std::env::var("YEV_NO_CACHE").is_ok_and(|v| !v.is_empty() && v != "0");
    if !no_cache && cache_is_valid(cache_root, name, &version, &base) {
        return resolve_in_registry(cache_root, name, Some(&version));
    }
    let meta_path = format!(
        "/packages/{}/{}/yev-package.json",
        url_encode_segment(name),
        url_encode_segment(&version)
    );
    let meta_body = http_get(&base, &meta_path)?;
    let meta_text = String::from_utf8(meta_body).map_err(|_| {
        format!(
            "registry {} sent non-UTF-8 metadata for `{name}` {version}",
            base.display
        )
    })?;
    let meta = parse_remote_meta(&meta_text, name, &version, &base)?;
    // Download into a staging directory beside the cache slot, verify
    // every file, then rename into place: a failed or tampered
    // download never leaves a half package in the cache.
    let pkg_cache_dir = cache_root.join(name);
    std::fs::create_dir_all(&pkg_cache_dir).map_err(|e| {
        format!(
            "cannot create package cache {}: {e}",
            pkg_cache_dir.display()
        )
    })?;
    let staging = pkg_cache_dir.join(format!(".staging-{version}-{}", std::process::id()));
    let download = (|| -> Result<(), String> {
        if staging.exists() {
            std::fs::remove_dir_all(&staging)
                .map_err(|e| format!("cannot clear cache staging {}: {e}", staging.display()))?;
        }
        std::fs::create_dir_all(&staging)
            .map_err(|e| format!("cannot create cache staging {}: {e}", staging.display()))?;
        for file in &meta.files {
            let path = format!(
                "/packages/{}/{}/files/{}{}",
                url_encode_segment(name),
                url_encode_segment(&version),
                url_encode_path(&file.path),
                if allow_yanked() {
                    "?allow-yanked=1"
                } else {
                    ""
                }
            );
            let bytes = http_get(&base, &path)?;
            if bytes.len() as u64 != file.size || sha256_hex(&bytes) != file.sha256 {
                return Err(format!(
                    "package `{name}` {version} file `{}` failed its SHA-256 integrity check \
                     (registry copy is corrupted or was modified); not caching it",
                    file.path
                ));
            }
            let dest = staging.join(&file.path);
            if let Some(parent) = dest.parent() {
                std::fs::create_dir_all(parent)
                    .map_err(|e| format!("cannot create {}: {e}", parent.display()))?;
            }
            std::fs::write(&dest, &bytes)
                .map_err(|e| format!("cannot write {}: {e}", dest.display()))?;
        }
        std::fs::write(staging.join("yev-package.json"), &meta.raw)
            .map_err(|e| format!("cannot write cached metadata: {e}"))?;
        let dest = pkg_cache_dir.join(&version);
        if dest.exists() {
            std::fs::remove_dir_all(&dest)
                .map_err(|e| format!("cannot replace cached package {}: {e}", dest.display()))?;
        }
        std::fs::rename(&staging, &dest)
            .map_err(|e| format!("cannot move package into cache {}: {e}", dest.display()))?;
        Ok(())
    })();
    if let Err(e) = download {
        let _ = std::fs::remove_dir_all(&staging);
        return Err(e);
    }
    resolve_in_registry(cache_root, name, Some(&version))
}

#[cfg(test)]
mod http_registry_tests {
    use super::*;
    use std::io::{Read, Write};
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::Arc;

    #[test]
    fn sha256_known_vectors() {
        assert_eq!(
            sha256_hex(b""),
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        );
        assert_eq!(
            sha256_hex(b"abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
        // 56-byte message: padding spills into a second block.
        assert_eq!(
            sha256_hex(b"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq"),
            "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1"
        );
        assert_eq!(
            sha256_hex(&vec![b'a'; 1_000_000]),
            "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0"
        );
    }

    #[test]
    fn json_parser_roundtrip_and_errors() {
        let v = parse_json(r#"{"a":[1,2.5,"x\né","😀",true,null],"b":{"c":"d"}}"#).unwrap();
        assert_eq!(v.get("b").unwrap().get("c").unwrap().as_str(), Some("d"));
        let a = v.get("a").unwrap().as_arr().unwrap();
        assert_eq!(a[0].as_u64(), Some(1));
        assert_eq!(a[2].as_str(), Some("x\né"));
        assert_eq!(a[3].as_str(), Some("😀"));
        assert!(parse_json("{").is_err());
        assert!(parse_json("[1,]").is_err());
        assert!(parse_json("{} extra").is_err());
        assert!(parse_json(&"[".repeat(200)).is_err());
    }

    #[test]
    fn http_base_parsing() {
        let b = parse_http_base("http://127.0.0.1:7878/").unwrap();
        assert_eq!(b.authority, "127.0.0.1:7878");
        assert_eq!(b.prefix, "");
        let b = parse_http_base("http://localhost/registry/").unwrap();
        assert_eq!(b.prefix, "/registry");
        let b = parse_http_base("http://[::1]:9000/reg").unwrap();
        assert_eq!(b.authority, "[::1]:9000");
        let b = parse_http_base("https://example.com:8443/reg").unwrap();
        assert!(b.https);
        assert_eq!(b.authority, "example.com:8443");
        assert_eq!(b.prefix, "/reg");
        assert!(!parse_http_base("http://example.com").unwrap().https);
        assert!(parse_http_base("ftp://example.com").is_err());
        assert_eq!(
            split_authority("example.com", 443).unwrap(),
            ("example.com".to_string(), 443)
        );
        assert_eq!(
            split_authority("127.0.0.1:8443", 443).unwrap(),
            ("127.0.0.1".to_string(), 8443)
        );
        assert_eq!(
            split_authority("[::1]:8443", 443).unwrap(),
            ("::1".to_string(), 8443)
        );
        assert!(parse_http_base("http://host:99999").is_err());
        assert!(parse_http_base("http://user@host").is_err());
        assert!(parse_http_base("http://host/?x=1").is_err());
        assert_eq!(url_encode_segment("1.0.0+build"), "1.0.0%2Bbuild");
        assert_eq!(url_encode_path("src/a b.yev"), "src/a%20b.yev");
        assert!(safe_package_path("src/lib.yev"));
        assert!(!safe_package_path("../evil"));
        assert!(!safe_package_path("/etc/passwd"));
        assert!(!safe_package_path("a//b"));
        assert!(!safe_package_path("a\\b"));
    }

    /// A real HTTP/1.1 server on an ephemeral port for tests.
    /// `handler` maps a request path to a full raw response.
    struct TestServer {
        base: String,
        stop: Arc<AtomicBool>,
        addr: std::net::SocketAddr,
    }

    impl TestServer {
        fn start<F>(handler: F) -> TestServer
        where
            F: Fn(&str) -> Vec<u8> + Send + Sync + 'static,
        {
            let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
            let addr = listener.local_addr().unwrap();
            let stop = Arc::new(AtomicBool::new(false));
            let stop_thread = stop.clone();
            let handler = Arc::new(handler);
            std::thread::spawn(move || {
                for stream in listener.incoming() {
                    if stop_thread.load(Ordering::SeqCst) {
                        break;
                    }
                    let Ok(mut stream) = stream else { continue };
                    let handler = handler.clone();
                    std::thread::spawn(move || {
                        let mut buf = Vec::new();
                        let mut chunk = [0u8; 4096];
                        loop {
                            match stream.read(&mut chunk) {
                                Ok(0) => break,
                                Ok(n) => {
                                    buf.extend_from_slice(&chunk[..n]);
                                    if find_subslice(&buf, b"\r\n\r\n").is_some() {
                                        break;
                                    }
                                }
                                Err(_) => return,
                            }
                        }
                        let text = String::from_utf8_lossy(&buf);
                        let path = text
                            .lines()
                            .next()
                            .and_then(|l| l.split_whitespace().nth(1))
                            .unwrap_or("/")
                            .to_string();
                        let _ = stream.write_all(&handler(&path));
                        let _ = stream.flush();
                    });
                }
            });
            TestServer {
                base: format!("http://{addr}"),
                stop,
                addr,
            }
        }

        fn shutdown(&self) {
            self.stop.store(true, Ordering::SeqCst);
            let _ = std::net::TcpStream::connect(self.addr);
        }
    }

    fn response(status: &str, content_type: &str, body: &[u8]) -> Vec<u8> {
        let mut out = format!(
            "HTTP/1.1 {status}\r\nContent-Type: {content_type}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
            body.len()
        )
        .into_bytes();
        out.extend_from_slice(body);
        out
    }

    fn temp_cache(tag: &str) -> std::path::PathBuf {
        let dir = std::env::temp_dir().join(format!(
            "yev-tools-test-{tag}-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    const LIB_SRC: &str =
        "import \"helper.yev\";\nfn quad(n: Int) -> Int { return triple(n) + n; }\n";
    const HELPER_SRC: &str = "fn triple(n: Int) -> Int { return n * 3; }\n";

    fn meta_json(lib: &str, helper: &str) -> String {
        format!(
            "{{\"name\":\"mathx\",\"version\":\"1.2.0\",\"entry\":\"src/lib.yev\",\
             \"entry-hash\":\"{}\",\"files\":[\
             {{\"path\":\"src/lib.yev\",\"sha256\":\"{}\",\"size\":{}}},\
             {{\"path\":\"src/helper.yev\",\"sha256\":\"{}\",\"size\":{}}}]}}",
            fnv_hash(lib.as_bytes()),
            sha256_hex(lib.as_bytes()),
            lib.len(),
            sha256_hex(helper.as_bytes()),
            helper.len()
        )
    }

    fn package_server(lib: &'static str, helper: &'static str) -> TestServer {
        TestServer::start(move |path| match path {
            "/packages/mathx" => response(
                "200 OK",
                "application/json",
                br#"{"name":"mathx","versions":["0.9.0","1.2.0"]}"#,
            ),
            "/packages/mathx/1.2.0/yev-package.json" => response(
                "200 OK",
                "application/json",
                meta_json(lib, helper).as_bytes(),
            ),
            "/packages/mathx/1.2.0/files/src/lib.yev" => {
                response("200 OK", "text/plain", lib.as_bytes())
            }
            "/packages/mathx/1.2.0/files/src/helper.yev" => {
                response("200 OK", "text/plain", helper.as_bytes())
            }
            _ => response(
                "404 Not Found",
                "application/json",
                br#"{"error":"not found"}"#,
            ),
        })
    }

    #[test]
    fn http_resolve_downloads_verifies_and_caches() {
        let server = package_server(LIB_SRC, HELPER_SRC);
        let cache = temp_cache("resolve");
        // No version: highest from the index (1.2.0) is chosen.
        let pkg = resolve_package_http(&server.base, "mathx", None, &cache).unwrap();
        assert_eq!(pkg.version, "1.2.0");
        assert_eq!(pkg.entry_hash, fnv_hash(LIB_SRC.as_bytes()));
        assert_eq!(
            std::fs::read_to_string(pkg.dir.join("src/helper.yev")).unwrap(),
            HELPER_SRC
        );
        // With the server down, the verified cache resolves offline.
        server.shutdown();
        let pkg2 = resolve_package_http(&server.base, "mathx", Some("1.2.0"), &cache).unwrap();
        assert_eq!(pkg2.entry, pkg.entry);
        // A corrupted cache file is detected and (server down) the
        // re-download fails instead of serving corrupt code.
        std::fs::write(
            pkg.dir.join("src/helper.yev"),
            "fn triple(n: Int) -> Int { return 0; }",
        )
        .unwrap();
        let err = resolve_package_http(&server.base, "mathx", Some("1.2.0"), &cache).unwrap_err();
        // The exact transport error depends on shutdown timing
        // (refused vs reset); what matters is the download fails
        // instead of serving the corrupted cache.
        assert!(
            err.contains("cannot connect") || err.contains("cannot read"),
            "unexpected error: {err}"
        );
        let _ = std::fs::remove_dir_all(&cache);
    }

    #[test]
    fn http_resolve_rejects_tampered_file() {
        // Metadata hashes are for the real sources, but the server
        // serves a modified helper: SHA-256 must catch it and nothing
        // may land in the cache.
        let server = TestServer::start(|path| match path {
            "/packages/mathx/1.2.0/yev-package.json" => response(
                "200 OK",
                "application/json",
                meta_json(LIB_SRC, HELPER_SRC).as_bytes(),
            ),
            "/packages/mathx/1.2.0/files/src/lib.yev" => {
                response("200 OK", "text/plain", LIB_SRC.as_bytes())
            }
            "/packages/mathx/1.2.0/files/src/helper.yev" => response(
                "200 OK",
                "text/plain",
                b"fn triple(n: Int) -> Int { return 999; }\n",
            ),
            _ => response("404 Not Found", "application/json", b"{}"),
        });
        let cache = temp_cache("tamper");
        let err = resolve_package_http(&server.base, "mathx", Some("1.2.0"), &cache).unwrap_err();
        assert!(err.contains("SHA-256"), "unexpected error: {err}");
        assert!(!cache.join("mathx/1.2.0").exists());
        server.shutdown();
        let _ = std::fs::remove_dir_all(&cache);
    }

    #[test]
    fn http_resolve_rejects_unsafe_metadata() {
        let evil_meta = format!(
            "{{\"name\":\"mathx\",\"version\":\"1.2.0\",\"entry\":\"src/lib.yev\",\
             \"entry-hash\":\"{}\",\"files\":[{{\"path\":\"../evil.yev\",\
             \"sha256\":\"{}\",\"size\":3}}]}}",
            fnv_hash(LIB_SRC.as_bytes()),
            sha256_hex(b"bad")
        );
        let server = TestServer::start(move |path| match path {
            "/packages/mathx/1.2.0/yev-package.json" => {
                response("200 OK", "application/json", evil_meta.as_bytes())
            }
            _ => response("404 Not Found", "application/json", b"{}"),
        });
        let cache = temp_cache("evil");
        let err = resolve_package_http(&server.base, "mathx", Some("1.2.0"), &cache).unwrap_err();
        assert!(err.contains("unsafe"), "unexpected error: {err}");
        server.shutdown();
        let _ = std::fs::remove_dir_all(&cache);
    }

    #[test]
    fn http_client_chunked_redirect_and_errors() {
        let server = TestServer::start(|path| {
            match path {
            "/old" => b"HTTP/1.1 302 Found\r\nLocation: /new\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".to_vec(),
            "/new" => {
                // Chunked body, split awkwardly.
                let mut out = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n".to_vec();
                out.extend_from_slice(b"5\r\nhello\r\n6\r\n world\r\n0\r\n\r\n");
                out
            }
            _ => response("404 Not Found", "text/plain", b"nope"),
        }
        });
        let base = parse_http_base(&server.base).unwrap();
        assert_eq!(http_get(&base, "/old").unwrap(), b"hello world");
        let err = http_get(&base, "/missing").unwrap_err();
        assert!(
            err.contains("404") && err.contains("nope"),
            "unexpected: {err}"
        );
        server.shutdown();
    }
}

// === ED25519 BEGIN ===
// Ed25519 package signing (RFC 8032), implemented from scratch
// because YEV is std-only (no external crates). This section is
// duplicated into studio/src/sign.rs so the registry server can
// verify signatures at publish time; keep the two copies in sync
// (both are tested against the RFC 8032 test vector).
//
// Honest limits: the scalar multiplication is variable-time
// (double-and-add), so this is not hardened against timing side
// channels on the signing machine; it does not implement a
// certificate chain or publisher identity beyond possession of the
// seed. A signature proves the package bytes were approved by
// whoever holds the seed for the stated public key — deciding
// which public keys to trust is the consumer's policy
// (YEV_TRUSTED_PUBLIC_KEYS / YEV_REQUIRE_SIGNATURE in yevc).

/// One file of a package, as listed in signed metadata.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PackageFile {
    pub path: String,
    pub sha256: String,
    pub size: u64,
}

/// The exact bytes a package signature covers. Deterministic:
/// files sorted by path, one `sha256 size path` line each.
pub fn canonical_package_payload(
    name: &str,
    version: &str,
    entry: &str,
    entry_hash: &str,
    files: &[PackageFile],
) -> Vec<u8> {
    let mut sorted: Vec<&PackageFile> = files.iter().collect();
    sorted.sort_by(|a, b| a.path.cmp(&b.path));
    let mut out = format!(
        "yev-package-signature v1\nalg=ed25519\nname={name}\nversion={version}\nentry={entry}\nentry-hash={entry_hash}\nfiles={}\n",
        sorted.len()
    );
    for f in sorted {
        out.push_str(&format!("{} {} {}\n", f.sha256, f.size, f.path));
    }
    out.into_bytes()
}

pub fn hex_encode(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

pub fn hex_decode(text: &str) -> Option<Vec<u8>> {
    let text = text.trim();
    if text.len() % 2 != 0 || !text.chars().all(|c| c.is_ascii_hexdigit()) {
        return None;
    }
    (0..text.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&text[i..i + 2], 16).ok())
        .collect()
}

/// SHA-512 (FIPS 180-4), needed by Ed25519.
pub fn sha512(data: &[u8]) -> [u8; 64] {
    const K: [u64; 80] = [
        0x428a2f98d728ae22,
        0x7137449123ef65cd,
        0xb5c0fbcfec4d3b2f,
        0xe9b5dba58189dbbc,
        0x3956c25bf348b538,
        0x59f111f1b605d019,
        0x923f82a4af194f9b,
        0xab1c5ed5da6d8118,
        0xd807aa98a3030242,
        0x12835b0145706fbe,
        0x243185be4ee4b28c,
        0x550c7dc3d5ffb4e2,
        0x72be5d74f27b896f,
        0x80deb1fe3b1696b1,
        0x9bdc06a725c71235,
        0xc19bf174cf692694,
        0xe49b69c19ef14ad2,
        0xefbe4786384f25e3,
        0x0fc19dc68b8cd5b5,
        0x240ca1cc77ac9c65,
        0x2de92c6f592b0275,
        0x4a7484aa6ea6e483,
        0x5cb0a9dcbd41fbd4,
        0x76f988da831153b5,
        0x983e5152ee66dfab,
        0xa831c66d2db43210,
        0xb00327c898fb213f,
        0xbf597fc7beef0ee4,
        0xc6e00bf33da88fc2,
        0xd5a79147930aa725,
        0x06ca6351e003826f,
        0x142929670a0e6e70,
        0x27b70a8546d22ffc,
        0x2e1b21385c26c926,
        0x4d2c6dfc5ac42aed,
        0x53380d139d95b3df,
        0x650a73548baf63de,
        0x766a0abb3c77b2a8,
        0x81c2c92e47edaee6,
        0x92722c851482353b,
        0xa2bfe8a14cf10364,
        0xa81a664bbc423001,
        0xc24b8b70d0f89791,
        0xc76c51a30654be30,
        0xd192e819d6ef5218,
        0xd69906245565a910,
        0xf40e35855771202a,
        0x106aa07032bbd1b8,
        0x19a4c116b8d2d0c8,
        0x1e376c085141ab53,
        0x2748774cdf8eeb99,
        0x34b0bcb5e19b48a8,
        0x391c0cb3c5c95a63,
        0x4ed8aa4ae3418acb,
        0x5b9cca4f7763e373,
        0x682e6ff3d6b2b8a3,
        0x748f82ee5defb2fc,
        0x78a5636f43172f60,
        0x84c87814a1f0ab72,
        0x8cc702081a6439ec,
        0x90befffa23631e28,
        0xa4506cebde82bde9,
        0xbef9a3f7b2c67915,
        0xc67178f2e372532b,
        0xca273eceea26619c,
        0xd186b8c721c0c207,
        0xeada7dd6cde0eb1e,
        0xf57d4f7fee6ed178,
        0x06f067aa72176fba,
        0x0a637dc5a2c898a6,
        0x113f9804bef90dae,
        0x1b710b35131c471b,
        0x28db77f523047d84,
        0x32caab7b40c72493,
        0x3c9ebe0a15c9bebc,
        0x431d67c49c100d4c,
        0x4cc5d4becb3e42b6,
        0x597f299cfc657e2a,
        0x5fcb6fab3ad6faec,
        0x6c44198c4a475817,
    ];
    let mut h: [u64; 8] = [
        0x6a09e667f3bcc908,
        0xbb67ae8584caa73b,
        0x3c6ef372fe94f82b,
        0xa54ff53a5f1d36f1,
        0x510e527fade682d1,
        0x9b05688c2b3e6c1f,
        0x1f83d9abfb41bd6b,
        0x5be0cd19137e2179,
    ];
    let bit_len = (data.len() as u128).wrapping_mul(8);
    let mut msg = data.to_vec();
    msg.push(0x80);
    while msg.len() % 128 != 112 {
        msg.push(0);
    }
    msg.extend_from_slice(&bit_len.to_be_bytes());
    let (blocks, _) = msg.as_chunks::<128>();
    for chunk in blocks {
        let mut w = [0u64; 80];
        for i in 0..16 {
            w[i] = u64::from_be_bytes(chunk[i * 8..i * 8 + 8].try_into().unwrap());
        }
        for i in 16..80 {
            let s0 = w[i - 15].rotate_right(1) ^ w[i - 15].rotate_right(8) ^ (w[i - 15] >> 7);
            let s1 = w[i - 2].rotate_right(19) ^ w[i - 2].rotate_right(61) ^ (w[i - 2] >> 6);
            w[i] = w[i - 16]
                .wrapping_add(s0)
                .wrapping_add(w[i - 7])
                .wrapping_add(s1);
        }
        let (mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh) =
            (h[0], h[1], h[2], h[3], h[4], h[5], h[6], h[7]);
        for i in 0..80 {
            let s1 = e.rotate_right(14) ^ e.rotate_right(18) ^ e.rotate_right(41);
            let ch = (e & f) ^ ((!e) & g);
            let t1 = hh
                .wrapping_add(s1)
                .wrapping_add(ch)
                .wrapping_add(K[i])
                .wrapping_add(w[i]);
            let s0 = a.rotate_right(28) ^ a.rotate_right(34) ^ a.rotate_right(39);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);
            hh = g;
            g = f;
            f = e;
            e = d.wrapping_add(t1);
            d = c;
            c = b;
            b = a;
            a = t1.wrapping_add(t2);
        }
        for (slot, v) in h.iter_mut().zip([a, b, c, d, e, f, g, hh]) {
            *slot = slot.wrapping_add(v);
        }
    }
    let mut out = [0u8; 64];
    for (i, v) in h.iter().enumerate() {
        out[i * 8..i * 8 + 8].copy_from_slice(&v.to_be_bytes());
    }
    out
}

// Field arithmetic mod p = 2^255 - 19, radix-2^51 limbs.
type Fe = [u64; 5];
const MASK51: u64 = (1 << 51) - 1;
const FE_ZERO: Fe = [0, 0, 0, 0, 0];
const FE_ONE: Fe = [1, 0, 0, 0, 0];

fn fe_carry(mut h: Fe) -> Fe {
    for _ in 0..3 {
        for i in 0..5 {
            let c = h[i] >> 51;
            h[i] &= MASK51;
            if i == 4 {
                h[0] += c * 19;
            } else {
                h[i + 1] += c;
            }
        }
    }
    h
}

fn fe_add(a: Fe, b: Fe) -> Fe {
    let mut out = [0u64; 5];
    for i in 0..5 {
        out[i] = a[i] + b[i];
    }
    fe_carry(out)
}

fn fe_sub(a: Fe, b: Fe) -> Fe {
    // a + 2p - b, with inputs normalized first so nothing underflows.
    let (a, b) = (fe_carry(a), fe_carry(b));
    let two_p: Fe = [
        (1 << 52) - 38,
        (1 << 52) - 2,
        (1 << 52) - 2,
        (1 << 52) - 2,
        (1 << 52) - 2,
    ];
    let mut out = [0u64; 5];
    for i in 0..5 {
        out[i] = a[i] + two_p[i] - b[i];
    }
    fe_carry(out)
}

fn fe_neg(a: Fe) -> Fe {
    fe_sub(FE_ZERO, a)
}

fn fe_mul(a: Fe, b: Fe) -> Fe {
    let (a, b) = (fe_carry(a), fe_carry(b));
    let mut s = [0u128; 5];
    for i in 0..5 {
        for j in 0..5 {
            let prod = a[i] as u128 * b[j] as u128;
            if i + j < 5 {
                s[i + j] += prod;
            } else {
                s[i + j - 5] += prod * 19;
            }
        }
    }
    for _ in 0..2 {
        for i in 0..5 {
            let c = s[i] >> 51;
            s[i] &= MASK51 as u128;
            if i == 4 {
                s[0] += c * 19;
            } else {
                s[i + 1] += c;
            }
        }
    }
    let mut out = [0u64; 5];
    for i in 0..5 {
        out[i] = s[i] as u64;
    }
    fe_carry(out)
}

fn fe_sq(a: Fe) -> Fe {
    fe_mul(a, a)
}

fn fe_from_u64(v: u64) -> Fe {
    fe_carry([v, 0, 0, 0, 0])
}

/// a^e where `bit(i)` gives exponent bit i, for i in 0..=top.
fn fe_pow(a: Fe, top: usize, bit: impl Fn(usize) -> bool) -> Fe {
    let mut result = FE_ONE;
    for i in (0..=top).rev() {
        result = fe_sq(result);
        if bit(i) {
            result = fe_mul(result, a);
        }
    }
    result
}

fn fe_inv(a: Fe) -> Fe {
    // p - 2 = 2^255 - 21: bits 5..=254 set, plus bits 0, 1, 3.
    fe_pow(a, 254, |i| i >= 5 || matches!(i, 0 | 1 | 3))
}

fn fe_encode(a: Fe) -> [u8; 32] {
    let mut h = fe_carry(a);
    // Conditional subtract p so the encoding is canonical.
    let p: Fe = [(1 << 51) - 19, MASK51, MASK51, MASK51, MASK51];
    let ge_p = {
        let mut ge = true;
        for i in (0..5).rev() {
            if h[i] != p[i] {
                ge = h[i] > p[i];
                break;
            }
        }
        ge
    };
    if ge_p {
        let mut borrow: i128 = 0;
        for i in 0..5 {
            let v = h[i] as i128 - p[i] as i128 - borrow;
            if v < 0 {
                h[i] = (v + (1i128 << 51)) as u64;
                borrow = 1;
            } else {
                h[i] = v as u64;
                borrow = 0;
            }
        }
    }
    let mut out = [0u8; 32];
    let mut acc: u128 = 0;
    let mut acc_bits = 0usize;
    let mut pos = 0usize;
    for limb in h {
        acc |= (limb as u128) << acc_bits;
        acc_bits += 51;
        while acc_bits >= 8 {
            out[pos] = (acc & 0xff) as u8;
            pos += 1;
            acc >>= 8;
            acc_bits -= 8;
        }
    }
    if pos < 32 {
        out[pos] = (acc & 0xff) as u8;
    }
    out
}

/// Decode a field element; rejects non-canonical y >= p.
/// Returns the element and the sign bit (x parity).
fn fe_decode(bytes: &[u8; 32]) -> Option<(Fe, bool)> {
    let sign = bytes[31] >> 7 == 1;
    let mut masked = *bytes;
    masked[31] &= 0x7f;
    let mut limbs = [0u64; 5];
    let mut acc: u128 = 0;
    let mut acc_bits = 0usize;
    let mut pos = 0usize;
    for limb in limbs.iter_mut() {
        while acc_bits < 51 {
            acc |= (masked[pos] as u128) << acc_bits;
            pos += 1;
            acc_bits += 8;
        }
        *limb = (acc as u64) & MASK51;
        acc >>= 51;
        acc_bits -= 51;
    }
    if fe_encode(limbs) != masked {
        return None;
    }
    Some((limbs, sign))
}

fn fe_eq(a: Fe, b: Fe) -> bool {
    fe_encode(a) == fe_encode(b)
}

fn fe_is_zero(a: Fe) -> bool {
    fe_encode(a) == [0u8; 32]
}

fn fe_odd(a: Fe) -> bool {
    fe_encode(a)[0] & 1 == 1
}

/// d = -121665/121666 mod p.
fn fe_d() -> Fe {
    static D: std::sync::OnceLock<Fe> = std::sync::OnceLock::new();
    *D.get_or_init(|| fe_neg(fe_mul(fe_from_u64(121665), fe_inv(fe_from_u64(121666)))))
}

/// sqrt(-1) = 2^((p-1)/4) mod p.
fn fe_sqrt_m1() -> Fe {
    static I: std::sync::OnceLock<Fe> = std::sync::OnceLock::new();
    *I.get_or_init(|| {
        // (p-1)/4 = 2^253 - 5: bits 5..=252 set, plus bits 0,1,3,4.
        fe_pow(fe_from_u64(2), 252, |i| {
            i >= 5 || matches!(i, 0 | 1 | 3 | 4)
        })
    })
}

#[derive(Clone, Copy)]
struct Point {
    x: Fe,
    y: Fe,
    z: Fe,
    t: Fe,
}

fn point_identity() -> Point {
    Point {
        x: FE_ZERO,
        y: FE_ONE,
        z: FE_ONE,
        t: FE_ZERO,
    }
}

fn point_add(p: Point, q: Point) -> Point {
    let d2 = fe_add(fe_d(), fe_d());
    let a = fe_mul(fe_sub(p.y, p.x), fe_sub(q.y, q.x));
    let b = fe_mul(fe_add(p.y, p.x), fe_add(q.y, q.x));
    let c = fe_mul(d2, fe_mul(p.t, q.t));
    let d = fe_mul(fe_add(p.z, p.z), q.z);
    let e = fe_sub(b, a);
    let f = fe_sub(d, c);
    let g = fe_add(d, c);
    let h = fe_add(b, a);
    Point {
        x: fe_mul(e, f),
        y: fe_mul(g, h),
        t: fe_mul(e, h),
        z: fe_mul(f, g),
    }
}

fn point_double(p: Point) -> Point {
    let a = fe_sq(p.x);
    let b = fe_sq(p.y);
    let c = fe_add(fe_sq(p.z), fe_sq(p.z));
    let d = fe_neg(a);
    let e = fe_sub(fe_sub(fe_sq(fe_add(p.x, p.y)), a), b);
    let g = fe_add(d, b);
    let f = fe_sub(g, c);
    let h = fe_sub(d, b);
    Point {
        x: fe_mul(e, f),
        y: fe_mul(g, h),
        t: fe_mul(e, h),
        z: fe_mul(f, g),
    }
}

fn point_encode(p: Point) -> [u8; 32] {
    let z_inv = fe_inv(p.z);
    let x = fe_mul(p.x, z_inv);
    let y = fe_mul(p.y, z_inv);
    let mut out = fe_encode(y);
    if fe_odd(x) {
        out[31] |= 0x80;
    }
    out
}

fn point_decode(bytes: &[u8; 32]) -> Option<Point> {
    let (y, sign) = fe_decode(bytes)?;
    let y2 = fe_sq(y);
    let u = fe_sub(y2, FE_ONE);
    let v = fe_add(fe_mul(fe_d(), y2), FE_ONE);
    // x = (u v^3) (u v^7)^((p-5)/8)
    let v2 = fe_sq(v);
    let v3 = fe_mul(v2, v);
    let v7 = fe_mul(fe_sq(v3), v);
    // (p-5)/8 = 2^252 - 3: bits 5..=251 set, plus bits 0,2,3,4.
    let pow = fe_pow(fe_mul(u, v7), 251, |i| i >= 5 || matches!(i, 0 | 2 | 3 | 4));
    let mut x = fe_mul(fe_mul(u, v3), pow);
    let vx2 = fe_mul(v, fe_sq(x));
    if fe_eq(vx2, fe_neg(u)) {
        x = fe_mul(x, fe_sqrt_m1());
    } else if !fe_eq(vx2, u) {
        return None;
    }
    if fe_is_zero(x) && sign {
        return None;
    }
    if fe_odd(x) != sign {
        x = fe_neg(x);
    }
    Some(Point {
        x,
        y,
        z: FE_ONE,
        t: fe_mul(x, y),
    })
}

fn point_eq(p: Point, q: Point) -> bool {
    fe_eq(fe_mul(p.x, q.z), fe_mul(q.x, p.z)) && fe_eq(fe_mul(p.y, q.z), fe_mul(q.y, p.z))
}

fn point_is_small_order(p: Point) -> bool {
    let p2 = point_double(p);
    let p4 = point_double(p2);
    let p8 = point_double(p4);
    point_eq(p8, point_identity())
}

/// Variable-time double-and-add (see the limits note above).
fn point_scalarmul(p: Point, scalar: &[u8; 32]) -> Point {
    let mut result = point_identity();
    for i in (0..256).rev() {
        result = point_double(result);
        if scalar[i / 8] >> (i % 8) & 1 == 1 {
            result = point_add(result, p);
        }
    }
    result
}

fn base_point() -> Point {
    static B: std::sync::OnceLock<Point> = std::sync::OnceLock::new();
    *B.get_or_init(|| {
        // By = 4/5, Bx even (sign bit 0 in the standard encoding).
        let y = fe_mul(fe_from_u64(4), fe_inv(fe_from_u64(5)));
        point_decode(&fe_encode(y)).expect("base point decodes")
    })
}

// Scalar arithmetic mod L = 2^252 + 27742317777372353535851937790883648493.
const L_LIMBS: [u64; 4] = [
    0x5812631a5cf5d3ed,
    0x14def9dea2f79cd6,
    0,
    0x1000000000000000,
];

fn scalar_cmp(a: &[u64; 4], b: &[u64; 4]) -> std::cmp::Ordering {
    for i in (0..4).rev() {
        match a[i].cmp(&b[i]) {
            std::cmp::Ordering::Equal => continue,
            other => return other,
        }
    }
    std::cmp::Ordering::Equal
}

fn scalar_sub(a: &mut [u64; 4], b: &[u64; 4]) {
    let mut borrow = 0u64;
    for i in 0..4 {
        let (v, b1) = a[i].overflowing_sub(b[i]);
        let (v, b2) = v.overflowing_sub(borrow);
        a[i] = v;
        borrow = (b1 || b2) as u64;
    }
}

fn limbs_to_bytes(limbs: &[u64; 4]) -> [u8; 32] {
    let mut out = [0u8; 32];
    for (i, limb) in limbs.iter().enumerate() {
        out[i * 8..i * 8 + 8].copy_from_slice(&limb.to_le_bytes());
    }
    out
}

fn bytes_to_limbs(bytes: &[u8; 32]) -> [u64; 4] {
    let mut out = [0u64; 4];
    for i in 0..4 {
        out[i] = u64::from_le_bytes(bytes[i * 8..i * 8 + 8].try_into().unwrap());
    }
    out
}

/// Reduce a 64-byte little-endian integer mod L (bitwise; simple
/// and obviously correct, fast enough at package-signing rates).
fn scalar_reduce_wide(bytes: &[u8; 64]) -> [u8; 32] {
    let mut rem = [0u64; 4];
    for i in (0..512).rev() {
        // rem = rem * 2 + bit
        let mut carry = (bytes[i / 8] >> (i % 8) & 1) as u64;
        for limb in rem.iter_mut() {
            let next = *limb >> 63;
            *limb = (*limb << 1) | carry;
            carry = next;
        }
        if scalar_cmp(&rem, &L_LIMBS) != std::cmp::Ordering::Less {
            scalar_sub(&mut rem, &L_LIMBS);
        }
    }
    limbs_to_bytes(&rem)
}

fn scalar_mul_mod(a: &[u8; 32], b: &[u8; 32]) -> [u8; 32] {
    let (a, b) = (bytes_to_limbs(a), bytes_to_limbs(b));
    let mut wide = [0u64; 8];
    for i in 0..4 {
        let mut carry: u128 = 0;
        for (j, b_limb) in b.iter().enumerate() {
            let idx = i + j;
            let v = wide[idx] as u128 + a[i] as u128 * *b_limb as u128 + carry;
            wide[idx] = v as u64;
            carry = v >> 64;
        }
        wide[i + 4] = carry as u64;
    }
    let mut bytes = [0u8; 64];
    for (i, limb) in wide.iter().enumerate() {
        bytes[i * 8..i * 8 + 8].copy_from_slice(&limb.to_le_bytes());
    }
    scalar_reduce_wide(&bytes)
}

fn scalar_add_mod(a: &[u8; 32], b: &[u8; 32]) -> [u8; 32] {
    let (a, b) = (bytes_to_limbs(a), bytes_to_limbs(b));
    let mut out = [0u64; 4];
    let mut carry = 0u64;
    for i in 0..4 {
        let (v, c1) = a[i].overflowing_add(b[i]);
        let (v, c2) = v.overflowing_add(carry);
        out[i] = v;
        carry = (c1 || c2) as u64;
    }
    if carry == 1 || scalar_cmp(&out, &L_LIMBS) != std::cmp::Ordering::Less {
        scalar_sub(&mut out, &L_LIMBS);
    }
    limbs_to_bytes(&out)
}

fn clamped_scalar(hash: &[u8; 64]) -> [u8; 32] {
    let mut a = [0u8; 32];
    a.copy_from_slice(&hash[..32]);
    a[0] &= 248;
    a[31] &= 63;
    a[31] |= 64;
    a
}

/// Ed25519 public key for a 32-byte seed.
pub fn ed25519_public_key(seed: &[u8; 32]) -> [u8; 32] {
    let hash = sha512(seed);
    point_encode(point_scalarmul(base_point(), &clamped_scalar(&hash)))
}

/// Ed25519 signature (64 bytes) of `message` under `seed`.
pub fn ed25519_sign(seed: &[u8; 32], message: &[u8]) -> [u8; 64] {
    let hash = sha512(seed);
    let a = clamped_scalar(&hash);
    let public = point_encode(point_scalarmul(base_point(), &a));
    let mut r_input = Vec::with_capacity(32 + message.len());
    r_input.extend_from_slice(&hash[32..]);
    r_input.extend_from_slice(message);
    let r = scalar_reduce_wide(&sha512(&r_input));
    let r_point = point_encode(point_scalarmul(base_point(), &r));
    let mut k_input = Vec::with_capacity(64 + message.len());
    k_input.extend_from_slice(&r_point);
    k_input.extend_from_slice(&public);
    k_input.extend_from_slice(message);
    let k = scalar_reduce_wide(&sha512(&k_input));
    let s = scalar_add_mod(&r, &scalar_mul_mod(&k, &a));
    let mut sig = [0u8; 64];
    sig[..32].copy_from_slice(&r_point);
    sig[32..].copy_from_slice(&s);
    sig
}

/// Strict Ed25519 verification: canonical encodings, S < L, and
/// small-order public keys / R values are rejected.
pub fn ed25519_verify(public_key: &[u8; 32], message: &[u8], signature: &[u8; 64]) -> bool {
    let Some(a_point) = point_decode(public_key) else {
        return false;
    };
    if point_is_small_order(a_point) {
        return false;
    }
    let r_bytes: [u8; 32] = signature[..32].try_into().unwrap();
    let Some(r_point) = point_decode(&r_bytes) else {
        return false;
    };
    if point_is_small_order(r_point) {
        return false;
    }
    let s_bytes: [u8; 32] = signature[32..].try_into().unwrap();
    if scalar_cmp(&bytes_to_limbs(&s_bytes), &L_LIMBS) != std::cmp::Ordering::Less {
        return false;
    }
    let mut k_input = Vec::with_capacity(64 + message.len());
    k_input.extend_from_slice(&r_bytes);
    k_input.extend_from_slice(public_key);
    k_input.extend_from_slice(message);
    let k = scalar_reduce_wide(&sha512(&k_input));
    let lhs = point_scalarmul(base_point(), &s_bytes);
    let rhs = point_add(r_point, point_scalarmul(a_point, &k));
    point_eq(lhs, rhs)
}
// === ED25519 END ===

#[cfg(test)]
mod signing_tests {
    use super::*;

    fn unhex(s: &str) -> Vec<u8> {
        hex_decode(s).unwrap()
    }

    #[test]
    fn sha512_known_vector() {
        assert_eq!(
            hex_encode(&sha512(b"abc")),
            "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a\
             2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f"
        );
    }

    #[test]
    fn ed25519_rfc8032_test1() {
        // RFC 8032 §7.1 TEST 1 (empty message).
        let seed: [u8; 32] =
            unhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
                .try_into()
                .unwrap();
        let public = ed25519_public_key(&seed);
        assert_eq!(
            hex_encode(&public),
            "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
        );
        let sig = ed25519_sign(&seed, b"");
        assert_eq!(
            hex_encode(&sig),
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155\
             5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"
        );
        assert!(ed25519_verify(&public, b"", &sig));
        assert!(!ed25519_verify(&public, b"x", &sig));
        let mut bad = sig;
        bad[10] ^= 1;
        assert!(!ed25519_verify(&public, b"", &bad));
        let mut bad_s = sig;
        bad_s[63] |= 0xf0; // S >= L must be rejected
        assert!(!ed25519_verify(&public, b"", &bad_s));
        // Identity (small-order) public key is rejected.
        let mut identity = [0u8; 32];
        identity[0] = 1;
        assert!(!ed25519_verify(&identity, b"", &sig));
    }

    #[test]
    fn ed25519_roundtrip_and_payload() {
        let seed = [7u8; 32];
        let public = ed25519_public_key(&seed);
        let files = vec![
            PackageFile {
                path: "src/lib.yev".into(),
                sha256: sha256_hex(b"lib"),
                size: 3,
            },
            PackageFile {
                path: "yev.toml".into(),
                sha256: sha256_hex(b"toml"),
                size: 4,
            },
        ];
        let payload = canonical_package_payload("mathx", "1.0.0", "src/lib.yev", "abc", &files);
        let sig = ed25519_sign(&seed, &payload);
        assert!(ed25519_verify(&public, &payload, &sig));
        // File order in the list does not change the payload.
        let mut reversed = files.clone();
        reversed.reverse();
        assert_eq!(
            payload,
            canonical_package_payload("mathx", "1.0.0", "src/lib.yev", "abc", &reversed)
        );
        // Any tampering changes it.
        let mut tampered = files.clone();
        tampered[0].sha256 = sha256_hex(b"evil");
        let payload2 = canonical_package_payload("mathx", "1.0.0", "src/lib.yev", "abc", &tampered);
        assert!(!ed25519_verify(&public, &payload2, &sig));
    }
}

// ---------------------------------------------------------------------
// Package signing policy, verification, SBOM, audit, bench stats and
// trace instrumentation (spec chapters 15, 22-24).
// ---------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PackageSignature {
    pub alg: String,
    pub public_key: String,
    pub signature: String,
}

#[derive(Clone, Debug)]
pub struct PackageMeta {
    pub name: String,
    pub version: String,
    pub entry: String,
    pub entry_hash: Option<String>,
    pub files: Option<Vec<PackageFile>>,
    pub signature: Option<PackageSignature>,
}

/// Parse `yev-package.json`. Unknown fields are ignored; a partial
/// signature (some but not all signature fields) is an error, never
/// silently treated as unsigned.
pub fn parse_package_meta(text: &str) -> Result<PackageMeta, String> {
    let json = parse_json(text).map_err(|e| format!("invalid yev-package.json: {e}"))?;
    let req = |key: &str| -> Result<String, String> {
        json.get(key)
            .and_then(Json::as_str)
            .map(str::to_string)
            .ok_or_else(|| format!("yev-package.json has no \"{key}\" string"))
    };
    let files = match json.get("files") {
        None => None,
        Some(value) => {
            let items = value
                .as_arr()
                .ok_or("yev-package.json \"files\" is not a list")?;
            if items.is_empty() || items.len() > 4096 {
                return Err(format!(
                    "yev-package.json lists {} files (expected 1..=4096)",
                    items.len()
                ));
            }
            let mut files = Vec::new();
            for item in items {
                let path = item
                    .get("path")
                    .and_then(Json::as_str)
                    .ok_or("yev-package.json file without a path")?;
                let sha256 = item
                    .get("sha256")
                    .and_then(Json::as_str)
                    .ok_or("yev-package.json file without a sha256")?;
                let size = item
                    .get("size")
                    .and_then(Json::as_u64)
                    .ok_or("yev-package.json file without a size")?;
                if !safe_package_path(path) {
                    return Err(format!("yev-package.json has unsafe file path `{path}`"));
                }
                if sha256.len() != 64 || !sha256.chars().all(|c| c.is_ascii_hexdigit()) {
                    return Err(format!(
                        "yev-package.json file `{path}` has a malformed sha256"
                    ));
                }
                if files.iter().any(|f: &PackageFile| f.path == path) {
                    return Err(format!("yev-package.json lists `{path}` twice"));
                }
                files.push(PackageFile {
                    path: path.to_string(),
                    sha256: sha256.to_ascii_lowercase(),
                    size,
                });
            }
            files.sort_by(|a, b| a.path.cmp(&b.path));
            Some(files)
        }
    };
    let alg = json.get("signing-alg").and_then(Json::as_str);
    let public_key = json.get("signing-public-key").and_then(Json::as_str);
    let signature = json.get("signature").and_then(Json::as_str);
    let signature = match (alg, public_key, signature) {
        (None, None, None) => None,
        (Some(alg), Some(public_key), Some(signature)) => {
            if alg != "ed25519" {
                return Err(format!("unsupported package signing algorithm `{alg}`"));
            }
            if hex_decode(public_key).map(|b| b.len()) != Some(32) {
                return Err("signing-public-key is not 32 bytes of hex".into());
            }
            if hex_decode(signature).map(|b| b.len()) != Some(64) {
                return Err("signature is not 64 bytes of hex".into());
            }
            Some(PackageSignature {
                alg: alg.to_string(),
                public_key: public_key.to_ascii_lowercase(),
                signature: signature.to_ascii_lowercase(),
            })
        }
        _ => {
            return Err(
                "yev-package.json has a partial signature (need signing-alg, \
                 signing-public-key and signature together)"
                    .into(),
            )
        }
    };
    Ok(PackageMeta {
        name: req("name")?,
        version: req("version")?,
        entry: req("entry")?,
        entry_hash: json
            .get("entry-hash")
            .and_then(Json::as_str)
            .map(str::to_string),
        files,
        signature,
    })
}

pub fn package_files_json(files: &[PackageFile]) -> String {
    let items: Vec<String> = files
        .iter()
        .map(|f| {
            format!(
                "{{\"path\":\"{}\",\"sha256\":\"{}\",\"size\":{}}}",
                json_escape(&f.path),
                f.sha256,
                f.size
            )
        })
        .collect();
    format!("[{}]", items.join(","))
}

/// Serialize package metadata exactly as publishers write it.
pub fn package_meta_json(
    name: &str,
    version: &str,
    entry: &str,
    entry_hash: &str,
    files: &[PackageFile],
    signature: Option<&PackageSignature>,
) -> String {
    let sig = match signature {
        Some(s) => format!(
            ",\"signing-alg\":\"{}\",\"signing-public-key\":\"{}\",\"signature\":\"{}\"",
            json_escape(&s.alg),
            s.public_key,
            s.signature
        ),
        None => String::new(),
    };
    format!(
        "{{\"name\":\"{}\",\"version\":\"{}\",\"entry\":\"{}\",\"entry-hash\":\"{}\",\"files\":{}{}}}\n",
        json_escape(name),
        json_escape(version),
        json_escape(entry),
        json_escape(entry_hash),
        package_files_json(files),
        sig
    )
}

/// Paths that must never be published or appear in a published
/// package: secrets, VCS data, registry metadata, signing keys.
pub fn is_secret_rel_path(path: &str) -> bool {
    path.split('/').any(|seg| {
        seg == ".git"
            || seg == ".env"
            || seg.starts_with(".env.")
            || seg.ends_with(".keystore")
            || seg.ends_with(".yevkey")
            || seg.ends_with(".yevkey.pub")
            || seg == "yev-package.json"
            || seg == "yev-files.json"
    })
}

/// Collect the publishable files of a package/project directory
/// (sorted, SHA-256 each), skipping VCS/build output and secrets —
/// the same set `yevc publish` copies. In strict mode (verifying a
/// published package) a symlink or secret file is an error instead
/// of being skipped, so nothing can hide inside a signed package.
pub fn collect_package_files(
    dir: &std::path::Path,
    strict: bool,
) -> Result<Vec<PackageFile>, String> {
    fn walk(
        base: &std::path::Path,
        dir: &std::path::Path,
        strict: bool,
        out: &mut Vec<PackageFile>,
    ) -> Result<(), String> {
        let mut entries: Vec<_> = std::fs::read_dir(dir)
            .map_err(|e| format!("cannot read {}: {e}", dir.display()))?
            .collect::<Result<_, _>>()
            .map_err(|e| format!("cannot read {}: {e}", dir.display()))?;
        entries.sort_by_key(|e| e.file_name());
        for entry in entries {
            let path = entry.path();
            let file_type = entry
                .file_type()
                .map_err(|e| format!("cannot stat {}: {e}", path.display()))?;
            let rel = path
                .strip_prefix(base)
                .unwrap()
                .to_string_lossy()
                .replace('\\', "/");
            let name = entry.file_name().to_string_lossy().to_string();
            if file_type.is_symlink() {
                if strict {
                    return Err(format!(
                        "package contains a symlink `{rel}`; refusing to verify it"
                    ));
                }
                continue;
            }
            if file_type.is_dir() {
                if matches!(name.as_str(), ".git" | "build" | "target" | "vendor") {
                    continue;
                }
                walk(base, &path, strict, out)?;
            } else if file_type.is_file() {
                if is_secret_rel_path(&rel) {
                    if strict && rel != "yev-package.json" && rel != "yev-files.json" {
                        return Err(format!(
                            "package contains secret/metadata file `{rel}`; refusing to verify it"
                        ));
                    }
                    continue;
                }
                let bytes = std::fs::read(&path)
                    .map_err(|e| format!("cannot read {}: {e}", path.display()))?;
                out.push(PackageFile {
                    path: rel,
                    sha256: sha256_hex(&bytes),
                    size: bytes.len() as u64,
                });
            }
        }
        Ok(())
    }
    let mut files = Vec::new();
    walk(dir, dir, strict, &mut files)?;
    files.sort_by(|a, b| a.path.cmp(&b.path));
    Ok(files)
}

/// Short human fingerprint of a signer public key (hex).
pub fn key_fingerprint(public_key_hex: &str) -> String {
    match hex_decode(public_key_hex) {
        Some(bytes) => format!("SHA256:{}", &sha256_hex(&bytes)[..32]),
        None => "SHA256:invalid".to_string(),
    }
}

/// Consumer trust policy from the environment:
/// - `YEV_REQUIRE_SIGNATURE=1`: unsigned packages are refused.
/// - `YEV_TRUSTED_PUBLIC_KEYS=<hex>[,<hex>...]`: only these signers
///   are accepted (implies signatures are required).
///
/// With neither set, a present signature must still verify, but an
/// unsigned package is accepted (the historical behaviour).
pub fn signature_policy_check(signer: Option<&str>, package_desc: &str) -> Result<(), String> {
    let trusted_raw = std::env::var("YEV_TRUSTED_PUBLIC_KEYS").unwrap_or_default();
    let trusted: Vec<String> = trusted_raw
        .split([',', ' ', ';'])
        .map(|s| s.trim().to_ascii_lowercase())
        .filter(|s| !s.is_empty())
        .collect();
    for key in &trusted {
        if hex_decode(key).map(|b| b.len()) != Some(32) {
            return Err(format!(
                "YEV_TRUSTED_PUBLIC_KEYS entry `{key}` is not a 32-byte hex public key"
            ));
        }
    }
    let require = std::env::var("YEV_REQUIRE_SIGNATURE")
        .is_ok_and(|v| matches!(v.trim(), "1" | "true" | "yes"));
    match signer {
        None => {
            if require || !trusted.is_empty() {
                Err(format!(
                    "package {package_desc} is unsigned and the signature policy \
                     (YEV_REQUIRE_SIGNATURE/YEV_TRUSTED_PUBLIC_KEYS) refuses unsigned packages"
                ))
            } else {
                Ok(())
            }
        }
        Some(key) => {
            if !trusted.is_empty() && !trusted.iter().any(|t| t == &key.to_ascii_lowercase()) {
                Err(format!(
                    "package {package_desc} is signed by untrusted key {} ({key}); \
                     it is not in YEV_TRUSTED_PUBLIC_KEYS",
                    key_fingerprint(key)
                ))
            } else {
                Ok(())
            }
        }
    }
}

/// Verify a signature over package metadata fields. Returns the
/// signer public key hex on success.
pub fn verify_package_signature(
    name: &str,
    version: &str,
    entry: &str,
    entry_hash: &str,
    files: &[PackageFile],
    signature: &PackageSignature,
) -> Result<String, String> {
    if signature.alg != "ed25519" {
        return Err(format!(
            "unsupported package signing algorithm `{}`",
            signature.alg
        ));
    }
    let public: [u8; 32] = hex_decode(&signature.public_key)
        .and_then(|b| b.try_into().ok())
        .ok_or("signing-public-key is not 32 bytes of hex")?;
    let sig: [u8; 64] = hex_decode(&signature.signature)
        .and_then(|b| b.try_into().ok())
        .ok_or("signature is not 64 bytes of hex")?;
    let payload = canonical_package_payload(name, version, entry, entry_hash, files);
    if ed25519_verify(&public, &payload, &sig) {
        Ok(signature.public_key.clone())
    } else {
        Err(format!(
            "package `{name}` {version} signature verification FAILED \
             (signer {}): the package or its metadata was modified after signing",
            key_fingerprint(&signature.public_key)
        ))
    }
}

/// Sign package metadata fields with a seed.
pub fn sign_package(
    seed: &[u8; 32],
    name: &str,
    version: &str,
    entry: &str,
    entry_hash: &str,
    files: &[PackageFile],
) -> PackageSignature {
    let payload = canonical_package_payload(name, version, entry, entry_hash, files);
    PackageSignature {
        alg: "ed25519".to_string(),
        public_key: hex_encode(&ed25519_public_key(seed)),
        signature: hex_encode(&ed25519_sign(seed, &payload)),
    }
}

/// A fresh signing seed from the OS random source.
pub fn generate_seed() -> Result<[u8; 32], String> {
    use std::io::Read;
    let mut seed = [0u8; 32];
    let mut file = std::fs::File::open("/dev/urandom")
        .map_err(|e| format!("cannot open /dev/urandom for key generation: {e}"))?;
    file.read_exact(&mut seed)
        .map_err(|e| format!("cannot read randomness for key generation: {e}"))?;
    Ok(seed)
}

/// Load a signing seed: a text file holding 64 hex chars (blank
/// lines and `#` comments allowed), as written by `yevc keygen`.
pub fn load_signing_seed(path: &std::path::Path) -> Result<[u8; 32], String> {
    let text = std::fs::read_to_string(path)
        .map_err(|e| format!("cannot read signing key {}: {e}", path.display()))?;
    for line in text.lines() {
        let line = line.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let token = line.split_whitespace().next().unwrap_or("");
        return hex_decode(token)
            .and_then(|b| b.try_into().ok())
            .ok_or_else(|| {
                format!(
                    "signing key {} does not contain a 32-byte hex seed",
                    path.display()
                )
            });
    }
    Err(format!("signing key {} is empty", path.display()))
}

pub struct VerifiedPackage {
    pub meta: PackageMeta,
    /// Files actually on disk (publishable set, strict).
    pub files: Vec<PackageFile>,
    /// Signer public key hex when signed and verified.
    pub signer: Option<String>,
}

/// Fully verify a published package directory: metadata identity,
/// entry hash, every listed file's SHA-256 (exact set match — added,
/// removed or modified files all fail), signature when present, and
/// the consumer signature policy.
pub fn verify_package_dir(
    dir: &std::path::Path,
    expected_name: Option<&str>,
    expected_version: Option<&str>,
) -> Result<VerifiedPackage, String> {
    let meta_path = dir.join("yev-package.json");
    let text = std::fs::read_to_string(&meta_path)
        .map_err(|e| format!("cannot read {}: {e}", meta_path.display()))?;
    let meta = parse_package_meta(&text)?;
    if !valid_package_name(&meta.name) || !valid_version(&meta.version) {
        return Err(format!(
            "package metadata has invalid name/version `{} {}`",
            meta.name, meta.version
        ));
    }
    if let Some(name) = expected_name {
        if meta.name != name {
            return Err(format!(
                "package metadata mismatch: {} says name `{}`, expected `{name}`",
                meta_path.display(),
                meta.name
            ));
        }
    }
    if let Some(version) = expected_version {
        if meta.version != version {
            return Err(format!(
                "package metadata mismatch: {} says version `{}`, expected `{version}`",
                meta_path.display(),
                meta.version
            ));
        }
    }
    if !safe_package_path(&meta.entry) {
        return Err(format!(
            "package `{} {}` has an unsafe entry `{}`",
            meta.name, meta.version, meta.entry
        ));
    }
    let entry_path = dir.join(&meta.entry);
    let entry_bytes = std::fs::read(&entry_path).map_err(|e| {
        format!(
            "package `{} {}` entry {} cannot be read: {e}",
            meta.name,
            meta.version,
            entry_path.display()
        )
    })?;
    if let (Ok(canon_dir), Ok(canon_entry)) = (dir.canonicalize(), entry_path.canonicalize()) {
        if !canon_entry.starts_with(&canon_dir) {
            return Err(format!(
                "package `{} {}` entry escapes the package directory",
                meta.name, meta.version
            ));
        }
    }
    let entry_hash = fnv_hash(&entry_bytes);
    if let Some(expected) = &meta.entry_hash {
        if *expected != entry_hash {
            return Err(format!(
                "package `{} {}` failed its integrity check: entry hash {entry_hash} != \
                 published {expected} (registry copy is corrupted or was modified)",
                meta.name, meta.version
            ));
        }
    }
    let files = collect_package_files(dir, true)?;
    if let Some(listed) = &meta.files {
        if *listed != files {
            // Name the first difference for a usable error.
            let mut detail = String::new();
            for f in listed {
                match files.iter().find(|a| a.path == f.path) {
                    None => {
                        detail = format!("listed file `{}` is missing", f.path);
                        break;
                    }
                    Some(actual) if actual != f => {
                        detail = format!(
                            "file `{}` does not match its published SHA-256/size",
                            f.path
                        );
                        break;
                    }
                    _ => {}
                }
            }
            if detail.is_empty() {
                if let Some(extra) = files
                    .iter()
                    .find(|a| !listed.iter().any(|f| f.path == a.path))
                {
                    detail = format!("unlisted file `{}` was added", extra.path);
                }
            }
            return Err(format!(
                "package `{} {}` failed its file integrity check: {detail}",
                meta.name, meta.version
            ));
        }
    }
    let signer = match &meta.signature {
        Some(sig) => {
            let Some(listed) = &meta.files else {
                return Err(format!(
                    "package `{} {}` is signed but lists no files; refusing it",
                    meta.name, meta.version
                ));
            };
            let Some(entry_hash_meta) = &meta.entry_hash else {
                return Err(format!(
                    "package `{} {}` is signed but has no entry-hash; refusing it",
                    meta.name, meta.version
                ));
            };
            Some(verify_package_signature(
                &meta.name,
                &meta.version,
                &meta.entry,
                entry_hash_meta,
                listed,
                sig,
            )?)
        }
        None => None,
    };
    signature_policy_check(
        signer.as_deref(),
        &format!("`{} {}`", meta.name, meta.version),
    )?;
    Ok(VerifiedPackage {
        meta,
        files,
        signer,
    })
}

// ---------------------------------------------------------------------
// Lockfile (yev.lock v2) and dependency-graph resolution
//
// v2 pins per external dependency: exact version, entry FNV hash
// (kept from v1), a SHA-256 package digest over the canonical
// payload, and the signer key when signed. Workspace locks also
// list members. Local (workspace/path) packages are not pinned by
// digest: editing a sibling is normal development, not tampering.
// ---------------------------------------------------------------------

#[derive(Clone, Debug)]
pub struct LockedDep {
    pub name: String,
    pub version: String,
    pub entry_hash: Option<String>,
    pub sha256: Option<String>,
    pub signer: Option<String>,
    /// Closure21 stage 9: pinned only for the
    /// dev-dependency graph (`dev-dependency = ...`
    /// lines). A package also in the normal graph is
    /// pinned once with `dev = false`. Normal builds
    /// neither honour nor require dev pins; the full
    /// (lock/test) graph does both.
    pub dev: bool,
    /// Closure22: pinned only for the build-dependency
    /// graph (`build-dependency = ...` lines).
    pub build: bool,
    /// Closure22: pinned only because it is an
    /// optional dependency no enabled feature turned
    /// on (`optional-dependency = ...` lines; cargo
    /// pins all optionals).
    pub optional: bool,
}

/// Closure22 stage 9: which graph a lock pin belongs
/// to, by scope precedence normal > dev > build >
/// optional (a package reachable in several scopes
/// pins once, in the most visible one).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PinKind {
    Normal,
    Dev,
    Build,
    Optional,
}

impl PinKind {
    pub fn from_scopes(scopes: u8) -> PinKind {
        // Closure23: a non-host target scope pins in
        // its underlying kind (cargo's lock has one
        // line per package whatever platform needs
        // it); precedence normal > dev > build >
        // optional across host and target scopes.
        if scopes & (SCOPE_NORMAL | SCOPE_TARGET_NORMAL) != 0 {
            PinKind::Normal
        } else if scopes & (SCOPE_DEV | SCOPE_TARGET_DEV) != 0 {
            PinKind::Dev
        } else if scopes & (SCOPE_BUILD | SCOPE_TARGET_BUILD) != 0 {
            PinKind::Build
        } else {
            PinKind::Optional
        }
    }

    /// Lockfile line prefix for this kind.
    pub fn prefix(&self) -> &'static str {
        match self {
            PinKind::Normal => "dependency",
            PinKind::Dev => "dev-dependency",
            PinKind::Build => "build-dependency",
            PinKind::Optional => "optional-dependency",
        }
    }

    /// Short scope label (SBOM/audit/outdated).
    pub fn label(&self) -> &'static str {
        match self {
            PinKind::Normal => "normal",
            PinKind::Dev => "dev",
            PinKind::Build => "build",
            PinKind::Optional => "optional",
        }
    }
}

impl LockedDep {
    pub fn kind(&self) -> PinKind {
        if self.dev {
            PinKind::Dev
        } else if self.build {
            PinKind::Build
        } else if self.optional {
            PinKind::Optional
        } else {
            PinKind::Normal
        }
    }
}

#[derive(Clone, Debug, Default)]
pub struct Lockfile {
    pub name: String,
    pub version: String,
    pub entry_hash: Option<String>,
    pub entry_sha256: Option<String>,
    pub members: Vec<(String, String)>,
    pub deps: Vec<LockedDep>,
    /// 2 for locks written by this wave, 1 for historical locks.
    pub lock_version: u32,
}

impl Lockfile {
    pub fn pin(&self, name: &str) -> Option<&LockedDep> {
        self.deps.iter().find(|d| d.name == name)
    }

    /// The pin for one exact version (a name may be pinned at
    /// several versions when the graph resolves multiple
    /// incompatible majors).
    pub fn pin_version(&self, name: &str, version: &str) -> Option<&LockedDep> {
        self.deps
            .iter()
            .find(|d| d.name == name && d.version == version)
    }
}

/// Parse yev.lock (v1 and v2). Malformed or duplicated pins are an
/// error: a lockfile that cannot be parsed cannot be trusted.
pub fn parse_lockfile(text: &str) -> Result<Lockfile, String> {
    let mut lock = Lockfile {
        lock_version: 1,
        ..Default::default()
    };
    let mut sha256s: Vec<(String, String, PinKind)> = Vec::new();
    let mut signers: Vec<(String, String, PinKind)> = Vec::new();
    for (lineno, raw) in text.lines().enumerate() {
        let line = strip_comment(raw).trim();
        if line.is_empty() {
            continue;
        }
        let Some((k, v)) = line.split_once('=') else {
            return Err(format!(
                "yev.lock:{}: expected `key = \"value\"`",
                lineno + 1
            ));
        };
        let key = k.trim();
        let value = toml_string(v);
        match key {
            "lock-version" => {
                lock.lock_version = value
                    .trim()
                    .parse()
                    .map_err(|_| format!("yev.lock:{}: bad lock-version", lineno + 1))?;
            }
            "name" => lock.name = value,
            "version" => lock.version = value,
            "entry-hash" => lock.entry_hash = Some(value),
            "entry-sha256" => lock.entry_sha256 = Some(value),
            "member" => {
                let parts: Vec<&str> = value.split_whitespace().collect();
                if parts.len() != 2 || !valid_package_name(parts[0]) || !valid_version(parts[1]) {
                    return Err(format!("yev.lock:{}: malformed member pin", lineno + 1));
                }
                // Closure23: two workspace members may
                // declare one package name (even at one
                // version, disambiguated by path), so
                // member pins may repeat a name; lock
                // staleness compares the member
                // multiset against the workspace.
                lock.members
                    .push((parts[0].to_string(), parts[1].to_string()));
            }
            "dependency" | "dev-dependency" | "build-dependency" | "optional-dependency" => {
                // Closure21/22: dev/build/optional pins
                // share the pin shape; the key marks the
                // pin's graph. The same name+version may
                // not be pinned twice across keys.
                let kind = match key {
                    "dev-dependency" => PinKind::Dev,
                    "build-dependency" => PinKind::Build,
                    "optional-dependency" => PinKind::Optional,
                    _ => PinKind::Normal,
                };
                let parts: Vec<&str> = value.split_whitespace().collect();
                if parts.len() != 3 || !valid_package_name(parts[0]) || !valid_version(parts[1]) {
                    return Err(format!("yev.lock:{}: malformed dependency pin", lineno + 1));
                }
                if lock
                    .deps
                    .iter()
                    .any(|d| d.name == parts[0] && d.version == parts[1])
                {
                    return Err(format!(
                        "yev.lock:{}: duplicate dependency pin `{} {}`",
                        lineno + 1,
                        parts[0],
                        parts[1]
                    ));
                }
                lock.deps.push(LockedDep {
                    name: parts[0].to_string(),
                    version: parts[1].to_string(),
                    entry_hash: Some(parts[2].to_string()),
                    sha256: None,
                    signer: None,
                    dev: kind == PinKind::Dev,
                    build: kind == PinKind::Build,
                    optional: kind == PinKind::Optional,
                });
            }
            "dependency-sha256"
            | "dev-dependency-sha256"
            | "build-dependency-sha256"
            | "optional-dependency-sha256" => {
                let parts: Vec<&str> = value.split_whitespace().collect();
                if parts.len() != 2
                    || parts[1].len() != 64
                    || !parts[1].chars().all(|c| c.is_ascii_hexdigit())
                {
                    return Err(format!(
                        "yev.lock:{}: malformed dependency-sha256 pin",
                        lineno + 1
                    ));
                }
                sha256s.push((
                    parts[0].to_string(),
                    parts[1].to_ascii_lowercase(),
                    match key {
                        "dev-dependency-sha256" => PinKind::Dev,
                        "build-dependency-sha256" => PinKind::Build,
                        "optional-dependency-sha256" => PinKind::Optional,
                        _ => PinKind::Normal,
                    },
                ));
            }
            "dependency-signer"
            | "dev-dependency-signer"
            | "build-dependency-signer"
            | "optional-dependency-signer" => {
                let parts: Vec<&str> = value.split_whitespace().collect();
                if parts.len() != 2 {
                    return Err(format!(
                        "yev.lock:{}: malformed dependency-signer pin",
                        lineno + 1
                    ));
                }
                signers.push((
                    parts[0].to_string(),
                    parts[1].to_string(),
                    match key {
                        "dev-dependency-signer" => PinKind::Dev,
                        "build-dependency-signer" => PinKind::Build,
                        "optional-dependency-signer" => PinKind::Optional,
                        _ => PinKind::Normal,
                    },
                ));
            }
            _ => {} // forward compatibility: ignore unknown keys
        }
    }
    // `name@version` keys address one pin when a name is
    // pinned at several versions; a bare name is accepted
    // only when it is unambiguous.
    fn find_pin<'a>(
        deps: &'a mut [LockedDep],
        key: &str,
        kind: PinKind,
    ) -> Result<Option<&'a mut LockedDep>, String> {
        if let Some((name, version)) = key.split_once('@') {
            return Ok(deps
                .iter_mut()
                .find(|d| d.name == name && d.version == version && d.kind() == kind));
        }
        let count = deps
            .iter()
            .filter(|d| d.name == key && d.kind() == kind)
            .count();
        if count > 1 {
            return Err(format!(
                "yev.lock: pin key `{key}` is ambiguous (pinned at {count} versions; write `{key}@<version>`)"
            ));
        }
        Ok(deps.iter_mut().find(|d| d.name == key && d.kind() == kind))
    }
    for (name, sha, kind) in sha256s {
        match find_pin(&mut lock.deps, &name, kind)? {
            Some(dep) => {
                if dep.sha256.is_some() {
                    return Err(format!(
                        "yev.lock: duplicate dependency-sha256 pin `{name}`"
                    ));
                }
                dep.sha256 = Some(sha);
            }
            None => {
                return Err(format!(
                    "yev.lock: dependency-sha256 pin for `{name}` has no dependency pin"
                ));
            }
        }
    }
    for (name, signer, kind) in signers {
        match find_pin(&mut lock.deps, &name, kind)? {
            Some(dep) => dep.signer = Some(signer),
            None => {
                return Err(format!(
                    "yev.lock: dependency-signer pin for `{name}` has no dependency pin"
                ));
            }
        }
    }
    Ok(lock)
}

/// Read and parse `<dir>/yev.lock`; `Ok(None)` when absent.
pub fn read_lockfile(dir: &std::path::Path) -> Result<Option<Lockfile>, String> {
    match std::fs::read_to_string(dir.join("yev.lock")) {
        Ok(text) => parse_lockfile(&text).map(Some),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
        Err(e) => Err(format!(
            "cannot read {}: {e}",
            dir.join("yev.lock").display()
        )),
    }
}

/// Integrity check: every resolved external package that the lock
/// pins at the same version must match the pinned entry hash,
/// SHA-256 digest and signer. A mismatch means the lock or the
/// package was tampered with; version/set drift is *not* checked
/// here (that is staleness, handled by `--locked` / `lock --check`).
pub fn verify_lock_integrity(lock: &Lockfile, resolved: &[ResolvedPackage]) -> Result<(), String> {
    for pkg in resolved.iter().filter(|p| !p.local) {
        let Some(pin) = lock.pin_version(&pkg.name, &pkg.version) else {
            continue;
        };
        if let Some(expected) = &pin.entry_hash {
            if *expected != pkg.entry_hash {
                return Err(format!(
                    "yev.lock integrity failure: `{}` {} entry hash is pinned as \
                     {expected} but the resolved package hashes to {} — the lockfile \
                     or the package was modified; refusing to build (delete yev.lock \
                     and run `yevc lock` only if you trust the new contents)",
                    pkg.name, pkg.version, pkg.entry_hash
                ));
            }
        }
        if let Some(expected) = &pin.sha256 {
            let actual = pkg.package_digest();
            if *expected != actual {
                return Err(format!(
                    "yev.lock integrity failure: `{}` {} SHA-256 digest is pinned as \
                     {expected} but the resolved package digests to {actual} — the \
                     lockfile or the package was modified; refusing to build (delete \
                     yev.lock and run `yevc lock` only if you trust the new contents)",
                    pkg.name, pkg.version
                ));
            }
        }
        if pin.signer != pkg.signer {
            return Err(format!(
                "yev.lock integrity failure: `{}` {} signer changed (pinned: {}, \
                 resolved: {}) — the lockfile or the package was modified; \
                 refusing to build",
                pkg.name,
                pkg.version,
                pin.signer
                    .as_deref()
                    .map(key_fingerprint)
                    .unwrap_or_else(|| "unsigned".to_string()),
                pkg.signer
                    .as_deref()
                    .map(key_fingerprint)
                    .unwrap_or_else(|| "unsigned".to_string()),
            ));
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------
// Workspaces and project context
// ---------------------------------------------------------------------

/// A loaded workspace: root directory/manifest plus every member
/// (directory, manifest). The root package, when the root manifest
/// also declares one, is included in `members` first.
#[derive(Clone)]
pub struct Workspace {
    pub root: std::path::PathBuf,
    pub root_manifest: Manifest,
    pub members: Vec<(std::path::PathBuf, Manifest)>,
}

/// Closure22 stage 9: resolve one section's
/// `{ workspace = true }` declarations of a workspace
/// member against the root `[workspace.dependencies]`:
/// requirement, root-relative path, rename, and the
/// root's `features` / `default-features` / `optional`
/// requests. Member-side features union with the
/// root's; `default-features = false` on either side
/// wins (cargo's rule that a member cannot re-enable
/// defaults the workspace turned off, and vice versa
/// a member may still turn them off itself).
fn inherit_workspace_deps(
    manifest: &mut Manifest,
    root_manifest: &Manifest,
    root: &std::path::Path,
    section: &str,
) -> Result<(), String> {
    let names: Vec<String> = match section {
        "dev-dependencies" => manifest.inherited_dev_dependencies.clone(),
        "build-dependencies" => manifest.inherited_build_dependencies.clone(),
        _ => manifest.inherited_dependencies.clone(),
    };
    let label = match section {
        "dev-dependencies" => "dev-dependency",
        "build-dependencies" => "build-dependency",
        _ => "dependency",
    };
    for name in &names {
        let Some((_, req)) = root_manifest
            .workspace_dependencies
            .iter()
            .find(|(n, _)| n == name)
        else {
            return Err(format!(
                "workspace member `{}` inherits {label} `{name}` but the root [workspace.dependencies] does not declare it",
                manifest.name
            ));
        };
        let req = req.clone();
        let deps = match section {
            "dev-dependencies" => &mut manifest.dev_dependencies,
            "build-dependencies" => &mut manifest.build_dependencies,
            _ => &mut manifest.dependencies,
        };
        for dep in deps.iter_mut() {
            if &dep.0 == name {
                dep.1 = req.clone();
            }
        }
        // A normal optional inherited dependency may
        // already sit in `optional_dependencies` (moved
        // at parse time when the default feature does
        // not enable it); its requirement lives there.
        if section == "dependencies" {
            for dep in manifest.optional_dependencies.iter_mut() {
                if &dep.0 == name {
                    dep.1 = req.clone();
                }
            }
        }
        if let Some((_, real)) = root_manifest
            .renamed_dependencies
            .iter()
            .find(|(a, _)| a == name)
        {
            match manifest
                .renamed_dependencies
                .iter()
                .find(|(a, _)| a == name)
            {
                Some((_, member_real)) if member_real != real => {
                    return Err(format!(
                        "workspace member `{}` renames {label} `{name}` to `{member_real}` but the root renames it to `{real}`",
                        manifest.name
                    ));
                }
                Some(_) => {}
                None => manifest
                    .renamed_dependencies
                    .push((name.clone(), real.clone())),
            }
        }
        if let Some((_, path)) = root_manifest
            .workspace_path_dependencies
            .iter()
            .find(|(n, _)| n == name)
        {
            let absolute = root.join(path);
            let paths = match section {
                "dev-dependencies" => &mut manifest.dev_path_dependencies,
                "build-dependencies" => &mut manifest.build_path_dependencies,
                _ => &mut manifest.path_dependencies,
            };
            if !paths.iter().any(|(n, _)| n == name) {
                paths.push((name.clone(), absolute.to_string_lossy().to_string()));
            }
        }
        // Feature / default-features / optional
        // inheritance (closure22).
        // A plain root declaration (`helper = "^1.0.0"`)
        // has no workspace_dep_features entry: root
        // optional is then false, and the parse-time
        // seed must still drop below.
        let (_, root_features, root_default, root_optional) = root_manifest
            .workspace_dep_features
            .iter()
            .find(|(n, _, _, _)| n == name)
            .cloned()
            .unwrap_or_else(|| (name.clone(), Vec::new(), true, false));
        {
            let requests = match section {
                "dev-dependencies" => &mut manifest.dev_dep_features,
                "build-dependencies" => &mut manifest.build_dep_features,
                _ => &mut manifest.dep_features,
            };
            let request_pos = requests
                .iter()
                .position(|(n, _, _, target)| n == name && target.is_none())
                .or_else(|| requests.iter().position(|(n, _, _, _)| n == name));
            match request_pos.map(|pos| &mut requests[pos]) {
                Some((_, features, default_features, _)) => {
                    for feature in &root_features {
                        if !features.contains(feature) {
                            features.push(feature.clone());
                        }
                    }
                    *default_features &= root_default;
                }
                None => requests.push((name.clone(), root_features, root_default, None)),
            }
            if root_optional {
                match section {
                    "dev-dependencies" => {
                        if !manifest.dev_optional_names.iter().any(|n| n == name) {
                            manifest.dev_optional_names.push(name.clone());
                        }
                    }
                    "build-dependencies" => {
                        if !manifest.build_optional_names.iter().any(|n| n == name) {
                            manifest.build_optional_names.push(name.clone());
                        }
                    }
                    _ => {
                        if !manifest.optional_names.iter().any(|n| n == name) {
                            manifest.optional_names.push(name.clone());
                        }
                        // Not enabled by the member's
                        // default feature (it could not
                        // name it at parse time unless the
                        // member also declared it optional):
                        // move it out of the always-on set.
                        if !manifest.default_optionals.iter().any(|n| n == name) {
                            if let Some(pos) =
                                manifest.dependencies.iter().position(|(n, _)| n == name)
                            {
                                let dep = manifest.dependencies.remove(pos);
                                if !manifest
                                    .optional_dependencies
                                    .iter()
                                    .any(|(n, _)| n == name)
                                {
                                    manifest.optional_dependencies.push(dep);
                                }
                            }
                        }
                    }
                }
            } else {
                // Closure23: the root did not declare it
                // optional. Unless the member declared
                // `optional = true` itself, drop the
                // parse-time seed so the dependency is
                // always-on again — and a member
                // `[features]` entry naming it is then
                // refused by the re-validation in
                // `load_workspace`, as cargo refuses a
                // feature naming a non-optional dep.
                let declared = match section {
                    "dev-dependencies" => &manifest.declared_dev_optional_names,
                    "build-dependencies" => &manifest.declared_build_optional_names,
                    _ => &manifest.declared_optional_names,
                };
                if !declared.iter().any(|n| n == name) {
                    match section {
                        "dev-dependencies" => manifest.dev_optional_names.retain(|n| n != name),
                        "build-dependencies" => manifest.build_optional_names.retain(|n| n != name),
                        _ => manifest.optional_names.retain(|n| n != name),
                    }
                }
            }
        }
    }
    match section {
        "dev-dependencies" => manifest.inherited_dev_dependencies.clear(),
        "build-dependencies" => manifest.inherited_build_dependencies.clear(),
        _ => manifest.inherited_dependencies.clear(),
    }
    Ok(())
}

/// Closure23 stage 9: `inherit_workspace_deps` for
/// `{ workspace = true }` declarations under a
/// `[target.<name>.*-dependencies]` section (normal,
/// dev or build): requirement, rename, root-relative
/// path (keyed by target), feature/default-features
/// union into the target-scoped request, and the
/// root's `optional` choice (unioned with a
/// member-declared `optional = true`).
fn inherit_workspace_target_deps(
    manifest: &mut Manifest,
    root_manifest: &Manifest,
    root: &std::path::Path,
    section: &str,
) -> Result<(), String> {
    let decls: Vec<(String, String)> = match section {
        "dev-dependencies" => manifest.inherited_target_dev_dependencies.clone(),
        "build-dependencies" => manifest.inherited_target_build_dependencies.clone(),
        _ => manifest.inherited_target_dependencies.clone(),
    };
    let label = match section {
        "dev-dependencies" => "dev-dependency",
        "build-dependencies" => "build-dependency",
        _ => "dependency",
    };
    for (target, name) in &decls {
        let Some((_, req)) = root_manifest
            .workspace_dependencies
            .iter()
            .find(|(n, _)| n == name)
        else {
            return Err(format!(
                "workspace member `{}` inherits {label} `{name}` for target `{target}` but the root [workspace.dependencies] does not declare it",
                manifest.name
            ));
        };
        let req = req.clone();
        let (root_features, root_default, root_optional) = root_manifest
            .workspace_dep_features
            .iter()
            .find(|(n, _, _, _)| n == name)
            .map(|(_, f, d, o)| (f.clone(), *d, *o))
            .unwrap_or_else(|| (Vec::new(), true, false));
        // Requirement + effective optional on the
        // target declaration itself, and on the
        // host-visible list when the target matches.
        let target_list = match section {
            "dev-dependencies" => &mut manifest.target_dev_dependencies,
            "build-dependencies" => &mut manifest.target_build_dependencies,
            _ => &mut manifest.target_dependencies,
        };
        let mut member_optional = false;
        for (t, n, r, optional) in target_list.iter_mut() {
            if t == target && n == name {
                *r = req.clone();
                member_optional = *optional;
                *optional = *optional || root_optional;
            }
        }
        let effective_optional = member_optional || root_optional;
        if host_target_matches(target) {
            let host_list = match section {
                "dev-dependencies" => Some(&mut manifest.dev_dependencies),
                "build-dependencies" => Some(&mut manifest.build_dependencies),
                _ => None,
            };
            if let Some(host_list) = host_list {
                for dep in host_list.iter_mut() {
                    if &dep.0 == name {
                        dep.1 = req.clone();
                    }
                }
            }
            match section {
                "dev-dependencies" => {
                    if effective_optional {
                        if !manifest.dev_optional_names.iter().any(|n| n == name) {
                            manifest.dev_optional_names.push(name.clone());
                        }
                    } else if !manifest
                        .declared_dev_optional_names
                        .iter()
                        .any(|n| n == name)
                    {
                        manifest.dev_optional_names.retain(|n| n != name);
                    }
                }
                "build-dependencies" => {
                    if effective_optional {
                        if !manifest.build_optional_names.iter().any(|n| n == name) {
                            manifest.build_optional_names.push(name.clone());
                        }
                    } else if !manifest
                        .declared_build_optional_names
                        .iter()
                        .any(|n| n == name)
                    {
                        manifest.build_optional_names.retain(|n| n != name);
                    }
                }
                _ => {
                    if effective_optional {
                        if !manifest.optional_names.iter().any(|n| n == name) {
                            manifest.optional_names.push(name.clone());
                        }
                    } else if !manifest.declared_optional_names.iter().any(|n| n == name) {
                        manifest.optional_names.retain(|n| n != name);
                    }
                }
            }
        }
        if let Some((_, real)) = root_manifest
            .renamed_dependencies
            .iter()
            .find(|(a, _)| a == name)
        {
            match manifest
                .renamed_dependencies
                .iter()
                .find(|(a, _)| a == name)
            {
                Some((_, member_real)) if member_real != real => {
                    return Err(format!(
                        "workspace member `{}` renames {label} `{name}` to `{member_real}` but the root renames it to `{real}`",
                        manifest.name
                    ));
                }
                Some(_) => {}
                None => manifest
                    .renamed_dependencies
                    .push((name.clone(), real.clone())),
            }
        }
        if let Some((_, path)) = root_manifest
            .workspace_path_dependencies
            .iter()
            .find(|(n, _)| n == name)
        {
            let absolute = root.join(path).to_string_lossy().to_string();
            let target_paths = match section {
                "dev-dependencies" => &mut manifest.target_dev_path_dependencies,
                "build-dependencies" => &mut manifest.target_build_path_dependencies,
                _ => &mut manifest.target_path_dependencies,
            };
            if !target_paths
                .iter()
                .any(|(t, n, _)| t == target && n == name)
            {
                target_paths.push((target.clone(), name.clone(), absolute.clone()));
            }
            if host_target_matches(target) {
                let paths = match section {
                    "dev-dependencies" => &mut manifest.dev_path_dependencies,
                    "build-dependencies" => &mut manifest.build_path_dependencies,
                    _ => &mut manifest.path_dependencies,
                };
                if !paths.iter().any(|(n, _)| n == name) {
                    paths.push((name.clone(), absolute));
                }
            }
        }
        // Feature union into the target-scoped request.
        let requests = match section {
            "dev-dependencies" => &mut manifest.dev_dep_features,
            "build-dependencies" => &mut manifest.build_dep_features,
            _ => &mut manifest.dep_features,
        };
        let request_pos = requests
            .iter()
            .position(|(n, _, _, t)| n == name && t.as_deref() == Some(target.as_str()));
        match request_pos.map(|pos| &mut requests[pos]) {
            Some((_, features, default_features, _)) => {
                for feature in &root_features {
                    if !features.contains(feature) {
                        features.push(feature.clone());
                    }
                }
                *default_features &= root_default;
            }
            None => requests.push((
                name.clone(),
                root_features,
                root_default,
                Some(target.clone()),
            )),
        }
    }
    match section {
        "dev-dependencies" => manifest.inherited_target_dev_dependencies.clear(),
        "build-dependencies" => manifest.inherited_target_build_dependencies.clear(),
        _ => manifest.inherited_target_dependencies.clear(),
    }
    Ok(())
}

/// Load and validate the workspace rooted at `root` (whose manifest
/// declares `[workspace] members`).
pub fn load_workspace(root: &std::path::Path) -> Result<Workspace, String> {
    let root_manifest = read_manifest(root)?;
    validate_manifest_basic(&root_manifest, false)?;
    if !root_manifest.is_workspace() {
        return Err(format!(
            "{} does not declare [workspace] members",
            root.join("yev.toml").display()
        ));
    }
    let root_canon = root
        .canonicalize()
        .map_err(|e| format!("cannot read workspace root {}: {e}", root.display()))?;
    let mut members: Vec<(std::path::PathBuf, Manifest)> = Vec::new();
    if root_manifest.has_name {
        members.push((root.to_path_buf(), root_manifest.clone()));
    }
    for member in &root_manifest.workspace_members {
        let dir = root.join(member);
        if std::fs::symlink_metadata(&dir)
            .map(|m| m.file_type().is_symlink())
            .unwrap_or(false)
        {
            return Err(format!(
                "workspace member `{member}` ({}) is a symlink; refusing it",
                dir.display()
            ));
        }
        let canon = dir.canonicalize().map_err(|e| {
            format!(
                "workspace member `{member}` ({}) cannot be read: {e}",
                dir.display()
            )
        })?;
        if !canon.starts_with(&root_canon) {
            return Err(format!(
                "workspace member `{member}` escapes the workspace root {}",
                root.display()
            ));
        }
        let manifest =
            read_manifest(&dir).map_err(|e| format!("workspace member `{member}`: {e}"))?;
        validate_manifest_basic(&manifest, true)
            .map_err(|e| format!("workspace member `{member}`: {e}"))?;
        if manifest.is_workspace() {
            return Err(format!(
                "workspace member `{member}` declares its own [workspace]; nested workspaces are not supported"
            ));
        }
        // Closure23: two members may declare one
        // package name (like two path sources of one
        // package, closure22): they are distinct
        // graph entries, and a requirement naming
        // the package binds the member whose version
        // satisfies it (refused by name when several
        // do; a path dependency disambiguates).
        if members
            .iter()
            .any(|(d, _)| d.canonicalize().ok().as_ref() == Some(&canon))
        {
            return Err(format!("workspace member `{member}` is listed twice"));
        }
        members.push((dir, manifest));
    }
    // [workspace.dependencies] inheritance: a member's
    // `{ workspace = true }` takes the root requirement
    // (and root-relative path, made absolute) verbatim,
    // for normal (closure17), dev (closure19) and build
    // (closure22) declarations alike; closure22 also
    // inherits the root's feature/default-features
    // (and optional) requests.
    for (_dir, manifest) in members.iter_mut() {
        inherit_workspace_deps(manifest, &root_manifest, root, "dependencies")?;
        inherit_workspace_deps(manifest, &root_manifest, root, "dev-dependencies")?;
        inherit_workspace_deps(manifest, &root_manifest, root, "build-dependencies")?;
        // Closure23: target-section inheritance, then
        // re-validate `[features]` and re-place
        // optional dependencies now that the root's
        // real `optional` choices are known — this is
        // what lets a member feature name a
        // workspace-inherited optional dependency
        // without declaring it optional itself.
        inherit_workspace_target_deps(manifest, &root_manifest, root, "dependencies")?;
        inherit_workspace_target_deps(manifest, &root_manifest, root, "dev-dependencies")?;
        inherit_workspace_target_deps(manifest, &root_manifest, root, "build-dependencies")?;
        finalize_manifest_optionals(manifest)
            .map_err(|e| format!("workspace member `{}`: yev.toml: {e}", manifest.name))?;
        // Closure23 round 2 (audit P5): inheritance
        // replaces the parse-time `*` of a target
        // declaration with the root requirement, which
        // can only now be seen to conflict with another
        // host-matching declaration of the same alias.
        check_host_target_conflicts(manifest)
            .map_err(|e| format!("workspace member `{}`: yev.toml: {e}", manifest.name))?;
    }
    Ok(Workspace {
        root: root.to_path_buf(),
        root_manifest,
        members,
    })
}

/// Find the workspace `dir` belongs to: `dir` itself is a root, or
/// an ancestor declares `dir` as a member. `Ok(None)` for a plain
/// project.
pub fn find_workspace(dir: &std::path::Path) -> Result<Option<Workspace>, String> {
    let manifest = read_manifest(dir)?;
    if manifest.is_workspace() {
        return load_workspace(dir).map(Some);
    }
    let Ok(dir_canon) = dir.canonicalize() else {
        return Ok(None);
    };
    let mut cur = dir_canon.parent().map(|p| p.to_path_buf());
    while let Some(ancestor) = cur {
        if ancestor.join("yev.toml").is_file() {
            if let Ok(ancestor_manifest) = read_manifest(&ancestor) {
                if ancestor_manifest.is_workspace() {
                    let ws = load_workspace(&ancestor)?;
                    if ws
                        .members
                        .iter()
                        .any(|(d, _)| d.canonicalize().ok().as_ref() == Some(&dir_canon))
                    {
                        return Ok(Some(ws));
                    }
                    // An enclosing workspace that does not list this
                    // directory does not claim it; keep walking up.
                }
            }
        }
        cur = ancestor.parent().map(|p| p.to_path_buf());
    }
    Ok(None)
}

#[derive(Clone)]
/// Everything resolution needs for a project directory: its
/// manifest, its workspace (when any), registry search dirs
/// (including vendor directories), workspace-member locals, and the
/// lockfile pins in force.
pub struct ProjectContext {
    /// The directory the user named.
    pub dir: std::path::PathBuf,
    pub manifest: Manifest,
    pub workspace: Option<Workspace>,
    /// Directory holding the shared yev.lock (workspace root or dir).
    pub lock_dir: std::path::PathBuf,
    pub lock: Option<Lockfile>,
    pub extra: Vec<std::path::PathBuf>,
}

impl ProjectContext {
    /// Root manifests for graph resolution: every workspace member,
    /// or just this project.
    pub fn roots(&self) -> Vec<(Manifest, std::path::PathBuf)> {
        match &self.workspace {
            Some(ws) => ws
                .members
                .iter()
                .map(|(dir, m)| (m.clone(), dir.clone()))
                .collect(),
            None => vec![(self.manifest.clone(), self.dir.clone())],
        }
    }

    /// Workspace members as local packages (name -> directory).
    pub fn locals(&self) -> Vec<(String, std::path::PathBuf)> {
        match &self.workspace {
            Some(ws) => ws
                .members
                .iter()
                .map(|(dir, m)| (m.name.clone(), dir.clone()))
                .collect(),
            None => Vec::new(),
        }
    }

    pub fn pins(&self) -> Vec<LockedDep> {
        self.lock
            .as_ref()
            .map(|l| l.deps.clone())
            .unwrap_or_default()
    }
}

pub fn project_context(dir: &std::path::Path) -> Result<ProjectContext, String> {
    let mut manifest = read_manifest(dir)?;
    let workspace = find_workspace(dir)?;
    // Closure17: a workspace member's manifest here is the
    // inheritance-resolved one (root requirement/path and
    // renamed-dependency alias copied in), so the loader
    // and graph agree on what an alias resolves to.
    if let Some(ws) = &workspace {
        if let Ok(dir_canon) = dir.canonicalize() {
            if let Some((_, member)) = ws
                .members
                .iter()
                .find(|(d, _)| d.canonicalize().ok().as_ref() == Some(&dir_canon))
            {
                manifest = member.clone();
            }
        }
    }
    // Closure23: `{ workspace = true }` with no
    // workspace to inherit from is refused by name
    // instead of resolving as requirement `*`.
    if workspace.is_none() {
        let inherited: Vec<&str> = manifest
            .inherited_dependencies
            .iter()
            .chain(manifest.inherited_dev_dependencies.iter())
            .chain(manifest.inherited_build_dependencies.iter())
            .map(|n| n.as_str())
            .chain(
                manifest
                    .inherited_target_dependencies
                    .iter()
                    .chain(manifest.inherited_target_dev_dependencies.iter())
                    .chain(manifest.inherited_target_build_dependencies.iter())
                    .map(|(_, n)| n.as_str()),
            )
            .collect();
        if !inherited.is_empty() {
            return Err(format!(
                "{} declares `{{ workspace = true }}` for {} but is not a workspace member; \
                 declare the dependency directly or add the project to a workspace",
                dir.join("yev.toml").display(),
                inherited
                    .iter()
                    .map(|n| format!("`{n}`"))
                    .collect::<Vec<_>>()
                    .join(", ")
            ));
        }
    }
    let lock_dir = match &workspace {
        Some(ws) => ws.root.clone(),
        None => dir.to_path_buf(),
    };
    let lock = read_lockfile(&lock_dir)?;
    let mut extra: Vec<std::path::PathBuf> = Vec::new();
    let mut push_extra = |p: std::path::PathBuf| {
        if !extra.contains(&p) {
            extra.push(p);
        }
    };
    // Vendor directories first (resolve_package prioritises marked
    // vendor dirs over the network), then project registries.
    push_extra(dir.join("vendor"));
    push_extra(lock_dir.join("vendor"));
    push_extra(dir.join("yev-registry"));
    push_extra(lock_dir.join("yev-registry"));
    Ok(ProjectContext {
        dir: dir.to_path_buf(),
        manifest,
        workspace,
        lock_dir,
        lock,
        extra,
    })
}

/// Resolve the full dependency graph for a project/workspace
/// directory, honouring lock pins, vendor directories, workspace
/// members and path dependencies.
pub fn resolve_project_graph(
    dir: &std::path::Path,
) -> Result<(ProjectContext, Vec<ResolvedPackage>), String> {
    resolve_project_graph_with_features(dir, &[], true)
}

/// As `resolve_project_graph`, with root features requested
/// from the command line (`yevc build --features a,b
/// [--no-default-features]`, closure11). Requested features
/// enable the root manifest's optional dependencies (for a
/// workspace, each root that declares the feature; an
/// unknown feature on every root is an error). With
/// `allow_default` false, the root's `default` feature does
/// not enable its optional dependencies.
pub fn resolve_project_graph_with_features(
    dir: &std::path::Path,
    root_features: &[String],
    allow_default: bool,
) -> Result<(ProjectContext, Vec<ResolvedPackage>), String> {
    let (ctx, resolved, _) = resolve_project_graph_full(dir, root_features, allow_default, false)?;
    Ok((ctx, resolved))
}

/// Closure22 stage 9: which parts of the graph a
/// resolution includes. The pinned graph (what
/// `yev.lock` records, cargo-style) includes dev and
/// build dependencies and pins every optional
/// dependency whether or not an enabled feature
/// turned it on; a normal build graph includes none
/// of those beyond what its features enable.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct GraphOptions {
    pub include_dev: bool,
    pub include_build: bool,
    pub pin_all_optionals: bool,
    /// Closure23 stage 9: pin dependencies declared
    /// for non-host targets too (normal/dev/build,
    /// optional or not), cargo-lock style, so one
    /// `yev.lock` serves every platform. They resolve
    /// and pin in `SCOPE_TARGET_*` scopes and are
    /// never importable on this host.
    pub pin_all_targets: bool,
}

impl GraphOptions {
    /// Historical normal graph only.
    pub fn normal() -> GraphOptions {
        GraphOptions {
            include_dev: false,
            include_build: false,
            pin_all_optionals: false,
            pin_all_targets: false,
        }
    }

    /// The full pinned graph: dev + build + every
    /// optional dependency.
    pub fn pinned() -> GraphOptions {
        GraphOptions {
            include_dev: true,
            include_build: true,
            pin_all_optionals: true,
            pin_all_targets: true,
        }
    }
}

/// Closure22 stage 9: a resolved graph with the scope
/// set of every package (`SCOPE_*` bits). Feature
/// unification was per scope, so e.g. a package
/// reachable normally and as a dev-dependency carries
/// both bits, and an optional dependency enabled only
/// through a dev-requested feature carries `SCOPE_DEV`
/// (plus `SCOPE_OPTIONAL` for its pin) but not
/// `SCOPE_NORMAL` — resolver-v2 separation.
#[derive(Clone, Debug, Default)]
pub struct GraphResolution {
    pub packages: Vec<ResolvedPackage>,
    /// (name, version, dir, scopes) per package; dir is
    /// part of identity so two local sources of one
    /// package at one version keep separate scopes
    /// (closure22 tracks B+C union).
    pub scopes: Vec<(String, String, std::path::PathBuf, u8)>,
}

impl GraphResolution {
    pub fn scopes_of(&self, pkg: &ResolvedPackage) -> u8 {
        self.scopes
            .iter()
            .find(|(n, v, d, _)| n == &pkg.name && v == &pkg.version && d == &pkg.dir)
            .map(|(_, _, _, scopes)| *scopes)
            .unwrap_or(SCOPE_NORMAL)
    }

    pub fn kind_of(&self, pkg: &ResolvedPackage) -> PinKind {
        PinKind::from_scopes(self.scopes_of(pkg))
    }

    /// Closure23: SBOM/audit scope label. A package
    /// reachable only through non-host target
    /// declarations is marked `target-normal` /
    /// `target-dev` / `target-build` /
    /// `target-optional`; one also reachable on this
    /// host keeps its host label.
    pub fn scope_label(&self, pkg: &ResolvedPackage) -> &'static str {
        let scopes = self.scopes_of(pkg);
        if scopes & !SCOPE_TARGET_ANY == 0 && scopes != 0 {
            match PinKind::from_scopes(scopes) {
                PinKind::Normal => "target-normal",
                PinKind::Dev => "target-dev",
                PinKind::Build => "target-build",
                PinKind::Optional => "target-optional",
            }
        } else {
            self.kind_of(pkg).label()
        }
    }

    /// Packages pinned only for non-host targets.
    pub fn target_only(&self) -> Vec<(String, String, std::path::PathBuf)> {
        self.packages
            .iter()
            .filter(|pkg| {
                let scopes = self.scopes_of(pkg);
                scopes != 0 && scopes & !SCOPE_TARGET_ANY == 0
            })
            .map(|pkg| (pkg.name.clone(), pkg.version.clone(), pkg.dir.clone()))
            .collect()
    }

    /// (name, version, dir) triples pinned in the given kind.
    pub fn only_kind(&self, kind: PinKind) -> Vec<(String, String, std::path::PathBuf)> {
        self.packages
            .iter()
            .filter(|pkg| self.kind_of(pkg) == kind)
            .map(|pkg| (pkg.name.clone(), pkg.version.clone(), pkg.dir.clone()))
            .collect()
    }

    pub fn dev_only(&self) -> Vec<(String, String, std::path::PathBuf)> {
        self.only_kind(PinKind::Dev)
    }

    /// Packages visible in a scope mask (normal build:
    /// `SCOPE_NORMAL`; test build:
    /// `SCOPE_NORMAL | SCOPE_DEV`).
    pub fn subset(&self, mask: u8) -> Vec<ResolvedPackage> {
        self.packages
            .iter()
            .filter(|pkg| self.scopes_of(pkg) & mask != 0)
            .cloned()
            .collect()
    }
}

/// Closure21 stage 9: as
/// `resolve_project_graph_with_features`, optionally
/// including the roots' dev-dependencies. Closure22:
/// with `include_dev` this is the full pinned graph
/// (dev + build + all optionals); the second return
/// value names the dev-only (name, version) pairs.
/// With `include_dev` false it is exactly the
/// historical normal graph.
pub fn resolve_project_graph_full(
    dir: &std::path::Path,
    root_features: &[String],
    allow_default: bool,
    include_dev: bool,
) -> Result<
    (
        ProjectContext,
        Vec<ResolvedPackage>,
        Vec<(String, String, std::path::PathBuf)>,
    ),
    String,
> {
    let options = if include_dev {
        GraphOptions::pinned()
    } else {
        GraphOptions::normal()
    };
    let (ctx, graph) = resolve_project_graph_scoped(dir, root_features, allow_default, options)?;
    let dev_only = graph.dev_only();
    Ok((ctx, graph.packages, dev_only))
}

/// Closure22 stage 9: resolve a project's graph with
/// explicit scope options (see `GraphOptions`),
/// honouring lock pins and verifying lock integrity.
pub fn resolve_project_graph_scoped(
    dir: &std::path::Path,
    root_features: &[String],
    allow_default: bool,
    options: GraphOptions,
) -> Result<(ProjectContext, GraphResolution), String> {
    let ctx = project_context(dir)?;
    let graph = resolve_graph_scoped(
        &ctx.roots(),
        &ctx.extra,
        &ctx.locals(),
        &ctx.pins(),
        root_features,
        allow_default,
        options,
    )?;
    if let Some(lock) = &ctx.lock {
        verify_lock_integrity(lock, &graph.packages)?;
    }
    Ok((ctx, graph))
}

/// Closure22 stage 9: the canonical pinned graph for
/// `yev.lock` — default root features, dev + build +
/// every optional dependency. Lock writing, `--locked`
/// staleness, vendor, SBOM and audit all compare
/// against this graph, so a build with CLI features
/// (or `--no-default-features`) neither rewrites the
/// lock's pin kinds nor finds it stale: the optionals
/// a feature would enable are already pinned.
pub fn resolve_project_graph_pinned(
    dir: &std::path::Path,
) -> Result<(ProjectContext, GraphResolution), String> {
    resolve_project_graph_scoped(dir, &[], true, GraphOptions::pinned())
}

struct Constraint {
    req: String,
    required_by: String,
    /// Closure24: the manifest key this requirement
    /// was declared under. Constraints are keyed by
    /// the real package name, so without the alias
    /// two renamed declarations of one package
    /// (intended as two versions) are
    /// indistinguishable from one alias declared
    /// twice for this host (a manifest mistake).
    alias: String,
    /// Local directory when this requirement is a path dependency
    /// or names a workspace member.
    local_dir: Option<std::path::PathBuf>,
    /// Closure23: workspace members declaring this
    /// package name whose versions all satisfy the
    /// requirement, when more than one does: the
    /// constraint is refused by name rather than
    /// silently picking a member.
    ambiguous_locals: Vec<std::path::PathBuf>,
    /// Features the dependent requests on this package, and
    /// whether the package's `default` feature is allowed
    /// (feature unification unions these across dependents
    /// within one scope).
    features: Vec<String>,
    default_features: bool,
    /// Closure22: the single scope this requirement is
    /// reachable in (`SCOPE_*`). One constraint per
    /// scope, so feature requests cannot leak across
    /// scopes (resolver-v2 separation).
    scope: u8,
}

/// Semver compatibility class of a requirement, for multiple
/// -version resolution: major when major > 0, (0, minor) when
/// major is 0 and minor > 0, and (0, 0, patch) under 0.0.x,
/// where every patch is its own incompatible class (cargo's
/// rule; closure12 stage 9). `None` for `*`/dist-tags/legacy
/// requirements, which join any class.
fn requirement_compat_class(req: &str) -> Option<(u64, u64, u64)> {
    if requirement_dist_tag(req).is_some() {
        return None;
    }
    // First version-looking token in the requirement.
    let mut num = String::new();
    let mut started = false;
    for c in req.chars() {
        if c.is_ascii_digit() || (started && c == '.') {
            num.push(c);
            started = true;
        } else if started {
            break;
        }
    }
    let mut parts = num.split('.');
    let major: u64 = parts.next()?.parse().ok()?;
    let minor: u64 = parts.next().and_then(|p| p.parse().ok()).unwrap_or(0);
    let patch: u64 = parts.next().and_then(|p| p.parse().ok()).unwrap_or(0);
    if major > 0 {
        Some((major, 0, 0))
    } else if minor > 0 {
        Some((0, minor, 0))
    } else {
        Some((0, 0, patch))
    }
}

/// Closure22: every optional normal declaration of a
/// manifest as (alias, requirement, target): plain
/// optional dependencies (enabled or not) and
/// optional target dependencies. These pin in the
/// lock whether or not a feature enables them.
/// Closure23: with `include_nonhost`, optional target
/// dependencies for other platforms pin too (in
/// `SCOPE_TARGET_OPTIONAL`).
fn optional_declarations(
    manifest: &Manifest,
    include_nonhost: bool,
) -> Vec<(String, String, Option<String>)> {
    let mut out: Vec<(String, String, Option<String>)> = Vec::new();
    let mut push = |alias: &str, req: &str, target: Option<String>| {
        if manifest.optional_names.iter().any(|n| n == alias)
            && !out
                .iter()
                .any(|(n, r, t)| n == alias && r == req && t == &target)
        {
            out.push((alias.to_string(), req.to_string(), target));
        }
    };
    for (alias, req) in manifest
        .dependencies
        .iter()
        .chain(manifest.optional_dependencies.iter())
    {
        push(alias, req, None);
    }
    for (target, alias, req, optional) in &manifest.target_dependencies {
        if *optional && (host_target_matches(target) || include_nonhost) {
            push(alias, req, Some(target.clone()));
        }
    }
    out
}

/// Closure23: the non-host target scope corresponding
/// to a parent scope: a windows-only dependency of a
/// normal package pins `target-normal`, of a
/// dev-only package `target-dev`, and so on; a
/// target-scoped parent keeps its own scope.
fn target_scope_for(parent_scope: u8) -> u8 {
    match parent_scope {
        SCOPE_DEV => SCOPE_TARGET_DEV,
        SCOPE_BUILD => SCOPE_TARGET_BUILD,
        SCOPE_OPTIONAL | SCOPE_TARGET_OPTIONAL => SCOPE_TARGET_OPTIONAL,
        SCOPE_TARGET_NORMAL | SCOPE_TARGET_DEV | SCOPE_TARGET_BUILD => parent_scope,
        _ => SCOPE_TARGET_NORMAL,
    }
}

/// Closure22 stage 9: the scoped resolver behind
/// `resolve_graph_full` (see its documentation).
#[allow(clippy::too_many_arguments)]
pub fn resolve_graph_scoped(
    roots: &[(Manifest, std::path::PathBuf)],
    extra: &[std::path::PathBuf],
    locals: &[(String, std::path::PathBuf)],
    pins: &[LockedDep],
    root_features: &[String],
    allow_default: bool,
    options: GraphOptions,
) -> Result<GraphResolution, String> {
    // Enabled optional dependencies per root, from the
    // requested features. A feature no root declares is an
    // error; a root that does not declare a feature another
    // root declares simply does not enable it.
    // Always expand the root feature set (even with no
    // command-line features): the root's `default` feature
    // may carry `dep/feature` requests that must reach the
    // graph (closure12 stage 9).
    let mut root_enabled: Vec<FeatureExpansion> = Vec::new();
    {
        let mut any_declared = vec![false; root_features.len()];
        for (manifest, _) in roots {
            let declared: Vec<String> = root_features
                .iter()
                .enumerate()
                .filter(|(i, feature)| {
                    // Declared, an implicit feature naming an
                    // optional dependency (closure12 stage 9),
                    // or a `dep/feature` / `dep?/feature`
                    // request naming a declared dependency
                    // (closure16 stage 9, command-line form).
                    let dep_feature_declared =
                        feature.split_once('/').is_some_and(|(dep_part, _)| {
                            let dep = dep_part.strip_suffix('?').unwrap_or(dep_part);
                            manifest.dependencies.iter().any(|(n, _)| n == dep)
                                || manifest.optional_names.iter().any(|n| n == dep)
                                || manifest
                                    .target_dependencies
                                    .iter()
                                    .any(|(_, n, _, _)| n == dep)
                                // Closure21/22: `--features
                                // devdep/feat` / `builddep/feat`
                                // name dev/build dependencies;
                                // they take effect in their
                                // own scope only.
                                || manifest.dev_dependencies.iter().any(|(n, _)| n == dep)
                                || manifest.build_dependencies.iter().any(|(n, _)| n == dep)
                                || manifest
                                    .target_dev_dependencies
                                    .iter()
                                    .any(|(_, n, _, _)| n == dep)
                                || manifest
                                    .target_build_dependencies
                                    .iter()
                                    .any(|(_, n, _, _)| n == dep)
                        });
                    let has = manifest.features.iter().any(|(n, _)| n == *feature)
                        || manifest.optional_names.iter().any(|n| n == *feature)
                        || manifest.dev_optional_names.iter().any(|n| n == *feature)
                        || manifest.build_optional_names.iter().any(|n| n == *feature)
                        || manifest
                            .target_dev_dependencies
                            .iter()
                            .any(|(_, n, _, optional)| *optional && n == *feature)
                        || manifest
                            .target_build_dependencies
                            .iter()
                            .any(|(_, n, _, optional)| *optional && n == *feature)
                        || dep_feature_declared;
                    if has {
                        any_declared[*i] = true;
                    }
                    has
                })
                .map(|(_, feature)| feature.clone())
                .collect();
            let enabled = expand_features(manifest, &declared, allow_default)
                .map_err(|e| format!("yev.toml: {e}"))?;
            root_enabled.push(enabled);
        }
        for (i, feature) in root_features.iter().enumerate() {
            if !any_declared[i] {
                let names = roots
                    .iter()
                    .map(|(m, _)| format!("`{}`", m.name))
                    .collect::<Vec<_>>()
                    .join(", ");
                return Err(format!(
                    "no root package ({names}) has a feature `{feature}`"
                ));
            }
        }
    }
    let root_names: Vec<&str> = roots.iter().map(|(m, _)| m.name.as_str()).collect();
    // Fixpoint: collect constraints from roots + currently
    // chosen packages, re-pick every version and enabled
    // feature set per scope, repeat until stable.
    // Constraints are rebuilt from scratch each round; a
    // package's enabled optional dependencies (from the
    // previous round's per-scope feature unification)
    // decide which of its optional dependencies
    // contribute constraints in each scope.
    type Chosen = (ResolvedPackage, Vec<(u8, FeatureExpansion)>, u8);
    let mut chosen: Vec<Chosen> = Vec::new();
    let mut resolve_cache: std::collections::HashMap<(String, String, bool), ResolvedPackage> =
        std::collections::HashMap::new();
    for _round in 0..64 {
        let mut constraints: Vec<(String, Constraint)> = Vec::new();
        // One scoped constraint. `decl_scope` selects
        // which declaration's feature request applies
        // (an optional-scope pin of a dev/build
        // declaration still reads that declaration);
        // `extra_dep_features` are the dependent's
        // enabled `dep/feature` requests.
        #[allow(clippy::too_many_arguments)]
        let push_constraint =
            |manifest: &Manifest,
             manifest_dir: &std::path::Path,
             local_source: bool,
             alias: &str,
             req: &str,
             scope: u8,
             decl_scope: u8,
             required_by: &str,
             extra_dep_features: &[(String, String)],
             target: Option<&str>,
             constraints: &mut Vec<(String, Constraint)>| {
                // Closure17: constraints are keyed by the
                // real package name; the alias stays the
                // feature/import name. Path dependencies
                // are declared under the alias, workspace
                // members carry the real name.
                let name = manifest.real_dependency_name(alias).to_string();
                let mut ambiguous_locals: Vec<std::path::PathBuf> = Vec::new();
                let local_dir = if local_source {
                    // Closure23: a target declaration's own
                    // path source wins for its platform.
                    let declared_path = target
                        .and_then(|t| manifest.target_path_dependency(decl_scope, t, alias))
                        .or_else(|| match decl_scope {
                            SCOPE_DEV => manifest
                                .dev_path_dependency(alias)
                                .or_else(|| manifest.path_dependency(alias)),
                            SCOPE_BUILD => manifest
                                .build_path_dependency(alias)
                                .or_else(|| manifest.path_dependency(alias)),
                            _ => manifest.path_dependency(alias),
                        });
                    if let Some(path) = declared_path {
                        Some(manifest_dir.join(path))
                    } else {
                        // Closure23: several workspace
                        // members may declare this name;
                        // the requirement binds the one
                        // whose version satisfies it.
                        let candidates: Vec<std::path::PathBuf> = locals
                            .iter()
                            .filter(|(n, _)| n == &name)
                            .map(|(_, d)| d.clone())
                            .collect();
                        if candidates.len() <= 1 {
                            candidates.into_iter().next()
                        } else {
                            let satisfying: Vec<std::path::PathBuf> = candidates
                                .iter()
                                .filter(|dir| {
                                    read_manifest(dir).is_ok_and(|m| {
                                        requirement_dist_tag(req).is_some()
                                            || requirement_matches(req, &m.version)
                                    })
                                })
                                .cloned()
                                .collect();
                            match satisfying.len() {
                                1 => satisfying.into_iter().next(),
                                0 => candidates.into_iter().next(),
                                _ => {
                                    ambiguous_locals = satisfying;
                                    None
                                }
                            }
                        }
                    }
                } else {
                    None
                };
                let (mut features, default_features) = match target {
                    Some(target) => manifest.dep_feature_request_target(alias, decl_scope, target),
                    None => manifest.dep_feature_request_scope(alias, decl_scope),
                };
                for (dep, feature) in extra_dep_features {
                    if dep == alias && !features.contains(feature) {
                        features.push(feature.clone());
                    }
                }
                let constraint = Constraint {
                    req: req.to_string(),
                    required_by: required_by.to_string(),
                    alias: alias.to_string(),
                    local_dir,
                    ambiguous_locals,
                    features,
                    default_features,
                    scope,
                };
                let duplicate = constraints.iter().any(|(n, c)| {
                    n == &name
                        && c.req == constraint.req
                        && c.alias == constraint.alias
                        && c.scope == constraint.scope
                        && c.features == constraint.features
                        && c.default_features == constraint.default_features
                        && c.local_dir == constraint.local_dir
                        && c.ambiguous_locals == constraint.ambiguous_locals
                        && c.required_by == constraint.required_by
                });
                if !duplicate {
                    constraints.push((name, constraint));
                }
            };
        for (index, (manifest, dir)) in roots.iter().enumerate() {
            let enabled = &root_enabled[index];
            let required_by = format!("`{}`", manifest.name);
            for (alias, req) in effective_dependencies(manifest, Some(&enabled.optionals)) {
                push_constraint(
                    manifest,
                    dir,
                    true,
                    &alias,
                    &req,
                    SCOPE_NORMAL,
                    SCOPE_NORMAL,
                    &required_by,
                    &enabled.dep_features,
                    None,
                    &mut constraints,
                );
            }
            if options.pin_all_optionals {
                // Cargo-style: every optional dependency
                // pins, enabled or not. Closure23: an
                // optional dependency declared only for
                // a non-host target pins target-optional.
                for (alias, req, target) in optional_declarations(manifest, options.pin_all_targets)
                {
                    let scope = match &target {
                        Some(t) if !host_target_matches(t) => SCOPE_TARGET_OPTIONAL,
                        _ => SCOPE_OPTIONAL,
                    };
                    push_constraint(
                        manifest,
                        dir,
                        true,
                        &alias,
                        &req,
                        scope,
                        SCOPE_NORMAL,
                        &required_by,
                        &[],
                        target.as_deref(),
                        &mut constraints,
                    );
                }
            }
            // Root dev/build edges. An optional dev/build
            // dependency joins its scope only when an
            // enabled root feature names it, and pins in
            // the optional scope regardless.
            for (deps, optional_names, scope, label, include) in [
                (
                    &manifest.dev_dependencies,
                    &manifest.dev_optional_names,
                    SCOPE_DEV,
                    "dev-dependency",
                    options.include_dev,
                ),
                (
                    &manifest.build_dependencies,
                    &manifest.build_optional_names,
                    SCOPE_BUILD,
                    "build-dependency",
                    options.include_build || options.pin_all_optionals,
                ),
            ] {
                for (alias, req) in deps {
                    let optional = optional_names.contains(alias);
                    if include && (!optional || enabled.optionals.contains(alias)) {
                        push_constraint(
                            manifest,
                            dir,
                            true,
                            alias,
                            req,
                            scope,
                            scope,
                            &format!("`{}` ({label})", manifest.name),
                            &enabled.dep_features,
                            None,
                            &mut constraints,
                        );
                    }
                    if options.pin_all_optionals && optional {
                        push_constraint(
                            manifest,
                            dir,
                            true,
                            alias,
                            req,
                            SCOPE_OPTIONAL,
                            scope,
                            &required_by,
                            &[],
                            None,
                            &mut constraints,
                        );
                    }
                }
            }
            // Closure23 stage 9: root dependencies
            // declared for non-host targets pin for
            // their platforms (normal/dev/build,
            // optional or not), cargo-lock style. They
            // resolve and pin here and are never
            // importable on this host.
            if options.pin_all_targets {
                for (target, alias, req, optional) in &manifest.target_dependencies {
                    if host_target_matches(target) {
                        continue;
                    }
                    if *optional && !enabled.optionals.contains(alias) {
                        if options.pin_all_optionals {
                            push_constraint(
                                manifest,
                                dir,
                                true,
                                alias,
                                req,
                                SCOPE_TARGET_OPTIONAL,
                                SCOPE_NORMAL,
                                &required_by,
                                &[],
                                Some(target),
                                &mut constraints,
                            );
                        }
                    } else {
                        push_constraint(
                            manifest,
                            dir,
                            true,
                            alias,
                            req,
                            SCOPE_TARGET_NORMAL,
                            SCOPE_NORMAL,
                            &format!("`{}` (target {target})", manifest.name),
                            &enabled.dep_features,
                            Some(target),
                            &mut constraints,
                        );
                    }
                }
                for (decls, scope, decl_scope, label) in [
                    (
                        &manifest.target_dev_dependencies,
                        SCOPE_TARGET_DEV,
                        SCOPE_DEV,
                        "dev-dependency",
                    ),
                    (
                        &manifest.target_build_dependencies,
                        SCOPE_TARGET_BUILD,
                        SCOPE_BUILD,
                        "build-dependency",
                    ),
                ] {
                    for (target, alias, req, optional) in decls {
                        if host_target_matches(target) {
                            continue;
                        }
                        if *optional && !enabled.optionals.contains(alias) {
                            if options.pin_all_optionals {
                                push_constraint(
                                    manifest,
                                    dir,
                                    true,
                                    alias,
                                    req,
                                    SCOPE_TARGET_OPTIONAL,
                                    decl_scope,
                                    &required_by,
                                    &[],
                                    Some(target),
                                    &mut constraints,
                                );
                            }
                        } else {
                            push_constraint(
                                manifest,
                                dir,
                                true,
                                alias,
                                req,
                                scope,
                                decl_scope,
                                &format!("`{}` ({label}, target {target})", manifest.name),
                                &enabled.dep_features,
                                Some(target),
                                &mut constraints,
                            );
                        }
                    }
                }
            }
        }
        for (pkg, expansions, _scopes) in &chosen {
            if !pkg.dir.join("yev.toml").is_file() {
                continue;
            }
            let Ok(dep_manifest) = read_manifest(&pkg.dir) else {
                continue;
            };
            let required_by = format!("`{}` {}", pkg.name, pkg.version);
            for (scope, enabled) in expansions {
                if *scope == SCOPE_OPTIONAL || *scope == SCOPE_TARGET_OPTIONAL {
                    // Reachable only through an unenabled
                    // optional: its whole graph pins in
                    // the optional scope, nothing more.
                    // Closure23: the target-optional form
                    // pins the same graph for its
                    // platform, non-host target
                    // declarations included.
                    let pin_scope = *scope;
                    let all_optionals: std::collections::HashSet<String> =
                        dep_manifest.optional_names.iter().cloned().collect();
                    for (alias, req) in effective_dependencies(&dep_manifest, Some(&all_optionals))
                    {
                        push_constraint(
                            &dep_manifest,
                            &pkg.dir,
                            pkg.local,
                            &alias,
                            &req,
                            pin_scope,
                            SCOPE_NORMAL,
                            &required_by,
                            &[],
                            None,
                            &mut constraints,
                        );
                    }
                    if options.pin_all_targets {
                        for (target, alias, req, _optional) in &dep_manifest.target_dependencies {
                            if host_target_matches(target) {
                                continue;
                            }
                            push_constraint(
                                &dep_manifest,
                                &pkg.dir,
                                pkg.local,
                                alias,
                                req,
                                SCOPE_TARGET_OPTIONAL,
                                SCOPE_NORMAL,
                                &required_by,
                                &[],
                                Some(target),
                                &mut constraints,
                            );
                        }
                    }
                    continue;
                }
                for (alias, req) in effective_dependencies(&dep_manifest, Some(&enabled.optionals))
                {
                    push_constraint(
                        &dep_manifest,
                        &pkg.dir,
                        pkg.local,
                        &alias,
                        &req,
                        *scope,
                        SCOPE_NORMAL,
                        &required_by,
                        &enabled.dep_features,
                        None,
                        &mut constraints,
                    );
                }
                if options.pin_all_optionals {
                    for (alias, req, target) in
                        optional_declarations(&dep_manifest, options.pin_all_targets)
                    {
                        let pin_scope = match &target {
                            Some(t) if !host_target_matches(t) => SCOPE_TARGET_OPTIONAL,
                            _ if *scope & SCOPE_TARGET_ANY != 0 => SCOPE_TARGET_OPTIONAL,
                            _ => SCOPE_OPTIONAL,
                        };
                        push_constraint(
                            &dep_manifest,
                            &pkg.dir,
                            pkg.local,
                            &alias,
                            &req,
                            pin_scope,
                            SCOPE_NORMAL,
                            &required_by,
                            &[],
                            target.as_deref(),
                            &mut constraints,
                        );
                    }
                }
                // Closure23: this package's non-host
                // target dependencies pin in the target
                // scope matching the scope it is
                // reachable in here.
                if options.pin_all_targets {
                    for (target, alias, req, optional) in &dep_manifest.target_dependencies {
                        if host_target_matches(target) {
                            continue;
                        }
                        if *optional && !enabled.optionals.contains(alias) {
                            if options.pin_all_optionals {
                                push_constraint(
                                    &dep_manifest,
                                    &pkg.dir,
                                    pkg.local,
                                    alias,
                                    req,
                                    SCOPE_TARGET_OPTIONAL,
                                    SCOPE_NORMAL,
                                    &required_by,
                                    &[],
                                    Some(target),
                                    &mut constraints,
                                );
                            }
                        } else {
                            push_constraint(
                                &dep_manifest,
                                &pkg.dir,
                                pkg.local,
                                alias,
                                req,
                                target_scope_for(*scope),
                                SCOPE_NORMAL,
                                &format!("{required_by} (target {target})"),
                                &enabled.dep_features,
                                Some(target),
                                &mut constraints,
                            );
                        }
                    }
                }
            }
            // Transitive build-dependencies (closure22):
            // needed to build this package, so they pin
            // in the build scope whatever scope the
            // package itself is in. An optional build
            // dependency joins when any enabled feature
            // set of this package names it. Closure23:
            // a package reachable only for non-host
            // targets pins its build-dependencies
            // target-build, and non-host target
            // build-dependencies pin for their
            // platforms. (Dev-dependencies of non-root
            // packages never participate — cargo's
            // rule, declared in docs/closure23-b.md.)
            if options.include_build || options.pin_all_optionals || options.pin_all_targets {
                let all_dep_features: Vec<(String, String)> = expansions
                    .iter()
                    .flat_map(|(_, e)| e.dep_features.iter().cloned())
                    .collect();
                let parent_host = expansions
                    .iter()
                    .any(|(scope, _)| *scope & !SCOPE_TARGET_ANY != 0);
                let parent_target = expansions
                    .iter()
                    .any(|(scope, _)| *scope & SCOPE_TARGET_ANY != 0);
                for (alias, req) in &dep_manifest.build_dependencies {
                    let optional = dep_manifest.build_optional_names.contains(alias);
                    let enabled_by_feature =
                        expansions.iter().any(|(_, e)| e.optionals.contains(alias));
                    if !optional || enabled_by_feature {
                        if parent_host {
                            push_constraint(
                                &dep_manifest,
                                &pkg.dir,
                                pkg.local,
                                alias,
                                req,
                                SCOPE_BUILD,
                                SCOPE_BUILD,
                                &required_by,
                                &all_dep_features,
                                None,
                                &mut constraints,
                            );
                        }
                        if parent_target && options.pin_all_targets {
                            push_constraint(
                                &dep_manifest,
                                &pkg.dir,
                                pkg.local,
                                alias,
                                req,
                                SCOPE_TARGET_BUILD,
                                SCOPE_BUILD,
                                &required_by,
                                &all_dep_features,
                                None,
                                &mut constraints,
                            );
                        }
                    }
                    if options.pin_all_optionals && optional {
                        push_constraint(
                            &dep_manifest,
                            &pkg.dir,
                            pkg.local,
                            alias,
                            req,
                            if parent_host {
                                SCOPE_OPTIONAL
                            } else {
                                SCOPE_TARGET_OPTIONAL
                            },
                            SCOPE_BUILD,
                            &required_by,
                            &[],
                            None,
                            &mut constraints,
                        );
                    }
                }
                if options.pin_all_targets {
                    for (target, alias, req, optional) in &dep_manifest.target_build_dependencies {
                        if host_target_matches(target) {
                            continue;
                        }
                        let enabled_by_feature =
                            expansions.iter().any(|(_, e)| e.optionals.contains(alias));
                        if *optional && !enabled_by_feature {
                            if options.pin_all_optionals {
                                push_constraint(
                                    &dep_manifest,
                                    &pkg.dir,
                                    pkg.local,
                                    alias,
                                    req,
                                    SCOPE_TARGET_OPTIONAL,
                                    SCOPE_BUILD,
                                    &required_by,
                                    &[],
                                    Some(target),
                                    &mut constraints,
                                );
                            }
                        } else {
                            push_constraint(
                                &dep_manifest,
                                &pkg.dir,
                                pkg.local,
                                alias,
                                req,
                                SCOPE_TARGET_BUILD,
                                SCOPE_BUILD,
                                &format!("{required_by} (target {target})"),
                                &all_dep_features,
                                Some(target),
                                &mut constraints,
                            );
                        }
                    }
                }
            }
        }
        let mut names: Vec<String> = Vec::new();
        for (name, _) in &constraints {
            if !names.contains(name) {
                names.push(name.clone());
            }
        }
        let mut next: Vec<Chosen> = Vec::new();
        for name in &names {
            let cons: Vec<&Constraint> = constraints
                .iter()
                .filter(|(n, _)| n == name)
                .map(|(_, c)| c)
                .collect();
            let describe = |cons: &[&Constraint]| {
                cons.iter()
                    .map(|c| format!("`{}` (required by {})", c.req, c.required_by))
                    .collect::<Vec<_>>()
                    .join(", ")
            };
            // Closure24: a dist-tag beside a
            // host-matching target requirement (or any
            // second declaration of one alias by one
            // manifest in one host scope) is provably
            // incompatible when the registry channel
            // resolves to a version the sibling
            // requirement rejects. Before this, the
            // multi-version partition could mask it:
            // `latest` plain + `^1.0.0` for linux in
            // one manifest, beside another dependent's
            // `^2.0.0`, resolved two versions and the
            // import was ambiguous, blaming the import
            // site for a manifest mistake (the
            // closure23r2 P5 remainder). The channel
            // version comes from the registry
            // (`resolve_package` on the tag, cached);
            // a lock pin satisfying every sibling
            // requirement is honoured instead, exactly
            // as resolution honours it, so a locked
            // graph stays reproducible when the
            // channel later moves. Renamed aliases are
            // distinct declarations and never grouped;
            // optional/target-only scopes are not
            // host-visible and keep pinning as before;
            // a tag that cannot resolve at all is left
            // to the normal resolution error.
            {
                let mut groups: Vec<(&str, &str, u8, Vec<&Constraint>)> = Vec::new();
                for c in cons.iter().copied().filter(|c| {
                    c.local_dir.is_none()
                        && matches!(c.scope, SCOPE_NORMAL | SCOPE_DEV | SCOPE_BUILD)
                }) {
                    match groups.iter_mut().find(|(by, alias, scope, _)| {
                        *by == c.required_by && *alias == c.alias && *scope == c.scope
                    }) {
                        Some((_, _, _, group)) => group.push(c),
                        None => groups.push((
                            c.required_by.as_str(),
                            c.alias.as_str(),
                            c.scope,
                            vec![c],
                        )),
                    }
                }
                for (required_by, alias, _scope, group) in &groups {
                    let tags: Vec<&str> = group
                        .iter()
                        .filter_map(|c| requirement_dist_tag(&c.req))
                        .collect();
                    let ranged: Vec<&Constraint> = group
                        .iter()
                        .copied()
                        .filter(|c| requirement_dist_tag(&c.req).is_none())
                        .collect();
                    if tags.is_empty() || (ranged.is_empty() && tags.len() < 2) {
                        continue;
                    }
                    // Lock proof first: a pin satisfying
                    // every ranged sibling requirement
                    // is the version resolution picks.
                    if pins.iter().filter(|pin| pin.name == *name).any(|pin| {
                        ranged
                            .iter()
                            .all(|c| requirement_matches(&c.req, &pin.version))
                    }) {
                        continue;
                    }
                    let mut channel: Vec<(&str, String)> = Vec::new();
                    for tag in &tags {
                        if channel.iter().any(|(t, _)| t == tag) {
                            continue;
                        }
                        let cache_key = (name.clone(), format!("@{tag}"), false);
                        let pkg = match resolve_cache.get(&cache_key) {
                            Some(pkg) => pkg.clone(),
                            None => match resolve_package(name, Some(tag), extra) {
                                Ok(pkg) => {
                                    resolve_cache.insert(cache_key, pkg.clone());
                                    pkg
                                }
                                Err(_) => continue,
                            },
                        };
                        channel.push((tag, pkg.version.clone()));
                    }
                    for (tag, version) in &channel {
                        for sibling in &ranged {
                            if !requirement_matches(&sibling.req, version) {
                                return Err(format!(
                                    "dependency `{alias}` of {required_by} is declared \
                                     more than once for this host with incompatible \
                                     requirements: `{tag}` and `{}` both apply on \
                                     this host, and channel `{tag}` currently \
                                     resolves to {version} in the registry, which \
                                     does not satisfy `{}`; align the requirements, \
                                     or rename one declaration (`<alias> = \
                                     {{ package = \"{name}\", version = \"...\" }}`) \
                                     if two versions are intended",
                                    sibling.req, sibling.req
                                ));
                            }
                        }
                        for (other_tag, other_version) in &channel {
                            if other_tag != tag && other_version != version {
                                return Err(format!(
                                    "dependency `{alias}` of {required_by} is declared \
                                     more than once for this host with incompatible \
                                     requirements: channels `{tag}` ({version}) and \
                                     `{other_tag}` ({other_version}) both apply on \
                                     this host and resolve to different versions in \
                                     the registry; align the requirements, or rename \
                                     one declaration if two versions are intended"
                                ));
                            }
                        }
                    }
                }
            }
            // Per-scope feature unification for this
            // package, per resolved version (closure12
            // stage 9, closure22 scopes): within a
            // scope, the union of features requested by
            // dependents whose requirement this version
            // satisfies; default allowed if any of those
            // dependents allows it. The dev scope also
            // unions the normal requests (a test build
            // sees normal + dev); no other scope leaks
            // into another, so a dev-requested feature
            // cannot enable an optional dependency in
            // the normal graph (resolver-v2).
            let expansions_for = |pkg: &ResolvedPackage,
                                  cons: &[&Constraint]|
             -> Result<Vec<(u8, FeatureExpansion)>, String> {
                let mut scopes_present: Vec<u8> = Vec::new();
                for c in cons {
                    if !scopes_present.contains(&c.scope) {
                        scopes_present.push(c.scope);
                    }
                }
                scopes_present.sort_unstable();
                let mut expansions = Vec::new();
                for scope in scopes_present {
                    let mut requested: Vec<String> = Vec::new();
                    let mut allow_default = false;
                    // Closure23: a target scope also
                    // unions the same kind's host
                    // requests (and target-dev unions
                    // target-normal + normal + dev, like
                    // dev unions normal on this host).
                    let related: &[u8] = match scope {
                        SCOPE_DEV => &[SCOPE_DEV, SCOPE_NORMAL],
                        SCOPE_TARGET_NORMAL => &[SCOPE_TARGET_NORMAL, SCOPE_NORMAL],
                        SCOPE_TARGET_DEV => &[
                            SCOPE_TARGET_DEV,
                            SCOPE_TARGET_NORMAL,
                            SCOPE_DEV,
                            SCOPE_NORMAL,
                        ],
                        SCOPE_TARGET_BUILD => &[SCOPE_TARGET_BUILD, SCOPE_BUILD],
                        SCOPE_TARGET_OPTIONAL => &[SCOPE_TARGET_OPTIONAL, SCOPE_OPTIONAL],
                        _ => &[scope],
                    };
                    for c in cons.iter().filter(|c| related.contains(&c.scope)) {
                        for f in &c.features {
                            if !requested.contains(f) {
                                requested.push(f.clone());
                            }
                        }
                        allow_default |= c.default_features;
                    }
                    let expansion = if pkg.dir.join("yev.toml").is_file() {
                        match read_manifest(&pkg.dir) {
                            Ok(m) => expand_features(&m, &requested, allow_default)
                                .map_err(|e| format!("dependency `{name}` {}: {e}", pkg.version))?,
                            Err(_) if requested.is_empty() => FeatureExpansion::default(),
                            Err(e) => return Err(e),
                        }
                    } else if requested.is_empty() {
                        FeatureExpansion::default()
                    } else {
                        return Err(format!(
                            "dependency `{name}` {} has no manifest, so feature(s) {} cannot be enabled",
                            pkg.version,
                            requested.join(", ")
                        ));
                    };
                    expansions.push((scope, expansion));
                }
                Ok(expansions)
            };
            let scopes_of =
                |cons: &[&Constraint]| -> u8 { cons.iter().fold(0u8, |acc, c| acc | c.scope) };
            let mut registry_only: Option<Vec<&Constraint>> = None;
            // Closure22: local sources are distinct
            // graph entries. Constraints partition by
            // the local directory they declared (a path
            // dependency's tree, or the workspace
            // member); two sources of one package —
            // even at one version — resolve side by
            // side, and the loader's plain-import
            // assignment keeps their declarations
            // apart. A constraint with no local source
            // (a registry requirement from a published
            // dependent) joins the one local source
            // whose version satisfies it; when none
            // does, it resolves from the registry as
            // its own entry below, and when several
            // do, the ambiguity is refused by name
            // rather than silently picking a tree.
            // Closure23: a requirement several
            // same-name workspace members satisfy is
            // refused by name.
            for c in &cons {
                if c.ambiguous_locals.len() > 1 {
                    return Err(format!(
                        "requirement `{}` for `{name}` (required by {}) is \
                         satisfied by {} workspace members declaring `{name}` ({}); \
                         declare a path dependency naming the intended member",
                        c.req,
                        c.required_by,
                        c.ambiguous_locals.len(),
                        c.ambiguous_locals
                            .iter()
                            .map(|dir| dir.display().to_string())
                            .collect::<Vec<_>>()
                            .join(", ")
                    ));
                }
            }
            let mut local_groups: Vec<(std::path::PathBuf, Vec<&Constraint>)> = Vec::new();
            let mut registry_cons: Vec<&Constraint> = Vec::new();
            for c in &cons {
                match &c.local_dir {
                    Some(dir) => {
                        let canon = dir.canonicalize().unwrap_or_else(|_| dir.clone());
                        match local_groups
                            .iter_mut()
                            .find(|(d, _)| d.canonicalize().unwrap_or_else(|_| d.clone()) == canon)
                        {
                            Some((_, group)) => group.push(c),
                            None => local_groups.push((dir.clone(), vec![c])),
                        }
                    }
                    None => registry_cons.push(c),
                }
            }
            if !local_groups.is_empty() {
                let mut local_pkgs: Vec<(ResolvedPackage, Vec<&Constraint>)> = Vec::new();
                for (dir, group) in &local_groups {
                    let cache_key = (name.clone(), dir.display().to_string(), true);
                    let pkg = match resolve_cache.get(&cache_key) {
                        Some(pkg) => pkg.clone(),
                        None => {
                            let pkg = resolve_local_package(dir, name)?;
                            resolve_cache.insert(cache_key, pkg.clone());
                            pkg
                        }
                    };
                    for c in group {
                        if !requirement_matches(&c.req, &pkg.version) {
                            return Err(format!(
                                "local package `{name}` {} at {} does not satisfy \
                                 requirement `{}` (required by {})",
                                pkg.version,
                                dir.display(),
                                c.req,
                                c.required_by
                            ));
                        }
                    }
                    local_pkgs.push((pkg, group.clone()));
                }
                let mut remaining: Vec<&Constraint> = Vec::new();
                for c in registry_cons {
                    let satisfying: Vec<usize> = local_pkgs
                        .iter()
                        .enumerate()
                        .filter(|(_, (pkg, _))| requirement_matches(&c.req, &pkg.version))
                        .map(|(index, _)| index)
                        .collect();
                    match satisfying.len() {
                        1 => local_pkgs[satisfying[0]].1.push(c),
                        0 => remaining.push(c),
                        _ => {
                            return Err(format!(
                                "requirement `{}` for `{name}` (required by {}) is \
                                 satisfied by {} local sources ({}); declare a path \
                                 dependency naming the intended source",
                                c.req,
                                c.required_by,
                                satisfying.len(),
                                satisfying
                                    .iter()
                                    .map(|index| { local_pkgs[*index].0.dir.display().to_string() })
                                    .collect::<Vec<_>>()
                                    .join(", ")
                            ));
                        }
                    }
                }
                for (pkg, group) in &local_pkgs {
                    let expansions = expansions_for(pkg, group)?;
                    next.push((pkg.clone(), expansions, scopes_of(group)));
                }
                if remaining.is_empty() {
                    continue;
                }
                // Fall through to registry resolution
                // for the constraints no local source
                // satisfies, as a further distinct
                // entry of the same package.
                registry_only = Some(remaining);
            }
            let cons = registry_only.unwrap_or(cons);
            if root_names.contains(&name.as_str())
                && cons.iter().any(|c| {
                    matches!(
                        c.scope,
                        SCOPE_NORMAL | SCOPE_OPTIONAL | SCOPE_TARGET_NORMAL | SCOPE_TARGET_OPTIONAL
                    )
                })
            {
                // Closure22: a registry dev/build
                // dependency on the root itself is
                // allowed (below); a normal/optional one
                // is still a self-dependency.
                return Err(format!(
                    "package `{name}` depends on itself (requirements: {})",
                    describe(&cons)
                ));
            }
            // Registry/vendor resolution. First try one version
            // for every requirement; on conflict, partition by
            // compatibility class and resolve one per class.
            let resolve_group = |group: &[&Constraint],
                                 cache: &mut std::collections::HashMap<
                (String, String, bool),
                ResolvedPackage,
            >|
             -> Result<String, String> {
                let reqs: Vec<&str> = group.iter().map(|c| c.req.as_str()).collect();
                let exacts: Vec<String> =
                    reqs.iter().filter_map(|r| requirement_exact(r)).collect();
                let mut tags: Vec<&str> = Vec::new();
                for req in &reqs {
                    if let Some(tag) = requirement_dist_tag(req) {
                        if !tags.contains(&tag) {
                            tags.push(tag);
                        }
                    }
                }
                // A lock pin satisfying this group wins,
                // whatever graph it was pinned for: the
                // lock is one unified resolution
                // (closure22; loader visibility, not pin
                // honoring, keeps dev/build/optional
                // packages out of a normal build).
                for pin in pins.iter().filter(|p| &p.name == name) {
                    if reqs.iter().all(|r| {
                        requirement_dist_tag(r).is_some() || requirement_matches(r, &pin.version)
                    }) {
                        return Ok(pin.version.clone());
                    }
                }
                if !tags.is_empty() {
                    let mut picked: Option<String> = None;
                    for tag in &tags {
                        let cache_key = (name.clone(), format!("@{tag}"), false);
                        let pkg = match cache.get(&cache_key) {
                            Some(pkg) => pkg.clone(),
                            None => {
                                let pkg = resolve_package(name, Some(tag), extra).map_err(|e| {
                                    format!("dependency `{name}` {tag} ({}): {e}", describe(group))
                                })?;
                                cache.insert(cache_key, pkg.clone());
                                pkg
                            }
                        };
                        match &picked {
                            None => picked = Some(pkg.version.clone()),
                            Some(existing) if *existing != pkg.version => {
                                return Err(format!(
                                    "conflicting requirements for `{name}`: {} — channels \
                                     resolve to different versions ({existing} vs {})",
                                    describe(group),
                                    pkg.version
                                ));
                            }
                            _ => {}
                        }
                    }
                    let picked = picked.expect("at least one tag");
                    if !reqs.iter().all(|r| {
                        requirement_dist_tag(r).is_some() || requirement_matches(r, &picked)
                    }) {
                        return Err(format!(
                            "conflicting requirements for `{name}`: {} — channel version \
                             {picked} does not satisfy all of them",
                            describe(group)
                        ));
                    }
                    return Ok(picked);
                }
                if !exacts.is_empty() {
                    let exact = exacts[0].clone();
                    if !reqs.iter().all(|r| requirement_matches(r, &exact)) {
                        return Err(format!(
                            "conflicting requirements for `{name}`: {} — no single \
                             version satisfies all of them",
                            describe(group)
                        ));
                    }
                    return Ok(exact);
                }
                let versions = available_versions(name, extra)
                    .map_err(|e| format!("dependency `{name}` ({}): {e}", describe(group)))?;
                best_satisfying(&versions, &reqs).cloned().ok_or_else(|| {
                    format!(
                        "conflicting requirements for `{name}`: {} — no published \
                         version satisfies all of them (available: {})",
                        describe(group),
                        if versions.is_empty() {
                            "none".to_string()
                        } else {
                            versions.join(", ")
                        }
                    )
                })
            };
            let versions: Vec<String> = match resolve_group(&cons, &mut resolve_cache) {
                Ok(v) => vec![v],
                Err(single_err) => {
                    // Partition by compatibility class;
                    // class-less requirements (`*`, dist-tags)
                    // join the first class group, or form their
                    // own when every requirement is class-less.
                    let mut groups: Vec<(Option<(u64, u64, u64)>, Vec<&Constraint>)> = Vec::new();
                    for c in &cons {
                        let class = requirement_compat_class(&c.req);
                        match groups.iter_mut().find(|(k, _)| *k == class) {
                            Some((_, g)) => g.push(c),
                            None => groups.push((class, vec![c])),
                        }
                    }
                    let classed = groups.iter().filter(|(k, _)| k.is_some()).count();
                    // Closure24: one classed group plus
                    // a dist-tag group also partitions
                    // (renamed aliases `^1.0.0` beside
                    // `latest` are two intended
                    // versions); the same-alias
                    // same-manifest form was already
                    // refused above when the channel
                    // proves it incompatible, so this
                    // cannot mask that manifest mistake.
                    let has_tag = cons.iter().any(|c| requirement_dist_tag(&c.req).is_some());
                    if classed == 0 || (classed < 2 && !has_tag) {
                        return Err(single_err);
                    }
                    if let Some(pos) = groups.iter().position(|(k, _)| k.is_none()) {
                        let (_, loose) = groups.remove(pos);
                        // A dist-tag names one channel version;
                        // it cannot join a class group blindly.
                        if loose.iter().any(|c| requirement_dist_tag(&c.req).is_some()) {
                            groups.push((None, loose));
                        } else {
                            groups[0].1.extend(loose);
                        }
                    }
                    let mut picked: Vec<String> = Vec::new();
                    for (_, group) in &groups {
                        let v = resolve_group(group, &mut resolve_cache)
                            .map_err(|_| single_err.clone())?;
                        if !picked.contains(&v) {
                            picked.push(v);
                        }
                    }
                    picked
                }
            };
            for version in versions {
                let cache_key = (name.clone(), version.clone(), false);
                let pkg = match resolve_cache.get(&cache_key) {
                    Some(pkg) => pkg.clone(),
                    None => {
                        let pkg = resolve_package(name, Some(&version), extra).map_err(|e| {
                            format!("dependency `{name}` {version} ({}): {e}", describe(&cons))
                        })?;
                        resolve_cache.insert(cache_key, pkg.clone());
                        pkg
                    }
                };
                // Only dependents whose requirement this
                // version satisfies unify features onto it.
                let version_cons: Vec<&Constraint> = cons
                    .iter()
                    .copied()
                    .filter(|c| {
                        requirement_dist_tag(&c.req).is_some()
                            || requirement_matches(&c.req, &pkg.version)
                    })
                    .collect();
                let effective_cons = if version_cons.is_empty() {
                    &cons
                } else {
                    &version_cons
                };
                let expansions = expansions_for(&pkg, effective_cons)?;
                next.push((pkg, expansions, scopes_of(effective_cons)));
            }
        }
        next.sort_by(|a, b| {
            a.0.name
                .cmp(&b.0.name)
                .then(a.0.version.cmp(&b.0.version))
                .then(a.0.dir.cmp(&b.0.dir))
        });
        let stable = next.len() == chosen.len()
            && next.iter().zip(chosen.iter()).all(|(a, b)| {
                a.0.name == b.0.name
                    && a.0.version == b.0.version
                    && a.0.dir == b.0.dir
                    && a.0.local == b.0.local
                    && a.1 == b.1
                    && a.2 == b.2
            });
        chosen = next;
        if stable {
            let scopes = chosen
                .iter()
                .map(|(pkg, _, scopes)| {
                    (
                        pkg.name.clone(),
                        pkg.version.clone(),
                        pkg.dir.clone(),
                        *scopes,
                    )
                })
                .collect();
            return Ok(GraphResolution {
                packages: chosen.into_iter().map(|(pkg, _, _)| pkg).collect(),
                scopes,
            });
        }
    }
    Err("dependency resolution did not converge (conflicting requirements?)".to_string())
}

/// Closure22: `resolve_dependency_graph` with scope
/// options and an explicit root directory (path
/// dependencies resolve against it).
pub fn resolve_dependency_graph_scoped(
    root: &Manifest,
    root_dir: &std::path::Path,
    extra: &[std::path::PathBuf],
    options: GraphOptions,
) -> Result<GraphResolution, String> {
    resolve_graph_scoped(
        &[(root.clone(), root_dir.to_path_buf())],
        extra,
        &[],
        &[],
        &[],
        true,
        options,
    )
}

// ---- SBOM ----

pub struct SbomComponent {
    pub name: String,
    pub version: String,
    pub license: Option<String>,
    /// SHA-256 over the canonical package payload (name/version/
    /// entry/entry-hash/file hashes): one digest for the package.
    pub package_digest: String,
    pub entry_sha256: String,
    pub signer: Option<String>,
    /// Closure23 stage 9: dependency edges keyed by
    /// (name, version, scope) of the resolved
    /// component they point at — not by name alone,
    /// so with several versions (or scopes) of one
    /// package an edge points at the version its
    /// declaration's requirement actually resolved to.
    pub dependencies: Vec<(String, String, String)>,
    /// Closure22 stage 9: which graph this component
    /// belongs to — "root", "normal", "dev", "build"
    /// or "optional" (pinned but not enabled);
    /// closure23 adds "target-normal" / "target-dev" /
    /// "target-build" / "target-optional" for packages
    /// pinned only for non-host targets. The SBOM
    /// covers the full pinned graph, marked.
    pub scope: String,
}

impl SbomComponent {
    /// CycloneDX bom-ref; non-normal components carry
    /// their scope so a dev copy of the root package
    /// itself does not collide with the root ref.
    fn bom_ref(&self) -> String {
        if self.scope == "normal" || self.scope == "root" {
            format!("pkg:yev/{}@{}", self.name, self.version)
        } else {
            format!(
                "pkg:yev/{}@{}?scope={}",
                self.name, self.version, self.scope
            )
        }
    }
}

/// Closure23: resolve one declared dependency to the
/// SBOM edge (name, version, scope) it resolved to in
/// `graph`: candidates are the resolved packages of
/// the real name whose version satisfies the
/// declaration's requirement; ties break toward the
/// declaration's class (a build declaration points at
/// the build-scoped copy, a target declaration at the
/// target-scoped copy, and so on), then by version.
fn sbom_edge(
    manifest: &Manifest,
    alias: &str,
    req: &str,
    class: &str,
    graph: &GraphResolution,
) -> Option<(String, String, String)> {
    let real = manifest.real_dependency_name(alias);
    let mut candidates: Vec<&ResolvedPackage> = graph
        .packages
        .iter()
        .filter(|pkg| {
            pkg.name == real
                && (requirement_dist_tag(req).is_some() || requirement_matches(req, &pkg.version))
        })
        .collect();
    if candidates.is_empty() {
        // A local/path source may resolve outside the
        // requirement text (`*`); fall back to any
        // resolved copy of the name.
        candidates = graph
            .packages
            .iter()
            .filter(|pkg| pkg.name == real)
            .collect();
    }
    let class_rank = |pkg: &ResolvedPackage| -> usize {
        let scopes = graph.scopes_of(pkg);
        let hit = match class {
            "dev" => scopes & (SCOPE_DEV | SCOPE_TARGET_DEV) != 0,
            "build" => scopes & (SCOPE_BUILD | SCOPE_TARGET_BUILD) != 0,
            "optional" => scopes & (SCOPE_OPTIONAL | SCOPE_TARGET_OPTIONAL) != 0,
            "target" => scopes & SCOPE_TARGET_ANY != 0,
            "target-dev" => scopes & SCOPE_TARGET_DEV != 0,
            "target-build" => scopes & SCOPE_TARGET_BUILD != 0,
            "target-optional" => scopes & SCOPE_TARGET_OPTIONAL != 0,
            _ => scopes & SCOPE_NORMAL != 0,
        };
        if hit {
            0
        } else {
            1
        }
    };
    candidates.sort_by(|a, b| {
        class_rank(a)
            .cmp(&class_rank(b))
            .then_with(|| compare_versions(&b.version, &a.version))
            .then_with(|| a.dir.cmp(&b.dir))
    });
    candidates.first().map(|pkg| {
        (
            pkg.name.clone(),
            pkg.version.clone(),
            graph.scope_label(pkg).to_string(),
        )
    })
}

/// Closure23: every SBOM edge a manifest declares.
/// The root declares normal, optional, dev, build
/// and every target declaration; a non-root package
/// declares normal, optional, build and target
/// normal/build (its dev-dependencies never
/// participate — cargo's rule).
fn sbom_edges(
    manifest: &Manifest,
    is_root: bool,
    graph: &GraphResolution,
) -> Vec<(String, String, String)> {
    let mut edges: Vec<(String, String, String)> = Vec::new();
    let mut push = |alias: &str, req: &str, class: &str| {
        if let Some(edge) = sbom_edge(manifest, alias, req, class, graph) {
            if !edges.contains(&edge) {
                edges.push(edge);
            }
        }
    };
    for (alias, req) in &manifest.dependencies {
        let class = if manifest.optional_names.contains(alias) {
            "optional"
        } else {
            "normal"
        };
        push(alias, req, class);
    }
    for (alias, req) in &manifest.optional_dependencies {
        push(alias, req, "optional");
    }
    if is_root {
        for (alias, req) in &manifest.dev_dependencies {
            push(alias, req, "dev");
        }
    }
    for (alias, req) in &manifest.build_dependencies {
        push(alias, req, "build");
    }
    for (target, alias, req, optional) in &manifest.target_dependencies {
        let class = if *optional {
            if host_target_matches(target) {
                "optional"
            } else {
                "target-optional"
            }
        } else if host_target_matches(target) {
            "normal"
        } else {
            "target"
        };
        push(alias, req, class);
    }
    if is_root {
        for (target, alias, req, optional) in &manifest.target_dev_dependencies {
            if host_target_matches(target) {
                continue; // already a dev edge above
            }
            push(
                alias,
                req,
                if *optional {
                    "target-optional"
                } else {
                    "target-dev"
                },
            );
        }
    }
    for (target, alias, req, optional) in &manifest.target_build_dependencies {
        if host_target_matches(target) {
            continue; // already a build edge above
        }
        push(
            alias,
            req,
            if *optional {
                "target-optional"
            } else {
                "target-build"
            },
        );
    }
    edges.sort();
    edges
}

fn component_for_package(
    pkg: &ResolvedPackage,
    scope: &str,
    graph: &GraphResolution,
) -> SbomComponent {
    let (license, dependencies) = match read_manifest(&pkg.dir) {
        Ok(m) => (m.license.clone(), sbom_edges(&m, false, graph)),
        Err(_) => (None, Vec::new()),
    };
    let entry_rel = pkg
        .entry
        .strip_prefix(&pkg.dir)
        .map(|p| p.to_string_lossy().replace('\\', "/"))
        .unwrap_or_default();
    let payload = canonical_package_payload(
        &pkg.name,
        &pkg.version,
        &entry_rel,
        &pkg.entry_hash,
        &pkg.files,
    );
    SbomComponent {
        name: pkg.name.clone(),
        version: pkg.version.clone(),
        license,
        package_digest: sha256_hex(&payload),
        entry_sha256: pkg.entry_sha256.clone(),
        signer: pkg.signer.clone(),
        dependencies,
        scope: scope.to_string(),
    }
}

/// Closure22 stage 9: `sbom_components` over the full
/// pinned graph — dev, build and optional components
/// included and marked with their scope. Closure23:
/// non-host target components included and marked
/// `target-*`, and every dependency edge is keyed by
/// the resolved (name, version, scope).
pub fn sbom_components_scoped(
    root: &Manifest,
    root_dir: &std::path::Path,
    graph: &GraphResolution,
) -> Result<(SbomComponent, Vec<SbomComponent>), String> {
    let root_files = collect_package_files(root_dir, false)?;
    let entry_bytes = std::fs::read(root_dir.join(&root.entry)).unwrap_or_default();
    let payload = canonical_package_payload(
        &root.name,
        &root.version,
        &root.entry,
        &fnv_hash(&entry_bytes),
        &root_files,
    );
    let root_component = SbomComponent {
        name: root.name.clone(),
        version: root.version.clone(),
        license: root.license.clone(),
        package_digest: sha256_hex(&payload),
        entry_sha256: sha256_hex(&entry_bytes),
        signer: None,
        dependencies: sbom_edges(root, true, graph),
        scope: "root".to_string(),
    };
    Ok((
        root_component,
        graph
            .packages
            .iter()
            .map(|pkg| component_for_package(pkg, graph.scope_label(pkg), graph))
            .collect(),
    ))
}

fn sbom_component_json(c: &SbomComponent, bom_ref: &str) -> String {
    let license = match &c.license {
        Some(l) => format!(
            ",\"licenses\":[{{\"license\":{{\"name\":\"{}\"}}}}]",
            json_escape(l)
        ),
        None => String::new(),
    };
    let signer_props = match &c.signer {
        Some(key) => format!(
            "{{\"name\":\"yev:signer-public-key\",\"value\":\"{key}\"}},\
             {{\"name\":\"yev:signer-fingerprint\",\"value\":\"{}\"}}",
            key_fingerprint(key)
        ),
        None => "{\"name\":\"yev:signed\",\"value\":\"false\"}".to_string(),
    };
    format!(
        "{{\"type\":\"library\",\"bom-ref\":\"{}\",\"name\":\"{}\",\"version\":\"{}\",\
         \"purl\":\"pkg:yev/{}@{}\",\"hashes\":[{{\"alg\":\"SHA-256\",\"content\":\"{}\"}},\
         {{\"alg\":\"SHA-256\",\"content\":\"{}\"}}]{license},\"properties\":[{signer_props},\
         {{\"name\":\"yev:scope\",\"value\":\"{}\"}}]}}",
        json_escape(bom_ref),
        json_escape(&c.name),
        json_escape(&c.version),
        json_escape(&c.name),
        json_escape(&c.version),
        c.package_digest,
        c.entry_sha256,
        json_escape(&c.scope)
    )
}

/// Closure23: bom-refs for every component, with a
/// digest suffix when two components would otherwise
/// share a ref (same name+version+scope from two
/// local sources).
fn sbom_bom_refs<'a>(
    root: &'a SbomComponent,
    deps: &'a [SbomComponent],
) -> Vec<(&'a SbomComponent, String)> {
    let all: Vec<&SbomComponent> = std::iter::once(root).chain(deps.iter()).collect();
    all.iter()
        .map(|c| {
            let base = c.bom_ref();
            let dup = all.iter().filter(|other| other.bom_ref() == base).count() > 1;
            let bom_ref = if dup {
                let sep = if base.contains('?') { "&" } else { "?" };
                format!("{base}{sep}digest={}", &c.package_digest[..16])
            } else {
                base
            };
            (*c, bom_ref)
        })
        .collect()
}

/// CycloneDX 1.5 JSON SBOM (deterministic: no timestamp/serial).
/// Closure23: dependency edges resolve by
/// (name, version, scope), so an edge to one of
/// several versions of a package points at that
/// version's bom-ref.
pub fn sbom_cyclonedx(root: &SbomComponent, deps: &[SbomComponent], tool_version: &str) -> String {
    let refs = sbom_bom_refs(root, deps);
    let ref_of = |c: &SbomComponent| -> String {
        refs.iter()
            .find(|(other, _)| std::ptr::eq(*other, c))
            .map(|(_, r)| r.clone())
            .unwrap_or_else(|| c.bom_ref())
    };
    let components: Vec<String> = deps
        .iter()
        .map(|c| sbom_component_json(c, &ref_of(c)))
        .collect();
    let mut dependency_entries = Vec::new();
    let mut entry_for = |c: &SbomComponent| {
        let dep_refs: Vec<String> = c
            .dependencies
            .iter()
            .filter_map(|(name, version, scope)| {
                deps.iter()
                    .find(|d| &d.name == name && &d.version == version && &d.scope == scope)
                    .or_else(|| {
                        deps.iter()
                            .find(|d| &d.name == name && &d.version == version)
                    })
            })
            .map(|d| format!("\"{}\"", json_escape(&ref_of(d))))
            .collect();
        dependency_entries.push(format!(
            "{{\"ref\":\"{}\",\"dependsOn\":[{}]}}",
            json_escape(&ref_of(c)),
            dep_refs.join(",")
        ));
    };
    entry_for(root);
    for dep in deps {
        entry_for(dep);
    }
    format!(
        "{{\n  \"bomFormat\": \"CycloneDX\",\n  \"specVersion\": \"1.5\",\n  \"version\": 1,\
         \x20 \"metadata\": {{\"tools\": [{{\"vendor\": \"YEV\", \"name\": \"yevc\", \"version\": \"{}\"}}], \
         \"component\": {}}},\n  \"components\": [{}],\n  \"dependencies\": [{}]\n}}\n",
        json_escape(tool_version),
        sbom_component_json(root, &ref_of(root)),
        components.join(","),
        dependency_entries.join(",")
    )
}

/// SPDX 2.3 JSON SBOM (deterministic: fixed creation time is the
/// epoch, documented here rather than pretending a real timestamp).
/// Closure22: each package carries a `yev:scope=...`
/// comment (root/normal/dev/build/optional); SPDXIDs
/// stay name-only unless a name repeats (multiple
/// versions, or a dev copy of the root), when version
/// and scope disambiguate. Closure23: relationships
/// resolve by (name, version, scope), and an ID that
/// still collides (same name+version+scope, two
/// sources) gains a digest suffix.
pub fn sbom_spdx(root: &SbomComponent, deps: &[SbomComponent], tool_version: &str) -> String {
    let all: Vec<&SbomComponent> = std::iter::once(root).chain(deps.iter()).collect();
    let spdx_id = |c: &SbomComponent| -> String {
        if all.iter().filter(|other| other.name == c.name).count() > 1 {
            let base = format!(
                "SPDXRef-Package-{}-{}-{}",
                c.name,
                c.version.replace('.', "-"),
                c.scope
            );
            let dup = all
                .iter()
                .filter(|other| {
                    other.name == c.name && other.version == c.version && other.scope == c.scope
                })
                .count()
                > 1;
            if dup {
                format!("{base}-{}", &c.package_digest[..16])
            } else {
                base
            }
        } else {
            format!("SPDXRef-Package-{}", c.name)
        }
    };
    let package_json = |c: &SbomComponent| {
        format!(
            "{{\"name\":\"{}\",\"SPDXID\":\"{}\",\"versionInfo\":\"{}\",\
             \"downloadLocation\":\"NOASSERTION\",\"filesAnalyzed\":false,\
             \"licenseConcluded\":\"{}\",\"comment\":\"yev:scope={}\",\
             \"checksums\":[{{\"algorithm\":\"SHA256\",\
             \"checksumValue\":\"{}\"}}],\"externalRefs\":[{{\"referenceCategory\":\"PACKAGE-MANAGER\",\
             \"referenceType\":\"purl\",\"referenceLocator\":\"pkg:yev/{}@{}\"}}]}}",
            json_escape(&c.name),
            json_escape(&spdx_id(c)),
            json_escape(&c.version),
            json_escape(c.license.as_deref().unwrap_or("NOASSERTION")),
            json_escape(&c.scope),
            c.package_digest,
            json_escape(&c.name),
            json_escape(&c.version)
        )
    };
    let packages: Vec<String> = all.iter().map(|c| package_json(c)).collect();
    let mut relationships = vec![format!(
        "{{\"spdxElementId\":\"SPDXRef-DOCUMENT\",\"relationshipType\":\"DESCRIBES\",\
         \"relatedSpdxElement\":\"{}\"}}",
        json_escape(&spdx_id(root))
    )];
    for c in &all {
        for (name, version, scope) in &c.dependencies {
            if let Some(dep) = deps
                .iter()
                .find(|d| &d.name == name && &d.version == version && &d.scope == scope)
                .or_else(|| {
                    deps.iter()
                        .find(|d| &d.name == name && &d.version == version)
                })
            {
                relationships.push(format!(
                    "{{\"spdxElementId\":\"{}\",\"relationshipType\":\"DEPENDS_ON\",\
                     \"relatedSpdxElement\":\"{}\"}}",
                    json_escape(&spdx_id(c)),
                    json_escape(&spdx_id(dep))
                ));
            }
        }
    }
    format!(
        "{{\n  \"spdxVersion\": \"SPDX-2.3\",\n  \"dataLicense\": \"CC0-1.0\",\
         \"SPDXID\": \"SPDXRef-DOCUMENT\",\
         \"name\": \"{}-{}\",\
         \"documentNamespace\": \"https://yev.example/sbom/{}-{}-{}\",\
         \"creationInfo\": {{\"created\": \"1970-01-01T00:00:00Z\", \"creators\": [\"Tool: yevc-{}\"]}},\
         \"packages\": [{}],\
         \"relationships\": [{}]\n}}\n",
        json_escape(&root.name),
        json_escape(&root.version),
        json_escape(&root.name),
        json_escape(&root.version),
        root.package_digest,
        json_escape(tool_version),
        packages.join(","),
        relationships.join(",")
    )
}

// ---- audit ----

#[derive(Clone, Debug)]
pub struct AuditFinding {
    pub severity: &'static str, // "error" | "warning" | "info"
    pub code: &'static str,
    pub message: String,
}

/// Closure22: `audit_project` returning the scoped
/// pinned graph, so callers can report per-scope
/// counts.
pub fn audit_project_scoped(
    dir: &std::path::Path,
    extra: &[std::path::PathBuf],
) -> Result<(Manifest, GraphResolution, Vec<AuditFinding>), String> {
    let manifest = read_manifest(dir)?;
    let mut findings: Vec<AuditFinding> = Vec::new();
    let mut push = |severity, code, message: String| {
        findings.push(AuditFinding {
            severity,
            code,
            message,
        })
    };
    if !manifest.has_name || !manifest.has_version || !manifest.has_entry {
        push(
            "warning",
            "manifest-incomplete",
            "yev.toml does not declare name, version and entry in [package]".into(),
        );
    }
    if !valid_package_name(&manifest.name) {
        push(
            "error",
            "manifest-name",
            format!("invalid package name `{}`", manifest.name),
        );
    }
    if !valid_version(&manifest.version) {
        push(
            "error",
            "manifest-version",
            format!("invalid version `{}`", manifest.version),
        );
    }
    if manifest.license.is_none() {
        push(
            "warning",
            "no-license",
            "yev.toml declares no license; SBOM will report NOASSERTION".into(),
        );
    }
    // Closure23 (spec §15.2/§15.3): a declared build
    // script and its permissions surface in the
    // security analysis before any build runs it.
    if let Some(script) = &manifest.build_script {
        push(
            "warning",
            "build-script",
            format!(
                "build script `{script}` runs code at build time only with explicit \
                 approval (--allow-build-scripts); OS sandbox: {}; \
                 permissions: {}{}",
                build_sandbox_decision(),
                if manifest.build_permissions.is_empty() {
                    "log, storage-write (default)".to_string()
                } else {
                    manifest.build_permissions.join(", ")
                },
                if manifest.build_includes.is_empty() {
                    String::new()
                } else {
                    format!(
                        "; generated output included into the entry: {}",
                        manifest.build_includes.join(", ")
                    )
                }
            ),
        );
        if !dir.join(script).is_file() {
            push(
                "error",
                "build-script-missing",
                format!("build script {script} does not exist"),
            );
        }
    }
    let entry_path = dir.join(&manifest.entry);
    if !entry_path.is_file() {
        push(
            "error",
            "entry-missing",
            format!("entry {} does not exist", entry_path.display()),
        );
    }
    // Secret-looking files anywhere in the publishable tree. They
    // are excluded from publishing, but a signing key or .env inside
    // the project is one `git add .` away from leaking.
    fn scan_secrets(base: &std::path::Path, dir: &std::path::Path, out: &mut Vec<String>) {
        let Ok(entries) = std::fs::read_dir(dir) else {
            return;
        };
        for entry in entries.filter_map(|e| e.ok()) {
            let name = entry.file_name().to_string_lossy().to_string();
            let Ok(file_type) = entry.file_type() else {
                continue;
            };
            if file_type.is_dir() {
                if !matches!(name.as_str(), ".git" | "build" | "target" | "vendor") {
                    scan_secrets(base, &entry.path(), out);
                }
            } else if file_type.is_file()
                && (name == ".env"
                    || name.starts_with(".env.")
                    || name.ends_with(".keystore")
                    || name.ends_with(".yevkey"))
            {
                out.push(
                    entry
                        .path()
                        .strip_prefix(base)
                        .unwrap()
                        .to_string_lossy()
                        .replace('\\', "/"),
                );
            }
        }
    }
    let mut secrets = Vec::new();
    scan_secrets(dir, dir, &mut secrets);
    secrets.sort();
    for secret in &secrets {
        push(
            "warning",
            "secret-file",
            format!(
                "`{secret}` looks like a secret; it is excluded from publishing but should not live in the project tree"
            ),
        );
    }
    let _ = extra; // resolution sources come from the project context
    let (audit_ctx, graph) = match resolve_project_graph_pinned(dir) {
        Ok((ctx, graph)) => (Some(ctx), graph),
        Err(e) => {
            push("error", "dependency", e);
            (None, GraphResolution::default())
        }
    };
    let deps = &graph.packages;
    for dep in deps {
        let scope = graph.scope_label(dep);
        if dep.local {
            push(
                "info",
                "local",
                format!(
                    "{scope} dependency `{} {}` is a local workspace/path package ({})",
                    dep.name,
                    dep.version,
                    dep.dir.display()
                ),
            );
            continue;
        }
        match &dep.signer {
            Some(key) => push(
                "info",
                "signed",
                format!(
                    "{scope} dependency `{} {}` signed by {} (verified)",
                    dep.name,
                    dep.version,
                    key_fingerprint(key)
                ),
            ),
            None => push(
                "warning",
                "unsigned",
                format!(
                    "{scope} dependency `{} {}` is unsigned (hashes verified, publisher not authenticated)",
                    dep.name, dep.version
                ),
            ),
        }
    }
    // Lockfile drift / tampering (shared workspace lock included).
    if let Some(ctx) = &audit_ctx {
        match &ctx.lock {
            None => {
                if !manifest.dependencies.is_empty()
                    || !manifest.optional_dependencies.is_empty()
                    || !manifest.dev_dependencies.is_empty()
                    || !manifest.build_dependencies.is_empty()
                    || !manifest.target_dependencies.is_empty()
                    || !manifest.target_dev_dependencies.is_empty()
                    || !manifest.target_build_dependencies.is_empty()
                {
                    push(
                        "warning",
                        "no-lockfile",
                        "no yev.lock; run `yevc build` to pin exact dependency hashes".into(),
                    );
                }
            }
            Some(lock) => {
                if let Err(e) = verify_lock_integrity(lock, deps) {
                    push("error", "lockfile-integrity", e);
                } else if let Some(reason) = lock_staleness_scoped(ctx, lock, &graph) {
                    push(
                        "error",
                        "lockfile-drift",
                        format!("yev.lock is stale: {reason}"),
                    );
                }
            }
        }
    }
    Ok((manifest, graph, findings))
}

// ---- bench statistics ----

#[derive(Clone, Debug)]
pub struct BenchStats {
    pub runs: usize,
    pub min_ms: f64,
    pub median_ms: f64,
    pub mean_ms: f64,
    pub p95_ms: f64,
    pub max_ms: f64,
    pub stddev_ms: f64,
}

pub fn bench_stats(samples_ms: &[f64]) -> Option<BenchStats> {
    if samples_ms.is_empty() {
        return None;
    }
    let mut sorted = samples_ms.to_vec();
    sorted.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let n = sorted.len();
    let mean = sorted.iter().sum::<f64>() / n as f64;
    let median = if n % 2 == 1 {
        sorted[n / 2]
    } else {
        (sorted[n / 2 - 1] + sorted[n / 2]) / 2.0
    };
    let p95_idx = ((0.95 * n as f64).ceil() as usize).clamp(1, n) - 1;
    let variance = sorted.iter().map(|s| (s - mean).powi(2)).sum::<f64>() / n as f64;
    Some(BenchStats {
        runs: n,
        min_ms: sorted[0],
        median_ms: median,
        mean_ms: mean,
        p95_ms: sorted[p95_idx],
        max_ms: sorted[n - 1],
        stddev_ms: variance.sqrt(),
    })
}

// ---- trace / debugger instrumentation ----

// ---------------------------------------------------------------------
// CLI completion commands (spec chapter 22): init / remove / update /
// lock / package / clean / doctor / inspect / generate / sign.
// `run` lives in main.rs because it needs the compiler pipeline; the
// rest of the logic is here so it is testable without a process.
// Errors carry the process exit code main.rs should return:
// 1 = the operation was refused / check failed, 2 = usage or I/O.
// ---------------------------------------------------------------------

#[derive(Debug)]
pub struct ToolError {
    pub code: u8,
    pub message: String,
}

impl ToolError {
    fn refused(message: impl Into<String>) -> Self {
        ToolError {
            code: 1,
            message: message.into(),
        }
    }
    fn io(message: impl Into<String>) -> Self {
        ToolError {
            code: 2,
            message: message.into(),
        }
    }
}

impl std::fmt::Display for ToolError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}", self.message)
    }
}

type ToolResult<T> = Result<T, ToolError>;

/// Closure23 round 2 (stage-9 audit P5): one alias
/// declared more than once for this host — under two
/// host-matching targets (`[target.linux.dependencies]`
/// and `[target.unix.dependencies]` on a Linux host),
/// or plainly and under a host-matching target — with
/// requirements no single version can satisfy is a
/// manifest error naming the alias, both sections and
/// both requirements. Before this it resolved as two
/// versions of the package and the import was
/// ambiguous, which blamed the import site for a
/// manifest mistake. Compatible overlapping
/// declarations (`^1.0.0` plain, `>=1.2.0 <1.5.0` for
/// linux) still unify to one version, as cargo
/// unifies them; declarations for targets that do
/// not match this host are untouched (each pins for
/// its own platform). The same check covers the
/// dev/build declaration classes (where a second
/// host-matching declaration was already a duplicate
/// error at parse time, so this is the inherited /
/// constructed-manifest form of that rule) and two
/// host-matching target declarations naming different
/// path sources for one alias, which likewise cannot
/// both be the source an import loads.
pub fn check_host_target_conflicts(m: &Manifest) -> Result<(), String> {
    // (section label, alias, requirement) per
    // declaration class; normal, dev and build are
    // separate classes because resolver-v2 separation
    // lets one alias resolve at different versions in
    // different classes.
    let mut classes: Vec<(&str, Vec<(String, String, String)>)> = Vec::new();
    let mut normal: Vec<(String, String, String)> = Vec::new();
    for (alias, req) in m.dependencies.iter().chain(m.optional_dependencies.iter()) {
        // The empty requirement is the parse-time
        // placeholder of a plain optional declaration
        // whose real requirement sits in
        // `dependencies`; it declares nothing itself.
        if req.is_empty() {
            continue;
        }
        if !normal
            .iter()
            .any(|(label, a, r)| label == "[dependencies]" && a == alias && r == req)
        {
            normal.push(("[dependencies]".to_string(), alias.clone(), req.clone()));
        }
    }
    for (target, alias, req, _optional) in &m.target_dependencies {
        if host_target_matches(target) {
            normal.push((
                format!("[target.{target}.dependencies]"),
                alias.clone(),
                req.clone(),
            ));
        }
    }
    classes.push(("dependency", normal));
    for (label, section, decls) in [
        (
            "dev-dependency",
            "dev-dependencies",
            &m.target_dev_dependencies,
        ),
        (
            "build-dependency",
            "build-dependencies",
            &m.target_build_dependencies,
        ),
    ] {
        let host_decls = decls
            .iter()
            .filter(|(target, _, _, _)| host_target_matches(target))
            .map(|(target, alias, req, _)| {
                (
                    format!("[target.{target}.{section}]"),
                    alias.clone(),
                    req.clone(),
                )
            })
            .collect();
        classes.push((label, host_decls));
    }
    for (label, decls) in &classes {
        for (index, (section_a, alias, req_a)) in decls.iter().enumerate() {
            for (section_b, alias_b, req_b) in &decls[index + 1..] {
                if alias != alias_b {
                    continue;
                }
                if !requirements_compatible(req_a, req_b) {
                    return Err(format!(
                        "{} {label} `{alias}` is declared more than once for this host \
                         with incompatible requirements: {section_a} `{req_a}` and \
                         {section_b} `{req_b}` both apply on this host, so no single \
                         version of `{alias}` can satisfy both; align the requirements, \
                         or rename one declaration (`<alias> = {{ package = \"{alias}\", \
                         version = \"...\" }}`) if two versions are intended",
                        if m.has_name {
                            format!("package `{}`:", m.name)
                        } else {
                            "yev.toml:".to_string()
                        }
                    ));
                }
            }
        }
    }
    // Two host-matching target declarations naming
    // different path trees for one alias: the loader
    // can only load one of them, so this is the same
    // manifest mistake in source form. Paths are
    // compared lexically; an absolute (workspace-
    // inherited) path is never compared against a
    // relative one, since they may name the same tree.
    let normalize = |path: &str| -> String {
        let mut parts: Vec<&str> = Vec::new();
        for part in path.split('/') {
            match part {
                "" | "." => {}
                ".." => match parts.last() {
                    Some(&"..") | None => parts.push(".."),
                    Some(_) => {
                        parts.pop();
                    }
                },
                other => parts.push(other),
            }
        }
        let joined = parts.join("/");
        if path.starts_with('/') {
            format!("/{joined}")
        } else {
            joined
        }
    };
    for (label, section, paths) in [
        ("dependency", "dependencies", &m.target_path_dependencies),
        (
            "dev-dependency",
            "dev-dependencies",
            &m.target_dev_path_dependencies,
        ),
        (
            "build-dependency",
            "build-dependencies",
            &m.target_build_path_dependencies,
        ),
    ] {
        let host_paths: Vec<(&String, &String, &String)> = paths
            .iter()
            .filter(|(target, _, _)| host_target_matches(target))
            .map(|(target, alias, path)| (target, alias, path))
            .collect();
        for (index, (target_a, alias, path_a)) in host_paths.iter().enumerate() {
            for (target_b, alias_b, path_b) in &host_paths[index + 1..] {
                if alias != alias_b
                    || path_a.starts_with('/') != path_b.starts_with('/')
                    || normalize(path_a) == normalize(path_b)
                {
                    continue;
                }
                return Err(format!(
                    "{} {label} `{alias}` is declared for two host-matching targets \
                     with different path sources: [target.{target_a}.{section}] \
                     `path = \"{path_a}\"` and [target.{target_b}.{section}] \
                     `path = \"{path_b}\"` both apply on this host, so an import of \
                     `{alias}` cannot load both trees; point both declarations at \
                     one tree, or rename one declaration",
                    if m.has_name {
                        format!("package `{}`:", m.name)
                    } else {
                        "yev.toml:".to_string()
                    }
                ));
            }
        }
    }
    Ok(())
}

/// The same manifest validation build/publish apply, for tools that
/// only have tools.rs in scope.
pub fn validate_manifest_basic(m: &Manifest, require_declared: bool) -> Result<(), String> {
    // A virtual workspace root declares no [package] at all.
    let virtual_workspace = m.is_workspace() && !m.has_name && !m.has_version && !m.has_entry;
    if require_declared && !virtual_workspace && (!m.has_name || !m.has_version || !m.has_entry) {
        return Err("yev.toml must declare name, version and entry in [package]".to_string());
    }
    if !virtual_workspace {
        if !valid_package_name(&m.name) {
            return Err(format!(
                "invalid package name `{}` in yev.toml (letters, digits, `-`, `_` only)",
                m.name
            ));
        }
        if !valid_version(&m.version) {
            return Err(format!(
                "invalid version `{}` in yev.toml (no `/` or `..`)",
                m.version
            ));
        }
        let entry = std::path::Path::new(&m.entry);
        if entry.is_absolute()
            || entry
                .components()
                .any(|c| matches!(c, std::path::Component::ParentDir))
        {
            return Err(format!(
                "entry `{}` in yev.toml must be a relative path inside the project",
                m.entry
            ));
        }
    }
    // Closure22: dev/build/optional/workspace
    // declarations validate like normal ones.
    for (dep_name, dep_req) in m
        .dependencies
        .iter()
        .chain(m.optional_dependencies.iter())
        .chain(m.dev_dependencies.iter())
        .chain(m.build_dependencies.iter())
        .chain(m.workspace_dependencies.iter())
    {
        if !valid_package_name(dep_name) {
            return Err(format!(
                "invalid dependency name `{dep_name}` in yev.toml (letters, digits, `-`, `_` only)"
            ));
        }
        if requirement_exact(dep_req).is_none() && requirement_dist_tag(dep_req).is_none() {
            parse_requirement(dep_req).map_err(|e| {
                format!("invalid dependency `{dep_name} = \"{dep_req}\"` in yev.toml: {e}")
            })?;
        }
    }
    // Closure23: target declarations validate like
    // plain ones, host-matching or not (a non-host
    // requirement now pins, so a malformed one must
    // refuse here, not at another platform's build).
    for (target, dep_name, dep_req, _optional) in m
        .target_dependencies
        .iter()
        .chain(m.target_dev_dependencies.iter())
        .chain(m.target_build_dependencies.iter())
    {
        validate_target(target)?;
        if !valid_package_name(dep_name) {
            return Err(format!(
                "invalid dependency name `{dep_name}` in yev.toml (letters, digits, `-`, `_` only)"
            ));
        }
        if requirement_exact(dep_req).is_none() && requirement_dist_tag(dep_req).is_none() {
            parse_requirement(dep_req).map_err(|e| {
                format!(
                    "invalid dependency `{dep_name} = \"{dep_req}\"` for target `{target}` in yev.toml: {e}"
                )
            })?;
        }
    }
    // Closure23: the build script must be a relative
    // path inside the project (it runs with approval;
    // it may not point outside the tree it ships in).
    if let Some(script) = &m.build_script {
        let path = std::path::Path::new(script);
        if script.is_empty()
            || path.is_absolute()
            || path
                .components()
                .any(|c| matches!(c, std::path::Component::ParentDir))
        {
            return Err(format!(
                "build script `{script}` in yev.toml must be a relative path inside the project"
            ));
        }
    }
    for (alias, real) in &m.renamed_dependencies {
        if !valid_package_name(real) {
            return Err(format!(
                "dependency `{alias}` renames to invalid package name `{real}` in yev.toml"
            ));
        }
    }
    for (dep_name, path) in m
        .path_dependencies
        .iter()
        .chain(m.dev_path_dependencies.iter())
        .chain(m.build_path_dependencies.iter())
        .map(|(n, p)| (n, p))
        .chain(
            m.target_path_dependencies
                .iter()
                .chain(m.target_dev_path_dependencies.iter())
                .chain(m.target_build_path_dependencies.iter())
                .map(|(_, n, p)| (n, p)),
        )
    {
        if path.is_empty() {
            return Err(format!(
                "path dependency `{dep_name}` in yev.toml has an empty path"
            ));
        }
    }
    for member in &m.workspace_members {
        let path = std::path::Path::new(member);
        if member.is_empty()
            || path.is_absolute()
            || path
                .components()
                .any(|c| matches!(c, std::path::Component::ParentDir))
        {
            return Err(format!(
                "workspace member `{member}` in yev.toml must be a relative path inside the workspace root"
            ));
        }
    }
    // Closure23 round 2: a `[build] include` name is
    // a generated file inside the build script's
    // output directory; it may not escape it (the
    // loader enforces the same on the canonical path,
    // so a symlink out of the output directory also
    // refuses).
    for include in &m.build_includes {
        let path = std::path::Path::new(include);
        if include.is_empty()
            || path.is_absolute()
            || path
                .components()
                .any(|c| matches!(c, std::path::Component::ParentDir))
        {
            return Err(format!(
                "[build] include `{include}` in yev.toml must be a relative path inside \
                 the build script output directory (build/build-out/{}-{})",
                m.name, m.version
            ));
        }
    }
    if !m.build_includes.is_empty() && m.build_script.is_none() {
        return Err(
            "yev.toml declares [build] include but no build script ([package] build / \
             [build] script / [scripts] build) to generate the included files"
                .to_string(),
        );
    }
    // Closure23 round 2 (audit P5), as at parse time:
    // a manifest assembled or inherited after parsing
    // is checked on the same terms.
    check_host_target_conflicts(m)?;
    Ok(())
}

/// A manifest that may be published: a real package (not a virtual
/// workspace root) whose dependencies all carry a version
/// requirement registry consumers can resolve. A path-only
/// dependency has nothing to resolve against once published.
pub fn validate_publishable(m: &Manifest) -> Result<(), String> {
    if !m.has_name || !m.has_version || !m.has_entry {
        return Err(
            "yev.toml must declare name, version and entry in [package] to publish \
             (a virtual workspace root is not a package)"
                .to_string(),
        );
    }
    // Closure23: a workspace-inherited declaration
    // has no requirement of its own to publish.
    if !m.inherited_dependencies.is_empty()
        || !m.inherited_dev_dependencies.is_empty()
        || !m.inherited_build_dependencies.is_empty()
        || !m.inherited_target_dependencies.is_empty()
        || !m.inherited_target_dev_dependencies.is_empty()
        || !m.inherited_target_build_dependencies.is_empty()
    {
        return Err(
            "yev.toml declares `{ workspace = true }` dependencies; publish from the \
             workspace member after inheritance, with explicit version requirements"
                .to_string(),
        );
    }
    for (name, req) in m.dependencies.iter().chain(m.optional_dependencies.iter()) {
        if req.trim() == "*" && m.path_dependency(name).is_some() {
            return Err(format!(
                "dependency `{name}` is path-only; add a version requirement \
                 (`{name} = {{ version = \"...\", path = \"...\" }}`) before publishing"
            ));
        }
    }
    // Closure22: build-dependencies ship with the
    // package (consumers resolve them), so a path-only
    // build-dependency is unpublishable like a normal
    // one. Dev-dependencies are stripped on publish
    // and may stay path-only.
    for (name, req) in &m.build_dependencies {
        if req.trim() == "*" && m.build_path_dependency(name).is_some() {
            return Err(format!(
                "build-dependency `{name}` is path-only; add a version requirement \
                 (`{name} = {{ version = \"...\", path = \"...\" }}`) before publishing"
            ));
        }
    }
    // Closure23: target normal/build declarations
    // ship and pin on their platforms, so a path-only
    // one is unpublishable like a plain one. (Target
    // dev-dependencies are stripped, like dev.)
    for (target, name, req, _optional) in m
        .target_dependencies
        .iter()
        .chain(m.target_build_dependencies.iter())
    {
        if req.trim() == "*"
            && (m
                .target_path_dependency(SCOPE_NORMAL, target, name)
                .is_some()
                || m.target_path_dependency(SCOPE_BUILD, target, name)
                    .is_some())
        {
            return Err(format!(
                "dependency `{name}` for target `{target}` is path-only; add a version \
                 requirement before publishing"
            ));
        }
    }
    Ok(())
}

/// Closure23 stage 9: the `yev.toml` text to publish
/// for the project at `dir`. A workspace member's
/// `{ workspace = true }` declarations are rewritten
/// explicit (inherited requirement, features,
/// default-features, optional, rename; path stripped)
/// in the published copy, as cargo rewrites them, so
/// consumers never see inheritance they cannot
/// resolve. A plain project's text is unchanged.
pub fn publish_manifest_text(dir: &std::path::Path) -> Result<String, String> {
    let text = std::fs::read_to_string(dir.join("yev.toml"))
        .map_err(|e| format!("cannot read {}: {e}", dir.join("yev.toml").display()))?;
    let manifest = parse_manifest(&text)?;
    let inherited: Vec<(String, &'static str, Option<String>)> = manifest
        .inherited_dependencies
        .iter()
        .map(|n| (n.clone(), "dependencies", None))
        .chain(
            manifest
                .inherited_dev_dependencies
                .iter()
                .map(|n| (n.clone(), "dev-dependencies", None)),
        )
        .chain(
            manifest
                .inherited_build_dependencies
                .iter()
                .map(|n| (n.clone(), "build-dependencies", None)),
        )
        .chain(
            manifest
                .inherited_target_dependencies
                .iter()
                .map(|(t, n)| (n.clone(), "dependencies", Some(t.clone()))),
        )
        .chain(
            manifest
                .inherited_target_dev_dependencies
                .iter()
                .map(|(t, n)| (n.clone(), "dev-dependencies", Some(t.clone()))),
        )
        .chain(
            manifest
                .inherited_target_build_dependencies
                .iter()
                .map(|(t, n)| (n.clone(), "build-dependencies", Some(t.clone()))),
        )
        .collect();
    if inherited.is_empty() {
        return Ok(text);
    }
    let ctx = project_context(dir)?;
    let resolved = &ctx.manifest;
    let mut out = text;
    for (alias, class, target) in inherited {
        let req = declared_dependencies(resolved)
            .into_iter()
            .find(|(n, _, _, t)| n == &alias && t == &target)
            .map(|(_, req, _, _)| req)
            .ok_or_else(|| {
                format!("inherited dependency `{alias}` did not resolve for publishing")
            })?;
        let decl_scope = match class {
            "dev-dependencies" => SCOPE_DEV,
            "build-dependencies" => SCOPE_BUILD,
            _ => SCOPE_NORMAL,
        };
        let (features, allow_default) = match &target {
            Some(target) => resolved.dep_feature_request_target(&alias, decl_scope, target),
            None => resolved.dep_feature_request_scope(&alias, decl_scope),
        };
        let optional = match class {
            "dev-dependencies" => resolved.dev_optional_names.contains(&alias),
            "build-dependencies" => resolved.build_optional_names.contains(&alias),
            _ => resolved.optional_names.contains(&alias),
        };
        let section = match &target {
            Some(target) if target.starts_with("cfg(") => {
                format!("target.'{target}'.{class}")
            }
            Some(target) => format!("target.{target}.{class}"),
            None => class.to_string(),
        };
        let real = resolved.real_dependency_name(&alias);
        out = set_dependency_text_v2(
            &out,
            &alias,
            &req,
            &section,
            Some(&features),
            Some(optional),
            Some(allow_default),
            Some(if real != alias { Some(real) } else { None }),
            Some(None),
        );
    }
    Ok(out)
}

/// Insert or replace `name = "version"` inside the real
/// `[dependencies]` section of a yev.toml text (comments and other
/// sections are preserved). Shared by `add` semantics and `update`.
#[cfg(test)]
pub fn set_dependency_text(text: &str, name: &str, version: &str) -> String {
    set_dependency_text_full(text, name, version, "dependencies", None, None, None)
}

/// Closure21 stage 9: `set_dependency_text` for a named
/// section (`dependencies` or `dev-dependencies`), with
/// optional feature/optional/default-features requests
/// (`yevc add --features a,b [--dev] [--optional]
/// [--no-default-features]`). `None` leaves an existing
/// inline-table key untouched; `Some` sets/replaces it
/// (an empty feature list removes `features`, `Some(false)`
/// removes `optional`, `Some(true)` removes
/// `default-features`). Other inline keys (`package`,
/// `path`, `workspace`) are preserved.
#[allow(clippy::too_many_arguments)]
pub fn set_dependency_text_full(
    text: &str,
    name: &str,
    version: &str,
    section_name: &str,
    features: Option<&[String]>,
    optional: Option<bool>,
    default_features: Option<bool>,
) -> String {
    set_dependency_text_v2(
        text,
        name,
        version,
        section_name,
        features,
        optional,
        default_features,
        None,
        None,
    )
}

/// Closure22 stage 9: `set_dependency_text_full` with
/// rename (`package`) and `path` requests for
/// `yevc add --path/--rename`: `None` leaves an
/// existing key untouched, `Some(None)` removes it,
/// `Some(Some(value))` sets it. A `version` of `"*"`
/// with a path writes the path-only form
/// (`name = { path = "..." }`, no version key).
#[allow(clippy::too_many_arguments)]
pub fn set_dependency_text_v2(
    text: &str,
    name: &str,
    version: &str,
    section_name: &str,
    features: Option<&[String]>,
    optional: Option<bool>,
    default_features: Option<bool>,
    package: Option<Option<&str>>,
    path: Option<Option<&str>>,
) -> String {
    let mut lines: Vec<String> = text.lines().map(|l| l.to_string()).collect();
    let mut section = String::new();
    let mut deps_header: Option<usize> = None;
    let mut existing_line: Option<usize> = None;
    for (i, line) in lines.iter().enumerate() {
        let code = strip_comment(line).trim();
        if code.starts_with('[') && code.ends_with(']') {
            section = code[1..code.len() - 1].trim().to_string();
            if section == section_name {
                deps_header = Some(i);
            }
            continue;
        }
        if section == section_name {
            if let Some((k, _)) = code.split_once('=') {
                if toml_key(k) == name {
                    existing_line = Some(i);
                }
            }
        }
    }
    // Build the entry, preserving unknown-to-us inline
    // keys of an existing declaration.
    let mut parts: Vec<String> = Vec::new();
    if version != "*" {
        parts.push(format!("version = \"{version}\""));
    }
    if let Some(i) = existing_line {
        let line = &lines[i];
        if let (Some(open), Some(close)) = (line.find('{'), line.rfind('}')) {
            if open < close {
                for part in split_top_level(&line[open + 1..close]) {
                    let part = part.trim();
                    if part.is_empty() {
                        continue;
                    }
                    let key = part.split_once('=').map(|(k, _)| toml_key(k));
                    match key.as_deref() {
                        Some("version") => {}
                        // Closure23: an explicit rewrite
                        // replaces `{ workspace = true }`
                        // inheritance; the key must not
                        // survive beside the version.
                        Some("workspace") => {}
                        Some("features") if features.is_some() => {}
                        Some("optional") if optional.is_some() => {}
                        Some("default-features") if default_features.is_some() => {}
                        Some("package") if package.is_some() => {}
                        Some("path") if path.is_some() => {}
                        _ => parts.push(part.to_string()),
                    }
                }
            }
        }
    }
    if let Some(Some(package)) = package {
        parts.push(format!("package = \"{package}\""));
    }
    if let Some(Some(path)) = path {
        parts.push(format!("path = \"{path}\""));
    }
    if let Some(features) = features {
        if !features.is_empty() {
            let list = features
                .iter()
                .map(|f| format!("\"{f}\""))
                .collect::<Vec<_>>()
                .join(", ");
            parts.push(format!("features = [{list}]"));
        }
    }
    if optional == Some(true) {
        parts.push("optional = true".to_string());
    }
    if default_features == Some(false) {
        parts.push("default-features = false".to_string());
    }
    let plain = parts.len() == 1 && version != "*";
    let entry_line = if plain {
        format!("{name} = \"{version}\"")
    } else if parts.is_empty() {
        format!("{name} = \"*\"")
    } else {
        format!("{name} = {{ {} }}", parts.join(", "))
    };
    match (existing_line, deps_header) {
        (Some(i), _) => lines[i] = entry_line,
        (None, Some(i)) => lines.insert(i + 1, entry_line),
        (None, None) => {
            if !lines.is_empty() && !lines.last().unwrap().is_empty() {
                lines.push(String::new());
            }
            lines.push(format!("[{section_name}]"));
            lines.push(entry_line);
        }
    }
    let mut out = lines.join("\n");
    out.push('\n');
    out
}

/// Closure21: remove `name` from a named dependency
/// section (`dependencies` or `dev-dependencies`).
pub fn remove_dependency_text_section(
    text: &str,
    name: &str,
    section_name: &str,
) -> Option<String> {
    let mut section = String::new();
    let mut kept: Vec<String> = Vec::new();
    let mut removed = false;
    for line in text.lines() {
        let code = strip_comment(line).trim();
        if code.starts_with('[') && code.ends_with(']') {
            section = code[1..code.len() - 1].trim().to_string();
        } else if section == section_name && !removed {
            if let Some((k, _)) = code.split_once('=') {
                if toml_key(k) == name {
                    removed = true;
                    continue;
                }
            }
        }
        kept.push(line.to_string());
    }
    if !removed {
        return None;
    }
    let mut out = kept.join("\n");
    out.push('\n');
    Some(out)
}

/// Closure22: lock pin lines for the scoped pinned
/// graph: normal `dependency`, dev-only
/// `dev-dependency`, build-only `build-dependency`,
/// and optional-but-unenabled `optional-dependency`
/// (cargo pins all optionals).
fn dependency_lock_lines_scoped(graph: &GraphResolution) -> String {
    let kinds: Vec<(String, String, std::path::PathBuf, PinKind)> = graph
        .packages
        .iter()
        .map(|pkg| {
            (
                pkg.name.clone(),
                pkg.version.clone(),
                pkg.dir.clone(),
                graph.kind_of(pkg),
            )
        })
        .collect();
    dependency_lock_lines_kinds(&graph.packages, &kinds)
}

fn dependency_lock_lines_kinds(
    resolved: &[ResolvedPackage],
    kinds: &[(String, String, std::path::PathBuf, PinKind)],
) -> String {
    let mut sorted: Vec<&ResolvedPackage> = resolved.iter().filter(|p| !p.local).collect();
    sorted.sort_by(|a, b| a.name.cmp(&b.name).then(a.version.cmp(&b.version)));
    let kind_of = |pkg: &ResolvedPackage| {
        kinds
            .iter()
            .find(|(n, v, d, _)| n == &pkg.name && v == &pkg.version && d == &pkg.dir)
            .map(|(_, _, _, kind)| *kind)
            .unwrap_or(PinKind::Normal)
    };
    let mut lock = String::new();
    for pkg in &sorted {
        // A package reachable in several scopes pins
        // once, in the most visible kind (normal > dev
        // > build > optional).
        let kind = kind_of(pkg);
        let prefix = kind.prefix();
        // A name resolved at several versions within
        // the same kind keys its sha256/signer pins as
        // `name@version`.
        let key = if sorted
            .iter()
            .filter(|p| p.name == pkg.name && kind_of(p) == kind)
            .count()
            > 1
        {
            format!("{}@{}", pkg.name, pkg.version)
        } else {
            pkg.name.clone()
        };
        lock.push_str(&format!(
            "{prefix} = \"{} {} {}\"\n{prefix}-sha256 = \"{} {}\"\n",
            pkg.name,
            pkg.version,
            pkg.entry_hash,
            key,
            pkg.package_digest()
        ));
        if let Some(signer) = &pkg.signer {
            lock.push_str(&format!("{prefix}-signer = \"{key} {signer}\"\n"));
        }
    }
    lock
}

/// Closure22: `lockfile_text` for the scoped pinned
/// graph (dev/build/optional pins marked).
pub fn lockfile_text_scoped(
    manifest: &Manifest,
    entry_bytes: &[u8],
    graph: &GraphResolution,
) -> String {
    let mut lock = format!(
        "# yev.lock - generated by yevc\nlock-version = \"2\"\nname = \"{}\"\nversion = \"{}\"\nentry-hash = \"{}\"\nentry-sha256 = \"{}\"\n",
        manifest.name,
        manifest.version,
        fnv_hash(entry_bytes),
        sha256_hex(entry_bytes)
    );
    lock.push_str(&dependency_lock_lines_scoped(graph));
    lock
}

/// Closure22: `workspace_lockfile_text` for the
/// scoped pinned graph.
pub fn workspace_lockfile_text_scoped(workspace: &Workspace, graph: &GraphResolution) -> String {
    workspace_lockfile_text_lines(workspace, &dependency_lock_lines_scoped(graph))
}

fn workspace_lockfile_text_lines(workspace: &Workspace, pin_lines: &str) -> String {
    let (name, version) = if workspace.root_manifest.has_name {
        (
            workspace.root_manifest.name.clone(),
            workspace.root_manifest.version.clone(),
        )
    } else {
        ("workspace".to_string(), "0.0.0".to_string())
    };
    let mut lock = format!(
        "# yev.lock - generated by yevc\nlock-version = \"2\"\nname = \"{name}\"\nversion = \"{version}\"\n"
    );
    let mut members: Vec<&(std::path::PathBuf, Manifest)> = workspace.members.iter().collect();
    members.sort_by(|a, b| {
        a.1.name
            .cmp(&b.1.name)
            .then_with(|| a.1.version.cmp(&b.1.version))
    });
    for (_, member) in members {
        lock.push_str(&format!(
            "member = \"{} {}\"\n",
            member.name, member.version
        ));
    }
    lock.push_str(pin_lines);
    lock
}

/// Resolve the pinned dependency graph and compute the lockfile text
/// for a project (or workspace) without building it. Existing lock
/// pins that still satisfy every requirement are kept, and a
/// tampered lock fails here instead of being silently rewritten.
pub fn expected_lockfile(
    dir: &std::path::Path,
) -> ToolResult<(Manifest, Vec<ResolvedPackage>, String)> {
    expected_lockfile_features(dir, &[], true)
}

/// Closure22 stage 9: `expected_lockfile` with root
/// features requested (`yevc lock --features a,dep/feat
/// [--no-default-features]`). The features are
/// validated against the graph (an unknown feature or
/// dependency refuses), but the lock text itself is
/// the canonical pinned graph: every optional
/// dependency is already pinned, so the feature choice
/// does not change the lock — which is exactly why a
/// later `--locked` build without those features (or
/// with them) finds it current.
pub fn expected_lockfile_features(
    dir: &std::path::Path,
    root_features: &[String],
    allow_default: bool,
) -> ToolResult<(Manifest, Vec<ResolvedPackage>, String)> {
    if !dir.is_dir() {
        return Err(ToolError::io(format!(
            "{} is not a project directory",
            dir.display()
        )));
    }
    let map_err = |e: String| {
        // Manifest/IO problems keep exit code 2, resolution and
        // integrity failures are refusals (1), matching `build`.
        if e.contains("integrity failure") || e.contains("conflicting") {
            ToolError::refused(e)
        } else {
            ToolError::io(e)
        }
    };
    if !root_features.is_empty() || !allow_default {
        // Validate the requested feature set resolves.
        resolve_project_graph_scoped(dir, root_features, allow_default, GraphOptions::pinned())
            .map_err(map_err)?;
    }
    // The lock pins the canonical pinned graph: dev,
    // build and every optional dependency, marked.
    let (ctx, graph) = resolve_project_graph_pinned(dir).map_err(map_err)?;
    let text = match &ctx.workspace {
        Some(ws) => workspace_lockfile_text_scoped(ws, &graph),
        None => {
            let entry_bytes = std::fs::read(dir.join(&ctx.manifest.entry)).map_err(|e| {
                ToolError::io(format!(
                    "cannot read entry {}: {e}",
                    dir.join(&ctx.manifest.entry).display()
                ))
            })?;
            lockfile_text_scoped(&ctx.manifest, &entry_bytes, &graph)
        }
    };
    let manifest = match &ctx.workspace {
        Some(ws) => {
            let mut root = ws.root_manifest.clone();
            if !root.has_name {
                root.name = "workspace".to_string();
                root.version = "0.0.0".to_string();
            }
            root
        }
        None => ctx.manifest.clone(),
    };
    Ok((manifest, graph.packages, text))
}

/// `yevc lock`: write yev.lock (the shared workspace lock when run
/// in a workspace member) from the resolved graph.
pub fn write_lockfile(dir: &std::path::Path) -> ToolResult<(Manifest, Vec<ResolvedPackage>)> {
    write_lockfile_features(dir, &[], true)
}

/// Closure22: `yevc lock --features ...` (see
/// `expected_lockfile_features`).
pub fn write_lockfile_features(
    dir: &std::path::Path,
    root_features: &[String],
    allow_default: bool,
) -> ToolResult<(Manifest, Vec<ResolvedPackage>)> {
    let (manifest, resolved, text) = expected_lockfile_features(dir, root_features, allow_default)?;
    let ctx = project_context(dir).map_err(ToolError::io)?;
    let lock_path = ctx.lock_dir.join("yev.lock");
    std::fs::write(&lock_path, text)
        .map_err(|e| ToolError::io(format!("cannot write {}: {e}", lock_path.display())))?;
    Ok((manifest, resolved))
}

/// Closure22 stage 9: `lock_staleness` against the
/// canonical pinned graph. Every pin kind must match
/// exactly: a dev/build/optional dependency added,
/// removed, moved or reclassified (normal ↔ dev ↔
/// build ↔ optional) makes the lock stale.
pub fn lock_staleness_scoped(
    ctx: &ProjectContext,
    lock: &Lockfile,
    graph: &GraphResolution,
) -> Option<String> {
    let kinds: Vec<(String, String, std::path::PathBuf, PinKind)> = graph
        .packages
        .iter()
        .map(|pkg| {
            (
                pkg.name.clone(),
                pkg.version.clone(),
                pkg.dir.clone(),
                graph.kind_of(pkg),
            )
        })
        .collect();
    lock_staleness_kinds(ctx, lock, &graph.packages, Some(&kinds))
}

fn lock_staleness_kinds(
    ctx: &ProjectContext,
    lock: &Lockfile,
    resolved: &[ResolvedPackage],
    kinds: Option<&[(String, String, std::path::PathBuf, PinKind)]>,
) -> Option<String> {
    if lock.lock_version < 2 {
        return Some("yev.lock is a v1 lockfile without SHA-256 pins".to_string());
    }
    match &ctx.workspace {
        Some(ws) => {
            let mut expected: Vec<(String, String)> = ws
                .members
                .iter()
                .map(|(_, m)| (m.name.clone(), m.version.clone()))
                .collect();
            expected.sort();
            let mut actual = lock.members.clone();
            actual.sort();
            if expected != actual {
                return Some("workspace members changed since yev.lock was written".to_string());
            }
        }
        None => {
            if lock.name != ctx.manifest.name || lock.version != ctx.manifest.version {
                return Some(format!(
                    "yev.lock is for {} {} but the project is {} {}",
                    lock.name, lock.version, ctx.manifest.name, ctx.manifest.version
                ));
            }
            if let Some(expected) = &lock.entry_sha256 {
                if let Ok(bytes) = std::fs::read(ctx.dir.join(&ctx.manifest.entry)) {
                    if sha256_hex(&bytes) != *expected {
                        return Some(
                            "the project entry changed since yev.lock was written".to_string(),
                        );
                    }
                }
            }
        }
    }
    let external: Vec<&ResolvedPackage> = resolved.iter().filter(|p| !p.local).collect();
    for pkg in &external {
        match lock.pin_version(&pkg.name, &pkg.version) {
            None => {
                return Some(format!(
                    "dependency `{} {}` is not pinned in yev.lock",
                    pkg.name, pkg.version
                ));
            }
            Some(pin) if pin.sha256.is_none() => {
                return Some(format!(
                    "dependency `{}` has no SHA-256 pin in yev.lock",
                    pkg.name
                ));
            }
            Some(pin) => {
                if let Some(kinds) = kinds {
                    let kind = kinds
                        .iter()
                        .find(|(n, v, d, _)| n == &pkg.name && v == &pkg.version && d == &pkg.dir)
                        .map(|(_, _, _, kind)| *kind)
                        .unwrap_or(PinKind::Normal);
                    if pin.kind() != kind {
                        return Some(format!(
                            "dependency `{} {}` is pinned as a {} dependency in yev.lock but is now {}",
                            pkg.name,
                            pkg.version,
                            pin.kind().label(),
                            kind.label()
                        ));
                    }
                }
            }
        }
    }
    for pin in &lock.deps {
        if pin.kind() != PinKind::Normal && kinds.is_none() {
            continue;
        }
        if !external
            .iter()
            .any(|p| p.name == pin.name && p.version == pin.version)
        {
            return Some(format!(
                "yev.lock pins `{}` {} which is no longer a dependency",
                pin.name, pin.version
            ));
        }
    }
    None
}

pub struct InitReport {
    pub name: String,
    pub created: Vec<String>,
    pub kept: Vec<String>,
}

/// `yevc init`: initialise a project in an existing (or new)
/// directory. Refuses when yev.toml already exists; existing source
/// files are kept, never overwritten.
pub fn init_project(dir: &std::path::Path, name_override: Option<&str>) -> ToolResult<InitReport> {
    if dir.join("yev.toml").exists() {
        return Err(ToolError::refused(format!(
            "{} is already a YEV project (yev.toml exists)",
            dir.display()
        )));
    }
    let name = match name_override {
        Some(n) => n.to_string(),
        None => {
            let abs = if dir.as_os_str() == "." || dir.as_os_str().is_empty() {
                std::env::current_dir().unwrap_or_else(|_| dir.to_path_buf())
            } else {
                dir.to_path_buf()
            };
            abs.file_name()
                .map(|n| n.to_string_lossy().to_string())
                .unwrap_or_default()
        }
    };
    if !valid_package_name(&name) {
        return Err(ToolError::io(format!(
            "invalid project name `{name}` (use letters, digits, `-`, `_`, or pass --name)"
        )));
    }
    let mut report = InitReport {
        name: name.clone(),
        created: Vec::new(),
        kept: Vec::new(),
    };
    let write_new = |rel: &str, content: &str, report: &mut InitReport| -> ToolResult<()> {
        let path = dir.join(rel);
        if path.exists() {
            report.kept.push(rel.to_string());
            return Ok(());
        }
        if let Some(parent) = path.parent() {
            std::fs::create_dir_all(parent)
                .map_err(|e| ToolError::io(format!("cannot create {}: {e}", parent.display())))?;
        }
        std::fs::write(&path, content)
            .map_err(|e| ToolError::io(format!("cannot write {}: {e}", path.display())))?;
        report.created.push(rel.to_string());
        Ok(())
    };
    std::fs::create_dir_all(dir.join("src"))
        .and_then(|()| std::fs::create_dir_all(dir.join("tests")))
        .map_err(|e| ToolError::io(format!("cannot create {}: {e}", dir.display())))?;
    write_new(
        "yev.toml",
        &format!(
            "[package]\nname = \"{name}\"\nversion = \"0.1.0\"\nentry = \"src/main.yev\"\n\n[dependencies]\n"
        ),
        &mut report,
    )?;
    write_new(
        "src/main.yev",
        "fn main() -> Int {\n    println(\"Hello, YEV\");\n    return 0;\n}\n",
        &mut report,
    )?;
    write_new(
        "tests/hello.yev",
        "fn main() -> Int {\n    println(\"ok\");\n    return 0;\n}\n",
        &mut report,
    )?;
    write_new("tests/hello.expected", "ok\n", &mut report)?;
    write_new(".gitignore", "build/\n*.yevkey\n", &mut report)?;
    Ok(report)
}

/// `yevc remove`: drop a dependency from yev.toml and from yev.lock
/// (the shared workspace lock when run in a member). The registry
/// copy is untouched.
/// Closure23: the section header as actually written
/// in `text` for a target declaration (`target` is
/// the normalized form; a `cfg(...)` target may be
/// quoted in the file), e.g.
/// `target.'cfg(unix)'.dev-dependencies`.
fn target_section_header(text: &str, target: &str, class: &str) -> Option<String> {
    for line in text.lines() {
        let code = strip_comment(line).trim();
        if code.starts_with('[') && code.ends_with(']') {
            let section = code[1..code.len() - 1].trim();
            let suffix = format!(".{class}");
            if let Some(decl_target) = section
                .strip_prefix("target.")
                .and_then(|rest| rest.strip_suffix(&suffix))
            {
                if validate_target(decl_target.trim()).ok().as_deref() == Some(target) {
                    return Some(section.to_string());
                }
            }
        }
    }
    None
}

/// Closure23: every dependency declaration of a
/// manifest as (alias, requirement, class, target):
/// plain normal/optional/dev/build plus every target
/// declaration (host-matching target dev/build are
/// already in the plain lists and are not repeated).
/// Shared by `update` and `outdated` so a
/// target-only declaration is no longer invisible.
fn declared_dependencies(
    manifest: &Manifest,
) -> Vec<(String, String, &'static str, Option<String>)> {
    let mut out: Vec<(String, String, &'static str, Option<String>)> = Vec::new();
    for (alias, req) in &manifest.dependencies {
        let class = if manifest.optional_names.contains(alias) {
            "optional"
        } else {
            "normal"
        };
        out.push((alias.clone(), req.clone(), class, None));
    }
    for (alias, req) in &manifest.optional_dependencies {
        out.push((alias.clone(), req.clone(), "optional", None));
    }
    for (alias, req) in &manifest.dev_dependencies {
        out.push((alias.clone(), req.clone(), "dev", None));
    }
    for (alias, req) in &manifest.build_dependencies {
        out.push((alias.clone(), req.clone(), "build", None));
    }
    for (target, alias, req, optional) in &manifest.target_dependencies {
        let class = if *optional {
            if host_target_matches(target) {
                "optional"
            } else {
                "target-optional"
            }
        } else if host_target_matches(target) {
            "normal"
        } else {
            "target"
        };
        out.push((alias.clone(), req.clone(), class, Some(target.clone())));
    }
    for (target, alias, req, optional) in &manifest.target_dev_dependencies {
        if host_target_matches(target) {
            continue;
        }
        out.push((
            alias.clone(),
            req.clone(),
            if *optional {
                "target-optional"
            } else {
                "target-dev"
            },
            Some(target.clone()),
        ));
    }
    for (target, alias, req, optional) in &manifest.target_build_dependencies {
        if host_target_matches(target) {
            continue;
        }
        out.push((
            alias.clone(),
            req.clone(),
            if *optional {
                "target-optional"
            } else {
                "target-build"
            },
            Some(target.clone()),
        ));
    }
    out
}

/// Closure22 stage 9: `yevc remove [--dev|--build]`.
/// With `section` unset a normal declaration is
/// removed when present, otherwise a dev, otherwise a
/// build declaration.
pub fn remove_dependency_section(
    dir: &std::path::Path,
    name: &str,
    section: Option<&str>,
) -> ToolResult<String> {
    if !valid_package_name(name) {
        return Err(ToolError::io(format!("invalid package name `{name}`")));
    }
    let toml_path = dir.join("yev.toml");
    let text = std::fs::read_to_string(&toml_path)
        .map_err(|e| ToolError::io(format!("cannot read {}: {e}", toml_path.display())))?;
    let sections: &[&str] = match section {
        Some("dev-dependencies") => &["dev-dependencies"],
        Some("build-dependencies") => &["build-dependencies"],
        Some(_) => &["dependencies"],
        None => &["dependencies", "dev-dependencies", "build-dependencies"],
    };
    let removed = sections
        .iter()
        .find_map(|section| {
            remove_dependency_text_section(&text, name, section)
                .map(|new_text| (new_text, section.to_string()))
        })
        .or_else(|| {
            // Closure23: a declaration that exists only
            // under `[target.<name>.*-dependencies]`
            // is removable too (its pin leaves the
            // refreshed lock with it).
            let classes: &[&str] = match section {
                Some("dev-dependencies") => &["dev-dependencies"],
                Some("build-dependencies") => &["build-dependencies"],
                Some(_) => &["dependencies"],
                None => &["dependencies", "dev-dependencies", "build-dependencies"],
            };
            let manifest = parse_manifest(&text).ok()?;
            let decls: Vec<(&String, &String)> = manifest
                .target_dependencies
                .iter()
                .map(|(t, n, _, _)| (t, n))
                .chain(
                    manifest
                        .target_dev_dependencies
                        .iter()
                        .map(|(t, n, _, _)| (t, n)),
                )
                .chain(
                    manifest
                        .target_build_dependencies
                        .iter()
                        .map(|(t, n, _, _)| (t, n)),
                )
                .collect();
            for class in classes {
                for (target, decl_name) in &decls {
                    if decl_name.as_str() != name {
                        continue;
                    }
                    // The declaration must be of this
                    // class, not merely share the alias.
                    let in_class = match *class {
                        "dev-dependencies" => manifest
                            .target_dev_dependencies
                            .iter()
                            .any(|(t, n, _, _)| t == *target && n == name),
                        "build-dependencies" => manifest
                            .target_build_dependencies
                            .iter()
                            .any(|(t, n, _, _)| t == *target && n == name),
                        _ => manifest
                            .target_dependencies
                            .iter()
                            .any(|(t, n, _, _)| t == *target && n == name),
                    };
                    if !in_class {
                        continue;
                    }
                    if let Some(header) = target_section_header(&text, target, class) {
                        if let Some(new_text) = remove_dependency_text_section(&text, name, &header)
                        {
                            return Some((new_text, header));
                        }
                    }
                }
            }
            None
        });
    let Some((new_text, removed_section)) = removed else {
        return Err(ToolError::refused(format!(
            "`{name}` is not a {}dependency of {}",
            match section {
                Some("dev-dependencies") => "dev-",
                Some("build-dependencies") => "build-",
                _ => "",
            },
            dir.display()
        )));
    };
    // Closure17: removing a renamed alias drops the
    // real package's lock lines, unless another alias
    // still depends on the same real package.
    // Closure22: the remaining need is classified by
    // scope precedence (normal > dev > build >
    // optional) across every section.
    let (real_name, remaining_kind) = match parse_manifest(&text) {
        Ok(before) => {
            let real = before.real_dependency_name(name).to_string();
            let kind = parse_manifest(&new_text)
                .map(|after| {
                    let declares = |deps: &[(String, String)]| {
                        deps.iter()
                            .any(|(n, _)| after.real_dependency_name(n) == real)
                    };
                    let declares_target =
                        |decls: &[(String, String, String, bool)], optional: Option<bool>| {
                            decls.iter().any(|(_, n, _, o)| {
                                after.real_dependency_name(n) == real
                                    && optional.is_none_or(|want| *o == want)
                            })
                        };
                    if declares(&after.dependencies)
                        || declares_target(&after.target_dependencies, Some(false))
                    {
                        Some(PinKind::Normal)
                    } else if declares(&after.dev_dependencies)
                        || declares_target(&after.target_dev_dependencies, Some(false))
                    {
                        Some(PinKind::Dev)
                    } else if declares(&after.build_dependencies)
                        || declares_target(&after.target_build_dependencies, Some(false))
                    {
                        Some(PinKind::Build)
                    } else if declares(&after.optional_dependencies)
                        || declares_target(&after.target_dependencies, Some(true))
                        || declares_target(&after.target_dev_dependencies, Some(true))
                        || declares_target(&after.target_build_dependencies, Some(true))
                    {
                        Some(PinKind::Optional)
                    } else {
                        None
                    }
                })
                .unwrap_or(None);
            (real, kind)
        }
        Err(_) => (name.to_string(), None),
    };
    std::fs::write(&toml_path, new_text)
        .map_err(|e| ToolError::io(format!("cannot write {}: {e}", toml_path.display())))?;
    let lock_dir = project_context(dir)
        .map(|ctx| ctx.lock_dir)
        .unwrap_or_else(|_| dir.to_path_buf());
    let lock_path = lock_dir.join("yev.lock");
    // Closure22: when a lock existed, refresh it from
    // the canonical pinned graph so transitive pins of
    // the removed dependency (including optional pins,
    // which are now always present) do not linger as
    // stale. If the remaining graph cannot resolve
    // (e.g. offline with no pins), fall back to the
    // line-edit below and let `--locked` report it.
    if lock_path.is_file() && write_lockfile(dir).is_ok() {
        return Ok(format!(
            "removed {}dependency {name}",
            match removed_section.as_str() {
                "dev-dependencies" => "dev-",
                "build-dependencies" => "build-",
                _ if removed_section.ends_with(".dev-dependencies") => "dev-",
                _ if removed_section.ends_with(".build-dependencies") => "build-",
                _ => "",
            }
        ));
    }
    if let Ok(lock) = std::fs::read_to_string(&lock_path) {
        // Keep the real package's pins in the kind it
        // is still needed in (re-marking the prefix);
        // one no longer needed at all loses every kind.
        // Transitive pins are left for the next lock
        // refresh, as before.
        let prefixes = [
            "dependency",
            "dev-dependency",
            "build-dependency",
            "optional-dependency",
        ];
        let kept: Vec<String> = lock
            .lines()
            .filter_map(|line| {
                let trimmed = line.trim();
                let pin_prefix = prefixes.iter().find(|prefix| {
                    ["", "-sha256", "-signer"].iter().any(|suffix| {
                        let head = format!("{prefix}{suffix} = \"{real_name}");
                        trimmed
                            .strip_prefix(&head)
                            .is_some_and(|rest| rest.starts_with([' ', '@']))
                    })
                });
                match (pin_prefix, remaining_kind) {
                    (Some(prefix), Some(kind)) if *prefix != kind.prefix() => {
                        Some(line.replacen(prefix, kind.prefix(), 1))
                    }
                    (Some(_), None) => None,
                    _ => Some(line.to_string()),
                }
            })
            .collect();
        let mut out = kept.join("\n");
        out.push('\n');
        let _ = std::fs::write(&lock_path, out);
    }
    Ok(format!(
        "removed {}dependency {name}",
        match removed_section.as_str() {
            "dev-dependencies" => "dev-",
            "build-dependencies" => "build-",
            _ if removed_section.ends_with(".dev-dependencies") => "dev-",
            _ if removed_section.ends_with(".build-dependencies") => "build-",
            _ => "",
        }
    ))
}

/// `yevc update`: exact dependencies move to the latest stable
/// published version (yev.toml rewritten, the historical behaviour
/// — never to a prerelease); ranged dependencies keep their
/// requirement and move only the lock pin to the highest satisfying
/// version; path/workspace dependencies are left alone. With
/// `only`, other packages keep their lock pins. Everything
/// resolves before any file is written, so a failure (or a
/// tampered package/lock) leaves the project unchanged. Returns
/// the (name, old, new) version changes actually made.
pub fn update_dependencies(
    dir: &std::path::Path,
    only: Option<&str>,
) -> ToolResult<Vec<(String, String, String)>> {
    let ctx = project_context(dir).map_err(ToolError::io)?;
    let roots = ctx.roots();
    let locals = ctx.locals();
    let is_local_dep = |manifest: &Manifest, name: &str| {
        manifest.path_dependency(name).is_some()
            || manifest.dev_path_dependency(name).is_some()
            || manifest.build_path_dependency(name).is_some()
            || manifest
                .target_path_dependencies
                .iter()
                .chain(manifest.target_dev_path_dependencies.iter())
                .chain(manifest.target_build_path_dependencies.iter())
                .any(|(_, n, _)| n == name)
            || locals
                .iter()
                .any(|(n, _)| n == manifest.real_dependency_name(name))
    };
    if let Some(name) = only {
        // Closure21/22: `update <name>` may name a
        // dev, build or optional dependency too.
        if !roots.iter().any(|(m, _)| {
            declared_dependencies(m)
                .iter()
                .any(|(n, _, _, _)| n == name)
        }) {
            return Err(ToolError::refused(format!(
                "`{name}` is not a dependency of {}",
                dir.display()
            )));
        }
    }
    // Plan manifest rewrites for exact dependencies
    // (normal, optional, dev and build).
    // (dir, alias, new version, section header as
    // written, class, target)
    let mut rewrites: Vec<(
        std::path::PathBuf,
        String,
        String,
        String,
        &'static str,
        Option<String>,
    )> = Vec::new();
    let mut targeted: Vec<String> = Vec::new();
    for (manifest, manifest_dir) in &roots {
        let manifest_text =
            std::fs::read_to_string(manifest_dir.join("yev.toml")).unwrap_or_default();
        for (name, req, class, target) in declared_dependencies(manifest) {
            let (name, req) = (&name, &req);
            if only.is_some_and(|o| o != name) || is_local_dep(manifest, name) {
                continue;
            }
            if !targeted.contains(name) {
                targeted.push(name.clone());
            }
            if let Some(exact) = requirement_exact(req) {
                let versions = available_versions(manifest.real_dependency_name(name), &ctx.extra)
                    .map_err(|e| ToolError::refused(format!("cannot update `{name}`: {e}")))?;
                if let Some(latest) = latest_version(&versions) {
                    if compare_versions(latest, &exact) == std::cmp::Ordering::Greater {
                        let section = match &target {
                            Some(target) => {
                                let section_class = match class {
                                    "dev" | "target-dev" => "dev-dependencies",
                                    "build" | "target-build" => "build-dependencies",
                                    _ => "dependencies",
                                };
                                match target_section_header(&manifest_text, target, section_class) {
                                    Some(header) => header,
                                    None => continue,
                                }
                            }
                            None => match class {
                                "dev" => "dev-dependencies".to_string(),
                                "build" => "build-dependencies".to_string(),
                                _ => "dependencies".to_string(),
                            },
                        };
                        rewrites.push((
                            manifest_dir.clone(),
                            name.clone(),
                            latest.clone(),
                            section,
                            class,
                            target.clone(),
                        ));
                    }
                }
            }
        }
    }
    // Resolve the graph as it will look after the rewrites, before
    // touching any file.
    let mut new_roots = roots.clone();
    for (manifest, manifest_dir) in &mut new_roots {
        for (rewrite_dir, name, new_version, _section, class, target) in &rewrites {
            if rewrite_dir != manifest_dir {
                continue;
            }
            match target {
                Some(target) => {
                    let list = match *class {
                        "dev" | "target-dev" => &mut manifest.target_dev_dependencies,
                        "build" | "target-build" => &mut manifest.target_build_dependencies,
                        _ => &mut manifest.target_dependencies,
                    };
                    for (t, dep_name, dep_req, _optional) in list.iter_mut() {
                        if t == target && dep_name == name && requirement_exact(dep_req).is_some() {
                            *dep_req = new_version.clone();
                        }
                    }
                    // A host-matching target dev/build
                    // declaration also lives in the plain
                    // list the graph reads.
                    if host_target_matches(target) {
                        let host_list = match *class {
                            "dev" | "target-dev" => Some(&mut manifest.dev_dependencies),
                            "build" | "target-build" => Some(&mut manifest.build_dependencies),
                            _ => None,
                        };
                        if let Some(host_list) = host_list {
                            for (dep_name, dep_req) in host_list.iter_mut() {
                                if dep_name == name && requirement_exact(dep_req).is_some() {
                                    *dep_req = new_version.clone();
                                }
                            }
                        }
                    }
                }
                None => {
                    let lists: Vec<&mut Vec<(String, String)>> = match *class {
                        "dev" => vec![&mut manifest.dev_dependencies],
                        "build" => vec![&mut manifest.build_dependencies],
                        _ => vec![
                            &mut manifest.dependencies,
                            &mut manifest.optional_dependencies,
                        ],
                    };
                    for deps in lists {
                        for (dep_name, dep_req) in deps.iter_mut() {
                            if dep_name == name && requirement_exact(dep_req).is_some() {
                                *dep_req = new_version.clone();
                            }
                        }
                    }
                }
            }
        }
    }
    let pins: Vec<LockedDep> = match only {
        Some(name) => {
            // `only` names the declared dependency (the
            // alias when renamed); pins carry real names.
            let reals: Vec<String> = roots
                .iter()
                .filter(|(m, _)| {
                    declared_dependencies(m)
                        .iter()
                        .any(|(n, _, _, _)| n == name)
                })
                .map(|(m, _)| m.real_dependency_name(name).to_string())
                .collect();
            ctx.pins()
                .into_iter()
                .filter(|p| !reals.contains(&p.name))
                .collect()
        }
        None => Vec::new(),
    };
    // Closure21/22: update resolves (and re-pins) the
    // full pinned graph: dev, build and every
    // optional dependency.
    let graph = resolve_graph_scoped(
        &new_roots,
        &ctx.extra,
        &locals,
        &pins,
        &[],
        true,
        GraphOptions::pinned(),
    )
    .map_err(|e| ToolError::refused(format!("cannot update: {e}")))?;
    let resolved = &graph.packages;
    if let Some(lock) = &ctx.lock {
        verify_lock_integrity(lock, resolved).map_err(ToolError::refused)?;
    }
    // All resolution succeeded: write manifests, then the lock.
    let mut toml_edits: Vec<(std::path::PathBuf, String)> = Vec::new();
    for (rewrite_dir, name, new_version, section, _class, _target) in &rewrites {
        let toml_path = rewrite_dir.join("yev.toml");
        let text = match toml_edits.iter().find(|(p, _)| p == &toml_path) {
            Some((_, text)) => text.clone(),
            None => std::fs::read_to_string(&toml_path)
                .map_err(|e| ToolError::io(format!("cannot read {}: {e}", toml_path.display())))?,
        };
        let text = set_dependency_text_full(&text, name, new_version, section, None, None, None);
        match toml_edits.iter_mut().find(|(p, _)| p == &toml_path) {
            Some(entry) => entry.1 = text,
            None => toml_edits.push((toml_path, text)),
        }
    }
    for (toml_path, text) in &toml_edits {
        std::fs::write(toml_path, text)
            .map_err(|e| ToolError::io(format!("cannot write {}: {e}", toml_path.display())))?;
    }
    let lock_text = match &ctx.workspace {
        Some(ws) => workspace_lockfile_text_scoped(ws, &graph),
        None => {
            let entry_bytes = std::fs::read(dir.join(&ctx.manifest.entry)).map_err(|e| {
                ToolError::io(format!(
                    "cannot read entry {}: {e}",
                    dir.join(&ctx.manifest.entry).display()
                ))
            })?;
            lockfile_text_scoped(&ctx.manifest, &entry_bytes, &graph)
        }
    };
    let lock_path = ctx.lock_dir.join("yev.lock");
    std::fs::write(&lock_path, lock_text)
        .map_err(|e| ToolError::io(format!("cannot write {}: {e}", lock_path.display())))?;
    // Report version changes against the old pins (or old exact
    // requirements for packages that had no pin).
    let mut changes: Vec<(String, String, String)> = Vec::new();
    for pkg in resolved.iter().filter(|p| !p.local) {
        let old = ctx
            .lock
            .as_ref()
            .and_then(|l| {
                // Closure23: with several versions of
                // one package pinned, the old version
                // is the pin of this package's kind,
                // not the first pin of that name.
                let kind = graph.kind_of(pkg);
                l.deps
                    .iter()
                    .find(|pin| pin.name == pkg.name && pin.kind() == kind)
                    .or_else(|| l.pin(&pkg.name))
            })
            .map(|pin| pin.version.clone())
            .or_else(|| {
                roots.iter().find_map(|(m, _)| {
                    declared_dependencies(m)
                        .into_iter()
                        .find(|(n, _, _, _)| m.real_dependency_name(n) == pkg.name)
                        .and_then(|(_, req, _, _)| requirement_exact(&req))
                })
            });
        if let Some(old) = old {
            if old != pkg.version {
                changes.push((pkg.name.clone(), old, pkg.version.clone()));
            }
        }
    }
    changes.sort();
    Ok(changes)
}

pub struct OutdatedRow {
    pub name: String,
    pub requirement: String,
    pub current: Option<String>,
    /// Highest version satisfying the requirement(s).
    pub wanted: Option<String>,
    /// Highest stable published version.
    pub latest: Option<String>,
    /// Workspace/path dependency (no registry versions).
    pub local: bool,
    /// Closure21: declared only as a dev-dependency.
    pub dev: bool,
    /// Closure22: declared only as a build-dependency.
    pub build: bool,
    /// Closure22: declared only as an optional
    /// dependency (normal, dev or build).
    pub optional: bool,
    /// Closure23: declared only for non-host targets
    /// (pinned in the lock for those platforms).
    pub target: bool,
}

impl OutdatedRow {
    pub fn is_outdated(&self) -> bool {
        match (&self.current, &self.wanted) {
            (Some(current), Some(wanted)) => {
                compare_versions(wanted, current) == std::cmp::Ordering::Greater
            }
            _ => false,
        }
    }
}

/// `yevc outdated`: per direct dependency, the requirement, the
/// locked/current version, the highest version the requirement
/// allows (wanted), and the latest stable published version.
pub fn outdated_dependencies(dir: &std::path::Path) -> ToolResult<Vec<OutdatedRow>> {
    // Closure21/22: dev, build and optional
    // dependencies get rows too, from the pinned
    // graph (so an unenabled optional shows its
    // pinned current version). Closure23: target-only
    // declarations get rows marked `target`, and the
    // current version is the resolved copy the
    // declaration's requirement picks, not the first
    // resolved copy of that name.
    let (ctx, graph) = resolve_project_graph_pinned(dir).map_err(ToolError::refused)?;
    let resolved = &graph.packages;
    let roots = ctx.roots();
    let locals = ctx.locals();
    let mut names: Vec<String> = Vec::new();
    for (manifest, _) in &roots {
        for (name, _, _, _) in declared_dependencies(manifest) {
            if !names.contains(&name) {
                names.push(name);
            }
        }
    }
    names.sort();
    let mut rows = Vec::new();
    for name in names {
        let mut reqs: Vec<String> = Vec::new();
        let mut local = false;
        // Closure17: the row names the declared alias;
        // resolution/registry use the real package name.
        let mut real_name = name.clone();
        // Declaration-class presence; the row flags
        // are "only in" tests.
        let (mut has_normal, mut has_dev, mut has_build, mut has_optional, mut has_required) =
            (false, false, false, false, false);
        let mut has_host = false;
        let mut has_target = false;
        for (manifest, _) in &roots {
            for (dep_name, req, class, target) in declared_dependencies(manifest) {
                if dep_name != name {
                    continue;
                }
                match class {
                    "normal" => {
                        has_normal = true;
                        has_required = true;
                    }
                    "optional" => has_optional = true,
                    "dev" => {
                        has_dev = true;
                        if manifest.dev_optional_names.iter().any(|n| n == &name) {
                            has_optional = true;
                        } else {
                            has_required = true;
                        }
                    }
                    "build" => {
                        has_build = true;
                        if manifest.build_optional_names.iter().any(|n| n == &name) {
                            has_optional = true;
                        } else {
                            has_required = true;
                        }
                    }
                    "target" => {
                        has_normal = true;
                        has_required = true;
                    }
                    "target-dev" => {
                        has_dev = true;
                        has_required = true;
                    }
                    "target-build" => {
                        has_build = true;
                        has_required = true;
                    }
                    _ => has_optional = true, // target-optional
                }
                match &target {
                    Some(t) if !host_target_matches(t) => has_target = true,
                    _ => has_host = true,
                }
                real_name = manifest.real_dependency_name(&name).to_string();
                if !reqs.contains(&req) {
                    reqs.push(req);
                }
                if manifest.path_dependency(&name).is_some()
                    || manifest.dev_path_dependency(&name).is_some()
                    || manifest.build_path_dependency(&name).is_some()
                    || manifest
                        .target_path_dependencies
                        .iter()
                        .chain(manifest.target_dev_path_dependencies.iter())
                        .chain(manifest.target_build_path_dependencies.iter())
                        .any(|(_, n, _)| n == &name)
                    || locals.iter().any(|(n, _)| n == &real_name)
                {
                    local = true;
                }
            }
        }
        let dev = has_dev && !has_normal && !has_build;
        let build = has_build && !has_normal && !has_dev;
        let optional = has_optional && !has_required;
        let target = has_target && !has_host;
        // Closure23: current = the resolved copy
        // satisfying every declared requirement when
        // one does (several versions may be pinned),
        // else the highest resolved copy.
        let mut copies: Vec<&ResolvedPackage> = resolved
            .iter()
            .filter(|pkg| pkg.name == real_name)
            .collect();
        copies.sort_by(|a, b| compare_versions(&b.version, &a.version));
        let current = copies
            .iter()
            .find(|pkg| {
                reqs.iter().all(|req| {
                    requirement_dist_tag(req).is_some() || requirement_matches(req, &pkg.version)
                })
            })
            .or_else(|| copies.first())
            .map(|pkg| pkg.version.clone());
        if local {
            rows.push(OutdatedRow {
                name,
                requirement: reqs.join(", "),
                current: current.clone(),
                wanted: current.clone(),
                latest: current,
                local: true,
                dev,
                build,
                optional,
                target,
            });
            continue;
        }
        let versions = available_versions(&real_name, &ctx.extra)
            .map_err(|e| ToolError::refused(format!("cannot check `{name}` for updates: {e}")))?;
        let req_refs: Vec<&str> = reqs.iter().map(|r| r.as_str()).collect();
        // A channel requirement wants the channel's current
        // version, not the highest in a range.
        let wanted = match reqs.iter().find_map(|r| requirement_dist_tag(r)) {
            Some(tag) => resolve_package(&real_name, Some(tag), &ctx.extra)
                .map(|pkg| pkg.version)
                .ok(),
            None => best_satisfying(&versions, &req_refs).cloned(),
        };
        rows.push(OutdatedRow {
            wanted,
            latest: latest_version(&versions).cloned(),
            name,
            requirement: reqs.join(", "),
            current,
            local: false,
            dev,
            build,
            optional,
            target,
        });
    }
    Ok(rows)
}

pub struct VendorReport {
    pub dir: std::path::PathBuf,
    /// (name, version, SHA-256 package digest)
    pub packages: Vec<(String, String, String)>,
}

/// `yevc vendor`: copy the full resolved graph (transitive
/// included; workspace/path packages excluded) into a vendor
/// directory in registry layout with a `.yev-vendor.json` manifest,
/// verifying every package before and after the copy. The copy is
/// staged beside the destination and swapped in only when complete
/// and verified; an existing destination is replaced only when it
/// is a marked vendor directory (or empty), never blindly deleted.
pub fn vendor_project(
    dir: &std::path::Path,
    out: Option<&std::path::Path>,
) -> ToolResult<VendorReport> {
    // Closure21/22: vendor the full pinned graph so
    // offline builds/tests find dev, build and
    // optional dependencies too.
    let (ctx, graph) = resolve_project_graph_pinned(dir).map_err(ToolError::refused)?;
    let resolved = graph.packages;
    let out_dir = out
        .map(|p| p.to_path_buf())
        .unwrap_or_else(|| ctx.lock_dir.join("vendor"));
    if std::fs::symlink_metadata(&out_dir)
        .map(|m| m.file_type().is_symlink())
        .unwrap_or(false)
    {
        return Err(ToolError::refused(format!(
            "vendor directory {} is a symlink; refusing to write through it",
            out_dir.display()
        )));
    }
    if out_dir.exists() && !is_vendor_dir(&out_dir) {
        let empty = std::fs::read_dir(&out_dir)
            .map(|mut entries| entries.next().is_none())
            .unwrap_or(false);
        if !empty {
            return Err(ToolError::refused(format!(
                "{} exists and is not a vendor directory (no .yev-vendor.json); \
                 refusing to replace it",
                out_dir.display()
            )));
        }
    }
    let parent = out_dir
        .parent()
        .map(|p| p.to_path_buf())
        .unwrap_or_else(|| std::path::PathBuf::from("."));
    std::fs::create_dir_all(&parent)
        .map_err(|e| ToolError::io(format!("cannot create {}: {e}", parent.display())))?;
    let staging = parent.join(format!(".yev-vendor-staging-{}", std::process::id()));
    if std::fs::symlink_metadata(&staging).is_ok() {
        // A planted symlink/file at the staging path is never followed.
        let _ = std::fs::remove_file(&staging);
        if staging.exists() {
            std::fs::remove_dir_all(&staging)
                .map_err(|e| ToolError::io(format!("cannot clear {}: {e}", staging.display())))?;
        }
    }
    let external: Vec<&ResolvedPackage> = resolved.iter().filter(|p| !p.local).collect();
    let build_staging = |staging: &std::path::Path| -> ToolResult<Vec<(String, String, String)>> {
        std::fs::create_dir_all(staging)
            .map_err(|e| ToolError::io(format!("cannot create {}: {e}", staging.display())))?;
        let mut packages = Vec::new();
        for pkg in &external {
            let dest = staging.join(&pkg.name).join(&pkg.version);
            std::fs::create_dir_all(&dest)
                .map_err(|e| ToolError::io(format!("cannot create {}: {e}", dest.display())))?;
            let files: Vec<String> = if !pkg.files.is_empty() {
                pkg.files.iter().map(|f| f.path.clone()).collect()
            } else {
                // Legacy package without metadata: vendor its
                // publishable file set.
                collect_package_files(&pkg.dir, false)
                    .map_err(ToolError::refused)?
                    .iter()
                    .map(|f| f.path.clone())
                    .collect()
            };
            for rel in &files {
                if !safe_package_path(rel) {
                    return Err(ToolError::refused(format!(
                        "package `{}` {} has unsafe file path `{rel}`; not vendoring it",
                        pkg.name, pkg.version
                    )));
                }
                let source = pkg.dir.join(rel);
                if std::fs::symlink_metadata(&source)
                    .map(|m| m.file_type().is_symlink())
                    .unwrap_or(true)
                {
                    return Err(ToolError::refused(format!(
                        "package `{}` {} file `{rel}` is a symlink or missing; not vendoring it",
                        pkg.name, pkg.version
                    )));
                }
                let bytes = std::fs::read(&source)
                    .map_err(|e| ToolError::io(format!("cannot read {}: {e}", source.display())))?;
                let target = dest.join(rel);
                if let Some(target_parent) = target.parent() {
                    std::fs::create_dir_all(target_parent).map_err(|e| {
                        ToolError::io(format!("cannot create {}: {e}", target_parent.display()))
                    })?;
                }
                std::fs::write(&target, &bytes).map_err(|e| {
                    ToolError::io(format!("cannot write {}: {e}", target.display()))
                })?;
            }
            let meta_source = pkg.dir.join("yev-package.json");
            if meta_source.is_file() {
                if std::fs::symlink_metadata(&meta_source)
                    .map(|m| m.file_type().is_symlink())
                    .unwrap_or(false)
                {
                    return Err(ToolError::refused(format!(
                        "package `{}` {} metadata is a symlink; not vendoring it",
                        pkg.name, pkg.version
                    )));
                }
                let bytes = std::fs::read(&meta_source).map_err(|e| {
                    ToolError::io(format!("cannot read {}: {e}", meta_source.display()))
                })?;
                std::fs::write(dest.join("yev-package.json"), &bytes)
                    .map_err(|e| ToolError::io(format!("cannot write vendored metadata: {e}")))?;
            }
            packages.push((pkg.name.clone(), pkg.version.clone(), pkg.package_digest()));
        }
        // Manifest with per-package digests and signers.
        let mut manifest = String::from("{\"format\":\"yev-vendor 1\",\"packages\":[");
        for (i, pkg) in external.iter().enumerate() {
            if i > 0 {
                manifest.push(',');
            }
            let signer = match &pkg.signer {
                Some(key) => format!("\"{key}\""),
                None => "null".to_string(),
            };
            manifest.push_str(&format!(
                "{{\"name\":\"{}\",\"version\":\"{}\",\"sha256\":\"{}\",\"signer\":{signer}}}",
                json_escape(&pkg.name),
                json_escape(&pkg.version),
                pkg.package_digest()
            ));
        }
        manifest.push_str("]}\n");
        std::fs::write(staging.join(".yev-vendor.json"), manifest)
            .map_err(|e| ToolError::io(format!("cannot write vendor manifest: {e}")))?;
        // Verify the staged copy resolves and digests identically.
        for pkg in &external {
            let vendored =
                resolve_in_registry(staging, &pkg.name, Some(&pkg.version)).map_err(|e| {
                    ToolError::refused(format!("vendored copy failed verification: {e}"))
                })?;
            if vendored.package_digest() != pkg.package_digest() {
                return Err(ToolError::refused(format!(
                    "vendored copy of `{}` {} does not digest identically; not installing it",
                    pkg.name, pkg.version
                )));
            }
        }
        Ok(packages)
    };
    let packages = match build_staging(&staging) {
        Ok(packages) => packages,
        Err(e) => {
            let _ = std::fs::remove_dir_all(&staging);
            return Err(e);
        }
    };
    if out_dir.exists() {
        std::fs::remove_dir_all(&out_dir)
            .map_err(|e| ToolError::io(format!("cannot replace {}: {e}", out_dir.display())))?;
    }
    std::fs::rename(&staging, &out_dir).map_err(|e| {
        ToolError::io(format!(
            "cannot move vendor directory into {}: {e}",
            out_dir.display()
        ))
    })?;
    Ok(VendorReport {
        dir: out_dir,
        packages,
    })
}

/// `yevc clean`: remove the project's build/ output directory.
/// Refuses to follow a symlinked build/ (it removes nothing then).
/// Returns human-readable descriptions of what was (or would be,
/// with `dry_run`) removed.
pub fn clean_project(dir: &std::path::Path, dry_run: bool) -> ToolResult<Vec<String>> {
    if !dir.is_dir() {
        return Err(ToolError::io(format!(
            "{} is not a project directory",
            dir.display()
        )));
    }
    let build = dir.join("build");
    let meta = match std::fs::symlink_metadata(&build) {
        Ok(m) => m,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(Vec::new()),
        Err(e) => {
            return Err(ToolError::io(format!(
                "cannot stat {}: {e}",
                build.display()
            )))
        }
    };
    if meta.file_type().is_symlink() {
        return Err(ToolError::refused(format!(
            "{} is a symlink; refusing to clean through it",
            build.display()
        )));
    }
    fn count_files(dir: &std::path::Path) -> (usize, u64) {
        let mut files = 0usize;
        let mut bytes = 0u64;
        if let Ok(rd) = std::fs::read_dir(dir) {
            for entry in rd.filter_map(|e| e.ok()) {
                match entry.file_type() {
                    Ok(t) if t.is_dir() => {
                        let (f, b) = count_files(&entry.path());
                        files += f;
                        bytes += b;
                    }
                    Ok(t) if t.is_file() => {
                        files += 1;
                        bytes += entry.metadata().map(|m| m.len()).unwrap_or(0);
                    }
                    _ => {}
                }
            }
        }
        (files, bytes)
    }
    let (files, bytes) = if meta.is_dir() {
        count_files(&build)
    } else {
        (1, meta.len())
    };
    if !dry_run {
        let result = if meta.is_dir() {
            std::fs::remove_dir_all(&build)
        } else {
            std::fs::remove_file(&build)
        };
        result.map_err(|e| ToolError::io(format!("cannot remove {}: {e}", build.display())))?;
    }
    Ok(vec![format!(
        "{} ({files} files, {bytes} bytes)",
        build.display()
    )])
}

pub struct DoctorCheck {
    pub name: String,
    /// "ok", "warn" or "fail".
    pub status: &'static str,
    pub detail: String,
}

fn on_path(program: &str) -> bool {
    let Some(paths) = std::env::var_os("PATH") else {
        return false;
    };
    std::env::split_paths(&paths).any(|dir| {
        let candidate = dir.join(program);
        candidate.is_file()
    })
}

/// `yevc doctor`: environment + (optionally) project health checks.
/// Honest scope: local checks only, no network probes.
/// Closure24: the build-script OS-sandbox decision
/// for this platform, as audit/doctor report it.
/// Linux/Android probe and apply
/// Landlock/seccomp/namespaces at build time;
/// macOS (Seatbelt profile) and Windows (Job Object
/// with restricted token/AppContainer) have a decided
/// design and reporting layer but no applied layer
/// until device-tested there, and audit must say
/// that plainly instead of implying a sandbox.
pub fn build_sandbox_decision() -> &'static str {
    match std::env::consts::OS {
        "linux" | "android" => {
            "Linux Landlock/seccomp/namespaces, probed and applied at build time"
        }
        "macos" => {
            "no OS sandbox applied on macOS yet (Seatbelt profile decided, \
             generated and reported, not applied until macOS device-tested)"
        }
        "windows" => {
            "no OS sandbox applied on Windows yet (Job Object + restricted \
             token/AppContainer decided and reported, not applied until \
             Windows device-tested)"
        }
        _ => "no OS sandbox on this platform",
    }
}

pub fn doctor_checks(project: Option<&std::path::Path>, version: &str) -> Vec<DoctorCheck> {
    let mut checks = Vec::new();
    let mut push = |name: &str, status: &'static str, detail: String| {
        checks.push(DoctorCheck {
            name: name.to_string(),
            status,
            detail,
        });
    };
    push("yevc", "ok", format!("yevc {version}"));
    push(
        "platform",
        "ok",
        format!("{} / {}", std::env::consts::OS, std::env::consts::ARCH),
    );
    // Closure24: name the build-script sandbox
    // decision for this platform; warn where no
    // layer is applied yet (macOS/Windows), so a
    // clean doctor never implies confinement that
    // does not exist.
    push(
        "build-sandbox",
        match std::env::consts::OS {
            "linux" | "android" => "ok",
            _ => "warn",
        },
        build_sandbox_decision().to_string(),
    );
    if on_path("cc") {
        push("cc", "ok", "cc found (only needed for --linker=cc)".into());
    } else {
        push(
            "cc",
            "warn",
            "cc not on PATH (only needed for --linker=cc; the built-in assembler/linker needs no cc)".into(),
        );
    }
    match std::env::var("YEV_REGISTRY") {
        Ok(reg) if reg.starts_with("http://") => push(
            "registry",
            "warn",
            format!("YEV_REGISTRY={reg} (plain HTTP: localhost/trusted networks only)"),
        ),
        Ok(reg) if reg.starts_with("https://") => push(
            "registry",
            "fail",
            format!(
                "YEV_REGISTRY={reg} (the std-only client has no TLS; use http:// or a directory)"
            ),
        ),
        Ok(reg) if !reg.is_empty() => {
            if std::path::Path::new(&reg).is_dir() {
                push("registry", "ok", format!("YEV_REGISTRY={reg}"));
            } else {
                push(
                    "registry",
                    "warn",
                    format!("YEV_REGISTRY={reg} does not exist yet"),
                );
            }
        }
        _ => push(
            "registry",
            "ok",
            "YEV_REGISTRY unset; using <project>/yev-registry then ./yev-registry".into(),
        ),
    }
    let require = std::env::var("YEV_REQUIRE_SIGNATURE")
        .is_ok_and(|v| matches!(v.trim(), "1" | "true" | "yes"));
    let trusted = std::env::var("YEV_TRUSTED_PUBLIC_KEYS").unwrap_or_default();
    if require || !trusted.trim().is_empty() {
        push(
            "signing-policy",
            "ok",
            "unsigned/untrusted packages are refused (YEV_REQUIRE_SIGNATURE/YEV_TRUSTED_PUBLIC_KEYS set)".into(),
        );
    } else {
        push(
            "signing-policy",
            "warn",
            "unsigned packages are accepted; set YEV_REQUIRE_SIGNATURE=1 to refuse them".into(),
        );
    }
    if let Some(dir) = project {
        match read_manifest(dir) {
            Ok(manifest) => match validate_manifest_basic(&manifest, false) {
                Ok(()) => {
                    push(
                        "manifest",
                        "ok",
                        format!(
                            "{} {} (entry {})",
                            manifest.name, manifest.version, manifest.entry
                        ),
                    );
                    let entry = dir.join(&manifest.entry);
                    if entry.is_file() {
                        push("entry", "ok", entry.display().to_string());
                    } else {
                        push(
                            "entry",
                            "fail",
                            format!("{} does not exist", entry.display()),
                        );
                    }
                    match resolve_project_graph(dir).map(|(_, deps)| deps) {
                        Ok(deps) => push(
                            "dependencies",
                            "ok",
                            format!("{} resolved and verified", deps.len()),
                        ),
                        Err(e) => push("dependencies", "fail", e),
                    }
                    match expected_lockfile(dir) {
                        Ok((_, _, expected)) => {
                            let lock_path = project_context(dir)
                                .map(|ctx| ctx.lock_dir.join("yev.lock"))
                                .unwrap_or_else(|_| dir.join("yev.lock"));
                            match std::fs::read_to_string(&lock_path) {
                                Ok(actual) if actual == expected => {
                                    push("lockfile", "ok", "yev.lock is up to date".into())
                                }
                                Ok(_) => push(
                                    "lockfile",
                                    "warn",
                                    "yev.lock is stale; run `yevc lock`".into(),
                                ),
                                Err(_) => push(
                                    "lockfile",
                                    "warn",
                                    "no yev.lock yet; run `yevc lock` or `yevc build`".into(),
                                ),
                            }
                        }
                        Err(e) => push("lockfile", "warn", e.message),
                    }
                }
                Err(e) => push("manifest", "fail", e),
            },
            Err(e) => push("manifest", "fail", e),
        }
    }
    checks
}

/// `yevc inspect` for a directory: a published package
/// (yev-package.json, fully verified) or a project (yev.toml).
pub fn inspect_dir(dir: &std::path::Path, json: bool) -> ToolResult<String> {
    if !dir.is_dir() {
        return Err(ToolError::io(format!(
            "{} is not a directory",
            dir.display()
        )));
    }
    if dir.join("yev-package.json").is_file() {
        let verified = verify_package_dir(dir, None, None).map_err(ToolError::refused)?;
        let total: u64 = verified.files.iter().map(|f| f.size).sum();
        if json {
            let files: Vec<String> = verified
                .files
                .iter()
                .map(|f| {
                    format!(
                        "{{\"path\":\"{}\",\"sha256\":\"{}\",\"size\":{}}}",
                        json_escape(&f.path),
                        f.sha256,
                        f.size
                    )
                })
                .collect();
            return Ok(format!(
                "{{\"kind\":\"package\",\"name\":\"{}\",\"version\":\"{}\",\"entry\":\"{}\",\"entry_hash\":\"{}\",\"signer\":{},\"files\":[{}],\"total_bytes\":{}}}\n",
                json_escape(&verified.meta.name),
                json_escape(&verified.meta.version),
                json_escape(&verified.meta.entry),
                verified.meta.entry_hash.as_deref().unwrap_or(""),
                verified
                    .signer
                    .as_ref()
                    .map(|s| format!("\"{s}\""))
                    .unwrap_or_else(|| "null".to_string()),
                files.join(","),
                total
            ));
        }
        let mut out = format!(
            "package {} {}\nentry: {}\nfiles: {} ({total} bytes)\n",
            verified.meta.name,
            verified.meta.version,
            verified.meta.entry,
            verified.files.len()
        );
        match &verified.signer {
            Some(key) => out.push_str(&format!(
                "signer: ed25519 {} ({key}) — signature verified\n",
                key_fingerprint(key)
            )),
            None => out.push_str("signer: unsigned (file hashes verified)\n"),
        }
        for f in &verified.files {
            out.push_str(&format!(
                "  {} ({} bytes, sha256 {})\n",
                f.path, f.size, f.sha256
            ));
        }
        return Ok(out);
    }
    let manifest = read_manifest(dir).map_err(ToolError::io)?;
    validate_manifest_basic(&manifest, false).map_err(ToolError::io)?;
    let entry_bytes = std::fs::read(dir.join(&manifest.entry)).unwrap_or_default();
    let files = collect_package_files(dir, false).map_err(ToolError::io)?;
    let total: u64 = files.iter().map(|f| f.size).sum();
    let resolved = resolve_project_graph(dir).map(|(_, deps)| deps);
    let has_lock = project_context(dir)
        .map(|ctx| ctx.lock.is_some())
        .unwrap_or(false);
    if json {
        let deps: Vec<String> = manifest
            .dependencies
            .iter()
            .map(|(n, v)| {
                let signer = resolved
                    .as_ref()
                    .ok()
                    .and_then(|deps| deps.iter().find(|p| &p.name == n))
                    .and_then(|p| p.signer.clone());
                format!(
                    "{{\"name\":\"{}\",\"version\":\"{}\",\"signer\":{}}}",
                    json_escape(n),
                    json_escape(v),
                    signer
                        .map(|s| format!("\"{s}\""))
                        .unwrap_or_else(|| "null".to_string())
                )
            })
            .collect();
        return Ok(format!(
            "{{\"kind\":\"project\",\"name\":\"{}\",\"version\":\"{}\",\"entry\":\"{}\",\"entry_hash\":\"{}\",\"entry_sha256\":\"{}\",\"license\":{},\"repository\":{},\"dependencies\":[{}],\"dependencies_resolved\":{},\"publishable_files\":{},\"publishable_bytes\":{},\"lockfile\":{}}}\n",
            json_escape(&manifest.name),
            json_escape(&manifest.version),
            json_escape(&manifest.entry),
            fnv_hash(&entry_bytes),
            sha256_hex(&entry_bytes),
            manifest
                .license
                .as_ref()
                .map(|s| format!("\"{}\"", json_escape(s)))
                .unwrap_or_else(|| "null".to_string()),
            manifest
                .repository
                .as_ref()
                .map(|s| format!("\"{}\"", json_escape(s)))
                .unwrap_or_else(|| "null".to_string()),
            deps.join(","),
            resolved.is_ok(),
            files.len(),
            total,
            has_lock
        ));
    }
    let mut out = format!(
        "project {} {}\nentry: {} (hash {}, sha256 {})\n",
        manifest.name,
        manifest.version,
        manifest.entry,
        fnv_hash(&entry_bytes),
        sha256_hex(&entry_bytes)
    );
    if let Some(license) = &manifest.license {
        out.push_str(&format!("license: {license}\n"));
    }
    if let Some(repository) = &manifest.repository {
        out.push_str(&format!("repository: {repository}\n"));
    }
    out.push_str(&format!(
        "publishable files: {} ({total} bytes)\nlockfile: {}\ndependencies: {}\n",
        files.len(),
        if has_lock { "yev.lock present" } else { "none" },
        manifest.dependencies.len()
    ));
    for (name, version) in &manifest.dependencies {
        let note = match &resolved {
            Ok(deps) => match deps.iter().find(|p| &p.name == name) {
                Some(pkg) => match &pkg.signer {
                    Some(key) => format!("signed by {}", key_fingerprint(key)),
                    None => "unsigned".to_string(),
                },
                None => "not resolved".to_string(),
            },
            Err(_) => "unresolved".to_string(),
        };
        out.push_str(&format!("  {name} {version} ({note})\n"));
    }
    if let Err(e) = &resolved {
        out.push_str(&format!("dependency resolution: {e}\n"));
    }
    Ok(out)
}

/// `yevc generate <module|test|example> <name> [project-dir]`:
/// scaffold one file (plus its .expected for a test). Never
/// overwrites an existing file.
pub fn generate_file(project: &std::path::Path, kind: &str, name: &str) -> ToolResult<Vec<String>> {
    let valid_ident = !name.is_empty()
        && name.len() <= 64
        && name
            .chars()
            .next()
            .is_some_and(|c| c.is_ascii_alphabetic() || c == '_')
        && name.chars().all(|c| c.is_ascii_alphanumeric() || c == '_');
    if !valid_ident {
        return Err(ToolError::io(format!(
            "invalid name `{name}` (letters, digits, `_`; must not start with a digit)"
        )));
    }
    if !project.join("yev.toml").is_file() {
        return Err(ToolError::io(format!(
            "{} is not a YEV project (no yev.toml); run `yevc init` first",
            project.display()
        )));
    }
    let files: Vec<(String, String)> = match kind {
        "module" => vec![(
            format!("src/{name}.yev"),
            format!(
                "// {name} module.\n\nfn {name}_ready() -> Bool {{\n    return true;\n}}\n"
            ),
        )],
        "test" => vec![
            (
                format!("tests/{name}.yev"),
                format!(
                    "fn main() -> Int {{\n    println(\"{name} ok\");\n    return 0;\n}}\n"
                ),
            ),
            (format!("tests/{name}.expected"), format!("{name} ok\n")),
        ],
        "example" => vec![(
            format!("examples/{name}.yev"),
            format!(
                "// {name} example.\nfn main() -> Int {{\n    println(\"{name}\");\n    return 0;\n}}\n"
            ),
        )],
        other => {
            return Err(ToolError::io(format!(
                "unknown generate kind `{other}` (module, test or example)"
            )))
        }
    };
    for (rel, _) in &files {
        if project.join(rel).exists() {
            return Err(ToolError::refused(format!(
                "{} already exists; refusing to overwrite",
                project.join(rel).display()
            )));
        }
    }
    let mut created = Vec::new();
    for (rel, content) in &files {
        let path = project.join(rel);
        if let Some(parent) = path.parent() {
            std::fs::create_dir_all(parent)
                .map_err(|e| ToolError::io(format!("cannot create {}: {e}", parent.display())))?;
        }
        std::fs::write(&path, content)
            .map_err(|e| ToolError::io(format!("cannot write {}: {e}", path.display())))?;
        created.push(path.display().to_string());
    }
    Ok(created)
}

/// Deterministic ustar archive bytes (mtime 0, uid/gid 0, mode
/// 0644): the same inputs always produce the same archive, so its
/// SHA-256 is a stable package identity.
pub fn tar_bytes(entries: &[(String, Vec<u8>)]) -> Result<Vec<u8>, String> {
    fn put(dst: &mut [u8], text: &str) {
        dst[..text.len()].copy_from_slice(text.as_bytes());
    }
    let mut out = Vec::new();
    for (name, data) in entries {
        if !safe_package_path(name) {
            return Err(format!("unsafe archive path `{name}`"));
        }
        let (prefix, short) = if name.len() <= 100 {
            ("", name.as_str())
        } else {
            // ustar prefix split at a '/' boundary.
            let mut split = None;
            for (i, c) in name.char_indices() {
                if c == '/' && i <= 155 && name.len() - i - 1 <= 100 {
                    split = Some(i);
                }
            }
            let Some(i) = split else {
                return Err(format!("archive path `{name}` is too long for ustar"));
            };
            (&name[..i], &name[i + 1..])
        };
        let mut header = [0u8; 512];
        put(&mut header[0..100], short);
        put(&mut header[100..108], "0000644\0");
        put(&mut header[108..116], "0000000\0");
        put(&mut header[116..124], "0000000\0");
        put(&mut header[124..136], &format!("{:011o}\0", data.len()));
        put(&mut header[136..148], "00000000000\0");
        header[156] = b'0';
        put(&mut header[257..263], "ustar\0");
        put(&mut header[263..265], "00");
        put(&mut header[265..297], "yev");
        put(&mut header[297..329], "yev");
        if !prefix.is_empty() {
            put(&mut header[345..500], prefix);
        }
        // Checksum: sum with the checksum field as spaces.
        for b in &mut header[148..156] {
            *b = b' ';
        }
        let sum: u32 = header.iter().map(|b| *b as u32).sum();
        put(&mut header[148..156], &format!("{sum:06o}\0 "));
        out.extend_from_slice(&header);
        out.extend_from_slice(data);
        let pad = (512 - data.len() % 512) % 512;
        out.resize(out.len() + pad, 0);
    }
    out.resize(out.len() + 1024, 0);
    Ok(out)
}

pub struct PackageReport {
    pub archive: std::path::PathBuf,
    pub files: usize,
    pub bytes: usize,
    pub sha256: String,
    pub signer: Option<String>,
}

/// `yevc package`: bundle a project into a deterministic
/// `<name>-<version>.tar` containing exactly the publishable files
/// plus yev-package.json / yev-files.json (signed when a key is
/// given) — the same content `publish` would put in a registry,
/// as one file. Extracting it yields a verifiable package dir.
pub fn package_project(
    dir: &std::path::Path,
    out: Option<&std::path::Path>,
    sign_key: Option<&std::path::Path>,
) -> ToolResult<PackageReport> {
    if !dir.is_dir() {
        return Err(ToolError::io(format!(
            "{} is not a project directory",
            dir.display()
        )));
    }
    let manifest = read_manifest(dir).map_err(ToolError::io)?;
    validate_manifest_basic(&manifest, true).map_err(ToolError::io)?;
    let seed = match sign_key {
        Some(key_path) => Some(load_signing_seed(key_path).map_err(ToolError::io)?),
        None => None,
    };
    let archive = out.map(|p| p.to_path_buf()).unwrap_or_else(|| {
        dir.join("build")
            .join(format!("{}-{}.tar", manifest.name, manifest.version))
    });
    // The archive itself must not be packaged on a re-run when the
    // output lives inside the project outside build/.
    let archive_rel = archive
        .strip_prefix(dir)
        .ok()
        .map(|p| p.to_string_lossy().replace('\\', "/"));
    let mut files = collect_package_files(dir, false).map_err(ToolError::io)?;
    if let Some(rel) = &archive_rel {
        files.retain(|f| &f.path != rel);
    }
    if !files.iter().any(|f| f.path == manifest.entry) {
        return Err(ToolError::io(format!(
            "entry {} is not among the publishable files",
            manifest.entry
        )));
    }
    let entry_bytes = std::fs::read(dir.join(&manifest.entry))
        .map_err(|e| ToolError::io(format!("cannot read entry: {e}")))?;
    let entry_hash = fnv_hash(&entry_bytes);
    let signature = seed.as_ref().map(|seed| {
        sign_package(
            seed,
            &manifest.name,
            &manifest.version,
            &manifest.entry,
            &entry_hash,
            &files,
        )
    });
    let mut entries: Vec<(String, Vec<u8>)> = Vec::new();
    for f in &files {
        let bytes = std::fs::read(dir.join(&f.path))
            .map_err(|e| ToolError::io(format!("cannot read {}: {e}", f.path)))?;
        entries.push((f.path.clone(), bytes));
    }
    entries.push((
        "yev-package.json".to_string(),
        package_meta_json(
            &manifest.name,
            &manifest.version,
            &manifest.entry,
            &entry_hash,
            &files,
            signature.as_ref(),
        )
        .into_bytes(),
    ));
    entries.push((
        "yev-files.json".to_string(),
        format!("{{\"files\":{}}}\n", package_files_json(&files)).into_bytes(),
    ));
    entries.sort_by(|a, b| a.0.cmp(&b.0));
    let bytes = tar_bytes(&entries).map_err(ToolError::io)?;
    if let Some(parent) = archive.parent() {
        if !parent.as_os_str().is_empty() {
            std::fs::create_dir_all(parent)
                .map_err(|e| ToolError::io(format!("cannot create {}: {e}", parent.display())))?;
        }
    }
    std::fs::write(&archive, &bytes)
        .map_err(|e| ToolError::io(format!("cannot write {}: {e}", archive.display())))?;
    Ok(PackageReport {
        sha256: sha256_hex(&bytes),
        bytes: bytes.len(),
        files: files.len(),
        signer: signature.map(|s| s.public_key),
        archive,
    })
}

/// `yevc sign <target> --key <file>`:
/// - a package directory (yev-package.json present): re-sign its
///   metadata in place after checking the files still match;
/// - a project directory: write signed yev-package.json +
///   yev-files.json in place (strict: secrets/symlinks refuse);
/// - a plain file: write a detached `<file>.sig.json` Ed25519
///   signature over the file's SHA-256.
///
/// Every path verifies the result before reporting success.
pub fn sign_target(target: &std::path::Path, key: &std::path::Path) -> ToolResult<String> {
    let seed = load_signing_seed(key).map_err(ToolError::io)?;
    if target.is_file() {
        let bytes = std::fs::read(target)
            .map_err(|e| ToolError::io(format!("cannot read {}: {e}", target.display())))?;
        let digest = sha256_hex(&bytes);
        let name = target
            .file_name()
            .map(|n| n.to_string_lossy().to_string())
            .unwrap_or_default();
        let payload = format!("yev-file-sig v1\n{name}\n{digest}\n");
        let public_key = hex_encode(&ed25519_public_key(&seed));
        let signature = hex_encode(&ed25519_sign(&seed, payload.as_bytes()));
        let sig_path = std::path::PathBuf::from(format!("{}.sig.json", target.display()));
        let json = format!(
            "{{\"format\":\"yev-file-sig 1\",\"file\":\"{}\",\"sha256\":\"{digest}\",\"signing-alg\":\"ed25519\",\"signing-public-key\":\"{public_key}\",\"signature\":\"{signature}\"}}\n",
            json_escape(&name)
        );
        std::fs::write(&sig_path, json)
            .map_err(|e| ToolError::io(format!("cannot write {}: {e}", sig_path.display())))?;
        let public: [u8; 32] = hex_decode(&public_key).unwrap().try_into().unwrap();
        let sig: [u8; 64] = hex_decode(&signature).unwrap().try_into().unwrap();
        if !ed25519_verify(&public, payload.as_bytes(), &sig) {
            return Err(ToolError::io("internal error: signature did not verify"));
        }
        return Ok(format!(
            "signed {} -> {} (ed25519 {}, sha256 {digest})",
            target.display(),
            sig_path.display(),
            key_fingerprint(&public_key)
        ));
    }
    if !target.is_dir() {
        return Err(ToolError::io(format!(
            "{} is not a file or directory",
            target.display()
        )));
    }
    let (name, version, entry, files) = if target.join("yev-package.json").is_file() {
        let text = std::fs::read_to_string(target.join("yev-package.json"))
            .map_err(|e| ToolError::io(format!("cannot read yev-package.json: {e}")))?;
        let meta = parse_package_meta(&text).map_err(ToolError::io)?;
        let files = collect_package_files(target, true).map_err(ToolError::refused)?;
        if let Some(listed) = &meta.files {
            if *listed != files {
                return Err(ToolError::refused(
                    "package files no longer match yev-package.json; refusing to sign a modified package (re-package or re-publish it)",
                ));
            }
        }
        (meta.name, meta.version, meta.entry, files)
    } else {
        let manifest = read_manifest(target).map_err(ToolError::io)?;
        validate_manifest_basic(&manifest, true).map_err(ToolError::io)?;
        let files = collect_package_files(target, true).map_err(ToolError::refused)?;
        (manifest.name, manifest.version, manifest.entry, files)
    };
    if !files.iter().any(|f| f.path == entry) {
        return Err(ToolError::io(format!(
            "entry {entry} is not among the package files"
        )));
    }
    let entry_bytes = std::fs::read(target.join(&entry))
        .map_err(|e| ToolError::io(format!("cannot read entry {entry}: {e}")))?;
    let entry_hash = fnv_hash(&entry_bytes);
    let signature = sign_package(&seed, &name, &version, &entry, &entry_hash, &files);
    let meta = package_meta_json(
        &name,
        &version,
        &entry,
        &entry_hash,
        &files,
        Some(&signature),
    );
    std::fs::write(target.join("yev-package.json"), meta)
        .map_err(|e| ToolError::io(format!("cannot write yev-package.json: {e}")))?;
    std::fs::write(
        target.join("yev-files.json"),
        format!("{{\"files\":{}}}\n", package_files_json(&files)),
    )
    .map_err(|e| ToolError::io(format!("cannot write yev-files.json: {e}")))?;
    let verified = verify_package_dir(target, Some(&name), Some(&version))
        .map_err(|e| ToolError::io(format!("signed package did not verify: {e}")))?;
    Ok(format!(
        "signed {name} {version} in {} (ed25519 {}, {} files, verified)",
        target.display(),
        key_fingerprint(&verified.signer.unwrap_or_default()),
        verified.files.len()
    ))
}

// ---------------------------------------------------------------------
// HTTPS registry transport + `yevc registry serve`
//
// The TLS and HTTP layers are written in YEV (std/tls.yev,
// std/https.yev). This bootstrap code only orchestrates: it
// concatenates the relevant std units with a small main program,
// compiles that with yevc itself, caches the helper binary under
// the package cache, and runs it. No TLS implementation lives in
// Rust; removing the YEV std units removes the feature.
//
// Trust anchors for https:// registries: $YEV_REGISTRY_CA_FILE
// (a PEM file) when set, else the first existing system CA bundle.
// Verification is always on; there is no skip-verify option.
// ---------------------------------------------------------------------

const YEV_STD_HASH: &str = include_str!("../std/hash.yev");
const YEV_STD_ENCODING: &str = include_str!("../std/encoding.yev");
const YEV_STD_CRYPTO: &str = include_str!("../std/crypto.yev");
const YEV_STD_X509: &str = include_str!("../std/x509.yev");
const YEV_STD_TLS: &str = include_str!("../std/tls.yev");
const YEV_STD_HTTP: &str = include_str!("../std/http.yev");
const YEV_STD_CONCURRENT: &str = include_str!("../std/concurrent.yev");
const YEV_STD_HTTP2: &str = include_str!("../std/http2.yev");
const YEV_STD_HTTPS: &str = include_str!("../std/https.yev");

/// One self-contained YEV program: the std units the HTTPS layer
/// needs (imports stripped; they already share one namespace when
/// imported normally) plus `main_source`.
fn yev_https_program(main_source: &str) -> String {
    let mut out = String::new();
    for unit in [
        YEV_STD_HASH,
        YEV_STD_ENCODING,
        YEV_STD_CRYPTO,
        YEV_STD_X509,
        YEV_STD_TLS,
        YEV_STD_HTTP,
        // std/http2.yev imports concurrent.yev (Mutex for the
        // shared connection); without it the serve helper does
        // not compile and `registry serve` cannot start.
        YEV_STD_CONCURRENT,
        YEV_STD_HTTP2,
        YEV_STD_HTTPS,
    ] {
        for line in unit.lines() {
            if !line.starts_with("import \"") {
                out.push_str(line);
                out.push('\n');
            }
        }
    }
    out.push_str(main_source);
    out
}

const HTTPS_FETCH_MAIN: &str = r#"
// yevc https registry fetch helper (generated; the TLS/HTTP
// implementation is std/https.yev above).
// Args: <dial-host> <port> <server-name> <ca-pem-file>
//       <request-path> <host-header> <output-file>
fn helper_parse_port(text: &String) -> Int {
    var value = 0;
    var i = 0;
    while i < text.len() {
        let digit = text.byte_at(i) - 48;
        if digit < 0 || digit > 9 {
            return 0 - 1;
        }
        value = value * 10 + digit;
        i = i + 1;
    }
    return value;
}
fn main() -> Int {
    if arg_count() < 7 {
        eprintln("usage: https-fetch <dial> <port> <name> <ca> <path> <host> <out>");
        return 2;
    }
    let port = helper_parse_port(&arg(2));
    let ca_pem = match read_file(&arg(4)) {
        Ok(content) => content,
        Err(e) => ""
    };
    if port <= 0 || ca_pem.len() == 0 {
        eprintln("https-fetch: bad port or unreadable CA file");
        return 1;
    }
    var result = https_get_raw(&arg(1), port, &arg(3), &ca_pem,
        &arg(5), &arg(6));
    match result {
        Ok(raw) => {
            if write_file(&arg(7), &raw) {
                return 0;
            }
            eprintln("https-fetch: cannot write output file");
            return 1;
        },
        Err(reason) => {
            eprintln("https-fetch: " + reason);
            return 1;
        }
    };
    return 1;
}
"#;

const HTTPS_SERVE_DYNAMIC_MAIN: &str = r#"
// yevc registry serve helper (generated; the TLS/HTTP
// implementation is std/https.yev above). Dynamic mode:
// TLS + request framing here, registry policy in yevc,
// raw request/response exchanged through the IPC dir.
// Args: <port> <ipc-dir> <cert-chain-pem-file>
//       <key-pem-file> <max-requests>
fn helper_parse_port(text: &String) -> Int {
    var value = 0;
    var i = 0;
    while i < text.len() {
        let digit = text.byte_at(i) - 48;
        if digit < 0 || digit > 9 {
            return 0 - 1;
        }
        value = value * 10 + digit;
        i = i + 1;
    }
    return value;
}
fn main() -> Int {
    if arg_count() < 6 {
        eprintln("usage: https-serve-dynamic <port> <ipc> <chain> <key> <max>");
        return 2;
    }
    let port = helper_parse_port(&arg(1));
    let max_requests = helper_parse_port(&arg(5));
    let chain_pem = match read_file(&arg(3)) {
        Ok(content) => content,
        Err(e) => ""
    };
    let key_pem = match read_file(&arg(4)) {
        Ok(content) => content,
        Err(e) => ""
    };
    if port <= 0 || max_requests < 0 || chain_pem.len() == 0
        || key_pem.len() == 0 {
        eprintln("https-serve-dynamic: bad arguments or unreadable PEM files");
        return 1;
    }
    println("yev registry serving https://127.0.0.1:"
        + to_string(port)
        + "/ (TLS, HTTP/2 + HTTP/1.1, concurrent, std/https.yev)");
    var result = https_serve_dynamic(port, &arg(2),
        &chain_pem, &key_pem, max_requests);
    match result {
        Ok(served) => {
            println("yev registry served " + to_string(served)
                + " connection(s)");
            return 0;
        },
        Err(reason) => {
            eprintln("https-serve-dynamic: " + reason);
            return 1;
        }
    };
    return 1;
}
"#;

const HTTPS_REQUEST_MAIN: &str = r#"
// yevc https registry request helper (generated; the
// TLS/HTTP implementation is std/https.yev above). Sends
// one caller-built raw request (publish PUT / yank POST)
// with mandatory certificate verification.
// Args: <dial-host> <port> <server-name> <ca-pem-file>
//       <request-file> <output-file>
fn helper_parse_port(text: &String) -> Int {
    var value = 0;
    var i = 0;
    while i < text.len() {
        let digit = text.byte_at(i) - 48;
        if digit < 0 || digit > 9 {
            return 0 - 1;
        }
        value = value * 10 + digit;
        i = i + 1;
    }
    return value;
}
fn main() -> Int {
    if arg_count() < 7 {
        eprintln("usage: https-request <dial> <port> <name> <ca> <request> <out>");
        return 2;
    }
    let port = helper_parse_port(&arg(2));
    let ca_pem = match read_file(&arg(4)) {
        Ok(content) => content,
        Err(e) => ""
    };
    let request = match read_file(&arg(5)) {
        Ok(content) => content,
        Err(e) => ""
    };
    if port <= 0 || ca_pem.len() == 0 || request.len() == 0 {
        eprintln("https-request: bad port, CA file or request file");
        return 1;
    }
    var result = https_request_raw(&arg(1), port, &arg(3),
        &ca_pem, &request);
    match result {
        Ok(raw) => {
            if write_file(&arg(6), &raw) {
                return 0;
            }
            eprintln("https-request: cannot write output file");
            return 1;
        },
        Err(reason) => {
            eprintln("https-request: " + reason);
            return 1;
        }
    };
    return 1;
}
"#;

/// Compile (or reuse) a cached YEV helper program. The cache key
/// covers the full generated source, so a std change rebuilds.
fn build_yev_https_helper(name: &str, main_source: &str) -> Result<std::path::PathBuf, String> {
    let source = yev_https_program(main_source);
    let root = if let Ok(dir) = std::env::var("YEV_CACHE") {
        if dir.is_empty() {
            default_cache_root()
        } else {
            std::path::PathBuf::from(dir)
        }
    } else {
        default_cache_root()
    };
    let dir = root
        .join("tls-helpers")
        .join(format!("{name}-{}", fnv_hash(source.as_bytes())));
    let binary = dir.join(name);
    if binary.is_file() {
        return Ok(binary);
    }
    std::fs::create_dir_all(&dir)
        .map_err(|e| format!("cannot create helper cache {}: {e}", dir.display()))?;
    let source_path = dir.join(format!("{name}.yev"));
    std::fs::write(&source_path, &source)
        .map_err(|e| format!("cannot write helper source {}: {e}", source_path.display()))?;
    let tmp_binary = dir.join(format!("{name}.tmp-{}", std::process::id()));
    let yevc =
        std::env::current_exe().map_err(|e| format!("cannot locate the yevc executable: {e}"))?;
    let output = std::process::Command::new(&yevc)
        .arg("build")
        .arg(&source_path)
        .arg("-o")
        .arg(&tmp_binary)
        .output()
        .map_err(|e| format!("cannot run yevc to build the https helper: {e}"))?;
    if !output.status.success() {
        return Err(format!(
            "building the https helper from std/https.yev failed: {}{}",
            String::from_utf8_lossy(&output.stdout),
            String::from_utf8_lossy(&output.stderr)
        ));
    }
    match std::fs::rename(&tmp_binary, &binary) {
        Ok(()) => Ok(binary),
        Err(_) if binary.is_file() => {
            // Another process won the race; its binary is identical
            // (same source hash directory).
            let _ = std::fs::remove_file(&tmp_binary);
            Ok(binary)
        }
        Err(e) => Err(format!(
            "cannot install https helper {}: {e}",
            binary.display()
        )),
    }
}

/// Trust anchors for https registries: $YEV_REGISTRY_CA_FILE, else
/// the system bundle. No bundle and no override is an error, never
/// a silent skip of verification.
fn registry_ca_file() -> Result<std::path::PathBuf, String> {
    if let Ok(path) = std::env::var("YEV_REGISTRY_CA_FILE") {
        if !path.is_empty() {
            let path = std::path::PathBuf::from(&path);
            if path.is_file() {
                return Ok(path);
            }
            return Err(format!(
                "YEV_REGISTRY_CA_FILE {} does not exist",
                path.display()
            ));
        }
    }
    for candidate in [
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/pki/tls/certs/ca-bundle.crt",
        "/etc/ssl/cert.pem",
        "/usr/local/etc/openssl/cert.pem",
    ] {
        let path = std::path::PathBuf::from(candidate);
        if path.is_file() {
            return Ok(path);
        }
    }
    Err(
        "no CA bundle found for https registry verification; set YEV_REGISTRY_CA_FILE to a PEM file of trust anchors"
            .to_string(),
    )
}

/// Split `host`, `host:port`, `[ipv6]`, `[ipv6]:port`.
fn split_authority(authority: &str, default_port: u16) -> Result<(String, u16), String> {
    if let Some(rest) = authority.strip_prefix('[') {
        let Some((host, tail)) = rest.split_once(']') else {
            return Err(format!("malformed registry authority `{authority}`"));
        };
        let port = match tail.strip_prefix(':') {
            Some(p) => p
                .parse::<u16>()
                .map_err(|_| format!("invalid port in registry authority `{authority}`"))?,
            None if tail.is_empty() => default_port,
            None => return Err(format!("malformed registry authority `{authority}`")),
        };
        return Ok((host.to_string(), port));
    }
    match authority.rsplit_once(':') {
        Some((host, p)) if !host.is_empty() => Ok((
            host.to_string(),
            p.parse::<u16>()
                .map_err(|_| format!("invalid port in registry authority `{authority}`"))?,
        )),
        _ => Ok((authority.to_string(), default_port)),
    }
}

/// Resolve a registry host to the IPv4 literal the YEV TCP layer
/// dials (SNI + hostname verification keep the original name).
fn resolve_dial_host(host: &str, port: u16) -> Result<String, String> {
    use std::net::ToSocketAddrs;
    let addrs: Vec<std::net::SocketAddr> = (host, port)
        .to_socket_addrs()
        .map_err(|e| format!("cannot resolve registry host `{host}`: {e}"))?
        .collect();
    addrs
        .iter()
        .find(|a| a.is_ipv4())
        .map(|a| a.ip().to_string())
        .ok_or_else(|| {
            format!(
                "registry host `{host}` has no IPv4 address (the YEV TLS client dials IPv4; IPv6 registries are not supported yet)"
            )
        })
}

/// One https GET through the YEV helper; returns the raw HTTP
/// response bytes. The hostname is resolved here (the YEV TCP
/// layer dials IPv4 literals), while SNI and certificate hostname
/// verification use the original name inside the helper.
fn https_fetch_raw(
    base: &HttpBase,
    authority: &str,
    request_path: &str,
) -> Result<Vec<u8>, String> {
    let (host, port) = split_authority(authority, 443)?;
    if host.is_empty() {
        return Err(format!("registry {} has no host", base.display));
    }
    let dial = resolve_dial_host(&host, port)?;
    let ca_file = registry_ca_file()?;
    let helper = build_yev_https_helper("https-fetch", HTTPS_FETCH_MAIN)?;
    let out_path = std::env::temp_dir().join(format!(
        "yev-https-fetch-{}-{}.out",
        std::process::id(),
        fnv_hash(format!("{authority}{request_path}").as_bytes())
    ));
    let output = std::process::Command::new(&helper)
        .arg(&dial)
        .arg(port.to_string())
        .arg(&host)
        .arg(&ca_file)
        .arg(request_path)
        .arg(authority)
        .arg(&out_path)
        .output()
        .map_err(|e| format!("cannot run the https fetch helper: {e}"))?;
    if !output.status.success() {
        let _ = std::fs::remove_file(&out_path);
        return Err(format!(
            "https fetch from registry {} failed: {}",
            base.display,
            String::from_utf8_lossy(&output.stderr).trim()
        ));
    }
    let raw = std::fs::read(&out_path)
        .map_err(|e| format!("cannot read https fetch result {}: {e}", out_path.display()))?;
    let _ = std::fs::remove_file(&out_path);
    if raw.len() > HTTP_MAX_BODY + HTTP_MAX_HEADER {
        return Err(format!(
            "registry {} sent a response over the {} MiB limit",
            base.display,
            HTTP_MAX_BODY / (1024 * 1024)
        ));
    }
    Ok(raw)
}

/// Parse a complete raw HTTP response (the https helper returns
/// the whole response): status, Location header, decoded body.
fn parse_raw_http_response(
    raw: &[u8],
    base: &HttpBase,
    path: &str,
) -> Result<(u16, Option<String>, Vec<u8>), String> {
    let header_end = find_subslice(raw, b"\r\n\r\n")
        .map(|pos| pos + 4)
        .ok_or_else(|| format!("registry {} sent a malformed response", base.display))?;
    if header_end > HTTP_MAX_HEADER {
        return Err(format!(
            "registry {} sent an oversized response header",
            base.display
        ));
    }
    let header_text = String::from_utf8_lossy(&raw[..header_end]).to_string();
    let mut lines = header_text.lines();
    let status_line = lines.next().unwrap_or("");
    let status: u16 = status_line
        .split_whitespace()
        .nth(1)
        .and_then(|s| s.parse().ok())
        .ok_or_else(|| {
            format!(
                "registry {} sent a malformed status line `{status_line}`",
                base.display
            )
        })?;
    let mut content_length: Option<usize> = None;
    let mut chunked = false;
    let mut location: Option<String> = None;
    let mut content_encoding = String::new();
    for line in lines {
        if let Some((key, value)) = line.split_once(':') {
            let value = value.trim();
            match key.trim().to_ascii_lowercase().as_str() {
                "content-length" => content_length = value.parse().ok(),
                "transfer-encoding" => chunked = value.to_ascii_lowercase().contains("chunked"),
                "location" => location = Some(value.to_string()),
                "content-encoding" => content_encoding = value.to_string(),
                _ => {}
            }
        }
    }
    let mut body: Vec<u8> = raw[header_end..].to_vec();
    if chunked {
        body = decode_chunked(&body)
            .ok_or_else(|| format!("registry {} sent a malformed chunked body", base.display))?;
    } else if let Some(len) = content_length {
        if len > HTTP_MAX_BODY {
            return Err(format!(
                "registry {} sent a response over the {} MiB limit",
                base.display,
                HTTP_MAX_BODY / (1024 * 1024)
            ));
        }
        if body.len() < len {
            return Err(format!(
                "registry {} closed early: got {} of {len} bytes",
                base.display,
                body.len()
            ));
        }
        body.truncate(len);
    }
    if !content_encoding.is_empty() {
        body = decode_content_encoding(&content_encoding, &body, HTTP_MAX_BODY)
            .map_err(|e| format!("registry {} sent a bad compressed body: {e}", base.display))?;
    }
    if body.len() > HTTP_MAX_BODY {
        return Err(format!(
            "registry {} sent a response over the {} MiB limit",
            base.display,
            HTTP_MAX_BODY / (1024 * 1024)
        ));
    }
    let _ = path;
    Ok((status, location, body))
}

/// Build the served metadata JSON for one package version: the
/// on-disk metadata verbatim when it already lists files (so
/// signatures stay byte-identical), otherwise a constructed
/// document with the verified file list and any signature fields.
/// A yanked version gets `"yanked":true` injected; the signature
/// payload is computed from named fields, so the extra field does
/// not affect signature verification, and clients refuse yanked
/// versions unless YEV_ALLOW_YANKED=1.
fn served_metadata(
    dir: &std::path::Path,
    name: &str,
    version: &str,
    yanked: bool,
) -> Result<(String, Vec<PackageFile>), String> {
    let (text, files) = served_metadata_inner(dir, name, version)?;
    if yanked {
        let trimmed = text.trim_end();
        if let Some(stripped) = trimmed.strip_suffix('}') {
            return Ok((format!("{stripped},\"yanked\":true}}\n"), files));
        }
    }
    Ok((text, files))
}

fn served_metadata_inner(
    dir: &std::path::Path,
    name: &str,
    version: &str,
) -> Result<(String, Vec<PackageFile>), String> {
    let meta_path = dir.join("yev-package.json");
    if meta_path.is_file() {
        let text = std::fs::read_to_string(&meta_path)
            .map_err(|e| format!("cannot read {}: {e}", meta_path.display()))?;
        let verified = verify_package_dir(dir, Some(name), Some(version))?;
        if verified.meta.files.is_some() {
            return Ok((text, verified.files));
        }
        let files = collect_package_files(dir, true)?;
        let entry_hash = verified.meta.entry_hash.clone().unwrap_or_else(|| {
            fnv_hash(&std::fs::read(dir.join(&verified.meta.entry)).unwrap_or_default())
        });
        let mut json = format!(
            "{{\"name\":\"{}\",\"version\":\"{}\",\"entry\":\"{}\",\"entry-hash\":\"{}\"",
            json_escape(name),
            json_escape(version),
            json_escape(&verified.meta.entry),
            json_escape(&entry_hash)
        );
        if let Some(sig) = &verified.meta.signature {
            json.push_str(&format!(
                ",\"signing-alg\":\"{}\",\"signing-public-key\":\"{}\",\"signature\":\"{}\"",
                json_escape(&sig.alg),
                json_escape(&sig.public_key),
                json_escape(&sig.signature)
            ));
        }
        json.push_str(",\"files\":[");
        for (i, f) in files.iter().enumerate() {
            if i > 0 {
                json.push(',');
            }
            json.push_str(&format!(
                "{{\"path\":\"{}\",\"sha256\":\"{}\",\"size\":{}}}",
                json_escape(&f.path),
                f.sha256,
                f.size
            ));
        }
        json.push_str("]}\n");
        return Ok((json, files));
    }
    // Legacy package without metadata: conventional entry points,
    // hashes computed from the files as they are now (the same
    // trust-on-first-use the Studio server documents).
    let entry = ["src/lib.yev", "lib.yev", "src/main.yev"]
        .into_iter()
        .find(|candidate| dir.join(candidate).is_file())
        .ok_or_else(|| {
            format!(
                "package `{name}` {version} has no yev-package.json and no src/lib.yev, lib.yev or src/main.yev"
            )
        })?;
    let files = collect_package_files(dir, true)?;
    let entry_bytes = std::fs::read(dir.join(entry))
        .map_err(|e| format!("cannot read entry of `{name}` {version}: {e}"))?;
    let mut json = format!(
        "{{\"name\":\"{}\",\"version\":\"{}\",\"entry\":\"{}\",\"entry-hash\":\"{}\",\"files\":[",
        json_escape(name),
        json_escape(version),
        entry,
        fnv_hash(&entry_bytes)
    );
    for (i, f) in files.iter().enumerate() {
        if i > 0 {
            json.push(',');
        }
        json.push_str(&format!(
            "{{\"path\":\"{}\",\"sha256\":\"{}\",\"size\":{}}}",
            json_escape(&f.path),
            f.sha256,
            f.size
        ));
    }
    json.push_str("]}\n");
    Ok((json, files))
}

/// Snapshot a registry directory into a document root with the
/// registry protocol layout:
///
///   packages/{name}                                  -> versions JSON
///   packages/{name}/{version}/yev-package.json       -> metadata
///   packages/{name}/{version}/files/{path}           -> file bytes
///
/// Every package is verified (metadata, file hashes, signature)
/// before it is snapshotted; a broken package fails the snapshot
/// instead of being served. Returns the number of package
/// versions snapshotted.
pub fn snapshot_registry(
    registry: &std::path::Path,
    docroot: &std::path::Path,
) -> Result<usize, String> {
    if !registry.is_dir() {
        return Err(format!(
            "registry directory {} does not exist",
            registry.display()
        ));
    }
    let mut count = 0usize;
    let mut packages: Vec<_> = std::fs::read_dir(registry)
        .map_err(|e| format!("cannot read registry {}: {e}", registry.display()))?
        .collect::<Result<_, _>>()
        .map_err(|e| format!("cannot read registry {}: {e}", registry.display()))?;
    packages.sort_by_key(|e| e.file_name());
    for package in packages {
        if !package.path().is_dir() {
            continue;
        }
        let name = package.file_name().to_string_lossy().to_string();
        if !valid_package_name(&name) {
            continue;
        }
        let mut versions: Vec<String> = std::fs::read_dir(package.path())
            .map_err(|e| format!("cannot read {}: {e}", package.path().display()))?
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| format!("cannot read {}: {e}", package.path().display()))?
            .into_iter()
            .filter(|e| e.path().is_dir())
            .map(|e| e.file_name().to_string_lossy().to_string())
            .filter(|v| valid_version(v))
            .collect();
        versions.sort_by(|a, b| compare_versions(a, b));
        if versions.is_empty() {
            continue;
        }
        let pkg_docroot = docroot.join("packages").join(&name);
        std::fs::create_dir_all(&pkg_docroot)
            .map_err(|e| format!("cannot create {}: {e}", pkg_docroot.display()))?;
        let yanked = yanked_versions(registry, &name)?;
        let index = registry_index_json_full(registry, &name, &versions, &yanked);
        // The versions index lives at packages/{name}.json; the
        // YEV file server maps GET /packages/{name} onto it with
        // its "<path>.json" fallback (see std/https.yev), since
        // packages/{name}/ must also be the versions directory.
        std::fs::write(
            docroot.join("packages").join(format!("{name}.json")),
            &index,
        )
        .map_err(|e| format!("cannot write package index for `{name}`: {e}"))?;
        for version in &versions {
            let dir = package.path().join(version);
            let (metadata, files) =
                served_metadata(&dir, &name, version, yanked.iter().any(|y| y == version))?;
            let version_docroot = pkg_docroot.join(version);
            std::fs::create_dir_all(version_docroot.join("files"))
                .map_err(|e| format!("cannot create {}: {e}", version_docroot.display()))?;
            std::fs::write(version_docroot.join("yev-package.json"), &metadata)
                .map_err(|e| format!("cannot write metadata for `{name}` {version}: {e}"))?;
            for file in &files {
                let source = dir.join(&file.path);
                let dest = version_docroot.join("files").join(&file.path);
                if let Some(parent) = dest.parent() {
                    std::fs::create_dir_all(parent)
                        .map_err(|e| format!("cannot create {}: {e}", parent.display()))?;
                }
                let bytes = std::fs::read(&source)
                    .map_err(|e| format!("cannot read {}: {e}", source.display()))?;
                if bytes.len() as u64 != file.size || sha256_hex(&bytes) != file.sha256 {
                    return Err(format!(
                        "package `{name}` {version} file `{}` changed while snapshotting; refusing to serve it",
                        file.path
                    ));
                }
                std::fs::write(&dest, &bytes)
                    .map_err(|e| format!("cannot write {}: {e}", dest.display()))?;
            }
            count += 1;
        }
    }
    Ok(count)
}

/// `yevc registry serve`: verify every published package, then
/// serve the live registry over TLS in the foreground. The YEV
/// https helper (std/https.yev `https_serve_dynamic`) terminates
/// TLS and frames requests concurrently -- HTTP/2 (ALPN "h2",
/// multiplexed streams) and HTTP/1.1 (one request per
/// connection) on the same port, one thread per connection;
/// this process decides each response on its own thread
/// (`registry_handle_request`: index, metadata, files,
/// authenticated publish/yank; mutations serialized inside),
/// so publishes and yanks take effect without a restart and
/// parallel clients are served in parallel. Startup still
/// snapshots the registry once purely as verification: a
/// tampered package refuses the serve instead of being served.
/// Publishing/yanking require a configured token
/// (`yevc registry token add`); without one the registry is
/// read-only and mutating requests get 403.
pub fn registry_serve_tls(
    registry: &std::path::Path,
    port: u16,
    cert_chain: &std::path::Path,
    private_key: &std::path::Path,
    max_requests: u64,
) -> Result<(), String> {
    if !cert_chain.is_file() {
        return Err(format!(
            "certificate chain file {} does not exist",
            cert_chain.display()
        ));
    }
    if !private_key.is_file() {
        return Err(format!(
            "private key file {} does not exist",
            private_key.display()
        ));
    }
    if !registry.is_dir() {
        return Err(format!(
            "registry directory {} does not exist",
            registry.display()
        ));
    }
    // Validate registry state files up front (a corrupt tokens /
    // owners / yanked file must fail the serve, not a request).
    let tokens = load_registry_tokens(registry)?;
    load_registry_owners(registry)?;
    load_yanked(registry)?;
    load_registry_accounts(registry)?;
    load_witness_cosignatures(registry)?;
    let checkpoint = checkpoint_seed(registry)?;
    let docroot = std::env::temp_dir().join(format!(
        "yev-registry-docroot-{}-{}",
        std::process::id(),
        fnv_hash(registry.display().to_string().as_bytes())
    ));
    if docroot.exists() {
        std::fs::remove_dir_all(&docroot)
            .map_err(|e| format!("cannot clear snapshot {}: {e}", docroot.display()))?;
    }
    std::fs::create_dir_all(&docroot)
        .map_err(|e| format!("cannot create snapshot {}: {e}", docroot.display()))?;
    let verified = snapshot_registry(registry, &docroot);
    let _ = std::fs::remove_dir_all(&docroot);
    let count = verified?;
    let active_tokens = tokens.iter().filter(|t| !t.revoked).count();
    eprintln!(
        "yev registry: verified {count} package version(s) in {}; \
         publishing {}",
        registry.display(),
        if active_tokens > 0 || account_signup_enabled() {
            format!(
                "enabled ({active_tokens} active token(s), self-service signup {}, \
                 transparency checkpoint {})",
                if account_signup_enabled() {
                    "on"
                } else {
                    "off"
                },
                if checkpoint.is_some() {
                    "signed"
                } else {
                    "unsigned (yevc registry witness-init)"
                }
            )
        } else {
            "disabled (no tokens configured; read-only)".to_string()
        }
    );
    let ipc_dir = std::env::temp_dir().join(format!(
        "yev-registry-ipc-{}-{}",
        std::process::id(),
        fnv_hash(
            format!(
                "{}{}",
                registry.display(),
                std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .map(|d| d.as_nanos())
                    .unwrap_or(0)
            )
            .as_bytes()
        )
    ));
    if ipc_dir.exists() {
        std::fs::remove_dir_all(&ipc_dir)
            .map_err(|e| format!("cannot clear IPC dir {}: {e}", ipc_dir.display()))?;
    }
    std::fs::create_dir_all(&ipc_dir)
        .map_err(|e| format!("cannot create IPC dir {}: {e}", ipc_dir.display()))?;
    let result = (|| -> Result<(), String> {
        let helper = build_yev_https_helper("https-serve-dynamic", HTTPS_SERVE_DYNAMIC_MAIN)?;
        let mut child = std::process::Command::new(&helper)
            .arg(port.to_string())
            .arg(&ipc_dir)
            .arg(cert_chain)
            .arg(private_key)
            .arg(max_requests.to_string())
            .spawn()
            .map_err(|e| format!("cannot run the https serve helper: {e}"))?;
        // Host loop (closure batch 8): the helper serves
        // connections concurrently (HTTP/2 streams and
        // HTTP/1.1 alike) and frames each request as
        // req-<seq>.bin/.ready; answer every framed request
        // on its own thread until the helper exits
        // (max_requests reached and drained, or a fatal
        // error). registry_handle_request serializes
        // mutations internally, so parallel threads cannot
        // race registry state (see its locking note).
        let registry_owned = registry.to_path_buf();
        let ipc_owned = ipc_dir.clone();
        loop {
            let mut claimed_any = false;
            if let Ok(entries) = std::fs::read_dir(&ipc_owned) {
                for entry in entries.flatten() {
                    let name = entry.file_name().to_string_lossy().into_owned();
                    let Some(seq_text) = name
                        .strip_prefix("req-")
                        .and_then(|rest| rest.strip_suffix(".ready"))
                    else {
                        continue;
                    };
                    let Ok(seq) = seq_text.parse::<u64>() else {
                        continue;
                    };
                    let req_ready = entry.path();
                    let ready_text = std::fs::read_to_string(&req_ready).unwrap_or_default();
                    let mut fields = ready_text.split_whitespace();
                    // Ready files arrive via rename, so a
                    // complete frame is expected; a partial
                    // one is left for the next scan instead of
                    // being answered malformed.
                    let (Some(ready_seq), Some(declared)) = (
                        fields.next().and_then(|s| s.parse::<u64>().ok()),
                        fields.next().and_then(|s| s.parse::<usize>().ok()),
                    ) else {
                        continue;
                    };
                    if ready_seq != seq {
                        continue;
                    }
                    let req_bin = ipc_owned.join(format!("req-{seq}.bin"));
                    let request = std::fs::read(&req_bin).unwrap_or_default();
                    // Claim the request before spawning, so
                    // the next scan cannot answer it twice.
                    let _ = std::fs::remove_file(&req_ready);
                    let _ = std::fs::remove_file(&req_bin);
                    claimed_any = true;
                    let registry_thread = registry_owned.clone();
                    let ipc_thread = ipc_owned.clone();
                    std::thread::spawn(move || {
                        let response = if request.len() == declared {
                            registry_handle_request(&registry_thread, &request)
                        } else {
                            registry_error_response(400, "malformed request framing")
                        };
                        // One log line per request (method,
                        // path, status; never headers or
                        // bodies, so no token material reaches
                        // the log).
                        let request_line = String::from_utf8_lossy(&request)
                            .lines()
                            .next()
                            .unwrap_or("")
                            .split_whitespace()
                            .take(2)
                            .collect::<Vec<_>>()
                            .join(" ");
                        let status = String::from_utf8_lossy(&response)
                            .split_whitespace()
                            .nth(1)
                            .unwrap_or("?")
                            .to_string();
                        eprintln!("yev registry: {request_line} -> {status}");
                        let resp_bin = ipc_thread.join(format!("resp-{seq}.bin"));
                        if std::fs::write(&resp_bin, &response).is_err() {
                            return;
                        }
                        // resp-<seq>.ready via rename: the
                        // helper polls for it and must never
                        // observe a truncated frame.
                        let ready_tmp = ipc_thread.join(format!("resp-{seq}.ready.tmp"));
                        if std::fs::write(&ready_tmp, format!("{seq} {}", response.len())).is_ok() {
                            let _ = std::fs::rename(
                                &ready_tmp,
                                ipc_thread.join(format!("resp-{seq}.ready")),
                            );
                        }
                    });
                }
            }
            match child.try_wait() {
                Ok(Some(status)) => {
                    if status.success() {
                        return Ok(());
                    }
                    return Err(format!("https registry server exited with {status}"));
                }
                Ok(None) => {
                    if !claimed_any {
                        std::thread::sleep(std::time::Duration::from_millis(2));
                    }
                }
                Err(e) => return Err(format!("https registry server wait failed: {e}")),
            }
        }
    })();
    let _ = std::fs::remove_dir_all(&ipc_dir);
    result
}

// ---------------------------------------------------------------------
// Public package registry: authenticated publish over TLS, yank,
// ownership and audit (wave 7; docs/REGISTRY.md declares the
// criteria and the honest limits).
//
// A registry is a directory: {name}/{version}/ package dirs as
// `yevc publish` writes them, plus state in .registry/:
//   tokens.json  owner bearer tokens, SHA-256 hashes only
//   owners.json  package -> owners + pinned signer public key
//   yanked.json  package -> yanked versions
//   audit.log    append-only hash-chained JSON lines
// `yevc registry serve` serves it over TLS (YEV std/https.yev
// terminates TLS; `registry_handle_request` below decides every
// response). Publishing is https-only, requires a bearer token
// AND a valid Ed25519 package signature, pins the first
// publisher as owner + signer, and versions are immutable.
// Yanked versions leave the index and are refused by clients
// unless YEV_ALLOW_YANKED=1 (lockfile reproduction).
// ---------------------------------------------------------------------

/// YEV_ALLOW_YANKED=1 lets a client resolve/download a yanked
/// version (reproducing an existing lockfile). Default: refuse.
pub fn allow_yanked() -> bool {
    std::env::var("YEV_ALLOW_YANKED").is_ok_and(|v| matches!(v.trim(), "1" | "true" | "yes"))
}

fn registry_state_dir(registry: &std::path::Path) -> std::path::PathBuf {
    registry.join(".registry")
}

fn unix_now() -> u64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

/// Write via a sibling temp file + rename, so a crash never
/// leaves a torn state file. `private` restricts to 0600 (unix).
fn atomic_write(path: &std::path::Path, bytes: &[u8], private: bool) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent)
            .map_err(|e| format!("cannot create {}: {e}", parent.display()))?;
    }
    // Unique temp per call: concurrent handler threads in
    // one process must not share a temp path (pid alone
    // collided once serving became concurrent).
    static TMP_COUNTER: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
    // create_new + retry: never follow a symlink planted at a
    // predictable temp name (that would redirect private bytes,
    // e.g. a bearer-token request file, into a victim file).
    let mut tmp = path.to_path_buf();
    let mut opened = None;
    for _ in 0..64 {
        let unique = TMP_COUNTER.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        tmp = path.with_extension(format!("tmp-{}-{unique}-{nanos}", std::process::id()));
        let mut options = std::fs::OpenOptions::new();
        options.write(true).create_new(true);
        #[cfg(unix)]
        if private {
            use std::os::unix::fs::OpenOptionsExt;
            options.mode(0o600);
        }
        let _ = private;
        match options.open(&tmp) {
            Ok(file) => {
                opened = Some(file);
                break;
            }
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(e) => return Err(format!("cannot write {}: {e}", tmp.display())),
        }
    }
    let Some(mut file) = opened else {
        return Err(format!(
            "cannot create a unique temp file beside {}",
            path.display()
        ));
    };
    {
        use std::io::Write;
        file.write_all(bytes)
            .map_err(|e| format!("cannot write {}: {e}", tmp.display()))?;
        file.sync_all()
            .map_err(|e| format!("cannot sync {}: {e}", tmp.display()))?;
    }
    std::fs::rename(&tmp, path).map_err(|e| format!("cannot replace {}: {e}", path.display()))
}

fn read_state_json(path: &std::path::Path) -> Result<Option<Json>, String> {
    match std::fs::read_to_string(path) {
        Ok(text) => parse_json(&text)
            .map(Some)
            .map_err(|e| format!("registry state {} is corrupt: {e}", path.display())),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
        Err(e) => Err(format!("cannot read {}: {e}", path.display())),
    }
}

// --- Tokens -----------------------------------------------------------

pub struct RegistryToken {
    pub owner: String,
    /// SHA-256 hex of the bearer token (the token itself is
    /// shown once at creation and never stored).
    pub sha256: String,
    pub created: u64,
    pub revoked: bool,
    /// Optional human label (self-service token management,
    /// closure batch 9); empty for operator-issued tokens and
    /// for state files written before labels existed.
    pub label: String,
}

impl RegistryToken {
    /// Short public identifier for list/revoke (hash prefix).
    pub fn id(&self) -> &str {
        &self.sha256[..12.min(self.sha256.len())]
    }
}

fn load_registry_tokens(registry: &std::path::Path) -> Result<Vec<RegistryToken>, String> {
    let path = registry_state_dir(registry).join("tokens.json");
    let Some(json) = read_state_json(&path)? else {
        return Ok(Vec::new());
    };
    let items = json
        .get("tokens")
        .and_then(Json::as_arr)
        .ok_or_else(|| format!("registry state {} has no \"tokens\" list", path.display()))?;
    let mut tokens = Vec::new();
    for item in items {
        let owner = item
            .get("owner")
            .and_then(Json::as_str)
            .ok_or_else(|| {
                format!(
                    "registry state {} has a token without owner",
                    path.display()
                )
            })?
            .to_string();
        let sha256 = item
            .get("sha256")
            .and_then(Json::as_str)
            .filter(|s| s.len() == 64 && s.chars().all(|c| c.is_ascii_hexdigit()))
            .ok_or_else(|| {
                format!(
                    "registry state {} has a token without a valid sha256",
                    path.display()
                )
            })?
            .to_ascii_lowercase();
        tokens.push(RegistryToken {
            owner,
            sha256,
            created: item.get("created").and_then(Json::as_u64).unwrap_or(0),
            revoked: matches!(item.get("revoked"), Some(Json::Bool(true))),
            label: item
                .get("label")
                .and_then(Json::as_str)
                .unwrap_or_default()
                .to_string(),
        });
    }
    Ok(tokens)
}

fn save_registry_tokens(
    registry: &std::path::Path,
    tokens: &[RegistryToken],
) -> Result<(), String> {
    let items: Vec<String> = tokens
        .iter()
        .map(|t| {
            format!(
                "{{\"owner\":\"{}\",\"sha256\":\"{}\",\"created\":{},\"revoked\":{},\"label\":\"{}\"}}",
                json_escape(&t.owner),
                t.sha256,
                t.created,
                t.revoked,
                json_escape(&t.label)
            )
        })
        .collect();
    let text = format!("{{\"tokens\":[{}]}}\n", items.join(","));
    atomic_write(
        &registry_state_dir(registry).join("tokens.json"),
        text.as_bytes(),
        true,
    )
}

/// Issue one bearer token for `owner` and store only its
/// SHA-256. The caller audits (operator token-add and the
/// self-service account routes audit under their own action).
fn issue_registry_token(
    registry: &std::path::Path,
    owner: &str,
    label: &str,
) -> Result<String, String> {
    if !registry.is_dir() {
        std::fs::create_dir_all(registry)
            .map_err(|e| format!("cannot create registry {}: {e}", registry.display()))?;
    }
    let mut tokens = load_registry_tokens(registry)?;
    let token = format!("yev_{}", hex_encode(&generate_seed()?));
    tokens.push(RegistryToken {
        owner: owner.to_string(),
        sha256: sha256_hex(token.as_bytes()),
        created: unix_now(),
        revoked: false,
        label: label.to_string(),
    });
    save_registry_tokens(registry, &tokens)?;
    Ok(token)
}

/// Create a bearer token for `owner`; returns the token text
/// (shown once by the CLI, only its SHA-256 is stored).
pub fn registry_token_add(registry: &std::path::Path, owner: &str) -> Result<String, String> {
    if !valid_package_name(owner) {
        return Err(format!(
            "invalid owner name `{owner}` (letters, digits, `-`, `_`; max 64)"
        ));
    }
    if !registry.is_dir() {
        std::fs::create_dir_all(registry)
            .map_err(|e| format!("cannot create registry {}: {e}", registry.display()))?;
    }
    let token = issue_registry_token(registry, owner, "")?;
    audit_append(registry, "token-add", "", "", owner, "", "ok", "")?;
    Ok(token)
}

pub fn registry_token_list(registry: &std::path::Path) -> Result<Vec<RegistryToken>, String> {
    load_registry_tokens(registry)
}

/// Revoke tokens of `owner` (all of them, or only the one whose
/// id starts with `id_prefix`). Returns how many were revoked.
pub fn registry_token_revoke(
    registry: &std::path::Path,
    owner: &str,
    id_prefix: Option<&str>,
) -> Result<usize, String> {
    let mut tokens = load_registry_tokens(registry)?;
    let mut revoked = 0;
    for token in &mut tokens {
        if token.owner == owner
            && !token.revoked
            && id_prefix.is_none_or(|prefix| token.sha256.starts_with(prefix))
        {
            token.revoked = true;
            revoked += 1;
        }
    }
    if revoked > 0 {
        save_registry_tokens(registry, &tokens)?;
        audit_append(
            registry,
            "token-revoke",
            "",
            "",
            owner,
            "",
            "ok",
            &format!("{revoked} token(s)"),
        )?;
    }
    Ok(revoked)
}

fn ct_eq(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    let mut diff = 0u8;
    for (x, y) in a.iter().zip(b) {
        diff |= x ^ y;
    }
    diff == 0
}

// --- Owners -----------------------------------------------------------

pub struct PackageOwner {
    pub owners: Vec<String>,
    /// Pinned Ed25519 signer public key hex (first publisher).
    pub signer: String,
    pub created: u64,
}

fn load_registry_owners(
    registry: &std::path::Path,
) -> Result<std::collections::BTreeMap<String, PackageOwner>, String> {
    let path = registry_state_dir(registry).join("owners.json");
    let Some(json) = read_state_json(&path)? else {
        return Ok(Default::default());
    };
    let packages = match json.get("packages") {
        Some(Json::Obj(pairs)) => pairs.clone(),
        _ => {
            return Err(format!(
                "registry state {} has no \"packages\" object",
                path.display()
            ))
        }
    };
    let mut owners = std::collections::BTreeMap::new();
    for (name, value) in &packages {
        let list: Vec<String> = value
            .get("owners")
            .and_then(Json::as_arr)
            .map(|items| {
                items
                    .iter()
                    .filter_map(|o| o.as_str().map(str::to_string))
                    .collect()
            })
            .unwrap_or_default();
        let signer = value
            .get("signer")
            .and_then(Json::as_str)
            .unwrap_or_default()
            .to_ascii_lowercase();
        owners.insert(
            name.clone(),
            PackageOwner {
                owners: list,
                signer,
                created: value.get("created").and_then(Json::as_u64).unwrap_or(0),
            },
        );
    }
    Ok(owners)
}

fn save_registry_owners(
    registry: &std::path::Path,
    owners: &std::collections::BTreeMap<String, PackageOwner>,
) -> Result<(), String> {
    let items: Vec<String> = owners
        .iter()
        .map(|(name, record)| {
            format!(
                "\"{}\":{{\"owners\":[{}],\"signer\":\"{}\",\"created\":{}}}",
                json_escape(name),
                record
                    .owners
                    .iter()
                    .map(|o| format!("\"{}\"", json_escape(o)))
                    .collect::<Vec<_>>()
                    .join(","),
                record.signer,
                record.created
            )
        })
        .collect();
    let text = format!("{{\"packages\":{{{}}}}}\n", items.join(","));
    atomic_write(
        &registry_state_dir(registry).join("owners.json"),
        text.as_bytes(),
        false,
    )
}

// --- Yanked versions ----------------------------------------------------

fn load_yanked(
    registry: &std::path::Path,
) -> Result<std::collections::BTreeMap<String, Vec<String>>, String> {
    let path = registry_state_dir(registry).join("yanked.json");
    let Some(json) = read_state_json(&path)? else {
        return Ok(Default::default());
    };
    let packages = match json.get("yanked") {
        Some(Json::Obj(pairs)) => pairs.clone(),
        _ => {
            return Err(format!(
                "registry state {} has no \"yanked\" object",
                path.display()
            ))
        }
    };
    let mut yanked = std::collections::BTreeMap::new();
    for (name, value) in &packages {
        let versions: Vec<String> = value
            .as_arr()
            .map(|items| {
                items
                    .iter()
                    .filter_map(|v| v.as_str().map(str::to_string))
                    .filter(|v| valid_version(v))
                    .collect()
            })
            .unwrap_or_default();
        yanked.insert(name.clone(), versions);
    }
    Ok(yanked)
}

fn save_yanked(
    registry: &std::path::Path,
    yanked: &std::collections::BTreeMap<String, Vec<String>>,
) -> Result<(), String> {
    let items: Vec<String> = yanked
        .iter()
        .filter(|(_, versions)| !versions.is_empty())
        .map(|(name, versions)| {
            format!(
                "\"{}\":[{}]",
                json_escape(name),
                versions
                    .iter()
                    .map(|v| format!("\"{}\"", json_escape(v)))
                    .collect::<Vec<_>>()
                    .join(",")
            )
        })
        .collect();
    let text = format!("{{\"yanked\":{{{}}}}}\n", items.join(","));
    atomic_write(
        &registry_state_dir(registry).join("yanked.json"),
        text.as_bytes(),
        false,
    )
}

/// Yanked versions of one package (empty when none / no state).
pub fn yanked_versions(registry: &std::path::Path, name: &str) -> Result<Vec<String>, String> {
    Ok(load_yanked(registry)?.remove(name).unwrap_or_default())
}

fn set_yanked(
    registry: &std::path::Path,
    name: &str,
    version: &str,
    yank: bool,
) -> Result<bool, String> {
    let mut yanked = load_yanked(registry)?;
    let versions = yanked.entry(name.to_string()).or_default();
    let present = versions.iter().any(|v| v == version);
    if yank && !present {
        versions.push(version.to_string());
        versions.sort_by(|a, b| compare_versions(a, b));
    } else if !yank && present {
        versions.retain(|v| v != version);
    } else {
        return Ok(false); // already in the requested state
    }
    save_yanked(registry, &yanked)?;
    Ok(true)
}

/// Yank/unyank in a local registry directory (filesystem access
/// is the authority; the https path requires an owner token).
pub fn registry_yank_local(
    registry: &std::path::Path,
    name: &str,
    version: &str,
    yank: bool,
) -> Result<String, String> {
    if !valid_package_name(name) {
        return Err(format!("invalid package name `{name}`"));
    }
    if !valid_version(version) {
        return Err(format!("invalid version `{version}`"));
    }
    if !registry.join(name).join(version).is_dir() {
        return Err(format!(
            "package `{name}` {version} not found in registry {}",
            registry.display()
        ));
    }
    let changed = set_yanked(registry, name, version, yank)?;
    audit_append(
        registry,
        if yank { "yank" } else { "unyank" },
        name,
        version,
        "local",
        "",
        "ok",
        if changed { "" } else { "already in state" },
    )?;
    Ok(format!(
        "{} {name} {version} in {}{}",
        if yank { "yanked" } else { "unyanked" },
        registry.display(),
        if changed {
            ""
        } else {
            " (already in that state)"
        }
    ))
}

// --- Audit log ----------------------------------------------------------

pub struct AuditEntry {
    pub seq: u64,
    pub ts: u64,
    pub action: String,
    pub package: String,
    pub version: String,
    pub owner: String,
    pub signer: String,
    pub result: String,
    pub detail: String,
}

#[allow(clippy::too_many_arguments)] // one argument per hashed field, by design
fn audit_hash(
    seq: u64,
    ts: u64,
    action: &str,
    package: &str,
    version: &str,
    owner: &str,
    signer: &str,
    result: &str,
    detail: &str,
    prev: &str,
) -> String {
    sha256_hex(
        format!(
            "{seq}\n{ts}\n{action}\n{package}\n{version}\n{owner}\n{signer}\n{result}\n{detail}\n{prev}"
        )
        .as_bytes(),
    )
}

fn audit_log_path(registry: &std::path::Path) -> std::path::PathBuf {
    registry_state_dir(registry).join("audit.log")
}

/// Read and verify the whole hash chain. A missing log is an
/// empty chain; any tampered, reordered or truncated line is an
/// error naming the line.
pub fn registry_audit_verify(registry: &std::path::Path) -> Result<Vec<AuditEntry>, String> {
    let path = audit_log_path(registry);
    let text = match std::fs::read_to_string(&path) {
        Ok(text) => text,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(Vec::new()),
        Err(e) => return Err(format!("cannot read {}: {e}", path.display())),
    };
    let mut entries = Vec::new();
    let mut prev = "0".repeat(64);
    for (index, line) in text.lines().enumerate() {
        if line.trim().is_empty() {
            continue;
        }
        let json = parse_json(line)
            .map_err(|e| format!("audit log line {} is corrupt: {e}", index + 1))?;
        let field = |key: &str| -> String {
            json.get(key)
                .and_then(Json::as_str)
                .unwrap_or_default()
                .to_string()
        };
        let seq = json.get("seq").and_then(Json::as_u64).unwrap_or(0);
        let ts = json.get("ts").and_then(Json::as_u64).unwrap_or(0);
        let entry = AuditEntry {
            seq,
            ts,
            action: field("action"),
            package: field("package"),
            version: field("version"),
            owner: field("owner"),
            signer: field("signer"),
            result: field("result"),
            detail: field("detail"),
        };
        if seq != entries.len() as u64 + 1 {
            return Err(format!(
                "audit log line {} has seq {seq}, expected {} (entries removed or reordered)",
                index + 1,
                entries.len() + 1
            ));
        }
        if field("prev") != prev {
            return Err(format!(
                "audit log line {} does not chain to the previous entry (tampered)",
                index + 1
            ));
        }
        let expected = audit_hash(
            entry.seq,
            entry.ts,
            &entry.action,
            &entry.package,
            &entry.version,
            &entry.owner,
            &entry.signer,
            &entry.result,
            &entry.detail,
            &prev,
        );
        if field("hash") != expected {
            return Err(format!(
                "audit log line {} hash mismatch (tampered)",
                index + 1
            ));
        }
        prev = expected;
        entries.push(entry);
    }
    Ok(entries)
}

/// Append one entry. The existing chain is verified first, so a
/// tampered log fails mutations closed instead of extending a
/// broken chain. Never log secrets: callers pass owner names and
/// signer fingerprints only.
#[allow(clippy::too_many_arguments)] // one argument per audit field, by design
fn audit_append(
    registry: &std::path::Path,
    action: &str,
    package: &str,
    version: &str,
    owner: &str,
    signer: &str,
    result: &str,
    detail: &str,
) -> Result<(), String> {
    let entries = registry_audit_verify(registry)?;
    let seq = entries.len() as u64 + 1;
    let ts = unix_now();
    let prev = if entries.is_empty() {
        "0".repeat(64)
    } else {
        // Recompute the tail hash from the verified last entry.
        let path = audit_log_path(registry);
        let text = std::fs::read_to_string(&path)
            .map_err(|e| format!("cannot read {}: {e}", path.display()))?;
        let last = text
            .lines()
            .rev()
            .find(|l| !l.trim().is_empty())
            .unwrap_or("");
        let json = parse_json(last).map_err(|e| format!("audit log tail is corrupt: {e}"))?;
        json.get("hash")
            .and_then(Json::as_str)
            .unwrap_or_default()
            .to_string()
    };
    let hash = audit_hash(
        seq, ts, action, package, version, owner, signer, result, detail, &prev,
    );
    let line = format!(
        "{{\"seq\":{seq},\"ts\":{ts},\"action\":\"{}\",\"package\":\"{}\",\
         \"version\":\"{}\",\"owner\":\"{}\",\"signer\":\"{}\",\"result\":\"{}\",\
         \"detail\":\"{}\",\"prev\":\"{prev}\",\"hash\":\"{hash}\"}}\n",
        json_escape(action),
        json_escape(package),
        json_escape(version),
        json_escape(owner),
        json_escape(signer),
        json_escape(result),
        json_escape(detail),
    );
    let path = audit_log_path(registry);
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent)
            .map_err(|e| format!("cannot create {}: {e}", parent.display()))?;
    }
    use std::io::Write;
    let mut file = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(&path)
        .map_err(|e| format!("cannot open {}: {e}", path.display()))?;
    file.write_all(line.as_bytes())
        .map_err(|e| format!("cannot append to {}: {e}", path.display()))?;
    file.sync_all()
        .map_err(|e| format!("cannot sync {}: {e}", path.display()))
}

// --- Index --------------------------------------------------------------

/// Versions index JSON: `versions` excludes yanked versions,
/// which are listed separately under `yanked`.
fn registry_index_json(name: &str, versions: &[String], yanked: &[String]) -> String {
    let list = |items: &[String]| {
        items
            .iter()
            .map(|v| format!("\"{}\"", json_escape(v)))
            .collect::<Vec<_>>()
            .join(",")
    };
    let live: Vec<String> = versions
        .iter()
        .filter(|v| !yanked.iter().any(|y| y == *v))
        .cloned()
        .collect();
    let yanked_live: Vec<String> = yanked
        .iter()
        .filter(|y| versions.iter().any(|v| v == *y))
        .cloned()
        .collect();
    format!(
        "{{\"name\":\"{}\",\"versions\":[{}],\"yanked\":[{}]}}\n",
        json_escape(name),
        list(&live),
        list(&yanked_live)
    )
}

/// Full index JSON served at GET /packages/{name} (and written
/// into static snapshots): the versions index above plus the
/// stage-3 fields `channels`, `downloads` and `advisories`
/// (embedded advisory objects, both shapes). Corrupt channel/
/// download state degrades to empty/0 here rather than failing
/// resolution; corrupt advisories likewise (the dedicated
/// /advisories routes surface that error). Blocked packages
/// never reach this: the router refuses them first.
fn registry_index_json_full(
    registry: &std::path::Path,
    name: &str,
    versions: &[String],
    yanked: &[String],
) -> String {
    let base = registry_index_json(name, versions, yanked);
    let channels = load_channels(registry)
        .ok()
        .and_then(|all| all.get(name).cloned())
        .unwrap_or_default();
    let channel_json = channels
        .iter()
        .map(|(c, v)| format!("\"{}\":\"{}\"", json_escape(c), json_escape(v)))
        .collect::<Vec<_>>()
        .join(",");
    let downloads = load_downloads(registry)
        .ok()
        .and_then(|all| all.get(name).copied())
        .unwrap_or(0);
    let installs = load_installs(registry)
        .ok()
        .and_then(|all| all.get(name).copied())
        .unwrap_or(0);
    let advisories = load_advisories(registry)
        .unwrap_or_default()
        .iter()
        .filter(|a| a.package == name)
        .map(advisory_json)
        .collect::<Vec<_>>()
        .join(",");
    format!(
        "{},\"channels\":{{{}}},\"downloads\":{},\"installs\":{},\"advisories\":[{}]}}\n",
        base.trim_end().trim_end_matches('}'),
        channel_json,
        downloads,
        installs,
        advisories
    )
}

fn registry_package_versions(
    registry: &std::path::Path,
    name: &str,
) -> Result<Vec<String>, String> {
    let pkg_dir = registry.join(name);
    let mut versions: Vec<String> = match std::fs::read_dir(&pkg_dir) {
        Ok(entries) => entries
            .filter_map(|e| e.ok())
            .filter(|e| e.path().is_dir())
            .map(|e| e.file_name().to_string_lossy().to_string())
            .filter(|v| valid_version(v))
            .collect(),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(Vec::new()),
        Err(e) => return Err(format!("cannot read {}: {e}", pkg_dir.display())),
    };
    versions.sort_by(|a, b| compare_versions(a, b));
    Ok(versions)
}

// --- Tar reader (publish upload) ----------------------------------------

const REGISTRY_MAX_UPLOAD: usize = 16 * 1024 * 1024;

/// Parse a ustar archive (the format `tar_bytes` writes).
/// Regular files only: links, devices and other typeflags are
/// refused, header checksums are verified, paths must be safe
/// package-relative paths, duplicates are refused.
fn parse_tar(data: &[u8]) -> Result<Vec<(String, Vec<u8>)>, String> {
    if data.len() > REGISTRY_MAX_UPLOAD {
        return Err(format!(
            "package archive is over the {} MiB upload limit",
            REGISTRY_MAX_UPLOAD / (1024 * 1024)
        ));
    }
    fn octal(field: &[u8]) -> Option<u64> {
        let text = std::str::from_utf8(field).ok()?;
        let text = text.trim_matches(|c| c == '\0' || c == ' ');
        if text.is_empty() {
            return Some(0);
        }
        u64::from_str_radix(text, 8).ok()
    }
    fn text_field(field: &[u8]) -> String {
        let end = field.iter().position(|b| *b == 0).unwrap_or(field.len());
        String::from_utf8_lossy(&field[..end]).to_string()
    }
    let mut entries: Vec<(String, Vec<u8>)> = Vec::new();
    let mut total: u64 = 0;
    let mut offset = 0usize;
    while offset + 512 <= data.len() {
        let header = &data[offset..offset + 512];
        if header.iter().all(|b| *b == 0) {
            break; // end-of-archive blocks
        }
        // Header checksum: sum with the checksum field as spaces
        // (accept the historical signed-byte variant too).
        let stored = octal(&header[148..156])
            .ok_or("package archive has a malformed tar header checksum")?;
        let unsigned: u64 = header
            .iter()
            .enumerate()
            .map(|(i, b)| {
                if (148..156).contains(&i) {
                    b' ' as u64
                } else {
                    *b as u64
                }
            })
            .sum();
        let signed: i64 = header
            .iter()
            .enumerate()
            .map(|(i, b)| {
                if (148..156).contains(&i) {
                    b' ' as i64
                } else {
                    *b as i8 as i64
                }
            })
            .sum();
        if stored != unsigned && stored as i64 != signed {
            return Err("package archive tar header checksum mismatch (corrupt upload)".into());
        }
        if &header[257..262] != b"ustar" {
            return Err("package archive is not a ustar tar".into());
        }
        let name = text_field(&header[0..100]);
        let prefix = text_field(&header[345..500]);
        let path = if prefix.is_empty() {
            name
        } else {
            format!("{prefix}/{name}")
        };
        let size =
            octal(&header[124..136]).ok_or("package archive has a malformed tar size field")?;
        let typeflag = header[156];
        offset += 512;
        if size > REGISTRY_MAX_UPLOAD as u64 || offset + size as usize > data.len() {
            return Err("package archive is truncated or over the upload limit".into());
        }
        let body = data[offset..offset + size as usize].to_vec();
        offset += (size as usize).div_ceil(512) * 512;
        match typeflag {
            b'0' | 0 => {
                if !safe_package_path(&path) {
                    return Err(format!("package archive contains unsafe path `{path}`"));
                }
                if entries.iter().any(|(seen, _)| seen == &path) {
                    return Err(format!("package archive lists `{path}` twice"));
                }
                total = total.saturating_add(size);
                if total > REGISTRY_MAX_UPLOAD as u64 {
                    return Err("package archive contents are over the upload limit".into());
                }
                entries.push((path, body));
                if entries.len() > 4097 {
                    return Err("package archive lists too many files (max 4096 + metadata)".into());
                }
            }
            b'5' => {
                // Directory entry: no content, nothing to store.
                if size != 0 {
                    return Err("package archive has a directory entry with content".into());
                }
            }
            other => {
                return Err(format!(
                    "package archive contains a non-file tar entry (typeflag `{}`); links and devices are refused",
                    other as char
                ));
            }
        }
    }
    if entries.is_empty() {
        return Err("package archive is empty".into());
    }
    Ok(entries)
}

// --- HTTP request handling ------------------------------------------------

struct RegistryRequest {
    method: String,
    /// HTTP version from the request line ("1.1", "1.0", or
    /// "" for the h2-translated form, which the helper frames
    /// as HTTP/1.1). Keep-alive disposition is computed
    /// from the raw head separately (ResponseContext);
    /// this is the parsed request-line record.
    #[allow(dead_code)]
    version: String,
    /// Percent-decoded path segments (no leading empty segment).
    segments: Vec<String>,
    query: String,
    headers: Vec<(String, String)>,
    body: Vec<u8>,
}

impl RegistryRequest {
    fn header(&self, name: &str) -> Option<&str> {
        self.headers
            .iter()
            .find(|(key, _)| key == name)
            .map(|(_, value)| value.as_str())
    }
}

fn percent_decode_segment(segment: &str) -> Option<String> {
    let bytes = segment.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'%' {
            let hi = (*bytes.get(i + 1)? as char).to_digit(16)?;
            let lo = (*bytes.get(i + 2)? as char).to_digit(16)?;
            out.push((hi * 16 + lo) as u8);
            i += 3;
        } else {
            out.push(bytes[i]);
            i += 1;
        }
    }
    let text = String::from_utf8(out).ok()?;
    if text.is_empty()
        || text.contains('/')
        || text.contains('\\')
        || text.contains('\0')
        || text == "."
        || text == ".."
    {
        return None;
    }
    Some(text)
}

/// Parse one raw HTTP request (as framed by std/https.yev).
/// Errors are (status, message) for a JSON error response.
fn parse_registry_request(raw: &[u8]) -> Result<RegistryRequest, (u16, String)> {
    let header_end = find_subslice(raw, b"\r\n\r\n")
        .map(|pos| pos + 4)
        .or_else(|| find_subslice(raw, b"\n\n").map(|pos| pos + 2))
        .ok_or((400, "malformed request: no header terminator".to_string()))?;
    if header_end > HTTP_MAX_HEADER {
        return Err((431, "request headers too large".to_string()));
    }
    let header_text = String::from_utf8_lossy(&raw[..header_end]).to_string();
    let mut lines = header_text.lines();
    let request_line = lines.next().unwrap_or("");
    let mut parts = request_line.split_whitespace();
    let method = parts.next().unwrap_or("").to_string();
    let target = parts.next().unwrap_or("").to_string();
    let version = parts
        .next()
        .unwrap_or("")
        .strip_prefix("HTTP/")
        .unwrap_or("")
        .to_string();
    if method.is_empty() || target.is_empty() || !target.starts_with('/') {
        return Err((400, "malformed request line".to_string()));
    }
    let mut headers = Vec::new();
    for line in lines {
        if line.is_empty() {
            continue;
        }
        let Some((key, value)) = line.split_once(':') else {
            return Err((400, "malformed request header".to_string()));
        };
        headers.push((key.trim().to_ascii_lowercase(), value.trim().to_string()));
        if headers.len() > 128 {
            return Err((431, "too many request headers".to_string()));
        }
    }
    let (path, query) = match target.split_once('?') {
        Some((path, query)) => (path.to_string(), query.to_string()),
        None => (target.clone(), String::new()),
    };
    let mut segments = Vec::new();
    if path != "/" {
        for segment in path.trim_start_matches('/').split('/') {
            match percent_decode_segment(segment) {
                Some(decoded) => segments.push(decoded),
                // Unsafe segments (.., %2f, ...) are simply not
                // found, as the static file server answered.
                None => return Err((404, "not found".to_string())),
            }
        }
    }
    let content_length = headers
        .iter()
        .filter(|(key, _)| key == "content-length")
        .map(|(_, value)| value.parse::<usize>().ok())
        .collect::<Vec<_>>();
    if content_length.iter().any(|value| value.is_none())
        || content_length.windows(2).any(|pair| pair[0] != pair[1])
    {
        return Err((400, "malformed or conflicting Content-Length".to_string()));
    }
    // Transfer coding (closure batch 9): chunked request
    // bodies are decoded here as well as in the TLS helper
    // (which frames them into Content-Length form), so every
    // transport and direct caller gets the same rules. A
    // request carrying both Transfer-Encoding and
    // Content-Length is refused outright (request-smuggling
    // shape), as is a non-chunked final transfer coding.
    let transfer_encoding: Vec<String> = headers
        .iter()
        .filter(|(key, _)| key == "transfer-encoding")
        .map(|(_, value)| value.to_ascii_lowercase())
        .collect();
    let chunked = transfer_encoding
        .iter()
        .flat_map(|value| value.split(','))
        .map(|coding| coding.trim().split(';').next().unwrap_or("").trim())
        .next_back()
        == Some("chunked");
    if !transfer_encoding.is_empty() && !chunked {
        return Err((
            501,
            "unsupported Transfer-Encoding (only chunked)".to_string(),
        ));
    }
    if chunked && !content_length.is_empty() {
        return Err((
            400,
            "Transfer-Encoding and Content-Length together are refused".to_string(),
        ));
    }
    let encoded_body = if chunked {
        match parse_chunked_body(&raw[header_end..], REGISTRY_MAX_UPLOAD) {
            Ok((body, _consumed)) => body,
            Err(e) if e.contains("over the size limit") => {
                return Err((413, "request body over the 16 MiB limit".to_string()))
            }
            Err(e) => return Err((400, format!("malformed chunked body: {e}"))),
        }
    } else {
        match content_length.first().copied().flatten() {
            Some(length) => {
                if length > REGISTRY_MAX_UPLOAD {
                    return Err((413, "request body over the 16 MiB limit".to_string()));
                }
                if raw.len() - header_end < length {
                    return Err((400, "request body closed early".to_string()));
                }
                raw[header_end..header_end + length].to_vec()
            }
            None => {
                if matches!(method.as_str(), "PUT" | "POST") {
                    return Err((
                        411,
                        "Content-Length or chunked Transfer-Encoding required".to_string(),
                    ));
                }
                Vec::new()
            }
        }
    };
    // Content coding (closure batch 9): gzip/deflate request
    // bodies are decoded before routing, capped at the same
    // 16 MiB as an identity body, so compression cannot be
    // used to smuggle an oversized publish past the cap.
    let content_encoding: Vec<String> = headers
        .iter()
        .filter(|(key, _)| key == "content-encoding")
        .map(|(_, value)| value.clone())
        .collect();
    let body = if content_encoding.is_empty() {
        encoded_body
    } else {
        match decode_content_encoding(
            &content_encoding.join(","),
            &encoded_body,
            REGISTRY_MAX_UPLOAD,
        ) {
            Ok(body) => body,
            Err(e) if e.contains("over the size limit") => {
                return Err((
                    413,
                    "decompressed request body over the 16 MiB limit".into(),
                ))
            }
            Err(e) if e.starts_with("unsupported Content-Encoding") => return Err((415, e)),
            Err(e) => return Err((400, format!("malformed compressed body: {e}"))),
        }
    };
    Ok(RegistryRequest {
        method,
        version,
        segments,
        query,
        headers,
        body,
    })
}

fn registry_status_text(status: u16) -> &'static str {
    match status {
        200 => "OK",
        201 => "Created",
        202 => "Accepted",
        400 => "Bad Request",
        401 => "Unauthorized",
        403 => "Forbidden",
        404 => "Not Found",
        405 => "Method Not Allowed",
        409 => "Conflict",
        410 => "Gone",
        411 => "Length Required",
        413 => "Content Too Large",
        415 => "Unsupported Media Type",
        423 => "Locked",
        422 => "Unprocessable Content",
        429 => "Too Many Requests",
        431 => "Request Header Fields Too Large",
        500 => "Internal Server Error",
        501 => "Not Implemented",
        _ => "Status",
    }
}

/// Per-request response disposition (closure batch 9):
/// content coding the client accepted, whether the
/// connection stays open, and an optional Retry-After for
/// 429s. Set by `registry_handle_request` from the raw
/// request head on the serving thread (thread-local, so
/// concurrent connections never share it) and read by every
/// response builder, so all routes -- including errors and
/// HEAD, whose Content-Length must match the GET it stands
/// for -- answer consistently. The h2 translator drops the
/// Connection header and keeps Content-Encoding, as RFC
/// 9113 requires.
#[derive(Clone, Default)]
struct RegistryResponseContext {
    accept_gzip: bool,
    accept_deflate: bool,
    keep_alive: bool,
    retry_after: Option<u64>,
}

thread_local! {
    static REGISTRY_RESPONSE_CONTEXT: std::cell::RefCell<RegistryResponseContext> =
        const { std::cell::RefCell::new(RegistryResponseContext {
            accept_gzip: false,
            accept_deflate: false,
            keep_alive: false,
            retry_after: None,
        }) };
}

/// Read Accept-Encoding / Connection / version out of a raw
/// request head. Deliberately a small head scan, not the
/// full parse: the context must exist even when the full
/// parse then refuses the request.
fn registry_response_context(raw: &[u8]) -> RegistryResponseContext {
    let header_end = find_subslice(raw, b"\r\n\r\n")
        .map(|pos| pos + 4)
        .or_else(|| find_subslice(raw, b"\n\n").map(|pos| pos + 2))
        .unwrap_or(raw.len().min(HTTP_MAX_HEADER));
    let head = String::from_utf8_lossy(&raw[..header_end.min(raw.len())]);
    let mut lines = head.lines();
    let version = lines
        .next()
        .unwrap_or("")
        .split_whitespace()
        .nth(2)
        .unwrap_or("")
        .strip_prefix("HTTP/")
        .unwrap_or("")
        .to_string();
    let mut context = RegistryResponseContext {
        // HTTP/1.1 keeps alive unless told to close; HTTP/1.0
        // closes unless it asks to keep alive (RFC 9112 9.3).
        keep_alive: version != "1.0",
        ..Default::default()
    };
    let (mut gzip, mut deflate, mut star) = (None, None, None);
    for line in lines {
        let Some((key, value)) = line.split_once(':') else {
            continue;
        };
        match key.trim().to_ascii_lowercase().as_str() {
            "accept-encoding" => {
                // Explicit entries win over "*": "gzip;q=0, *"
                // must not gzip, and "*;q=0, gzip" may.
                for coding in value.split(',') {
                    let mut parts = coding.split(';');
                    let name = parts.next().unwrap_or("").trim().to_ascii_lowercase();
                    let refused = parts.any(|param| {
                        let param = param.trim().to_ascii_lowercase();
                        param
                            .strip_prefix("q=")
                            .and_then(|q| q.parse::<f32>().ok())
                            .is_some_and(|q| q == 0.0)
                    });
                    match name.as_str() {
                        "gzip" | "x-gzip" => gzip = Some(!refused),
                        "deflate" => deflate = Some(!refused),
                        "*" => star = Some(!refused),
                        _ => {}
                    }
                }
            }
            "connection" => {
                for token in value.split(',') {
                    match token.trim().to_ascii_lowercase().as_str() {
                        "close" => context.keep_alive = false,
                        "keep-alive" => context.keep_alive = true,
                        _ => {}
                    }
                }
            }
            _ => {}
        }
    }
    context.accept_gzip = gzip.or(star).unwrap_or(false);
    context.accept_deflate = deflate.or(star).unwrap_or(false);
    context
}

fn registry_response(status: u16, content_type: &str, body: &[u8], head_only: bool) -> Vec<u8> {
    let context = REGISTRY_RESPONSE_CONTEXT.with(|cell| cell.borrow().clone());
    // Compress only when the client accepted a coding, the
    // body is large enough to be worth it, and the result is
    // actually smaller -- an incompressible package file is
    // served identity rather than grown. HEAD computes the
    // same coding so its Content-Length matches the GET.
    let mut encoding: Option<&str> = None;
    let mut coded: Vec<u8> = Vec::new();
    if body.len() >= 256 && (context.accept_gzip || context.accept_deflate) {
        if context.accept_gzip {
            coded = gzip_compress(body);
            encoding = Some("gzip");
        } else {
            coded = zlib_compress(body);
            encoding = Some("deflate");
        }
        if coded.len() >= body.len() {
            encoding = None;
            coded = Vec::new();
        }
    }
    let served: &[u8] = if encoding.is_some() { &coded } else { body };
    let mut out = format!(
        "HTTP/1.1 {status} {}\r\nContent-Type: {content_type}\r\n\
         Content-Length: {}\r\n",
        registry_status_text(status),
        served.len()
    );
    if let Some(encoding) = encoding {
        out.push_str(&format!(
            "Content-Encoding: {encoding}\r\nVary: Accept-Encoding\r\n"
        ));
    }
    if status == 429 {
        if let Some(seconds) = context.retry_after {
            out.push_str(&format!("Retry-After: {seconds}\r\n"));
        }
    }
    out.push_str(if context.keep_alive {
        "Connection: keep-alive\r\n\r\n"
    } else {
        "Connection: close\r\n\r\n"
    });
    let mut out = out.into_bytes();
    if !head_only {
        out.extend_from_slice(served);
    }
    out
}

/// A 429 with an honest Retry-After, for the rate limits.
fn registry_rate_limited_response(message: &str, retry_after: u64) -> Vec<u8> {
    REGISTRY_RESPONSE_CONTEXT.with(|cell| {
        cell.borrow_mut().retry_after = Some(retry_after.max(1));
    });
    let response = registry_error_response(429, message);
    REGISTRY_RESPONSE_CONTEXT.with(|cell| {
        cell.borrow_mut().retry_after = None;
    });
    response
}

fn registry_json_response(status: u16, body: &str, head_only: bool) -> Vec<u8> {
    registry_response(status, "application/json", body.as_bytes(), head_only)
}

fn registry_error_response(status: u16, message: &str) -> Vec<u8> {
    registry_json_response(
        status,
        &format!("{{\"error\":\"{}\"}}\n", json_escape(message)),
        false,
    )
}

// --- Authentication -------------------------------------------------------

enum RegistryAuth {
    /// No active tokens: mutating routes are disabled.
    Disabled,
    Owner(String),
}

/// Authenticate a mutating request. The token itself is never
/// logged or stored; only its SHA-256 is compared (constant
/// time, against every active token).
fn registry_authenticate(
    registry: &std::path::Path,
    request: &RegistryRequest,
) -> Result<RegistryAuth, (u16, String)> {
    let tokens = load_registry_tokens(registry).map_err(|e| (500, e))?;
    if tokens.iter().all(|t| t.revoked) {
        return Ok(RegistryAuth::Disabled);
    }
    let Some(header) = request.header("authorization") else {
        return Err((
            401,
            "authentication required: send Authorization: Bearer <token> \
             (token from `yevc registry token add`, client env YEV_REGISTRY_TOKEN)"
                .to_string(),
        ));
    };
    let Some(token) = header
        .strip_prefix("Bearer ")
        .or_else(|| header.strip_prefix("bearer "))
    else {
        return Err((401, "Authorization must be a Bearer token".to_string()));
    };
    let presented = sha256_hex(token.trim().as_bytes());
    let mut owner: Option<String> = None;
    for candidate in &tokens {
        if !candidate.revoked && ct_eq(presented.as_bytes(), candidate.sha256.as_bytes()) {
            owner = Some(candidate.owner.clone());
        }
    }
    match owner {
        Some(owner) => Ok(RegistryAuth::Owner(owner)),
        None => Err((401, "invalid or revoked registry token".to_string())),
    }
}

// --- Publish / yank ---------------------------------------------------------

/// Validate and store one published package. Returns
/// (status, JSON body). Every rejection is audited by the caller.
fn registry_publish(
    registry: &std::path::Path,
    owner: &str,
    name: &str,
    version: &str,
    archive: &[u8],
) -> (u16, String) {
    let reject = |status: u16, message: String| {
        (
            status,
            format!("{{\"error\":\"{}\"}}\n", json_escape(&message)),
        )
    };
    let entries = match parse_tar(archive) {
        Ok(entries) => entries,
        Err(e) => return reject(400, e),
    };
    let Some((_, meta_bytes)) = entries.iter().find(|(path, _)| path == "yev-package.json") else {
        return reject(
            400,
            "package archive has no yev-package.json (publish with `yevc publish`)".into(),
        );
    };
    let meta_text = match String::from_utf8(meta_bytes.clone()) {
        Ok(text) => text,
        Err(_) => return reject(400, "yev-package.json is not UTF-8".into()),
    };
    let meta = match parse_package_meta(&meta_text) {
        Ok(meta) => meta,
        Err(e) => return reject(400, e),
    };
    if meta.name != name || meta.version != version {
        return reject(
            400,
            format!(
                "package metadata is for `{} {}` but the publish URL is `{name} {version}`",
                meta.name, meta.version
            ),
        );
    }
    // Remote publishing requires a signature: the registry must
    // be able to pin who may publish this package.
    let Some(signature) = &meta.signature else {
        return reject(
            400,
            "unsigned packages cannot be published to a registry; \
             sign with `yevc publish --sign-key <key>` (see `yevc keygen`)"
                .into(),
        );
    };
    let Some(listed) = &meta.files else {
        return reject(400, "yev-package.json lists no files".into());
    };
    let Some(entry_hash) = &meta.entry_hash else {
        return reject(400, "yev-package.json has no entry-hash".into());
    };
    if !safe_package_path(&meta.entry) || !listed.iter().any(|f| f.path == meta.entry) {
        return reject(
            400,
            format!("package entry `{}` is not among its files", meta.entry),
        );
    }
    // The archive must contain exactly the listed files (plus
    // metadata), each matching its published SHA-256/size, and
    // no secret paths.
    let mut actual: Vec<PackageFile> = Vec::new();
    for (path, bytes) in &entries {
        if path == "yev-package.json" || path == "yev-files.json" {
            continue;
        }
        if is_secret_rel_path(path) {
            return reject(
                400,
                format!("package archive contains secret/metadata file `{path}`"),
            );
        }
        actual.push(PackageFile {
            path: path.clone(),
            sha256: sha256_hex(bytes),
            size: bytes.len() as u64,
        });
    }
    actual.sort_by(|a, b| a.path.cmp(&b.path));
    if actual != *listed {
        let detail = listed
            .iter()
            .find(|f| !actual.iter().any(|a| a == *f))
            .map(|f| {
                format!(
                    "file `{}` does not match its published SHA-256/size",
                    f.path
                )
            })
            .or_else(|| {
                actual
                    .iter()
                    .find(|a| !listed.iter().any(|f| f.path == a.path))
                    .map(|a| format!("unlisted file `{}` in archive", a.path))
            })
            .unwrap_or_else(|| "file list mismatch".to_string());
        return reject(
            422,
            format!("package `{name}` {version} failed its file integrity check: {detail}"),
        );
    }
    // Entry hash must match the entry bytes in the archive.
    let entry_bytes = entries
        .iter()
        .find(|(path, _)| path == &meta.entry)
        .map(|(_, bytes)| bytes.clone())
        .unwrap_or_default();
    if fnv_hash(&entry_bytes) != *entry_hash {
        return reject(
            422,
            format!("package `{name}` {version} entry hash does not match its entry file"),
        );
    }
    // Ed25519 signature over name/version/entry/files.
    let signer =
        match verify_package_signature(name, version, &meta.entry, entry_hash, listed, signature) {
            Ok(signer) => signer,
            Err(e) => return reject(422, e),
        };
    // Ownership + signer pinning.
    let mut owners = match load_registry_owners(registry) {
        Ok(owners) => owners,
        Err(e) => return reject(500, e),
    };
    let claim = match owners.get(name) {
        Some(record) => {
            if !record.owners.iter().any(|o| o == owner) {
                return reject(
                    403,
                    format!(
                        "package `{name}` is owned by {}; `{owner}` cannot publish it",
                        record.owners.join(", ")
                    ),
                );
            }
            if !record.signer.is_empty() && record.signer != signer {
                return reject(
                    403,
                    format!(
                        "package `{name}` is pinned to signer {}; this publish is signed by {} \
                         (rotate it with POST /packages/{name}/rotate-signer)",
                        key_fingerprint(&record.signer),
                        key_fingerprint(&signer)
                    ),
                );
            }
            false
        }
        None => {
            // Claiming a name that already has locally-published
            // versions: the signer must match the existing
            // signed versions, so a name cannot be hijacked by
            // publishing over a local registry.
            if let Ok(existing) = registry_package_versions(registry, name) {
                for existing_version in existing.iter().rev() {
                    let meta_path = registry
                        .join(name)
                        .join(existing_version)
                        .join("yev-package.json");
                    if let Ok(text) = std::fs::read_to_string(&meta_path) {
                        if let Ok(existing_meta) = parse_package_meta(&text) {
                            if let Some(existing_sig) = &existing_meta.signature {
                                if existing_sig.public_key != signer {
                                    return reject(
                                        403,
                                        format!(
                                            "package `{name}` {existing_version} is signed by {}; \
                                             refusing to claim the name with a different signer {}",
                                            key_fingerprint(&existing_sig.public_key),
                                            key_fingerprint(&signer)
                                        ),
                                    );
                                }
                                break;
                            }
                        }
                    }
                }
            }
            true
        }
    };
    // Versions are immutable, yanked or not.
    let dest = registry.join(name).join(version);
    if dest.exists() {
        return reject(
            409,
            format!("package `{name}` {version} is already published; versions are immutable"),
        );
    }
    // Stage beside the destination, verify the staged tree as a
    // consumer would, then rename into place.
    static STAGING_COUNTER: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
    let staging_unique = STAGING_COUNTER.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
    let staging = registry.join(name).join(format!(
        ".staging-{version}-{}-{staging_unique}",
        std::process::id()
    ));
    let staged = (|| -> Result<(), String> {
        if staging.exists() {
            std::fs::remove_dir_all(&staging).map_err(|e| e.to_string())?;
        }
        for (path, bytes) in &entries {
            if path == "yev-files.json" {
                continue; // rewritten below from the verified list
            }
            let target = staging.join(path);
            if let Some(parent) = target.parent() {
                std::fs::create_dir_all(parent).map_err(|e| e.to_string())?;
            }
            std::fs::write(&target, bytes).map_err(|e| e.to_string())?;
        }
        std::fs::write(
            staging.join("yev-files.json"),
            format!("{{\"files\":{}}}\n", package_files_json(listed)),
        )
        .map_err(|e| e.to_string())?;
        verify_package_dir(&staging, Some(name), Some(version))
            .map_err(|e| format!("staged package did not verify: {e}"))?;
        std::fs::rename(&staging, &dest).map_err(|e| e.to_string())
    })();
    if let Err(e) = staged {
        let _ = std::fs::remove_dir_all(&staging);
        return reject(500, format!("publish failed: {e}"));
    }
    if claim {
        owners.insert(
            name.to_string(),
            PackageOwner {
                owners: vec![owner.to_string()],
                signer: signer.clone(),
                created: unix_now(),
            },
        );
        if let Err(e) = save_registry_owners(registry, &owners) {
            return reject(
                500,
                format!("published {name} {version} but recording ownership failed: {e}"),
            );
        }
    }
    (
        201,
        format!(
            "{{\"published\":\"{}\",\"version\":\"{}\",\"owner\":\"{}\",\"signer\":\"{}\"}}\n",
            json_escape(name),
            json_escape(version),
            json_escape(owner),
            key_fingerprint(&signer)
        ),
    )
}

fn registry_yank(
    registry: &std::path::Path,
    owner: &str,
    name: &str,
    version: &str,
    yank: bool,
) -> (u16, String) {
    let reject = |status: u16, message: String| {
        (
            status,
            format!("{{\"error\":\"{}\"}}\n", json_escape(&message)),
        )
    };
    if !registry.join(name).join(version).is_dir() {
        return reject(404, format!("package `{name}` {version} not found"));
    }
    let owners = match load_registry_owners(registry) {
        Ok(owners) => owners,
        Err(e) => return reject(500, e),
    };
    match owners.get(name) {
        Some(record) if record.owners.iter().any(|o| o == owner) => {}
        Some(record) => {
            return reject(
                403,
                format!(
                    "package `{name}` is owned by {}; `{owner}` cannot {} it",
                    record.owners.join(", "),
                    if yank { "yank" } else { "unyank" }
                ),
            )
        }
        None => {
            return reject(
                403,
                format!(
                    "package `{name}` has no recorded owner (published locally?); \
                     yank it in the registry directory with `yevc yank` or claim \
                     ownership by publishing a new version"
                ),
            )
        }
    }
    match set_yanked(registry, name, version, yank) {
        Ok(changed) => (
            200,
            format!(
                "{{\"package\":\"{}\",\"version\":\"{}\",\"yanked\":{},\"changed\":{}}}\n",
                json_escape(name),
                json_escape(version),
                yank,
                changed
            ),
        ),
        Err(e) => reject(500, e),
    }
}

// --- Stage-7 registry remainders -------------------------------------------
//
// Additions over wave 7 (docs/closure-stage7.md): search,
// download counts, owner add/remove/transfer, signer rotation
// (proof by BOTH the old pinned key and the new key; mandatory
// Ed25519 signing is unchanged), release channels
// (stable/beta/nightly, spec 15.4), vulnerability advisories
// (spec 15.3/15.4), a per-version SBOM endpoint, an audit-head
// anchor for external witnessing, and a per-credential rate
// limit on mutating/search routes. State files sit beside the
// wave-7 ones and are written atomically like them:
//   downloads.json   package -> successful metadata/file GETs
//   blocked.json     operator blocklist of package names
//                    (stage-3 feature, re-added after the
//                    stage-7 merge dropped it)
//   channels.json    package -> channel -> version
//   advisories.json  [{package,version,versions,id,severity,
//                      summary,fixed_in,ts}] (stage-3 bare-array
//                      operator files are also read)
//   ratelimit.json   credential-hash -> recent request times
//   rate.json        stage-3 global fixed-window counter
//
// Closure batch 7 also restores the stage-3 registry surface
// the stage-7 reimplementation dropped, as additions beside
// the stage-7 routes (both generations work on the same
// state): GET /packages?q= search, POST
// /packages/{name}/channels/{channel} {"version":...},
// index channels/downloads/advisories fields, GET
// /advisories, owner {"add"/"remove"} bodies, signer-only
// {"signer":...} rotation, metadata-GET download counting,
// the YEV_REGISTRY_RATE_LIMIT global limit, and client
// advisory warnings from the index.

fn registry_reject(status: u16, message: String) -> (u16, String) {
    (
        status,
        format!("{{\"error\":\"{}\"}}\n", json_escape(&message)),
    )
}

fn load_downloads(
    registry: &std::path::Path,
) -> Result<std::collections::BTreeMap<String, u64>, String> {
    let path = registry_state_dir(registry).join("downloads.json");
    let Some(json) = read_state_json(&path)? else {
        return Ok(Default::default());
    };
    let packages = match json.get("downloads") {
        Some(Json::Obj(pairs)) => pairs.clone(),
        _ => {
            return Err(format!(
                "registry state {} has no \"downloads\" object",
                path.display()
            ))
        }
    };
    Ok(packages
        .iter()
        .filter_map(|(name, value)| value.as_u64().map(|n| (name.clone(), n)))
        .collect())
}

fn record_download(registry: &std::path::Path, name: &str) {
    // Read-modify-write under the counter lock: parallel
    // metadata/file GETs must each count exactly once.
    let _guard = REGISTRY_COUNTER_LOCK
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    // Counting must never break serving: a corrupt counter file
    // is left alone (the next operator write surfaces it), the
    // file bytes still go out.
    if let Ok(mut downloads) = load_downloads(registry) {
        *downloads.entry(name.to_string()).or_insert(0) += 1;
        let items: Vec<String> = downloads
            .iter()
            .map(|(n, count)| format!("\"{}\":{}", json_escape(n), count))
            .collect();
        let text = format!("{{\"downloads\":{{{}}}}}\n", items.join(","));
        let _ = atomic_write(
            &registry_state_dir(registry).join("downloads.json"),
            text.as_bytes(),
            false,
        );
    }
}

/// Completed-install counts (.registry/installs.json):
/// clients POST /packages/{name}/{version}/installed only
/// after a package was fetched, verified and installed, so
/// this counts completed installs, unlike `downloads` which
/// counts metadata/file requests. It is a client report (like
/// every registry's install ping), rate-limited per IP and
/// per credential like other mutations; it is not proof
/// against a determined inflator.
fn load_installs(
    registry: &std::path::Path,
) -> Result<std::collections::BTreeMap<String, u64>, String> {
    let path = registry_state_dir(registry).join("installs.json");
    let Some(json) = read_state_json(&path)? else {
        return Ok(Default::default());
    };
    let packages = match json.get("installs") {
        Some(Json::Obj(pairs)) => pairs.clone(),
        _ => {
            return Err(format!(
                "registry state {} has no \"installs\" object",
                path.display()
            ))
        }
    };
    Ok(packages
        .iter()
        .filter_map(|(name, value)| value.as_u64().map(|n| (name.clone(), n)))
        .collect())
}

fn record_install(registry: &std::path::Path, name: &str) -> Result<u64, String> {
    let _guard = REGISTRY_COUNTER_LOCK
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    let mut installs = load_installs(registry)?;
    let count = installs.entry(name.to_string()).or_insert(0);
    *count += 1;
    let total = *count;
    let items: Vec<String> = installs
        .iter()
        .map(|(n, count)| format!("\"{}\":{}", json_escape(n), count))
        .collect();
    let text = format!("{{\"installs\":{{{}}}}}\n", items.join(","));
    atomic_write(
        &registry_state_dir(registry).join("installs.json"),
        text.as_bytes(),
        false,
    )?;
    Ok(total)
}

fn html_escape(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    for ch in text.chars() {
        match ch {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            '"' => out.push_str("&quot;"),
            '\'' => out.push_str("&#39;"),
            _ => out.push(ch),
        }
    }
    out
}

/// Read-only registry web UI (closure batch 16): package
/// search/browse and a package page over the same data the
/// JSON routes serve. No accounts, no mutation, every
/// interpolated value HTML-escaped; blocked packages are
/// hidden exactly as in search.
fn registry_ui_index(registry: &std::path::Path, query: &str) -> String {
    let search = registry_search_json(registry, query, 100)
        .unwrap_or_else(|_| "{\"results\":[]}".to_string());
    let parsed = parse_json(&search).unwrap_or(Json::Null);
    let mut rows = String::new();
    if let Some(Json::Arr(results)) = parsed.get("results") {
        for item in results {
            let name = item.get("name").and_then(Json::as_str).unwrap_or("");
            let latest = item.get("latest").and_then(Json::as_str).unwrap_or("");
            let description = item.get("description").and_then(Json::as_str).unwrap_or("");
            let downloads = item.get("downloads").and_then(Json::as_u64).unwrap_or(0);
            let installs = item.get("installs").and_then(Json::as_u64).unwrap_or(0);
            rows.push_str(&format!(
                "<li><a href=\"/ui/packages/{}\">{}</a> {} — {}                  ({} downloads, {} installs)</li>\n",
                html_escape(name),
                html_escape(name),
                html_escape(latest),
                html_escape(description),
                downloads,
                installs
            ));
        }
    }
    if rows.is_empty() {
        rows.push_str("<li>No packages found.</li>\n");
    }
    format!(
        "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">         <title>YEV package registry</title></head><body>\n         <h1>YEV package registry</h1>\n         <form method=\"get\" action=\"/ui\"><input name=\"q\" value=\"{}\"          placeholder=\"Search packages\"><button type=\"submit\">Search</button></form>\n         <ul>\n{}</ul>\n</body></html>\n",
        html_escape(query),
        rows
    )
}

fn registry_ui_package(registry: &std::path::Path, name: &str) -> Option<String> {
    let versions = registry_package_versions(registry, name).ok()?;
    if versions.is_empty() {
        return None;
    }
    let yanked = yanked_versions(registry, name).unwrap_or_default();
    let downloads = load_downloads(registry)
        .ok()
        .and_then(|all| all.get(name).copied())
        .unwrap_or(0);
    let installs = load_installs(registry)
        .ok()
        .and_then(|all| all.get(name).copied())
        .unwrap_or(0);
    let owners = load_registry_owners(registry)
        .ok()
        .and_then(|all| all.get(name).map(|r| r.owners.join(", ")))
        .unwrap_or_default();
    let channels = load_channels(registry)
        .ok()
        .and_then(|all| all.get(name).cloned())
        .unwrap_or_default();
    let advisories: Vec<String> = load_advisories(registry)
        .unwrap_or_default()
        .iter()
        .filter(|a| a.package == name)
        .map(|a| {
            format!(
                "<li>{} {}: {}</li>",
                html_escape(&a.id),
                html_escape(&a.severity),
                html_escape(&a.summary)
            )
        })
        .collect();
    let live: Vec<&String> = versions
        .iter()
        .filter(|v| !yanked.iter().any(|y| y == *v))
        .collect();
    let latest = live.last().map(|v| v.as_str()).unwrap_or("");
    let (description, license) = if latest.is_empty() {
        (String::new(), String::new())
    } else {
        let dir = registry.join(name).join(latest);
        (
            manifest_field(&dir, "description"),
            manifest_field(&dir, "license"),
        )
    };
    let version_items: Vec<String> = versions
        .iter()
        .map(|v| {
            let mark = if yanked.iter().any(|y| y == v) {
                " (yanked)"
            } else {
                ""
            };
            format!("<li>{}{}</li>", html_escape(v), mark)
        })
        .collect();
    let channel_items: Vec<String> = channels
        .iter()
        .map(|(c, v)| format!("<li>{}: {}</li>", html_escape(c), html_escape(v)))
        .collect();
    Some(format!(
        "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">         <title>{} — YEV package registry</title></head><body>\n         <p><a href=\"/ui\">All packages</a></p>\n<h1>{}</h1>\n         <p>{}</p>\n<p>Latest: {} · License: {} · Owners: {}</p>\n         <p>{} downloads · {} installs</p>\n         <p>Install: <code>yevc add {} {}</code></p>\n         <h2>Versions</h2><ul>{}</ul>\n         <h2>Channels</h2><ul>{}</ul>\n         <h2>Advisories</h2><ul>{}</ul>\n</body></html>\n",
        html_escape(name),
        html_escape(name),
        html_escape(&description),
        html_escape(latest),
        html_escape(&license),
        html_escape(&owners),
        downloads,
        installs,
        html_escape(name),
        html_escape(latest),
        version_items.join("\n"),
        channel_items.join("\n"),
        advisories.join("\n")
    ))
}

/// Operator blocklist (.registry/blocked.json): a JSON array of
/// package names, or {"blocked": [...]}. A blocked name cannot
/// be published (https or local), is hidden from search, and
/// its index/metadata/files/SBOM are refused 403, so it cannot
/// be downloaded; local resolution from the registry directory
/// refuses it too. Absent file = nothing blocked. A corrupt
/// file is an error everywhere (fail closed, like the audit
/// chain): silently unblocking on a typo would defeat the list.
/// Advisories stay visible for a blocked package, so consumers
/// still see why it was pulled. Managed with
/// `yevc registry block|unblock|blocked <dir> [name]` or by
/// editing the file; the server reads it live per request.
fn load_blocked(registry: &std::path::Path) -> Result<Vec<String>, String> {
    let path = registry_state_dir(registry).join("blocked.json");
    let Some(json) = read_state_json(&path)? else {
        return Ok(Vec::new());
    };
    let items = match &json {
        Json::Arr(items) => items.clone(),
        _ => match json.get("blocked") {
            Some(Json::Arr(items)) => items.clone(),
            _ => {
                return Err(format!(
                    "registry state {} is not a JSON array of blocked names",
                    path.display()
                ))
            }
        },
    };
    let mut names: Vec<String> = Vec::new();
    for item in &items {
        let Some(name) = item.as_str() else {
            return Err(format!(
                "registry state {} has a non-string blocked entry",
                path.display()
            ));
        };
        if !valid_package_name(name) {
            return Err(format!(
                "registry state {} has an invalid blocked name `{name}`",
                path.display()
            ));
        }
        if !names.iter().any(|n| n == name) {
            names.push(name.to_string());
        }
    }
    names.sort();
    Ok(names)
}

fn save_blocked(registry: &std::path::Path, names: &[String]) -> Result<(), String> {
    let items: Vec<String> = names
        .iter()
        .map(|n| format!("\"{}\"", json_escape(n)))
        .collect();
    atomic_write(
        &registry_state_dir(registry).join("blocked.json"),
        format!("[{}]\n", items.join(",")).as_bytes(),
        false,
    )
}

/// Is `name` on the operator blocklist of this registry?
pub fn registry_is_blocked(registry: &std::path::Path, name: &str) -> Result<bool, String> {
    Ok(load_blocked(registry)?.iter().any(|b| b == name))
}

/// The blocked names of this registry, sorted.
pub fn registry_blocked_names(registry: &std::path::Path) -> Result<Vec<String>, String> {
    load_blocked(registry)
}

/// Operator block/unblock (local directory only, like token
/// management): updates blocked.json atomically and audits the
/// change. Blocking a name that was never published is allowed
/// (pre-emptive squat/abuse protection). Unblocking restores
/// publish/search/download exactly as before.
pub fn registry_block_local(
    registry: &std::path::Path,
    name: &str,
    block: bool,
) -> Result<String, String> {
    if !valid_package_name(name) {
        return Err(format!("invalid package name `{name}`"));
    }
    if !registry.is_dir() {
        std::fs::create_dir_all(registry)
            .map_err(|e| format!("cannot create registry {}: {e}", registry.display()))?;
    }
    let mut names = load_blocked(registry)?;
    let changed = if block {
        if names.iter().any(|n| n == name) {
            false
        } else {
            names.push(name.to_string());
            names.sort();
            true
        }
    } else {
        let before = names.len();
        names.retain(|n| n != name);
        names.len() != before
    };
    if changed {
        save_blocked(registry, &names)?;
    }
    audit_append(
        registry,
        if block { "block" } else { "unblock" },
        name,
        "",
        "local",
        "",
        "ok",
        if changed { "" } else { "already in state" },
    )?;
    Ok(format!(
        "{} {name} in {}{}",
        if block { "blocked" } else { "unblocked" },
        registry.display(),
        if changed {
            ""
        } else {
            " (already in that state)"
        }
    ))
}

/// 403 response when `name` is blocked, 500 when the blocklist
/// itself is corrupt; None when the name may be served.
fn blocked_response(registry: &std::path::Path, name: &str) -> Option<Vec<u8>> {
    match registry_is_blocked(registry, name) {
        Ok(true) => Some(registry_error_response(
            403,
            &format!("package `{name}` is blocked by registry policy"),
        )),
        Ok(false) => None,
        Err(e) => Some(registry_error_response(500, &e)),
    }
}

fn load_channels(
    registry: &std::path::Path,
) -> Result<std::collections::BTreeMap<String, std::collections::BTreeMap<String, String>>, String>
{
    let path = registry_state_dir(registry).join("channels.json");
    let Some(json) = read_state_json(&path)? else {
        return Ok(Default::default());
    };
    let packages = match json.get("channels") {
        Some(Json::Obj(pairs)) => pairs.clone(),
        _ => {
            return Err(format!(
                "registry state {} has no \"channels\" object",
                path.display()
            ))
        }
    };
    let mut out = std::collections::BTreeMap::new();
    for (name, value) in &packages {
        if let Some(Json::Obj(channels)) = value.get("channels").or(Some(value)) {
            let map: std::collections::BTreeMap<String, String> = channels
                .iter()
                .filter_map(|(channel, version)| {
                    version
                        .as_str()
                        .filter(|v| valid_version(v))
                        .map(|v| (channel.clone(), v.to_string()))
                })
                .collect();
            if !map.is_empty() {
                out.insert(name.clone(), map);
            }
        }
    }
    Ok(out)
}

fn save_channels(
    registry: &std::path::Path,
    channels: &std::collections::BTreeMap<String, std::collections::BTreeMap<String, String>>,
) -> Result<(), String> {
    let items: Vec<String> = channels
        .iter()
        .filter(|(_, map)| !map.is_empty())
        .map(|(name, map)| {
            let inner: Vec<String> = map
                .iter()
                .map(|(channel, version)| {
                    format!("\"{}\":\"{}\"", json_escape(channel), json_escape(version))
                })
                .collect();
            format!("\"{}\":{{{}}}", json_escape(name), inner.join(","))
        })
        .collect();
    let text = format!("{{\"channels\":{{{}}}}}\n", items.join(","));
    atomic_write(
        &registry_state_dir(registry).join("channels.json"),
        text.as_bytes(),
        false,
    )
}

pub struct RegistryAdvisory {
    pub package: String,
    /// Stage-7 singular version (first of `versions` when the
    /// advisory came from a stage-3 operator file).
    pub version: String,
    /// Stage-3 version list (all affected versions; `[version]`
    /// for a stage-7 advisory). Both fields are always emitted
    /// so either client generation reads its own shape.
    pub versions: Vec<String>,
    pub id: String,
    pub severity: String,
    pub summary: String,
    pub fixed_in: String,
    pub ts: u64,
}

/// Operator vulnerability advisories
/// (.registry/advisories.json), read live per request. Two
/// on-disk shapes are accepted, because both shipped: the
/// stage-3 operator file is a bare JSON array of
/// `{id, package, versions[], severity, summary}` and the
/// stage-7 file is `{"advisories":[{package, version, id,
/// severity, summary, fixed_in, ts}]}`. Saving always writes
/// the stage-7 object with both `version` and `versions`, so
/// a stage-3 file is upgraded in place without losing data.
/// A corrupt file is an error (fail closed), like the
/// blocklist.
fn load_advisories(registry: &std::path::Path) -> Result<Vec<RegistryAdvisory>, String> {
    let path = registry_state_dir(registry).join("advisories.json");
    let Some(json) = read_state_json(&path)? else {
        return Ok(Vec::new());
    };
    let items = match &json {
        Json::Arr(items) => items.clone(),
        _ => match json.get("advisories").and_then(Json::as_arr) {
            Some(items) => items.to_vec(),
            None => {
                return Err(format!(
                    "registry state {} is not a JSON array of advisories \
                     or an object with an \"advisories\" list",
                    path.display()
                ))
            }
        },
    };
    let mut out = Vec::new();
    for item in &items {
        let field = |key: &str| {
            item.get(key)
                .and_then(Json::as_str)
                .unwrap_or_default()
                .to_string()
        };
        let mut versions: Vec<String> = item
            .get("versions")
            .and_then(Json::as_arr)
            .map(|vs| {
                vs.iter()
                    .filter_map(|v| v.as_str().map(str::to_string))
                    .collect()
            })
            .unwrap_or_default();
        let mut version = field("version");
        if version.is_empty() {
            version = versions.first().cloned().unwrap_or_default();
        }
        if versions.is_empty() && !version.is_empty() {
            versions.push(version.clone());
        }
        out.push(RegistryAdvisory {
            package: field("package"),
            version,
            versions,
            id: field("id"),
            severity: field("severity"),
            summary: field("summary"),
            fixed_in: field("fixed_in"),
            ts: item.get("ts").and_then(Json::as_u64).unwrap_or(0),
        });
    }
    Ok(out)
}

fn save_advisories(
    registry: &std::path::Path,
    advisories: &[RegistryAdvisory],
) -> Result<(), String> {
    let items: Vec<String> = advisories.iter().map(advisory_json).collect();
    let text = format!("{{\"advisories\":[{}]}}\n", items.join(","));
    atomic_write(
        &registry_state_dir(registry).join("advisories.json"),
        text.as_bytes(),
        false,
    )
}

fn advisory_json(a: &RegistryAdvisory) -> String {
    // Both shapes in one object: stage-7 `version`/`fixed_in`/
    // `ts` and stage-3 `versions` list.
    let versions: Vec<String> = a
        .versions
        .iter()
        .map(|v| format!("\"{}\"", json_escape(v)))
        .collect();
    format!(
        "{{\"package\":\"{}\",\"version\":\"{}\",\"versions\":[{}],\"id\":\"{}\",\
         \"severity\":\"{}\",\"summary\":\"{}\",\"fixed_in\":\"{}\",\"ts\":{}}}",
        json_escape(&a.package),
        json_escape(&a.version),
        versions.join(","),
        json_escape(&a.id),
        json_escape(&a.severity),
        json_escape(&a.summary),
        json_escape(&a.fixed_in),
        a.ts
    )
}

/// Stage-3 global rate limit: YEV_REGISTRY_RATE_LIMIT
/// requests per minute across ALL routes (fixed window,
/// persisted in .registry/rate.json; 0/unset = off). This is
/// independent of the stage-7 per-credential limit below:
/// when both variables are set, both limits apply. Not
/// per-IP/per-owner (named remainder, as in stage 3).
fn registry_global_rate_ok(registry: &std::path::Path) -> bool {
    let limit: u64 = std::env::var("YEV_REGISTRY_RATE_LIMIT")
        .ok()
        .and_then(|v| v.trim().parse().ok())
        .unwrap_or(0);
    if limit == 0 {
        return true;
    }
    // Fixed-window counter is read-modify-write: serialize
    // it so parallel requests cannot under-count the window.
    let _guard = REGISTRY_COUNTER_LOCK
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    let path = registry_state_dir(registry).join("rate.json");
    let window = unix_now() / 60;
    let (mut seen_window, mut count) = (window, 0u64);
    if let Ok(Some(json)) = read_state_json(&path) {
        seen_window = json.get("window").and_then(Json::as_u64).unwrap_or(window);
        count = json.get("count").and_then(Json::as_u64).unwrap_or(0);
    }
    if seen_window != window {
        seen_window = window;
        count = 0;
    }
    count += 1;
    let _ = atomic_write(
        &path,
        format!("{{\"window\":{seen_window},\"count\":{count}}}\n").as_bytes(),
        false,
    );
    count <= limit
}

/// Rate limit for mutating + search routes, per credential
/// (SHA-256 of the Authorization header, or "anon"): at most
/// YEV_REGISTRY_RATE_LIMIT_PER_MIN requests in any rolling
/// minute (default 600; 0 disables). Returns false when the
/// caller must answer 429. Persisted so the sequential server
/// and operator CLI share one view; a corrupt file fails open
/// for reads but this is only consulted on mutations/search.
fn registry_rate_ok(registry: &std::path::Path, request: &RegistryRequest) -> bool {
    let limit: usize = std::env::var("YEV_REGISTRY_RATE_LIMIT_PER_MIN")
        .ok()
        .and_then(|v| v.trim().parse().ok())
        .unwrap_or(600);
    if limit == 0 {
        return true;
    }
    // Bucket update is read-modify-write: serialize it so
    // a parallel flood cannot slip past the limit.
    let _guard = REGISTRY_COUNTER_LOCK
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    let key = match request.header("authorization") {
        Some(header) => sha256_hex(header.as_bytes())[..16].to_string(),
        None => "anon".to_string(),
    };
    let path = registry_state_dir(registry).join("ratelimit.json");
    let mut buckets: std::collections::BTreeMap<String, Vec<u64>> = Default::default();
    if let Ok(Some(json)) = read_state_json(&path) {
        if let Some(Json::Obj(pairs)) = json.get("buckets") {
            for (name, value) in pairs {
                if let Some(items) = value.as_arr() {
                    buckets.insert(
                        name.clone(),
                        items.iter().filter_map(|v| v.as_u64()).collect(),
                    );
                }
            }
        }
    }
    let now = unix_now();
    let bucket = buckets.entry(key).or_default();
    bucket.retain(|ts| now.saturating_sub(*ts) < 60);
    if bucket.len() >= limit {
        return false;
    }
    bucket.push(now);
    let items: Vec<String> = buckets
        .iter()
        .filter(|(_, times)| !times.is_empty())
        .map(|(name, times)| {
            format!(
                "\"{}\":[{}]",
                json_escape(name),
                times
                    .iter()
                    .map(|t| t.to_string())
                    .collect::<Vec<_>>()
                    .join(",")
            )
        })
        .collect();
    let text = format!("{{\"buckets\":{{{}}}}}\n", items.join(","));
    let _ = atomic_write(&path, text.as_bytes(), true);
    true
}

fn require_package_owner(
    registry: &std::path::Path,
    owner: &str,
    name: &str,
    action: &str,
) -> Result<std::collections::BTreeMap<String, PackageOwner>, (u16, String)> {
    let owners = load_registry_owners(registry).map_err(|e| registry_reject(500, e))?;
    match owners.get(name) {
        Some(record) if record.owners.iter().any(|o| o == owner) => Ok(owners),
        Some(record) => Err(registry_reject(
            403,
            format!(
                "package `{name}` is owned by {}; `{owner}` cannot {action} it",
                record.owners.join(", ")
            ),
        )),
        None => Err(registry_reject(
            403,
            format!(
                "package `{name}` has no recorded owner (published locally?); \
                 claim ownership by publishing a new version first"
            ),
        )),
    }
}

fn request_json(request: &RegistryRequest) -> Result<Json, (u16, String)> {
    let text = std::str::from_utf8(&request.body)
        .map_err(|_| registry_reject(400, "request body is not UTF-8 JSON".into()))?;
    parse_json(text).map_err(|e| registry_reject(400, format!("invalid JSON body: {e}")))
}

fn registry_body_field(json: &Json, key: &str) -> Result<String, (u16, String)> {
    json.get(key)
        .and_then(Json::as_str)
        .map(str::to_string)
        .ok_or_else(|| registry_reject(400, format!("JSON body has no \"{key}\" string")))
}

/// Owner add/remove/transfer (spec 15.3 ownership policy).
/// Transfer replaces the whole owner list; remove refuses to
/// drop the last owner (a package must never become ownerless
/// through the API). Two body shapes are accepted, because
/// both shipped: stage-7 `{"action":"add|remove|transfer",
/// "owner":"<name>"}` and stage-3 `{"add":"<name>"}` /
/// `{"remove":"<name>"}`.
fn registry_owner_change(
    registry: &std::path::Path,
    owner: &str,
    name: &str,
    request: &RegistryRequest,
) -> (u16, String) {
    let json = match request_json(request) {
        Ok(json) => json,
        Err(pair) => return pair,
    };
    let field = |key: &str| json.get(key).and_then(Json::as_str).map(str::to_string);
    let (action, target) = match (field("action"), field("owner")) {
        (Some(action), Some(target)) => (action, target),
        _ => match (field("add"), field("remove")) {
            (Some(target), _) => ("add".to_string(), target),
            (_, Some(target)) => ("remove".to_string(), target),
            _ => {
                return registry_reject(
                    400,
                    "JSON body must be {\"action\":\"add|remove|transfer\",\
                     \"owner\":\"<name>\"} or {\"add\":\"<name>\"} / \
                     {\"remove\":\"<name>\"}"
                        .into(),
                )
            }
        },
    };
    if !valid_package_name(&target) {
        return registry_reject(400, format!("invalid owner name `{target}`"));
    }
    let mut owners = match require_package_owner(registry, owner, name, "change owners of") {
        Ok(owners) => owners,
        Err(pair) => return pair,
    };
    let record = owners.get_mut(name).expect("owner checked above");
    match action.as_str() {
        "add" => {
            if !record.owners.contains(&target) {
                record.owners.push(target.clone());
            }
        }
        "remove" => {
            if record.owners.len() <= 1 && record.owners.contains(&target) {
                return registry_reject(
                    409,
                    format!("cannot remove the last owner of `{name}`; transfer instead"),
                );
            }
            record.owners.retain(|o| o != &target);
        }
        "transfer" => {
            record.owners = vec![target.clone()];
        }
        other => {
            return registry_reject(
                400,
                format!("unknown owner action `{other}` (add|remove|transfer)"),
            )
        }
    }
    let list: Vec<String> = record
        .owners
        .iter()
        .map(|o| format!("\"{}\"", json_escape(o)))
        .collect();
    if let Err(e) = save_registry_owners(registry, &owners) {
        return registry_reject(500, e);
    }
    (
        200,
        format!(
            "{{\"name\":\"{}\",\"package\":\"{}\",\"action\":\"{}\",\"owners\":[{}]}}\n",
            json_escape(name),
            json_escape(name),
            json_escape(&action),
            list.join(",")
        ),
    )
}

/// The exact message both keys sign for a signer rotation.
/// Binding name + old + new keys prevents replaying a rotation
/// signature for another package or another target key.
pub fn registry_rotation_message(name: &str, old_signer: &str, new_signer: &str) -> String {
    format!(
        "yev-registry-rotate-signer\n{name}\n{}\n{}\n",
        old_signer.to_ascii_lowercase(),
        new_signer.to_ascii_lowercase()
    )
}

fn hex32(text: &str) -> Option<[u8; 32]> {
    let bytes = hex_decode(text)?;
    bytes.try_into().ok()
}

fn hex64(text: &str) -> Option<[u8; 64]> {
    let bytes = hex_decode(text)?;
    bytes.try_into().ok()
}

/// Signer rotation, two body shapes because both shipped:
/// stage-7 `{"new_signer","old_signature","new_signature"}`
/// (owner token AND an Ed25519 signature by the currently
/// pinned key AND one by the new key, both over
/// `registry_rotation_message`; a stolen token alone cannot
/// rotate in this form) and the restored stage-3
/// `{"signer":"<32-byte hex>"}` (owner token only). The
/// signed form is the one the CLI sends and the recommended
/// one; the stage-3 form is kept for compatibility with
/// clients built against it, and is only taken when neither
/// signature field is present — a partial signed form never
/// falls back to it. A lost old key remains an operator
/// action (documented).
fn registry_rotate_signer(
    registry: &std::path::Path,
    owner: &str,
    name: &str,
    request: &RegistryRequest,
) -> (u16, String) {
    let json = match request_json(request) {
        Ok(json) => json,
        Err(pair) => return pair,
    };
    let field = |key: &str| {
        json.get(key)
            .and_then(Json::as_str)
            .map(|v| v.to_ascii_lowercase())
    };
    let legacy_signer = field("signer");
    let signed_signer = field("new_signer");
    if let (Some(legacy), Some(signed)) = (&legacy_signer, &signed_signer) {
        if legacy != signed {
            return registry_reject(
                400,
                "body carries both \"signer\" and a different \"new_signer\"".into(),
            );
        }
    }
    let Some(new_signer) = signed_signer.or_else(|| legacy_signer.clone()) else {
        return registry_reject(
            400,
            "JSON body has no \"new_signer\" (signed form) or \"signer\" \
             (stage-3 form) string"
                .into(),
        );
    };
    let old_sig = field("old_signature");
    let new_sig = field("new_signature");
    let legacy_form = legacy_signer.is_some() && old_sig.is_none() && new_sig.is_none();
    // Owner check before any signature work, so a non-owner
    // gets 403 in both forms (stage-3 behaviour).
    let mut owners = match require_package_owner(registry, owner, name, "rotate the signer of") {
        Ok(owners) => owners,
        Err(pair) => return pair,
    };
    let record = owners.get_mut(name).expect("owner checked above");
    if record.signer.is_empty() {
        return registry_reject(
            409,
            format!("package `{name}` has no pinned signer to rotate"),
        );
    }
    if new_signer == record.signer {
        return registry_reject(409, "new signer is already the pinned signer".into());
    }
    if legacy_form {
        if hex32(&new_signer).is_none() {
            return registry_reject(
                400,
                "signer must be a 32-byte Ed25519 public key in hex".into(),
            );
        }
    } else {
        let (Some(old_sig), Some(new_sig)) = (old_sig, new_sig) else {
            return registry_reject(
                400,
                "signed rotation needs both \"old_signature\" and \
                 \"new_signature\" (or the stage-3 {\"signer\":...} form)"
                    .into(),
            );
        };
        let (Some(old_key), Some(new_key), Some(old_signature), Some(new_signature)) = (
            hex32(&record.signer),
            hex32(&new_signer),
            hex64(&old_sig),
            hex64(&new_sig),
        ) else {
            return registry_reject(
                400,
                "new_signer must be 32 bytes of hex and signatures 64 bytes of hex".into(),
            );
        };
        let message = registry_rotation_message(name, &record.signer, &new_signer);
        if !ed25519_verify(&old_key, message.as_bytes(), &old_signature) {
            return registry_reject(
                403,
                "old-signer signature does not verify against the pinned key".into(),
            );
        }
        if !ed25519_verify(&new_key, message.as_bytes(), &new_signature) {
            return registry_reject(
                403,
                "new-signer signature does not verify (proof of possession required)".into(),
            );
        }
    }
    let old_fingerprint = key_fingerprint(&record.signer);
    record.signer = new_signer.clone();
    if let Err(e) = save_registry_owners(registry, &owners) {
        return registry_reject(500, e);
    }
    (
        200,
        format!(
            "{{\"name\":\"{}\",\"package\":\"{}\",\"signer\":\"{}\",\
             \"signer-fingerprint\":\"{}\",\
             \"previous-signer-fingerprint\":\"{}\",\"rotation\":\"{}\"}}\n",
            json_escape(name),
            json_escape(name),
            new_signer,
            key_fingerprint(&new_signer),
            old_fingerprint,
            if legacy_form {
                "stage3-signer"
            } else {
                "signed"
            }
        ),
    )
}

/// Local-directory owner change / rotation (filesystem access
/// is the authority, like local yank; rotation still requires
/// both key signatures so a copied directory cannot silently
/// re-pin). Used by the operator CLI.
pub fn registry_owner_local(
    registry: &std::path::Path,
    name: &str,
    action: &str,
    target: &str,
) -> Result<String, String> {
    if !valid_package_name(name) || !valid_package_name(target) {
        return Err("invalid package or owner name".into());
    }
    let mut owners = load_registry_owners(registry)?;
    let record = owners
        .get_mut(name)
        .ok_or_else(|| format!("package `{name}` has no recorded owner"))?;
    match action {
        "add" => {
            if !record.owners.contains(&target.to_string()) {
                record.owners.push(target.to_string());
            }
        }
        "remove" => {
            if record.owners.len() <= 1 && record.owners.iter().any(|o| o == target) {
                return Err(format!(
                    "cannot remove the last owner of `{name}`; transfer instead"
                ));
            }
            record.owners.retain(|o| o != target);
        }
        "transfer" => record.owners = vec![target.to_string()],
        other => {
            return Err(format!(
                "unknown owner action `{other}` (add|remove|transfer)"
            ))
        }
    }
    let list = record.owners.join(", ");
    save_registry_owners(registry, &owners)?;
    audit_append(registry, "owner", name, "", "local", "", "ok", action)?;
    Ok(format!("owners of {name}: {list}"))
}

pub fn registry_rotate_signer_local(
    registry: &std::path::Path,
    name: &str,
    old_seed: &[u8; 32],
    new_seed: &[u8; 32],
) -> Result<String, String> {
    let mut owners = load_registry_owners(registry)?;
    let record = owners
        .get_mut(name)
        .ok_or_else(|| format!("package `{name}` has no recorded owner"))?;
    let old_public = hex_encode(&ed25519_public_key(old_seed));
    if old_public != record.signer {
        return Err(format!(
            "old key {} is not the pinned signer of `{name}` ({})",
            key_fingerprint(&old_public),
            key_fingerprint(&record.signer)
        ));
    }
    let new_public = hex_encode(&ed25519_public_key(new_seed));
    if new_public == record.signer {
        return Err("new signer is already the pinned signer".into());
    }
    let message = registry_rotation_message(name, &record.signer, &new_public);
    let old_sig = ed25519_sign(old_seed, message.as_bytes());
    let new_sig = ed25519_sign(new_seed, message.as_bytes());
    // Verify exactly what the https route verifies.
    let old_key = hex32(&record.signer).ok_or("pinned signer is malformed")?;
    let new_key = hex32(&new_public).ok_or("new signer is malformed")?;
    if !ed25519_verify(&old_key, message.as_bytes(), &old_sig)
        || !ed25519_verify(&new_key, message.as_bytes(), &new_sig)
    {
        return Err("rotation signature self-check failed".into());
    }
    record.signer = new_public.clone();
    save_registry_owners(registry, &owners)?;
    audit_append(
        registry,
        "rotate-signer",
        name,
        "",
        "local",
        &key_fingerprint(&new_public),
        "ok",
        "",
    )?;
    Ok(format!(
        "signer of {name} rotated to {}",
        key_fingerprint(&new_public)
    ))
}

/// Release channels (spec 15.4): stable/beta/nightly point at
/// one published, non-yanked version; "none" clears.
fn registry_set_channel(
    registry: &std::path::Path,
    owner: &str,
    name: &str,
    version: &str,
    request: &RegistryRequest,
) -> (u16, String) {
    let json = match request_json(request) {
        Ok(json) => json,
        Err(pair) => return pair,
    };
    let channel = match registry_body_field(&json, "channel") {
        Ok(channel) => channel,
        Err(pair) => return pair,
    };
    if !matches!(channel.as_str(), "stable" | "beta" | "nightly" | "none") {
        return registry_reject(
            400,
            format!("unknown channel `{channel}` (stable|beta|nightly|none)"),
        );
    }
    if let Err(pair) = require_package_owner(registry, owner, name, "set channels of") {
        return pair;
    }
    if channel != "none" {
        if !registry.join(name).join(version).is_dir() {
            return registry_reject(404, format!("package `{name}` {version} not found"));
        }
        match yanked_versions(registry, name) {
            Ok(yanked) if yanked.iter().any(|y| y == version) => {
                return registry_reject(
                    409,
                    format!("package `{name}` {version} is yanked; unyank before channelling"),
                )
            }
            Ok(_) => {}
            Err(e) => return registry_reject(500, e),
        }
    }
    let mut channels = match load_channels(registry) {
        Ok(channels) => channels,
        Err(e) => return registry_reject(500, e),
    };
    if channel == "none" {
        if let Some(map) = channels.get_mut(name) {
            map.retain(|_, v| v != version);
        }
    } else {
        channels
            .entry(name.to_string())
            .or_default()
            .insert(channel.clone(), version.to_string());
    }
    if let Err(e) = save_channels(registry, &channels) {
        return registry_reject(500, e);
    }
    (
        200,
        format!(
            "{{\"name\":\"{}\",\"package\":\"{}\",\"version\":\"{}\",\"channel\":\"{}\"}}\n",
            json_escape(name),
            json_escape(name),
            json_escape(version),
            json_escape(&channel)
        ),
    )
}

/// Stage-3 channel route: POST
/// /packages/{name}/channels/{stable|beta|nightly} with
/// `{"version":"<published, non-yanked version>"}` (owner
/// only), alongside the stage-7 POST
/// /packages/{name}/{version}/channel `{"channel":...}`.
/// Both write the same channels.json, so a channel set either
/// way is read by both the index `channels` field and GET
/// /packages/{name}/channels. `{"version":"none"}` clears
/// the named channel.
fn registry_set_channel_named(
    registry: &std::path::Path,
    owner: &str,
    name: &str,
    channel: &str,
    request: &RegistryRequest,
) -> (u16, String) {
    if !matches!(channel, "stable" | "beta" | "nightly") {
        return registry_reject(
            400,
            format!("unknown channel `{channel}` (stable|beta|nightly)"),
        );
    }
    let json = match request_json(request) {
        Ok(json) => json,
        Err(pair) => return pair,
    };
    let version = match registry_body_field(&json, "version") {
        Ok(version) => version,
        Err(pair) => return pair,
    };
    if let Err(pair) = require_package_owner(registry, owner, name, "set channels of") {
        return pair;
    }
    if version != "none" {
        if !valid_version(&version) || !registry.join(name).join(&version).is_dir() {
            return registry_reject(404, format!("package `{name}` {version} not found"));
        }
        match yanked_versions(registry, name) {
            Ok(yanked) if yanked.iter().any(|y| y == &version) => {
                return registry_reject(
                    409,
                    format!("package `{name}` {version} is yanked; unyank before channelling"),
                )
            }
            Ok(_) => {}
            Err(e) => return registry_reject(500, e),
        }
    }
    let mut channels = match load_channels(registry) {
        Ok(channels) => channels,
        Err(e) => return registry_reject(500, e),
    };
    if version == "none" {
        if let Some(map) = channels.get_mut(name) {
            map.remove(channel);
        }
    } else {
        channels
            .entry(name.to_string())
            .or_default()
            .insert(channel.to_string(), version.clone());
    }
    if let Err(e) = save_channels(registry, &channels) {
        return registry_reject(500, e);
    }
    (
        200,
        format!(
            "{{\"name\":\"{}\",\"package\":\"{}\",\"channel\":\"{}\",\"version\":\"{}\"}}\n",
            json_escape(name),
            json_escape(name),
            json_escape(channel),
            json_escape(&version)
        ),
    )
}

/// Vulnerability advisory for one version (spec 15.3/15.4).
/// Owner-only; ids are unique per package+version.
fn registry_add_advisory(
    registry: &std::path::Path,
    owner: &str,
    name: &str,
    version: &str,
    request: &RegistryRequest,
) -> (u16, String) {
    let json = match request_json(request) {
        Ok(json) => json,
        Err(pair) => return pair,
    };
    let id = match registry_body_field(&json, "id") {
        Ok(id) => id,
        Err(pair) => return pair,
    };
    let severity = match registry_body_field(&json, "severity") {
        Ok(severity) => severity,
        Err(pair) => return pair,
    };
    let summary = match registry_body_field(&json, "summary") {
        Ok(summary) => summary,
        Err(pair) => return pair,
    };
    let fixed_in = json
        .get("fixed_in")
        .and_then(Json::as_str)
        .unwrap_or_default()
        .to_string();
    if id.is_empty() || id.len() > 64 || summary.is_empty() || summary.len() > 512 {
        return registry_reject(
            400,
            "advisory id (1..64) and summary (1..512) required".into(),
        );
    }
    if !matches!(severity.as_str(), "low" | "medium" | "high" | "critical") {
        return registry_reject(
            400,
            format!("unknown severity `{severity}` (low|medium|high|critical)"),
        );
    }
    if !fixed_in.is_empty() && !valid_version(&fixed_in) {
        return registry_reject(400, format!("invalid fixed_in version `{fixed_in}`"));
    }
    if let Err(pair) = require_package_owner(registry, owner, name, "advise on") {
        return pair;
    }
    if !registry.join(name).join(version).is_dir() {
        return registry_reject(404, format!("package `{name}` {version} not found"));
    }
    let mut advisories = match load_advisories(registry) {
        Ok(advisories) => advisories,
        Err(e) => return registry_reject(500, e),
    };
    if advisories.iter().any(|a| {
        a.package == name
            && (a.version == version || a.versions.iter().any(|v| v == version))
            && a.id == id
    }) {
        return registry_reject(
            409,
            format!("advisory `{id}` already recorded for `{name}` {version}"),
        );
    }
    let advisory = RegistryAdvisory {
        package: name.to_string(),
        version: version.to_string(),
        versions: vec![version.to_string()],
        id,
        severity,
        summary,
        fixed_in,
        ts: unix_now(),
    };
    let body = advisory_json(&advisory);
    advisories.push(advisory);
    if let Err(e) = save_advisories(registry, &advisories) {
        return registry_reject(500, e);
    }
    (201, format!("{body}\n"))
}

fn manifest_field(dir: &std::path::Path, key: &str) -> String {
    let Ok(text) = std::fs::read_to_string(dir.join("yev.toml")) else {
        return String::new();
    };
    for line in text.lines() {
        let line = line.trim();
        if let Some(rest) = line.strip_prefix(key) {
            if let Some(value) = rest.trim_start().strip_prefix('=') {
                return value.trim().trim_matches('"').chars().take(256).collect();
            }
        }
    }
    String::new()
}

/// Search published packages by name/description/license
/// substring (case-insensitive). Yanked-only packages are
/// omitted; results sort by downloads then name, capped.
fn registry_search_json(
    registry: &std::path::Path,
    query: &str,
    limit: usize,
) -> Result<String, String> {
    let needle = query.to_ascii_lowercase();
    let blocked = load_blocked(registry)?;
    let downloads = load_downloads(registry).unwrap_or_default();
    let installs = load_installs(registry).unwrap_or_default();
    let owners = load_registry_owners(registry).unwrap_or_default();
    let channels = load_channels(registry).unwrap_or_default();
    let advisories = load_advisories(registry).unwrap_or_default();
    let mut results: Vec<(u64, String, String)> = Vec::new();
    let Ok(entries) = std::fs::read_dir(registry) else {
        return Ok("{\"results\":[]}\n".to_string());
    };
    for entry in entries.filter_map(|e| e.ok()) {
        let name = entry.file_name().to_string_lossy().to_string();
        if name.starts_with('.') || !valid_package_name(&name) {
            continue;
        }
        if blocked.iter().any(|b| b == &name) {
            continue;
        }
        if entry
            .path()
            .symlink_metadata()
            .map(|m| m.file_type().is_symlink())
            .unwrap_or(true)
        {
            continue;
        }
        let versions = registry_package_versions(registry, &name).unwrap_or_default();
        let yanked = yanked_versions(registry, &name).unwrap_or_default();
        let live: Vec<&String> = versions
            .iter()
            .filter(|v| !yanked.iter().any(|y| y == *v))
            .collect();
        let Some(latest) = live.last() else {
            continue;
        };
        let dir = registry.join(&name).join(latest);
        let description = manifest_field(&dir, "description");
        let license = manifest_field(&dir, "license");
        let haystack = format!("{name} {description} {license}").to_ascii_lowercase();
        if !needle.is_empty() && !haystack.contains(&needle) {
            continue;
        }
        let count = downloads.get(&name).copied().unwrap_or(0);
        let install_count = installs.get(&name).copied().unwrap_or(0);
        let owner_list: Vec<String> = owners
            .get(&name)
            .map(|r| {
                r.owners
                    .iter()
                    .map(|o| format!("\"{}\"", json_escape(o)))
                    .collect()
            })
            .unwrap_or_default();
        let channel_list: Vec<String> = channels
            .get(&name)
            .map(|map| {
                map.iter()
                    .map(|(c, v)| format!("\"{}\":\"{}\"", json_escape(c), json_escape(v)))
                    .collect()
            })
            .unwrap_or_default();
        let advisory_count = advisories.iter().filter(|a| a.package == name).count();
        let json = format!(
            "{{\"name\":\"{}\",\"latest\":\"{}\",\"versions\":{},\"description\":\"{}\",\
             \"license\":\"{}\",\"owners\":[{}],\"downloads\":{},\"installs\":{},\
             \"channels\":{{{}}},\"advisories\":{}}}",
            json_escape(&name),
            json_escape(latest),
            live.len(),
            json_escape(&description),
            json_escape(&license),
            owner_list.join(","),
            count,
            install_count,
            channel_list.join(","),
            advisory_count
        );
        results.push((count, name, json));
    }
    results.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
    // Stage-3 search capped at 500; stage-7 callers pass a
    // smaller limit, so the wider cap only widens /packages.
    results.truncate(limit.clamp(1, 500));
    Ok(format!(
        "{{\"results\":[{}]}}\n",
        results
            .iter()
            .map(|(_, _, json)| json.clone())
            .collect::<Vec<_>>()
            .join(",")
    ))
}

/// Audit-chain head (seq + hash) for external witnessing: an
/// operator publishes this anchor elsewhere, after which any
/// rewrite of history changes the head and is detectable.
pub fn registry_audit_head(registry: &std::path::Path) -> Result<String, String> {
    let entries = registry_audit_verify(registry)?;
    let path = audit_log_path(registry);
    let text = std::fs::read_to_string(&path).unwrap_or_default();
    let hash = text
        .lines()
        .last()
        .and_then(|line| parse_json(line).ok())
        .and_then(|json| json.get("hash").and_then(Json::as_str).map(str::to_string))
        .unwrap_or_default();
    Ok(format!(
        "{{\"entries\":{},\"head\":\"{}\"}}\n",
        entries.len(),
        hash
    ))
}

fn query_param(query: &str, key: &str) -> String {
    for pair in query.split('&') {
        if let Some((name, value)) = pair.split_once('=') {
            if name == key {
                let decoded = value.replace('+', " ");
                // Minimal percent decoding for search text.
                let bytes = decoded.as_bytes();
                let mut out = Vec::new();
                let mut i = 0;
                while i < bytes.len() {
                    if bytes[i] == b'%' && i + 2 < bytes.len() {
                        let hi = (bytes[i + 1] as char).to_digit(16);
                        let lo = (bytes[i + 2] as char).to_digit(16);
                        if let (Some(hi), Some(lo)) = (hi, lo) {
                            out.push((hi * 16 + lo) as u8);
                            i += 3;
                            continue;
                        }
                    }
                    out.push(bytes[i]);
                    i += 1;
                }
                return String::from_utf8_lossy(&out).to_string();
            }
        }
    }
    String::new()
}

// --- Self-service accounts (closure batch 9) ---------------------------
//
// Signup is operator opt-in (`YEV_REGISTRY_SIGNUP=1`): a
// registry that never enabled it keeps its previous posture
// exactly (operator-issued tokens only, read-only without
// them). With signup on, the whole account lifecycle is
// self-service over the same TLS transport:
//
//   POST /accounts/signup            {username,email,password}
//   POST /accounts/verify            {username,token}
//   POST /accounts/login             {username,password[,totp]}
//   POST /accounts/password-reset    {username} or {email}
//   POST /accounts/password-reset/confirm {username,token,password}
//   GET  /accounts/me                (Bearer)
//   GET  /accounts/tokens            (Bearer)
//   POST /accounts/tokens            (Bearer) {label}
//   POST /accounts/tokens/revoke     (Bearer) {id}
//   POST /accounts/password          (Bearer) {current,password}
//   POST /accounts/totp/enroll       (Bearer)
//   POST /accounts/totp/confirm      (Bearer) {code}
//   POST /accounts/totp/disable      (Bearer) {password,code}
//
// Passwords are stored as PBKDF2-HMAC-SHA256 (per-account
// salt, iteration count stored beside the hash); verification
// and reset tokens are stored only as SHA-256 hashes, expire
// (24 h / 1 h), and are single-use. The clear token is never
// returned over HTTP: it is appended to a private mail spool
// (`.registry/mail-outbox.jsonl`, mode 0600) for the
// operator's mailer to drain and deliver -- the registry
// itself sends no mail, and a hosted deployment wires its
// mail provider to that spool. Login issues an ordinary
// registry bearer token (owner = username), so publishing,
// ownership and signer pinning work unchanged. TOTP is
// RFC 6238 with HMAC-SHA-256 (authenticator apps take
// `algorithm=SHA256` from the otpauth URI). Every account
// event is audited; passwords and tokens never reach the
// audit log. OAuth / trusted publishing against an external
// identity provider is not claimed: that needs a chosen IdP.

fn sha256_bytes(data: &[u8]) -> Vec<u8> {
    sha256_digest(data).to_vec()
}

fn hmac_sha256(key: &[u8], message: &[u8]) -> Vec<u8> {
    let mut key_block = [0u8; 64];
    if key.len() > 64 {
        key_block[..32].copy_from_slice(&sha256_bytes(key));
    } else {
        key_block[..key.len()].copy_from_slice(key);
    }
    let mut inner: Vec<u8> = key_block.iter().map(|b| b ^ 0x36).collect();
    inner.extend_from_slice(message);
    let inner_hash = sha256_bytes(&inner);
    let mut outer: Vec<u8> = key_block.iter().map(|b| b ^ 0x5c).collect();
    outer.extend_from_slice(&inner_hash);
    sha256_bytes(&outer)
}

fn pbkdf2_hmac_sha256(password: &[u8], salt: &[u8], iterations: u32) -> Vec<u8> {
    let mut block = salt.to_vec();
    block.extend_from_slice(&1u32.to_be_bytes());
    let mut u = hmac_sha256(password, &block);
    let mut out = u.clone();
    for _ in 1..iterations.max(1) {
        u = hmac_sha256(password, &u);
        for (slot, byte) in out.iter_mut().zip(&u) {
            *slot ^= byte;
        }
    }
    out
}

const ACCOUNT_PBKDF2_ITERATIONS: u32 = 120_000;
const ACCOUNT_VERIFY_TTL: u64 = 24 * 3600;
const ACCOUNT_RESET_TTL: u64 = 3600;
const ACCOUNT_LOCK_THRESHOLD: u64 = 10;
const ACCOUNT_LOCK_SECONDS: u64 = 900;

#[derive(Clone, Default)]
struct RegistryAccount {
    username: String,
    email: String,
    password_salt: String,
    password_hash: String,
    password_iterations: u32,
    verified: bool,
    created: u64,
    verify_hash: String,
    verify_expires: u64,
    reset_hash: String,
    reset_expires: u64,
    totp_secret: String,
    totp_pending_secret: String,
    totp_enabled: bool,
    totp_last_counter: u64,
    failed_logins: u64,
    locked_until: u64,
}

fn load_registry_accounts(registry: &std::path::Path) -> Result<Vec<RegistryAccount>, String> {
    let path = registry_state_dir(registry).join("accounts.json");
    let Some(json) = read_state_json(&path)? else {
        return Ok(Vec::new());
    };
    let items = json
        .get("accounts")
        .and_then(Json::as_arr)
        .ok_or_else(|| format!("registry state {} has no \"accounts\" list", path.display()))?;
    let text = |item: &Json, key: &str| {
        item.get(key)
            .and_then(Json::as_str)
            .unwrap_or_default()
            .to_string()
    };
    let number = |item: &Json, key: &str| item.get(key).and_then(Json::as_u64).unwrap_or(0);
    let mut accounts = Vec::new();
    for item in items {
        let username = text(item, "username");
        if username.is_empty() {
            return Err(format!(
                "registry state {} has an account without username",
                path.display()
            ));
        }
        accounts.push(RegistryAccount {
            username,
            email: text(item, "email"),
            password_salt: text(item, "password_salt"),
            password_hash: text(item, "password_hash"),
            password_iterations: number(item, "password_iterations") as u32,
            verified: matches!(item.get("verified"), Some(Json::Bool(true))),
            created: number(item, "created"),
            verify_hash: text(item, "verify_hash"),
            verify_expires: number(item, "verify_expires"),
            reset_hash: text(item, "reset_hash"),
            reset_expires: number(item, "reset_expires"),
            totp_secret: text(item, "totp_secret"),
            totp_pending_secret: text(item, "totp_pending_secret"),
            totp_enabled: matches!(item.get("totp_enabled"), Some(Json::Bool(true))),
            totp_last_counter: number(item, "totp_last_counter"),
            failed_logins: number(item, "failed_logins"),
            locked_until: number(item, "locked_until"),
        });
    }
    Ok(accounts)
}

fn save_registry_accounts(
    registry: &std::path::Path,
    accounts: &[RegistryAccount],
) -> Result<(), String> {
    let items: Vec<String> = accounts
        .iter()
        .map(|a| {
            format!(
                "{{\"username\":\"{}\",\"email\":\"{}\",\"password_salt\":\"{}\",\
                 \"password_hash\":\"{}\",\"password_iterations\":{},\"verified\":{},\
                 \"created\":{},\"verify_hash\":\"{}\",\"verify_expires\":{},\
                 \"reset_hash\":\"{}\",\"reset_expires\":{},\"totp_secret\":\"{}\",\
                 \"totp_pending_secret\":\"{}\",\"totp_enabled\":{},\
                 \"totp_last_counter\":{},\"failed_logins\":{},\"locked_until\":{}}}",
                json_escape(&a.username),
                json_escape(&a.email),
                a.password_salt,
                a.password_hash,
                a.password_iterations,
                a.verified,
                a.created,
                a.verify_hash,
                a.verify_expires,
                a.reset_hash,
                a.reset_expires,
                a.totp_secret,
                a.totp_pending_secret,
                a.totp_enabled,
                a.totp_last_counter,
                a.failed_logins,
                a.locked_until
            )
        })
        .collect();
    let text = format!("{{\"accounts\":[{}]}}\n", items.join(","));
    // Private: password hashes, TOTP secrets and token hashes.
    atomic_write(
        &registry_state_dir(registry).join("accounts.json"),
        text.as_bytes(),
        true,
    )
}

fn account_signup_enabled() -> bool {
    std::env::var("YEV_REGISTRY_SIGNUP").is_ok_and(|v| matches!(v.trim(), "1" | "true" | "yes"))
}

fn account_password_hash(password: &str) -> Result<(String, String, u32), String> {
    let seed = generate_seed()?;
    let salt = &seed[..16];
    let hash = pbkdf2_hmac_sha256(password.as_bytes(), salt, ACCOUNT_PBKDF2_ITERATIONS);
    Ok((
        hex_encode(salt),
        hex_encode(&hash),
        ACCOUNT_PBKDF2_ITERATIONS,
    ))
}

fn account_password_ok(account: &RegistryAccount, password: &str) -> bool {
    let Some(salt) = hex_decode(&account.password_salt) else {
        return false;
    };
    let iterations = if account.password_iterations == 0 {
        ACCOUNT_PBKDF2_ITERATIONS
    } else {
        account.password_iterations
    };
    let hash = pbkdf2_hmac_sha256(password.as_bytes(), &salt, iterations);
    ct_eq(
        hex_encode(&hash).as_bytes(),
        account.password_hash.as_bytes(),
    )
}

fn account_password_policy(username: &str, password: &str) -> Result<(), String> {
    if password.chars().count() < 12 {
        return Err("password must be at least 12 characters".into());
    }
    if password.len() > 256 {
        return Err("password is too long (max 256 bytes)".into());
    }
    if password.eq_ignore_ascii_case(username) {
        return Err("password must not be the username".into());
    }
    Ok(())
}

fn account_email_ok(email: &str) -> bool {
    let Some((local, domain)) = email.split_once('@') else {
        return false;
    };
    !local.is_empty()
        && local.len() <= 64
        && domain.len() >= 3
        && domain.contains('.')
        && !domain.starts_with('.')
        && !domain.ends_with('.')
        && email.len() <= 254
        && email
            .chars()
            .all(|c| c.is_ascii_graphic() && c != '"' && c != '\\')
}

/// Append one message to the private mail spool for the
/// operator's mailer. This is the one place a clear
/// verification/reset token exists on disk; the file is
/// created mode 0600 and the token expires and is
/// single-use, so a drained spool should be truncated by
/// the mailer like any mail queue.
fn account_mail_spool(
    registry: &std::path::Path,
    kind: &str,
    account: &RegistryAccount,
    token: &str,
    expires: u64,
) -> Result<(), String> {
    let dir = registry_state_dir(registry);
    std::fs::create_dir_all(&dir).map_err(|e| format!("cannot create {}: {e}", dir.display()))?;
    let path = dir.join("mail-outbox.jsonl");
    let line = format!(
        "{{\"ts\":{},\"kind\":\"{}\",\"to\":\"{}\",\"username\":\"{}\",\
         \"token\":\"{}\",\"expires\":{}}}\n",
        unix_now(),
        json_escape(kind),
        json_escape(&account.email),
        json_escape(&account.username),
        token,
        expires
    );
    use std::io::Write;
    let mut options = std::fs::OpenOptions::new();
    options.create(true).append(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    let mut file = options
        .open(&path)
        .map_err(|e| format!("cannot open mail spool {}: {e}", path.display()))?;
    file.write_all(line.as_bytes())
        .map_err(|e| format!("cannot write mail spool {}: {e}", path.display()))?;
    file.sync_all()
        .map_err(|e| format!("cannot sync mail spool {}: {e}", path.display()))
}

fn account_error(status: u16, message: &str) -> Vec<u8> {
    registry_error_response(status, message)
}

fn account_json(status: u16, body: String) -> Vec<u8> {
    registry_json_response(status, &body, false)
}

/// Bearer-authenticate an account route. Unlike package
/// mutations this is not "disabled" when no tokens exist --
/// it simply has nobody to authenticate yet.
fn account_authenticate(
    registry: &std::path::Path,
    request: &RegistryRequest,
) -> Result<String, Vec<u8>> {
    match registry_authenticate(registry, request) {
        Ok(RegistryAuth::Owner(owner)) => Ok(owner),
        Ok(RegistryAuth::Disabled) => Err(account_error(
            401,
            "authentication required: send Authorization: Bearer <token>",
        )),
        Err((status, message)) => Err(account_error(status, &message)),
    }
}

fn base32_encode(data: &[u8]) -> String {
    const ALPHABET: &[u8] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
    let mut out = String::new();
    for chunk in data.chunks(5) {
        let mut buffer: u64 = 0;
        for &byte in chunk {
            buffer = (buffer << 8) | byte as u64;
        }
        buffer <<= 8 * (5 - chunk.len());
        let chars = (chunk.len() * 8).div_ceil(5);
        for i in 0..chars {
            let shift = 35 - 5 * i;
            out.push(ALPHABET[((buffer >> shift) & 31) as usize] as char);
        }
    }
    out
}

/// RFC 6238 TOTP with HMAC-SHA-256, 30 s step, 6 digits.
/// Accepts the neighbouring steps for clock skew; the
/// caller records the matched counter so a code cannot be
/// replayed inside its window.
fn totp_match(secret_hex: &str, code: &str, now: u64) -> Option<u64> {
    let secret = hex_decode(secret_hex)?;
    let code = code.trim();
    if code.len() != 6 || !code.chars().all(|c| c.is_ascii_digit()) {
        return None;
    }
    let counter = now / 30;
    for candidate in [counter.wrapping_sub(1), counter, counter + 1] {
        let mac = hmac_sha256(&secret, &candidate.to_be_bytes());
        let offset = (mac[31] & 0x0f) as usize;
        let value = ((mac[offset] as u32 & 0x7f) << 24)
            | ((mac[offset + 1] as u32) << 16)
            | ((mac[offset + 2] as u32) << 8)
            | mac[offset + 3] as u32;
        let expected = format!("{:06}", value % 1_000_000);
        if ct_eq(expected.as_bytes(), code.as_bytes()) {
            return Some(candidate);
        }
    }
    None
}

/// Route one /accounts/* request. Mutations run under the
/// handler write lock (POST), reads under the read lock.
fn registry_account_route(
    registry: &std::path::Path,
    request: &RegistryRequest,
    segments: &[&str],
) -> Vec<u8> {
    let action = segments.get(1).copied().unwrap_or("");
    // Fail closed on a broken audit chain before any account
    // mutation, exactly like package mutations.
    if request.method == "POST" {
        if let Err(e) = registry_audit_verify(registry) {
            return account_error(500, &format!("audit log: {e}"));
        }
    }
    let audit = |action_name: &str, owner: &str, result: &str, detail: &str| {
        audit_append(registry, action_name, "", "", owner, "", result, detail)
    };
    match (request.method.as_str(), segments) {
        ("POST", ["accounts", "signup"]) => {
            if !account_signup_enabled() {
                return account_error(
                    403,
                    "self-service signup is not enabled on this registry \
                     (operator sets YEV_REGISTRY_SIGNUP=1)",
                );
            }
            let json = match request_json(request) {
                Ok(json) => json,
                Err((status, message)) => return account_error(status, &message),
            };
            let field = |key: &str| {
                json.get(key)
                    .and_then(Json::as_str)
                    .unwrap_or_default()
                    .trim()
                    .to_string()
            };
            let username = field("username");
            let email = field("email").to_ascii_lowercase();
            let password = json
                .get("password")
                .and_then(Json::as_str)
                .unwrap_or_default()
                .to_string();
            const RESERVED: &[&str] = &[
                "admin",
                "administrator",
                "registry",
                "system",
                "local",
                "root",
                "support",
                "yev",
                "packages",
                "accounts",
                "search",
                "audit",
                "transparency",
                "advisories",
            ];
            if !valid_package_name(&username)
                || RESERVED.contains(&username.to_ascii_lowercase().as_str())
            {
                return account_error(
                    400,
                    "invalid or reserved username (letters, digits, `-`, `_`; max 64)",
                );
            }
            if !account_email_ok(&email) {
                return account_error(400, "invalid email address");
            }
            if let Err(e) = account_password_policy(&username, &password) {
                return account_error(400, &e);
            }
            let mut accounts = match load_registry_accounts(registry) {
                Ok(accounts) => accounts,
                Err(e) => return account_error(500, &e),
            };
            // A self-service name must never impersonate an
            // existing operator-token owner or package owner.
            let taken = accounts
                .iter()
                .any(|a| a.username.eq_ignore_ascii_case(&username) || a.email == email)
                || load_registry_tokens(registry)
                    .map(|tokens| tokens.iter().any(|t| t.owner == username))
                    .unwrap_or(true)
                || load_registry_owners(registry)
                    .map(|owners| {
                        owners
                            .values()
                            .any(|record| record.owners.iter().any(|o| o == &username))
                    })
                    .unwrap_or(true);
            if taken {
                let _ = audit(
                    "account-signup",
                    &username,
                    "rejected",
                    "name or email taken",
                );
                return account_error(409, "username or email is already registered");
            }
            let (salt, hash, iterations) = match account_password_hash(&password) {
                Ok(parts) => parts,
                Err(e) => return account_error(500, &e),
            };
            let token = match generate_seed() {
                Ok(seed) => format!("yev_verify_{}", hex_encode(&seed)),
                Err(e) => return account_error(500, &e),
            };
            let expires = unix_now() + ACCOUNT_VERIFY_TTL;
            let account = RegistryAccount {
                username: username.clone(),
                email,
                password_salt: salt,
                password_hash: hash,
                password_iterations: iterations,
                verified: false,
                created: unix_now(),
                verify_hash: sha256_hex(token.as_bytes()),
                verify_expires: expires,
                ..Default::default()
            };
            if let Err(e) = account_mail_spool(registry, "verify", &account, &token, expires) {
                return account_error(500, &e);
            }
            accounts.push(account);
            if let Err(e) = save_registry_accounts(registry, &accounts) {
                return account_error(500, &e);
            }
            if let Err(e) = audit("account-signup", &username, "ok", "") {
                return account_error(500, &format!("audit log: {e}"));
            }
            account_json(
                201,
                format!(
                    "{{\"username\":\"{}\",\"verified\":false,\
                     \"next\":\"POST /accounts/verify with the token sent to your email\"}}\n",
                    json_escape(&username)
                ),
            )
        }
        ("POST", ["accounts", "verify"]) => {
            let json = match request_json(request) {
                Ok(json) => json,
                Err((status, message)) => return account_error(status, &message),
            };
            let username = json
                .get("username")
                .and_then(Json::as_str)
                .unwrap_or_default()
                .trim()
                .to_string();
            let token = json
                .get("token")
                .and_then(Json::as_str)
                .unwrap_or_default()
                .trim()
                .to_string();
            let mut accounts = match load_registry_accounts(registry) {
                Ok(accounts) => accounts,
                Err(e) => return account_error(500, &e),
            };
            let now = unix_now();
            let Some(account) = accounts.iter_mut().find(|a| a.username == username) else {
                return account_error(400, "invalid or expired verification token");
            };
            if account.verified {
                return account_error(409, "account is already verified; log in");
            }
            let presented = sha256_hex(token.as_bytes());
            if account.verify_hash.is_empty()
                || account.verify_expires < now
                || !ct_eq(presented.as_bytes(), account.verify_hash.as_bytes())
            {
                let _ = audit("account-verify", &username, "rejected", "");
                return account_error(400, "invalid or expired verification token");
            }
            account.verified = true;
            account.verify_hash = String::new();
            account.verify_expires = 0;
            if let Err(e) = save_registry_accounts(registry, &accounts) {
                return account_error(500, &e);
            }
            let issued = match issue_registry_token(registry, &username, "verify") {
                Ok(token) => token,
                Err(e) => return account_error(500, &e),
            };
            if let Err(e) = audit("account-verify", &username, "ok", "") {
                return account_error(500, &format!("audit log: {e}"));
            }
            account_json(
                200,
                format!(
                    "{{\"username\":\"{}\",\"verified\":true,\"token\":\"{}\",\
                     \"token_note\":\"shown once; store it as YEV_REGISTRY_TOKEN\"}}\n",
                    json_escape(&username),
                    issued
                ),
            )
        }
        ("POST", ["accounts", "login"]) => {
            let json = match request_json(request) {
                Ok(json) => json,
                Err((status, message)) => return account_error(status, &message),
            };
            let username = json
                .get("username")
                .and_then(Json::as_str)
                .unwrap_or_default()
                .trim()
                .to_string();
            let password = json
                .get("password")
                .and_then(Json::as_str)
                .unwrap_or_default()
                .to_string();
            let totp = json
                .get("totp")
                .and_then(Json::as_str)
                .unwrap_or_default()
                .trim()
                .to_string();
            let mut accounts = match load_registry_accounts(registry) {
                Ok(accounts) => accounts,
                Err(e) => return account_error(500, &e),
            };
            let now = unix_now();
            let Some(index) = accounts.iter().position(|a| a.username == username) else {
                // Spend the same PBKDF2 work as a real check,
                // so unknown users are not obvious by timing.
                let _ = pbkdf2_hmac_sha256(
                    password.as_bytes(),
                    b"yev-registry-dummy",
                    ACCOUNT_PBKDF2_ITERATIONS,
                );
                let _ = audit("account-login", &username, "rejected", "");
                return account_error(401, "invalid username or password");
            };
            if accounts[index].locked_until > now {
                let retry = accounts[index].locked_until - now;
                return registry_rate_limited_response(
                    "account is temporarily locked after repeated failed logins",
                    retry,
                );
            }
            let password_ok =
                accounts[index].verified && account_password_ok(&accounts[index], &password);
            if !password_ok {
                accounts[index].failed_logins += 1;
                if accounts[index].failed_logins >= ACCOUNT_LOCK_THRESHOLD {
                    accounts[index].locked_until = now + ACCOUNT_LOCK_SECONDS;
                    accounts[index].failed_logins = 0;
                }
                let _ = save_registry_accounts(registry, &accounts);
                let _ = audit("account-login", &username, "rejected", "");
                return account_error(401, "invalid username or password");
            }
            if accounts[index].totp_enabled {
                let matched = totp_match(&accounts[index].totp_secret, &totp, now);
                match matched {
                    Some(counter) if counter > accounts[index].totp_last_counter => {
                        accounts[index].totp_last_counter = counter;
                    }
                    _ => {
                        accounts[index].failed_logins += 1;
                        if accounts[index].failed_logins >= ACCOUNT_LOCK_THRESHOLD {
                            accounts[index].locked_until = now + ACCOUNT_LOCK_SECONDS;
                            accounts[index].failed_logins = 0;
                        }
                        let _ = save_registry_accounts(registry, &accounts);
                        let _ = audit("account-login", &username, "rejected", "totp");
                        return account_error(
                            401,
                            if totp.is_empty() {
                                "totp code required"
                            } else {
                                "invalid totp code"
                            },
                        );
                    }
                }
            }
            accounts[index].failed_logins = 0;
            accounts[index].locked_until = 0;
            if let Err(e) = save_registry_accounts(registry, &accounts) {
                return account_error(500, &e);
            }
            let issued = match issue_registry_token(registry, &username, "login") {
                Ok(token) => token,
                Err(e) => return account_error(500, &e),
            };
            if let Err(e) = audit("account-login", &username, "ok", "") {
                return account_error(500, &format!("audit log: {e}"));
            }
            account_json(
                200,
                format!(
                    "{{\"username\":\"{}\",\"token\":\"{}\",\
                     \"token_note\":\"shown once; store it as YEV_REGISTRY_TOKEN\"}}\n",
                    json_escape(&username),
                    issued
                ),
            )
        }
        ("POST", ["accounts", "password-reset"]) => {
            let json = match request_json(request) {
                Ok(json) => json,
                Err((status, message)) => return account_error(status, &message),
            };
            let username = json
                .get("username")
                .and_then(Json::as_str)
                .unwrap_or_default()
                .trim()
                .to_string();
            let email = json
                .get("email")
                .and_then(Json::as_str)
                .unwrap_or_default()
                .trim()
                .to_ascii_lowercase();
            let mut accounts = match load_registry_accounts(registry) {
                Ok(accounts) => accounts,
                Err(e) => return account_error(500, &e),
            };
            // Always the same answer, account or not: this
            // route must not enumerate registered names.
            if let Some(account) = accounts.iter_mut().find(|a| {
                a.verified
                    && ((!username.is_empty() && a.username == username)
                        || (!email.is_empty() && a.email == email))
            }) {
                if let Ok(seed) = generate_seed() {
                    let token = format!("yev_reset_{}", hex_encode(&seed));
                    let expires = unix_now() + ACCOUNT_RESET_TTL;
                    account.reset_hash = sha256_hex(token.as_bytes());
                    account.reset_expires = expires;
                    let snapshot = account.clone();
                    if account_mail_spool(registry, "password-reset", &snapshot, &token, expires)
                        .is_ok()
                    {
                        let _ = save_registry_accounts(registry, &accounts);
                        let _ = audit(
                            "account-password-reset",
                            &snapshot.username,
                            "ok",
                            "requested",
                        );
                    }
                }
            }
            account_json(
                202,
                "{\"status\":\"if the account exists, a reset token was sent to its email\"}\n"
                    .to_string(),
            )
        }
        ("POST", ["accounts", "password-reset", "confirm"]) => {
            let json = match request_json(request) {
                Ok(json) => json,
                Err((status, message)) => return account_error(status, &message),
            };
            let username = json
                .get("username")
                .and_then(Json::as_str)
                .unwrap_or_default()
                .trim()
                .to_string();
            let token = json
                .get("token")
                .and_then(Json::as_str)
                .unwrap_or_default()
                .trim()
                .to_string();
            let password = json
                .get("password")
                .and_then(Json::as_str)
                .unwrap_or_default()
                .to_string();
            if let Err(e) = account_password_policy(&username, &password) {
                return account_error(400, &e);
            }
            let mut accounts = match load_registry_accounts(registry) {
                Ok(accounts) => accounts,
                Err(e) => return account_error(500, &e),
            };
            let now = unix_now();
            let Some(account) = accounts.iter_mut().find(|a| a.username == username) else {
                return account_error(400, "invalid or expired reset token");
            };
            let presented = sha256_hex(token.as_bytes());
            if account.reset_hash.is_empty()
                || account.reset_expires < now
                || !ct_eq(presented.as_bytes(), account.reset_hash.as_bytes())
            {
                let _ = audit("account-password-reset", &username, "rejected", "confirm");
                return account_error(400, "invalid or expired reset token");
            }
            let (salt, hash, iterations) = match account_password_hash(&password) {
                Ok(parts) => parts,
                Err(e) => return account_error(500, &e),
            };
            account.password_salt = salt;
            account.password_hash = hash;
            account.password_iterations = iterations;
            account.reset_hash = String::new();
            account.reset_expires = 0;
            account.failed_logins = 0;
            account.locked_until = 0;
            if let Err(e) = save_registry_accounts(registry, &accounts) {
                return account_error(500, &e);
            }
            // A reset revokes every outstanding token: whoever
            // held one may be why the reset was needed.
            let _ = registry_token_revoke(registry, &username, None);
            if let Err(e) = audit("account-password-reset", &username, "ok", "confirmed") {
                return account_error(500, &format!("audit log: {e}"));
            }
            account_json(
                200,
                "{\"status\":\"password reset; all previous tokens revoked, log in again\"}\n"
                    .to_string(),
            )
        }
        ("GET", ["accounts", "me"]) => {
            let owner = match account_authenticate(registry, request) {
                Ok(owner) => owner,
                Err(response) => return response,
            };
            let accounts = load_registry_accounts(registry).unwrap_or_default();
            match accounts.iter().find(|a| a.username == owner) {
                Some(account) => account_json(
                    200,
                    format!(
                        "{{\"username\":\"{}\",\"email\":\"{}\",\"verified\":{},\
                         \"created\":{},\"totp_enabled\":{},\"account\":\"self-service\"}}\n",
                        json_escape(&account.username),
                        json_escape(&account.email),
                        account.verified,
                        account.created,
                        account.totp_enabled
                    ),
                ),
                // Operator-issued token: a valid owner with no
                // self-service account behind it.
                None => account_json(
                    200,
                    format!(
                        "{{\"username\":\"{}\",\"account\":\"operator-issued\"}}\n",
                        json_escape(&owner)
                    ),
                ),
            }
        }
        ("GET", ["accounts", "tokens"]) => {
            let owner = match account_authenticate(registry, request) {
                Ok(owner) => owner,
                Err(response) => return response,
            };
            match load_registry_tokens(registry) {
                Ok(tokens) => {
                    let items: Vec<String> = tokens
                        .iter()
                        .filter(|t| t.owner == owner)
                        .map(|t| {
                            format!(
                                "{{\"id\":\"{}\",\"label\":\"{}\",\"created\":{},\
                                 \"revoked\":{}}}",
                                t.id(),
                                json_escape(&t.label),
                                t.created,
                                t.revoked
                            )
                        })
                        .collect();
                    account_json(200, format!("{{\"tokens\":[{}]}}\n", items.join(",")))
                }
                Err(e) => account_error(500, &e),
            }
        }
        ("POST", ["accounts", "tokens"]) => {
            let owner = match account_authenticate(registry, request) {
                Ok(owner) => owner,
                Err(response) => return response,
            };
            let label = request_json(request)
                .ok()
                .and_then(|json| {
                    json.get("label")
                        .and_then(Json::as_str)
                        .map(|s| s.trim().chars().take(64).collect::<String>())
                })
                .unwrap_or_default();
            match issue_registry_token(registry, &owner, &label) {
                Ok(issued) => {
                    if let Err(e) = audit("account-token", &owner, "ok", &label) {
                        return account_error(500, &format!("audit log: {e}"));
                    }
                    account_json(
                        201,
                        format!(
                            "{{\"token\":\"{issued}\",\"label\":\"{}\",\
                             \"token_note\":\"shown once\"}}\n",
                            json_escape(&label)
                        ),
                    )
                }
                Err(e) => account_error(500, &e),
            }
        }
        ("POST", ["accounts", "tokens", "revoke"]) => {
            let owner = match account_authenticate(registry, request) {
                Ok(owner) => owner,
                Err(response) => return response,
            };
            let id = match request_json(request).ok().and_then(|json| {
                json.get("id")
                    .and_then(Json::as_str)
                    .map(|s| s.trim().to_string())
            }) {
                Some(id) if id.len() >= 8 => id,
                _ => {
                    return account_error(
                        400,
                        "JSON body needs a token \"id\" (see GET /accounts/tokens)",
                    )
                }
            };
            // Owner-scoped: the shared revoke only ever
            // touches this owner's tokens.
            match registry_token_revoke(registry, &owner, Some(&id)) {
                Ok(0) => account_error(404, "no active token with that id for this account"),
                Ok(count) => {
                    let _ = audit("account-token-revoke", &owner, "ok", &id);
                    account_json(200, format!("{{\"revoked\":{count}}}\n"))
                }
                Err(e) => account_error(500, &e),
            }
        }
        ("POST", ["accounts", "password"]) => {
            let owner = match account_authenticate(registry, request) {
                Ok(owner) => owner,
                Err(response) => return response,
            };
            let json = match request_json(request) {
                Ok(json) => json,
                Err((status, message)) => return account_error(status, &message),
            };
            let current = json
                .get("current")
                .and_then(Json::as_str)
                .unwrap_or_default()
                .to_string();
            let password = json
                .get("password")
                .and_then(Json::as_str)
                .unwrap_or_default()
                .to_string();
            if let Err(e) = account_password_policy(&owner, &password) {
                return account_error(400, &e);
            }
            let mut accounts = match load_registry_accounts(registry) {
                Ok(accounts) => accounts,
                Err(e) => return account_error(500, &e),
            };
            let Some(account) = accounts.iter_mut().find(|a| a.username == owner) else {
                return account_error(403, "operator-issued tokens have no account password");
            };
            if !account_password_ok(account, &current) {
                let _ = audit("account-password", &owner, "rejected", "");
                return account_error(401, "current password is incorrect");
            }
            let (salt, hash, iterations) = match account_password_hash(&password) {
                Ok(parts) => parts,
                Err(e) => return account_error(500, &e),
            };
            account.password_salt = salt;
            account.password_hash = hash;
            account.password_iterations = iterations;
            if let Err(e) = save_registry_accounts(registry, &accounts) {
                return account_error(500, &e);
            }
            let _ = registry_token_revoke(registry, &owner, None);
            let issued = match issue_registry_token(registry, &owner, "password-change") {
                Ok(token) => token,
                Err(e) => return account_error(500, &e),
            };
            if let Err(e) = audit("account-password", &owner, "ok", "") {
                return account_error(500, &format!("audit log: {e}"));
            }
            account_json(
                200,
                format!(
                    "{{\"status\":\"password changed; previous tokens revoked\",\
                     \"token\":\"{issued}\"}}\n"
                ),
            )
        }
        ("POST", ["accounts", "totp", "enroll"]) => {
            let owner = match account_authenticate(registry, request) {
                Ok(owner) => owner,
                Err(response) => return response,
            };
            let mut accounts = match load_registry_accounts(registry) {
                Ok(accounts) => accounts,
                Err(e) => return account_error(500, &e),
            };
            let Some(account) = accounts.iter_mut().find(|a| a.username == owner) else {
                return account_error(403, "operator-issued tokens have no account");
            };
            if account.totp_enabled {
                return account_error(409, "totp is already enabled; disable it first");
            }
            let seed = match generate_seed() {
                Ok(seed) => seed,
                Err(e) => return account_error(500, &e),
            };
            account.totp_pending_secret = hex_encode(&seed[..20]);
            let secret_base32 = base32_encode(&seed[..20]);
            if let Err(e) = save_registry_accounts(registry, &accounts) {
                return account_error(500, &e);
            }
            let _ = audit("account-totp", &owner, "ok", "enroll");
            account_json(
                200,
                format!(
                    "{{\"secret\":\"{secret_base32}\",\
                     \"otpauth\":\"otpauth://totp/YEV%20Registry:{}?secret={secret_base32}\
                     &issuer=YEV%20Registry&algorithm=SHA256&digits=6&period=30\",\
                     \"next\":\"POST /accounts/totp/confirm with a code from your authenticator\"}}\n",
                    json_escape(&owner)
                ),
            )
        }
        ("POST", ["accounts", "totp", "confirm"]) => {
            let owner = match account_authenticate(registry, request) {
                Ok(owner) => owner,
                Err(response) => return response,
            };
            let code = request_json(request)
                .ok()
                .and_then(|json| {
                    json.get("code")
                        .and_then(Json::as_str)
                        .map(|s| s.trim().to_string())
                })
                .unwrap_or_default();
            let mut accounts = match load_registry_accounts(registry) {
                Ok(accounts) => accounts,
                Err(e) => return account_error(500, &e),
            };
            let Some(account) = accounts.iter_mut().find(|a| a.username == owner) else {
                return account_error(403, "operator-issued tokens have no account");
            };
            if account.totp_pending_secret.is_empty() {
                return account_error(409, "no totp enrollment in progress");
            }
            match totp_match(&account.totp_pending_secret, &code, unix_now()) {
                Some(counter) => {
                    account.totp_secret = std::mem::take(&mut account.totp_pending_secret);
                    account.totp_enabled = true;
                    account.totp_last_counter = counter;
                    if let Err(e) = save_registry_accounts(registry, &accounts) {
                        return account_error(500, &e);
                    }
                    let _ = audit("account-totp", &owner, "ok", "enabled");
                    account_json(200, "{\"totp_enabled\":true}\n".to_string())
                }
                None => account_error(401, "invalid totp code"),
            }
        }
        ("POST", ["accounts", "totp", "disable"]) => {
            let owner = match account_authenticate(registry, request) {
                Ok(owner) => owner,
                Err(response) => return response,
            };
            let json = match request_json(request) {
                Ok(json) => json,
                Err((status, message)) => return account_error(status, &message),
            };
            let password = json
                .get("password")
                .and_then(Json::as_str)
                .unwrap_or_default()
                .to_string();
            let code = json
                .get("code")
                .and_then(Json::as_str)
                .unwrap_or_default()
                .trim()
                .to_string();
            let mut accounts = match load_registry_accounts(registry) {
                Ok(accounts) => accounts,
                Err(e) => return account_error(500, &e),
            };
            let Some(account) = accounts.iter_mut().find(|a| a.username == owner) else {
                return account_error(403, "operator-issued tokens have no account");
            };
            if !account.totp_enabled {
                return account_error(409, "totp is not enabled");
            }
            if !account_password_ok(account, &password)
                || totp_match(&account.totp_secret, &code, unix_now()).is_none()
            {
                let _ = audit("account-totp", &owner, "rejected", "disable");
                return account_error(401, "password or totp code is incorrect");
            }
            account.totp_enabled = false;
            account.totp_secret = String::new();
            account.totp_pending_secret = String::new();
            if let Err(e) = save_registry_accounts(registry, &accounts) {
                return account_error(500, &e);
            }
            let _ = audit("account-totp", &owner, "ok", "disabled");
            account_json(200, "{\"totp_enabled\":false}\n".to_string())
        }
        _ => {
            let _ = action;
            account_error(404, "unknown account route")
        }
    }
}

// --- Transparency witnessing (closure batch 9) -------------------------
//
// The audit chain was tamper-evident locally and its head
// could be anchored by hand (`GET /audit/head`). Now the
// registry publishes a signed checkpoint over a Merkle tree
// (RFC 6962 hashing: leaf SHA-256(0x00 || entry-hash), node
// SHA-256(0x01 || left || right), largest-power-of-two
// split) of the audit entry hashes, inclusion proofs for
// any entry, and accepts cosignatures from independent
// witnesses:
//
//   GET  /transparency/checkpoint   signed tree head + cosigs
//   GET  /transparency/proof/{seq}  inclusion proof (1-based)
//   GET  /transparency/log?offset=&limit=
//   GET  /transparency/witnesses
//   POST /transparency/witness      {entries,head,root,ts,
//                                    witness,name,signature}
//
// The checkpoint signing key is operator-created
// (`yevc registry witness-init <dir>` writes
// `.registry/checkpoint.key`, mode 0600, refusing to
// overwrite; or YEV_REGISTRY_CHECKPOINT_KEY_FILE points at a
// `yevc keygen` file). Without a key the checkpoint is
// served unsigned and says so. A witness runs
// `yevc registry witness https://… --key witness.yevkey`:
// it fetches the checkpoint, verifies the registry
// signature when present, signs the same canonical message
// with its own key, and posts the cosignature; the registry
// verifies it against the recomputed tree for that entry
// count (a cosignature for a forked or future head is
// refused) and serves it beside the checkpoint. Running
// independent witnesses and comparing checkpoints over time
// is deployment; the protocol and verification are here.

fn registry_audit_hashes(registry: &std::path::Path) -> Result<Vec<String>, String> {
    registry_audit_verify(registry)?;
    let path = audit_log_path(registry);
    let text = match std::fs::read_to_string(&path) {
        Ok(text) => text,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(Vec::new()),
        Err(e) => return Err(format!("cannot read {}: {e}", path.display())),
    };
    let mut hashes = Vec::new();
    for line in text.lines().filter(|line| !line.trim().is_empty()) {
        let json = parse_json(line).map_err(|e| format!("audit log is corrupt: {e}"))?;
        let hash = json
            .get("hash")
            .and_then(Json::as_str)
            .unwrap_or_default()
            .to_string();
        hashes.push(hash);
    }
    Ok(hashes)
}

fn merkle_leaf_hash(entry_hash: &str) -> String {
    let mut data = vec![0u8];
    data.extend_from_slice(&hex_decode(entry_hash).unwrap_or_default());
    sha256_hex(&data)
}

fn merkle_node_hash(left: &str, right: &str) -> String {
    let mut data = vec![1u8];
    data.extend_from_slice(&hex_decode(left).unwrap_or_default());
    data.extend_from_slice(&hex_decode(right).unwrap_or_default());
    sha256_hex(&data)
}

fn merkle_root_of(hashes: &[String]) -> String {
    match hashes.len() {
        0 => sha256_hex(b""),
        1 => merkle_leaf_hash(&hashes[0]),
        n => {
            let split = (usize::BITS - (n - 1).leading_zeros() - 1) as usize;
            let k = 1usize << split;
            merkle_node_hash(&merkle_root_of(&hashes[..k]), &merkle_root_of(&hashes[k..]))
        }
    }
}

/// Inclusion proof steps, leaf to root: each step is
/// (sibling hash, sibling_is_left). Folding the leaf hash
/// through the steps in order yields the root.
fn merkle_proof_of(hashes: &[String], index: usize) -> Vec<(String, bool)> {
    if hashes.len() <= 1 {
        return Vec::new();
    }
    let n = hashes.len();
    let split = (usize::BITS - (n - 1).leading_zeros() - 1) as usize;
    let k = 1usize << split;
    if index < k {
        let mut proof = merkle_proof_of(&hashes[..k], index);
        proof.push((merkle_root_of(&hashes[k..]), false));
        proof
    } else {
        let mut proof = merkle_proof_of(&hashes[k..], index - k);
        proof.push((merkle_root_of(&hashes[..k]), true));
        proof
    }
}

/// The exact bytes a checkpoint signature (registry or
/// witness) covers.
pub fn registry_checkpoint_message(entries: u64, head: &str, root: &str, ts: u64) -> String {
    format!("yev-registry-checkpoint v1\nentries={entries}\nhead={head}\nroot={root}\nts={ts}\n")
}

fn checkpoint_seed(registry: &std::path::Path) -> Result<Option<[u8; 32]>, String> {
    if let Ok(path) = std::env::var("YEV_REGISTRY_CHECKPOINT_KEY_FILE") {
        if !path.is_empty() {
            return load_signing_seed(std::path::Path::new(&path)).map(Some);
        }
    }
    let path = registry_state_dir(registry).join("checkpoint.key");
    if path.is_file() {
        return load_signing_seed(&path).map(Some);
    }
    Ok(None)
}

/// Create the checkpoint signing key (`yevc registry
/// witness-init`); returns the public key hex. Refuses to
/// overwrite an existing key -- rotating it is a deliberate
/// operator act with a new key announced to witnesses.
pub fn registry_witness_init(registry: &std::path::Path) -> Result<String, String> {
    registry_audit_verify(registry)?;
    let path = registry_state_dir(registry).join("checkpoint.key");
    if path.exists() {
        return Err(format!(
            "checkpoint key {} already exists; refusing to overwrite it",
            path.display()
        ));
    }
    let seed = generate_seed()?;
    let text = format!(
        "# YEV registry checkpoint signing seed -- keep secret\n{}\n",
        hex_encode(&seed)
    );
    atomic_write(&path, text.as_bytes(), true)?;
    let public = hex_encode(&ed25519_public_key(&seed));
    audit_append(
        registry,
        "witness-init",
        "",
        "",
        "local",
        &key_fingerprint(&public),
        "ok",
        "",
    )?;
    Ok(public)
}

#[derive(Clone)]
struct WitnessCosignature {
    entries: u64,
    head: String,
    root: String,
    ts: u64,
    witness: String,
    name: String,
    signature: String,
}

fn load_witness_cosignatures(
    registry: &std::path::Path,
) -> Result<Vec<WitnessCosignature>, String> {
    let path = registry_state_dir(registry).join("witnesses.json");
    let Some(json) = read_state_json(&path)? else {
        return Ok(Vec::new());
    };
    let items = json
        .get("witnesses")
        .and_then(Json::as_arr)
        .ok_or_else(|| {
            format!(
                "registry state {} has no \"witnesses\" list",
                path.display()
            )
        })?;
    let text = |item: &Json, key: &str| {
        item.get(key)
            .and_then(Json::as_str)
            .unwrap_or_default()
            .to_string()
    };
    Ok(items
        .iter()
        .map(|item| WitnessCosignature {
            entries: item.get("entries").and_then(Json::as_u64).unwrap_or(0),
            head: text(item, "head"),
            root: text(item, "root"),
            ts: item.get("ts").and_then(Json::as_u64).unwrap_or(0),
            witness: text(item, "witness"),
            name: text(item, "name"),
            signature: text(item, "signature"),
        })
        .collect())
}

fn save_witness_cosignatures(
    registry: &std::path::Path,
    cosignatures: &[WitnessCosignature],
) -> Result<(), String> {
    let items: Vec<String> = cosignatures
        .iter()
        .map(|c| {
            format!(
                "{{\"entries\":{},\"head\":\"{}\",\"root\":\"{}\",\"ts\":{},\
                 \"witness\":\"{}\",\"name\":\"{}\",\"signature\":\"{}\"}}",
                c.entries,
                c.head,
                c.root,
                c.ts,
                c.witness,
                json_escape(&c.name),
                c.signature
            )
        })
        .collect();
    let text = format!("{{\"witnesses\":[{}]}}\n", items.join(","));
    atomic_write(
        &registry_state_dir(registry).join("witnesses.json"),
        text.as_bytes(),
        false,
    )
}

fn cosignature_json(c: &WitnessCosignature) -> String {
    format!(
        "{{\"entries\":{},\"head\":\"{}\",\"root\":\"{}\",\"ts\":{},\
         \"witness\":\"{}\",\"name\":\"{}\",\"signature\":\"{}\"}}",
        c.entries,
        c.head,
        c.root,
        c.ts,
        c.witness,
        json_escape(&c.name),
        c.signature
    )
}

/// Signed checkpoint JSON for the current audit tree, with
/// the cosignatures that match this exact head.
pub fn registry_checkpoint_json(registry: &std::path::Path) -> Result<String, String> {
    let hashes = registry_audit_hashes(registry)?;
    let entries = hashes.len() as u64;
    let head = hashes.last().cloned().unwrap_or_else(|| "0".repeat(64));
    let root = merkle_root_of(&hashes);
    let ts = unix_now();
    let cosignatures: Vec<String> = load_witness_cosignatures(registry)
        .unwrap_or_default()
        .iter()
        .filter(|c| c.entries == entries && c.root == root && c.head == head)
        .map(cosignature_json)
        .collect();
    match checkpoint_seed(registry)? {
        Some(seed) => {
            let message = registry_checkpoint_message(entries, &head, &root, ts);
            Ok(format!(
                "{{\"entries\":{entries},\"head\":\"{head}\",\"root\":\"{root}\",\
                 \"ts\":{ts},\"signed\":true,\"signer\":\"{}\",\"signature\":\"{}\",\
                 \"cosignatures\":[{}]}}\n",
                hex_encode(&ed25519_public_key(&seed)),
                hex_encode(&ed25519_sign(&seed, message.as_bytes())),
                cosignatures.join(",")
            ))
        }
        None => Ok(format!(
            "{{\"entries\":{entries},\"head\":\"{head}\",\"root\":\"{root}\",\
             \"ts\":{ts},\"signed\":false,\"cosignatures\":[{}],\
             \"note\":\"operator has not created a checkpoint key \
             (yevc registry witness-init)\"}}\n",
            cosignatures.join(",")
        )),
    }
}

fn registry_transparency_route(
    registry: &std::path::Path,
    request: &RegistryRequest,
    segments: &[&str],
) -> Vec<u8> {
    let head_only = request.method == "HEAD";
    match (request.method.as_str(), segments) {
        ("GET" | "HEAD", ["transparency", "checkpoint"]) => {
            match registry_checkpoint_json(registry) {
                Ok(body) => registry_json_response(200, &body, head_only),
                Err(e) => registry_error_response(500, &e),
            }
        }
        ("GET" | "HEAD", ["transparency", "log"]) => {
            let offset: usize = query_param(&request.query, "offset").parse().unwrap_or(0);
            let limit: usize = query_param(&request.query, "limit")
                .parse()
                .unwrap_or(100)
                .min(1000);
            match registry_audit_hashes(registry) {
                Ok(hashes) => {
                    let items: Vec<String> = hashes
                        .iter()
                        .enumerate()
                        .skip(offset)
                        .take(limit)
                        .map(|(i, hash)| format!("{{\"seq\":{},\"hash\":\"{hash}\"}}", i + 1))
                        .collect();
                    registry_json_response(
                        200,
                        &format!(
                            "{{\"entries\":{},\"offset\":{offset},\"log\":[{}]}}\n",
                            hashes.len(),
                            items.join(",")
                        ),
                        head_only,
                    )
                }
                Err(e) => registry_error_response(500, &format!("audit log: {e}")),
            }
        }
        ("GET" | "HEAD", ["transparency", "proof", seq]) => {
            let Ok(seq) = seq.parse::<usize>() else {
                return registry_error_response(404, "no such audit entry");
            };
            match registry_audit_hashes(registry) {
                Ok(hashes) => {
                    if seq == 0 || seq > hashes.len() {
                        return registry_error_response(404, "no such audit entry");
                    }
                    let steps: Vec<String> = merkle_proof_of(&hashes, seq - 1)
                        .iter()
                        .map(|(hash, sibling_is_left)| {
                            format!(
                                "{{\"hash\":\"{hash}\",\"side\":\"{}\"}}",
                                if *sibling_is_left { "left" } else { "right" }
                            )
                        })
                        .collect();
                    registry_json_response(
                        200,
                        &format!(
                            "{{\"seq\":{seq},\"entries\":{},\"entry_hash\":\"{}\",\
                             \"leaf_hash\":\"{}\",\"root\":\"{}\",\"proof\":[{}]}}\n",
                            hashes.len(),
                            hashes[seq - 1],
                            merkle_leaf_hash(&hashes[seq - 1]),
                            merkle_root_of(&hashes),
                            steps.join(",")
                        ),
                        head_only,
                    )
                }
                Err(e) => registry_error_response(500, &format!("audit log: {e}")),
            }
        }
        ("GET" | "HEAD", ["transparency", "witnesses"]) => {
            match load_witness_cosignatures(registry) {
                Ok(cosignatures) => {
                    let items: Vec<String> = cosignatures.iter().map(cosignature_json).collect();
                    registry_json_response(
                        200,
                        &format!("{{\"witnesses\":[{}]}}\n", items.join(",")),
                        head_only,
                    )
                }
                Err(e) => registry_error_response(500, &e),
            }
        }
        ("POST", ["transparency", "witness"]) => {
            if let Err(e) = registry_audit_verify(registry) {
                return registry_error_response(500, &format!("audit log: {e}"));
            }
            let json = match request_json(request) {
                Ok(json) => json,
                Err((status, message)) => return registry_error_response(status, &message),
            };
            let text = |key: &str| {
                json.get(key)
                    .and_then(Json::as_str)
                    .unwrap_or_default()
                    .trim()
                    .to_ascii_lowercase()
            };
            let entries = json
                .get("entries")
                .and_then(Json::as_u64)
                .unwrap_or(u64::MAX);
            let head = text("head");
            let root = text("root");
            let ts = json.get("ts").and_then(Json::as_u64).unwrap_or(0);
            let witness = text("witness");
            let name: String = json
                .get("name")
                .and_then(Json::as_str)
                .unwrap_or_default()
                .trim()
                .chars()
                .take(64)
                .collect();
            let signature = text("signature");
            let hashes = match registry_audit_hashes(registry) {
                Ok(hashes) => hashes,
                Err(e) => return registry_error_response(500, &format!("audit log: {e}")),
            };
            if entries as usize > hashes.len() {
                return registry_error_response(
                    422,
                    "cosigned checkpoint is ahead of this registry's audit log",
                );
            }
            let prefix = &hashes[..entries as usize];
            let expected_head = prefix.last().cloned().unwrap_or_else(|| "0".repeat(64));
            let expected_root = merkle_root_of(prefix);
            if head != expected_head || root != expected_root {
                return registry_error_response(
                    422,
                    "cosigned head/root do not match this registry's audit log \
                     (possible fork)",
                );
            }
            let (Some(public), Some(sig)) = (hex32(&witness), hex64(&signature)) else {
                return registry_error_response(
                    400,
                    "witness must be an Ed25519 public key hex and signature a signature hex",
                );
            };
            let message = registry_checkpoint_message(entries, &head, &root, ts);
            if !ed25519_verify(&public, message.as_bytes(), &sig) {
                return registry_error_response(422, "witness signature does not verify");
            }
            let mut cosignatures = match load_witness_cosignatures(registry) {
                Ok(cosignatures) => cosignatures,
                Err(e) => return registry_error_response(500, &e),
            };
            let already = cosignatures
                .iter()
                .any(|c| c.entries == entries && c.root == root && c.witness == witness);
            if !already {
                if cosignatures.len() >= 1000 {
                    return registry_error_response(413, "witness cosignature store is full");
                }
                cosignatures.push(WitnessCosignature {
                    entries,
                    head,
                    root,
                    ts,
                    witness: witness.clone(),
                    name: name.clone(),
                    signature,
                });
                if let Err(e) = save_witness_cosignatures(registry, &cosignatures) {
                    return registry_error_response(500, &e);
                }
            }
            // Deliberately not audited: appending to the log
            // would move the very head being witnessed. The
            // stored cosignature is the record.
            registry_json_response(
                if already { 200 } else { 201 },
                &format!("{{\"witnessed\":true,\"entries\":{entries},\"duplicate\":{already}}}\n"),
                false,
            )
        }
        _ => registry_error_response(404, "unknown transparency route"),
    }
}

// --- Per-IP rate limit (closure batch 9) -------------------------------
//
// `YEV_REGISTRY_RATE_LIMIT_PER_IP_PER_MIN` requests per
// rolling minute per client IP, across all routes (0 or
// unset = off, except the account routes, which default to
// 30/min/IP so signup/login cannot be flooded on a registry
// that enabled accounts but set no limit; setting the
// variable to 0 disables even that). The client IP is the
// transport peer, injected by the TLS helper as
// `x-yev-internal-peer` after stripping any client-supplied
// copy -- it is never taken from a client header, except
// `X-Forwarded-For` when the operator explicitly trusts
// their reverse proxy (`YEV_REGISTRY_TRUST_PROXY=1`).
// Buckets are keyed by a hash of the IP and pruned, so the
// state file does not become a visitor log or grow without
// bound. This composes with the global and per-credential
// limits: all configured limits apply.

fn registry_peer_ip(request: &RegistryRequest) -> String {
    let trust_proxy = std::env::var("YEV_REGISTRY_TRUST_PROXY")
        .is_ok_and(|v| matches!(v.trim(), "1" | "true" | "yes"));
    if trust_proxy {
        if let Some(forwarded) = request.header("x-forwarded-for") {
            let first = forwarded.split(',').next().unwrap_or("").trim();
            if let Ok(ip) = first.parse::<std::net::IpAddr>() {
                return ip.to_string();
            }
        }
    }
    match request
        .header("x-yev-internal-peer")
        .and_then(|value| value.trim().parse::<std::net::IpAddr>().ok())
    {
        Some(ip) => ip.to_string(),
        None => "unknown".to_string(),
    }
}

/// Ok when the request may proceed; Err(retry_after_seconds)
/// when this IP is over its limit.
fn registry_ip_rate_check(
    registry: &std::path::Path,
    request: &RegistryRequest,
    account_route: bool,
) -> Result<(), u64> {
    let configured = std::env::var("YEV_REGISTRY_RATE_LIMIT_PER_IP_PER_MIN")
        .ok()
        .and_then(|v| v.trim().parse::<usize>().ok());
    let limit = match configured {
        Some(limit) => limit,
        None if account_route => 30,
        None => 0,
    };
    if limit == 0 {
        return Ok(());
    }
    let _guard = REGISTRY_COUNTER_LOCK
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    let key = sha256_hex(registry_peer_ip(request).as_bytes())[..32].to_string();
    let path = registry_state_dir(registry).join("rate-ip.json");
    let mut buckets: std::collections::BTreeMap<String, Vec<u64>> = Default::default();
    if let Ok(Some(json)) = read_state_json(&path) {
        if let Some(Json::Obj(pairs)) = json.get("buckets") {
            for (name, value) in pairs {
                if let Some(items) = value.as_arr() {
                    buckets.insert(
                        name.clone(),
                        items.iter().filter_map(|v| v.as_u64()).collect(),
                    );
                }
            }
        }
    }
    let now = unix_now();
    for times in buckets.values_mut() {
        times.retain(|ts| now.saturating_sub(*ts) < 60);
    }
    buckets.retain(|_, times| !times.is_empty());
    // Bound the state: a flood of distinct IPs evicts the
    // stalest buckets instead of growing the file forever.
    while buckets.len() >= 8192 && !buckets.contains_key(&key) {
        let stalest = buckets
            .iter()
            .min_by_key(|(_, times)| *times.last().unwrap_or(&0))
            .map(|(name, _)| name.clone());
        match stalest {
            Some(name) => {
                buckets.remove(&name);
            }
            None => break,
        }
    }
    let bucket = buckets.entry(key).or_default();
    if bucket.len() >= limit {
        let oldest = *bucket.first().unwrap_or(&now);
        return Err((60u64.saturating_sub(now.saturating_sub(oldest))).max(1));
    }
    bucket.push(now);
    let items: Vec<String> = buckets
        .iter()
        .filter(|(_, times)| !times.is_empty())
        .map(|(name, times)| {
            format!(
                "\"{}\":[{}]",
                json_escape(name),
                times
                    .iter()
                    .map(|t| t.to_string())
                    .collect::<Vec<_>>()
                    .join(",")
            )
        })
        .collect();
    let text = format!("{{\"buckets\":{{{}}}}}\n", items.join(","));
    let _ = atomic_write(&path, text.as_bytes(), true);
    Ok(())
}

// --- Request router ---------------------------------------------------------

/// Decide the response to one raw HTTP request against a
/// registry directory. Pure with respect to the network: the
/// TLS helper frames requests, this function owns policy.
/// Mutating routes are audited (success and rejection); reads
/// are not.
/// Shared mutating-route policy: authenticate, fail closed on
/// a broken audit chain, run the handler, audit success and
/// rejection alike. (Publish/yank keep their original inline
/// form; stage-7 routes use this.)
fn registry_mutation<F>(
    registry: &std::path::Path,
    request: &RegistryRequest,
    name: &str,
    version: &str,
    action: &str,
    handler: F,
) -> Vec<u8>
where
    F: FnOnce(&std::path::Path, &str) -> (u16, String),
{
    if request.method != "POST" {
        return registry_error_response(405, "method not allowed (POST)");
    }
    if !valid_package_name(name) || (!version.is_empty() && !valid_version(version)) {
        return registry_error_response(400, "invalid package name or version");
    }
    let owner = match registry_authenticate(registry, request) {
        Ok(RegistryAuth::Owner(owner)) => owner,
        Ok(RegistryAuth::Disabled) => {
            return registry_error_response(
                403,
                "mutations are disabled on this registry (no tokens configured)",
            )
        }
        Err((status, message)) => {
            let _ = audit_append(
                registry, "auth", name, version, "", "", "rejected", &message,
            );
            return registry_error_response(status, &message);
        }
    };
    if let Err(e) = registry_audit_verify(registry) {
        return registry_error_response(500, &format!("audit log: {e}"));
    }
    let (status, body) = handler(registry, &owner);
    let detail = if (200..300).contains(&status) {
        String::new()
    } else {
        body.trim().to_string()
    };
    if let Err(e) = audit_append(
        registry,
        action,
        name,
        version,
        &owner,
        "",
        if (200..300).contains(&status) {
            "ok"
        } else {
            "rejected"
        },
        &detail,
    ) {
        return registry_error_response(500, &format!("audit log: {e}"));
    }
    registry_json_response(status, &body, false)
}

/// Concurrency control for the registry handler (closure
/// batch 8). The server answers requests on parallel
/// threads (concurrent connections, HTTP/2 streams), so
/// handler execution is locked here, at the one entry
/// point every transport shares:
/// - mutations (PUT/POST: publish, yank, owners, signer
///   rotation, channels, advisories) take the write lock,
///   so check-then-write sequences (version immutability,
///   owner/signer pinning, audit-chain append) can never
///   interleave -- two parallel publishes of one version
///   yield exactly one 201 and one 409, and the audit
///   chain stays a single chain;
/// - reads (GET/HEAD and everything else) take the read
///   lock and run in parallel with each other. State files
///   are replaced atomically (temp + rename) and packages
///   appear by staging + rename, so a read concurrent
///   with a mutation sees the old or the new state whole,
///   never a torn file. The two read-side counters that
///   write (download counts, rate-limit buckets) hold
///   their own mutexes below, so parallel reads still
///   count exactly.
///   One lock for the process: a server process serves one
///   registry, and correctness beats cross-registry
///   parallelism for embedded/test callers.
static REGISTRY_HANDLER_LOCK: std::sync::RwLock<()> = std::sync::RwLock::new(());
static REGISTRY_COUNTER_LOCK: std::sync::Mutex<()> = std::sync::Mutex::new(());

pub fn registry_handle_request(registry: &std::path::Path, raw: &[u8]) -> Vec<u8> {
    let method = raw
        .split(|b| *b == b' ' || *b == b'\r' || *b == b'\n')
        .next()
        .unwrap_or(b"");
    REGISTRY_RESPONSE_CONTEXT.with(|cell| {
        *cell.borrow_mut() = registry_response_context(raw);
    });
    let response = if method == b"PUT" || method == b"POST" {
        let _guard = REGISTRY_HANDLER_LOCK
            .write()
            .unwrap_or_else(|poisoned| poisoned.into_inner());
        registry_handle_request_inner(registry, raw)
    } else {
        let _guard = REGISTRY_HANDLER_LOCK
            .read()
            .unwrap_or_else(|poisoned| poisoned.into_inner());
        registry_handle_request_inner(registry, raw)
    };
    REGISTRY_RESPONSE_CONTEXT.with(|cell| {
        *cell.borrow_mut() = RegistryResponseContext::default();
    });
    response
}

fn registry_handle_request_inner(registry: &std::path::Path, raw: &[u8]) -> Vec<u8> {
    let request = match parse_registry_request(raw) {
        Ok(request) => request,
        Err((status, message)) => return registry_error_response(status, &message),
    };
    let head_only = request.method == "HEAD";
    let segments: Vec<&str> = request.segments.iter().map(String::as_str).collect();
    // Per-IP limit (closure batch 9) first: it is the
    // cheapest abuse control and covers account routes by
    // default. All configured limits compose.
    let account_route = segments.first() == Some(&"accounts");
    if let Err(retry_after) = registry_ip_rate_check(registry, &request, account_route) {
        return registry_rate_limited_response(
            "rate limit exceeded for this client IP; retry later \
             (YEV_REGISTRY_RATE_LIMIT_PER_IP_PER_MIN)",
            retry_after,
        );
    }
    // Stage-3 global fixed-window limit (YEV_REGISTRY_RATE_LIMIT,
    // off unless the operator sets it) covers every route,
    // reads included, exactly as stage 3 shipped it.
    if !registry_global_rate_ok(registry) {
        return registry_rate_limited_response(
            "rate limit exceeded; retry shortly (YEV_REGISTRY_RATE_LIMIT)",
            60 - (unix_now() % 60),
        );
    }
    // Stage-7 per-credential limit on mutations and search
    // (both search routes; other reads stay unlimited so
    // installs never throttle); 429 is audited nowhere (it is
    // the abuse control itself, and auditing it would let a
    // flood grow the log).
    let rate_limited_route = matches!(request.method.as_str(), "PUT" | "POST")
        || segments.first() == Some(&"search")
        || segments.as_slice() == ["packages"];
    if rate_limited_route && !registry_rate_ok(registry, &request) {
        return registry_rate_limited_response(
            "rate limit exceeded; retry after a minute (YEV_REGISTRY_RATE_LIMIT_PER_MIN)",
            60,
        );
    }
    match segments.as_slice() {
        [] => {
            if matches!(request.method.as_str(), "GET" | "HEAD") {
                registry_json_response(
                    200,
                    "{\"name\":\"yev-registry\",\"protocol\":1,\
                     \"index\":\"GET /packages/{name}\",\
                     \"publish\":\"PUT /packages/{name}/{version} (Bearer token, signed tar)\",\
                     \"yank\":\"POST /packages/{name}/{version}/yank\",\"search\":\"GET /search?q=\",\"search-packages\":\"GET /packages?q={text}&limit=\",\"owners\":\"POST /packages/{name}/owners\",\"rotate-signer\":\"POST /packages/{name}/rotate-signer\",\"channel\":\"POST /packages/{name}/{version}/channel\",\"channels\":\"POST /packages/{name}/channels/{stable|beta|nightly}\",\"advisory\":\"POST /packages/{name}/{version}/advisory\",\"advisories\":\"GET /advisories\",\"package-advisories\":\"GET /packages/{name}/advisories\",\"sbom\":\"GET /packages/{name}/{version}/sbom.json\",\"audit-head\":\"GET /audit/head\",\"blocklist\":\"operator .registry/blocked.json (yevc registry block|unblock|blocked)\",\"accounts\":\"POST /accounts/signup|verify|login|password-reset (signup when YEV_REGISTRY_SIGNUP=1)\",\"transparency\":\"GET /transparency/checkpoint|proof/{seq}|log|witnesses, POST /transparency/witness\",\"ui\":\"GET /ui, GET /ui/packages/{name}\",\"installed\":\"POST /packages/{name}/{version}/installed\",\"content-coding\":\"gzip, deflate (request and response)\",\"transfer-coding\":\"chunked request bodies\"}\n",
                    head_only,
                )
            } else {
                registry_error_response(405, "method not allowed")
            }
        }
        ["ui"] => {
            if !matches!(request.method.as_str(), "GET" | "HEAD") {
                return registry_error_response(405, "method not allowed");
            }
            let query = query_param(&request.query, "q");
            registry_response(
                200,
                "text/html; charset=utf-8",
                registry_ui_index(registry, &query).as_bytes(),
                head_only,
            )
        }
        ["ui", "packages", name] => {
            if !matches!(request.method.as_str(), "GET" | "HEAD") {
                return registry_error_response(405, "method not allowed");
            }
            if !valid_package_name(name) {
                return registry_error_response(404, &format!("package `{name}` not found"));
            }
            if let Some(response) = blocked_response(registry, name) {
                return response;
            }
            match registry_ui_package(registry, name) {
                Some(page) => {
                    registry_response(200, "text/html; charset=utf-8", page.as_bytes(), head_only)
                }
                None => registry_error_response(404, &format!("package `{name}` not found")),
            }
        }
        ["packages", name, version, "installed"] => {
            if request.method != "POST" {
                return registry_error_response(405, "method not allowed");
            }
            if !valid_package_name(name) || !valid_version(version) {
                return registry_error_response(404, "package version not found");
            }
            if let Some(response) = blocked_response(registry, name) {
                return response;
            }
            if !registry.join(name).join(version).is_dir() {
                return registry_error_response(
                    404,
                    &format!("package `{name}` {version} not found"),
                );
            }
            match yanked_versions(registry, name) {
                Ok(yanked) if yanked.iter().any(|y| y == version) => {
                    return registry_error_response(
                        410,
                        &format!("package `{name}` {version} is yanked"),
                    );
                }
                Ok(_) => {}
                Err(e) => return registry_error_response(500, &e),
            }
            match record_install(registry, name) {
                Ok(total) => registry_json_response(
                    200,
                    &format!(
                        "{{\"name\":\"{}\",\"version\":\"{}\",\"installs\":{}}}\n",
                        json_escape(name),
                        json_escape(version),
                        total
                    ),
                    false,
                ),
                Err(e) => registry_error_response(500, &e),
            }
        }
        ["accounts", ..] => registry_account_route(registry, &request, &segments),
        ["transparency", ..] => registry_transparency_route(registry, &request, &segments),
        // Stage-3 search route, alongside stage-7 GET /search:
        // same results JSON, stage-3 defaults (limit 50, cap
        // 500). Blocked names are hidden by the shared search.
        ["packages"] => {
            if !matches!(request.method.as_str(), "GET" | "HEAD") {
                return registry_error_response(405, "method not allowed");
            }
            let query = query_param(&request.query, "q");
            let limit: usize = query_param(&request.query, "limit")
                .parse()
                .unwrap_or(50)
                .min(500);
            match registry_search_json(registry, &query, limit) {
                Ok(body) => registry_json_response(200, &body, head_only),
                Err(e) => registry_error_response(500, &e),
            }
        }
        // Stage-3 global advisories, alongside stage-7
        // GET /packages/{name}/advisories. Visible even for
        // blocked packages, so consumers see the warning.
        ["advisories"] => {
            if !matches!(request.method.as_str(), "GET" | "HEAD") {
                return registry_error_response(405, "method not allowed");
            }
            match load_advisories(registry) {
                Ok(advisories) => {
                    let items: Vec<String> = advisories.iter().map(advisory_json).collect();
                    registry_json_response(
                        200,
                        &format!("{{\"advisories\":[{}]}}\n", items.join(",")),
                        head_only,
                    )
                }
                Err(e) => registry_error_response(500, &e),
            }
        }
        ["packages", name] => {
            if !matches!(request.method.as_str(), "GET" | "HEAD") {
                return registry_error_response(405, "method not allowed");
            }
            if !valid_package_name(name) {
                return registry_error_response(404, &format!("package `{name}` not found"));
            }
            if let Some(response) = blocked_response(registry, name) {
                return response;
            }
            let versions = match registry_package_versions(registry, name) {
                Ok(versions) => versions,
                Err(e) => return registry_error_response(500, &e),
            };
            if versions.is_empty() {
                return registry_error_response(404, &format!("package `{name}` not found"));
            }
            match yanked_versions(registry, name) {
                Ok(yanked) => registry_json_response(
                    200,
                    &registry_index_json_full(registry, name, &versions, &yanked),
                    head_only,
                ),
                Err(e) => registry_error_response(500, &e),
            }
        }
        ["packages", name, "owners"] => {
            if request.method == "POST" {
                return registry_mutation(registry, &request, name, "", "owner", |reg, owner| {
                    registry_owner_change(reg, owner, name, &request)
                });
            }
            if !matches!(request.method.as_str(), "GET" | "HEAD") {
                return registry_error_response(405, "method not allowed");
            }
            match load_registry_owners(registry) {
                Ok(owners) => match owners.get(*name) {
                    Some(record) => registry_json_response(
                        200,
                        &format!(
                            "{{\"name\":\"{}\",\"owners\":[{}],\"signer\":\"{}\",\
                             \"signer-fingerprint\":\"{}\"}}\n",
                            json_escape(name),
                            record
                                .owners
                                .iter()
                                .map(|o| format!("\"{}\"", json_escape(o)))
                                .collect::<Vec<_>>()
                                .join(","),
                            record.signer,
                            key_fingerprint(&record.signer)
                        ),
                        head_only,
                    ),
                    None => registry_error_response(
                        404,
                        &format!("package `{name}` has no recorded owner"),
                    ),
                },
                Err(e) => registry_error_response(500, &e),
            }
        }
        ["packages", name, version, "yev-package.json"] => {
            if !matches!(request.method.as_str(), "GET" | "HEAD") {
                return registry_error_response(405, "method not allowed");
            }
            if !valid_package_name(name) || !valid_version(version) {
                return registry_error_response(404, "package version not found");
            }
            if let Some(response) = blocked_response(registry, name) {
                return response;
            }
            let dir = registry.join(name).join(version);
            if !dir.is_dir() {
                return registry_error_response(
                    404,
                    &format!("package `{name}` {version} not found"),
                );
            }
            let yanked = match yanked_versions(registry, name) {
                Ok(yanked) => yanked.iter().any(|y| y == version),
                Err(e) => return registry_error_response(500, &e),
            };
            match served_metadata(&dir, name, version, yanked) {
                Ok((metadata, _)) => {
                    // Stage-3 download counting: a successful
                    // metadata GET counts, as does a stage-7
                    // file GET. HEAD and refused (blocked/
                    // yanked-file) requests do not. Counts
                    // metadata/file requests, not completed
                    // installs (named, as in stage 3).
                    if !head_only {
                        record_download(registry, name);
                    }
                    registry_json_response(200, &metadata, head_only)
                }
                Err(e) => registry_error_response(
                    500,
                    &format!("package `{name}` {version} failed verification: {e}"),
                ),
            }
        }
        ["packages", name, version, "files", rest @ ..] if !rest.is_empty() => {
            if !matches!(request.method.as_str(), "GET" | "HEAD") {
                return registry_error_response(405, "method not allowed");
            }
            if !valid_package_name(name) || !valid_version(version) {
                return registry_error_response(404, "package version not found");
            }
            if let Some(response) = blocked_response(registry, name) {
                return response;
            }
            let dir = registry.join(name).join(version);
            if !dir.is_dir() {
                return registry_error_response(
                    404,
                    &format!("package `{name}` {version} not found"),
                );
            }
            let yanked = match yanked_versions(registry, name) {
                Ok(yanked) => yanked.iter().any(|y| y == version),
                Err(e) => return registry_error_response(500, &e),
            };
            if yanked
                && !request
                    .query
                    .split('&')
                    .any(|pair| pair == "allow-yanked=1")
            {
                return registry_error_response(
                    410,
                    &format!(
                        "package `{name}` {version} is yanked; files are served only \
                         for lockfile reproduction (YEV_ALLOW_YANKED=1)"
                    ),
                );
            }
            let file_path = rest.join("/");
            let (_, files) = match served_metadata(&dir, name, version, yanked) {
                Ok(pair) => pair,
                Err(e) => {
                    return registry_error_response(
                        500,
                        &format!("package `{name}` {version} failed verification: {e}"),
                    )
                }
            };
            let Some(file) = files.iter().find(|f| f.path == file_path) else {
                return registry_error_response(
                    404,
                    &format!("file `{file_path}` not in package `{name}` {version}"),
                );
            };
            match std::fs::read(dir.join(&file.path)) {
                Ok(bytes)
                    if bytes.len() as u64 == file.size && sha256_hex(&bytes) == file.sha256 =>
                {
                    let content_type = if file.path.ends_with(".json") {
                        "application/json"
                    } else if file.path.ends_with(".yev")
                        || file.path.ends_with(".toml")
                        || file.path.ends_with(".md")
                        || file.path.ends_with(".txt")
                    {
                        "text/plain; charset=utf-8"
                    } else {
                        "application/octet-stream"
                    };
                    if !head_only {
                        record_download(registry, name);
                    }
                    registry_response(200, content_type, &bytes, head_only)
                }
                Ok(_) => registry_error_response(
                    500,
                    &format!(
                        "package `{name}` {version} file `{file_path}` failed its \
                         SHA-256 check on the registry; refusing to serve it"
                    ),
                ),
                Err(e) => registry_error_response(500, &format!("cannot read file: {e}")),
            }
        }
        ["packages", name, "rotate-signer"] => registry_mutation(
            registry,
            &request,
            name,
            "",
            "rotate-signer",
            |reg, owner| registry_rotate_signer(reg, owner, name, &request),
        ),
        ["packages", name, "channels"] => {
            if !matches!(request.method.as_str(), "GET" | "HEAD") {
                return registry_error_response(405, "method not allowed");
            }
            match load_channels(registry) {
                Ok(channels) => {
                    let map = channels.get(*name);
                    let inner: Vec<String> = map
                        .map(|m| {
                            m.iter()
                                .map(|(c, v)| {
                                    format!("\"{}\":\"{}\"", json_escape(c), json_escape(v))
                                })
                                .collect()
                        })
                        .unwrap_or_default();
                    registry_json_response(
                        200,
                        &format!(
                            "{{\"name\":\"{}\",\"channels\":{{{}}}}}\n",
                            json_escape(name),
                            inner.join(",")
                        ),
                        head_only,
                    )
                }
                Err(e) => registry_error_response(500, &e),
            }
        }
        // Stage-3 named channel: POST sets it (owner, audited
        // through the shared mutation path), GET reads one.
        ["packages", name, "channels", channel] => {
            if request.method == "POST" {
                // Audit under the version being channelled.
                let audit_version = request_json(&request)
                    .ok()
                    .and_then(|json| {
                        json.get("version")
                            .and_then(Json::as_str)
                            .map(str::to_string)
                    })
                    .filter(|v| valid_version(v))
                    .unwrap_or_default();
                return registry_mutation(
                    registry,
                    &request,
                    name,
                    &audit_version,
                    "channel",
                    |reg, owner| registry_set_channel_named(reg, owner, name, channel, &request),
                );
            }
            if !matches!(request.method.as_str(), "GET" | "HEAD") {
                return registry_error_response(405, "method not allowed");
            }
            if !matches!(*channel, "stable" | "beta" | "nightly") {
                return registry_error_response(
                    400,
                    &format!("unknown channel `{channel}` (stable|beta|nightly)"),
                );
            }
            match load_channels(registry) {
                Ok(channels) => match channels.get(*name).and_then(|map| map.get(*channel)) {
                    Some(version) => registry_json_response(
                        200,
                        &format!(
                            "{{\"name\":\"{}\",\"channel\":\"{}\",\"version\":\"{}\"}}\n",
                            json_escape(name),
                            json_escape(channel),
                            json_escape(version)
                        ),
                        head_only,
                    ),
                    None => registry_error_response(
                        404,
                        &format!("package `{name}` has no `{channel}` channel"),
                    ),
                },
                Err(e) => registry_error_response(500, &e),
            }
        }
        ["packages", name, "advisories"] => {
            if !matches!(request.method.as_str(), "GET" | "HEAD") {
                return registry_error_response(405, "method not allowed");
            }
            match load_advisories(registry) {
                Ok(advisories) => {
                    let items: Vec<String> = advisories
                        .iter()
                        .filter(|a| a.package == *name)
                        .map(advisory_json)
                        .collect();
                    registry_json_response(
                        200,
                        &format!("{{\"advisories\":[{}]}}\n", items.join(",")),
                        head_only,
                    )
                }
                Err(e) => registry_error_response(500, &e),
            }
        }
        ["packages", name, version] => {
            if request.method != "PUT" {
                return registry_error_response(
                    405,
                    "method not allowed (publish is PUT /packages/{name}/{version})",
                );
            }
            if !valid_package_name(name) || !valid_version(version) {
                return registry_error_response(
                    400,
                    &format!("invalid package name or version `{name}` {version}"),
                );
            }
            let owner = match registry_authenticate(registry, &request) {
                Ok(RegistryAuth::Owner(owner)) => owner,
                Ok(RegistryAuth::Disabled) => {
                    return registry_error_response(
                        403,
                        "publishing is disabled on this registry (no tokens configured; \
                         the operator runs `yevc registry token add`)",
                    )
                }
                Err((status, message)) => {
                    let _ = audit_append(
                        registry, "auth", name, version, "", "", "rejected", &message,
                    );
                    return registry_error_response(status, &message);
                }
            };
            // Fail closed when the audit chain is broken: never
            // mutate a registry whose history cannot be extended.
            if let Err(e) = registry_audit_verify(registry) {
                return registry_error_response(500, &format!("audit log: {e}"));
            }
            // Operator blocklist: a blocked name cannot be
            // published, whoever asks; the refusal is audited.
            match registry_is_blocked(registry, name) {
                Ok(true) => {
                    let _ = audit_append(
                        registry,
                        "publish",
                        name,
                        version,
                        &owner,
                        "",
                        "rejected",
                        "package name is blocked by registry policy",
                    );
                    return registry_error_response(
                        403,
                        &format!("package `{name}` is blocked by registry policy"),
                    );
                }
                Ok(false) => {}
                Err(e) => return registry_error_response(500, &e),
            }
            let (status, body) = registry_publish(registry, &owner, name, version, &request.body);
            let signer = if status == 201 {
                load_registry_owners(registry)
                    .ok()
                    .and_then(|owners| owners.get(*name).map(|r| key_fingerprint(&r.signer)))
                    .unwrap_or_default()
            } else {
                String::new()
            };
            let detail = if status == 201 {
                String::new()
            } else {
                body.trim().to_string()
            };
            if let Err(e) = audit_append(
                registry,
                "publish",
                name,
                version,
                &owner,
                &signer,
                if status == 201 { "ok" } else { "rejected" },
                &detail,
            ) {
                return registry_error_response(500, &format!("audit log: {e}"));
            }
            registry_json_response(status, &body, false)
        }
        ["packages", name, version, action] if *action == "yank" || *action == "unyank" => {
            if request.method != "POST" {
                return registry_error_response(405, "method not allowed (yank is POST)");
            }
            if !valid_package_name(name) || !valid_version(version) {
                return registry_error_response(
                    400,
                    &format!("invalid package name or version `{name}` {version}"),
                );
            }
            let yank = *action == "yank";
            let owner = match registry_authenticate(registry, &request) {
                Ok(RegistryAuth::Owner(owner)) => owner,
                Ok(RegistryAuth::Disabled) => {
                    return registry_error_response(
                        403,
                        "yanking is disabled on this registry (no tokens configured)",
                    )
                }
                Err((status, message)) => {
                    let _ = audit_append(
                        registry, "auth", name, version, "", "", "rejected", &message,
                    );
                    return registry_error_response(status, &message);
                }
            };
            if let Err(e) = registry_audit_verify(registry) {
                return registry_error_response(500, &format!("audit log: {e}"));
            }
            let (status, body) = registry_yank(registry, &owner, name, version, yank);
            let detail = if status == 200 {
                String::new()
            } else {
                body.trim().to_string()
            };
            if let Err(e) = audit_append(
                registry,
                action,
                name,
                version,
                &owner,
                "",
                if status == 200 { "ok" } else { "rejected" },
                &detail,
            ) {
                return registry_error_response(500, &format!("audit log: {e}"));
            }
            registry_json_response(status, &body, false)
        }
        ["search"] => {
            if !matches!(request.method.as_str(), "GET" | "HEAD") {
                return registry_error_response(405, "method not allowed");
            }
            let query = query_param(&request.query, "q");
            let limit: usize = query_param(&request.query, "limit").parse().unwrap_or(20);
            match registry_search_json(registry, &query, limit) {
                Ok(body) => registry_json_response(200, &body, head_only),
                Err(e) => registry_error_response(500, &e),
            }
        }
        ["audit", "head"] => {
            if !matches!(request.method.as_str(), "GET" | "HEAD") {
                return registry_error_response(405, "method not allowed");
            }
            match registry_audit_head(registry) {
                Ok(body) => registry_json_response(200, &body, head_only),
                Err(e) => registry_error_response(500, &format!("audit log: {e}")),
            }
        }
        ["packages", name, version, "channel"] => registry_mutation(
            registry,
            &request,
            name,
            version,
            "channel",
            |reg, owner| registry_set_channel(reg, owner, name, version, &request),
        ),
        ["packages", name, version, "advisory"] => registry_mutation(
            registry,
            &request,
            name,
            version,
            "advisory",
            |reg, owner| registry_add_advisory(reg, owner, name, version, &request),
        ),
        ["packages", name, version, "sbom.json"] => {
            if !matches!(request.method.as_str(), "GET" | "HEAD") {
                return registry_error_response(405, "method not allowed");
            }
            if !valid_package_name(name) || !valid_version(version) {
                return registry_error_response(404, "package version not found");
            }
            if let Some(response) = blocked_response(registry, name) {
                return response;
            }
            let dir = registry.join(name).join(version);
            if !dir.is_dir() {
                return registry_error_response(
                    404,
                    &format!("package `{name}` {version} not found"),
                );
            }
            let yanked = yanked_versions(registry, name)
                .map(|y| y.iter().any(|v| v == version))
                .unwrap_or(false);
            match served_metadata(&dir, name, version, yanked) {
                Ok((_, files)) => {
                    let license = manifest_field(&dir, "license");
                    let signer = load_registry_owners(registry)
                        .ok()
                        .and_then(|owners| owners.get(*name).map(|r| key_fingerprint(&r.signer)))
                        .unwrap_or_default();
                    let components: Vec<String> = files
                        .iter()
                        .map(|f| {
                            format!(
                                "{{\"type\":\"file\",\"name\":\"{}\",\"hashes\":\
                                 {{\"SHA-256\":\"{}\"}},\"size\":{}}}",
                                json_escape(&f.path),
                                f.sha256,
                                f.size
                            )
                        })
                        .collect();
                    registry_json_response(
                        200,
                        &format!(
                            "{{\"bomFormat\":\"CycloneDX\",\"specVersion\":\"1.5\",\
                             \"metadata\":{{\"component\":{{\"type\":\"library\",\
                             \"name\":\"{}\",\"version\":\"{}\",\"licenses\":\
                             [{{\"license\":{{\"name\":\"{}\"}}}}],\
                             \"signer-fingerprint\":\"{}\",\"yanked\":{}}}}},\
                             \"components\":[{}]}}\n",
                            json_escape(name),
                            json_escape(version),
                            json_escape(if license.is_empty() {
                                "NOASSERTION"
                            } else {
                                &license
                            }),
                            signer,
                            yanked,
                            components.join(",")
                        ),
                        head_only,
                    )
                }
                Err(e) => registry_error_response(
                    500,
                    &format!("package `{name}` {version} failed verification: {e}"),
                ),
            }
        }
        _ => registry_error_response(404, "not found"),
    }
}

// --- Registry client (publish / yank over TLS) ------------------------------

/// Send one raw request to an https registry through the YEV
/// helper (mandatory certificate verification) and return
/// (status, body). The request file can carry a bearer token,
/// so it is created 0600 and deleted afterwards.
fn https_send_raw(base: &HttpBase, request: &[u8]) -> Result<(u16, Vec<u8>), String> {
    let (host, port) = split_authority(&base.authority, 443)?;
    if host.is_empty() {
        return Err(format!("registry {} has no host", base.display));
    }
    let dial = resolve_dial_host(&host, port)?;
    let ca_file = registry_ca_file()?;
    let helper = build_yev_https_helper("https-request", HTTPS_REQUEST_MAIN)?;
    let unique = format!("{}-{}", std::process::id(), fnv_hash(request));
    let request_path = std::env::temp_dir().join(format!("yev-https-request-{unique}.bin"));
    let out_path = std::env::temp_dir().join(format!("yev-https-request-{unique}.out"));
    atomic_write(&request_path, request, true)?;
    let output = std::process::Command::new(&helper)
        .arg(&dial)
        .arg(port.to_string())
        .arg(&host)
        .arg(&ca_file)
        .arg(&request_path)
        .arg(&out_path)
        .output();
    let _ = std::fs::remove_file(&request_path);
    let output = output.map_err(|e| format!("cannot run the https request helper: {e}"))?;
    if !output.status.success() {
        let _ = std::fs::remove_file(&out_path);
        return Err(format!(
            "https request to registry {} failed: {}",
            base.display,
            String::from_utf8_lossy(&output.stderr).trim()
        ));
    }
    let raw = std::fs::read(&out_path).map_err(|e| {
        format!(
            "cannot read https request result {}: {e}",
            out_path.display()
        )
    })?;
    let _ = std::fs::remove_file(&out_path);
    let (status, _, body) = parse_raw_http_response(&raw, base, "")?;
    Ok((status, body))
}

fn registry_client_request(
    base_url: &str,
    method: &str,
    path: &str,
    token: &str,
    content_type: &str,
    body: &[u8],
) -> Result<(u16, String), String> {
    if token.trim().is_empty() {
        return Err(
            "no registry token: set YEV_REGISTRY_TOKEN (from `yevc registry token add`, \
             or sign up / log in where self-service accounts are enabled)"
                .to_string(),
        );
    }
    registry_client_request_auth(base_url, method, path, Some(token), content_type, body)
}

/// Client request with optional bearer auth: account signup/
/// login and witness cosigning are public routes (their own
/// credentials ride in the body / signature), everything
/// else goes through the token-required wrapper above.
/// Responses may arrive gzip/deflate coded -- we ask for
/// both and `parse_raw_http_response` decodes.
fn registry_client_request_auth(
    base_url: &str,
    method: &str,
    path: &str,
    token: Option<&str>,
    content_type: &str,
    body: &[u8],
) -> Result<(u16, String), String> {
    let base = parse_http_base(base_url)?;
    if !base.https {
        return Err(format!(
            "refusing to send registry credentials over plain http ({}); \
             registry accounts and publishing require an https:// registry",
            base.display
        ));
    }
    let auth = token
        .map(|t| format!("Authorization: Bearer {}\r\n", t.trim()))
        .unwrap_or_default();
    let mut request = format!(
        "{method} {}{path} HTTP/1.1\r\nHost: {}\r\nUser-Agent: yevc\r\n{auth}\
         Content-Type: {content_type}\r\nAccept-Encoding: gzip, deflate\r\n\
         Content-Length: {}\r\nConnection: close\r\n\r\n",
        base.prefix,
        base.authority,
        body.len()
    )
    .into_bytes();
    request.extend_from_slice(body);
    let (status, response_body) = https_send_raw(&base, &request)?;
    Ok((status, String::from_utf8_lossy(&response_body).to_string()))
}

/// POST one JSON body to a public https registry route
/// (account signup/verify/login/reset, witness cosigning).
/// Mandatory TLS verification, no bearer token.
pub fn registry_post_https_public(
    base_url: &str,
    path: &str,
    json_body: &str,
) -> Result<String, String> {
    let (status, body) = registry_client_request_auth(
        base_url,
        "POST",
        path,
        None,
        "application/json",
        json_body.as_bytes(),
    )?;
    if (200..300).contains(&status) {
        Ok(body.trim().to_string())
    } else {
        let message = parse_json(&body)
            .ok()
            .and_then(|json| json.get("error").and_then(Json::as_str).map(str::to_string))
            .unwrap_or_else(|| body.trim().to_string());
        Err(format!(
            "registry {} refused POST {path} ({status}): {message}",
            base_url.trim_end_matches('/')
        ))
    }
}

fn registry_client_result(
    action: &str,
    name: &str,
    version: &str,
    base_url: &str,
    status: u16,
    body: &str,
    ok_status: u16,
) -> Result<String, String> {
    if status == ok_status {
        Ok(format!(
            "{action} {name} {version} at {}: {}",
            base_url.trim_end_matches('/'),
            body.trim()
        ))
    } else {
        let message = parse_json(body)
            .ok()
            .and_then(|json| json.get("error").and_then(Json::as_str).map(str::to_string))
            .unwrap_or_else(|| body.trim().to_string());
        Err(format!(
            "registry {} refused to {action} `{name}` {version} ({status}): {message}",
            base_url.trim_end_matches('/')
        ))
    }
}

/// Publish a signed package tar to an https registry.
pub fn registry_publish_https(
    base_url: &str,
    name: &str,
    version: &str,
    archive: &[u8],
    token: &str,
) -> Result<String, String> {
    let path = format!(
        "/packages/{}/{}",
        url_encode_segment(name),
        url_encode_segment(version)
    );
    let (status, body) =
        registry_client_request(base_url, "PUT", &path, token, "application/x-tar", archive)?;
    registry_client_result("published", name, version, base_url, status, &body, 201)
}

/// Yank/unyank a version on an https registry (owner token).
pub fn registry_yank_https(
    base_url: &str,
    name: &str,
    version: &str,
    yank: bool,
    token: &str,
) -> Result<String, String> {
    let path = format!(
        "/packages/{}/{}/{}",
        url_encode_segment(name),
        url_encode_segment(version),
        if yank { "yank" } else { "unyank" }
    );
    let (status, body) =
        registry_client_request(base_url, "POST", &path, token, "application/json", b"{}")?;
    registry_client_result(
        if yank { "yanked" } else { "unyanked" },
        name,
        version,
        base_url,
        status,
        &body,
        200,
    )
}

/// POST one JSON body to an https registry route (owner,
/// rotate-signer, channel, advisory). Mandatory TLS
/// verification and bearer token, exactly like publish/yank.
pub fn registry_post_https(
    base_url: &str,
    path: &str,
    json_body: &str,
    token: &str,
) -> Result<String, String> {
    let (status, body) = registry_client_request(
        base_url,
        "POST",
        path,
        token,
        "application/json",
        json_body.as_bytes(),
    )?;
    if (200..300).contains(&status) {
        Ok(body.trim().to_string())
    } else {
        let message = parse_json(&body)
            .ok()
            .and_then(|json| json.get("error").and_then(Json::as_str).map(str::to_string))
            .unwrap_or_else(|| body.trim().to_string());
        Err(format!(
            "registry {} refused POST {path} ({status}): {message}",
            base_url.trim_end_matches('/')
        ))
    }
}

/// GET one public https registry route (search, channels,
/// advisories, sbom, audit head) with mandatory certificate
/// verification and no credential.
pub fn registry_get_https(base_url: &str, path: &str) -> Result<String, String> {
    let base = parse_http_base(base_url)?;
    if !base.https {
        return Err(format!(
            "refusing plain http registry ({}); use https://",
            base.display
        ));
    }
    let request = format!(
        "GET {}{path} HTTP/1.1\r\nHost: {}\r\nUser-Agent: yevc\r\n\
         Accept-Encoding: gzip, deflate\r\nConnection: close\r\n\r\n",
        base.prefix, base.authority
    );
    let (status, body) = https_send_raw(&base, request.as_bytes())?;
    let text = String::from_utf8_lossy(&body).to_string();
    if status == 200 {
        Ok(text.trim().to_string())
    } else {
        Err(format!(
            "registry {} refused GET {path} ({status}): {}",
            base.display,
            text.trim()
        ))
    }
}

/// Local-directory search (same JSON as GET /search; blocked
/// names hidden, corrupt blocklist is an error).
pub fn registry_search_local(registry: &std::path::Path, query: &str) -> Result<String, String> {
    registry_search_json(registry, query, 20)
}

#[cfg(test)]
mod registry_tests {
    use super::*;

    fn temp_registry(tag: &str) -> std::path::PathBuf {
        let dir = std::env::temp_dir().join(format!(
            "yev-registry-test-{tag}-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    const LIB: &str = "fn quad(n: Int) -> Int { return n * 4; }\n";
    const TOML: &str =
        "[package]\nname = \"mathx\"\nversion = \"1.0.0\"\nentry = \"src/lib.yev\"\n";

    fn signed_tar(seed: &[u8; 32], version: &str, lib: &str) -> Vec<u8> {
        let toml = TOML.replace("1.0.0", version);
        let files = vec![
            PackageFile {
                path: "src/lib.yev".into(),
                sha256: sha256_hex(lib.as_bytes()),
                size: lib.len() as u64,
            },
            PackageFile {
                path: "yev.toml".into(),
                sha256: sha256_hex(toml.as_bytes()),
                size: toml.len() as u64,
            },
        ];
        let entry_hash = fnv_hash(lib.as_bytes());
        let signature = sign_package(seed, "mathx", version, "src/lib.yev", &entry_hash, &files);
        let meta = package_meta_json(
            "mathx",
            version,
            "src/lib.yev",
            &entry_hash,
            &files,
            Some(&signature),
        );
        tar_bytes(&[
            ("src/lib.yev".to_string(), lib.as_bytes().to_vec()),
            ("yev.toml".to_string(), toml.into_bytes()),
            ("yev-package.json".to_string(), meta.into_bytes()),
        ])
        .unwrap()
    }

    fn unsigned_tar(version: &str) -> Vec<u8> {
        let files = vec![PackageFile {
            path: "src/lib.yev".into(),
            sha256: sha256_hex(LIB.as_bytes()),
            size: LIB.len() as u64,
        }];
        let meta = package_meta_json(
            "mathx",
            version,
            "src/lib.yev",
            &fnv_hash(LIB.as_bytes()),
            &files,
            None,
        );
        tar_bytes(&[
            ("src/lib.yev".to_string(), LIB.as_bytes().to_vec()),
            ("yev-package.json".to_string(), meta.into_bytes()),
        ])
        .unwrap()
    }

    fn request(
        registry: &std::path::Path,
        method: &str,
        path: &str,
        token: Option<&str>,
        body: &[u8],
    ) -> (u16, String) {
        let auth = token
            .map(|t| format!("Authorization: Bearer {t}\r\n"))
            .unwrap_or_default();
        let mut raw = format!(
            "{method} {path} HTTP/1.1\r\nHost: registry.test\r\n{auth}\
             Content-Length: {}\r\nConnection: close\r\n\r\n",
            body.len()
        )
        .into_bytes();
        raw.extend_from_slice(body);
        let response = registry_handle_request(registry, &raw);
        let text = String::from_utf8_lossy(&response).to_string();
        let status: u16 = text
            .split_whitespace()
            .nth(1)
            .and_then(|s| s.parse().ok())
            .unwrap_or(0);
        let body = text
            .split_once("\r\n\r\n")
            .map(|(_, body)| body.to_string())
            .unwrap_or_default();
        (status, body)
    }

    #[test]
    fn publish_auth_signature_and_ownership() {
        let registry = temp_registry("publish");
        let seed = [7u8; 32];
        let tar = signed_tar(&seed, "1.0.0", LIB);

        // No tokens configured: publishing disabled.
        let (status, body) = request(&registry, "PUT", "/packages/mathx/1.0.0", None, &tar);
        assert_eq!(status, 403, "{body}");

        let alice = registry_token_add(&registry, "alice").unwrap();
        let bob = registry_token_add(&registry, "bob").unwrap();
        // Only hashes are stored.
        let stored = std::fs::read_to_string(registry.join(".registry/tokens.json")).unwrap();
        assert!(!stored.contains(&alice) && !stored.contains(&bob));
        assert!(stored.contains(&sha256_hex(alice.as_bytes())));

        // Missing / wrong token.
        let (status, _) = request(&registry, "PUT", "/packages/mathx/1.0.0", None, &tar);
        assert_eq!(status, 401);
        let (status, _) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.0.0",
            Some("yev_wrong"),
            &tar,
        );
        assert_eq!(status, 401);

        // Unsigned package refused even with a valid token.
        let (status, body) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.0.0",
            Some(&alice),
            &unsigned_tar("1.0.0"),
        );
        assert_eq!(status, 400, "{body}");
        assert!(body.contains("unsigned"), "{body}");

        // Tampered file bytes (metadata hashes no longer match).
        let tampered = signed_tar(&seed, "1.0.0", "fn quad(n: Int) -> Int { return 999; }\n");
        // Rebuild: metadata from the good tar, file from tampered.
        let good_entries = parse_tar(&tar).unwrap();
        let bad_entries = parse_tar(&tampered).unwrap();
        let mixed: Vec<(String, Vec<u8>)> = good_entries
            .iter()
            .map(|(path, bytes)| {
                if path == "src/lib.yev" {
                    (
                        path.clone(),
                        bad_entries
                            .iter()
                            .find(|(p, _)| p == path)
                            .unwrap()
                            .1
                            .clone(),
                    )
                } else {
                    (path.clone(), bytes.clone())
                }
            })
            .collect();
        let (status, body) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.0.0",
            Some(&alice),
            &tar_bytes(&mixed).unwrap(),
        );
        assert_eq!(status, 422, "{body}");

        // Bad signature (valid hashes, signature over other data):
        // sign version 1.0.0 metadata but publish as 1.0.1 fields.
        let wrong_sig = {
            let entries = parse_tar(&signed_tar(&seed, "1.0.1", LIB)).unwrap();
            let meta = entries
                .iter()
                .find(|(p, _)| p == "yev-package.json")
                .unwrap()
                .1
                .clone();
            let mut text = String::from_utf8(meta).unwrap();
            // Flip one signature hex digit.
            let pos = text.find("\"signature\":\"").unwrap() + 13;
            let replacement = if text.as_bytes()[pos] == b'a' {
                "b"
            } else {
                "a"
            };
            text.replace_range(pos..pos + 1, replacement);
            let entries: Vec<(String, Vec<u8>)> = entries
                .into_iter()
                .map(|(path, bytes)| {
                    if path == "yev-package.json" {
                        (path, text.clone().into_bytes())
                    } else {
                        (path, bytes)
                    }
                })
                .collect();
            tar_bytes(&entries).unwrap()
        };
        let (status, body) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.0.1",
            Some(&alice),
            &wrong_sig,
        );
        assert_eq!(status, 422, "{body}");
        assert!(body.contains("signature"), "{body}");

        // Happy path: alice publishes and claims ownership.
        let (status, body) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.0.0",
            Some(&alice),
            &tar,
        );
        assert_eq!(status, 201, "{body}");
        let (status, body) = request(&registry, "GET", "/packages/mathx", None, b"");
        assert_eq!(status, 200);
        assert!(body.contains("\"1.0.0\""), "{body}");
        let (status, body) = request(
            &registry,
            "GET",
            "/packages/mathx/1.0.0/files/src/lib.yev",
            None,
            b"",
        );
        assert_eq!(status, 200);
        assert_eq!(body, LIB);
        let (status, body) = request(&registry, "GET", "/packages/mathx/owners", None, b"");
        assert_eq!(status, 200);
        assert!(body.contains("alice"), "{body}");

        // Immutable: same version again.
        let (status, _) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.0.0",
            Some(&alice),
            &tar,
        );
        assert_eq!(status, 409);
        // Non-owner cannot publish a new version.
        let (status, body) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.1.0",
            Some(&bob),
            &signed_tar(&seed, "1.1.0", LIB),
        );
        assert_eq!(status, 403, "{body}");
        // Owner with a different signing key is refused (pinning).
        let (status, body) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.1.0",
            Some(&alice),
            &signed_tar(&[9u8; 32], "1.1.0", LIB),
        );
        assert_eq!(status, 403, "{body}");
        assert!(body.contains("pinned"), "{body}");
        // Owner + pinned key publishes the next version.
        let (status, body) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.1.0",
            Some(&alice),
            &signed_tar(&seed, "1.1.0", LIB),
        );
        assert_eq!(status, 201, "{body}");

        // Revoked token no longer authenticates.
        assert_eq!(registry_token_revoke(&registry, "bob", None).unwrap(), 1);
        let (status, _) = request(
            &registry,
            "POST",
            "/packages/mathx/1.1.0/yank",
            Some(&bob),
            b"{}",
        );
        assert_eq!(status, 401);

        let _ = std::fs::remove_dir_all(&registry);
    }

    #[test]
    fn closure16_web_ui_and_completed_install_counts() {
        let registry = temp_registry("closure16-ui");
        let alice = registry_token_add(&registry, "alice").unwrap();
        let seed = [7u8; 32];
        let (status, body) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.0.0",
            Some(&alice),
            &signed_tar(&seed, "1.0.0", LIB),
        );
        assert_eq!(status, 201, "{body}");

        // Web UI index lists the package; the package page
        // shows versions, owners and the install command.
        let (status, body) = request(&registry, "GET", "/ui", None, b"");
        assert_eq!(status, 200);
        assert!(body.contains("/ui/packages/mathx"), "{body}");
        let (status, body) = request(&registry, "GET", "/ui?q=math", None, b"");
        assert_eq!(status, 200);
        assert!(body.contains("mathx"), "{body}");
        let (status, body) = request(&registry, "GET", "/ui?q=zzz", None, b"");
        assert_eq!(status, 200);
        assert!(body.contains("No packages found"), "{body}");
        let (status, body) = request(&registry, "GET", "/ui/packages/mathx", None, b"");
        assert_eq!(status, 200);
        assert!(body.contains("yevc add mathx 1.0.0"), "{body}");
        assert!(body.contains("alice"), "{body}");
        assert!(body.contains("0 installs"), "{body}");
        let (status, _) = request(&registry, "GET", "/ui/packages/nope", None, b"");
        assert_eq!(status, 404);
        let (status, _) = request(&registry, "POST", "/ui", None, b"");
        assert_eq!(status, 405);

        // Completed-install reports count separately from
        // downloads and surface in index, search and UI.
        let (status, body) = request(
            &registry,
            "POST",
            "/packages/mathx/1.0.0/installed",
            None,
            b"",
        );
        assert_eq!(status, 200, "{body}");
        assert!(body.contains("\"installs\":1"), "{body}");
        let (status, body) = request(
            &registry,
            "POST",
            "/packages/mathx/1.0.0/installed",
            None,
            b"",
        );
        assert_eq!(status, 200, "{body}");
        assert!(body.contains("\"installs\":2"), "{body}");
        let (status, _) = request(
            &registry,
            "POST",
            "/packages/mathx/9.9.9/installed",
            None,
            b"",
        );
        assert_eq!(status, 404);
        let (status, body) = request(&registry, "GET", "/packages/mathx", None, b"");
        assert_eq!(status, 200);
        assert!(body.contains("\"installs\":2"), "{body}");
        let (status, body) = request(&registry, "GET", "/packages?q=mathx", None, b"");
        assert_eq!(status, 200);
        assert!(body.contains("\"installs\":2"), "{body}");
        let (status, body) = request(&registry, "GET", "/ui/packages/mathx", None, b"");
        assert_eq!(status, 200);
        assert!(body.contains("2 installs"), "{body}");
        assert_eq!(load_installs(&registry).unwrap()["mathx"], 2);
    }

    #[test]
    fn blocklist_blocks_publish_search_download_then_unblock_restores() {
        let registry = temp_registry("blocklist");
        let seed = [11u8; 32];
        let alice = registry_token_add(&registry, "alice").unwrap();
        let (status, body) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.0.0",
            Some(&alice),
            &signed_tar(&seed, "1.0.0", LIB),
        );
        assert_eq!(status, 201, "{body}");

        // Operator blocks the published name (and a never-published
        // one, pre-emptively); both are listed, sorted, idempotent.
        registry_block_local(&registry, "mathx", true).unwrap();
        registry_block_local(&registry, "evilpkg", true).unwrap();
        let again = registry_block_local(&registry, "mathx", true).unwrap();
        assert!(again.contains("already in that state"), "{again}");
        assert_eq!(
            registry_blocked_names(&registry).unwrap(),
            vec!["evilpkg".to_string(), "mathx".to_string()]
        );
        assert!(registry_is_blocked(&registry, "mathx").unwrap());

        // Publish of a blocked name: 403, audited as rejected.
        let (status, body) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.1.0",
            Some(&alice),
            &signed_tar(&seed, "1.1.0", LIB),
        );
        assert_eq!(status, 403, "{body}");
        assert!(body.contains("blocked"), "{body}");
        let audit = std::fs::read_to_string(audit_log_path(&registry)).unwrap();
        assert!(audit.contains("\"action\":\"block\""), "{audit}");
        assert!(audit.contains("blocked by registry policy"), "{audit}");

        // Hidden from search (https route and local), and every
        // download surface refuses: index, metadata, files, SBOM.
        let (status, body) = request(&registry, "GET", "/search?q=mathx", None, b"");
        assert_eq!(status, 200);
        assert!(!body.contains("mathx"), "{body}");
        assert!(!registry_search_local(&registry, "mathx")
            .unwrap()
            .contains("mathx"));
        for path in [
            "/packages/mathx",
            "/packages/mathx/1.0.0/yev-package.json",
            "/packages/mathx/1.0.0/files/src/lib.yev",
            "/packages/mathx/1.0.0/sbom.json",
        ] {
            let (status, body) = request(&registry, "GET", path, None, b"");
            assert_eq!(status, 403, "{path}: {body}");
            assert!(body.contains("blocked"), "{path}: {body}");
        }
        // Local resolution from the registry directory refuses too,
        // and no download was counted for the refused file GET.
        let err = resolve_in_registry(&registry, "mathx", Some("1.0.0")).unwrap_err();
        assert!(err.contains("blocked"), "{err}");
        assert_eq!(
            load_downloads(&registry)
                .unwrap()
                .get("mathx")
                .copied()
                .unwrap_or(0),
            0
        );
        // Advisories stay visible so consumers see the warning.
        let (status, _) = request(
            &registry,
            "POST",
            "/packages/mathx/1.0.0/advisory",
            Some(&alice),
            br#"{"id":"YEV-2026-9","severity":"high","summary":"blocked pkg"}"#,
        );
        assert_eq!(status, 201);
        let (status, body) = request(&registry, "GET", "/packages/mathx/advisories", None, b"");
        assert_eq!(status, 200);
        assert!(body.contains("YEV-2026-9"), "{body}");

        // A corrupt blocklist fails closed (500), never silently
        // unblocks.
        let blocked_path = registry_state_dir(&registry).join("blocked.json");
        std::fs::write(&blocked_path, "not json").unwrap();
        let (status, _) = request(
            &registry,
            "GET",
            "/packages/mathx/1.0.0/files/src/lib.yev",
            None,
            b"",
        );
        assert_eq!(status, 500);
        assert!(registry_is_blocked(&registry, "mathx").is_err());
        std::fs::write(&blocked_path, "[\"mathx\",\"evilpkg\"]\n").unwrap();

        // Unblock restores publish/search/download exactly.
        registry_block_local(&registry, "mathx", false).unwrap();
        assert!(!registry_is_blocked(&registry, "mathx").unwrap());
        let (status, body) = request(&registry, "GET", "/search?q=mathx", None, b"");
        assert_eq!(status, 200);
        assert!(body.contains("mathx"), "{body}");
        let (status, body) = request(
            &registry,
            "GET",
            "/packages/mathx/1.0.0/files/src/lib.yev",
            None,
            b"",
        );
        assert_eq!(status, 200);
        assert_eq!(body, LIB);
        let (status, body) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.1.0",
            Some(&alice),
            &signed_tar(&seed, "1.1.0", LIB),
        );
        assert_eq!(status, 201, "{body}");
        assert!(resolve_in_registry(&registry, "mathx", Some("1.1.0")).is_ok());
        // Audit chain still verifies end to end.
        assert!(registry_audit_verify(&registry).is_ok());

        let _ = std::fs::remove_dir_all(&registry);
    }

    #[test]
    fn stage3_and_stage7_registry_routes_coexist() {
        // Closure batch 7: the stage-3 registry surface
        // (search at /packages?q=, named channels, index
        // fields, /advisories, {"add"/"remove"} owners,
        // {"signer"} rotation, metadata download counting)
        // works beside the stage-7 routes on the same state.
        let registry = temp_registry("stage3routes");
        let seed = [13u8; 32];
        let alice = registry_token_add(&registry, "alice").unwrap();
        let bob = registry_token_add(&registry, "bob").unwrap();
        for version in ["1.0.0", "1.1.0"] {
            let (status, body) = request(
                &registry,
                "PUT",
                &format!("/packages/mathx/{version}"),
                Some(&alice),
                &signed_tar(&seed, version, LIB),
            );
            assert_eq!(status, 201, "{body}");
        }
        // Both search routes, same results shape.
        for path in ["/packages?q=math", "/search?q=math"] {
            let (status, body) = request(&registry, "GET", path, None, b"");
            assert_eq!(status, 200, "{path}: {body}");
            assert!(body.contains("\"name\":\"mathx\""), "{path}: {body}");
            assert!(body.contains("\"latest\":\"1.1.0\""), "{path}: {body}");
            assert!(body.contains("\"versions\":2"), "{path}: {body}");
        }
        let (status, body) = request(&registry, "GET", "/packages?q=zzz", None, b"");
        assert_eq!(status, 200);
        assert!(body.contains("\"results\":[]"), "{body}");
        // Named channel: non-owner refused, owner sets, both
        // read routes and the index agree; stage-7 form then
        // moves it and the named GET follows.
        let (status, _) = request(
            &registry,
            "POST",
            "/packages/mathx/channels/stable",
            Some(&bob),
            br#"{"version":"1.0.0"}"#,
        );
        assert_eq!(status, 403);
        let (status, body) = request(
            &registry,
            "POST",
            "/packages/mathx/channels/stable",
            Some(&alice),
            br#"{"version":"1.0.0"}"#,
        );
        assert_eq!(status, 200, "{body}");
        let (status, body) = request(
            &registry,
            "GET",
            "/packages/mathx/channels/stable",
            None,
            b"",
        );
        assert_eq!(status, 200);
        assert!(body.contains("\"version\":\"1.0.0\""), "{body}");
        let (status, body) = request(&registry, "GET", "/packages/mathx", None, b"");
        assert_eq!(status, 200);
        assert!(
            body.contains("\"channels\":{\"stable\":\"1.0.0\"}"),
            "{body}"
        );
        assert!(body.contains("\"downloads\":"), "{body}");
        assert!(body.contains("\"advisories\":[]"), "{body}");
        let (status, body) = request(
            &registry,
            "POST",
            "/packages/mathx/1.1.0/channel",
            Some(&alice),
            br#"{"channel":"stable"}"#,
        );
        assert_eq!(status, 200, "{body}");
        let (_, body) = request(
            &registry,
            "GET",
            "/packages/mathx/channels/stable",
            None,
            b"",
        );
        assert!(body.contains("\"version\":\"1.1.0\""), "{body}");
        // Metadata GET counts as a download (stage 3), file
        // GET too (stage 7), HEAD does not.
        let before = load_downloads(&registry)
            .unwrap()
            .get("mathx")
            .copied()
            .unwrap_or(0);
        let (status, _) = request(
            &registry,
            "GET",
            "/packages/mathx/1.0.0/yev-package.json",
            None,
            b"",
        );
        assert_eq!(status, 200);
        let (status, _) = request(
            &registry,
            "HEAD",
            "/packages/mathx/1.0.0/yev-package.json",
            None,
            b"",
        );
        assert_eq!(status, 200);
        let after = load_downloads(&registry)
            .unwrap()
            .get("mathx")
            .copied()
            .unwrap_or(0);
        assert_eq!(after, before + 1);
        // Stage-3 owner bodies beside stage-7 ones.
        let (status, body) = request(
            &registry,
            "POST",
            "/packages/mathx/owners",
            Some(&alice),
            br#"{"add":"bob"}"#,
        );
        assert_eq!(status, 200, "{body}");
        assert!(body.contains("\"bob\""), "{body}");
        let (status, body) = request(
            &registry,
            "POST",
            "/packages/mathx/owners",
            Some(&alice),
            br#"{"remove":"bob"}"#,
        );
        assert_eq!(status, 200, "{body}");
        assert!(!body.contains("bob"), "{body}");
        // Stage-3 operator advisories file (bare array,
        // versions list): global route, per-package route and
        // the index all carry it, in both shapes.
        std::fs::write(
            registry_state_dir(&registry).join("advisories.json"),
            "[{\"id\":\"YEV-2026-1\",\"package\":\"mathx\",\
             \"versions\":[\"1.0.0\"],\"severity\":\"high\",\
             \"summary\":\"test advisory\"}]\n",
        )
        .unwrap();
        for path in [
            "/advisories",
            "/packages/mathx/advisories",
            "/packages/mathx",
        ] {
            let (status, body) = request(&registry, "GET", path, None, b"");
            assert_eq!(status, 200, "{path}: {body}");
            assert!(body.contains("YEV-2026-1"), "{path}: {body}");
            assert!(body.contains("\"versions\":[\"1.0.0\"]"), "{path}: {body}");
            assert!(body.contains("\"version\":\"1.0.0\""), "{path}: {body}");
        }
        // A stage-7 advisory add upgrades the file in place
        // without dropping the stage-3 entry; a duplicate of
        // the stage-3 id for a listed version is refused.
        let (status, _) = request(
            &registry,
            "POST",
            "/packages/mathx/1.0.0/advisory",
            Some(&alice),
            br#"{"id":"YEV-2026-1","severity":"low","summary":"dup"}"#,
        );
        assert_eq!(status, 409);
        let (status, body) = request(
            &registry,
            "POST",
            "/packages/mathx/1.1.0/advisory",
            Some(&alice),
            br#"{"id":"YEV-2026-2","severity":"low","summary":"second"}"#,
        );
        assert_eq!(status, 201, "{body}");
        let (_, body) = request(&registry, "GET", "/advisories", None, b"");
        assert!(
            body.contains("YEV-2026-1") && body.contains("YEV-2026-2"),
            "{body}"
        );
        // Stage-3 signer-only rotation: non-owner refused,
        // owner rotates, old signer can no longer publish,
        // new signer can. Partial signed form never falls
        // back to the legacy form.
        let new_seed = [17u8; 32];
        let new_signer = hex_encode(&ed25519_public_key(&new_seed));
        let legacy = format!("{{\"signer\":\"{new_signer}\"}}");
        let (status, _) = request(
            &registry,
            "POST",
            "/packages/mathx/rotate-signer",
            Some(&bob),
            legacy.as_bytes(),
        );
        assert_eq!(status, 403);
        let partial = format!(
            "{{\"signer\":\"{new_signer}\",\"old_signature\":\"{}\"}}",
            "00".repeat(64)
        );
        let (status, _) = request(
            &registry,
            "POST",
            "/packages/mathx/rotate-signer",
            Some(&alice),
            partial.as_bytes(),
        );
        assert_eq!(status, 400);
        let (status, body) = request(
            &registry,
            "POST",
            "/packages/mathx/rotate-signer",
            Some(&alice),
            legacy.as_bytes(),
        );
        assert_eq!(status, 200, "{body}");
        assert!(body.contains("\"rotation\":\"stage3-signer\""), "{body}");
        let (status, _) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.2.0",
            Some(&alice),
            &signed_tar(&seed, "1.2.0", LIB),
        );
        assert_eq!(status, 403);
        let (status, body) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.2.0",
            Some(&alice),
            &signed_tar(&new_seed, "1.2.0", LIB),
        );
        assert_eq!(status, 201, "{body}");
        assert!(registry_audit_verify(&registry).is_ok());
        let _ = std::fs::remove_dir_all(&registry);
    }

    #[test]
    fn yank_unyank_and_audit_chain() {
        let registry = temp_registry("yank");
        let seed = [3u8; 32];
        let alice = registry_token_add(&registry, "alice").unwrap();
        let bob = registry_token_add(&registry, "bob").unwrap();
        for version in ["1.0.0", "1.1.0"] {
            let (status, body) = request(
                &registry,
                "PUT",
                &format!("/packages/mathx/{version}"),
                Some(&alice),
                &signed_tar(&seed, version, LIB),
            );
            assert_eq!(status, 201, "{body}");
        }
        // Non-owner cannot yank; owner can (idempotent).
        let (status, _) = request(
            &registry,
            "POST",
            "/packages/mathx/1.1.0/yank",
            Some(&bob),
            b"{}",
        );
        assert_eq!(status, 403);
        let (status, body) = request(
            &registry,
            "POST",
            "/packages/mathx/1.1.0/yank",
            Some(&alice),
            b"{}",
        );
        assert_eq!(status, 200, "{body}");
        let (status, _) = request(
            &registry,
            "POST",
            "/packages/mathx/1.1.0/yank",
            Some(&alice),
            b"{}",
        );
        assert_eq!(status, 200);

        // Index excludes the yanked version, lists it separately.
        let (status, body) = request(&registry, "GET", "/packages/mathx", None, b"");
        assert_eq!(status, 200);
        assert!(body.contains("\"versions\":[\"1.0.0\"]"), "{body}");
        assert!(body.contains("\"yanked\":[\"1.1.0\"]"), "{body}");
        // Metadata is still served, flagged yanked.
        let (status, body) = request(
            &registry,
            "GET",
            "/packages/mathx/1.1.0/yev-package.json",
            None,
            b"",
        );
        assert_eq!(status, 200);
        assert!(body.contains("\"yanked\":true"), "{body}");
        // Files are gone for normal downloads, available for
        // lockfile reproduction.
        let (status, _) = request(
            &registry,
            "GET",
            "/packages/mathx/1.1.0/files/src/lib.yev",
            None,
            b"",
        );
        assert_eq!(status, 410);
        let (status, body) = request(
            &registry,
            "GET",
            "/packages/mathx/1.1.0/files/src/lib.yev?allow-yanked=1",
            None,
            b"",
        );
        assert_eq!(status, 200);
        assert_eq!(body, LIB);
        // Local resolution refuses the yanked exact version and
        // picks the non-yanked latest.
        let err = resolve_in_registry(&registry, "mathx", Some("1.1.0")).unwrap_err();
        assert!(err.contains("yanked"), "{err}");
        let pkg = resolve_in_registry(&registry, "mathx", None).unwrap();
        assert_eq!(pkg.version, "1.0.0");

        // Unyank restores everything.
        let (status, _) = request(
            &registry,
            "POST",
            "/packages/mathx/1.1.0/unyank",
            Some(&alice),
            b"{}",
        );
        assert_eq!(status, 200);
        let pkg = resolve_in_registry(&registry, "mathx", None).unwrap();
        assert_eq!(pkg.version, "1.1.0");

        // Audit chain verifies, records publish/yank/auth, and
        // contains no token material.
        let entries = registry_audit_verify(&registry).unwrap();
        assert!(entries
            .iter()
            .any(|e| e.action == "publish" && e.result == "ok"));
        assert!(entries
            .iter()
            .any(|e| e.action == "yank" && e.result == "ok"));
        assert!(entries
            .iter()
            .any(|e| e.action == "yank" && e.result == "rejected"));
        let log = std::fs::read_to_string(registry.join(".registry/audit.log")).unwrap();
        assert!(!log.contains(&alice) && !log.contains(&bob));
        // Tampering breaks verification.
        let tampered = log.replacen("\"owner\":\"alice\"", "\"owner\":\"mallory\"", 1);
        std::fs::write(registry.join(".registry/audit.log"), tampered).unwrap();
        assert!(registry_audit_verify(&registry).is_err());

        let _ = std::fs::remove_dir_all(&registry);
    }

    #[test]
    fn tar_reader_refuses_unsafe_entries() {
        let good = tar_bytes(&[("src/lib.yev".to_string(), LIB.as_bytes().to_vec())]).unwrap();
        assert_eq!(parse_tar(&good).unwrap().len(), 1);
        // Corrupt a content byte: header checksum still passes
        // (it covers the header), so integrity is the file-hash
        // layer's job; corrupt the header instead.
        let mut bad_header = good.clone();
        bad_header[10] ^= 0xff;
        assert!(parse_tar(&bad_header).is_err());
        // Link typeflag with a fixed-up checksum is refused.
        let mut link = good.clone();
        link[156] = b'2';
        for byte in &mut link[148..156] {
            *byte = b' ';
        }
        let sum: u32 = link[..512].iter().map(|b| *b as u32).sum();
        link[148..156].copy_from_slice(format!("{sum:06o}\0 ").as_bytes());
        let err = parse_tar(&link).unwrap_err();
        assert!(err.contains("non-file"), "{err}");
        // Traversal path with a fixed-up checksum is refused.
        let mut traversal = good.clone();
        traversal[0..100].fill(0);
        traversal[0..9].copy_from_slice(b"../evil.y");
        for byte in &mut traversal[148..156] {
            *byte = b' ';
        }
        let sum: u32 = traversal[..512].iter().map(|b| *b as u32).sum();
        traversal[148..156].copy_from_slice(format!("{sum:06o}\0 ").as_bytes());
        let err = parse_tar(&traversal).unwrap_err();
        assert!(err.contains("unsafe path"), "{err}");
    }

    #[test]
    fn concurrent_handler_publish_race_and_download_count() {
        // Closure batch 8: the handler is called from
        // parallel threads (concurrent connections / h2
        // streams). Mutations serialize, so one publish
        // wins and the rest get the immutability refusal;
        // parallel reads count downloads exactly.
        let registry = temp_registry("concurrent");
        let alice = registry_token_add(&registry, "alice").unwrap();
        let tar = signed_tar(&[7u8; 32], "1.0.0", LIB);
        let statuses: Vec<u16> = std::thread::scope(|scope| {
            let handles: Vec<_> = (0..8)
                .map(|_| {
                    scope.spawn(|| {
                        request(
                            &registry,
                            "PUT",
                            "/packages/mathx/1.0.0",
                            Some(&alice),
                            &tar,
                        )
                        .0
                    })
                })
                .collect();
            handles.into_iter().map(|h| h.join().unwrap()).collect()
        });
        assert_eq!(
            statuses.iter().filter(|s| **s == 201).count(),
            1,
            "{statuses:?}"
        );
        assert_eq!(
            statuses.iter().filter(|s| **s == 409).count(),
            7,
            "{statuses:?}"
        );

        let statuses: Vec<u16> = std::thread::scope(|scope| {
            let handles: Vec<_> = (0..24)
                .map(|_| {
                    scope.spawn(|| {
                        request(
                            &registry,
                            "GET",
                            "/packages/mathx/1.0.0/yev-package.json",
                            None,
                            &[],
                        )
                        .0
                    })
                })
                .collect();
            handles.into_iter().map(|h| h.join().unwrap()).collect()
        });
        assert!(statuses.iter().all(|s| *s == 200), "{statuses:?}");
        assert_eq!(load_downloads(&registry).unwrap()["mathx"], 24);
        assert!(registry_audit_verify(&registry).is_ok());
    }

    #[test]
    fn closure9_content_coding_vectors() {
        // Vectors produced by Python zlib/gzip (independent
        // implementation), dynamic-Huffman blocks included.
        let hello = "hello yev registry\n".repeat(20);
        let zlib =
            hex_decode("78dacb48cdc9c957a84c2d53284a4dcf2c2e29aae4ca1815a28f1000d0608f5d").unwrap();
        assert_eq!(zlib_decompress(&zlib, 1 << 20).unwrap(), hello.as_bytes());
        let gzip = hex_decode(
            "1f8b0800000000000203cb48cdc9c957a84c2d53284a4dcf2c2e29aae4ca1815a28f1000\
             425e8bf47c010000",
        )
        .unwrap();
        assert_eq!(gzip_decompress(&gzip, 1 << 20).unwrap(), hello.as_bytes());
        // Multi-member gzip and the output cap.
        let mut two = gzip.clone();
        two.extend_from_slice(&gzip);
        assert_eq!(gzip_decompress(&two, 1 << 20).unwrap().len(), 760);
        assert!(gzip_decompress(&gzip, 100).is_err());
        let mut corrupt = gzip.clone();
        let last = corrupt.len() - 5;
        corrupt[last] ^= 0xff;
        assert!(gzip_decompress(&corrupt, 1 << 20).is_err());
        // Our compressor round-trips through our inflater and
        // actually shrinks repetitive data; stored/fixed/
        // dynamic decode paths are covered by the vectors
        // above and the round-trips below.
        for data in [
            Vec::new(),
            b"a".to_vec(),
            hello.as_bytes().to_vec(),
            (0..=255u8).cycle().take(100_000).collect::<Vec<u8>>(),
            (0..50_000u32)
                .map(|i| (i.wrapping_mul(2654435761) >> 24) as u8)
                .collect::<Vec<u8>>(),
        ] {
            assert_eq!(
                gzip_decompress(&gzip_compress(&data), 1 << 22).unwrap(),
                data
            );
            assert_eq!(
                zlib_decompress(&zlib_compress(&data), 1 << 22).unwrap(),
                data
            );
        }
        assert!(gzip_compress(hello.as_bytes()).len() < hello.len() / 2);
        assert!(decode_content_encoding("br", b"x", 100).is_err());
        assert_eq!(
            decode_content_encoding("gzip", &gzip, 1 << 20).unwrap(),
            hello.as_bytes()
        );
    }

    #[test]
    fn closure9_chunked_and_compressed_publish() {
        let registry = temp_registry("chunked");
        let alice = registry_token_add(&registry, "alice").unwrap();
        let tar = signed_tar(&[7u8; 32], "1.0.0", LIB);
        // gzip body, chunked framing with an extension and a
        // trailer, no Content-Length.
        let coded = gzip_compress(&tar);
        let mut raw = format!(
            "PUT /packages/mathx/1.0.0 HTTP/1.1\r\nHost: registry.test\r\n\
             Authorization: Bearer {alice}\r\nContent-Encoding: gzip\r\n\
             Transfer-Encoding: chunked\r\nConnection: close\r\n\r\n"
        )
        .into_bytes();
        let half = coded.len() / 2;
        raw.extend_from_slice(format!("{half:x};ext=1\r\n").as_bytes());
        raw.extend_from_slice(&coded[..half]);
        raw.extend_from_slice(b"\r\n");
        raw.extend_from_slice(format!("{:x}\r\n", coded.len() - half).as_bytes());
        raw.extend_from_slice(&coded[half..]);
        raw.extend_from_slice(b"\r\n0\r\nX-Trailer: done\r\n\r\n");
        let response = registry_handle_request(&registry, &raw);
        let text = String::from_utf8_lossy(&response);
        assert!(text.starts_with("HTTP/1.1 201"), "{text}");
        // Both framings together are refused (smuggling shape).
        let mut raw = format!(
            "PUT /packages/mathx/1.0.1 HTTP/1.1\r\nHost: registry.test\r\n\
             Authorization: Bearer {alice}\r\nContent-Length: 3\r\n\
             Transfer-Encoding: chunked\r\n\r\n0\r\n\r\n"
        )
        .into_bytes();
        raw.extend_from_slice(b"abc");
        let response = registry_handle_request(&registry, &raw);
        assert!(
            String::from_utf8_lossy(&response).starts_with("HTTP/1.1 400"),
            "{}",
            String::from_utf8_lossy(&response)
        );
        // Unknown content coding is 415, not a silent pass.
        let (status, _) = {
            let raw = format!(
                "POST /packages/mathx/1.0.0/yank HTTP/1.1\r\nHost: registry.test\r\n\
                 Authorization: Bearer {alice}\r\nContent-Encoding: br\r\n\
                 Content-Length: 2\r\n\r\n{{}}"
            );
            let response = registry_handle_request(&registry, raw.as_bytes());
            let text = String::from_utf8_lossy(&response).to_string();
            (
                text.split_whitespace()
                    .nth(1)
                    .and_then(|s| s.parse::<u16>().ok())
                    .unwrap_or(0),
                text,
            )
        };
        assert_eq!(status, 415);
    }

    #[test]
    fn closure9_keep_alive_and_gzip_response() {
        let registry = temp_registry("keepalive");
        let alice = registry_token_add(&registry, "alice").unwrap();
        let big_lib = format!("// {}\n{LIB}", "padding ".repeat(200));
        let tar = signed_tar(&[7u8; 32], "1.0.0", &big_lib);
        let (status, body) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.0.0",
            Some(&alice),
            &tar,
        );
        assert_eq!(status, 201, "{body}");
        let raw = |head: &str| {
            registry_handle_request(
                &registry,
                format!("GET /packages/mathx/1.0.0/files/src/lib.yev {head}\r\nHost: registry.test\r\nAccept-Encoding: gzip\r\n\r\n")
                    .as_bytes(),
            )
        };
        // HTTP/1.1 default: keep-alive, gzip body that
        // inflates to the file, Vary stated.
        let response = raw("HTTP/1.1");
        let split = find_subslice(&response, b"\r\n\r\n").unwrap();
        let head = String::from_utf8_lossy(&response[..split]).to_string();
        assert!(head.contains("Connection: keep-alive"), "{head}");
        assert!(head.contains("Content-Encoding: gzip"), "{head}");
        assert!(head.contains("Vary: Accept-Encoding"), "{head}");
        assert_eq!(
            gzip_decompress(&response[split + 4..], 1 << 20).unwrap(),
            big_lib.as_bytes()
        );
        // Explicit close and HTTP/1.0 default close; HTTP/1.0
        // with keep-alive stays open.
        let response = registry_handle_request(
            &registry,
            b"GET / HTTP/1.1\r\nHost: registry.test\r\nConnection: close\r\n\r\n",
        );
        assert!(String::from_utf8_lossy(&response).contains("Connection: close"));
        let response =
            registry_handle_request(&registry, b"GET / HTTP/1.0\r\nHost: registry.test\r\n\r\n");
        assert!(String::from_utf8_lossy(&response).contains("Connection: close"));
        let response = registry_handle_request(
            &registry,
            b"GET / HTTP/1.0\r\nHost: registry.test\r\nConnection: keep-alive\r\n\r\n",
        );
        assert!(String::from_utf8_lossy(&response).contains("Connection: keep-alive"));
        // q=0 refuses the coding.
        let response = registry_handle_request(
            &registry,
            b"GET /packages/mathx/1.0.0/files/src/lib.yev HTTP/1.1\r\nHost: registry.test\r\nAccept-Encoding: gzip;q=0\r\nConnection: close\r\n\r\n",
        );
        assert!(!String::from_utf8_lossy(&response).contains("Content-Encoding"));
    }

    #[test]
    fn closure9_pbkdf2_and_totp_vectors() {
        // RFC 7914 PBKDF2-HMAC-SHA256 vector.
        assert_eq!(
            hex_encode(&pbkdf2_hmac_sha256(b"password", b"salt", 1)),
            "120fb6cffcf8b32c43e7225256c4f837a86548c92ccc35480805987cb70be17b"
        );
        assert_eq!(
            hex_encode(&pbkdf2_hmac_sha256(b"password", b"salt", 4096)),
            "c5e478d59288c841aa530db6845c4c8d962893a001ce4e11a4963873aa98134a"
        );
        // TOTP: fixed secret/counter checked against an
        // independent HMAC-SHA-256 computation in the check
        // script; here the window and replay rules.
        let secret = hex_encode(b"12345678901234567890");
        let now = 1_700_000_000u64;
        let counter = now / 30;
        let mac = hmac_sha256(b"12345678901234567890", &counter.to_be_bytes());
        let offset = (mac[31] & 0x0f) as usize;
        let value = ((mac[offset] as u32 & 0x7f) << 24)
            | ((mac[offset + 1] as u32) << 16)
            | ((mac[offset + 2] as u32) << 8)
            | mac[offset + 3] as u32;
        let code = format!("{:06}", value % 1_000_000);
        assert_eq!(totp_match(&secret, &code, now), Some(counter));
        assert_eq!(totp_match(&secret, "000000", now), None);
        assert_eq!(base32_encode(b"12345678901234567890").len(), 32);
    }

    #[test]
    fn closure9_self_service_account_flow() {
        std::env::set_var("YEV_REGISTRY_SIGNUP", "1");
        let registry = temp_registry("accounts");
        let post = |path: &str, body: &str| request(&registry, "POST", path, None, body.as_bytes());
        let (status, body) = post(
            "/accounts/signup",
            "{\"username\":\"carol\",\"email\":\"carol@example.com\",\
             \"password\":\"correct horse battery\"}",
        );
        assert_eq!(status, 201, "{body}");
        // Duplicate and weak-password refusals.
        let (status, _) = post(
            "/accounts/signup",
            "{\"username\":\"carol\",\"email\":\"other@example.com\",\
             \"password\":\"correct horse battery\"}",
        );
        assert_eq!(status, 409);
        let (status, _) = post(
            "/accounts/signup",
            "{\"username\":\"dave\",\"email\":\"dave@example.com\",\"password\":\"short\"}",
        );
        assert_eq!(status, 400);
        // Login before verification fails generically; the
        // verification token is only in the mail spool.
        let (status, _) = post(
            "/accounts/login",
            "{\"username\":\"carol\",\"password\":\"correct horse battery\"}",
        );
        assert_eq!(status, 401);
        let spool = std::fs::read_to_string(registry.join(".registry/mail-outbox.jsonl")).unwrap();
        let token = spool
            .split("\"token\":\"")
            .nth(1)
            .and_then(|rest| rest.split('"').next())
            .unwrap()
            .to_string();
        assert!(!body.contains(&token));
        let (status, body) = post(
            "/accounts/verify",
            &format!("{{\"username\":\"carol\",\"token\":\"{token}\"}}"),
        );
        assert_eq!(status, 200, "{body}");
        let issued = body
            .split("\"token\":\"")
            .nth(1)
            .and_then(|rest| rest.split('"').next())
            .unwrap()
            .to_string();
        // The issued token publishes like an operator token.
        let tar = signed_tar(&[9u8; 32], "1.0.0", LIB);
        let (status, body) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.0.0",
            Some(&issued),
            &tar,
        );
        assert_eq!(status, 201, "{body}");
        // Wrong password, then login, then reset revokes.
        let (status, _) = post(
            "/accounts/login",
            "{\"username\":\"carol\",\"password\":\"wrong password here\"}",
        );
        assert_eq!(status, 401);
        let (status, body) = post(
            "/accounts/login",
            "{\"username\":\"carol\",\"password\":\"correct horse battery\"}",
        );
        assert_eq!(status, 200, "{body}");
        let (status, _) = post("/accounts/password-reset", "{\"username\":\"carol\"}");
        assert_eq!(status, 202);
        let (status, _) = post("/accounts/password-reset", "{\"username\":\"nobody\"}");
        assert_eq!(status, 202);
        let spool = std::fs::read_to_string(registry.join(".registry/mail-outbox.jsonl")).unwrap();
        let reset = spool
            .lines()
            .last()
            .and_then(|line| line.split("\"token\":\"").nth(1))
            .and_then(|rest| rest.split('"').next())
            .unwrap()
            .to_string();
        let (status, body) = post(
            "/accounts/password-reset/confirm",
            &format!(
                "{{\"username\":\"carol\",\"token\":\"{reset}\",\
                 \"password\":\"a brand new password\"}}"
            ),
        );
        assert_eq!(status, 200, "{body}");
        // Old token revoked by the reset; new password works.
        let (status, _) = request(&registry, "GET", "/accounts/me", Some(&issued), &[]);
        assert_eq!(status, 401);
        let (status, _) = post(
            "/accounts/login",
            "{\"username\":\"carol\",\"password\":\"a brand new password\"}",
        );
        assert_eq!(status, 200);
        assert!(registry_audit_verify(&registry).is_ok());
        let audit = std::fs::read_to_string(registry.join(".registry/audit.log")).unwrap();
        assert!(!audit.contains("correct horse"));
        assert!(!audit.contains(&issued));
    }

    #[test]
    fn closure9_transparency_checkpoint_and_witness() {
        let registry = temp_registry("transparency");
        let alice = registry_token_add(&registry, "alice").unwrap();
        let tar = signed_tar(&[7u8; 32], "1.0.0", LIB);
        let (status, _) = request(
            &registry,
            "PUT",
            "/packages/mathx/1.0.0",
            Some(&alice),
            &tar,
        );
        assert_eq!(status, 201);
        let public = registry_witness_init(&registry).unwrap();
        assert!(registry_witness_init(&registry).is_err());
        let checkpoint = registry_checkpoint_json(&registry).unwrap();
        let json = parse_json(&checkpoint).unwrap();
        let entries = json.get("entries").and_then(Json::as_u64).unwrap();
        let head = json.get("head").and_then(Json::as_str).unwrap().to_string();
        let root = json.get("root").and_then(Json::as_str).unwrap().to_string();
        let ts = json.get("ts").and_then(Json::as_u64).unwrap();
        assert_eq!(
            json.get("signer").and_then(Json::as_str),
            Some(public.as_str())
        );
        let message = registry_checkpoint_message(entries, &head, &root, ts);
        let signer: [u8; 32] = hex_decode(&public).unwrap().try_into().unwrap();
        let signature: [u8; 64] = hex_decode(json.get("signature").and_then(Json::as_str).unwrap())
            .unwrap()
            .try_into()
            .unwrap();
        assert!(ed25519_verify(&signer, message.as_bytes(), &signature));
        // Inclusion proof folds to the root for every entry.
        let hashes = registry_audit_hashes(&registry).unwrap();
        assert_eq!(hashes.len() as u64, entries);
        for (index, hash) in hashes.iter().enumerate() {
            let mut current = merkle_leaf_hash(hash);
            for (sibling, sibling_is_left) in merkle_proof_of(&hashes, index) {
                current = if sibling_is_left {
                    merkle_node_hash(&sibling, &current)
                } else {
                    merkle_node_hash(&current, &sibling)
                };
            }
            assert_eq!(current, root, "proof for seq {}", index + 1);
        }
        // A witness cosigns; a forked head is refused.
        let witness_seed = [42u8; 32];
        let witness = hex_encode(&ed25519_public_key(&witness_seed));
        let body = format!(
            "{{\"entries\":{entries},\"head\":\"{head}\",\"root\":\"{root}\",\
             \"ts\":{ts},\"witness\":\"{witness}\",\"name\":\"test-witness\",\
             \"signature\":\"{}\"}}",
            hex_encode(&ed25519_sign(&witness_seed, message.as_bytes()))
        );
        let (status, response) = request(
            &registry,
            "POST",
            "/transparency/witness",
            None,
            body.as_bytes(),
        );
        assert_eq!(status, 201, "{response}");
        let checkpoint = registry_checkpoint_json(&registry).unwrap();
        assert!(checkpoint.contains(&witness), "{checkpoint}");
        let forked_root = sha256_hex(b"fork");
        let fork_message = registry_checkpoint_message(entries, &head, &forked_root, ts);
        let body = format!(
            "{{\"entries\":{entries},\"head\":\"{head}\",\"root\":\"{forked_root}\",\
             \"ts\":{ts},\"witness\":\"{witness}\",\
             \"signature\":\"{}\"}}",
            hex_encode(&ed25519_sign(&witness_seed, fork_message.as_bytes()))
        );
        let (status, _) = request(
            &registry,
            "POST",
            "/transparency/witness",
            None,
            body.as_bytes(),
        );
        assert_eq!(status, 422);
    }
}

#[cfg(test)]
mod pkg9_tests {
    use super::*;
    use std::cmp::Ordering;

    #[test]
    fn semver_precedence_chain() {
        // The semver 2.0.0 spec ordering example.
        let chain = [
            "1.0.0-alpha",
            "1.0.0-alpha.1",
            "1.0.0-alpha.beta",
            "1.0.0-beta",
            "1.0.0-beta.2",
            "1.0.0-beta.11",
            "1.0.0-rc.1",
            "1.0.0",
        ];
        for pair in chain.windows(2) {
            assert_eq!(
                compare_versions(pair[0], pair[1]),
                Ordering::Less,
                "{} < {}",
                pair[0],
                pair[1]
            );
            assert_eq!(compare_versions(pair[1], pair[0]), Ordering::Greater);
        }
        assert_eq!(compare_versions("1.10.0", "1.9.0"), Ordering::Greater);
        assert_eq!(compare_versions("2.0.0-alpha", "1.9.9"), Ordering::Greater);
        // Build metadata does not affect precedence (lexical tiebreak
        // only keeps the order total).
        let a = parse_semver("1.0.0+build.1").unwrap();
        let b = parse_semver("1.0.0+build.2").unwrap();
        assert_eq!(compare_semver(&a, &b), Ordering::Equal);
        assert!(parse_semver("1.0").is_none());
        assert!(parse_semver("01.0.0").is_none());
        assert!(parse_semver("1.0.0-").is_none());
        assert!(parse_semver("1.0.0-alpha..1").is_none());
    }

    #[test]
    fn requirement_matching() {
        let cases: &[(&str, &str, bool)] = &[
            ("1.2.3", "1.2.3", true),
            ("1.2.3", "1.2.4", false),
            ("=1.2.3", "1.2.3", true),
            ("^1.2.3", "1.9.9", true),
            ("^1.2.3", "2.0.0", false),
            ("^1.2.3", "1.2.2", false),
            ("^0.2.3", "0.2.9", true),
            ("^0.2.3", "0.3.0", false),
            ("^0.0.3", "0.0.3", true),
            ("^0.0.3", "0.0.4", false),
            ("^0.0", "0.0.9", true),
            ("^0.0", "0.1.0", false),
            ("^0", "0.9.9", true),
            ("^0", "1.0.0", false),
            ("~1.2.3", "1.2.9", true),
            ("~1.2.3", "1.3.0", false),
            ("~1.2", "1.2.0", true),
            ("~1.2", "1.3.0", false),
            ("~1", "1.9.0", true),
            ("~1", "2.0.0", false),
            (">=1.2.0, <2.0.0", "1.5.0", true),
            (">=1.2.0 <2.0.0", "2.0.0", false),
            (">1.2.3", "1.2.3", false),
            ("<=1.2.3", "1.2.3", true),
            ("1.2", "1.2.7", true),
            ("1.2", "1.3.0", false),
            ("1", "1.9.9", true),
            ("1", "2.0.0", false),
            ("1.2.x", "1.2.9", true),
            ("1.x", "1.9.0", true),
            ("1.x", "2.0.0", false),
            ("*", "3.4.5", true),
            ("*", "3.4.5-beta", false),
            // Prereleases: only when the requirement mentions one
            // of the same core.
            ("^1.0.0", "1.5.0-beta", false),
            ("^1.0.0", "2.0.0-alpha", false),
            ("^1.0.0-beta", "1.0.0-rc.1", true),
            ("^1.0.0-beta", "1.0.0", true),
            ("^1.0.0-beta", "1.2.0-beta", false),
            ("1.0.0-beta", "1.0.0-beta", true),
            // Closure stage 9: hyphen ranges and || alternation.
            ("1.2.3 - 2.3.4", "2.3.4", true),
            ("1.2.3 - 2.3.4", "2.3.5", false),
            ("1.2 - 2.3", "2.3.9", true),
            ("1.2 - 2.3", "2.4.0", false),
            ("^1.0.0 || ^3.0.0", "3.1.0", true),
            ("^1.0.0 || ^3.0.0", "2.0.0", false),
            (">=1.0.0-alpha, <1.0.0", "1.0.0-rc.1", true),
        ];
        for (req, version, expected) in cases {
            assert_eq!(
                requirement_matches(req, version),
                *expected,
                "{req} vs {version}"
            );
        }
        for bad in [
            "^", ">=1.2", "1.2.3.4", "^x.y", "=>1.0.0", "~1.2.3.4", "1.2.3 ||", "1.2.3 -",
        ] {
            assert!(parse_requirement(bad).is_err(), "{bad} must be invalid");
        }
    }

    #[test]
    fn best_and_latest_skip_prereleases() {
        let versions: Vec<String> = ["1.0.0", "1.2.0", "2.0.0-alpha", "1.2.1-beta"]
            .iter()
            .map(|s| s.to_string())
            .collect();
        assert_eq!(
            best_satisfying(&versions, &["^1.0.0"]).map(|s| s.as_str()),
            Some("1.2.0")
        );
        assert_eq!(latest_version(&versions).map(|s| s.as_str()), Some("1.2.0"));
        let pre_only: Vec<String> = vec!["0.1.0-alpha".into(), "0.1.0-beta".into()];
        assert_eq!(
            latest_version(&pre_only).map(|s| s.as_str()),
            Some("0.1.0-beta")
        );
        // Unification: intersection of two requirements.
        let versions: Vec<String> = ["1.2.0", "1.5.0", "1.9.0", "2.0.0"]
            .iter()
            .map(|s| s.to_string())
            .collect();
        assert_eq!(
            best_satisfying(&versions, &["^1.0.0", "<1.6.0"]).map(|s| s.as_str()),
            Some("1.5.0")
        );
        assert!(best_satisfying(&versions, &["^1.0.0", "^2.0.0"]).is_none());
    }

    #[test]
    fn lockfile_parse_v1_v2_and_tamper_shapes() {
        let v2 = "# yev.lock - generated by yevc\nlock-version = \"2\"\nname = \"app\"\n\
                  version = \"0.1.0\"\nentry-hash = \"abc\"\n\
                  dependency = \"mathx 1.2.0 deadbeef\"\n\
                  dependency-sha256 = \"mathx 0000000000000000000000000000000000000000000000000000000000000000\"\n\
                  dependency-signer = \"mathx aabb\"\nmember = \"lib 0.3.0\"\n";
        let lock = parse_lockfile(v2).unwrap();
        assert_eq!(lock.lock_version, 2);
        assert_eq!(lock.members, vec![("lib".to_string(), "0.3.0".to_string())]);
        let pin = lock.pin("mathx").unwrap();
        assert_eq!(pin.version, "1.2.0");
        assert!(pin.sha256.is_some());
        assert_eq!(pin.signer.as_deref(), Some("aabb"));
        let v1 = "name = \"app\"\nversion = \"0.1.0\"\ndependency = \"mathx 1.0.0 abc\"\n";
        let lock = parse_lockfile(v1).unwrap();
        assert_eq!(lock.lock_version, 1);
        assert!(lock.pin("mathx").unwrap().sha256.is_none());
        // Duplicate and orphan pins are refused.
        assert!(
            parse_lockfile("dependency = \"a 1.0.0 x\"\ndependency = \"a 1.0.0 y\"\n").is_err()
        );
        assert!(parse_lockfile(
            "dependency-sha256 = \"a 0000000000000000000000000000000000000000000000000000000000000000\"\n"
        )
        .is_err());
        assert!(parse_lockfile("dependency = \"../evil 1.0.0 x\"\n").is_err());
        assert!(parse_lockfile("not a lock line\n").is_err());
    }

    #[test]
    fn manifest_workspace_path_and_duplicates() {
        let m = parse_manifest("[workspace]\nmembers = [\n  \"crates/a\",\n  \"crates/b\",\n]\n")
            .unwrap();
        assert_eq!(m.workspace_members, vec!["crates/a", "crates/b"]);
        let m = parse_manifest(
            "[package]\nname = \"app\"\nversion = \"0.1.0\"\nentry = \"src/main.yev\"\n\
             [dependencies]\nmathx = { version = \"^0.3.0\", path = \"../mathx\" }\n\
             ext = \"^1.0.0\"\nlocal = { path = \"../local\" }\n",
        )
        .unwrap();
        assert_eq!(m.path_dependency("mathx"), Some("../mathx"));
        assert_eq!(m.path_dependency("local"), Some("../local"));
        assert_eq!(
            m.dependencies.iter().find(|(n, _)| n == "local").unwrap().1,
            "*"
        );
        assert!(validate_manifest_basic(&m, true).is_ok());
        assert!(validate_publishable(&m).is_err()); // path-only `local`
                                                    // Duplicate dependency keys are an error, not an overwrite.
        assert!(parse_manifest("[dependencies]\na = \"1.0.0\"\na = \"2.0.0\"\n").is_err());
        // Unknown inline-table keys are an error.
        assert!(parse_manifest("[dependencies]\na = { git = \"https://x\" }\n").is_err());
        // A range requirement validates; a malformed one does not.
        let m = parse_manifest("[dependencies]\na = \"^1.0.0\"\n").unwrap();
        assert!(validate_manifest_basic(&m, false).is_ok());
        let m = parse_manifest("[dependencies]\na = \"^^1\"\n").unwrap();
        assert!(validate_manifest_basic(&m, false).is_err());
    }
}

#[cfg(test)]
mod closure12_stage9_tests {
    use super::*;

    #[test]
    fn cfg_target_expressions_validate_and_match() {
        assert_eq!(
            validate_target("'cfg(unix)'").unwrap(),
            "cfg(unix)".to_string()
        );
        assert!(validate_target("plan9").is_err());
        assert!(validate_target("'cfg(plan9)'").is_err());
        assert!(validate_target("'cfg(target_os = \"plan9\")'").is_err());
        assert_eq!(host_target_matches("cfg(unix)"), cfg!(unix));
        assert_eq!(
            host_target_matches("cfg(all(unix, not(windows)))"),
            cfg!(unix)
        );
        assert_eq!(
            host_target_matches("cfg(any(windows, unix))"),
            cfg!(any(windows, unix))
        );
    }

    #[test]
    fn feature_members_dep_feature_weak_and_implicit() {
        let manifest = parse_manifest(
            "[package]\nname = \"featlib\"\nversion = \"1.0.0\"\n\
             [dependencies]\n\
             optlib = { version = \"^1.0.0\", optional = true }\n\
             [features]\ndefault = []\n\
             extra = [\"optlib/extra\"]\n\
             weakonly = [\"optlib?/extra\"]\n",
        )
        .unwrap();
        let strong = expand_features(&manifest, &["extra".into()], true).unwrap();
        assert!(strong.optionals.contains("optlib"));
        assert_eq!(
            strong.dep_features,
            vec![("optlib".to_string(), "extra".to_string())]
        );
        let weak = expand_features(&manifest, &["weakonly".into()], true).unwrap();
        assert!(weak.optionals.is_empty());
        assert_eq!(weak.dep_features.len(), 1);
        // Implicit feature named after the optional dependency.
        let implicit = expand_features(&manifest, &["optlib".into()], true).unwrap();
        assert!(implicit.optionals.contains("optlib"));
        // dep: syntax disables the implicit feature.
        let manifest = parse_manifest(
            "[package]\nname = \"featlib\"\nversion = \"1.0.0\"\n\
             [dependencies]\n\
             optlib = { version = \"^1.0.0\", optional = true }\n\
             [features]\ndefault = []\nextra = [\"dep:optlib\"]\n",
        )
        .unwrap();
        assert!(expand_features(&manifest, &["optlib".into()], true).is_err());
    }

    #[test]
    fn closure16_target_dev_dependencies_and_cli_dep_feature() {
        // [target.*.dev-dependencies]: host-matching joins
        // dev_dependencies, non-matching is validated and
        // excluded, unknown target and duplicates error.
        let manifest = parse_manifest(
            "[package]\nname = \"app\"\nversion = \"1.0.0\"\n\
             [dev-dependencies]\nplain = \"^1.0.0\"\n\
             [target.unix.dev-dependencies]\nunixdev = \"^2.0.0\"\n\
             [target.windows.dev-dependencies]\nwinedev = { version = \"^3.0.0\" }\n",
        )
        .unwrap();
        let dev: Vec<&str> = manifest
            .dev_dependencies
            .iter()
            .map(|(n, _)| n.as_str())
            .collect();
        assert!(dev.contains(&"plain"), "{dev:?}");
        assert_eq!(dev.contains(&"unixdev"), cfg!(unix), "{dev:?}");
        assert_eq!(dev.contains(&"winedev"), cfg!(windows), "{dev:?}");
        assert!(manifest.dependencies.is_empty());
        // Closure18: dev-dependency paths are recorded
        // (plain and host-matching target), by alias.
        let manifest = parse_manifest(
            "[package]\nname = \"app\"\nversion = \"1.0.0\"\n\
             [dev-dependencies]\nhelper = { path = \"../helper\" }\n\
             alias = { package = \"helper\", path = \"../helper\" }\n\
             [target.unix.dev-dependencies]\nunixdev = { path = \"../unixdev\" }\n",
        )
        .unwrap();
        assert_eq!(manifest.dev_path_dependency("helper"), Some("../helper"));
        assert_eq!(manifest.dev_path_dependency("alias"), Some("../helper"));
        assert_eq!(manifest.real_dependency_name("alias"), "helper");
        assert_eq!(
            manifest.dev_path_dependency("unixdev").is_some(),
            cfg!(unix)
        );
        assert!(manifest.path_dependency("helper").is_none());
        assert!(parse_manifest("[target.plan9.dev-dependencies]\nx = \"^1.0.0\"\n").is_err());
        assert!(parse_manifest(
            "[dev-dependencies]\nx = \"^1.0.0\"\n\
             [target.unix.dev-dependencies]\nx = \"^2.0.0\"\n"
        )
        .is_err());
        // Command-line dep/feature requests expand exactly
        // like feature members; unknown deps refuse.
        let manifest = parse_manifest(
            "[package]\nname = \"featlib\"\nversion = \"1.0.0\"\n\
             [dependencies]\n\
             optlib = { version = \"^1.0.0\", optional = true }\n\
             [features]\ndefault = []\n",
        )
        .unwrap();
        let strong = expand_features(&manifest, &["optlib/extra".into()], true).unwrap();
        assert!(strong.optionals.contains("optlib"));
        assert_eq!(
            strong.dep_features,
            vec![("optlib".to_string(), "extra".to_string())]
        );
        let weak = expand_features(&manifest, &["optlib?/extra".into()], true).unwrap();
        assert!(weak.optionals.is_empty());
        assert_eq!(weak.dep_features.len(), 1);
        assert!(expand_features(&manifest, &["nope/extra".into()], true).is_err());
        assert!(expand_features(&manifest, &["optlib/".into()], true).is_err());
        // Closure19: workspace-inherited dev-dependencies
        // are recorded, never as normal dependencies.
        // Closure23: a target-section inheritance is
        // recorded target-keyed for every platform (it
        // inherits and pins for its target), not in the
        // plain inherited list.
        let manifest = parse_manifest(
            "[package]\nname = \"app\"\nversion = \"1.0.0\"\n\
             [dev-dependencies]\nhelper = { workspace = true }\n\
             [target.unix.dev-dependencies]\nunixdev = { workspace = true }\n",
        )
        .unwrap();
        assert!(manifest
            .inherited_dev_dependencies
            .contains(&"helper".to_string()));
        assert!(manifest
            .inherited_target_dev_dependencies
            .contains(&("unix".to_string(), "unixdev".to_string())));
        assert!(!manifest
            .inherited_dev_dependencies
            .contains(&"unixdev".to_string()));
        assert!(manifest.inherited_dependencies.is_empty());
        assert!(manifest.dependencies.is_empty());
        assert!(manifest.dev_path_dependency("helper").is_none());
    }

    #[test]
    fn closure17_renamed_dependencies() {
        // alias = { package = "real", ... }: the alias is
        // the declared/import/feature name, the real name
        // resolves. Two aliases of one package coexist.
        let manifest = parse_manifest(
            "[package]\nname = \"app\"\nversion = \"1.0.0\"\n\
             [dependencies]\n\
             old = { package = \"lib\", version = \"^1.0.0\" }\n\
             new = { package = \"lib\", version = \"^2.0.0\", optional = true }\n\
             plain = \"^1.0.0\"\n\
             [features]\ndefault = []\nnext = [\"dep:new\"]\n",
        )
        .unwrap();
        assert_eq!(manifest.real_dependency_name("old"), "lib");
        assert_eq!(manifest.real_dependency_name("new"), "lib");
        assert_eq!(manifest.real_dependency_name("plain"), "plain");
        // Invalid real names refuse by name.
        assert!(parse_manifest(
            "[dependencies]\nx = { package = \"../evil\", version = \"1.0.0\" }\n"
        )
        .is_err());
        // set_dependency_text moves only the version inside
        // a renamed inline table.
        let text =
            "[dependencies]\nold = { package = \"lib\", version = \"1.0.0\", optional = true }\n";
        let updated = set_dependency_text(text, "old", "1.1.0");
        assert!(updated.contains("package = \"lib\""), "{updated}");
        assert!(updated.contains("version = \"1.1.0\""), "{updated}");
        assert!(updated.contains("optional = true"), "{updated}");
    }

    #[test]
    fn closure21_dev_lock_and_cli_features() {
        // Dev-dependency feature requests are recorded
        // apart from normal declarations, so a dev
        // declaration cannot change a normal build's
        // default-features unification.
        let manifest = parse_manifest(
            "[package]\nname = \"app\"\nversion = \"1.0.0\"\n\
             [dependencies]\n\
             lib = { version = \"^1.0.0\", default-features = false }\n\
             [dev-dependencies]\n\
             lib = { version = \"^1.0.0\", features = [\"extra\"] }\n\
             helper = { version = \"^2.0.0\", optional = true, features = [\"fast\"] }\n",
        )
        .unwrap();
        let (features, allow_default) = manifest.dep_feature_request("lib");
        assert!(features.is_empty() && !allow_default);
        let (features, allow_default) = manifest.dep_feature_request_dev("lib", true);
        assert_eq!(features, vec!["extra".to_string()]);
        assert!(allow_default);
        assert_eq!(manifest.dev_optional_names, vec!["helper".to_string()]);
        // CLI dep/feature may name a dev-dependency;
        // weak form requires it to be optional.
        let strong = expand_features(&manifest, &["helper/fast".into()], true).unwrap();
        assert!(strong.optionals.contains("helper"));
        assert_eq!(
            strong.dep_features,
            vec![("helper".to_string(), "fast".to_string())]
        );
        let weak = expand_features(&manifest, &["helper?/fast".into()], true).unwrap();
        assert!(weak.optionals.is_empty());
        assert!(expand_features(&manifest, &["lib?/extra".into()], true).is_err());
        // Dev lock pins parse marked dev, share the
        // duplicate rule with normal pins, and their
        // sha256 lines address the dev pin even when
        // the same name is pinned normally too.
        let sha = "a".repeat(64);
        let lock = parse_lockfile(&format!(
            "lock-version = \"2\"\nname = \"app\"\nversion = \"1.0.0\"\n\
             dependency = \"lib 1.0.0 abc\"\n\
             dependency-sha256 = \"lib {sha}\"\n\
             dev-dependency = \"helper 2.0.0 def\"\n\
             dev-dependency-sha256 = \"helper {sha}\"\n\
             dev-dependency = \"lib 2.0.0 ghi\"\n\
             dev-dependency-sha256 = \"lib {sha}\"\n"
        ))
        .unwrap();
        assert_eq!(lock.deps.len(), 3);
        assert!(!lock.pin_version("lib", "1.0.0").unwrap().dev);
        assert!(lock.pin_version("helper", "2.0.0").unwrap().dev);
        assert!(lock.pin_version("lib", "2.0.0").unwrap().dev);
        assert!(lock
            .deps
            .iter()
            .all(|pin| pin.sha256.as_deref() == Some(sha.as_str())));
        assert!(parse_lockfile(
            "dependency = \"lib 1.0.0 abc\"\ndev-dependency = \"lib 1.0.0 abc\"\n"
        )
        .is_err());
        assert!(parse_lockfile(&format!("dev-dependency-sha256 = \"ghost {sha}\"\n")).is_err());
        // add --dev --features text editing, and
        // removing from the dev section only.
        let text = "[package]\nname = \"app\"\n\n[dependencies]\nlib = \"^1.0.0\"\n";
        let text = set_dependency_text_full(
            text,
            "helper",
            "^2.0.0",
            "dev-dependencies",
            Some(&["fast".to_string(), "extra".to_string()]),
            Some(true),
            Some(false),
        );
        assert!(text.contains("[dev-dependencies]"), "{text}");
        assert!(
            text.contains(
                "helper = { version = \"^2.0.0\", features = [\"fast\", \"extra\"], optional = true, default-features = false }"
            ),
            "{text}"
        );
        let manifest = parse_manifest(&text).unwrap();
        assert_eq!(manifest.dev_optional_names, vec!["helper".to_string()]);
        let (features, allow_default) = manifest.dep_feature_request_dev("helper", true);
        assert_eq!(features, vec!["fast".to_string(), "extra".to_string()]);
        assert!(!allow_default);
        let removed = remove_dependency_text_section(&text, "helper", "dev-dependencies").unwrap();
        assert!(!removed.contains("helper"), "{removed}");
        assert!(removed.contains("lib"), "{removed}");
        assert!(remove_dependency_text_section(&text, "lib", "dev-dependencies").is_none());
    }

    #[test]
    fn closure22_build_optional_workspace_and_scopes() {
        // Build-dependencies parse apart from normal/dev,
        // target build-deps join when host-matching, and
        // feature requests stay per scope.
        let manifest = parse_manifest(
            "[package]\nname = \"app\"\nversion = \"1.0.0\"\n\
             [dependencies]\n\
             lib = { version = \"^1.0.0\", default-features = false }\n\
             opt = { version = \"^1.0.0\", optional = true }\n\
             [build-dependencies]\n\
             lib = { version = \"^1.0.0\", features = [\"extra\"] }\n\
             tool = { version = \"^2.0.0\", optional = true, path = \"../tool\" }\n\
             [target.unix.build-dependencies]\n\
             unixtool = \"^3.0.0\"\n\
             [target.windows.build-dependencies]\n\
             wintool = \"^3.0.0\"\n",
        )
        .unwrap();
        let (features, allow_default) = manifest.dep_feature_request_scope("lib", SCOPE_NORMAL);
        assert!(features.is_empty() && !allow_default);
        let (features, allow_default) = manifest.dep_feature_request_scope("lib", SCOPE_BUILD);
        assert_eq!(features, vec!["extra".to_string()]);
        assert!(allow_default);
        assert_eq!(manifest.build_optional_names, vec!["tool".to_string()]);
        assert_eq!(manifest.build_path_dependency("tool"), Some("../tool"));
        assert!(manifest
            .build_dependencies
            .iter()
            .any(|(n, _)| n == "unixtool"));
        assert!(!manifest
            .build_dependencies
            .iter()
            .any(|(n, _)| n == "wintool"));
        assert_eq!(
            optional_declarations(&manifest, true),
            vec![("opt".to_string(), "^1.0.0".to_string(), None)]
        );
        // Closure23: the non-host target build
        // declaration is stored for pinning, not dropped.
        assert!(manifest
            .target_build_dependencies
            .iter()
            .any(|(t, n, _, _)| t == "windows" && n == "wintool"));
        // CLI dep/feature may name a build-dependency.
        let strong = expand_features(&manifest, &["tool/fast".into()], true).unwrap();
        assert!(strong.optionals.contains("tool"));
        // Workspace root feature/default/optional
        // requests are recorded for inheritance.
        let root = parse_manifest(
            "[workspace]\nmembers = [\"member\"]\n\
             [workspace.dependencies]\n\
             lib = { version = \"^1.0.0\", features = [\"extra\"], \
             default-features = false, optional = true }\n",
        )
        .unwrap();
        assert_eq!(
            root.workspace_dep_features,
            vec![("lib".to_string(), vec!["extra".to_string()], false, true)]
        );
        // Build/optional lock pins parse marked, share
        // the duplicate rule, and kind precedence is
        // normal > dev > build > optional.
        let sha = "b".repeat(64);
        let lock = parse_lockfile(&format!(
            "lock-version = \"2\"\nname = \"app\"\nversion = \"1.0.0\"\n\
             build-dependency = \"tool 2.0.0 abc\"\n\
             build-dependency-sha256 = \"tool {sha}\"\n\
             optional-dependency = \"opt 1.0.0 def\"\n\
             optional-dependency-sha256 = \"opt {sha}\"\n"
        ))
        .unwrap();
        assert_eq!(
            lock.pin_version("tool", "2.0.0").unwrap().kind(),
            PinKind::Build
        );
        assert_eq!(
            lock.pin_version("opt", "1.0.0").unwrap().kind(),
            PinKind::Optional
        );
        assert!(parse_lockfile(
            "dependency = \"lib 1.0.0 abc\"\noptional-dependency = \"lib 1.0.0 abc\"\n"
        )
        .is_err());
        assert_eq!(
            PinKind::from_scopes(SCOPE_DEV | SCOPE_OPTIONAL),
            PinKind::Dev
        );
        assert_eq!(
            PinKind::from_scopes(SCOPE_BUILD | SCOPE_OPTIONAL),
            PinKind::Build
        );
        assert_eq!(PinKind::from_scopes(SCOPE_OPTIONAL), PinKind::Optional);
        // add --path/--rename text forms.
        let text = "[package]\nname = \"app\"\n\n[dependencies]\n";
        let text = set_dependency_text_v2(
            text,
            "alias",
            "*",
            "dependencies",
            None,
            None,
            None,
            Some(Some("real")),
            Some(Some("../real")),
        );
        assert!(
            text.contains("alias = { package = \"real\", path = \"../real\" }"),
            "{text}"
        );
        let manifest = parse_manifest(&text).unwrap();
        assert_eq!(manifest.real_dependency_name("alias"), "real");
        assert_eq!(manifest.path_dependency("alias"), Some("../real"));
    }

    #[test]
    fn compat_classes_split_0_0_x_patches() {
        assert_eq!(requirement_compat_class("^0.0.3"), Some((0, 0, 3)));
        assert_eq!(requirement_compat_class("^0.0.4"), Some((0, 0, 4)));
        assert_eq!(requirement_compat_class("^0.2.1"), Some((0, 2, 0)));
        assert_eq!(requirement_compat_class("^1.2.3"), Some((1, 0, 0)));
        assert_eq!(requirement_compat_class("*"), None);
    }
    #[test]
    fn closure23_target_declarations_and_build_script_parse() {
        let m = parse_manifest(
            "[package]\nname = \"app\"\nversion = \"1.0.0\"\n\
             build = \"build.yev\"\n\
             [dependencies]\ncore = \"^1.0.0\"\n\
             [target.windows.dependencies]\n\
             winlib = { version = \"^1.0.0\", optional = true, \
             features = [\"extra\"] }\n\
             [target.windows.dev-dependencies]\n\
             windev = { workspace = true }\n\
             [target.windows.build-dependencies]\n\
             winbuild = { path = \"../winbuild\" }\n\
             [build]\npermissions = [\"env\", \"network\"]\n\
             [features]\ndefault = []\nusewin = [\"dep:winlib\"]\n",
        )
        .unwrap();
        assert_eq!(m.build_script.as_deref(), Some("build.yev"));
        assert_eq!(m.build_permissions, vec!["env", "network"]);
        assert!(m
            .target_dev_dependencies
            .iter()
            .any(|(t, n, _, _)| t == "windows" && n == "windev"));
        assert_eq!(
            m.inherited_target_dev_dependencies,
            vec![("windows".to_string(), "windev".to_string())]
        );
        assert_eq!(
            m.target_path_dependency(SCOPE_BUILD, "windows", "winbuild"),
            Some("../winbuild")
        );
        // The non-host optional target declaration is
        // feature-nameable and pins target-optional.
        let expansion = expand_features(&m, &["usewin".into()], true).unwrap();
        assert!(expansion.optionals.contains("winlib"));
        let (features, _) = m.dep_feature_request_target("winlib", SCOPE_NORMAL, "windows");
        assert_eq!(features, vec!["extra".to_string()]);
        // Pin kinds for target scopes are the
        // underlying kinds, precedence preserved.
        assert_eq!(PinKind::from_scopes(SCOPE_TARGET_NORMAL), PinKind::Normal);
        assert_eq!(
            PinKind::from_scopes(SCOPE_TARGET_DEV | SCOPE_TARGET_NORMAL),
            PinKind::Normal
        );
        assert_eq!(PinKind::from_scopes(SCOPE_TARGET_BUILD), PinKind::Build);
        assert_eq!(
            PinKind::from_scopes(SCOPE_TARGET_OPTIONAL),
            PinKind::Optional
        );
        // Unknown permission / conflicting script refuse.
        assert!(parse_manifest("[build]\npermissions = [\"teleport\"]\n").is_err());
        assert!(
            parse_manifest("[package]\nbuild = \"a.yev\"\n[scripts]\nbuild = \"b.yev\"\n").is_err()
        );
        assert_eq!(
            parse_manifest("[scripts]\nbuild = \"build.yev\"\n")
                .unwrap()
                .build_script
                .as_deref(),
            Some("build.yev")
        );
        // A member feature may name a workspace-
        // inherited dependency at parse time (seeded
        // optional; load_workspace re-validates).
        let member = parse_manifest(
            "[package]\nname = \"member\"\nversion = \"0.1.0\"\n\
             [dependencies]\noptlib = { workspace = true }\n\
             [features]\ndefault = []\nuseopt = [\"dep:optlib\"]\n",
        )
        .unwrap();
        assert!(member.optional_names.iter().any(|n| n == "optlib"));
        assert!(member
            .optional_dependencies
            .iter()
            .any(|(n, _)| n == "optlib"));
    }

    #[test]
    fn closure23r2_host_target_conflicts_and_build_include() {
        // Requirement compatibility is interval
        // intersection, not string equality.
        assert!(requirements_compatible("^1.0.0", ">=1.2.0 <1.5.0"));
        assert!(requirements_compatible("^1.0.0 || ^2.0.0", "^2.1.0"));
        assert!(requirements_compatible("*", "^2.0.0"));
        assert!(requirements_compatible("latest", "^2.0.0"));
        assert!(requirements_compatible("1.2.3", "^1.0.0"));
        assert!(!requirements_compatible("^1.0.0", "^2.0.0"));
        assert!(!requirements_compatible(">=2.0.0", "<2.0.0"));
        assert!(!requirements_compatible("1.2.3", "^2.0.0"));
        assert!(!requirements_compatible("^0.2.0", "^0.3.0"));
        // Two host-matching targets (linux + unix on a
        // Linux host; the pair is host-relative, so
        // this assertion is too) with incompatible
        // requirements refuse at parse time, by name.
        if cfg!(target_os = "linux") {
            let err = match parse_manifest(
                "[package]\nname = \"app\"\n\
                 [target.linux.dependencies]\ncore = \"^1.0.0\"\n\
                 [target.unix.dependencies]\ncore = \"^2.0.0\"\n",
            ) {
                Ok(_) => panic!("incompatible host targets must refuse"),
                Err(err) => err,
            };
            assert!(err.contains("`core`"), "{err}");
            assert!(err.contains("[target.linux.dependencies]"), "{err}");
            assert!(err.contains("[target.unix.dependencies]"), "{err}");
            assert!(err.contains("incompatible requirements"), "{err}");
            // Compatible overlapping declarations parse.
            assert!(parse_manifest(
                "[package]\nname = \"app\"\n\
                 [dependencies]\ncore = \"^1.0.0\"\n\
                 [target.linux.dependencies]\ncore = \">=1.2.0 <1.5.0\"\n",
            )
            .is_ok());
            // A non-host target may require another
            // major: it pins for its own platform.
            assert!(parse_manifest(
                "[package]\nname = \"app\"\n\
                 [target.linux.dependencies]\ncore = \"^1.0.0\"\n\
                 [target.windows.dependencies]\ncore = \"^2.0.0\"\n",
            )
            .is_ok());
            // Two host-matching targets naming
            // different path trees refuse by name.
            let err = match parse_manifest(
                "[package]\nname = \"app\"\n\
                 [target.linux.dependencies]\ncore = { path = \"../core-a\" }\n\
                 [target.unix.dependencies]\ncore = { path = \"../core-b\" }\n",
            ) {
                Ok(_) => panic!("different host path sources must refuse"),
                Err(err) => err,
            };
            assert!(err.contains("different path sources"), "{err}");
        }
        // `[build] include` parses, duplicates refuse,
        // and validation requires a build script and
        // an in-output-directory path.
        let m = parse_manifest(
            "[package]\nname = \"app\"\nversion = \"0.1.0\"\n\
             entry = \"src/main.yev\"\nbuild = \"build.yev\"\n\
             [build]\ninclude = [\"generated.yev\", \"sub/more.yev\"]\n",
        )
        .unwrap();
        assert_eq!(m.build_includes, vec!["generated.yev", "sub/more.yev"]);
        assert!(validate_manifest_basic(&m, true).is_ok());
        assert!(
            parse_manifest("[build]\ninclude = [\"generated.yev\", \"generated.yev\"]\n").is_err()
        );
        assert!(parse_manifest(
            "[package]\nname = \"app\"\nversion = \"0.1.0\"\n\
             entry = \"src/main.yev\"\n\
             [build]\ninclude = [\"generated.yev\"]\n",
        )
        .is_err());
        assert!(parse_manifest(
            "[package]\nname = \"app\"\nversion = \"0.1.0\"\n\
             entry = \"src/main.yev\"\nbuild = \"build.yev\"\n\
             [build]\ninclude = [\"../generated.yev\"]\n",
        )
        .is_err());
    }
}
